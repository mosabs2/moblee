#!/usr/bin/env python3
"""tutor.py — the tutor's small helper: the weekly tip, and the Tutor page.

It does two jobs for the `tutor` skill, and nothing else.

INSTALLATION
    A copy lives inside the wiki, at

        <wiki>/scripts/tutor.py

    copied there by the installer and the updater beside first-days.py, for
    the by-hand commands below. The weekly tip runs from Moblee's runtime
    folder outside the wiki (scripts/install-runtime.py lays it down), and is
    registered by safety/install-safety.py as a second SessionStart hook for
    Claude, exactly as the first-week tour is, through the launcher that
    checks every file there before it runs one:

        python3 "<runtime folder>/moblee-run.py" "<wiki>/scripts/tutor.py"

    The launcher runs its own copy and passes the wiki on as MOBLEE_VAULT.
    Run by hand, the wiki's copy takes the wiki to be the folder its own
    folder sits in, as the other in-wiki scripts do.

THE WEEKLY TIP
    Run with no arguments, it is a SessionStart hook in the same shape as the
    first-week tour (scripts/first-days.py). Once the five-day tour is over and
    a week has passed since it began, it asks the assistant, at most once a
    week, to add one line to the first reply of the day: an offer to show the
    owner how to make one thing, fitted to what they have been doing. On every
    other day it prints nothing.

    It speaks only when all of these hold:
      * the conversation started in this wiki or a folder inside it (Claude
        sends the folder as "cwd"; the hook runs for every conversation on the
        Mac, so one in another folder neither hears a tip nor counts);
      * the owner has not said "no more tips" (the Tutor page's frontmatter
        says `tips: off`);
      * the first-week tour is over: its record says it ended, or it has
        counted five days and today is not one of them. With no tour record at
        all, the first day this helper saw the wiki stands in for the tour's
        first day;
      * seven days have passed since the tour's first day;
      * seven days have passed since the last tip;
      * this is the first conversation of the day in this wiki.

    What it prints is the documented SessionStart shape:
        {"hookSpecificOutput": {"hookEventName": "SessionStart",
                                "additionalContext": "<the instruction>"}}
    No network, no subprocess. On any error at all it prints nothing and exits
    0, so a conversation never waits on it and never sees an error from it.

    Its record: ~/.config/moblee/state/tutor.json, keyed by the wiki's
    resolved path:
        {"wikis": {"<path>": {"first_seen": "2026-11-01", "last_seen": "...",
                              "last_tip": "...", "prev_tip": "..."}}}
    It reads, and never writes, the tour's record
    (~/.config/moblee/state/first-days.json). MOBLEE_TUTOR_STATE,
    MOBLEE_FIRST_DAYS_STATE and MOBLEE_VAULT override the two files and the
    wiki; MOBLEE_NO_TOUR silences it, as it silences the tour.

THE TUTOR PAGE
    wiki/Wiki Operations/Tutor.md records what the owner has built, tried and
    said no to with the tutor, so the next suggestion builds on the last. The
    page is made the first time it is needed and only ever added to.

BY HAND (from the wiki; --vault names another)
    python3 scripts/tutor.py --built "Tide Times"   a thing is finished; its note
                                                    wiki/How I Built/How I built Tide Times.md
                                                    must be written first
    python3 scripts/tutor.py --tried "a news brief" something the owner tried
    python3 scripts/tutor.py --said-no "running chart"
                                                    a no to a tip: never offered again
    python3 scripts/tutor.py --no-more-tips         the owner said "no more tips"
    python3 scripts/tutor.py --tips-on              the owner wants tips again
    python3 scripts/tutor.py --later                today's tip gave way (to the weekly
                                                    card): it waits for another day
    python3 scripts/tutor.py --status               where the tips stand
    python3 scripts/tutor.py --preview              print the tip's note, count nothing

Python 3.9, standard library only.
"""
from __future__ import annotations

import argparse
import datetime
import fcntl
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

TOUR_DAYS = 5
WAIT_DAYS = 7
PAGE_REL = Path("wiki") / "Wiki Operations" / "Tutor.md"
NOTES_REL = Path("wiki") / "How I Built"
INDEX_REL = Path("wiki") / "Index.md"
SECTIONS = ("Built", "Tried", "Said no to")
MAX_LISTED = 30

MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")

