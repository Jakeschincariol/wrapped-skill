---
name: wrapped-twin
description: >-
  Twin Finder for Claude Wrapped. Measures how you prompt (how long your
  messages are, how late you send them, how often you ask questions, say
  please, ask for rewrites or options, paste code, stay in one thread or jump
  topics) and finds your prompting twin: the closest of 12 invented prompting
  archetypes, like The Startup Founder or The Night Novelist, with a match
  score and the three traits you share. Use when the user says "my prompting
  twin", "who do I prompt like", "what kind of Claude user am I", "what's my
  prompting style", "find my twin", "which archetype am I", or "the twin slide
  for my Claude Wrapped".
argument-hint: "[run | show | list]"
---

# wrapped-twin

Twin Finder turns your own messages into nine numbers and finds the closest
of 12 prompting archetypes. The twin is the prompting style closest to yours,
not a real person. The 12 archetypes are invented styles defined in
`twin.py`; nobody else's data is used, and nothing is compared against other
users.

It needs /wrapped-import first (`wrapped/chats.json`). Everything stays on
the user's machine: the tool reads one local file, writes one local file and
never touches the network.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/twin.py" run [--tz local]
python3 "${CLAUDE_SKILL_DIR}/twin.py" show
python3 "${CLAUDE_SKILL_DIR}/twin.py" list
```

Every command takes `--json`; `run` and `show` take `--dir` (default
`wrapped`); `run` takes `--tz` (`local`, or an offset like `-05:00`).

## What it reads and writes

| file | what |
| --- | --- |
| `wrapped/chats.json` | reads your own messages only (role `user`) whose local date is in the year |
| `wrapped/twin.json` | `run` writes `twin` (key, name, blurb, match), `runner_up`, `shared` (3 traits) and `features` |

## The features

| feature | what it measures |
| --- | --- |
| `avg_words` | words per message |
| `night_share` | share sent between 9 PM and 3:59 AM, local time |
| `question_share` | share with a question mark |
| `polite_share` | share with please, thanks, thank you or appreciate |
| `rewrite_share` | share asking for a redo: shorter, rewrite, make it better, try again, rephrase |
| `options_share` | share asking for options, ideas, alternatives, versions, "give me 3" |
| `code_share` | share with real code: a code block, code syntax (`=>`, `def f(`, a stack trace) or programming words in your own prose. Pasted file paths, links and file names do not count, and neither does just using Claude Code |
| `messages_per_chat` | your messages per chat |
| `topic_breadth` | distinct lead title words per chat, 0 to 1 (high = many subjects) |

## The match

Each feature is scaled to 0 to 1 against a reference of about twice a
typical user (40 words, 40% at night, 70% questions, 30% polite, 20%
rewrites, 16% options, 40% code, 8 messages a chat, breadth 1.0), capped at
1. Each archetype is a row of nine target values on the same scale.

- distance `d` = the root mean square of (you minus archetype) over the nine
  features, 0 to 1
- `match` = `round(99 * exp(-3 * d^2))`, 0 to 99. A distance of 0.2 is 88,
  0.4 is 61. It never says 100: nobody is exactly a type.
- `shared`: the three features where you sit furthest from the middle, on
  the same side as your twin, in plain words ("prompts late at night",
  "asks for options", 'says "make it shorter"').

## The 12 archetypes

The Startup Founder, The Night Novelist, The Debugger, The Student, The
Planner, The Perfectionist Editor, The Researcher, The Explorer, The Coach,
The Marketer, The Tinkerer, The Strategist. `list` prints each with its
one-line blurb; `list --json` adds the nine targets.

## Steps

1. Run `run`. It prints the twin, the match, the shared traits and the
   runner-up, and writes `wrapped/twin.json`.
2. Tell the user the twin in one line, then the blurb, then the three shared
   traits. Say plainly that it is the prompting style closest to theirs, not a
   real person, and that no one else's chats were used.
3. If they ask why, show two or three features from `twin.json` that drove
   it (for example 73% of messages at night against a reference of 40%).
4. If they ask what the others are, run `list`.

## Example

The invented test year in `tests/fixtures/`. `twin.py run --tz -05:00`:

```
Your prompting twin: The Startup Founder (94% match)
  Ships at midnight, asks for three options, cuts it shorter, moves on.
  You share: prompts late at night, says "make it shorter", keeps prompts short
Runner-up: The Perfectionist Editor (78%)
(A prompting style closest to yours, not a real person.)
```

Behind it: 6.3 words a message, 73% at night, 35% redo requests.

## Rules

- Never call the twin a person, a celebrity or another user. It is a style.
- Never print message bodies. Counts and shares only.
- The archetypes are fun, not a test. Do not attach meaning beyond how the
  user prompts.
