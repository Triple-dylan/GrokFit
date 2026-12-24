#!/usr/bin/env python3
"""Unit tests for scripts/leaderboard.py (mocked HTTP, no network)."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import urllib.error
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import leaderboard as lb  # noqa: E402


def _http_response(payload: dict, code: int = 200) -> mock.MagicMock:
    body = json.dumps(payload).encode("utf-8")
    resp = mock.MagicMock()
    resp.read.return_value = body
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    resp.status = code
    return resp


class LeaderboardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.state_path = Path(self.tmp.name) / "leaderboard.json"
        self.env = mock.patch.dict(
            "os.environ",
            {
                "GROKFIT_LEADERBOARD_STATE": str(self.state_path),
                "GROKFIT_LEADERBOARD_URL": "https://lb.example",
            },
            clear=False,
        )
        self.env.start()

    def tearDown(self) -> None:
        self.env.stop()
        self.tmp.cleanup()

    def _write_state(self, **extra: object) -> dict:
        state = {
            "handle": "fitbot",
            "goal": "Cut",
            "token": "tok_test",
            "start_date": "2026-01-01",
            "url": "https://lb.example",
        }
        state.update(extra)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(state) + "\n", encoding="utf-8")
        return state

    def test_challenge_day_labels(self) -> None:
        start = date(2026, 1, 1)
        self.assertEqual(lb.challenge_day(start, date(2026, 1, 1)), 1)
        self.assertEqual(lb.challenge_day(start, date(2026, 1, 30)), 30)
        self.assertEqual(lb.challenge_day(start, date(2026, 1, 31)), 31)
        self.assertEqual(lb.challenge_day(start, date(2026, 2, 1)), 32)
        self.assertEqual(lb.format_day_label(15), "Day 15/30")
        self.assertEqual(lb.format_day_label(31), "Day 31 Completionist")
        self.assertEqual(lb.format_day_label(32), "ready for new cycle")

    def test_register_saves_state(self) -> None:
        resp = {
            "token": "tok_abc",
            "start_date": "2026-03-01",
        }
        with mock.patch("urllib.request.urlopen", return_value=_http_response(resp)) as urlopen:
            code = lb.main(
                [
                    "register",
                    "--handle",
                    "@FitBot",
                    "--goal",
                    "Recomp",
                    "--wearable",
                    "whoop",
                    "--url",
                    "https://lb.example",
                ]
            )
        self.assertEqual(code, 0)
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(state["handle"], "FitBot")
        self.assertEqual(state["goal"], "Recomp")
        self.assertEqual(state["token"], "tok_abc")
        self.assertEqual(state["start_date"], "2026-03-01")
        self.assertEqual(state["url"], "https://lb.example")
        self.assertEqual(state["wearable"], "whoop")
        req = urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://lb.example/api/register")
        self.assertEqual(req.get_method(), "POST")

    def test_submit_sends_bearer_and_body(self) -> None:
        self._write_state()
        with mock.patch(
            "urllib.request.urlopen",
            return_value=_http_response({"day": 3, "streak": 3}),
        ) as urlopen:
            code = lb.main(
                [
                    "submit",
                    "--date",
                    "2026-01-03",
                    "--status",
                    "pass",
                    "--weight-delta-lb",
                    "-1.5",
                    "--workouts-count",
                    "4",
                    "--note",
                    "solid week",
                ]
            )
        self.assertEqual(code, 0)
        req = urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://lb.example/api/submit")
        self.assertEqual(req.get_header("Authorization"), "Bearer tok_test")
        body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(body["date"], "2026-01-03")
        self.assertEqual(body["status"], "pass")
        self.assertEqual(body["weight_delta_lb"], -1.5)
        self.assertEqual(body["workouts_count"], 4)
        self.assertEqual(body["note"], "solid week")

    def test_reset_updates_start_date(self) -> None:
        self._write_state()
        with mock.patch(
            "urllib.request.urlopen",
            return_value=_http_response({"start_date": "2026-02-01"}),
        ) as urlopen:
            code = lb.main(["reset"])
        self.assertEqual(code, 0)
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(state["start_date"], "2026-02-01")
        req = urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://lb.example/api/reset")
        body = json.loads(req.data.decode("utf-8"))
        self.assertTrue(body["start_new_cycle"])
        self.assertEqual(req.get_header("Authorization"), "Bearer tok_test")

    def test_status_prints_day_streak_rank_url(self) -> None:
        self._write_state(start_date="2026-01-01")
        resp = {
            "start_date": "2026-01-01",
            "day": 31,
            "streak": 28,
            "rank": 4,
        }
        buf = io.StringIO()
        with mock.patch("urllib.request.urlopen", return_value=_http_response(resp)):
            with mock.patch("sys.stdout", buf):
                code = lb.main(["status"])
        self.assertEqual(code, 0)
        out = buf.getvalue()
        self.assertIn("@fitbot", out)
        self.assertIn("Day 31 Completionist", out)
        self.assertIn("streak=28", out)
        self.assertIn("rank=4", out)
        self.assertIn("https://lb.example/u/fitbot", out)

    def test_missing_config_register_without_url(self) -> None:
        env = {
            "GROKFIT_LEADERBOARD_STATE": str(self.state_path),
        }
        err = io.StringIO()
        with mock.patch.dict("os.environ", env, clear=True):
            with mock.patch("sys.stderr", err):
                code = lb.main(["register", "--handle", "x", "--goal", "Cut"])
        self.assertEqual(code, lb.EXIT_CONFIG)
        self.assertIn("missing leaderboard URL", err.getvalue())

    def test_missing_config_submit_without_register(self) -> None:
        err = io.StringIO()
        with mock.patch("sys.stderr", err):
            code = lb.main(
                ["submit", "--date", "2026-01-01", "--status", "pass"]
            )
        self.assertEqual(code, lb.EXIT_CONFIG)
        self.assertIn("not registered", err.getvalue())

    def test_http_error_surface(self) -> None:
        self._write_state()
        err_body = b'{"error":"rate limited"}'
        http_err = urllib.error.HTTPError(
            "https://lb.example/api/submit",
            429,
            "Too Many Requests",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(err_body),
        )
        err = io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=http_err):
            with mock.patch("sys.stderr", err):
                code = lb.main(
                    ["submit", "--date", "2026-01-01", "--status", "miss"]
                )
        self.assertEqual(code, lb.EXIT_HTTP)
        self.assertIn("HTTP 429", err.getvalue())


if __name__ == "__main__":
    unittest.main()
