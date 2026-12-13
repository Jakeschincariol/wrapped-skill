#!/usr/bin/env python3
"""Make the synthetic test year. Everything here is invented.

Writes:
  tests/fixtures/export/conversations.json          a claude.ai-style export
  tests/fixtures/claude-code/candle-site/*.jsonl     two Claude Code transcripts
  tests/fixtures/wrapped/chats.json                  the importer's output (--year 2026 --tz -05:00)

The person (time zone -05:00) runs a candle side business, codes, trains, writes video scripts and
plans a trip to Japan (the longest chat). In January they start a budget app and Spanish lessons,
and both go quiet by February. They talk to Claude most at 11 PM and the question they ask most is
"can you make this shorter?".

Run from anywhere: python3 tests/fixtures/make_fixtures.py
"""

import importlib.util
import io
import json
import os
import random
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TZ = timezone(timedelta(hours=-5))
R = random.Random(2026)

SHORTER = ["Can you make this shorter?", "can you make this shorter?", "Can you make it shorter?",
           "could you make this shorter please?", "Can you make this shorter? It's too long."]

TOPICS = {
    "candle": {
        "titles": ["Candle shop pricing", "Wholesale pitch for candle shop", "Soy wax suppliers",
                   "Candle scent names", "Candle shop holiday launch", "Wax melt bundle idea",
                   "Candle shop product photos", "Write candle descriptions", "Candle shop email list",
                   "Craft fair booth for candles", "Candle shop margins"],
        "lines": ["I run a small candle shop on the side, help me price the new 8 oz soy candle.",
                  "What should I say to a boutique about wholesale candles?",
                  "Give me 3 options for scent names for the fall candle line.",
                  "Compare these soy wax suppliers for my candle shop.",
                  "Plan the holiday launch for the candle shop, I want to sell 300 candles.",
                  "Is a wax melt bundle a good idea for the shop?",
                  "Write product descriptions for the cedar and fig candle.",
                  "How many candles do I need for a craft fair booth?",
                  "What margin should a handmade candle shop aim for?"],
    },
    "code": {
        "titles": ["Fix React useEffect loop", "Python script to rename files", "Debug API error 401",
                   "Write a SQL query for orders", "Explain this TypeScript error", "Speed up my Python loop",
                   "React form validation", "Git merge conflict help"],
        "lines": ["My React component re-renders forever, here is the useEffect: useEffect(() => setCount(count + 1))",
                  "Write a python function that renames every file in a folder by date.",
                  "Why does the API return error 401 when the token looks right?",
                  "Write a SQL query that sums orders by month.",
                  "Explain this TypeScript error: Type 'string' is not assignable to type 'number'.",
                  "This python loop is slow, how do I speed it up?",
                  "How do I validate a React form without a library?",
                  "I have a git merge conflict in package.json, what do I do?"],
    },
    "fitness": {
        "titles": ["Weekly workout plan", "High protein meal plan", "Squat form check",
                   "Meal prep for the week", "Half marathon training", "Protein on a budget"],
        "lines": ["Build me a 4 day workout plan, I have dumbbells and a bench.",
                  "Make a high protein meal plan around 2,200 calories.",
                  "My squat hurts my knees, what am I doing wrong?",
                  "Plan a meal prep for the week with chicken and rice.",
                  "Give me a half marathon training plan for April.",
                  "Cheapest ways to hit 150 g of protein a day?"],
    },
    "scripts": {
        "titles": ["Hook for my video", "Script for a 30 second reel", "Rewrite this video script",
                   "YouTube intro script", "Caption for my reel"],
        "lines": ["Write a hook for my video about soy candles.",
                  "Write a 30 second reel script about my morning routine.",
                  "Rewrite this video script so it sounds like me.",
                  "Write a YouTube intro script, punchy, 15 seconds.",
                  "Write a caption for my reel with a question at the end."],
    },
    "japan": {
        "titles": ["Tokyo food spots", "Kyoto in two days", "Japan rail pass worth it", "Packing list for Japan"],
        "lines": ["Best food spots in Tokyo near Shibuya?",
                  "How do I see Kyoto in two days?",
                  "Is the Japan rail pass worth it for Tokyo, Kyoto and Osaka?",
                  "Make a packing list for Japan in late March."],
    },
    "misc": {
        "titles": ["Email to my landlord", "Birthday gift ideas", "Explain compound interest",
                   "Rewrite my LinkedIn bio", "What to cook tonight", "Summarize this article"],
        "lines": ["Write a polite email to my landlord about the broken heater.",
                  "Birthday gift ideas for my sister who likes hiking?",
                  "Explain compound interest like I'm 12.",
                  "Rewrite my LinkedIn bio, keep it short.",
                  "What can I cook tonight with eggs, spinach and rice?",
                  "Summarize this article in 5 bullet points."],
    },
}

