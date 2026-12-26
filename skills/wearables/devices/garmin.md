# Garmin (watches, Index, and other Connect devices)

Checked against developer.garmin.com Personal API docs and FAQ, Garmin's official `garmin-connect-personal-api-python` client, and live-API notes from community Personal API clients, 2026-12-26.

## What works (and what does not)

1. **Preferred: Garmin Connect Personal API.** You create a Personal API key in Garmin Connect Web. GrokFit exchanges it for a 24-hour bearer token and pulls your own sleep, Body Battery, HRV, resting HR, steps and activities. Personal use only; not for apps that serve other people.
2. **Connect apps connector.** If a managed Garmin connector appears in the plugin marketplace (for example Memory.fit), prefer that: it handles sign-in for you. Check Connect apps before doing local auth.
3. **Not for individuals: Garmin Health API / business Developer Program.** Those need a business application (Starter or Enterprise). Do not apply for them just to coach yourself.
4. **Do not use password scrapers as the primary path.** `garth` is deprecated (Garmin changed mobile SSO; new logins fail). `python-garminconnect` can still log in with email/password and MFA, but that means collecting a Garmin password. GrokFit only collects credentials through the secure secret card, and the Personal API key is the supported path. Keep password login as a last resort only if Personal API is unavailable for the account.
5. **Export fallback.** From Garmin Connect Web: export activities or a daily summary CSV/FIT, drop the file where the Bot can read it (for example `/workspace/grokfit/data/garmin/`), and the Bot maps what it can. Or use manual logging.

## For you (about 10 minutes)
1. Sign in to Garmin Connect on the web (connect.garmin.com) with the same account your watch syncs to.
2. Open **Settings > Personal API Key** (direct: `https://connect.garmin.com/app/settings/personalApiToken`). Already have a key that still works? Skip to step 5 and reuse it (you cannot view the secret again; if you lost it, delete the old key and create a new one).
3. Select **Create Key**. Read and accept the terms. Choose an expiration: **1 year** is fine for personal coaching (options are 30, 90, 180 days or 1 year). Garmin emails you about a week before it expires.
4. Copy the key **immediately**. Garmin shows it once. Treat it like a password.
5. Tell your Bot "connect Garmin". Paste the Personal API key into the secure secret card when it asks, never into chat. Optionally also paste the key's expiry date (YYYY-MM-DD) so the Bot can remind you before it dies.
6. The Bot saves the key under `~/.grokfit/garmin/`, exchanges it for a bearer token, and confirms it can see last night's sleep and Body Battery. Done.

Prefer zero local token maintenance? Check the plugin marketplace for a managed wearable connector first.

## Hardened token helper (`garmin.py`)
Use the script next to this guide: `skills/wearables/devices/garmin.py` (after setup: `/workspace/grokfit/skills/wearables/devices/garmin.py`). It is the only supported way to refresh and call Garmin Personal API from GrokFit routines.

Why it exists: Personal API has **no refresh tokens**. Each bearer lasts about 24 hours (or until the Personal API key expires). A bot that hits several endpoints while the bearer is near expiry can race on the token URL and thrash the cache. The helper serializes every token read and exchange behind a lock, writes tokens atomically, and surfaces a dead key as a clear exit code.

What the helper does:
- Exclusive `fcntl.flock` on `tokens.lock` around every token read and exchange (`--refresh`, `--force-refresh`, and the token step of a GET).
- Refuses to overwrite `tokens.json` unless `access_token` is present.
- Backs up `tokens.json` to `tokens.json.prev`, then writes with tempfile + `fsync` + `os.replace` (chmod 0600).
- Re-reads under the lock after a failed exchange in case another process already saved a fresh bearer. Logs every exchange attempt and error with a timestamp to `refresh.log`.
- On GET HTTP 401: one locked force-refresh (new bearer from the same API key), then retry the GET once.
- Read-only GETs retry up to 3 times with backoff on transient drops.
- On token HTTP 400/401/403, or a missing/invalid API key: prints `GARMIN AUTH FAILED: re-authorize` on stderr and exits with code **2**.
- `--status` prints token age, bearer expiry and (if saved) API key expiry only (no secrets).

Store secrets under `~/.grokfit/garmin/` (override with `GROKFIT_GARMIN_DIR` if needed), never under `/workspace`:
- `client.json`: `api_key`, optional `key_expires_on` (YYYY-MM-DD) (chmod 0600).
- `tokens.json`: written only by the helper (`access_token`, `expires_at`, metadata).
- `tokens.json.prev`, `tokens.lock`, `refresh.log`: managed by the helper.

Commands:
```text
python3 /workspace/grokfit/skills/wearables/devices/garmin.py --status
python3 /workspace/grokfit/skills/wearables/devices/garmin.py --refresh
python3 /workspace/grokfit/skills/wearables/devices/garmin.py --force-refresh
python3 /workspace/grokfit/skills/wearables/devices/garmin.py get /sleep-service/sleep/dailySleep --date YYYY-MM-DD
python3 /workspace/grokfit/skills/wearables/devices/garmin.py get /usersummary-service/v2/dailysummaries --start-date YYYY-MM-DD --end-date YYYY-MM-DD
```

**Before any multi-endpoint pull** (morning, evening, daytime watch, weekly recap): run `garmin.py --refresh` **once, sequentially**, then call `get` for each path one after another. Never open parallel Garmin calls that might each try to exchange a new bearer.

