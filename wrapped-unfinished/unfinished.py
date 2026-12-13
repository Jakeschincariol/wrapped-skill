#!/usr/bin/env python3
"""Project Keeper for wrapped-unfinished. Standard library only, no network.

Finds every project you started with Claude this year and then left: a cluster
of chats that share the same words, where you used start language ("I want to
build", "let's start", "I'm going to", "learn", "launch"...), that spanned at
least 2 chats and then went quiet for the last 60 days before your last chat
of the year.

    python3 unfinished.py run  [--dir wrapped] [--tz local] [--json] [--quiet-days 60] [--min-chats 2]
    python3 unfinished.py show [--dir wrapped] [--json]
    python3 unfinished.py set <n> [--name "Budget app"] [--done 40] [--dir wrapped]

Reads wrapped/chats.json (from /wrapped-import), writes wrapped/unfinished.json.
Only your own messages (and chat titles) are read; Claude's replies are ignored.

How it works
  clean     pasted code blocks and inline code, links, file paths (anything with
            / or a backslash, ~/...), @attachments and file names (notes.md, clip.mp4) are
            dropped first. Only real words count: letters only, no digits, no
            underscores, not camelCase, not hex, 20 characters or less.
  terms     every chat becomes a set of content words from its title and your
            messages (stop words dropped, plurals folded: "expenses" -> "expense").
  clusters  two words join the same cluster when they show up in nearly the same
            chats (shared >= 2 chats, >= 60% of the smaller word's chats and
            >= 50% of the larger's). A chat belongs to a cluster when it has 2 of
            its words (or the one word, for a one-word cluster). A cluster whose
            chats sit mostly (>= 60%) inside a bigger cluster's is folded into it.
  start     at least one of its chats, whose title names the project, has start
            language in a sentence (or an opening message) that names one of the
            cluster's words. "Build me a plan" asks Claude for a thing and does
            not count; "I want to build an app" does.
  titled    at least 2 of its chat titles, and at least half, name one of its words.
            A word that never makes it into a title is not a project.
  name      the most common adjacent word pair in its titles, as written, when it
            is in half the titles or more ("Budget app", "Garden Planner"); else
            the cluster words found in half the titles.
  quiet     its last chat is more than --quiet-days (60) before your last chat of
            the year, and no chat since then uses 2 of its words (its cluster words
            plus the words in at least 60% of its chats).
  done      10 + 5 per chat (up to 8 chats) + up to 40 for finish words ("done",
            "shipped", "launched", "it works"...) against start words, capped at 95.
            Never 100: if it were finished it would not be here. It is a guess;
            `set <n> --done` corrects it.
"""

import argparse
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

MISSING = "Run /wrapped-import first (no %s)."
OUT = "unfinished.json"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

STOP = set("""
a about above across after again against all almost also although always am an and another any anyone
anything are aren around as ask asked at away back be because been before being below best better between
both but by can cannot could couldn did didn do does doesn doing don done down during each either else
enough even ever every everything few find first for from full further get gets getting give given go goes
going good got great had has hasn have haven having he her here hers him his how however i if im in into is
isn it its itself just keep kind know last least less let lets like little look lot made make makes making
many may me might mine more most much must my myself need needs never new next no nor not now of off ok okay
old on once one only or other our ours out over own per perfect please put quite rather really right said
same say see seem she should show since so some something still such sure take tell than thank thanks that
the their theirs them then there these they thing things think this those though through thus to today
together too try two under until up upon us use used using very want wants was way ways we well were what
when where whether which while who whom whose why will with within without would yes yet you your yours
yourself also actually again ago anyway around because before help idea ideas plan plans list year years
week weeks day days month months time times tonight tomorrow yesterday morning evening shorter longer
short long option options example examples add change tone casual formal three four five six seven eight
nine ten version versions here's what's that's it's i'm i've i'll you're don't can't won't let's
build building built start starting started launch launching learn learning going begin
write writing rewrite explain why how
""".split())

START_RE = re.compile(
    r"\b(?:i\s+(?:want|plan|need|hope|would\s+like|'d\s+like|am\s+trying|'m\s+trying)\s+to\s+"
    r"(?:build|start|launch|learn|create|make|write|open|grow|finish|get\s+into)"
    r"|let'?s\s+(?:start|build|begin|kick\s+off)"
    r"|help\s+me\s+(?:start|build|launch|learn|begin)"
    r"|my\s+plan\b"
    r"|i'?m\s+going\s+to|i\s+am\s+going\s+to|im\s+going\s+to"
    r"|\blearn(?:ing)?\b"
    r"|\blaunch(?:ing)?\b(?!\s+(?:me|us)\b)"
    r"|\bbuild(?:ing)?\b(?!\s+(?:me|us|out\s+me)\b)"
    r"|\bstart(?:ing)?\s+(?:a|an|my|the)\b)",
    re.I)
