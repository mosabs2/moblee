#!/usr/bin/env python3
"""Test suite for the tutor skill (0.17.0): scripts/tutor.py, its helper, and
the skill's own words in skills/tutor/.

Builds throwaway practice wikis in the system temp area and runs the helper
the way Claude's SessionStart hook would: the weekly tip only after the
first-week tour and a week, once a week, in the day's first conversation; a no
remembered for good; "no more tips" and "tips back on"; the tip given back
when the weekly card takes its place; silence outside a Moblee wiki and on any
error. It checks the Tutor page and the Index line the helper writes, and that
it agrees with the real first-week tour (scripts/first-days.py) about when the
tour is over. Then the words: the skill's trigger phrases do not take the
companion's, the build skill's or the learning path's; the gallery names no
person, place or private path and marks every entry honestly; and the pointer
lines in the companion, the last lesson, the docs and the rules file are there.
Last, the delete guard lets the assistant run the helper.

The helper is imported and its main() called; two cases run it as a separate
program on purpose (silence on error, and the guard).

Usage:  python3 tools/test-tutor.py
Prints a pass/fail table and exits non-zero on any failure. Nothing is
deleted: the practice folders are left in the temp area, paths printed.
"""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

PACK = pathlib.Path(__file__).resolve().parent.parent
SKILL = PACK / "skills" / "tutor"
SCRIPT = PACK / "scripts" / "tutor.py"
FIRST_DAYS = PACK / "scripts" / "first-days.py"
ROOT = pathlib.Path(tempfile.mkdtemp(prefix="tutor-test-"))
HOME = ROOT / "home"
HOME.mkdir()

rows, failures = [], 0


def check(group, label, ok, detail=""):
    global failures
    rows.append(("ok" if ok else "FAIL", group, label + ("" if ok or not detail else f" ({detail})")))
    if not ok:
        failures += 1


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


INDEX = """# Index

Last updated: [Date], initial setup.

## Domains

## Subfolder pages

- Wiki Operations: [[Habits and Tools]]

## Schema

- `CLAUDE.md`
"""


def wiki(name, index=True):
    v = ROOT / name
    (v / "wiki" / "Wiki Operations").mkdir(parents=True)
    if index:
        (v / "wiki" / "Index.md").write_text(INDEX)
    (v / "CLAUDE.md").write_text("# CLAUDE.md\n")
    (v / "VERSION").write_text("0.17.0\n")
    return v.resolve()


def d(n):
    return datetime.date(2026, 11, 2) + datetime.timedelta(days=n)


def call(mod, argv, cwd=None, tour=None, state=None, vault=None):
    """Run main(argv) as Claude would: (exit code, stdout). `vault` stands for
    the wiki the script sits in (MOBLEE_VAULT, as the tour's tests use it)."""
    os.environ["MOBLEE_TUTOR_STATE"] = str(state or (ROOT / "tutor.json"))
    os.environ["MOBLEE_FIRST_DAYS_STATE"] = str(tour or (ROOT / "no-tour.json"))
    if vault:
        os.environ["MOBLEE_VAULT"] = str(vault)
    else:
        os.environ.pop("MOBLEE_VAULT", None)
    out = io.StringIO()
    old_stdin = sys.stdin
    sys.stdin = io.StringIO(json.dumps({"hook_event_name": "SessionStart", "source": "startup",
                                        "cwd": str(cwd)}) if cwd else "")
    try:
        with contextlib.redirect_stdout(out):
            code = mod.main(list(argv))
    finally:
        sys.stdin = old_stdin
    return code, out.getvalue()


def hook(mod, vault, day, cwd=None, **kw):
    """One conversation starting in `cwd` (the wiki itself unless given) on day
    `day`, with the script in `vault`: the context, or None."""
    code, out = call(mod, ["--today", day.isoformat()], cwd=cwd or vault, vault=vault, **kw)
    if code != 0:
        return "EXIT %d" % code
    if not out.strip():
        return None
    try:
        hs = json.loads(out)["hookSpecificOutput"]
        return hs["additionalContext"] if hs.get("hookEventName") == "SessionStart" else "BAD SHAPE"
    except (ValueError, KeyError, TypeError):
        return "BAD SHAPE"


