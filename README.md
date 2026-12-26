# GrokFit

An open-source kit that turns your Grok Bot into a 30-day coach: it writes your plan, tracks your trends, and stays quiet unless something matters. Built around the **GrokFit 30 challenge** (#GrokFit30).

No wearable needed. Whoop, Oura, Fitbit, Pixel Watch, Apple Watch and Garmin are supported; everything else works from a 10-second daily log.

## Wearable support
| Device | Support | Know before you start |
|---|---|---|
| Whoop | Full | Needs your own free Whoop developer app (setup walks you through it). Use `whoop.py` for every refresh and pull so rotating refresh tokens stay healthy. |
| Oura Ring | Full | Needs an active Oura Membership (Gen3 and newer). |
| Fitbit or Pixel Watch | Works | Google makes personal apps sign in again every 7 days. Your Bot reminds you. |
| Apple Watch | Works | Needs a paid iPhone app (Health Auto Export, about $7 a year). iOS can delay syncs. |
| Garmin | Full | Needs a free Garmin Connect Personal API key (setup walks you through it). Use `garmin.py` for every token exchange and pull. Business Health API is not for individuals. |
| Anything else | Manual | A 10-second daily log, or an export file you drop in. |

Guides: `skills/wearables/devices/`.

## The challenge in one line
30 days. Do your **Daily 3** (Move, Fuel, Recover). Test yourself on Day 1 and Day 29. Never miss twice. Share your grid on Day 30.

See `challenge/outline.md`.

## Runs inside your Grok Bot
GrokFit is not an app or a server. It is a set of instructions, skills and routines that your own Grok Bot runs, in the Grok Bot app. Use the Bot you already have, or make one just for GrokFit.

## What's inside
- `SETUP-FOR-YOUR-BOT.md`: the steps your Bot follows to set itself up.
- `bot/profile.md`: the GrokFit Coach rules your Bot remembers.
- `skills/`: six skills (onboarding, program generator, daily check-ins, nutrition and grocery, weekly recap, wearables).
- `routines/`: five routines (wearable keepalive, morning, daytime watch, evening, weekly recap), each a message you paste.
- `skills/wearables/devices/whoop.py`: hardened Whoop OAuth helper (locked refresh, atomic token writes, clear auth-failure exit).
- `skills/wearables/devices/garmin.py`: hardened Garmin Personal API helper (locked bearer exchange, atomic token writes, clear auth-failure exit).
- `challenge/`: the 30-day outline, benchmark tests, CSV log schema, share templates.
- `TESTING.md`: a user-zero checklist for trying the kit end to end.

## Quick start: one message
Send this to your Grok Bot (your own, or a new one you make for GrokFit):

```text
Set up GrokFit from https://github.com/Triple-dylan/grokfit. Read SETUP-FOR-YOUR-BOT.md in that repo, follow it, then onboard me.
```

Your Bot downloads the kit, saves the skills, runs a short safety screen and a few questions, writes your 30-day plan, and creates its routines around your schedule. Day 1 is your benchmark test.

### Manual setup (if your Bot can't open the repo)
1. **Pick a Bot.** Use your own, or choose **New Bot** (the + button) and name it "GrokFit Coach".
2. **Give it the job.** Paste `bot/profile.md` (below the line) as a message.
3. **Give it the challenge files.** Attach the three files in `challenge/` and say: `Save these in /workspace/grokfit/challenge/`.
4. **Add the skills.** For each folder in `skills/`, paste the whole `SKILL.md` and end with: `Save this as a private skill called <name>` (the `name:` at the top). Then open **Connect apps > Private skills** and turn all six on for this Bot.
5. **Start.** Say "start GrokFit" to run onboarding.
6. **Add the routines.** Paste the message in each file in `routines/`, one at a time, with your own times.
7. **Check your time zone** in **Settings > Bot > Timezone**.
8. **Optional: connect a wearable.** Attach your device's guide from `skills/wearables/devices/` and say "connect my wearable".

What to expect day to day: the Bot messages you when your plan changes, on milestone days, or once in the evening if you have not logged your Daily 3. Whenever you actually work out, it tells you the same day what the session counts for this week and how your plan shifts. If your wearable disconnects, the Bot fixes the connection itself and keeps coaching in the meantime. Reply in a few words ("all 3", "floor", "missed"). Say "today" any time to see today's session.

## Your data
GrokFit keeps its files in `/workspace/grokfit/data/` on your Bot's computer. Every Bot on your account can read `/workspace`, so if you run other Bots, they can see this folder too. Wearable keys go in the secure secret card, never in chat. Nothing in this repo holds personal data; never commit yours.

## Safety and disclaimer
GrokFit is not medical advice and is not for anyone under 18. Talk to a qualified professional before starting a new training or nutrition program, especially if you are pregnant or postpartum, have a heart, blood pressure, joint or other health condition, take prescribed medication, or have a history of disordered eating. Stop and get help for chest pain, dizziness, fainting, unusual shortness of breath, or pain that gets worse.

## Contributing
PRs welcome: new programs, wearable integrations, recipes, translations. Keep skills short, keep targets evidence-based, no em dashes, no fake stats. Open an issue first for big changes.

## License
MIT. See `LICENSE`.
