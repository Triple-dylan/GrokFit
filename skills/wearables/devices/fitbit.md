# Fitbit and Pixel Watch (Google Health API)

Checked against developers.google.com/health (endpoints, filters, data types, troubleshooting, OAuth setup), 2026-12-26. Resting heart rate and HRV field shapes confirmed from the v4 `DataPoint` reference (`beatsPerMinute`, `averageHeartRateVariabilityMilliseconds`).

Heads up: the old Fitbit Web API was turned off on November 2, 2026. Fitbit and Pixel Watch data now come through Google's **Google Health API v4** at `https://health.googleapis.com/v4/users/me/...`. Old Fitbit developer apps and tokens no longer work.

The catch: a personal (unverified) Google app stays in Testing mode, and Google expires its refresh token **every 7 days**. You'll redo the sign-in weekly. GrokFit tracks the clock, warns you on day 6 in the evening routine, and falls back to manual logging if you miss it.

## For you (about 15 minutes)
1. On your phone, sign in to the **Google Health** app with the same Google account your Fitbit or Pixel Watch uses. This links your data to Google Health.
2. Go to console.cloud.google.com and create a project called "GrokFit".
3. Enable the **Google Health API** for that project.
4. Open **Google Auth Platform > Audience**: user type **External**, publishing status **Testing**. Under **Test users**, add your own personal Google email (Workspace accounts cannot link to Google Health).
5. Open **Data Access**, search "Google Health API", and add these read-only scopes: **googlehealth.sleep.readonly**, **googlehealth.activity_and_fitness.readonly**, **googlehealth.health_metrics_and_measurements.readonly**.
6. Open **Credentials** (or **Clients**), create an OAuth client of type **Web application**, and add the redirect URI `http://localhost:8765/callback` (any https address you own also works; it never needs to load). Write the redirect URI down exactly.
7. Copy the **Client ID** and **Client Secret**. Tell your Bot "connect Fitbit" (or "connect Pixel Watch") and paste them, plus the redirect URI, into the secure secret card. Never into chat.
8. Open the link the Bot sends, choose your Google account, and approve. Google warns the app is unverified: that's expected, because it's your own app. Copy the **whole address** your browser lands on into the secure secret card. Do this within a few minutes: the code expires fast.
9. The Bot confirms account linking, then shows last night's sleep hours, today's steps, HRV and resting HR when those fields are present. Done.

Prefer zero local OAuth maintenance? Check the plugin marketplace for a managed wearable connector (for example Memory.fit). That is an alternative to running Google Health OAuth yourself with the helper below.

## Hardened token helper (`fitbit.py`)
Use the script next to this guide: `skills/wearables/devices/fitbit.py` (after setup: `/workspace/grokfit/skills/wearables/devices/fitbit.py`). It is the only supported way to refresh and call Google Health from GrokFit routines for Fitbit and Pixel Watch.

Why it exists:
1. **7-day Testing-mode clock.** Google expires refresh tokens for unverified apps after 7 days. The helper records `refresh_obtained_at` on code exchange, prints `day6_warning` from `--status`, and exits auth-failed once the token is past day 7 so routines re-authorize instead of hammering a dead grant.
2. **Parallel refresh thrash.** Morning and daytime routines can hit several endpoints while the access token is near expiry. The helper serializes every token read, refresh and exchange behind an exclusive file lock.
3. **Rate limits and pagination.** Google Health caps sleep/exercise pages at 25 and returns `nextPageToken`. The helper paginates, and retries 429/503/504 with backoff.

What the helper does:
- Exclusive `fcntl.flock` on `tokens.lock` around every token read, refresh and code exchange (`--refresh`, `--force-refresh`, `--exchange <code>`, and the token step of a GET).
- Refuses to overwrite `tokens.json` unless both `access_token` and `refresh_token` are present.
- Backs up `tokens.json` to `tokens.json.prev`, then writes with tempfile + `fsync` + `os.replace` (chmod 0600).
- Tracks Testing-mode age via `refresh_obtained_at`. `--status` prints `refresh_age_days`, `refresh_remaining_days`, `refresh_expired`, and `day6_warning` (no secrets).
- `--check-link` / `--health` call `GET /users/me/identity`. HTTP 400 with reason `ACCOUNT_NOT_LINKED` prints `FITBIT ACCOUNT NOT LINKED: open Google Health app` and exits **4**.
- On GET HTTP 401: one locked force-refresh, then retry the GET once.
- Read-only GETs retry with backoff on 429, 503, 504, 5xx, and transient drops.
- On token HTTP 400/401 or an expired 7-day refresh: prints `FITBIT AUTH FAILED: re-authorize` on stderr and exits with code **2**.
- `get-all` follows `nextPageToken`. `map-day --date YYYY-MM-DD` pulls and maps one civil day into log.csv columns.

Store secrets under `~/.grokfit/fitbit/` (override with `GROKFIT_FITBIT_DIR` if needed), never under `/workspace`:
- `client.json`: `client_id`, `client_secret`, `redirect_uri` (chmod 0600). Collect only via the secure secret card.
- `tokens.json`: written only by the helper.
- `tokens.json.prev`, `tokens.lock`, `refresh.log`: managed by the helper.

