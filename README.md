# The Wrapped skill

Claude Wrapped: your whole year of Claude chats as a story. Top topics, peak hour, prompting twin, personality.

Free, MIT, no signup, no API key. It runs on your own chat history, on your
own machine. The tools are plain Python that never open a network connection.

It's 11 skills. One finds your five topics of the year. Another finds the
exact hour you talk to Claude the most. One finds your prompting twin, one
your longest chat ever, and one every project you started but never finished.
And the craziest part is the Personality skill: Claude reads your chats and
tells you who you are. Your habits, your blind spots and the one question you
asked the most. Then it gives you insights to reach your goals next year, and
the whole thing plays as a swipeable story.

## Install

Paste this into Claude:

```
https://github.com/Jakeschincariol/wrapped-skill

install skill
```

Or as a plugin, in Claude Code:

```
/plugin marketplace add Jakeschincariol/wrapped-skill
/plugin install wrapped-skill@wrapped-skill
```

Claude Code namespaces plugin skills, so installed as a plugin they show up as
`/wrapped-skill:wrapped-story` and so on. Copy the folders instead if you want
plain `/wrapped-story`:

```bash
git clone https://github.com/Jakeschincariol/wrapped-skill.git
cp -r wrapped-skill/wrapped-* ~/.claude/skills/
```

Keep the eleven folders next to each other: `/wrapped-story` runs the others
from there. The tools need Python 3.8 or newer. Nothing to pip install.

### Then get your chats

- **claude.ai and the Claude app:** Settings > Privacy > **Export data**. The
  download link arrives by email. Save the zip, to Downloads for example.
- **Claude Code:** nothing to do. Your sessions are already on your machine in
  `~/.claude/projects`.

Then say **"make my Claude Wrapped"**.

## The eleven

| command | name | what it does |
| --- | --- | --- |
| `/wrapped-import` | Importer | Loads your claude.ai export and your Claude Code sessions into one file. Keeps your words and Claude's replies; drops tool output, system notes and pasted text. |
| `/wrapped-numbers` | Year in Numbers | Chats, messages, words you typed, words you read, days active, your longest streak, your first chat, your busiest day and month. |
| `/wrapped-topics` | Top Topics | Your five topics of the year, ranked by chats. Keyword groups from your own messages, then Claude names them. |
| `/wrapped-clock` | Peak Hour | The exact hour you talk to Claude the most, the minute, the night of the week, and whether you're a night owl. |
| `/wrapped-twin` | Twin Finder | Your prompting twin: which of 12 prompting styles is closest to yours, the match, and the three habits you share. |
| `/wrapped-archive` | Archivist | Your longest chat ever: messages, words, days, active minutes. Plus the top five. |
| `/wrapped-unfinished` | Project Keeper | Every project you started but never finished: when you started, when it went quiet, how far it got. |
| `/wrapped-personality` | Personality | Claude reads a sample of your chats with the numbers and tells you who you are: a type, three habits, two blind spots, the one question you asked the most. |
| `/wrapped-insights` | Coach | Three insights from your year and a plan for up to three goals, tied to what you actually did. |
| `/wrapped-story` | Storyteller | The swipeable story: one HTML file, tap or swipe through it. Also runs the whole chain. |
| `/wrapped-share` | Share Cards | 9:16 cards to post, checked for emails, phone numbers, keys and card numbers first. |

## How it works

Everything lands in a `wrapped/` folder where you run it. Each skill reads
what the importer wrote:

```
import                                         (your chats -> wrapped/chats.json)
numbers, topics, clock, twin, archive, unfinished   (the counting: plain Python)
personality -> insights                        (Claude reads the evidence and writes)
story -> share                                 (the slideshow and the cards)
```

The counting is done by the tools, so the numbers are exact and the same
every time. The writing (topic names, your type, habits, blind spots,
insights) is Claude reading an evidence file the tools prepare, and every
habit and blind spot has to cite something from it.

An example, on the made-up year the tests use (time zone -05:00): someone
with a candle side business who codes, trains, writes video scripts and plans
a trip to Japan.

1. **`/wrapped-import`** reads 110 claude.ai chats and 2 Claude Code
   sessions: 112 chats with your messages in 2026. Two chats from December
   2025 stay out; "New year plans", started December 30, stays in because
   you came back to it on January 2.
2. **`/wrapped-numbers`**: 795 messages, 398 of them yours. 2,508 words typed,
   16,940 read. 114 days active, a 9-day streak from March 14 to 22.
