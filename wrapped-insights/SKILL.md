---
name: wrapped-insights
description: >-
  Coach for Claude Wrapped. Turns your year with Claude into three specific
  insights on how to be better next year and up to three goal cards, each
  with where you are now (a progress estimate from your own chats), how much
  momentum it has, and the next step. Reads your personality, unfinished
  projects and peak hour, and asks for your goals if you have not named any.
  Use when the user says "how can I be better", "help me reach my goals", "what
  should I focus on next year", "coach me", "my goals for next year", "what
  should I change about how I use Claude", or "the insights slide for my
  Claude Wrapped".
argument-hint: "[evidence --goal \"...\" | save <draft.json> | show]"
---

# wrapped-insights

The Coach looks at what you did this year and writes three short, specific
insights plus goal cards for next year. The tool finds the evidence and
checks the draft; you (Claude) write it.

It needs /wrapped-import first (`wrapped/chats.json`) and works best after
/wrapped-personality and /wrapped-unfinished. Everything stays on the user's
machine: the tool never touches the network.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/insights.py" evidence --goal "launch my candle shop" --goal "finish the budget app"
python3 "${CLAUDE_SKILL_DIR}/insights.py" save wrapped/insights-draft.json
python3 "${CLAUDE_SKILL_DIR}/insights.py" show
```

Every command takes `--dir` (default `wrapped`) and `--json`; `evidence` and
`save` take `--tz` (`local`, or an offset like `-05:00`).

## What it reads and writes

| file | what |
| --- | --- |
| `wrapped/chats.json` | reads chat titles and your own messages (role `user`) |
| `wrapped/topics.json` | optional: a topic whose name or terms share a goal word adds its chats |
| `wrapped/unfinished.json` | optional: a project that shares a goal word gives its chats and the progress estimate |
| `wrapped/personality.json`, `wrapped/clock.json` | you read these yourself for the insights |
| `wrapped/insights.json` | `save` writes `insights`, `goals` and `written_by: "claude"` |

## What `evidence` prints, per goal

- **terms**: the goal's content words ("launch my candle shop" gives candle,
  shop). Verbs like launch, build, learn, start are dropped. Pasted code,
  links, file paths, @attachments, file names and tokens with digits are
  dropped from your messages before matching, so a path never matches a goal.
- **chats**: chats whose title or your messages contain a goal word (two of
  them when the goal has three or more words), first and last date, latest
  titles. Check the titles: a goal word can catch an unrelated chat
  ("Protein on a budget" for a budget app).
- **momentum**: chats in the last 60 days against the ones before: rising,
  steady, fading, stalled (nothing in 60 days) or new.
- **from**: a progress estimate, 0 to 95. From unfinished.json when a project
  matches, else 5 + 2 per chat (up to 45) + 10 per finish word ("launched",
  "shipped", up to 30) + 10 if active lately. You may adjust it if the titles
  clearly say otherwise.

## Steps

1. Goals. If the user named goals, use them (up to 3). If not, ask: "What
   are up to three things you want to get done next year?" If they want you to
   suggest, offer candidates from `unfinished.json` (projects that went quiet)
   and `topics.json` (what they spend the most time on), and confirm before
   using them. No goals is fine: the goals list can be empty.
2. Run `evidence` with each goal.
3. Read `personality.json` (habits, blind spots), `unfinished.json` and
   `clock.json` (peak hour, type) if they exist.
4. Write `wrapped/insights-draft.json` (shape below).
5. Run `save wrapped/insights-draft.json`. Fix and re-run if it prints
   problems. Show the user the three insights and the goal cards.

## How to write the insights

- Exactly three, each 90 characters or less, each tied to something real
  in their year: a count, a project, an hour.
- Actionable and specific: "Finish the budget app before you start idea #8."
  "Your best work happens at 11 PM: block it, don't fight it." "Ask for 'one
  option, your pick' instead of three, then ship it."
- One can build on a habit, one should address a blind spot, one should
  move a goal forward.
- Never medical, mental-health, financial, investment or legal advice. Talk
  about how they use their time and Claude, not their body, money or rights.
  `save` refuses the obvious words.
- No guilt. A coach, not a judge.

## Draft shape

```json
{
 "insights": [
  "Finish the budget app before you start a new idea: it went quiet at 40%.",
  "Your best hour is 11 PM. Protect it for the candle shop, not for rewrites.",
  "Ask for the short version first: you said \"shorter\" 87 times this year."
 ],
 "goals": [
  {"goal": "Launch my candle shop", "from": 60, "to": 100,
   "next_step": "Pick the holiday line and list 3 candles on the site by Jan 15."},
  {"goal": "Finish the budget app", "from": 40, "to": 100,
   "next_step": "Ship the login and one monthly chart, nothing else."}
 ]
}
```

`save` checks: exactly 3 insights (each 1 to 90 characters); 0 to 3 goals,
each with `goal` (1 to 80), `from` (0 to 95), `to` (100) and `next_step`
(1 to 140). It adds `chats` and `last` for each goal from `evidence`, and
`written_by: "claude"`.

## Example

The invented test year in `tests/fixtures/`.
`insights.py evidence --goal "launch my candle shop" --tz -05:00`:

```
GOAL: launch my candle shop  (words: candle, shop)
  37 chats, 2026-01-02 to 2026-12-10
  momentum: steady (8 in the last 60 days, 29 before)
  progress estimate: 60% (estimate)
```

## Rules

- Use the user's goals in their words. Do not invent goals without asking.
- Never print message bodies. Titles, dates and counts only.
- The progress numbers are estimates: say "about".
