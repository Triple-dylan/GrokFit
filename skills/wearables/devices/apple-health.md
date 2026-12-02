# Apple Watch (Apple Health)

Checked 2026-12-01.

Apple Health data lives only on your iPhone. Apple has no web API a bot can call, so the iPhone has to send it. GrokFit uses **Health Auto Export** (a third-party iPhone app) to post a daily summary to your Grok Bot.

What it costs and its limits:
- Automatic daily sync needs Health Auto Export **Premium** (about $7 a year or $25 lifetime at the time of writing; check the App Store).
- iOS decides when background apps run. Syncs can be late, and usually won't run while the phone is locked and untouched. Opening the app forces a sync.
- Health data is read on your phone and sent only to the address you set.

## For you (about 15 minutes)
1. Ask your Bot: "Create a webhook routine called GrokFit Apple Health that saves each payload to /workspace/grokfit/data/apple/ and logs it." The Bot gives you a **webhook URL** and a **key**. Treat the key like a password.
2. Install **Health Auto Export - JSON+CSV** from the App Store and buy Premium (or Basic for manual exports only).
3. Open it, allow access to Health: sleep, resting heart rate, heart rate variability, steps, active energy, workouts.
4. In the app's **Automations**, add a new **REST API** automation. Paste the webhook URL. Add a header `Authorization` with value `Bearer <your key>` (if you can't find a headers field, tell your Bot; this step is required for Grok Bot webhooks). Format: **JSON**. Data: the metrics above plus workouts. Period: **since last sync**. Schedule: **daily**, early morning.
5. Tap **Export now** once to test. Tell your Bot "check Apple Health"; it confirms what arrived.

No Premium? Each morning tap **Export now** in the app, or skip it and use manual logging.

## For the Bot
- Each webhook payload is JSON with a `data.metrics` list (name, units, data points) and `data.workouts`. Save raw files to `data/apple/` and map: `sleep_analysis` to `sleep_hours`, `resting_heart_rate` to `rhr_bpm`, `heart_rate_variability` to `hrv_ms` (Apple reports SDNN, not RMSSD like Whoop and Oura, so compare only to the user's own baseline), `step_count` to `steps`, workouts to `session_done`.
- Apple has no recovery score. Leave `recovery_pct` blank and ask for readiness 1 to 5 instead.
- If nothing arrived by the morning run, don't nag. Use manual logging and mention it once in the evening if it has been 2+ days.
- Confirm on first payload: the exact metric names and whether the custom header arrived.
