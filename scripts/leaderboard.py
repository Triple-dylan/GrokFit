#!/usr/bin/env python3
"""GrokFit 30-Day Challenge leaderboard helper (stdlib only).

Opt-in public leaderboard for the rolling 30-day challenge. Stores local
credentials in data/leaderboard.json (gitignored). Never prints token values.

Usage:
  leaderboard.py register --handle <handle> --goal <Cut|Bulk|Recomp|Endurance|Consistency>
                         [--wearable <name>] [--url <base-url>]
  leaderboard.py submit --date YYYY-MM-DD --status <pass|floor|miss>
                        [--weight-delta-lb <float>] [--workouts-count <int>] [--note <str>]
  leaderboard.py reset
  leaderboard.py status

Base URL resolution (first wins): --url flag, GROKFIT_LEADERBOARD_URL env,
url stored in data/leaderboard.json.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

GOALS = ("Cut", "Bulk", "Recomp", "Endurance", "Consistency")
STATUSES = ("pass", "floor", "miss")
DEFAULT_STATE = Path("data") / "leaderboard.json"
EXIT_OK = 0
EXIT_USAGE = 1
EXIT_HTTP = 2
EXIT_CONFIG = 3


class LeaderboardError(Exception):
    """User-facing failure with an exit code."""

    def __init__(self, message: str, code: int = EXIT_USAGE) -> None:
        super().__init__(message)
        self.code = code


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _state_path() -> Path:
    raw = os.environ.get("GROKFIT_LEADERBOARD_STATE")
    if raw:
        return Path(raw).expanduser()
    return _repo_root() / DEFAULT_STATE


def _load_state(path: Path | None = None) -> dict[str, Any]:
    p = path or _state_path()
    if not p.is_file():
        return {}
    with open(p, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise LeaderboardError(f"{p} must be a JSON object", EXIT_CONFIG)
    return data


def _save_state(state: dict[str, Any], path: Path | None = None) -> None:
    p = path or _state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
        fh.write("\n")
    tmp.replace(p)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def _resolve_url(cli_url: str | None, state: dict[str, Any]) -> str:
    for candidate in (cli_url, os.environ.get("GROKFIT_LEADERBOARD_URL"), state.get("url")):
        if candidate and str(candidate).strip():
            return str(candidate).rstrip("/")
    raise LeaderboardError(
        "missing leaderboard URL: set GROKFIT_LEADERBOARD_URL, pass --url, "
        "or register first so data/leaderboard.json stores it",
        EXIT_CONFIG,
    )


def _require_auth(state: dict[str, Any]) -> tuple[str, str]:
    handle = state.get("handle")
    token = state.get("token")
    if not handle or not token:
        raise LeaderboardError(
            "not registered: run register first (missing handle or token in "
            "data/leaderboard.json)",
            EXIT_CONFIG,
        )
    return str(handle), str(token)


def _http_json(
    method: str,
    url: str,
    *,
    body: dict[str, Any] | None = None,
    token: str | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            if not raw.strip():
                return {}
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise LeaderboardError(
                    f"unexpected response from {url}: expected JSON object",
                    EXIT_HTTP,
                )
            return parsed
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace").strip()
        msg = f"HTTP {exc.code} from {url}"
        if detail:
            msg = f"{msg}: {detail[:300]}"
        raise LeaderboardError(msg, EXIT_HTTP) from exc
    except urllib.error.URLError as exc:
        raise LeaderboardError(f"network error calling {url}: {exc.reason}", EXIT_HTTP) from exc
    except json.JSONDecodeError as exc:
        raise LeaderboardError(f"invalid JSON from {url}: {exc}", EXIT_HTTP) from exc


def _parse_iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise LeaderboardError(f"invalid date {value!r}: use YYYY-MM-DD", EXIT_USAGE) from exc


def _today_utc() -> date:
    return datetime.now(timezone.utc).date()


def challenge_day(start: date, today: date | None = None) -> int:
    """1-based day index from start_date. Day 31 is Completionist day."""
    today = today or _today_utc()
    return (today - start).days + 1


def format_day_label(day: int) -> str:
    if day < 1:
        return "before start (check start_date)"
    if 1 <= day <= 30:
        return f"Day {day}/30"
    if day == 31:
        return "Day 31 Completionist"
    return "ready for new cycle"


def cmd_register(args: argparse.Namespace) -> int:
    state = _load_state()
    base = _resolve_url(args.url, state)
    payload: dict[str, Any] = {
        "handle": args.handle.lstrip("@"),
        "goal": args.goal,
    }
    if args.wearable:
        payload["wearable"] = args.wearable
    resp = _http_json("POST", f"{base}/api/register", body=payload)
    token = resp.get("token") or resp.get("bearer_token") or resp.get("access_token")
    if not token:
        raise LeaderboardError(
            "register succeeded but response had no token field",
            EXIT_HTTP,
        )
    start = resp.get("start_date") or _today_utc().isoformat()
    new_state = {
        "handle": payload["handle"],
        "goal": args.goal,
        "token": token,
        "start_date": start,
        "url": base,
    }
    if args.wearable:
        new_state["wearable"] = args.wearable
    _save_state(new_state)
    profile = f"{base}/u/{new_state['handle']}"
    print(f"registered @{new_state['handle']} ({args.goal})")
    print(f"start_date={start}")
    print(f"profile={profile}")
    return EXIT_OK


def cmd_submit(args: argparse.Namespace) -> int:
    state = _load_state()
    base = _resolve_url(None, state)
    _, token = _require_auth(state)
    _parse_iso_date(args.date)
    if args.status not in STATUSES:
        raise LeaderboardError(
            f"status must be one of: {', '.join(STATUSES)}",
            EXIT_USAGE,
        )
    body: dict[str, Any] = {
        "date": args.date,
        "status": args.status,
    }
    if args.weight_delta_lb is not None:
        body["weight_delta_lb"] = float(args.weight_delta_lb)
    if args.workouts_count is not None:
        body["workouts_count"] = int(args.workouts_count)
    if args.note:
        body["note"] = args.note
    resp = _http_json("POST", f"{base}/api/submit", body=body, token=token)
    day = resp.get("day")
    streak = resp.get("streak")
    parts = [f"submitted {args.date} status={args.status}"]
    if day is not None:
        parts.append(f"day={day}")
    if streak is not None:
        parts.append(f"streak={streak}")
    print(" ".join(parts))
    return EXIT_OK


def cmd_reset(args: argparse.Namespace) -> int:
    del args  # unused; kept for argparse symmetry
    state = _load_state()
    base = _resolve_url(None, state)
    handle, token = _require_auth(state)
    resp = _http_json(
        "POST",
        f"{base}/api/reset",
        body={"start_new_cycle": True, "handle": handle},
        token=token,
    )
    start = resp.get("start_date") or _today_utc().isoformat()
    state["start_date"] = start
    if resp.get("token"):
        state["token"] = resp["token"]
    _save_state(state)
    print(f"reset @{handle}: new start_date={start}")
    return EXIT_OK


def cmd_status(args: argparse.Namespace) -> int:
    del args
    state = _load_state()
    base = _resolve_url(None, state)
    handle, _token = _require_auth(state)
    resp = _http_json("GET", f"{base}/api/u/{handle}")
    start_raw = resp.get("start_date") or state.get("start_date")
    if not start_raw:
        raise LeaderboardError("status response missing start_date", EXIT_HTTP)
    start = _parse_iso_date(str(start_raw))
    if state.get("start_date") != start.isoformat():
        state["start_date"] = start.isoformat()
        _save_state(state)
    day = int(resp["day"]) if resp.get("day") is not None else challenge_day(start)
    streak = resp.get("streak", "?")
    rank = resp.get("rank", "?")
    label = format_day_label(day)
    profile = f"{base}/u/{handle}"
    print(f"@{handle}")
    print(f"day={label}")
    print(f"streak={streak}")
    print(f"rank={rank}")
    print(f"profile={profile}")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="leaderboard.py",
        description="GrokFit 30-Day Challenge leaderboard (opt-in)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    reg = sub.add_parser("register", help="join the public leaderboard")
    reg.add_argument("--handle", required=True, help="public @handle (no personal name)")
    reg.add_argument("--goal", required=True, choices=GOALS)
    reg.add_argument("--wearable", default=None, help="optional device label")
    reg.add_argument("--url", default=None, help="leaderboard base URL")
    reg.set_defaults(func=cmd_register)

    subm = sub.add_parser("submit", help="push today's pass/floor/miss")
    subm.add_argument("--date", required=True, help="YYYY-MM-DD")
    subm.add_argument("--status", required=True, choices=STATUSES)
    subm.add_argument("--weight-delta-lb", type=float, default=None)
    subm.add_argument("--workouts-count", type=int, default=None)
    subm.add_argument("--note", default=None)
    subm.set_defaults(func=cmd_submit)

    rst = sub.add_parser("reset", help="start a fresh 30-day rolling cycle")
    rst.set_defaults(func=cmd_reset)

    st = sub.add_parser("status", help="print day, streak, rank, profile URL")
    st.set_defaults(func=cmd_status)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except LeaderboardError as exc:
        print(f"leaderboard.py: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
