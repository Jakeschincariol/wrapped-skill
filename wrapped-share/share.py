#!/usr/bin/env python3
"""Share Cards for wrapped-share. Standard library only, no network.

Turns your Wrapped into 1080x1920 story cards (SVG, one per slide that has
data) you can post, and checks anything before you post it.

    python3 share.py cards [--show-titles] [--force]   # -> wrapped/cards/NN-<slide>.svg
    python3 share.py check <file or folder...>          # privacy scan, exit 1 on a hit
    add --dir DIR (data folder, default wrapped) and --json

check looks for things you should not post: email addresses, phone numbers,
API keys (sk-, sk-ant-, ghp_, AKIA, xox), card-like 13-19 digit runs that
pass the Luhn check, and street addresses ("123 Main St"). For .svg and .html
files it reads the visible text, not the markup. Each hit is listed with the
file, the line, the kind and a masked snippet; the exit code is 1.

cards runs the same check on every card it writes and deletes a card that
fails, unless you pass --force. Chat titles stay off the cards unless you pass
--show-titles (the longest chat becomes "a chat in March").
"""

import argparse
import glob
import html
import io
import json
import os
import re
import sys
from datetime import date, datetime

W, H = 1080, 1920
U = W / 100.0
X0 = 81                     # left margin, 7.5 units
XW = W - 2 * X0             # text width
TOP, BOTTOM = 270, 1730     # content area (eyebrow above, footer below)

FILES = ("chats", "numbers", "topics", "clock", "twin", "archive", "unfinished", "personality", "insights")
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
THEMES = {
    "clay": ("#D97757", "#1F1E1D", "#FBF4EA"),
    "ink": ("#1F1E1D", "#F5F0E8", "#E08A6B"),
    "cream": ("#F5F0E8", "#1F1E1D", "#BF5A38"),
    "plum": ("#2C1622", "#F4A68C", "#F4A68C"),
    "ochre": ("#E5A93F", "#2A1608", "#2A1608"),
    "rose": ("#F2C9B8", "#6B2412", "#6B2412"),
}
SANS = "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Helvetica Neue', 'Segoe UI', Roboto, Arial, sans-serif"
SERIF = "ui-serif, 'New York', 'Iowan Old Style', Charter, Georgia, 'Times New Roman', serif"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]
CREDIT = "Made with the Wrapped skill · github.com/Jakeschincariol/wrapped-skill"


# ---------------------------------------------------------------- privacy check

def luhn_ok(digits):
    digits = re.sub(r"\D", "", digits or "")
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


STREET = (r"St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Dr|Drive|Ln|Lane|Way|Ct|Court|Pl|Place|Ter|Terrace|"
          r"Hwy|Highway|Pkwy|Parkway|Cir|Circle|Sq|Square")
SECRET_WORDS = r"api[ _\-]?key|access[ _\-]?key|private[ _\-]?key|key|secret|token|password|passwd|pwd|passcode"
PASSWORDS = ("password", "passwd", "pwd", "passcode")
PATTERNS = [
    ("api key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{8,}")),
    ("api key", re.compile(r"\bsk-proj-[A-Za-z0-9_\-]{8,}")),
    ("api key", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}")),
    ("api key", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}")),
    ("api key", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("api key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("api key", re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{10,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}(?:\.[A-Za-z0-9_\-]{4,}){0,2}")),
    ("bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/\-]{16,}=*")),
    ("secret value", re.compile(r"(?i)\b(?:" + SECRET_WORDS + r")\b(\s*[:=]\s*|\s+is\s+)['\"]?([^\s'\",;<>]{4,})")),
    ("uuid", re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}"
                        r"(?![0-9A-Fa-f])")),
    ("hex token", re.compile(r"(?<![0-9A-Za-z#])[0-9A-Fa-f]{20,}(?![0-9A-Za-z])")),
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")),
    ("card number", re.compile(r"(?<![\d\-])(?:\d[ \-]?){12,18}\d(?!\d)")),
    ("phone", re.compile(r"(?<![\w.+])(?:\+?1[\s.\-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.\-])\d{3}[\s.\-]\d{4}(?![\w])")),
    ("phone", re.compile(r"(?<![\w+])\+\d{1,3}(?:[\s.\-]?\d{2,5}){2,5}(?!\d)")),
    ("street address", re.compile(r"\b\d{1,6}\s+(?:[A-Z][A-Za-z]+\.?\s+){1,3}(?i:" + STREET + r")\b\.?")),
]


def looks_secret(word, sep, value):
    """A value after key/secret/token/password. "KEY=value" and passwords always count; after ": " or " is "
    other words need a token-like value (a digit, a symbol, or 20+ characters), so "the secret is
    consistency" and "the key: ship faster" are not hits."""
    if "=" in sep or word.lower().replace(" ", "") in PASSWORDS:
        return True
    return bool(re.search(r"[0-9_\-./+=$!@#%^&*]", value)) or len(value) >= 20


def mask(s):
    s = " ".join(str(s).split())
    if len(s) <= 4:
        return "*" * len(s)
    keep = 2 if len(s) < 12 else 3
    return s[:keep] + "*" * min(10, len(s) - 2 * keep) + s[-keep:]


