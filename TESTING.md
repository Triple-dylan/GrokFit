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
- [ ] It says Whoop's one-line limit, then offers to connect. It may also mention a managed marketplace connector (for example Memory.fit) as an optional alternative to local OAuth.
- [ ] Every secret (ID, secret, redirect URI, the returned address) goes through the **secure secret card**. If it ever asks in chat, that's a bug: don't paste, log it.
- [ ] After you approve on Whoop and paste the redirect address, it runs `whoop.py --exchange <code>`, confirms with `whoop.py --status` (age/expiry only, no token values in chat), and shows last night's sleep hours, recovery %, HRV and resting HR.
- [ ] Spot-check those four numbers against the Whoop app. Sleep may differ slightly (in bed minus awake).
- [ ] Ask "pull my last 7 days". It should run `whoop.py --refresh` once first, then page through with sequential `whoop.py get` calls, skipping unscored days without guessing. Parallel refreshes are a bug.
- [ ] Next morning: it still pulls data without asking you to reconnect (proves the refresh token works). Check `~/.grokfit/whoop/refresh.log` has a timestamped line and `tokens.json.prev` exists after a refresh.

## 4b. Fitbit or Pixel Watch (when testing Fitbit/Pixel instead of, or in addition to, Whoop)
- [ ] Before you start: Google Cloud project with Google Health API enabled, OAuth client (Testing, External), your email as a test user, and the three googlehealth readonly scopes. Sign in to the Google Health app on your phone first.
- [ ] Onboarding lists Fitbit or Pixel Watch and says the one-line limit (Google Health via `fitbit.py`, re-sign-in every 7 days, no recovery %).
- [ ] Every secret (Client ID, Client Secret, redirect URI, the returned address) goes through the **secure secret card**. If it ever asks in chat, that's a bug: don't paste, log it.
- [ ] After you approve on Google and paste the redirect address, it runs `fitbit.py --exchange <code>`, then `fitbit.py --check-link` and `fitbit.py --status` (age/expiry and day6_warning only, no token values in chat), and shows last night's sleep hours, steps, HRV and resting HR when present. `recovery_pct` stays blank.
- [ ] Spot-check those numbers against the Fitbit or Google Health app. Sleep uses minutes asleep (not time in bed).
- [ ] Ask "pull my last 7 days". It should run `fitbit.py --refresh` once first, then page with sequential `fitbit.py get` / `get-all` / `map-day` (sleep/exercise page size capped at 25). Parallel refreshes are a bug.
- [ ] Next morning: it still pulls without asking you to reconnect (proves access refresh works inside the 7-day window). Check `~/.grokfit/fitbit/refresh.log` and `tokens.json.prev`.
- [ ] Simulate day 6: set `refresh_obtained_at` in tokens.json to 6 days ago. `fitbit.py --status` must show `day6_warning=yes`. Evening run adds one reconnect line.
- [ ] Kill auth: overwrite the refresh token with junk, or set `refresh_obtained_at` to 8+ days ago. `fitbit.py --refresh` must print `FITBIT AUTH FAILED: re-authorize` and exit 2. Keepalive (`fitbit.py --health`) and morning must start re-auth the same day while still coaching.

## 5. Routines
- [ ] It proposes all five in one message: wearable keepalive ~30 to 60 min before morning (default 6:30 AM), morning = wake + 45 min, daytime watch = 11 AM / 2 PM / 5 PM, evening = bedtime minus 2 h, weekly recap 6:00 PM daily.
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

## 8. Break the connection on purpose
- [ ] Kill the wearable auth: revoke the app's access on the device's site (or overwrite the saved refresh token with junk) so the next refresh fails.
- [ ] Run `whoop.py --refresh` directly: stderr must include `WHOOP AUTH FAILED: re-authorize` and the exit code must be 2. It must not keep retrying the same refresh token.
- [ ] Run "GrokFit wearable keepalive" now. When healthy it stays silent; on auth failure it starts re-auth immediately and does not wait for the morning run.
- [ ] Run "GrokFit morning" now. It must: treat exit code 2 as auth failure, start re-authorizing on its own (open the sign-in link, use your saved browser login, ask you only for the one step it truly needs, like the redirect address in the secure secret card). If it cannot finish login alone, that ask happens the same day, not days later.
- [ ] The same message still coaches: today's session plus one question about what you did. A bare "reconnect your wearable" with no coaching is a bug.
- [ ] It never pauses or disables a routine, and the evening run still goes out. Any held message or paused routine is a bug. Leaving the broken connection quiet across multiple days is a bug.
- [ ] After you finish the re-auth step, the next run pulls data again with no further asks.

## 9. Busy weekend
- [ ] Over a weekend (or simulated days), do or log several unplanned sessions: an evening ride Friday, a long racket or paddle game Saturday, golf plus a hard spin Sunday.
- [ ] Every run after each one lists the new activity and sends a message: what it was, what it counts for this week (strength / zone 2 / conditioning, whether it covered that day's Move), and how the next 1 to 2 sessions change. Silence after real activity is a bug, even if a similar topic went out within 3 days.
- [ ] `program.md` reflects the changes, with a dated line and reason in `## Changes` for each.
- [ ] If the wearable mislabels a sport (pickleball as squash, or an unlabeled activity), the message names what you actually did, or asks one short question if it can't tell.
- [ ] If the wearable rescores a day (recovery or sleep jumps hours later), the next run corrects the earlier claim and the advice follows the new number.
- [ ] Nutrition targets did not move; only the training plan did.

## 10. Midday workout
- [ ] Do (or log on the wearable) a workout before noon on a day where the plan had something else.
- [ ] The daytime watch messages you by 5 PM the same day: what it was, what it counts for, how the rest of today and the next session change. Waiting until the evening run is a bug.
- [ ] The workout's ID lands in `data/watch_seen.txt`, and the 2 PM and 5 PM runs do not repeat it. The evening run logs it without re-announcing it.
- [ ] On a day with no new workout, all three watch runs stay silent and still append to `sent_flags.txt`.

## When something breaks
Add a line to a note (not the repo): **day, step, what you said, what it did, what you expected, screenshot**. Mark each: blocker (can't continue), wrong (bad number or advice), rough (worked but confusing). Send the list back and the kit gets fixed before launch. Never paste tokens or secrets into the note.
