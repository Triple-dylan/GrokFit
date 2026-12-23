#!/usr/bin/env python3
"""Hardened Whoop OAuth helper for GrokFit.

Whoop uses single-use rotating refresh tokens. Parallel refreshes or a dropped
connection mid-refresh can invalidate the only saved token (HTTP 400
invalid_request / invalid_grant). This script serializes every token read,
refresh and exchange behind an exclusive file lock, writes tokens atomically
with a backup, never retries a failed refresh with the same single-use token,
persists a dead-token marker so routines stop hammering HTTP 400s, and surfaces
auth failure as a clear exit code for routines.

HTTP transport uses stdlib http.client with Connection: close, full response
buffering, and a generous token-POST timeout. No third-party HTTP deps.

Secrets and tokens live under ~/.grokfit/whoop/ by default (never under
/workspace). Older boxes that still use ~/.whoop/ (app.json + tokens.json) are
auto-detected when the modern dir is empty. Override with GROKFIT_WHOOP_DIR.

Client credentials: client.json (or legacy app.json) with client_id,
client_secret, redirect_uri.
Tokens: tokens.json with access_token, refresh_token, and expires_at (unix).

Usage:
  whoop.py --status
  whoop.py --health
  whoop.py --refresh
  whoop.py --force-refresh
  whoop.py --exchange <code>
  whoop.py get <api-path> [--start ISO] [--end ISO] [--limit N] [--next-token T]
"""

from __future__ import annotations

import argparse
import fcntl
import http.client
import json
import os
import re
import socket
import ssl
import sys
import tempfile
import time
import urllib.parse
from datetime import datetime, timezone
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

WHOOP_TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
WHOOP_API_BASE = "https://api.prod.whoop.com/developer"
# Lightweight authenticated probe for --health (profile is small and stable).
WHOOP_HEALTH_PATH = "/v2/user/profile/basic"
DEFAULT_DIR = Path.home() / ".grokfit" / "whoop"
LEGACY_DIR = Path.home() / ".whoop"
AUTH_FAILED_MSG = "WHOOP AUTH FAILED: re-authorize"
EXIT_AUTH = 2
EXIT_USAGE = 1
EXIT_TRANSIENT = 3
GET_ATTEMPTS = 3
GET_BACKOFF_SEC = (1.0, 2.0, 4.0)
ACCESS_SKEW_SEC = 120  # refresh this many seconds before expiry
# Whoop token POSTs can take 7–18s on cold/idle tokens; short timeouts desync grants.
TOKEN_TIMEOUT_SEC = 60
API_TIMEOUT_SEC = 30
USER_AGENT = "GrokFit-whoop/1.1"


class AuthFailed(Exception):
    """Refresh or exchange returned HTTP 400/401, or mid-refresh drop; tokens are dead."""


class TransientError(Exception):
    """Network drop that is safe to retry on a read-only GET."""


class _HttpStatusError(Exception):
    """Non-2xx HTTP response with a fully buffered body (no secrets assumed safe)."""

    def __init__(self, code: int, body: bytes):
        self.code = code
        self.body = body
        preview = _redact_for_log(body.decode("utf-8", errors="replace")[:300])
        super().__init__(f"HTTP {code}: {preview}")


def _now() -> float:
    return time.time()


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _redact_for_log(text: str) -> str:
    """Strip token-like values from log lines. Never log secrets."""
    if not text:
        return text
    out = text
    patterns = (
        (r'("(?:access_token|refresh_token|client_secret|code)"\s*:\s*")[^"]*(")', r"\1[redacted]\2"),
        (r"(access_token=)[^&\s]+", r"\1[redacted]"),
        (r"(refresh_token=)[^&\s]+", r"\1[redacted]"),
        (r"(client_secret=)[^&\s]+", r"\1[redacted]"),
        (r"(Bearer\s+)\S+", r"\1[redacted]"),
    )
    for pat, repl in patterns:
        out = re.sub(pat, repl, out, flags=re.IGNORECASE)
    return out


def resolve_whoop_dir(
    *,
    env_dir: str | None = None,
    modern_dir: Path | None = None,
    legacy_dir: Path | None = None,
) -> Path:
    """Pick the Whoop state directory.

    Priority: GROKFIT_WHOOP_DIR → modern (~/.grokfit/whoop) if it has client or
    tokens → legacy (~/.whoop) if it has app.json/client.json or tokens → modern.
    """
    if env_dir:
        return Path(env_dir).expanduser()
    modern = modern_dir if modern_dir is not None else DEFAULT_DIR
    legacy = legacy_dir if legacy_dir is not None else LEGACY_DIR

    def _populated(base: Path) -> bool:
        return any(
            (base / name).is_file()
            for name in ("client.json", "app.json", "tokens.json")
        )

    if _populated(modern):
        return modern
    if _populated(legacy):
        return legacy
    return modern