FINISH_RE = re.compile(
    r"\b(?:finished|done\s+with|it\s+works|it'?s\s+working|launched|shipped|deployed|published|completed|"
    r"went\s+live|is\s+live|now\s+live|fluent|passed|sold\s+out)\b", re.I)
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'_-]*")
SENT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


# ---------------------------------------------------------------- time (copied from wrapped-import)

def parse_ts(value):
    """ISO 8601 (with Z, offsets, any fraction) or epoch seconds/ms -> aware UTC datetime, or None."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        secs = value / 1000.0 if value > 1e11 else float(value)
        return datetime.fromtimestamp(secs, tz=timezone.utc)
    s = str(value).strip()
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)(\.\d+)?(.*)$", s)
    if not m:
        try:
            d = datetime.strptime(s[:10], "%Y-%m-%d")
            return d.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    date, clock, frac, rest = m.groups()
    if len(clock) == 5:
        clock += ":00"
    micro = 0
    if frac:
        micro = int((frac[1:] + "000000")[:6])
    try:
        d = datetime.strptime(date + "T" + clock, "%Y-%m-%dT%H:%M:%S").replace(microsecond=micro)
    except ValueError:
        return None
    rest = rest.strip()
    if rest:
        om = re.match(r"^([+-])(\d{2}):?(\d{2})$", rest)
        if not om:
            return None
        sign = 1 if om.group(1) == "+" else -1
        off = timedelta(hours=int(om.group(2)), minutes=int(om.group(3))) * sign
        d = d.replace(tzinfo=timezone(off))
    else:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def parse_tz(value):
    """'local' -> None (use the machine's zone); '-05:00', '+0900', 'Z', 'UTC' -> tzinfo."""
    if value is None or value == "local":
        return None
    v = value.strip()
    if v.upper() in ("Z", "UTC", "GMT"):
        return timezone.utc
    m = re.match(r"^([+-])(\d{1,2}):?(\d{2})?$", v)
    if not m:
        raise ValueError("--tz wants 'local' or an offset like -05:00, got %r" % value)
    sign = 1 if m.group(1) == "+" else -1
    return timezone(timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0)) * sign)


def local(d, tz):
    return d.astimezone(tz) if tz is not None else d.astimezone()


def short_date(d):
    return "%s %d" % (MONTHS[d.month - 1], d.day)


# ---------------------------------------------------------------- files

def load_doc(folder):
    path = os.path.join(folder, "chats.json")
    if not os.path.isfile(path):
        return None
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, data):
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
        fh.write("\n")


# ---------------------------------------------------------------- cleaning (pasted paths, code, links)

FENCE_RE = re.compile(r"```.*?(?:```|\Z)", re.S)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
URL_RE = re.compile(r"(?:\b(?:https?|ftp|file)://|\bwww\.)\S+", re.I)
ATTACH_RE = re.compile(r"@\"[^\"]*\"|@'[^']*'|(?<!\w)@\S+|\[(?:file|image|pasted|attachment)[^\]]*\]", re.I)
PATH_RE = re.compile(r"\S*[/\\]\S*")
FILE_RE = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.[a-z][a-z0-9]{0,4}\b")
CAMEL_RE = re.compile(r"[a-z][A-Z]")
HEXISH_RE = re.compile(r"^[a-f]{8,}$")


def clean_text(text):
    """Your words without pasted code, links, file paths, attachments and file names."""
    t = FENCE_RE.sub(" ", text or "")
    t = INLINE_CODE_RE.sub(" ", t)
    t = URL_RE.sub(" ", t)
    t = ATTACH_RE.sub(" ", t)
    t = PATH_RE.sub(" ", t)
    t = FILE_RE.sub(" ", t)
    return t


def real_word(raw):
    """A token that could be a word: letters only, no digits/underscores, 20 chars or less, not camelCase or hex."""
    if not raw or len(raw) > 20 or not raw.replace("'", "").replace("-", "").isalpha():
        return False
    if CAMEL_RE.search(raw) or "_" in raw:
        return False
    return not HEXISH_RE.match(raw.lower())


# ---------------------------------------------------------------- words