3. **`/wrapped-topics`**: 1 Candle shop (32 chats), 2 Coding, 3 the Japan
   trip, 4 Fitness, 5 Video scripts. The tool finds the keyword groups
   (candle, shop, wax, soy, scent); Claude names them.
4. **`/wrapped-clock`**: 11 PM. 40.2% of your messages, most often at 11:47
   PM. Night Owl.
5. **`/wrapped-twin`**: The Startup Founder, 94% match. You both prompt late
   at night, say "make it shorter" and keep prompts short.
6. **`/wrapped-archive`**: "Plan my Japan trip", 118 messages over 9 nights.
7. **`/wrapped-unfinished`**: the budget app (January 6 to February 2, about
   40% done) and Spanish lessons (quiet since February 14).
8. **`/wrapped-personality`**: the question you asked the most, "Can you make
   this shorter?", 87 times. Claude reads the evidence pack and writes the
   rest, for example: *The Midnight Builder. You start big things at 11 PM.*
   Three habits and two blind spots, each citing what it's based on.
9. **`/wrapped-insights`**: "launch my candle shop" matches 37 chats, steady
   momentum. Three insights and a next step for each goal.
10. **`/wrapped-story`** builds `wrapped/wrapped-2026.html`: 14 slides, from
    "Your 2026 with Claude" to "That was your 2026."
11. **`/wrapped-share`** writes 14 cards at 1080x1920 and checks each one
    before it keeps it.

## The tools

```bash
python3 wrapped-import/importer.py find                     # look for an export and Claude Code sessions
python3 wrapped-import/importer.py run --export ~/Downloads/data-2026-12-13.zip
python3 wrapped-numbers/numbers.py run
python3 wrapped-topics/topics.py run
python3 wrapped-clock/clock.py run
python3 wrapped-twin/twin.py run
python3 wrapped-archive/archive.py run
python3 wrapped-unfinished/unfinished.py run
python3 wrapped-personality/personality.py pack            # the evidence Claude reads
python3 wrapped-personality/personality.py save draft.json # Claude's write-up, checked
python3 wrapped-insights/insights.py evidence --goal "run a half marathon"
python3 wrapped-story/story.py build                       # wrapped/wrapped-2026.html
python3 wrapped-share/share.py cards                       # wrapped/cards/*.svg
```

Every tool takes `--dir` (default `wrapped`) and `--json`; the time-based
ones take `--tz` (your machine's zone by default, or an offset like `-05:00`).
Each tool's `--help` lists every command.

```bash
python3 -m unittest discover -s tests -v
```

The tests run offline on a made-up year: a person with a candle side
business, a Japan trip and a budget app they never finished.

## Fine print

**Your chats never leave your machine.** The tools read your export and your
Claude Code folder and write to `wrapped/`. None of them opens a network
connection (a test checks every import). The personality and insights steps
are Claude reading a file in the same conversation you're already in.

**Share on purpose.** The story and the cards hide chat titles unless you ask
for them (`--show-titles`), and `/wrapped-share` refuses a card that contains
an email, a phone number, an API key or a card number.

**What it counts.** Your own messages decide topics, hours and habits.
Deleted chats aren't in the export. Claude Code deletes old sessions after a
while (the `cleanupPeriodDays` setting), so a Claude Code-only Wrapped may
start late in the year.

**The twin is a style, not a person.** The 12 prompting styles are written
into the tool. Nobody else's chats are used.

**It's a mirror, not a diagnosis.** The personality step refuses medical and
diagnostic labels and never guesses things like religion, ethnicity or
orientation. Insights are suggestions, not medical, legal or financial advice.

Spotify and Spotify Wrapped are trademarks of Spotify AB. Claude is a
trademark of Anthropic. This project is not affiliated with or endorsed by
either.

## Files

```
wrapped-import/       SKILL.md, importer.py
wrapped-numbers/      SKILL.md, numbers.py
wrapped-topics/       SKILL.md, topics.py
wrapped-clock/        SKILL.md, clock.py
wrapped-twin/         SKILL.md, twin.py
wrapped-archive/      SKILL.md, archive.py
wrapped-unfinished/   SKILL.md, unfinished.py
wrapped-personality/  SKILL.md, personality.py
wrapped-insights/     SKILL.md, insights.py
wrapped-story/        SKILL.md, story.py
wrapped-share/        SKILL.md, share.py
tests/                unittest suite + a made-up year of chats
```

MIT. Made by [Jake Schincariol](https://opusjake.ai).
