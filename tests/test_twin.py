import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _load import TZ, WRAPPED, load, workdir

tw = load("wrapped-twin", "twin")


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = tw.main(argv)
    return code, out.getvalue(), err.getvalue()


def doc():
    with io.open(os.path.join(WRAPPED, "chats.json"), encoding="utf-8") as fh:
        return json.load(fh)


KEYS = {a[0] for a in tw.ARCHETYPES}


class Archetypes(unittest.TestCase):
    def test_twelve_invented_archetypes(self):
        self.assertEqual(len(tw.ARCHETYPES), 12)
        self.assertEqual(len(KEYS), 12)
        names = [a[1] for a in tw.ARCHETYPES]
        for n in ("The Startup Founder", "The Night Novelist", "The Debugger", "The Student", "The Planner",
                  "The Perfectionist Editor", "The Researcher", "The Explorer", "The Coach", "The Marketer",
                  "The Tinkerer", "The Strategist"):
            self.assertIn(n, names)

    def test_targets_are_nine_values_in_range(self):
        for key, name, blurb, target in tw.ARCHETYPES:
            self.assertEqual(len(target), len(tw.FEATURES), key)
            self.assertTrue(all(0 <= v <= 1 for v in target), key)
            self.assertTrue(0 < len(blurb) <= 90, key)

    def test_every_feature_has_trait_words(self):
        for f in tw.FEATURES:
            self.assertIn(f, tw.TRAITS)
            self.assertIn(f, tw.REF)


class Match(unittest.TestCase):
    def test_identical_is_99_and_far_is_low(self):
        t = tw.ARCHETYPES[0][3]
        self.assertEqual(tw.match_score(t, t), 99)
        self.assertLess(tw.match_score([0.0] * 9, [1.0] * 9), 10)

    def test_match_falls_with_distance(self):
        t = [0.5] * 9
        self.assertGreater(tw.match_score([0.6] * 9, t), tw.match_score([0.8] * 9, t))
        self.assertEqual(tw.match_score([0.7] * 9, t), 88)  # d = 0.2

    def test_rank_is_sorted(self):
        feats, _ = tw.features(doc(), tw.parse_tz(TZ))
        ranked = tw.rank(feats)
        self.assertEqual(len(ranked), 12)
        scores = [r["match"] for r in ranked]
        self.assertEqual(scores, sorted(scores, reverse=True))


class Features(unittest.TestCase):
    def setUp(self):
        self.feats, self.phrases = tw.features(doc(), tw.parse_tz(TZ))

    def test_keys_in_order(self):
        self.assertEqual(list(self.feats), tw.FEATURES)

    def test_night_owl_year(self):
        self.assertGreater(self.feats["night_share"], 0.6)

    def test_short_prompts_and_lots_of_redo(self):
        self.assertLess(self.feats["avg_words"], 12)
        self.assertGreater(self.feats["rewrite_share"], 0.25)
        self.assertEqual(self.phrases.most_common(1)[0][0], "shorter")

    def test_shares_are_fractions(self):
        for f in tw.FEATURES:
            if f.endswith("_share") or f == "topic_breadth":
                self.assertTrue(0 <= self.feats[f] <= 1, f)
        self.assertGreater(self.feats["messages_per_chat"], 1)

    def test_only_your_messages_count(self):
        d = doc()
        before = tw.features(d, tw.parse_tz(TZ))[0]
        for c in d["chats"]:
            for m in c["messages"]:
                if m["role"] == "assistant":
                    m["text"] = "please thanks options rewrite? " * 20
        self.assertEqual(tw.features(d, tw.parse_tz(TZ))[0], before)

    def test_empty_year(self):
        feats, _ = tw.features({"year": 2026, "chats": []}, tw.parse_tz(TZ))
        self.assertEqual(feats["avg_words"], 0.0)