def cmd(mod, vault, *argv, day=None, **kw):
    args = ["--vault", str(vault)] + list(argv)
    if day is not None:
        args += ["--today", day.isoformat()]
    return call(mod, args, **kw)


def tour_record(path, vault, days, done=False, ended=None):
    path.write_text(json.dumps({"wikis": {str(vault): {
        "days": [x.isoformat() for x in days], "last_told": days[-1].isoformat() if days else None,
        "done": done, "ended": ended.isoformat() if ended else None}}}))


def page(vault):
    p = vault / "wiki" / "Wiki Operations" / "Tutor.md"
    return p.read_text() if p.exists() else ""


# ------------------------------------------------------------------ the weekly tip
def weekly(mod):
    g = "weekly"
    # No tour record at all: the first day the helper sees the wiki stands in.
    v = wiki("NoTour")
    st = ROOT / "s-notour.json"
    check(g, "first day seen: silent", hook(mod, v, d(0), state=st) is None)
    check(g, "day six: still the first week, silent", hook(mod, v, d(6), state=st) is None)
    ctx = hook(mod, v, d(7), state=st)
    check(g, "day seven: the tip is given", bool(ctx) and "this week's tip is due" in ctx, repr(ctx)[:80])
    check(g, "the tip asks for one line at the end of the first reply",
          bool(ctx) and "FIRST reply" in ctx and "one short line" in ctx)
    check(g, "the tip says how to record a no and no more tips",
          bool(ctx) and "--said-no" in ctx and "--no-more-tips" in ctx and "--later" in ctx)
    check(g, "a second conversation the same day: silent", hook(mod, v, d(7), state=st) is None)
    check(g, "the next day: silent", hook(mod, v, d(8), state=st) is None)
    check(g, "six days after the tip: silent", hook(mod, v, d(13), state=st) is None)
    check(g, "seven days after the tip: given again", bool(hook(mod, v, d(14), state=st)))
    check(g, "a week away, then back: given on the first day back", bool(hook(mod, v, d(30), state=st)))
    rec = json.loads(st.read_text())["wikis"][str(v)]
    check(g, "the record keeps the last tip's date", rec.get("last_tip") == d(30).isoformat(), str(rec))

    # A tour still running: silent whatever the dates.
    v = wiki("TourRunning")
    tour = ROOT / "tour-running.json"
    tour_record(tour, v, [d(0), d(3), d(9)])
    st = ROOT / "s-running.json"
    check(g, "tour on day three of five, three weeks in: silent",
          hook(mod, v, d(21), state=st, tour=tour) is None)
    tour_record(tour, v, [d(0), d(3), d(9), d(12), d(21)])
    check(g, "tour's fifth day is today: silent", hook(mod, v, d(21), state=st, tour=tour) is None)
    check(g, "tour counted five days and today is a new one: the tour is over, tip given",
          bool(hook(mod, v, d(22), state=st, tour=tour)))

    # Tour finished early in the week: the tip waits for the week from its first day.
    v = wiki("TourDone")
    tour = ROOT / "tour-done.json"
    tour_record(tour, v, [d(0), d(1), d(2), d(3), d(4)], done=True, ended=d(5))
    st = ROOT / "s-done.json"
    check(g, "tour over on day five: silent until a week from its first day",
          hook(mod, v, d(5), state=st, tour=tour) is None and hook(mod, v, d(6), state=st, tour=tour) is None)
    check(g, "a week from the tour's first day: tip given", bool(hook(mod, v, d(7), state=st, tour=tour)))

    # "Stop the tour" on day two counts as the tour being over.
    v = wiki("TourStopped")
    tour = ROOT / "tour-stopped.json"
    tour_record(tour, v, [d(0), d(1)], done=True, ended=d(1))
    st = ROOT / "s-stopped.json"
    check(g, "tour stopped on day two: silent in the first week", hook(mod, v, d(3), state=st, tour=tour) is None)
    check(g, "tour stopped: tip a week after it began", bool(hook(mod, v, d(7), state=st, tour=tour)))


