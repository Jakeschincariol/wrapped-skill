import ast
import json
import os
import re
import unittest

from _load import ROOT

SKILLS = ["wrapped-import", "wrapped-numbers", "wrapped-topics", "wrapped-clock", "wrapped-twin",
          "wrapped-archive", "wrapped-unfinished", "wrapped-personality", "wrapped-insights",
          "wrapped-story", "wrapped-share"]
# the six the reel shows, in its order
REEL = ["wrapped-topics", "wrapped-clock", "wrapped-twin", "wrapped-archive", "wrapped-unfinished",
        "wrapped-personality"]
ABOUT = "Claude Wrapped: your whole year of Claude chats as a story. Top topics, peak hour, prompting twin, personality."
REPO = "https://github.com/Jakeschincariol/wrapped-skill"
NETWORK = {"urllib", "http", "socket", "requests", "ssl", "smtplib", "ftplib", "httpx", "aiohttp", "webbrowser"}


def frontmatter(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return (m.group(1) if m else ""), text


def tools():
    for s in SKILLS:
        for f in sorted(os.listdir(os.path.join(ROOT, s))):
            if f.endswith(".py"):
                yield s, os.path.join(ROOT, s, f)


def every_text_file():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for f in files:
            if f.endswith((".md", ".py", ".json", ".jsonl", ".txt", ".html", ".svg")) or f == "LICENSE":
                yield os.path.join(base, f)


class Repo(unittest.TestCase):
    def test_eleven_skill_folders_at_the_root(self):
        found = sorted(d for d in os.listdir(ROOT) if os.path.isfile(os.path.join(ROOT, d, "SKILL.md")))
        self.assertEqual(found, sorted(SKILLS))
        self.assertEqual(len(SKILLS), 11)
        for s in REEL:
            self.assertIn(s, SKILLS)

    def test_nothing_else_at_the_root(self):
        root = sorted(d for d in os.listdir(ROOT)
                      if not d.startswith(".git") and d not in (".DS_Store", "wrapped"))
        self.assertEqual(root, sorted([".claude-plugin", "LICENSE", "README.md", "tests"] + SKILLS))

    def test_frontmatter_name_and_description(self):
        for s in SKILLS:
            fm, text = frontmatter(os.path.join(ROOT, s, "SKILL.md"))
            self.assertIn("name: %s\n" % s, fm + "\n", s)
            self.assertRegex(fm, r"description: ", s)
            self.assertGreater(len(fm), 200, "%s description is too thin" % s)
            self.assertGreater(len(text.splitlines()), 60, s)

    def test_every_skill_has_one_tool_it_names(self):
        for s in SKILLS:
            py = [f for f in os.listdir(os.path.join(ROOT, s)) if f.endswith(".py")]
            self.assertEqual(len(py), 1, s)
            _, text = frontmatter(os.path.join(ROOT, s, "SKILL.md"))
            self.assertIn("${CLAUDE_SKILL_DIR}/%s" % py[0], text, s)

    def test_tools_parse_and_have_main(self):
        for s, path in tools():
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
            names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
            self.assertIn("main", names, path)

    def test_no_tool_touches_the_network(self):
        for s, path in tools():
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    mods = [node.module]
                for m in mods:
                    self.assertNotIn(m.split(".")[0], NETWORK, "%s imports %s" % (path, m))

    def test_tools_are_python38_syntax(self):
        for s, path in tools():
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
            ast.parse(src, path, feature_version=(3, 8))
            self.assertNotIn("zoneinfo", src, path)
            self.assertNotIn(".removeprefix(", src, path)
            self.assertNotIn(".removesuffix(", src, path)

    def test_tools_import_only_the_standard_library(self):
        allowed = {"argparse", "collections", "contextlib", "copy", "csv", "datetime", "functools", "glob",
                   "hashlib", "heapq", "html", "io", "itertools", "json", "math", "os", "random", "re",
                   "shutil", "statistics", "string", "sys", "tempfile", "textwrap", "unicodedata", "zipfile",
                   "__future__", "bisect", "difflib", "fnmatch", "operator", "pathlib", "time", "typing",
                   "xml", "base64", "struct", "subprocess", "uuid"}
        for s, path in tools():
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertIn(a.name.split(".")[0], allowed, "%s imports %s" % (path, a.name))
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    self.assertIn(node.module.split(".")[0], allowed, "%s imports %s" % (path, node.module))

    def test_plugin_manifests(self):
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            plugin = json.load(fh)
        self.assertEqual(plugin["name"], "wrapped-skill")
        self.assertEqual(plugin["description"], ABOUT)
        self.assertEqual(plugin["repository"], REPO)
        self.assertEqual(plugin["license"], "MIT")
        with open(os.path.join(ROOT, ".claude-plugin", "marketplace.json"), encoding="utf-8") as fh:
            market = json.load(fh)
        self.assertEqual(market["plugins"][0]["name"], "wrapped-skill")
        self.assertEqual(market["plugins"][0]["source"], "./")

    def test_readme(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn(ABOUT, text)
        self.assertIn(REPO, text)
        self.assertIn("install skill", text)
        for s in SKILLS:
            self.assertIn("/" + s, text, s)
        self.assertIn("Export data", text)

    def test_license_is_mit(self):
        with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as fh:
            self.assertTrue(fh.read().startswith("MIT License"))

    def test_no_em_dashes_in_docs(self):
        for s in SKILLS:
            with open(os.path.join(ROOT, s, "SKILL.md"), encoding="utf-8") as fh:
                self.assertNotIn("—", fh.read(), s)
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            self.assertNotIn("—", fh.read())

    def test_no_personal_data_or_secrets_in_the_repo(self):
        home = os.path.expanduser("~")
        pats = [re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}"), re.compile(r"ghp_[A-Za-z0-9]{20,}"),
                re.compile(r"AKIA[0-9A-Z]{16}")]
        for path in every_text_file():
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            if os.path.basename(path).startswith("test_"):
                continue
            self.assertNotIn(home, text, path)
            self.assertNotIn("@gmail.com", text, path)
            for p in pats:
                self.assertIsNone(p.search(text), path)

    def test_story_runs_the_whole_chain(self):
        _, text = frontmatter(os.path.join(ROOT, "wrapped-story", "SKILL.md"))
        for s, path in tools():
            if s in ("wrapped-story", "wrapped-share"):
                continue
            self.assertIn("%s/%s" % (s, os.path.basename(path)), text, s)


if __name__ == "__main__":
    unittest.main()
