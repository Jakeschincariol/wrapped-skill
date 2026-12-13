import copy
import io
import json
import os
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _load import TZ, WRAPPED, load, workdir

pe = load("wrapped-personality", "personality")

GOOD = {
    "type": "The Midnight Builder",
    "line": "You start big things at 11 PM and cut them shorter at 11:15.",
    "habits": [
        {"text": "You do your real thinking after dark.", "evidence": "73% of messages 9 PM to 4 AM."},
        {"text": "You edit by subtraction.", "evidence": "\"Can you make this shorter?\" 87 times."},
        {"text": "You run a side business through Claude.", "evidence": "Candle chats Feb 20 to Dec 10."},
    ],
    "blind_spots": [
        {"text": "You start more than you finish.", "evidence": "Budget app went quiet Feb 2 (6 chats)."},
        {"text": "You ask for options, then never say which.", "evidence": "\"Give me 3 options\" 27 times."},
    ],
}


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = pe.main(argv)
    return code, out.getvalue(), err.getvalue()


def doc():
    with io.open(os.path.join(WRAPPED, "chats.json"), encoding="utf-8") as fh:
        return json.load(fh)


def write_draft(folder, draft):
    path = os.path.join(folder, "personality-draft.json")
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(draft, fh)
    return path


class Question(unittest.TestCase):
    def test_top_question_on_the_fixture(self):
        tq = pe.top_question(doc(), pe.parse_tz(TZ))
        self.assertEqual(tq["text"], "Can you make this shorter?")
        self.assertGreaterEqual(tq["times"], 50)
        self.assertGreater(tq["times"], tq["runners_up"][0]["times"] * 3)

    def test_variants_are_merged(self):
        tq = pe.top_question(doc(), pe.parse_tz(TZ))
        written = {v["text"].lower() for v in tq["variants"]}
        self.assertIn("can you make it shorter?", written)
        self.assertIn("could you make this shorter please?", written)

    def test_normalize(self):
        self.assertEqual(pe.normalize_question("Could you make it shorter, please?"), "can you make this shorter")
        self.assertEqual(pe.normalize_question("can you make THIS shorter?!"), "can you make this shorter")

    def test_sentences_and_jaccard(self):
        self.assertEqual(pe.question_sentences("Can you make this shorter? It's too long."),
                         ["Can you make this shorter?"])
        self.assertEqual(pe.question_sentences("Why?"), [])
        self.assertGreaterEqual(pe.jaccard("could you make this shorter", "can you make this shorter"), 0.6)
        self.assertLess(pe.jaccard("what would you do", "can you make this shorter"), 0.6)

    def test_sentence_case(self):
        msgs = [({}, None, "can you fix this bug?")] * 3 + [({}, None, "what now?")]
        groups = pe.question_groups(msgs)
        self.assertEqual(groups[0]["text"], "Can you fix this bug?")
        self.assertEqual(groups[0]["times"], 3)

    def test_no_questions(self):
        tq = pe.top_question({"year": 2026, "chats": []}, pe.parse_tz(TZ))
        self.assertEqual(tq["times"], 0)


class Signals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sig = pe.signals(doc(), pe.parse_tz(TZ))

    def test_counts(self):
        self.assertEqual(self.sig["chats"], 112)
        self.assertGreater(self.sig["messages"], 300)
        self.assertEqual(self.sig["peak_hour"], "11 PM")

    def test_habits(self):
        self.assertGreater(self.sig["night_share"], 0.6)
        self.assertGreater(self.sig["shorter"], 50)
        self.assertGreater(self.sig["make_it_better"], 5)
        self.assertGreater(self.sig["options"], 10)
        self.assertTrue(0 < self.sig["question_share"] < 1)
        self.assertGreater(self.sig["chats_per_active_day"], 0.5)

    def test_catchphrases(self):
        phrases = [c["phrase"] for c in self.sig["catchphrases"]]
        self.assertIn("make this shorter", phrases)
        self.assertIn("give me 3 options", phrases)
        self.assertTrue(all(c["times"] >= 3 for c in self.sig["catchphrases"]))


