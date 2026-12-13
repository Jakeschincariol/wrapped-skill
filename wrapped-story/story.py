#!/usr/bin/env python3
"""Storyteller for wrapped-story. Standard library only, no network.

Turns the stat files in wrapped/ into ONE self-contained HTML file you open in
a browser: a swipeable, Instagram-story style "Claude Wrapped" for your year.

    python3 story.py build [--out wrapped/wrapped-2026.html] [--show-titles] [--seconds 5]
    python3 story.py slides                      # which slides will be built, which are missing
    add --dir DIR (data folder, default wrapped) and --json

Slides, in order, each skipped when its file is missing:
  intro, numbers, topics, clock (peak hour), twin, archive (longest chat),
  unfinished, personality, habits, blind-spots, question (top question),
  insights, goals, outro.

The page: inline CSS and JS, the system font stack, no network, no external
fonts or images. Every piece of your data is HTML-escaped, and the small JSON
block the script reads is escaped so no text can close the <script> tag.
Chat titles are hidden unless you pass --show-titles: the longest chat becomes
"a chat in March", and any chat title quoted inside a habit, blind spot or
insight is swapped the same way.

Controls: tap the right half (next) or left half (back), swipe, arrow keys,
space pauses, hold to pause, auto-advance every --seconds. Open with
#slide=N to jump to slide N, add &still=1 to freeze it (for screenshots).
"""

import argparse
import html
import io
import json
import os
import re
import sys
from datetime import date, datetime

FILES = ("chats", "numbers", "topics", "clock", "twin", "archive", "unfinished", "personality", "insights")

# key, label, file it needs, the skill that writes that file, theme
SLIDES = [
    ("intro", "Intro", None, "wrapped-import", "clay"),
    ("numbers", "Year in numbers", "numbers", "wrapped-numbers", "ink"),
    ("topics", "Top topics", "topics", "wrapped-topics", "cream"),
    ("clock", "Peak hour", "clock", "wrapped-clock", "plum"),
    ("twin", "Prompting twin", "twin", "wrapped-twin", "ochre"),
    ("archive", "Longest chat", "archive", "wrapped-archive", "ink"),
    ("unfinished", "Unfinished business", "unfinished", "wrapped-unfinished", "rose"),
    ("personality", "Personality", "personality", "wrapped-personality", "clay"),
    ("habits", "Habits", "personality", "wrapped-personality", "cream"),
    ("blind-spots", "Blind spots", "personality", "wrapped-personality", "plum"),
    ("question", "Top question", "personality", "wrapped-personality", "ink"),
    ("insights", "Insights", "insights", "wrapped-insights", "rose"),
    ("goals", "Goals", "insights", "wrapped-insights", "ochre"),
    ("outro", "Recap", None, "wrapped-numbers", "clay"),
]

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]
FOOTER = "Made with the Wrapped skill · github.com/Jakeschincariol/wrapped-skill"


# ---------------------------------------------------------------- helpers

def esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def script_json(obj):
    """JSON that is safe inside <script>: no <, >, & or line separators survive raw."""
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True)
    for a, b in (("&", "\\u0026"), ("<", "\\u003c"), (">", "\\u003e"),
                 (" ", "\\u2028"), (" ", "\\u2029")):
        s = s.replace(a, b)
    return s


def read_json(path):
    if not os.path.isfile(path):
        return None
    try:
        with io.open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (ValueError, OSError):
        print("Skipping %s: not valid JSON." % path, file=sys.stderr)
        return None
    return doc if isinstance(doc, dict) else None


def load_data(data_dir):
    return dict((name, read_json(os.path.join(data_dir, name + ".json"))) for name in FILES)


def num(v, default=0):
    try:
        if v is None or isinstance(v, bool):
            return default
        return int(round(float(v)))
    except (TypeError, ValueError):
        return default