def with_real_tour(mod):
    """The real first-week tour and the tip agree about when the tour is over."""
    g = "with tour"
    fd = load(FIRST_DAYS, "first_days")
    v = wiki("RealTour")
    tour = ROOT / "real-tour.json"
    st = ROOT / "s-real.json"

    class FakeDate(datetime.date):
        current = d(0)

        @classmethod
        def today(cls):
            return cls.current

    class FakeDatetime:
        date = FakeDate

    fd.datetime = FakeDatetime
    told = []
    for n in range(0, 12):
        FakeDate.current = d(n)
        os.environ["MOBLEE_VAULT"] = str(v)
        os.environ["MOBLEE_FIRST_DAYS_STATE"] = str(tour)
        out = io.StringIO()
        old = sys.stdin
        sys.stdin = io.StringIO(json.dumps({"hook_event_name": "SessionStart", "cwd": str(v)}))
        try:
            with contextlib.redirect_stdout(out):
                fd.main([])
        finally:
            sys.stdin = old
        tour_spoke = bool(out.getvalue().strip())
        tip = hook(mod, v, d(n), state=st, tour=tour)
        told.append((n, tour_spoke, bool(tip)))
    check(g, "the tour speaks on days 0 to 4 and the tip never on those days",
          all(t and not p for n, t, p in told if n < 5), str(told))
    check(g, "never both on one day", not any(t and p for _, t, p in told), str(told))
    first_tip = [n for n, _, p in told if p]
    check(g, "the first tip comes a week after the tour began", first_tip[:1] == [7], str(first_tip))
    check(g, "and only one tip in those twelve days", len(first_tip) == 1, str(first_tip))


# ------------------------------------------------------------------ answers
def answers(mod):
    g = "answers"
    v = wiki("Answers")
    st = ROOT / "s-answers.json"
    hook(mod, v, d(0), state=st)
    ctx = hook(mod, v, d(7), state=st)
    check(g, "a tip on day seven", bool(ctx))

    code, out = cmd(mod, v, "--said-no", "running chart", day=d(7), state=st)
    text = page(v)
    check(g, "--said-no makes the Tutor page and adds the line",
          code == 0 and "- 9 November 2026: running chart" in text, out + text[-200:])
    check(g, "the Tutor page starts with tips on", text.startswith("---\ntips: on\n---\n"))
    code, out = cmd(mod, v, "--said-no", "Running  chart", day=d(8), state=st)
    check(g, "the same no twice is written once", page(v).count("running chart") == 1 and "already" in out, out)
    ctx = hook(mod, v, d(14), state=st)
    check(g, "the next tip lists the no as never to be offered",
          bool(ctx) and "Never offer any of these" in ctx and "running chart" in ctx, repr(ctx)[:120])

    # --later: the weekly card took the line's place.
    code, out = cmd(mod, v, "--later", day=d(14), state=st)
    check(g, "--later gives the tip back", code == 0 and "wait" in out, out)
    check(g, "after --later, a later conversation the same day stays silent",
          hook(mod, v, d(14), state=st) is None)
    check(g, "after --later, the tip comes the next day", bool(hook(mod, v, d(15), state=st)))
    check(g, "and not again the day after", hook(mod, v, d(16), state=st) is None)

    # no more tips, and back on
    code, out = cmd(mod, v, "--no-more-tips", state=st)
    check(g, "--no-more-tips switches tips off on the page",
          code == 0 and "tips: off" in page(v) and "tips back on" in out, out)
    check(g, "tips off: silent even when a tip is due", hook(mod, v, d(40), state=st) is None)
    code, out = cmd(mod, v, "--status", day=d(41), state=st)
    check(g, "--status says tips are off", "off" in out, out)
    code, out = cmd(mod, v, "--no-more-tips", state=st)
    check(g, "--no-more-tips twice says so and changes nothing", "already off" in out, out)
    code, out = cmd(mod, v, "--tips-on", state=st)
    check(g, "--tips-on switches them back", code == 0 and "tips: on" in page(v), out)
    check(g, "tips on again: the next due tip is given", bool(hook(mod, v, d(41), state=st)))
    check(g, "the page kept its lines through the switches", "running chart" in page(v))

    # tips off on a wiki with no Tutor page yet
    v2 = wiki("OffFirst")
    code, out = cmd(mod, v2, "--no-more-tips", state=st)
    check(g, "--no-more-tips with no page yet makes it, switched off",
          code == 0 and page(v2).startswith("---\ntips: off\n---\n") and "## Said no to" in page(v2))

    code, out = cmd(mod, v, "--status", day=d(42), state=st)
    check(g, "--status names the next date", "next is due on 20 December 2026" in out, out)


