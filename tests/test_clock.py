import contextlib
import io
import json
import os
import unittest
from datetime import datetime, timedelta, timezone

from _load import TZ, WRAPPED, load, workdir

clock = load("wrapped-clock", "clock")


def fixture():
    with open(os.path.join(WRAPPED, "chats.json"), encoding="utf-8") as fh:
        return json.load(fh)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = clock.main(argv)
    return code, out.getvalue(), err.getvalue()


def doc_at(*local_times, **kw):
    """A tiny chats.json: one chat, one user message per local -05:00 time 'YYYY-MM-DD HH:MM'."""
    tz = timezone(timedelta(hours=-5))
    msgs = []
    for t in local_times:
        d = datetime.strptime(t, "%Y-%m-%d %H:%M").replace(tzinfo=tz).astimezone(timezone.utc)
        msgs.append({"role": kw.get("role", "user"), "at": d.strftime("%Y-%m-%dT%H:%M:%SZ"), "text": "hi"})
    return {"year": 2026, "chats": [{"id": "x", "title": "Tiny", "messages": msgs}]}


class PeakHour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = clock.compute(fixture(), clock.parse_tz(TZ))

    def test_peak_is_11_pm(self):
        p = self.r["peak_hour"]
        self.assertEqual(p["hour"], 23)
        self.assertEqual(p["label"], "11 PM")
        self.assertEqual(p["range"], "11:00 PM - 11:59 PM")
        self.assertEqual(p["messages"], 160)
        self.assertEqual(p["share"], 40.2)

    def test_the_clock_is_11_47_pm(self):
        self.assertEqual(self.r["clock"], "11:47 PM")

    def test_type_and_night(self):
        self.assertEqual(self.r["type"], "Night Owl")
        self.assertEqual(self.r["night"], "Saturdays")

    def test_only_your_messages_count(self):
        self.assertEqual(len(self.r["by_hour"]), 24)
        self.assertEqual(sum(self.r["by_hour"]), 398)
        self.assertEqual(len(self.r["by_weekday"]), 7)
        self.assertEqual(sum(self.r["by_weekday"]), 398)
        self.assertEqual(self.r["by_hour"][23], max(self.r["by_hour"]))

    def test_latest_goes_past_midnight(self):
        self.assertEqual(self.r["latest"], {"at_local": "2026-09-03 01:38", "title": "Protein on a budget"})

    def test_keys_in_spec_order(self):
        self.assertEqual(list(self.r), ["year", "tz", "by_hour", "by_weekday", "peak_hour", "clock", "night",
                                        "type", "latest"])

    def test_another_time_zone_moves_the_peak(self):
        r = clock.compute(fixture(), clock.parse_tz("+09:00"))
        self.assertEqual(r["peak_hour"]["hour"], 13)
        self.assertEqual(r["peak_hour"]["label"], "1 PM")
        self.assertEqual(r["clock"], "1:47 PM")
        self.assertEqual(r["type"], "Nine to Fiver")
        self.assertEqual(r["tz"], "+09:00")


class Rules(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(clock.hour_label(0), "12 AM")
        self.assertEqual(clock.hour_label(12), "12 PM")
        self.assertEqual(clock.hour_label(9), "9 AM")
        self.assertEqual(clock.clock_label(23, 47), "11:47 PM")
        self.assertEqual(clock.clock_label(0, 5), "12:05 AM")

    def test_ties_go_to_the_earliest_hour_and_minute(self):
        r = clock.compute(doc_at("2026-05-01 22:30", "2026-05-02 22:10", "2026-05-03 09:15", "2026-05-04 09:40"),
                          clock.parse_tz(TZ))
        self.assertEqual(r["peak_hour"]["hour"], 9)
        self.assertEqual(r["clock"], "9:15 AM")

    def test_early_bird_band(self):
        r = clock.compute(doc_at("2026-05-01 06:10", "2026-05-02 07:20", "2026-05-03 23:00"), clock.parse_tz(TZ))
        self.assertEqual(r["type"], "Early Bird")

    def test_after_hours_band(self):
        r = clock.compute(doc_at("2026-05-01 18:10", "2026-05-02 20:20", "2026-05-03 12:00"), clock.parse_tz(TZ))
        self.assertEqual(r["type"], "After Hours")

    def test_after_midnight_is_later_than_before(self):
        r = clock.compute(doc_at("2026-05-01 23:59", "2026-05-02 00:30", "2026-05-03 04:58", "2026-05-04 05:00"),
                          clock.parse_tz(TZ))
        self.assertEqual(r["latest"]["at_local"], "2026-05-03 04:58")

    def test_claude_replies_are_ignored(self):
        r = clock.compute(doc_at("2026-05-01 10:00", role="assistant"), clock.parse_tz(TZ))
        self.assertEqual(sum(r["by_hour"]), 0)

    def test_last_years_messages_are_ignored(self):
        doc = fixture()
        ny = [c for c in doc["chats"] if c["title"] == "New year plans"][0]
        r = clock.compute(dict(doc, chats=[ny]), clock.parse_tz(TZ))
        self.assertEqual(sum(r["by_hour"]), 1)      # the Dec 30 10:10 PM message is 2025
        self.assertEqual(r["by_hour"][22], 0)
        self.assertEqual(r["by_hour"][23], 1)      # Jan 2, 11:12 PM
        self.assertEqual(r["clock"], "11:12 PM")


class Cli(unittest.TestCase):
    def test_run_writes_clock_json(self):
        d = workdir(self)
        code, out, _ = run(["run", "--dir", d, "--tz", TZ])
        self.assertEqual(code, 0)
        self.assertIn("11 PM", out)
        self.assertIn("the clock: 11:47 PM", out)
        with open(os.path.join(d, "clock.json"), encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["peak_hour"]["hour"], 23)
        self.assertEqual(saved["clock"], "11:47 PM")

    def test_show_and_json(self):
        d = workdir(self)
        run(["run", "--dir", d, "--tz", TZ])
        code, out, _ = run(["show", "--dir", d, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["type"], "Night Owl")

    def test_missing_chats_json(self):
        code, _, err = run(["run", "--dir", os.path.join(workdir(self), "nope"), "--tz", TZ])
        self.assertEqual(code, 2)
        self.assertIn("Run /wrapped-import first (no wrapped/chats.json).", err)

    def test_show_before_run(self):
        code, _, err = run(["show", "--dir", workdir(self)])
        self.assertEqual(code, 2)
        self.assertIn("clock.py run", err)


if __name__ == "__main__":
    unittest.main()
