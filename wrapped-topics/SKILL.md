---
name: wrapped-topics
description: >-
  Top Topics. Finds your five topics of the year with Claude: groups your
  chats by the words you used (keyword groups, no AI model and no upload),
  ranks them by how much you talked about each, and shows each topic's key
  terms, chat count, share and example titles. Claude then reads the terms
  and titles and gives every topic a short human name like "My side
  business". Use when the user says "what do I talk to Claude about most",
  "my top topics", "what did I use Claude for this year", "my Claude
  topics", "what are my top 5 things I ask Claude", or "name my topics".
argument-hint: "[run [--tz -05:00] | show | name <rank> \"<name>\"]"
---

# wrapped-topics

Top Topics is the "what you talked about" slide of Claude Wrapped: your five
biggest subjects of the year, each with a name that sounds like you.

It needs `/wrapped-import` first. Without `wrapped/chats.json` it stops with
"Run /wrapped-import first (no wrapped/chats.json)." and exit code 2.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/topics.py" run                      # your machine's time zone
python3 "${CLAUDE_SKILL_DIR}/topics.py" run --tz -05:00
python3 "${CLAUDE_SKILL_DIR}/topics.py" show
python3 "${CLAUDE_SKILL_DIR}/topics.py" name 1 "My side business"
python3 "${CLAUDE_SKILL_DIR}/topics.py" show --json
```

Every command takes `--dir` (default `wrapped`) and `--json`. `run` takes
`--tz` (`local` default) and `--top` (default 5).

## What it reads and writes

| file | what |
| --- | --- |
| `wrapped/chats.json` | reads the year, chat titles and your own messages (Claude's replies are ignored) |
| `wrapped/topics.json` | writes `year`, `topics` (`rank`, `name`, `terms`, `chats`, `your_messages`, `share`, `examples`, `chat_ids`), `named_by` (`terms` or `claude`), `other_chats` |

## The method (keyword groups, then Claude names them)

Nothing here is a language model. It is word counting you can follow:

1. **Clean.** Pasted things are not what you talk about, so they go first:
   code blocks and inline code, links, file paths (`~/Downloads/...`,
   `@"/Users/..."` attachments, anything with `/` or `\`), file names like
   `clip.mp4`, uuids and other ids. Words with digits, hex-looking strings
   and words over 20 letters are dropped too.
2. **Words.** Each chat's title and your messages in the year are split into
   lowercase words, and plurals are folded ("candles" is "candle"). English
   stopwords and chat filler ("make", "shorter", "options", "thanks",
   "please", "help", "write", "give", "can", "want" and more) are dropped.
3. **Weights.** A word counts once per chat: 3 if it is in the title, 1 if
   only in your messages, 4 if both. Rare words weigh more than words in
   every chat (idf).
4. **Word families.** A short built-in list links words from one area, so
   "python" and "react" count as coding and "squat" and "protein" as fitness
   even when no chat uses both. Families: code, fitness, travel, video,
   business.
5. **Seeds.** The heaviest word left seeds a group, and words that mostly
   show up in the same chats join it. A chat joins when those words are in
   its title or several are in what you wrote. Then the next seed.
6. **Settle.** Each chat moves to the group it is most like (cosine
   similarity, a few k-means passes). Chats that fit nothing go to "other".
7. **Rank.** Groups are ranked by how many of your messages they hold (how
   much you talked about it), then by chats. The top five are your topics.
   `share` is the topic's percent of your chats; `other_chats` is the rest.

The default `name` is a label from the words: a title phrase a third of the
chats share ("Candle shop"), a family name when at least 2 of the top 3 terms
are in that family ("Coding"), or the top terms ("Japan and kyoto"). No two
topics get the same label. It is a placeholder until Claude names it.

## Steps

1. Check `wrapped/chats.json` exists. If not, run `/wrapped-import` first.
2. Run `run` with the same `--tz` as the import.
3. **Name the topics.** For each topic read its `terms` and `examples` and
   give it a short human name, 2 to 4 words, the way the user would say it:
   "My side business", not "Candle commerce operations". Use what the titles
   show; don't guess at things they don't. Then save each one:
   `topics.py name <rank> "<name>"` (40 characters at most). That sets
   `named_by` to `claude`.
4. Tell the user the five in one short list: rank, name, chats. Offer to
   rename any they don't like; their words win.
5. Re-running `run` resets the names to the word labels, so name them again
   after a re-run.

## Example

The synthetic test year in `tests/fixtures/wrapped` (`--tz -05:00`). Real
output of `run`:

```
YOUR TOP TOPICS 2026 (named by terms)
  1. Candle shop  32 chats (28.6%), 99 of your messages
     terms: candle, shop, wax, soy, scent
     e.g. Candle shop margins | Candle shop pricing | Wholesale pitch for candle shop
  2. Coding  24 chats (21.4%), 77 of your messages
     terms: error, loop, python, react, api
  3. Japan and kyoto  5 chats (4.5%), 75 of your messages
     terms: japan, kyoto, tokyo, food, pass
  4. Fitness  16 chats (14.3%), 51 of your messages
     terms: meal, protein, prep, squat, weekly
  5. Video content  13 chats (11.6%), 39 of your messages
     terms: reel, video, script, hook, routine
  other chats: 22
```

Then Claude names them, for example `name 1 "My side business"`,
`name 3 "The Japan trip"`, `name 5 "Making reels"`. Japan ranks third with
only 5 chats because one of them is a 118-message trip plan.

## Rules

- **Everything stays on this machine.** No model call, no upload, no network.
  Claude names the topics from the terms and titles the tool prints.
- **Titles, not bodies.** It prints words and chat titles, never messages.
- **Honest names.** A name describes what the chats show. Don't invent a goal,
  a diagnosis or a private detail the titles don't contain.
- **Small years are fine.** With few chats you get fewer than five topics.

## Troubleshooting

| message | what to do |
| --- | --- |
| `Run /wrapped-import first (no wrapped/chats.json).` | Run `/wrapped-import`, or pass `--dir`. |
| `Not enough chats of yours in 2026 to find topics.` | A topic needs at least 2 chats. Import more history. |
| `No topic ranked 6 (there are 5).` | Ranks run 1 to 5. Check `show`. |
| two of my topics are one thing | Run `run --top 6` and name the two the same thing, or tell the user it is a keyword split. |
