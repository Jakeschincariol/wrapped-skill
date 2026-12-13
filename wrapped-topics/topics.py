#!/usr/bin/env python3
"""Top Topics for wrapped-topics. Standard library only, no network, no ML.

Groups your chats of the year into topics by the words you used, and ranks
your five biggest. Claude then reads each topic's terms and example titles and
gives it a short human name.

    python3 topics.py run  [--dir wrapped] [--tz local|-05:00] [--top 5] [--json]  # compute, write wrapped/topics.json
    python3 topics.py show [--dir wrapped] [--json]                                # print the saved file
    python3 topics.py name <rank> "<name>" [--dir wrapped]                         # rename topic <rank> (named_by -> claude)

How it works
  0. Clean. Code blocks, inline code, links, file paths, file names (clip.mp4),
     uuids and ids are removed first; so are words with digits, hex-looking
     strings and words over 20 letters.
  1. Words. Each chat's title and YOUR messages in the year (Claude's replies are
     ignored) are split into lowercase words. Plurals fold ("candles" -> "candle").
     English stopwords and chat filler ("make", "shorter", "options", "thanks",
     "please", "help", "write", "give", "can", "want", ...) are dropped.
  2. Weights. A word counts once per chat (3 if it is in the title, 1 if only in
     your messages, 4 if both), times how rare it is across chats (idf), so a
     word in every chat says little and a word in a handful says a lot.
  3. Seeds. The heaviest word left over (summed across the chats not yet in a
     topic) seeds a topic. Words that mostly show up in the same chats join it.
     Those chats leave the pool and the next seed is picked, up to 12 groups.
  4. Settle. Every chat moves to the group it is most similar to (cosine on the
     weights, a k-means pass) until nothing moves. Chats that match no group
     well go to "other".
  5. Rank. Groups are ranked by how many of your messages they hold (how much
     you talked about it), then by chats. The top 5 are your topics; the rest
     of the chats are `other_chats`.

`terms` are the words most typical of a topic. `name` starts as a label made
from them (named_by "terms"): a shared title phrase, a family name only when 2
of the top 3 terms are in that family, else the top terms; never a duplicate.
`name` renames one (named_by "claude").
"""

import argparse
import io
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone

TOP = 5
MAX_GROUPS = 12
MIN_GROUP = 2          # chats a topic needs
JOIN_SHARE = 0.6       # a word joins a seed's group if >= 60% of its chats are in it
MIN_SIM = 0.12         # a chat less similar than this to every group goes to "other"
TITLE_W, BODY_W = 3, 1
N_TERMS = 5
N_EXAMPLES = 3
NO_IMPORT = "Run /wrapped-import first (no wrapped/chats.json)."

STOPWORDS = set("""
a about above after again against all almost also am an and any are aren around as at be because been before being
below between both but by could couldn did didn do does doesn doing don down during each either else even ever every
few for from further get gets getting got had hadn has hasn have haven having he her here hers herself him himself his
how however i if in into is isn it its itself just let lets like ll may me might mine more most much must my myself
need needs no nor not now of off on once one only or other our ours ourselves out over own per quite rather re really
same say says she should shouldn since so some such than that the their theirs them themselves then there these they
this those though through to too under until up upon us very via was wasn way we well were weren what whatever when
where whether which while who whom whose why will with within without won would wouldn yet you your yours yourself
yourselves ve s t d m o y im ive id youre thats dont doesnt didnt cant wont isnt arent wasnt
zero two three four five six seven eight nine ten first second third next last new old
""".split())

FILLER = set("""
make makes made making shorter short longer long option options thanks thank thx please pls help helps write
writes writing written rewrite give gives can could want wanted wants need ok okay perfect great good better best
nice cool sure yes yeah hey hi hello actually maybe something anything everything thing things stuff idea ideas
try tried again add added change changed use using used tell show explain summarize summary list fix build create
work works working know think look looks feel see seem keep put take go going come done do doing would should
less more lot lots little bit part kind sort pretty super quick quickly fast simple easy hard example examples
question questions answer answers version draft plan plans planning day days week weeks month months year years
today tonight tomorrow time times morning evening night ago soon later now still already right left way ways
case point reason problem problems issue issues people person someone guy guys tone casual formal sound sounds
check high low name names worth late early around near size mode step steps
claude anthropic chat chats prompt prompts file files folder
locally local paste pasted copy copied white black full real top bottom whole exact exactly
remove removed delete deleted update updated move moved replace replaced open send sent start started
here's what's how's it's i'm i've i'd you're can't won't don't doesn't isn't
""".split())