Commands:
```text
python3 /workspace/grokfit/skills/wearables/devices/fitbit.py --status
python3 /workspace/grokfit/skills/wearables/devices/fitbit.py --auth-url
python3 /workspace/grokfit/skills/wearables/devices/fitbit.py --exchange <code>
python3 /workspace/grokfit/skills/wearables/devices/fitbit.py --refresh
python3 /workspace/grokfit/skills/wearables/devices/fitbit.py --force-refresh
python3 /workspace/grokfit/skills/wearables/devices/fitbit.py --check-link
python3 /workspace/grokfit/skills/wearables/devices/fitbit.py --health
python3 /workspace/grokfit/skills/wearables/devices/fitbit.py get sleep --filter 'sleep.interval.civil_end_time >= "2026-12-25" AND sleep.interval.civil_end_time < "2026-12-26"'
python3 /workspace/grokfit/skills/wearables/devices/fitbit.py get-all exercise --filter '...'
python3 /workspace/grokfit/skills/wearables/devices/fitbit.py map-day --date 2026-12-25
```

**Before any multi-endpoint pull** (morning, evening, daytime watch, weekly recap): run `fitbit.py --refresh` **once, sequentially**, then call `get` / `get-all` / `map-day` one after another. Never open parallel Fitbit API calls that might each try to refresh.

## For the Bot
- Authorize: `https://accounts.google.com/o/oauth2/v2/auth` with `response_type=code`, `client_id`, `redirect_uri` (exactly as on the client), `access_type=offline`, `prompt=consent`, the three scopes (full form `https://www.googleapis.com/auth/googlehealth.<name>`), and a random `state`. Prefer `fitbit.py --auth-url`. Token URL: `https://oauth2.googleapis.com/token`.
- Code exchange: run `fitbit.py --exchange <code>`. That starts the 7-day Testing clock (`refresh_obtained_at`). Save both tokens only through the helper's atomic write.
- Refresh: only via `fitbit.py --refresh` / `--force-refresh`. Always one at a time.
- Testing-mode expiry: track with `fitbit.py --status`. On **day 6** (`day6_warning=yes`), add one line to the evening message asking them to reconnect. If it has lapsed (`refresh_expired=yes` or exit code 2): follow `grokfit-wearables` rule 6. Open the sign-in link (saved Google login does most of the work) and ask only for the redirect address in the secure secret card. Keep coaching from manual logging while it is pending; never pause a routine over it.
- Account linking: after exchange, run `fitbit.py --check-link` (`GET https://health.googleapis.com/v4/users/me/identity`). Exit code 4 / `ACCOUNT_NOT_LINKED` means step 1 isn't done: tell them to open the Google Health app and sign in, then retry.
- Data: use `fitbit.py get` / `get-all` against base `https://health.googleapis.com/v4`. Paths: `/users/me/dataTypes/{type}/dataPoints` with `filter`, `pageSize` (sleep and exercise max 25) and `pageToken` (`nextPageToken` in the response). Confirmed types: `sleep`, `steps`, `exercise`, `daily-resting-heart-rate`, `daily-heart-rate-variability`.
- Map into `data/log.csv` (or use `map-day`):
  - `sleep` -> `sleep_hours` from `summary.minutesAsleep` / 60. Prefer `metadata.mainSleep` with `processed=true`. Skip naps (`metadata.nap`). Skip unprocessed sleep instead of acting on it.
  - `steps` -> `steps` (sum of `steps.count` for the day).
  - `exercise` -> `session_done=yes` when any exercise exists that day; `zone2_min` from `metricsSummary.heartRateZoneDurations.moderateTime` (seconds to minutes). Leave `zone2_min` blank if moderateTime is missing; never invent it from other zones.
  - `daily-resting-heart-rate` -> `rhr_bpm` from `beatsPerMinute`. If that field is absent, leave blank rather than guessing alternate keys.
  - `daily-heart-rate-variability` -> `hrv_ms` from `averageHeartRateVariabilityMilliseconds` (RMSSD).
  - `recovery_pct`: leave blank. Google Health has no verified Whoop-recovery / Oura-readiness equivalent for this kit. Never estimate it.
- Re-pull rules: daily runs re-pull the last 3 days; weekly recap re-pulls the last 7. Use only processed / complete records. If a number you already told the user changes after a rescore, correct it next message.
- Limits: about 300 requests per minute per user. Retry 429, 503 and 504 with backoff (the helper does this).
- Refresh failure (helper exit code 2 / `FITBIT AUTH FAILED: re-authorize`): do not keep retrying. Re-authorize the same day per `grokfit-wearables` rule 6. Never pause routines while re-auth is pending.
- Publishing GrokFit as a verified Google app (no weekly reconnect) needs Google's restricted-scope review and a paid security assessment. Not worth it for a personal kit.

## Known quirks
- Sports labels can be generic (`OTHER`, or a close cousin of the real sport). Log what the user actually did, inferring from duration, heart rate and their usual sports; ask only if you cannot tell.
- Sleep can stay `processed=false` for a while after wake. Skip it and re-pull later rather than coaching on a partial night.
- Resting heart rate field discovery: the documented value field is `beatsPerMinute`. If a live payload ever omits it, leave `rhr_bpm` blank until confirmed. Never invent a number.
- There is no Fitbit "recovery %" in Google Health for GrokFit. Say so plainly if the user asks; use sleep, HRV and resting HR trends instead.
