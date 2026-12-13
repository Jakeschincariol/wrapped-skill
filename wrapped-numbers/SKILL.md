---
name: wrapped-numbers
description: >-
  Year in Numbers. Counts your year with Claude from your own chat history:
  chats, messages, words you typed and words you read, days active, your
  longest streak of days in a row, your first chat of the year, your busiest
  day and busiest month, chats per month and where they came from (claude.ai
  or Claude Code). Runs on your machine; nothing is uploaded. Use when the
  user says "how much did I use Claude this year", "how many chats did I
  have", "my Claude stats", "my year in numbers", "how many words did I type
  to Claude", "what was my first chat this year", "my longest streak", or
  "my busiest day with Claude".
argument-hint: "[run [--tz -05:00] | show]"
---

# wrapped-numbers

Year in Numbers is the opening slide of Claude Wrapped: the big counts. It is
plain counting over `wrapped/chats.json`, so every number can be checked by
hand.

It needs `/wrapped-import` first. Without `wrapped/chats.json` it stops with
"Run /wrapped-import first (no wrapped/chats.json)." and exit code 2.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/numbers.py" run                 # your machine's time zone
python3 "${CLAUDE_SKILL_DIR}/numbers.py" run --tz -05:00     # a fixed offset
python3 "${CLAUDE_SKILL_DIR}/numbers.py" show
python3 "${CLAUDE_SKILL_DIR}/numbers.py" show --json
```

Every command takes `--dir` (default `wrapped`) and `--json`. `run` takes
`--tz` (`local` by default, or an offset like `-05:00`, `+09:00`, `Z`). Use
the same `--tz` you gave `/wrapped-import`.

## What it reads and writes

| file | what |
| --- | --- |
| `wrapped/chats.json` | reads the year, every chat's `source`, `title` and `messages` (`role`, `at`, `text`) |
| `wrapped/numbers.json` | writes `year`, `tz`, `chats`, `messages`, `your_messages`, `claude_messages`, `words_typed`, `words_read`, `days_active`, `longest_streak`, `first_chat`, `busiest_day`, `busiest_month`, `by_month`, `sources` |

## The method

- **The year is local.** A message is in the year when its date in your time
  zone (`--tz`) is. A chat you started on December 30 last year and answered
  on January 2 counts; its December messages do not.
- **chats**: chats with at least one of your messages in the year.
- **messages**: every message in the year, yours and Claude's.
  `your_messages` and `claude_messages` split it.
- **words typed / words read**: whitespace-separated words in your messages
  and in Claude's replies.
- **days active**: local days with at least one message from you.
- **longest streak**: the most days in a row with a message from you. Ties go
  to the earliest run.
- **first chat**: the earliest local day in the year with a message from you,
  and the title of that chat.
- **busiest day**: the local day with the most of your messages (ties:
  earliest). Claude's replies don't count here: it is about you.
- **by month / busiest month**: chats started per month. A chat "starts" on
  the day of your first message in the year.
- **sources**: chats per source, `claude.ai` and `claude-code`.

## Steps

1. Check `wrapped/chats.json` exists. If not, run `/wrapped-import` first.
2. Run `run` with the same `--tz` as the import.
3. Tell the user the headline in two or three short lines: chats, days active,
   the streak, the first chat. Offer the rest if they want it.
4. Hand `wrapped/numbers.json` to `/wrapped-story`; it builds the numbers
   slide from it.

## Example

The synthetic test year in `tests/fixtures/wrapped` (an invented person with a
candle side business; `--tz -05:00`). Real output:

```
YOUR 2026 IN NUMBERS (tz -05:00)
  112 chats, 795 messages (398 yours, 397 from Claude)
  2,508 words typed, 16,940 words read
  114 days active, longest streak 9 days (Mar 14 - Mar 22)
  first chat: Jan 2  New year plans
  busiest day: Feb 20  11 of your messages
  busiest month: January  15 chats started
  by month: Jan 15 Feb 8 Mar 11 Apr 9 May 8 Jun 10 Jul 11 Aug 8 Sep 9 Oct 10 Nov 9 Dec 4
  sources: claude-code 2, claude.ai 110
```

"New year plans" was started on December 30, 2025, but the reply on January 2
makes it the first chat of 2026.

## Rules

- **Everything stays on this machine.** The tool reads one file and writes one
  file next to it. It never opens a network connection.
- **No message bodies.** It prints counts, dates and chat titles only.
- **Don't round up.** Say the numbers as they are. A short history makes small
  numbers; that is fine.
- **Same time zone everywhere.** A different `--tz` can move a late-night
  message to the next day and change the streak.

## Troubleshooting

| message | what to do |
| --- | --- |
| `Run /wrapped-import first (no wrapped/chats.json).` | Run `/wrapped-import`, or pass `--dir` to the folder that has chats.json. |
| `No chats with your messages in 2026.` | The import has no messages of yours in its year. Re-import with the right `--year`. |
| `No numbers yet. Run: numbers.py run` | `show` needs a `run` first. |
