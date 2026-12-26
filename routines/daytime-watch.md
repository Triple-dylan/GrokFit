# Daytime watch routine

Paste this as one message to your Bot. The times catch lunchtime and afternoon workouts so you hear about them the same day; shift them to fit your schedule.

```text
Create a routine for this Bot called "GrokFit daytime watch".
Schedule: every day at 11:00 AM, 2:00 PM and 5:00 PM.
When it runs: use the grokfit-daily-checkins skill, daytime watch section. Check the wearable connection first. If my wearable is Whoop: run python3 /workspace/grokfit/skills/wearables/devices/whoop.py --refresh once, then pull with whoop.py get. If Fitbit or Pixel Watch: run python3 /workspace/grokfit/skills/wearables/devices/fitbit.py --refresh once, then pull with fitbit.py get / get-all. If Whoop exits with code 2 / "WHOOP AUTH FAILED: re-authorize", Fitbit exits with code 2 / "FITBIT AUTH FAILED: re-authorize" (or code 4 account not linked), or any connection fails: do not replay a dead token; re-authorize right away per grokfit-wearables. If you cannot finish login on your own, ask me the same day. Never pause this routine or make "reconnect" the whole message.
Pull my workouts since the last run (scored records only) and dedupe with /workspace/grokfit/data/watch_seen.txt. For each new meaningful workout (a lift, a sport, a ride or run, 20+ minutes, or notable strain), message me the same day: what it was (sport, duration, strain, heart rate, zone 2 minutes), what it counts for this week and whether it covers today's Move, and how the rest of today and my next session change given this morning's recovery. Fix mislabeled or unlabeled sports; ask me only if you can't tell what it was. Edit program.md with a dated reason and add the workout to log.csv.
Also flag if today's strain has run far past what my recovery called for. Otherwise stay silent.
Activity messages are exempt from the no-repeat rule. Always append to sent_flags.txt and watch_seen.txt.
Approval: never buy, post or send anything to anyone but me.
```
