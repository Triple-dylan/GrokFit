# Contributing to GrokFit

Thanks for helping. GrokFit is mostly plain text: instructions, skills and routines that a Grok Bot reads. You don't need to code to make it better.

## Ways to help

- **Report a bug or something confusing.** [Open an issue](https://github.com/Triple-dylan/grokfit/issues/new/choose). Say what you sent your Bot, what it did and what you expected.
- **Test the kit.** Run [TESTING.md](TESTING.md) on your own Bot and report what broke.
- **Improve the docs.** Clearer steps, typo fixes and translations are all welcome.
- **Add or fix a wearable guide.** See [Wearable guides](#wearable-guides) below.
- **Add programs, recipes or meal-prep ideas.** Keep them simple and cheap.

For anything big (a new skill, a new routine, a change to how coaching works), please open an issue first so we can agree on the idea before you write it.

## How the repo fits together

| Path | What it does |
|---|---|
| `SETUP-FOR-YOUR-BOT.md` | The setup steps the Bot follows. If you add a skill or routine, add it here too. |
| `bot/profile.md` | The coach's standing rules: style, coaching and safety. |
| `skills/<name>/SKILL.md` | One skill each. The `name:` and `description:` at the top tell the Bot when to use it. |
| `routines/*.md` | One routine each, as a message the user pastes into their Bot. |
| `challenge/` | The 30-day outline, log columns (`log-schema.csv`) and share templates. |
| `skills/wearables/devices/` | One guide per device, with a "For you" part (the user's steps) and a "For the Bot" part (API details). |
| `TESTING.md` | The end-to-end test checklist. |

When you change one file, check the others that mention the same thing. For example, a new routine needs its own file in `routines/`, a line in `SETUP-FOR-YOUR-BOT.md` step 6, a row in the README routines table and a check in `TESTING.md`.

## Writing style

- **Short and plain.** Write for someone new to fitness and new to bots. One idea per sentence.
- **No em dashes.** Use a period, comma or colon instead.
- **No made-up numbers.** Targets and advice should follow mainstream guidance (for example, the standard adult activity guideline). Don't add stats you can't source.
- **Say what's unconfirmed.** If you couldn't check an API detail, write "Still to confirm on first run" rather than guessing.
- **Skills stay short.** A Bot reads every word, so cut anything it doesn't need.

## Safety rules can't get weaker

GrokFit coaches real people. Changes must keep or strengthen:
- the 18+ rule and the pre-exercise safety screen in `skills/onboarding/SKILL.md`,
- the "stop and see a professional" rules in `bot/profile.md`,
- the limits on diets, fasting and weight loss, and the disordered-eating rule,
- "never buy, post or send anything to anyone but the user".

Pull requests that loosen these won't be merged.

## Wearable guides

Each guide in `skills/wearables/devices/` has the same shape:
1. A line saying where the details were checked, and when.
2. What the user needs and what it costs, up front.
3. **For you:** numbered steps the user follows, one action each.
4. **For the Bot:** sign-in, token and data details, how each value maps to the columns in `challenge/log-schema.csv`, and limits.
5. **Still to confirm on first run:** anything you couldn't check.

Link to the device maker's official docs where you can. Keys and tokens must always go through the secure secret card and be stored in `~/.grokfit/<device>/`, never in chat, memory or `/workspace`.

## Privacy

Never commit personal data: no logs, profiles, tokens, keys, screenshots with health numbers, or real names. `data/` and `.grokfit/` are already ignored by git. Use made-up example values in docs.

## Opening a pull request

1. Fork the repo and make a branch.
2. Keep each pull request to one topic.
3. If you changed what the Bot does, run the matching part of `TESTING.md` on your own Bot and say what you checked.
4. Fill in the pull request template.

By contributing, you agree your changes are shared under the [MIT license](LICENSE).
