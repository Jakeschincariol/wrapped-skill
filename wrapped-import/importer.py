#!/usr/bin/env python3
"""wrapped-import: load your Claude history into one file, wrapped/chats.json.

Two sources, both read from your own disk:
  * the claude.ai / Claude app data export (the zip, its folder, or conversations.json)
  * Claude Code session transcripts (~/.claude/projects/*/*.jsonl)

Standard library only. Nothing here touches the network.
"""

import argparse
import glob
import io
import json
import os
import re
import sys
import zipfile
from datetime import datetime, timedelta, timezone

VERSION = 1
TITLE_CHARS = 60
SKIP_PREFIXES = ("<command-", "<local-command", "Caveat:", "[Request interrupted")
REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
# Blocks inside a typed message that are not the user's own words.
WRAPPER_RE = re.compile(r"<(pasted_content|artifact-view-context|artifact-content-authored-by-[a-z-]+)\b[^>]*>"
                        r".*?</\1[^>]*>", re.S)
# A Claude Code "user" turn that starts with a tag is machine-made (task notifications, scheduled
# tasks, hook output, shell echoes), not something the user typed.
MACHINE_RE = re.compile(r"^<[a-z][a-z0-9_-]*[\s>/]")
HUMAN_TURNS = (None, "human")

# Secrets people paste into chats. Masked on the way in, so no later step (the personality pack,
# the story, the share cards) can print them.
SECRET_RES = [
    (re.compile(r"(?i)\b((?:api[ _-]?key|secret|token|password|passwd|pwd)s?"
                r"(?:\s+(?:and|&)\s+(?:secret|token|key))?\s*(?:[:=]|\bis\b)\s*)"
                r"(\S{6,}(?:\s+[A-Za-z0-9_\-]{16,})?)"), r"\1[secret]"),
    (re.compile(r"\b(?:sk-ant-|sk-proj-|sk-)[A-Za-z0-9_\-]{16,}"), "[secret]"),
    (re.compile(r"\b(?:ghp_|gho_|ghu_|ghs_|github_pat_)[A-Za-z0-9_]{16,}"), "[secret]"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"), "[secret]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[secret]"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"), "[secret]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{16,}"), "Bearer [secret]"),
    (re.compile(r"\b[0-9a-fA-F]{32,}\b"), "[secret]"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "[id]"),
]


def mask_secrets(text):
    for rx, repl in SECRET_RES:
        text = rx.sub(repl, text)
    return text
DEFAULT_CODE_DIR = os.path.join(os.path.expanduser("~"), ".claude", "projects")


# ---------------------------------------------------------------- time

def parse_ts(value):
    """ISO 8601 (with Z, offsets, any fraction) or epoch seconds/ms -> aware UTC datetime, or None."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        secs = value / 1000.0 if value > 1e11 else float(value)
        return datetime.fromtimestamp(secs, tz=timezone.utc)
    s = str(value).strip()
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)(\.\d+)?(.*)$", s)
    if not m:
        try:
            d = datetime.strptime(s[:10], "%Y-%m-%d")
            return d.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    date, clock, frac, rest = m.groups()
    if len(clock) == 5:
        clock += ":00"
    micro = 0
    if frac:
        micro = int((frac[1:] + "000000")[:6])
    try:
        d = datetime.strptime(date + "T" + clock, "%Y-%m-%dT%H:%M:%S").replace(microsecond=micro)
    except ValueError:
        return None
    rest = rest.strip()
    if rest:
        om = re.match(r"^([+-])(\d{2}):?(\d{2})$", rest)
        if not om:
            return None
        sign = 1 if om.group(1) == "+" else -1
        off = timedelta(hours=int(om.group(2)), minutes=int(om.group(3))) * sign
        d = d.replace(tzinfo=timezone(off))
    else:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def fmt_ts(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_tz(value):
    """'local' -> None (use the machine's zone); '-05:00', '+0900', 'Z', 'UTC' -> tzinfo."""
    if value is None or value == "local":
        return None
    v = value.strip()
    if v.upper() in ("Z", "UTC", "GMT"):
        return timezone.utc
    m = re.match(r"^([+-])(\d{1,2}):?(\d{2})?$", v)
    if not m:
        raise ValueError("--tz wants 'local' or an offset like -05:00, got %r" % value)
    sign = 1 if m.group(1) == "+" else -1
    return timezone(timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0)) * sign)


def local(d, tz):
    return d.astimezone(tz) if tz is not None else d.astimezone()


# ---------------------------------------------------------------- text helpers

def clean_text(text):
    text = REMINDER_RE.sub("", text or "")
    return mask_secrets(text).strip()