WORD_RE = re.compile(r"[a-z0-9][a-z0-9']*")
MAX_WORD = 20
HEXISH = re.compile(r"^[0-9a-f]{8,}$")

# Things people paste that are not what they talk about: code, links, paths, file names, ids.
NOISE = [
    re.compile(r"```.*?(```|$)", re.S),                                  # code blocks
    re.compile(r"`[^`\n]*`"),                                           # inline code
    re.compile(r"@?([\"'])(?:~|\.{1,2}|/|[a-z]:\\)[^\"'\n]*\1", re.I),     # quoted paths, @"..." attachments
    re.compile(r"\b(?:https?|ftp|file)://\S+|\bwww\.\S+", re.I),           # links
    re.compile(r"\S*[/\\]\S*"),                                         # anything with a path separator
    re.compile(r"\S+\.[a-z][a-z0-9]{0,4}\b(?![.'-]?[a-z])", re.I),         # file names: clip.mp4, notes.md
    re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I),  # uuids
    re.compile(r"\[file: [^\]]*\]"),                                     # attachment names from the import
]


def clean_text(text):
    """Drop pasted code, links, paths, file names and ids before counting words."""
    text = text or ""
    for pat in NOISE:
        text = pat.sub(" ", text)
    return text

# Word families: words from one area of life, so "python" and "react" (or "squat" and
# "protein") can land in one topic even when no chat uses both. A chat that uses any
# word of a family also gets the family itself as a word ("#code").
FAMILIES = {
    "code": """code coding coder program programming python javascript typescript java kotlin swift rust golang
        ruby php html css react vue angular svelte nextjs node npm django flask sql mysql postgres sqlite
        mongodb database api endpoint json yaml regex git github merge commit branch repo bug debug error exception
        traceback stack compile compiler function variable loop component useeffect frontend backend server deploy
        docker kubernetes linux bash shell terminal refactor syntax""",
    "fitness": """fitness workout gym exercise training protein calory calorie macro squat deadlift bench dumbbell
        barbell kettlebell marathon running cardio muscle diet meal nutrition lifting stretch yoga
        hypertrophy""",
    "travel": """trip travel rail flight hotel itinerary packing visa passport airport vacation luggage hostel airbnb
        sightseeing tourist""",
    "video": """video reel hook caption youtube tiktok thumbnail voiceover vlog podcast footage""",
    "business": """business shop store customer wholesale margin pricing price revenue sale marketing brand
        product launch ecommerce shopify etsy supplier inventory boutique profit""",
}
FAMILY_LABELS = {"code": "Coding", "fitness": "Fitness", "travel": "Travel", "video": "Video content",
                 "business": "Business"}


class WrappedError(Exception):
    pass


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
    day, clock, frac, rest = m.groups()
    if len(clock) == 5:
        clock += ":00"
    micro = int((frac[1:] + "000000")[:6]) if frac else 0
    try:
        d = datetime.strptime(day + "T" + clock, "%Y-%m-%dT%H:%M:%S").replace(microsecond=micro)
    except ValueError:
        return None
    rest = rest.strip()
    if rest:
        om = re.match(r"^([+-])(\d{2}):?(\d{2})$", rest)
        if not om:
            return None
        sign = 1 if om.group(1) == "+" else -1
        d = d.replace(tzinfo=timezone(timedelta(hours=int(om.group(2)), minutes=int(om.group(3))) * sign))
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
        raise WrappedError("--tz wants 'local' or an offset like -05:00, got %r" % value)
    sign = 1 if m.group(1) == "+" else -1
    return timezone(timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0)) * sign)


def local(d, tz):
    return d.astimezone(tz) if tz is not None else d.astimezone()