def _dir() -> Path:
    return resolve_whoop_dir(env_dir=os.environ.get("GROKFIT_WHOOP_DIR"))


def _paths(base: Path) -> dict[str, Path]:
    return {
        "dir": base,
        "client": base / "client.json",
        "app": base / "app.json",  # legacy box layout
        "tokens": base / "tokens.json",
        "prev": base / "tokens.json.prev",
        "lock": base / "tokens.lock",
        "log": base / "refresh.log",
        "dead": base / "auth_dead.json",
    }


def _ensure_dir(base: Path) -> None:
    base.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass


def _log(paths: dict[str, Path], message: str) -> None:
    line = f"{_iso_now()} {_redact_for_log(message)}\n"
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


def _client_path(paths: dict[str, Path]) -> Path | None:
    if paths["client"].is_file():
        return paths["client"]
    if paths["app"].is_file():
        return paths["app"]
    return None


def _require_client(paths: dict[str, Path]) -> dict[str, str]:
    path = _client_path(paths)
    if path is None:
        raise FileNotFoundError(
            f"missing {paths['client']} (or legacy app.json): save client_id, "
            "client_secret, redirect_uri there (chmod 0600)"
        )
    client = _load_json(path)
    for key in ("client_id", "client_secret", "redirect_uri"):
        if not client.get(key):
            raise ValueError(f"{path.name} missing {key}")
    return {
        "client_id": str(client["client_id"]),
        "client_secret": str(client["client_secret"]),
        "redirect_uri": str(client["redirect_uri"]),
    }


def _normalize_on_disk_tokens(tokens: dict[str, Any]) -> dict[str, Any]:
    """Accept legacy obtained_at+expires_in and ensure expires_at is set."""
    out = dict(tokens)
    if out.get("expires_at") is None and out.get("obtained_at") is not None:
        try:
            obtained = int(out["obtained_at"])
            expires_in = int(out.get("expires_in") or 3600)
            out["expires_at"] = obtained + expires_in
        except (TypeError, ValueError):
            pass
    return out


def _read_tokens(paths: dict[str, Path]) -> dict[str, Any] | None:
    if not paths["tokens"].is_file():
        return None
    return _normalize_on_disk_tokens(_load_json(paths["tokens"]))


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


def _mark_auth_dead(paths: dict[str, Path], reason: str) -> None:
    _ensure_dir(paths["dir"])
    payload = {
        "dead": True,
        "reason": _redact_for_log(reason)[:400],
        "marked_at": _iso_now(),
    }
    raw = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix="auth_dead.", suffix=".tmp", dir=str(paths["dir"])
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, paths["dead"])
        try:
            os.chmod(paths["dead"], 0o600)
        except OSError:
            pass
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    _log(paths, f"auth_dead marked: {payload['reason']}")


def _clear_auth_dead(paths: dict[str, Path]) -> None:
    try:
        if paths["dead"].is_file():
            paths["dead"].unlink()
            _log(paths, "auth_dead cleared")
    except OSError:
        pass


def _is_auth_dead(paths: dict[str, Path]) -> bool:
    if not paths["dead"].is_file():
        return False
    try:
        data = _load_json(paths["dead"])
    except (OSError, ValueError, json.JSONDecodeError):
        return True
    return bool(data.get("dead"))


def _dead_reason(paths: dict[str, Path]) -> str:
    if not paths["dead"].is_file():
        return ""
    try:
        data = _load_json(paths["dead"])
        return str(data.get("reason") or "auth dead")
    except (OSError, ValueError, json.JSONDecodeError):
        return "auth dead"


def _raise_if_dead(paths: dict[str, Path]) -> None:
    if _is_auth_dead(paths):
        reason = _dead_reason(paths)
        raise AuthFailed(
            f"auth dead ({reason}); run --exchange <code> after browser re-authorize "
            "(will not retry the dead refresh token)"
        )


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


