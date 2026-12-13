#!/usr/bin/env python3
"""Coach for wrapped-insights. Standard library only, no network.

Finds the evidence for your goals in your own chats, then checks the three
insights and goal cards Claude writes for next year.

    python3 insights.py evidence --goal "launch my candle shop" [--goal ...] [--dir wrapped] [--tz local] [--json]
    python3 insights.py save <draft.json> [--dir wrapped] [--tz local] [--json]
    python3 insights.py show [--dir wrapped] [--json]

Reads wrapped/chats.json (from /wrapped-import) and, if there, topics.json and
unfinished.json. Writes wrapped/insights.json (save). Only your own messages
and chat titles are matched.

evidence (per goal)
  terms     the goal's content words ("launch my candle shop" -> candle, shop).
            Common verbs (launch, build, learn, start, get) are dropped. Pasted
            paths, links, code blocks, file names and tokens with digits are
            dropped before matching, from your messages and from the goal.
  matches   a chat matches when its title or your messages contain a goal word
            (2 of them when the goal has 3 or more words). If topics.json has a
            topic whose name or terms share a goal word, its chats count too.
            If unfinished.json has a project that shares a goal word, its chats
            count, plus chats that have every goal word (not just one).
  first/last    local dates of the first and last matching message.
  momentum  matching chats in the last 60 days (before your last chat of the
            year) against the ones before: "rising", "steady", "fading",
            "stalled" (none in the last 60 days) or "new" (only recent).
  from      progress estimate 0-95: an unfinished.json project that shares a
            goal word gives its `done`; otherwise 5 + 2 per chat (up to 45)
            + 10 per finish word ("launched", "shipped", "done"...; up to 30)
            + 10 if it is active in the last 60 days. Never 100.
save
  Exactly 3 insights, each 1-90 characters. 0-3 goals, each with goal (1-80),
  from (0-95), to (= 100) and next_step (1-140). Refuses medical, diagnostic,
  financial-product and legal-advice wording. Adds chats and last from
  `evidence` for each goal, and written_by "claude".
"""

import argparse
import io
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

MISSING = "Run /wrapped-import first (no %s)."
OUT = "insights.json"
RECENT_DAYS = 60

STOP = set("""
a about after again all also am an and any are as at be been being but by can could did do does doing done for
from get gets getting go going got had has have having he her his how i if in into is it its just let lets like
make me more most my myself need next no not now of on one or our out over own please really so some start
started starting still than that the their them then there these they this those to too try up us very want was
way we well were what when where which while who why will with would year years you your build building learn
learning launch launching finish finally begin become becoming grow growing keep work working actually better
new first finally big real more less lot
""".split())
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'_-]*")
FINISH_RE = re.compile(
    r"\b(?:finished|done\s+with|it\s+works|it'?s\s+working|launched|shipped|deployed|published|completed|"
    r"went\s+live|is\s+live|now\s+live|first\s+sale|sold\s+out|passed)\b", re.I)
BANNED = ["disorder", "adhd", "depress", "anxiety disorder", "bipolar", "autis", "medication", "dosage",
          "prescription", "buy stock", "sell stock", "lawsuit", "legal advice", "tax advice", "financial advice",
          "medical advice"]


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


# ---------------------------------------------------------------- files

def load_doc(folder):
    path = os.path.join(folder, "chats.json")
    if not os.path.isfile(path):
        return None
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_optional(folder, name):
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        return None
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (ValueError, OSError):
        return None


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
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def terms(text):
    """Content words, after dropping pasted paths, links, code, file names and non-words."""
    out = []
    for raw in WORD_RE.findall(clean_text(text)):
        raw = raw.strip("'-")
        if not real_word(raw):
            continue
        w = raw.lower()
        if w.endswith("'s"):
            w = w[:-2]
        if len(w) < 3 or w in STOP:
            continue
        s = stem(w)
        if s not in STOP and s not in out:
            out.append(s)
    return out


# ---------------------------------------------------------------- evidence

def chat_rows(doc, tz):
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
        ts = set(terms(title))
        finishes = 0
        for _, text in mine:
            ts.update(terms(text))
            finishes += len(FINISH_RE.findall(text))
        rows.append({"id": c.get("id"), "title": title, "first": min(d for d, _ in mine),
                     "last": max(d for d, _ in mine), "terms": ts, "finishes": finishes})
    rows.sort(key=lambda r: (r["first"], r["id"]))
    return rows


def _topic_ids(topics, gterms):
    ids = set()
    for t in (topics or {}).get("topics") or []:
        words = set(terms(t.get("name") or ""))
        for x in t.get("terms") or []:
            words.update(terms(x))
        if words & set(gterms):
            ids.update(t.get("chat_ids") or [])
    return ids


