#!/usr/bin/env python3
"""Hardened Garmin Connect Personal API helper for GrokFit.

Garmin Personal API has no refresh tokens. Each bearer lasts about 24 hours
(or until the Personal API key expires). Parallel token exchanges while the
bearer is near expiry can thrash the on-disk cache. This script serializes
every token read and exchange behind an exclusive file lock, writes tokens
atomically with a backup, and surfaces a dead API key as a clear exit code.

Secrets and tokens live under ~/.grokfit/garmin/ (never under /workspace).
Client credentials: client.json with api_key and optional key_expires_on
(YYYY-MM-DD). Tokens: tokens.json with access_token and expires_at (unix).

Usage:
  garmin.py --status
  garmin.py --refresh
  garmin.py --force-refresh
  garmin.py get <api-path> [--date D] [--start-date D] [--end-date D]
             [--start N] [--limit N] [--param K=V ...]
"""

from __future__ import annotations

import argparse
import base64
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

GARMIN_TOKEN_URL = (
    "https://personal.connectapi.garmin.com/"
    "personalapitoken-service/personal-api/personal-api-key/token"
)
GARMIN_API_BASE = "https://personal.connectapi.garmin.com"
DEFAULT_DIR = Path.home() / ".grokfit" / "garmin"
AUTH_FAILED_MSG = "GARMIN AUTH FAILED: re-authorize"
EXIT_AUTH = 2
EXIT_USAGE = 1
EXIT_TRANSIENT = 3
GET_ATTEMPTS = 3
GET_BACKOFF_SEC = (1.0, 2.0, 4.0)
ACCESS_SKEW_SEC = 3600  # re-exchange when under 1 hour remains (matches Garmin's SDK)


class AuthFailed(Exception):
    """Token exchange or GET returned auth failure; API key is unusable."""


class TransientError(Exception):
    """Network drop that is safe to retry on a read-only GET."""


def _now() -> float:
    return time.time()


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dir() -> Path:
    raw = os.environ.get("GROKFIT_GARMIN_DIR")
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
        print(f"garmin.py: could not write refresh.log: {exc}", file=sys.stderr)


