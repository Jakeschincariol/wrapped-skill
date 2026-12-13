#!/usr/bin/env python3
"""Twin Finder for wrapped-twin. Standard library only, no network.

Measures how you prompt (from your own messages only) and finds the closest of
12 invented prompting archetypes: your prompting twin. The archetypes are
prompting styles defined in this file, not real people, and nobody else's data
is used.

    python3 twin.py run  [--dir wrapped] [--tz local] [--json]
    python3 twin.py show [--dir wrapped] [--json]
    python3 twin.py list [--json]

Reads wrapped/chats.json (from /wrapped-import), writes wrapped/twin.json.

Features (your messages in the year)
  avg_words          words per message
  night_share        share sent 9 PM to 3:59 AM local time
  question_share     share with a question mark
  polite_share       share with please / thanks / thank you / appreciate
  rewrite_share      share asking to redo: shorter, rewrite, make it better, try again, rephrase...
  options_share      share asking for options, ideas, alternatives, variations, "give me 3"
  code_share         share with real code: a ``` block, code syntax (=>, def f(, const x =, a stack
                     trace...) or programming words in your prose (python, react, sql, api, git...).
                     Pasted file paths, links, @attachments and file names do not count, and neither
                     does sending a message from Claude Code
  messages_per_chat  your messages per chat
  topic_breadth      distinct lead title words / chats (0-1; high = many different subjects)

Match
  Each feature is scaled to 0-1 by a reference that is about twice a typical
  user (avg_words 40, night 0.4, question 0.7, polite 0.3, rewrite 0.2,
  options 0.16, code 0.4, messages_per_chat 8, topic_breadth 1.0), capped at 1.
  distance d = sqrt(mean over features of (you - archetype)^2), 0..1
  match      = round(99 * exp(-3 * d^2))            (0-99; 99 = the same style,
                                                    d 0.2 -> 88, d 0.4 -> 61, d 1 -> 5)
Shared traits
  The 3 features where you sit furthest from the middle (0.5) on the same side
  as your twin, said in plain words ("prompts late at night", "asks for options",
  'says "make it shorter"').
"""

import argparse
import io
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

MISSING = "Run /wrapped-import first (no %s)."
OUT = "twin.json"
FEATURES = ["avg_words", "night_share", "question_share", "polite_share", "rewrite_share", "options_share",
            "code_share", "messages_per_chat", "topic_breadth"]
REF = {"avg_words": 40.0, "night_share": 0.4, "question_share": 0.7, "polite_share": 0.3, "rewrite_share": 0.2,
       "options_share": 0.16, "code_share": 0.4, "messages_per_chat": 8.0, "topic_breadth": 1.0}

# key, name, blurb, targets in the 0-1 scaled space (same order as FEATURES)
ARCHETYPES = [
    ("founder", "The Startup Founder", "Ships at midnight, asks for three options, cuts it shorter, moves on.",
     [0.3, 0.85, 0.55, 0.25, 0.85, 0.65, 0.35, 0.45, 0.45]),
    ("novelist", "The Night Novelist", "Long, careful prompts after dark, and draft after draft of the same page.",
     [0.95, 0.9, 0.25, 0.5, 0.95, 0.3, 0.05, 0.85, 0.3]),
    ("debugger", "The Debugger", "Pastes the error, asks why, stays in the thread until it runs.",
     [0.8, 0.45, 0.75, 0.15, 0.15, 0.15, 1.0, 0.75, 0.3]),
    ("student", "The Student", "Question after question, politely, about everything.",
     [0.35, 0.5, 1.0, 0.65, 0.2, 0.3, 0.25, 0.4, 0.8]),
    ("planner", "The Planner", "Daylight hours, long briefs, a plan for every part of life.",
     [0.75, 0.15, 0.5, 0.5, 0.3, 0.55, 0.1, 0.8, 0.5]),
    ("perfectionist", "The Perfectionist Editor", "Never the first draft. Shorter, tighter, again.",
     [0.3, 0.5, 0.25, 0.3, 1.0, 0.4, 0.1, 0.95, 0.3]),
    ("researcher", "The Researcher", "Long, specific questions, sources please, no rewrites needed.",
     [0.95, 0.3, 0.9, 0.35, 0.1, 0.35, 0.2, 0.6, 0.6]),
    ("explorer", "The Explorer", "A new chat for every new idea, and a lot of new ideas.",
     [0.4, 0.5, 0.7, 0.4, 0.2, 0.5, 0.2, 0.15, 1.0]),
    ("coach", "The Coach", "Warm, polite, asks how to help other people get better.",
     [0.55, 0.35, 0.6, 1.0, 0.3, 0.3, 0.0, 0.5, 0.5]),
    ("marketer", "The Marketer", "Hooks, captions, five versions of each, punchier every time.",
     [0.35, 0.45, 0.3, 0.2, 0.9, 1.0, 0.05, 0.5, 0.6]),
    ("tinkerer", "The Tinkerer", "Short prompts, late nights, a little code in everything.",
     [0.25, 0.75, 0.4, 0.1, 0.3, 0.3, 0.75, 0.3, 0.85]),
    ("strategist", "The Strategist", "Weighs the options in daylight, then commits.",
     [0.8, 0.25, 0.6, 0.2, 0.2, 0.85, 0.1, 0.6, 0.4]),
]

