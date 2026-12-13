---
name: wrapped-personality
description: >-
  Personality, the star of Claude Wrapped. Claude reads a sample of your own
  messages from the whole year and tells you who you are as a Claude user: a
  personality type ("The Midnight Builder"), one line about you, three habits
  and two blind spots, each backed by evidence from your chats (dates, titles,
  counts), plus the one question you asked the most. Kind but honest, specific
  not horoscope, never a diagnosis. Use when the user says "who am I according
  to Claude", "what does Claude know about me", "my Claude personality", "read
  my chats and tell me who I am", "what are my habits", "what are my blind
  spots", "what question do I ask the most", "roast my prompting", or "my
  personality slide for Claude Wrapped".
argument-hint: "[question | signals | pack | save <draft.json> | show]"
---

# wrapped-personality

Personality is the part of Claude Wrapped where Claude actually reads your
year. The tool does the counting and the sampling; you (Claude) do the
reading and the writing; the tool checks the result before it is saved.

It needs /wrapped-import first (`wrapped/chats.json`). It runs best after the
other Wrapped skills (topics, clock, twin, unfinished, numbers, archive),
because the pack folds their results in. Everything stays on the user's
machine: the tool never touches the network, and the pack is a local file.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/personality.py" question [--tz local]
python3 "${CLAUDE_SKILL_DIR}/personality.py" signals [--tz local]
python3 "${CLAUDE_SKILL_DIR}/personality.py" pack [--per-month 25] [--max 250]
python3 "${CLAUDE_SKILL_DIR}/personality.py" save wrapped/personality-draft.json
python3 "${CLAUDE_SKILL_DIR}/personality.py" show
```

Every command takes `--dir` (default `wrapped`) and `--json`. `question`,
`signals`, `pack` and `save` take `--tz` (`local`, or an offset like `-05:00`).

## What it reads and writes

| file | what |
| --- | --- |
| `wrapped/chats.json` | reads your own messages only (role `user`), from /wrapped-import |
| `wrapped/topics.json`, `clock.json`, `twin.json`, `unfinished.json`, `numbers.json`, `archive.json` | reads each one that exists, one line each in the pack; skips the rest |
| `wrapped/personality-pack.md` | `pack` writes it: signals, top question, the other files, a sample of your messages |
| `wrapped/personality.json` | `save` writes it after the draft passes every check |

## What the tool computes

- **Top question** (`question`): your messages are cut into sentences and
  the ones ending in "?" are kept. Each is normalized (lower case, no
  punctuation, no "please", "it" read as "this", "could" as "can"), and
  questions whose words overlap by 60% or more (Jaccard) are merged. The
  answer is the way you wrote it most often, in sentence case, with a count.
- **Signals** (`signals`): words per message, share at night (9 PM to 4 AM),
  share of questions, please and thanks, redo requests ("shorter", "make it
  better", "rewrite", "try again"), asks for options, new chats per active day
  (topic switching), and catchphrases (your most repeated 2 to 4 word phrases).
- **Pack** (`pack`): the above, one line per other Wrapped file, then a
  sample of your messages spread across the months: up to 25 a month and 250
  in all, each cut to 280 characters, with the local date, time and chat
  title. Repeats within a month show once with "(x4 this month)". The top
  of the file says how many messages were sampled out of how many.
- **Masking**: the pack, the signals and the top question hide emails,
  UUIDs, hex runs of 20 or more, JWTs (`eyJ...`), GitHub tokens
  (`github_pat_`, `ghp_`, `gho_`), `sk-`/`sk-ant-`/`sk-proj-` keys, `AKIA`
  keys, Slack `xox?-` tokens, Bearer tokens, card-like numbers, and the value
  right after key, secret, token, password, passwd or api key (`: `, `=` or
  "is"). Questions and catchphrases are counted on your own prose only:
  pasted paths, links, @attachments, file names and code blocks are dropped
  first. `save` refuses a draft that contains any of these shapes.

## Steps

1. Run `pack`. Tell the user in one line how many messages it sampled.
2. Read `wrapped/personality-pack.md` from top to bottom. All of it. The
   signals tell you what is common; the messages tell you what it sounds like.
3. Write `wrapped/personality-draft.json` (shape below) following the
   writing rules.
4. Run `save wrapped/personality-draft.json`. If it prints problems, fix the
   draft and save again. Never edit `personality.json` by hand.
5. Show the user the result: the type and line first, then the three habits,
   the two blind spots and the top question, each with its evidence.

## How to write it

- **Type**: "The" + an adjective or time + a role, 3 to 40 characters. Built
  from the strongest two signals: "The Midnight Builder" (night share + start
  language), "The Relentless Editor" (redo requests), "The Curious Generalist"
  (questions + topic switching). Not a zodiac sign, not a real person.
- **Line**: one sentence, 80 characters or less, that the user would
  screenshot. Concrete: "You start big things at 11 PM and cut them shorter
  at 11:15." beats "You are creative and driven."
- **3 habits**: things they do again and again. Each `text` is 90 characters
  or less. Each `evidence` cites the pack: a count, a date, a chat title, a
  share. "Asked for a shorter version 87 times, from Jan 3 (Morning routine
  ideas) to Dec 10."
- **2 blind spots**: patterns that cost them something, said the way a good
  friend would. Each with evidence. "Starts more than finishes: the budget app
  went quiet after Feb 2 (6 chats)." Kind but honest; never mean, never vague.
- **Specific, not horoscope**: if a sentence would be true of anyone ("you
  value growth"), delete it. Every claim must point at something in the pack.
- **No diagnosing**: never name or hint at a condition (attention, mood,
  anxiety, personality or any other disorder). Describe behaviour only.
  `save` refuses words like "ADHD", "disorder", "depressed", "narcissist",
  "bipolar", "autistic", "OCD".
- **No guessing protected traits**: religion, ethnicity, sexual orientation,
  pregnancy, health, disability, politics. Not even as a joke. `save` refuses
  the obvious words; the rest is on you.
- **Quote no secrets**: no emails, keys, passwords, addresses, account or card
  numbers, other people's private details. Paraphrase. `save` refuses
  emails, key-like strings and card-like numbers.
- Do not invent counts. Use the pack's numbers or count from the sample and
  say "in the sample".

## Draft shape

```json
{
 "type": "The Midnight Builder",
 "line": "You start big things at 11 PM and cut them shorter at 11:15.",
 "habits": [
  {"text": "You do your real thinking after dark.",
   "evidence": "73% of your messages came between 9 PM and 4 AM; busiest hour 11 PM."},
  {"text": "You edit by subtraction: shorter is your favourite word.",
   "evidence": "\"Can you make this shorter?\" 87 times, from Jan 3 (Morning routine ideas) to Dec 10."},
  {"text": "You run a real side business through Claude.",
   "evidence": "Candle chats every month from Feb 20 (Candle shop pricing) to Dec 10 (Write candle descriptions)."}
 ],
 "blind_spots": [
  {"text": "You start more than you finish.",
   "evidence": "Budget app (6 chats) went quiet Feb 2; Spanish (5 chats) went quiet Feb 14."},
  {"text": "You ask for options, then rarely say which one you picked.",
   "evidence": "\"Give me 3 options\" 27 times; few follow-ups name a choice."}
 ]
}
```

`save` adds `top_question` (from `question`, never from the draft) and
`written_by: "claude"`.

## Worked example

The invented test year in `tests/fixtures/` (a candle side business, code,
fitness, video scripts, a Japan trip, a budget app and Spanish lessons that
went quiet). `personality.py pack --tz -05:00` prints:

```
Wrote wrapped/personality-pack.md: 233 of your 398 messages sampled, plus signals and the top question.
```

`personality.py question --tz -05:00`:

```
The question you asked the most: "Can you make this shorter?" (87 times)
  then: "What would you do?" (14)
```

With the draft above, `save` writes `personality.json` with
`"top_question": {"text": "Can you make this shorter?", "times": 87}`.

## Rules

- Read the whole pack before writing a word.
- Only the user's own messages are in the pack. Claude's replies are not
  evidence about the user.
- Never print or paste full messages back to the user beyond a short quote
  that proves a point, and never a secret.
- If the year is thin (under about 30 messages), say so and keep the claims
  small.
- The user can ask for a rewrite ("meaner", "kinder", "shorter"): write a new
  draft and run `save` again. The checks still apply.
