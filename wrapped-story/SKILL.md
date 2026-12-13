---
name: wrapped-story
description: >-
  Storyteller, and the one-command entry point for Claude Wrapped. Runs the
  whole chain on the user's own chat history (import, numbers, top topics,
  peak hour, prompting twin, longest chat, unfinished projects, personality,
  insights) and builds the swipeable Wrapped story: ONE self-contained HTML
  file with Instagram-story controls, huge numbers and no network. Use when
  the user says "make my Claude Wrapped", "do my Claude Wrapped", "Claude
  Wrapped", "my year with Claude", "build the Wrapped story", "show me my
  year in Claude", "rebuild the story" or "open my Wrapped".
argument-hint: "[build | build --show-titles | slides | (no argument: run the whole chain)]"
---

# wrapped-story

The Storyteller turns the files in `wrapped/` into `wrapped/wrapped-<year>.html`:
a story you tap through like Instagram, made only from the user's own data,
on the user's own machine. Nothing is uploaded, nothing is fetched. The page
has no external fonts, images or scripts, so it opens offline and is safe to
send as a file.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/story.py" build [--out wrapped/wrapped-2026.html] [--show-titles] [--seconds 5]
python3 "${CLAUDE_SKILL_DIR}/story.py" slides
```

Every command takes `--dir` (default `wrapped`) and `--json`.

## What it reads and writes

| file | from | slide |
| --- | --- | --- |
| `wrapped/chats.json` | /wrapped-import | intro, outro (fallback recap) |
| `wrapped/numbers.json` | /wrapped-numbers | Year in numbers, outro recap |
| `wrapped/topics.json` | /wrapped-topics | Top topics (ranked 1-5) |
| `wrapped/clock.json` | /wrapped-clock | Peak hour (24-bar chart and the clock) |
| `wrapped/twin.json` | /wrapped-twin | Prompting twin |
| `wrapped/archive.json` | /wrapped-archive | Longest chat |
| `wrapped/unfinished.json` | /wrapped-unfinished | Unfinished business (progress bars) |
| `wrapped/personality.json` | /wrapped-personality | Personality, Habits, Blind spots, Top question |
| `wrapped/insights.json` | /wrapped-insights | Insights, Goals |
| `wrapped/wrapped-<year>.html` | written here | the story |

A missing file skips its slides; `slides` lists what is ready and which skill
makes the rest. If `chats.json` and every stat file are missing it stops with
"Run /wrapped-import first".

## Make my Claude Wrapped (the whole chain)

When the user asks for their Claude Wrapped, run these in order from the
folder where `wrapped/` should live (their home folder or the current
project). The sibling skills sit next to this one, so their tools are at
`${CLAUDE_SKILL_DIR}/../<folder>/`. That stays true when the pack is installed
as a plugin under a namespace: the folders are still siblings.

1. Import. Find the claude.ai export first; if none is found, tell the user
   how to get it (claude.ai > Settings > Privacy > Export data, the link comes
   by email) and offer to go on with Claude Code transcripts only.

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-import/importer.py" find
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-import/importer.py" run --export ~/Downloads/<the export zip>
   ```

2. The six stat tools (any order, each writes its own JSON):

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-numbers/numbers.py" run
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-topics/topics.py" run
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-clock/clock.py" run
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-twin/twin.py" run
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-archive/archive.py" run
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-unfinished/unfinished.py" run
   ```

   Read `topics.json` and `unfinished.json`. If a name is just a list of
   terms, give it a short human name (`topics.py name 1 "Candle side business"`,
   `unfinished.py set 1 --name "Budget app" --done 30`).

3. Personality. `pack` writes `wrapped/personality-pack.md`. Read it, then
   write `wrapped/personality-draft.json` yourself (the schema is in
   /wrapped-personality: a type, a one-line summary, 3 habits and 2 blind
   spots with evidence, the top question) and save it:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-personality/personality.py" pack
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-personality/personality.py" save wrapped/personality-draft.json
   ```

4. Insights. Ask the user for up to 3 goals for next year (or use the ones
   their chats make obvious), pull the evidence, write
   `wrapped/insights-draft.json` (3 insights, the goals) and save it:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-insights/insights.py" evidence --goal "launch my side business"
   python3 "${CLAUDE_SKILL_DIR}/../wrapped-insights/insights.py" save wrapped/insights-draft.json
   ```

5. Build the story:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/story.py" build
   ```

6. Open it for the user (`open wrapped/wrapped-<year>.html` on macOS,
   `xdg-open` on Linux, `start` on Windows) and tell them: tap the right half
   for next, the left half for back, swipe, arrow keys, space pauses, hold to
   pause. Then offer /wrapped-share for postable cards.

If a step fails, say which one and carry on: the story skips what is missing.

## The slides

intro "Your 2026 with Claude", Year in numbers, Top topics, Peak hour, Prompting
twin, Longest chat, Unfinished business, Personality, Habits, Blind spots, Top
question ("asked N times"), Insights, Goals, outro (chats and days recap,
"Watch again", and the credit line "Made with the Wrapped skill ·
github.com/Jakeschincariol/wrapped-skill").

Design: Claude clay #D97757, cream #F5F0E8 and ink #1F1E1D plus three duotone
backgrounds (plum, ochre, rose). System fonts only. Motion is a count-up and a
short staggered fade, and both switch off under "reduce motion". On a phone it
fills the screen; on a computer it sits in the middle at 9:16 with arrow buttons.

Open `wrapped-2026.html#slide=4` to jump to a slide; add `&still=1` to freeze
it (handy for screenshots).

## Privacy

- Chat titles are hidden by default. The longest chat shows as "a chat in
  March", and any chat title Claude quoted in a habit, blind spot, insight or
  next step is swapped the same way. Pass `--show-titles` only if the user
  wants them and the story stays private.
- Topic names, project names, goals and the top question are shown: they are
  the point of the story. Read them before sharing.
- Before the user posts or sends the HTML, run
  `python3 "${CLAUDE_SKILL_DIR}/../wrapped-share/share.py" check wrapped/wrapped-<year>.html`.
- Every piece of data is HTML-escaped and the JSON in the page is escaped so a
  title like `</script>` cannot break out. The page loads nothing from the web.

## What it never does

- Never uploads, posts or emails the story. The user decides where it goes.
- Never invents a number: a slide with no data is left out, not filled in.
- Never shows chat titles unless asked with `--show-titles`.
