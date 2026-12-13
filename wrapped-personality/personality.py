#!/usr/bin/env python3
"""Personality for wrapped-personality. Standard library only, no network.

Gets your year ready for Claude to read, then checks what Claude writes about
you. The tool counts; Claude does the reading and the writing.

    python3 personality.py question [--dir wrapped] [--tz local] [--json]
    python3 personality.py signals  [--dir wrapped] [--tz local] [--json]
    python3 personality.py pack     [--dir wrapped] [--tz local] [--per-month 25] [--max 250]
    python3 personality.py save <draft.json> [--dir wrapped] [--tz local]
    python3 personality.py show     [--dir wrapped] [--json]

Reads wrapped/chats.json (from /wrapped-import) and, if they are there,
topics.json, clock.json, twin.json, unfinished.json, numbers.json and
archive.json. Writes wrapped/personality-pack.md (pack) and
wrapped/personality.json (save). Only your own messages are read.

question
  Your messages are cut into sentences; the ones ending in "?" are kept (2+ words).
  Each is normalized: lower case, punctuation dropped, "please"/"pls" dropped,
  "it" -> "this", "could"/"would" -> "can". Questions whose word sets overlap by
  Jaccard >= 0.6 are merged (biggest first). The answer is the most common way
  you wrote the biggest group, in sentence case, with how many times you asked it.
signals
  avg words per message, share at night (9 PM-3:59 AM), share of questions,
  politeness (please/thanks), rewrites ("make it better", "shorter", "rewrite",
  "try again"...), asks for options, topic switching (new chats per active day),
  catchphrases (your most repeated 2-4 word phrases, 3+ times).
pack
  The signals, the top question, a line for each other Wrapped file, then a
  sample of your messages spread over the months: up to --per-month (25) a month
  and --max (250) in all, each cut to 280 characters, with chat title and local
  date. Repeats within a month are listed once with a count. Masked: emails,
  UUIDs, hex runs of 20+, JWTs (eyJ...), github_pat_/ghp_/gho_, sk-/sk-ant-/sk-proj-,
  AKIA, xox?- and Bearer tokens, card-like numbers, and the value right after
  key / secret / token / password / passwd / api key (": ", "=" or "is").
  Questions and catchphrases are counted on your own prose only: pasted paths,
  links, @attachments, file names and code blocks are dropped first.
save
  Checks Claude's draft and writes personality.json with written_by "claude":
  type 3-40 chars, line <= 80, exactly 3 habits and 2 blind spots, each text
  <= 90 chars with non-empty evidence. Refuses diagnostic words (disorder, adhd,
  depress, anxiety disorder, narciss, bipolar, autis, ocd...) and guesses about
  protected traits (religion, ethnic, sexual orientation, pregnan...), and
  anything that looks like a secret (the masked shapes above, card numbers). The top question
  always comes from `question`, not from the draft.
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
PACK = "personality-pack.md"
OUT = "personality.json"
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
               "October", "November", "December"]
HOUR_LABELS = ["12 AM"] + ["%d AM" % h for h in range(1, 12)] + ["12 PM"] + ["%d PM" % h for h in range(1, 12)]

TRIM = 280
DIAGNOSTIC = ["disorder", "adhd", "depress", "anxiety disorder", "narciss", "bipolar", "autis", "ocd",
              "psychopath", "sociopath", "schizo", "mental illness", "dyslex"]
PROTECTED = ["religion", "religious", "ethnic", "sexual orientation", "pregnan", "your race", "disabilit"]
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# token shapes that are secrets whatever words are around them
TOKEN_RES = [
    re.compile(r"\bBearer\s+[\w.~+/=-]{8,}", re.I),
    re.compile(r"\beyJ[\w-]{5,}\.[\w-]{5,}(?:\.[\w-]*)?"),                                 # JWT
    re.compile(r"\b(?:github_pat_|gh[pousr]_|sk-ant-|sk-proj-|sk-|AKIA|xox[abprs]-)[\w-]{6,}"),
    re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),  # UUID
    re.compile(r"\b[0-9a-fA-F]{20,}\b"),                                                    # long hex
]
DIGITS_RE = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")
# the value right after key / secret / token / password / api key (": ", "=" or "is")
KV_RE = re.compile(r"\b(api[\s_-]?keys?|secrets?|tokens?|passwords?|passwd|passcode|pwd|keys?)"
                   r"(\s*[:=]\s*|\s+is\s+)([\"']?)([^\s\"']+)", re.I)
PLACEHOLDER_RE = re.compile(r"\[(?:email|key|secret|number)\]")

POLITE_RE = re.compile(r"\b(?:please|pls|plz|thanks|thank\s+you|thx|ty|appreciate|cheers)\b", re.I)
REWRITE_RE = re.compile(
    r"\b(?:shorter|shorten|rewrite|re-write|rephrase|reword|make\s+(?:it|this)\s+(?:better|punchier|clearer|"
    r"simpler|tighter|longer)|try\s+again|another\s+version|less\s+formal|more\s+casual|change\s+the\s+tone|"
    r"polish|tighten|simplify|punchier|redo)\b", re.I)
BETTER_RE = re.compile(r"\bmake\s+(?:it|this)\s+better\b", re.I)
SHORTER_RE = re.compile(r"\bshort(?:er|en)\b", re.I)
OPTIONS_RE = re.compile(
    r"\b(?:options?|alternatives?|ideas|variations|versions|choices|(?:give|show)\s+me\s+(?:\d+|a\s+few|some|"
    r"two|three|four|five|ten)|which\s+(?:one\s+)?is\s+better|compare)\b", re.I)
SENT_RE = re.compile(r"[^.!?\n]*[.!?]+|[^.!?\n]+$", re.M)
TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'_-]*")
DROP = {"please", "pls", "plz", "hey", "hi", "ok", "okay", "so", "um", "uh", "just", "also"}
SWAP = {"it": "this", "could": "can", "would": "can"}
FUNCTION = set("""a an the to of and or but i you me my your it this that is are was be for in on at with as can
could would will do does did what how why when where which who just so if then than there here we us our
not no yes ok okay please thanks its it's i'm im don't dont""".split())
# words a catchphrase may not start or end with
EDGE = FUNCTION - {"ok", "okay", "please", "thanks", "yes", "no", "why", "what", "how", "not"}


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


