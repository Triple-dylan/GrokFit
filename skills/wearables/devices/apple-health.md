# Apple Watch (Apple Health)

Checked 2026-12-27.

Grok Bot on iOS reads Apple Health directly. Grant read access on your iPhone once; your Bot can then pull workouts, activity, sleep, vitals (resting heart rate, HRV), weight, and related metrics at no cost. No third-party app required.

What to know:
- Native reads go through your iPhone when you ask or interact with your Bot. iOS restricts HealthKit reads in the background when the phone is locked or unreachable, so an unattended scheduled routine (for example a 6 AM morning run) may miss overnight data until you message the Bot or check in.
- Prefer the native path below. Health Auto Export is an optional fallback only if you specifically want unattended webhook pushes (see the end of this guide).

## For you (about 2 minutes)
1. Open Grok Bot on your iPhone (the same Bot you use for GrokFit).
2. When it asks for Apple Health access, allow the categories you want it to read: workouts, activity (steps, active energy), sleep, heart (resting heart rate, heart rate variability), and body measurements (weight) if you track them.
3. Tell your Bot "check Apple Health" or "today". It confirms what it can see (for example last night's sleep and resting heart rate). Done.

You can change permissions later in iPhone **Settings > Health > Data Access & Devices** (or the Grok Bot entry under Health).

## For the Bot
- Prefer the native iOS Apple Health integration. Pull when the user messages you, says "today", or otherwise checks in. Do not rely on an unattended morning routine alone for overnight Apple Health data.
- Map: sleep to `sleep_hours`, resting heart rate to `rhr_bpm`, heart rate variability to `hrv_ms` (Apple reports SDNN, not RMSSD like Whoop and Oura, so compare only to the user's own baseline), steps/active energy to `steps`, workouts to `session_done`.
- Apple has no recovery score. Leave `recovery_pct` blank and ask for readiness 1 to 5 instead.
- If a scheduled morning run finds nothing because the phone was locked or unreachable, don't nag. Pull again when the user checks in or asks about today. Mention a missing sync once in the evening only if it has been 2+ days with no data.
- Confirm on first pull: which categories were granted and that sleep, RHR, and HRV look sane against the Health app.

## Optional fallback: Health Auto Export (webhook push)
Use this only if you want automatic background pushes without opening Grok Bot. It is not required for normal coaching.

What it costs and its limits:
- Automatic daily sync needs Health Auto Export **Premium** (about $7 a year or $25 lifetime at the time of writing; check the App Store).
- iOS decides when background apps run. Syncs can be late, and usually won't run while the phone is locked and untouched. Opening the app forces a sync.
- Health data is read on your phone and sent only to the address you set.

### For you (about 15 minutes)
1. Ask your Bot: "Create a webhook routine called GrokFit Apple Health that saves each payload to /workspace/grokfit/data/apple/ and logs it." The Bot gives you a **webhook URL** and a **key**. Treat the key like a password.
2. Install **Health Auto Export - JSON+CSV** from the App Store and buy Premium (or Basic for manual exports only).
3. Open it, allow access to Health: sleep, resting heart rate, heart rate variability, steps, active energy, workouts.
4. In the app's **Automations**, add a new **REST API** automation. Paste the webhook URL. Add a header `Authorization` with value `Bearer <your key>` (if you can't find a headers field, tell your Bot; this step is required for Grok Bot webhooks). Format: **JSON**. Data: the metrics above plus workouts. Period: **since last sync**. Schedule: **daily**, early morning.
5. Tap **Export now** once to test. Tell your Bot "check Apple Health"; it confirms what arrived.

No Premium? Each morning tap **Export now** in the app, or skip it and use the native path or manual logging.

### For the Bot (webhook payloads)
- Each webhook payload is JSON with a `data.metrics` list (name, units, data points) and `data.workouts`. Save raw files to `data/apple/` and map with the same field rules as the native path above.
- Confirm on first payload: the exact metric names and whether the custom header arrived.