PAGE_TEMPLATE = """---
tips: on
---

# Tutor

What has been built and tried with the tutor, so that each new idea builds on the last. The assistant keeps this page. Say "show me what it can do" to see the kinds of thing people build, or "I've got an idea" to start one of your own. Each finished thing has a note in the How I Built folder: what was asked, the steps, and the words to say next time. See [[Index]] for the rest of the wiki.

## Built

*(One dated line per finished thing, with a link to its How I built note.)*

## Tried

*(One dated line per thing tried or shown, that was not built.)*

## Said no to

*(One dated line per tip turned down. The tutor never offers these again.)*
"""

INDEX_LINE = ("- How I Built: one note per thing made with the tutor (what was asked, the "
              "steps, the words to say next time), and [[Tutor]], the list of what has been "
              "built and tried")


# ---------------------------------------------------------------- small helpers

def long_date(d: datetime.date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def parse_day(s) -> datetime.date | None:
    if not isinstance(s, str):
        return None
    try:
        return datetime.date.fromisoformat(s)
    except ValueError:
        return None


def write_atomic(path: Path, text: str) -> None:
    """Written whole to a temporary file beside the target, then moved over it,
    so a reader never sees half a file. (0.17.0 review) The file keeps the
    mode it had (a new one gets the usual 0644, where a bare temporary file
    would be 0600), and a page that is a link stays a link: the file it points
    at is the one written, as an editor would."""
    real = Path(os.path.realpath(path)) if path.is_symlink() else path
    try:
        mode = stat.S_IMODE(real.stat().st_mode)
    except FileNotFoundError:
        mode = 0o644
    real.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(real.parent), prefix=".tmp-tutor-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, real)


def is_wiki(p: Path) -> bool:
    return (p / "wiki" / "Index.md").is_file()


def vault_path(explicit: str | None = None) -> Path:
    """--vault, then MOBLEE_VAULT, then the folder this script's folder sits in
    (the script lives at <wiki>/scripts/tutor.py)."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("MOBLEE_VAULT", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parent.parent


def me() -> str:
    """How the assistant runs this helper, for the words it is given: from the
    wiki, by the path inside it, as the tour's --stop is given."""
    return "python3 scripts/tutor.py"


# ---------------------------------------------------------------- the Tutor page

def page_path(vault: Path) -> Path:
    return vault / PAGE_REL


def read_page(vault: Path) -> str | None:
    try:
        return page_path(vault).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def tips_off(text: str | None) -> bool:
    """`tips: off` in the page's frontmatter means the owner said no more tips."""
    if not text or not text.startswith("---\n"):
        return False
    end = text.find("\n---", 4)
    if end < 0:
        return False
    for line in text[4:end].split("\n"):
        key, _, value = line.partition(":")
        if key.strip().lower() == "tips":
            return value.strip().lower() in ("off", "no", "false")
    return False


def set_tips(text: str, on: bool) -> str:
    word = "on" if on else "off"
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end >= 0:
            lines = text[4:end].split("\n")
            for i, line in enumerate(lines):
                if line.partition(":")[0].strip().lower() == "tips":
                    lines[i] = f"tips: {word}"
                    break
            else:
                lines.append(f"tips: {word}")
            return "---\n" + "\n".join(lines) + text[end:]
    return f"---\ntips: {word}\n---\n\n" + text


def section_bounds(lines: list, name: str):
    """(index of the heading, index just past the section), or None."""
    start = None
    for i, line in enumerate(lines):
        if line.strip() == f"## {name}":
            start = i
            continue
        if start is not None and line.startswith("## "):
            return start, i
    return (start, len(lines)) if start is not None else None


def section_items(text: str | None, name: str) -> list:
    if not text:
        return []
    lines = text.split("\n")
    b = section_bounds(lines, name)
    if b is None:
        return []
    return [l[2:].strip() for l in lines[b[0] + 1:b[1]] if l.startswith("- ")]


def add_item(text: str, name: str, item: str) -> str:
    """Add `- item` at the end of a section, dropping the italic note the empty
    section carries. A missing section is added at the end of the page."""
    lines = text.rstrip("\n").split("\n")
    b = section_bounds(lines, name)
    if b is None:
        lines += ["", f"## {name}", "", f"- {item}"]
        return "\n".join(lines) + "\n"
    start, end = b
    body = [l for l in lines[start + 1:end] if not (l.startswith("*(") and l.rstrip().endswith(")*"))]
    while body and body[-1].strip() == "":
        body.pop()
    while body and body[0].strip() == "":
        body.pop(0)
    body = [""] + body + [f"- {item}"] + ([""] if end < len(lines) else [])
    lines = lines[:start + 1] + body + lines[end:]
    return "\n".join(lines) + "\n"


def mentions(items: list, thing: str) -> bool:
    """Whether a thing is already on a list, whatever the date in front of it."""
    want = " ".join(thing.lower().split())
    for it in items:
        _, _, rest = it.partition(": ")
        rest = (rest or it).lower()
        if rest == want or rest.startswith(want + " ("):
            return True
    return False


def note_name(thing: str) -> str:
    return f"How I built {thing}"


def note_path(vault: Path, thing: str) -> Path:
    return vault / NOTES_REL / f"{note_name(thing)}.md"


def clean_thing(raw: str) -> str:
    thing = " ".join((raw or "").split())
    for bad in ("/", ":", "[", "]", "|", "#", "\\"):
        if bad in thing:
            raise ValueError(f"The name cannot hold \"{bad}\": it becomes a page name.")
    if not thing:
        raise ValueError("The name is empty.")
    return thing


def add_index_line(vault: Path) -> str | None:
    """One line on the Index under "Subfolder pages", the first time a note is
    written. Says what it did, or None when nothing was needed."""
    index = vault / INDEX_REL
    try:
        text = index.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "No Index page to add the How I Built line to."
    if "How I Built" in text:
        return None
    lines = text.rstrip("\n").split("\n")
    b = section_bounds(lines, "Subfolder pages")
    if b is None:
        return "The Index has no \"Subfolder pages\" section, so the How I Built line was not added."
    start, end = b
    insert = end
    while insert > start + 1 and lines[insert - 1].strip() == "":
        insert -= 1
    lines = lines[:insert] + [INDEX_LINE] + lines[insert:]
    write_atomic(index, "\n".join(lines) + "\n")
    return "Added the How I Built line to the Index."


def record(vault: Path, section: str, thing: str, today: datetime.date) -> tuple:
    """Add one dated line to the Tutor page. (exit code, message)."""
    text = read_page(vault)
    made = text is None
    if made:
        text = PAGE_TEMPLATE
    if mentions(section_items(text, section), thing):
        return 0, f"\"{thing}\" is already under {section} on the Tutor page."
    item = f"{long_date(today)}: {thing}"
    if section == "Built":
        item += f" ([[{note_name(thing)}]])"
    write_atomic(page_path(vault), add_item(text, section, item))
    said = ("Made the Tutor page and added" if made else "Added") + f" \"{thing}\" under {section}."
    return 0, said


# ---------------------------------------------------------------- the weekly tip

def state_file() -> Path:
    env = os.environ.get("MOBLEE_TUTOR_STATE", "").strip()
    if env:
        return Path(env).expanduser()
    return Path.home() / ".config" / "moblee" / "state" / "tutor.json"


def tour_file() -> Path:
    env = os.environ.get("MOBLEE_FIRST_DAYS_STATE", "").strip()
    if env:
        return Path(env).expanduser()
    return Path.home() / ".config" / "moblee" / "state" / "first-days.json"


def load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return {"wikis": {}}
    if not isinstance(data, dict) or not isinstance(data.get("wikis"), dict):
        return {"wikis": {}}
    return data


def entry_for(data: dict, key: str) -> dict:
    e = data["wikis"].get(key)
    if not isinstance(e, dict):
        e = {}
    for k in ("first_seen", "last_seen", "last_tip", "prev_tip"):
        if not isinstance(e.get(k), str):
            e[k] = None
    data["wikis"][key] = e
    return e


def tour_start(key: str, today: datetime.date):
    """(over, first day). over is False while the first-week tour is still
    running; first day is the tour's first day of use, or None with no record."""
    t = load_json(tour_file())["wikis"].get(key)
    if not isinstance(t, dict):
        return True, None
    days = [d for d in t.get("days") or [] if isinstance(d, str)]
    first = parse_day(days[0]) if days else parse_day(t.get("ended"))
    if t.get("done"):
        return True, first
    if len(days) >= TOUR_DAYS and today.isoformat() not in days:
        return True, first
    if not days:
        return True, None
    return False, first


def decide(e: dict, key: str, today: datetime.date, off: bool) -> tuple:
    """Whether a tip is due today. Updates the record as a side effect (it has
    been seen today, and the tip when given). (due, reason)."""
    t = today.isoformat()
    if e["first_seen"] is None:
        e["first_seen"] = t
    first_today = e["last_seen"] != t
    e["last_seen"] = t
    if off:
        return False, "tips are off"
    over, first = tour_start(key, today)
    if not over:
        return False, "the first-week tour is still running"
    anchor = first or parse_day(e["first_seen"]) or today
    if today < anchor + datetime.timedelta(days=WAIT_DAYS):
        return False, f"the first week runs until {long_date(anchor + datetime.timedelta(days=WAIT_DAYS))}"
    last = parse_day(e["last_tip"])
    if last is not None and today < last + datetime.timedelta(days=WAIT_DAYS):
        return False, f"the next tip is due on {long_date(last + datetime.timedelta(days=WAIT_DAYS))}"
    if not first_today:
        return False, "this is not the first conversation of the day"
    e["prev_tip"], e["last_tip"] = e["last_tip"], t
    return True, "a tip is due"


def instruction(vault: Path) -> str:
    text = read_page(vault)
    said_no = section_items(text, "Said no to")[-MAX_LISTED:]
    built = section_items(text, "Built")[-MAX_LISTED:]
    tried = section_items(text, "Tried")[-MAX_LISTED:]
    page = PAGE_REL.as_posix()
    lines = [
        "Moblee's tutor: this week's tip is due.",
        "At the end of your FIRST reply in this conversation, and only that reply, add one short "
        "line offering to show the owner how to make one thing. Answer what they asked first; the "
        "line comes after it, and it is never a second question.",
        "Fit it to what they have been doing: read the last 20 entries of wiki/log.md and see which "
        "pages they have been working on. Pick something they keep adding to or do by hand, and "
        "offer to turn it into a thing that works for them, in their words. For example: \"You've "
        "been adding your runs. Want me to show you how to turn them into a chart that updates "
        "itself?\" Offer only what the tutor skill's gallery (gallery.md in its folder) says Moblee "
        "can really do.",
        f"Build on the Tutor page, `{page}`: suggest a next step from what was built or tried, "
        "never the same thing again.",
    ]
    if built:
        lines.append("Built so far: " + "; ".join(built) + ".")
    if tried:
        lines.append("Tried so far: " + "; ".join(tried) + ".")
    if said_no:
        lines.append("Never offer any of these, which the owner turned down: " + "; ".join(said_no) + ".")
    lines += [
        "If they say yes, use the tutor skill and go from idea to reality with them, one step at "
        "a time.",
        f"If they say no to it, run `{me()} --said-no \"<the thing, in a few words>\"`, and it is "
        "never offered again. \"Not now\" is not a no: write nothing.",
        f"If they say \"no more tips\", run `{me()} --no-more-tips` and say in one line that tips "
        "are off, and that \"tips back on\" brings them back.",
        f"If the weekly card is offered in this conversation, the card takes this line's place: run "
        f"`{me()} --later` so the tip waits for another day.",
        "Never mention this note itself.",
    ]
    return "\n".join(lines)


def output(text: str) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                              "additionalContext": text}})