def your_messages(doc, tz):
    """[(chat, local datetime, text)] for your messages whose local date is in the year, oldest first."""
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
    out.sort(key=lambda x: (x[1], x[0].get("id") or ""))
    return out


# ---------------------------------------------------------------- cleaning (pasted paths, code, links)

FENCE_RE = re.compile(r"```.*?(?:```|\Z)", re.S)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
URL_RE = re.compile(r"(?:\b(?:https?|ftp|file)://|\bwww\.)\S+", re.I)
ATTACH_RE = re.compile(r"@\"[^\"]*\"|@'[^']*'|(?<!\w)@\S+|\[(?:file|image|pasted|attachment)[^\]]*\]", re.I)
PATH_RE = re.compile(r"\S*[/\\]\S*")
FILE_RE = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.[a-z][a-z0-9]{0,4}\b")
CAMEL_RE = re.compile(r"[a-z][A-Z]")
HEXISH_RE = re.compile(r"^[a-f]{8,}$")


def clean_text(text, gap=" "):
    """Your words without pasted code, links, file paths, attachments and file names (each replaced by gap)."""
    t = FENCE_RE.sub(gap, text or "")
    t = INLINE_CODE_RE.sub(gap, t)
    t = URL_RE.sub(gap, t)
    t = ATTACH_RE.sub(gap, t)
    t = PATH_RE.sub(gap, t)
    t = FILE_RE.sub(gap, t)
    return t


def real_word(raw):
    """A token that could be a word: letters only, no digits/underscores, 20 chars or less, not camelCase or hex."""
    if not raw or len(raw) > 20 or not raw.replace("'", "").replace("-", "").isalpha():
        return False
    if CAMEL_RE.search(raw) or "_" in raw:
        return False
    return not HEXISH_RE.match(raw.lower())


