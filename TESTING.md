# GrokFit user-zero test

Run the kit end to end on your own Grok Bot before anyone else does. About 30 minutes on day one, then a few minutes a day. Tick each box; when something breaks, log it (see the bottom).

## Before you start
- [ ] Use a fresh Bot ("GrokFit Coach") so other chats don't muddy the test.
- [ ] Have your Whoop developer app open: Client ID, Client Secret, and the exact redirect URI. Confirm the app has the **offline** scope.
- [ ] While the repo is private, your Bot needs GitHub access to it (connected GitHub account). No access? Attach the kit as a zip instead.

## 1. Setup message
- [ ] Send: `Set up GrokFit from https://github.com/Triple-dylan/grokfit. Read SETUP-FOR-YOUR-BOT.md in that repo, follow it, then onboard me.` (With a zip: `Set up GrokFit from the attached zip. Read SETUP-FOR-YOUR-BOT.md in it, follow it, then onboard me.`)
- [ ] It gives a 3-line plan, says it's not medical advice and that other Bots can read `/workspace`, then **waits for your yes**.

## 2. Install
- [ ] Files land in `/workspace/grokfit/` (ask: "list /workspace/grokfit").
- [ ] It confirms the Coach rules in one line.
- [ ] Six private skills exist and are **on** for this Bot (check **Connect apps > Private skills**).

## 3. Onboarding
- [ ] Safety screen comes first, one question at a time. Answer no to all eight.
- [ ] Profile questions, one at a time. Suggested answers: your real goals and schedule, units lb, protein in grams, **target 160 g** (check it keeps yours rather than computing one), wearable Whoop, your real bedtime and wake time, morning messages on change.
- [ ] It restates the profile in 3 lines.
- [ ] Check `data/profile.json` (`screen: clear`, `protein_target_g: 160`), an empty `log.csv` with the header, and `sent_flags.txt`.
- [ ] `data/program.md` has Day 1 benchmarks, four weeks, Day 28 easy, Day 29 retest, Day 30 results, each day with a floor version.

## 4. Whoop
- [ ] It says Whoop's one-line limit, then offers to connect.
- [ ] Every secret (ID, secret, redirect URI, the returned address) goes through the **secure secret card**. If it ever asks in chat, that's a bug: don't paste, log it.
- [ ] After you approve on Whoop and paste the redirect address, it shows last night's sleep hours, recovery %, HRV and resting HR.
- [ ] Spot-check those four numbers against the Whoop app. Sleep may differ slightly (in bed minus awake).
- [ ] Ask "pull my last 7 days". It should page through and skip unscored days without guessing.
- [ ] Next morning: it still pulls data without asking you to reconnect (proves the refresh token works).

## 5. Routines
- [ ] It proposes all three in one message: morning = wake + 45 min, evening = bedtime minus 2 h, weekly recap 6:00 PM daily.
- [ ] **Settings > Bot > Timezone** is America/Chicago.
- [ ] To test without waiting, ask it to run "GrokFit morning" now. It should stay silent unless something qualifies (Day 1 is a milestone, so expect a short message) and still append to `sent_flags.txt`.

## 6. First daily check-in
- [ ] Text "today": session, floor version, day's focus, Daily 3 status.
- [ ] Let the evening routine fire (or run it). If Daily 3 is unknown, it asks one question. Reply "all 3", then later test "floor" and "missed".
- [ ] A row appears in `log.csv` with Whoop columns filled and `square` set. Nothing invented in blank columns.
- [ ] It never says "check-in" and doesn't repeat a topic it sent in the last 3 days.

## 7. Weekly recap dry run
- [ ] Say: "Pretend today is Day 7 and run the weekly recap with my data so far. Don't change program.md."
- [ ] Under 8 lines: grid and streak, sessions vs plan, trends, one win, one fix, any target change with a reason, next milestone. Offers the Week 1 post in one line.
- [ ] Ask "show my grid": 6 squares per row.

## When something breaks
Add a line to a note (not the repo): **day, step, what you said, what it did, what you expected, screenshot**. Mark each: blocker (can't continue), wrong (bad number or advice), rough (worked but confusing). Send the list back and the kit gets fixed before launch. Never paste tokens or secrets into the note.