# ------------------------------------------------------------------ the page
def the_page(mod):
    g = "page"
    v = wiki("Page")
    st = ROOT / "s-page.json"
    hook(mod, v, d(0), state=st)
    code, out = cmd(mod, v, "--built", "Tide Times", day=d(1), state=st)
    check(g, "--built refuses until the note is written",
          code == 1 and "Write the How I built note first" in out and page(v) == "", out)
    notes = v / "wiki" / "How I Built"
    notes.mkdir(parents=True)
    (notes / "How I built Tide Times.md").write_text("# How I built Tide Times\n")
    code, out = cmd(mod, v, "--built", "Tide Times", day=d(1), state=st)
    text = page(v)
    check(g, "--built adds a dated line linking the note",
          code == 0 and "- 3 November 2026: Tide Times ([[How I built Tide Times]])" in text, text)
    check(g, "the empty section's italic note goes when its first line comes",
          "*(One dated line per finished thing" not in text
          and "*(One dated line per thing tried" in text)
    index = (v / "wiki" / "Index.md").read_text()
    check(g, "the first note adds the How I Built line under Subfolder pages",
          index.count("How I Built") == 1
          and index.index("How I Built") < index.index("## Schema")
          and index.index("How I Built") > index.index("## Subfolder pages"), index)
    (notes / "How I built Gym Log.md").write_text("# How I built Gym Log\n")
    code, out = cmd(mod, v, "--built", "Gym Log", day=d(9), state=st)
    text = page(v)
    check(g, "a second thing goes below the first", text.index("Tide Times") < text.index("Gym Log"))
    check(g, "the Index line is added once", (v / "wiki" / "Index.md").read_text().count("How I Built") == 1)
    code, out = cmd(mod, v, "--built", "Tide Times", day=d(10), state=st)
    check(g, "the same thing built twice is listed once", page(v).count("Tide Times (") == 1, out)
    code, out = cmd(mod, v, "--tried", "a news brief", day=d(10), state=st)
    text = page(v)
    check(g, "--tried adds a line under Tried",
          code == 0 and "- 12 November 2026: a news brief" in text
          and text.index("## Tried") < text.index("a news brief") < text.index("## Said no to"), text)
    code, out = cmd(mod, v, "--built", "a/b", state=st)
    check(g, "a name that cannot be a page name is refused", code == 1 and "Nothing was changed" in out, out)
    heads = [l for l in page(v).split("\n") if l.startswith("## ")]
    check(g, "the page keeps its three sections in order",
          heads == ["## Built", "## Tried", "## Said no to"], str(heads))
    check(g, "the page links back to the Index", "[[Index]]" in page(v))
    ctx = hook(mod, v, d(30), state=st)
    check(g, "the tip lists what was built and tried",
          bool(ctx) and "Built so far" in ctx and "Tide Times" in ctx and "a news brief" in ctx,
          repr(ctx)[:120])
    # the owner's own lines on the page are kept
    p = v / "wiki" / "Wiki Operations" / "Tutor.md"
    p.write_text(p.read_text() + "\nA line of the owner's own.\n")
    cmd(mod, v, "--said-no", "a quiz", day=d(31), state=st)
    check(g, "a line the owner wrote is kept", "A line of the owner's own." in page(v))

    # (0.17.0 review) the page and the Index keep their mode, and a page that
    # is a link stays a link, with the file it points at written
    p.chmod(0o644)
    cmd(mod, v, "--tried", "a recipe box", day=d(32), state=st)
    check(g, "the Tutor page keeps its mode (not left at 0600)",
          (p.stat().st_mode & 0o777) == 0o644, oct(p.stat().st_mode & 0o777))
    w = wiki("Linked page")
    elsewhere = ROOT / "linked-tutor-page.md"
    elsewhere.write_text(mod.PAGE_TEMPLATE)
    elsewhere.chmod(0o640)
    lp = w / "wiki" / "Wiki Operations" / "Tutor.md"
    lp.parent.mkdir(parents=True, exist_ok=True)
    lp.symlink_to(elsewhere)
    (w / "wiki" / "Index.md").chmod(0o664)
    notes2 = w / "wiki" / "How I Built"
    notes2.mkdir(parents=True)
    (notes2 / "How I built Tide Times.md").write_text("# How I built Tide Times\n")
    code, out = cmd(mod, w, "--built", "Tide Times", day=d(1), state=ROOT / "s-linked.json")
    check(g, "a Tutor page that is a link stays a link, and the file it points at is written",
          code == 0 and lp.is_symlink() and "Tide Times" in elsewhere.read_text(), out)
    check(g, "and it keeps its mode", (elsewhere.stat().st_mode & 0o777) == 0o640,
          oct(elsewhere.stat().st_mode & 0o777))
    check(g, "the Index, when the line is added, keeps its mode",
          ((w / "wiki" / "Index.md").stat().st_mode & 0o777) == 0o664,
          oct((w / "wiki" / "Index.md").stat().st_mode & 0o777))


