#!/usr/bin/env python3
"""Archivist for wrapped-archive. Standard library only, no network.

Finds your longest chat of the year from wrapped/chats.json (written by
/wrapped-import), plus the top five.

    python3 archive.py run  [--dir wrapped] [--tz local|-05:00] [--json]   # compute, write wrapped/archive.json
    python3 archive.py show [--dir wrapped] [--json]                       # print the saved file

Rules
  * A chat is in the year when it has at least one of your messages whose LOCAL
    date is in chats.json `year`. Its length counts the whole chat, both sides.
  * longest = the most messages (yours + Claude's). Ties: more words, then the
    earlier chat.
  * words = whitespace-separated words in every message of the chat.
  * days = calendar days from the first to the last message, local, inclusive.
  * active_minutes = the sum of the gaps between consecutive messages that are
    under 30 minutes (a longer gap means you walked away), rounded.
  * by = the chat that wins on messages, on words and on days.
  * top5 = the five longest by the same rule as longest.
"""

import argparse
import io
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

ACTIVE_GAP_MIN = 30
NO_IMPORT = "Run /wrapped-import first (no wrapped/chats.json)."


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


# ---------------------------------------------------------------- the archive

def chat_stats(chat, year, tz=None):
    """Length numbers for one chat, or None if it has none of your messages in the year."""
    times = []
    yours_in_year = 0
    n_words = 0
    yours = 0
    for m in chat.get("messages") or []:
        at = parse_ts(m.get("at"))
        if at is None:
            continue
        lt = local(at, tz)
        times.append(lt)
        n_words += words(m.get("text"))
        if m.get("role") == "user":
            yours += 1
            if lt.year == year:
                yours_in_year += 1
    if not yours_in_year:
        return None
    times.sort()
    active = 0.0
    for a, b in zip(times, times[1:]):
        gap = (b - a).total_seconds() / 60.0
        if gap < ACTIVE_GAP_MIN:
            active += gap
    started, ended = times[0].date(), times[-1].date()
    return {
        "id": chat.get("id"),
        "title": chat.get("title") or "Untitled chat",
        "messages": len(times),
        "your_messages": yours,
        "words": n_words,
        "days": (ended - started).days + 1,
        "started": started.isoformat(),
        "ended": ended.isoformat(),
        "active_minutes": int(round(active)),
    }


def compute(doc, tz=None):
    year = int(doc["year"])
    rows = []
    for i, chat in enumerate(doc.get("chats") or []):
        s = chat_stats(chat, year, tz)
        if s:
            rows.append((i, s))
    if not rows:
        return {"longest": None, "by": {"messages": None, "words": None, "days": None}, "top5": []}

    def rank(key, *more):
        return sorted(rows, key=lambda r: tuple([-r[1][key]] + [-r[1][k] for k in more] + [r[0]]))

    ordered = rank("messages", "words")
    return {
        "longest": ordered[0][1],
        "by": {"messages": ordered[0][1]["id"],
               "words": rank("words", "messages")[0][1]["id"],
               "days": rank("days", "messages")[0][1]["id"]},
        "top5": [{"id": s["id"], "title": s["title"], "messages": s["messages"], "days": s["days"]}
                 for _, s in ordered[:5]],
    }


def report(r):
    L = r["longest"]
    if not L:
        return "No chats of yours this year."
    lines = ["YOUR LONGEST CHAT",
             "  %s" % L["title"],
             "  %d messages (%d yours), %s words, %d days (%s to %s), about %d active minutes"
             % (L["messages"], L["your_messages"], "{:,}".format(L["words"]), L["days"], L["started"], L["ended"],
                L["active_minutes"])]
    lines.append("  most messages: %s   most words: %s   most days: %s"
                 % (r["by"]["messages"], r["by"]["words"], r["by"]["days"]))
    lines.append("TOP 5")
    for i, t in enumerate(r["top5"], 1):
        lines.append("  %d. %-44s %4d messages  %2d %s" % (i, t["title"][:44], t["messages"], t["days"],
                                                           "day" if t["days"] == 1 else "days"))
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(prog="archive.py", description="Archivist: your longest chat of the year.")
    sub = ap.add_subparsers(dest="cmd")
    for name, help_ in (("run", "compute and write wrapped/archive.json"), ("show", "print the saved archive.json")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("--dir", default="wrapped", help="data folder (default: wrapped)")
        p.add_argument("--json", action="store_true", help="print JSON")
        if name == "run":
            p.add_argument("--tz", default="local", help="'local' or an offset like -05:00")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        if a.cmd == "run":
            tz = parse_tz(a.tz)
            r = compute(load_chats(a.dir), tz)
            if not r["longest"]:
                print("No chats with your messages this year.", file=sys.stderr)
                return 3
            out = write_json(a.dir, "archive.json", r)
            if a.json:
                print(json.dumps(r, indent=1, ensure_ascii=False))
            else:
                print(report(r))
                print("Wrote %s" % out)
            return 0
        path = os.path.join(a.dir, "archive.json")
        if not os.path.isfile(path):
            load_chats(a.dir)
            print("No archive yet. Run: archive.py run", file=sys.stderr)
            return 2
        with io.open(path, encoding="utf-8") as fh:
            r = json.load(fh)
        print(json.dumps(r, indent=1, ensure_ascii=False) if a.json else report(r))
        return 0
    except (FileNotFoundError, WrappedError) as e:
        print(str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