def scan_text(text):
    """[(kind, match)] for everything in text that should not be posted."""
    hits, spans = [], []
    for kind, rx in PATTERNS:
        for m in rx.finditer(text or ""):
            a, b = m.span()
            if any(a < y and b > x for x, y in spans):
                continue
            s = m.group(0).strip()
            if kind == "card number" and not luhn_ok(s):
                continue
            if kind == "phone" and len(re.sub(r"\D", "", s)) < 10:
                continue
            if kind == "hex token" and not (re.search(r"[A-Fa-f]", s) and re.search(r"\d", s)):
                continue        # a long run of digits only, or a word, is not a hex key
            if kind == "secret value":
                word = re.match(r"(?i)(" + SECRET_WORDS + r")", s).group(1)
                if not looks_secret(word, m.group(1), m.group(2)):
                    continue
            spans.append((a, b))
            hits.append((kind, s))
    return hits


def visible_text(raw, ext):
    """The text a viewer sees in an .svg or .html file (two joins, so a wrapped line still scans)."""
    if ext not in (".svg", ".html", ".htm", ".xml"):
        return [raw]
    body = re.sub(r"(?is)<style\b.*?</style>", " ", raw)
    body = re.sub(r"(?is)<script(?![^>]*application/json)[^>]*>.*?</script>", " ", body)
    attrs = " ".join(m.group(2) for m in re.finditer(r'(?i)\b(aria-label|alt|title)="([^"]*)"', body))
    out = []
    for joiner in ("\n", ""):
        t = re.sub(r"<[^>]+>", joiner, body)
        out.append(html.unescape(t + "\n" + attrs))
    return out


def check_file(path):
    with io.open(path, encoding="utf-8", errors="replace") as fh:
        raw = fh.read()
    ext = os.path.splitext(path)[1].lower()
    seen, out = set(), []
    for text in visible_text(raw, ext):
        for kind, s in scan_text(text):
            key = (kind, re.sub(r"\s", "", s))
            if key in seen:
                continue
            seen.add(key)
            pos = raw.find(s)
            if pos < 0:
                pos = raw.find(html.escape(s, quote=False))
            line = raw.count("\n", 0, pos) + 1 if pos >= 0 else 0
            out.append({"file": path, "line": line, "kind": kind, "snippet": mask(s)})
    return out