def stem(w):
    if w in STOP:
        return w
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def raw_words(text):
    """Real words of a cleaned text, as written (case kept)."""
    out = []
    for raw in WORD_RE.findall(clean_text(text)):
        raw = raw.strip("'-")
        if real_word(raw):
            out.append(raw)
    return out


def words(text):
    """Content words of a text as (stem, surface) pairs. Paths, links, code and file names are dropped first."""
    out = []
    for w in raw_words(text):
        w = w.lower()
        if w.endswith("'s"):
            w = w[:-2]
        if len(w) < 3 or w in STOP:
            continue
        s = stem(w)
        if s in STOP or len(s) < 3:
            continue
        out.append((s, w))
    return out


def terms_of(text):
    return [s for s, _ in words(text)]


def sentences(text):
    return [s.strip() for s in SENT_RE.split(text or "") if s.strip()]


# ---------------------------------------------------------------- chats

def chat_rows(doc, tz):
    """One row per chat with your messages in the year: dates, terms, start terms, finish/start counts."""
    year = doc.get("year")
    rows = []
    for c in doc.get("chats", []):
        mine = []
        for m in c.get("messages", []):
            if m.get("role") != "user":
                continue
            at = parse_ts(m.get("at"))
            if at is None:
                continue
            lt = local(at, tz)
            if year and lt.year != year:
                continue
            mine.append((lt, m.get("text") or ""))
        if not mine:
            continue
        title = c.get("title") or ""
        tf = Counter()
        surface = Counter()
        for s, w in words(title):
            tf[s] += 2
            surface[(s, w)] += 1
        start_terms = set()
        starts = finishes = 0
        for _, text in mine:
            for s, w in words(text):
                tf[s] += 1
                surface[(s, w)] += 1
            for sent in sentences(clean_text(text)):
                if START_RE.search(sent):
                    starts += 1
                    start_terms.update(terms_of(sent))
            finishes += len(FINISH_RE.findall(text))
        opener = clean_text(mine[0][1])
        if START_RE.search(opener):
            # a chat that opens with start language: what that first message names is what it starts
            start_terms.update(terms_of(opener))
        top = [t for t, _ in tf.most_common(60)]
        rows.append({
            "id": c.get("id"),
            "title": title,
            "first": min(d for d, _ in mine),
            "last": max(d for d, _ in mine),
            "terms": set(top),
            "title_terms": set(terms_of(title)),
            "surface": surface,
            "start_terms": start_terms,
            "starts": starts,
            "finishes": finishes,
        })
    rows.sort(key=lambda r: (r["first"], r["id"]))
    return rows


