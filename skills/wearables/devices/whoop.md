# Whoop

Checked against developer.whoop.com (OAuth, Getting Started and API pages), 2026-12-01. Whoop API v1 is no longer supported; use v2.

## For you (about 10 minutes)
1. Go to developer.whoop.com and sign in with your Whoop account. Open the **Developer Dashboard** and create a team if asked. Already made a Whoop app? Reuse it: check steps 3 and 4 match, then skip to step 5. (Whoop allows up to 5 apps per account.)
2. Create an app. Name: "GrokFit (personal)".
3. Scopes: tick **read:recovery, read:cycles, read:sleep, read:workout, read:profile, read:body_measurement**, and **offline** (without offline, Whoop gives no refresh token and you get disconnected every hour).
4. Redirect URI: an https address you own, for example `https://yourdomain.com/whoop-callback`. It never needs to load. Write it down exactly: the Bot must use the same address. Whoop's docs don't list `http://localhost` as allowed, so only use it if the dashboard accepts it.
5. Save. Copy the **Client ID** and **Client Secret**.
6. Tell your Bot "connect Whoop". Paste the ID, secret and redirect URI into the secure secret card when it asks, never into chat.
7. The Bot sends you a Whoop link. Open it, sign in, approve. Your browser lands on the redirect address (an error page is fine). Copy the **whole address** from the address bar and paste it into the secure secret card. Do this within a few minutes: the code in it expires fast.
8. The Bot confirms it can see last night's sleep and recovery. Done.

Prefer zero local OAuth maintenance? Check the plugin marketplace for a managed wearable connector (for example Memory.fit). That is an alternative to running Whoop OAuth yourself with the helper below.

## Hardened token helper (`whoop.py`)
Use the script next to this guide: `skills/wearables/devices/whoop.py` (after setup: `/workspace/grokfit/skills/wearables/devices/whoop.py`). It is the only supported way to refresh and call Whoop from GrokFit routines.

Why it exists: Whoop OAuth2 uses **single-use rotating refresh tokens**. Two live failure modes kill the connection silently if you refresh casually:
1. **Parallel refreshes.** A morning routine that hits several endpoints at once while the access token is expired races on the token URL. Each winner rotates the refresh token and invalidates the losers; the next call gets HTTP 400 `invalid_grant`.
2. **Dropped connection mid-refresh.** A `RemoteDisconnected` or `IncompleteRead` after Whoop has already rotated means the old refresh token is dead server-side, and the new one never reached disk. Blindly retrying with the old token also gets HTTP 400.

What the helper does:
- Exclusive `fcntl.flock` on `tokens.lock` around every token read, refresh and code exchange (`--refresh`, `--force-refresh`, `--exchange <code>`, and the token step of a GET).
- Refuses to overwrite `tokens.json` unless both `access_token` and `refresh_token` are present.
- Backs up `tokens.json` to `tokens.json.prev`, then writes with tempfile + `fsync` + `os.replace` (chmod 0600).
- Never blindly retries a failed refresh with the same single-use refresh token. Re-reads `tokens.json` under the lock in case another process already saved a fresh pair. Logs every refresh attempt and error with a timestamp to `refresh.log`.
- On GET HTTP 401: one locked force-refresh, then retry the GET once.
- Read-only GETs retry up to 3 times with backoff on transient drops (`IncompleteRead`, `RemoteDisconnected`, `URLError`, `SSLError`, `TimeoutError`).
- On token HTTP 400/401: prints `WHOOP AUTH FAILED: re-authorize` on stderr and exits with code **2**, so routines can detect auth failure unambiguously.
- `--status` prints token age and expiry only (no secrets).

Store secrets under `~/.grokfit/whoop/` (override with `GROKFIT_WHOOP_DIR` if needed), never under `/workspace`:
- `client.json`: `client_id`, `client_secret`, `redirect_uri` (chmod 0600).
- `tokens.json`: written only by the helper.
- `tokens.json.prev`, `tokens.lock`, `refresh.log`: managed by the helper.

Commands:
```text
python3 /workspace/grokfit/skills/wearables/devices/whoop.py --status
python3 /workspace/grokfit/skills/wearables/devices/whoop.py --exchange <code>
python3 /workspace/grokfit/skills/wearables/devices/whoop.py --refresh
python3 /workspace/grokfit/skills/wearables/devices/whoop.py --force-refresh
python3 /workspace/grokfit/skills/wearables/devices/whoop.py get /v2/recovery --start ... --end ... --limit 25
```

**Before any multi-endpoint pull** (morning, evening, daytime watch, weekly recap): run `whoop.py --refresh` **once, sequentially**, then call `get` for each path one after another. Never open parallel Whoop API calls that might each try to refresh.

## For the Bot
- Authorize: `https://api.prod.whoop.com/oauth/oauth2/auth` with `response_type=code`, `client_id`, `redirect_uri` (exactly as on the dashboard), `scope` (the scopes above, space-separated, including `offline`) and a random `state` of exactly 8 characters. Check `state` in the returned address, then take `code` from it.
- Code exchange: run `whoop.py --exchange <code>` (or the equivalent POST to `https://api.prod.whoop.com/oauth/oauth2/token` with `grant_type=authorization_code`, `code`, `redirect_uri`, `client_id`, `client_secret`). Save both tokens only through the helper's atomic write.
- Refresh: only via `whoop.py --refresh` / `--force-refresh`. A refresh invalidates the old access and refresh tokens; a second refresh at the same time fails. Always one at a time, always save the new refresh token at once.
- Refresh failure (HTTP 400 on the token URL, or the helper's exit code 2 / `WHOOP AUTH FAILED: re-authorize`): do not retry the same refresh token. Re-authorize immediately using the Authorize URL above, per `grokfit-wearables` rule 6. Prefer the user's saved browser login. If a routine run cannot complete the login on its own, surface the re-auth to the user the same day (one short ask for the redirect address in the secure secret card). Never let a broken Whoop connection sit unaddressed across multiple days, and never pause routines while re-auth is pending.
- Data: use `whoop.py get` against base `https://api.prod.whoop.com/developer`. Paths: `/v2/recovery`, `/v2/activity/sleep`, `/v2/cycle`, `/v2/activity/workout`. Params: `start`, `end` (ISO date-times), `limit` (max 25), `nextToken` (from the response's `next_token`). Results are in `records`. Use only records with `score_state` `SCORED`.
- Map: `score.recovery_score` to `recovery_pct`, `score.hrv_rmssd_milli` to `hrv_ms` (rounded), `score.resting_heart_rate` to `rhr_bpm`, sleep `score.stage_summary.total_in_bed_time_milli` minus `total_awake_time_milli` (converted to hours) to `sleep_hours`, workouts to `session_done`. Skip naps when picking last night's sleep.
- Still to confirm on first run: the code-exchange body format (try form-encoded first, then JSON) and which redirect addresses the dashboard accepts.

## Known quirks
- Racket and paddle sports get mixed up: pickleball often comes through as "squash" or as an unlabeled activity (`sport_id` -1). Log what the user actually played, inferring from duration, heart rate and their usual sports; ask only if you cannot tell.
- Recovery and sleep can rescore hours after a partial early score, and the change can be large. Act only on records with `score_state` `SCORED`, re-pull recent days on every run, and correct anything you said that a rescore changed.