def expand(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for ext in ("svg", "html", "htm", "txt", "md", "json"):
                files.extend(sorted(glob.glob(os.path.join(p, "*." + ext))))
        else:
            files.append(p)
    return files


# ---------------------------------------------------------------- data (same rules as wrapped-story)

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


def plural(n, word):
    return "%s %s" % (commas(n), word if num(n) == 1 else word + "s")


def parse_day(s):
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def short_date(s):
    d = parse_day(s)
    return "%s %d" % (MONTHS[d.month - 1][:3], d.day) if d else ""


def a_chat_in(when):
    d = parse_day(when)
    return "a chat in %s" % MONTHS[d.month - 1] if d else "one of your chats"


def duration(minutes):
    m = num(minutes)
    if m < 60:
        return "%d min" % m
    h, r = divmod(m, 60)
    return "%d h %d min" % (h, r) if r else "%d h" % h


def year_of(data):
    for name in ("numbers", "chats", "topics", "clock", "unfinished"):
        doc = data.get(name)
        if doc and num(doc.get("year")):
            return num(doc.get("year"))
    return date.today().year


def known_titles(data):
    out = []
    for c in (data.get("chats") or {}).get("chats") or []:
        if isinstance(c, dict) and c.get("title"):
            out.append((c["title"], c.get("created")))
    arc = data.get("archive") or {}
    lg = arc.get("longest") or {}
    if lg.get("title"):
        out.append((lg["title"], lg.get("started")))
    for t in arc.get("top5") or []:
        if isinstance(t, dict) and t.get("title"):
            out.append((t["title"], None))
    fc = (data.get("numbers") or {}).get("first_chat") or {}
    if fc.get("title"):
        out.append((fc["title"], fc.get("date")))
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
        return title if (self.show_titles and title) else a_chat_in(when)

    def scrub(self, text):
        text = "" if text is None else str(text)
        if self.show_titles:
            return text
        for t, when in self.titles:
            if t.lower() in text.lower():
                text = re.sub(re.escape(t), a_chat_in(when), text, flags=re.I)
        return text


# ---------------------------------------------------------------- SVG drawing

NARROW = set("iljtfrI.,:;'|!()[] ")
WIDE = set("mwMW@%")


def text_width(s, size, weight=400, serif=False, tracking=0.0):
    w = 0.0
    for ch in s:
        if ch in NARROW:
            w += 0.30
        elif ch in WIDE:
            w += 0.86
        elif ch.isdigit():
            w += 0.60
        elif ch.isupper():
            w += 0.68
        else:
            w += 0.54
    w *= size
    if weight >= 650:
        w *= 1.07
    if serif:
        w *= 0.97
    return w + tracking * size * len(s)


def wrap(s, size, max_w, weight=400, serif=False, tracking=0.0):
    words = [w for w in re.split(r"[ \t\r\n]+", str(s).strip()) if w] or [""]   # keeps no-break spaces
    lines, cur = [], ""
    for word in words:
        while text_width(word, size, weight, serif, tracking) > max_w and len(word) > 1:
            # a single word wider than the line: break it
            cut = len(word)
            while cut > 1 and text_width(word[:cut], size, weight, serif, tracking) > max_w:
                cut -= 1
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(word[:cut])
            word = word[cut:]
        trial = (cur + " " + word).strip()
        if text_width(trial, size, weight, serif, tracking) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [""]


def fit(s, sizes, max_w, max_lines, weight=400, serif=False, tracking=0.0):
    """(size, lines): the biggest size that fits in max_lines; the last size is cut with an ellipsis."""
    for size in sizes:
        lines = wrap(s, size, max_w, weight, serif, tracking)
        if len(lines) <= max_lines:
            return size, lines
    size = sizes[-1]
    lines = wrap(s, size, max_w, weight, serif, tracking)[:max_lines]
    lines[-1] = lines[-1].rstrip(" .,") + "…"
    return size, lines


def xesc(s):
    return html.escape("" if s is None else str(s), quote=True)


class Card(object):
    """A 1080x1920 card: elements are stacked into a top, a middle (centred) and a bottom group."""

    def __init__(self, theme, year):
        self.bg, self.fg, self.accent = THEMES[theme]
        self.year = year
        self.groups = {"top": [], "mid": [], "bot": []}
        self.strings = []

    # an element is (height, draw(y) -> svg)
    def add(self, group, height, draw):
        self.groups[group].append((height, draw))

    def gap(self, group, h):
        self.add(group, h, lambda y: "")

    def text(self, group, lines, size, weight=400, fill=None, opacity=1.0, serif=False, italic=False,
             tracking=0.0, lh=1.15, x=X0, upper=False, after=0):
        lines = [l.upper() if upper else l for l in lines]
        self.strings.extend(lines)
        fill = fill or self.fg
        step = size * lh

        def draw(y):
            out = []
            for i, line in enumerate(lines):
                base = y + size * 0.88 + i * step
                out.append('<text x="%d" y="%.1f" font-family="%s" font-size="%.1f" font-weight="%d"%s%s%s fill="%s"%s>%s</text>'
                           % (x, base, SERIF if serif else SANS, size, weight,
                              ' font-style="italic"' if italic else "",
                              (' letter-spacing="%.2f"' % (tracking * size)) if tracking else "",
                              (' opacity="%.2f"' % opacity) if opacity < 1 else "",
                              fill, "", xesc(line)))
            return "\n".join(out)
        self.add(group, size * 0.88 + (len(lines) - 1) * step + size * 0.28 + after, draw)

    def para(self, group, s, size, weight=400, max_lines=6, sizes=None, **kw):
        serif = kw.get("serif", False)
        tracking = kw.get("tracking", 0.0)
        if sizes:
            size, lines = fit(s, sizes, kw.pop("width", XW), max_lines, weight, serif, tracking)
        else:
            lines = wrap(s, size, kw.pop("width", XW), weight, serif, tracking)[:max_lines]
        self.text(group, lines, size, weight, **kw)

    def render(self, eyebrow, label):
        parts = ['<rect width="%d" height="%d" fill="%s"/>' % (W, H, self.bg)]
        self.strings.append(eyebrow.upper())
        parts.append('<text x="%d" y="190" font-family="%s" font-size="35" font-weight="700" letter-spacing="5.6" '
                     'fill="%s" opacity="0.66">%s</text>' % (X0, SANS, self.fg, xesc(eyebrow.upper())))
        y = TOP
        for h, draw in self.groups["top"]:
            parts.append(draw(y))
            y += h
        top_end = y
        bot_h = sum(h for h, _ in self.groups["bot"])
        y = BOTTOM - bot_h
        bot_start = y
        for h, draw in self.groups["bot"]:
            parts.append(draw(y))
            y += h
        mid_h = sum(h for h, _ in self.groups["mid"])
        y = max(top_end, top_end + (bot_start - top_end - mid_h) / 2.0)
        for h, draw in self.groups["mid"]:
            parts.append(draw(y))
            y += h
        foot_l = "Claude Wrapped %d" % self.year
        foot_r = "Made with the Wrapped skill"
        self.strings.extend([foot_l, foot_r])
        parts.append('<text x="%d" y="1838" font-family="%s" font-size="32" font-weight="700" fill="%s" opacity="0.66">%s</text>'
                     % (X0, SANS, self.fg, xesc(foot_l)))
        parts.append('<text x="%d" y="1838" text-anchor="end" font-family="%s" font-size="30" fill="%s" opacity="0.66">%s</text>'
                     % (W - X0, SANS, self.fg, xesc(foot_r)))
        return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" role="img" '
                'aria-label="%s">\n<title>%s</title>\n%s\n</svg>\n'
                % (W, H, W, H, xesc(label), xesc(label), "\n".join(p for p in parts if p)))


def hero(card, group, value, size=324, fill=None, suffix=""):
    s = commas(value) + suffix
    card.text(group, [s], size, 800, fill=fill or card.accent, tracking=-0.06, lh=1.0, x=X0 - 8)


