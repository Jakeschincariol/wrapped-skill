#!/usr/bin/env python3
"""Year in Numbers for wrapped-numbers. Standard library only, no network.

Counts your year with Claude from wrapped/chats.json (written by /wrapped-import):
chats, messages, words typed and read, days active, your longest streak, your
first chat of the year, your busiest day and month.

    python3 numbers.py run  [--dir wrapped] [--tz local|-05:00] [--json]   # compute, write wrapped/numbers.json
    python3 numbers.py show [--dir wrapped] [--json]                       # print the saved file

Rules
  * A message belongs to the year when its LOCAL date (per --tz) is in chats.json `year`.
  * A chat counts when it has at least one of your messages in the year.
  * "You" numbers (days active, streak, first chat, busiest day) use only your own
    messages (role "user"). Claude's replies count for messages and words read.
  * words = whitespace-separated words in the message text.
  * longest_streak = the most consecutive local days with at least one of your
    messages (ties: the earliest run).
  * first_chat = the earliest local day in the year with one of your messages, and
    the title of the chat that message is in.
  * busiest_day = the local day with the most of your messages (ties: earliest).
  * by_month / busiest_month = chats started per month, where a chat "starts" on
    the local date of its first message of yours in the year.
"""

import argparse
import io
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]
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


# ---------------------------------------------------------------- the numbers

def year_messages(chat, year, tz):
    """[(local datetime, message)] for the chat's messages whose local date is in `year`."""
    out = []
    for m in chat.get("messages") or []:
        at = parse_ts(m.get("at"))
        if at is None:
            continue
        lt = local(at, tz)
        if lt.year == year:
            out.append((lt, m))
    return out


def longest_streak(days):
    """Most consecutive dates in a set of dates. Ties: the earliest run. -> (n, first, last)."""
    if not days:
        return 0, None, None
    ordered = sorted(days)
    best = (1, ordered[0], ordered[0])
    start = prev = ordered[0]
    n = 1
    for d in ordered[1:]:
        if d - prev == timedelta(days=1):
            n += 1
        else:
            start, n = d, 1
        prev = d
        if n > best[0]:
            best = (n, start, d)
    return best


def compute(doc, tz=None):
    year = int(doc["year"])
    chats = 0
    sources = {}
    msgs = yours = claudes = typed = read = 0
    your_days = {}
    first = None  # (local dt, title)
    by_month = [0] * 12
    for chat in doc.get("chats") or []:
        ym = year_messages(chat, year, tz)
        mine = [(lt, m) for lt, m in ym if m.get("role") == "user"]
        if not mine:
            continue
        chats += 1
        src = chat.get("source") or "unknown"
        sources[src] = sources.get(src, 0) + 1
        start = min(lt for lt, _ in mine)
        by_month[start.month - 1] += 1
        if first is None or start < first[0]:
            first = (start, chat.get("title") or "Untitled chat")
        for lt, m in ym:
            msgs += 1
            if m.get("role") == "user":
                yours += 1
                typed += words(m.get("text"))
                d = lt.date()
                your_days[d] = your_days.get(d, 0) + 1
            elif m.get("role") == "assistant":
                claudes += 1
                read += words(m.get("text"))
    n, s_from, s_to = longest_streak(set(your_days))
    busiest = None
    for d in sorted(your_days):
        if busiest is None or your_days[d] > busiest[1]:
            busiest = (d, your_days[d])
    bm = max(range(12), key=lambda i: (by_month[i], -i))
    return {
        "year": year,
        "tz": tz_label(tz),
        "chats": chats,
        "messages": msgs,
        "your_messages": yours,
        "claude_messages": claudes,
        "words_typed": typed,
        "words_read": read,
        "days_active": len(your_days),
        "longest_streak": {"days": n, "from": s_from.isoformat() if s_from else None,
                           "to": s_to.isoformat() if s_to else None},
        "first_chat": {"date": first[0].date().isoformat() if first else None,
                       "title": first[1] if first else None},
        "busiest_day": {"date": busiest[0].isoformat() if busiest else None,
                        "messages": busiest[1] if busiest else 0},
        "busiest_month": {"month": "%d-%02d" % (year, bm + 1), "label": MONTHS[bm], "chats": by_month[bm]},
        "by_month": by_month,
        "sources": dict(sorted(sources.items())),
    }


def _day(iso):
    if not iso:
        return "-"
    d = date(int(iso[:4]), int(iso[5:7]), int(iso[8:10]))
    return "%s %d" % (MONTHS[d.month - 1][:3], d.day)


def report(r):
    lines = ["YOUR %d IN NUMBERS (tz %s)" % (r["year"], r["tz"])]
    lines.append("  %s chats, %s messages (%s yours, %s from Claude)"
                 % (_n(r["chats"]), _n(r["messages"]), _n(r["your_messages"]), _n(r["claude_messages"])))
    lines.append("  %s words typed, %s words read" % (_n(r["words_typed"]), _n(r["words_read"])))
    lines.append("  %s days active, longest streak %d days (%s - %s)"
                 % (_n(r["days_active"]), r["longest_streak"]["days"], _day(r["longest_streak"]["from"]),
                    _day(r["longest_streak"]["to"])))
    lines.append("  first chat: %s  %s" % (_day(r["first_chat"]["date"]), r["first_chat"]["title"] or "-"))
    lines.append("  busiest day: %s  %d of your messages" % (_day(r["busiest_day"]["date"]),
                                                              r["busiest_day"]["messages"]))
    lines.append("  busiest month: %s  %d chats started" % (r["busiest_month"]["label"], r["busiest_month"]["chats"]))
    lines.append("  by month: " + " ".join("%s %d" % (MONTHS[i][:3], n) for i, n in enumerate(r["by_month"])))
    lines.append("  sources: " + ", ".join("%s %d" % kv for kv in r["sources"].items()))
    return "\n".join(lines)


def _n(x):
    return "{:,}".format(x)


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(prog="numbers.py", description="Year in Numbers: your year with Claude, counted.")
    sub = ap.add_subparsers(dest="cmd")
    for name, help_ in (("run", "compute and write wrapped/numbers.json"), ("show", "print the saved numbers.json")):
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
            if not r["chats"]:
                print("No chats with your messages in %d." % r["year"], file=sys.stderr)
                return 3
            out = write_json(a.dir, "numbers.json", r)
            if a.json:
                print(json.dumps(r, indent=1, ensure_ascii=False))
            else:
                print(report(r))
                print("Wrote %s" % out)
            return 0
        path = os.path.join(a.dir, "numbers.json")
        if not os.path.isfile(path):
            load_chats(a.dir)
            print("No numbers yet. Run: numbers.py run", file=sys.stderr)
            return 2
        with io.open(path, encoding="utf-8") as fh:
            r = json.load(fh)
        print(json.dumps(r, indent=1, ensure_ascii=False) if a.json else report(r))
        return 0
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 2
    except WrappedError as e:
        print(str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
