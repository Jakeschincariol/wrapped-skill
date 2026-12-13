import contextlib
import copy
import io
import json
import os
import unittest

from _load import TZ, WRAPPED, load, workdir

topics = load("wrapped-topics", "topics")


def fixture():
    with open(os.path.join(WRAPPED, "chats.json"), encoding="utf-8") as fh:
        return json.load(fh)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = topics.main(argv)
    return code, out.getvalue(), err.getvalue()


def titles_of(doc, ids):
    ids = set(ids)
    return set(c["title"] for c in doc["chats"] if c["id"] in ids)


class TopTopics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = fixture()
        cls.r = topics.compute(cls.doc, topics.parse_tz(TZ))
        cls.t = cls.r["topics"]

    def test_five_topics_named_by_terms(self):
        self.assertEqual(len(self.t), 5)
        self.assertEqual([t["rank"] for t in self.t], [1, 2, 3, 4, 5])
        self.assertEqual(self.r["named_by"], "terms")
        self.assertEqual(self.r["year"], 2026)

    def test_the_top_topic_is_the_candle_business(self):
        top = self.t[0]
        self.assertEqual(top["name"], "Candle shop")
        self.assertEqual(top["terms"][:2], ["candle", "shop"])
        self.assertEqual(top["chats"], 32)
        self.assertIn("Candle shop pricing", titles_of(self.doc, top["chat_ids"]))
        self.assertIn("Candle site product page", titles_of(self.doc, top["chat_ids"]))  # Claude Code too

    def test_the_five_are_candle_coding_japan_fitness_scripts(self):
        self.assertEqual([t["name"] for t in self.t], ["Candle shop", "Coding", "Japan and kyoto", "Fitness", "Video content"])
        self.assertEqual([t["chats"] for t in self.t], [32, 24, 5, 16, 13])
        self.assertIn("python", self.t[1]["terms"])
        self.assertIn("japan", self.t[2]["terms"])
        self.assertIn("protein", self.t[3]["terms"])
        self.assertIn("reel", self.t[4]["terms"])

    def test_groups_hold_the_right_chats(self):
        self.assertEqual(titles_of(self.doc, self.t[2]["chat_ids"]),
                         {"Plan my Japan trip", "Tokyo food spots", "Kyoto in two days", "Japan rail pass worth it",
                          "Packing list for Japan"})
        self.assertEqual(titles_of(self.doc, self.t[3]["chat_ids"]),
                         {"Weekly workout plan", "High protein meal plan", "Squat form check",
                          "Meal prep for the week", "Half marathon training", "Protein on a budget"})
        coding = titles_of(self.doc, self.t[1]["chat_ids"])
        self.assertIn("Fix React useEffect loop", coding)
        self.assertIn("Write a SQL query for orders", coding)
        self.assertNotIn("Budget app database", coding)

    def test_ranked_by_your_messages(self):
        mine = [t["your_messages"] for t in self.t]
        self.assertEqual(mine, sorted(mine, reverse=True))
        self.assertEqual(mine[0], 99)
        self.assertEqual(self.t[2]["your_messages"], 75)   # the 118-message trip plan lifts Japan to third

    def test_other_chats_and_share(self):
        self.assertEqual(self.r["other_chats"], 112 - sum(t["chats"] for t in self.t))
        self.assertEqual(self.r["other_chats"], 22)
        self.assertEqual(self.t[0]["share"], 28.6)
        for t in self.t:
            self.assertEqual(t["share"], round(100.0 * t["chats"] / 112, 1))

    def test_quiet_projects_are_not_top_topics(self):
        everything = set()
        for t in self.t:
            everything |= titles_of(self.doc, t["chat_ids"])
        for title in ("Budget app idea", "Learn Spanish plan", "Spanish vocabulary"):
            self.assertNotIn(title, everything)

    def test_examples_and_ids(self):
        seen = set()
        for t in self.t:
            self.assertLessEqual(len(t["examples"]), 3)
            self.assertGreaterEqual(len(t["examples"]), 1)
            self.assertTrue(set(t["examples"]) <= titles_of(self.doc, t["chat_ids"]))
            self.assertEqual(len(t["chat_ids"]), t["chats"])
            self.assertFalse(seen & set(t["chat_ids"]), "a chat is in two topics")
            seen |= set(t["chat_ids"])
            self.assertTrue(1 <= len(t["terms"]) <= 5)
            self.assertFalse(any(w.startswith("#") for w in t["terms"]))

    def test_keys(self):
        self.assertEqual(list(self.r), ["year", "topics", "named_by", "other_chats"])
        for k in ("rank", "name", "terms", "chats", "share", "examples", "chat_ids"):
            self.assertIn(k, self.t[0])

    def test_deterministic(self):
        self.assertEqual(topics.compute(fixture(), topics.parse_tz(TZ)), self.r)


