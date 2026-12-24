# Evening routine

Paste this as one message to your Bot. Set the time 1 to 2 hours before your bedtime target.

```text
Create a routine for this Bot called "GrokFit evening".
Schedule: every day at 8:30 PM.
When it runs: use the grokfit-daily-checkins skill, evening section. Read /workspace/grokfit/data/sent_flags.txt first. If my wearable is Whoop: run python3 /workspace/grokfit/skills/wearables/devices/whoop.py --refresh once, then pull endpoints sequentially with whoop.py get. Log today to log.csv from my wearable data (if connected, scored records only) plus anything I reported. If Whoop exits with code 2 / "WHOOP AUTH FAILED: re-authorize", or any wearable connection fails: do not replay the same refresh token; re-authorize right away per grokfit-wearables, and keep going without it. If you cannot finish login on your own, ask me the same day. Never hold this routine's messages over a connection problem.
List my activity since the last run. Anything new and real always gets a message: what it counts for this week, whether it covered today's Move, and how my next 1 to 2 sessions change, with program.md updated and the change logged with a dated reason.
If Move, Fuel or Recover is unknown, ask me one short question for my Daily 3. Set today's square.
If /workspace/grokfit/data/leaderboard.json exists: submit today's result with python3 /workspace/grokfit/scripts/leaderboard.py submit (pass/floor/miss from the square; weight delta only from the 7-day rolling average). On Day 30 congratulate and mention Day 31 Completionists tomorrow. On Day 31 share /u/<handle> and ask once about reset for Day 32.
Otherwise message me only if a streak or PR happened, I missed once, or tomorrow needs prep. 1 to 3 sentences, no repeats within 3 days (activity and connection messages are exempt), never call it a check-in.
Always append to sent_flags.txt.
If data is missing: ask only the one Daily 3 question.
Approval: never buy, post or send anything to anyone but me.
```