def mask(text):
    """Hide emails, keys, tokens, UUIDs, long hex, card-like numbers and the value after key/secret/password."""
    t = EMAIL_RE.sub("[email]", text or "")
    for r in TOKEN_RES:
        t = r.sub("[key]", t)
    t = DIGITS_RE.sub("[number]", t)

    def kv(m):
        if m.group(4).startswith("["):
            return m.group(0)
        return m.group(1) + m.group(2) + m.group(3) + "[secret]"

    return KV_RE.sub(kv, t)


def looks_secret(text):
    """True when the text holds something that looks like a real secret (for checking drafts)."""
    t = text or ""
    if EMAIL_RE.search(t) or any(r.search(t) for r in TOKEN_RES):
        return True
    for m in DIGITS_RE.finditer(t):
        if luhn(re.sub(r"\D", "", m.group(0))):
            return True
    for m in KV_RE.finditer(t):
        v = m.group(4)
        if len(v) >= 6 and (re.search(r"\d", v) and re.search(r"[A-Za-z]", v) or re.search(r"[^\w.,;:!?)]", v)):
            return True
    return False


GAP = "\n"


def prose(text):
    """Your own words for counting: no pasted paths, links, code, file names or secrets. Where something
    was cut out there is a line break, so phrases and questions never run across it."""
    t = PLACEHOLDER_RE.sub(GAP, mask(clean_text(text, GAP)))
    return "\n".join(" ".join(line.split()) for line in t.split("\n") if line.strip())


# ---------------------------------------------------------------- top question

def question_sentences(text):
    out = []
    for s in SENT_RE.findall(text or ""):
        s = " ".join(s.split())
        if s.endswith("?") and len(TOKEN_RE.findall(s.lower())) >= 2:
            out.append(s)
    return out


def normalize_question(s):
    toks = [SWAP.get(t, t) for t in TOKEN_RE.findall(s.lower()) if t not in DROP]
    return " ".join(toks)


def jaccard(a, b):
    a, b = set(a.split()), set(b.split())
    return float(len(a & b)) / len(a | b) if (a or b) else 0.0


def sentence_case(s):
    s = " ".join(s.split())
    if not s:
        return s
    s = s[0].upper() + s[1:]
    if not s.endswith("?"):
        s = s.rstrip(".!") + "?"
    return s


def question_groups(msgs):
    """Merged question groups, biggest first: [{"text", "times", "variants"}]."""
    keys = Counter()
    raw = defaultdict(Counter)
    for _, _, text in msgs:
        for s in question_sentences(prose(text)):
            k = normalize_question(s)
            if not k:
                continue
            keys[k] += 1
            raw[k][s[0].upper() + s[1:]] += 1
    groups = []
    for k, n in sorted(keys.items(), key=lambda kv: (-kv[1], kv[0])):
        home = None
        for g in groups:
            if jaccard(k, g["key"]) >= 0.6:
                home = g
                break
        if home is None:
            groups.append({"key": k, "times": n, "keys": [k]})
        else:
            home["times"] += n
            home["keys"].append(k)
    groups.sort(key=lambda g: (-g["times"], g["key"]))
    out = []
    for g in groups:
        top = raw[g["key"]].most_common()
        best = sorted(top, key=lambda kv: (-kv[1], kv[0] != sentence_case(kv[0]), kv[0]))[0][0]
        variants = Counter()
        for k in g["keys"]:
            variants.update(raw[k])
        out.append({"text": sentence_case(best), "times": g["times"],
                    "variants": [{"text": t, "times": c} for t, c in variants.most_common(5)]})
    return out


def top_question(doc, tz=None):
    groups = question_groups(your_messages(doc, tz))
    if not groups:
        return {"text": "", "times": 0, "variants": [], "runners_up": []}
    best = dict(groups[0])
    best["runners_up"] = [{"text": g["text"], "times": g["times"]} for g in groups[1:5]]
    return best


# ---------------------------------------------------------------- signals