FOLLOWUPS = ["Can you make this shorter?", "Give me 3 options.", "Thanks, that helps.", "Make it better.",
             "Actually, change the tone to casual.", "What would you do?", "Please add an example.",
             "Can you make this shorter?", "ok perfect", "Try again, less formal.", "Why?",
             "can you make it shorter?"]


def at_local(day, hour, minute, second=0):
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=TZ)


def pick_hour():
    # Night owl: 23 is the peak, 22 and 21 next, a daytime spread.
    return R.choices(
        [23, 22, 21, 20, 0, 1, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19],
        weights=[30, 18, 12, 6, 5, 2, 3, 4, 4, 3, 3, 3, 3, 3, 3, 4])[0]


def reply_for(text):
    t = text.lower()
    if "shorter" in t:
        return "Here's a shorter version, cut to the key points: " + " ".join(["clear"] * 12) + "."
    if "options" in t:
        return "Three options: 1) the simple one, 2) the bold one, 3) the safe one. I'd pick the first."
    return ("Sure. Here is a plan you can use. " + "It covers the steps, the timing and what to watch for. " * 4).strip()


def make_chat(cid, title, start, user_lines, gap_minutes=(1, 6)):
    msgs = []
    t = start
    for line in user_lines:
        msgs.append({"uuid": "%s-m%d" % (cid, len(msgs)), "sender": "human",
                     "created_at": t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                     "text": line, "content": [{"type": "text", "text": line}], "attachments": [], "files": []})
        t2 = t + timedelta(seconds=R.randint(15, 80))
        reply = reply_for(line)
        msgs.append({"uuid": "%s-m%d" % (cid, len(msgs)), "sender": "assistant",
                     "created_at": t2.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                     "text": "", "content": [{"type": "text", "text": reply}], "attachments": [], "files": []})
        t = t2 + timedelta(minutes=R.randint(*gap_minutes))
    return {"uuid": cid, "name": title,
            "created_at": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "updated_at": t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "account": {"uuid": "acct-0001"}, "chat_messages": msgs}


def days_between(a, b):
    out, d = [], a
    while d <= b:
        out.append(d)
        d += timedelta(days=1)
    return out


