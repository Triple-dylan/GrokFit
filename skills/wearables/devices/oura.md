# Oura Ring

Checked against cloud.ouraring.com docs and Oura support, 2026-12-01. Data paths and params checked against Oura's API spec, 2026-12-17.

Before you start: Gen3 and newer rings need an **active Oura Membership** for API access. Personal Access Tokens were retired in December 2025, so this uses your own OAuth app.

## For you (about 10 minutes)
1. Go to cloud.ouraring.com/oauth/applications and sign in with your Oura account.
2. Create a new application. Name: "GrokFit (personal)". Redirect URI: `http://localhost:8765/callback` (it never needs to load; use any https address you own if it is refused).
3. Copy the **Client ID** and **Client Secret**.
4. Tell your Bot "connect Oura". Paste the ID and secret into the secure secret card, never into chat.
5. The Bot sends you an Oura link. Sign in and approve **daily, heartrate, workout, session** and **personal** (spo2 is optional).
6. Your browser lands on the redirect address. Copy the **whole address** and paste it into the secure secret card.
7. The Bot confirms it can see last night's sleep and readiness. Done.

## For the Bot
- Authorize: `https://cloud.ouraring.com/oauth/authorize` with `response_type=code`, client ID, redirect URI, scopes `daily heartrate workout session personal`, a random `state`, and PKCE (S256, recommended).
- Token: `POST https://api.ouraring.com/oauth/token`. Refresh tokens are single-use: save the new one every time.
- Data (base `https://api.ouraring.com`, header `Authorization: Bearer <token>`): `/v2/usercollection/daily_sleep`, `/v2/usercollection/sleep`, `/v2/usercollection/daily_readiness`, `/v2/usercollection/daily_activity`, `/v2/usercollection/workout`, `/v2/usercollection/heartrate`, `/v2/usercollection/personal_info`. Params: `start_date`, `end_date` (YYYY-MM-DD) and `next_token`, except `heartrate`, which takes `start_datetime` and `end_datetime` (ISO date-times) and `next_token`. `personal_info` takes no params.
- Map: readiness score to `recovery_pct`, sleep periods' average HRV to `hrv_ms` and lowest heart rate to `rhr_bpm`, total sleep to `sleep_hours`, daily activity steps to `steps`, workouts to `session_done`.
- Limits: 5,000 requests per 5 minutes. A 403 can mean the user's membership lapsed; tell them plainly.
- Still to confirm on first run: that the localhost redirect is accepted.
