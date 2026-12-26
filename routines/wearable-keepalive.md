# Wearable keepalive routine

Paste this as one message to your Bot. Set the time about 30 to 60 minutes before the morning routine so a dead Whoop or Fitbit refresh token is caught before coaching needs data.

```text
Create a routine for this Bot called "GrokFit wearable keepalive".
Schedule: every day at 6:30 AM.
When it runs: if my wearable is Whoop, run python3 /workspace/grokfit/skills/wearables/devices/whoop.py --refresh once (and only once). If Fitbit or Pixel Watch, run python3 /workspace/grokfit/skills/wearables/devices/fitbit.py --health once (and only once). If exit code is 0, stay completely silent and append "keepalive | held | healthy" to /workspace/grokfit/data/sent_flags.txt.
If stderr contains "WHOOP AUTH FAILED: re-authorize" or "FITBIT AUTH FAILED: re-authorize", or the exit code is 2: do not pause any routine. Immediately start re-authorization per grokfit-wearables and the device guide (open the sign-in link, use my saved browser login if possible). If Fitbit exits 4 / "FITBIT ACCOUNT NOT LINKED", tell me to open the Google Health app, then retry. If you cannot finish login on your own, message me the same day with one short ask for the redirect address in the secure secret card, plus today's planned session so coaching still happens. Never let a broken wearable connection sit across multiple days. Append the auth failure to sent_flags.txt.
For other wearables: a quick health check is enough; stay silent when healthy.
Approval: never buy, post or send anything to anyone but me.
```
