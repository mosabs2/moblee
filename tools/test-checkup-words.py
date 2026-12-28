#!/usr/bin/env python3
"""Tests for the words of the check-up's 0.18.4 findings (scripts/moblee-doctor.py).

    python3 tools/test-checkup-words.py

The health card gives one finding one line, cut short where it does not fit,
and a line cut short is all a helper may ever see. Each finding here is made by
the check-up's own function, in the singular and the plural, and shortened by
the card's own card_line(). It has to come out whole. The rest is what the
owner is told to do: a place that can be found, and words to say.

The check-up is loaded with a pretend home, and what it would read of this Mac
is stood in for, so nothing of this Mac's is read and nothing is written
outside a practice folder under $TMPDIR, which is left where it is.

Prints a pass/fail table and exits non-zero on any failure.
"""
import importlib.util
import os
import pwd
import subprocess
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
ROWS = []


def check(group, label, passed, note=""):
    ROWS.append(("PASS" if passed else "FAIL", group, label, " ".join(str(note).split())[:150]))


def load_doctor(home, script=PACK / "scripts" / "moblee-doctor.py"):
    was = os.environ.get("HOME")
    os.environ["HOME"] = str(home)
    try:
        spec = importlib.util.spec_from_file_location("doctor_for_words", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        os.environ["HOME"] = was or ""


def mark_of(folder):
    """The mark the updater writes for a wiki, from the script it asks."""
    out = subprocess.run([sys.executable, str(PACK / "scripts" / "wiki-place.py"), str(folder)],
                         capture_output=True, text=True).stdout.split("\n")
    return out[1] if len(out) > 1 else "no mark"


def made_by(doctor, what, *args):
    """The findings one of the check-up's functions makes."""
    f = doctor.Findings()
    try:
        what(f, *args)
    except Exception as e:   # noqa: BLE001 - a version without this finding
        return [{"level": "", "guide": None, "text": "%s: %s" % (type(e).__name__, e)}]
    return f.rows


def saving(doctor, vault, record=None, running=None, folders=(0, 0, 0)):
    kept = {n: getattr(doctor, n) for n in ("last_saving_record", "save_running_for", "own_history_folders",
                                            "TURN_END_IN_VAULT")}
    doctor.TURN_END_IN_VAULT = ("CLAUDE.md",)
    doctor.last_saving_record = lambda *a: ("record", dict({"state": "clean", "at": "2026-12-20T08:00:00+00:00"},
                                                        **(record or {})))
    doctor.save_running_for = lambda v: running
    doctor.own_history_folders = lambda v: folders
    try:
        return made_by(doctor, doctor.check_saving, vault, "claude")
    finally:
        for name, value in kept.items():
            setattr(doctor, name, value)


def whole(doctor, name, rows, guide, *words):
    """The finding with this code comes out whole on the card, holding these words."""
    rows = [r for r in rows if r["guide"] == guide]
    line = doctor.card_line(rows[-1], str) if rows else "(no such finding)"
    check("card", name, bool(rows) and not line.endswith("...") and len(line) <= doctor.CARD_ROOM
          and all(w in line for w in words), "%d: %s" % (len(line), line))


def main():
    root = Path(tempfile.mkdtemp(prefix="checkup-words-", dir=os.environ.get("TMPDIR") or None))
    home, vault = root / "home", root / "Practice Wiki"
    (vault / "wiki").mkdir(parents=True)
    (home / ".config" / "moblee").mkdir(parents=True)
    (vault / "CLAUDE.md").write_text("# Rules\n")
    doctor = load_doctor(home)

    for hours, words in ((1, "1 hour;"), (47, "47 hours;")):
        whole(doctor, "a save running %d h" % hours, saving(doctor, vault, running=hours * 3600.0), "F49", words)
    pages = ["wiki/Page %d.md" % n for n in range(120)]
    for n, words in ((1, "1 page or file was held back and is not"), (120, "120 pages or files were held back and are not")):
        whole(doctor, "%d held back" % n, saving(doctor, vault, {"state": "held", "staged_left": pages[:n]}), "F45", words)
    for n, words in ((1, "1 folder keeps its own"), (120, "120 folders keep their own")):
        whole(doctor, "%d left out" % n, saving(doctor, vault, folders=(n, 0, 0)), "F45", words)
    for n, words in ((1, "1 folder."), (120, "120 folders.")):
        whole(doctor, "%d with a marker" % n, saving(doctor, vault, folders=(0, n, 0)), "F45", "marker", words)
        whole(doctor, "%d in no history" % n, saving(doctor, vault, folders=(0, 0, n)), "F45", "no history at all",
              words.rstrip("."))
    for n, words in ((1, "1 file "), (120, "120 files ")):
        whole(doctor, "%d git would not take" % n,
              saving(doctor, vault, {"state": "blocked", "other_left": pages[:n], "git_refused": pages[:n]}), "F45",
              "git would not save", words)
        whole(doctor, "%d the gate stopped" % n,
              saving(doctor, vault, {"state": "blocked", "other_left": pages[:n]}), "F45", words.strip())
    rows = saving(doctor, vault, {"state": "blocked", "other_left": pages[:3], "git_refused": pages[:1]})
    said = [r["text"] for r in rows if r["guide"] == "F45"]
    check("words", "files the gate stopped and files git would not take are counted apart",
          len(said) == 2 and "gate stopped 2 files" in said[0] and "take 1 file," in said[1], said)
    for name, record in (("held back", {"state": "held", "staged_left": pages[:1]}),
                         ("stopped", {"state": "blocked", "other_left": pages[:1]}),
                         ("the owner's own", {"state": "yours", "yours_left": pages[:1]})):
        text = " ".join(r["text"] for r in saving(doctor, vault, record))
        check("words", "one file %s is spoken of as one" % name,
              "Which file it is" in text and "Which files" not in text, text[-160:])

    # An update that was not saved in the history.
    diary = home / ".config" / "moblee" / "install-diary.txt"
    diary.write_text("2026-01-02 10:00:00  === Moblee update begins ===\n"
                     "2026-01-02 10:00:59  update step 9 of 9, save: the files are in place but the closing commit was "
                     "NOT MADE: another program was using the history at that moment.\n"
                     "2026-01-02 10:01:00  === Moblee update finished, BUT THE UPDATE IS NOT COMMITTED ===\n")
    rows = made_by(doctor, doctor.check_diary)
    text = rows[0]["text"]
    check("words", "an update that was not saved is told in the words the update ended with",
          "NOT MADE" not in text and "step 9" not in text and "commit was" not in text
          and "The last update put every file in place, but could not save them in the wiki's history: another "
              "program was using the history at that moment. Your pages were not touched. Ask" in text
          and "Ask your assistant" in text, text)
    saved_words = diary.read_text()
    for why in ("your wiki was still being saved after a reply; run the update again when that has finished",
                "another program was using the history at that moment; run the update again in a few minutes"):
        diary.write_text(saved_words.replace("another program was using the history at that moment", why)
                         .replace("begins ===\n", "begins ===\n2026-01-02 10:00:00  from version 0.18.3 to 0.18.4; "
                                  "macOS 26.0, chip arm64; started from the app\n"))
        (vault / "VERSION").write_text("0.18.3\n")
        text = made_by(doctor, doctor.check_diary, vault)[0]["text"]
        check("words", "a save that was only still running: run it again, and nothing to ask the assistant (%s)" % why[:12],
              why in text and "Ask your assistant" not in text and text.count("un the update again") == 1
              and "stays on Moblee 0.18.3" in text and "nothing to mend" in text, text)
    diary.write_text(saved_words)
    whole(doctor, "an update not saved", rows, "F34", "not saved")
    # Where the update left the wiki on its old version, running it again is what finishes it.
    unsaved = diary.read_text().replace("begins ===\n", "begins ===\n2026-01-02 10:00:00  from version 0.18.3 to 0.18.4; "
                                        "macOS 26.0, chip arm64; started from the app\n")
    diary.write_text(unsaved)
    for on, again in (("0.18.3\n", True), ("0.18.4\n", False)):
        (vault / "VERSION").write_text(on)
        text = made_by(doctor, doctor.check_diary, vault)[0]["text"]
        check("words", "a wiki on %s after it is %s" % (on.strip(), "told to run the update again" if again
                                                        else "not told it is on its old version"),
              ("Then run the update again" in text and "stays on Moblee 0.18.3" in text
               and "app goes on offering" in text) == again and "Ask your assistant" in text, text[-190:])
    guide = (PACK / "skills" / "companion" / "field-guide.md").read_text(encoding="utf-8")
    f34 = guide.split("\n## F34. ")[1].split("\n## ")[0]
    check("words", "and the field guide says the same of it",
          "shows no button for this" not in f34 and "already on its version" not in f34
          and "stays on its old version" in f34 and "offers the update again" in f34)
    check("words", "and says a save that was only still running needs no commit from the assistant",
          "In those two there is nothing to ask the assistant" in f34)

    # A wiki on a newer Moblee.
    (vault / "VERSION").write_text("99.10.10\n")
    rows = made_by(doctor, doctor.check_vault, vault, PACK)
    whole(doctor, "a newer wiki", rows, "F11", "newer Moblee", "99.10.10")
    check("words", "and the owner is told where the newer Moblee is got from",
          any("Check for Updates" in r["text"] for r in rows if r["guide"] == "F11"))
    card = doctor.build_card(rows, vault)
    acts = " ".join(card["actions"])
    check("words", "and the card says what to do, and offers neither Put back nor this Mac's update",
          "choose Check for Updates in the Moblee menu" in acts and "it offers" not in acts and "Put back" not in acts
          and "Check for Updates" in " ".join(r.get("sendable", "") for r in rows if r["guide"] == "F11"), card["lines"])
    (vault / "VERSION").write_text("0.1.0\n")
    acts = " ".join(doctor.build_card(made_by(doctor, doctor.check_vault, vault, PACK), vault)["actions"])
    check("words", "a wiki on an older one is sent to the app, which calls the button Put back",
          "Open the Moblee app: it offers Put back, or the update, when it can help." in acts and "Check for Updates" not in acts, acts)
    (vault / "VERSION").write_text("99.10.10\n")

    # Round three: what went wrong, whether anything is lost, what to do.
    for n, words in ((1, "1 file is not"), (120, "120 files are not")):
        whole(doctor, "%d with no room on the disk" % n,
              saving(doctor, vault, {"state": "error", "trouble": "disk", "other_left": pages[:n],
                                     "git_refused": pages[:n]}), "F45", "disk was full", words)
        whole(doctor, "%d when the gate itself failed" % n,
              saving(doctor, vault, {"state": "error", "trouble": "crash", "other_left": pages[:n],
                                     "gate_crashed": pages[:n]}), "F45", "gate failed", words)
    said = [r["text"] for r in saving(doctor, vault, {"state": "blocked", "other_left": pages[:3], "gate_crashed": pages[:1],
                                                      "git_refused": pages[1:2]}) if r["guide"] == "F45"]
    check("words", "a page the gate stopped, one it failed on and one git would not take are counted apart",
          len(said) == 3 and "stopped 1 file" in said[0] and all("1 file" in s for s in said), said)
    rows = saving(doctor, vault, {"state": "error", "trouble": "history"})
    whole(doctor, "a history that does not read, from the save", rows, "F77", "saved nothing")

    # Two wikis' runs in the one install diary.
    begin, other = "2026-01-0%d 10:00:00  === Moblee update begins ===\n", root / "Other Wiki"
    mine, others = mark_of(vault), mark_of(other)
    unsaved = ("2026-01-02 10:00:59  update step 9 of 9, save: the closing commit was NOT MADE: the history could not "
               "be read.\n2026-01-02 10:01:00  === Moblee update finished, BUT THE UPDATE IS NOT COMMITTED ===\n")
    good = "2026-01-03 10:01:00  === Moblee update finished ===\n"
    for stamp in ("", "2026-01-02 10:00:00  "):
        diary.write_text(begin % 2 + stamp + "wiki: %s\n" % mine + unsaved + begin % 3 + stamp + "wiki: %s\n" % others + good)
        rows = made_by(doctor, doctor.check_diary, vault)
        check("diary", "this wiki's unsaved update is told, not the other's good one" + (" (dated line)" if stamp else ""),
              len(rows) == 1 and rows[0]["guide"] == "F34", rows)
        rows = made_by(doctor, doctor.check_diary, other)
        check("diary", "and the other is told of its own" + (" (dated line)" if stamp else ""),
              len(rows) == 1 and rows[0]["level"] == "OK", rows)
    diary.write_text(begin % 1 + good)
    check("diary", "a run from before the wiki was written down is read as it was",
          [r["level"] for r in made_by(doctor, doctor.check_diary, vault)] == ["OK"])
    diary.write_text(begin % 1 + good + begin % 3 + "wiki: %s\n" % others + unsaved)
    check("diary", "and another wiki's later run does not take its place",
          [r["level"] for r in made_by(doctor, doctor.check_diary, vault)] == ["OK"])
    # A check-up with no wiki-place.py beside it cannot make its own wiki's
    # mark, so it cannot tell whose a marked run is, and says nothing of one.
    alone = root / "older" / "moblee-doctor.py"
    alone.parent.mkdir()
    alone.write_bytes((PACK / "scripts" / "moblee-doctor.py").read_bytes())
    older = load_doctor(home, alone)
    check("diary", "with wiki-place.py missing, a marked run is not guessed at",
          [r["level"] for r in made_by(older, older.check_diary, vault)] == ["OK"])
    diary.write_text(begin % 2 + "wiki: %s\n" % mine + unsaved)
    rows = made_by(older, older.check_diary, vault)
    check("diary", "and where every run is marked, nothing is said and nothing breaks", rows == [], rows)

    # The second copy of the history, beside the one made after every save.
    doctor.BACKUPS_DIR = root / "no-backups"
    doctor.tm_destination_count = lambda: 1
    doctor.history_copy_kept = lambda v: True
    text = " ".join(r["text"] for r in made_by(doctor, doctor.check_backup, vault))
    check("words", "with a copy kept outside the wiki, no line says there is none",
          "No copy" not in text and "second copy" in text, text)

    # A history that does not read is not a wiki that was never kept in git.
    env = dict(os.environ, HOME=str(home), GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", "-C", str(vault), "init", "-q", "-b", "main"], env=env, check=True)
    runtime = home / "Library" / "Application Support" / "Moblee" / "runtime"
    doctor.HOME = home
    subprocess.run(["git", "-C", str(vault), "config", "core.hooksPath", str(runtime / "99.10.10" / "hooks")], env=env, check=True)
    rows = made_by(doctor, doctor.check_vault, vault, PACK)
    whole(doctor, "the commit gate off on a Mac behind the wiki", rows, "F32", "commit gate is off")
    text = " ".join(r["text"] for r in rows if r["guide"] == "F32")
    check("words", "it says what that means, that nothing is lost, and to update the app; never an older install",
          "older install" not in text and "not checked" in text and "Nothing is lost" in text and "Check for Updates" in text, text)
    rows = made_by(doctor, doctor.check_outside, vault, PACK, "claude")
    check("words", "and no other line calls the newer Moblee older",
          rows != [] and not [r for r in rows if "older Moblee" in r["text"]], rows)
    (vault / ".git" / "HEAD").write_text("this is not what git keeps here\n")
    text = " ".join(r["text"] for r in made_by(doctor, doctor.check_privacy, vault, PACK)
                    + made_by(doctor, doctor.check_vault, vault, PACK))
    check("words", "a history that does not read is not called a wiki kept without one, nor its gate an older install",
          "not kept in git" not in text and "older install" not in text, text[-200:])

    # A Python that trusts no website, stood in for: nothing reaches the network.
    # The check speaks only of the account's own home; whose this is, whatever HOME says.
    doctor.HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
    doctor.assistant_python = lambda: "/usr/local/bin/python3"
    doctor.certificates = lambda p: (("good", "3.9", "") if p == "/usr/bin/python3" else
                                     ("refused", "3.13", "/Library/Frameworks/Python.framework/Versions/3.13"))
    rows = made_by(doctor, doctor.check_python)
    whole(doctor, "a Python that trusts no website", rows, "F79", "cannot fetch")
    text = rows[0]["text"] if rows else ""
    check("words", "it says what Python is, where to go, and the words to say to the assistant",
          "the program that runs" in text and "open finder" in text.lower() and "Applications in the list on the left" in text
          and "read me field guide F79" in text and "still says this" in text, text)

    width = max(len(r[2]) for r in ROWS)
    for status, group, label, note in ROWS:
        print("%-4s %-6s %-*s %s" % (status, group, width, label, note))
    bad = len([r for r in ROWS if r[0] == "FAIL"])
    print("\n%d passed, %d failed, of %d." % (len(ROWS) - bad, bad, len(ROWS)))
    print("Practice folder left in place: %s" % root)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
