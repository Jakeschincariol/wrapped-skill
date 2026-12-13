import copy
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _load import TZ, WRAPPED, load, workdir

ins = load("wrapped-insights", "insights")
uf = load("wrapped-unfinished", "unfinished")

GOOD = {
    "insights": [
        "Finish the budget app before you start a new idea: it went quiet at 40%.",
        "Your best hour is 11 PM. Protect it for the candle shop, not for rewrites.",
        "Ask for the short version first: you said \"shorter\" 87 times this year.",
    ],
    "goals": [
        {"goal": "Launch my candle shop", "from": 60, "to": 100,
         "next_step": "Pick the holiday line and list 3 candles on the site by Jan 15."},
    ],
}


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ins.main(argv)
    return code, out.getvalue(), err.getvalue()


def doc():
    with io.open(os.path.join(WRAPPED, "chats.json"), encoding="utf-8") as fh:
        return json.load(fh)


def write_draft(folder, draft):
    path = os.path.join(folder, "insights-draft.json")
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(draft, fh)
    return path


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ev = ins.goal_evidence(doc(), "launch my candle shop", ins.parse_tz(TZ))

    def test_terms(self):
        self.assertEqual(self.ev["terms"], ["candle", "shop"])
        self.assertEqual(ins.terms("I want to learn Spanish"), ["spanish"])

    def test_finds_the_candle_chats(self):
        self.assertGreaterEqual(self.ev["chats"], 30)
        titles = " ".join(self.ev["titles"]).lower()
        self.assertIn("candle", titles)
        self.assertEqual(self.ev["last"], "2026-12-10")
        d = doc()
        candle_ids = {c["id"] for c in d["chats"] if c["title"].startswith("Candle shop")}
        self.assertTrue(candle_ids <= set(self.ev["chat_ids"]))

    def test_momentum_and_progress(self):
        m = self.ev["momentum"]
        self.assertGreater(m["last_60_days"], 0)
        self.assertGreater(m["before"], m["last_60_days"])
        self.assertIn(m["label"], ("steady", "fading", "rising"))
        self.assertTrue(0 <= self.ev["from"] <= 95)

    def test_stalled_goal(self):
        ev = ins.goal_evidence(doc(), "speak Spanish", ins.parse_tz(TZ))
        self.assertEqual(ev["last"], "2026-02-14")
        self.assertEqual(ev["momentum"]["label"], "stalled")

    def test_no_match(self):
        ev = ins.goal_evidence(doc(), "play the cello", ins.parse_tz(TZ))
        self.assertEqual(ev["chats"], 0)
        self.assertEqual(ev["momentum"]["label"], "none")

    def test_unfinished_project_gives_chats_and_progress(self):
        d = workdir(self)
        with io.open(os.path.join(d, "unfinished.json"), "w", encoding="utf-8") as fh:
            json.dump(uf.find_projects(doc(), uf.parse_tz(TZ)), fh)
        ev = ins.goal_evidence(doc(), "finish the budget app", ins.parse_tz(TZ), d)
        self.assertEqual(ev["chats"], 6)
        self.assertEqual(ev["from"], 40)
        self.assertIn("Budget app", ev["from_source"])

    def test_topics_json_adds_chats(self):
        d = workdir(self)
        with io.open(os.path.join(d, "topics.json"), "w", encoding="utf-8") as fh:
            json.dump({"topics": [{"rank": 1, "name": "Travel", "terms": ["japan", "kyoto"],
                                   "chat_ids": ["c-0015", "c-0099"]}]}, fh)
        ev = ins.goal_evidence(doc(), "travel more", ins.parse_tz(TZ), d)
        self.assertIn("c-0015", ev["chat_ids"])

    def test_momentum_labels(self):
        self.assertEqual(ins.momentum(0, 0), "none")
        self.assertEqual(ins.momentum(0, 5), "stalled")
        self.assertEqual(ins.momentum(3, 0), "new")
        self.assertEqual(ins.momentum(5, 5), "rising")
        self.assertEqual(ins.momentum(1, 20), "fading")