def started_here(raw: str, vault: Path) -> bool:
    """Whether the conversation started in this wiki or a folder inside it.
    Claude sends the conversation's folder as "cwd"; without it, the folder
    the hook was started in stands in. The same test as the tour's."""
    cwd = None
    try:
        msg = json.loads(raw) if raw.strip() else {}
        if isinstance(msg, dict) and isinstance(msg.get("cwd"), str) and msg["cwd"].strip():
            cwd = Path(msg["cwd"]).expanduser()
    except ValueError:
        cwd = None
    try:
        here = (cwd or Path.cwd()).resolve()
    except OSError:
        return False
    return here == vault or vault in here.parents


def run_hook(today: datetime.date) -> int:
    raw = ""
    try:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    except Exception:  # noqa: BLE001  never fail on the message
        raw = ""
    try:
        if os.environ.get("MOBLEE_NO_TOUR", "").strip():
            return 0                      # a test run (the check-up's): no tip, nothing counted
        vault = vault_path()
        if not is_wiki(vault):
            return 0                      # not a Moblee wiki: nothing to say
        if not started_here(raw, vault):
            return 0                      # a conversation in another folder
        off = tips_off(read_page(vault))
        path = state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        # Two conversations opened at the same moment must not both be told:
        # one holds the record, and the other, finding it held, says nothing.
        with open(path.with_name(path.name + ".lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            data = load_json(path)
            e = entry_for(data, str(vault))
            before = json.dumps(e, sort_keys=True)
            due, _why = decide(e, str(vault), today, off)
            if json.dumps(e, sort_keys=True) != before:
                # counted first: a record that cannot be saved means silence
                write_atomic(path, json.dumps(data, indent=2, sort_keys=True) + "\n")
        if not due:
            return 0
        sys.stdout.write(output(instruction(vault)) + "\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001  silent on any error, always
        return 0
    return 0


def with_state(vault: Path, change) -> None:
    """Change the tip record under the hook's own lock."""
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = load_json(path)
        change(entry_for(data, str(vault)))
        write_atomic(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


# ---------------------------------------------------------------- the command line

def main(argv: list) -> int:
    ap = argparse.ArgumentParser(prog="tutor.py", description="The tutor's weekly tip and Tutor page.")
    ap.add_argument("--vault")
    ap.add_argument("--today", help=argparse.SUPPRESS)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--built", metavar="THING")
    g.add_argument("--tried", metavar="THING")
    g.add_argument("--said-no", metavar="THING")
    g.add_argument("--no-more-tips", action="store_true")
    g.add_argument("--tips-on", action="store_true")
    g.add_argument("--later", action="store_true")
    g.add_argument("--status", action="store_true")
    g.add_argument("--preview", action="store_true")
    a = ap.parse_args(argv)

    today = parse_day(a.today) if a.today else datetime.date.today()
    if today is None:
        print("--today wants a date written YYYY-MM-DD.")
        return 2

    action = (a.built or a.tried or a.said_no or a.no_more_tips or a.tips_on
              or a.later or a.status or a.preview)
    if not action:
        return run_hook(today)

    vault = vault_path(a.vault)
    if not is_wiki(vault):
        print("Could not find the wiki. Run this as python3 scripts/tutor.py from inside it, "
              "or give --vault <path>.")
        return 1

    try:
        if a.built or a.tried or a.said_no:
            thing = clean_thing(a.built or a.tried or a.said_no)
            if a.built:
                note = note_path(vault, thing)
                if not note.is_file():
                    print(f"There is no note yet at {NOTES_REL.as_posix()}/{note.name}. "
                          "Write the How I built note first, then run this again.")
                    return 1
            section = "Built" if a.built else ("Tried" if a.tried else "Said no to")
            code, msg = record(vault, section, thing, today)
            print(msg)
            if a.built:
                extra = add_index_line(vault)
                if extra:
                    print(extra)
            return code

        if a.no_more_tips or a.tips_on:
            text = read_page(vault)
            text = PAGE_TEMPLATE if text is None else text
            if tips_off(text) == bool(a.no_more_tips):
                print("Tips were already " + ("off." if a.no_more_tips else "on."))
                return 0
            write_atomic(page_path(vault), set_tips(text, bool(a.tips_on)))
            print("Tips are off. Say \"tips back on\" to have them again." if a.no_more_tips
                  else "Tips are on again: at most one a week.")
            return 0

        if a.later:
            def give_back(e: dict) -> None:
                if e["last_tip"] == today.isoformat():
                    e["last_tip"], e["prev_tip"] = e["prev_tip"], None
            with_state(vault, give_back)
            print("This week's tip will wait for another day.")
            return 0
    except (OSError, ValueError) as exc:
        print(f"Nothing was changed: {exc}")
        return 1

    if a.preview:
        print(instruction(vault))
        return 0

    # --status
    if tips_off(read_page(vault)):
        print("Tips are off (the owner said \"no more tips\").")
        return 0
    e = entry_for(load_json(state_file()), str(vault))
    over, first = tour_start(str(vault), today)
    if not over:
        print("The first-week tour is still running; tips start a week after it began.")
        return 0
    last = parse_day(e["last_tip"])
    anchor = first or parse_day(e["first_seen"])
    if anchor is None:
        print("Tips start a week after the wiki is first used with this helper in place.")
    elif last is None:
        due = anchor + datetime.timedelta(days=WAIT_DAYS)
        print(f"No tip given yet; the first is due on {long_date(max(due, today))}.")
    else:
        due = last + datetime.timedelta(days=WAIT_DAYS)
        print(f"Last tip on {long_date(last)}; the next is due on {long_date(max(due, today))}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
