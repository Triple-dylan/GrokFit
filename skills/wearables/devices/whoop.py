#!/usr/bin/env python3
"""Hardened Whoop OAuth helper for GrokFit.

Whoop uses single-use rotating refresh tokens. Parallel refreshes or a dropped
connection mid-refresh can invalidate the only saved token (HTTP 400
invalid_grant). This script serializes every token read, refresh and exchange
behind an exclusive file lock, writes tokens atomically with a backup, never
retries a failed refresh with the same single-use token, and surfaces auth
failure as a clear exit code for routines.

Secrets and tokens live under ~/.grokfit/whoop/ (never under /workspace).
Client credentials: client.json with client_id, client_secret, redirect_uri.
Tokens: tokens.json with access_token, refresh_token, and expires_at (unix).

Usage:
  whoop.py --status
  whoop.py --refresh
  whoop.py --force-refresh
  whoop.py --exchange <code>
  whoop.py get <api-path> [--start ISO] [--end ISO] [--limit N] [--next-token T]
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path
from typing import Any

WHOOP_TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
WHOOP_API_BASE = "https://api.prod.whoop.com/developer"
DEFAULT_DIR = Path.home() / ".grokfit" / "whoop"
AUTH_FAILED_MSG = "WHOOP AUTH FAILED: re-authorize"
EXIT_AUTH = 2
EXIT_USAGE = 1
EXIT_TRANSIENT = 3
GET_ATTEMPTS = 3
GET_BACKOFF_SEC = (1.0, 2.0, 4.0)
ACCESS_SKEW_SEC = 120  # refresh this many seconds before expiry


class AuthFailed(Exception):
    """Refresh or exchange returned HTTP 400/401; tokens are dead."""


class TransientError(Exception):
    """Network drop that is safe to retry on a read-only GET."""


def _now() -> float:
    return time.time()


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dir() -> Path:
    raw = os.environ.get("GROKFIT_WHOOP_DIR")
    return Path(raw).expanduser() if raw else DEFAULT_DIR


def _paths(base: Path) -> dict[str, Path]:
    return {
        "dir": base,
        "client": base / "client.json",
        "tokens": base / "tokens.json",
        "prev": base / "tokens.json.prev",
        "lock": base / "tokens.lock",
        "log": base / "refresh.log",
    }


def _ensure_dir(base: Path) -> None:
    base.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass


def _log(paths: dict[str, Path], message: str) -> None:
    line = f"{_iso_now()} {message}\n"
    try:
        with open(paths["log"], "a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())
    except OSError as exc:
        print(f"whoop.py: could not write refresh.log: {exc}", file=sys.stderr)


def _load_json(path: Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must be a JSON object")
    return data


def _require_client(paths: dict[str, Path]) -> dict[str, str]:
    if not paths["client"].is_file():
        raise FileNotFoundError(
            f"missing {paths['client']}: save client_id, client_secret, "
            "redirect_uri there (chmod 0600)"
        )
    client = _load_json(paths["client"])
    for key in ("client_id", "client_secret", "redirect_uri"):
        if not client.get(key):
            raise ValueError(f"client.json missing {key}")
    return {
        "client_id": str(client["client_id"]),
        "client_secret": str(client["client_secret"]),
        "redirect_uri": str(client["redirect_uri"]),
    }


def _read_tokens(paths: dict[str, Path]) -> dict[str, Any] | None:
    if not paths["tokens"].is_file():
        return None
    return _load_json(paths["tokens"])


def _validate_tokens(tokens: dict[str, Any]) -> None:
    if not tokens.get("access_token") or not tokens.get("refresh_token"):
        raise ValueError(
            "refusing to write tokens.json: both access_token and "
            "refresh_token are required"
        )


def _atomic_write_tokens(paths: dict[str, Path], tokens: dict[str, Any]) -> None:
    """Backup, then tempfile + fsync + os.replace, chmod 0600."""
    _validate_tokens(tokens)
    payload = json.dumps(tokens, indent=2, sort_keys=True) + "\n"
    target = paths["tokens"]
    prev = paths["prev"]

    if target.is_file():
        # Best-effort backup of the last known-good file.
        with open(target, "rb") as src, open(prev, "wb") as dst:
            dst.write(src.read())
            dst.flush()
            os.fsync(dst.fileno())
        try:
            os.chmod(prev, 0o600)
        except OSError:
            pass

    fd, tmp_name = tempfile.mkstemp(
        prefix="tokens.", suffix=".tmp", dir=str(paths["dir"])
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, target)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


class TokenLock:
    """Exclusive fcntl.flock around every token read, refresh and exchange."""

    def __init__(self, paths: dict[str, Path]):
        self.paths = paths
        self._fh: Any | None = None

    def __enter__(self) -> "TokenLock":
        _ensure_dir(self.paths["dir"])
        self._fh = open(self.paths["lock"], "a+", encoding="utf-8")
        fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._fh is not None:
            try:
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
            finally:
                self._fh.close()
                self._fh = None


def _post_token(body: dict[str, str]) -> dict[str, Any]:
    data = urllib.parse.urlencode(body).encode("utf-8")
    req = urllib.request.Request(
        WHOOP_TOKEN_URL,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        if exc.code in (400, 401):
            raise AuthFailed(f"token HTTP {exc.code}: {err_body[:300]}") from exc
        raise TransientError(f"token HTTP {exc.code}: {err_body[:300]}") from exc
    except (
        IncompleteRead,
        RemoteDisconnected,
        urllib.error.URLError,
        ssl.SSLError,
        TimeoutError,
        ConnectionError,
    ) as exc:
        raise TransientError(f"token network error: {exc}") from exc


def _normalize_token_response(
    resp: dict[str, Any], previous: dict[str, Any] | None = None
) -> dict[str, Any]:
    access = resp.get("access_token")
    refresh = resp.get("refresh_token")
    if not access:
        raise AuthFailed("token response missing access_token")
    if not refresh:
        # Whoop should always rotate; keep the previous refresh only if present
        # and the response omitted it (defensive; usual path requires both).
        if previous and previous.get("refresh_token"):
            refresh = previous["refresh_token"]
        else:
            raise AuthFailed("token response missing refresh_token")
    expires_in = int(resp.get("expires_in") or 3600)
    out: dict[str, Any] = {
        "access_token": access,
        "refresh_token": refresh,
        "expires_in": expires_in,
        "expires_at": int(_now()) + expires_in,
        "token_type": resp.get("token_type") or "bearer",
        "updated_at": _iso_now(),
    }
    if previous and previous.get("created_at"):
        out["created_at"] = previous["created_at"]
    else:
        out["created_at"] = out["updated_at"]
    return out


def _access_still_valid(tokens: dict[str, Any]) -> bool:
    expires_at = tokens.get("expires_at")
    if expires_at is None:
        return False
    try:
        return float(expires_at) > (_now() + ACCESS_SKEW_SEC)
    except (TypeError, ValueError):
        return False


def refresh_tokens(
    paths: dict[str, Path],
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Refresh under the caller's lock. Never blindly retry the same token."""
    client = _require_client(paths)
    tokens = _read_tokens(paths)
    if tokens is None:
        raise AuthFailed("no tokens.json; run --exchange <code> first")

    if not force and _access_still_valid(tokens):
        _log(paths, "refresh skipped: access_token still valid")
        return tokens

    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        raise AuthFailed("tokens.json missing refresh_token")

    _log(paths, f"refresh attempt force={force}")
    try:
        resp = _post_token(
            {
                "grant_type": "refresh_token",
                "refresh_token": str(refresh_token),
                "client_id": client["client_id"],
                "client_secret": client["client_secret"],
                "scope": "offline",
            }
        )
    except AuthFailed as exc:
        # Do NOT retry with the same single-use refresh token. Re-read the
        # file under the lock: another process may have saved a fresh pair.
        latest = _read_tokens(paths)
        if (
            latest
            and latest.get("refresh_token")
            and latest.get("refresh_token") != refresh_token
            and _access_still_valid(latest)
        ):
            _log(
                paths,
                "refresh failed but another process saved a newer token; using it",
            )
            return latest
        _log(paths, f"refresh AUTH FAILED: {exc}")
        raise
    except TransientError as exc:
        # Re-read under the lock; never replay this same refresh token in-process.
        latest = _read_tokens(paths)
        if (
            latest
            and latest.get("refresh_token")
            and latest.get("refresh_token") != refresh_token
        ):
            _log(
                paths,
                "refresh dropped but another process saved a newer token; using it",
            )
            return latest
        msg = str(exc)
        # A drop after Whoop accepted the request can mean the new token never
        # reached disk while the old one is already dead. Treat as auth failure
        # so routines re-authorize instead of retrying the dead token later.
        mid_refresh_drop = any(
            key in msg
            for key in (
                "IncompleteRead",
                "RemoteDisconnected",
                "Connection reset",
                "Connection aborted",
            )
        )
        if mid_refresh_drop:
            _log(paths, f"refresh MID-DROP AUTH FAILED (no retry with same token): {exc}")
            raise AuthFailed(
                "refresh interrupted before the new token was saved; "
                "re-authorize (do not retry the old refresh token)"
            ) from exc
        _log(paths, f"refresh TRANSIENT (no retry with same token): {exc}")
        raise

    new_tokens = _normalize_token_response(resp, previous=tokens)
    _atomic_write_tokens(paths, new_tokens)
    _log(paths, "refresh ok: tokens.json updated")
    return new_tokens


