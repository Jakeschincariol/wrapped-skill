---
name: wrapped-import
description: >-
  Importer. Loads your Claude history for the year into one file,
  wrapped/chats.json, that every other Wrapped skill reads. It reads the
  claude.ai / Claude app data export (the zip, its folder or
  conversations.json) and your Claude Code transcripts in ~/.claude/projects,
  keeps the chats with your messages in the year, and drops tool output,
  system notes and Claude's hidden reasoning. Runs on your machine; nothing is
  uploaded. Use when the user says "import my Claude chats", "load my export",
  "start my Claude Wrapped", "where is my Claude export", "use my Claude Code
  history", or before any other /wrapped-* skill when wrapped/chats.json is
  missing.
argument-hint: "[find | run --export <zip> [--year 2026] | stats]"
---

# wrapped-import

The Importer is step one of Claude Wrapped. It turns your own chat history
into one tidy file so the other ten skills can count, group and read it.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/importer.py" find
python3 "${CLAUDE_SKILL_DIR}/importer.py" run --export ~/Downloads/data-2026-12-13.zip
python3 "${CLAUDE_SKILL_DIR}/importer.py" run --export ~/Downloads/data-2026-12-13.zip --no-code
python3 "${CLAUDE_SKILL_DIR}/importer.py" run                  # Claude Code transcripts only
python3 "${CLAUDE_SKILL_DIR}/importer.py" run --year 2025 --tz -05:00
python3 "${CLAUDE_SKILL_DIR}/importer.py" stats
```

Every command takes `--dir` (default `wrapped`) and `--json`.

## Get the export first

Claude can't read your claude.ai chats from inside a chat. The user downloads
them once:

1. claude.ai (or the Claude app) > **Settings** > **Privacy** > **Export data**.
2. The download link arrives by email. Save the zip, for example to Downloads.
3. Run `find`: it lists export zips and folders in Downloads, Desktop and the
   current folder, newest first, and counts the Claude Code sessions on this
   machine. Then `run --export <that path>`.

No export yet? `run` with no `--export` imports only Claude Code transcripts.
That is a fine first Wrapped for someone who lives in Claude Code; say so and
offer to redo it when the export arrives.

## What it reads and writes

| file | what |
| --- | --- |
| the export zip / folder / `conversations.json` | every chat: name, messages (`sender` human or assistant, `created_at`, text blocks), attached file names |
| `~/.claude/projects/*/*.jsonl` | Claude Code sessions: your typed prompts and Claude's text replies, the session title, the project folder |
| `wrapped/chats.json` | writes the year's chats, oldest first: `id`, `source`, `title`, `project`, `created`, `updated`, `messages` (`role`, `at` in UTC, `text`) |

## What it keeps and drops

- Keeps a chat when it has at least one of your messages in the year (in your
  local time, or `--tz`). A chat you started on December 30 and came back to
  on January 2 counts.
- Claude Code: keeps what you typed and Claude's written replies. Drops tool
  calls and tool output, Claude's thinking, subagent traffic, meta lines,
  slash-command echoes and `<system-reminder>` blocks.
- claude.ai: keeps text blocks and appends `[file: name]` for attachments
  (names only, never their contents).
- Untitled chats get the first 60 characters of your first message as a title.
- The same chat imported twice (two exports) is kept once.

## Rules

- **Your data stays here.** The importer reads files on this machine and
  writes one file next to them. It never opens a network connection. Don't
  paste chats.json into a web tool or a chat with someone else.
- **Don't print chats back.** Report counts, the date range and the first
  chat's title. Don't echo message bodies into the conversation.
- **Ask before reading someone else's export.** Only import an export the user
  says is theirs.
- **The year.** Default is this year in the machine's time zone. If the user
  travels or wants a specific zone, pass `--tz` and use the same `--tz` in
  every other Wrapped skill.

## After the import

Tell the user what was found in one or two lines, for example:

> 412 chats from 2026: 398 on claude.ai, 14 in Claude Code. First chat:
> January 3, "Morning routine ideas".

Then carry on with the rest of the Wrapped: `/wrapped-numbers`,
`/wrapped-topics`, `/wrapped-clock`, `/wrapped-twin`, `/wrapped-archive`,
`/wrapped-unfinished`, `/wrapped-personality`, `/wrapped-insights`, then
`/wrapped-story` to build the slideshow. "Make my Claude Wrapped" runs all of
it through `/wrapped-story`.

## Troubleshooting

| message | what to do |
| --- | --- |
| `No conversations.json inside ...` | The zip is not a Claude export, or it is still downloading. Re-download from the email. |
| `Nothing to import` | No export given and no Claude Code transcripts on this machine. Get the export first. |
| `No chats with your messages in 2026` | Wrong year or an old export. Try `--year`, or request a fresh export. |
| `... is a ChatGPT export, not a Claude one` | That zip came from ChatGPT. Export from claude.ai instead. |
| fewer chats than expected | Deleted chats are not in the export. Chats in other accounts or organisations need their own export. |
| Claude Code starts late in the year | Claude Code deletes old transcripts after a while (the `cleanupPeriodDays` setting). Older sessions are gone; raise the setting so next year's Wrapped has them. |