# ------------------------------------------------------------------ silence
def silence(mod):
    g = "silence"
    v = wiki("NoIndex", index=False)
    st = ROOT / "s-silence.json"
    hook(mod, v, d(0), state=st)
    check(g, "a folder with no wiki/Index.md: not a Moblee wiki, silent",
          hook(mod, v, d(20), state=st) is None)
    v = wiki("Elsewhere")
    other = ROOT / "code-project"
    other.mkdir()
    hook(mod, v, d(0), state=st)
    check(g, "a conversation in another folder: silent, and no day used",
          hook(mod, v, d(20), cwd=other, state=st) is None
          and json.loads(st.read_text())["wikis"][str(v)]["last_seen"] == d(0).isoformat())
    sub = v / "wiki" / "Wiki Operations"
    check(g, "a conversation started in a folder inside the wiki counts as the wiki",
          bool(hook(mod, v, d(20), cwd=sub, state=st)))
    os.environ["MOBLEE_NO_TOUR"] = "1"
    try:
        check(g, "MOBLEE_NO_TOUR (a test run): silent", hook(mod, v, d(60), state=st) is None)
    finally:
        os.environ.pop("MOBLEE_NO_TOUR", None)
    bad = ROOT / "s-bad.json"
    bad.write_text("{not json")
    check(g, "a damaged record is started afresh, quietly", hook(mod, v, d(80), state=bad) is None)
    rec = json.loads(bad.read_text())
    check(g, "and is whole again", str(v) in rec.get("wikis", {}))
    # a record that cannot be written: run as a separate program, nothing printed
    as_dir = ROOT / "a-folder"
    as_dir.mkdir()
    env = dict(os.environ, HOME=str(HOME), MOBLEE_TUTOR_STATE=str(as_dir),
               MOBLEE_FIRST_DAYS_STATE=str(ROOT / "none.json"), MOBLEE_VAULT=str(v))
    p = subprocess.run([sys.executable, str(SCRIPT), "--today", d(90).isoformat()],
                       input=json.dumps({"cwd": str(v)}), capture_output=True, text=True,
                       env=env, timeout=20)
    check(g, "an error as a separate program: exit 0, nothing printed",
          p.returncode == 0 and p.stdout == "" and p.stderr == "", p.stdout + p.stderr)
    env.pop("MOBLEE_VAULT", None)
    p = subprocess.run([sys.executable, str(SCRIPT)], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=20)
    check(g, "the pack's own copy, outside any wiki: exit 0, nothing printed",
          p.returncode == 0 and p.stdout == "" and p.stderr == "")