def build_export():
    convs = []
    n = [0]

    def cid():
        n[0] += 1
        return "c-%04d" % n[0]

    # Last year's chats: two that stay out, one that carries into 2026.
    convs.append(make_chat(cid(), "Gift ideas 2025", at_local(datetime(2025, 12, 10), 20, 5),
                           ["Gift ideas for my dad?", "Thanks."]))
    convs.append(make_chat(cid(), "Year end budget 2025", at_local(datetime(2025, 12, 20), 21, 30),
                           ["Help me total my 2025 spending."]))
    carry = make_chat(cid(), "New year plans", at_local(datetime(2025, 12, 30), 22, 10),
                      ["What should my goals be for 2026?"])
    # ...and a reply from the user on Jan 2 2026 keeps it in the year.
    later = at_local(datetime(2026, 1, 2), 23, 12)
    carry["chat_messages"].append({"uuid": carry["uuid"] + "-late", "sender": "human",
                                   "created_at": later.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                                   "text": "Ok, I want to launch the candle shop and learn Spanish this year.",
                                   "content": [{"type": "text", "text": "Ok, I want to launch the candle shop and "
                                                                       "learn Spanish this year."}],
                                   "attachments": [], "files": []})
    convs.append(carry)

    # The first chat of the year, Jan 3.
    convs.append(make_chat(cid(), "Morning routine ideas", at_local(datetime(2026, 1, 3), 9, 14),
                           ["Help me build a morning routine.", "Can you make this shorter?"]))

    # Unfinished project 1: the budget app (Jan 6 - Feb 2), never mentioned again.
    budget = [
        (datetime(2026, 1, 6), "Budget app idea", ["I want to build a budget app that tracks my expenses by category.",
                                                    "Let's start with the data model for the budget app.",
                                                    "Give me 3 options for the stack."]),
        (datetime(2026, 1, 9), "Budget app screens", ["Sketch the screens for the budget app: expenses, categories, monthly view.",
                                                       "Can you make this shorter?"]),
        (datetime(2026, 1, 14), "Budget app categories", ["Which expense categories should the budget app have by default?"]),
        (datetime(2026, 1, 21), "Budget app database", ["Write the SQL tables for the budget app expenses."]),
        (datetime(2026, 1, 27), "Budget app charts", ["How do I chart monthly expenses in the budget app?"]),
        (datetime(2026, 2, 2), "Budget app login", ["Add a login to the budget app. Is email magic link enough?"]),
    ]
    for day, title, lines in budget:
        convs.append(make_chat(cid(), title, at_local(day, 23, R.randint(0, 40)), lines))

    # Unfinished project 2: Spanish lessons (Jan 10 - Feb 14).
    spanish = [
        (datetime(2026, 1, 10), "Learn Spanish plan", ["I'm going to learn Spanish this year, make me a 12 week plan.",
                                                      "Make it better."]),
        (datetime(2026, 1, 17), "Spanish verbs lesson", ["Teach me the Spanish verbs ser and estar with examples."]),
        (datetime(2026, 1, 31), "Spanish lesson 3", ["Spanish lesson: past tense verbs, quiz me."]),
        (datetime(2026, 2, 14), "Spanish vocabulary", ["Give me 20 Spanish vocabulary words for restaurants."]),
    ]
    for day, title, lines in spanish:
        convs.append(make_chat(cid(), title, at_local(day, 22, R.randint(0, 50)), lines))

    # The longest chat: Plan my Japan trip, Mar 14 - Mar 22, every night.
    jp_lines = []
    jp_start = at_local(datetime(2026, 3, 14), 23, 5)
    japan = make_chat(cid(), "Plan my Japan trip", jp_start,
                      ["Plan my Japan trip: 10 days, Tokyo, Kyoto, Osaka, late March.",
                       "Can you make this shorter?", "Give me 3 options for Kyoto hotels."])
    for i, day in enumerate(days_between(datetime(2026, 3, 15), datetime(2026, 3, 22))):
        t = at_local(day, 23, 2)
        for j in range(7):
            line = R.choice(["What about day %d in Japan?" % (i + 2), "Add a food stop in Tokyo.",
                             "Can you make this shorter?", "Swap Osaka and Kyoto days.",
                             "Is the Japan rail pass worth it here?", "What's the budget so far?",
                             "Give me 3 options for dinner in Kyoto."])
            japan["chat_messages"].append({"uuid": "jp-%d-%d" % (i, j), "sender": "human",
                                           "created_at": t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                                           "text": line, "content": [{"type": "text", "text": line}],
                                           "attachments": [], "files": []})
            t2 = t + timedelta(seconds=40)
            japan["chat_messages"].append({"uuid": "jp-%d-%d-r" % (i, j), "sender": "assistant",
                                           "created_at": t2.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                                           "text": "", "content": [{"type": "text", "text": reply_for(line)}],
                                           "attachments": [], "files": []})
            t = t2 + timedelta(minutes=4)
    japan["chat_messages"][0]["attachments"] = [{"file_name": "japan-flights.pdf", "file_size": 1200,
                                                 "file_type": "pdf", "extracted_content": "flight AA 123"}]
    convs.append(japan)

    # The rest of the year, by topic. Candle and code run Mar - Dec; fitness, scripts, misc all year.
    plan = [("candle", 30, datetime(2026, 2, 20), datetime(2026, 12, 10)),
            ("code", 24, datetime(2026, 1, 12), datetime(2026, 12, 8)),
            ("fitness", 16, datetime(2026, 1, 4), datetime(2026, 11, 30)),
            ("scripts", 12, datetime(2026, 4, 1), datetime(2026, 12, 9)),
            ("japan", 4, datetime(2026, 2, 25), datetime(2026, 3, 12)),
            ("misc", 10, datetime(2026, 1, 15), datetime(2026, 12, 5))]
    for key, count, a, b in plan:
        t = TOPICS[key]
        span = (b - a).days
        for k in range(count):
            day = a + timedelta(days=int(span * k / max(1, count - 1)))
            title = t["titles"][k % len(t["titles"])]
            lines = [t["lines"][k % len(t["lines"])]]
            for _ in range(R.randint(0, 4)):
                lines.append(R.choice(FOLLOWUPS))
            if k % 3 == 0:
                lines.append(R.choice(SHORTER))
            hour = pick_hour()
            minute = 47 if (hour == 23 and k % 2 == 0) else R.randint(0, 59)
            convs.append(make_chat(cid(), title, at_local(day, hour, minute), lines))

    # One untitled chat (title comes from the first message), and one empty chat that is skipped.
    convs.append(make_chat(cid(), "", at_local(datetime(2026, 6, 6), 23, 47),
                           ["Can you make this shorter? Here is my bio for the candle shop about page."]))
    convs.append({"uuid": cid(), "name": "Empty", "created_at": "2026-06-07T03:00:00.000000Z",
                  "updated_at": "2026-06-07T03:00:00.000000Z", "chat_messages": []})
    return convs