def _http_request(
    method: str,
    url: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float | None = None,
) -> tuple[int, bytes]:
    """One-shot HTTPS request with Connection: close and full body buffering.

    Uses stdlib http.client (not urllib) so we control connection reuse and
    always read the response body before the socket can be recycled mid-parse.
    """
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise TransientError(f"refusing non-HTTPS URL scheme: {parsed.scheme!r}")
    host = parsed.hostname
    if not host:
        raise TransientError("URL missing host")
    port = parsed.port or 443
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    hdrs = {
        "Host": host,
        "User-Agent": USER_AGENT,
        "Connection": "close",
        "Accept": "application/json",
    }
    if headers:
        hdrs.update(headers)
    if body is not None and "Content-Length" not in hdrs:
        hdrs["Content-Length"] = str(len(body))

    wait = API_TIMEOUT_SEC if timeout is None else timeout
    context = ssl.create_default_context()
    conn: http.client.HTTPSConnection | None = None
    try:
        conn = http.client.HTTPSConnection(host, port=port, timeout=wait, context=context)
        conn.request(method, path, body=body, headers=hdrs)
        # TCP_NODELAY after connect (request() connects lazily).
        try:
            sock = conn.sock
            if sock is not None:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        resp = conn.getresponse()
        # Buffer the entire body before looking at status so a drop mid-read is
        # visible as IncompleteRead rather than a half-parsed JSON object.
        raw = resp.read()
        status = int(resp.status)
        if status < 200 or status >= 300:
            raise _HttpStatusError(status, raw)
        return status, raw
    except _HttpStatusError:
        raise
    except (
        IncompleteRead,
        RemoteDisconnected,
        ConnectionError,
        TimeoutError,
        socket.timeout,
        ssl.SSLError,
        http.client.HTTPException,
        OSError,
    ) as exc:
        raise TransientError(f"{type(exc).__name__}: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _post_token(body: dict[str, str]) -> dict[str, Any]:
    data = urllib.parse.urlencode(body).encode("utf-8")
    try:
        _status, raw = _http_request(
            "POST",
            WHOOP_TOKEN_URL,
            body=data,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Connection": "close",
                "Accept": "application/json",
            },
            timeout=TOKEN_TIMEOUT_SEC,
        )
        return json.loads(raw.decode("utf-8"))
    except _HttpStatusError as exc:
        err_body = _redact_for_log(exc.body.decode("utf-8", errors="replace")[:300])
        if exc.code in (400, 401):
            raise AuthFailed(f"token HTTP {exc.code}: {err_body}") from exc
        raise TransientError(f"token HTTP {exc.code}: {err_body}") from exc
    except TransientError as exc:
        raise TransientError(f"token network error: {exc}") from exc
    except (IncompleteRead, RemoteDisconnected, ConnectionError, TimeoutError, OSError) as exc:
        # Defensive: tests or alternate transports may raise raw network errors.
        raise TransientError(f"token network error: {type(exc).__name__}: {exc}") from exc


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


def _mid_refresh_drop(message: str) -> bool:
    return any(
        key in message
        for key in (
            "IncompleteRead",
            "RemoteDisconnected",
            "Connection reset",
            "Connection aborted",
            "BrokenPipe",
            "timed out",
            "TimeoutError",
        )
    )


def refresh_tokens(
    paths: dict[str, Path],
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Refresh under the caller's lock. Never blindly retry the same token."""
    _raise_if_dead(paths)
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
        _mark_auth_dead(paths, str(exc))
        _log(paths, f"refresh AUTH FAILED: {exc}")
        raise
    except TransientError as exc:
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
        # A drop after Whoop accepted the request can mean the new token never
        # reached disk while the old one is already dead. Do not replay the old
        # token; mark dead so routines stop hammering HTTP 400.
        if _mid_refresh_drop(str(exc)):
            msg = (
                "refresh interrupted before the new token was saved; "
                "re-authorize (do not retry the old refresh token)"
            )
            _log(paths, f"refresh MID-DROP AUTH FAILED (no retry with same token): {exc}")
            _mark_auth_dead(paths, msg)
            raise AuthFailed(msg) from exc
        _log(paths, f"refresh TRANSIENT (no retry with same token): {exc}")
        raise

    new_tokens = _normalize_token_response(resp, previous=tokens)
    _atomic_write_tokens(paths, new_tokens)
    _clear_auth_dead(paths)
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
    _clear_auth_dead(paths)
    _log(paths, "exchange ok: tokens.json updated")
    return new_tokens


def _http_get(url: str, access_token: str) -> tuple[int, bytes]:
    try:
        return _http_request(
            "GET",
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Connection": "close",
                "Accept": "application/json",
            },
            timeout=API_TIMEOUT_SEC,
        )
    except _HttpStatusError as exc:
        return exc.code, exc.body
    except TransientError:
        raise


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
            raise AuthFailed(
                f"GET HTTP {status}: {_redact_for_log(body[:300].decode('utf-8', 'replace'))}"
            )

        if status >= 500:
            last_err = TransientError(f"GET HTTP {status}")
            _log(paths, f"GET server error attempt={attempt + 1}: HTTP {status}")
            if attempt + 1 < GET_ATTEMPTS:
                time.sleep(GET_BACKOFF_SEC[min(attempt, len(GET_BACKOFF_SEC) - 1)])
                continue
            raise last_err

        if status >= 400:
            raise RuntimeError(
                f"GET HTTP {status}: {_redact_for_log(body[:300].decode('utf-8', 'replace'))}"
            )

        return body.decode("utf-8")

    assert last_err is not None
    raise last_err


