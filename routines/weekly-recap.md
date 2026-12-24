# Weekly recap routine

Paste this as one message to your Bot. It runs daily but only speaks on challenge Days 7, 14, 21, 28 and 30 (then Day 35, 42 and so on), so recaps line up with the milestones whatever day you started.

```text
Create a routine for this Bot called "GrokFit weekly recap".
Schedule: every day at 6:00 PM.
When it runs: read /workspace/grokfit/data/profile.json and log.csv. If today is not GrokFit 30 Day 7, 14, 21, 28 or 30 (or a multiple of 7 after Day 30), stop without messaging.
Otherwise use the grokfit-weekly-recap skill. With a wearable, re-pull the last 7 days first to catch rescored data. If my wearable is Whoop: run python3 /workspace/grokfit/skills/wearables/devices/whoop.py --refresh once first, then sequential whoop.py get calls. Send one message under 8 lines: grid and streak, sessions vs plan, trends vs last week, one win, one fix, any target change with its reason, current day and next milestone. If leaderboard.json exists, include streak, days completed, and /u/<handle>. If not opted in and today is Day 7, offer one short invite (do not nag later weeks). Update program.md for next week. If my prep day is coming up, offer the grokfit-nutrition-grocery list in one line. Log to sent_flags.txt.
Approval: never buy, post or send anything to anyone but me.
```