TRAITS = {
    "avg_words": ("writes long, detailed prompts", "keeps prompts short"),
    "night_share": ("prompts late at night", "keeps Claude to daylight hours"),
    "question_share": ("asks a lot of questions", "gives instructions, not questions"),
    "polite_share": ("says please and thanks", "skips the pleasantries"),
    "rewrite_share": ("asks for rewrites", "takes the first draft"),
    "options_share": ("asks for options", "goes with the first answer"),
    "code_share": ("brings code to the chat", "rarely touches code"),
    "messages_per_chat": ("stays in long threads", "starts fresh chats often"),
    "topic_breadth": ("jumps between many topics", "goes deep on a few topics"),
}

POLITE_RE = re.compile(r"\b(?:please|pls|plz|thanks|thank\s+you|thx|ty|appreciate|cheers)\b", re.I)
REWRITE_RE = re.compile(
    r"\b(?:shorter|shorten|rewrite|re-write|rephrase|reword|make\s+(?:it|this)\s+(?:better|punchier|clearer|"
    r"simpler|tighter|longer)|try\s+again|another\s+version|less\s+formal|more\s+casual|change\s+the\s+tone|"
    r"polish|tighten|simplify|punchier|redo)\b", re.I)
OPTIONS_RE = re.compile(
    r"\b(?:options?|alternatives?|ideas|variations|versions|choices|(?:give|show)\s+me\s+(?:\d+|a\s+few|some|"
    r"two|three|four|five|ten)|which\s+(?:one\s+)?is\s+better|compare)\b", re.I)
CODE_SYNTAX_RE = re.compile(
    r"=>|\bdef\s+\w+\s*\(|\bfunction\s*\w*\s*\(|\b(?:const|let|var)\s+\w+\s*=|^\s*(?:import|from)\s+[\w.{]|"
    r"</?[a-z][\w-]*(?:\s[^<>]*)?>|[;{}]\s*$|\bTraceback \(most recent|\b\w+(?:Error|Exception)\b:|"
    r"^\s*at\s+\S+\s*\(|\w+\([^()]*\)\s*(?:;|$)", re.M)
CODE_WORDS_RE = re.compile(
    r"\b(?:python|javascript|typescript|react|sql|css|html|regex|bash|npm|node\.?js|api|git|useeffect|"
    r"stack\s*trace|compile[sd]?|syntax\s+error|function|variable)\b", re.I)
WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'_-]*")
TITLE_STOP = set("a an the my your for to of and in on with how what why is it this i me make write fix "
                 "help new about from can you do does".split())
REWRITE_PHRASES = [("shorter", 'says "make it shorter"'), ("better", 'says "make it better"'),
                   ("try again", 'says "try again"'), ("rewrite", 'says "rewrite this"'),
                   ("punchier", 'says "make it punchier"'), ("less formal", 'says "less formal"')]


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


def is_code(text):
    """Real code or code talk: a ``` block, code syntax, or programming words in your own prose.
    Pasted file paths, links, @attachments and file names (index.html, notes.json) do not count."""
    if "```" in (text or ""):
        return True
    if any(set(m.group(0)) & set("(={};") for m in INLINE_CODE_RE.finditer(text or "")):
        return True
    prose = clean_text(text)
    return bool(CODE_SYNTAX_RE.search(prose) or CODE_WORDS_RE.search(prose))


# ---------------------------------------------------------------- features

def your_messages(doc, tz):
    """(chat, local datetime, text) for each of your messages whose local date is in the year."""
    year = doc.get("year")
    out = []
    for c in doc.get("chats", []):
        for m in c.get("messages", []):
            if m.get("role") != "user":
                continue
            at = parse_ts(m.get("at"))
            if at is None:
                continue
            lt = local(at, tz)
            if year and lt.year != year:
                continue
            out.append((c, lt, m.get("text") or ""))
    return out


def lead_word(title):
    for w in WORD_RE.findall((title or "").lower()):
        if w not in TITLE_STOP and len(w) > 2 and not w.isdigit():
            return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
    return None


def features(doc, tz=None):
    msgs = your_messages(doc, tz)
    n = len(msgs)
    if not n:
        return dict((f, 0.0) for f in FEATURES), Counter()
    chats = {}
    for c, _, _ in msgs:
        chats[c.get("id")] = c
    words = night = q = polite = rewrite = options = code = 0
    phrases = Counter()
    for c, lt, text in msgs:
        words += len(WORD_RE.findall(text))
        if lt.hour >= 21 or lt.hour < 4:
            night += 1
        if "?" in text:
            q += 1
        if POLITE_RE.search(text):
            polite += 1
        if REWRITE_RE.search(text):
            rewrite += 1
            low = text.lower()
            for key, _ in REWRITE_PHRASES:
                if key in low:
                    phrases[key] += 1
        if OPTIONS_RE.search(text):
            options += 1
        if is_code(text):
            code += 1
    leads = [lead_word(c.get("title")) for c in chats.values()]
    leads = [x for x in leads if x]
    feats = {
        "avg_words": round(float(words) / n, 1),
        "night_share": round(float(night) / n, 2),
        "question_share": round(float(q) / n, 2),
        "polite_share": round(float(polite) / n, 2),
        "rewrite_share": round(float(rewrite) / n, 2),
        "options_share": round(float(options) / n, 2),
        "code_share": round(float(code) / n, 2),
        "messages_per_chat": round(float(n) / len(chats), 1),
        "topic_breadth": round(float(len(set(leads))) / len(leads), 2) if leads else 0.0,
    }
    return feats, phrases


