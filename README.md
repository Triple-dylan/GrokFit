# GrokFit

**Turn your Grok Bot into a free 30-day fitness coach.** It writes your plan, keeps track of how you're doing, and only messages you when something is worth saying.

GrokFit is built around the **GrokFit 30 challenge** (#GrokFit30): 30 days, three small things a day, a test on Day 1 and Day 29, and a grid you can share at the end.

- No app to install and no server to run. GrokFit is a set of instructions your own Grok Bot follows.
- No wearable needed. Whoop, Oura, Fitbit, Pixel Watch and Apple Watch can feed in sleep and recovery data if you have one.
- Free and open source (MIT license).

> GrokFit is not medical advice and is for adults (18+). See [Safety](#safety).

## What it looks like

Example messages from a coach on Day 1 and Day 30. The numbers are made up.

**Day 1, morning**

> Day 1 of GrokFit 30. Today is your fitness test: push-ups, sit-to-stands, a plank and a mile, after a 5 minute warm-up. Rough day? A 10 minute walk still counts.

**Day 1, evening**, after you text your results

> Saved: 14 incline push-ups, 22 sit-to-stands, 0:48 plank, 13:10 mile. Same setup on Day 29. Want your Day 1 post?

**Day 30**

> You finished GrokFit 30. 🏁<br>
> 🟩🟩🟩🟩🟨🟩<br>
> 🟩🟩🟩🟩🟩🟩<br>
> 🟩🟨🟩🟩🟩🟩<br>
> 🟩🟩🟩🟨🟩🟩<br>
> 🟩🟩🟩🟩🟩🟩
>
> Day 1 to Day 29: push-ups 14 to 21, sit-to-stands 22 to 29, plank 0:48 to 1:15, mile 13:10 to 12:05.<br>
> 23 of 24 sessions done, and no missed days.<br>
> Want your Day 30 post, and a plan for the next 30?

## Contents
- [What it looks like](#what-it-looks-like)
- [Get started in 2 minutes](#get-started-in-2-minutes)
- [How the challenge works](#how-the-challenge-works)
- [Using GrokFit day to day](#using-grokfit-day-to-day)
- [Connect a wearable (optional)](#connect-a-wearable-optional)
- [Manual setup](#manual-setup)
- [Questions and fixes](#questions-and-fixes)
- [Your data and privacy](#your-data-and-privacy)
- [Safety](#safety)
- [Contributing](#contributing)
- [What's in this repo](#whats-in-this-repo)

## Get started in 2 minutes

**You need:** the Grok Bot app and a Bot. Use the one you have, or make a new one called "GrokFit Coach" (choose **New Bot**, the + button). A fresh Bot keeps GrokFit separate from your other chats.

1. **Send your Bot this message:**

   ```text
   Set up GrokFit from https://github.com/Triple-dylan/grokfit. Read SETUP-FOR-YOUR-BOT.md in that repo, follow it, then onboard me.
   ```

2. **Say yes to its plan.** It tells you in 3 short lines what it will add (coach rules, 6 skills, 5 routines) and waits for your OK.
3. **Answer a few questions.** First a short safety check, then your goals, schedule, equipment, food and bedtime. One question at a time, about 5 minutes.

That's it. Your Bot writes your 30-day plan, sets up its routines around your schedule, and tells you when Day 1 is. Day 1 is a quick fitness test so you have something to beat on Day 29.

If your Bot can't open GitHub links, use [Manual setup](#manual-setup) instead.

## How the challenge works

Every day, do your **Daily 3**:

| | What it means |
|---|---|
| **Move** | Today's session from your plan: strength, an easy cardio session, or a walk on rest days. |
| **Fuel** | Hit your protein target. Not counting grams? Protein at every meal counts. |
| **Recover** | 10 minutes of mobility, and in bed by your bedtime target. |

Four rules keep it simple:
1. **Rough day? Do a floor day.** A 10 minute walk keeps you in.
2. **Never miss twice.** One missed day happens. Two in a row breaks your streak.
3. **No make-ups.** Missed a session? Just do the next one.
4. **Test, don't guess.** Same fitness test on Day 1 and Day 29: push-ups, sit-to-stands, a plank and a mile.

Each day gets a square on your grid: 🟩 all 3 done, 🟨 floor day, ⬜ missed. Share it on Day 7, 14, 21 and 30 if you like.

The full 30 days, the tests and the daily focus are in [`challenge/outline.md`](challenge/outline.md).

## Using GrokFit day to day

Your coach stays quiet unless it has a reason to message you: your plan changed, you hit a milestone day, you worked out, or it needs to know how your day went.

Things you can text it any time:

| Say | What happens |
|---|---|
| `today` | Today's session, its floor version and your Daily 3 so far. |
| `all 3`, `floor`, `missed` | Logs your day. "Which ones" works too, like "move and fuel". |
| `show my grid` | Your grid and streak. |
| `how am I trending?` | Your sleep, recovery, weight and training trends. |
| `grocery list` | A meal-prep list that hits your protein target, within your budget if you set one. |
| `connect my wearable` | Walks you through connecting a device. |
| `reset my goals` | Runs the questions again and rebuilds your plan. |

Your Bot runs these routines in the background, timed to your day:

| Routine | When | What it does |
|---|---|---|
| Wearable keepalive | Before your morning run | Keeps your wearable connected. Silent unless something's wrong. |
| Morning | About 45 minutes after you wake | Checks last night's sleep and adjusts today's session if needed. |
| Daytime watch | 11 AM, 2 PM and 5 PM | Spots workouts you did and updates your plan the same day. |
| Evening | 2 hours before bed | Logs your day and asks one question if it doesn't know your Daily 3. |
| Weekly recap | 6 PM daily, speaks only on Day 7, 14, 21, 28 and 30 | Your week in under 8 lines, plus next week's plan. |

Check your time zone in **Settings > Bot > Timezone** so the routines run at the right times.

## Connect a wearable (optional)

| Device | Works? | Good to know |
|---|---|---|
| Whoop | Yes, tested | You make a free Whoop developer app. The guide walks you through it in about 10 minutes. |
| Oura Ring | Yes | Needs an active Oura Membership (Gen3 and newer rings). |
| Fitbit or Pixel Watch | Yes | Google makes you sign in again every 7 days. Your coach reminds you. |
| Apple Watch | Yes | Needs Health Auto Export, a paid iPhone app (about $7 a year). iPhone syncs can run late. |
| Anything else | Manual | A 10-second daily log, or drop in an export file. |

Say `connect my wearable` and your Bot walks you through it one step at a time. The step-by-step guides are in [`skills/wearables/devices/`](skills/wearables/devices/).

Never paste keys or passwords into the chat. Your Bot asks for them in the secure secret card.

## Manual setup

Use this if your Bot can't open the repo link.

1. **Download the kit.** On this page, choose **Code > Download ZIP**. You can also attach the zip to your Bot and send: `Set up GrokFit from the attached zip. Read SETUP-FOR-YOUR-BOT.md in it, follow it, then onboard me.` If that works, you're done.
2. **Give your Bot the job.** Open [`bot/profile.md`](bot/profile.md) and paste everything below the line as one message.
3. **Give it the challenge files.** Attach the three files in [`challenge/`](challenge/) and say: `Save these in /workspace/grokfit/challenge/`.
4. **Add the 6 skills.** For each folder in [`skills/`](skills/), paste the whole `SKILL.md` and end with `Save this as a private skill called <name>`, using the `name:` at the top of the file. Then open **Connect apps > Private skills** and turn all six on for this Bot.
5. **Start.** Say `start GrokFit` to run the questions and get your plan.
6. **Add the 5 routines.** For each file in [`routines/`](routines/), paste the message inside it, with your own times.
7. **Check your time zone** in **Settings > Bot > Timezone**.
8. **Optional: connect a wearable.** Attach your device's guide from [`skills/wearables/devices/`](skills/wearables/devices/) and say `connect my wearable`.

## Questions and fixes

**Do I need a gym?** No. Tell your coach what you have (full gym, a few dumbbells or just your body weight) and it builds the plan around that.

**I missed a day. Now what?** Nothing to make up. Do today's session, or a floor day if it's rough. Just don't miss twice.

**My coach isn't messaging me.** That's usually on purpose: it stays quiet when nothing has changed. Text `today` to check in. If routines never run, check **Settings > Bot > Timezone** and that all five routines exist for this Bot.

**My wearable stopped syncing.** Your coach tries to reconnect on its own and keeps coaching from your plan meanwhile. If it needs you, it asks once. Fitbit and Pixel Watch need a new sign-in every 7 days. Oura stops working if your membership lapses.

**A number looks wrong.** Wearables often update sleep and recovery a few hours later. Your coach uses only finished scores and corrects itself when a number changes. Still wrong? Tell it.

**Can I start over?** Say `reset my goals`.

**Something's broken.** [Open an issue](https://github.com/Triple-dylan/grokfit/issues/new/choose) and say what you sent, what happened and what you expected. Leave out keys, tokens and health details.

## Your data and privacy

- GrokFit keeps your files in `/workspace/grokfit/data/` on your Bot's computer. Your coach never sends them to this repo or to anyone but you.
- Every Bot on your account can read `/workspace`. If you run other Bots, they can see this folder too.
- Wearable keys are saved outside `/workspace`, in `~/.grokfit/`, and never in chat.
- Your share posts include only what you choose to share. Weight, photos and health numbers stay private unless you add them.

## Safety

GrokFit is not medical advice and is not for anyone under 18. Talk to a qualified professional before you start a new training or nutrition program, especially if you are pregnant or postpartum, have a heart, blood pressure, joint or other health condition, take prescribed medication, or have a history of disordered eating.

Stop and get help for chest pain, dizziness, fainting, unusual shortness of breath, or pain that gets worse. Your coach will tell you the same and won't coach through it.

## Contributing

Ideas, fixes and new wearable guides are very welcome. You don't need to write code: almost everything here is plain text instructions.

- **Found a bug or something confusing?** [Open an issue](https://github.com/Triple-dylan/grokfit/issues/new/choose).
- **Want to improve something?** Read [CONTRIBUTING.md](CONTRIBUTING.md), then open a pull request.
- **Want to help test?** Run through [TESTING.md](TESTING.md) on your own Bot and tell us what broke.

## What's in this repo

| Path | What it is |
|---|---|
| [`SETUP-FOR-YOUR-BOT.md`](SETUP-FOR-YOUR-BOT.md) | The steps your Bot follows to set itself up. |
| [`bot/profile.md`](bot/profile.md) | The GrokFit Coach rules your Bot remembers. |
| [`skills/`](skills/) | Six skills: onboarding, program generator, daily check-ins, nutrition and grocery, weekly recap, wearables. |
| [`skills/wearables/devices/`](skills/wearables/devices/) | One guide per wearable, plus `whoop.py`, a helper that keeps the Whoop connection from dropping. |
| [`routines/`](routines/) | Five routines, each a message you paste into your Bot. |
| [`challenge/`](challenge/) | The 30-day outline, fitness tests, log columns and share templates. |
| [`TESTING.md`](TESTING.md) | A checklist for testing the whole kit on your own Bot. |
| [`tests/`](tests/) | Automatic tests for the Whoop helper. They run on every pull request. |
| [`marketing/`](marketing/) | Draft launch posts. |

## License

MIT. Use it, change it, share it. See [LICENSE](LICENSE).
