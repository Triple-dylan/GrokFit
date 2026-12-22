"""Offline tests for skills/wearables/devices/whoop.py.

Every HTTP call is replaced with a fake, so these tests never touch the network
and never need real Whoop keys.
"""

import contextlib
import importlib.util
import io
import json
import os
import stat
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
from http.client import RemoteDisconnected
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "whoop", ROOT / "skills" / "wearables" / "devices" / "whoop.py"
)
whoop = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(whoop)

CLIENT = {
    "client_id": "test-client",
    "client_secret": "test-secret",
    "redirect_uri": "https://example.com/whoop-callback",
}


class FakeResponse:
    def __init__(self, body, code=200):
        self._body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self._code = code

    def read(self):
        return self._body

    def getcode(self):
        return self._code

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(code, body=b'{"error":"invalid_grant"}'):
    return urllib.error.HTTPError(
        "https://api.prod.whoop.com", code, "error", {}, io.BytesIO(body)
    )


class WhoopTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name) / "whoop"
        env = mock.patch.dict(os.environ, {"GROKFIT_WHOOP_DIR": str(self.base)})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self._tmp.cleanup)
        self.paths = whoop._paths(self.base)
        whoop._ensure_dir(self.base)
        self.paths["client"].write_text(json.dumps(CLIENT))
        self.requests = []
        sleep = mock.patch.object(whoop.time, "sleep", lambda *_: None)
        sleep.start()
        self.addCleanup(sleep.stop)

    def save_tokens(self, access="old-access", refresh="old-refresh", expires_in=3600):
        tokens = {
            "access_token": access,
            "refresh_token": refresh,
            "expires_at": int(time.time()) + expires_in,
            "created_at": "2026-01-01T00:00:00Z",
        }
        self.paths["tokens"].write_text(json.dumps(tokens))
        return tokens

    def tokens(self):
        return json.loads(self.paths["tokens"].read_text())

    def fake_urlopen(self, *responses):
        """Return each response (or raise each exception) in order."""
        queue = list(responses)

        def _urlopen(req, timeout=None):
            self.requests.append(req)
            item = queue.pop(0)
            if callable(item) and not isinstance(item, FakeResponse):
                item = item()
            if isinstance(item, BaseException):
                raise item
            return item

        return mock.patch.object(whoop.urllib.request, "urlopen", _urlopen)

    def form(self, req):
        return dict(urllib.parse.parse_qsl(req.data.decode()))

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = whoop.main(list(argv))
        return code, out.getvalue(), err.getvalue()


class ExchangeTests(WhoopTestCase):
    def test_exchange_sends_form_body_and_saves_tokens(self):
        reply = FakeResponse({"access_token": "a1", "refresh_token": "r1", "expires_in": 3600})
        with self.fake_urlopen(reply):
            code, _, _ = self.run_main("--exchange", "the-code")
        self.assertEqual(code, 0)
        req = self.requests[0]
        self.assertEqual(req.full_url, whoop.WHOOP_TOKEN_URL)
        self.assertEqual(req.get_header("Content-type"), "application/x-www-form-urlencoded")
        body = self.form(req)
        self.assertEqual(body["grant_type"], "authorization_code")
        self.assertEqual(body["code"], "the-code")
        self.assertEqual(body["redirect_uri"], CLIENT["redirect_uri"])
        saved = self.tokens()
        self.assertEqual((saved["access_token"], saved["refresh_token"]), ("a1", "r1"))
        self.assertEqual(stat.S_IMODE(self.paths["tokens"].stat().st_mode), 0o600)

    def test_exchange_rejected_code_exits_2(self):
        with self.fake_urlopen(http_error(400)):
            code, _, err = self.run_main("--exchange", "bad-code")
        self.assertEqual(code, whoop.EXIT_AUTH)
        self.assertIn(whoop.AUTH_FAILED_MSG, err)
        self.assertFalse(self.paths["tokens"].exists())

    def test_missing_client_file_is_a_usage_error(self):
        self.paths["client"].unlink()
        code, _, err = self.run_main("--exchange", "code")
        self.assertEqual(code, whoop.EXIT_USAGE)
        self.assertIn("client.json", err)