def bar(card, group, frac, height=13, fill=None, track_op=0.16, after=0, dashed=False):
    frac = max(0.0, min(1.0, frac))

    def draw(y):
        r = height / 2.0
        track = ('<rect x="%d" y="%.1f" width="%d" height="%d" rx="%.1f" fill="none" stroke="%s" stroke-width="3" '
                 'stroke-dasharray="10 8" opacity="0.6"/>' % (X0, y, XW, height, r, card.fg)) if dashed else \
            ('<rect x="%d" y="%.1f" width="%d" height="%d" rx="%.1f" fill="%s" opacity="%.2f"/>'
             % (X0, y, XW, height, r, card.fg, track_op))
        fillr = ('<rect x="%d" y="%.1f" width="%.1f" height="%d" rx="%.1f" fill="%s"/>'
                 % (X0, y, max(height, XW * frac), height, r, fill or card.fg)) if frac > 0 else ""
        return track + fillr
    card.add(group, height + after, draw)


def chips(card, group, items, size=40, after=0):
    pad_x, pad_y, gap = 36, 20, 20
    rows, cur, cur_w = [], [], 0
    for it in items:
        w = text_width(it, size, 600) + 2 * pad_x
        if cur and cur_w + gap + w > XW:
            rows.append(cur)
            cur, cur_w = [], 0
        cur.append((it, w))
        cur_w += (gap if cur_w else 0) + w
    if cur:
        rows.append(cur)
    card.strings.extend(items)
    hrow = size + 2 * pad_y

    def draw(y):
        out = []
        for i, row in enumerate(rows):
            x = X0
            yy = y + i * (hrow + gap)
            for it, w in row:
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%d" rx="%.1f" fill="%s" opacity="0.14"/>'
                           % (x, yy, w, hrow, hrow / 2.0, card.fg))
                out.append('<text x="%.1f" y="%.1f" font-family="%s" font-size="%d" font-weight="600" fill="%s">%s</text>'
                           % (x + pad_x, yy + pad_y + size * 0.82, SANS, size, card.fg, xesc(it)))
                x += w + gap
        return "\n".join(out)
    card.add(group, len(rows) * hrow + (len(rows) - 1) * gap + after, draw)


def numbered(card, group, items, ctx, size=56, ev_size=38, gap=54):
    """1/2/3 rows: rank, text, muted evidence."""
    col = 76
    for k, it in enumerate(items):
        text, ev = (it.get("text"), it.get("evidence")) if isinstance(it, dict) else (it, None)
        if not text:
            continue
        lines = wrap(ctx.scrub(text), size, XW - col, 650)[:4]
        evl = wrap(ctx.scrub(ev), ev_size, XW - col)[:3] if ev else []
        card.strings.extend(lines + evl + [str(k + 1)])
        h = size * 1.22 * len(lines) + (ev_size * 1.4 * len(evl) + 18 if evl else 0)

        def draw(y, k=k, lines=lines, evl=evl):
            out = ['<text x="%d" y="%.1f" font-family="%s" font-size="%d" font-weight="800" fill="%s">%d</text>'
                   % (X0, y + size * 0.9, SANS, size + 10, card.accent, k + 1)]
            for i, l in enumerate(lines):
                out.append('<text x="%d" y="%.1f" font-family="%s" font-size="%d" font-weight="650" fill="%s">%s</text>'
                           % (X0 + col, y + size * 0.9 + i * size * 1.22, SANS, size, card.fg, xesc(l)))
            y2 = y + size * 1.22 * len(lines) + 18
            for i, l in enumerate(evl):
                out.append('<text x="%d" y="%.1f" font-family="%s" font-size="%d" fill="%s" opacity="0.66">%s</text>'
                           % (X0 + col, y2 + ev_size * 0.9 + i * ev_size * 1.4, SANS, ev_size, card.fg, xesc(l)))
            return "\n".join(out)
        card.add(group, h + gap, draw)


# ---------------------------------------------------------------- cards

def c_intro(ctx, card):
    card.text("mid", ["Your"], 97, 600, tracking=-0.03)
    card.text("mid", [str(ctx.year)], 356, 800, tracking=-0.065, lh=1.0, x=X0 - 10, after=10)
    card.text("mid", ["with Claude"], 97, 600, tracking=-0.03)
    months = (ctx.data.get("numbers") or {}).get("by_month")
    if isinstance(months, list) and len(months) == 12:
        top = max([num(v) for v in months] + [1])

        def draw(y):
            out, gap = [], 17
            bw = (XW - 11 * gap) / 12.0
            for k, v in enumerate(months):
                h = max(8, 170.0 * num(v) / top)
                x = X0 + k * (bw + gap)
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" opacity="0.88"/>'
                           % (x, y + 170 - h, bw, h, card.fg))
                out.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-family="%s" font-size="29" font-weight="600" '
                           'fill="%s" opacity="0.66">%s</text>' % (x + bw / 2, y + 220, SANS, card.fg, MONTHS[k][0]))
            return "\n".join(out)
        card.add("bot", 250, draw)
    return "Claude Wrapped"


