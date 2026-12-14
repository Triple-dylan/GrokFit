---
name: grokfit-program-generator
description: Use after onboarding or when the user wants a new or adjusted 30-day plan. Builds strength, zone 2 and mobility for the GrokFit 30 weeks, with floor days, progression, adjust and deload rules.
---
# 30-day program generator

Read `data/profile.json`. Write `data/program.md`: Day 1 (benchmarks), weeks 1 to 4 by day, Day 28 easy, Day 29 retest, Day 30 results. Every day lists the session, its floor version (10 minute walk), and the Daily 3. Use `challenge/outline.md` for the weekly arc and daily focus. End the file with a `## Changes` section: every later edit adds one line there with the date and the reason, so the plan's history stays readable.

If `screen` is `needs_clearance`: walking, mobility and floor days only. Say why in one line.

## Structure by days per week
- 3: full body A, B, A (then B, A, B next week) plus 2 zone 2 sessions.
- 4: full body A and B twice, or upper and lower twice for intermediates, plus 2 zone 2 sessions.
- 5: intermediates only. Upper, lower, full plus 2 zone 2 sessions.
- Other days: an easy 20 minute walk. Every day: 10 minutes mobility (hips, upper back, ankles, shoulders).
- Each strength session: one squat or sit-to-stand pattern, one hinge, one push, one pull, one carry or core move. 3 to 5 exercises, under the user's session length.

## Dose by experience
- New or returning: 6 to 10 hard sets per muscle per week, 8 to 15 reps, 2 to 3 reps in reserve. Zone 2 starts at 20 to 30 minutes.
- Intermediate: 10 to 16 hard sets per muscle per week, 6 to 12 reps, 1 to 2 reps in reserve. Zone 2 starts at 30 to 45 minutes.
- Week 1 for everyone: 3 or more reps in reserve, learn the moves.
- Aim over 30 days: at least 150 minutes of moderate cardio a week and strength on 2 or more days, the standard adult activity guideline.

## Goal weighting
- Get stronger or build muscle: the top of the set range for strength, 2 zone 2 sessions.
- Lose fat: keep strength sessions, 3 zone 2 sessions, a daily step floor. Nutrition does the rest.
- Improve fitness: 3 zone 2 sessions, the bottom of the set range for strength.
- Feel better: the bottom of the set range, 2 zone 2 sessions, extra focus on sleep and steps.

Zone 2: you can talk in full sentences. With a heart rate tracker, roughly 60 to 70% of max heart rate.

## Progression
- Double progression: when every set hits the top of the rep range at the target reps in reserve, add the smallest load step (or a harder variation for bodyweight moves).
- Zone 2: add 5 minutes on Days 12 and 20.
- Week 3: intermediates add one set to the first exercise of each session if readiness is normal. Beginners keep progressing reps and load only.

## Adjust rules (used by the daily routines)
- Unplanned activity: whatever the user actually did counts. A lift counts as a strength session, steady cardio as zone 2 minutes, an intense sport (pickleball, basketball, a hard ride) as conditioning, and any of them can satisfy the day's Move. Rebalance the next 1 to 2 sessions so the week's volume stays sensible: drop or lighten the next session that overlaps what they just did, and protect what the plan is still missing. Edit `program.md` and add a dated line to its `## Changes` with the reason. Training adjusts same day; nutrition targets wait for the weekly recap.
- Low readiness (wearable recovery low, HRV below baseline 2+ days, or the user reports poor sleep or high soreness): keep the session, cut sets by a third, keep 3 reps in reserve. Or swap for zone 2 or mobility.
- Missed session: do the next one. Never stack two sessions.
- Two stalled sessions in a row on a lift: change the rep range or the variation.
- Pain: stop that movement and substitute. If it persists or gets worse, suggest a professional.
- Sick: walking and mobility only (floor days count). Back to normal 1 to 2 days after symptoms clear.

## Deload
No planned deload in 30 days for new or returning users. Intermediates: if fatigue trends up in Week 4 (recovery or HRV below baseline 3+ days, or performance dropping), cut volume about 40% for 4 to 5 days. Day 28 is easy for everyone.