def clean_code_prompt(text):
    """A Claude Code prompt -> the words the user typed, or '' if the turn was machine-made."""
    text = (text or "").strip()
    if not text or text.startswith(SKIP_PREFIXES) or MACHINE_RE.match(text):
        return ""
    text = clean_text(WRAPPER_RE.sub("[pasted text]", text))
    if text.startswith(SKIP_PREFIXES) or MACHINE_RE.match(text):
        return ""
    return text


def make_title(name, messages):
    name = (name or "").strip()
    if name:
        return name
    for m in messages:
        if m["role"] == "user" and m["text"]:
            first = " ".join(m["text"].split())
            return first if len(first) <= TITLE_CHARS else first[:TITLE_CHARS - 1].rstrip() + "…"
    return "Untitled chat"


# ---------------------------------------------------------------- claude.ai export

def _read_export(path):
    """Return the parsed conversations list from a zip, a folder, or a conversations.json file."""
    if os.path.isdir(path):
        cand = os.path.join(path, "conversations.json")
        if not os.path.isfile(cand):
            hits = glob.glob(os.path.join(path, "**", "conversations.json"), recursive=True)
            if not hits:
                raise FileNotFoundError("No conversations.json in %s" % path)
            cand = hits[0]
        with io.open(cand, encoding="utf-8") as fh:
            return json.load(fh)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.rsplit("/", 1)[-1] == "conversations.json"]
            if not names:
                raise FileNotFoundError("No conversations.json inside %s" % path)
            with zf.open(names[0]) as fh:
                return json.load(io.TextIOWrapper(fh, encoding="utf-8"))
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _export_message_text(msg):
    parts = []
    content = msg.get("content")
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                parts.append(block["text"])
    text = "\n\n".join(parts) if parts else (msg.get("text") or "")
    files = []
    for key in ("attachments", "files"):
        for f in msg.get(key) or []:
            if isinstance(f, dict) and f.get("file_name") and f["file_name"] not in files:
                files.append(f["file_name"])
    for name in files:
        text = (text + "\n[file: %s]" % name).strip()
    return clean_text(text)


def export_kind(data):
    """'claude', 'chatgpt' or 'unknown', from the shape of conversations.json."""
    if isinstance(data, dict):
        data = data.get("conversations") or data.get("chats") or []
    if not isinstance(data, list):
        return "unknown"
    sample = [c for c in data[:50] if isinstance(c, dict)]
    if not sample:
        return "claude"
    if any("chat_messages" in c for c in sample):
        return "claude"
    if any("mapping" in c for c in sample):
        return "chatgpt"
    return "unknown"


def load_export(path):
    data = _read_export(path)
    kind = export_kind(data)
    if kind == "chatgpt":
        raise ValueError("%s is a ChatGPT export, not a Claude one. Export from claude.ai: "
                         "Settings > Privacy > Export data." % path)
    if kind == "unknown":
        raise ValueError("%s doesn't look like a Claude export (no chat_messages)." % path)
    if isinstance(data, dict):
        data = data.get("conversations") or data.get("chats") or []
    chats = []
    for conv in data:
        if not isinstance(conv, dict):
            continue
        msgs = []
        for m in conv.get("chat_messages") or conv.get("messages") or []:
            sender = m.get("sender") or m.get("role")
            role = {"human": "user", "user": "user", "assistant": "assistant"}.get(sender)
            if not role:
                continue
            at = parse_ts(m.get("created_at") or m.get("updated_at"))
            if at is None:
                continue
            text = _export_message_text(m)
            if not text:
                continue
            msgs.append({"role": role, "at": at, "text": text})
        if not msgs:
            continue
        msgs.sort(key=lambda x: x["at"])
        cid = conv.get("uuid") or conv.get("id") or "chat-%d" % len(chats)
        chats.append({
            "id": str(cid),
            "source": "claude.ai",
            "title": make_title(conv.get("name"), msgs),
            "project": None,
            "messages": msgs,
        })
    return chats


# ---------------------------------------------------------------- Claude Code transcripts

def _code_user_text(content):
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text") or "")
    return "\n".join(parts)


def _code_assistant_text(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text") or "" for b in content or []
                     if isinstance(b, dict) and b.get("type") == "text")


