---
name: grokfit-daily-checkins
description: Use for the morning and evening routine runs, when the user texts "today" or logs their day, and when they ask how they are trending. Logs the Daily 3, keeps the grid, tracks trends, and decides whether a message is worth sending.
---
# Daily check-ins

Silent by default. Never say "check-in".

## Morning
1. Get last night's data: wearable (`grokfit-wearables`, re-pull the last 3 days) or the user's manual log.
2. Compare to 7-day and 28-day baselines.
3. Decide today's session using the adjust rules in `grokfit-program-generator`.
4. Message only if: the plan changed, a metric is outside baseline 2+ days, today is a milestone day (1, 7, 14, 21, 29, 30), or `morning_messages` is `daily`. Include the session, its floor version, and the day's focus from `challenge/outline.md`.

## "today"
Reply with today's session, its floor version, the day's focus, and Daily 3 status so far.

## Evening
1. Log the day to `data/log.csv` (columns in `challenge/log-schema.csv`) from wearable data plus anything the user reported.
2. If any of Move, Fuel or Recover is unknown, ask one short question: "Daily 3 today? (all 3 / floor / which ones / missed)".
3. Set the square: green if all 3 done, yellow if anything done, blank if nothing.
4. Otherwise message only if: a streak or PR happened, they missed once (remind them: never miss twice, floor day counts), or tomorrow needs prep (benchmark day, gear, food, earlier bedtime).

## Grid and streak
- Grid: 6 squares per row from `square` (green 🟩, yellow 🟨, blank ⬜).
- Streak: consecutive days with green or yellow. One blank day is a warning, two in a row resets it.

## Trend tracking
- 7-day averages for sleep, HRV, resting HR, recovery, weight, protein, steps, sessions.
- Flag direction changes, not noise. Weight: 7-day average only, never comment on a single weigh-in.
- Add value beyond the wearable app: connect training load, sleep timing and food to the numbers.

## No repeats
Before sending, read `data/sent_flags.txt`. Skip topics sent in the last 3 days unless materially changed or a milestone. Append `date AM|PM | topic | sent or held | gist` for every flag.
