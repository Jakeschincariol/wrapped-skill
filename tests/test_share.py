"""wrapped-share: 1080x1920 SVG cards from tests/fixtures/story, and the privacy check."""

import contextlib
import glob
import io
import json
import os
import re
import shutil
import tempfile
import unittest
from xml.etree import ElementTree

from _load import FIX, load

share = load("wrapped-share", "share")
STORY = os.path.join(FIX, "story")
ALL = ["intro", "numbers", "topics", "clock", "twin", "archive", "unfinished", "personality", "habits",
       "blind-spots", "question", "insights", "goals", "outro"]


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = share.main(argv)
    return code, out.getvalue(), err.getvalue()


def words(svg):
    """The card's text, lines joined by spaces (long text wraps over several <text> lines)."""
    return " ".join(re.findall(r">([^<]+)</t(?:ext|span)>", svg))


def kinds(text):
    return [k for k, _ in share.scan_text(text)]


class CheckTest(unittest.TestCase):
    def test_email(self):
        self.assertEqual(kinds("write to jane.doe+shop@example.co.uk today"), ["email"])

    def test_phones(self):
        for s in ("call (555) 123-4567", "call 555-123-4567", "call 555.123.4567", "call +1 555 123 4567",
                  "ring +44 20 7946 0958"):
            self.assertEqual(kinds(s), ["phone"], s)

    def test_api_keys(self):
        for s in ("sk-ant-api03-abcdefghijklmnop", "sk-proj-abcdefghijklmnopqrstu", "ghp_" + "a1B2" * 9,
                  "AKIAIOSFODNN7EXAMPLE", "xoxb-1234567890-abcdefghij"):
            self.assertEqual(kinds("key: " + s), ["api key"], s)

    def test_more_token_shapes(self):
        # all fake values
        cases = [
            ("uuid", "id 550e8400-e29b-41d4-a716-446655440000 here"),
            ("hex token", "my key 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b"),
            ("hex token", "deadbeef0123456789abcdef"),
            ("jwt", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJlMTIz"),
            ("api key", "gho_" + "Ab1" * 10),
            ("api key", "github_pat_11ABCDEFG0123456789_abcdefghijk"),
            ("api key", "sk-proj-abcd1234efgh"),
            ("bearer token", "Authorization: Bearer abcDEF1234567890xyz"),
            ("api key", "xoxa-1234567890-abcdefghij"),
            ("api key", "xoxr-1234567890-abcdefghij"),
        ]
        for kind, text in cases:
            self.assertEqual(kinds(text), [kind], text)

    def test_value_after_key_secret_token_password(self):
        for text in ("api key: abc123xyz", "API_KEY=abcdefgh", "token: tk_live_42", "secret = s3cr3tvalue",
                     "my password is hunter2", "password: letmein", "The access key is QWERTY12345"):
            self.assertEqual(kinds(text), ["secret value"], text)
        for text in ("the secret is consistency", "the key: ship faster", "Your token budget is fine",
                     "password reset done"):
            self.assertEqual(kinds(text), [], text)

    def test_markup_ids_and_colours_are_not_secrets(self):
        self.assertEqual(kinds("#D97757 #F5F0E8 #1F1E1D id=wrapped-data data-slide=blind-spots"), [])
        self.assertEqual(kinds("12345678901234567890123 total words"), [])     # digits only, not hex
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        svg = os.path.join(tmp, "b.svg")
        with io.open(svg, "w") as fh:
            fh.write('<svg xmlns="http://www.w3.org/2000/svg" id="9f86d081884c7d659a2feaa0c55ad015">'
                     '<rect fill="#D97757" data-key="550e8400-e29b-41d4-a716-446655440000"/><text>clean</text></svg>')
        self.assertEqual(share.check_file(svg), [])

    def test_sk_ant_is_one_hit_not_two(self):
        self.assertEqual(len(share.scan_text("sk-ant-api03-abcdefghijklmnopqrstuvwxyz")), 1)

    def test_luhn(self):
        self.assertTrue(share.luhn_ok("4242 4242 4242 4242"))
        self.assertTrue(share.luhn_ok("378282246310005"))         # 15 digits
        self.assertFalse(share.luhn_ok("4242 4242 4242 4241"))
        self.assertFalse(share.luhn_ok("1234"))                    # too short
        self.assertEqual(kinds("card 4242-4242-4242-4242"), ["card number"])
        self.assertEqual(kinds("order 4242424242424241"), [])

    def test_street_address(self):
        self.assertEqual(kinds("ship to 123 Main St, Springfield"), ["street address"])
        self.assertEqual(kinds("meet at 42 Baker Street"), ["street address"])

    def test_clean_text_passes(self):
        clean = ("112 chats. 116 days. 40.2% of your messages landed between 11:00 PM and 11:59 PM. "
                 "Asked 87 times. 2026-03-14 to 2026-03-22. 16,940 words. Made with the Wrapped skill "
                 "· github.com/Jakeschincariol/wrapped-skill. 9 days, 3,012 words, 4 h 2 min of talking.")
        self.assertEqual(share.scan_text(clean), [])

    def test_mask_hides_the_middle(self):
        m = share.mask("jane@example.com")
        self.assertNotIn("example", m)
        self.assertTrue(m.startswith("jan") and m.endswith("com"))

    def test_check_command_reports_file_kind_and_masked_snippet(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        bad = os.path.join(tmp, "note.txt")
        with io.open(bad, "w") as fh:
            fh.write("line one\nmail me: jane@example.com\n")
        code, out, _ = run(["check", bad])
        self.assertEqual(code, 1)
        self.assertIn("note.txt:2", out)
        self.assertIn("email", out)
        self.assertNotIn("jane@example.com", out)
        good = os.path.join(tmp, "ok.txt")
        with io.open(good, "w") as fh:
            fh.write("112 chats, 11:47 PM\n")
        code, out, _ = run(["check", good])
        self.assertEqual(code, 0)
        self.assertIn("Clean", out)
        code, _, _ = run(["check", os.path.join(tmp, "nope.svg")])
        self.assertEqual(code, 2)

    def test_check_reads_visible_text_of_svg_not_markup(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        svg = os.path.join(tmp, "a.svg")
        with io.open(svg, "w") as fh:
            fh.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1920"><rect width="555 123 4567"/>'
                     '<text>ok</text><text>me@x</text><text>yz.com</text></svg>')
        hits = share.check_file(svg)
        self.assertEqual([h["kind"] for h in hits], ["email"])     # split across two lines, still caught


class CardsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="wrapped-share-")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.dir = os.path.join(tmp, "wrapped")
        shutil.copytree(STORY, self.dir)

    def cards(self, *extra):
        code, out, err = run(["cards", "--dir", self.dir, "--json"] + list(extra))
        return code, json.loads(out) if out.strip() else None, err

    def edit(self, name, fn):
        path = os.path.join(self.dir, name)
        with io.open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        fn(doc)
        with io.open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    def test_one_card_per_slide_in_story_order(self):
        code, res, err = self.cards()
        self.assertEqual(code, 0, err)
        names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(self.dir, "cards", "*.svg")))
        self.assertEqual(names, ["%02d-%s.svg" % (i + 1, k) for i, k in enumerate(ALL)])
        self.assertEqual(len(res["written"]), 14)
        self.assertEqual(res["refused"], [])

    def test_cards_are_valid_1080x1920_svg_with_the_numbers(self):
        self.cards()
        for path in glob.glob(os.path.join(self.dir, "cards", "*.svg")):
            root = ElementTree.parse(path).getroot()
            self.assertEqual((root.get("width"), root.get("height")), ("1080", "1920"), path)
        with io.open(os.path.join(self.dir, "cards", "02-numbers.svg"), encoding="utf-8") as fh:
            svg = fh.read()
        self.assertIn(">112<", svg)
        self.assertIn(">2,508<", svg)
        with io.open(os.path.join(self.dir, "cards", "04-clock.svg"), encoding="utf-8") as fh:
            clock = fh.read()
        self.assertIn("11:47", clock)
        self.assertEqual(len(re.findall(r'<rect x="[\d.]+" y="[\d.]+" width="[\d.]+" height="[\d.]+" rx="5"', clock)), 24)

    def test_missing_json_means_fewer_cards(self):
        os.remove(os.path.join(self.dir, "personality.json"))
        code, res, _ = self.cards()
        self.assertEqual(code, 0)
        self.assertEqual(len(res["written"]), 10)
        self.assertNotIn("habits", [w["slide"] for w in res["written"]])

    def test_titles_hidden_unless_asked(self):
        self.cards()
        with io.open(os.path.join(self.dir, "cards", "06-archive.svg"), encoding="utf-8") as fh:
            svg = fh.read()
        self.assertNotIn("Plan my Japan trip", svg)
        self.assertIn("A chat in March", svg)
        self.cards("--show-titles")
        with io.open(os.path.join(self.dir, "cards", "06-archive.svg"), encoding="utf-8") as fh:
            self.assertIn("Plan my Japan trip", words(fh.read()))

    def test_text_is_xml_escaped(self):
        self.edit("topics.json", lambda d: d["topics"][0].update(name="<b>Wax & Wick</b> \"co\""))
        self.cards()
        path = os.path.join(self.dir, "cards", "03-topics.svg")
        ElementTree.parse(path)      # still well-formed
        with io.open(path, encoding="utf-8") as fh:
            svg = fh.read()
        self.assertIn("&lt;b&gt;Wax &amp; Wick&lt;/b&gt; &quot;co&quot;", words(svg))
        self.assertNotIn("<b>", svg)

    def test_long_text_is_wrapped_inside_the_card(self):
        self.edit("personality.json", lambda d: d.update(type="The Extraordinarily Persistent Midnight Builder"))
        self.cards()
        with io.open(os.path.join(self.dir, "cards", "08-personality.svg"), encoding="utf-8") as fh:
            svg = fh.read()
        for line in re.findall(r'font-size="([\d.]+)" font-weight="800"[^>]*>([^<]+)</text>', svg):
            size, text = float(line[0]), line[1]
            self.assertLessEqual(share.text_width(text, size, 800, tracking=-0.05), share.XW + 1, text)

    def test_planted_email_card_is_refused(self):
        self.edit("insights.json", lambda d: d["goals"][0].update(goal="Email jane@example.com about wholesale"))
        code, res, _ = self.cards()
        self.assertEqual(code, 1)
        self.assertEqual([r["slide"] for r in res["refused"]], ["goals"])
        self.assertEqual(res["refused"][0]["hits"][0]["kind"], "email")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "cards", "13-goals.svg")))
        self.assertEqual(len(res["written"]), 13)
        code, out, _ = run(["cards", "--dir", self.dir])
        self.assertIn("REFUSED 13-goals.svg", out)
        self.assertNotIn("jane@example.com", out)

    def test_force_keeps_a_failing_card(self):
        self.edit("topics.json", lambda d: d["topics"][1].update(name="Call 555-123-4567"))
        code, res, _ = self.cards("--force")
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(os.path.join(self.dir, "cards", "03-topics.svg")))
        hit = [w for w in res["written"] if w["slide"] == "topics"][0]["hits"]
        self.assertEqual(hit[0]["kind"], "phone")

    def test_check_passes_clean_cards_and_the_story_html(self):
        self.cards()
        code, out, _ = run(["check", os.path.join(self.dir, "cards")])
        self.assertEqual(code, 0, out)
        story = load("wrapped-story", "story")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(story.main(["build", "--dir", self.dir]), 0)
        html_path = os.path.join(self.dir, "wrapped-2026.html")
        code, out, _ = run(["check", html_path])
        self.assertEqual(code, 0, out)
        self.edit("personality.json", lambda d: d.update(line="Text me at 555-123-4567."))
        with contextlib.redirect_stdout(io.StringIO()):
            story.main(["build", "--dir", self.dir])
        code, out, _ = run(["check", html_path])
        self.assertEqual(code, 1)
        self.assertIn("phone", out)

    def test_no_data_exits_2(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty, True)
        code, _, err = run(["cards", "--dir", empty])
        self.assertEqual(code, 2)
        self.assertIn("Run /wrapped-import first", err)

    def test_wrap_and_fit(self):
        lines = share.wrap("one two three four five six seven eight nine ten", 60, 400)
        self.assertGreater(len(lines), 1)
        for l in lines:
            self.assertLessEqual(share.text_width(l, 60), 400)
        size, lines = share.fit("The Midnight Builder", [194, 146, 113], share.XW, 3, 800, tracking=-0.05)
        self.assertLessEqual(len(lines), 3)
        size, lines = share.fit("word " * 80, [60, 40], 300, 2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))


if __name__ == "__main__":
    unittest.main()
