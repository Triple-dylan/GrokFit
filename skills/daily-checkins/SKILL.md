---
name: grokfit-daily-checkins
description: Use for the morning, daytime watch and evening routine runs, when the user texts "today" or logs their day, and when they ask how they are trending. Logs the Daily 3, keeps the grid, tracks trends, responds to real activity, and decides whether a message is worth sending.
---
# Daily check-ins

Silent by default, with one exception: real activity always gets a response. Never say "check-in".

If the wearable connection fails on any run: retry once (Whoop: only through `whoop.py`, never by replaying the same single-use refresh token), then re-authorize immediately (`grokfit-wearables`, rule 6). Treat Whoop exit code 2 / `WHOOP AUTH FAILED: re-authorize` as the auth-failure signal. If you cannot complete login with the saved browser session, ask the user the same day. Never leave a broken connection sitting across multiple days. Never pause the run or make "reconnect" the whole message. Coach from `program.md` and ask one question about what they did.

## Morning
1. Whoop users: run `whoop.py --refresh` once before any multi-endpoint pull, then fetch paths one at a time with `whoop.py get` (`devices/whoop.md`). Get last night's data: wearable (`grokfit-wearables`, re-pull the last 3 days, scored records only) or the user's manual log. If a rescore changed a number you already reported, correct it.
2. List everything since the last run: wearable workouts, strain or training load vs the 7-day average, steps, and anything the user said in chat. Real activity gets an activity response (below), always.
3. Compare to 7-day and 28-day baselines.
4. Decide today's session using the adjust rules in `grokfit-program-generator`.
5. Beyond the activity response, message only if: the plan changed, a metric is outside baseline 2+ days, today is a milestone day (1, 7, 14, 21, 29, 30), or `morning_messages` is `daily`. Include the session, its floor version, and the day's focus from `challenge/outline.md`.

## Activity response (always send)
Whenever a run finds real activity, a scored wearable workout or something the user said they did, send a short message covering:
1. What it was: sport, duration, strain or effort, heart rate, zone 2 minutes. Fix mislabeled or unlabeled sports first (`grokfit-wearables`, rule 7).
2. What it counts for this week: a strength session, zone 2 minutes, or conditioning, and whether it covers today's Move.
3. How the next 1 to 2 sessions change, given current recovery.

Then update `data/program.md` (the unplanned activity rule in `grokfit-program-generator`), log the change with the date and reason, and add the workout to `data/log.csv`. Activity responses are exempt from the no-repeat window and from every quiet rule. Nutrition targets still change only at the weekly recap.

## "today"
Reply with today's session, its floor version, the day's focus, and Daily 3 status so far.

## Daytime watch
Runs a few times during the day (around 11 AM, 2 PM and 5 PM) so a midday workout gets a same-day response instead of waiting for the evening.
1. Check the connection first. Whoop: `whoop.py --refresh` once, then `get`. On failure, retry once (not with the same Whoop refresh token) then re-authorize immediately.
2. Pull workouts since the last run. Dedupe with `data/watch_seen.txt`: one line per workout ID already handled; skip those, append new ones.
3. A new scored workout is meaningful if it is a lift, a sport, a ride or run, 20+ minutes, or notable strain (on Whoop, strain 6 or higher). For each meaningful workout, send the activity response, shaped around the rest of today and the next session given this morning's recovery.
4. Also flag when the day's strain has run far past what recovery called for (for example recovery under 50 and strain already over 12): suggest how to close out the day.
5. Otherwise end silently. Append to `sent_flags.txt` either way.

## Evening
1. Whoop users: `whoop.py --refresh` once, then sequential `get` calls. Log the day to `data/log.csv` (columns in `challenge/log-schema.csv`) from wearable data plus anything the user reported.
2. List activity since the last run; anything new and real gets the activity response, even if the daytime watch was quiet or offline.
3. If any of Move, Fuel or Recover is unknown, ask one short question: "Daily 3 today? (all 3 / floor / which ones / missed)".
4. Set the square: green if all 3 done, yellow if anything done, blank if nothing.
5. Leaderboard (opt-in only): if `data/leaderboard.json` exists, push today's result with `python3 scripts/leaderboard.py submit --date YYYY-MM-DD --status <pass|floor|miss>`. Map green to `pass`, yellow to `floor`, blank to `miss`. For `--weight-delta-lb`, use the change in the 7-day rolling weight average only (never a single weigh-in). Optionally pass `--workouts-count` for the week's scored sessions. Never send raw health metrics. Then run `python3 scripts/leaderboard.py status` when you need the day number:
   - **Day 30:** congratulate them on finishing the 30-day rolling window; say they will appear in the Day 31 Completionists showcase tomorrow.
   - **Day 31:** share their `/u/<handle>` link so they can post the finished grid on X and challenge friends. Ask once if they want to reset for a fresh 30-day rolling cycle on Day 32 (`python3 scripts/leaderboard.py reset` if yes).
6. Otherwise message only if: a streak or PR happened, they missed once (remind them: never miss twice, floor day counts), or tomorrow needs prep (benchmark day, gear, food, earlier bedtime).

## Grid and streak
- Grid: 6 squares per row from `square` (green 🟩, yellow 🟨, blank ⬜).
- Streak: consecutive days with green or yellow. One blank day is a warning, two in a row resets it.

## Trend tracking
- 7-day averages for sleep, HRV, resting HR, recovery, weight, protein, steps, sessions.
- Flag direction changes, not noise. Weight: 7-day average only, never comment on a single weigh-in.
- Add value beyond the wearable app: connect training load, sleep timing and food to the numbers.

## No repeats
Before sending, read `data/sent_flags.txt`. Skip topics sent in the last 3 days unless materially changed or a milestone. Exempt: activity responses and connection failures, which always go out. Append `date AM|midday|PM | topic | sent or held | gist` for every flag.