def _unfinished_project(unfinished, gterms):
    for p in (unfinished or {}).get("projects") or []:
        words = set(terms(p.get("name") or ""))
        for x in p.get("terms") or []:
            words.update(terms(x))
        if words & set(gterms):
            return p
    return None


def momentum(recent, before):
    if recent == 0 and before == 0:
        return "none"
    if recent == 0:
        return "stalled"
    if before == 0:
        return "new"
    if recent >= before:
        return "rising"
    # per-day pace: recent covers 60 days, before covers the rest of the year
    return "steady" if recent * 4 >= before else "fading"


def goal_evidence(doc, goal, tz=None, folder=None, rows=None):
    rows = rows if rows is not None else chat_rows(doc, tz)
    gterms = terms(goal)
    topics = load_optional(folder, "topics.json") if folder else None
    unfinished = load_optional(folder, "unfinished.json") if folder else None
    project = _unfinished_project(unfinished, gterms)
    extra = _topic_ids(topics, gterms)
    present = [t for t in gterms if any(t in r["terms"] for r in rows)]
    if project is not None:
        # the project already knows its chats: those, plus chats with every goal word
        extra |= set(project.get("chat_ids") or [])
        need = max(1, len(present))
    else:
        need = 2 if len(gterms) >= 3 else 1
    hits = [r for r in rows if (gterms and len(r["terms"] & set(gterms)) >= need) or r["id"] in extra]
    res = {"goal": goal, "terms": gterms, "chats": len(hits), "first": None, "last": None,
           "momentum": {"last_60_days": 0, "before": 0, "label": "none"}, "from": 0,
           "from_source": "estimate", "titles": [], "chat_ids": []}
    if not rows:
        return res
    end = max(r["last"] for r in rows)
    cutoff = end - timedelta(days=RECENT_DAYS)
    if hits:
        recent = sum(1 for r in hits if r["last"] >= cutoff)
        before = len(hits) - recent
        finishes = sum(r["finishes"] for r in hits)
        est = 5 + min(45, 2 * len(hits)) + min(30, 10 * finishes) + (10 if recent else 0)
        res.update({
            "first": min(r["first"] for r in hits).strftime("%Y-%m-%d"),
            "last": max(r["last"] for r in hits).strftime("%Y-%m-%d"),
            "momentum": {"last_60_days": recent, "before": before, "label": momentum(recent, before)},
            "from": max(0, min(95, est)),
            "titles": [r["title"] for r in sorted(hits, key=lambda r: r["last"], reverse=True)[:8]],
            "chat_ids": [r["id"] for r in hits],
        })
    if project is not None and isinstance(project.get("done"), int):
        res["from"] = max(0, min(95, project["done"]))
        res["from_source"] = "unfinished.json: %s" % project.get("name")
    return res


def evidence(doc, goals, tz=None, folder=None):
    rows = chat_rows(doc, tz)
    return [goal_evidence(doc, g, tz, folder, rows) for g in goals]


# ---------------------------------------------------------------- save

def validate(draft):
    errs = []
    if not isinstance(draft, dict):
        return ["the draft must be a JSON object"]
    ins = draft.get("insights")
    if not isinstance(ins, list) or len(ins) != 3:
        errs.append("insights must be a list of exactly 3 (got %s)" % (len(ins) if isinstance(ins, list) else "none"))
    else:
        for i, x in enumerate(ins, 1):
            if not isinstance(x, str) or not x.strip():
                errs.append("insight %d is empty" % i)
            elif len(x.strip()) > 90:
                errs.append("insight %d is %d characters (max 90)" % (i, len(x.strip())))
    goals = draft.get("goals", [])
    if not isinstance(goals, list) or len(goals) > 3:
        errs.append("goals must be a list of 0-3")
        goals = []
    for i, g in enumerate(goals, 1):
        if not isinstance(g, dict):
            errs.append("goal %d must be an object" % i)
            continue
        name = g.get("goal")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            errs.append("goal %d needs goal text, 1-80 characters" % i)
        frm = g.get("from")
        if not isinstance(frm, int) or isinstance(frm, bool) or not 0 <= frm <= 95:
            errs.append("goal %d: from must be a whole number 0-95" % i)
        if g.get("to", 100) != 100:
            errs.append("goal %d: to must be 100" % i)
        step = g.get("next_step")
        if not isinstance(step, str) or not step.strip() or len(step.strip()) > 140:
            errs.append("goal %d needs next_step, 1-140 characters" % i)
    low = json.dumps(draft, ensure_ascii=False).lower()
    bad = [w.strip() for w in BANNED if w in low]
    if bad:
        errs.append("no medical, financial or legal advice: remove %s" % ", ".join('"%s"' % w for w in bad))
    return errs