def fnum(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def commas(n):
    return "{:,}".format(num(n))


def parse_day(s):
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def month_of(s):
    d = parse_day(s)
    return MONTHS[d.month - 1] if d else None


def short_date(s):
    d = parse_day(s)
    return "%s %d" % (MONTHS[d.month - 1][:3], d.day) if d else ""


def plural(n, word, many=None):
    return "%s %s" % (commas(n), word if num(n) == 1 else (many or word + "s"))


def a_chat_in(when):
    m = month_of(when)
    return "a chat in %s" % m if m else "one of your chats"


def duration(minutes):
    m = num(minutes)
    if m < 60:
        return "%d min" % m
    h, r = divmod(m, 60)
    return "%d h %d min" % (h, r) if r else "%d h" % h


def size_for(text, steps, last):
    n = len(text or "")
    for limit, cls in steps:
        if n <= limit:
            return cls
    return last


def year_of(data):
    for name in ("numbers", "chats", "topics", "clock", "unfinished"):
        doc = data.get(name)
        if doc and num(doc.get("year")):
            return num(doc.get("year"))
    return date.today().year


def known_titles(data):
    """(title, when) pairs from every file that carries chat titles."""
    out = []
    chats = data.get("chats") or {}
    for c in chats.get("chats") or []:
        if isinstance(c, dict) and c.get("title"):
            out.append((c["title"], c.get("created")))
    arc = data.get("archive") or {}
    lg = arc.get("longest") or {}
    if lg.get("title"):
        out.append((lg["title"], lg.get("started")))
    for t in arc.get("top5") or []:
        if isinstance(t, dict) and t.get("title"):
            out.append((t["title"], None))
    nb = (data.get("numbers") or {}).get("first_chat") or {}
    if nb.get("title"):
        out.append((nb["title"], nb.get("date")))
    lt = (data.get("clock") or {}).get("latest") or {}
    if lt.get("title"):
        out.append((lt["title"], lt.get("at_local")))
    for p in (data.get("unfinished") or {}).get("projects") or []:
        for t in (p or {}).get("titles") or []:
            out.append((t, (p or {}).get("first")))
    for t in (data.get("topics") or {}).get("topics") or []:
        for e in (t or {}).get("examples") or []:
            out.append((e, None))
    return out


class Ctx(object):
    def __init__(self, data, show_titles):
        self.data = data
        self.show_titles = show_titles
        self.year = year_of(data)
        pairs = {}
        for title, when in known_titles(data):
            t = " ".join(str(title).split())
            if len(t) >= 10 and (t not in pairs or (when and not pairs[t])):
                pairs[t] = when
        self.titles = sorted(pairs.items(), key=lambda kv: -len(kv[0]))

    def title(self, title, when):
        if self.show_titles and title:
            return title
        return a_chat_in(when)

    def scrub(self, text):
        """Free text written about your chats, with chat titles swapped out unless --show-titles."""
        text = "" if text is None else str(text)
        if self.show_titles:
            return text
        for t, when in self.titles:
            if t.lower() in text.lower():
                text = re.sub(re.escape(t), a_chat_in(when), text, flags=re.I)
        return text


class Reveal(object):
    """Numbers the staggered reveal: each call returns the next attribute string."""
    def __init__(self):
        self.i = 0

    def __call__(self, cls=""):
        self.i += 1
        return ' class="r%s" style="--i:%d"' % ((" " + cls) if cls else "", self.i)


def count(n, extra=""):
    return '<span class="count" data-to="%d">%s</span>%s' % (num(n), commas(n), esc(extra))


# ---------------------------------------------------------------- slides

def s_intro(ctx):
    r = Reveal()
    nb = ctx.data.get("numbers") or {}
    months = nb.get("by_month") if isinstance(nb.get("by_month"), list) else None
    strip = ""
    if months and len(months) == 12:
        top = max([num(x) for x in months] + [1])
        bars = "".join('<div class="mb"><i style="height:%.1f%%"></i><b>%s</b></div>'
                       % (max(4.0, 100.0 * num(v) / top), MONTHS[k][0]) for k, v in enumerate(months))
        strip = '<div%s><div class="months" aria-hidden="true">%s</div></div>' % (r(), bars)
    return """
<div%s><p class="eyebrow">Claude Wrapped</p></div>
<div class="grow center">
 <p%s>Your</p>
 <h1%s>%d</h1>
 <p%s>with Claude</p>
</div>
%s
<p%s>Tap to start</p>""" % (r(), r("kicker"), r("mega"), ctx.year, r("kicker"), strip, r("hint"))


def s_numbers(ctx):
    nb = ctx.data["numbers"]
    if not num(nb.get("chats")):
        return None
    r = Reveal()
    streak = nb.get("longest_streak") or {}
    stats = [(nb.get("messages"), "messages"), (nb.get("words_typed"), "words you typed"),
             (nb.get("days_active"), "days you showed up"), (streak.get("days"), "day longest streak")]
    cells = "".join('<div class="stat"><div class="sv">%s</div><div class="sl">%s</div></div>'
                    % (count(v), esc(label)) for v, label in stats if v is not None)
    foot = []
    fc = nb.get("first_chat") or {}
    if fc.get("date"):
        foot.append("First chat %s, %s." % (short_date(fc["date"]), esc(ctx.title(fc.get("title"), fc["date"]))))
    bm = nb.get("busiest_month") or {}
    if bm.get("label"):
        foot.append("Busiest month: %s, %s." % (esc(bm["label"]), esc(plural(bm.get("chats"), "chat"))))
    foot_html = '<p%s>%s</p>' % (r("foot"), "<br>".join(foot)) if foot else ""
    return """
<div%s><p class="eyebrow">Year in numbers</p></div>
<div class="grow">
 <p%s>This year you started</p>
 <div%s>%s</div>
 <p%s>chats with Claude.</p>
</div>
<div%s>%s</div>
%s""" % (r(), r("lead"), r("hero"), count(nb.get("chats")), r("lead"), r("grid"), cells, foot_html)


def s_topics(ctx):
    topics = [t for t in (ctx.data["topics"].get("topics") or []) if isinstance(t, dict) and t.get("name")]
    if not topics:
        return None
    topics = sorted(topics, key=lambda t: num(t.get("rank"), 99))[:5]
    r = Reveal()
    by_msgs = all(t.get("your_messages") is not None for t in topics)
    weight = (lambda t: num(t.get("your_messages"))) if by_msgs else (lambda t: num(t.get("chats")))
    top = max([weight(t) for t in topics] + [1])
    rows = []
    for k, t in enumerate(topics):
        ex = ""
        if ctx.show_titles and k == 0 and t.get("examples"):
            ex = '<div class="tx">%s</div>' % esc(", ".join(str(e) for e in t["examples"][:3]))
        share = fnum(t.get("share"), -1)
        if by_msgs:
            meta = "%s · %s" % (plural(t.get("your_messages"), "message"), plural(t.get("chats"), "chat"))
        else:
            meta = plural(t.get("chats"), "chat") + (" · %s%%" % ("%g" % round(share, 1)) if share >= 0 else "")
        rows.append('<li%s><span class="rk">%d</span><div class="tb"><div class="tn">%s</div>'
                    '<div class="bar"><i style="width:%.1f%%"></i></div><div class="tm">%s</div>%s</div></li>'
                    % (r("first" if k == 0 else ""), k + 1, esc(t["name"]),
                       max(3.0, 100.0 * weight(t) / top), esc(meta), ex))
    return """
<div%s><p class="eyebrow">Top topics</p></div>
<h2%s>What your year was about</h2>
<ol class="topics grow">%s</ol>""" % (r(), r("title"), "".join(rows))


def s_clock(ctx):
    ck = ctx.data["clock"]
    ph = ck.get("peak_hour") or {}
    hours = ck.get("by_hour") if isinstance(ck.get("by_hour"), list) else []
    clock = ck.get("clock") or ph.get("label")
    if not clock:
        return None
    r = Reveal()
    m = re.match(r"^\s*(\d{1,2}(?::\d{2})?)\s*([AaPp][Mm])?\s*$", str(clock))
    big = ('%s<span class="ampm">%s</span>' % (esc(m.group(1)), esc((m.group(2) or "").upper()))) if m else esc(clock)
    chart = ""
    if len(hours) == 24:
        peak = num(ph.get("hour"), -1)
        if peak < 0:
            peak = max(range(24), key=lambda h: num(hours[h]))
        top = max([num(x) for x in hours] + [1])
        bars = "".join('<i class="%s" style="height:%.1f%%"></i>'
                       % ("pk" if h == peak else "", max(2.0, 100.0 * num(v) / top), ) for h, v in enumerate(hours))
        chart = ('<div%s><div class="chart" aria-hidden="true">%s</div>'
                 '<div class="axis"><span>12a</span><span>6a</span><span>12p</span><span>6p</span><span>11p</span></div></div>'
                 % (r(), bars))
    cap = []
    if ph.get("share") is not None and ph.get("range"):
        cap.append("%s%% of your messages landed between %s." % ("%g" % round(fnum(ph["share"]), 1),
                                                                   esc(str(ph["range"]).replace(" - ", " and ")).replace(" AM", "\u00a0AM").replace(" PM", "\u00a0PM")))
    if ck.get("night"):
        cap.append("Busiest night: %s." % esc(ck["night"]))
    chip = '<p%s>%s</p>' % (r("chip"), esc(ck["type"])) if ck.get("type") else ""
    return """
<div%s><p class="eyebrow">Peak hour</p></div>
<div class="grow">
 <p%s>Your Claude o'clock</p>
 <div%s>%s</div>
 %s
</div>
%s
<p%s>%s</p>""" % (r(), r("lead"), r("clockbig"), big, chip, chart, r("foot"), " ".join(cap))


def s_twin(ctx):
    tw = ctx.data["twin"]
    t = tw.get("twin") or {}
    if not t.get("name"):
        return None
    r = Reveal()
    shared = [s for s in (tw.get("shared") or []) if s][:4]
    chips = ""
    if shared:
        chips = '<div%s><p class="sub">You both</p><ul class="chips">%s</ul></div>' % (
            r(), "".join("<li>%s</li>" % esc(s) for s in shared))
    ru = tw.get("runner_up") or {}
    foot = ""
    if ru.get("name"):
        foot = '<p%s>Runner-up: %s, %s%%</p>' % (r("foot"), esc(ru["name"]), num(ru.get("match")))
    match = ""
    if t.get("match") is not None:
        match = '<div%s>%s<span class="pct">%%</span> <span class="unit">match</span></div>' % (
            r("matchbig"), count(t.get("match")))
    return """
<div%s><p class="eyebrow">Prompting twin</p></div>
<div class="grow">
 <p%s>Your prompts read most like</p>
 <h2%s>%s</h2>
 %s
 <p%s>%s</p>
</div>
%s
%s""" % (r(), r("lead"), r("name " + size_for(t["name"], [(14, "xl"), (22, "l")], "m")), esc(t["name"]),
         match, r("serif"), esc(t.get("blurb") or ""), chips, foot)


def s_archive(ctx):
    lg = ctx.data["archive"].get("longest") or {}
    if not num(lg.get("messages")):
        return None
    r = Reveal()
    title = ctx.title(lg.get("title"), lg.get("started"))
    bits = []
    if num(lg.get("days")):
        bits.append(plural(lg["days"], "day"))
    if num(lg.get("words")):
        bits.append(plural(lg["words"], "word"))
    if num(lg.get("active_minutes")):
        bits.append(duration(lg["active_minutes"]) + " of talking")
    span = ""
    if lg.get("started") and lg.get("ended") and lg["started"] != lg["ended"]:
        span = "%s to %s" % (short_date(lg["started"]), short_date(lg["ended"]))
    elif lg.get("started"):
        span = short_date(lg["started"])
    cls = "serifbig " + size_for(title, [(24, "l"), (44, "m")], "s")
    return """
<div%s><p class="eyebrow">Longest chat</p></div>
<div class="grow">
 <p%s>Your longest chat ever was</p>
 <h2%s>%s</h2>
 <div%s>%s</div>
 <p%s>messages back and forth</p>
</div>
<div%s>%s</div>
<p%s>%s</p>""" % (r(), r("lead"), r(cls), esc(title[:1].upper() + title[1:]), r("hero"), count(lg["messages"]),
                  r("lead"), r("row"), "".join('<span>%s</span>' % esc(b) for b in bits), r("foot"), esc(span))


def s_unfinished(ctx):
    un = ctx.data["unfinished"]
    projects = [p for p in (un.get("projects") or []) if isinstance(p, dict) and p.get("name")]
    r = Reveal()
    n = len(projects) if projects else num(un.get("count"))
    if not projects:
        return """
<div%s><p class="eyebrow">Unfinished business</p></div>
<div class="grow center">
 <div%s>0</div>
 <p%s>projects left hanging. You finished what you started.</p>
</div>""" % (r(), r("hero"), r("lead"))
    rows = []
    for p in projects[:4]:
        done = max(0, min(95, num(p.get("done"))))
        meta = ["%d%% there" % done]
        if num(p.get("chats")):
            meta.append(plural(p["chats"], "chat"))
        if p.get("status"):
            meta.append(str(p["status"]))
        titles = ""
        if ctx.show_titles and p.get("titles"):
            titles = '<div class="tx">%s</div>' % esc(", ".join(str(t) for t in p["titles"][:3]))
        rows.append('<li%s><div class="pn">%s</div><div class="pbar"><i style="width:%d%%"></i></div>'
                    '<div class="tm">%s</div>%s</li>' % (r(), esc(p["name"]), done, esc(" · ".join(meta)), titles))
    word = "project" if n == 1 else "projects"
    return """
<div%s><p class="eyebrow">Unfinished business</p></div>
<div class="grow">
 <div%s>%s</div>
 <p%s>%s you started and never finished.</p>
</div>
<ul class="projects">%s</ul>
<p%s>Still yours to finish.</p>""" % (r(), r("hero"), count(n), r("headline"), word, "".join(rows), r("foot"))


def s_personality(ctx):
    pe = ctx.data["personality"]
    if not pe.get("type"):
        return None
    r = Reveal()
    t = str(pe["type"])
    line = ctx.scrub(pe.get("line") or "")
    return """
<div%s><p class="eyebrow">Your Claude personality</p></div>
<div class="grow center">
 <p%s>You are</p>
 <h2%s>%s</h2>
 <p%s>%s</p>
</div>""" % (r(), r("lead"), r("type " + size_for(t, [(12, "xl"), (22, "l")], "m")), esc(t), r("serif"), esc(line))


def _items(ctx, items, r):
    out = []
    for k, it in enumerate(items):
        if isinstance(it, dict):
            text, ev = it.get("text"), it.get("evidence")
        else:
            text, ev = it, None
        if not text:
            continue
        evh = '<div class="ev">%s</div>' % esc(ctx.scrub(ev)) if ev else ""
        out.append('<li%s><span class="rk">%d</span><div><div class="it">%s</div>%s</div></li>'
                   % (r(), k + 1, esc(ctx.scrub(text)), evh))
    return out


def _list_slide(ctx, eyebrow, head, items):
    """eyebrow, a huge count, a headline, then the numbered list."""
    r = Reveal()
    top = r()
    hero = r("hero")
    headline = r("headline")
    rows = _items(ctx, items, r)
    if not rows:
        return None
    return """
<div%s><p class="eyebrow">%s</p></div>
<div class="grow">
 <div%s>%s</div>
 <p%s>%s</p>
</div>
<ol class="items">%s</ol>""" % (top, esc(eyebrow), hero, count(len(rows)), headline, esc(head(len(rows))),
                                 "".join(rows))


def s_habits(ctx):
    items = ctx.data["personality"].get("habits") or []
    return _list_slide(ctx, "Habits", lambda n: ("habit" if n == 1 else "habits") + " that are so you", items)


def s_blind(ctx):
    items = ctx.data["personality"].get("blind_spots") or []
    return _list_slide(ctx, "Blind spots", lambda n: ("blind spot" if n == 1 else "blind spots") + " to watch",
                       items)


def s_question(ctx):
    q = ctx.data["personality"].get("top_question") or {}
    if not q.get("text"):
        return None
    r = Reveal()
    text = str(q["text"]).strip()
    times = num(q.get("times"))
    asked = '<p%s>asked %s</p>' % (r("asked"), count(times, " times" if times != 1 else " time")) if times else ""
    return """
<div%s><p class="eyebrow">Your most asked question</p></div>
<div class="grow center">
 <blockquote%s>“%s”</blockquote>
 %s
</div>""" % (r(), r("quote " + size_for(text, [(30, "xl"), (60, "l"), (110, "m")], "s")), esc(text), asked)


def s_insights(ctx):
    items = [i for i in (ctx.data["insights"].get("insights") or []) if i][:3]
    nxt = ctx.year + 1
    return _list_slide(ctx, "For next year", lambda n: ("thing" if n == 1 else "things") + " to try in %d" % nxt,
                       items)


def s_goals(ctx):
    goals = [g for g in (ctx.data["insights"].get("goals") or []) if isinstance(g, dict) and g.get("goal")][:3]
    if not goals:
        return None
    r = Reveal()
    rows = []
    for g in goals:
        frm = max(0, min(100, num(g.get("from"))))
        step = ctx.scrub(g.get("next_step") or "")
        meta = "%d%% there" % frm
        if g.get("last"):
            meta += " · last talked about %s" % short_date(g["last"])
        rows.append('<li%s><div class="pn">%s</div><div class="pbar goal"><i style="width:%d%%"></i></div>'
                    '<div class="tm">%s</div>%s</li>'
                    % (r(), esc(ctx.scrub(g["goal"])), frm, esc(meta),
                       ('<div class="next"><b>Next:</b> %s</div>' % esc(step)) if step else ""))
    return """
<div%s><p class="eyebrow">Your goals</p></div>
<h2%s>Where you are, and <span class="accent">the next step</span></h2>
<ul class="projects grow">%s</ul>""" % (r(), r("title"), "".join(rows))


def s_outro(ctx):
    r = Reveal()
    nb = ctx.data.get("numbers") or {}
    chats = ctx.data.get("chats") or {}
    lines = []
    n_chats = num(nb.get("chats")) or len(chats.get("chats") or [])
    if n_chats:
        lines.append(plural(n_chats, "chat") + ".")
    days = num(nb.get("days_active"))
    if not days and chats.get("chats"):
        seen = set()
        for c in chats["chats"]:
            for m in (c or {}).get("messages") or []:
                at = str((m or {}).get("at") or "")
                if at[:4] == str(ctx.year):
                    seen.add(at[:10])
        days = len(seen)
    if days:
        lines.append(plural(days, "day") + ".")
    pe = ctx.data.get("personality") or {}
    if pe.get("type"):
        lines.append("One %s." % str(pe["type"]).replace("The ", "", 1))
    recap = "".join('<p%s>%s</p>' % (r("recap"), esc(x)) for x in lines)
    return """
<div%s><p class="eyebrow">That's a wrap</p></div>
<div class="grow">
 <h2%s>That was your %d.</h2>
 %s
</div>
<div%s><button type="button" class="again" data-restart>Watch again</button></div>
<p%s>%s</p>""" % (r(), r("title big"), ctx.year, recap, r(), r("credit"), esc(FOOTER))


RENDER = {"intro": s_intro, "numbers": s_numbers, "topics": s_topics, "clock": s_clock, "twin": s_twin,
          "archive": s_archive, "unfinished": s_unfinished, "personality": s_personality, "habits": s_habits,
          "blind-spots": s_blind, "question": s_question, "insights": s_insights, "goals": s_goals,
          "outro": s_outro}


def plan(data):
    """[(key, label, file, skill, status)] where status is 'ready' or 'missing'."""
    out = []
    for key, label, need, skill, _theme in SLIDES:
        ok = data.get(need) is not None if need else any(data.get(n) is not None for n in FILES)
        out.append((key, label, need, skill, "ready" if ok else "missing"))
    return out


def render_slides(data, show_titles=False):
    """[(key, label, theme, inner_html)] for every slide that has data, plus [(key, reason)] skipped."""
    ctx = Ctx(data, show_titles)
    built, skipped = [], []
    for key, label, need, skill, theme in SLIDES:
        if need and data.get(need) is None:
            skipped.append((key, "no %s.json (run /%s)" % (need, skill)))
            continue
        try:
            inner = RENDER[key](ctx)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError):
            inner = None
        if inner is None:
            skipped.append((key, "%s.json has nothing for this slide" % need if need else "no data"))
            continue
        built.append((key, label, theme, inner))
    return ctx, built, skipped


