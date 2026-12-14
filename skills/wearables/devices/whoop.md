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

## For the Bot
- Authorize: `https://api.prod.whoop.com/oauth/oauth2/auth` with `response_type=code`, `client_id`, `redirect_uri` (exactly as on the dashboard), `scope` (the scopes above, space-separated, including `offline`) and a random `state` of exactly 8 characters. Check `state` in the returned address, then take `code` from it.
- Code exchange: `POST https://api.prod.whoop.com/oauth/oauth2/token` with `grant_type=authorization_code`, `code`, `redirect_uri`, `client_id`, `client_secret` in the body (standard OAuth; Whoop's docs don't spell this request out). Save `access_token` (about 1 hour, `expires_in` 3600) and `refresh_token`.
- Refresh: same token URL, body `grant_type=refresh_token`, `refresh_token`, `client_id`, `client_secret`, `scope=offline`. A refresh invalidates the old access and refresh tokens, and a second refresh at the same time fails, so refresh one at a time and save the new refresh token at once.
- Refresh failure (an HTTP 400 on the token URL usually means the refresh token is dead): retry once, then re-authorize immediately using the Authorize URL above, per `grokfit-wearables` rule 6. The user's browser may still hold their Whoop login, so the only step they may need is pasting the redirect address into the secure secret card. Never pause routines while this is pending.
- Data: base `https://api.prod.whoop.com/developer`, header `Authorization: Bearer <access_token>`. `GET /v2/recovery`, `/v2/activity/sleep`, `/v2/cycle`, `/v2/activity/workout`. Params: `start`, `end` (ISO date-times), `limit` (max 25), `nextToken` (copy from the response's `next_token`). Results are in `records`. Use only records with `score_state` `SCORED`.
- Map: `score.recovery_score` to `recovery_pct`, `score.hrv_rmssd_milli` to `hrv_ms` (rounded), `score.resting_heart_rate` to `rhr_bpm`, sleep `score.stage_summary.total_in_bed_time_milli` minus `total_awake_time_milli` (converted to hours) to `sleep_hours`, workouts to `session_done`. Skip naps when picking last night's sleep.
- Still to confirm on first run: the code-exchange body format (try form-encoded first, then JSON) and which redirect addresses the dashboard accepts.

## Known quirks
- Racket and paddle sports get mixed up: pickleball often comes through as "squash" or as an unlabeled activity (`sport_id` -1). Log what the user actually played, inferring from duration, heart rate and their usual sports; ask only if you cannot tell.
- Recovery and sleep can rescore hours after a partial early score, and the change can be large. Act only on records with `score_state` `SCORED`, re-pull recent days on every run, and correct anything you said that a rescore changed.