def exchange_code(paths: dict[str, Path], code: str) -> dict[str, Any]:
    client = _require_client(paths)
    previous = _read_tokens(paths)
    _log(paths, "exchange attempt")
    try:
        resp = _post_token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": client["redirect_uri"],
                "client_id": client["client_id"],
                "client_secret": client["client_secret"],
            }
        )
    except AuthFailed as exc:
        _log(paths, f"exchange AUTH FAILED: {exc}")
        raise
    new_tokens = _normalize_token_response(resp, previous=previous)
    _atomic_write_tokens(paths, new_tokens)
    _log(paths, "exchange ok: tokens.json updated")
    return new_tokens


def _http_get(url: str, access_token: str) -> tuple[int, bytes]:
    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.getcode(), resp.read()
    except urllib.error.HTTPError as exc:
        body = b""
        try:
            body = exc.read()
        except Exception:
            pass
        return exc.code, body
    except (
        IncompleteRead,
        RemoteDisconnected,
        urllib.error.URLError,
        ssl.SSLError,
        TimeoutError,
        ConnectionError,
    ) as exc:
        raise TransientError(str(exc)) from exc


def api_get(paths: dict[str, Path], path: str, params: dict[str, str]) -> str:
    """GET an API path. Token work stays under the exclusive lock."""
    if not path.startswith("/"):
        path = "/" + path
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v})
    url = WHOOP_API_BASE + path + (("?" + query) if query else "")

    with TokenLock(paths):
        tokens = refresh_tokens(paths, force=False)
        access = str(tokens["access_token"])

    # GETs release the lock between attempts so a parallel refresh can finish.
    last_err: Exception | None = None
    refreshed_for_401 = False
    for attempt in range(GET_ATTEMPTS):
        try:
            status, body = _http_get(url, access)
        except TransientError as exc:
            last_err = exc
            _log(paths, f"GET transient attempt={attempt + 1}: {exc}")
            if attempt + 1 < GET_ATTEMPTS:
                time.sleep(GET_BACKOFF_SEC[min(attempt, len(GET_BACKOFF_SEC) - 1)])
                continue
            raise

        if status == 401 and not refreshed_for_401:
            _log(paths, "GET HTTP 401: force refresh once under lock")
            with TokenLock(paths):
                tokens = refresh_tokens(paths, force=True)
                access = str(tokens["access_token"])
            refreshed_for_401 = True
            continue

        if status in (400, 401):
            raise AuthFailed(f"GET HTTP {status}: {body[:300]!r}")

        if status >= 500:
            last_err = TransientError(f"GET HTTP {status}")
            _log(paths, f"GET server error attempt={attempt + 1}: HTTP {status}")
            if attempt + 1 < GET_ATTEMPTS:
                time.sleep(GET_BACKOFF_SEC[min(attempt, len(GET_BACKOFF_SEC) - 1)])
                continue
            raise last_err

        if status >= 400:
            raise RuntimeError(f"GET HTTP {status}: {body[:300]!r}")

        return body.decode("utf-8")

    assert last_err is not None
    raise last_err