class OnlyYourWordsInTheYear(unittest.TestCase):
    def test_claude_replies_do_not_change_topics(self):
        doc = fixture()
        base = topics.compute(doc, topics.parse_tz(TZ))
        doc = copy.deepcopy(doc)
        for c in doc["chats"]:
            for m in c["messages"]:
                if m["role"] == "assistant":
                    m["text"] = "zebra giraffe zebra " + m["text"]
        self.assertEqual(topics.compute(doc, topics.parse_tz(TZ)), base)

    def test_last_years_chats_stay_out(self):
        doc = fixture()
        base = topics.compute(doc, topics.parse_tz(TZ))
        doc = copy.deepcopy(doc)
        for i in range(4):
            doc["chats"].insert(0, {"id": "old-%d" % i, "title": "Gift ideas 2025", "messages": [
                {"role": "user", "at": "2025-12-1%dT01:00:00Z" % i, "text": "Gift ideas for my dad?"}]})
        r = topics.compute(doc, topics.parse_tz(TZ))
        self.assertEqual(r, base)

    def test_new_year_plans_is_counted_by_its_january_message(self):
        doc = fixture()
        ny = [c for c in doc["chats"] if c["title"] == "New year plans"][0]
        chats = topics.year_chats(dict(doc, chats=[ny]), topics.parse_tz(TZ))
        self.assertEqual(len(chats), 1)
        self.assertEqual(chats[0]["mine"], 1)
        self.assertIn("spanish", chats[0]["w"])        # from the Jan 2 message
        self.assertNotIn("goal", chats[0]["w"])        # the Dec 30 message is 2025


class Words(unittest.TestCase):
    def test_stopwords_and_filler_are_dropped(self):
        self.assertEqual(topics.tokens("Can you please make this shorter? Thanks! Give me 3 options."), [])
        self.assertEqual(topics.tokens("Help me write the candle descriptions"), ["candle", "description"])

    def test_plurals_fold(self):
        self.assertEqual(topics.stem("candles"), "candle")
        self.assertEqual(topics.stem("categories"), "category")
        self.assertEqual(topics.stem("class"), "class")
        self.assertEqual(topics.stem("business"), "business")

    def test_families(self):
        self.assertEqual(topics.family_words({"python", "react"}), {"#code"})
        self.assertEqual(topics.family_words({"squat", "trip"}), {"#fitness", "#travel"})
        self.assertEqual(topics.family_words({"candle"}), set())

    def test_top_option_and_tiny_years(self):
        self.assertEqual(len(topics.compute(fixture(), topics.parse_tz(TZ), top=3)["topics"]), 3)
        r = topics.compute({"year": 2026, "chats": []})
        self.assertEqual(r["topics"], [])
        self.assertEqual(r["other_chats"], 0)


class Cleaning(unittest.TestCase):
    NOISY = ('Look at @"/Users/someone/Downloads/Screen Recording 7.mp4" and ~/Downloads/clip.mp4, '
             "C:\\Users\\x\\notes.txt, https://example.com/a/b?c=1 and www.example.org/page, "
             "id 4E318641-311D-46BD-91B6-A6F2A20D3AB0, a6f2a20d3ab0, deadbeefcafe, "
             "`npm run dev`\n```python\nimport os\nprint(os.listdir())\n```\n"
             "supercalifragilisticexpialidocious v2 [file: japan-flights.pdf]")

    def test_paths_links_ids_and_code_leave_no_words(self):
        self.assertEqual(topics.tokens(self.NOISY), [])

    def test_real_words_survive_next_to_noise(self):
        words = topics.tokens(self.NOISY + " The candle shop hero needs a split-screen video.")
        self.assertEqual(words, ["candle", "shop", "hero", "split", "screen", "video"])

    def test_no_digits_hex_or_long_tokens(self):
        for w in topics.tokens("abc123 2026 ffffffff0 a1b2c3d4e5 " + "x" * 25 + " budget"):
            self.assertEqual(w, "budget")

    def test_pasted_paths_do_not_make_a_topic(self):
        doc = fixture()
        doc = copy.deepcopy(doc)
        for i, c in enumerate(doc["chats"][:40]):
            for m in c["messages"]:
                if m["role"] == "user":
                    m["text"] += ' @"/Users/someone/Downloads/Screenshot %d.png" ~/Downloads/take-%d.mp4' % (i, i)
        r = topics.compute(doc, topics.parse_tz(TZ))
        terms = set(w for t in r["topics"] for w in t["terms"])
        for noise in ("download", "screenshot", "png", "mp4", "user", "someone", "take"):
            self.assertNotIn(noise, terms)
        self.assertEqual(r["topics"][0]["name"], "Candle shop")


