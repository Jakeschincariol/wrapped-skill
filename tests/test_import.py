import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone

from _load import FIX, TZ, load

imp = load("wrapped-import", "importer")
EXPORT = os.path.join(FIX, "export", "conversations.json")
CODE = os.path.join(FIX, "claude-code")


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = imp.main(argv)
    return code, out.getvalue(), err.getvalue()


class Time(unittest.TestCase):
    def test_parse_z_and_fractions(self):
        d = imp.parse_ts("2026-03-14T23:05:00.123456Z")
        self.assertEqual(imp.fmt_ts(d), "2026-03-14T23:05:00Z")
        self.assertEqual(imp.fmt_ts(imp.parse_ts("2026-03-14T23:05:00.1Z")), "2026-03-14T23:05:00Z")
        self.assertEqual(imp.fmt_ts(imp.parse_ts("2026-03-14T23:05:00.123456789Z")), "2026-03-14T23:05:00Z")

    def test_parse_offsets(self):
        self.assertEqual(imp.fmt_ts(imp.parse_ts("2026-03-14T18:05:00-05:00")), "2026-03-14T23:05:00Z")
        self.assertEqual(imp.fmt_ts(imp.parse_ts("2026-03-15T08:05:00+0900")), "2026-03-14T23:05:00Z")
        self.assertEqual(imp.fmt_ts(imp.parse_ts("2026-03-14 23:05")), "2026-03-14T23:05:00Z")

    def test_parse_epoch_and_junk(self):
        self.assertEqual(imp.fmt_ts(imp.parse_ts(1773529500)), "2026-03-14T23:05:00Z")
        self.assertEqual(imp.fmt_ts(imp.parse_ts(1773529500000)), "2026-03-14T23:05:00Z")
        self.assertIsNone(imp.parse_ts("yesterday"))
        self.assertIsNone(imp.parse_ts(""))
        self.assertIsNone(imp.parse_ts(None))

    def test_parse_tz(self):
        self.assertIsNone(imp.parse_tz("local"))
        self.assertEqual(imp.parse_tz("Z"), timezone.utc)
        self.assertEqual(imp.parse_tz("-05:00"), timezone(timedelta(hours=-5)))
        self.assertEqual(imp.parse_tz("+0530"), timezone(timedelta(hours=5, minutes=30)))
        with self.assertRaises(ValueError):
            imp.parse_tz("Europe/Paris")


