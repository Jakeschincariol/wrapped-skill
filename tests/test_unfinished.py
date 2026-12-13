import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _load import TZ, WRAPPED, load, workdir

uf = load("wrapped-unfinished", "unfinished")


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = uf.main(argv)
    return code, out.getvalue(), err.getvalue()


def doc():
    with io.open(os.path.join(WRAPPED, "chats.json"), encoding="utf-8") as fh:
        return json.load(fh)


def by_name(res):
    return {p["name"].lower(): p for p in res["projects"]}


class Projects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = uf.find_projects(doc(), uf.parse_tz(TZ))

    def test_exactly_budget_app_and_spanish(self):
        self.assertEqual(self.res["count"], 2)
        names = sorted(p["name"].lower() for p in self.res["projects"])
        self.assertTrue(names[0].startswith("budget app"), names)
        self.assertIn("spanish", names[1])

    def test_not_flagged(self):
        blob = json.dumps(self.res).lower()
        for word in ("candle", "react", "python", "workout", "protein", "japan", "kyoto", "marathon"):
            self.assertNotIn(word, blob, word)

    def test_budget_app_dates_and_chats(self):
        p = [p for p in self.res["projects"] if p["name"].lower().startswith("budget")][0]
        self.assertEqual(p["first"], "2026-01-06")
        self.assertEqual(p["last"], "2026-02-02")
        self.assertEqual(p["chats"], 6)
        self.assertEqual(p["status"], "quiet since Feb 2")
        self.assertTrue(all(t.startswith("Budget app") for t in p["titles"]))
        self.assertIn("budget", p["terms"])
        self.assertEqual(len(p["chat_ids"]), 6)

    def test_spanish_dates(self):
        p = [p for p in self.res["projects"] if "spanish" in p["name"].lower()][0]
        self.assertEqual(p["last"], "2026-02-14")
        self.assertEqual(p["status"], "quiet since Feb 14")
        self.assertIn("Learn Spanish plan", p["titles"])
        self.assertGreaterEqual(p["chats"], 4)

    def test_done_is_an_estimate_under_100(self):
        for p in self.res["projects"]:
            self.assertTrue(0 <= p["done"] <= 95)

    def test_schema(self):
        self.assertEqual(list(self.res), ["year", "count", "projects", "named_by", "as_of"])
        self.assertEqual(self.res["year"], 2026)
        self.assertEqual(self.res["named_by"], "terms")
        self.assertEqual(self.res["as_of"], "2026-12-10")
        self.assertEqual(list(self.res["projects"][0]),
                         ["name", "first", "last", "chats", "done", "status", "terms", "chat_ids", "titles"])

    def test_sorted_by_start(self):
        firsts = [p["first"] for p in self.res["projects"]]
        self.assertEqual(firsts, sorted(firsts))


class Rules(unittest.TestCase):
    def test_done_estimate_bounds(self):
        self.assertEqual(uf.done_estimate(6, 3, 0), 40)
        self.assertEqual(uf.done_estimate(100, 0, 100), 90)
        self.assertLessEqual(uf.done_estimate(100, 1, 1000), 95)
        self.assertGreater(uf.done_estimate(4, 2, 2), uf.done_estimate(4, 2, 0))

    def test_build_me_is_not_start_language(self):
        self.assertIsNone(uf.START_RE.search("Build me a 4 day workout plan."))
        self.assertIsNotNone(uf.START_RE.search("I want to build a budget app."))
        self.assertIsNotNone(uf.START_RE.search("I'm going to learn Spanish this year."))
        self.assertIsNotNone(uf.START_RE.search("Let's start with the data model."))
        self.assertIsNone(uf.START_RE.search("Write a SQL query that sums orders by month."))

    def test_longer_quiet_window_finds_less(self):
        res = uf.find_projects(doc(), uf.parse_tz(TZ), quiet_days=320)
        self.assertEqual(res["count"], 0)

    def test_min_chats(self):
        res = uf.find_projects(doc(), uf.parse_tz(TZ), min_chats=6)
        self.assertEqual([p["name"] for p in res["projects"]], ["Budget app"])

    def test_empty_year(self):
        res = uf.find_projects({"year": 2026, "chats": []}, uf.parse_tz(TZ))
        self.assertEqual(res["count"], 0)

    def test_only_your_messages_count(self):
        d = doc()
        for c in d["chats"]:
            for m in c["messages"]:
                if m["role"] == "assistant":
                    m["text"] = "I want to build a rocket. Let's start the rocket today."
        res = uf.find_projects(d, uf.parse_tz(TZ))
        self.assertNotIn("rocket", json.dumps(res).lower())
        self.assertEqual(res["count"], 2)