class _Union(object):
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def join(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def clusters(rows):
    """Term clusters -> list of {"terms": set, "members": [row index]}."""
    n = len(rows)
    df = defaultdict(set)
    for i, r in enumerate(rows):
        for t in r["terms"]:
            df[t].add(i)
    cap = max(2, int(0.5 * n))
    cand = {t: s for t, s in df.items() if 2 <= len(s) <= cap}
    pairs = Counter()
    for i, r in enumerate(rows):
        ts = sorted(t for t in r["terms"] if t in cand)
        for a in range(len(ts)):
            for b in range(a + 1, len(ts)):
                pairs[(ts[a], ts[b])] += 1
    uf = _Union()
    for t in cand:
        uf.find(t)
    for (a, b), shared in pairs.items():
        if shared < 2:
            continue
        la, lb = len(cand[a]), len(cand[b])
        if shared >= 0.6 * min(la, lb) and shared >= 0.5 * max(la, lb):
            uf.join(a, b)
    groups = defaultdict(set)
    for t in cand:
        groups[uf.find(t)].add(t)
    out = []
    for terms in groups.values():
        need = 1 if len(terms) == 1 else 2
        members = [i for i, r in enumerate(rows) if len(r["terms"] & terms) >= need]
        if len(members) >= 2:
            out.append({"terms": set(terms), "members": members})
    # fold a cluster that sits mostly inside a bigger one
    out.sort(key=lambda g: (-len(g["members"]), sorted(g["terms"])))
    kept = []
    for g in out:
        ms = set(g["members"])
        home = None
        for k in kept:
            if len(ms & set(k["members"])) >= 0.6 * len(ms):
                home = k
                break
        if home is None:
            kept.append(g)
        else:
            home["terms"] |= g["terms"]
            home.setdefault("folded", []).append(g)
    return kept


def _title_pairs(title):
    """Adjacent content-word pairs of a title, as written: [(stem a, stem b, "Word a Word b")]."""
    toks = [w for w in raw_words(title)]
    out = []
    for a, b in zip(toks, toks[1:]):
        la, lb = a.lower(), b.lower()
        if la in STOP or lb in STOP or len(la) < 3 or len(lb) < 3:
            continue
        out.append((stem(la), stem(lb), a + " " + b))
    return out


def _name(rows, members, terms):
    """A name from the titles: the most common title word pair (in half the titles or more), else the
    cluster words that are in half the titles, in title order, as written."""
    pairs = Counter()
    shown_as = defaultdict(Counter)
    for i in members:
        seen = set()
        for a, b, text in _title_pairs(rows[i]["title"]):
            if (a in terms or b in terms) and (a, b) not in seen:
                seen.add((a, b))
                pairs[(a, b)] += 1
                shown_as[(a, b)][text] += 1
    if pairs:
        (pair, n) = sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        if n >= 2 and n >= 0.5 * len(members):
            name = shown_as[pair].most_common(1)[0][0]
            return name[:1].upper() + name[1:]
    count = Counter()
    for i in members:
        for t in rows[i]["title_terms"] & terms:
            count[t] += 1
    if not count:
        for i in members:
            for t in rows[i]["terms"] & terms:
                count[t] += 1
    best = [t for t, c in count.most_common() if c >= 0.5 * len(members)][:3] or [count.most_common(1)[0][0]]
    # order the way the most common title says them
    title_counts = Counter(rows[i]["title"] for i in members)
    order = {}
    for title, _ in title_counts.most_common():
        for pos, t in enumerate(terms_of(title)):
            order.setdefault(t, pos)
    best.sort(key=lambda t: (order.get(t, 99), t))
    shown = [_title_surface(rows, members, t) or _surface(rows, members, t) for t in best]
    name = " ".join(shown)
    return name[:1].upper() + name[1:]


def _title_surface(rows, members, term):
    c = Counter()
    for i in members:
        for raw in raw_words(rows[i]["title"]):
            if stem(raw.lower()) == term:
                c[raw] += 1
    return c.most_common(1)[0][0] if c else None


def titled(rows, members, terms):
    """How many of the chats' titles name one of the cluster's words."""
    return sum(1 for i in members if rows[i]["title_terms"] & terms)


def _surface(rows, members, term):
    c = Counter()
    for i in members:
        for (s, w), k in rows[i]["surface"].items():
            if s == term:
                c[w] += k
    return c.most_common(1)[0][0] if c else term


def done_estimate(n_chats, starts, finishes):
    """10 + 5 per chat (max 8) + up to 40 for finish words against start words. 0-95."""
    ratio = float(finishes) / (finishes + starts) if (finishes + starts) else 0.0
    est = 10 + 5 * min(n_chats, 8) + int(round(40 * ratio))
    return max(0, min(95, est))


def find_projects(doc, tz=None, quiet_days=60, min_chats=2):
    rows = chat_rows(doc, tz)
    if not rows:
        return {"year": doc.get("year"), "count": 0, "projects": [], "named_by": "terms", "as_of": None}
    end = max(r["last"] for r in rows)
    cutoff = end - timedelta(days=quiet_days)
    projects = []
    for g in clusters(rows):
        members = sorted(set(g["members"]), key=lambda i: (rows[i]["first"], rows[i]["id"]))
        if len(members) < min_chats:
            continue
        terms = g["terms"]
        # started: a chat whose title names the project has start language about it
        if not any(rows[i]["start_terms"] & terms and rows[i]["title_terms"] & terms for i in members):
            continue
        # a project is named in its titles: at least 2 of them, and at least half
        named = titled(rows, members, terms)
        if named < 2 or named < 0.5 * len(members):
            continue
        last = max(rows[i]["last"] for i in members)
        if last >= cutoff:
            continue
        # its context: cluster words plus words in >= 60% of its chats
        seen = Counter()
        for i in members:
            for t in rows[i]["terms"]:
                seen[t] += 1
        context = set(terms) | {t for t, k in seen.items() if k >= 0.6 * len(members)}
        need = 1 if len(context) == 1 else 2
        if any(r["last"] >= cutoff and len(r["terms"] & context) >= need for r in rows):
            continue
        first = min(rows[i]["first"] for i in members)
        ranked = sorted(terms, key=lambda t: (-sum(1 for i in members if t in rows[i]["terms"]), t))
        starts = sum(rows[i]["starts"] for i in members)
        finishes = sum(rows[i]["finishes"] for i in members)
        projects.append({
            "name": _name(rows, members, terms),
            "first": first.strftime("%Y-%m-%d"),
            "last": last.strftime("%Y-%m-%d"),
            "chats": len(members),
            "done": done_estimate(len(members), starts, finishes),
            "status": "quiet since " + short_date(last),
            "terms": [_surface(rows, members, t) for t in ranked[:5]],
            "chat_ids": [rows[i]["id"] for i in members],
            "titles": [rows[i]["title"] for i in members],
        })
    projects.sort(key=lambda p: (p["first"], p["name"]))
    return {"year": doc.get("year"), "count": len(projects), "projects": projects, "named_by": "terms",
            "as_of": end.strftime("%Y-%m-%d")}


# ---------------------------------------------------------------- output

def summary(res):
    ps = res.get("projects", [])
    if not ps:
        return "No unfinished projects: nothing you started this year went quiet for 60 days."
    lines = ["%d project%s you started and left:" % (len(ps), "" if len(ps) == 1 else "s")]
    for n, p in enumerate(ps, 1):
        lines.append("  %d. %-22s %s to %s, %d chats, about %d%% done, %s"
                     % (n, p["name"], p["first"], p["last"], p["chats"], p["done"], p["status"]))
    return "\n".join(lines)


def cmd_run(args):
    doc = load_doc(args.dir)
    if doc is None:
        print(MISSING % os.path.join(args.dir, "chats.json"), file=sys.stderr)
        return 2
    try:
        tz = parse_tz(args.tz)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    res = find_projects(doc, tz, quiet_days=args.quiet_days, min_chats=args.min_chats)
    write_json(os.path.join(args.dir, OUT), res)
    if args.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        print(summary(res))
        print("Wrote %s" % os.path.join(args.dir, OUT))
    return 0


def _read_out(args):
    if load_doc(args.dir) is None:
        print(MISSING % os.path.join(args.dir, "chats.json"), file=sys.stderr)
        return None, 2
    path = os.path.join(args.dir, OUT)
    if not os.path.isfile(path):
        print("No %s yet. Run: unfinished.py run" % path, file=sys.stderr)
        return None, 2
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh), 0