def catchphrases(msgs, k=5, min_count=3):
    counts = Counter()
    for _, _, text in msgs:
        seen = set()
        for piece in prose(text).lower().split("\n"):
            toks = TOKEN_RE.findall(piece)
            for n in (2, 3, 4):
                for i in range(len(toks) - n + 1):
                    g = tuple(toks[i:i + n])
                    if all(t in FUNCTION for t in g) or g[0] in EDGE or g[-1] in EDGE:
                        continue
                    seen.add(g)
        counts.update(seen)
    cands = [(g, c) for g, c in counts.items() if c >= min_count]
    # drop a phrase when a longer one that contains it is said nearly as often
    keep = []
    for g, c in cands:
        covered = False
        for h, d in cands:
            if len(h) > len(g) and d >= 0.8 * c and any(h[i:i + len(g)] == g for i in range(len(h) - len(g) + 1)):
                covered = True
                break
        if not covered:
            keep.append((g, c))
    keep.sort(key=lambda gc: (-gc[1], -len(gc[0]), gc[0]))
    return [{"phrase": " ".join(g), "times": c} for g, c in keep[:k]]


def signals(doc, tz=None):
    msgs = your_messages(doc, tz)
    n = len(msgs)
    if not n:
        return {"messages": 0}
    chats = {}
    days = set()
    hours = Counter()
    words = night = q = polite = rewrite = better = shorter = options = 0
    for c, lt, text in msgs:
        chats.setdefault(c.get("id"), lt)
        days.add(lt.date())
        hours[lt.hour] += 1
        words += len(WORD_RE.findall(text))
        if lt.hour >= 21 or lt.hour < 4:
            night += 1
        if "?" in text:
            q += 1
        if POLITE_RE.search(text):
            polite += 1
        if REWRITE_RE.search(text):
            rewrite += 1
        if BETTER_RE.search(text):
            better += 1
        if SHORTER_RE.search(text):
            shorter += 1
        if OPTIONS_RE.search(text):
            options += 1
    peak = sorted(hours.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]

    def share(x):
        return round(float(x) / n, 2)

    return {
        "messages": n,
        "chats": len(chats),
        "days_active": len(days),
        "avg_words": round(float(words) / n, 1),
        "night_share": share(night),
        "peak_hour": HOUR_LABELS[peak],
        "question_share": share(q),
        "polite_share": share(polite),
        "rewrite_share": share(rewrite),
        "rewrites": rewrite,
        "make_it_better": better,
        "shorter": shorter,
        "options_share": share(options),
        "options": options,
        "chats_per_active_day": round(float(len(chats)) / len(days), 2),
        "catchphrases": catchphrases(msgs),
    }


def signal_lines(sig):
    if not sig.get("messages"):
        return ["No messages from you in this year."]
    pct = lambda x: "%d%%" % int(round(100 * x))
    lines = [
        "%d of your messages in %d chats over %d active days" % (sig["messages"], sig["chats"], sig["days_active"]),
        "%.1f words per message on average" % sig["avg_words"],
        "%s of messages sent at night (9 PM to 4 AM); busiest hour %s" % (pct(sig["night_share"]), sig["peak_hour"]),
        "%s of messages ask a question" % pct(sig["question_share"]),
        "%s say please or thanks" % pct(sig["polite_share"]),
        "%s ask for a redo (%d times; \"shorter\" %d, \"make it better\" %d)"
        % (pct(sig["rewrite_share"]), sig["rewrites"], sig["shorter"], sig["make_it_better"]),
        "%s ask for options or ideas (%d times)" % (pct(sig["options_share"]), sig["options"]),
        "%.2f new chats per active day (topic switching)" % sig["chats_per_active_day"],
    ]
    if sig["catchphrases"]:
        lines.append("catchphrases: " + ", ".join('"%s" (%d)' % (c["phrase"], c["times"]) for c in sig["catchphrases"]))
    return lines


# ---------------------------------------------------------------- pack

def trim(text, limit=TRIM):
    t = " ".join((text or "").split())
    return t if len(t) <= limit else t[:limit - 1].rstrip() + "…"


def month_caps(sizes, per_month, total):
    """Largest c <= per_month with sum(min(n, c)) <= total."""
    c = per_month
    while c > 0 and sum(min(n, c) for n in sizes) > total:
        c -= 1
    return c


