#!/usr/bin/env python3
"""Hardened Fitbit / Pixel Watch helper for GrokFit (Google Health API v4).

The legacy Fitbit Web API shut down on 2026-11-02. Fitbit and Pixel Watch data
now come through Google's Google Health API
(https://health.googleapis.com/v4/users/me/...). Personal (unverified) Google
OAuth apps stay in Testing mode, and Google expires those refresh tokens every
7 days. This helper tracks refresh-token age, surfaces a day-6 reconnect
warning for evening routines, serializes token work behind an exclusive file
lock, writes tokens atomically with a backup, paginates with nextPageToken,
backs off on 429/503/504, and maps verified fields into GrokFit log.csv columns.

Secrets and tokens live under ~/.grokfit/fitbit/ (never under /workspace).
Client credentials: client.json with client_id, client_secret, redirect_uri.
Tokens: tokens.json with access_token, refresh_token, expires_at (unix), and
refresh_obtained_at (ISO Z; start of the 7-day Testing-mode clock).

Usage:
  fitbit.py --status
  fitbit.py --health
  fitbit.py --check-link
  fitbit.py --refresh
  fitbit.py --force-refresh
  fitbit.py --exchange <code>
  fitbit.py --auth-url
  fitbit.py get <api-path> [--filter EXPR] [--page-size N] [--page-token T]
  fitbit.py get-all <data-type> [--filter EXPR] [--page-size N]
  fitbit.py map-day --date YYYY-MM-DD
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
from datetime import datetime, timedelta, timezone
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path
from typing import Any

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
HEALTH_API_BASE = "https://health.googleapis.com/v4"
IDENTITY_PATH = "/users/me/identity"
DEFAULT_DIR = Path.home() / ".grokfit" / "fitbit"
AUTH_FAILED_MSG = "FITBIT AUTH FAILED: re-authorize"
ACCOUNT_NOT_LINKED_MSG = "FITBIT ACCOUNT NOT LINKED: open Google Health app"
EXIT_AUTH = 2
EXIT_USAGE = 1
EXIT_TRANSIENT = 3
EXIT_NOT_LINKED = 4
GET_ATTEMPTS = 4
GET_BACKOFF_SEC = (1.0, 2.0, 4.0, 8.0)
ACCESS_SKEW_SEC = 120  # refresh this many seconds before access expiry
REFRESH_TOKEN_DAYS = 7
DAY6_WARNING_DAY = 6  # 0-indexed age in whole days: warn when age_days >= 6
SCOPES = (
    "https://www.googleapis.com/auth/googlehealth.sleep.readonly "
    "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly "
    "https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly"
)
# sleep and exercise page_size max is 25; other types allow more.
PAGE_SIZE_CAPS = {
    "sleep": 25,
    "exercise": 25,
}
DEFAULT_PAGE_SIZE = 100
LOG_COLUMNS = (
    "sleep_hours",
    "steps",
    "session_done",
    "zone2_min",
    "rhr_bpm",
    "hrv_ms",
    "recovery_pct",
)


class AuthFailed(Exception):
    """Refresh or exchange returned HTTP 400/401; tokens are dead or expired."""


class AccountNotLinked(Exception):
    """Google Health profile is not linked (ACCOUNT_NOT_LINKED)."""


class TransientError(Exception):
    """Network drop or rate limit that is safe to retry on a read-only GET."""


def _now() -> float:
    return time.time()


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_z(value: str) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _dir() -> Path:
    raw = os.environ.get("GROKFIT_FITBIT_DIR")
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
        print(f"fitbit.py: could not write refresh.log: {exc}", file=sys.stderr)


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


def refresh_age_info(tokens: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    """Compute Testing-mode refresh-token age from refresh_obtained_at/created_at.

    Returns keys: age_days (int|None), remaining_days (float|None),
    expired (bool), day6_warning (bool), refresh_obtained_at (str|None).
    """
    now_f = _now() if now is None else float(now)
    obtained_raw = (
        tokens.get("refresh_obtained_at")
        or tokens.get("created_at")
        or tokens.get("updated_at")
    )
    obtained = _parse_iso_z(str(obtained_raw)) if obtained_raw else None
    if obtained is None:
        return {
            "age_days": None,
            "remaining_days": None,
            "expired": False,
            "day6_warning": False,
            "refresh_obtained_at": None,
        }
    age_sec = max(0.0, now_f - obtained.timestamp())
    age_days = int(age_sec // 86400)
    remaining = REFRESH_TOKEN_DAYS - (age_sec / 86400.0)
    expired = remaining <= 0
    day6_warning = (not expired) and age_days >= DAY6_WARNING_DAY
    return {
        "age_days": age_days,
        "remaining_days": round(remaining, 3),
        "expired": expired,
        "day6_warning": day6_warning,
        "refresh_obtained_at": obtained.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _post_token(body: dict[str, str]) -> dict[str, Any]:
    data = urllib.parse.urlencode(body).encode("utf-8")
    req = urllib.request.Request(
        GOOGLE_TOKEN_URL,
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
    resp: dict[str, Any],
    previous: dict[str, Any] | None = None,
    *,
    new_refresh_clock: bool = False,
) -> dict[str, Any]:
    access = resp.get("access_token")
    refresh = resp.get("refresh_token")
    if not access:
        raise AuthFailed("token response missing access_token")
    if not refresh:
        if previous and previous.get("refresh_token"):
            refresh = previous["refresh_token"]
        else:
            raise AuthFailed("token response missing refresh_token")
    expires_in = int(resp.get("expires_in") or 3600)
    now_iso = _iso_now()
    out: dict[str, Any] = {
        "access_token": access,
        "refresh_token": refresh,
        "expires_in": expires_in,
        "expires_at": int(_now()) + expires_in,
        "token_type": resp.get("token_type") or "Bearer",
        "updated_at": now_iso,
        "scope": resp.get("scope") or (previous or {}).get("scope") or SCOPES,
    }
    # Testing-mode 7-day clock starts at authorization-code exchange, or when
    # Google rotates the refresh token string. Ordinary access refreshes keep
    # the previous refresh_obtained_at.
    prev_refresh = (previous or {}).get("refresh_token")
    rotated = bool(prev_refresh) and str(refresh) != str(prev_refresh)
    if new_refresh_clock or rotated or not (previous and previous.get("refresh_obtained_at")):
        out["refresh_obtained_at"] = now_iso
    else:
        out["refresh_obtained_at"] = previous["refresh_obtained_at"]
    if previous and previous.get("created_at"):
        out["created_at"] = previous["created_at"]
    else:
        out["created_at"] = out["refresh_obtained_at"]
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
    """Refresh under the caller's lock. Single-flight; never parallel."""
    client = _require_client(paths)
    tokens = _read_tokens(paths)
    if tokens is None:
        raise AuthFailed("no tokens.json; run --exchange <code> first")

    age = refresh_age_info(tokens)
    if age["expired"]:
        raise AuthFailed(
            "Testing-mode refresh token older than 7 days; re-authorize"
        )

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
            }
        )
    except AuthFailed as exc:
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
        latest = _read_tokens(paths)
        if (
            latest
            and latest.get("refresh_token")
            and latest.get("refresh_token") != refresh_token
            and _access_still_valid(latest)
        ):
            _log(
                paths,
                "refresh dropped but another process saved a newer token; using it",
            )
            return latest
        _log(paths, f"refresh TRANSIENT: {exc}")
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
    new_tokens = _normalize_token_response(
        resp, previous=previous, new_refresh_clock=True
    )
    _atomic_write_tokens(paths, new_tokens)
    _log(paths, "exchange ok: tokens.json updated; 7-day Testing clock started")
    return new_tokens