def cmd_show(args):
    res, code = _read_out(args)
    if res is None:
        return code
    print(json.dumps(res, indent=1, ensure_ascii=False) if args.json else summary(res))
    return 0


def cmd_set(args):
    res, code = _read_out(args)
    if res is None:
        return code
    ps = res.get("projects", [])
    if not 1 <= args.n <= len(ps):
        print("No project %d (there %s %d)." % (args.n, "is" if len(ps) == 1 else "are", len(ps)), file=sys.stderr)
        return 1
    if args.name is None and args.done is None:
        print("Nothing to set: pass --name and/or --done.", file=sys.stderr)
        return 1
    p = ps[args.n - 1]
    if args.name is not None:
        name = " ".join(args.name.split())
        if not 1 <= len(name) <= 40:
            print("--name must be 1-40 characters.", file=sys.stderr)
            return 1
        p["name"] = name
        res["named_by"] = "claude"
    if args.done is not None:
        if not 0 <= args.done <= 95:
            print("--done must be 0-95 (never 100: a finished project is not unfinished).", file=sys.stderr)
            return 1
        p["done"] = args.done
    write_json(os.path.join(args.dir, OUT), res)
    if args.json:
        print(json.dumps(p, indent=1, ensure_ascii=False))
    else:
        print("Project %d: %s, about %d%% done." % (args.n, p["name"], p["done"]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="unfinished.py", description="Project Keeper: projects you started and left.")
    sub = ap.add_subparsers(dest="cmd")

    def common(sp, tz=True):
        sp.add_argument("--dir", default="wrapped", help="data folder (default: wrapped)")
        sp.add_argument("--json", action="store_true", help="print JSON")
        if tz:
            sp.add_argument("--tz", default="local", help="'local' or an offset like -05:00")

    r = sub.add_parser("run", help="find unfinished projects, write wrapped/unfinished.json")
    common(r)
    r.add_argument("--quiet-days", type=int, default=60, help="days of silence before the last chat (default 60)")
    r.add_argument("--min-chats", type=int, default=2, help="chats a project needs (default 2)")
    s = sub.add_parser("show", help="print wrapped/unfinished.json")
    common(s, tz=False)
    st = sub.add_parser("set", help="correct a project's name or done estimate")
    common(st, tz=False)
    st.add_argument("n", type=int, help="project number, from 1")
    st.add_argument("--name")
    st.add_argument("--done", type=int, help="0-95")
    args = ap.parse_args(argv)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "show":
        return cmd_show(args)
    if args.cmd == "set":
        return cmd_set(args)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