# ---------------------------------------------------------------- page

CSS = r"""
:root{--clay:#D97757;--cream:#F5F0E8;--ink:#1F1E1D;
--sans:-apple-system,BlinkMacSystemFont,"SF Pro Display","Helvetica Neue","Segoe UI",Roboto,Arial,sans-serif;
--serif:ui-serif,"New York","Iowan Old Style",Charter,Georgia,"Times New Roman",serif}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%;background:#151413;overflow:hidden}
body{display:flex;align-items:center;justify-content:center;font-family:var(--sans);
-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility;-webkit-tap-highlight-color:transparent}
.stage{--u:min(1cqw,.5625cqh);position:relative;width:min(100vw,56.25vh);height:100vh;width:min(100vw,56.25dvh);height:100dvh;
overflow:hidden;container-type:size;background:var(--bg);color:var(--fg);user-select:none;-webkit-user-select:none;
touch-action:none;outline:none;transition:background-color .4s ease}
@media (min-width:600px) and (min-height:500px){
 .stage{height:calc(100vh - 48px);width:calc((100vh - 48px)*.5625);height:calc(100dvh - 48px);
 width:calc((100dvh - 48px)*.5625);border-radius:22px;box-shadow:0 30px 80px rgba(0,0,0,.45)}}
.t-clay{--bg:#D97757;--fg:#1F1E1D;--accent:#FBF4EA;--muted:rgba(31,30,29,.66);--track:rgba(31,30,29,.16)}
.t-ink{--bg:#1F1E1D;--fg:#F5F0E8;--accent:#E08A6B;--muted:rgba(245,240,232,.58);--track:rgba(245,240,232,.13)}
.t-cream{--bg:#F5F0E8;--fg:#1F1E1D;--accent:#BF5A38;--muted:rgba(31,30,29,.58);--track:rgba(31,30,29,.1)}
.t-plum{--bg:#2C1622;--fg:#F4A68C;--accent:#F4A68C;--muted:rgba(244,166,140,.66);--track:rgba(244,166,140,.17)}
.t-ochre{--bg:#E5A93F;--fg:#2A1608;--accent:#2A1608;--muted:rgba(42,22,8,.66);--track:rgba(42,22,8,.15)}
.t-rose{--bg:#F2C9B8;--fg:#6B2412;--accent:#6B2412;--muted:rgba(107,36,18,.68);--track:rgba(107,36,18,.14)}
.bars{position:absolute;z-index:5;top:calc(2.6*var(--u));left:calc(3.4*var(--u));right:calc(3.4*var(--u));display:flex;gap:calc(1*var(--u))}
.seg{flex:1;height:max(2px,calc(.7*var(--u)));border-radius:2px;background:var(--track);overflow:hidden}
.seg i{display:block;height:100%;width:0;background:var(--fg)}
.top{position:absolute;z-index:6;top:calc(4.4*var(--u));right:calc(2*var(--u));display:flex;align-items:center;
justify-content:flex-end;font-size:calc(3.3*var(--u));font-weight:650;letter-spacing:.01em;color:var(--fg)}
.top .brand{opacity:.85}
.pp{width:calc(10*var(--u));height:calc(10*var(--u));border:0;background:none;color:inherit;cursor:pointer;display:flex;
align-items:center;justify-content:center;border-radius:50%}
.pp:focus-visible,.again:focus-visible,.nav:focus-visible{outline:2px solid var(--fg);outline-offset:2px}
.pp span{display:block;width:calc(3.4*var(--u));height:calc(3.6*var(--u));border-left:calc(1.1*var(--u)) solid currentColor;border-right:calc(1.1*var(--u)) solid currentColor}
.paused .pp span{width:0;height:0;border-style:solid;border-width:calc(1.9*var(--u)) 0 calc(1.9*var(--u)) calc(3.2*var(--u));
border-color:transparent transparent transparent currentColor}
.slide{position:absolute;inset:0;display:flex;flex-direction:column;padding:calc(15*var(--u)) calc(7.5*var(--u)) calc(8*var(--u));
background:var(--bg);color:var(--fg);visibility:hidden;opacity:0;transition:opacity .35s ease,visibility 0s .35s}
.slide.on{visibility:visible;opacity:1;transition:opacity .35s ease}
.grow{flex:1 1 auto;display:flex;flex-direction:column;justify-content:center;min-height:0}
.center{align-items:flex-start}
.eyebrow{font-size:calc(3.2*var(--u));font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:var(--muted)}
.lead{font-size:calc(5.4*var(--u));font-weight:500;line-height:1.2;letter-spacing:-.01em;color:var(--fg);opacity:.9}
.kicker{font-size:calc(9*var(--u));font-weight:600;letter-spacing:-.03em;line-height:1}
.mega{font-size:calc(33*var(--u));font-weight:800;letter-spacing:-.065em;line-height:.86;margin:calc(2*var(--u)) 0 calc(3*var(--u)) calc(-1*var(--u));
font-variant-numeric:lining-nums}
.hero{font-size:calc(30*var(--u));font-weight:800;letter-spacing:-.06em;line-height:.9;margin:calc(1.5*var(--u)) 0 calc(2*var(--u)) calc(-1*var(--u));
color:var(--accent);font-variant-numeric:lining-nums}
.t-cream .hero,.t-ink .hero{color:var(--accent)}
.title{font-size:calc(8.4*var(--u));font-weight:750;letter-spacing:-.035em;line-height:1.04;margin:calc(4.5*var(--u)) 0 calc(6*var(--u))}
.title.big{font-size:calc(12*var(--u));margin:0 0 calc(6*var(--u))}
.accent{color:var(--accent)}
.t-clay .accent{color:var(--accent)}
.foot{font-size:calc(3.7*var(--u));line-height:1.45;color:var(--muted)}
.hint{font-size:calc(3.6*var(--u));font-weight:600;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:calc(5.5*var(--u)) calc(5*var(--u));margin:0 0 calc(7*var(--u));padding-top:calc(5.5*var(--u));
border-top:1px solid var(--track)}
.sv{font-size:calc(10*var(--u));font-weight:750;letter-spacing:-.045em;line-height:1}
.sl{font-size:calc(3.6*var(--u));color:var(--muted);margin-top:calc(1.2*var(--u));line-height:1.3}
.months{display:flex;align-items:flex-end;gap:calc(1.6*var(--u));height:calc(17*var(--u));margin-bottom:calc(6*var(--u))}
.mb{flex:1;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:stretch}
.mb i{display:block;background:var(--fg);opacity:.88;border-radius:1px}
.mb b{font-size:calc(2.7*var(--u));font-weight:600;text-align:center;margin-top:calc(1.4*var(--u));color:var(--muted)}
.topics{list-style:none;justify-content:center;gap:calc(5.2*var(--u))}
.topics li{display:flex;align-items:flex-start;gap:calc(4*var(--u))}
.rk{flex:0 0 calc(8*var(--u));font-size:calc(7*var(--u));font-weight:800;line-height:1;letter-spacing:-.04em;color:var(--accent);
font-variant-numeric:tabular-nums}
.tb{flex:1;min-width:0}
.tn{font-size:calc(6.4*var(--u));font-weight:700;letter-spacing:-.025em;line-height:1.08;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.topics li.first .tn{font-size:calc(8.6*var(--u));letter-spacing:-.035em}
.topics li.first .rk{font-size:calc(10*var(--u))}
.bar{height:calc(1.2*var(--u));border-radius:calc(1*var(--u));background:var(--track);margin:calc(2*var(--u)) 0 calc(1.4*var(--u));overflow:hidden}
.bar i{display:block;height:100%;background:var(--fg);border-radius:calc(1*var(--u))}
.topics li.first .bar i{background:var(--accent)}
.tm{font-size:calc(3.5*var(--u));color:var(--muted);font-variant-numeric:tabular-nums}
.tx{font-size:calc(3.3*var(--u));color:var(--muted);margin-top:calc(1*var(--u));font-style:italic;font-family:var(--serif)}
.clockbig{font-size:calc(25*var(--u));font-weight:800;letter-spacing:-.06em;line-height:.9;margin:calc(2*var(--u)) 0 calc(4*var(--u)) calc(-1*var(--u));
white-space:nowrap;font-variant-numeric:lining-nums}
.ampm{font-size:.36em;letter-spacing:-.01em;margin-left:calc(2*var(--u));font-weight:700}
.chip{align-self:flex-start;font-size:calc(3.8*var(--u));font-weight:700;letter-spacing:.08em;text-transform:uppercase;
padding:calc(1.8*var(--u)) calc(3.6*var(--u));border:1.5px solid currentColor;border-radius:99px}
.chart{display:flex;align-items:flex-end;gap:calc(.8*var(--u));height:calc(30*var(--u));margin-bottom:calc(2*var(--u))}
.chart i{flex:1;background:var(--fg);opacity:.32;border-radius:calc(.6*var(--u)) calc(.6*var(--u)) 0 0;transform-origin:bottom}
.chart i.pk{opacity:1}
.axis{display:flex;justify-content:space-between;font-size:calc(3*var(--u));color:var(--muted);margin-bottom:calc(5*var(--u));
font-variant-numeric:tabular-nums}
.name{font-weight:800;letter-spacing:-.045em;line-height:.98;margin:calc(3*var(--u)) 0 calc(4*var(--u))}
.name.xl{font-size:calc(15*var(--u))}.name.l{font-size:calc(12*var(--u))}.name.m{font-size:calc(9.5*var(--u))}
.matchbig{font-size:calc(17*var(--u));font-weight:800;letter-spacing:-.05em;line-height:1;margin-bottom:calc(4*var(--u))}
.pct{font-size:.6em;letter-spacing:0}
.unit{font-size:.3em;font-weight:650;letter-spacing:0;text-transform:uppercase;letter-spacing:.12em}
.serif{font-family:var(--serif);font-size:calc(5.6*var(--u));line-height:1.32;font-style:italic;max-width:30em}
.sub{font-size:calc(3.2*var(--u));font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);margin-bottom:calc(2.4*var(--u))}
.chips{list-style:none;display:flex;flex-wrap:wrap;gap:calc(2*var(--u));margin-bottom:calc(5*var(--u))}
.chips li{font-size:calc(3.8*var(--u));font-weight:600;padding:calc(1.8*var(--u)) calc(3.4*var(--u));border-radius:99px;background:var(--track)}
.serifbig{font-family:var(--serif);font-weight:500;letter-spacing:-.02em;line-height:1.05;margin:calc(2.5*var(--u)) 0 calc(6*var(--u))}
.serifbig.l{font-size:calc(11*var(--u))}.serifbig.m{font-size:calc(8.4*var(--u))}.serifbig.s{font-size:calc(6.6*var(--u))}
.row{display:flex;flex-wrap:wrap;gap:calc(2*var(--u));margin-bottom:calc(4*var(--u))}
.row span{font-size:calc(3.8*var(--u));font-weight:600;padding:calc(1.8*var(--u)) calc(3.4*var(--u));border-radius:99px;background:var(--track)}
.projects{list-style:none;display:flex;flex-direction:column;gap:calc(6*var(--u));margin-bottom:calc(6*var(--u))}
.pn{font-size:calc(6.6*var(--u));font-weight:750;letter-spacing:-.035em;line-height:1.05}
.pbar{position:relative;height:calc(3*var(--u));border-radius:calc(3*var(--u));background:var(--track);margin:calc(3*var(--u)) 0 calc(2*var(--u));overflow:hidden}
.pbar i{display:block;height:100%;border-radius:calc(3*var(--u));background:var(--fg)}
.pbar.goal{background:transparent;border:1.5px dashed var(--muted)}
.next{font-size:calc(4.2*var(--u));line-height:1.35;margin-top:calc(2.6*var(--u))}
.next b{font-weight:700}
.type{font-weight:800;letter-spacing:-.05em;line-height:.95;margin:calc(3*var(--u)) 0 calc(6*var(--u))}
.type.xl{font-size:calc(18*var(--u))}.type.l{font-size:calc(13.5*var(--u))}.type.m{font-size:calc(10.5*var(--u))}
.type+.serif{font-size:calc(6.6*var(--u))}
.headline{font-size:calc(7.6*var(--u));font-weight:700;letter-spacing:-.03em;line-height:1.08;max-width:16em}
.items{list-style:none;display:flex;flex-direction:column;gap:calc(5*var(--u));margin-bottom:calc(1*var(--u))}
.items li{display:flex;gap:calc(4*var(--u));align-items:flex-start}
.items .rk{flex-basis:calc(7*var(--u));font-size:calc(6.4*var(--u));padding-top:calc(.3*var(--u))}
.it{font-size:calc(5.2*var(--u));font-weight:650;letter-spacing:-.015em;line-height:1.22}
.ev{font-size:calc(3.5*var(--u));color:var(--muted);line-height:1.4;margin-top:calc(1.8*var(--u))}
.quote{font-family:var(--serif);font-weight:500;letter-spacing:-.03em;line-height:1.02;margin:0 0 calc(7*var(--u)) calc(-1.4*var(--u))}
.quote.xl{font-size:calc(15*var(--u))}.quote.l{font-size:calc(11*var(--u))}.quote.m{font-size:calc(8*var(--u))}.quote.s{font-size:calc(6.2*var(--u))}
.asked{font-size:calc(5.4*var(--u));font-weight:600}
.asked .count{font-size:1em;color:var(--accent);font-weight:800}
.recap{font-size:calc(9*var(--u));font-weight:750;letter-spacing:-.035em;line-height:1.12}
.recap:nth-of-type(2){color:var(--accent)}
.again{font:inherit;font-size:calc(4.2*var(--u));font-weight:700;color:var(--bg);background:var(--fg);border:0;border-radius:99px;
padding:calc(3.4*var(--u)) calc(7*var(--u));margin:0 0 calc(6*var(--u));cursor:pointer}
.credit{font-size:calc(3.1*var(--u));line-height:1.45;color:var(--muted)}
.paused-tag{position:absolute;z-index:6;left:50%;bottom:calc(5*var(--u));transform:translateX(-50%);font-size:calc(3*var(--u));font-weight:700;
letter-spacing:.14em;text-transform:uppercase;padding:calc(1.6*var(--u)) calc(3*var(--u));border-radius:99px;background:var(--fg);color:var(--bg);
opacity:0;transition:opacity .2s}
.paused .paused-tag{opacity:.9}.paused.held .paused-tag,.still .paused-tag{opacity:0}
.nav{display:none}
@media (min-width:760px) and (min-height:500px){
 .nav{display:flex;position:fixed;top:50%;width:48px;height:48px;margin-top:-24px;border-radius:50%;border:0;
 background:rgba(245,240,232,.1);color:#F5F0E8;cursor:pointer;align-items:center;justify-content:center;font-size:22px;
 font-family:var(--sans)}
 .nav:hover{background:rgba(245,240,232,.2)}
 .nav.prev{left:calc(50% - (100dvh - 48px)*.28125 - 72px)}.nav.next{right:calc(50% - (100dvh - 48px)*.28125 - 72px)}}
.r{opacity:0;transform:translateY(calc(3*var(--u)));transition:opacity .6s ease,transform .7s cubic-bezier(.2,.75,.2,1);
transition-delay:calc(var(--i,0)*70ms)}
.slide.on .r{opacity:1;transform:none}
.still .r,.still .slide{transition:none!important}
@media (prefers-reduced-motion:reduce){
 .r{opacity:1;transform:none;transition:none}.slide,.stage{transition:none}}
"""

