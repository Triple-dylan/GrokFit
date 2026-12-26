# Wearable keepalive routine

Paste this as one message to your Bot. Set the time about 30 to 60 minutes before the morning routine so a dead Whoop refresh token or Garmin bearer is caught before coaching needs data.

```text
Create a routine for this Bot called "GrokFit wearable keepalive".
Schedule: every day at 6:30 AM.
When it runs: if my wearable is Whoop, run python3 /workspace/grokfit/skills/wearables/devices/whoop.py --refresh once (and only once). If my wearable is Garmin, run python3 /workspace/grokfit/skills/wearables/devices/garmin.py --refresh once (and only once). If exit code is 0, stay completely silent and append "keepalive | held | healthy" to /workspace/grokfit/data/sent_flags.txt.
If stderr contains "WHOOP AUTH FAILED: re-authorize" or "GARMIN AUTH FAILED: re-authorize" or the exit code is 2: do not pause any routine. Immediately start re-authorization per grokfit-wearables and the matching device guide (Whoop: open the sign-in link, use my saved browser login if possible; Garmin: ask for a new Personal API key via the secure secret card). If you cannot finish login on your own, message me the same day with one short ask for the redirect address or Personal API key in the secure secret card, plus today's planned session so coaching still happens. Never let a broken Whoop or Garmin connection sit across multiple days. Append the auth failure to sent_flags.txt.
For other wearables: a quick health check is enough; stay silent when healthy.
Approval: never buy, post or send anything to anyone but me.
```