class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chats = imp.load_export(EXPORT)
        cls.by_title = {c["title"]: c for c in cls.chats}

    def test_reads_every_chat_with_messages(self):
        with io.open(EXPORT, encoding="utf-8") as fh:
            raw = json.load(fh)
        self.assertEqual(len(self.chats), len([c for c in raw if c["chat_messages"]]))
        self.assertNotIn("Empty", self.by_title)

    def test_roles_and_order(self):
        jp = self.by_title["Plan my Japan trip"]
        self.assertEqual({m["role"] for m in jp["messages"]}, {"user", "assistant"})
        ats = [m["at"] for m in jp["messages"]]
        self.assertEqual(ats, sorted(ats))

    def test_text_from_content_blocks_when_text_is_empty(self):
        jp = self.by_title["Plan my Japan trip"]
        replies = [m for m in jp["messages"] if m["role"] == "assistant"]
        self.assertTrue(all(m["text"] for m in replies))

    def test_attachment_names_only(self):
        first = self.by_title["Plan my Japan trip"]["messages"][0]["text"]
        self.assertIn("[file: japan-flights.pdf]", first)
        self.assertNotIn("AA 123", first)

    def test_untitled_chat_gets_first_message(self):
        untitled = [c for c in self.chats if c["title"].startswith("Can you make this shorter? Here is my bio")]
        self.assertEqual(len(untitled), 1)
        self.assertLessEqual(len(untitled[0]["title"]), imp.TITLE_CHARS)
        self.assertTrue(untitled[0]["title"].endswith("\u2026"))

    def test_zip_and_folder_work_too(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        zpath = os.path.join(tmp, "data-2026-12-13.zip")
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.write(EXPORT, "data-2026-12-13/conversations.json")
            zf.writestr("data-2026-12-13/users.json", "[]")
        self.assertEqual(len(imp.load_export(zpath)), len(self.chats))
        self.assertEqual(len(imp.load_export(os.path.dirname(EXPORT))), len(self.chats))
        self.assertEqual(imp.find_exports([tmp]), [zpath])

    def test_chatgpt_export_is_refused(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "conversations.json")
        with io.open(path, "w", encoding="utf-8") as fh:
            json.dump([{"title": "x", "create_time": 1.0, "mapping": {}}], fh)
        with io.open(path, encoding="utf-8") as fh:
            self.assertEqual(imp.export_kind(json.load(fh)), "chatgpt")
        with self.assertRaises(ValueError) as cm:
            imp.load_export(path)
        self.assertIn("ChatGPT export", str(cm.exception))
        self.assertEqual(imp.find_exports([tmp]), [])

    def test_zip_without_conversations_fails(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        zpath = os.path.join(tmp, "photos.zip")
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("a.txt", "x")
        with self.assertRaises(FileNotFoundError):
            imp.load_export(zpath)


class Code(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chats = imp.load_code_dir(CODE)

    def test_two_sessions_and_the_sdk_run_is_skipped(self):
        self.assertEqual(len(self.chats), 2)
        self.assertNotIn("Draft today's brief", json.dumps(self.chats, default=str))
        self.assertTrue(all(c["id"].startswith("cc-") for c in self.chats))
        self.assertEqual({c["project"] for c in self.chats}, {"candle-site"})
        self.assertEqual({c["source"] for c in self.chats}, {"claude-code"})

    def test_title_from_custom_title_else_first_prompt(self):
        titles = sorted(c["title"] for c in self.chats)
        self.assertIn("Candle site product page", titles)
        self.assertTrue(any(t.startswith("Fix the checkout button") for t in titles))

    def test_only_human_text_and_written_replies(self):
        text = json.dumps(self.chats, default=str)
        for banned in ("file body", "secret reasoning", "meta caveat", "/clear", "subagent prompt",
                       "Internal note", "system-reminder", "tool_use", "scheduled-task", "run the report",
                       "background job finished", "scheduled run prompt"):
            self.assertNotIn(banned, text)
        first = [c for c in self.chats if c["title"] == "Candle site product page"][0]
        self.assertEqual([m["role"] for m in first["messages"]], ["user", "assistant", "user", "assistant"])


class Prompt(unittest.TestCase):
    def test_machine_turns_are_dropped(self):
        for text in ("<task-notification>done</task-notification>", "<scheduled-task name=\"x\">go</scheduled-task>",
                     "<local-command-stdout>ok</local-command-stdout>", "<bash-input>ls</bash-input>",
                     "Caveat: the messages below", "[Request interrupted by user]"):
            self.assertEqual(imp.clean_code_prompt(text), "", text)

    def test_pasted_text_is_not_your_words(self):
        text = 'Fix this <pasted_content id="ab12">Traceback: boom</pasted_content id="ab12"> please'
        self.assertEqual(imp.clean_code_prompt(text), "Fix this [pasted text] please")

    def test_reminders_stripped_and_plain_prompts_kept(self):
        self.assertEqual(imp.clean_code_prompt("ship it\n<system-reminder>x</system-reminder>"), "ship it")
        self.assertEqual(imp.clean_code_prompt("is 3 < 4?"), "is 3 < 4?")


class Secrets(unittest.TestCase):
    def test_pasted_keys_are_masked(self):
        fake_hex = "ab" * 32
        cases = [
            ("my api key and secret: 0f0e0d0c-1111-2222-3333-444455556666 %s" % fake_hex, "0f0e0d0c"),
            ("token=abcdefghijklmnop1234", "abcdefghijklmnop1234"),
            ("use sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUV please", "ABCDEFGHIJKLMNOP"),
            ("ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ012345", "ghp_"),
            ("AKIAABCDEFGHIJKLMNOP", "AKIA"),
            ("Authorization: Bearer abcdefghijklmnopqrstuvwx", "abcdefghijklmnopqrstuvwx"),
            ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N", "eyJ"),
            ("the password is hunter2hunter2", "hunter2"),
        ]
        for text, leak in cases:
            masked = imp.clean_text(text)
            self.assertNotIn(leak, masked, text)
            self.assertTrue("[secret]" in masked or "[id]" in masked, masked)

    def test_ordinary_text_is_untouched(self):
        for text in ("Plan my Japan trip for 10 days", "the color #D97757 on cream", "call me at 6 pm",
                     "my token budget is small", "I forgot my password again"):
            self.assertEqual(imp.clean_text(text), text)


class Build(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        chats = imp.load_export(EXPORT) + imp.load_code_dir(CODE)
        cls.doc = imp.build(chats, 2026, imp.parse_tz(TZ), now=datetime(2026, 12, 13, tzinfo=timezone.utc))
        cls.titles = [c["title"] for c in cls.doc["chats"]]

    def test_year_filter(self):
        self.assertNotIn("Gift ideas 2025", self.titles)
        self.assertNotIn("Year end budget 2025", self.titles)
        self.assertIn("New year plans", self.titles)

    def test_sorted_and_serialised(self):
        created = [c["created"] for c in self.doc["chats"]]
        self.assertEqual(created, sorted(created))
        for c in self.doc["chats"]:
            for m in c["messages"]:
                self.assertRegex(m["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_sources_and_version(self):
        self.assertEqual(self.doc["version"], 1)
        self.assertEqual(self.doc["sources"]["claude-code"], 2)
        self.assertEqual(sum(self.doc["sources"].values()), len(self.doc["chats"]))

    def test_dedupes(self):
        chats = imp.load_export(EXPORT)
        doc = imp.build(chats + imp.load_export(EXPORT), 2026, imp.parse_tz(TZ))
        self.assertEqual(len(doc["chats"]), len(imp.build(chats, 2026, imp.parse_tz(TZ))["chats"]))

    def test_year_boundary_follows_tz(self):
        # 11:30 PM Dec 31 2025 in -05:00 is 04:30 UTC on Jan 1 2026.
        late = {"id": "x", "source": "claude.ai", "title": "Late", "project": None,
                "messages": [{"role": "user", "at": imp.parse_ts("2026-01-01T04:30:00Z"), "text": "hi"}]}
        self.assertEqual(len(imp.build([late], 2026, imp.parse_tz("-05:00"))["chats"]), 0)
        self.assertEqual(len(imp.build([late], 2026, imp.parse_tz("Z"))["chats"]), 1)

    def test_committed_fixture_matches(self):
        with io.open(os.path.join(FIX, "wrapped", "chats.json"), encoding="utf-8") as fh:
            committed = json.load(fh)
        self.assertEqual(committed["chats"], self.doc["chats"])


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.out = os.path.join(self.tmp, "wrapped")

    def test_run_writes_chats_json(self):
        code, out, _ = run(["run", "--export", EXPORT, "--code-dir", CODE, "--year", "2026", "--tz", TZ,
                            "--dir", self.out])
        self.assertEqual(code, 0)
        self.assertIn("Imported 112 chats from 2026", out)
        with io.open(os.path.join(self.out, "chats.json"), encoding="utf-8") as fh:
            self.assertEqual(len(json.load(fh)["chats"]), 112)

    def test_run_json_and_no_code(self):
        code, out, _ = run(["run", "--export", EXPORT, "--no-code", "--year", "2026", "--tz", TZ,
                            "--dir", self.out, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["sources"], {"claude.ai": 110})

    def test_code_only(self):
        code, out, _ = run(["run", "--code-dir", CODE, "--year", "2026", "--tz", TZ, "--dir", self.out])
        self.assertEqual(code, 0)
        self.assertIn("Imported 2 chats", out)

    def test_missing_export(self):
        code, _, err = run(["run", "--export", os.path.join(self.tmp, "nope.zip"), "--dir", self.out])
        self.assertEqual(code, 2)
        self.assertIn("Export not found", err)

    def test_empty_year(self):
        code, _, err = run(["run", "--export", EXPORT, "--no-code", "--year", "2019", "--dir", self.out])
        self.assertEqual(code, 3)
        self.assertFalse(os.path.exists(os.path.join(self.out, "chats.json")))

    def test_stats_needs_import(self):
        code, _, err = run(["stats", "--dir", self.out])
        self.assertEqual(code, 2)
        self.assertIn("Run /wrapped-import first", err)


if __name__ == "__main__":
    unittest.main()
