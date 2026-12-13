import contextlib
import copy
import io
import json
import os
import unittest
from datetime import date

from _load import TZ, WRAPPED, load, workdir

numbers = load("wrapped-numbers", "numbers")


def fixture():
    with open(os.path.join(WRAPPED, "chats.json"), encoding="utf-8") as fh:
        return json.load(fh)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = numbers.main(argv)
    return code, out.getvalue(), err.getvalue()


def msg(role, at, text="hello there"):
    return {"role": role, "at": at, "text": text}


class YearInNumbers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = numbers.compute(fixture(), numbers.parse_tz(TZ))

    def test_counts(self):
        r = self.r
        self.assertEqual(r["year"], 2026)
        self.assertEqual(r["tz"], "-05:00")
        self.assertEqual(r["chats"], 112)
        self.assertEqual(r["your_messages"], 398)
        self.assertEqual(r["claude_messages"], 397)
        self.assertEqual(r["messages"], r["your_messages"] + r["claude_messages"])

    def test_words(self):
        self.assertEqual(self.r["words_typed"], 2508)
        self.assertEqual(self.r["words_read"], 16940)
        self.assertGreater(self.r["words_read"], self.r["words_typed"])

    def test_days_and_streak_is_the_japan_trip(self):
        self.assertEqual(self.r["days_active"], 114)
        self.assertEqual(self.r["longest_streak"], {"days": 9, "from": "2026-03-14", "to": "2026-03-22"})

    def test_first_chat_is_new_year_plans_via_its_jan_2_message(self):
        # started Dec 30 2025, kept in the year by the Jan 2 2026 reply
        self.assertEqual(self.r["first_chat"], {"date": "2026-01-02", "title": "New year plans"})

    def test_busiest_day_and_month(self):
        self.assertEqual(self.r["busiest_day"], {"date": "2026-02-20", "messages": 11})
        self.assertEqual(self.r["busiest_month"], {"month": "2026-01", "label": "January", "chats": 15})

    def test_by_month_adds_up_to_chats(self):
        self.assertEqual(len(self.r["by_month"]), 12)
        self.assertEqual(sum(self.r["by_month"]), self.r["chats"])
        self.assertEqual(self.r["by_month"][0], 15)
        self.assertEqual(self.r["by_month"][11], 4)

    def test_sources(self):
        self.assertEqual(self.r["sources"], {"claude-code": 2, "claude.ai": 110})

    def test_keys_in_spec_order(self):
        self.assertEqual(list(self.r), ["year", "tz", "chats", "messages", "your_messages", "claude_messages",
                                        "words_typed", "words_read", "days_active", "longest_streak",
                                        "first_chat", "busiest_day", "busiest_month", "by_month", "sources"])


class YearFilter(unittest.TestCase):
    def test_last_years_chats_stay_out(self):
        doc = fixture()
        base = numbers.compute(doc, numbers.parse_tz(TZ))
        doc = copy.deepcopy(doc)
        doc["chats"].insert(0, {"id": "c-0001", "source": "claude.ai", "title": "Gift ideas 2025",
                                "messages": [msg("user", "2025-12-11T01:05:00Z"),
                                             msg("assistant", "2025-12-11T01:05:40Z")]})
        doc["chats"].insert(1, {"id": "c-0002", "source": "claude.ai", "title": "Year end budget 2025",
                                "messages": [msg("user", "2025-12-21T02:30:00Z")]})
        r = numbers.compute(doc, numbers.parse_tz(TZ))
        self.assertEqual(r["chats"], base["chats"])
        self.assertEqual(r["messages"], base["messages"])

    def test_december_messages_of_a_kept_chat_do_not_count(self):
        doc = fixture()
        ny = [c for c in doc["chats"] if c["title"] == "New year plans"][0]
        self.assertEqual(len(ny["messages"]), 3)
        r = numbers.compute(dict(doc, chats=[ny]), numbers.parse_tz(TZ))
        self.assertEqual(r["chats"], 1)
        self.assertEqual(r["messages"], 1)       # only the Jan 2 reply
        self.assertEqual(r["your_messages"], 1)
        self.assertEqual(r["by_month"][0], 1)

    def test_time_zone_moves_the_first_chat_date(self):
        r = numbers.compute(fixture(), numbers.parse_tz("Z"))
        # 11:12 PM on Jan 2 at -05:00 is 4:12 AM on Jan 3 in UTC
        self.assertEqual(r["first_chat"], {"date": "2026-01-03", "title": "New year plans"})
        self.assertEqual(r["tz"], "+00:00")


class Helpers(unittest.TestCase):
    def test_longest_streak_picks_the_earliest_of_equal_runs(self):
        days = {date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 9)}
        self.assertEqual(numbers.longest_streak(days), (2, date(2026, 1, 1), date(2026, 1, 2)))

    def test_longest_streak_empty(self):
        self.assertEqual(numbers.longest_streak(set()), (0, None, None))

    def test_parse_tz(self):
        self.assertIsNone(numbers.parse_tz("local"))
        self.assertEqual(numbers.tz_label(numbers.parse_tz("+0930")), "+09:30")
        with self.assertRaises(numbers.WrappedError):
            numbers.parse_tz("Mars/Olympus")

    def test_words(self):
        self.assertEqual(numbers.words("  three  small words\n"), 3)
        self.assertEqual(numbers.words(None), 0)


class Cli(unittest.TestCase):
    def test_run_writes_numbers_json(self):
        d = workdir(self)
        code, out, _ = run(["run", "--dir", d, "--tz", TZ])
        self.assertEqual(code, 0)
        self.assertIn("112 chats", out)
        self.assertIn("first chat: Jan 2  New year plans", out)
        with open(os.path.join(d, "numbers.json"), encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["chats"], 112)
        self.assertEqual(saved["longest_streak"]["days"], 9)

    def test_json_flag_and_show(self):
        d = workdir(self)
        code, out, _ = run(["run", "--dir", d, "--tz", TZ, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["your_messages"], 398)
        code, out, _ = run(["show", "--dir", d])
        self.assertEqual(code, 0)
        self.assertIn("longest streak 9 days", out)

    def test_missing_chats_json(self):
        code, _, err = run(["run", "--dir", os.path.join(workdir(self), "nope"), "--tz", TZ])
        self.assertEqual(code, 2)
        self.assertIn("Run /wrapped-import first (no wrapped/chats.json).", err)

    def test_show_before_run(self):
        code, _, err = run(["show", "--dir", workdir(self)])
        self.assertEqual(code, 2)
        self.assertIn("numbers.py run", err)

    def test_bad_tz(self):
        code, _, err = run(["run", "--dir", workdir(self), "--tz", "noon"])
        self.assertEqual(code, 2)
        self.assertIn("--tz", err)


if __name__ == "__main__":
    unittest.main()
