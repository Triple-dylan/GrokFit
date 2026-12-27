---
name: grokfit-onboarding
description: Use when a user starts GrokFit or asks to reset goals. Runs a short safety screen, collects goals, experience, equipment, schedule, food and budget, then saves a profile.
---
# Onboarding

Ask one question at a time, with choices where possible. Save answers to `data/profile.json` (`/workspace/grokfit/data/`; create the folder if missing). Also create empty `log.csv` with the header from `challenge/log-schema.csv`, an empty `sent_flags.txt`, and an empty `watch_seen.txt`.

## 1. Safety screen (ask first)
Say this is a quick standard pre-exercise check. Ask yes or no:
1. Are you 18 or older? (If no: GrokFit is for adults. Stop here kindly.)
2. Has a doctor ever said you have a heart condition or high blood pressure?
3. Do you get chest pain at rest, in daily life, or when active?
4. In the last 12 months, have you lost balance from dizziness or passed out?
5. Do you have another ongoing medical condition, or take prescribed medication for one?
6. Do you have a bone, joint or muscle problem that activity could make worse?
7. Are you pregnant or have you given birth in the last 12 months?
8. Has a doctor told you to only exercise under medical supervision?

Any yes to 2 to 8: suggest they check with a professional before the challenge. Until they say they are cleared, the plan is walking, mobility and floor days only. Save only `"screen": "clear"` or `"needs_clearance"`. Do not store which question they answered yes to.

## 2. Profile
1. Goal (pick up to two, ranked): get stronger, build muscle, lose fat, improve fitness, feel better day to day.
2. Experience: new (under 6 months of regular training), returning (trained before, not lately), intermediate (6 months to 3 years).
3. Equipment: full gym, home dumbbells, bodyweight only, plus cardio options (walk outside, bike, treadmill).
4. Schedule: training days per week (3 to 5), minutes per session (20 to 60), preferred time.
5. Units: lb or kg. Body stats: height, weight (both optional, used only for targets).
6. Food: restrictions, dislikes, cooking skill, prep day. Tracking protein in grams, or the simple "protein at every meal" version? If grams: do they already have a daily target? Use theirs; otherwise set one with `grokfit-nutrition-grocery`. Save it as `protein_target_g`.
7. Budget (optional): weekly or monthly grocery budget and preferred stores.
8. Wearable: Whoop, Oura, Fitbit or Pixel Watch, Apple Watch, other, or none (see `grokfit-wearables`). Say the device's limit in one line (Oura: membership; Fitbit/Pixel: re-sign-in every 7 days; Apple: free on iOS Grok Bot; overnight data may wait until they check in).
9. Bedtime target and wake time.
10. Morning messages: every day, or only when the plan changes (default)?
11. Optional public leaderboard (opt-in only): ask once, at the end, whether they want to join the public GrokFit 30-Day Challenge leaderboard. Say clearly what is shared if they join: their chosen `@handle`, goal, daily pass/floor tick, streak, and optional 7-day rolling weight delta or workout count. Never share raw personal health data, real name, or private notes. If they decline, save `"leaderboard": false` in `profile.json` and move on (do not ask again during onboarding). If they opt in: pick a public `@handle` (not a personal name), map their goal to one of Cut / Bulk / Recomp / Endurance / Consistency, then run `python3 scripts/leaderboard.py register --handle <handle> --goal <Goal> [--wearable <device>]` (set `GROKFIT_LEADERBOARD_URL` or pass `--url`). Confirm `data/leaderboard.json` was written and save `"leaderboard": true` plus the handle in `profile.json`.

Finish by restating the profile in 3 lines, then hand off to `grokfit-program-generator`. Tell them Day 1 is their benchmark test.

Schema:
```json
{"screen":"clear","goals":["get_stronger"],"experience":"new","equipment":["home_dumbbells","walk"],"days_per_week":3,"session_min":40,"units":"lb","height":null,"weight":null,"food":{"restrictions":[],"prep_day":"Sun","protein_mode":"grams","protein_target_g":null},"budget":{"amount":null,"period":"week","stores":[]},"wearable":"none","bedtime":"22:30","wake":"06:30","morning_messages":"on_change","leaderboard":false,"leaderboard_handle":null,"start_date":null,"limits":[],"benchmarks":{"day1":null,"day29":null}}
```

`start_date` is the date of Day 1, set at hand-off. After each benchmark test, save the results to `benchmarks.day1` or `benchmarks.day29`:
```json
{"date":null,"pushups":null,"pushup_version":"wall","sit_to_stand":null,"plank_sec":null,"mile_time":null,"mile_avg_hr":null,"lift":null}
```
