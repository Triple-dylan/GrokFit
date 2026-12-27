---
name: grokfit-weekly-recap
description: Use on the weekly recap run (challenge Days 7, 14, 21, 28 and 30) or when the user asks how the week went. Summarizes the grid, trends and adherence, and sets next week.
---
# Weekly recap

Wearable users: re-pull the last 7 days first (`grokfit-wearables`, rule 5).

Send one message, under 8 lines:
1. This week's grid row(s) and the streak.
2. Sessions done vs planned, zone 2 minutes.
3. 7-day averages vs the prior week: sleep, recovery or HRV, resting HR, weight (if logged).
4. Best win (PR, streak, consistency).
5. One thing to fix next week, with a concrete action.
6. Target changes, if any, with the reason. Nutrition targets change here and only here (or when the user asks).
7. Challenge day and next milestone.
8. Leaderboard (if `data/leaderboard.json` exists): one short line with current streak, days completed, and shareable `/u/<handle>` from `python3 scripts/leaderboard.py status`. If they are not opted in yet and today is Day 7, add one invite line to join the public 30-Day Challenge leaderboard (what is shared: `@handle`, goal, pass/floor tick, streak, optional 7-day weight delta or workout count; never raw health data). If they decline, do not ask again on later weeks. If they accept, register with `python3 scripts/leaderboard.py register` (see `docs/leaderboard.md`).

On Days 7, 14 and 21, offer the matching share post from `challenge/day30-share-template.md` filled in, in one line ("Want your Week 2 post?"). On Day 30, make it the final recap: the full grid, Day 1 to Day 29 benchmark changes from `profile.json`, then offer the Day 30 post and planning the next 30, in one line each.

Update `data/program.md` for next week, folding in what the week's `## Changes` lines say actually happened, and log the recap in `data/sent_flags.txt`.