def build_auth_url(client: dict[str, str], state: str) -> str:
    params = {
        "client_id": client["client_id"],
        "redirect_uri": client["redirect_uri"],
        "response_type": "code",
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "scope": SCOPES,
        "state": state,
    }
    return GOOGLE_AUTH_URL + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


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


def _error_reason(body: bytes) -> str:
    try:
        payload = json.loads(body.decode("utf-8", errors="replace"))
    except Exception:
        return ""
    err = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(err, dict):
        return ""
    details = err.get("details") or []
    if isinstance(details, list):
        for item in details:
            if isinstance(item, dict) and item.get("reason"):
                return str(item["reason"])
    return str(err.get("status") or "")


def api_get(paths: dict[str, Path], path: str, params: dict[str, str]) -> str:
    """GET an API path. Token work stays under the exclusive lock."""
    if not path.startswith("/"):
        path = "/" + path
    # Drop empty params; keep filter/pageToken/pageSize as provided.
    clean = {k: v for k, v in params.items() if v not in (None, "")}
    query = urllib.parse.urlencode(clean, quote_via=urllib.parse.quote)
    url = HEALTH_API_BASE + path + (("?" + query) if query else "")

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

        if status == 400 and _error_reason(body) == "ACCOUNT_NOT_LINKED":
            raise AccountNotLinked(ACCOUNT_NOT_LINKED_MSG)

        if status in (400, 401):
            raise AuthFailed(f"GET HTTP {status}: {body[:300]!r}")

        if status in (429, 503, 504) or status >= 500:
            last_err = TransientError(f"GET HTTP {status}")
            _log(paths, f"GET backoff attempt={attempt + 1}: HTTP {status}")
            if attempt + 1 < GET_ATTEMPTS:
                time.sleep(GET_BACKOFF_SEC[min(attempt, len(GET_BACKOFF_SEC) - 1)])
                continue
            raise last_err

        if status >= 400:
            raise RuntimeError(f"GET HTTP {status}: {body[:300]!r}")

        return body.decode("utf-8")

    assert last_err is not None
    raise last_err