def _load_json(path: Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must be a JSON object")
    return data


def _require_client(paths: dict[str, Path]) -> dict[str, str]:
    if not paths["client"].is_file():
        raise FileNotFoundError(
            f"missing {paths['client']}: save api_key there (chmod 0600); "
            "optional key_expires_on YYYY-MM-DD"
        )
    client = _load_json(paths["client"])
    if not client.get("api_key"):
        raise ValueError("client.json missing api_key")
    out = {"api_key": str(client["api_key"]).strip()}
    if not out["api_key"]:
        raise ValueError("client.json api_key is empty")
    if client.get("key_expires_on"):
        out["key_expires_on"] = str(client["key_expires_on"]).strip()
    return out


def _read_tokens(paths: dict[str, Path]) -> dict[str, Any] | None:
    if not paths["tokens"].is_file():
        return None
    return _load_json(paths["tokens"])


def _validate_tokens(tokens: dict[str, Any]) -> None:
    if not tokens.get("access_token"):
        raise ValueError(
            "refusing to write tokens.json: access_token is required"
        )


def _atomic_write_tokens(paths: dict[str, Path], tokens: dict[str, Any]) -> None:
    """Backup, then tempfile + fsync + os.replace, chmod 0600."""
    _validate_tokens(tokens)
    payload = json.dumps(tokens, indent=2, sort_keys=True) + "\n"
    target = paths["tokens"]
    prev = paths["prev"]

    if target.is_file():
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
    """Exclusive fcntl.flock around every token read and exchange."""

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


def _b64url_json(segment: str) -> dict[str, Any]:
    pad = "=" * (-len(segment) % 4)
    raw = base64.urlsafe_b64decode(segment + pad)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("JWT payload is not an object")
    return data


def _jwt_expires_at(token: str) -> int:
    """Parse exp from a JWT without verifying the signature (local cache only)."""
    parts = token.split(".")
    if len(parts) < 2:
        raise AuthFailed("token response is not a JWT")
    try:
        payload = _b64url_json(parts[1])
    except Exception as exc:
        raise AuthFailed(f"could not parse JWT payload: {exc}") from exc
    exp = payload.get("exp")
    if exp is None:
        raise AuthFailed("JWT missing exp claim")
    try:
        return int(exp)
    except (TypeError, ValueError) as exc:
        raise AuthFailed(f"JWT exp is not an int: {exp!r}") from exc


def _post_token(api_key: str) -> str:
    req = urllib.request.Request(
        GARMIN_TOKEN_URL,
        data=b"",
        method="POST",
        headers={
            "Authorization": f"ApiKey {api_key}",
            "Accept": "application/json, text/plain, */*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8").strip()
            if not raw:
                raise AuthFailed("token response empty")
            # Official behavior: raw JWT. Defensive: also accept JSON wrappers.
            if raw.startswith("{"):
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError:
                    parsed = None
                if isinstance(parsed, dict):
                    for key in ("access_token", "accessToken", "token"):
                        if parsed.get(key):
                            return str(parsed[key]).strip()
            # Strip optional surrounding quotes from a plain JWT body.
            if (raw.startswith('"') and raw.endswith('"')) or (
                raw.startswith("'") and raw.endswith("'")
            ):
                raw = raw[1:-1]
            return raw
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        if exc.code in (400, 401, 403):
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
    access_token: str, previous: dict[str, Any] | None = None
) -> dict[str, Any]:
    if not access_token:
        raise AuthFailed("token response missing access_token")
    expires_at = _jwt_expires_at(access_token)
    out: dict[str, Any] = {
        "access_token": access_token,
        "expires_at": expires_at,
        "expires_in": max(0, expires_at - int(_now())),
        "token_type": "bearer",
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
    """Exchange the Personal API key for a bearer under the caller's lock."""
    client = _require_client(paths)
    tokens = _read_tokens(paths)

    if tokens is not None and not force and _access_still_valid(tokens):
        _log(paths, "refresh skipped: access_token still valid")
        return tokens

    _log(paths, f"refresh attempt force={force}")
    try:
        access = _post_token(client["api_key"])
    except AuthFailed as exc:
        latest = _read_tokens(paths)
        if (
            latest
            and latest.get("access_token")
            and tokens
            and latest.get("access_token") != tokens.get("access_token")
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
        latest = _read_tokens(paths)
        if (
            latest
            and latest.get("access_token")
            and tokens
            and latest.get("access_token") != tokens.get("access_token")
            and _access_still_valid(latest)
        ):
            _log(
                paths,
                "refresh dropped but another process saved a newer token; using it",
            )
            return latest
        _log(paths, f"refresh TRANSIENT (no blind retry of same exchange): {exc}")
        raise

    new_tokens = _normalize_token_response(access, previous=tokens)
    _atomic_write_tokens(paths, new_tokens)
    _log(paths, "refresh ok: tokens.json updated")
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
    # Drop empty params; keep caller-provided query already in path.
    filtered = {k: v for k, v in params.items() if v}
    query = urllib.parse.urlencode(filtered)
    url = GARMIN_API_BASE + path
    if query:
        url += ("&" if "?" in path else "?") + query

    with TokenLock(paths):
        tokens = refresh_tokens(paths, force=False)
        access = str(tokens["access_token"])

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

        if status in (400, 401, 403):
            raise AuthFailed(f"GET HTTP {status}: {body[:300]!r}")

        if status == 429 or status >= 500:
            last_err = TransientError(f"GET HTTP {status}")
            _log(paths, f"GET server/rate error attempt={attempt + 1}: HTTP {status}")
            if attempt + 1 < GET_ATTEMPTS:
                time.sleep(GET_BACKOFF_SEC[min(attempt, len(GET_BACKOFF_SEC) - 1)])
                continue
            raise last_err

        if status >= 400:
            raise RuntimeError(f"GET HTTP {status}: {body[:300]!r}")

        # 204 No Content is a valid empty Personal API response.
        if status == 204 or not body:
            return ""

        return body.decode("utf-8")

    assert last_err is not None
    raise last_err


def status_report(paths: dict[str, Path]) -> int:
    with TokenLock(paths):
        tokens = _read_tokens(paths)
        client_ok = paths["client"].is_file()
        key_expires = None
        if client_ok:
            try:
                client = _load_json(paths["client"])
                key_expires = client.get("key_expires_on")
            except Exception:
                key_expires = None
    print(f"garmin_dir={paths['dir']}")
    print(f"client_json={'yes' if client_ok else 'no'}")
    if key_expires:
        print(f"key_expires_on={key_expires}")
    else:
        print("key_expires_on=unknown")
    if tokens is None:
        print("tokens=missing")
        print("ok=no")
        return EXIT_AUTH
    expires_at = tokens.get("expires_at")
    updated_at = tokens.get("updated_at") or tokens.get("created_at") or "unknown"
    remaining = "unknown"
    expired = True
    if expires_at is not None:
        try:
            secs = int(float(expires_at) - _now())
            remaining = f"{secs}s"
            expired = secs <= 0
        except (TypeError, ValueError):
            remaining = "unknown"
    has_access = bool(tokens.get("access_token"))
    print(f"tokens={'ok' if has_access else 'incomplete'}")
    print(f"updated_at={updated_at}")
    print(f"access_expires_in={remaining}")
    print(f"access_expired={'yes' if expired else 'no'}")
    print(f"prev_backup={'yes' if paths['prev'].is_file() else 'no'}")
    print(f"ok={'yes' if has_access else 'no'}")
    print(f"last_write={updated_at}")
    return 0 if has_access else EXIT_AUTH


def _fail_auth(exc: Exception) -> int:
    print(AUTH_FAILED_MSG, file=sys.stderr)
    print(str(exc), file=sys.stderr)
    return EXIT_AUTH


def _parse_param(raw: str) -> tuple[str, str]:
    if "=" not in raw:
        raise argparse.ArgumentTypeError(
            f"--param expects KEY=VALUE, got {raw!r}"
        )
    key, value = raw.split("=", 1)
    if not key:
        raise argparse.ArgumentTypeError("--param KEY must be non-empty")
    return key, value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Hardened Garmin Connect Personal API helper for GrokFit"
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="print token age/expiry without secrets",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="exchange a new bearer if the current one is near expiry",
    )
    parser.add_argument(
        "--force-refresh",
        action="store_true",
        help="always exchange a new bearer under the lock",
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=["get"],
        help="get: call a Personal API path",
    )
    parser.add_argument(
        "path",
        nargs="?",
        help="API path, e.g. /sleep-service/sleep/dailySleep",
    )
    parser.add_argument("--date", help="YYYY-MM-DD for single-day endpoints")
    parser.add_argument("--start-date", dest="start_date", help="YYYY-MM-DD")
    parser.add_argument("--end-date", dest="end_date", help="YYYY-MM-DD")
    parser.add_argument("--start", help="activity search offset")
    parser.add_argument("--limit", help="activity search page size (max 100)")
    parser.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="extra query param (repeatable)",
    )
    args = parser.parse_args(argv)

    paths = _paths(_dir())
    modes = sum(
        bool(x) for x in (args.status, args.refresh, args.force_refresh, args.command)
    )
    if modes != 1:
        parser.error(
            "choose exactly one of --status, --refresh, --force-refresh, or get <path>"
        )

    try:
        if args.status:
            return status_report(paths)

        if args.refresh or args.force_refresh:
            with TokenLock(paths):
                refresh_tokens(paths, force=bool(args.force_refresh))
            print("ok: refresh complete", file=sys.stderr)
            return 0

        if args.command == "get":
            if not args.path:
                parser.error("get requires an API path")
            params: dict[str, str] = {}
            if args.date:
                # dailySleep uses date=; other single-day paths put the date in the path.
                params["date"] = args.date
            if args.start_date:
                params["startDate"] = args.start_date
            if args.end_date:
                params["endDate"] = args.end_date
            if args.start:
                params["start"] = args.start
            if args.limit:
                params["limit"] = args.limit
            for raw in args.param:
                key, value = _parse_param(raw)
                params[key] = value
            body = api_get(paths, args.path, params)
            sys.stdout.write(body)
            if body and not body.endswith("\n"):
                sys.stdout.write("\n")
            return 0

    except AuthFailed as exc:
        return _fail_auth(exc)
    except TransientError as exc:
        print(f"garmin.py transient error: {exc}", file=sys.stderr)
        return EXIT_TRANSIENT
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"garmin.py: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except KeyboardInterrupt:
        return 130

    parser.error("nothing to do")
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
