# Wearable keepalive routine

Paste this as one message to your Bot. Set the time about 30 to 60 minutes before the morning routine so a dead Whoop connection is caught before coaching needs data. Prefer a clock time that is **not** exactly on :00 / :15 / :30 / :45 when possible (Whoop's token endpoint is busier on those boundaries).

```text
Create a routine for this Bot called "GrokFit wearable keepalive".
Schedule: every day at 6:30 AM.
When it runs: if my wearable is Whoop, run python3 /workspace/grokfit/skills/wearables/devices/whoop.py --health once (and only once). Do not use --refresh or --force-refresh for keepalive: --health does a lightweight GET when the access token is still valid and only refreshes if access is near expiry or the GET returns 401. If exit code is 0, stay completely silent and append "keepalive | held | healthy" to /workspace/grokfit/data/sent_flags.txt.
If stderr contains "WHOOP AUTH FAILED: re-authorize", --status shows auth_dead=yes, or the exit code is 2: do not pause any routine. Do not retry the same refresh token. Immediately start re-authorization per grokfit-wearables and devices/whoop.md (open the sign-in link, use my saved browser login if possible). If you cannot finish login on your own, message me the same day with one short ask for the redirect address in the secure secret card, plus today's planned session so coaching still happens. Never let a broken Whoop connection sit across multiple days. Append the auth failure to sent_flags.txt.
For other wearables: a quick health check is enough; stay silent when healthy.
Approval: never buy, post or send anything to anyone but me.
```
