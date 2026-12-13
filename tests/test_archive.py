import contextlib
import io
import json
import os
import unittest

from _load import TZ, WRAPPED, load, workdir

archive = load("wrapped-archive", "archive")


def fixture():
    with open(os.path.join(WRAPPED, "chats.json"), encoding="utf-8") as fh:
        return json.load(fh)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = archive.main(argv)
    return code, out.getvalue(), err.getvalue()


def chat(cid, times, text="one two three", title=None):
    roles = ["user", "assistant"]
    return {"id": cid, "title": title or cid,
            "messages": [{"role": roles[i % 2], "at": t, "text": text} for i, t in enumerate(times)]}


class Longest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = archive.compute(fixture(), archive.parse_tz(TZ))

    def test_longest_is_the_japan_trip(self):
        L = self.r["longest"]
        self.assertEqual(L["id"], "c-0015")
        self.assertEqual(L["title"], "Plan my Japan trip")
        self.assertEqual(L["messages"], 118)
        self.assertEqual(L["your_messages"], 59)
        self.assertEqual(L["words"], 3012)

    def test_days_and_dates_are_local(self):
        L = self.r["longest"]
        # first message 11:05 PM Mar 14 at -05:00 (already Mar 15 in UTC)
        self.assertEqual(L["started"], "2026-03-14")
        self.assertEqual(L["ended"], "2026-03-22")
        self.assertEqual(L["days"], 9)

    def test_active_minutes(self):
        self.assertEqual(self.r["longest"]["active_minutes"], 242)

    def test_by(self):
        self.assertEqual(self.r["by"], {"messages": "c-0015", "words": "c-0015", "days": "c-0015"})

    def test_top5(self):
        top = self.r["top5"]
        self.assertEqual(len(top), 5)
        self.assertEqual(top[0], {"id": "c-0015", "title": "Plan my Japan trip", "messages": 118, "days": 9})
        counts = [t["messages"] for t in top]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertEqual(counts[1:], [12, 12, 12, 12])

    def test_keys(self):
        self.assertEqual(list(self.r), ["longest", "by", "top5"])
        self.assertEqual(list(self.r["longest"]), ["id", "title", "messages", "your_messages", "words", "days",
                                                   "started", "ended", "active_minutes"])


class Rules(unittest.TestCase):
    def test_gaps_of_30_minutes_or_more_are_not_active(self):
        c = chat("a", ["2026-05-01T10:00:00Z", "2026-05-01T10:10:00Z", "2026-05-01T10:55:00Z",
                       "2026-05-01T11:00:00Z", "2026-05-01T11:30:00Z"])
        s = archive.chat_stats(c, 2026, archive.parse_tz(TZ))
        self.assertEqual(s["active_minutes"], 15)   # 10 + 5; the 45 and the 30 don't count

    def test_ties_on_messages_go_to_more_words(self):
        doc = {"year": 2026, "chats": [chat("short", ["2026-05-01T10:00:00Z", "2026-05-01T10:01:00Z"], "a b"),
                                       chat("wordy", ["2026-05-02T10:00:00Z", "2026-05-02T10:01:00Z"], "a b c d")]}
        r = archive.compute(doc, archive.parse_tz(TZ))
        self.assertEqual(r["longest"]["id"], "wordy")
        self.assertEqual(r["by"]["words"], "wordy")

    def test_by_can_name_different_chats(self):
        many = chat("many", ["2026-05-01T10:0%d:00Z" % i for i in range(6)], "x")
        long_days = chat("long", ["2026-05-01T10:00:00Z", "2026-05-20T10:00:00Z"], "x")
        wordy = chat("wordy", ["2026-06-01T10:00:00Z", "2026-06-01T10:01:00Z"], "w " * 100)
        r = archive.compute({"year": 2026, "chats": [many, long_days, wordy]}, archive.parse_tz(TZ))
        self.assertEqual(r["by"], {"messages": "many", "words": "wordy", "days": "long"})
        self.assertEqual(r["longest"]["id"], "many")

    def test_days_follow_the_time_zone(self):
        # 03:00Z on May 2 is still May 1 at -05:00
        c = chat("tz", ["2026-05-01T15:00:00Z", "2026-05-02T03:00:00Z"])
        self.assertEqual(archive.chat_stats(c, 2026, archive.parse_tz(TZ))["days"], 1)
        self.assertEqual(archive.chat_stats(c, 2026, archive.parse_tz("Z"))["days"], 2)

    def test_last_years_chats_stay_out(self):
        old = chat("old", ["2025-12-10T01:00:00Z"] + ["2025-12-10T01:%02d:00Z" % i for i in range(1, 50)])
        doc = fixture()
        doc["chats"].insert(0, old)
        r = archive.compute(doc, archive.parse_tz(TZ))
        self.assertEqual(r["longest"]["id"], "c-0015")
        self.assertNotIn("old", [t["id"] for t in r["top5"]])

    def test_a_chat_kept_by_a_new_year_reply_counts_whole(self):
        doc = fixture()
        ny = [c for c in doc["chats"] if c["title"] == "New year plans"][0]
        s = archive.chat_stats(ny, 2026, archive.parse_tz(TZ))
        self.assertEqual(s["messages"], 3)
        self.assertEqual(s["started"], "2025-12-30")
        self.assertEqual(s["ended"], "2026-01-02")
        self.assertEqual(s["days"], 4)

    def test_empty(self):
        r = archive.compute({"year": 2026, "chats": []})
        self.assertIsNone(r["longest"])
        self.assertEqual(r["top5"], [])


class Cli(unittest.TestCase):
    def test_run_writes_archive_json(self):
        d = workdir(self)
        code, out, _ = run(["run", "--dir", d, "--tz", TZ])
        self.assertEqual(code, 0)
        self.assertIn("Plan my Japan trip", out)
        self.assertIn("118 messages", out)
        with open(os.path.join(d, "archive.json"), encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["longest"]["title"], "Plan my Japan trip")

    def test_show_json(self):
        d = workdir(self)
        run(["run", "--dir", d, "--tz", TZ])
        code, out, _ = run(["show", "--dir", d, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["longest"]["days"], 9)

    def test_missing_chats_json(self):
        code, _, err = run(["run", "--dir", os.path.join(workdir(self), "nope"), "--tz", TZ])
        self.assertEqual(code, 2)
        self.assertIn("Run /wrapped-import first (no wrapped/chats.json).", err)


if __name__ == "__main__":
    unittest.main()