def scaled(feats):
    return [min(1.0, max(0.0, float(feats.get(f, 0.0)) / REF[f])) for f in FEATURES]


def match_score(you, target):
    """round(99 * exp(-3 * d^2)), d = RMS distance in the 0-1 scaled space."""
    d = math.sqrt(sum((a - b) ** 2 for a, b in zip(you, target)) / len(you))
    return int(round(99 * math.exp(-3.0 * d * d)))


def rank(feats):
    you = scaled(feats)
    out = []
    for key, name, blurb, target in ARCHETYPES:
        out.append({"key": key, "name": name, "blurb": blurb, "match": match_score(you, target)})
    out.sort(key=lambda a: (-a["match"], a["key"]))
    return out


def shared_traits(feats, twin_key, phrases=None, k=3):
    you = scaled(feats)
    target = [a[3] for a in ARCHETYPES if a[0] == twin_key][0]
    scored = []
    for i, f in enumerate(FEATURES):
        u, t = you[i] - 0.5, target[i] - 0.5
        if u == 0 or (u > 0) != (t > 0):
            continue
        scored.append((abs(u) * (1.0 - abs(you[i] - target[i])), f, u > 0))
    scored.sort(key=lambda x: (-x[0], x[1]))
    out = []
    for _, f, high in scored[:k]:
        label = TRAITS[f][0 if high else 1]
        if f == "rewrite_share" and high and phrases:
            best = phrases.most_common(1)[0][0]
            label = dict(REWRITE_PHRASES)[best]
        out.append(label)
    return out


def find_twin(doc, tz=None):
    feats, phrases = features(doc, tz)
    ranked = rank(feats)
    twin, runner = ranked[0], ranked[1]
    return {
        "twin": {"key": twin["key"], "name": twin["name"], "blurb": twin["blurb"], "match": twin["match"]},
        "runner_up": {"key": runner["key"], "name": runner["name"], "match": runner["match"]},
        "shared": shared_traits(feats, twin["key"], phrases),
        "features": feats,
    }


# ---------------------------------------------------------------- output

def summary(res):
    t, r = res["twin"], res["runner_up"]
    lines = ["Your prompting twin: %s (%d%% match)" % (t["name"], t["match"]),
             "  " + t["blurb"],
             "  You share: " + ", ".join(res["shared"]) if res["shared"] else "  You share: a balanced style",
             "Runner-up: %s (%d%%)" % (r["name"], r["match"]),
             "(A prompting style closest to yours, not a real person.)"]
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
    res = find_twin(doc, tz)
    write_json(os.path.join(args.dir, OUT), res)
    if args.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        print(summary(res))
        print("Wrote %s" % os.path.join(args.dir, OUT))
    return 0


def cmd_show(args):
    if load_doc(args.dir) is None:
        print(MISSING % os.path.join(args.dir, "chats.json"), file=sys.stderr)
        return 2
    path = os.path.join(args.dir, OUT)
    if not os.path.isfile(path):
        print("No %s yet. Run: twin.py run" % path, file=sys.stderr)
        return 2
    with io.open(path, encoding="utf-8") as fh:
        res = json.load(fh)
    print(json.dumps(res, indent=1, ensure_ascii=False) if args.json else summary(res))
    return 0


def archetype_table():
    return [{"key": k, "name": n, "blurb": b, "targets": dict(zip(FEATURES, t))} for k, n, b, t in ARCHETYPES]


def cmd_list(args):
    table = archetype_table()
    if args.json:
        print(json.dumps(table, indent=1, ensure_ascii=False))
        return 0
    print("The 12 prompting archetypes (invented styles, not real people):")
    for a in table:
        print("  %-14s %-26s %s" % (a["key"], a["name"], a["blurb"]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="twin.py", description="Twin Finder: the prompting style closest to yours.")
    sub = ap.add_subparsers(dest="cmd")

    def common(sp, tz=True):
        sp.add_argument("--dir", default="wrapped", help="data folder (default: wrapped)")
        sp.add_argument("--json", action="store_true", help="print JSON")
        if tz:
            sp.add_argument("--tz", default="local", help="'local' or an offset like -05:00")

    common(sub.add_parser("run", help="find your prompting twin, write wrapped/twin.json"))
    common(sub.add_parser("show", help="print wrapped/twin.json"), tz=False)
    common(sub.add_parser("list", help="the 12 archetypes"), tz=False)
    args = ap.parse_args(argv)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "show":
        return cmd_show(args)
    if args.cmd == "list":
        return cmd_list(args)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