def page_size_for(data_type: str, requested: int | None = None) -> int:
    cap = PAGE_SIZE_CAPS.get(data_type, 10000)
    size = DEFAULT_PAGE_SIZE if requested is None else int(requested)
    if size < 1:
        size = 1
    return min(size, cap)


def list_data_points(
    paths: dict[str, Path],
    data_type: str,
    *,
    filter_expr: str = "",
    page_size: int | None = None,
    page_token: str = "",
) -> dict[str, Any]:
    """One page of dataPoints for a data type."""
    size = page_size_for(data_type, page_size)
    path = f"/users/me/dataTypes/{data_type}/dataPoints"
    params = {
        "pageSize": str(size),
        "pageToken": page_token or "",
        "filter": filter_expr or "",
    }
    raw = api_get(paths, path, params)
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise RuntimeError("dataPoints response must be a JSON object")
    return payload


def list_all_data_points(
    paths: dict[str, Path],
    data_type: str,
    *,
    filter_expr: str = "",
    page_size: int | None = None,
    max_pages: int = 50,
) -> list[dict[str, Any]]:
    """Follow nextPageToken until exhausted (or max_pages)."""
    points: list[dict[str, Any]] = []
    token = ""
    for _ in range(max_pages):
        page = list_data_points(
            paths,
            data_type,
            filter_expr=filter_expr,
            page_size=page_size,
            page_token=token,
        )
        batch = page.get("dataPoints") or []
        if isinstance(batch, list):
            for item in batch:
                if isinstance(item, dict):
                    points.append(item)
        next_token = page.get("nextPageToken") or ""
        if not next_token:
            break
        token = str(next_token)
    return points


def check_link(paths: dict[str, Path]) -> dict[str, Any]:
    """GET /users/me/identity. Raises AccountNotLinked on ACCOUNT_NOT_LINKED."""
    raw = api_get(paths, IDENTITY_PATH, {})
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise RuntimeError("identity response must be a JSON object")
    return payload