def sample(msgs, per_month=25, total=250):
    """{month: [(datetime, title, text, times)]}: even spread in time, repeats in a month folded."""
    by_month = defaultdict(list)
    for c, lt, text in msgs:
        by_month[lt.month].append((lt, c.get("title") or "Untitled chat", text))
    folded = {}
    for mo, items in by_month.items():
        seen = {}
        order = []
        for lt, title, text in items:
            key = " ".join(text.lower().split())
            if key in seen:
                seen[key][3] += 1
            else:
                seen[key] = [lt, title, text, 1]
                order.append(key)
        folded[mo] = [tuple(seen[k]) for k in order]
    cap = month_caps([len(v) for v in folded.values()], per_month, total)
    out = {}
    for mo in sorted(folded):
        items = folded[mo]
        if len(items) <= cap:
            out[mo] = items
            continue
        step = float(len(items)) / cap
        out[mo] = [items[int(i * step)] for i in range(cap)]
    return out, by_month


def other_files(folder):
    lines = []
    t = load_optional(folder, "topics.json")
    if t and t.get("topics"):
        lines.append("topics.json: " + "; ".join("%d %s (%s chats)" % (x.get("rank", i + 1), x.get("name"), x.get("chats"))
                                                for i, x in enumerate(t["topics"][:5])))
    c = load_optional(folder, "clock.json")
    if c and c.get("peak_hour"):
        p = c["peak_hour"]
        lines.append("clock.json: peak hour %s (%s%% of your messages), usual minute %s, %s, busiest night %s"
                     % (p.get("label"), p.get("share"), c.get("clock"), c.get("type"), c.get("night")))
    tw = load_optional(folder, "twin.json")
    if tw and tw.get("twin"):
        lines.append("twin.json: prompting twin %s (%s%% match), shared: %s"
                     % (tw["twin"].get("name"), tw["twin"].get("match"), ", ".join(tw.get("shared") or [])))
    u = load_optional(folder, "unfinished.json")
    if u is not None and "projects" in u:
        ps = u.get("projects") or []
        lines.append("unfinished.json: %d unfinished project%s%s" % (
            len(ps), "" if len(ps) == 1 else "s",
            (": " + "; ".join("%s (%s to %s, %s chats, about %s%% done, %s)" % (
                p.get("name"), p.get("first"), p.get("last"), p.get("chats"), p.get("done"), p.get("status"))
                for p in ps)) if ps else ""))
    nb = load_optional(folder, "numbers.json")
    if nb and "chats" in nb:
        streak = nb.get("longest_streak") or {}
        busy = nb.get("busiest_day") or {}
        lines.append("numbers.json: %s chats, %s of your messages, %s words typed, %s days active, longest streak %s days, "
                     "busiest day %s (%s messages)" % (nb.get("chats"), nb.get("your_messages"), nb.get("words_typed"),
                                                       nb.get("days_active"), streak.get("days"), busy.get("date"),
                                                       busy.get("messages")))
    a = load_optional(folder, "archive.json")
    if a and a.get("longest"):
        lg = a["longest"]
        lines.append("archive.json: longest chat \"%s\" (%s messages over %s days, %s to %s)"
                     % (lg.get("title"), lg.get("messages"), lg.get("days"), lg.get("started"), lg.get("ended")))
    return lines