class Twin(unittest.TestCase):
    def setUp(self):
        self.res = tw.find_twin(doc(), tw.parse_tz(TZ))

    def test_twin_is_one_of_the_twelve(self):
        self.assertIn(self.res["twin"]["key"], KEYS)
        self.assertTrue(0 <= self.res["twin"]["match"] <= 99)
        self.assertIn(self.res["runner_up"]["key"], KEYS)
        self.assertNotEqual(self.res["twin"]["key"], self.res["runner_up"]["key"])
        self.assertGreaterEqual(self.res["twin"]["match"], self.res["runner_up"]["match"])

    def test_fixture_twin_is_the_founder(self):
        self.assertEqual(self.res["twin"]["name"], "The Startup Founder")
        self.assertGreaterEqual(self.res["twin"]["match"], 80)

    def test_shared_traits_in_plain_words(self):
        shared = self.res["shared"]
        self.assertEqual(len(shared), 3)
        self.assertIn("prompts late at night", shared)
        self.assertIn('says "make it shorter"', shared)

    def test_schema_keys(self):
        self.assertEqual(list(self.res), ["twin", "runner_up", "shared", "features"])
        self.assertEqual(list(self.res["twin"]), ["key", "name", "blurb", "match"])


class Cli(unittest.TestCase):
    def test_run_writes_twin_json(self):
        d = workdir(self)
        code, out, err = run(["run", "--dir", d, "--tz", TZ])
        self.assertEqual(code, 0, err)
        self.assertIn("The Startup Founder", out)
        self.assertIn("not a real person", out)
        with io.open(os.path.join(d, "twin.json"), encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["twin"]["key"], "founder")

    def test_run_json_and_show(self):
        d = workdir(self)
        code, out, _ = run(["run", "--dir", d, "--tz", TZ, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["twin"]["key"], "founder")
        code, out, _ = run(["show", "--dir", d])
        self.assertEqual(code, 0)
        self.assertIn("Runner-up", out)

    def test_list(self):
        code, out, _ = run(["list", "--json"])
        self.assertEqual(code, 0)
        table = json.loads(out)
        self.assertEqual(len(table), 12)
        self.assertEqual(set(table[0]["targets"]), set(tw.FEATURES))
        code, out, _ = run(["list"])
        self.assertIn("not real people", out)

    def test_missing_chats_json(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, empty)
        code, _, err = run(["run", "--dir", empty, "--tz", TZ])
        self.assertEqual(code, 2)
        self.assertIn("Run /wrapped-import first", err)

    def test_show_before_run(self):
        d = workdir(self)
        code, _, err = run(["show", "--dir", d])
        self.assertEqual(code, 2)

    def test_bad_tz(self):
        d = workdir(self)
        code, _, err = run(["run", "--dir", d, "--tz", "Mars"])
        self.assertEqual(code, 2)



class RealCode(unittest.TestCase):
    def test_pasted_paths_are_not_code(self):
        for text in ("Use /Users/someone/site/index.html and ~/proj/app.json please",
                     "@\"src/components/Header.tsx\" looks off, make it bigger",
                     "Here is the clip https://example.com/api/v1/render.mp4",
                     "Make the hero image bigger."):
            self.assertFalse(tw.is_code(text), text)

    def test_real_code_is_code(self):
        for text in ("```\nprint('hi')\n```", "useEffect(() => setCount(count + 1))",
                     "Why does this python loop take so long?", "TypeError: x is not a function",
                     "change `const x = 1;` please"):
            self.assertTrue(tw.is_code(text), text)

    def test_claude_code_source_alone_is_not_code(self):
        d = {"year": 2026, "chats": [{"id": "x", "source": "claude-code", "title": "Edit",
                                      "messages": [{"role": "user", "at": "2026-05-01T12:00:00Z",
                                                    "text": "Make the title card bigger."}]}]}
        self.assertEqual(tw.features(d, tw.parse_tz("Z"))[0]["code_share"], 0.0)

if __name__ == "__main__":
    unittest.main()