def c_numbers(ctx, card):
    nb = ctx.data["numbers"]
    if not num(nb.get("chats")):
        return None
    card.text("mid", ["This year you started"], 58, 500, after=14)
    hero(card, "mid", nb["chats"])
    card.text("mid", ["chats with Claude."], 58, 500)
    streak = nb.get("longest_streak") or {}
    stats = [(v, l) for v, l in [(nb.get("messages"), "messages"), (nb.get("words_typed"), "words you typed"),
                                 (nb.get("days_active"), "days you showed up"),
                                 (streak.get("days"), "day longest streak")] if v is not None]
    card.strings.extend([commas(v) for v, _ in stats] + [l for _, l in stats])

    def draw(y):
        out = ['<rect x="%d" y="%.1f" width="%d" height="2" fill="%s" opacity="0.16"/>' % (X0, y, XW, card.fg)]
        for i, (v, l) in enumerate(stats):
            x = X0 + (i % 2) * (XW / 2.0 + 27)
            yy = y + 50 + (i // 2) * 205
            out.append('<text x="%.1f" y="%.1f" font-family="%s" font-size="108" font-weight="750" letter-spacing="-4.8" '
                       'fill="%s">%s</text>' % (x, yy + 95, SANS, card.fg, commas(v)))
            out.append('<text x="%.1f" y="%.1f" font-family="%s" font-size="39" fill="%s" opacity="0.6">%s</text>'
                       % (x, yy + 150, SANS, card.fg, xesc(l)))
        return "\n".join(out)
    card.add("bot", 50 + ((len(stats) + 1) // 2) * 205 + 40, draw)
    fc = nb.get("first_chat") or {}
    if fc.get("date"):
        card.para("bot", "First chat %s, %s." % (short_date(fc["date"]), ctx.title(fc.get("title"), fc["date"])),
                  40, opacity=0.62, lh=1.45, max_lines=2)
    return "Year in numbers"


def c_topics(ctx, card):
    topics = [t for t in (ctx.data["topics"].get("topics") or []) if isinstance(t, dict) and t.get("name")]
    if not topics:
        return None
    topics = sorted(topics, key=lambda t: num(t.get("rank"), 99))[:5]
    card.para("top", "What your year was about", 91, 750, tracking=-0.035, lh=1.04, max_lines=2, after=60)
    by_msgs = all(t.get("your_messages") is not None for t in topics)
    weight = (lambda t: num(t.get("your_messages"))) if by_msgs else (lambda t: num(t.get("chats")))
    top = max([weight(t) for t in topics] + [1])
    col = 96
    for k, t in enumerate(topics):
        size = 93 if k == 0 else 69
        lines = wrap(t["name"], size, XW - col, 700, tracking=-0.03)[:2]
        share = fnum(t.get("share"), -1)
        if by_msgs:
            meta = "%s · %s" % (plural(t.get("your_messages"), "message"), plural(t.get("chats"), "chat"))
        else:
            meta = plural(t.get("chats"), "chat") + (" · %g%%" % round(share, 1) if share >= 0 else "")
        card.strings.extend(lines + [meta])

        def draw(y, k=k, size=size, lines=lines, meta=meta, frac=weight(t) / float(top)):
            out = ['<text x="%d" y="%.1f" font-family="%s" font-size="%d" font-weight="800" fill="%s">%d</text>'
                   % (X0, y + size * 0.88, SANS, size + 8, card.accent, k + 1)]
            for i, l in enumerate(lines):
                out.append('<text x="%d" y="%.1f" font-family="%s" font-size="%d" font-weight="700" letter-spacing="%.1f" '
                           'fill="%s">%s</text>' % (X0 + col, y + size * 0.88 + i * size * 1.08, SANS, size,
                                                    -0.03 * size, card.fg, xesc(l)))
            yb = y + size * 1.08 * len(lines) + 12
            bw = XW - col
            out.append('<rect x="%d" y="%.1f" width="%d" height="13" rx="6.5" fill="%s" opacity="0.12"/>'
                       % (X0 + col, yb, bw, card.fg))
            out.append('<rect x="%d" y="%.1f" width="%.1f" height="13" rx="6.5" fill="%s"/>'
                       % (X0 + col, yb, max(13, bw * frac), card.accent if k == 0 else card.fg))
            out.append('<text x="%d" y="%.1f" font-family="%s" font-size="38" fill="%s" opacity="0.6">%s</text>'
                       % (X0 + col, yb + 66, SANS, card.fg, xesc(meta)))
            return "\n".join(out)
        card.add("mid", size * 1.08 * len(lines) + 12 + 13 + 70 + 52, draw)
    return "Top topics"


def c_clock(ctx, card):
    ck = ctx.data["clock"]
    ph = ck.get("peak_hour") or {}
    clock = ck.get("clock") or ph.get("label")
    if not clock:
        return None
    card.text("mid", ["Your Claude o'clock"], 58, 500, after=10)
    m = re.match(r"^\s*(\d{1,2}(?::\d{2})?)\s*([AaPp][Mm])?\s*$", str(clock))
    digits, ampm = (m.group(1), (m.group(2) or "").upper()) if m else (str(clock), "")
    card.strings.extend([digits, ampm])

    def draw(y):
        size = 270
        tail = ('<tspan font-size="97" font-weight="700" letter-spacing="0" dx="24">%s</tspan>' % xesc(ampm)) if ampm else ""
        return ('<text x="%d" y="%.1f" font-family="%s" font-size="%d" font-weight="800" letter-spacing="%.1f" fill="%s">%s%s</text>'
                % (X0 - 8, y + size * 0.86, SANS, size, -0.06 * size, card.fg, xesc(digits), tail))
    card.add("mid", 270 * 0.95 + 30, draw)
    if ck.get("type"):
        t = str(ck["type"]).upper()
        card.strings.append(t)

        def chip(y, t=t):
            w = text_width(t, 41, 700, tracking=0.08) + 80
            return ('<rect x="%d" y="%.1f" width="%.1f" height="86" rx="43" fill="none" stroke="%s" stroke-width="3"/>'
                    '<text x="%d" y="%.1f" font-family="%s" font-size="41" font-weight="700" letter-spacing="3.3" fill="%s">%s</text>'
                    % (X0, y, w, card.fg, X0 + 40, y + 58, SANS, card.fg, xesc(t)))
        card.add("mid", 86, chip)
    hours = ck.get("by_hour") if isinstance(ck.get("by_hour"), list) else []
    if len(hours) == 24:
        peak = num(ph.get("hour"), -1)
        if peak < 0:
            peak = max(range(24), key=lambda h: num(hours[h]))
        top = max([num(x) for x in hours] + [1])

        def draw_chart(y):
            out, gap = [], 8.6
            bw = (XW - 23 * gap) / 24.0
            for h, v in enumerate(hours):
                bh = max(6, 324.0 * num(v) / top)
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="5" fill="%s" opacity="%s"/>'
                           % (X0 + h * (bw + gap), y + 324 - bh, bw, bh, card.fg, "1" if h == peak else "0.32"))
            for lab, h, anchor in (("12a", 0, "start"), ("6a", 6, "start"), ("12p", 12, "start"), ("6p", 18, "start"),
                                   ("11p", 23, "end")):
                x = X0 + h * (bw + gap) + (bw if anchor == "end" else 0)
                out.append('<text x="%.1f" y="%.1f" text-anchor="%s" font-family="%s" font-size="32" fill="%s" opacity="0.6">%s</text>'
                           % (x, y + 380, anchor, SANS, card.fg, lab))
            return "\n".join(out)
        card.add("bot", 440, draw_chart)
    cap = []
    if ph.get("share") is not None and ph.get("range"):
        cap.append("%g%% of your messages landed between %s." % (round(fnum(ph["share"]), 1),
                                                                 str(ph["range"]).replace(" - ", " and ").replace(" AM", "\u00a0AM").replace(" PM", "\u00a0PM")))
    if ck.get("night"):
        cap.append("Busiest night: %s." % ck["night"])
    if cap:
        card.para("bot", " ".join(cap), 40, opacity=0.66, lh=1.45, max_lines=3)
    return "Peak hour"


def c_twin(ctx, card):
    tw = ctx.data["twin"]
    t = tw.get("twin") or {}
    if not t.get("name"):
        return None
    card.text("mid", ["Your prompts read most like"], 58, 500, after=20)
    card.para("mid", t["name"], 0, 800, sizes=[162, 130, 103], max_lines=3, tracking=-0.045, lh=1.0, after=36)
    if t.get("match") is not None:
        s = "%d%%" % num(t["match"])
        card.strings.extend([s, "MATCH"])

        def draw(y, s=s):
            return ('<text x="%d" y="%.1f" font-family="%s" font-size="184" font-weight="800" letter-spacing="-9" fill="%s">%s'
                    '<tspan font-size="44" font-weight="700" letter-spacing="5" dx="28">MATCH</tspan></text>'
                    % (X0 - 6, y + 160, SANS, card.fg, xesc(s)))
        card.add("mid", 220, draw)
    if t.get("blurb"):
        card.para("mid", t["blurb"], 60, serif=True, italic=True, lh=1.32, max_lines=4)
    shared = [s for s in (tw.get("shared") or []) if s][:4]
    if shared:
        card.text("bot", ["You both"], 35, 700, opacity=0.66, tracking=0.14, upper=True, after=14)
        chips(card, "bot", shared, after=50)
    ru = tw.get("runner_up") or {}
    if ru.get("name"):
        card.para("bot", "Runner-up: %s, %d%%" % (ru["name"], num(ru.get("match"))), 40, opacity=0.62, max_lines=2)
    return "Prompting twin"


def c_archive(ctx, card):
    lg = ctx.data["archive"].get("longest") or {}
    if not num(lg.get("messages")):
        return None
    title = ctx.title(lg.get("title"), lg.get("started"))
    title = title[:1].upper() + title[1:]
    card.text("mid", ["Your longest chat ever was"], 58, 500, after=20)
    card.para("mid", title, 0, 500, sizes=[119, 91, 71], max_lines=3, serif=True, tracking=-0.02, lh=1.05, after=40)
    hero(card, "mid", lg["messages"])
    card.text("mid", ["messages back and forth"], 58, 500)
    bits = []
    if num(lg.get("days")):
        bits.append(plural(lg["days"], "day"))
    if num(lg.get("words")):
        bits.append(plural(lg["words"], "word"))
    if num(lg.get("active_minutes")):
        bits.append(duration(lg["active_minutes"]) + " of talking")
    if bits:
        chips(card, "bot", bits, after=40)
    if lg.get("started") and lg.get("ended") and lg["started"] != lg["ended"]:
        card.text("bot", ["%s to %s" % (short_date(lg["started"]), short_date(lg["ended"]))], 40, opacity=0.62)
    return "Longest chat"


def c_unfinished(ctx, card):
    un = ctx.data["unfinished"]
    projects = [p for p in (un.get("projects") or []) if isinstance(p, dict) and p.get("name")]
    n = len(projects)
    hero(card, "mid", n)
    if not projects:
        card.para("mid", "projects left hanging. You finished what you started.", 82, 700, tracking=-0.03, lh=1.08)
        return "Unfinished business"
    card.para("mid", "%s you started and never finished." % ("project" if n == 1 else "projects"), 82, 700,
              tracking=-0.03, lh=1.08, max_lines=3)
    for p in projects[:3]:
        done = max(0, min(95, num(p.get("done"))))
        card.para("bot", p["name"], 71, 750, tracking=-0.035, lh=1.05, max_lines=2, after=26)
        bar(card, "bot", done / 100.0, height=32, after=22)
        meta = ["%d%% there" % done]
        if num(p.get("chats")):
            meta.append(plural(p["chats"], "chat"))
        if p.get("status"):
            meta.append(str(p["status"]))
        card.para("bot", " · ".join(meta), 38, opacity=0.62, max_lines=2, after=60)
    return "Unfinished business"


def c_personality(ctx, card):
    pe = ctx.data["personality"]
    if not pe.get("type"):
        return None
    card.text("mid", ["You are"], 58, 500, after=26)
    card.para("mid", str(pe["type"]), 0, 800, sizes=[194, 146, 113], max_lines=3, tracking=-0.05, lh=0.98, after=60)
    if pe.get("line"):
        card.para("mid", ctx.scrub(pe["line"]), 71, serif=True, italic=True, lh=1.3, max_lines=4)
    return "Your Claude personality"


def _list_card(ctx, card, items, head):
    items = [i for i in items if i and (not isinstance(i, dict) or i.get("text"))][:3]
    if not items:
        return False
    hero(card, "mid", len(items))
    card.para("mid", head(len(items)), 82, 700, tracking=-0.03, lh=1.08, max_lines=2)
    numbered(card, "bot", items, ctx)
    return True


def c_habits(ctx, card):
    ok = _list_card(ctx, card, ctx.data["personality"].get("habits") or [],
                    lambda n: ("habit" if n == 1 else "habits") + " that are so you")
    return "Habits" if ok else None


def c_blind(ctx, card):
    ok = _list_card(ctx, card, ctx.data["personality"].get("blind_spots") or [],
                    lambda n: ("blind spot" if n == 1 else "blind spots") + " to watch")
    return "Blind spots" if ok else None


def c_question(ctx, card):
    q = ctx.data["personality"].get("top_question") or {}
    if not q.get("text"):
        return None
    text = "“%s”" % str(q["text"]).strip()
    card.para("mid", text, 0, 500, sizes=[162, 119, 86, 67], max_lines=6, serif=True, tracking=-0.03, lh=1.02,
              x=X0 - 14, after=70)
    if num(q.get("times")):
        t = num(q["times"])
        card.text("mid", ["asked %s %s" % (commas(t), "time" if t == 1 else "times")], 60, 600)
    return "Your most asked question"


def c_insights(ctx, card):
    nxt = ctx.year + 1
    ok = _list_card(ctx, card, ctx.data["insights"].get("insights") or [],
                    lambda n: ("thing" if n == 1 else "things") + " to try in %d" % nxt)
    return "For next year" if ok else None


def c_goals(ctx, card):
    goals = [g for g in (ctx.data["insights"].get("goals") or []) if isinstance(g, dict) and g.get("goal")][:3]
    if not goals:
        return None
    card.para("top", "Where you are, and the next step", 91, 750, tracking=-0.035, lh=1.04, max_lines=2, after=60)
    for g in goals:
        frm = max(0, min(100, num(g.get("from"))))
        card.para("mid", ctx.scrub(g["goal"]), 71, 750, tracking=-0.035, lh=1.05, max_lines=2, after=26)
        bar(card, "mid", frm / 100.0, height=32, dashed=True, after=22)
        meta = "%d%% there" % frm + (" · last talked about %s" % short_date(g["last"]) if g.get("last") else "")
        card.para("mid", meta, 38, opacity=0.62, max_lines=2, after=16)
        if g.get("next_step"):
            card.para("mid", "Next: " + ctx.scrub(g["next_step"]), 45, 500, lh=1.35, max_lines=3)
        card.gap("mid", 70)
    return "Your goals"


def c_outro(ctx, card):
    nb = ctx.data.get("numbers") or {}
    chats = ctx.data.get("chats") or {}
    card.para("mid", "That was your %d." % ctx.year, 130, 750, tracking=-0.035, lh=1.04, max_lines=2, after=60)
    n_chats = num(nb.get("chats")) or len(chats.get("chats") or [])
    lines = []
    if n_chats:
        lines.append(plural(n_chats, "chat") + ".")
    if num(nb.get("days_active")):
        lines.append(plural(nb["days_active"], "day") + ".")
    pe = ctx.data.get("personality") or {}
    if pe.get("type"):
        lines.append("One %s." % str(pe["type"]).replace("The ", "", 1))
    for i, l in enumerate(lines):
        card.para("mid", l, 97, 750, tracking=-0.035, lh=1.1, max_lines=2,
                  fill=card.accent if i == 1 else None)
    card.para("bot", CREDIT, 36, opacity=0.66, lh=1.45, max_lines=2)
    return "That's a wrap"


RENDER = {"intro": c_intro, "numbers": c_numbers, "topics": c_topics, "clock": c_clock, "twin": c_twin,
          "archive": c_archive, "unfinished": c_unfinished, "personality": c_personality, "habits": c_habits,
          "blind-spots": c_blind, "question": c_question, "insights": c_insights, "goals": c_goals,
          "outro": c_outro}


def render_cards(data, show_titles=False):
    """[(key, svg, strings)] for every slide that has data."""
    ctx = Ctx(data, show_titles)
    out = []
    for key, label, need, _skill, theme in SLIDES:
        if need and data.get(need) is None:
            continue
        card = Card(theme, ctx.year)
        try:
            eyebrow = RENDER[key](ctx, card)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError):
            eyebrow = None
        if not eyebrow:
            continue
        out.append((key, card.render(eyebrow, "%s, Claude Wrapped %d" % (label, ctx.year)), card.strings))
    return ctx, out


def make_cards(data_dir, show_titles=False, force=False):
    data = load_data(data_dir)
    if not any(data.get(n) is not None for n in FILES):
        return None
    ctx, cards = render_cards(data, show_titles)
    out_dir = os.path.join(data_dir, "cards")
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    for old in glob.glob(os.path.join(out_dir, "[0-9][0-9]-*.svg")):
        os.remove(old)      # cards from an earlier run; this run writes the full set again
    written, refused = [], []
    for i, (key, svg, strings) in enumerate(cards):
        path = os.path.join(out_dir, "%02d-%s.svg" % (i + 1, key))
        with io.open(path, "w", encoding="utf-8") as fh:
            fh.write(svg)
        hits = check_file(path)
        if hits and not force:
            os.remove(path)
            refused.append({"file": path, "slide": key, "hits": hits})
            continue
        written.append({"file": path, "slide": key, "hits": hits})
    return {"dir": out_dir, "year": ctx.year, "show_titles": bool(show_titles), "written": written,
            "refused": refused}


# ---------------------------------------------------------------- CLI

NO_DATA = "Run /wrapped-import first (no %s/chats.json and no stat files)."


def cmd_cards(args):
    res = make_cards(args.dir, args.show_titles, args.force)
    if res is None:
        print(NO_DATA % args.dir, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, indent=1))
    else:
        print("Wrote %d cards (1080x1920 SVG) to %s" % (len(res["written"]), res["dir"]))
        for w in res["written"]:
            flag = "  KEPT WITH --force: %d privacy hit(s)" % len(w["hits"]) if w["hits"] else ""
            print("  %s%s" % (os.path.basename(w["file"]), flag))
        for r in res["refused"]:
            print("REFUSED %s: it would post something private" % os.path.basename(r["file"]))
            for h in r["hits"]:
                print("    %-14s %s" % (h["kind"], h["snippet"]))
        print("Chat titles: %s" % ("shown" if res["show_titles"] else "hidden (pass --show-titles to show)"))
        if res["refused"]:
            print("Fix the text in the source JSON (or pass --force to keep them anyway).")
    return 1 if res["refused"] else 0