def build_pack(doc, folder, tz=None, per_month=25, total=250):
    msgs = your_messages(doc, tz)
    sig = signals(doc, tz)
    tq = top_question(doc, tz)
    picked, by_month = sample(msgs, per_month, total)
    n_sampled = sum(len(v) for v in picked.values())
    year = doc.get("year")
    out = ["# Personality pack: your %s with Claude" % year, "",
           "Sampled %d of your %d messages from %s (up to %d a month, %d in all, each cut to %d characters). "
           "Only your own messages; Claude's replies are left out. Emails, keys and long numbers are masked."
           % (n_sampled, len(msgs), year, per_month, total, TRIM), "",
           "Claude: read all of this, then write the draft described in wrapped-personality/SKILL.md "
           "(type, line, 3 habits, 2 blind spots, each with evidence from this file) and run "
           "`personality.py save`. Be kind but honest and specific. No diagnoses, no guesses about protected "
           "traits, quote no secrets.", "",
           "## Signals", ""]
    out += ["- " + line for line in signal_lines(sig)]
    out += ["", "## Most-asked question", ""]
    if tq["times"]:
        out.append("- \"%s\" (%d times)" % (tq["text"], tq["times"]))
        if tq["variants"]:
            out.append("- ways you wrote it: " + "; ".join("\"%s\" (%d)" % (v["text"], v["times"]) for v in tq["variants"]))
        for r in tq["runners_up"]:
            out.append("- runner-up: \"%s\" (%d times)" % (r["text"], r["times"]))
    else:
        out.append("- no repeated questions")
    out += ["", "## Other Wrapped files", ""]
    others = other_files(folder)
    out += ["- " + x for x in others] if others else ["- none yet (run the other wrapped skills first for more context)"]
    out += ["", "## Your messages, a sample by month", ""]
    for mo in sorted(picked):
        out.append("### %s (%d of %d)" % (MONTH_NAMES[mo - 1], len(picked[mo]), len(by_month[mo])))
        out.append("")
        for lt, title, text, times in picked[mo]:
            extra = " (x%d this month)" % times if times > 1 else ""
            out.append("- %s | %s | %s%s" % (lt.strftime("%Y-%m-%d %H:%M"), trim(mask(title), 80),
                                             trim(mask(text)), extra))
        out.append("")
    return "\n".join(out).rstrip() + "\n", n_sampled, len(msgs)


# ---------------------------------------------------------------- save

def _bad_words(text):
    low = (text or "").lower()
    hits = []
    for w in DIAGNOSTIC:
        if w == "ocd":
            if re.search(r"\bocd\b", low):
                hits.append(w)
        elif w in low:
            hits.append(w)
    prot = [w for w in PROTECTED if w in low]
    return hits, prot, looks_secret(text)


def luhn(digits):
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def validate(draft):
    """List of problems with a personality draft (empty = good)."""
    errs = []
    if not isinstance(draft, dict):
        return ["the draft must be a JSON object"]
    typ = draft.get("type")
    if not isinstance(typ, str) or not 3 <= len(typ.strip()) <= 40:
        errs.append("type must be 3-40 characters (like \"The Midnight Builder\")")
    line = draft.get("line")
    if not isinstance(line, str) or not line.strip() or len(line.strip()) > 80:
        errs.append("line must be 1-80 characters")
    for key, want in (("habits", 3), ("blind_spots", 2)):
        items = draft.get(key)
        if not isinstance(items, list) or len(items) != want:
            errs.append("%s must have exactly %d items (got %s)" % (key, want, len(items) if isinstance(items, list)
                                                                     else "none"))
            continue
        for i, it in enumerate(items, 1):
            if not isinstance(it, dict):
                errs.append("%s %d must be {\"text\": ..., \"evidence\": ...}" % (key, i))
                continue
            text, ev = it.get("text"), it.get("evidence")
            if not isinstance(text, str) or not text.strip():
                errs.append("%s %d has no text" % (key, i))
            elif len(text.strip()) > 90:
                errs.append("%s %d text is %d characters (max 90)" % (key, i, len(text.strip())))
            if not isinstance(ev, str) or not ev.strip():
                errs.append("%s %d has no evidence (cite dates, chat titles or counts from the pack)" % (key, i))
    blob = json.dumps(draft, ensure_ascii=False)
    diag, prot, secret = _bad_words(blob)
    if diag:
        errs.append("no diagnosing: remove %s" % ", ".join('"%s"' % w for w in diag))
    if prot:
        errs.append("no guesses about protected traits: remove %s" % ", ".join('"%s"' % w for w in prot))
    if secret:
        errs.append("looks like it quotes a secret (an email, key or card-like number): take it out")
    return errs


def clean_draft(draft, tq):
    def item(it):
        return {"text": " ".join(it["text"].split()), "evidence": " ".join(it["evidence"].split())}

    return {
        "type": " ".join(draft["type"].split()),
        "line": " ".join(draft["line"].split()),
        "habits": [item(x) for x in draft["habits"]],
        "blind_spots": [item(x) for x in draft["blind_spots"]],
        "top_question": {"text": tq["text"], "times": tq["times"]} if tq["times"] else None,
        "written_by": "claude",
    }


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


