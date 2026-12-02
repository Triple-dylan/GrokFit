# Morning routine

Paste this as one message to your Bot. Change 7:00 AM to 30 to 60 minutes after you usually wake up.

```text
Create a routine for this Bot called "GrokFit morning".
Schedule: every day at 7:00 AM.
When it runs: use the grokfit-daily-checkins skill, morning section. Read /workspace/grokfit/data/profile.json, program.md and sent_flags.txt first. Get last night's data (wearable: re-pull the last 3 days) or my manual log. Compare to my 7-day and 28-day baselines and decide today's session with the adjust rules in grokfit-program-generator.
Message me only if the plan changed, a metric has been outside baseline 2+ days, today is a GrokFit 30 milestone day, or morning_messages is "daily". 1 to 3 sentences: the session, its floor version and today's focus. Never call it a check-in. Never repeat a topic from the last 3 days.
Always append what you sent or held back to sent_flags.txt.
If data is missing: say nothing and log it.
Approval: never buy, post or send anything to anyone but me.
```