def health_check(paths: dict[str, Path]) -> int:
    """Keepalive-safe check: prefer a lightweight GET; refresh only if needed.

    Returns 0 on success, EXIT_AUTH on dead/auth failure, EXIT_TRANSIENT on
    network errors. Never force-rotates a still-valid access token.
    """
    with TokenLock(paths):
        _raise_if_dead(paths)
        tokens = refresh_tokens(paths, force=False)
        access = str(tokens["access_token"])

    url = WHOOP_API_BASE + WHOOP_HEALTH_PATH
    last_err: Exception | None = None
    refreshed_for_401 = False
    for attempt in range(GET_ATTEMPTS):
        try:
            status, body = _http_get(url, access)
        except TransientError as exc:
            last_err = exc
            _log(paths, f"health GET transient attempt={attempt + 1}: {exc}")
            if attempt + 1 < GET_ATTEMPTS:
                time.sleep(GET_BACKOFF_SEC[min(attempt, len(GET_BACKOFF_SEC) - 1)])
                continue
            raise

        if status == 401 and not refreshed_for_401:
            _log(paths, "health GET HTTP 401: force refresh once under lock")
            with TokenLock(paths):
                tokens = refresh_tokens(paths, force=True)
                access = str(tokens["access_token"])
            refreshed_for_401 = True
            continue

        if status in (400, 401):
            with TokenLock(paths):
                _mark_auth_dead(paths, f"health GET HTTP {status}")
            raise AuthFailed(f"health GET HTTP {status}")

        if status >= 500:
            last_err = TransientError(f"health GET HTTP {status}")
            _log(paths, f"health GET server error attempt={attempt + 1}: HTTP {status}")
            if attempt + 1 < GET_ATTEMPTS:
                time.sleep(GET_BACKOFF_SEC[min(attempt, len(GET_BACKOFF_SEC) - 1)])
                continue
            raise last_err

        if status >= 400:
            raise RuntimeError(f"health GET HTTP {status}")

        _log(paths, "health ok")
        return 0

    assert last_err is not None
    raise last_err


def status_report(paths: dict[str, Path]) -> int:
    with TokenLock(paths):
        tokens = _read_tokens(paths)
        client_ok = _client_path(paths) is not None
        dead = _is_auth_dead(paths)
        dead_reason = _dead_reason(paths) if dead else ""
    print(f"whoop_dir={paths['dir']}")
    print(f"client_json={'yes' if client_ok else 'no'}")
    print(f"auth_dead={'yes' if dead else 'no'}")
    if dead and dead_reason:
        print(f"auth_dead_reason={_redact_for_log(dead_reason)}")
    if tokens is None:
        print("tokens=missing")
        print("ok=no")
        return EXIT_AUTH
    expires_at = tokens.get("expires_at")
    updated_at = tokens.get("updated_at") or tokens.get("created_at") or "unknown"
    age = updated_at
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
    ok = has_both and not dead
    print(f"ok={'yes' if ok else 'no'}")
    print(f"last_write={age}")
    return 0 if ok else EXIT_AUTH


def _fail_auth(exc: Exception) -> int:
    print(AUTH_FAILED_MSG, file=sys.stderr)
    print(_redact_for_log(str(exc)), file=sys.stderr)
    return EXIT_AUTH


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Hardened Whoop OAuth helper for GrokFit"
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="print token age/expiry and dead-token state without secrets",
    )
    parser.add_argument(
        "--health",
        action="store_true",
        help="keepalive check: lightweight GET if access is valid; refresh only if needed",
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
        help="exchange an authorization code for tokens (clears auth_dead)",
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
        for x in (
            args.status,
            args.health,
            args.refresh,
            args.force_refresh,
            args.exchange,
            args.command,
        )
    )
    if modes != 1:
        parser.error(
            "choose exactly one of --status, --health, --refresh, --force-refresh, "
            "--exchange CODE, or get <path>"
        )

    try:
        if args.status:
            return status_report(paths)

        if args.health:
            return health_check(paths)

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
        print(f"whoop.py transient error: {_redact_for_log(str(exc))}", file=sys.stderr)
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
