---
name: wrapped-unfinished
description: >-
  Project Keeper for Claude Wrapped. Finds every project you started with
  Claude this year and then left: an app you wanted to build, a language you
  were going to learn, a launch you planned. It looks for start language
  ("I want to build", "let's start", "I'm going to", "learn", "launch") in
  chats that share the same words, then keeps the ones that went quiet for 60
  days, with dates, chat count and a rough percent done. Use when the user
  says "projects I never finished", "what did I start and abandon", "my
  unfinished projects", "what did I give up on this year", "what should I pick
  back up", or "the unfinished slide for my Claude Wrapped".
argument-hint: "[run | show | set <n> --name \"...\" --done 40]"
---

# wrapped-unfinished

Project Keeper lists the things you started and then stopped talking to
Claude about. It reads only your own messages and chat titles.

It needs /wrapped-import first (`wrapped/chats.json`). Everything stays on
the user's machine: the tool never touches the network.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/unfinished.py" run [--tz local] [--quiet-days 60] [--min-chats 2]
python3 "${CLAUDE_SKILL_DIR}/unfinished.py" show
python3 "${CLAUDE_SKILL_DIR}/unfinished.py" set 1 --name "Budget app" --done 40
```

Every command takes `--dir` (default `wrapped`) and `--json`; `run` takes
`--tz` (`local`, or an offset like `-05:00`).

## What it reads and writes

| file | what |
| --- | --- |
| `wrapped/chats.json` | reads chat titles and your own messages (role `user`) in the year |
| `wrapped/unfinished.json` | `run` writes `year`, `count`, `projects`, `named_by` and `as_of`; `set` edits one project |

Each project has `name`, `first`, `last`, `chats`, `done`, `status`
("quiet since Feb 2"), `terms`, `chat_ids` and `titles`.

## How it finds them

1. **Terms**: each chat becomes a set of content words from its title and
   your messages (common words dropped, plurals folded). Pasted things are
   dropped first: code blocks, links, file paths, @attachments and file names
   like `clip.mp4`, plus anything with digits, camelCase, hex or over 20
   letters. A pile of pasted paths is never a project.
2. **Clusters**: two words join one cluster when they show up in nearly the
   same chats. A chat belongs to a cluster when it has two of its words (or
   the one word of a one-word cluster). A small cluster that sits inside a
   bigger one is folded into it, so "product page" stays part of the candle
   shop instead of becoming its own project.
3. **Start**: a chat whose title names the project has start language in a
   sentence (or an opening message) that names the cluster's words: "I want to build", "let's start",
   "help me start", "my plan", "I'm going to", "learn", "launch", "build".
   "Build me a workout plan" asks Claude for a thing and does not count.
4. **Titled**: at least 2 of its chat titles, and at least half, name it. The
   name comes from the titles: the most common word pair as you wrote it
   ("Budget app", "Garden Planner"), else the words in half the titles.
5. **Quiet**: its last chat is more than 60 days before your last chat of the
   year, and no chat since uses two of its words. It needs at least 2 chats.
6. **Done**: 10 + 5 per chat (up to 8) + up to 40 for finish words ("done",
   "shipped", "launched", "it works") against start words, capped at 95. Never
   100: a finished project would not be on this list. It is a guess.

## Steps

1. Run `run` and read the list.
2. Look at each project's `titles`. If the name is clumsy (it is built from
   title words), fix it: `set <n> --name "Spanish lessons"`.
3. If the titles show it got further or less far than `done` says, correct
   it: `set <n> --done 60` (0 to 95).
4. Tell the user each project in one line: name, when it started, how many
   chats, about how far it got, when it went quiet. Gently. Nobody finishes
   everything, and quiet is not failed.
5. Offer /wrapped-insights to turn one of them into a goal for next year.

## Example

The invented test year in `tests/fixtures/`. `unfinished.py run --tz -05:00`:

```
2 projects you started and left:
  1. Spanish                2026-01-02 to 2026-02-14, 5 chats, about 35% done, quiet since Feb 14
  2. Budget app             2026-01-06 to 2026-02-02, 6 chats, about 40% done, quiet since Feb 2
```

The candle shop, the coding, the workouts and the Japan trip are not listed:
they either kept going into the last 60 days or never had start language.
Then `set 1 --name "Spanish lessons"` makes the name read better.

## Rules

- Never print message bodies. Names, dates, counts and titles only.
- Never mark a project 100% done. If the user says it is finished, it does
  not belong on the list: re-run with a longer `--quiet-days` or leave it out
  of the story.
- Be kind. This is a list of things worth picking back up, not a scorecard.