def cmd_question(args):
    doc, tz, code = _doc_tz(args)
    if doc is None:
        return code
    tq = top_question(doc, tz)
    if args.json:
        print(json.dumps(tq, indent=1, ensure_ascii=False))
    elif tq["times"]:
        print("The question you asked the most: \"%s\" (%d times)" % (tq["text"], tq["times"]))
        for r in tq["runners_up"]:
            print("  then: \"%s\" (%d)" % (r["text"], r["times"]))
    else:
        print("No questions found in your messages this year.")
    return 0


def cmd_signals(args):
    doc, tz, code = _doc_tz(args)
    if doc is None:
        return code
    sig = signals(doc, tz)
    print(json.dumps(sig, indent=1, ensure_ascii=False) if args.json else "\n".join(signal_lines(sig)))
    return 0


def cmd_pack(args):
    doc, tz, code = _doc_tz(args)
    if doc is None:
        return code
    text, n, total = build_pack(doc, args.dir, tz, args.per_month, args.max)
    path = os.path.join(args.dir, PACK)
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    if args.json:
        print(json.dumps({"out": path, "sampled": n, "messages": total, "chars": len(text)}, indent=1))
    else:
        print("Wrote %s: %d of your %d messages sampled, plus signals and the top question." % (path, n, total))
        print("Next: Claude reads it and writes a draft, then: personality.py save <draft.json>")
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
    res = clean_draft(draft, top_question(doc, tz))
    path = os.path.join(args.dir, OUT)
    write_json(path, res)
    if args.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        print("Saved %s: %s. %s" % (path, res["type"], res["line"]))
    return 0


def summary(res):
    lines = ["%s: %s" % (res.get("type"), res.get("line")), "Habits:"]
    lines += ["  - %s (%s)" % (h["text"], h["evidence"]) for h in res.get("habits", [])]
    lines.append("Blind spots:")
    lines += ["  - %s (%s)" % (b["text"], b["evidence"]) for b in res.get("blind_spots", [])]
    tq = res.get("top_question")
    if tq:
        lines.append("Most-asked question: \"%s\" (%d times)" % (tq["text"], tq["times"]))
    return "\n".join(lines)


def cmd_show(args):
    if load_doc(args.dir) is None:
        print(MISSING % os.path.join(args.dir, "chats.json"), file=sys.stderr)
        return 2
    res = load_optional(args.dir, OUT)
    if res is None:
        print("No %s yet. Run pack, let Claude write a draft, then save." % os.path.join(args.dir, OUT),
              file=sys.stderr)
        return 2
    print(json.dumps(res, indent=1, ensure_ascii=False) if args.json else summary(res))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="personality.py", description="Personality: who you are, from your chats.")
    sub = ap.add_subparsers(dest="cmd")

    def common(sp, tz=True):
        sp.add_argument("--dir", default="wrapped", help="data folder (default: wrapped)")
        sp.add_argument("--json", action="store_true", help="print JSON")
        if tz:
            sp.add_argument("--tz", default="local", help="'local' or an offset like -05:00")

    common(sub.add_parser("question", help="the question you asked the most"))
    common(sub.add_parser("signals", help="habit signals"))
    p = sub.add_parser("pack", help="write wrapped/personality-pack.md for Claude to read")
    common(p)
    p.add_argument("--per-month", type=int, default=25, help="messages sampled per month (default 25)")
    p.add_argument("--max", type=int, default=250, help="messages sampled in all (default 250)")
    s = sub.add_parser("save", help="check Claude's draft and write wrapped/personality.json")
    common(s)
    s.add_argument("draft", help="the draft JSON Claude wrote")
    common(sub.add_parser("show", help="print wrapped/personality.json"), tz=False)
    args = ap.parse_args(argv)
    handlers = {"question": cmd_question, "signals": cmd_signals, "pack": cmd_pack, "save": cmd_save,
                "show": cmd_show}
    if args.cmd in handlers:
        return handlers[args.cmd](args)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
