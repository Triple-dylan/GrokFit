#!/usr/bin/env python3
"""Offline smoke tests for garmin.py (no network, no real secrets)."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import garmin as g


def _fake_jwt(*, exp: int) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').rstrip(b"=").decode()
    payload = (
        base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode())
        .rstrip(b"=")
        .decode()
    )
    return f"{header}.{payload}.sig"


class GarminHelperTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.base = Path(self._tmpdir.name)
        self.paths = g._paths(self.base)
        g._ensure_dir(self.base)
        (self.base / "client.json").write_text(
            json.dumps({"api_key": "test-key", "key_expires_on": "2099-01-01"})
            + "\n",
            encoding="utf-8",
        )
        os.chmod(self.base / "client.json", 0o600)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_status_missing_tokens(self) -> None:
        code = g.status_report(self.paths)
        self.assertEqual(code, g.EXIT_AUTH)

    def test_refresh_writes_tokens_atomically(self) -> None:
        token = _fake_jwt(exp=int(g._now()) + 10_000)
        with mock.patch.object(g, "_post_token", return_value=token):
            with g.TokenLock(self.paths):
                out = g.refresh_tokens(self.paths, force=True)
        self.assertEqual(out["access_token"], token)
        self.assertTrue(self.paths["tokens"].is_file())
        saved = g._load_json(self.paths["tokens"])
        self.assertEqual(saved["access_token"], token)
        self.assertIn("expires_at", saved)
        # Second force refresh should create a prev backup.
        token2 = _fake_jwt(exp=int(g._now()) + 20_000)
        with mock.patch.object(g, "_post_token", return_value=token2):
            with g.TokenLock(self.paths):
                g.refresh_tokens(self.paths, force=True)
        self.assertTrue(self.paths["prev"].is_file())
        self.assertEqual(g._load_json(self.paths["tokens"])["access_token"], token2)

    def test_refresh_skips_when_valid(self) -> None:
        token = _fake_jwt(exp=int(g._now()) + 10_000)
        with mock.patch.object(g, "_post_token", return_value=token) as post:
            with g.TokenLock(self.paths):
                g.refresh_tokens(self.paths, force=True)
            with g.TokenLock(self.paths):
                g.refresh_tokens(self.paths, force=False)
        self.assertEqual(post.call_count, 1)

    def test_bad_api_key_exits_auth(self) -> None:
        with mock.patch.dict(os.environ, {"GROKFIT_GARMIN_DIR": str(self.base)}):
            with mock.patch.object(
                g, "_post_token", side_effect=g.AuthFailed("token HTTP 401: nope")
            ):
                code = g.main(["--force-refresh"])
        self.assertEqual(code, g.EXIT_AUTH)

    def test_jwt_exp_required(self) -> None:
        with self.assertRaises(g.AuthFailed):
            g._jwt_expires_at("not-a-jwt")


if __name__ == "__main__":
    # Allow `python3 test_garmin_helper.py` from this directory.
    unittest.main()