def build_code_sessions():
    base = os.path.join(HERE, "claude-code", "candle-site")
    os.makedirs(base, exist_ok=True)
    cwd = "/Users/someone/projects/candle-site"

    def ts(d):
        return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % R.randint(0, 999)

    sessions = {
        "11111111-aaaa-4bbb-8ccc-000000000001": (at_local(datetime(2026, 10, 3), 23, 10), "Candle site product page", [
            "Build the product page for the candle shop site, one candle, add to cart.",
            "Can you make this shorter? The hero copy is too long.",
        ]),
        "11111111-aaaa-4bbb-8ccc-000000000002": (at_local(datetime(2026, 11, 20), 22, 40), None, [
            "Fix the checkout button on the candle site, it does nothing on mobile.",
        ]),
    }
    for sid, (start, title, lines) in sessions.items():
        rows = []
        t = start
        if title:
            rows.append({"type": "custom-title", "customTitle": title, "sessionId": sid})
        rows.append({"type": "queue-operation", "operation": "enqueue", "timestamp": ts(t), "sessionId": sid,
                     "content": lines[0]})
        for i, line in enumerate(lines):
            content = line if i == 0 else [{"type": "text", "text": line}]
            if i == 0:
                content = line + "\n<system-reminder>\nInternal note, not the user's words.\n</system-reminder>"
            rows.append({"type": "user", "isSidechain": False, "sessionId": sid, "cwd": cwd, "timestamp": ts(t),
                         "origin": {"kind": "human"}, "message": {"role": "user", "content": content}})
            t += timedelta(seconds=30)
            rows.append({"type": "assistant", "isSidechain": False, "sessionId": sid, "cwd": cwd, "timestamp": ts(t),
                         "message": {"role": "assistant", "content": [
                             {"type": "thinking", "thinking": "secret reasoning"},
                             {"type": "tool_use", "id": "tu1", "name": "Read", "input": {"file_path": "x"}}]}})
            t += timedelta(seconds=5)
            rows.append({"type": "user", "isSidechain": False, "sessionId": sid, "cwd": cwd, "timestamp": ts(t),
                         "message": {"role": "user", "content": [
                             {"type": "tool_result", "tool_use_id": "tu1", "content": "file body"}]}})
            t += timedelta(seconds=20)
            rows.append({"type": "assistant", "isSidechain": False, "sessionId": sid, "cwd": cwd, "timestamp": ts(t),
                         "message": {"role": "assistant", "content": [
                             {"type": "text", "text": "Done. I changed the page and checked it on a phone-sized screen."}]}})
            t += timedelta(minutes=3)
        # noise the importer must skip
        rows.append({"type": "user", "isMeta": True, "sessionId": sid, "cwd": cwd, "timestamp": ts(t),
                     "message": {"role": "user", "content": "meta caveat"}})
        rows.append({"type": "user", "sessionId": sid, "cwd": cwd, "timestamp": ts(t),
                     "message": {"role": "user", "content": "<command-name>/clear</command-name>"}})
        rows.append({"type": "user", "isSidechain": True, "sessionId": sid, "cwd": cwd, "timestamp": ts(t),
                     "message": {"role": "user", "content": "subagent prompt"}})
        rows.append({"type": "user", "sessionId": sid, "cwd": cwd, "timestamp": ts(t), "origin": {"kind": "human"},
                     "message": {"role": "user", "content": "<scheduled-task name=\"daily\">run the report"
                                                           "</scheduled-task>"}})
        rows.append({"type": "user", "sessionId": sid, "cwd": cwd, "timestamp": ts(t),
                     "origin": {"kind": "task-notification"}, "turnOrigin": "task_notification",
                     "message": {"role": "user", "content": "background job finished"}})
        rows.append({"type": "user", "sessionId": sid, "cwd": cwd, "timestamp": ts(t), "origin": {"kind": "human"},
                     "turnOrigin": "scheduled", "message": {"role": "user", "content": "scheduled run prompt"}})
        with io.open(os.path.join(base, sid + ".jsonl"), "w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")
            fh.write("not json\n")


