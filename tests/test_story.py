"""wrapped-story: build the Wrapped story HTML from the hand-written sample outputs in tests/fixtures/story."""

import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest

from _load import FIX, load

story = load("wrapped-story", "story")
STORY = os.path.join(FIX, "story")
ALL = ["intro", "numbers", "topics", "clock", "twin", "archive", "unfinished", "personality", "habits",
       "blind-spots", "question", "insights", "goals", "outro"]


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = story.main(argv)
    return code, out.getvalue(), err.getvalue()


class StoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="wrapped-story-")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.dir = os.path.join(tmp, "wrapped")
        shutil.copytree(STORY, self.dir)

    def build(self, *extra):
        code, out, err = run(["build", "--dir", self.dir, "--json"] + list(extra))
        self.assertEqual(code, 0, err)
        res = json.loads(out)
        with io.open(res["out"], encoding="utf-8") as fh:
            return res, fh.read()

    def edit(self, name, fn):
        path = os.path.join(self.dir, name)
        with io.open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        fn(doc)
        with io.open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    # ---------------------------------------------------------------- build

    def test_build_writes_year_file_with_every_slide_in_order(self):
        res, page = self.build()
        self.assertEqual(res["out"], os.path.join(self.dir, "wrapped-2026.html"))
        self.assertEqual(res["slides"], ALL)
        self.assertEqual(res["skipped"], [])
        found = re.findall(r'data-slide="([a-z-]+)"', page)
        self.assertEqual(found, ALL)
        self.assertEqual(page.count('<div class="seg">'), 14)

    def test_topics_ranked_by_messages_show_messages(self):
        def add(doc):
            for k, t in enumerate(doc["topics"]):
                t["your_messages"] = 1000 - 100 * k
        self.edit("topics.json", add)
        _, page = self.build()
        self.assertIn("1,000 messages · ", page)
        self.assertIn("600 messages · ", page)

    def test_numbers_from_the_synthetic_year(self):
        _, page = self.build()
        self.assertIn('data-to="112"', page)            # chats
        self.assertIn("2,508", page)                     # words typed
        self.assertIn('data-to="116"', page)             # days active
        self.assertIn("Candle side business", page)
        self.assertIn("11:47", page)
        self.assertIn("Night Owl", page)
        self.assertIn("The Midnight Builder", page)
        self.assertIn("Can you make this shorter?", page)
        self.assertIn('data-to="87"', page)              # asked 87 times
        self.assertIn("The Startup Founder", page)
        self.assertIn("Budget app", page)
        self.assertIn("Launch my candle shop", page)

    def test_topics_ranked_one_to_five(self):
        _, page = self.build()
        block = page.split('data-slide="topics"')[1].split("</section>")[0]
        names = re.findall(r'<div class="tn">([^<]+)</div>', block)
        self.assertEqual(names, ["Candle side business", "Coding", "Fitness", "Video scripts", "Japan trip"])

    def test_clock_has_24_bars_with_the_peak_highlighted(self):
        _, page = self.build()
        block = page.split('data-slide="clock"')[1].split("</section>")[0]
        bars = re.findall(r'<i class="(pk|)" style="height:', block)
        self.assertEqual(len(bars), 24)
        self.assertEqual(bars.index("pk"), 23)
        self.assertEqual(bars.count("pk"), 1)

    def test_unfinished_and_goals_are_progress_bars(self):
        _, page = self.build()
        self.assertIn('<div class="pbar"><i style="width:30%"></i></div>', page)
        self.assertIn('<div class="pbar"><i style="width:20%"></i></div>', page)
        self.assertIn('<div class="pbar goal"><i style="width:62%"></i></div>', page)

    def test_outro_recap_and_footer(self):
        _, page = self.build()
        block = page.split('data-slide="outro"')[1].split("</section>")[0]
        self.assertIn("112 chats.", block)
        self.assertIn("116 days.", block)
        self.assertIn("Made with the Wrapped skill · github.com/Jakeschincariol/wrapped-skill", block)
        self.assertIn("data-restart", block)

    def test_story_mechanics_are_in_the_page(self):
        _, page = self.build("--seconds", "7")
        self.assertIn("ArrowRight", page)
        self.assertIn("ArrowLeft", page)
        self.assertIn("pointerup", page)
        self.assertIn("prefers-reduced-motion", page)
        self.assertIn("slide", page)
        data = json.loads(re.search(r'<script type="application/json" id="wrapped-data">(.*?)</script>',
                                    page, re.S).group(1))
        self.assertEqual(data["seconds"], 7.0)
        self.assertEqual([s["key"] for s in data["slides"]], ALL)

    def test_custom_out_path(self):
        out = os.path.join(os.path.dirname(self.dir), "elsewhere", "mine.html")
        res, _ = self.build("--out", out)
        self.assertEqual(res["out"], out)
        self.assertTrue(os.path.isfile(out))

    # ---------------------------------------------------------------- missing data

    def test_missing_json_skips_its_slides(self):
        os.remove(os.path.join(self.dir, "clock.json"))
        os.remove(os.path.join(self.dir, "personality.json"))
        res, page = self.build()
        for gone in ("clock", "personality", "habits", "blind-spots", "question"):
            self.assertNotIn(gone, res["slides"])
            self.assertNotIn('data-slide="%s"' % gone, page)
        self.assertEqual(len(res["slides"]), 9)
        self.assertIn("clock", [s["slide"] for s in res["skipped"]])

    def test_empty_goals_skip_only_the_goals_slide(self):
        self.edit("insights.json", lambda d: d.update(goals=[]))
        res, _ = self.build()
        self.assertIn("insights", res["slides"])
        self.assertNotIn("goals", res["slides"])

    def test_missing_optional_keys_are_tolerated(self):
        self.edit("clock.json", lambda d: [d.pop(k) for k in ("by_hour", "latest", "night", "type")])
        self.edit("archive.json", lambda d: [d["longest"].pop(k) for k in ("title", "active_minutes", "words")])
        self.edit("twin.json", lambda d: [d.pop(k) for k in ("runner_up", "shared")])
        res, page = self.build()
        self.assertEqual(res["slides"], ALL)
        self.assertIn("A chat in March", page)

    def test_no_data_at_all_exits_2(self):
        empty = tempfile.mkdtemp(prefix="wrapped-empty-")
        self.addCleanup(shutil.rmtree, empty, True)
        code, _, err = run(["build", "--dir", empty])
        self.assertEqual(code, 2)
        self.assertIn("Run /wrapped-import first", err)
        code, _, err = run(["slides", "--dir", empty])
        self.assertEqual(code, 2)

    def test_chats_json_alone_builds_intro_and_outro(self):
        only = tempfile.mkdtemp(prefix="wrapped-chats-")
        self.addCleanup(shutil.rmtree, only, True)
        shutil.copy(os.path.join(FIX, "wrapped", "chats.json"), only)
        code, out, err = run(["build", "--dir", only, "--json"])
        self.assertEqual(code, 0, err)
        res = json.loads(out)
        self.assertEqual(res["slides"], ["intro", "outro"])
        with io.open(res["out"], encoding="utf-8") as fh:
            self.assertIn("112 chats.", fh.read())

    def test_slides_lists_ready_and_missing_with_the_skill(self):
        os.remove(os.path.join(self.dir, "twin.json"))
        code, out, _ = run(["slides", "--dir", self.dir, "--json"])
        self.assertEqual(code, 0)
        rows = dict((r["slide"], r) for r in json.loads(out))
        self.assertEqual(rows["twin"]["status"], "missing")
        self.assertEqual(rows["twin"]["skill"], "/wrapped-twin")
        self.assertEqual(rows["numbers"]["status"], "ready")
        code, out, _ = run(["slides", "--dir", self.dir])
        self.assertIn("13 of 14 slides ready", out)
        self.assertIn("run /wrapped-twin", out)

    # ---------------------------------------------------------------- titles and escaping

    def test_titles_hidden_by_default(self):
        _, page = self.build()
        self.assertNotIn("Plan my Japan trip", page)
        self.assertNotIn("Morning routine ideas", page)
        self.assertNotIn("Budget app idea", page)
        self.assertIn("A chat in March", page)
        self.assertIn("a chat in January", page)
        # a title quoted inside Claude's free text is swapped too
        self.edit("personality.json", lambda d: d["habits"][2].update(evidence="Plan my Japan trip ran 9 nights."))
        _, page = self.build()
        self.assertNotIn("Plan my Japan trip", page)
        self.assertIn("a chat in March ran 9 nights.", page)

    def test_show_titles(self):
        res, page = self.build("--show-titles")
        self.assertTrue(res["show_titles"])
        self.assertIn("Plan my Japan trip", page)
        self.assertIn("Morning routine ideas", page)
        self.assertIn("Candle shop pricing", page)

    def test_hostile_titles_are_escaped(self):
        evil = "<script>alert(1)</script></script>"
        self.edit("archive.json", lambda d: d["longest"].update(title=evil))
        self.edit("topics.json", lambda d: d["topics"][0].update(name=evil))
        self.edit("personality.json", lambda d: d.update(type="</script><script>alert(2)</script>"))
        _, page = self.build("--show-titles")
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertEqual(page.count("</script>"), 2)     # the JSON block and the main script, nothing else
        data = re.search(r'<script type="application/json" id="wrapped-data">(.*?)</script>', page, re.S).group(1)
        self.assertNotIn("<", data)
        self.assertEqual(json.loads(data)["type"], "</script><script>alert(2)</script>")

    def test_nothing_loads_from_the_network(self):
        _, page = self.build("--show-titles")
        self.assertIsNone(re.search(r"https?://", page))
        self.assertIsNone(re.search(r"""(?:src|href)\s*=\s*["']?(?:https?:)?//""", page, re.I))
        self.assertNotIn("@import", page)
        self.assertNotIn("url(", page)
        self.assertNotIn("<link", page)
        self.assertNotIn("<img", page)
        self.assertNotIn("fetch(", page)
        self.assertNotIn("XMLHttpRequest", page)

    def test_no_spotify_green_or_emoji(self):
        _, page = self.build()
        low = page.lower()
        for green in ("#1db954", "#1ed760", "spotify"):
            self.assertNotIn(green, low)
        self.assertIsNone(re.search(u"[\U0001F300-\U0001FAFF☀-➿]", page))
        for color in ("#D97757", "#F5F0E8", "#1F1E1D"):
            self.assertIn(color, page)

    def test_pure_helpers(self):
        self.assertEqual(story.a_chat_in("2026-03-14"), "a chat in March")
        self.assertEqual(story.a_chat_in(None), "one of your chats")
        self.assertEqual(story.short_date("2026-02-02"), "Feb 2")
        self.assertEqual(story.duration(242), "4 h 2 min")
        self.assertEqual(story.duration(45), "45 min")
        self.assertEqual(story.commas(16940), "16,940")
        self.assertNotIn("<", story.script_json({"t": "</script>"}))


if __name__ == "__main__":
    unittest.main()
