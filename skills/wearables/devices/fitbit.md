# Fitbit and Pixel Watch (Google Health API)

Checked against developers.google.com/health, 2026-12-01. Resting heart rate and HRV types checked 2026-12-17.

Heads up: the old Fitbit Web API was turned off on November 2, 2026. Fitbit data now comes through Google's **Google Health API**. Old Fitbit dev apps and tokens no longer work.

The catch: a personal (unverified) Google app is in Testing mode, and Google expires its sign-in **every 7 days**. You'll redo step 8 weekly. GrokFit reminds you, and falls back to manual logging if you miss it.

## For you (about 15 minutes)
1. On your phone, sign in to the **Google Health** app with the same Google account your Fitbit uses. This links your data to Google Health.
2. Go to console.cloud.google.com and create a project called "GrokFit".
3. Enable the **Google Health API** for that project.
4. Open **Google Auth Platform > Audience**: user type **External**, publishing status **Testing**. Under **Test users**, add your own Google email.
5. Open **Data Access**, search "Google Health API", and add these read-only scopes: **googlehealth.sleep.readonly**, **googlehealth.activity_and_fitness.readonly**, **googlehealth.health_metrics_and_measurements.readonly**.
6. Open **Credentials** (or **Clients**), create an OAuth client of type **Web application**, and add the redirect URI `http://localhost:8765/callback` (any https address you own also works; it never needs to load).
7. Copy the **Client ID** and **Client Secret**. Tell your Bot "connect Fitbit" and paste them into the secure secret card.
8. Open the link the Bot sends, choose your Google account, and approve. Google warns the app is unverified: that's expected, because it's your own app. Copy the **whole address** your browser lands on into the secure secret card.
9. The Bot confirms it can see last night's sleep and today's steps.

## For the Bot
- Authorize: `https://accounts.google.com/o/oauth2/v2/auth` with `access_type=offline`, `prompt=consent`, the three scopes (full form `https://www.googleapis.com/auth/googlehealth.<name>`), and a random `state`. Token: `https://oauth2.googleapis.com/token`.
- Testing-mode refresh tokens expire after 7 days. Track the date. On day 6, add one line to the evening message asking them to reconnect. If it has lapsed, follow `grokfit-wearables` rule 6: retry once, then start the re-authorization yourself (open the sign-in link; their saved Google login does most of the work) and ask only for the redirect address in the secure secret card. Keep coaching from manual logging while it is pending; never pause a routine over it.
- Check linking first: `GET https://health.googleapis.com/v4/users/me/identity`. A 400 `ACCOUNT_NOT_LINKED` means step 1 isn't done.
- Data: `GET https://health.googleapis.com/v4/users/me/dataTypes/{type}/dataPoints` with `filter`, `page_size` (sleep and exercise max 25) and `nextPageToken`. Confirmed types: `sleep`, `steps`, `exercise`. Daily totals: `POST .../dataPoints:dailyRollUp`; `heart-rate` is named for rollups.
- Resting heart rate: data type `daily-resting-heart-rate` (one value per day, list only, no rollup). HRV: data type `daily-heart-rate-variability`, field `averageHeartRateVariabilityMilliseconds` (RMSSD, like Whoop and Oura; list only, no rollup). Both need the health metrics scope from step 5. Google's docs don't show the resting heart rate value field, so read it from the first data point; leave `rhr_bpm` blank until you have it.
- Limits: 300 requests per minute per user. Retry 429, 503 and 504 with backoff.
- Publishing GrokFit as a verified Google app (no weekly reconnect) needs Google's restricted-scope review and a paid security assessment. Not worth it for a personal kit.
