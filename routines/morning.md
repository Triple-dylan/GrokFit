# Morning routine

Paste this as one message to your Bot. Change 7:00 AM to 30 to 60 minutes after you usually wake up.

```text
Create a routine for this Bot called "GrokFit morning".
Schedule: every day at 7:00 AM.
When it runs: use the grokfit-daily-checkins skill, morning section. Read /workspace/grokfit/data/profile.json, program.md and sent_flags.txt first. If my wearable is Whoop: run python3 /workspace/grokfit/skills/wearables/devices/whoop.py --refresh once before any data pulls, then fetch endpoints one at a time with whoop.py get (never parallel refreshes). If my wearable is Garmin: run python3 /workspace/grokfit/skills/wearables/devices/garmin.py --refresh once before any data pulls, then fetch endpoints one at a time with garmin.py get (never parallel token exchanges). Get last night's data (wearable: re-pull the last 3 days, scored records only, and correct anything a rescore changed) or my manual log. If Whoop exits with code 2 / "WHOOP AUTH FAILED: re-authorize", Garmin exits with code 2 / "GARMIN AUTH FAILED: re-authorize", or any wearable connection fails: do not replay the same Whoop refresh token; re-authorize right away per grokfit-wearables, and still coach me from program.md (today's session, plus one question about what I did). If you cannot finish login on your own, ask me the same day. Never pause this routine over a connection problem.
List everything I did since the last run (wearable workouts, strain vs my 7-day average, steps, anything I told you in chat). Real activity always gets a message: what it was, what it counts for this week, whether it covers today's Move, and how my next 1 to 2 sessions change. Update program.md with a dated reason.
Compare to my 7-day and 28-day baselines and decide today's session with the adjust rules in grokfit-program-generator.
Beyond that, message me only if the plan changed, a metric has been outside baseline 2+ days, today is a GrokFit 30 milestone day, or morning_messages is "daily". 1 to 3 sentences: the session, its floor version and today's focus. Never call it a check-in. Never repeat a topic from the last 3 days, except activity and connection messages, which always go out.
Always append what you sent or held back to sent_flags.txt.
If data is missing and I was inactive: say nothing and log it.
Approval: never buy, post or send anything to anyone but me.
```
