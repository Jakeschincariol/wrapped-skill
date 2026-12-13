---
name: wrapped-clock
description: >-
  Peak Hour. Finds the exact hour you talk to Claude the most, in your own
  time zone: a 24-hour chart of your messages, your peak hour ("11 PM") and
  the minute you hit most inside it ("11:47 PM"), your busiest night of the
  week, your type (Night Owl, Early Bird, Nine to Fiver or After Hours) and
  the latest you ever messaged Claude. Only your own messages count. Runs on
  your machine; nothing is uploaded. Use when the user says "when do I use
  Claude", "what time do I talk to Claude the most", "my peak hour", "am I a
  night owl", "what's the latest I've messaged Claude", or "my Claude clock".
argument-hint: "[run [--tz -05:00] | show]"
---

# wrapped-clock

Peak Hour is the clock slide of Claude Wrapped. It buckets every message you
sent this year by the hour on your own clock and finds the one you live in.

It needs `/wrapped-import` first. Without `wrapped/chats.json` it stops with
"Run /wrapped-import first (no wrapped/chats.json)." and exit code 2.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/clock.py" run                   # your machine's time zone
python3 "${CLAUDE_SKILL_DIR}/clock.py" run --tz -05:00       # a fixed offset
python3 "${CLAUDE_SKILL_DIR}/clock.py" show
python3 "${CLAUDE_SKILL_DIR}/clock.py" show --json
```

Every command takes `--dir` (default `wrapped`) and `--json`. `run` takes
`--tz` (`local` by default, or an offset like `-05:00`, `+09:00`, `Z`).

## What it reads and writes

| file | what |
| --- | --- |
| `wrapped/chats.json` | reads the year, chat titles and your messages' `at` times (UTC) |
| `wrapped/clock.json` | writes `year`, `tz`, `by_hour` (24), `by_weekday` (Mon..Sun), `peak_hour` (`hour`, `label`, `range`, `messages`, `share`), `clock`, `night`, `type`, `latest` (`at_local`, `title`) |

## The method

- **Your messages only.** Claude's replies never move the clock.
- **Local time.** Every timestamp is turned into your time zone (`--tz`)
  first. A message is in the year when its local date is.
- **Peak hour**: the hour with the most of your messages (ties: the earlier
  hour). `share` is its percent of all your messages.
- **The clock**: the minute inside the peak hour you hit most often (ties:
  the earliest). It is a real minute from your history, not an average.
- **Night**: the weekday with the most of your messages, said as a plural
  ("Saturdays").
- **Type**, by the band with the most of your messages:
  Night Owl 21:00-03:59, Early Bird 05:00-09:59, Nine to Fiver 10:00-17:59,
  After Hours 18:00-20:59. (04:00-04:59 belongs to none.)
- **Latest**: your latest-at-night message. The night runs until 04:59, so a
  message at 1:38 AM is "later" than one at 11:59 PM.

## Steps

1. Check `wrapped/chats.json` exists. If not, run `/wrapped-import` first.
2. Ask nothing: run `run` with the same `--tz` as the import.
3. Tell the user the peak hour, the clock and the type in one line, for
   example "You talk to Claude most at 11 PM. Your minute is 11:47 PM.
   Night Owl." Add the busiest night and the latest message if they ask.
4. If they travelled for part of the year, say the hour is in the zone you
   used, and offer a re-run with another `--tz`.

## Example

The synthetic test year in `tests/fixtures/wrapped` (`--tz -05:00`). Real
output, the first lines:

```
YOUR PEAK HOUR 2026 (tz -05:00)
  11 PM  (11:00 PM - 11:59 PM): 160 of your messages, 40.2%
  the clock: 11:47 PM   busiest night: Saturdays   type: Night Owl
  latest message: 2026-09-03 01:38  Protein on a budget
```

Then a 24-row bar chart and the weekday counts. With `--tz +09:00` the same
messages peak at 1 PM and the type becomes Nine to Fiver: the time zone is
part of the answer.

## Rules

- **Everything stays on this machine.** One file read, one file written, no
  network.
- **No message bodies.** It prints times, counts and a chat title.
- **Be kind about late nights.** Report the hour; don't lecture about sleep.
- **Same time zone everywhere.** Use one `--tz` for the whole Wrapped.

## Troubleshooting

| message | what to do |
| --- | --- |
| `Run /wrapped-import first (no wrapped/chats.json).` | Run `/wrapped-import`, or pass `--dir`. |
| `No messages of yours in 2026.` | The import has no messages of yours in its year. Re-import with the right `--year`. |
| the hour looks shifted by a few hours | The machine's zone differs from where you were. Re-run with `--tz`. |