class Cli(unittest.TestCase):
    def test_run_writes_file(self):
        d = workdir(self)
        code, out, err = run(["run", "--dir", d, "--tz", TZ])
        self.assertEqual(code, 0, err)
        self.assertIn("Budget app", out)
        self.assertTrue(os.path.isfile(os.path.join(d, "unfinished.json")))
        self.assertFalse(os.path.exists(os.path.join(WRAPPED, "unfinished.json")))

    def test_set_name_and_done(self):
        d = workdir(self)
        run(["run", "--dir", d, "--tz", TZ])
        code, out, err = run(["set", "1", "--dir", d, "--name", "Spanish lessons", "--done", "20"])
        self.assertEqual(code, 0, err)
        with io.open(os.path.join(d, "unfinished.json"), encoding="utf-8") as fh:
            res = json.load(fh)
        self.assertEqual(res["projects"][0]["name"], "Spanish lessons")
        self.assertEqual(res["projects"][0]["done"], 20)
        self.assertEqual(res["named_by"], "claude")

    def test_set_refuses_100_and_bad_index(self):
        d = workdir(self)
        run(["run", "--dir", d, "--tz", TZ])
        self.assertEqual(run(["set", "1", "--dir", d, "--done", "100"])[0], 1)
        self.assertEqual(run(["set", "9", "--dir", d, "--done", "10"])[0], 1)
        self.assertEqual(run(["set", "1", "--dir", d])[0], 1)

    def test_show(self):
        d = workdir(self)
        self.assertEqual(run(["show", "--dir", d])[0], 2)
        run(["run", "--dir", d, "--tz", TZ])
        code, out, _ = run(["show", "--dir", d, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["count"], 2)

    def test_missing_chats_json(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, empty)
        for argv in (["run", "--dir", empty], ["show", "--dir", empty], ["set", "1", "--dir", empty, "--done", "5"]):
            code, _, err = run(argv)
            self.assertEqual(code, 2)
            self.assertIn("Run /wrapped-import first", err)



FILLER = [("Dinner idea %s" % w, "2026-%02d-15" % m, ["What can I cook with %s tonight?" % w])
          for m, w in zip(range(3, 12), ("rice", "eggs", "beans", "pasta", "tofu", "kale", "leeks", "squash", "corn"))]


def synthetic(chats):
    """A small chats.json: [(title, "YYYY-MM-DD", [your messages])] at 23:00 UTC, plus unrelated filler chats."""
    chats = list(chats) + FILLER
    out = []
    for n, (title, day, lines) in enumerate(chats):
        msgs = [{"role": "user", "at": "%sT23:%02d:00Z" % (day, i), "text": t} for i, t in enumerate(lines)]
        out.append({"id": "s-%d" % n, "source": "claude-code", "title": title, "project": None,
                    "created": msgs[0]["at"], "updated": msgs[-1]["at"], "messages": msgs})
    return {"version": 1, "year": 2026, "chats": out}


PASTED = [
    "I want to build this, here: /Users/someone/Downloads/main.png and ~/proj/zip/tree.zip",
    "Let's start with @\"Description.md\" and https://example.com/main/png/zip",
    "build it from C:\\work\\main\\tree.png and `main.zip` and description.txt",
    "```\nconst main = require('./tree');\nzip(main)\n```\nI'm going to launch 3f9a2b7c1d4e5f60 now",
]


class PastedJunk(unittest.TestCase):
    def test_pasted_paths_make_no_project(self):
        chats = [("Session %d" % i, "2026-0%d-1%d" % (1 + i % 3, i), [PASTED[i % 4], PASTED[(i + 1) % 4]])
                 for i in range(8)]
        chats.append(("Something else", "2026-12-10", ["Write a caption for my reel."]))
        res = uf.find_projects(synthetic(chats), uf.parse_tz("Z"))
        self.assertEqual(res["projects"], [])

    def test_pasted_paths_even_in_titles(self):
        chats = [("/Users/someone/Downloads/main.png", "2026-01-1%d" % i, [PASTED[i % 4]]) for i in range(5)]
        chats.append(("Something else", "2026-12-10", ["Write a caption for my reel."]))
        self.assertEqual(uf.find_projects(synthetic(chats), uf.parse_tz("Z"))["count"], 0)

    def test_clean_text_and_real_words(self):
        t = uf.clean_text("see /Users/a/b.png, ~/x/y, @\"notes.md\", https://a.b/c, clip.mp4 and `x()` ok")
        for junk in ("Users", "png", "notes", "mp4", "https"):
            self.assertNotIn(junk, t)
        self.assertIn("see", t)
        self.assertEqual(uf.terms_of("useEffect abc123 deadbeefcafe my_var supercalifragilisticexpialidocious budget"),
                         ["budget"])

    def test_title_pair_names_the_project(self):
        chats = [("Moonlit Bakery site plan", "2026-02-01", ["I want to build the Moonlit Bakery website."]),
                 ("Moonlit Bakery menu", "2026-02-05", ["Moonlit Bakery menu prices for the croissants?"]),
                 ("Moonlit Bakery logo", "2026-02-09", ["Ideas for the Moonlit Bakery logo, warm colours."]),
                 ("Something else", "2026-12-10", ["Write a caption for my reel."])]
        res = uf.find_projects(synthetic(chats), uf.parse_tz("Z"))
        self.assertEqual([p["name"] for p in res["projects"]], ["Moonlit Bakery"])

    def test_untitled_words_are_not_projects(self):
        chats = [("Colours for the hallway", "2026-02-01", ["I want to build the zorblax engine."]),
                 ("Sunday errands", "2026-02-05", ["The zorblax engine is slow."]),
                 ("Something else", "2026-12-10", ["Write a caption for my reel."])]
        self.assertEqual(uf.find_projects(synthetic(chats), uf.parse_tz("Z"))["count"], 0)

if __name__ == "__main__":
    unittest.main()