def status_report(paths: dict[str, Path]) -> int:
    with TokenLock(paths):
        tokens = _read_tokens(paths)
        client_ok = paths["client"].is_file()
    print(f"whoop_dir={paths['dir']}")
    print(f"client_json={'yes' if client_ok else 'no'}")
    if tokens is None:
        print("tokens=missing")
        print("ok=no")
        return EXIT_AUTH
    expires_at = tokens.get("expires_at")
    updated_at = tokens.get("updated_at") or tokens.get("created_at") or "unknown"
    age = "unknown"
    if tokens.get("updated_at"):
        try:
            # updated_at is ISO Z; age from now is enough without parsing both.
            age = updated_at
        except Exception:
            age = "unknown"
    remaining = "unknown"
    expired = True
    if expires_at is not None:
        try:
            secs = int(float(expires_at) - _now())
            remaining = f"{secs}s"
            expired = secs <= 0
        except (TypeError, ValueError):
            remaining = "unknown"
    has_both = bool(tokens.get("access_token") and tokens.get("refresh_token"))
    print(f"tokens={'ok' if has_both else 'incomplete'}")
    print(f"updated_at={updated_at}")
    print(f"access_expires_in={remaining}")
    print(f"access_expired={'yes' if expired else 'no'}")
    print(f"prev_backup={'yes' if paths['prev'].is_file() else 'no'}")
    print(f"ok={'yes' if has_both else 'no'}")
    # Age line is non-secret metadata only (no token values).
    print(f"last_write={age}")
    return 0 if has_both else EXIT_AUTH