class Pack(unittest.TestCase):
    def test_pack_contents(self):
        d = workdir(self)
        code, out, err = run(["pack", "--dir", d, "--tz", TZ])
        self.assertEqual(code, 0, err)
        with io.open(os.path.join(d, "personality-pack.md"), encoding="utf-8") as fh:
            text = fh.read()
        m = re.search(r"Sampled (\d+) of your (\d+) messages", text)
        self.assertIsNotNone(m)
        sampled, total = int(m.group(1)), int(m.group(2))
        self.assertLessEqual(sampled, 250)
        self.assertLess(sampled, total)
        self.assertIn("## Signals", text)
        self.assertIn("\"Can you make this shorter?\"", text)
        self.assertIn("| Budget app idea | I want to build a budget app", text)
        lines = [x for x in text.splitlines() if re.match(r"- 2026-\d\d-\d\d \d\d:\d\d \| ", x)]
        self.assertEqual(len(lines), sampled)
        for x in lines:
            body = x.split(" | ", 2)[2]
            self.assertLessEqual(len(re.sub(r" \(x\d+ this month\)$", "", body)), 280)

    def test_per_month_cap(self):
        d = workdir(self)
        run(["pack", "--dir", d, "--tz", TZ])
        with io.open(os.path.join(d, "personality-pack.md"), encoding="utf-8") as fh:
            text = fh.read()
        for picked, total in re.findall(r"^### \w+ \((\d+) of (\d+)\)", text, re.M):
            self.assertLessEqual(int(picked), 25)
            self.assertLessEqual(int(picked), int(total))
        self.assertIn("### March (25 of 94)", text)

    def test_total_cap(self):
        d = workdir(self)
        code, out, _ = run(["pack", "--dir", d, "--tz", TZ, "--max", "60", "--json"])
        self.assertEqual(code, 0)
        self.assertLessEqual(json.loads(out)["sampled"], 60)

    def test_pack_reads_other_files(self):
        d = workdir(self)
        with io.open(os.path.join(d, "twin.json"), "w", encoding="utf-8") as fh:
            json.dump({"twin": {"key": "founder", "name": "The Startup Founder", "match": 94}, "shared": ["x"]}, fh)
        with io.open(os.path.join(d, "unfinished.json"), "w", encoding="utf-8") as fh:
            json.dump({"projects": [{"name": "Budget app", "first": "2026-01-06", "last": "2026-02-02", "chats": 6,
                                     "done": 40, "status": "quiet since Feb 2"}]}, fh)
        run(["pack", "--dir", d, "--tz", TZ])
        with io.open(os.path.join(d, "personality-pack.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("twin.json: prompting twin The Startup Founder (94% match)", text)
        self.assertIn("unfinished.json: 1 unfinished project: Budget app", text)
        self.assertNotIn("topics.json", text)

    def test_mask_and_trim(self):
        self.assertEqual(pe.mask("mail me at someone@example.com"), "mail me at [email]")
        self.assertIn("[key]", pe.mask("key sk-ant-abcdefghijkl"))
        self.assertEqual(len(pe.trim("x" * 1000)), 280)

    def test_month_caps(self):
        self.assertEqual(pe.month_caps([100] * 12, 25, 250), 20)
        self.assertEqual(pe.month_caps([5, 5], 25, 250), 25)


class Save(unittest.TestCase):
    def test_accepts_good_draft(self):
        self.assertEqual(pe.validate(GOOD), [])
        d = workdir(self)
        code, out, err = run(["save", write_draft(d, GOOD), "--dir", d, "--tz", TZ])
        self.assertEqual(code, 0, err)
        with io.open(os.path.join(d, "personality.json"), encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(list(saved), ["type", "line", "habits", "blind_spots", "top_question", "written_by"])
        self.assertEqual(saved["written_by"], "claude")
        self.assertEqual(saved["top_question"]["text"], "Can you make this shorter?")
        code, out, _ = run(["show", "--dir", d])
        self.assertIn("The Midnight Builder", out)

    def test_rejects_two_habits(self):
        bad = copy.deepcopy(GOOD)
        bad["habits"] = bad["habits"][:2]
        self.assertTrue(any("exactly 3" in e for e in pe.validate(bad)))

    def test_rejects_long_habit(self):
        bad = copy.deepcopy(GOOD)
        bad["habits"][0]["text"] = "x" * 120
        self.assertTrue(any("max 90" in e for e in pe.validate(bad)))

    def test_rejects_adhd(self):
        bad = copy.deepcopy(GOOD)
        bad["blind_spots"][0]["text"] = "Classic ADHD energy."
        self.assertTrue(any("diagnosing" in e for e in pe.validate(bad)))

    def test_rejects_missing_evidence(self):
        bad = copy.deepcopy(GOOD)
        bad["blind_spots"][1]["evidence"] = "  "
        self.assertTrue(any("no evidence" in e for e in pe.validate(bad)))
        del bad["habits"][2]["evidence"]
        self.assertTrue(any("habits 3 has no evidence" in e for e in pe.validate(bad)))

    def test_rejects_protected_traits_and_secrets(self):
        bad = copy.deepcopy(GOOD)
        bad["line"] = "Your religion shows in your prompts."
        self.assertTrue(any("protected" in e for e in pe.validate(bad)))
        bad = copy.deepcopy(GOOD)
        bad["habits"][0]["evidence"] = "You pasted someone@example.com twice."
        self.assertTrue(any("secret" in e for e in pe.validate(bad)))

    def test_rejects_bad_type_and_line(self):
        bad = copy.deepcopy(GOOD)
        bad["type"] = "X"
        bad["line"] = "y" * 81
        errs = pe.validate(bad)
        self.assertTrue(any("type" in e for e in errs))
        self.assertTrue(any("line" in e for e in errs))

    def test_ocd_is_a_word_not_a_substring(self):
        bad = copy.deepcopy(GOOD)
        bad["line"] = "A bit OCD about commas."
        self.assertTrue(pe.validate(bad))
        ok = copy.deepcopy(GOOD)
        ok["line"] = "You document every procedure."
        self.assertEqual(pe.validate(ok), [])

    def test_cli_save_failure_exit_1(self):
        d = workdir(self)
        bad = copy.deepcopy(GOOD)
        bad["habits"] = bad["habits"][:2]
        code, out, err = run(["save", write_draft(d, bad), "--dir", d, "--tz", TZ])
        self.assertEqual(code, 1)
        self.assertIn("exactly 3", err)
        self.assertFalse(os.path.exists(os.path.join(d, "personality.json")))
        path = os.path.join(d, "broken.json")
        with io.open(path, "w") as fh:
            fh.write("{not json")
        self.assertEqual(run(["save", path, "--dir", d])[0], 1)


class Cli(unittest.TestCase):
    def test_question_json(self):
        d = workdir(self)
        code, out, _ = run(["question", "--dir", d, "--tz", TZ, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["text"], "Can you make this shorter?")

    def test_signals_text(self):
        d = workdir(self)
        code, out, _ = run(["signals", "--dir", d, "--tz", TZ])
        self.assertEqual(code, 0)
        self.assertIn("words per message", out)

    def test_missing_chats_json(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, empty)
        for argv in (["question"], ["signals"], ["pack"], ["save", "x.json"], ["show"]):
            code, _, err = run(argv + ["--dir", empty])
            self.assertEqual(code, 2, argv)
            self.assertIn("Run /wrapped-import first", err)

    def test_show_before_save(self):
        d = workdir(self)
        self.assertEqual(run(["show", "--dir", d])[0], 2)



# fake values only: none of these are real credentials
FAKE_UUID = "123e4567-e89b-42d3-a456-426614174000"
FAKE_HEX = "0123456789abcdef" * 4
FAKE_JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJmYWtlIn0.ZmFrZXNpZ25hdHVyZQ"


class Masking(unittest.TestCase):
    def assertMasked(self, text, *secrets):
        out = pe.mask(text)
        for s in secrets:
            self.assertNotIn(s, out, text)
        self.assertTrue(pe.looks_secret(text), text)

    def test_uuid_and_hex(self):
        self.assertMasked("Acme API key and secret: %s %s" % (FAKE_UUID, FAKE_HEX), FAKE_UUID, FAKE_HEX)
        self.assertMasked("id " + "abcdef0123456789abcd", "abcdef0123456789abcd")

    def test_token_prefixes(self):
        for tok in ("github_pat_FAKE0000000000000000", "ghp_FAKEFAKEFAKEFAKE0000", "gho_FAKEFAKEFAKE0000",
                    "sk-FAKEFAKEFAKEFAKE", "sk-ant-FAKE-FAKEFAKEFAKE", "sk-proj-FAKEFAKEFAKE", "AKIAFAKEFAKEFAKEFAKE",
                    "xoxb-0000-FAKEFAKE", "xoxs-0000-FAKEFAKE", "xoxr-0000-FAKEFAKE"):
            self.assertMasked("here: %s ok" % tok, tok)

    def test_jwt_and_bearer(self):
        self.assertMasked("jwt " + FAKE_JWT, FAKE_JWT)
        self.assertMasked("Authorization: Bearer fake.token-value_123", "fake.token-value_123")

    def test_value_after_key_words(self):
        self.assertMasked("my password is hunter22", "hunter22")
        self.assertMasked("passwd: x9y8z7w6", "x9y8z7w6")
        self.assertMasked("api key=FAKE123abc", "FAKE123abc")
        self.assertMasked("token: abc123def", "abc123def")
        self.assertEqual(pe.mask("the secret is out"), "the secret is [secret]")

    def test_plain_words_are_not_secrets(self):
        for text in ("The key is consistency.", "Can you make this shorter?", "Mar 14 to Mar 22, 87 times",
                     "task-list for the sk8 park"):
            self.assertFalse(pe.looks_secret(text), text)

    def test_save_refuses_a_masked_shape(self):
        bad = copy.deepcopy(GOOD)
        bad["habits"][1]["evidence"] = "You pasted " + FAKE_UUID
        self.assertTrue(any("secret" in e for e in pe.validate(bad)))
        bad = copy.deepcopy(GOOD)
        bad["line"] = "Your password is hunter22."
        self.assertTrue(any("secret" in e for e in pe.validate(bad)))

    def test_pack_masks_secrets(self):
        d = workdir(self)
        path = os.path.join(d, "chats.json")
        with io.open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        data["chats"][5]["messages"].append({"role": "user", "at": "2026-01-10T04:40:00Z",
                                             "text": "Acme API key and secret: %s %s, jwt %s"
                                                     % (FAKE_UUID, FAKE_HEX, FAKE_JWT)})
        with io.open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        self.assertEqual(run(["pack", "--dir", d, "--tz", TZ, "--per-month", "250", "--max", "1000"])[0], 0)
        with io.open(os.path.join(d, "personality-pack.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("Acme API key and secret: [key] [key]", text)
        for s in (FAKE_UUID, FAKE_HEX, FAKE_JWT):
            self.assertNotIn(s, text)


class PastedJunk(unittest.TestCase):
    def test_catchphrases_skip_paths(self):
        msgs = [({}, None, "look at /Users/someone/Downloads/clip.mp4 and ~/Downloads/a/b.png now")] * 6
        msgs += [({}, None, "ok perfect")] * 3
        phrases = [c["phrase"] for c in pe.catchphrases(msgs)]
        self.assertIn("ok perfect", phrases)
        self.assertNotIn("look at and now", phrases)
        self.assertFalse(any("users" in p or "downloads" in p or "mp4" in p for p in phrases), phrases)

    def test_questions_skip_paths_and_secrets(self):
        msgs = [({}, None, "Why is /Users/someone/Downloads/what.png? broken?")] * 4
        msgs += [({}, None, "Is my token: abc123def safe?")] * 2
        groups = pe.question_groups(msgs)
        blob = json.dumps(groups)
        self.assertNotIn("Users", blob)
        self.assertNotIn("abc123def", blob)

if __name__ == "__main__":
    unittest.main()