def cmd_check(args):
    files = expand(args.files)
    missing = [f for f in files if not os.path.isfile(f)]
    if missing or not files:
        print("Not found: %s" % (", ".join(missing) or "no files"), file=sys.stderr)
        return 2
    hits = []
    for f in files:
        hits.extend(check_file(f))
    if args.json:
        print(json.dumps({"files": len(files), "hits": hits, "clean": not hits}, indent=1))
    elif hits:
        print("%d thing(s) you should not post:" % len(hits))
        for h in hits:
            print("  %s:%d  %-14s %s" % (h["file"], h["line"], h["kind"], h["snippet"]))
    else:
        print("Clean: %d file(s), no emails, phone numbers, keys, card numbers or addresses." % len(files))
    return 1 if hits else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="share.py", description="Story cards for your Claude Wrapped, and a privacy check.")
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("cards", help="write 1080x1920 SVG cards to wrapped/cards/")
    c.add_argument("--dir", default="wrapped", help="data folder (default: wrapped)")
    c.add_argument("--json", action="store_true", help="print JSON")
    c.add_argument("--show-titles", action="store_true", help="show your chat titles (hidden by default)")
    c.add_argument("--force", action="store_true", help="keep a card even if the privacy check fails")
    k = sub.add_parser("check", help="scan files for emails, phones, keys, card numbers, addresses")
    k.add_argument("files", nargs="+", help="files or folders (.svg, .html, .txt, .md, .json)")
    k.add_argument("--dir", default="wrapped", help="unused; accepted for symmetry")
    k.add_argument("--json", action="store_true", help="print JSON")
    args = p.parse_args(argv)
    if args.cmd == "cards":
        return cmd_cards(args)
    if args.cmd == "check":
        return cmd_check(args)
    p.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