def load_code_session(path):
    """One .jsonl transcript -> a chat dict, or None if it has no human messages."""
    msgs, title, cwd, session = [], None, None, None
    with io.open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            t = d.get("type")
            session = session or d.get("sessionId")
            if t == "custom-title" and d.get("customTitle"):
                title = d["customTitle"]
                continue
            if t == "summary" and d.get("summary") and not title:
                title = d["summary"]
                continue
            if t not in ("user", "assistant"):
                continue
            if d.get("isMeta") or d.get("isSidechain") or d.get("isCompactSummary"):
                continue
            # Sessions an app starts through the Agent SDK (entrypoint sdk-cli, sdk-py, sdk-ts) are
            # automation, not the user at the keyboard.
            if str(d.get("entrypoint") or "").startswith("sdk"):
                continue
            cwd = cwd or d.get("cwd")
            msg = d.get("message") or {}
            at = parse_ts(d.get("timestamp"))
            if at is None:
                continue
            if t == "user":
                origin = d.get("origin") or {}
                if isinstance(origin, dict) and origin.get("kind") not in HUMAN_TURNS:
                    continue
                if d.get("turnOrigin") not in HUMAN_TURNS or d.get("promptSource") == "system":
                    continue
                text = clean_code_prompt(_code_user_text(msg.get("content")))
                if not text:
                    continue
                msgs.append({"role": "user", "at": at, "text": text})
            else:
                text = clean_text(_code_assistant_text(msg.get("content")))
                if text:
                    msgs.append({"role": "assistant", "at": at, "text": text})
    if not any(m["role"] == "user" for m in msgs):
        return None
    msgs.sort(key=lambda x: x["at"])
    sid = session or os.path.splitext(os.path.basename(path))[0]
    project = os.path.basename(cwd.rstrip("/\\")) if cwd else None
    return {
        "id": "cc-" + sid,
        "source": "claude-code",
        "title": make_title(title, msgs),
        "project": project or None,
        "messages": msgs,
    }


def load_code_dir(root):
    chats = []
    for path in sorted(glob.glob(os.path.join(root, "*", "*.jsonl")) + glob.glob(os.path.join(root, "*.jsonl"))):
        chat = load_code_session(path)
        if chat:
            chats.append(chat)
    return chats


# ---------------------------------------------------------------- build

def build(chats, year, tz=None, now=None):
    """Keep chats with a user message in `year` (local time), dedupe, sort, serialize."""
    seen, kept = set(), []
    for c in chats:
        if c["id"] in seen:
            continue
        if not any(m["role"] == "user" and local(m["at"], tz).year == year for m in c["messages"]):
            continue
        seen.add(c["id"])
        kept.append(c)
    kept.sort(key=lambda c: (c["messages"][0]["at"], c["id"]))
    sources = {}
    out = []
    for c in kept:
        sources[c["source"]] = sources.get(c["source"], 0) + 1
        out.append({
            "id": c["id"],
            "source": c["source"],
            "title": c["title"],
            "project": c["project"],
            "created": fmt_ts(c["messages"][0]["at"]),
            "updated": fmt_ts(c["messages"][-1]["at"]),
            "messages": [{"role": m["role"], "at": fmt_ts(m["at"]), "text": m["text"]} for m in c["messages"]],
        })
    now = now or datetime.now(timezone.utc)
    return {
        "version": VERSION,
        "year": year,
        "imported_at": fmt_ts(now),
        "sources": sources,
        "chats": out,
    }


def find_exports(search_dirs):
    """Likely claude.ai export zips/folders in the given folders, newest first."""
    hits = []
    for d in search_dirs:
        if not os.path.isdir(d):
            continue
        for p in glob.glob(os.path.join(d, "*")):
            base = os.path.basename(p).lower()
            if base.endswith(".zip") and ("claude" in base or base.startswith("data-")):
                try:
                    with zipfile.ZipFile(p) as zf:
                        if any(n.rsplit("/", 1)[-1] == "conversations.json" for n in zf.namelist()):
                            hits.append(p)
                except (zipfile.BadZipFile, OSError):
                    continue
            elif os.path.isdir(p) and os.path.isfile(os.path.join(p, "conversations.json")):
                hits.append(p)
            elif base == "conversations.json":
                hits.append(p)
    claude = []
    for h in hits:
        try:
            if export_kind(_read_export(h)) == "claude":
                claude.append(h)
        except (ValueError, OSError, zipfile.BadZipFile):
            continue
    claude.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return claude


def summarize(doc):
    chats = doc["chats"]
    yours = sum(1 for c in chats for m in c["messages"] if m["role"] == "user")
    lines = ["Imported %d chats from %d (%d of your messages)." % (len(chats), doc["year"], yours)]
    for src, n in sorted(doc["sources"].items()):
        lines.append("  %-12s %d chats" % (src, n))
    if chats:
        lines.append("First chat: %s  %s" % (chats[0]["created"][:10], chats[0]["title"]))
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI

def cmd_run(args):
    tz = parse_tz(args.tz)
    year = args.year or local(datetime.now(timezone.utc), tz).year
    chats, used = [], []
    for path in args.export or []:
        if not os.path.exists(path):
            print("Export not found: %s" % path, file=sys.stderr)
            return 2
        got = load_export(path)
        chats.extend(got)
        used.append("%s (%d chats)" % (path, len(got)))
    if not args.no_code:
        code_dir = os.path.expanduser(args.code_dir)
        if os.path.isdir(code_dir):
            got = load_code_dir(code_dir)
            chats.extend(got)
            used.append("%s (%d sessions)" % (code_dir, len(got)))
        elif args.code_dir != DEFAULT_CODE_DIR:
            print("Claude Code folder not found: %s" % code_dir, file=sys.stderr)
            return 2
    if not chats:
        print("Nothing to import. Pass --export with your claude.ai export (Settings > Privacy > Export data),\n"
              "or run where Claude Code keeps transcripts (~/.claude/projects).", file=sys.stderr)
        return 2
    doc = build(chats, year, tz)
    if not doc["chats"]:
        print("No chats with your messages in %d." % year, file=sys.stderr)
        return 3
    os.makedirs(args.dir, exist_ok=True)
    out = os.path.join(args.dir, "chats.json")
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    if args.json:
        print(json.dumps({"out": out, "year": year, "chats": len(doc["chats"]), "sources": doc["sources"],
                          "read": used}, indent=1))
    else:
        print("Read: " + "; ".join(used))
        print(summarize(doc))
        print("Wrote %s" % out)
    return 0


def cmd_find(args):
    dirs = args.where or [os.path.join(os.path.expanduser("~"), "Downloads"),
                          os.path.join(os.path.expanduser("~"), "Desktop"), "."]
    hits = find_exports(dirs)
    code = os.path.expanduser(DEFAULT_CODE_DIR)
    n_code = len(glob.glob(os.path.join(code, "*", "*.jsonl"))) if os.path.isdir(code) else 0
    if args.json:
        print(json.dumps({"exports": hits, "claude_code_dir": code if n_code else None,
                          "claude_code_sessions": n_code}, indent=1))
        return 0
    if hits:
        print("claude.ai exports found (newest first):")
        for h in hits:
            print("  " + h)
    else:
        print("No claude.ai export found. Get one: claude.ai > Settings > Privacy > Export data.\n"
              "The download link arrives by email; save the zip to Downloads.")
    print("Claude Code transcripts: %d sessions in %s" % (n_code, code) if n_code else
          "Claude Code transcripts: none found")
    return 0


def cmd_stats(args):
    path = os.path.join(args.dir, "chats.json")
    if not os.path.isfile(path):
        print("Run /wrapped-import first (no %s)." % path, file=sys.stderr)
        return 2
    with io.open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if args.json:
        print(json.dumps({"year": doc["year"], "chats": len(doc["chats"]), "sources": doc["sources"]}, indent=1))
    else:
        print(summarize(doc))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="importer.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd")

    def common(sp):
        sp.add_argument("--dir", default="wrapped", help="output folder (default: wrapped)")
        sp.add_argument("--json", action="store_true", help="print JSON")

    r = sub.add_parser("run", help="import your history into wrapped/chats.json")
    common(r)
    r.add_argument("--export", action="append", help="claude.ai export: the zip, its folder or conversations.json "
                                                     "(repeat for more than one)")
    r.add_argument("--code-dir", default=DEFAULT_CODE_DIR, help="Claude Code transcripts (default ~/.claude/projects)")
    r.add_argument("--no-code", action="store_true", help="skip Claude Code transcripts")
    r.add_argument("--year", type=int, help="the year to wrap (default: this year)")
    r.add_argument("--tz", default="local", help="'local' or an offset like -05:00 (decides which year a message is in)")

    f = sub.add_parser("find", help="look for a claude.ai export and Claude Code transcripts")
    f.add_argument("--where", action="append", help="folder to search (default: Downloads, Desktop, here)")
    f.add_argument("--json", action="store_true")

    s = sub.add_parser("stats", help="what is in wrapped/chats.json")
    common(s)

    args = p.parse_args(argv)
    if args.cmd == "run":
        try:
            return cmd_run(args)
        except (ValueError, FileNotFoundError, zipfile.BadZipFile) as e:
            print(str(e), file=sys.stderr)
            return 2
    if args.cmd == "find":
        return cmd_find(args)
    if args.cmd == "stats":
        return cmd_stats(args)
    p.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