class Naming(unittest.TestCase):
    def test_names_are_unique(self):
        r = topics.compute(fixture(), topics.parse_tz(TZ), top=12)
        names = [t["name"].lower() for t in r["topics"]]
        self.assertEqual(len(names), len(set(names)))

    def test_a_taken_label_falls_back_to_terms(self):
        chats = [{"title_words": ["python", "help"]}, {"title_words": ["react", "bug"]}]
        terms = ["error", "python", "react"]
        self.assertEqual(topics.label(terms, [0, 1], chats), "Coding")
        self.assertEqual(topics.label(terms, [0, 1], chats, ["Coding"]), "Error and python")
        self.assertEqual(topics.label(terms, [0, 1], chats, ["coding", "Error and python"]),
                         "Error, python and react")
        last = topics.label(terms, [0, 1], chats, ["Coding", "Error and python", "Error, python and react"])
        self.assertEqual(last, "Error, python and react (2)")

    def test_family_label_needs_two_of_the_top_three_terms(self):
        chats = [{"title_words": []}, {"title_words": []}]
        # one code word in the top three is not enough to call it Coding
        self.assertEqual(topics.label(["brand", "site", "api"], [0, 1], chats), "Brand and site")
        self.assertEqual(topics.term_family(["brand", "site", "api"]), None)
        self.assertEqual(topics.term_family(["reel", "video", "edit"]), "video")

    def test_rename_sets_named_by_claude(self):
        r = topics.compute(fixture(), topics.parse_tz(TZ))
        r = topics.rename(r, 1, "  My side   business ")
        self.assertEqual(r["topics"][0]["name"], "My side business")
        self.assertEqual(r["named_by"], "claude")

    def test_rename_rejects_bad_input(self):
        r = topics.compute(fixture(), topics.parse_tz(TZ))
        with self.assertRaises(topics.WrappedError):
            topics.rename(r, 6, "Nope")
        with self.assertRaises(topics.WrappedError):
            topics.rename(r, 1, "   ")
        with self.assertRaises(topics.WrappedError):
            topics.rename(r, 1, "x" * 41)


class Cli(unittest.TestCase):
    def test_run_name_show(self):
        d = workdir(self)
        code, out, _ = run(["run", "--dir", d, "--tz", TZ])
        self.assertEqual(code, 0)
        self.assertIn("1. Candle shop", out)
        self.assertTrue(os.path.isfile(os.path.join(d, "topics.json")))
        code, out, _ = run(["name", "1", "My side business", "--dir", d])
        self.assertEqual(code, 0)
        with open(os.path.join(d, "topics.json"), encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["topics"][0]["name"], "My side business")
        self.assertEqual(saved["named_by"], "claude")
        self.assertEqual(saved["topics"][0]["terms"][0], "candle")
        code, out, _ = run(["show", "--dir", d])
        self.assertEqual(code, 0)
        self.assertIn("My side business", out)
        self.assertIn("named by claude", out)

    def test_name_bad_rank_exits_2(self):
        d = workdir(self)
        run(["run", "--dir", d, "--tz", TZ])
        code, _, err = run(["name", "9", "Nope", "--dir", d])
        self.assertEqual(code, 2)
        self.assertIn("No topic ranked 9", err)

    def test_missing_chats_json(self):
        code, _, err = run(["run", "--dir", os.path.join(workdir(self), "nope"), "--tz", TZ])
        self.assertEqual(code, 2)
        self.assertIn("Run /wrapped-import first (no wrapped/chats.json).", err)

    def test_show_before_run(self):
        code, _, err = run(["show", "--dir", workdir(self)])
        self.assertEqual(code, 2)
        self.assertIn("topics.py run", err)


if __name__ == "__main__":
    unittest.main()