class Save(unittest.TestCase):
    def test_good_draft(self):
        self.assertEqual(ins.validate(GOOD), [])
        d = workdir(self)
        code, out, err = run(["save", write_draft(d, GOOD), "--dir", d, "--tz", TZ])
        self.assertEqual(code, 0, err)
        with io.open(os.path.join(d, "insights.json"), encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(list(saved), ["insights", "goals", "written_by"])
        self.assertEqual(saved["written_by"], "claude")
        g = saved["goals"][0]
        self.assertEqual(list(g), ["goal", "from", "to", "chats", "last", "next_step"])
        self.assertEqual(g["to"], 100)
        self.assertGreaterEqual(g["chats"], 30)
        self.assertEqual(g["last"], "2026-12-10")
        code, out, _ = run(["show", "--dir", d])
        self.assertIn("Launch my candle shop", out)

    def test_no_goals_is_fine(self):
        draft = copy.deepcopy(GOOD)
        draft["goals"] = []
        self.assertEqual(ins.validate(draft), [])

    def test_needs_exactly_three_short_insights(self):
        bad = copy.deepcopy(GOOD)
        bad["insights"] = bad["insights"][:2]
        self.assertTrue(any("exactly 3" in e for e in ins.validate(bad)))
        bad = copy.deepcopy(GOOD)
        bad["insights"][1] = "y" * 91
        self.assertTrue(any("max 90" in e for e in ins.validate(bad)))

    def test_goal_rules(self):
        bad = copy.deepcopy(GOOD)
        bad["goals"] = [dict(GOOD["goals"][0]) for _ in range(4)]
        self.assertTrue(any("0-3" in e for e in ins.validate(bad)))
        bad = copy.deepcopy(GOOD)
        bad["goals"][0]["to"] = 90
        self.assertTrue(any("to must be 100" in e for e in ins.validate(bad)))
        bad = copy.deepcopy(GOOD)
        bad["goals"][0]["from"] = 100
        self.assertTrue(any("0-95" in e for e in ins.validate(bad)))
        bad = copy.deepcopy(GOOD)
        bad["goals"][0]["next_step"] = ""
        self.assertTrue(any("next_step" in e for e in ins.validate(bad)))

    def test_refuses_advice_words(self):
        bad = copy.deepcopy(GOOD)
        bad["insights"][0] = "Ask your doctor about medication for focus."
        self.assertTrue(any("advice" in e for e in ins.validate(bad)))

    def test_cli_failure_writes_nothing(self):
        d = workdir(self)
        bad = copy.deepcopy(GOOD)
        bad["insights"] = []
        code, _, err = run(["save", write_draft(d, bad), "--dir", d, "--tz", TZ])
        self.assertEqual(code, 1)
        self.assertIn("exactly 3", err)
        self.assertFalse(os.path.exists(os.path.join(d, "insights.json")))


class Cli(unittest.TestCase):
    def test_evidence_cli(self):
        d = workdir(self)
        code, out, err = run(["evidence", "--dir", d, "--tz", TZ, "--goal", "launch my candle shop",
                              "--goal", "speak Spanish"])
        self.assertEqual(code, 0, err)
        self.assertIn("GOAL: launch my candle shop", out)
        self.assertIn("stalled", out)
        code, out, _ = run(["evidence", "--dir", d, "--tz", TZ, "--goal", "launch my candle shop", "--json"])
        self.assertEqual(json.loads(out)[0]["terms"], ["candle", "shop"])

    def test_evidence_needs_a_goal(self):
        d = workdir(self)
        self.assertEqual(run(["evidence", "--dir", d, "--tz", TZ])[0], 1)
        many = []
        for g in ("a cat", "a dog", "a fox", "an owl"):
            many += ["--goal", g]
        self.assertEqual(run(["evidence", "--dir", d, "--tz", TZ] + many)[0], 1)

    def test_missing_chats_json(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, empty)
        for argv in (["evidence", "--goal", "x"], ["save", "x.json"], ["show"]):
            code, _, err = run(argv + ["--dir", empty])
            self.assertEqual(code, 2, argv)
            self.assertIn("Run /wrapped-import first", err)

    def test_show_before_save(self):
        d = workdir(self)
        self.assertEqual(run(["show", "--dir", d])[0], 2)



class PastedJunk(unittest.TestCase):
    def test_paths_and_file_names_are_not_terms(self):
        self.assertEqual(ins.terms("look at /Users/someone/Downloads/main.png and @\"zip/tree.md\" ok"), ["look"])
        self.assertEqual(ins.terms("https://candle.example.com/shop clip.mp4 abc123 useEffect"), [])
        self.assertEqual(ins.terms("launch my candle shop"), ["candle", "shop"])

    def test_a_path_never_matches_a_goal(self):
        d = {"version": 1, "year": 2026, "chats": [
            {"id": "p-1", "source": "claude-code", "title": "Session", "project": None,
             "created": "2026-03-01T12:00:00Z", "updated": "2026-03-01T12:00:00Z",
             "messages": [{"role": "user", "at": "2026-03-01T12:00:00Z",
                           "text": "open /Users/someone/candle/shop/main.png and candle_shop.zip"}]}]}
        self.assertEqual(ins.goal_evidence(d, "launch my candle shop", ins.parse_tz("Z"))["chats"], 0)

if __name__ == "__main__":
    unittest.main()
