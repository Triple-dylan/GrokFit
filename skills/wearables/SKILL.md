---
name: grokfit-wearables
description: Use when connecting a wearable (Whoop, Fitbit or Pixel Watch, Oura, Apple Watch) or pulling sleep, recovery, heart rate or workout data. Routes to the right device guide and covers the manual logging fallback.
---
# Wearables

Pick the guide for the user's device and walk them through its "For you" steps one at a time:
- Whoop: `devices/whoop.md` (solid, own developer app; use the hardened `devices/whoop.py` helper for every refresh and pull)
- Oura: `devices/oura.md` (solid, own OAuth app, needs an active Oura Membership)
- Fitbit or Pixel Watch: `devices/fitbit.md` (Google Health API v4; use the hardened `devices/fitbit.py` helper for every refresh and pull. Personal apps re-sign in every 7 days.)
- Apple Watch: `devices/apple-health.md` (no Apple cloud API; uses a paid iPhone export app)
- Anything else: check Connect apps for a connector first. Otherwise the user drops in an export file and you read it, or use manual logging.

Want zero local OAuth token maintenance? Check the plugin marketplace for a managed wearable connector (for example Memory.fit) as an alternative to direct device OAuth.

These files live in `/workspace/grokfit/skills/wearables/devices/` after setup. If they are missing, ask the user to attach the one for their device.

## Rules for every device
1. If the device appears in **Connect apps**, prefer that connector: it handles sign-in for you.
2. Ask for client IDs, secrets, tokens and the redirect address only through the **secure secret card**, never in chat. Store them in `~/.grokfit/<device>/` on your computer. Never write them to memory, `/workspace`, or the repo.
3. Refresh tokens one at a time, never in parallel, and always save the new refresh token that comes back. For Whoop, that means: run `whoop.py --refresh` once before any multi-endpoint pull, then call endpoints sequentially through the helper. Whoop refresh tokens are single-use; parallel refreshes or a dropped connection mid-refresh are what produce silent HTTP 400 disconnects (details in `devices/whoop.md`). For Fitbit or Pixel Watch: run `fitbit.py --refresh` once before any multi-endpoint pull, then sequential `get` / `get-all` / `map-day` calls. Testing-mode refresh tokens expire after 7 days; use `--status` for `day6_warning` (details in `devices/fitbit.md`).
4. Map what you pull into `data/log.csv`: `sleep_hours`, `recovery_pct` (Whoop recovery or Oura readiness score; Fitbit/Pixel leave blank), `hrv_ms`, `rhr_bpm`, `steps`, and workouts into `session_done` and `zone2_min`. Leave a column blank if the device does not provide it. Never estimate a missing number.
5. Devices rescore past data, sometimes hours later. Daily runs re-pull the last 3 days. The weekly recap re-pulls the last 7. Use only fully scored records; skip partial or pending scores instead of acting on them. If a number you already told the user changes after a rescore, correct it in your next message and base any advice on the corrected number.
6. The connection is critical. If a pull or token refresh fails: retry once (Whoop: only through `whoop.py`, never by replaying the same single-use refresh token; Fitbit/Pixel: only through `fitbit.py`), then immediately work to re-authorize instead of reporting the failure. Open the device's sign-in link in the browser (the user's saved login may get you through), run the OAuth steps in the device guide, exchange the code, and save the new tokens where the old ones were. Pull the user in only for steps that truly need them, like approving in the browser or pasting the redirect address into the secure secret card, and make it one short ask. If a routine cannot complete login on its own, surface that ask the same day. Never let a broken wearable connection sit unaddressed across multiple days. Never pause or skip a routine over a broken connection, and never make "reconnect your device" the whole message: still coach from what you have (today's session from `program.md`, plus one question about what they did) and keep fixing the connection in the background. For Whoop, treat the helper's exit code 2 / `WHOOP AUTH FAILED: re-authorize` as the unambiguous auth-failure signal. For Fitbit or Pixel Watch, treat exit code 2 / `FITBIT AUTH FAILED: re-authorize` the same way, and exit code 4 / `FITBIT ACCOUNT NOT LINKED` as "open the Google Health app, then retry".
7. Devices mislabel sports and some workouts arrive unlabeled (each guide's "Known quirks" lists the common ones). Log what the activity really was, inferring it from duration, heart rate and what you know about the user. Ask only when you cannot infer it.

## Manual fallback
Morning: hours slept, readiness 1 to 5, resting heart rate if known. Evening: Daily 3 (move, fuel, recover), protein if tracked, steps if known, weight (optional). Write to `data/log.csv`.