def _fail_auth(exc: Exception) -> int:
    print(AUTH_FAILED_MSG, file=sys.stderr)
    print(str(exc), file=sys.stderr)
    return EXIT_AUTH


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Hardened Whoop OAuth helper for GrokFit"
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="print token age/expiry without secrets",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="refresh if the access token is near expiry",
    )
    parser.add_argument(
        "--force-refresh",
        action="store_true",
        help="always refresh under the lock",
    )
    parser.add_argument(
        "--exchange",
        metavar="CODE",
        help="exchange an authorization code for tokens",
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=["get"],
        help="get: call a Whoop API path",
    )
    parser.add_argument("path", nargs="?", help="API path, e.g. /v2/recovery")
    parser.add_argument("--start", help="ISO start for list endpoints")
    parser.add_argument("--end", help="ISO end for list endpoints")
    parser.add_argument("--limit", help="page size (max 25)")
    parser.add_argument(
        "--next-token",
        dest="next_token",
        help="pagination nextToken from a prior response",
    )
    args = parser.parse_args(argv)

    paths = _paths(_dir())
    modes = sum(
        bool(x)
        for x in (args.status, args.refresh, args.force_refresh, args.exchange, args.command)
    )
    if modes != 1:
        parser.error(
            "choose exactly one of --status, --refresh, --force-refresh, "
            "--exchange CODE, or get <path>"
        )

    try:
        if args.status:
            return status_report(paths)

        if args.exchange:
            with TokenLock(paths):
                exchange_code(paths, args.exchange)
            print("ok: tokens saved", file=sys.stderr)
            return 0

        if args.refresh or args.force_refresh:
            with TokenLock(paths):
                refresh_tokens(paths, force=bool(args.force_refresh))
            print("ok: refresh complete", file=sys.stderr)
            return 0

        if args.command == "get":
            if not args.path:
                parser.error("get requires an API path")
            params = {
                "start": args.start or "",
                "end": args.end or "",
                "limit": args.limit or "",
                "nextToken": args.next_token or "",
            }
            body = api_get(paths, args.path, params)
            sys.stdout.write(body)
            if not body.endswith("\n"):
                sys.stdout.write("\n")
            return 0

    except AuthFailed as exc:
        return _fail_auth(exc)
    except TransientError as exc:
        print(f"whoop.py transient error: {exc}", file=sys.stderr)
        return EXIT_TRANSIENT
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"whoop.py: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except KeyboardInterrupt:
        return 130

    parser.error("nothing to do")
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