JS = r"""
(function(){
var CFG=JSON.parse(document.getElementById('wrapped-data').textContent);
var stage=document.getElementById('stage');
var slides=[].slice.call(stage.querySelectorAll('.slide'));
var fills=[].slice.call(stage.querySelectorAll('.seg i'));
var ppBtn=stage.querySelector('.pp');
var n=slides.length,idx=0,elapsed=0,last=0,paused=false,held=false,DUR=Math.max(1,CFG.seconds)*1000;
var reduce=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
var q=(location.hash.slice(1)+'&'+location.search.slice(1)).split('&'),start=0,still=false;
q.forEach(function(p){var kv=p.split('=');if(kv[0]==='slide'){start=(parseInt(kv[1],10)||1)-1;}
 if(kv[0]==='still'){still=kv[1]!=='0';}});
if(still){document.documentElement.className+=' still';}
function fmt(v){return Math.round(v).toLocaleString('en-US');}
function countUp(s){
 [].slice.call(s.querySelectorAll('.count')).forEach(function(el){
  var to=parseFloat(el.getAttribute('data-to'))||0;
  if(reduce||still||to<10){el.textContent=fmt(to);return;}
  var t0=null;el.textContent='0';
  function step(t){if(t0===null)t0=t;var k=Math.min(1,(t-t0)/900);var e=1-Math.pow(1-k,3);
   el.textContent=fmt(to*e);if(k<1&&slides[idx]===s)requestAnimationFrame(step);else el.textContent=fmt(to);}
  requestAnimationFrame(step);});}
function setPaused(p){paused=p;stage.classList.toggle('paused',p);
 ppBtn.setAttribute('aria-label',p?'Play':'Pause');}
function show(i){
 i=Math.max(0,Math.min(n-1,i));idx=i;elapsed=0;
 slides.forEach(function(s,k){var on=k===i;s.classList.toggle('on',on);s.setAttribute('aria-hidden',on?'false':'true');
  if(on){s.removeAttribute('inert');}else{s.setAttribute('inert','');}});
 fills.forEach(function(f,k){f.style.width=k<i?'100%':'0%';});
 stage.className=stage.className.replace(/\bt-[a-z]+\b/,slides[i].getAttribute('data-theme'));
 document.title=CFG.title+' ('+(i+1)+'/'+n+')';
 countUp(slides[i]);
 if(still){fills[i].style.width='100%';}}
function next(){if(idx<n-1){show(idx+1);}}
function prev(){if(elapsed>DUR*0.25&&idx===n-1){show(idx);return;}show(idx-1);}
function tick(t){
 if(!last)last=t;var dt=t-last;last=t;
 if(!paused&&!held&&!still&&!document.hidden){elapsed+=dt;}
 var k=Math.min(1,elapsed/DUR);
 if(!still)fills[idx].style.width=(k*100)+'%';
 if(k>=1&&idx<n-1){show(idx+1);}
 requestAnimationFrame(tick);}
var x0=0,y0=0,tDown=0,holdT=null,down=false;
stage.addEventListener('pointerdown',function(e){
 if(e.target.closest('button,a'))return;down=true;x0=e.clientX;y0=e.clientY;tDown=Date.now();
 holdT=setTimeout(function(){held=true;stage.classList.add('paused','held');},260);});
stage.addEventListener('pointerup',function(e){
 if(!down)return;down=false;clearTimeout(holdT);
 var dx=e.clientX-x0,dy=e.clientY-y0,wasHeld=held;
 if(held){held=false;stage.classList.remove('held');if(!paused)stage.classList.remove('paused');}
 if(Math.abs(dx)>40&&Math.abs(dx)>Math.abs(dy)){if(dx<0)next();else prev();return;}
 if(wasHeld)return;
 var r=stage.getBoundingClientRect();if(e.clientX-r.left<r.width/2)prev();else next();});
stage.addEventListener('pointercancel',function(){down=false;clearTimeout(holdT);held=false;
 stage.classList.remove('held');if(!paused)stage.classList.remove('paused');});
document.addEventListener('keydown',function(e){
 var k=e.key;
 if(k==='ArrowRight'||k==='PageDown'){e.preventDefault();next();}
 else if(k==='ArrowLeft'||k==='PageUp'){e.preventDefault();prev();}
 else if(k===' '||k==='Spacebar'||k==='k'){e.preventDefault();setPaused(!paused);}
 else if(k==='Home'){show(0);}else if(k==='End'){show(n-1);}});
ppBtn.addEventListener('click',function(){setPaused(!paused);});
[].slice.call(document.querySelectorAll('[data-restart]')).forEach(function(b){
 b.addEventListener('click',function(){setPaused(false);show(0);});});
[].slice.call(document.querySelectorAll('.nav')).forEach(function(b){
 b.addEventListener('click',function(){if(b.classList.contains('next'))next();else prev();});});
show(start);if(still){setPaused(true);}
requestAnimationFrame(tick);
})();
"""


