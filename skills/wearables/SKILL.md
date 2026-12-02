---
name: grokfit-wearables
description: Use when connecting a wearable (Whoop, Fitbit or Pixel Watch, Oura, Apple Watch) or pulling sleep, recovery, heart rate or workout data. Routes to the right device guide and covers the manual logging fallback.
---
# Wearables

Pick the guide for the user's device and walk them through its "For you" steps one at a time:
- Whoop: `devices/whoop.md` (solid, own developer app)
- Oura: `devices/oura.md` (solid, own OAuth app, needs an active Oura Membership)
- Fitbit or Pixel Watch: `devices/fitbit.md` (works, but Google makes a personal app sign in again every 7 days)
- Apple Watch: `devices/apple-health.md` (no Apple cloud API; uses a paid iPhone export app)
- Anything else: check Connect apps for a connector first. Otherwise the user drops in an export file and you read it, or use manual logging.

These files live in `/workspace/grokfit/skills/wearables/devices/` after setup. If they are missing, ask the user to attach the one for their device.

## Rules for every device
1. If the device appears in **Connect apps**, prefer that connector: it handles sign-in for you.
2. Ask for client IDs, secrets, tokens and the redirect address only through the **secure secret card**, never in chat. Store them in `~/.grokfit/<device>/` on your computer. Never write them to memory, `/workspace`, or the repo.
3. Refresh tokens one at a time, never in parallel, and always save the new refresh token that comes back.
4. Map what you pull into `data/log.csv`: `sleep_hours`, `recovery_pct` (Whoop recovery or Oura readiness score), `hrv_ms`, `rhr_bpm`, `steps`, and workouts into `session_done` and `zone2_min`. Leave a column blank if the device does not provide it. Never estimate a missing number.
5. Devices rescore past data. Daily runs re-pull the last 3 days. The weekly recap re-pulls the last 7. Correct any earlier claim that changed.
6. If a pull fails, say so once, fall back to manual logging for that day, and tell the user what would fix it (for example "reconnect Fitbit").

## Manual fallback
Morning: hours slept, readiness 1 to 5, resting heart rate if known. Evening: Daily 3 (move, fuel, recover), protein if tracked, steps if known, weight (optional). Write to `data/log.csv`.