def build_sdk_session():
    """An app's automated Agent SDK run: the importer must skip it."""
    base = os.path.join(HERE, "claude-code", "content-app")
    os.makedirs(base, exist_ok=True)
    sid = "22222222-aaaa-4bbb-8ccc-000000000003"
    rows = [{"type": "user", "sessionId": sid, "cwd": "/srv/content-app", "entrypoint": "sdk-cli",
             "permissionMode": "dontAsk", "timestamp": "2026-12-09T14:20:39.394Z",
             "message": {"role": "user", "content": "It is Wednesday. Draft today's brief."}},
            {"type": "assistant", "sessionId": sid, "cwd": "/srv/content-app", "entrypoint": "sdk-cli",
             "timestamp": "2026-12-09T14:21:00.000Z",
             "message": {"role": "assistant", "content": [{"type": "text", "text": "Brief drafted."}]}}]
    with io.open(os.path.join(base, sid + ".jsonl"), "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")


def main():
    os.makedirs(os.path.join(HERE, "export"), exist_ok=True)
    with io.open(os.path.join(HERE, "export", "conversations.json"), "w", encoding="utf-8") as fh:
        json.dump(build_export(), fh, indent=1)
        fh.write("\n")
    build_code_sessions()
    build_sdk_session()

    spec = importlib.util.spec_from_file_location("importer", os.path.join(ROOT, "wrapped-import", "importer.py"))
    imp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(imp)
    chats = imp.load_export(os.path.join(HERE, "export", "conversations.json"))
    chats += imp.load_code_dir(os.path.join(HERE, "claude-code"))
    doc = imp.build(chats, 2026, imp.parse_tz("-05:00"), now=datetime(2026, 12, 13, 15, 0, tzinfo=timezone.utc))
    os.makedirs(os.path.join(HERE, "wrapped"), exist_ok=True)
    with io.open(os.path.join(HERE, "wrapped", "chats.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print(imp.summarize(doc))


if __name__ == "__main__":
    main()
