#!/usr/bin/env python3
"""Unit tests for the hardened Whoop OAuth helper.

Covers live failure modes from live refresh.log evidence (Dec 17-22, 2026):
RemoteDisconnected / IncompleteRead on token POSTs and API GETs, single-use
refresh-token loss, HTTP 400 dead-token hammering, lock contention, and
unnecessary refresh avoidance. No real tokens or network.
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

# Import the helper next to this test file.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import whoop  # noqa: E402


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


class WhoopHelperTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.base = Path(self._tmpdir.name)
        self.paths = whoop._paths(self.base)
        whoop._ensure_dir(self.base)
        _write_json(
            self.paths["client"],
            {
                "client_id": "test-client-id",
                "client_secret": "test-client-secret",
                "redirect_uri": "https://example.com/whoop-callback",
            },
        )
        now = 1_700_000_000.0
        self.now = now
        self.tokens = {
            "access_token": "access-old",
            "refresh_token": "refresh-old",
            "expires_in": 3600,
            "expires_at": int(now + 3600),
            "token_type": "bearer",
            "updated_at": "2026-12-17T00:00:00Z",
            "created_at": "2026-12-17T00:00:00Z",
        }
        _write_json(self.paths["tokens"], self.tokens)
        self._time_patch = mock.patch.object(whoop, "_now", side_effect=lambda: self.now)
        self._time_patch.start()

    def tearDown(self) -> None:
        self._time_patch.stop()
        self._tmpdir.cleanup()

    def _read_tokens(self) -> dict:
        return json.loads(self.paths["tokens"].read_text(encoding="utf-8"))

    def _read_log(self) -> str:
        if not self.paths["log"].is_file():
            return ""
        return self.paths["log"].read_text(encoding="utf-8")


class TestTransportAndRefresh(WhoopHelperTestCase):
    def test_token_post_uses_connection_close_and_buffers_body(self) -> None:
        """Token POSTs must send Connection: close and fully buffer the body."""
        captured: dict = {}

        def fake_request(method, url, *, body=None, headers=None, timeout=None):
            captured["method"] = method
            captured["url"] = url
            captured["headers"] = dict(headers or {})
            captured["timeout"] = timeout
            captured["body"] = body
            return 200, json.dumps(
                {
                    "access_token": "access-new",
                    "refresh_token": "refresh-new",
                    "expires_in": 3600,
                    "token_type": "bearer",
                }
            ).encode("utf-8")

        with mock.patch.object(whoop, "_http_request", side_effect=fake_request):
            with whoop.TokenLock(self.paths):
                # Force near-expiry so refresh runs.
                self.now = float(self.tokens["expires_at"]) - 30
                out = whoop.refresh_tokens(self.paths, force=False)

        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["headers"].get("Connection"), "close")
        self.assertGreaterEqual(captured["timeout"], 45)
        self.assertEqual(out["refresh_token"], "refresh-new")
        self.assertEqual(self._read_tokens()["refresh_token"], "refresh-new")

    def test_remote_disconnected_on_refresh_marks_dead_no_retry(self) -> None:
        """Mid-refresh RemoteDisconnected must not replay the same refresh token."""
        calls = {"n": 0}

        def boom(method, url, *, body=None, headers=None, timeout=None):
            calls["n"] += 1
            # Real _http_request wraps this; simulate the wrapped form too.
            raise whoop.TransientError(
                "RemoteDisconnected: Remote end closed connection without response"
            )

        self.now = float(self.tokens["expires_at"]) - 30
        with mock.patch.object(whoop, "_http_request", side_effect=boom):
            with whoop.TokenLock(self.paths):
                with self.assertRaises(whoop.AuthFailed):
                    whoop.refresh_tokens(self.paths, force=True)

        self.assertEqual(calls["n"], 1)
        self.assertTrue(whoop._is_auth_dead(self.paths))
        # Disk still has the old refresh token; helper must refuse to burn it again.
        self.assertEqual(self._read_tokens()["refresh_token"], "refresh-old")

        with mock.patch.object(whoop, "_http_request", side_effect=boom) as m:
            with whoop.TokenLock(self.paths):
                with self.assertRaises(whoop.AuthFailed) as ctx:
                    whoop.refresh_tokens(self.paths, force=True)
        m.assert_not_called()
        self.assertIn("dead", str(ctx.exception).lower())
        log = self._read_log()
        self.assertIn("MID-DROP", log)
        self.assertNotIn("refresh-old", log)
        self.assertNotIn("test-client-secret", log)

    def test_incomplete_read_on_get_retries_then_raises_transient(self) -> None:
        attempts = {"n": 0}

        def flaky_get(method, url, *, body=None, headers=None, timeout=None):
            attempts["n"] += 1
            raise whoop.TransientError("IncompleteRead: IncompleteRead(0 bytes read)")

        # Access still valid: refresh skipped; GET should retry.
        with mock.patch.object(whoop, "_http_request", side_effect=flaky_get):
            with self.assertRaises(whoop.TransientError):
                whoop.api_get(self.paths, "/v2/recovery", {"limit": "1"})

        self.assertEqual(attempts["n"], whoop.GET_ATTEMPTS)
        log = self._read_log()
        self.assertIn("GET transient", log)
        self.assertNotIn("access-old", log)

    def test_http_400_marks_dead_and_stops_hammering(self) -> None:
        posts = {"n": 0}

        def bad_token(method, url, *, body=None, headers=None, timeout=None):
            posts["n"] += 1
            err = whoop.AuthFailed(
                'token HTTP 400: {"error":"invalid_request","error_description":"bad"}'
            )
            raise err

        # Simulate prior mid-drop leaving a dead refresh token on disk.
        self.now = float(self.tokens["expires_at"]) - 30
        with mock.patch.object(whoop, "_http_request", side_effect=bad_token):
            # First call goes to network and marks dead.
            with whoop.TokenLock(self.paths):
                # Bypass dead short-circuit for the first attempt by ensuring clean state.
                whoop._clear_auth_dead(self.paths)
                with self.assertRaises(whoop.AuthFailed):
                    # Force _post_token path via force refresh; mock raises AuthFailed
                    # from our wrapper: call refresh which posts.
                    with mock.patch.object(
                        whoop,
                        "_post_token",
                        side_effect=whoop.AuthFailed(
                            'token HTTP 400: {"error":"invalid_request"}'
                        ),
                    ):
                        whoop.refresh_tokens(self.paths, force=True)

        self.assertTrue(whoop._is_auth_dead(self.paths))

        with mock.patch.object(whoop, "_post_token") as post:
            with whoop.TokenLock(self.paths):
                with self.assertRaises(whoop.AuthFailed):
                    whoop.refresh_tokens(self.paths, force=True)
            post.assert_not_called()

    def test_refresh_skipped_when_access_still_valid(self) -> None:
        with mock.patch.object(whoop, "_post_token") as post:
            with whoop.TokenLock(self.paths):
                out = whoop.refresh_tokens(self.paths, force=False)
        post.assert_not_called()
        self.assertEqual(out["access_token"], "access-old")
        self.assertIn("refresh skipped", self._read_log())

    def test_health_uses_get_when_access_valid_no_refresh(self) -> None:
        """Keepalive health check must not rotate a still-valid access token."""

        def ok_get(method, url, *, body=None, headers=None, timeout=None):
            self.assertEqual(method, "GET")
            self.assertEqual(headers.get("Connection"), "close")
            return 200, b'{"user_id":1}'

        with mock.patch.object(whoop, "_http_request", side_effect=ok_get) as req:
            with mock.patch.object(whoop, "_post_token") as post:
                code = whoop.health_check(self.paths)
        self.assertEqual(code, 0)
        post.assert_not_called()
        self.assertTrue(any(c.args[0] == "GET" for c in req.call_args_list))

    def test_health_refreshes_only_when_access_near_expiry(self) -> None:
        self.now = float(self.tokens["expires_at"]) - 30
        sequence = {"n": 0}

        def handler(method, url, *, body=None, headers=None, timeout=None):
            sequence["n"] += 1
            if method == "POST":
                return 200, json.dumps(
                    {
                        "access_token": "access-new",
                        "refresh_token": "refresh-new",
                        "expires_in": 3600,
                        "token_type": "bearer",
                    }
                ).encode("utf-8")
            return 200, b'{"user_id":1}'

        with mock.patch.object(whoop, "_http_request", side_effect=handler):
            code = whoop.health_check(self.paths)
        self.assertEqual(code, 0)
        self.assertEqual(self._read_tokens()["refresh_token"], "refresh-new")
        self.assertGreaterEqual(sequence["n"], 2)

    def test_secret_free_logging_on_http_errors(self) -> None:
        def bad(method, url, *, body=None, headers=None, timeout=None):
            raise whoop.AuthFailed(
                'token HTTP 400: {"error":"invalid_request","hint":"x"}'
            )

        # Drive through _post_token logging path.
        with mock.patch.object(
            whoop,
            "_http_request",
            side_effect=lambda *a, **k: (_ for _ in ()).throw(
                whoop._HttpStatusError(
                    400,
                    b'{"error":"invalid_request","access_token":"LEAK","refresh_token":"LEAK2"}',
                )
            ),
        ):
            with self.assertRaises(whoop.AuthFailed):
                whoop._post_token(
                    {
                        "grant_type": "refresh_token",
                        "refresh_token": "refresh-old",
                        "client_id": "test-client-id",
                        "client_secret": "test-client-secret",
                        "scope": "offline",
                    }
                )

        # Log via refresh path so the helper records status/body clues.
        whoop._clear_auth_dead(self.paths)
        self.now = float(self.tokens["expires_at"]) - 30
        with mock.patch.object(
            whoop,
            "_http_request",
            side_effect=lambda *a, **k: (_ for _ in ()).throw(
                whoop._HttpStatusError(
                    400,
                    b'{"error":"invalid_request","access_token":"LEAK","refresh_token":"LEAK2"}',
                )
            ),
        ):
            with whoop.TokenLock(self.paths):
                with self.assertRaises(whoop.AuthFailed):
                    whoop.refresh_tokens(self.paths, force=True)

        log = self._read_log()
        self.assertIn("400", log)
        self.assertIn("invalid_request", log)
        self.assertNotIn("LEAK", log)
        self.assertNotIn("refresh-old", log)
        self.assertNotIn("test-client-secret", log)


class TestLockAndLegacy(WhoopHelperTestCase):
    def test_lock_serializes_concurrent_refresh(self) -> None:
        order: list[str] = []
        barrier = threading.Barrier(2)
        results: list[str] = []

        def worker(name: str) -> None:
            barrier.wait(timeout=5)
            with whoop.TokenLock(self.paths):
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
        # Exclusive: enter/exit pairs must nest, not interleave.
        self.assertIn(order, (["a-enter", "a-exit", "b-enter", "b-exit"],
                              ["b-enter", "b-exit", "a-enter", "a-exit"]))

    def test_legacy_whoop_dir_detection(self) -> None:
        """Older ~/.whoop layout (app.json) should be usable via resolve_whoop_dir."""
        legacy = self.base / "legacy_whoop"
        legacy.mkdir()
        _write_json(
            legacy / "app.json",
            {
                "client_id": "legacy-id",
                "client_secret": "legacy-secret",
                "redirect_uri": "https://example.com/cb",
            },
        )
        _write_json(
            legacy / "tokens.json",
            {
                "access_token": "a",
                "refresh_token": "r",
                "expires_in": 3600,
                "obtained_at": int(self.now),
            },
        )
        modern = self.base / "modern"
        # No modern client yet → legacy wins when offered.
        resolved = whoop.resolve_whoop_dir(
            env_dir=None,
            modern_dir=modern,
            legacy_dir=legacy,
        )
        self.assertEqual(resolved, legacy)

        paths = whoop._paths(resolved)
        client = whoop._require_client(paths)
        self.assertEqual(client["client_id"], "legacy-id")

        tokens = whoop._read_tokens(paths)
        assert tokens is not None
        normalized = whoop._normalize_on_disk_tokens(tokens)
        self.assertIn("expires_at", normalized)
        self.assertEqual(normalized["expires_at"], int(self.now) + 3600)

    def test_exchange_clears_dead_state(self) -> None:
        whoop._mark_auth_dead(self.paths, "test dead")
        self.assertTrue(whoop._is_auth_dead(self.paths))

        def ok_exchange(method, url, *, body=None, headers=None, timeout=None):
            return 200, json.dumps(
                {
                    "access_token": "access-ex",
                    "refresh_token": "refresh-ex",
                    "expires_in": 3600,
                    "token_type": "bearer",
                }
            ).encode("utf-8")

        with mock.patch.object(whoop, "_http_request", side_effect=ok_exchange):
            with whoop.TokenLock(self.paths):
                whoop.exchange_code(self.paths, "auth-code-xyz")
        self.assertFalse(whoop._is_auth_dead(self.paths))
        self.assertEqual(self._read_tokens()["refresh_token"], "refresh-ex")

    def test_status_reports_dead_without_secrets(self) -> None:
        whoop._mark_auth_dead(self.paths, "refresh interrupted")
        buf = []
        with mock.patch("builtins.print", side_effect=lambda *a, **k: buf.append(" ".join(str(x) for x in a))):
            code = whoop.status_report(self.paths)
        text = "\n".join(buf)
        self.assertEqual(code, whoop.EXIT_AUTH)
        self.assertIn("auth_dead=yes", text)
        self.assertNotIn("refresh-old", text)
        self.assertNotIn("access-old", text)


class TestRedaction(unittest.TestCase):
    def test_redact_secrets_in_bodies(self) -> None:
        raw = (
            '{"error":"invalid_request","access_token":"abc","refresh_token":"def",'
            '"client_secret":"ghi"}'
        )
        cleaned = whoop._redact_for_log(raw)
        self.assertNotIn("abc", cleaned)
        self.assertNotIn("def", cleaned)
        self.assertNotIn("ghi", cleaned)
        self.assertIn("invalid_request", cleaned)


if __name__ == "__main__":
    unittest.main()