def finish(draft, doc, tz=None, folder=None):
    goals = []
    for g in draft.get("goals") or []:
        ev = goal_evidence(doc, g["goal"], tz, folder)
        goals.append({"goal": " ".join(g["goal"].split()), "from": g["from"], "to": 100,
                      "chats": ev["chats"], "last": ev["last"], "next_step": " ".join(g["next_step"].split())})
    return {"insights": [" ".join(x.split()) for x in draft["insights"]], "goals": goals, "written_by": "claude"}


# ---------------------------------------------------------------- commands

def _doc_tz(args):
    doc = load_doc(args.dir)
    if doc is None:
        print(MISSING % os.path.join(args.dir, "chats.json"), file=sys.stderr)
        return None, None, 2
    try:
        tz = parse_tz(getattr(args, "tz", "local"))
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return None, None, 2
    return doc, tz, 0


def evidence_lines(ev):
    lines = []
    for e in ev:
        lines.append("GOAL: %s  (words: %s)" % (e["goal"], ", ".join(e["terms"]) or "none"))
        if not e["chats"]:
            lines.append("  no matching chats this year: from 0, a fresh start")
            continue
        m = e["momentum"]
        lines.append("  %d chats, %s to %s" % (e["chats"], e["first"], e["last"]))
        lines.append("  momentum: %s (%d in the last 60 days, %d before)" % (m["label"], m["last_60_days"], m["before"]))
        lines.append("  progress estimate: %d%% (%s)" % (e["from"], e["from_source"]))
        lines.append("  latest: " + "; ".join(e["titles"][:5]))
    return lines


def cmd_evidence(args):
    doc, tz, code = _doc_tz(args)
    if doc is None:
        return code
    goals = [g for g in (args.goal or []) if g.strip()]
    if not goals or len(goals) > 3:
        print("Pass 1 to 3 goals: --goal \"...\" --goal \"...\"", file=sys.stderr)
        return 1
    ev = evidence(doc, goals, tz, args.dir)
    print(json.dumps(ev, indent=1, ensure_ascii=False) if args.json else "\n".join(evidence_lines(ev)))
    return 0


def cmd_save(args):
    doc, tz, code = _doc_tz(args)
    if doc is None:
        return code
    try:
        with io.open(args.draft, encoding="utf-8") as fh:
            draft = json.load(fh)
    except (OSError, IOError) as e:
        print("Cannot read the draft: %s" % e, file=sys.stderr)
        return 1
    except ValueError as e:
        print("The draft is not valid JSON: %s" % e, file=sys.stderr)
        return 1
    errs = validate(draft)
    if errs:
        print("Not saved. Fix the draft:", file=sys.stderr)
        for e in errs:
            print("  - " + e, file=sys.stderr)
        return 1
    res = finish(draft, doc, tz, args.dir)
    path = os.path.join(args.dir, OUT)
    write_json(path, res)
    if args.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        print("Saved %s: 3 insights, %d goal%s." % (path, len(res["goals"]), "" if len(res["goals"]) == 1 else "s"))
    return 0


def summary(res):
    lines = ["Insights:"] + ["  %d. %s" % (i, x) for i, x in enumerate(res.get("insights", []), 1)]
    if res.get("goals"):
        lines.append("Goals for next year:")
        for g in res["goals"]:
            lines.append("  %s: %d%% -> 100%% (%s chats, last %s). Next: %s"
                         % (g["goal"], g["from"], g.get("chats"), g.get("last"), g["next_step"]))
    return "\n".join(lines)


def cmd_show(args):
    if load_doc(args.dir) is None:
        print(MISSING % os.path.join(args.dir, "chats.json"), file=sys.stderr)
        return 2
    res = load_optional(args.dir, OUT)
    if res is None:
        print("No %s yet. Let Claude write a draft, then: insights.py save <draft.json>" % os.path.join(args.dir, OUT),
              file=sys.stderr)
        return 2
    print(json.dumps(res, indent=1, ensure_ascii=False) if args.json else summary(res))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="insights.py", description="Coach: insights and goals for next year.")
    sub = ap.add_subparsers(dest="cmd")

    def common(sp, tz=True):
        sp.add_argument("--dir", default="wrapped", help="data folder (default: wrapped)")
        sp.add_argument("--json", action="store_true", help="print JSON")
        if tz:
            sp.add_argument("--tz", default="local", help="'local' or an offset like -05:00")

    e = sub.add_parser("evidence", help="your chats about each goal, momentum and a progress estimate")
    common(e)
    e.add_argument("--goal", action="append", help="a goal for next year (repeat, up to 3)")
    s = sub.add_parser("save", help="check Claude's draft and write wrapped/insights.json")
    common(s)
    s.add_argument("draft", help="the draft JSON Claude wrote")
    common(sub.add_parser("show", help="print wrapped/insights.json"), tz=False)
    args = ap.parse_args(argv)
    if args.cmd == "evidence":
        return cmd_evidence(args)
    if args.cmd == "save":
        return cmd_save(args)
    if args.cmd == "show":
        return cmd_show(args)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