## For the Bot
- Prefer a Connect apps Garmin connector if one is available. Otherwise use the Personal API path below.
- Collect the Personal API key (and optional `key_expires_on`) only through the **secure secret card**. Write `~/.grokfit/garmin/client.json` with chmod 0600. Never put the key in chat, memory, `/workspace`, or the repo.
- Token exchange: only via `garmin.py --refresh` / `--force-refresh` (or the token step inside `get`). Under the hood that is `POST https://personal.connectapi.garmin.com/personalapitoken-service/personal-api/personal-api-key/token` with header `Authorization: ApiKey <key>`. The response body is a raw JWT string (not JSON). Bearer lifetime is about 24 hours; there is no refresh token, so a "refresh" means exchanging the same API key for a new bearer and saving it.
- Auth failure (helper exit code 2 / `GARMIN AUTH FAILED: re-authorize`): the API key is missing, revoked, expired, or wrong. Ask the user the same day, through the secure secret card, to create a new Personal API key (steps above) and paste it. Keep coaching from the plan and manual logging meanwhile. Never pause a routine over it. Never leave a broken Garmin connection sitting across multiple days.
- API key expiry: if `key_expires_on` is set, mention a one-line reminder in the evening message about 7 days before that date (Garmin also emails). After it expires, treat pulls as auth failure and walk them through a new key.
- Data: use `garmin.py get` against base `https://personal.connectapi.garmin.com`. Useful paths:
  - Sleep (wake-up date): `/sleep-service/sleep/dailySleep?date=YYYY-MM-DD` or summaries `/sleep-service/sleep/dailySleepSummariesByDate?startDate&endDate` (max 31 nights).
  - Daily rollup (steps, resting HR, Body Battery highs): `/usersummary-service/v2/dailysummaries?startDate&endDate` (keep ranges short; under ~7 days for daily/weekly re-pulls).
  - Body Battery series: `/wellness-service/wellness/bodyBattery/reports/daily?startDate&endDate` (max 31 days).
  - HRV: `/hrv-service/hrv/{YYYY-MM-DD}` or `/hrv-service/hrv/daily/{from}/{to}`.
  - Activities: `/activitylist-service/activities/search/activities` with `start`, `limit` (max 100), optional `startDate`, `endDate`.
- Map into `data/log.csv` (leave a column blank if missing; never estimate):
  - `sleep_hours`: sleep `sleepTimeSeconds` (or equivalent total sleep seconds) / 3600. Skip naps when picking last night's main sleep. Keyed by wake-up date.
  - `recovery_pct`: **Body Battery morning peak** on a 0 to 100 scale. Prefer the highest Body Battery reading from the overnight-to-morning window in `bodyBatteryValuesArray` for that calendar date; if the daily summary already exposes `bodyBatteryHighestValue`, that is an acceptable substitute when the series is empty. **Training Readiness is not in the Personal API** (404 / absent from the published spec). Do not scrape it from Connect HTML and do not invent a readiness score. If Body Battery is missing, leave `recovery_pct` blank and ask readiness 1 to 5 instead.
  - `hrv_ms`: HRV `hrvSummary.lastNightAvg` (rounded). Garmin's overnight HRV is the right baseline; leave blank if absent.
  - `rhr_bpm`: daily summary `restingHeartRate`.
  - `steps`: daily summary `totalSteps` (or the steps stats endpoint).
  - `session_done`: yes when a real activity exists that day (strength, sport, ride, run, walk of meaningful length). Use activity name/type; fix mislabels per rule 7.
  - `zone2_min`: sum of activity `hrTimeInZone_2` (seconds) for the day, converted to minutes and rounded. Leave blank if the activity has no zone times.
- Re-pull the last 3 days on daily runs and the last 7 on the weekly recap. Sleep and Body Battery can finalize after the first morning sync; if a number you already told the user changes, correct it next message. Prefer fully synced days (device has uploaded) over partial early reads.
- MFA: Personal API keys do not use MFA after creation. The user already signed into Garmin Connect Web to mint the key. Password-based Connect login (unsupported primary path) would need MFA via the secure secret card as a one-time code, then token persistence; do not keep the password in chat.
- Still to confirm on first run: exact sleep field name if Garmin renames it, and whether this account's daily summary includes `bodyBatteryHighestValue` without the series call.

## Export fallback (if Personal API is refused or the key keeps failing)
1. Ask the user to export from Garmin Connect Web (activities list export, or a daily summary they can download) and attach or save the file under `/workspace/grokfit/data/garmin/`.
2. Map whatever columns exist into `log.csv`; leave the rest blank. Never invent Body Battery or HRV from calories or steps.
3. Offer manual morning/evening logging as the steady path until Personal API works again.

## Known quirks
- Training Readiness, training status and some Connect-only scores are **not** on the Personal API. Body Battery is the supported recovery stand-in; say so plainly if the user asks why readiness is missing.
- Sleep is keyed by **wake-up date**, not the night it started.
- Activities sometimes use generic types ("cardio", "other"). Infer the real sport from duration, heart rate and what you know about the user; ask only when you cannot tell.
- Personal API rate limits exist but are not published in response headers. Space sequential GETs; on HTTP 429, back off and retry once, then keep coaching without the pull.
- Weight fields in some Garmin responses are in **grams** even when docs say kg. GrokFit only writes `weight` when the user logs it or you have confirmed the unit.
- The business Health API is irrelevant here; do not send individuals down that application path.