# ------------------------------------------------------------------ the words
def front(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    meta = {}
    for line in (m.group(1).split("\n") if m else []):
        k, _, val = line.partition(":")
        meta[k.strip()] = val.strip()
    return meta, text


def phrases(desc):
    """The quoted trigger phrases before "Do not trigger", normalised."""
    head = desc.split("Do not trigger", 1)[0]
    out = []
    for p in re.findall(r"\"([^\"]+)\"", head):
        p = p.lower().replace("…", "").replace("...", "").strip(" .,")
        p = re.sub(r"\b(x|y)\b", "", p)
        out.append(" ".join(p.split()))
    return [p for p in out if p]


def words(mod):
    g = "words"
    meta, text = front(SKILL / "SKILL.md")
    check(g, "the skill is named tutor", meta.get("name") == "tutor")
    desc = meta.get("description", "")
    mine = phrases(desc)
    for must in ("show me what it can do", "what can people build with this", "teach me",
                 "i've got an idea", "how do i make", "no more tips"):
        check(g, f"triggers on \"{must}\"", must in mine, str(mine))
    companion = phrases(front(PACK / "skills" / "companion" / "SKILL.md")[0].get("description", ""))
    build = phrases(front(PACK / "skills" / "build" / "SKILL.md")[0].get("description", ""))
    check(g, "the companion's and build's phrases were read", len(companion) > 20 and len(build) > 5)
    clash = [(a, b) for a in mine for b in companion + build
             if a == b or (len(a) > 6 and a in b) or (len(b) > 6 and b in a)]
    check(g, "no trigger phrase is the companion's or the build skill's", not clash, str(clash))
    check(g, "\"lesson\" is not a trigger", not any("lesson" in p for p in mine))
    tail = desc.split("Do not trigger", 1)[-1] if "Do not trigger" in desc else ""
    for handed in ("guide me", "show me everything", "what can my wiki do", "lesson", "build me"):
        check(g, f"\"{handed}\" is named as someone else's", handed in tail.lower())
    for other in ("companion", "build", "learning path"):
        check(g, f"the skill says how it hands over to the {other}", other in text.lower())

    # the gallery
    gal = (SKILL / "gallery.md").read_text(encoding="utf-8")
    entries = re.split(r"\n## ", gal)[1:]
    check(g, "the gallery has the eleven kinds of thing", len(entries) == 11, str(len(entries)))
    kinds = ("Moblee does this today.", "Moblee does this with a free account of your own.",
             "Needs something outside Moblee.")
    for e in entries:
        title = e.split("\n", 1)[0]
        ok = all(f"**{k}:**" in e for k in ("It started with", "How long", "Cost", "Needs"))
        ok = ok and any(k.rstrip(".").lower() in e.lower() for k in kinds)
        check(g, f"gallery: \"{title}\" has its five lines", ok)
    outside = [e.split("\n", 1)[0] for e in entries if "needs something outside moblee" in e.lower()]
    check(g, "the gallery is honest that some need something outside Moblee", len(outside) >= 2,
          str(outside))
    check(g, "the club website with sign-in is marked as needing outside services",
          any("sign-in" in t.lower() for t in outside), str(outside))
    leaks = re.findall(r"/Users/|/home/|~/|[\w.-]+@[\w-]+\.\w+|https?://|\b\d{3}[ -]?\d{3,4}[ -]?\d{4}\b", gal)
    check(g, "the gallery has no private path, address or number", not leaks, str(leaks))
    allowed = {"Moblee", "Moblee's", "Mac", "Mac's", "Claude", "Claude's", "ChatGPT", "GitHub",
               "Tailscale's", "Tailscale", "ElevenLabs", "Hub", "Hub's", "PDF", "PDFs", "Word",
               "PowerPoint", "Excel", "Terminal", "Keychain", "Google", "News", "Trip",
               "Video", "Alerts", "Jobs", "Reach", "I", "I'll", "I'm", "Here's"}
    names = []
    for line in gal.split("\n"):
        body = re.sub(r"`[^`]*`", " ", line)
        for m in re.finditer(r"(?<![\w'])([A-Z][\w']*)", body):
            word = m.group(1)
            before = body[:m.start()].rstrip(" *\"-#(")
            if before == "" or before.endswith((".", ":", "!", "?")):
                continue      # the start of a sentence, a heading or a list line
            if word not in allowed:
                names.append(word)
    check(g, "the gallery names no person or place (every capitalised word is a product or a "
             "sentence start)", not names, str(sorted(set(names))))

    tmpl = (SKILL / "note-template.md").read_text(encoding="utf-8")
    for part in ("What was asked", "The steps", "Say this next time", "To change it"):
        check(g, f"the note has \"{part}\"", f"**{part}.**" in tmpl)
    check(g, "the note links to the Tutor page", "[[Tutor]]" in tmpl)

    check(g, "the skill says which questions the owner will see",
          "What the owner will see" in text and "Keychain" in text and "Moblee app" in text)
    check(g, "the skill gives one sentence after each step",
          "one plain sentence on what that step did and why" in text)

    # pointer lines elsewhere in the pack
    comp = (PACK / "skills" / "companion" / "SKILL.md").read_text(encoding="utf-8")
    check(g, "the companion's offer points to the tutor", "is the `tutor` skill's" in comp)
    lp = (PACK / "learning-path" / "Moblee Learning Path.md").read_text(encoding="utf-8")
    last = lp.split("## Lesson 32", 1)[-1].split("## Progress", 1)[0]
    check(g, "the last lesson points to the tutor", "the tutor builds it with you" in last)
    rules = (PACK / "vault-template" / "CLAUDE.md").read_text(encoding="utf-8")
    check(g, "the rules file names the tutor's words",
          "**The tutor.**" in rules and "\"I've got an idea\"" in rules and "no more tips" in rules)
    docs = "".join(p.read_text(encoding="utf-8") for p in sorted((PACK / "docs").glob("*.md")))
    check(g, "the docs tell owners what to say", "\"show me what it can do\"" in docs
          and "\"I've got an idea\"" in docs)
    readme = (PACK / "skills" / "README.md").read_text(encoding="utf-8")
    check(g, "the skills README lists the tutor", "**`tutor/`**" in readme)

    # the rules file's sections still all known to the updater
    pm = load(PACK / "scripts" / "patch-claude-md.py", "patch_claude_md")
    known = pm.load_known()
    _pre, sections = pm.split_sections(rules)
    body = dict(sections).get("The companion")
    key = pm.heading_key("The companion")
    check(g, "the companion section as shipped is a body the updater knows",
          body is not None and pm.digest_body(body) in known.get(key, set()))


# ------------------------------------------------------------------ the guard
def guard():
    g = "guard"
    guard_py = PACK / "safety" / "bash-guard.py"
    v = wiki("Guarded")
    (v / "wiki" / "Wiki Operations" / "Habits and Tools.md").write_text("# Habits\n")
    home = ROOT / "guard-home"
    (v / "scripts").mkdir()
    shutil.copy2(SCRIPT, v / "scripts" / "tutor.py")
    (home / ".config" / "moblee").mkdir(parents=True)
    (home / ".config" / "moblee" / "vault-path").write_text(str(v) + "\n")
    env = dict(os.environ, HOME=str(home))
    for label, command in (
            ("--said-no", "python3 scripts/tutor.py --said-no \"running chart\""),
            ("--no-more-tips", "python3 scripts/tutor.py --no-more-tips"),
            ("--built", "python3 scripts/tutor.py --built \"Tide Times\""),
            ("--later", "python3 scripts/tutor.py --later"),
            ("by full path", f"python3 \"{v / 'scripts' / 'tutor.py'}\" --tried \"a news brief\"")):
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(v)}
        p = subprocess.run([sys.executable, str(guard_py)], input=json.dumps(payload),
                           capture_output=True, text=True, env=env, timeout=30)
        check(g, f"the delete guard lets the assistant run tutor.py {label}", p.returncode == 0,
              p.stderr.strip()[:160])
    # and run from the wiki as the assistant runs it, the copy finds its own wiki
    run_env = dict(env, MOBLEE_TUTOR_STATE=str(ROOT / "s-guard.json"))
    run_env.pop("MOBLEE_VAULT", None)
    p = subprocess.run([sys.executable, "scripts/tutor.py", "--said-no", "running chart"], cwd=str(v),
                       capture_output=True, text=True, env=run_env, timeout=20)
    check(g, "the wiki's own copy, run from the wiki, writes that wiki's Tutor page",
          p.returncode == 0 and "running chart" in page(v), p.stdout + p.stderr)


