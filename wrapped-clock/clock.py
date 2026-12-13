#!/usr/bin/env python3
"""Peak Hour for wrapped-clock. Standard library only, no network.

Finds the exact hour you talk to Claude the most, from wrapped/chats.json
(written by /wrapped-import). Everything is in your local time (--tz).

    python3 clock.py run  [--dir wrapped] [--tz local|-05:00] [--json]   # compute, write wrapped/clock.json
    python3 clock.py show [--dir wrapped] [--json]                       # print the saved file

Rules
  * Only your own messages (role "user") count. Claude's replies never move the clock.
  * A message belongs to the year when its LOCAL date is in chats.json `year`.
  * by_hour = your messages per local hour 0..23; by_weekday = Mon..Sun.
  * peak_hour = the hour with the most of your messages (ties: the earliest hour).
  * clock = the most common local minute inside the peak hour (ties: the earliest).
  * night = the weekday with the most of your messages, plural ("Tuesdays").
  * type = the band with the most of your messages:
      Night Owl 21:00-03:59, Early Bird 05:00-09:59, Nine to Fiver 10:00-17:59,
      After Hours 18:00-20:59 (04:00-04:59 is in no band). Ties: that order.
  * latest = your latest-at-night message: the day "ends" at 04:59, so 00:00-04:59
    counts as later than 23:59. Ties: the first one in the year.
"""

import argparse
import io
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

DAYS = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"]
BANDS = [("Night Owl", (21, 22, 23, 0, 1, 2, 3)),
         ("Early Bird", (5, 6, 7, 8, 9)),
         ("Nine to Fiver", (10, 11, 12, 13, 14, 15, 16, 17)),
         ("After Hours", (18, 19, 20))]
DAY_ENDS = 5  # the night "ends" at 05:00: 04:59 is the latest a message can be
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


# ---------------------------------------------------------------- the clock

def hour_label(h):
    """23 -> '11 PM', 0 -> '12 AM', 12 -> '12 PM'."""
    return "%d %s" % (h % 12 or 12, "AM" if h < 12 else "PM")


def clock_label(h, m):
    """23, 47 -> '11:47 PM'."""
    return "%d:%02d %s" % (h % 12 or 12, m, "AM" if h < 12 else "PM")


def your_times(doc, tz=None):
    """[(local datetime, chat title)] for your messages in the year, in time order."""
    year = int(doc["year"])
    out = []
    for chat in doc.get("chats") or []:
        for m in chat.get("messages") or []:
            if m.get("role") != "user":
                continue
            at = parse_ts(m.get("at"))
            if at is None:
                continue
            lt = local(at, tz)
            if lt.year == year:
                out.append((lt, chat.get("title") or "Untitled chat"))
    out.sort(key=lambda x: x[0])
    return out


def night_key(lt):
    """Seconds since 05:00 local: 04:59:59 is the largest, so after-midnight messages are 'later'."""
    secs = lt.hour * 3600 + lt.minute * 60 + lt.second
    return (secs - DAY_ENDS * 3600) % 86400


def compute(doc, tz=None):
    times = your_times(doc, tz)
    by_hour = [0] * 24
    by_weekday = [0] * 7
    minutes = {}
    for lt, _ in times:
        by_hour[lt.hour] += 1
        by_weekday[lt.weekday()] += 1
        minutes[(lt.hour, lt.minute)] = minutes.get((lt.hour, lt.minute), 0) + 1
    total = len(times)
    peak = max(range(24), key=lambda h: (by_hour[h], -h))
    in_peak = [(m, minutes.get((peak, m), 0)) for m in range(60)]
    best_min = max(in_peak, key=lambda x: (x[1], -x[0]))[0]
    wd = max(range(7), key=lambda d: (by_weekday[d], -d))
    band_counts = [(name, sum(by_hour[h] for h in hours)) for name, hours in BANDS]
    best_band = band_counts[0]
    for b in band_counts[1:]:
        if b[1] > best_band[1]:
            best_band = b
    latest = None
    for lt, title in times:
        if latest is None or night_key(lt) > night_key(latest[0]):
            latest = (lt, title)
    return {
        "year": int(doc["year"]),
        "tz": tz_label(tz),
        "by_hour": by_hour,
        "by_weekday": by_weekday,
        "peak_hour": {
            "hour": peak,
            "label": hour_label(peak),
            "range": "%s - %s" % (clock_label(peak, 0), clock_label(peak, 59)),
            "messages": by_hour[peak],
            "share": round(100.0 * by_hour[peak] / total, 1) if total else 0.0,
        },
        "clock": clock_label(peak, best_min),
        "night": DAYS[wd],
        "type": best_band[0],
        "latest": {"at_local": latest[0].strftime("%Y-%m-%d %H:%M") if latest else None,
                   "title": latest[1] if latest else None},
    }


def bar(n, top, width=30):
    return "#" * (int(round(width * n / top)) if top else 0)


def report(r):
    p = r["peak_hour"]
    lines = ["YOUR PEAK HOUR %d (tz %s)" % (r["year"], r["tz"]),
             "  %s  (%s): %d of your messages, %.1f%%" % (p["label"], p["range"], p["messages"], p["share"]),
             "  the clock: %s   busiest night: %s   type: %s" % (r["clock"], r["night"], r["type"])]
    if r["latest"]["at_local"]:
        lines.append("  latest message: %s  %s" % (r["latest"]["at_local"], r["latest"]["title"]))
    top = max(r["by_hour"]) or 1
    for h, n in enumerate(r["by_hour"]):
        lines.append("  %5s %4d %s" % (hour_label(h), n, bar(n, top)))
    lines.append("  " + "  ".join("%s %d" % (d[:3], n) for d, n in zip(DAYS, r["by_weekday"])))
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(prog="clock.py", description="Peak Hour: when you talk to Claude the most.")
    sub = ap.add_subparsers(dest="cmd")
    for name, help_ in (("run", "compute and write wrapped/clock.json"), ("show", "print the saved clock.json")):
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
            doc = load_chats(a.dir)
            r = compute(doc, tz)
            if not sum(r["by_hour"]):
                print("No messages of yours in %d." % r["year"], file=sys.stderr)
                return 3
            out = write_json(a.dir, "clock.json", r)
            if a.json:
                print(json.dumps(r, indent=1, ensure_ascii=False))
            else:
                print(report(r))
                print("Wrote %s" % out)
            return 0
        path = os.path.join(a.dir, "clock.json")
        if not os.path.isfile(path):
            load_chats(a.dir)
            print("No clock yet. Run: clock.py run", file=sys.stderr)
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
