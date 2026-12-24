# GrokFit 30-Day Challenge leaderboard (optional)

Opt-in public leaderboard for the rolling 30-day challenge. Off by default. Works the same whether you clone from GitHub or Cursor Origin / Grok Build.

## Timeline
- **Days 1 to 30:** rolling window. Daily pass / floor / miss ticks update streak and rank.
- **Day 31:** Completionists showcase (finished grid is public on your profile).
- **Day 32:** automatic reset path for a fresh 30-day cycle (`leaderboard.py reset`).

## Privacy
Shared only if you opt in: chosen `@handle`, goal (Cut / Bulk / Recomp / Endurance / Consistency), daily pass/floor tick, streak, and optional 7-day rolling weight delta or workout count.

Never shared: real name, tokens, raw wearable metrics, private notes, or health data beyond those aggregates.

Local credentials live in `data/leaderboard.json` (gitignored). Never commit that file.

## Helper
Zero-dependency script: `scripts/leaderboard.py`.

```text
# Base URL: GROKFIT_LEADERBOARD_URL, or --url, or the url saved after register
export GROKFIT_LEADERBOARD_URL="https://YOUR_LEADERBOARD_HOST"

python3 scripts/leaderboard.py register --handle myhandle --goal Cut [--wearable whoop]
python3 scripts/leaderboard.py submit --date 2026-01-15 --status pass [--weight-delta-lb -0.8] [--workouts-count 4]
python3 scripts/leaderboard.py status
python3 scripts/leaderboard.py reset
```

Bot wiring: onboarding asks once; evening check-ins submit when opted in; weekly recap shows streak and `/u/<handle>`, and invites once on Day 7 if not joined yet. Details in `skills/onboarding`, `skills/daily-checkins`, and `skills/weekly-recap`.

## Tests
```text
python3 -m unittest tests.test_leaderboard -v
```