class RefreshTests(WhoopTestCase):
    def test_valid_access_token_skips_network(self):
        self.save_tokens(expires_in=3600)
        with self.fake_urlopen():
            code, _, _ = self.run_main("--refresh")
        self.assertEqual(code, 0)
        self.assertEqual(self.requests, [])

    def test_expired_token_refreshes_rotates_and_backs_up(self):
        self.save_tokens(expires_in=-10)
        reply = FakeResponse({"access_token": "a2", "refresh_token": "r2", "expires_in": 3600})
        with self.fake_urlopen(reply):
            code, _, _ = self.run_main("--refresh")
        self.assertEqual(code, 0)
        body = self.form(self.requests[0])
        self.assertEqual(body["grant_type"], "refresh_token")
        self.assertEqual(body["refresh_token"], "old-refresh")
        self.assertEqual(body["scope"], "offline")
        self.assertEqual(self.tokens()["refresh_token"], "r2")
        self.assertEqual(json.loads(self.paths["prev"].read_text())["refresh_token"], "old-refresh")
        self.assertIn("refresh ok", self.paths["log"].read_text())

    def test_force_refresh_ignores_valid_token(self):
        self.save_tokens(expires_in=3600)
        reply = FakeResponse({"access_token": "a2", "refresh_token": "r2"})
        with self.fake_urlopen(reply):
            code, _, _ = self.run_main("--force-refresh")
        self.assertEqual(code, 0)
        self.assertEqual(len(self.requests), 1)

    def test_rejected_refresh_exits_2_and_keeps_tokens(self):
        self.save_tokens(expires_in=-10)
        with self.fake_urlopen(http_error(400)):
            code, _, err = self.run_main("--refresh")
        self.assertEqual(code, whoop.EXIT_AUTH)
        self.assertIn(whoop.AUTH_FAILED_MSG, err)
        self.assertEqual(self.tokens()["refresh_token"], "old-refresh")
        self.assertEqual(len(self.requests), 1, "must not retry the same refresh token")

    def test_rejected_refresh_uses_newer_token_saved_by_another_run(self):
        self.save_tokens(expires_in=-10)

        def newer_saved_then_rejected():
            self.save_tokens(access="other-access", refresh="other-refresh", expires_in=3600)
            return http_error(400)

        with self.fake_urlopen(newer_saved_then_rejected):
            with whoop.TokenLock(self.paths):
                tokens = whoop.refresh_tokens(self.paths)
        self.assertEqual(tokens["refresh_token"], "other-refresh")

    def test_connection_dropped_mid_refresh_counts_as_auth_failure(self):
        self.save_tokens(expires_in=-10)
        with self.fake_urlopen(RemoteDisconnected("RemoteDisconnected")):
            code, _, err = self.run_main("--refresh")
        self.assertEqual(code, whoop.EXIT_AUTH)
        self.assertIn(whoop.AUTH_FAILED_MSG, err)
        self.assertEqual(len(self.requests), 1)

    def test_no_tokens_yet_exits_2(self):
        code, _, err = self.run_main("--refresh")
        self.assertEqual(code, whoop.EXIT_AUTH)
        self.assertIn(whoop.AUTH_FAILED_MSG, err)

    def test_refuses_to_write_tokens_without_refresh_token(self):
        with self.assertRaises(ValueError):
            whoop._atomic_write_tokens(self.paths, {"access_token": "a"})
        self.assertFalse(self.paths["tokens"].exists())


class GetTests(WhoopTestCase):
    def test_get_builds_url_and_sends_bearer_token(self):
        self.save_tokens()
        reply = FakeResponse({"records": []})
        with self.fake_urlopen(reply):
            code, out, _ = self.run_main("get", "/v2/recovery", "--limit", "25", "--start", "2026-01-01T00:00:00Z")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"records": []})
        req = self.requests[0]
        self.assertTrue(req.full_url.startswith(whoop.WHOOP_API_BASE + "/v2/recovery?"))
        self.assertIn("limit=25", req.full_url)
        self.assertEqual(req.get_header("Authorization"), "Bearer old-access")

    def test_401_refreshes_once_then_retries(self):
        self.save_tokens()
        refreshed = FakeResponse({"access_token": "a2", "refresh_token": "r2"})
        with self.fake_urlopen(http_error(401), refreshed, FakeResponse({"records": [1]})):
            code, out, _ = self.run_main("get", "/v2/cycle")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"records": [1]})
        self.assertEqual(self.requests[2].get_header("Authorization"), "Bearer a2")

    def test_second_401_exits_2(self):
        self.save_tokens()
        refreshed = FakeResponse({"access_token": "a2", "refresh_token": "r2"})
        with self.fake_urlopen(http_error(401), refreshed, http_error(401)):
            code, _, err = self.run_main("get", "/v2/cycle")
        self.assertEqual(code, whoop.EXIT_AUTH)
        self.assertIn(whoop.AUTH_FAILED_MSG, err)

    def test_network_drops_are_retried(self):
        self.save_tokens()
        drop = urllib.error.URLError("temporary failure")
        with self.fake_urlopen(drop, drop, FakeResponse({"records": []})):
            code, _, _ = self.run_main("get", "/v2/activity/sleep")
        self.assertEqual(code, 0)
        self.assertEqual(len(self.requests), 3)

    def test_gives_up_after_three_drops(self):
        self.save_tokens()
        drop = urllib.error.URLError("temporary failure")
        with self.fake_urlopen(drop, drop, drop):
            code, _, _ = self.run_main("get", "/v2/activity/sleep")
        self.assertEqual(code, whoop.EXIT_TRANSIENT)


class StatusAndUsageTests(WhoopTestCase):
    def test_status_never_prints_token_values(self):
        self.save_tokens(access="secret-access-value", refresh="secret-refresh-value")
        code, out, err = self.run_main("--status")
        self.assertEqual(code, 0)
        self.assertIn("ok=yes", out)
        self.assertNotIn("secret-access-value", out + err)
        self.assertNotIn("secret-refresh-value", out + err)

    def test_status_without_tokens_exits_2(self):
        code, out, _ = self.run_main("--status")
        self.assertEqual(code, whoop.EXIT_AUTH)
        self.assertIn("tokens=missing", out)

    def test_two_modes_at_once_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.run_main("--status", "--refresh")


if __name__ == "__main__":
    unittest.main()