def registration():
    """safety/install-safety.py enters the tip as a second SessionStart hook,
    after the tour, once, the 0.17.0 way: through the launcher in Moblee's
    runtime folder outside the wiki, naming the wiki's script by its full
    path. Skipped (and said so) while that script does not yet know the tip."""
    g = "register"
    home = ROOT / "reg-home"
    vault = wiki("Registered")
    (vault / "scripts").mkdir()
    for name in ("first-days.py", "turn-end-commit.py", "tutor.py"):
        (vault / "scripts" / name).write_text("# stand-in\n")
    settings = home / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"hooks": {"SessionStart": [
        {"matcher": "startup", "hooks": [{"type": "command", "command": "echo owner-hook"}]}]}}))
    old_home = os.environ.get("HOME")
    os.environ["HOME"] = str(home)
    os.environ.pop("MOBLEE_BACKUP", None)
    try:
        safety = load(PACK / "safety" / "install-safety.py", "install_safety")
        if not hasattr(safety, "TUTOR_IN_VAULT"):
            rows.append(("skip", g, "install-safety.py does not register the weekly tip yet"))
            return

        def go(v):
            out = io.StringIO()
            old = sys.argv
            sys.argv = ["install-safety.py", "--vault", str(v), "--assistant", "claude"]
            try:
                with contextlib.redirect_stdout(out):
                    code = safety.main()
            except SystemExit as e:
                code = e.code
            finally:
                sys.argv = old
            return code, out.getvalue()

        def cmds():
            data = json.loads(settings.read_text())
            # shlex quotes a path only where it needs it; read the words, not the quotes
            return [h.get("command", "").replace("'", "") for gr in data["hooks"].get("SessionStart", [])
                    for h in gr.get("hooks", [])]

        code, out = go(vault)
        c = cmds()
        tip = [x for x in c if x.endswith("tutor.py")]
        tour = [x for x in c if x.endswith("first-days.py")]
        launcher = str(safety.runtime_dir() / safety.LAUNCHER_NAME)
        check(g, "install-safety exits 0", code == 0, out[-300:])
        check(g, "the tip is entered as a SessionStart hook naming the wiki's script by its full path",
              len(tip) == 1 and str(vault / "scripts" / "tutor.py") in tip[0], json.dumps(c))
        check(g, "and it runs through the launcher outside the wiki, which runs Moblee's own copy",
              len(tip) == 1 and tip[0].startswith("python3 " + launcher + " ")
              and (safety.runtime_dir() / "tutor.py").is_file(), json.dumps(c))
        check(g, "after the owner's own hook and the tour",
              c and c[0] == "echo owner-hook" and tour and c.index(tour[0]) < c.index(tip[0]))
        check(g, "the run says so in plain words", "weekly tip" in out)
        code, out = go(vault)
        check(g, "a second run enters nothing twice",
              sum(1 for x in cmds() if x.endswith("tutor.py")) == 1 and "already registered" in out)
        old = [x for x in cmds() if x.endswith("tutor.py")][0].replace("python3 " + launcher + " ", "python3 ")
        data = json.loads(settings.read_text())
        for gr in data["hooks"]["SessionStart"]:
            for h in gr.get("hooks", []):
                if h.get("command", "").replace("'", "").endswith("tutor.py"):
                    h["command"] = old
        settings.write_text(json.dumps(data))
        code, out = go(vault)
        tip = [x for x in cmds() if x.endswith("tutor.py")]
        check(g, "an entry that runs the wiki's own copy is pointed at the launcher in place, not doubled",
              len(tip) == 1 and tip[0].startswith("python3 " + launcher + " ") and "weekly tip" in out, json.dumps(tip))
    finally:
        if old_home is not None:
            os.environ["HOME"] = old_home


def main():
    os.environ["HOME"] = str(HOME)
    mod = load(SCRIPT, "tutor")
    weekly(mod)
    with_real_tour(mod)
    answers(mod)
    the_page(mod)
    silence(mod)
    words(mod)
    guard()
    registration()

    width = max(len(r[2]) for r in rows)
    print("%-4s %-10s %s" % ("", "group", "case"))
    for status, group, label in rows:
        print("%-4s %-10s %-*s" % (status, group, width, label))
    print()
    print("cases: %d   failures: %d" % (len(rows), failures))
    print("practice folders left in place: %s" % ROOT)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
