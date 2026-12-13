---
name: wrapped-archive
description: >-
  Archivist. Finds your longest chat with Claude this year: the most messages
  back and forth, with its word count, how many days it ran, when it started
  and ended, and roughly how many minutes you were actively in it, plus your
  top five longest chats and which chat wins on messages, on words and on
  days. Runs on your machine; nothing is uploaded. Use when the user says
  "what's my longest chat", "my longest conversation with Claude", "which chat
  went on the longest", "my biggest Claude thread", "top 5 longest chats", or
  "how long did I talk to Claude about X".
argument-hint: "[run [--tz -05:00] | show]"
---

# wrapped-archive

The Archivist is the longest-chat slide of Claude Wrapped: the one
conversation you kept coming back to.

It needs `/wrapped-import` first. Without `wrapped/chats.json` it stops with
"Run /wrapped-import first (no wrapped/chats.json)." and exit code 2.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/archive.py" run                 # your machine's time zone
python3 "${CLAUDE_SKILL_DIR}/archive.py" run --tz -05:00     # a fixed offset
python3 "${CLAUDE_SKILL_DIR}/archive.py" show
python3 "${CLAUDE_SKILL_DIR}/archive.py" show --json
```

Every command takes `--dir` (default `wrapped`) and `--json`. `run` takes
`--tz` (`local` by default, or an offset like `-05:00`); it decides the dates
and the day count.

## What it reads and writes

| file | what |
| --- | --- |
| `wrapped/chats.json` | reads the year and every chat's `id`, `title` and `messages` |
| `wrapped/archive.json` | writes `longest` (`id`, `title`, `messages`, `your_messages`, `words`, `days`, `started`, `ended`, `active_minutes`), `by` (`messages`, `words`, `days`), `top5` |

## The method

- **Which chats**: those with at least one of your messages in the year
  (local dates). The length counts the whole chat, both sides.
- **Longest** = the most messages, yours and Claude's. Ties: more words, then
  the earlier chat.
- **words**: whitespace-separated words in every message of the chat.
- **days**: calendar days from the first message to the last, in your time
  zone, counting both ends. March 14 to March 22 is 9 days.
- **active_minutes**: the gaps between consecutive messages that are under 30
  minutes, added up. A longer gap means you walked away, so it doesn't count.
  It is an estimate of time spent, not a stopwatch.
- **by**: the chat that wins on messages, on words and on days. Usually the
  same chat; when they differ it is worth saying ("your wordiest chat was a
  different one").
- **top5**: the five longest by the same rule.

## Steps

1. Check `wrapped/chats.json` exists. If not, run `/wrapped-import` first.
2. Run `run` with the same `--tz` as the import.
3. Tell the user the title, the messages and the days in one line, for
   example "Your longest chat was Plan my Japan trip: 118 messages over 9
   days." Add the active minutes and the top five if they want more.
4. If `by` names different chats, mention the wordiest one too.

## Example

The synthetic test year in `tests/fixtures/wrapped` (`--tz -05:00`). Real
output:

```
YOUR LONGEST CHAT
  Plan my Japan trip
  118 messages (59 yours), 3,012 words, 9 days (2026-03-14 to 2026-03-22), about 242 active minutes
  most messages: c-0015   most words: c-0015   most days: c-0015
TOP 5
  1. Plan my Japan trip                            118 messages   9 days
  2. Email to my landlord                           12 messages   1 day
  3. Explain this TypeScript error                  12 messages   2 days
  4. Candle shop pricing                            12 messages   1 day
  5. Fix React useEffect loop                       12 messages   2 days
```

## Rules

- **Everything stays on this machine.** One file read, one file written, no
  network.
- **Titles, not bodies.** It prints chat titles and counts, never what was
  said. The story hides titles unless the user asks for them
  (`/wrapped-story --show-titles`).
- **A long chat isn't a problem.** Report it as a highlight.

## Troubleshooting

| message | what to do |
| --- | --- |
| `Run /wrapped-import first (no wrapped/chats.json).` | Run `/wrapped-import`, or pass `--dir`. |
| `No chats with your messages this year.` | The import is empty for its year. Re-import with the right `--year`. |
| a Claude Code session looks short | The importer keeps only what you typed and Claude's written replies, not tool calls, so coding sessions count fewer messages than the terminal showed. |