def tz_label(tz):
    """'-05:00' for a fixed offset, 'local' for the machine's zone."""
    if tz is None:
        return "local"
    off = tz.utcoffset(None)
    mins = int(off.total_seconds() // 60)
    sign = "+" if mins >= 0 else "-"
    mins = abs(mins)
    return "%s%02d:%02d" % (sign, mins // 60, mins % 60)


# ---------------------------------------------------------------- io

def load_chats(folder):
    path = os.path.join(folder, "chats.json")
    if not os.path.isfile(path):
        raise FileNotFoundError(NO_IMPORT)
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(folder, name, data):
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, name)
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    return out


def words(text):
    return len((text or "").split())


# ---------------------------------------------------------------- words

def stem(w):
    """A light plural fold, enough to merge 'candles' and 'candle'."""
    if w.endswith("'s"):
        w = w[:-2]
    w = w.replace("'", "")
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is", "ous")):
        return w[:-1]
    return w


def tokens(text):
    out = []
    for raw in WORD_RE.findall(clean_text(text).lower()):
        if raw in STOPWORDS or raw in FILLER:
            continue
        if len(raw) > MAX_WORD or any(ch.isdigit() for ch in raw) or HEXISH.match(raw):
            continue
        w = stem(raw)
        if len(w) < 3 or w in STOPWORDS or w in FILLER or w.isdigit():
            continue
        out.append(w)
    return out


_FAMILY_OF = {}


def family_words(words):
    """The family tokens ("#code") for a set of words."""
    if not _FAMILY_OF:
        for fam, ws in FAMILIES.items():
            for w in ws.split():
                _FAMILY_OF[stem(w)] = "#" + fam
    return set(_FAMILY_OF[w] for w in words if w in _FAMILY_OF)


# ---------------------------------------------------------------- chats -> weighted words

def year_chats(doc, tz=None):
    """Chats with at least one of your messages in the year, with their words.
    -> [{"id", "title", "created", "mine": n, "title_words": [...], "w": {word: weight}}]"""
    year = int(doc["year"])
    out = []
    for chat in doc.get("chats") or []:
        texts = []
        for m in chat.get("messages") or []:
            if m.get("role") != "user":
                continue
            at = parse_ts(m.get("at"))
            if at is None or local(at, tz).year != year:
                continue
            texts.append(m.get("text") or "")
        if not texts:
            continue
        title = chat.get("title") or "Untitled chat"
        tw = tokens(title.rstrip(u"…"))
        body = set()
        for t in texts:
            body.update(tokens(t))
        tset = set(tw)
        tset.update(family_words(tset))
        body.update(family_words(body))
        w = {}
        for t in tset:
            w[t] = w.get(t, 0) + TITLE_W
        for t in body:
            w[t] = w.get(t, 0) + BODY_W
        out.append({"id": chat.get("id"), "title": title, "created": chat.get("created") or "",
                    "mine": len(texts), "title_words": tw, "w": w})
    return out


def idf_table(chats):
    df = {}
    for c in chats:
        for t in c["w"]:
            df[t] = df.get(t, 0) + 1
    n = len(chats)
    return df, dict((t, math.log((1.0 + n) / (1.0 + d)) + 1.0) for t, d in df.items())


def vectors(chats, idf):
    vecs = []
    for c in chats:
        v = dict((t, w * idf[t]) for t, w in c["w"].items())
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vecs.append(dict((t, x / norm) for t, x in v.items()))
    return vecs


def cosine(v, centroid, cnorm):
    if not cnorm:
        return 0.0
    if len(v) > len(centroid):
        v, centroid = centroid, v
    return sum(x * centroid.get(t, 0.0) for t, x in v.items()) / cnorm


def centroid_of(members, vecs):
    c = {}
    for i in members:
        for t, x in vecs[i].items():
            c[t] = c.get(t, 0.0) + x
    k = float(len(members)) or 1.0
    c = dict((t, x / k) for t, x in c.items())
    return c, math.sqrt(sum(x * x for x in c.values()))


# ---------------------------------------------------------------- grouping

def seed_groups(chats, idf):
    """Greedy seeds: the heaviest word in the pool, plus the words that mostly live in its chats."""
    pool = set(range(len(chats)))
    groups = []
    while pool and len(groups) < MAX_GROUPS:
        score, df_pool = {}, {}
        for i in pool:
            for t, w in chats[i]["w"].items():
                score[t] = score.get(t, 0.0) + w * idf[t]
                df_pool[t] = df_pool.get(t, 0) + 1
        cands = [t for t in score if df_pool[t] >= MIN_GROUP]
        if not cands:
            break
        seed = max(cands, key=lambda t: (score[t], t))
        words = {seed}

        def strong(i):
            # in the group if its words are in the title, or several of them are in what you wrote
            return sum(chats[i]["w"].get(t, 0) for t in words) >= TITLE_W

        members = set(i for i in pool if strong(i)) or set(i for i in pool if seed in chats[i]["w"])
        for _ in range(2):
            co = {}
            for i in members:
                for t in chats[i]["w"]:
                    co[t] = co.get(t, 0) + 1
            for t in sorted(co):
                if t not in words and co[t] >= MIN_GROUP and co[t] >= JOIN_SHARE * df_pool[t]:
                    words.add(t)
            members = set(i for i in pool if strong(i)) or members
        groups.append(members)
        pool -= members
    return groups


def settle(groups, vecs, rounds=20):
    """k-means passes: each chat joins its most similar group (or none) until stable."""
    assign = [-1] * len(vecs)
    for g, members in enumerate(groups):
        for i in members:
            assign[i] = g
    k = len(groups)
    for _ in range(rounds):
        cents = []
        for g in range(k):
            members = [i for i in range(len(vecs)) if assign[i] == g]
            cents.append(centroid_of(members, vecs) if members else ({}, 0.0))
        new = []
        for i, v in enumerate(vecs):
            best, best_sim = -1, MIN_SIM
            for g, (c, cn) in enumerate(cents):
                s = cosine(v, c, cn)
                if s > best_sim + 1e-12:
                    best, best_sim = g, s
            new.append(best)
        if new == assign:
            break
        assign = new
    return assign


def top_terms(members, chats, df, n=N_TERMS):
    """Words most typical of a group: in many of its chats (title hits count extra), and mostly in its chats."""
    inside, hits = {}, {}
    for i in members:
        for t, w in chats[i]["w"].items():
            if t.startswith("#"):
                continue
            inside[t] = inside.get(t, 0.0) + (1.5 if w >= TITLE_W else 1.0)
            hits[t] = hits.get(t, 0) + 1
    scored = [(s * hits[t] / float(df[t]), t) for t, s in inside.items() if hits[t] >= 2 or len(members) <= 2]
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [t for _, t in scored[:n]]


def term_family(terms):
    """The word family at least 2 of the top 3 terms belong to, or None."""
    counts = {}
    for t in terms[:3]:
        for fam in family_words({t}):
            counts[fam] = counts.get(fam, 0) + 1
    best = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return best[0][0][1:] if best and best[0][1] >= 2 else None


def label_options(terms, members, chats):
    """Readable default names, best first: a title phrase a third of the group shares, the word
    family its top terms belong to, then names made from its terms. Claude gives the real name."""
    out = []
    if not terms:
        return ["Topic"]
    pairs = {}
    for i in members:
        tw = chats[i]["title_words"]
        for p in set(zip(tw, tw[1:])):
            if p[0] != p[1]:
                pairs[p] = pairs.get(p, 0) + 1
    if pairs:
        (a, b), n = max(pairs.items(), key=lambda kv: (kv[1], terms[0] in kv[0], kv[0]))
        if n >= 2 and n * 3 >= len(members) and terms[0] in (a, b):
            out.append((a + " " + b).capitalize())
    fam = term_family(terms)
    if fam:
        out.append(FAMILY_LABELS.get(fam, fam.capitalize()))
    if len(terms) == 1:
        out.append(terms[0].capitalize())
    else:
        out.append("%s and %s" % (terms[0].capitalize(), terms[1]))
    if len(terms) >= 3:
        out.append("%s, %s and %s" % (terms[0].capitalize(), terms[1], terms[2]))
    return out


def label(terms, members, chats, taken=()):
    """The first default name not already taken (case-insensitive); never a duplicate."""
    taken = set(t.lower() for t in taken)
    opts = label_options(terms, members, chats)
    for name in opts:
        if name.lower() not in taken:
            return name
    n = 2
    while ("%s (%d)" % (opts[-1], n)).lower() in taken:
        n += 1
    return "%s (%d)" % (opts[-1], n)


def compute(doc, tz=None, top=TOP):
    chats = year_chats(doc, tz)
    total = len(chats)
    result = {"year": int(doc["year"]), "topics": [], "named_by": "terms", "other_chats": total}
    if not chats:
        return result
    df, idf = idf_table(chats)
    vecs = vectors(chats, idf)
    groups = seed_groups(chats, idf)
    if not groups:
        return result
    assign = settle(groups, vecs)
    found = []
    for g in range(len(groups)):
        members = [i for i in range(total) if assign[i] == g]
        if len(members) < MIN_GROUP:
            continue
        mine = sum(chats[i]["mine"] for i in members)
        found.append((mine, len(members), g, members))
    found.sort(key=lambda x: (-x[0], -x[1], x[2]))
    used = 0
    for rank, (mine, n, g, members) in enumerate(found[:top], 1):
        terms = top_terms(members, chats, df)
        cent, cn = centroid_of(members, vecs)
        tset = set(terms)
        by_fit = sorted(members, key=lambda i: (not (tset & set(chats[i]["title_words"])),
                                                -cosine(vecs[i], cent, cn), chats[i]["created"]))
        examples = []
        for i in by_fit:
            if chats[i]["title"] not in examples:
                examples.append(chats[i]["title"])
            if len(examples) == N_EXAMPLES:
                break
        ordered = sorted(members, key=lambda i: (chats[i]["created"], str(chats[i]["id"])))
        result["topics"].append({
            "rank": rank,
            "name": label(terms, members, chats, [t["name"] for t in result["topics"]]),
            "terms": terms,
            "chats": n,
            "your_messages": mine,
            "share": round(100.0 * n / total, 1),
            "examples": examples,
            "chat_ids": [chats[i]["id"] for i in ordered],
        })
        used += n
    result["other_chats"] = total - used
    return result


def rename(data, rank, name):
    name = " ".join((name or "").split())
    if not name:
        raise WrappedError("Give the topic a name.")
    if len(name) > 40:
        raise WrappedError("Keep the name to 40 characters or less (got %d)." % len(name))
    for t in data.get("topics") or []:
        if t["rank"] == rank:
            t["name"] = name
            data["named_by"] = "claude"
            return data
    raise WrappedError("No topic ranked %d (there are %d)." % (rank, len(data.get("topics") or [])))


def report(r):
    lines = ["YOUR TOP TOPICS %d (named by %s)" % (r["year"], r["named_by"])]
    for t in r["topics"]:
        lines.append("  %d. %s  %d chats (%.1f%%), %d of your messages"
                     % (t["rank"], t["name"], t["chats"], t["share"], t.get("your_messages", 0)))
        lines.append("     terms: " + ", ".join(t["terms"]))
        lines.append("     e.g. " + " | ".join(t["examples"]))
    lines.append("  other chats: %d" % r["other_chats"])
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI

def _read_topics(folder):
    path = os.path.join(folder, "topics.json")
    if not os.path.isfile(path):
        load_chats(folder)
        raise WrappedError("No topics yet. Run: topics.py run")
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="topics.py", description="Top Topics: what you talk to Claude about most.")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="group your chats and write wrapped/topics.json")
    r.add_argument("--tz", default="local", help="'local' or an offset like -05:00")
    r.add_argument("--top", type=int, default=TOP, help="how many topics (default 5)")
    s = sub.add_parser("show", help="print the saved topics.json")
    n = sub.add_parser("name", help="rename a topic: name <rank> \"<name>\"")
    n.add_argument("rank", type=int)
    n.add_argument("name")
    for p in (r, s, n):
        p.add_argument("--dir", default="wrapped", help="data folder (default: wrapped)")
        p.add_argument("--json", action="store_true", help="print JSON")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        if a.cmd == "run":
            res = compute(load_chats(a.dir), parse_tz(a.tz), max(1, a.top))
            if not res["topics"]:
                print("Not enough chats of yours in %d to find topics." % res["year"], file=sys.stderr)
                return 3
            out = write_json(a.dir, "topics.json", res)
            if a.json:
                print(json.dumps(res, indent=1, ensure_ascii=False))
            else:
                print(report(res))
                print("Wrote %s" % out)
            return 0
        data = _read_topics(a.dir)
        if a.cmd == "name":
            data = rename(data, a.rank, a.name)
            out = write_json(a.dir, "topics.json", data)
            if a.json:
                print(json.dumps(data, indent=1, ensure_ascii=False))
            else:
                print("Topic %d is now \"%s\". Wrote %s" % (a.rank, data["topics"][a.rank - 1]["name"], out))
            return 0
        print(json.dumps(data, indent=1, ensure_ascii=False) if a.json else report(data))
        return 0
    except (FileNotFoundError, WrappedError) as e:
        print(str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
