---
name: wrapped-share
description: >-
  Share Cards. Turns your Claude Wrapped into 1080x1920 story cards (one SVG
  per slide: numbers, top topics, peak hour, prompting twin, longest chat,
  unfinished projects, personality, top question, goals) ready for Instagram
  or TikTok stories, and runs a privacy check so you never post an email,
  phone number, API key, card number or street address. Use when the user
  says "make share cards", "make my Wrapped postable", "export my Wrapped for
  Instagram", "story cards", "can I post this", "is this safe to share" or
  "check this for private info".
argument-hint: "[cards | cards --show-titles | check <file...>]"
---

# wrapped-share

The Share Cards tool draws one 9:16 card per Wrapped slide, in the same design
as the story, and checks every card before it keeps it. It works offline from
the files in `wrapped/` and writes plain SVG files the user can post, open in
any browser, or convert to PNG.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/share.py" cards [--show-titles] [--force]
python3 "${CLAUDE_SKILL_DIR}/share.py" check <file or folder...>
```

Every command takes `--dir` (default `wrapped`) and `--json`.

## What it reads and writes

| file | what |
| --- | --- |
| `wrapped/*.json` | the same files /wrapped-story reads (numbers, topics, clock, twin, archive, unfinished, personality, insights, chats) |
| `wrapped/cards/NN-<slide>.svg` | one 1080x1920 card per slide with data, numbered in story order (`01-intro.svg` ... `14-outro.svg`) |

Each run rewrites the whole `wrapped/cards/` set, so a card that now fails the
check does not linger from an earlier run.

## The privacy check

`check` reads the visible text of an .svg or .html file (and any .txt, .md or
.json as is) and flags:

| kind | what it looks for |
| --- | --- |
| email | `name@example.com` |
| phone | `(555) 123-4567`, `555-123-4567`, `+1 555 123 4567`, `+44 20 7946 0958` |
| api key | `sk-...`, `sk-ant-...`, `sk-proj-...`, `ghp_...`, `gho_...`, `github_pat_...`, `AKIA...`, `xox...` (Slack) |
| jwt, bearer token | `eyJ...` tokens, `Bearer abc123...` |
| uuid, hex token | `550e8400-e29b-...`, any run of 20+ hex characters with letters and digits |
| secret value | whatever follows key, api key, secret, token or password with `: `, `=` or ` is ` (`password is hunter2`); after `: ` or ` is ` it must look like a token, so "the secret is consistency" passes |
| card number | a 13 to 19 digit run that passes the Luhn check |
| street address | a house number and a street: `123 Main St`, `42 Baker Street` |

Each hit prints the file, the line, the kind and a masked snippet
(`jan**********com`), never the full value. Exit code 1 on any hit, 0 when clean.

`cards` runs the check on every card it writes. A card that fails is deleted
and listed as REFUSED with its hits, and the command exits 1. `--force` keeps
it anyway; only use that when the user has looked at the hit and says it is
fine (a fake number in a joke, say).

## Steps

1. Make sure the story data exists: run `python3 "${CLAUDE_SKILL_DIR}/../wrapped-story/story.py" slides`.
   If it says "Run /wrapped-import first", run /wrapped-story first.
2. Run `cards`. Tell the user how many cards were written and where.
3. If a card was refused, show the kind and masked snippet, find the text in
   the source JSON (usually a topic, project or goal name, or a habit Claude
   wrote) and offer to fix it there, then run `cards` again.
4. Before the user posts the story HTML itself, run
   `check wrapped/wrapped-<year>.html`.
5. To get PNGs, open a card in a browser and screenshot it, or on macOS
   `qlmanage -t -s 1920 -o . wrapped/cards/02-numbers.svg`.

## Example

From the test year (a candle side business, a Japan trip, a budget app that
went quiet in February):

```
Wrote 14 cards (1080x1920 SVG) to wrapped/cards
  01-intro.svg
  02-numbers.svg
  03-topics.svg
  04-clock.svg
  ...
  14-outro.svg
Chat titles: hidden (pass --show-titles to show)
```

With a goal named "Email jane@example.com about wholesale", the goals card is
refused:

```
REFUSED 13-goals.svg: it would post something private
    email          jan**********com
```

## Fine print

- Chat titles stay off the cards unless `--show-titles`: the longest chat
  becomes "a chat in March".
- The check is a safety net, not a guarantee. It looks for common patterns;
  names of people, private project names or health details are up to the user
  to judge. Read every card before posting.
- Fonts are the system font stack, so a card can look slightly different on
  another computer. Nothing is downloaded.
- Nothing is posted for you. The cards stay in `wrapped/cards/` until the
  user shares them.