def page(ctx, built, seconds):
    title = "Your %d with Claude" % ctx.year
    first_theme = built[0][2] if built else "clay"
    segs = "".join('<div class="seg"><i></i></div>' for _ in built)
    sections = []
    for k, (key, label, theme, inner) in enumerate(built):
        sections.append('<section class="slide t-%s" data-slide="%s" data-theme="t-%s" role="group" '
                        'aria-roledescription="slide" aria-label="%d of %d: %s">%s\n</section>'
                        % (theme, key, theme, k + 1, len(built), esc(label), inner))
    cfg = {"year": ctx.year, "seconds": seconds, "title": title,
           "slides": [{"key": b[0], "label": b[1]} for b in built]}
    pe = ctx.data.get("personality") or {}
    if pe.get("type"):
        cfg["type"] = str(pe["type"])
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:">
<title>%s</title>
<style>%s</style>
</head>
<body>
<button type="button" class="nav prev" aria-label="Previous slide">&#8249;</button>
<main id="stage" class="stage t-%s" tabindex="0" aria-roledescription="story" aria-label="%s">
<div class="bars" aria-hidden="true">%s</div>
<div class="top"><button type="button" class="pp" aria-label="Pause"><span></span></button></div>
%s
<div class="paused-tag" aria-hidden="true">Paused</div>
</main>
<button type="button" class="nav next" aria-label="Next slide">&#8250;</button>
<script type="application/json" id="wrapped-data">%s</script>
<script>%s</script>
</body>
</html>
""" % (esc(title), CSS, first_theme, esc(title), segs, "\n".join(sections), script_json(cfg), JS)


def build(data_dir, out=None, show_titles=False, seconds=5.0):
    data = load_data(data_dir)
    if not any(data.get(n) is not None for n in FILES):
        return None
    ctx, built, skipped = render_slides(data, show_titles)
    out = out or os.path.join(data_dir, "wrapped-%d.html" % ctx.year)
    parent = os.path.dirname(os.path.abspath(out))
    if not os.path.isdir(parent):
        os.makedirs(parent)
    with io.open(out, "w", encoding="utf-8") as fh:
        fh.write(page(ctx, built, seconds))
    return {"out": out, "year": ctx.year, "show_titles": bool(show_titles),
            "slides": [b[0] for b in built], "skipped": [{"slide": k, "why": w} for k, w in skipped]}


# ---------------------------------------------------------------- CLI

NO_DATA = "Run /wrapped-import first (no %s/chats.json and no stat files)."


def cmd_build(args):
    if args.seconds <= 0:
        print("--seconds must be more than 0", file=sys.stderr)
        return 2
    res = build(args.dir, args.out, args.show_titles, args.seconds)
    if res is None:
        print(NO_DATA % args.dir, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, indent=1))
        return 0
    print("Built %d slides: %s" % (len(res["slides"]), ", ".join(res["slides"])))
    for s in res["skipped"]:
        print("  skipped %-12s %s" % (s["slide"], s["why"]))
    print("Chat titles: %s" % ("shown (--show-titles)" if res["show_titles"] else "hidden (pass --show-titles to show)"))
    print("Wrote %s" % res["out"])
    print("Open it in a browser. Tap or use the arrow keys; space pauses.")
    return 0


def cmd_slides(args):
    data = load_data(args.dir)
    if not any(data.get(n) is not None for n in FILES):
        print(NO_DATA % args.dir, file=sys.stderr)
        return 2
    rows = plan(data)
    if args.json:
        print(json.dumps([{"slide": k, "label": l, "file": (f + ".json") if f else None, "skill": "/" + s,
                           "status": st} for k, l, f, s, st in rows], indent=1))
        return 0
    ready = sum(1 for r in rows if r[4] == "ready")
    print("%d of %d slides ready" % (ready, len(rows)))
    for i, (k, l, f, s, st) in enumerate(rows):
        src = (f + ".json") if f else "any file"
        tail = "" if st == "ready" else "  run /%s" % s
        print("%2d %-12s %-8s %-17s%s" % (i + 1, k, st, src, tail))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="story.py", description="Build your Claude Wrapped story (one HTML file).")
    sub = p.add_subparsers(dest="cmd")

    def common(sp):
        sp.add_argument("--dir", default="wrapped", help="data folder (default: wrapped)")
        sp.add_argument("--json", action="store_true", help="print JSON")

    b = sub.add_parser("build", help="write wrapped/wrapped-<year>.html")
    common(b)
    b.add_argument("--out", help="output path (default: <dir>/wrapped-<year>.html)")
    b.add_argument("--show-titles", action="store_true", help="show your chat titles (hidden by default)")
    b.add_argument("--seconds", type=float, default=5.0, help="seconds per slide before auto-advance (default 5)")
    s = sub.add_parser("slides", help="which slides will be built and which are missing")
    common(s)

    args = p.parse_args(argv)
    if args.cmd == "build":
        return cmd_build(args)
    if args.cmd == "slides":
        return cmd_slides(args)
    p.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
