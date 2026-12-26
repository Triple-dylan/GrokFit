#!/usr/bin/env python3
"""Offline unit tests for fitbit.py (no network, no real secrets).

Covers OAuth/refresh locking, 7-day Testing-mode expiry and day-6 warning,
pagination/backoff, ACCOUNT_NOT_LINKED handling, and metric mapping into
log.csv columns.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fitbit as fb  # noqa: E402


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def _date(year: int, month: int, day: int) -> dict:
    return {"year": year, "month": month, "day": day}


class FitbitHelperTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.base = Path(self._tmpdir.name)
        self.paths = fb._paths(self.base)
        fb._ensure_dir(self.base)
        _write_json(
            self.paths["client"],
            {
                "client_id": "test-client-id",
                "client_secret": "test-client-secret",
                "redirect_uri": "http://localhost:8765/callback",
            },
        )
        self.now = 1_700_000_000.0
        self.tokens = {
            "access_token": "access-old",
            "refresh_token": "refresh-old",
            "expires_in": 3600,
            "expires_at": int(self.now + 3600),
            "token_type": "Bearer",
            "updated_at": "2026-12-20T00:00:00Z",
            "created_at": "2026-12-20T00:00:00Z",
            "refresh_obtained_at": "2026-12-20T00:00:00Z",
        }
        _write_json(self.paths["tokens"], self.tokens)
        self._time_patch = mock.patch.object(fb, "_now", side_effect=lambda: self.now)
        self._time_patch.start()

    def tearDown(self) -> None:
        self._time_patch.stop()
        self._tmpdir.cleanup()

    def _read_tokens(self) -> dict:
        return json.loads(self.paths["tokens"].read_text(encoding="utf-8"))


class TestRefreshLockAndAtomic(FitbitHelperTestCase):
    def test_refresh_skipped_when_access_still_valid(self) -> None:
        with mock.patch.object(fb, "_post_token") as post:
            with fb.TokenLock(self.paths):
                out = fb.refresh_tokens(self.paths, force=False)
        post.assert_not_called()
        self.assertEqual(out["access_token"], "access-old")

    def test_force_refresh_writes_atomically_with_backup(self) -> None:
        def ok_post(body: dict) -> dict:
            return {
                "access_token": "access-new",
                "refresh_token": "refresh-old",
                "expires_in": 3600,
                "token_type": "Bearer",
            }

        with mock.patch.object(fb, "_post_token", side_effect=ok_post):
            with fb.TokenLock(self.paths):
                out = fb.refresh_tokens(self.paths, force=True)
        self.assertEqual(out["access_token"], "access-new")
        self.assertTrue(self.paths["prev"].is_file())
        saved = self._read_tokens()
        self.assertEqual(saved["access_token"], "access-new")
        self.assertEqual(saved["refresh_obtained_at"], "2026-12-20T00:00:00Z")
        mode = self.paths["tokens"].stat().st_mode & 0o777
        self.assertEqual(mode, 0o600)

    def test_lock_serializes_concurrent_refresh(self) -> None:
        order: list[str] = []
        barrier = threading.Barrier(2)
        results: list[str] = []

        def worker(name: str) -> None:
            barrier.wait(timeout=5)
            with fb.TokenLock(self.paths):
                order.append(f"{name}-enter")
                time.sleep(0.05)
                order.append(f"{name}-exit")
                results.append(name)

        t1 = threading.Thread(target=worker, args=("a",))
        t2 = threading.Thread(target=worker, args=("b",))
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        self.assertEqual(sorted(results), ["a", "b"])
        self.assertIn(
            order,
            (
                ["a-enter", "a-exit", "b-enter", "b-exit"],
                ["b-enter", "b-exit", "a-enter", "a-exit"],
            ),
        )

    def test_exchange_starts_seven_day_clock(self) -> None:
        def ok_post(body: dict) -> dict:
            self.assertEqual(body["grant_type"], "authorization_code")
            return {
                "access_token": "access-ex",
                "refresh_token": "refresh-ex",
                "expires_in": 3600,
                "token_type": "Bearer",
            }

        with mock.patch.object(fb, "_iso_now", return_value="2026-12-26T08:00:00Z"):
            with mock.patch.object(fb, "_post_token", side_effect=ok_post):
                with fb.TokenLock(self.paths):
                    out = fb.exchange_code(self.paths, "auth-code")
        self.assertEqual(out["refresh_token"], "refresh-ex")
        self.assertEqual(out["refresh_obtained_at"], "2026-12-26T08:00:00Z")

    def test_auth_failed_exit_code(self) -> None:
        with mock.patch.dict(os.environ, {"GROKFIT_FITBIT_DIR": str(self.base)}):
            with mock.patch.object(
                fb, "_post_token", side_effect=fb.AuthFailed("token HTTP 400: dead")
            ):
                code = fb.main(["--force-refresh"])
        self.assertEqual(code, fb.EXIT_AUTH)


class TestSevenDayExpiry(FitbitHelperTestCase):
    def test_day6_warning_and_day7_expired(self) -> None:
        obtained = "2026-12-20T00:00:00Z"
        tokens = {"refresh_obtained_at": obtained}
        # Day 5 (age_days=5): no warning yet.
        day5 = fb._parse_iso_z(obtained).timestamp() + 5 * 86400 + 3600
        info5 = fb.refresh_age_info(tokens, now=day5)
        self.assertEqual(info5["age_days"], 5)
        self.assertFalse(info5["day6_warning"])
        self.assertFalse(info5["expired"])

        # Day 6: warning for evening routine.
        day6 = fb._parse_iso_z(obtained).timestamp() + 6 * 86400 + 3600
        info6 = fb.refresh_age_info(tokens, now=day6)
        self.assertEqual(info6["age_days"], 6)
        self.assertTrue(info6["day6_warning"])
        self.assertFalse(info6["expired"])

        # Day 7+: expired.
        day7 = fb._parse_iso_z(obtained).timestamp() + 7 * 86400 + 1
        info7 = fb.refresh_age_info(tokens, now=day7)
        self.assertTrue(info7["expired"])
        self.assertFalse(info7["day6_warning"])

    def test_refresh_rejects_expired_testing_token(self) -> None:
        self.tokens["refresh_obtained_at"] = "2026-12-01T00:00:00Z"
        _write_json(self.paths["tokens"], self.tokens)
        self.now = fb._parse_iso_z("2026-12-10T00:00:00Z").timestamp()
        with mock.patch.object(fb, "_post_token") as post:
            with fb.TokenLock(self.paths):
                with self.assertRaises(fb.AuthFailed) as ctx:
                    fb.refresh_tokens(self.paths, force=True)
        post.assert_not_called()
        self.assertIn("7 days", str(ctx.exception))

    def test_status_reports_day6_without_secrets(self) -> None:
        self.tokens["refresh_obtained_at"] = "2026-12-20T00:00:00Z"
        _write_json(self.paths["tokens"], self.tokens)
        self.now = fb._parse_iso_z("2026-12-20T00:00:00Z").timestamp() + 6 * 86400 + 100
        buf: list[str] = []
        with mock.patch(
            "builtins.print",
            side_effect=lambda *a, **k: buf.append(" ".join(str(x) for x in a)),
        ):
            code = fb.status_report(self.paths)
        text = "\n".join(buf)
        self.assertEqual(code, 0)
        self.assertIn("day6_warning=yes", text)
        self.assertNotIn("access-old", text)
        self.assertNotIn("refresh-old", text)
        self.assertNotIn("test-client-secret", text)


class TestPaginationBackoffAndLink(FitbitHelperTestCase):
    def test_page_size_caps_sleep_and_exercise(self) -> None:
        self.assertEqual(fb.page_size_for("sleep", 100), 25)
        self.assertEqual(fb.page_size_for("exercise", 50), 25)
        self.assertEqual(fb.page_size_for("steps", 500), 500)

    def test_list_all_follows_next_page_token(self) -> None:
        pages = [
            {
                "dataPoints": [{"steps": {"count": "10"}}],
                "nextPageToken": "page-2",
            },
            {
                "dataPoints": [{"steps": {"count": "20"}}],
                "nextPageToken": "",
            },
        ]
        calls: list[str] = []

        def fake_list(paths, data_type, *, filter_expr="", page_size=None, page_token=""):
            calls.append(page_token or "")
            return pages[len(calls) - 1]

        with mock.patch.object(fb, "list_data_points", side_effect=fake_list):
            points = fb.list_all_data_points(self.paths, "steps")
        self.assertEqual(calls, ["", "page-2"])
        self.assertEqual(len(points), 2)
        self.assertEqual(fb.steps_from_points(points), 30)

    def test_api_get_backoff_on_429(self) -> None:
        sleeps: list[float] = []
        sequence = {"n": 0}

        def flaky_get(url: str, access_token: str):
            sequence["n"] += 1
            if sequence["n"] < 3:
                return 429, b'{"error":"rate"}'
            return 200, b'{"ok":true}'

        with mock.patch.object(fb, "_http_get", side_effect=flaky_get):
            with mock.patch.object(fb, "refresh_tokens", return_value=self.tokens):
                with mock.patch.object(fb, "time") as time_mod:
                    time_mod.sleep.side_effect = lambda s: sleeps.append(s)
                    # Keep TokenLock real; refresh is mocked inside it.
                    body = fb.api_get(self.paths, "/users/me/identity", {})
        self.assertEqual(body, '{"ok":true}')
        self.assertEqual(sequence["n"], 3)
        self.assertEqual(sleeps, [1.0, 2.0])

    def test_account_not_linked_exit(self) -> None:
        err = (
            b'{"error":{"code":400,"status":"FAILED_PRECONDITION","details":'
            b'[{"reason":"ACCOUNT_NOT_LINKED"}]}}'
        )

        def linked_get(url: str, access_token: str):
            return 400, err

        with mock.patch.object(fb, "_http_get", side_effect=linked_get):
            with mock.patch.object(fb, "refresh_tokens", return_value=self.tokens):
                with self.assertRaises(fb.AccountNotLinked):
                    fb.check_link(self.paths)

        with mock.patch.dict(os.environ, {"GROKFIT_FITBIT_DIR": str(self.base)}):
            with mock.patch.object(fb, "check_link", side_effect=fb.AccountNotLinked("x")):
                with mock.patch.object(fb, "refresh_tokens", return_value=self.tokens):
                    code = fb.main(["--check-link"])
        self.assertEqual(code, fb.EXIT_NOT_LINKED)


class TestMetricMapping(unittest.TestCase):
    def test_map_day_metrics_into_log_columns(self) -> None:
        day = "2026-12-25"
        sleep_points = [
            {
                "sleep": {
                    "interval": {
                        "civilEndTime": {"date": _date(2026, 12, 25)},
                    },
                    "metadata": {
                        "processed": True,
                        "mainSleep": True,
                        "nap": False,
                    },
                    "summary": {"minutesAsleep": "420"},
                }
            },
            {
                "sleep": {
                    "interval": {
                        "civilEndTime": {"date": _date(2026, 12, 25)},
                    },
                    "metadata": {"processed": True, "nap": True, "mainSleep": False},
                    "summary": {"minutesAsleep": "30"},
                }
            },
        ]
        steps_points = [
            {"steps": {"count": "4000"}},
            {"steps": {"count": "3500"}},
        ]
        exercise_points = [
            {
                "exercise": {
                    "interval": {
                        "civilStartTime": {"date": _date(2026, 12, 25)},
                    },
                    "exerciseType": "WALKING",
                    "displayName": "Walking",
                    "metricsSummary": {
                        "heartRateZoneDurations": {"moderateTime": "1200s"},
                    },
                }
            }
        ]
        rhr_points = [
            {
                "dailyRestingHeartRate": {
                    "date": _date(2026, 12, 25),
                    "beatsPerMinute": "54",
                }
            }
        ]
        hrv_points = [
            {
                "dailyHeartRateVariability": {
                    "date": _date(2026, 12, 25),
                    "averageHeartRateVariabilityMilliseconds": 62.4,
                }
            }
        ]
        mapped = fb.map_day_metrics(
            day=day,
            sleep_points=sleep_points,
            steps_points=steps_points,
            exercise_points=exercise_points,
            rhr_points=rhr_points,
            hrv_points=hrv_points,
        )
        self.assertEqual(mapped["sleep_hours"], 7.0)
        self.assertEqual(mapped["steps"], 7500)
        self.assertEqual(mapped["session_done"], "yes")
        self.assertEqual(mapped["zone2_min"], 20)
        self.assertEqual(mapped["rhr_bpm"], 54)
        self.assertEqual(mapped["hrv_ms"], 62.4)
        self.assertIsNone(mapped["recovery_pct"])

    def test_rhr_blank_when_field_missing(self) -> None:
        points = [
            {
                "dailyRestingHeartRate": {
                    "date": _date(2026, 12, 25),
                    # beatsPerMinute intentionally absent
                }
            }
        ]
        self.assertIsNone(fb.rhr_from_points(points, "2026-12-25"))

    def test_unprocessed_sleep_skipped(self) -> None:
        points = [
            {
                "sleep": {
                    "interval": {
                        "civilEndTime": {"date": _date(2026, 12, 25)},
                    },
                    "metadata": {
                        "processed": False,
                        "mainSleep": True,
                        "nap": False,
                    },
                    "summary": {"minutesAsleep": "400"},
                }
            }
        ]
        self.assertIsNone(fb.sleep_hours_from_points(points, "2026-12-25"))

    def test_zone2_blank_without_moderate_time(self) -> None:
        ex = {
            "metricsSummary": {
                "heartRateZoneDurations": {"vigorousTime": "600s"},
            }
        }
        self.assertIsNone(fb.zone2_min_from_exercise(ex))


if __name__ == "__main__":
    unittest.main()