def _parse_duration_seconds(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("s"):
        text = text[:-1]
    try:
        return float(text)
    except ValueError:
        return None


def _date_dict_to_str(date_obj: Any) -> str | None:
    if not isinstance(date_obj, dict):
        return None
    try:
        y = int(date_obj["year"])
        m = int(date_obj["month"])
        d = int(date_obj["day"])
    except (KeyError, TypeError, ValueError):
        return None
    return f"{y:04d}-{m:02d}-{d:02d}"


def _civil_end_date(sleep_obj: dict[str, Any]) -> str | None:
    interval = sleep_obj.get("interval") or {}
    civil = interval.get("civilEndTime") or {}
    date = civil.get("date")
    return _date_dict_to_str(date)


def sleep_hours_from_points(
    points: list[dict[str, Any]], day: str
) -> float | None:
    """Map sleep dataPoints for a wake day to sleep_hours.

    Prefer mainSleep with processed=true; skip naps. Uses summary.minutesAsleep.
    Leave blank when no scored main sleep exists.
    """
    candidates: list[tuple[int, float]] = []
    for point in points:
        sleep = point.get("sleep") if isinstance(point, dict) else None
        if not isinstance(sleep, dict):
            continue
        meta = sleep.get("metadata") or {}
        if meta.get("nap") is True:
            continue
        if meta.get("processed") is False:
            continue
        end_day = _civil_end_date(sleep)
        if end_day and end_day != day:
            continue
        if not end_day:
            # Defensive: if civil end date is missing, skip rather than guess.
            continue
        summary = sleep.get("summary") or {}
        minutes_raw = summary.get("minutesAsleep")
        if minutes_raw is None:
            continue
        try:
            minutes = float(minutes_raw)
        except (TypeError, ValueError):
            continue
        if minutes <= 0:
            continue
        rank = 2 if meta.get("mainSleep") is True else 1
        candidates.append((rank, minutes / 60.0))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return round(candidates[0][1], 2)


def steps_from_points(points: list[dict[str, Any]]) -> int | None:
    total = 0
    found = False
    for point in points:
        steps = point.get("steps") if isinstance(point, dict) else None
        if not isinstance(steps, dict):
            continue
        count = steps.get("count")
        if count is None:
            continue
        try:
            total += int(count)
            found = True
        except (TypeError, ValueError):
            continue
    return total if found else None


def zone2_min_from_exercise(exercise: dict[str, Any]) -> int | None:
    """Zone 2 minutes from metricsSummary.heartRateZoneDurations.moderateTime.

    Leave blank when the field is absent; never estimate from other zones.
    """
    metrics = exercise.get("metricsSummary") or {}
    zones = metrics.get("heartRateZoneDurations") or {}
    moderate = zones.get("moderateTime")
    secs = _parse_duration_seconds(moderate)
    if secs is None:
        return None
    return int(round(secs / 60.0))


def exercises_for_day(
    points: list[dict[str, Any]], day: str
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for point in points:
        exercise = point.get("exercise") if isinstance(point, dict) else None
        if not isinstance(exercise, dict):
            continue
        interval = exercise.get("interval") or {}
        civil = interval.get("civilStartTime") or {}
        start_day = _date_dict_to_str((civil.get("date") if isinstance(civil, dict) else None))
        if start_day != day:
            continue
        out.append(exercise)
    return out


def session_and_zone2_from_points(
    points: list[dict[str, Any]], day: str
) -> tuple[str | None, int | None]:
    sessions = exercises_for_day(points, day)
    if not sessions:
        return None, None
    zone_vals: list[int] = []
    for ex in sessions:
        z = zone2_min_from_exercise(ex)
        if z is not None:
            zone_vals.append(z)
    session_done = "yes"
    zone2 = sum(zone_vals) if zone_vals else None
    return session_done, zone2


def rhr_from_points(points: list[dict[str, Any]], day: str) -> int | None:
    """Extract rhr_bpm from daily-resting-heart-rate. Field: beatsPerMinute."""
    for point in points:
        rhr = point.get("dailyRestingHeartRate") if isinstance(point, dict) else None
        if not isinstance(rhr, dict):
            # Defensive discovery: some payloads may nest under alternate keys.
            continue
        date_str = _date_dict_to_str(rhr.get("date"))
        if date_str and date_str != day:
            continue
        bpm = rhr.get("beatsPerMinute")
        if bpm is None:
            # Do not guess alternate field names into a number.
            return None
        try:
            return int(float(bpm))
        except (TypeError, ValueError):
            return None
    return None


def hrv_from_points(points: list[dict[str, Any]], day: str) -> float | None:
    for point in points:
        hrv = point.get("dailyHeartRateVariability") if isinstance(point, dict) else None
        if not isinstance(hrv, dict):
            continue
        date_str = _date_dict_to_str(hrv.get("date"))
        if date_str and date_str != day:
            continue
        ms = hrv.get("averageHeartRateVariabilityMilliseconds")
        if ms is None:
            return None
        try:
            return round(float(ms), 1)
        except (TypeError, ValueError):
            return None
    return None


def map_day_metrics(
    *,
    day: str,
    sleep_points: list[dict[str, Any]] | None = None,
    steps_points: list[dict[str, Any]] | None = None,
    exercise_points: list[dict[str, Any]] | None = None,
    rhr_points: list[dict[str, Any]] | None = None,
    hrv_points: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Map Google Health dataPoints into log.csv columns for one day.

    recovery_pct is always blank: Google Health has no verified Whoop/Oura-style
    recovery equivalent for Fitbit/Pixel Watch in this kit.
    Missing fields stay blank; never estimated.
    """
    session_done, zone2 = session_and_zone2_from_points(exercise_points or [], day)
    return {
        "date": day,
        "sleep_hours": sleep_hours_from_points(sleep_points or [], day),
        "steps": steps_from_points(steps_points or []),
        "session_done": session_done,
        "zone2_min": zone2,
        "rhr_bpm": rhr_from_points(rhr_points or [], day),
        "hrv_ms": hrv_from_points(hrv_points or [], day),
        "recovery_pct": None,
    }


def _day_filter(data_type: str, day: str) -> str:
    """Build a one-day AIP-160 filter for a data type."""
    next_day = (
        datetime.strptime(day, "%Y-%m-%d").date() + timedelta(days=1)
    ).isoformat()
    if data_type == "sleep":
        return (
            f'sleep.interval.civil_end_time >= "{day}" AND '
            f'sleep.interval.civil_end_time < "{next_day}"'
        )
    if data_type == "exercise":
        return (
            f'exercise.interval.civil_start_time >= "{day}" AND '
            f'exercise.interval.civil_start_time < "{next_day}"'
        )
    if data_type == "steps":
        return (
            f'steps.interval.civil_start_time >= "{day}" AND '
            f'steps.interval.civil_start_time < "{next_day}"'
        )
    if data_type == "daily-resting-heart-rate":
        return (
            f'daily_resting_heart_rate.date >= "{day}" AND '
            f'daily_resting_heart_rate.date < "{next_day}"'
        )
    if data_type == "daily-heart-rate-variability":
        return (
            f'daily_heart_rate_variability.date >= "{day}" AND '
            f'daily_heart_rate_variability.date < "{next_day}"'
        )
    raise ValueError(f"unsupported data type for day filter: {data_type}")


def pull_day(paths: dict[str, Path], day: str) -> dict[str, Any]:
    """Pull and map one civil day. recovery_pct left blank."""
    sleep_points = list_all_data_points(
        paths, "sleep", filter_expr=_day_filter("sleep", day)
    )
    steps_points = list_all_data_points(
        paths, "steps", filter_expr=_day_filter("steps", day)
    )
    exercise_points = list_all_data_points(
        paths, "exercise", filter_expr=_day_filter("exercise", day)
    )
    rhr_points = list_all_data_points(
        paths,
        "daily-resting-heart-rate",
        filter_expr=_day_filter("daily-resting-heart-rate", day),
    )
    hrv_points = list_all_data_points(
        paths,
        "daily-heart-rate-variability",
        filter_expr=_day_filter("daily-heart-rate-variability", day),
    )
    return map_day_metrics(
        day=day,
        sleep_points=sleep_points,
        steps_points=steps_points,
        exercise_points=exercise_points,
        rhr_points=rhr_points,
        hrv_points=hrv_points,
    )


def status_report(paths: dict[str, Path]) -> int:
    with TokenLock(paths):
        tokens = _read_tokens(paths)
        client_ok = paths["client"].is_file()
    print(f"fitbit_dir={paths['dir']}")
    print(f"client_json={'yes' if client_ok else 'no'}")
    if tokens is None:
        print("tokens=missing")
        print("ok=no")
        return EXIT_AUTH
    expires_at = tokens.get("expires_at")
    updated_at = tokens.get("updated_at") or tokens.get("created_at") or "unknown"
    remaining = "unknown"
    expired_access = True
    if expires_at is not None:
        try:
            secs = int(float(expires_at) - _now())
            remaining = f"{secs}s"
            expired_access = secs <= 0
        except (TypeError, ValueError):
            remaining = "unknown"
    age = refresh_age_info(tokens)
    has_both = bool(tokens.get("access_token") and tokens.get("refresh_token"))
    ok = has_both and not age["expired"]
    print(f"tokens={'ok' if has_both else 'incomplete'}")
    print(f"updated_at={updated_at}")
    print(f"access_expires_in={remaining}")
    print(f"access_expired={'yes' if expired_access else 'no'}")
    print(f"refresh_obtained_at={age['refresh_obtained_at'] or 'unknown'}")
    print(
        f"refresh_age_days="
        f"{age['age_days'] if age['age_days'] is not None else 'unknown'}"
    )
    print(
        f"refresh_remaining_days="
        f"{age['remaining_days'] if age['remaining_days'] is not None else 'unknown'}"
    )
    print(f"refresh_expired={'yes' if age['expired'] else 'no'}")
    print(f"day6_warning={'yes' if age['day6_warning'] else 'no'}")
    print(f"prev_backup={'yes' if paths['prev'].is_file() else 'no'}")
    print(f"ok={'yes' if ok else 'no'}")
    return 0 if ok else EXIT_AUTH


def health_check(paths: dict[str, Path]) -> int:
    """Refresh if needed, then probe identity. Silent-friendly for keepalive."""
    try:
        with TokenLock(paths):
            refresh_tokens(paths, force=False)
        identity = check_link(paths)
        health_user = identity.get("healthUserId") or "ok"
        print(f"health=ok health_user_id={health_user}")
        return 0
    except AccountNotLinked as exc:
        print(ACCOUNT_NOT_LINKED_MSG, file=sys.stderr)
        print(str(exc), file=sys.stderr)
        return EXIT_NOT_LINKED
    except AuthFailed as exc:
        return _fail_auth(exc)
    except TransientError as exc:
        print(f"fitbit.py transient error: {exc}", file=sys.stderr)
        return EXIT_TRANSIENT


def _fail_auth(exc: Exception) -> int:
    print(AUTH_FAILED_MSG, file=sys.stderr)
    print(str(exc), file=sys.stderr)
    return EXIT_AUTH


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Hardened Fitbit / Pixel Watch helper (Google Health API v4)"
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="print token age/expiry and day-6 warning (no secrets)",
    )
    parser.add_argument(
        "--health",
        action="store_true",
        help="refresh if needed and probe /users/me/identity",
    )
    parser.add_argument(
        "--check-link",
        action="store_true",
        help="GET /users/me/identity; exit 4 on ACCOUNT_NOT_LINKED",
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
        help="exchange an authorization code for tokens (starts 7-day clock)",
    )
    parser.add_argument(
        "--auth-url",
        action="store_true",
        help="print the Google OAuth authorize URL (needs client.json)",
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=["get", "get-all", "map-day"],
        help="get / get-all / map-day",
    )
    parser.add_argument(
        "path",
        nargs="?",
        help="API path (get) or data type (get-all), e.g. sleep",
    )
    parser.add_argument("--filter", dest="filter_expr", help="AIP-160 filter expression")
    parser.add_argument("--page-size", dest="page_size", type=int, help="page size")
    parser.add_argument(
        "--page-token",
        dest="page_token",
        help="pagination nextPageToken from a prior response",
    )
    parser.add_argument("--date", help="YYYY-MM-DD for map-day")
    parser.add_argument(
        "--state",
        default="gf000001",
        help="OAuth state for --auth-url (default gf000001)",
    )
    args = parser.parse_args(argv)

    paths = _paths(_dir())
    modes = sum(
        bool(x)
        for x in (
            args.status,
            args.health,
            args.check_link,
            args.refresh,
            args.force_refresh,
            args.exchange,
            args.auth_url,
            args.command,
        )
    )
    if modes != 1:
        parser.error(
            "choose exactly one of --status, --health, --check-link, --refresh, "
            "--force-refresh, --exchange CODE, --auth-url, get, get-all, or map-day"
        )

    try:
        if args.status:
            return status_report(paths)

        if args.health:
            return health_check(paths)

        if args.auth_url:
            client = _require_client(paths)
            print(build_auth_url(client, args.state))
            return 0

        if args.exchange:
            with TokenLock(paths):
                exchange_code(paths, args.exchange)
            print("ok: tokens saved; 7-day Testing clock started", file=sys.stderr)
            return 0

        if args.refresh or args.force_refresh:
            with TokenLock(paths):
                refresh_tokens(paths, force=bool(args.force_refresh))
            print("ok: refresh complete", file=sys.stderr)
            return 0

        if args.check_link:
            identity = check_link(paths)
            sys.stdout.write(json.dumps(identity, indent=2, sort_keys=True) + "\n")
            return 0

        if args.command == "get":
            if not args.path:
                parser.error("get requires an API path")
            path = args.path
            if not path.startswith("/"):
                # Convenience: bare data type -> dataPoints collection.
                if "/" not in path:
                    path = f"/users/me/dataTypes/{path}/dataPoints"
                else:
                    path = "/" + path
            params = {
                "filter": args.filter_expr or "",
                "pageSize": str(args.page_size) if args.page_size else "",
                "pageToken": args.page_token or "",
            }
            body = api_get(paths, path, params)
            sys.stdout.write(body)
            if not body.endswith("\n"):
                sys.stdout.write("\n")
            return 0

        if args.command == "get-all":
            if not args.path:
                parser.error("get-all requires a data type (e.g. sleep)")
            points = list_all_data_points(
                paths,
                args.path,
                filter_expr=args.filter_expr or "",
                page_size=args.page_size,
            )
            sys.stdout.write(
                json.dumps({"dataPoints": points, "count": len(points)}, indent=2)
                + "\n"
            )
            return 0

        if args.command == "map-day":
            if not args.date:
                parser.error("map-day requires --date YYYY-MM-DD")
            mapped = pull_day(paths, args.date)
            # Emit only log-relevant columns; nulls become empty for clarity.
            out = {k: mapped.get(k) for k in ("date",) + LOG_COLUMNS}
            sys.stdout.write(json.dumps(out, indent=2, sort_keys=True) + "\n")
            return 0

    except AccountNotLinked as exc:
        print(ACCOUNT_NOT_LINKED_MSG, file=sys.stderr)
        print(str(exc), file=sys.stderr)
        return EXIT_NOT_LINKED
    except AuthFailed as exc:
        return _fail_auth(exc)
    except TransientError as exc:
        print(f"fitbit.py transient error: {exc}", file=sys.stderr)
        return EXIT_TRANSIENT
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"fitbit.py: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except KeyboardInterrupt:
        return 130

    parser.error("nothing to do")
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
