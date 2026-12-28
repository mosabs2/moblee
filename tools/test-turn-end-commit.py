#!/usr/bin/env python3
"""Tests for scripts/turn-end-commit.py, the end-of-reply save.

    python3 tools/test-turn-end-commit.py

Every case builds a throwaway practice wiki under $TMPDIR — a real git
repository with the pack's own commit gate wired in as its pre-commit hook —
and runs the script against it the way an assistant's Stop hook runs it, with
the hook's message on standard input.

Every case also runs against a sandboxed home folder of its own, inside
$TMPDIR, so that this Mac's own ~/.config, ~/.claude and ~/.codex are never
read and never written.

The groups:

  own        The files the conversation changed itself, saved under the
             conversation's own title.
  found      Everything else changed in the wiki, saved as changes found.
  clean      A reply that changed nothing: no save, and a record saying so.
  gate       A file the pack's commit gate stops. It must be named in the
             record, left on the disk untouched, and never forced through; the
             rest of its part must still go in. The same fixture is the proof
             that the gate accepts the two new commit messages, since the gate
             really is wired into these practice wikis.
  rename     A page given a new name, and a page that has gone. The old name
             is saved by being NAMED, never by being staged — staging a name
             with no file behind it fails the whole save.
  staged     A file another conversation had already staged: carried in, not
             lost, and nothing left staged afterwards. And one staged at one
             version and typed on since, which is left exactly as it is, since
             naming a path in a commit takes the working tree and would throw
             the staged snapshot away.
  branch     The wiki's history not on a branch (git's detached HEAD). Nothing
             is saved at all: a save made then belongs to no branch and is
             gone from the wiki the moment it goes back to one.
  yours      The owner's own uncommitted work — the rules files, the ignore
             list, Moblee's own folders — left for their own next commit and
             named, never committed in Moblee's name, and never described as
             something a script wrote. The line scripts/update.sh draws.
  index      A commit that does not happen leaves the owner's index as it was
             found: a refused file is never left staged.
  nothing    "nothing to commit" is not a save, and the hash at the top of the
             history is not written down as this run's.
  registered Which wiki the registered Stop hook names. Read through
             safety/install-safety.py's own functions, because a hook naming
             the wrong wiki saves the wrong wiki.
  lock       Two runs at once. One run holds the wiki at a time; the second
             waits and then says plainly that it did nothing. Also a git
             command another conversation is running, which is waited for; a
             lock file left behind by one that stopped, which is told apart
             from it and reported; and a wiki caught in the middle of
             something, which is left alone.
  detached   The run detaches, so a reply never waits for it, and the detached
             half still does the work and writes its record.
  payload    A hook message with no conversation record, with a null one, with
             one written in a shape this cannot read, and with no conversation
             id at all. None of these may fail; all of them fall back to
             saving everything as changes found.
  paths      The record and the log land under ~/.config/moblee/, which both
             assistants share and neither owns.
  pruning    Records over 30 days old are dropped BY REWRITING the one record
             file. No file is ever deleted, here or anywhere.
  safety     Read from the script's own text: no way of deleting a file, no
             bypassing of the commit gate, nothing sent anywhere.
  slow       (0.18.4) A save that takes longer than any limit is never cut short,
             and a git command that is stopped is asked to stop, so that it
             takes its own lock file away.
  nested     (0.18.4) A folder in the wiki with a history of its own: left out
             of the save and named, never recorded as a bare pointer.
  halves     (0.18.4) One bad page among many is found by halving, not by one
             save for every page.
  stopped    (0.18.4) A save stopped part-way, and the first save of all: no
             page is left staged, so none is held back afterwards.
  check-up   (0.18.4) What the check-up then says about each of these, read
             from the record a real run left.
  two wikis  (0.18.4) Two wikis saved by one conversation: a record for each.
  crash      (0.18.4) The gate's own program failing, which stops no page.
  walk       (0.18.4) A folder that goes while the gate lists the wiki's pages.
  disk       (0.18.4) A full disk, called a full disk.
  damage     (0.18.4) A history, or git's list of what to save, that git cannot
             read: called that, and the next save after it is mended works.
  folder     (0.18.4) A page replaced by a folder of the same name.
  by hand    --status, --help, an unknown switch, and a folder that is not a
             wiki with a history.
  outside    (0.17.0) The save run through Moblee's launcher outside the wiki:
             it runs for the wiki the hook names, never the wiki's own copy; a
             changed file in the runtime folder is refused in one plain line
             and nothing runs; running the installer again mends it.
  moved out  (0.17.0) The safety step over a 0.16.1 settings file: this wiki's
             save and tour are pointed at the launcher in place, another
             wiki's entry is left as it is, and a second run changes nothing.

Nothing is deleted, by this test or by the script it tests. Each practice wiki
is a few kilobytes and is left where it is, with its folder named at the end.

Prints a pass/fail table and exits non-zero on any failure.
"""
import datetime
import fcntl
import getpass
import hashlib
import importlib.util
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK = HERE.parent
SCRIPT = PACK / "scripts" / "turn-end-commit.py"
DOCTOR = PACK / "scripts" / "moblee-doctor.py"
GATE = PACK / "scripts" / "vault-gate.py"
HOOK = PACK / "scripts" / "hooks" / "pre-commit"
RUNTIME_INSTALLER = PACK / "scripts" / "install-runtime.py"

ROWS = []
FAILURES = 0
WIKIS = []

OWN_SUBJECT = "saved automatically: %s"
FOUND_SUBJECT = "saved automatically: changes found in the wiki"


def check(group, label, passed, note=""):
    global FAILURES
    if not passed:
        FAILURES += 1
    ROWS.append(("PASS" if passed else "FAIL", group, label, str(note)[:70]))
    return passed


def load_script():
    """The script as a module, for the cases that are easier to drive from the
    inside (the two-runs-at-once case shortens its own waiting time). The pack's
    safety guard will not run a script that starts processes from a shell, and
    importing runs exactly the same code."""
    spec = importlib.util.spec_from_file_location("turn_end_commit", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def sandbox_env(vault, home):
    """A sandboxed environment: this Mac's own home folder is never in it."""
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["MOBLEE_VAULT"] = str(vault)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    for leftover in ("MOBLEE_TURN_END_STATE", "MOBLEE_TURN_END_LOG"):
        env.pop(leftover, None)
    return env


def g(vault, home, *args, stdin=None):
    """One git command in a practice wiki, under its sandboxed home."""
    return subprocess.run(
        ["git", "-C", str(vault), "-c", "core.quotepath=false", *args],
        input=stdin, capture_output=True, text=True, env=sandbox_env(vault, home),
        timeout=120)


def new_wiki(name, with_gate=True):
    """A practice wiki: a git repository with the pack's commit gate wired in,
    and a sandboxed home folder beside it."""
    root = Path(tempfile.mkdtemp(prefix="turn-end-%s-" % name,
                                 dir=os.environ.get("TMPDIR") or None))
    vault, home = root / "Practice Wiki", root / "home"
    home.mkdir()
    write(vault / "CLAUDE.md", "# How to keep this wiki\n\nPlain rules.\n")
    write(vault / "wiki" / "Index.md", "# Index\n\nOne line per page.\n")
    write(vault / "wiki" / "_context.md", "# Working state\n\n## Active threads\n\n- None.\n")
    write(vault / "wiki" / "log.md",
          "# Log\n\n## [2026-10-01 09:00 +01] note | The first entry\n\nBody.\n")
    if with_gate:
        write(vault / "scripts" / "vault-gate.py", GATE.read_text(encoding="utf-8"))
        hook = vault / "scripts" / "hooks" / "pre-commit"
        write(hook, HOOK.read_text(encoding="utf-8"))
        hook.chmod(0o755)
    g(vault, home, "init", "-q", "-b", "main")
    g(vault, home, "config", "user.email", "practice@example.invalid")
    g(vault, home, "config", "user.name", "Practice Wiki")
    g(vault, home, "config", "commit.gpgsign", "false")
    if with_gate:
        g(vault, home, "config", "core.hooksPath", "scripts/hooks")
    g(vault, home, "add", "-A")
    first = g(vault, home, "commit", "-q", "-m", "the first save")
    WIKIS.append(root)
    return vault, home, first


def claude_transcript(path, title, edited_paths):
    """A conversation's own record of itself, in the shape Claude writes."""
    lines = [json.dumps({"type": "custom-title", "customTitle": title}),
             json.dumps({"type": "last-prompt", "lastPrompt": "tidy up the notes"})]
    for p in edited_paths:
        lines.append(json.dumps({
            "type": "assistant",
            "message": {"content": [
                {"type": "text", "text": "Done."},
                {"type": "tool_use", "name": "Edit", "input": {"file_path": str(p)}},
            ]},
        }))
    write(Path(path), "\n".join(lines) + "\n")
    return str(path)


def run_script(vault, home, payload, args=("--now",), timeout=180, extra_env=None):
    """The script, run as the Stop hook runs it, with the message on stdin."""
    env = sandbox_env(vault, home)
    env.update(extra_env or {})
    done = subprocess.run([sys.executable, str(SCRIPT), *args],
                          input=json.dumps(payload), capture_output=True,
                          text=True, env=env, timeout=timeout)
    record = {}
    if "--now" in args and done.stdout.strip():
        try:
            record = json.loads(done.stdout)
        except ValueError:
            record = {}
    return done, record


def history(vault, home):
    """Every save in the practice wiki, oldest first."""
    out = []
    for h in g(vault, home, "log", "--format=%H", "--reverse").stdout.split():
        out.append({
            "hash": h,
            "subject": g(vault, home, "show", "-s", "--format=%s", h).stdout.strip(),
            "body": g(vault, home, "show", "-s", "--format=%b", h).stdout,
            "files": [f for f in g(vault, home, "show", "--name-only", "--format=",
                                   h).stdout.splitlines() if f.strip()],
            "status": g(vault, home, "show", "--name-status", "--format=", h).stdout,
            # The same, read without git's renamed-file guessing: that is how a
            # file that has simply gone is told apart from one given a new name.
            "status_plain": g(vault, home, "show", "--name-status", "--format=",
                              "--no-renames", h).stdout,
        })
    return out


def dirty(vault, home):
    return g(vault, home, "status", "--porcelain=v1").stdout


def state_file(home):
    return home / ".config" / "moblee" / "state" / "turn-end-commit.json"


def log_file(home):
    return home / ".config" / "moblee" / "logs" / "turn-end-commit.log"


def records(home):
    try:
        return json.loads(state_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def files_under(folder):
    return {str(p.relative_to(folder)) for p in Path(folder).rglob("*") if p.is_file()}


# ------------------------------------------------------------------ the groups

def test_two_parts():
    """Both parts of a save: the conversation's own files, and everything else."""
    vault, home, _ = new_wiki("two-parts")
    title = "Tidying the kitchen notes"
    mine = vault / "wiki" / "Kitchen.md"
    write(mine, "# Kitchen\n\nThe new sink was fitted on Tuesday.\n")
    write(vault / "wiki" / "Roof.md", "# Roof\n\nWritten by something else.\n")
    write(vault / "raw" / "a note from the phone.md", "Dropped in by another conversation.\n")
    transcript = claude_transcript(Path(vault).parent / "transcript.jsonl", title, [mine])
    done, record = run_script(vault, home, {
        "session_id": "s-two-parts", "transcript_path": transcript,
        "hook_event_name": "Stop", "cwd": str(vault)})

    saves = history(vault, home)
    own = [s for s in saves if s["subject"] == OWN_SUBJECT % title]
    found = [s for s in saves if s["subject"] == FOUND_SUBJECT]
    check("own", "the run finishes quietly and says it saved",
          done.returncode == 0 and record.get("state") == "committed",
          record.get("state", done.stderr.strip()[:60]))
    check("own", "the conversation's own file is saved under the conversation's title",
          len(own) == 1 and own[0]["files"] == ["wiki/Kitchen.md"],
          own[0]["files"] if own else "no such save")
    check("own", "the message says in plain words why the save happened, and names the file",
          bool(own) and "finished a reply" in own[0]["body"]
          and "- wiki/Kitchen.md" in own[0]["body"])
    check("found", "everything else is saved as changes found in the wiki",
          len(found) == 1 and sorted(found[0]["files"]) ==
          ["raw/a note from the phone.md", "wiki/Roof.md"],
          sorted(found[0]["files"]) if found else "no such save")
    check("found", "the conversation's own file is not in that second save",
          bool(found) and "wiki/Kitchen.md" not in found[0]["files"])
    check("found", "one reply makes two saves, the conversation's own first",
          len(record.get("commits", [])) == 2
          and [s["subject"] for s in saves[1:]] == [OWN_SUBJECT % title, FOUND_SUBJECT],
          [s["subject"] for s in saves[1:]])
    check("found", "the wiki is left with nothing unsaved", dirty(vault, home) == "",
          dirty(vault, home)[:60])
    check("gate", "the pack's own commit gate was wired in and let both messages through",
          g(vault, home, "config", "core.hooksPath").stdout.strip() == "scripts/hooks"
          and len(own) == 1 and len(found) == 1)
    return vault, home


def test_clean():
    """A reply that changed nothing."""
    vault, home, _ = new_wiki("clean")
    before = history(vault, home)
    done, record = run_script(vault, home, {"session_id": "s-clean",
                                            "hook_event_name": "Stop"})
    check("clean", "a reply that changed nothing makes no save and records 'clean'",
          done.returncode == 0 and record.get("state") == "clean"
          and record.get("commits") == [] and history(vault, home) == before,
          record.get("state"))
    check("clean", "and the run is still written down, with one line in the log",
          records(home).get("s-clean", {}).get("state") == "clean"
          and len(log_file(home).read_text(encoding="utf-8").splitlines()) == 1,
          log_file(home).read_text(encoding="utf-8").strip()[-40:]
          if log_file(home).exists() else "no log")


def test_gate_stops_a_file():
    """A file the commit gate stops, and the files beside it that it does not."""
    vault, home, _ = new_wiki("gate")
    # The gate's first check: a new log entry must carry its time and time zone.
    # This one does not, so the gate stops it — and must go on stopping it.
    log = vault / "wiki" / "log.md"
    write(log, log.read_text(encoding="utf-8")
          + "\n## [2026-10-14] note | An entry with no time on it\n\nBody.\n")
    write(vault / "wiki" / "Garden.md", "# Garden\n\nThe hedge was cut back.\n")
    write(vault / "wiki" / "Boiler.md", "# Boiler\n\nServiced in September.\n")
    before = log.read_text(encoding="utf-8")
    done, record = run_script(vault, home, {"session_id": "s-gate",
                                            "hook_event_name": "Stop"})
    saves = history(vault, home)
    saved_files = sorted(f for s in saves[1:] for f in s["files"])
    check("gate", "the file the gate stops is named in the record, and left unsaved",
          record.get("other_left") == ["wiki/log.md"], record.get("other_left"))
    check("gate", "the state is written down as blocked, with the gate's own reason",
          record.get("state") == "blocked" and "G1" in record.get("reason", ""),
          record.get("reason", "")[:60])
    check("gate", "the other files in that part still go in, one save each",
          saved_files == ["wiki/Boiler.md", "wiki/Garden.md"], saved_files)
    check("gate", "the stopped file is left exactly as it was, and still shows as unsaved",
          log.read_text(encoding="utf-8") == before
          and "wiki/log.md" in dirty(vault, home), dirty(vault, home)[:40])
    check("gate", "the gate was never bypassed: the stopped file is in no save of this run",
          all("wiki/log.md" not in s["files"] for s in saves[1:]),
          [s["subject"] for s in saves[1:]])
    check("gate", "and the run itself still ends quietly, exit code 0",
          done.returncode == 0, done.returncode)
    return vault, home


def test_rename_and_deletion():
    """A page given a new name, and a page that has gone."""
    vault, home, _ = new_wiki("rename")
    write(vault / "wiki" / "Old Name.md", "# Old Name\n\nA page with a space in its name.\n")
    write(vault / "wiki" / "Doomed.md", "# Doomed\n\nThis page is about to go.\n")
    g(vault, home, "add", "-A")
    g(vault, home, "commit", "-q", "-m", "two more pages")

    g(vault, home, "mv", "wiki/Old Name.md", "wiki/New Name.md")
    done, record = run_script(vault, home, {"session_id": "s-rename",
                                            "hook_event_name": "Stop"})
    saves = history(vault, home)
    last = saves[-1] if saves else {"status": "", "subject": ""}
    check("rename", "a page given a new name is saved under both of its names",
          "wiki/Old Name.md" in last["status"] and "wiki/New Name.md" in last["status"],
          last["status"].replace("\n", " ")[:60])
    check("rename", "the old name goes in by being named, not by being staged",
          record.get("state") == "committed" and dirty(vault, home) == "",
          record.get("reason") or dirty(vault, home)[:40])
    check("rename", "and the old name is gone from the wiki's files, the new one there",
          not (vault / "wiki" / "Old Name.md").exists()
          and (vault / "wiki" / "New Name.md").is_file())

    # A page the owner has moved out of the way. Nothing is deleted to make
    # this case: the file is given another name, which is how git comes to see
    # the old name as gone.
    os.rename(vault / "wiki" / "Doomed.md", vault / "wiki" / "Doomed.md.put-away")
    done, record = run_script(vault, home, {"session_id": "s-gone",
                                            "hook_event_name": "Stop"})
    saves = history(vault, home)
    last = saves[-1]
    check("rename", "a page that is no longer there is saved as gone, nothing deleted",
          record.get("state") == "committed"
          and "D\twiki/Doomed.md" in last["status_plain"]
          and "wiki/Doomed.md\n" not in g(vault, home, "ls-files").stdout
          and (vault / "wiki" / "Doomed.md.put-away").is_file(),
          last["status_plain"].replace("\n", " ")[:60])


def test_already_staged():
    """A file another conversation had already staged."""
    vault, home, _ = new_wiki("staged")
    theirs = vault / "wiki" / "Theirs.md"
    write(theirs, "# Theirs\n\nStaged by another conversation and left there.\n")
    g(vault, home, "add", "wiki/Theirs.md")
    write(vault / "wiki" / "Mine.md", "# Mine\n\nChanged after that.\n")
    done, record = run_script(vault, home, {"session_id": "s-staged",
                                            "hook_event_name": "Stop"})
    saves = history(vault, home)
    saved_files = sorted(f for s in saves[1:] for f in s["files"])
    check("staged", "a file another conversation had staged is carried in, not lost",
          "wiki/Theirs.md" in saved_files
          and g(vault, home, "show", "HEAD:wiki/Theirs.md").stdout
          == theirs.read_text(encoding="utf-8"),
          saved_files)
    check("staged", "and nothing is left staged or unsaved afterwards",
          dirty(vault, home) == "" and record.get("state") == "committed",
          dirty(vault, home)[:60])


def test_detached_head():
    """(v0.10.0) The wiki's history not on a branch — git's detached HEAD.

    The worst of the faults the review of October 2026 proved. The hook used to
    commit, and record state "committed", and the save belonged to no branch:
    the moment anything put the wiki back on its branch, the work was gone from
    the wiki, reachable only through git's reflog, which expires. Reaching this
    state is ordinary — `git checkout <save>` to look at an older version of a
    page, a bisect, Obsidian's git plugin doing either — so the hook must
    refuse, and say so.
    """
    vault, home, _ = new_wiki("detached-head")
    write(vault / "wiki" / "Chimney.md", "# Chimney\n\nSwept.\n")
    g(vault, home, "add", "-A")
    g(vault, home, "commit", "-q", "-m", "a second save")
    first = g(vault, home, "rev-parse", "HEAD~1").stdout.strip()
    g(vault, home, "checkout", "-q", first)      # as git does to look at an older page
    on_branch = g(vault, home, "symbolic-ref", "-q", "HEAD")
    before = history(vault, home)
    write(vault / "wiki" / "Loft.md", "# Loft\n\nBoarded out while the older page was open.\n")
    done, record = run_script(vault, home, {"session_id": "s-detached-head",
                                            "hook_event_name": "Stop"})
    after = history(vault, home)
    check("branch", "the practice wiki really is off its branch, which is what this case needs",
          on_branch.returncode != 0, on_branch.stdout.strip() or "detached")
    check("branch", "nothing is saved while the history is not on a branch",
          record.get("state") == "detached" and record.get("commits") == []
          and len(after) == len(before),
          "%s, %d saves then %d" % (record.get("state"), len(before), len(after)))
    check("branch", "and the record says why, in words a person can read",
          "not on a branch" in record.get("reason", "")
          and "still there on the disk" in record.get("reason", ""),
          record.get("reason", "")[:70])
    check("branch", "the work is left on the disk exactly as the reply left it",
          (vault / "wiki" / "Loft.md").is_file()
          and "wiki/Loft.md" in dirty(vault, home), dirty(vault, home)[:40])
    check("branch", "nothing of the owner's is left staged by the refusal",
          all(l[0] == "?" or l[0] == " " for l in dirty(vault, home).splitlines()),
          dirty(vault, home)[:40])
    check("branch", "and the run still ends quietly, exit code 0", done.returncode == 0,
          done.returncode)
    # Back on the branch, the same work goes in as usual.
    g(vault, home, "checkout", "-q", "main")
    done, record = run_script(vault, home, {"session_id": "s-reattached",
                                            "hook_event_name": "Stop"})
    check("branch", "once the wiki is back on its branch the next reply saves as usual",
          record.get("state") == "committed" and dirty(vault, home) == "",
          record.get("state"))


def test_owners_own_work():
    """(v0.10.0) The owner's own uncommitted work is not this hook's to commit.

    The second of the worst two. Everything git reported that the conversation
    had not edited itself was committed wholesale as "changes found in the
    wiki", under a message saying the files "were written by a script, by
    another conversation, or arrived from another machine" — which of the
    owner's own half-finished edit to their rules file is false in every word.
    The sharpest case the review proved: scripts/update.sh prints "nothing of
    yours was committed", the reply ends seconds later, and the hook committed
    exactly those files. The line drawn here is the one update.sh draws in
    owners_own_file(): the rules files, the ignore list, Moblee's own folders.
    """
    vault, home, _ = new_wiki("owners-own")
    write(vault / ".gitignore", ".DS_Store\n")
    write(vault / "AGENTS.md", "# How to keep this wiki\n\nPlain rules.\n")
    write(vault / "scripts" / "a tool of my own.py", "print('mine')\n")
    write(vault / "VERSION", "0.9.6\n")
    g(vault, home, "add", "-A")
    g(vault, home, "commit", "-q", "-m", "the owner's own files")

    # What the owner has half-written, and what a script has written beside it.
    write(vault / "CLAUDE.md", "# How to keep this wiki\n\nPlain rules.\n\nAnd one of my own, half-ty")
    write(vault / "AGENTS.md", "# How to keep this wiki\n\nPlain rules.\n\nAnd one of my own too.\n")
    write(vault / ".gitignore", ".DS_Store\n.cache\n")
    write(vault / "scripts" / "a tool of my own.py", "print('mine, half-written')\n")
    write(vault / "dashboard" / "notes.txt", "A note of mine.\n")
    write(vault / "VERSION", "0.10.0\n")
    write(vault / "wiki" / "Roof.md", "# Roof\n\nWritten by something else.\n")
    mine_was = (vault / "CLAUDE.md").read_text(encoding="utf-8")
    done, record = run_script(vault, home, {"session_id": "s-owners-own",
                                            "hook_event_name": "Stop"})
    saves = history(vault, home)
    saved_files = sorted(f for s in saves[2:] for f in s["files"])
    held = sorted(record.get("yours_left") or [])
    check("yours", "the owner's own unsaved work is left for their own next commit",
          [h for h in held if h != "VERSION"]
          == [".gitignore", "AGENTS.md", "CLAUDE.md", "dashboard/notes.txt",
                   "scripts/a tool of my own.py"], held)
    check("yours", "not one of those files is in any save this run made",
          saved_files == ["wiki/Roof.md"], saved_files)
    check("yours", "and what the owner had written is still there on the disk, word for word",
          (vault / "CLAUDE.md").read_text(encoding="utf-8") == mine_was)
    check("yours", "and VERSION waits for the files in Moblee's folders (test_version_waits)",
          "VERSION" in held, held)
    check("yours", "the page something else wrote is still saved, as changes found",
          [s["subject"] for s in saves[2:]] == [FOUND_SUBJECT],
          [s["subject"] for s in saves[2:]])
    body = saves[-1]["body"]
    check("yours", "and the message no longer claims a script wrote what the owner wrote",
          "they were written by a script" not in body
          and "may have" in body, body.replace("\n", " ")[:90])
    check("yours", "the message says the owner's own work was left for their own commit",
          "left for the owner's own next commit" in body,
          body.replace("\n", " ")[:120])
    check("yours", "nothing of the owner's is left staged: their index is as they left it",
          all(l[:1] in ("?", " ") for l in dirty(vault, home).splitlines()),
          dirty(vault, home)[:60])

    # The sharpest case of all, on its own: nothing in the wiki but the owner's
    # own unsaved work. There is nothing for this hook to do, and it must not
    # say it found nothing — it found their work and left it.
    vault2, home2, _ = new_wiki("owners-own-only")
    write(vault2 / "CLAUDE.md", "# How to keep this wiki\n\nPlain rules.\n\nMine, half-ty")
    before = history(vault2, home2)
    done, record = run_script(vault2, home2, {"session_id": "s-only-mine",
                                              "hook_event_name": "Stop"})
    check("yours", "a reply that left only the owner's own work makes no save at all",
          record.get("commits") == [] and history(vault2, home2) == before,
          record.get("commits"))
    check("yours", "and it is not written down as 'nothing left to save', which would be false",
          record.get("state") == "yours"
          and record.get("yours_left") == ["CLAUDE.md"], record.get("state"))


def test_half_staged():
    """(v0.10.0) A file staged at one version and typed on since.

    The docstring claimed "anything already staged by somebody else is left
    exactly as it is", which was false unconditionally: every staged file shows
    in git status, and naming paths in a commit is git's --only mode, which
    takes the WORKING TREE and throws the staged snapshot away. Proved: a file
    staged at version A and then typed on to an unfinished version B was
    committed as B. The fully-staged case is test_already_staged above; this is
    the half-staged one, which is a deliberate act by somebody and is left
    alone and named.
    """
    vault, home, _ = new_wiki("half-staged")
    page = vault / "wiki" / "Workshop.md"
    write(page, "# Workshop\n\nVersion A, which somebody staged on purpose.\n")
    g(vault, home, "add", "wiki/Workshop.md")
    staged_was = g(vault, home, "show", ":wiki/Workshop.md").stdout
    write(page, "# Workshop\n\nVersion A, which somebody staged on purpose.\n\nVersion B, half-ty")
    tree_was = page.read_text(encoding="utf-8")
    write(vault / "wiki" / "Bench.md", "# Bench\n\nA page with nothing odd about it.\n")
    done, record = run_script(vault, home, {"session_id": "s-half-staged",
                                            "hook_event_name": "Stop"})
    saves = history(vault, home)
    saved_files = sorted(f for s in saves[1:] for f in s["files"])
    check("staged", "a file staged and then typed on again is in no save of this run",
          "wiki/Workshop.md" not in saved_files, saved_files)
    check("staged", "the snapshot whoever staged it made is still in the index, untouched",
          g(vault, home, "show", ":wiki/Workshop.md").stdout == staged_was,
          g(vault, home, "show", ":wiki/Workshop.md").stdout[-40:])
    check("staged", "and the half-written version is still on the disk, word for word",
          page.read_text(encoding="utf-8") == tree_was)
    check("staged", "it is named in the record, so the owner can be told which file it is",
          record.get("staged_left") == ["wiki/Workshop.md"], record.get("staged_left"))
    check("staged", "the ordinary page beside it still goes in",
          saved_files == ["wiki/Bench.md"], saved_files)
    check("staged", "and the run ends quietly", done.returncode == 0, done.returncode)


def test_stale_lock(mod):
    """(v0.10.0) A lock file left behind by a git command that has stopped.

    The hook treated the file's existence as "another git command is running",
    waited and recorded "busy", and the check-up filed "busy" as OK, saying
    something else was already saving and the next reply's save would take what
    this one missed. For a leftover lock both halves are false: nothing else
    was saving, nothing ever clears the file, and every save in the wiki from
    then on does nothing at all. The hook does not remove it — the pack never
    deletes — but it must tell the two apart and say which it found.

    Driven from the inside so that the waiting can be shortened. The lock file
    is renamed aside afterwards, never deleted, which is what git's own
    commands do when they finish.
    """
    vault, home, _ = new_wiki("stale-lock")
    write(vault / "wiki" / "Pantry.md", "# Pantry\n\nShelved out.\n")
    lock = vault / ".git" / "index.lock"
    lock.write_text("a lock file of the kind git leaves while it works\n", encoding="utf-8")
    long_ago = time.time() - 3 * 3600
    os.utime(lock, (long_ago, long_ago))
    was_wait, was_vault = mod.INDEX_LOCK_WAIT_SECONDS, os.environ.get("MOBLEE_VAULT")
    mod.INDEX_LOCK_WAIT_SECONDS = 1
    os.environ["MOBLEE_VAULT"] = str(vault)
    try:
        record = mod.run({"session_id": "s-stale-lock", "hook_event_name": "Stop"})
        check("lock", "a lock file hours old is not called a git command that is still running",
              record.get("state") == "locked",
              "%s: %s" % (record.get("state"), record.get("reason", "")[:50]))
        check("lock", "and the record says no save will happen until it is taken away",
              "no longer running" in record.get("reason", "")
              and "until it is taken away" in record.get("reason", ""),
              record.get("reason", "")[:80])
        check("lock", "nothing is saved, and the work is still on the disk",
              record.get("commits") == [] and "wiki/Pantry.md" in dirty(vault, home),
              dirty(vault, home)[:40])
        check("lock", "the lock file is left exactly where it is: the pack never deletes",
              lock.is_file(), lock)
        # The same file, a moment old, is a live git command and nothing else.
        now_lock = vault / ".git" / "index.lock"
        os.utime(now_lock, None)
        record = mod.run({"session_id": "s-live-lock", "hook_event_name": "Stop"})
        check("lock", "a lock file a moment old is a live git command, and recorded as busy",
              record.get("state") == "busy" and "still running after" in record.get("reason", ""),
              record.get("reason", "")[:50])
    finally:
        mod.INDEX_LOCK_WAIT_SECONDS = was_wait
        if was_vault is None:
            os.environ.pop("MOBLEE_VAULT", None)
        else:
            os.environ["MOBLEE_VAULT"] = was_vault
        os.rename(now_lock, vault / ".git" / "index.lock.finished")


def test_index_left_as_found():
    """(v0.10.0) A commit that does not happen leaves the index as it was.

    attempt() runs `git add -A` on the whole group before offering it to the
    gate, so a file the gate refused stayed in the owner's index — a snapshot
    they never made, which their assistant's next `git add .` would carry into
    a commit about something else altogether.
    """
    vault, home, _ = new_wiki("index-kept")
    # The gate's first check: a new log entry must carry its time and time zone.
    log = vault / "wiki" / "log.md"
    write(log, log.read_text(encoding="utf-8")
          + "\n## [2026-10-14] note | An entry with no time on it\n\nBody.\n")
    write(vault / "wiki" / "Steps.md", "# Steps\n\nRe-pointed.\n")
    done, record = run_script(vault, home, {"session_id": "s-index-kept",
                                            "hook_event_name": "Stop"})
    rows = {l[3:]: l[:2] for l in dirty(vault, home).splitlines()}
    check("index", "the file the gate refused is left unsaved, as it always was",
          record.get("other_left") == ["wiki/log.md"], record.get("other_left"))
    check("index", "and it is NOT left staged in the owner's index by the refusal",
          rows.get("wiki/log.md") == " M", rows)
    check("index", "nothing at all is left staged after a refused save",
          all(xy[0] in " ?" for xy in rows.values()), rows)
    check("index", "the page the gate was happy with still went in",
          sorted(f for s in history(vault, home)[1:] for f in s["files"]) == ["wiki/Steps.md"],
          sorted(f for s in history(vault, home)[1:] for f in s["files"]))


def test_nothing_to_commit(mod):
    """(v0.10.0) "nothing to commit" is not a save.

    git says that, and exits non-zero, when another run has already saved what
    this one was about to. The hook treated it as success and then wrote down
    the hash at the top of the history — which belongs to that other run — so
    the record, the log and the check-up all reported a commit this run did not
    make. Driven from the inside, which is the plain way to ask git the
    question without two runs racing.
    """
    vault, home, _ = new_wiki("nothing-to-commit")
    was_vault = os.environ.get("MOBLEE_VAULT")
    os.environ["MOBLEE_VAULT"] = str(vault)
    try:
        before = history(vault, home)
        head_was = g(vault, home, "rev-parse", "--short", "HEAD").stdout.strip()
        # A file with nothing changed in it: git has nothing to commit.
        saved, left, why = mod.commit(
            Path(vault), ["wiki/Index.md"], "saved automatically: a conversation",
            "Saved automatically when a reply finished.")
        check("nothing", "a save with nothing in it writes down no commit of its own",
              saved == [], saved)
        check("nothing", "and does not report the hash at the top of the history as its own",
              head_was not in saved, "%s / %s" % (head_was, saved))
        check("nothing", "it is not treated as a refusal either: nothing is left unsaved",
              left == [] and why == "", "%s / %s" % (left, why))
        check("nothing", "and no save was added to the wiki's history",
              history(vault, home) == before, len(history(vault, home)))
        # End to end: a reply that changed nothing but whose files another run
        # has already saved records no commit and says it plainly.
        write(vault / "wiki" / "Hall.md", "# Hall\n\nRepapered.\n")
        g(vault, home, "add", "-A")
        g(vault, home, "commit", "-q", "-m", "another run got there first")
        record = mod.run({"session_id": "s-already-saved", "hook_event_name": "Stop"})
        check("nothing", "a reply whose work another run had already saved records no commit",
              record.get("commits") == [] and record.get("state") == "clean",
              "%s %s" % (record.get("state"), record.get("commits")))
    finally:
        if was_vault is None:
            os.environ.pop("MOBLEE_VAULT", None)
        else:
            os.environ["MOBLEE_VAULT"] = was_vault


def test_registration():
    """(v0.10.0) Which wiki the registered hook names.

    safety/install-safety.py matched on the SCRIPT'S NAME and not on the path,
    while the command it writes carries the wiki's whole path as it stood at
    install. So a hook naming a wiki that has been moved, renamed, or is simply
    a different wiki on the same Mac read as "already registered, nothing to
    change" — which meant a second wiki never saved itself, its conversations
    committed the first one, and neither the updater nor the app's Repair could
    ever put it right. Read here through install-safety's own functions.
    """
    spec = importlib.util.spec_from_file_location(
        "install_safety", PACK / "safety" / "install-safety.py")
    safety = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(safety)

    root = Path(tempfile.mkdtemp(prefix="turn-end-registration-",
                                 dir=os.environ.get("TMPDIR") or None))
    WIKIS.append(root)
    first, second = root / "A wiki of one's own", root / "Another wiki"
    for v in (first, second):
        write(v / "scripts" / "turn-end-commit.py", "# a stand-in for the real one\n")

    def entry(v):
        return {"hooks": [{"type": "command", "command": safety.turn_end_cmd(v)}]}

    check("registered", "a hook naming this wiki's own copy of the script reads as registered",
          safety.codex_stop_present([entry(first)], first) is True)
    check("registered", "a hook naming ANOTHER wiki's copy does not read as this one registered",
          safety.codex_stop_present([entry(second)], first) is False)
    mine, others = safety.stop_state([entry(second)], first)
    check("registered", "and the other wiki's hook is named, so it can be reported and left alone",
          mine is False and others == [str(second / "scripts" / "turn-end-commit.py")], others)
    mine, others = safety.stop_state([entry(second), entry(first)], first)
    check("registered", "with both entered, this wiki's is found and the other is still named",
          mine is True and len(others) == 1, "%s %s" % (mine, others))
    gone = root / "a wiki that was renamed"
    check("registered", "a hook naming a wiki that is no longer there is not called registered",
          safety.codex_stop_present([entry(gone)], first) is False)
    check("registered", "a path written with ~ for the home folder is read the same way",
          safety.stop_state([{"hooks": [{"command": "python3 '~/A wiki/scripts/"
                                                    "turn-end-commit.py'"}]}],
                            Path.home() / "A wiki")[0] is True)
    check("registered", "a command this cannot read matches no wiki, which is the safe way round",
          safety.stop_state([{"hooks": [{"command": "python3 \"unclosed turn-end-commit.py"}]}],
                            first)[0] is False)
    # The words every surface now uses for ChatGPT's Trust step name both of
    # Moblee's hooks. This release enters two and the step named one.
    printed = (PACK / "safety" / "install-safety.py").read_text(encoding="utf-8")
    step = [l.strip() for l in printed.splitlines() if "Press Trust beside" in l]
    check("registered", "the Trust step names both of Moblee's hooks, not only the delete guard",
          len(step) == 1 and "each hook Moblee has entered" in step[0], str(step)[:80])
    joined = " ".join(printed.split())
    check("registered", "and the sentence it is part of names each of them by its file",
          "one ends bash-guard.py" in joined
          and "one ends turn-end-commit.py, which saves your wiki." in joined,
          str(step)[:80])


def test_lock(mod):
    """Two runs at once: one run holds the wiki at a time."""
    vault, home, _ = new_wiki("lock")
    write(vault / "wiki" / "Shed.md", "# Shed\n\nThe door sticks.\n")
    before = history(vault, home)
    held = (vault / ".git" / "turn-end-commit.lock").open("w")
    fcntl.flock(held, fcntl.LOCK_EX)
    was_wait, was_vault = mod.LOCK_WAIT_SECONDS, os.environ.get("MOBLEE_VAULT")
    mod.LOCK_WAIT_SECONDS = 1          # a test should not wait the real 90 seconds
    os.environ["MOBLEE_VAULT"] = str(vault)
    try:
        started = time.monotonic()
        record = mod.run({"session_id": "s-second", "hook_event_name": "Stop"})
        waited = time.monotonic() - started
    finally:
        mod.LOCK_WAIT_SECONDS = was_wait
        if was_vault is None:
            os.environ.pop("MOBLEE_VAULT", None)
        else:
            os.environ["MOBLEE_VAULT"] = was_vault
        fcntl.flock(held, fcntl.LOCK_UN)
        held.close()
    check("lock", "a second run while one is in progress waits, then says it did nothing",
          record.get("state") == "busy" and waited >= 0.9,
          "%s after %.1fs" % (record.get("state"), waited))
    check("lock", "and it saves nothing at all while the other run holds the wiki",
          record.get("commits") == [] and history(vault, home) == before,
          record.get("reason", "")[:50])
    # With the lock free again, the same work goes in as usual.
    done, record = run_script(vault, home, {"session_id": "s-after-lock",
                                            "hook_event_name": "Stop"})
    check("lock", "once the other run has finished, the next reply saves as usual",
          record.get("state") == "committed" and dirty(vault, home) == "",
          record.get("state"))


def test_waits_for_git(mod):
    """A git command another conversation is running, and a wiki caught in the
    middle of something. Driven from the inside so that the waiting times can
    be shortened; nothing is deleted to clear a lock, it is renamed aside, which
    is what git's own commands do when they finish."""
    vault, home, _ = new_wiki("busy-git")
    write(vault / "wiki" / "Porch.md", "# Porch\n\nRepainted.\n")
    index_lock = vault / ".git" / "index.lock"
    index_lock.write_text("", encoding="utf-8")
    was_wait, was_vault = mod.INDEX_LOCK_WAIT_SECONDS, os.environ.get("MOBLEE_VAULT")
    mod.INDEX_LOCK_WAIT_SECONDS = 1     # a test should not wait the real 20 seconds
    os.environ["MOBLEE_VAULT"] = str(vault)
    try:
        record = mod.run({"session_id": "s-git-busy", "hook_event_name": "Stop"})
        check("lock", "a git command another conversation is running is waited for",
              record.get("state") == "busy"
              and "still running after" in record.get("reason", "")
              and history(vault, home)[-1]["subject"] == "the first save",
              record.get("reason", "")[:40])

        # The other conversation's command finishes: its lock goes.
        os.rename(index_lock, vault / ".git" / "index.lock.finished")
        record = mod.run({"session_id": "s-git-free", "hook_event_name": "Stop"})
        check("lock", "and once that command has finished, the save goes ahead",
              record.get("state") == "committed" and dirty(vault, home) == "",
              record.get("state"))

        # A wiki caught in the middle of something git is doing.
        write(vault / "wiki" / "Steps.md", "# Steps\n\nRe-pointed.\n")
        (vault / ".git" / "MERGE_HEAD").write_text("0" * 40 + "\n", encoding="utf-8")
        record = mod.run({"session_id": "s-mid-merge", "hook_event_name": "Stop"})
        # Recorded as "paused" and not as "busy". They are two different things
        # and the check-up has to tell them apart: "busy" means something else
        # really was saving the wiki and the next reply's save takes what this
        # one missed, which of a half-finished merge is not true.
        check("lock", "a wiki caught in the middle of something is left alone",
              record.get("state") == "paused"
              and "middle of something" in record.get("reason", "")
              and "wiki/Steps.md" in dirty(vault, home),
              record.get("reason", "")[:40])
        os.rename(vault / ".git" / "MERGE_HEAD", vault / ".git" / "MERGE_HEAD.finished")

        # (v0.10.0) The other two markers git leaves while it is halfway
        # through a change of its own. A bisect is how an owner's assistant
        # walks back through the history to find when a page changed.
        for marker in ("BISECT_LOG", "REVERT_HEAD"):
            (vault / ".git" / marker).write_text("0" * 40 + "\n", encoding="utf-8")
            record = mod.run({"session_id": "s-mid-" + marker, "hook_event_name": "Stop"})
            check("lock", "a wiki in the middle of a %s is left alone too" % marker,
                  record.get("state") == "paused" and marker in record.get("reason", "")
                  and "wiki/Steps.md" in dirty(vault, home),
                  record.get("reason", "")[:50])
            os.rename(vault / ".git" / marker, vault / ".git" / (marker + ".finished"))
    finally:
        mod.INDEX_LOCK_WAIT_SECONDS = was_wait
        if was_vault is None:
            os.environ.pop("MOBLEE_VAULT", None)
        else:
            os.environ["MOBLEE_VAULT"] = was_vault


def test_detached():
    """The run detaches, so a reply never waits for it."""
    vault, home, _ = new_wiki("detached")
    write(vault / "wiki" / "Gutters.md", "# Gutters\n\nCleared in October.\n")
    started = time.monotonic()
    done, _ = run_script(vault, home, {"session_id": "s-detached",
                                       "hook_event_name": "Stop"}, args=())
    handed_back = time.monotonic() - started
    check("detached", "the hook is handed back at once, with nothing printed at it",
          done.returncode == 0 and done.stdout == "" and handed_back < 10,
          "%.2fs" % handed_back)
    waited, record = 0.0, {}
    while waited < 30:
        record = records(home).get("s-detached", {})
        if record.get("state") in ("committed", "blocked", "error", "clean"):
            break
        time.sleep(0.2)
        waited += 0.2
    saves = history(vault, home)
    check("detached", "the detached half still does the save and writes its record",
          record.get("state") == "committed"
          and saves[-1]["files"] == ["wiki/Gutters.md"]
          and dirty(vault, home) == "",
          record.get("state") or "no record after %.0fs" % waited)
    return vault, home


def test_payloads():
    """Hook messages that say less than Claude's does."""
    # No conversation record at all. This practice wiki and its sandboxed home
    # are handed on to the groups below, which read the record and the log this
    # run left in their real default places.
    plain_vault, plain_home, _ = new_wiki("no-transcript")
    vault, home = plain_vault, plain_home
    write(vault / "wiki" / "Hedge.md", "# Hedge\n\nTrimmed.\n")
    done, record = run_script(vault, home, {"session_id": "s-no-transcript",
                                            "hook_event_name": "Stop"})
    saves = history(vault, home)
    check("payload", "a message with no conversation record saves everything as changes found",
          record.get("state") == "committed"
          and [s["subject"] for s in saves[1:]] == [FOUND_SUBJECT],
          [s["subject"] for s in saves[1:]])
    check("payload", "and the record carries a plain title, with nothing left over",
          record.get("title") == "a conversation"
          and record.get("own_left") == [] and record.get("other_left") == [],
          record.get("title"))

    # A null conversation record, which the other assistant's hook can send.
    vault, home, _ = new_wiki("null-transcript")
    write(vault / "wiki" / "Fence.md", "# Fence\n\nTwo posts replaced.\n")
    done, record = run_script(vault, home, {
        "session_id": "s-null", "transcript_path": None, "cwd": str(vault),
        "hook_event_name": "Stop", "turn_id": "t-1", "stop_hook_active": False,
        "last_assistant_message": "All done.", "permission_mode": "default"})
    saves = history(vault, home)
    check("payload", "a message whose conversation record is empty is treated the same way",
          done.returncode == 0 and record.get("state") == "committed"
          and [s["subject"] for s in saves[1:]] == [FOUND_SUBJECT]
          and record.get("title") == "a conversation",
          record.get("title"))

    # A conversation record written in a shape this cannot read.
    vault, home, _ = new_wiki("odd-transcript")
    write(vault / "wiki" / "Drive.md", "# Drive\n\nRe-gravelled.\n")
    odd = Path(vault).parent / "rollout-2026-10-14.jsonl"
    write(odd, "this is not the shape Claude writes\n"
               '{"not": "an event", "tool_use": "but it mentions one"}\n'
               '{"type": "response_item", "payload": {"type": "function_call", '
               '"name": "shell", "arguments": "{\\"command\\": [\\"ls\\"]}"}}\n'
               "{unclosed json\n")
    done, record = run_script(vault, home, {
        "session_id": "s-odd", "transcript_path": str(odd), "hook_event_name": "Stop"})
    saves = history(vault, home)
    check("payload", "a conversation record this cannot read falls back to changes found",
          [s["subject"] for s in saves[1:]] == [FOUND_SUBJECT]
          and record.get("title") == "a conversation",
          record.get("title"))
    check("payload", "and reading it never fails the run",
          done.returncode == 0 and record.get("state") == "committed"
          and "Traceback" not in done.stderr, done.stderr.strip()[:50])

    # No conversation id.
    vault, home, _ = new_wiki("no-session")
    write(vault / "wiki" / "Path.md", "# Path\n\nSlabs relaid.\n")
    done, record = run_script(vault, home, {"hook_event_name": "Stop",
                                            "cwd": str(vault)})
    check("payload", "a message with no conversation id is still saved and still recorded",
          done.returncode == 0 and record.get("state") == "committed"
          and record.get("session") == "unknown"
          and "unknown" in records(home), record.get("session"))
    return plain_vault, plain_home


def test_paths(vault, home):
    """Where the record and the log are kept. Run against the practice home a
    case above has already used, so these are the real default places."""
    check("paths", "the record is kept at ~/.config/moblee/state/turn-end-commit.json",
          state_file(home).is_file(), state_file(home))
    check("paths", "the log is kept at ~/.config/moblee/logs/turn-end-commit.log",
          log_file(home).is_file()
          and len(log_file(home).read_text(encoding="utf-8").splitlines()) >= 1,
          log_file(home))
    check("paths", "nothing is written inside either assistant's own folder",
          not (home / ".claude").exists() and not (home / ".codex").exists(),
          sorted(p.name for p in home.iterdir()))

    # The two overrides the pack's tests use, proved rather than assumed.
    other_vault, other_home, _ = new_wiki("overrides")
    write(other_vault / "wiki" / "Shelves.md", "# Shelves\n\nPut up.\n")
    elsewhere = other_home / "somewhere else"
    done, record = run_script(
        other_vault, other_home, {"session_id": "s-overrides",
                                  "hook_event_name": "Stop"},
        extra_env={"MOBLEE_TURN_END_STATE": str(elsewhere / "record.json"),
                   "MOBLEE_TURN_END_LOG": str(elsewhere / "run.log")})
    check("paths", "MOBLEE_TURN_END_STATE and MOBLEE_TURN_END_LOG move both files",
          record.get("state") == "committed"
          and (elsewhere / "record.json").is_file()
          and (elsewhere / "run.log").is_file()
          and not state_file(other_home).exists()
          and not log_file(other_home).exists(),
          sorted(p.name for p in elsewhere.iterdir()) if elsewhere.is_dir() else "none")


def test_pruning():
    """Records over 30 days old are dropped by rewriting the one record file."""
    vault, home, _ = new_wiki("pruning")
    write(vault / "wiki" / "Attic.md", "# Attic\n\nInsulated.\n")
    old = (datetime.datetime.now().astimezone()
           - datetime.timedelta(days=90)).isoformat(timespec="seconds")
    recent = (datetime.datetime.now().astimezone()
              - datetime.timedelta(days=2)).isoformat(timespec="seconds")
    seeded = {
        "s-ninety-days-ago": {"session": "s-ninety-days-ago", "title": "An old conversation",
                              "at": old, "state": "committed", "commits": ["aaaaaaa"],
                              "own_left": [], "other_left": [], "reason": ""},
        "s-two-days-ago": {"session": "s-two-days-ago", "title": "A recent conversation",
                           "at": recent, "state": "committed", "commits": ["bbbbbbb"],
                           "own_left": [], "other_left": [], "reason": ""},
    }
    write(state_file(home), json.dumps(seeded, indent=1) + "\n")
    was_inode = state_file(home).stat().st_ino
    files_before = files_under(home)

    done, record = run_script(vault, home, {"session_id": "s-today",
                                            "hook_event_name": "Stop"})
    kept = records(home)
    check("pruning", "a record over 30 days old is dropped",
          "s-ninety-days-ago" not in kept, sorted(kept))
    check("pruning", "the records either side of it are kept",
          "s-two-days-ago" in kept and "s-today" in kept, sorted(kept))
    check("pruning", "the record file is rewritten in place: the same file, not a new one",
          state_file(home).stat().st_ino == was_inode,
          "%s then %s" % (was_inode, state_file(home).stat().st_ino))
    check("pruning", "and no file anywhere under the home folder disappeared",
          files_before <= files_under(home),
          sorted(files_before - files_under(home))[:3])

    # A record file full of nonsense: the run must still work and still record.
    vault2, home2, _ = new_wiki("bad-record")
    write(vault2 / "wiki" / "Cellar.md", "# Cellar\n\nDamp-proofed.\n")
    write(state_file(home2), "{this is not json at all\n")
    done, record = run_script(vault2, home2, {"session_id": "s-after-nonsense",
                                              "hook_event_name": "Stop"})
    check("pruning", "a record file that cannot be read is treated as empty, never as an error",
          done.returncode == 0 and record.get("state") == "committed"
          and "s-after-nonsense" in records(home2), done.stderr.strip()[:50])


def test_safety():
    """Read from the script's own text.

    Every name looked for below is spelled in two halves on purpose. Spelled
    out whole, this test file would itself read to the pack's safety guard as a
    script that deletes or rewrites, and then it could not be run from a shell
    at all — which is exactly the guard doing its job.
    """
    text = SCRIPT.read_text(encoding="utf-8")

    def found(*halves):
        """Which of these names appear in the script. None of them should."""
        return [n for n in halves if n in text]

    deleting = found("un" + "link(", "os.re" + "move(", "r" + "mtree",
                     "os.rm" + "dir", "shutil", "missing_ok")
    check("safety", "the script names no way of deleting a file",
          deleting == [], deleting)
    bypass = found("--no-" + "ver" + "ify", "GATE_" + "SOFT")
    check("safety", "the script never bypasses the commit gate",
          bypass == [], bypass)
    sending = found('"pu' + 'sh"', '"fe' + 'tch"', '"rem' + 'ote"')
    check("safety", "the script never sends the wiki anywhere",
          sending == [], sending)
    rewriting = found("--" + "hard", "--" + "force", "filter-" + "bra" + "nch",
                      '"reba' + 'se"', '"res' + 'et"')
    check("safety", "the script never rewrites the wiki's history",
          rewriting == [], rewriting)
    # (v0.10.0) The two assistants' own folders. The plain word is no longer
    # the test, because the script now has to NAME one of them: ".claude/"
    # inside the WIKI, which is where Moblee keeps the wiki's permission rules
    # and which the end-of-reply save deliberately leaves for the owner. What
    # is tested is the thing that would matter — a path built out of the home
    # folder into one of them — and then, below, that the only folder the
    # script reaches out of the home folder for is Moblee's own.
    homely = [l.strip() for l in text.splitlines()
              if (".cla" + "ude") in l or (".co" + "dex") in l]
    reaching = [l for l in homely
                if "home" in l.lower() or "expanduser" in l or "~/" in l]
    check("safety", "nothing in the script writes inside an assistant's own folder",
          reaching == [], reaching[:1])
    homes = re.findall(r"Path\.home\(\)\s*/\s*\"([^\"]+)\"", text)
    check("safety", "and the only folder it reaches out of the home folder for is Moblee's own",
          set(homes) == {".config"}, sorted(set(homes)))
    # Whole words, so that ordinary English is not mistaken for a relation
    # ("reason" holds "son"). This script is part of a public product: it must
    # name no person, no family relation and no private place. The user name
    # of whoever runs the test is read from the Mac, so no name is written here.
    me = re.escape(getpass.getuser().lower())
    private = re.findall(
        r"\b(?:" + me + r"|wife|husband|father|mother|"
        r"brother|sister|son|daughter|uncle|aunt|cousin)\b|/users/",
        text.lower())
    check("safety", "the script names nobody, no relation and no private place",
          private == [], sorted(set(private)))


def test_by_hand(vault, home):
    """The two switches an owner or a helper might use, and a folder that is
    not a wiki with a history."""
    done, _ = run_script(vault, home, {}, args=("--status", "s-no-transcript"))
    try:
        shown = json.loads(done.stdout)
    except ValueError:
        shown = {}
    check("by hand", "--status prints that one conversation's record",
          done.returncode == 0 and shown.get("session") == "s-no-transcript"
          and shown.get("state") == "committed", done.stdout.strip()[:50])
    done, _ = run_script(vault, home, {}, args=("--status", "never-happened"))
    check("by hand", "--status for a conversation it has never seen prints an empty record",
          done.returncode == 0 and done.stdout.strip() in ("{}", "{\n}"),
          done.stdout.strip()[:30])
    done, _ = run_script(vault, home, {}, args=("--help",))
    check("by hand", "--help explains it in plain words and exits 0",
          done.returncode == 0 and "end of every reply" in done.stdout
          and "ever deleted" in done.stdout.lower()
          and "~/.config/moblee/state/" in done.stdout, done.returncode)
    done, _ = run_script(vault, home, {}, args=("--wipe-everything",))
    check("by hand", "a switch it does not know is refused in plain words, and does nothing",
          done.returncode == 2 and "not something this understands" in done.stderr,
          done.stderr.strip()[:50])

    plain = Path(tempfile.mkdtemp(prefix="turn-end-not-a-wiki-",
                                  dir=os.environ.get("TMPDIR") or None))
    WIKIS.append(plain)
    (plain / "home").mkdir()
    done, record = run_script(plain, plain / "home", {"session_id": "s-nowhere",
                                                      "hook_event_name": "Stop"})
    check("by hand", "a folder that is not a wiki with a history is reported, not crashed",
          done.returncode == 0 and record.get("state") == "error"
          and "no wiki with a history" in record.get("reason", ""),
          record.get("reason", "")[:50])


def runtime_home(name):
    """(0.17.0) A sandboxed home folder with Moblee's runtime folder laid down
    in it by the pack's own installer, and that folder."""
    root = Path(tempfile.mkdtemp(prefix="turn-end-%s-" % name,
                                 dir=os.environ.get("TMPDIR") or None))
    WIKIS.append(root)
    home = root / "home"
    home.mkdir()
    env = dict(os.environ, HOME=str(home))
    done = subprocess.run([sys.executable, str(RUNTIME_INSTALLER)], capture_output=True,
                          text=True, env=env, timeout=120)
    last = done.stdout.strip().splitlines()[-1] if done.stdout.strip() else ""
    folder = Path(last.split(" ", 1)[1]) if last.startswith("@@moblee-runtime ") else None
    return home, folder, done


def launch(launcher, target, home, payload, *args, vault_env=None):
    """The launcher, run as a hook runs it: no MOBLEE_VAULT unless asked for,
    so it is the launcher that says which wiki."""
    env = dict(os.environ, HOME=str(home), GIT_CONFIG_NOSYSTEM="1")
    for leftover in ("MOBLEE_VAULT", "MOBLEE_TURN_END_STATE", "MOBLEE_TURN_END_LOG"):
        env.pop(leftover, None)
    if vault_env:
        env["MOBLEE_VAULT"] = str(vault_env)
    flags = [a for a in args if a == "--soft"]
    rest = [a for a in args if a != "--soft"]
    return subprocess.run([sys.executable, str(launcher), *flags, str(target), *rest],
                          input=json.dumps(payload), capture_output=True, text=True,
                          env=env, timeout=180)


def test_outside():
    """(0.17.0) The end-of-reply save runs from Moblee's runtime folder outside
    the wiki, through the launcher, which checks every file there first. A
    changed file is refused in one plain line and nothing runs; the wiki's own
    copy of the script is never what runs."""
    home, folder, done = runtime_home("outside")
    launcher = (folder / "moblee-run.py") if folder else None
    check("outside", "the pack's installer lays the runtime folder down in the home folder given",
          done.returncode == 0 and launcher is not None and launcher.is_file()
          and str(folder).startswith(str(home / "Library" / "Application Support" / "Moblee" / "runtime")),
          done.stdout.strip()[:60])
    if launcher is None or not launcher.is_file():
        return
    listed = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["files"]
    check("outside", "its list names the save, the tour, the gate, both git hooks and the launcher",
          {"turn-end-commit.py", "first-days.py", "vault-gate.py", "hooks/pre-commit",
           "hooks/post-commit", "moblee-run.py"} <= set(listed), sorted(listed)[:4])
    check("outside", "and the files are written read-only",
          not os.access(folder / "turn-end-commit.py", os.W_OK),
          oct((folder / "turn-end-commit.py").stat().st_mode))

    vault, vhome, _ = new_wiki("outside-wiki")
    # The wiki's own copy is a stand-in that leaves a mark if it is ever run.
    mark = vault.parent / "the-wiki-copy-ran.txt"
    write(vault / "scripts" / "turn-end-commit.py",
          "open(%r, 'a').write('ran')\n" % str(mark))
    g(vault, vhome, "add", "-A")
    g(vault, vhome, "commit", "-q", "-m", "the wiki's own stand-in")
    write(vault / "wiki" / "Garden.md", "# Garden\n\nThe roses are out.\n")
    target = vault / "scripts" / "turn-end-commit.py"
    done = launch(launcher, target, home, {"session_id": "s-outside", "hook_event_name": "Stop"},
                  "--now")
    record = {}
    try:
        record = json.loads(done.stdout)
    except ValueError:
        pass
    check("outside", "through the launcher, the save runs for the wiki the hook names",
          done.returncode == 0 and record.get("state") == "committed"
          and dirty(vault, vhome) == "", (done.stdout + done.stderr).strip()[:60])
    check("outside", "and the wiki's own copy of the script is never what runs",
          not mark.exists())

    # A file in the runtime folder changed: refused, nothing runs, one line.
    changed = folder / "turn-end-commit.py"
    changed.chmod(0o644)
    changed.write_text(changed.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    write(vault / "wiki" / "Garden.md", "# Garden\n\nThe roses are over.\n")
    before = history(vault, vhome)
    done = launch(launcher, target, home, {"session_id": "s-changed", "hook_event_name": "Stop"},
                  "--now")
    lines = [l for l in done.stderr.splitlines() if l.strip()]
    check("outside", "a changed file in the runtime folder is refused, with exit 1 and nothing run",
          done.returncode == 1 and history(vault, vhome) == before and not mark.exists(),
          done.returncode)
    check("outside", "and the owner is told in one plain line to press Check my wiki",
          len(lines) == 1 and "Check my wiki" in lines[0] and "turn-end-commit.py has changed" in lines[0],
          lines[:1])
    # (0.17.0 review) each hook checks only the launcher, its own script and
    # hooks/: the save's change is no reason to stop the commit gate. The
    # gate's own script changed is, and its refusal lets the commit through.
    gate = folder / "vault-gate.py"
    gate.chmod(0o644)
    gate.write_text(gate.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    done = launch(launcher, vault / "scripts" / "vault-gate.py", home, {}, "--soft")
    check("outside", "the commit gate's refusal lets the commit through (exit 0), still with the line",
          done.returncode == 0 and "Check my wiki" in done.stderr
          and "vault-gate.py has changed" in done.stderr, done.stderr.strip()[:80])
    done = subprocess.run([sys.executable, str(launcher), "--check"], capture_output=True,
                          text=True, env=dict(os.environ, HOME=str(home)), timeout=60)
    check("outside", "--check says which file changed and exits 1",
          done.returncode == 1 and "turn-end-commit.py has changed" in done.stdout,
          done.stdout.strip()[:60])

    # A second run of the installer sets the changed folder aside and lays a
    # matching one down; nothing is deleted.
    again = subprocess.run([sys.executable, str(RUNTIME_INSTALLER)], capture_output=True,
                           text=True, env=dict(os.environ, HOME=str(home)), timeout=120)
    kept = folder.parent / ".set-aside"
    aside = sorted(kept.glob("*")) if kept.is_dir() else []
    check("outside", "running the installer again puts Moblee's own copy back and sets the changed one aside",
          again.returncode == 0 and "brought up to date" in again.stdout and len(aside) == 1
          and "# changed" in (aside[0] / "turn-end-commit.py").read_text(encoding="utf-8"),
          again.stdout.strip()[:60])
    done = launch(launcher, target, home, {"session_id": "s-mended", "hook_event_name": "Stop"},
                  "--now")
    check("outside", "and the save runs again", done.returncode == 0 and dirty(vault, vhome) == "",
          (done.stdout + done.stderr).strip()[:60])

    # (0.17.0 review) A change to another hook's script, or to Claude's own
    # additions, does not stop the save; --check lists the additions apart and
    # answers for Moblee's own files only.
    listed = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["files"]
    mod = next((folder / r for r in sorted(listed) if r.startswith("claude-mods/")
                and r.endswith((".json", ".md", ".js", ".ts", ".mjs"))), None)
    tour = folder / "first-days.py"
    for f in [p for p in (mod, tour) if p is not None]:
        f.chmod(0o644)
        f.write_text(f.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    write(vault / "wiki" / "Garden.md", "# Garden\n\nThe roses are pruned.\n")
    done = launch(launcher, target, home, {"session_id": "s-mods", "hook_event_name": "Stop"},
                  "--now")
    check("outside", "a changed mod or tour script does not stop the end-of-reply save",
          mod is not None and done.returncode == 0 and dirty(vault, vhome) == "",
          (done.stdout + done.stderr).strip()[:60])
    tour.chmod(0o644)
    tour.write_text(tour.read_text(encoding="utf-8").replace("\n# changed\n", ""), encoding="utf-8")
    done = subprocess.run([sys.executable, str(launcher), "--check"], capture_output=True,
                          text=True, env=dict(os.environ, HOME=str(home)), timeout=60)
    check("outside", "--check answers for Moblee's own files and lists a changed mod on a line of its own",
          done.returncode == 0 and "Claude's own additions: claude-mods/" in done.stdout,
          done.stdout.strip()[:80])
    if mod is not None:
        mod.write_text(mod.read_text(encoding="utf-8").replace("\n# changed\n", ""), encoding="utf-8")

    # git, pointed at the hooks there by the pack's installer, runs the gate from
    # there. The setting is written from ~, which git expands itself, so that a
    # second Mac with another account name finds its own copy.
    env = dict(os.environ, HOME=str(home), GIT_CONFIG_NOSYSTEM="1")
    env.pop("MOBLEE_VAULT", None)
    wired = subprocess.run([sys.executable, str(RUNTIME_INSTALLER), "--vault", str(vault)],
                           capture_output=True, text=True, env=env, timeout=120)
    raw = subprocess.run(["git", "-C", str(vault), "config", "--local", "core.hooksPath"],
                         capture_output=True, text=True, env=env).stdout.strip()
    expanded = subprocess.run(["git", "-C", str(vault), "config", "--path", "core.hooksPath"],
                              capture_output=True, text=True, env=env).stdout.strip()
    check("outside", "the installer points the wiki's git at the hooks outside it, written from ~",
          wired.returncode == 0 and raw.startswith("~/Library/Application Support/Moblee/runtime/")
          and os.path.realpath(expanded) == os.path.realpath(str(folder / "hooks")),
          "%s | %s" % (raw[:50], wired.stdout.strip()[:40]))
    write(vault / "wiki" / "Linked.md", "# Linked\n\nSee [[A page that is nowhere at all]].\n")
    g(vault, vhome, "add", "-A")
    refused = subprocess.run(["git", "-C", str(vault), "commit", "-q", "-m", "a dangling link"],
                             capture_output=True, text=True, env=env, timeout=120)
    check("outside", "and git, run as the owner runs it, has the gate from there refuse a broken link",
          refused.returncode != 0 and "G6" in refused.stderr, refused.stderr.strip()[-60:])
    write(vault / "wiki" / "Linked.md", "# Linked\n\nNo link after all.\n")
    g(vault, vhome, "add", "-A")
    let_in = subprocess.run(["git", "-C", str(vault), "commit", "-q", "-m", "a plain page"],
                            capture_output=True, text=True, env=env, timeout=120)
    check("outside", "and lets an ordinary commit through", let_in.returncode == 0, let_in.stderr.strip()[-60:])
    # (0.18.4) pages in a folder kept elsewhere, with links that lead nowhere new
    elsewhere = vault.parent / "kept elsewhere"
    write(elsewhere / "deep" / "Kept There.md", "# Kept There\n")
    write(vault.parent / "beside the wiki" / "Beside It.md", "# Beside It\n")
    (elsewhere / "round").symlink_to(elsewhere)
    (elsewhere / "on").symlink_to(vault.parent / "beside the wiki")
    (vault / "wiki" / "Shared").symlink_to(elsewhere)
    (vault / "wiki" / "Up").symlink_to(vault.parent)
    for page, comes_in in (("Kept There", True), ("Beside It", False)):
        write(vault / "wiki" / "Linked.md", "# Linked\n\nSee [[%s]].\n" % page)
        g(vault, vhome, "add", "wiki/Linked.md")
        said = subprocess.run(["git", "-C", str(vault), "commit", "-q", "-m", "a link", "--", "wiki/Linked.md"],
                              capture_output=True, text=True, env=env, timeout=120)
        check("outside", "a page in a linked folder is a page that exists" if comes_in
              else "    and one that is only beside the wiki, or a link further on, is not",
              (said.returncode == 0) == comes_in, said.stderr.strip()[-90:])

    # Only Moblee's own scripts, named under a wiki's scripts/ folder.
    done = launch(launcher, vault / "scripts" / "lint-v2.py", home, {})
    check("outside", "a script that is not one of Moblee's automatic ones is not run",
          done.returncode == 1 and "not something Moblee runs" in done.stderr, done.stderr.strip()[:50])
    # The check-up's proof points the save at a practice wiki with MOBLEE_VAULT,
    # and the launcher must leave that as it is.
    other, ohome, _ = new_wiki("outside-proof")
    write(other / "wiki" / "Proof.md", "# Proof\n\nA one-line edit.\n")
    done = launch(launcher, target, home, {"session_id": "s-proof", "hook_event_name": "Stop"},
                  "--now", vault_env=other)
    check("outside", "a MOBLEE_VAULT already set (the check-up's proof) is left as it is",
          done.returncode == 0 and dirty(other, ohome) == "", (done.stdout + done.stderr).strip()[:60])


def test_moved_out():
    """(0.17.0) An update from 0.16.1: the safety step points this wiki's Stop
    and SessionStart entries at the launcher, in place, and leaves another
    wiki's entry exactly as it is. A second run changes nothing."""
    root = Path(tempfile.mkdtemp(prefix="turn-end-moved-out-",
                                 dir=os.environ.get("TMPDIR") or None))
    WIKIS.append(root)
    home, vault, elsewhere = root / "home", root / "A Wiki", root / "Another Wiki"
    for v in (vault, elsewhere):
        write(v / "wiki" / "Index.md", "# Index\n")
        write(v / "CLAUDE.md", "# Rules\n")
        write(v / "scripts" / "turn-end-commit.py", "# the 0.16.1 copy\n")
        write(v / "scripts" / "first-days.py", "# the 0.16.1 copy\n")

    def old_cmd(path):
        return "python3 '%s'" % path   # the shape 0.16.1 wrote, quoted for the space

    guard = "python3 \"$HOME/.claude/hooks/bash-guard.py\""
    old = {"hooks": {
        "Stop": [{"hooks": [{"type": "command", "command": old_cmd(vault / "scripts" / "turn-end-commit.py")}]},
                 {"hooks": [{"type": "command", "command": old_cmd(elsewhere / "scripts" / "turn-end-commit.py")}]}],
        "SessionStart": [{"hooks": [{"type": "command", "timeout": 10,
                                     "command": old_cmd(vault / "scripts" / "first-days.py")}]}],
        "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": guard}]}],
    }}
    write(home / ".claude" / "settings.json", json.dumps(old, indent=2))
    env = dict(os.environ, HOME=str(home))
    env.pop("MOBLEE_VAULT", None)
    safety_cmd = [sys.executable, str(PACK / "safety" / "install-safety.py"), "--vault", str(vault),
                  "--assistant", "claude"]
    done = subprocess.run(safety_cmd, capture_output=True, text=True, env=env, timeout=180)
    new = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))
    stop = [h["command"] for e in new["hooks"]["Stop"] for h in e["hooks"]]
    start = [h["command"] for e in new["hooks"]["SessionStart"] for h in e["hooks"]]
    runtime = str(home / "Library" / "Application Support" / "Moblee" / "runtime")
    check("moved out", "the safety step runs cleanly over a 0.16.1 settings file",
          done.returncode == 0, (done.stdout + done.stderr).strip()[-70:])
    check("moved out", "this wiki's save now runs through the launcher outside the wiki, in its old place",
          len(stop) == 2 and runtime in stop[0] and "moblee-run.py" in stop[0]
          and stop[0].endswith("turn-end-commit.py'"), stop[:1])
    check("moved out", "the other wiki's save is left exactly as it was",
          stop[1:] == [old["hooks"]["Stop"][1]["hooks"][0]["command"]], stop[1:])
    check("moved out", "the tour moves the same way and keeps its time limit",
          len(start) >= 1 and runtime in start[0] and "first-days.py" in start[0]
          and new["hooks"]["SessionStart"][0]["hooks"][0].get("timeout") == 10, start)
    # (0.17.0) the tutor's weekly tip is entered after the tour, the same way
    check("moved out", "the tutor's weekly tip goes in after it, through the launcher, once",
          len(start) == 2 and runtime in start[1] and "moblee-run.py" in start[1]
          and start[1].replace("'", "").endswith("tutor.py"), start)
    check("moved out", "and the run says so in plain words",
          "outside the wiki" in done.stdout and "end-of-reply save" in done.stdout, done.stdout[-70:])
    again = subprocess.run(safety_cmd, capture_output=True, text=True, env=env, timeout=180)
    newer = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))
    check("moved out", "a second run changes nothing and says it is already registered",
          again.returncode == 0 and newer["hooks"] == new["hooks"]
          and "the end-of-reply save is already registered" in again.stdout, again.stdout[-60:])
    # The registration test still reads the entry as this wiki's own.
    spec = importlib.util.spec_from_file_location("install_safety_moved",
                                                  PACK / "safety" / "install-safety.py")
    safety = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(safety)
    check("moved out", "and the entry that runs the launcher is read as this wiki's save, not another's",
          safety.stop_state(newer["hooks"]["Stop"], vault)[0] is True
          and safety.stop_state(newer["hooks"]["Stop"][:1], elsewhere)[0] is False)

    # (0.17.0 review) Only the script word changes: an owner's prefix and
    # arguments stay; an older launcher is swapped for this version's.
    script = str(vault / "scripts" / "turn-end-commit.py")
    here = shlex.quote(str(safety.runtime_dir() / "moblee-run.py"))
    owned = "cd /tmp && /usr/bin/python3 %s --quiet" % shlex.quote(script)
    got = safety.relaunched(owned, vault, ("scripts", "turn-end-commit.py"))
    check("moved out", "an owner's prefix and arguments are kept; only the script word gains the launcher",
          got == "cd /tmp && /usr/bin/python3 %s %s --quiet" % (here, shlex.quote(script)), got)
    older = "python3 %s %s" % (shlex.quote("/x/Moblee/runtime/0.0.1/moblee-run.py"), shlex.quote(script))
    got = safety.relaunched(older, vault, ("scripts", "turn-end-commit.py"))
    check("moved out", "an older launcher is swapped for this version's, and nothing else",
          got == "python3 %s %s" % (here, shlex.quote(script)), got)
    current = "python3 %s %s" % (here, shlex.quote(script))
    check("moved out", "a command already on this version's launcher is left as it is",
          safety.relaunched(current, vault, ("scripts", "turn-end-commit.py")) == current)

    # ChatGPT's save is moved only on the owner's word (--move-chatgpt-save):
    # one entry's command changes, every other character stays, and the
    # owner is told to trust it again.
    codex = home / ".codex" / "hooks.json"
    codex.parent.mkdir(parents=True, exist_ok=True)
    text = ('{\n  "hooks": {\n    "PreToolUse": [\n      {"matcher": "*", "hooks": '
            '[{"type": "command", "command": "python3 /somewhere/else.py"}]}\n    ],\n'
            '    "Stop": [\n      {"matcher": "*", "hooks": [{"type": "command", "command": %s, '
            '"timeout": 90}]}\n    ]\n  }\n}\n') % json.dumps(old_cmd(vault / "scripts" / "turn-end-commit.py"))
    codex.write_text(text, encoding="utf-8")
    env_c = dict(env)
    env_c.pop("CODEX_HOME", None)
    moved = subprocess.run([sys.executable, str(PACK / "safety" / "install-safety.py"), "--vault", str(vault),
                            "--move-chatgpt-save"], capture_output=True, text=True, env=env_c, timeout=180)
    after = codex.read_text(encoding="utf-8")
    entry = json.loads(after)["hooks"]["Stop"][0]["hooks"][0]["command"]
    check("moved out", "--move-chatgpt-save points ChatGPT's save at the launcher outside the wiki",
          moved.returncode == 0 and runtime in entry and entry.endswith("turn-end-commit.py'"),
          (moved.stdout + moved.stderr).strip()[-80:])
    check("moved out", "and changes not one other character of the hooks file",
          after.replace(json.dumps(entry), json.dumps(old_cmd(vault / "scripts" / "turn-end-commit.py"))) == text)
    check("moved out", "and tells the owner to trust it again, with the steps",
          "trust it" in moved.stdout and "Press Trust" in moved.stdout, moved.stdout[-80:])
    again = subprocess.run([sys.executable, str(PACK / "safety" / "install-safety.py"), "--vault", str(vault),
                            "--move-chatgpt-save"], capture_output=True, text=True, env=env_c, timeout=180)
    check("moved out", "a second run changes nothing",
          again.returncode == 0 and codex.read_text(encoding="utf-8") == after
          and "nothing to change" in again.stdout, again.stdout[-60:])


def in_wiki(mod, vault, what):
    """Run something of the script's own with this practice wiki as the wiki."""
    was = os.environ.get("MOBLEE_VAULT")
    os.environ["MOBLEE_VAULT"] = str(vault)
    try:
        return what()
    finally:
        if was is None:
            os.environ.pop("MOBLEE_VAULT", None)
        else:
            os.environ["MOBLEE_VAULT"] = was


def test_interrupted():
    """(0.18.4 data review) A save stopped part-way, as a restart stops it.

    The save staged its files before it committed them. Stopped between the
    two, it left them staged; a page changed after that read as a snapshot
    somebody had made on purpose, and was held back for good.
    """
    vault, home, _ = new_wiki("interrupted", with_gate=False)
    hook = vault / ".git" / "hooks" / "pre-commit"
    began, go = vault.parent / "began", vault.parent / "go"
    write(hook, "#!/bin/sh\n[ -e '%s' ] && exit 0\necho began > '%s'\nsleep 20\nexit 0\n" % (go, began))
    hook.chmod(0o755)
    page, index = vault / "wiki" / "Cellar.md", vault / "wiki" / "Index.md"
    write(page, "# Cellar\n\nDry.\n")
    write(index, "# Index\n\nOne line per page. Cellar.\n")
    running = subprocess.Popen([sys.executable, str(SCRIPT), "--now"], stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env=sandbox_env(vault, home), start_new_session=True)
    running.stdin.write(json.dumps({"session_id": "s-stopped", "hook_event_name": "Stop"}).encode())
    running.stdin.close()
    waited = 0
    while not began.exists() and waited < 150:
        time.sleep(0.1)
        waited += 1
    os.killpg(running.pid, signal.SIGTERM)
    running.wait()
    time.sleep(0.5)
    check("stopped", "the save really was stopped while the gate was looking, with nothing saved",
          began.exists() and len(history(vault, home)) == 1 and not (vault / ".git" / "index.lock").exists())
    check("stopped", "and has left no version of any page staged",
          g(vault, home, "diff", "--cached", "--name-only").stdout == "", dirty(vault, home))
    write(page, "# Cellar\n\nDry, and swept.\n")
    write(index, "# Index\n\nOne line per page. Cellar, swept.\n")
    write(go, "")
    done, record = run_script(vault, home, {"session_id": "s-after", "hook_event_name": "Stop"})
    check("stopped", "pages changed since are saved by the next reply, none held back",
          record.get("state") == "committed" and record.get("staged_left") == [] and dirty(vault, home) == "",
          "%s %s" % (record.get("state"), record.get("staged_left")))


def test_first_save_ever():
    """(0.18.4 data review) A wiki with no save yet, and a page the gate stops:
    git cannot unstage where there is no last save to go back to."""
    root = Path(tempfile.mkdtemp(prefix="turn-end-first-", dir=os.environ.get("TMPDIR") or None))
    WIKIS.append(root)
    vault, home = root / "Practice Wiki", root / "home"
    home.mkdir()
    write(vault / "wiki" / "Index.md", "# Index\n\nOne line per page.\n")
    write(vault / "wiki" / "A bad one.md", "# A bad one\n\nSee [[A page nobody wrote]].\n")
    hook = vault / ".git" / "hooks" / "pre-commit"
    g(root, home, "init", "-q", "-b", "main", str(vault))
    g(vault, home, "config", "user.email", "practice@example.invalid")
    g(vault, home, "config", "user.name", "Practice Wiki")
    write(hook, "#!/bin/sh\nexec '%s' '%s'\n" % (sys.executable, GATE))
    hook.chmod(0o755)
    done, record = run_script(vault, home, {"session_id": "s-first", "hook_event_name": "Stop"})
    check("stopped", "the first save of all leaves the bad page out and takes the other",
          record.get("other_left") == ["wiki/A bad one.md"] and len(record.get("commits") or []) == 1,
          record.get("other_left"))
    check("stopped", "and the bad page is not left staged",
          g(vault, home, "diff", "--cached", "--name-only").stdout == "", dirty(vault, home))
    write(vault / "wiki" / "A bad one.md", "# A bad one\n\nMended.\n")
    done, record = run_script(vault, home, {"session_id": "s-second", "hook_event_name": "Stop"})
    check("stopped", "mended, it is saved by the next reply and not held back",
          record.get("state") == "committed" and dirty(vault, home) == "", record.get("state"))


def test_words_in_a_title():
    """(0.18.4 data review) git's words were looked for in everything printed,
    the gate's lines included, and those name pages."""
    vault, home, _ = new_wiki("words")
    write(vault / "wiki" / "There is nothing to commit.md", "# There is\n\nSee [[A page nobody wrote]].\n")
    write(vault / "wiki" / "Pond.md", "# Pond\n\nFrogs.\n")
    write(vault / "wiki" / "Rockery.md", "# Rockery\n\nAlpines.\n")
    done, record = run_script(vault, home, {"session_id": "s-words", "hook_event_name": "Stop"})
    check("nothing", "a page named with git's own words does not read as nothing to save",
          record.get("state") == "blocked" and record.get("other_left") == ["wiki/There is nothing to commit.md"]
          and "Pond" not in dirty(vault, home), "%s %s" % (record.get("state"), record.get("commits")))


def test_never_committed_with_nothing(mod):
    """(0.18.4 data review) "committed" is written only over a commit."""
    vault, home, _ = new_wiki("no-commits")
    write(vault / "wiki" / "Pond.md", "# Pond\n\nFrogs.\n")
    real = mod.commit
    mod.commit = lambda *a, **k: ([], [], "")    # another run saved it all in between
    try:
        record = in_wiki(mod, vault, lambda: mod.run({"session_id": "s-none", "hook_event_name": "Stop"}))
    finally:
        mod.commit = real
    check("nothing", "a run that made no commit is never recorded as committed",
          record.get("state") == "clean" and record.get("commits") == [], record.get("state"))


def test_git_itself_refuses(mod):
    """(0.18.4 data review) A refusal that is git's own and the same for every
    page is not looked for in halves, down to each page, at every reply."""
    vault, home, _ = new_wiki("no-name")
    g(vault, home, "config", "--unset", "user.email")
    g(vault, home, "config", "user.useConfigOnly", "true")
    names = ["wiki/Imported/Page %02d.md" % n for n in range(32)]
    for name in names:
        write(vault / name, "# A page\n\nWords.\n")
    real, commits = mod.git, []

    def counting(where, *args, **kw):
        if args[0] == "commit":
            commits.append(1)
        return real(where, *args, **kw)
    mod.git, was_home = counting, os.environ.get("HOME")
    os.environ["HOME"], os.environ["GIT_CONFIG_NOSYSTEM"] = str(home), "1"
    try:
        record = in_wiki(mod, vault, lambda: mod.run({"session_id": "s-no-name", "hook_event_name": "Stop"}))
        mod.write_record("s-no-name", record)
    finally:
        mod.git = real
        os.environ["HOME"] = was_home
        os.environ.pop("GIT_CONFIG_NOSYSTEM", None)
    check("halves", "git's own refusal, the same for every page, is tried three times and no more",
          len(commits) == 3, "%d tries" % len(commits))
    check("halves", "every page is named as not saved, with git's reason",
          record.get("state") == "blocked" and record.get("other_left") == names
          and record.get("git_refused") == names and "fatal" in record.get("reason", ""),
          "%s %s" % (record.get("state"), record.get("reason")))
    check("halves", "and nothing is left staged",
          g(vault, home, "diff", "--cached", "--name-only").stdout == "", dirty(vault, home)[:60])
    rows = [r for r in checkup(vault, home) if "32 files" in r["text"]]
    check("check-up", "the check-up says it was git that refused, not the commit gate",
          len(rows) == 1 and rows[0]["guide"] == "F45" and "gate" not in rows[0]["text"]
          and "git" in rows[0]["text"], rows)
    # One page git cannot read is still found among the rest.
    g(vault, home, "config", "user.email", "practice@example.invalid")
    (vault / names[5]).chmod(0)
    done, record = run_script(vault, home, {"session_id": "s-unread", "hook_event_name": "Stop"})
    (vault / names[5]).chmod(0o644)
    check("halves", "one page git cannot read is still found by halving, and the rest go in",
          record.get("other_left") == [names[5]] and len(record.get("commits") or []) <= 6,
          "%s %s" % (record.get("other_left"), len(record.get("commits") or [])))


def test_marker_left_alone():
    """(0.18.4 data review) The marker the history holds for a folder is left
    where it was, and files that are in no history at all are said to be so."""
    vault, home, _ = new_wiki("marker")
    seeds = vault / "apps" / "seeds"
    write(seeds / "server.py", "print('seeds')\n")
    own_history(seeds, home)
    g(vault, home, "add", "apps/seeds")
    g(vault, home, "commit", "-q", "-m", "saved as a pointer by an earlier Moblee")
    was = g(vault, home, "ls-tree", "HEAD", "apps/seeds").stdout
    write(seeds / "server.py", "print('two')\n")
    g(seeds, home, "add", "-A")
    g(seeds, home, "-c", "user.email=practice@example.invalid", "-c", "user.name=Practice",
      "commit", "-q", "-m", "its own second save")
    write(vault / "wiki" / "Pond.md", "# Pond\n\nFrogs.\n")
    done, record = run_script(vault, home, {"session_id": "s-marker", "hook_event_name": "Stop"})
    check("nested", "a save does not move the marker of a folder with its own history",
          g(vault, home, "ls-tree", "HEAD", "apps/seeds").stdout == was
          and history(vault, home)[-1]["files"] == ["wiki/Pond.md"], history(vault, home)[-1]["files"])
    check("nested", "and the record names it", record.get("markers") == ["apps/seeds"], record.get("markers"))
    # The owner takes the folder's own history out of it.
    os.rename(seeds / ".git", vault.parent / "seeds-history")
    done, record = run_script(vault, home, {"session_id": "s-orphan", "hook_event_name": "Stop"})
    check("nested", "with its own history taken out, its files are not called saved",
          record.get("state") == "held" and record.get("markers") == ["apps/seeds"], record.get("state"))
    rows = [r for r in checkup(vault, home) if "in no history at all" in r["text"]]
    check("check-up", "and the check-up says those files are in no history at all, at PROBLEM with F45",
          len(rows) == 1 and rows[0]["level"] == "PROBLEM" and rows[0]["guide"] == "F45"
          and "seeds" not in rows[0]["text"], rows)


def test_slow_commit(mod):
    """(0.18.4) A save that outlasts the limit.

    Every git command had a limit of 120 seconds, and running out of it ended
    git with a signal it cannot catch, so git left .git/index.lock behind and
    every later save in the wiki did nothing. A large import, or a slow disk,
    was enough. Here the commit gate takes three seconds and the limit, however
    the script spells it, is shortened to one.
    """
    vault, home, _ = new_wiki("slow-commit", with_gate=False)
    hook = vault / ".git" / "hooks" / "pre-commit"
    write(hook, "#!/bin/sh\nsleep 3\nexit 0\n")
    hook.chmod(0o755)
    write(vault / "wiki" / "Attic.md", "# Attic\n\nBoarded out.\n")
    was_vault, was_run = os.environ.get("MOBLEE_VAULT"), mod.subprocess.run
    was_limit = getattr(mod, "GIT_READ_SECONDS", None)

    def short(*args, **kw):
        if kw.get("timeout"):
            kw["timeout"] = 1
        return was_run(*args, **kw)
    os.environ["MOBLEE_VAULT"] = str(vault)
    mod.subprocess.run, mod.GIT_READ_SECONDS = short, 1
    try:
        try:
            state = mod.run({"session_id": "s-slow", "hook_event_name": "Stop"}).get("state")
        except Exception as e:  # what the old code did
            state = type(e).__name__
    finally:
        mod.subprocess.run, mod.GIT_READ_SECONDS = was_run, was_limit
        if was_vault is None:
            os.environ.pop("MOBLEE_VAULT", None)
        else:
            os.environ["MOBLEE_VAULT"] = was_vault
    check("slow", "a save slower than the limit is left to finish", state == "committed", state)
    check("slow", "and leaves no lock file behind to stop every later save",
          not (vault / ".git" / "index.lock").exists())
    check("slow", "the page is in the history", dirty(vault, home) == "", dirty(vault, home)[:60])


def test_stopped_politely(mod):
    """(0.18.4) A git command that only reads does have a limit, and git takes
    the same lock file for a moment while it reads. Stopped, it must be asked,
    which lets it take the lock away. A stand-in git, which tidies up when it
    is asked to stop, as git does."""
    root = Path(tempfile.mkdtemp(prefix="turn-end-polite-", dir=os.environ.get("TMPDIR") or None))
    WIKIS.append(root)
    lock = root / "index.lock"
    fake = root / "bin" / "git"
    write(fake, "#!/bin/sh\nL='%s'\ntrap 'mv \"$L\" \"$L.finished\"; exit 143' TERM\n"
                "echo held > \"$L\"\nn=0\n"
                "while [ $n -lt 100 ]; do sleep 0.1; n=$((n+1)); done\n" % lock)
    fake.chmod(0o755)
    was_path, was_run = os.environ.get("PATH", ""), mod.subprocess.run
    was_limit = getattr(mod, "GIT_READ_SECONDS", None)

    def short(*args, **kw):
        if kw.get("timeout"):
            kw["timeout"] = 1
        return was_run(*args, **kw)
    os.environ["PATH"] = str(fake.parent) + os.pathsep + was_path
    mod.subprocess.run, mod.GIT_READ_SECONDS = short, 1
    said = "finished"
    try:
        mod.git(root, "status")
    except Exception as e:
        said = type(e).__name__
    finally:
        os.environ["PATH"] = was_path
        mod.subprocess.run, mod.GIT_READ_SECONDS = was_run, was_limit
    check("slow", "a reading command that runs out of time is stopped, and said to be",
          said == "TimeoutExpired", said)
    check("slow", "and was asked to stop, so it took its own lock file away",
          not lock.exists() and (root / "index.lock.finished").exists(),
          sorted(q.name for q in root.iterdir()))


def test_lock_file_says_since(mod):
    """(0.18.4) With no limit on a save, the lock it holds says since when, and
    a run that only waits for it does not change that."""
    vault, home, _ = new_wiki("since")
    write(vault / "wiki" / "Loft.md", "# Loft\n\nInsulated.\n")
    path = vault / ".git" / "turn-end-commit.lock"
    write(path, "")
    hours_ago = time.time() - 5 * 3600
    os.utime(path, (hours_ago, hours_ago))
    before = time.time() - 2
    run_script(vault, home, {"session_id": "s-since", "hook_event_name": "Stop"})
    check("slow", "the save's own lock file is dated when the save that holds it began",
          path.stat().st_mtime >= before, path.stat().st_mtime - before)
    os.utime(path, (hours_ago, hours_ago))
    held = path.open("r+")
    fcntl.flock(held, fcntl.LOCK_EX)
    was_wait, was_vault = mod.LOCK_WAIT_SECONDS, os.environ.get("MOBLEE_VAULT")
    mod.LOCK_WAIT_SECONDS = 1
    os.environ["MOBLEE_VAULT"] = str(vault)
    try:
        mod.run({"session_id": "s-waits", "hook_event_name": "Stop"})
    finally:
        mod.LOCK_WAIT_SECONDS = was_wait
        if was_vault is None:
            os.environ.pop("MOBLEE_VAULT", None)
        else:
            os.environ["MOBLEE_VAULT"] = was_vault
    check("slow", "and a run that waits for it leaves that as it was",
          abs(path.stat().st_mtime - hours_ago) < 2, path.stat().st_mtime - hours_ago)
    rows = checkup(vault, home)
    long = [r for r in rows if "still running" in r["text"]]
    check("check-up", "a save that has been running for hours is a LOOK carrying F49",
          len(long) == 1 and long[0]["level"] == "LOOK" and long[0]["guide"] == "F49",
          [r["text"][:40] for r in rows])
    # While that save runs, git's lock file is its own, however old it looks.
    lock = vault / ".git" / "index.lock"
    write(lock, "held by the save\n")
    long_ago = time.time() - 3 * 3600
    os.utime(lock, (long_ago, long_ago))
    rows = checkup(vault, home)
    check("check-up", "and git's lock file is not called left behind while a save is using it",
          not [r for r in rows if "left behind" in r["text"]], [r["text"][:40] for r in rows])
    fcntl.flock(held, fcntl.LOCK_UN)
    held.close()
    rows = checkup(vault, home)
    check("check-up", "with no save running, the same lock file is called left behind",
          len([r for r in rows if "left behind" in r["text"]]) == 1
          and not [r for r in rows if "still running" in r["text"]], [r["text"][:40] for r in rows])


def checkup(vault, home):
    """What the check-up says about saving in this practice wiki, with the
    practice home as the only home it knows."""
    was = os.environ.get("HOME")
    os.environ["HOME"] = str(home)
    try:
        spec = importlib.util.spec_from_file_location("doctor_for_saving", DOCTOR)
        doctor = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(doctor)
        # Whether the script is in the wiki is not the question here, and a
        # stand-in for it would be one more unsaved file in the practice wiki.
        doctor.TURN_END_IN_VAULT = ("CLAUDE.md",)
        f = doctor.Findings()
        doctor.check_saving(f, vault, "claude")
        return f.rows
    finally:
        if was is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = was


def own_history(folder, home, commit=True):
    """Give a folder inside a practice wiki a history of its own."""
    g(folder, home, "init", "-q", "-b", "main")
    if commit:
        g(folder, home, "add", "-A")
        g(folder, home, "-c", "user.email=practice@example.invalid", "-c", "user.name=Practice",
          "commit", "-q", "-m", "its own first save")


def pointers(vault, home):
    return [l.split("\t", 1)[1] for l in g(vault, home, "ls-files", "-s").stdout.splitlines()
            if l.startswith("160000")]


def test_nested():
    """(0.18.4) A folder in the wiki with a history of its own.

    git records such a folder as a bare pointer. The save said "committed",
    and not one file of the folder was in the wiki's history or its copy.
    """
    vault, home, _ = new_wiki("nested")
    write(vault / "apps" / "seeds" / "server.py", "print('seeds')\n")
    own_history(vault / "apps" / "seeds", home)
    write(vault / "apps" / "just begun" / "server.py", "print('begun')\n")
    own_history(vault / "apps" / "just begun", home, commit=False)
    write(vault / "hub" / "recipe.md", "shared\n")
    own_history(vault / "hub", home)
    write(vault / "wiki" / "Orchard.md", "# Orchard\n\nTwo plums.\n")
    done, record = run_script(vault, home, {"session_id": "s-nested", "hook_event_name": "Stop"})
    saves = history(vault, home)
    check("nested", "a folder with a history of its own is not recorded as a bare pointer",
          pointers(vault, home) == [], pointers(vault, home))
    check("nested", "it is named in the record, and the Hub's folder is not",
          record.get("nested_left") == ["apps/just begun", "apps/seeds"], record.get("nested_left"))
    check("nested", "the page beside it goes in, in one save, with nothing called stopped",
          len(saves) == 2 and saves[-1]["files"] == ["wiki/Orchard.md"]
          and record.get("state") == "committed" and record.get("other_left") == [],
          "%s %s" % (record.get("state"), [s["files"] for s in saves[1:]]))
    check("nested", "and nothing in the folder is touched",
          (vault / "apps" / "seeds" / "server.py").read_text(encoding="utf-8") == "print('seeds')\n"
          and g(vault / "apps" / "seeds", home, "status", "--porcelain").stdout == "")
    rows = [r for r in checkup(vault, home) if "a history of their own" in r["text"]
            or "a history of its own" in r["text"]]
    check("check-up", "the check-up names it in plain words, at LOOK with F45, counting two",
          len(rows) == 1 and rows[0]["level"] == "LOOK" and rows[0]["guide"] == "F45"
          and "2 folders" in rows[0]["text"] and "Ask your assistant" in rows[0]["text"],
          rows[0]["text"] if rows else "nothing said")
    check("check-up", "and prints no folder's name", rows and "seeds" not in rows[0]["text"]
          and "begun" not in rows[0]["text"])

    # Nothing else to save: that is not a wiki with nothing left to save.
    done, record = run_script(vault, home, {"session_id": "s-nested-2", "hook_event_name": "Stop"})
    check("nested", "with nothing else changed the record does not say 'clean'",
          record.get("state") == "held" and record.get("commits") == [], record.get("state"))
    told = " ".join(r["text"] for r in checkup(vault, home))
    check("check-up", "and the check-up does not say nothing was left to save",
          "found nothing left to save" not in told and "work of your own" not in told, told[:70])

    # Staged by somebody's `git add .` and not yet in the history: still a
    # folder the save must not turn into a pointer.
    g(vault, home, "add", "apps/seeds")
    write(vault / "wiki" / "Orchard.md", "# Orchard\n\nThree plums.\n")
    done, record = run_script(vault, home, {"session_id": "s-nested-3", "hook_event_name": "Stop"})
    in_head = g(vault, home, "ls-tree", "-r", "HEAD").stdout
    check("nested", "one somebody staged is not saved as a pointer either",
          "160000" not in in_head and "apps/seeds" in (record.get("markers") or []),
          record.get("markers"))


def test_nested_already_tracked():
    """(0.18.4) A folder the wiki's history already holds as a pointer: the
    history is left as it is, and the check-up says what is not in it."""
    vault, home, _ = new_wiki("nested-tracked")
    write(vault / "apps" / "seeds" / "server.py", "print('seeds')\n")
    own_history(vault / "apps" / "seeds", home)
    g(vault, home, "add", "apps/seeds")
    g(vault, home, "commit", "-q", "-m", "saved as a pointer by an earlier Moblee")
    before = history(vault, home)
    write(vault / "apps" / "seeds" / "server.py", "print('changed')\n")
    done, record = run_script(vault, home, {"session_id": "s-tracked", "hook_event_name": "Stop"})
    check("nested", "changed files inside one are not called saved: nothing it could save, no save",
          record.get("state") == "held" and history(vault, home) == before, record.get("state"))
    rows = [r for r in checkup(vault, home) if "only a marker" in r["text"]]
    check("check-up", "the check-up says the history holds only a marker for it, at LOOK with F45",
          len(rows) == 1 and rows[0]["level"] == "LOOK" and rows[0]["guide"] == "F45"
          and "1 folder" in rows[0]["text"] and "seeds" not in rows[0]["text"],
          rows[0]["text"] if rows else "nothing said")


def test_halves():
    """(0.18.4) One page the gate stops among many.

    The whole part was offered again one file at a time, so 2,000 imported
    pages with one bad link became 1,999 saves.
    """
    vault, home, _ = new_wiki("halves")
    for n in range(64):
        write(vault / "wiki" / "Imported" / ("Page %02d.md" % n), "# Page %02d\n\nWords.\n" % n)
    write(vault / "wiki" / "Imported" / "Page 37.md", "# Page 37\n\nSee [[A page nobody wrote]].\n")
    write(vault / "wiki" / "log.md", (vault / "wiki" / "log.md").read_text(encoding="utf-8")
          + "\n## [2026-10-14] note | An entry with no time on it\n\nBody.\n")
    done, record = run_script(vault, home, {"session_id": "s-halves", "hook_event_name": "Stop"},
                              timeout=600)
    saves = history(vault, home)[1:]
    check("halves", "two bad files among 65 cost a handful of saves, not one for every page",
          0 < len(saves) <= 12, "%d saves" % len(saves))
    saved = sorted(f for s in saves for f in s["files"])
    check("halves", "every page the gate is happy with is in, once",
          len(saved) == 63 and len(set(saved)) == 63, len(saved))
    bad = ["wiki/Imported/Page 37.md", "wiki/log.md"]
    check("halves", "only the two bad ones are left, and named", record.get("other_left") == bad,
          record.get("other_left"))
    whys = record.get("left_reasons") or {}
    check("halves", "each with the gate's own reason for that file",
          sorted(whys) == bad and "does not exist" in whys[bad[0]] and "G1" in whys[bad[1]], whys)
    check("halves", "and neither is left staged",
          all(l[0] in " ?" for l in dirty(vault, home).splitlines()), dirty(vault, home)[:60])


def test_held_back_said():
    """(0.18.4) A page staged and then changed again is held back, and was
    called "work of your own" at OK, for ever."""
    vault, home, _ = new_wiki("held-back")
    page = vault / "wiki" / "Workshop.md"
    write(page, "# Workshop\n\nStaged.\n")
    g(vault, home, "add", "wiki/Workshop.md")
    write(page, "# Workshop\n\nStaged, and changed again.\n")
    done, record = run_script(vault, home, {"session_id": "s-held", "hook_event_name": "Stop"})
    check("staged", "with only that page unsaved, the record says held and not the owner's own",
          record.get("state") == "held" and record.get("yours_left") == [], record.get("state"))
    rows = checkup(vault, home)
    said = [r for r in rows if "not saved yet" in r["text"]]
    check("check-up", "the check-up says it is not saved yet, at LOOK with F45, and what to ask",
          len(said) == 1 and said[0]["level"] == "LOOK" and said[0]["guide"] == "F45"
          and "1 page or file" in said[0]["text"] and "Ask your assistant" in said[0]["text"],
          said[0]["text"] if said else [r["text"][:40] for r in rows])
    check("check-up", "and never that it is work of the owner's own, nor its name",
          not [r for r in rows if "of your own" in r["text"] or "Workshop" in r["text"]],
          [r["text"][:60] for r in rows])


def test_whose_record():
    """(0.18.4) Two wikis on one Mac. Every save hook runs at the end of every
    reply, with the one message, so both wikis are saved for one conversation:
    each keeps a record of its own, and the check-up reads its own wiki's."""
    alpha, home, _ = new_wiki("alpha")
    beta, _, _ = new_wiki("beta")
    write(alpha / "wiki" / "Bad.md", "# Bad\n\n[[A page nobody wrote]]\n")
    message = {"session_id": "s-both", "hook_event_name": "Stop", "cwd": str(alpha)}
    where = {str(alpha.resolve()): "blocked", str(beta.resolve()): "clean"}
    for order in ((alpha, beta), (beta, alpha), (alpha, beta)):
        for vault in order:
            run_script(vault, home, message)
        kept = records(home)
        name = "then ".join(v.parent.name.split("-")[2] + " " for v in order).strip()
        check("two wikis", "each wiki has one record of its own (%s)" % name,
              sorted((v.get("wiki"), v.get("state")) for v in kept.values()) == sorted(where.items()),
              sorted((str(v.get("wiki"))[-22:], v.get("state")) for v in kept.values()))
        check("two wikis", "the conversation's plain name keeps the wiki it is held in (%s)" % name,
              (kept.get("s-both") or {}).get("wiki") == str(alpha.resolve()), sorted(k[:20] for k in kept))
        rows = checkup(beta, home)
        check("check-up", "the clean wiki is not told of the other's page (%s)" % name,
              not [r for r in rows if "gate stopped" in r["text"]]
              and [r for r in rows if "nothing left to save" in r["text"]], [r["text"][:50] for r in rows])
        rows = checkup(alpha, home)
        check("check-up", "and the one with a page stopped is told (%s)" % name,
              len([r for r in rows if "gate stopped 1 file" in r["text"]]) == 1, [r["text"][:50] for r in rows])
    done, _ = run_script(beta, home, {}, args=("--status", "s-both"))
    check("two wikis", "--status, asked from one wiki, answers for that wiki",
          json.loads(done.stdout or "{}").get("wiki") == str(beta.resolve()), done.stdout[:60])
    # The same wiki, its capitals typed another way, where the disk takes them for one.
    typed = beta.parent / beta.name.upper()
    if typed.is_dir():
        run_script(typed, home, dict(message, cwd=str(typed)))
        kept = [v for v in records(home).values() if "alpha" not in str(v.get("wiki"))]
        check("two wikis", "one wiki spelt two ways is not two",
              [r for r in checkup(beta, home) if "nothing left to save" in r["text"]]
              and all(os.path.samefile(v["wiki"], beta) for v in kept), [str(v.get("wiki"))[-22:] for v in kept])
    # A record from before this has no wiki in it, and is read as it was, until the wiki has one of its own.
    gamma, home2, _ = new_wiki("gamma")
    old = {"session": "s-old", "title": "Old", "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "state": "blocked", "commits": [], "own_left": ["wiki/A.md"], "other_left": [], "reason": ""}
    write(state_file(home2), json.dumps({"s-old": old}))
    check("check-up", "a record with no wiki in it is read as before",
          len([r for r in checkup(gamma, home2) if "gate stopped 1 file" in r["text"]]) == 1)
    run_script(gamma, home2, {"session_id": "s-new", "hook_event_name": "Stop"})
    check("check-up", "until the wiki has one of its own",
          not [r for r in checkup(gamma, home2) if "gate stopped" in r["text"]])


BROKEN_GATE = """import sys
from pathlib import Path
seen = Path(__file__).resolve().parent.parent.parent / "gate-runs.txt"
with seen.open("a") as f:
    f.write("run\\n")
if len(seen.read_text().splitlines()) <= %d:
    raise FileNotFoundError(2, "No such file or directory", ".git/objects/ab")
"""


def test_gate_that_crashes():
    """(0.18.4) The gate's own program ending in an error is not the gate
    stopping a page, and is not about any page."""
    vault, home, _ = new_wiki("gate-crash", with_gate=False)
    hook = vault / "scripts" / "hooks" / "pre-commit"
    write(hook, HOOK.read_text(encoding="utf-8"))
    hook.chmod(0o755)
    write(vault / "scripts" / "vault-gate.py", BROKEN_GATE % 10000)
    g(vault, home, "add", "-A")
    g(vault, home, "commit", "-q", "-m", "a gate that always fails")
    g(vault, home, "config", "core.hooksPath", "scripts/hooks")
    names = ["wiki/Imported/Page %02d.md" % n for n in range(16)]
    for name in names:
        write(vault / name, "# A page\n\nWords.\n")
    done, record = run_script(vault, home, {"session_id": "s-crash", "hook_event_name": "Stop"})
    seen = vault.parent / "gate-runs.txt"
    check("crash", "a gate that fails for every page alike is tried three times and no more",
          len(seen.read_text().splitlines()) == 3, len(seen.read_text().splitlines()))
    check("crash", "every page is named as not saved, and by the gate's fault",
          record.get("other_left") == names and record.get("gate_crashed") == names and not record.get("git_refused"),
          record.get("gate_crashed"))
    check("crash", "the reason kept is the last line, which says what went wrong",
          "FileNotFoundError" in record.get("reason", "") and "Traceback" not in json.dumps(record), record.get("reason"))
    check("crash", "it is told apart from a page being stopped, for the band above the prompt too",
          record.get("state") == "error", record.get("state"))
    rows = [r for r in checkup(vault, home) if "16 files" in r["text"]]
    check("check-up", "the check-up says the gate failed, and not that it stopped the pages",
          len(rows) == 1 and rows[0]["guide"] == "F45" and "gate stopped" not in rows[0]["text"]
          and "fault in the gate, not in your pages" in rows[0]["text"] and "FileNotFound" not in rows[0]["text"], rows)
    # One that fails once: every page still goes in.
    write(vault / "scripts" / "vault-gate.py", BROKEN_GATE % 0)
    g(vault, home, "commit", "-q", "-am", "a gate that works")
    for pages in (names[:1], names):
        runs = len(seen.read_text().splitlines())
        for name in pages:
            write(vault / name, "# A page\n\nWords and more, %d.\n" % runs)
        write(vault / "scripts" / "vault-gate.py", BROKEN_GATE % (runs + 1))
        g(vault, home, "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "fails once more", "scripts/vault-gate.py")
        done, record = run_script(vault, home, {"session_id": "s-once", "hook_event_name": "Stop"})
        check("crash", "a gate that fails once holds back none of %d" % len(pages),
              record.get("state") == "committed" and not record.get("other_left")
              and "Imported" not in dirty(vault, home), "%s %s" % (record.get("state"), record.get("other_left")))


VANISHING = """import os, runpy, sys
real, gone = os.scandir, sys.argv[1]
def scandir(*args):   # pathlib of 3.9 calls it as a method of its own
    path = args[-1] if args else "."
    if str(path).rstrip("/").endswith(gone):
        raise FileNotFoundError(2, "No such file or directory", str(path))
    return real(path)
os.scandir = scandir
sys.argv = [sys.argv[2]]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def test_gate_walks():
    """(0.18.4) The gate lists the wiki's pages to know which links lead
    somewhere. It went through .git as well, where git's own tidying takes
    folders away while it looks, and it ended in an error."""
    vault, home, _ = new_wiki("gate-walk", with_gate=False)
    write(vault / "wiki" / "Garden" / "Roses.md", "# Roses\n")
    write(vault / "wiki" / "Shed" / "Tools.md", "# Tools\n")
    write(vault / ".git-set-aside-2026-01-02" / "Old.md", "# Old\n")
    g(vault, home, "add", "wiki")
    g(vault, home, "commit", "-q", "-m", "pages")
    runner = vault.parent / "vanishing.py"
    write(runner, VANISHING)

    def gate(gone):
        env = sandbox_env(vault, home)
        done = subprocess.run([sys.executable, str(runner), gone, str(GATE)], cwd=str(vault), env=env,
                              capture_output=True, text=True, timeout=60)
        return done.returncode, done.stdout + done.stderr

    write(vault / "wiki" / "Pond.md", "# Pond\n\n[[Roses]], [[Garden]].\n")
    g(vault, home, "add", "wiki/Pond.md")
    folder = sorted(p.name for p in (vault / ".git" / "objects").iterdir() if len(p.name) == 2)[0]
    code, said = gate(".git/objects/" + folder)
    check("walk", "a folder git takes away while the gate looks does not end it",
          code == 0 and "Traceback" not in said, said.strip()[-70:])
    code, said = gate("wiki/Shed")
    check("walk", "nor does one of the wiki's own", code == 0 and "Traceback" not in said, said.strip()[-70:])
    check("walk", "a folder's name is still told apart from a page's", "W2" in said, said[:70])
    write(vault / "wiki" / "Pond.md", "# Pond\n\n[[Old]] and [[Nowhere]].\n")
    g(vault, home, "add", "wiki/Pond.md")
    code, said = gate("nothing is gone")
    check("walk", "a page in a history set aside is not one of the wiki's, and a link to nowhere is still stopped",
          code == 1 and "[[Old]]" in said and "[[Nowhere]]" in said, said.strip()[-70:])


def test_disk_full(mod):
    """(0.18.4) A full disk is a full disk: not the gate, and not a page."""
    vault, home, _ = new_wiki("disk-full")
    names = ["wiki/Imported/Page %02d.md" % n for n in range(8)]
    for name in names:
        write(vault / name, "# A page\n\nWords.\n")
    real = mod.git

    def full(where, *args, **kw):
        if args[0] == "commit":
            return subprocess.CompletedProcess(args, 128, "", "fatal: sha1 file '.git/objects/pack/tmp' write error. "
                                                              "Out of diskspace\n")
        return real(where, *args, **kw)
    mod.git, was_home = full, os.environ.get("HOME")
    os.environ["HOME"] = str(home)
    try:
        record = in_wiki(mod, vault, lambda: mod.run({"session_id": "s-full", "hook_event_name": "Stop"}))
        mod.write_record("s-full", record)
    finally:
        mod.git = real
        os.environ["HOME"] = was_home
    check("disk", "a full disk is recorded as one, with every page named",
          record.get("trouble") == "disk" and record.get("other_left") == names and "full" in record.get("reason", ""),
          "%s %s" % (record.get("state"), record.get("reason")))
    rows = [r for r in checkup(vault, home) if "8 files" in r["text"]]
    check("check-up", "the check-up says there was no room, that nothing is lost, and how to make some",
          len(rows) == 1 and "no room left on the disk" in rows[0]["text"] and "still on the disk" in rows[0]["text"]
          and "System Settings" in rows[0]["text"] and "gate" not in rows[0]["text"], rows)


def test_history_that_does_not_read():
    """(0.18.4) A history git cannot read is not one away from its branch, and
    does not start again by itself."""
    aside = {}
    for what in ("objects", "HEAD", "one save", "index"):
        vault, home, _ = new_wiki("unread-" + what.replace(" ", "-"))
        write(vault / "wiki" / "Pond.md", "# Pond\n\nFrogs.\n")
        git_dir = vault / ".git"
        if what == "HEAD":
            write(git_dir / "HEAD", "this is not what git keeps here\n")
        elif what == "index":
            os.rename(git_dir / "index", vault.parent / "index-aside")
            write(git_dir / "index", "not a list git can read\n")
        else:
            part = git_dir / "objects"
            if what == "one save":
                part = part / g(vault, home, "rev-parse", "HEAD").stdout[:2]
            aside[what] = (part, vault.parent / "taken")
            os.rename(*aside[what])
        done, record = run_script(vault, home, {"session_id": "s-unread", "hook_event_name": "Stop"})
        wanted = "index" if what == "index" else "history"
        check("damage", "%s: recorded as what it is" % what,
              record.get("state") == "error" and record.get("trouble") == wanted
              and "CalledProcessError" not in record.get("reason", ""),
              "%s %s %s" % (record.get("state"), record.get("trouble"), record.get("reason")))
        rows = checkup(vault, home)
        said = [r for r in rows if "last end-of-reply save" in r["text"]]
        check("check-up", "%s: no word of a branch, nor of starting again by itself" % what,
              len(said) == 1 and "branch" not in said[0]["text"] and "by themselves" not in said[0]["text"]
              and "nor will the next" in said[0]["text"] and "on the disk" in said[0]["text"],
              said[0]["text"] if said else [r["text"][:40] for r in rows])
        if what in aside:
            os.rename(aside[what][1], aside[what][0])
            said = [r for r in checkup(vault, home) if "last end-of-reply save" in r["text"]]
            check("check-up", "%s: put right since, the line says so" % what,
                  len(said) == 1 and said[0]["level"] == "OK" and "reads properly now" in said[0]["text"], said)
            done, record = run_script(vault, home, {"session_id": "s-unread", "hook_event_name": "Stop"})
            check("damage", "%s: and the next save takes what was left" % what,
                  record.get("state") == "committed" and dirty(vault, home) == "", record.get("state"))


def test_page_become_folder():
    """(0.18.4) A page taken away and a folder made with its name: everything
    was saved, and one file was said to be stopped by the gate."""
    vault, home, _ = new_wiki("page-folder")
    write(vault / "wiki" / "Walks.md", "# Walks\n")
    write(vault / "wiki" / "Rides.md", "# Rides\n")
    g(vault, home, "add", "-A")
    g(vault, home, "commit", "-q", "-m", "pages")
    for name in ("Walks.md", "Rides.md"):
        os.rename(vault / "wiki" / name, vault.parent / name)
        (vault / "wiki" / name).mkdir()
    write(vault / "wiki" / "Walks.md" / "Coast.md", "# Coast\n")
    write(vault / "wiki" / "Other.md", "# Other\n")
    done, record = run_script(vault, home, {"session_id": "s-folder", "hook_event_name": "Stop"})
    held = set(g(vault, home, "ls-tree", "-r", "--name-only", "HEAD").stdout.split())
    check("folder", "the folder's page is saved and the old page's going with it",
          "wiki/Walks.md/Coast.md" in held and "wiki/Walks.md" not in held and "wiki/Other.md" in held, sorted(held))
    check("folder", "and nothing is said to be stopped",
          record.get("state") == "committed" and record.get("other_left") == [] and not record.get("git_refused"),
          "%s %s" % (record.get("state"), record.get("reason")))


def test_moblees_own():
    """(0.18.4) Moblee's own files, put in the wiki by an update that could not
    be saved, are not work of the owner's own."""
    vault, home, _ = new_wiki("moblees-own", with_gate=False)
    shipped = (PACK / "scripts" / "lint-v2.py").read_bytes()
    write(vault / "scripts" / "mine.py", "# mine\n")
    (vault / "scripts" / "lint-v2.py").write_bytes(shipped)
    write(vault / "scripts" / "orient-extras.sh", "# laid down by the update\n")
    # The update's own note of what it left, as scripts/update.sh writes it:
    # under the wiki's place, which scripts/wiki-place.py says.
    wiki = subprocess.run([sys.executable, str(PACK / "scripts" / "wiki-place.py"), str(vault)],
                          capture_output=True, text=True).stdout.split("\n")[0]

    def print_of(data):
        return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    left = (vault / "scripts" / "orient-extras.sh").read_bytes()
    write(home / ".config" / "moblee" / "update-left" / print_of(wiki.encode("utf-8")),
          wiki + "\n" + print_of(left) + "\tnone\tscripts/orient-extras.sh\n")
    done, record = run_script(vault, home, {"session_id": "s-left", "hook_event_name": "Stop"})
    check("yours", "all three are left", len(record.get("yours_left") or []) == 3, record.get("yours_left"))
    rows = checkup(vault, home)
    own = [r["text"] for r in rows if "held work of your own" in r["text"]]
    moblees = [r["text"] for r in rows if "not yet in its history" in r["text"]]
    check("check-up", "only the owner's own file is called theirs",
          len(own) == 1 and "1 file held work of your own" in own[0], own)
    check("check-up", "Moblee's two are called Moblee's, and what saves them is said",
          len(moblees) == 1 and "2 files" in moblees[0] and "next update" in moblees[0], moblees)
    write(vault / "scripts" / "orient-extras.sh", "# laid down by the update\n# and a word of the owner's\n")
    run_script(vault, home, {"session_id": "s-left", "hook_event_name": "Stop"})
    own = [r["text"] for r in checkup(vault, home) if "held work of your own" in r["text"]]
    check("check-up", "one the owner has written in since is theirs again",
          len(own) == 1 and "2 files held work of your own" in own[0], own)
    # The wiki named in other capitals, which a Mac takes for the same folder.
    write(vault / "scripts" / "orient-extras.sh", "# laid down by the update\n")
    if (vault.parent / "practice wiki").exists():
        run_script(vault.parent / "practice wiki", home, {"session_id": "s-left", "hook_event_name": "Stop"})
        rows = checkup(vault.parent / "practice wiki", home)
        check("check-up", "and the update's note is found however the wiki was named",
              any("2 files of Moblee's own" in r["text"] for r in rows), [r["text"] for r in rows])


def test_named_otherwise():
    """(0.18.4) A Mac finds a file by any capitals, and by an accent made
    either way, and git goes on using the name it first met. A page put in a
    folder whose capitals had changed was not saved, and the record said that
    nothing was left to save."""
    def renamed(name, old, new, with_gate=False, page="Old.md"):
        vault, home, _ = new_wiki(name, with_gate=with_gate)
        write(vault / old / page, "# Old\n")
        g(vault, home, "add", "-A")
        g(vault, home, "commit", "-q", "-m", "before")
        os.rename(vault / old, vault / (old + " away"))
        os.rename(vault / (old + " away"), vault / new)
        return vault, home

    def reply(vault, home, edited=()):
        message = {"session_id": "s-names", "hook_event_name": "Stop"}
        if edited:
            message["transcript_path"] = claude_transcript(home / "t.jsonl", "The golf notes", edited)
        return run_script(vault, home, message)[1]

    def held(vault, home):
        return g(vault, home, "ls-tree", "-r", "-z", "--name-only", "HEAD").stdout.split("\0")

    vault, home = renamed("capitals", "wiki/golf", "wiki/Golf")
    if not (vault / "WIKI").exists():
        check("names", "this disk tells capitals apart, so there is nothing to ask here", True)
        return
    write(vault / "wiki" / "Golf" / "New.md", "# New\n")
    record = reply(vault, home)
    check("names", "a new page in a folder whose capitals changed is saved by the same reply",
          record.get("state") == "committed" and dirty(vault, home) == "" and "wiki/golf/New.md" in held(vault, home),
          (record.get("state"), dirty(vault, home)))
    check("names", "    under the one name the history has for that folder",
          not [n for n in held(vault, home) if n.startswith("wiki/Golf/")], held(vault, home))
    check("names", "    and the check-up says it was saved",
          any("saved what the reply had left" in r["text"] for r in checkup(vault, home)))

    # Where the gate stops the page, it is said to be left, never "nothing left".
    vault, home = renamed("capitals-gate", "wiki/golf", "wiki/Golf", with_gate=True)
    write(vault / "wiki" / "Golf" / "Bad.md", "# Bad\n\n[[Nowhere at all]]\n")
    for n in range(3):
        write(vault / "wiki" / "Golf" / ("Good %d.md" % n), "# Good\n")
    record = reply(vault, home)
    check("names", "one the gate stops is left and named, and the others are saved",
          record.get("state") == "blocked" and record.get("other_left") == ["wiki/Golf/Bad.md"]
          and len([n for n in held(vault, home) if "/Good " in n]) == 3, record)
    check("names", "    with git's list of what to save next as it was found",
          dirty(vault, home).split() == ["??", "wiki/Golf/Bad.md"], dirty(vault, home))

    # What a conversation changed, by the name it used for it.
    decomposed = unicodedata.normalize("NFD", "Caf\u00e9.md")
    for what, old, new, page in (("capitals", "wiki/golf", "wiki/Golf", "Old.md"),
                                 ("an accent", "wiki/tea", "wiki/tea", "Caf\u00e9.md")):
        vault, home = renamed("edited", old, new, page=page)
        named = vault / new / (decomposed if what == "an accent" else page)
        write(vault / old / page, "# Old\n\nMore.\n")
        record = reply(vault, home, [named])
        check("names", "a page the conversation changed is saved as its own, named with other %s" % what
              if what == "capitals" else "    and with %s made the other way" % what,
              [s["subject"] for s in history(vault, home)][-1] == "saved automatically: The golf notes",
              [s["subject"] for s in history(vault, home)][-1])
    vault, home = renamed("edited-wiki", "wiki/golf", "wiki/golf")
    write(vault / "wiki" / "golf" / "Old.md", "# Old\n\nMore.\n")
    reply(vault, home, [vault.parent / "practice wiki" / "wiki" / "golf" / "Old.md"])
    check("names", "    and with the wiki's own folder in other capitals",
          [s["subject"] for s in history(vault, home)][-1] == "saved automatically: The golf notes",
          [s["subject"] for s in history(vault, home)][-1])

    # The owner's own work stays theirs in a folder given other capitals.
    vault, home = renamed("owners-capitals", "scripts", "Scripts", page="mine.py")
    write(vault / "Scripts" / "another of mine.py", "# half-written\n")
    write(vault / "wiki" / "Roof.md", "# Roof\n")
    record = reply(vault, home)
    check("names", "a new file of the owner's in Scripts is left for them, as one in scripts is",
          record.get("yours_left") == ["Scripts/another of mine.py"] and "wiki/Roof.md" in held(vault, home), record)

    # An accent in one piece in the history and in two on the disk.
    vault, home = renamed("accents", "wiki/Caf\u00e9", "wiki/" + unicodedata.normalize("NFD", "Caf\u00e9"))
    write(vault / "wiki" / "Caf\u00e9" / "New.md", "# New\n")
    record = reply(vault, home)
    check("names", "a new page in a folder whose accent is made the other way is saved",
          record.get("state") == "committed" and dirty(vault, home) == "", (record.get("state"), dirty(vault, home)))
    vault, home = renamed("accent-capitals", "wiki/caf\u00e9", "wiki/CAF\u00c9")
    write(vault / "wiki" / "CAF\u00c9" / "New.md", "# New\n")
    record = reply(vault, home)
    check("names", "    and so is one where the letter with the accent has other capitals",
          record.get("state") == "committed" and dirty(vault, home) == "", (record.get("state"), dirty(vault, home)))


def test_gate_names():
    """(0.18.4) The gate compares what is typed in a page, and what git calls a
    folder, with the names on the disk."""
    apart = unicodedata.normalize("NFD", "Caf\u00e9")

    def gate(vault, home):
        g(vault, home, "add", "-A")
        done = subprocess.run([sys.executable, str(GATE)], cwd=str(vault), env=sandbox_env(vault, home),
                              capture_output=True, text=True, timeout=60)
        return done.returncode, done.stdout + done.stderr
    vault, home, _ = new_wiki("gate-names", with_gate=False)
    write(vault / "wiki" / (apart + ".md"), "# A place\n")
    write(vault / "wiki" / "Roof.md", "# Roof\n\n[[Caf\u00e9]]\n")
    code, said = gate(vault, home)
    check("gate", "a link to a page whose accent is made the other way on the disk is a good link", code == 0, said)
    write(vault / "wiki" / "Private" / (apart + ".md"), "# Private\n")
    g(vault, home, "commit", "-q", "-m", "pages")
    os.rename(vault / "wiki" / (apart + ".md"), vault / "wiki" / "Another place.md")
    write(vault / "wiki" / "Roof.md", "# Roof\n\n[[Caf\u00e9]] again\n")
    code, said = gate(vault, home)
    check("gate", "    and one into a restricted folder is still stopped", code == 1 and "G5" in said, said)

    vault, home, _ = new_wiki("gate-cluster", with_gate=False)
    write(vault / "wiki" / "golf Cluster Notes" / "2026-01-02 One.md", "# One\n\nSource: a book.\n")
    g(vault, home, "add", "-A")
    g(vault, home, "commit", "-q", "-m", "one")
    os.rename(vault / "wiki" / "golf Cluster Notes", vault / "wiki" / "Golf Cluster Notes")
    write(vault / "wiki" / "Golf Cluster Notes" / "2026-01-03 Two.md", "# Two\n\nNo word of where from.\n")
    code, said = gate(vault, home)
    if (vault / "WIKI").exists():
        check("gate", "a cluster note with no source is stopped where its folder's capitals changed",
              code == 1 and "G4" in said, said)


def test_version_waits():
    """(0.18.4) VERSION says which Moblee the wiki is on. Saved by itself, with
    the scripts and the dashboard of that Moblee still unsaved, it made the
    history name a version whose files it did not hold."""
    def after_an_update(name, *files):
        vault, home, _ = new_wiki(name, with_gate=False)
        write(vault / "VERSION", "0.18.3\n")
        write(vault / "scripts" / "tool.py", "# old\n")
        g(vault, home, "add", "-A")
        g(vault, home, "commit", "-q", "-m", "before")
        write(vault / "VERSION", "0.18.4\n")
        write(vault / "wiki" / "Roof.md", "# Roof\n")
        for f in files:
            write(vault / f, "# new\n")
        return vault, home

    def reply(vault, home, **more):
        _, record = run_script(vault, home, dict({"session_id": "s-version", "hook_event_name": "Stop"}, **more))
        return record, dirty(vault, home)

    for name, files in (("scripts", ["scripts/tool.py"]), ("dashboard", ["dashboard/server.py"]),
                        ("both", ["scripts/new.py", "dashboard/server.py"])):
        vault, home = after_an_update("version-" + name, *files)
        record, left = reply(vault, home)
        check("version", "with Moblee's files in %s unsaved, VERSION waits for them" % name,
              "VERSION" in left and "VERSION" in (record.get("yours_left") or []), left)
        check("version", "    and the page is saved all the same", record.get("state") == "committed" and "Roof" not in left,
              record)
        record, left = reply(vault, home)
        check("version", "    and the next reply finds nothing amiss", record.get("state") == "yours"
              and not record.get("reason"), record)
        rows = checkup(vault, home)
        count = len(files)
        check("version", "    nor does the check-up, which never calls VERSION the owner's",
              not [r for r in rows if r["level"] in ("LOOK", "PROBLEM")
                   and not r["text"].startswith("Claude does not save the wiki")]   # no hook in a practice home
              and any("1 file of Moblee's own" in r["text"] for r in rows)
              and any("%d file%s held work" % (count, "" if count == 1 else "s") in r["text"] for r in rows),
              [(r["level"], r["text"][:90]) for r in rows])
        g(vault, home, "add", "--", *files)
        g(vault, home, "commit", "-q", "-m", "Moblee's files", "--", *files)
        record, left = reply(vault, home)
        check("version", "    and once they are saved, so is VERSION", left == "" and record.get("state") == "committed", left)

    # One staged and changed again since is unsaved too, though it is not on the same list.
    vault, home = after_an_update("version-staged", "scripts/tool.py")
    g(vault, home, "add", "--", "scripts/tool.py")
    write(vault / "scripts" / "tool.py", "# new, and changed again\n")
    record, left = reply(vault, home)
    check("version", "a script staged and changed again since holds VERSION back too", "VERSION" in left, left)
    # Nothing of Moblee's unsaved: as before, whatever else of the owner's is.
    vault, home = after_an_update("version-alone", "CLAUDE.md")
    record, left = reply(vault, home)
    check("version", "the rules file alone does not", "VERSION" not in left and "CLAUDE.md" in left, left)


def main():
    print("Testing %s" % SCRIPT)
    mod = load_script()
    test_two_parts()
    test_clean()
    test_gate_stops_a_file()
    test_rename_and_deletion()
    test_already_staged()
    test_detached_head()
    test_owners_own_work()
    test_half_staged()
    test_index_left_as_found()
    test_nothing_to_commit(mod)
    test_registration()
    test_lock(mod)
    test_waits_for_git(mod)
    test_stale_lock(mod)
    test_detached()
    payload_vault, payload_home = test_payloads()
    test_paths(payload_vault, payload_home)
    test_pruning()
    test_safety()
    test_by_hand(payload_vault, payload_home)
    test_outside()
    test_moved_out()
    test_slow_commit(mod)
    test_stopped_politely(mod)
    test_lock_file_says_since(mod)
    test_version_waits()
    test_named_otherwise()
    test_gate_names()
    test_nested()
    test_nested_already_tracked()
    test_halves()
    test_held_back_said()
    test_interrupted()
    test_first_save_ever()
    test_words_in_a_title()
    test_never_committed_with_nothing(mod)
    test_git_itself_refuses(mod)
    test_marker_left_alone()
    test_whose_record()
    test_gate_that_crashes()
    test_gate_walks()
    test_disk_full(mod)
    test_history_that_does_not_read()
    test_page_become_folder()
    test_moblees_own()

    width = max(len(r[2]) for r in ROWS)
    print("")
    print("%-4s %-9s %-*s %s" % ("", "group", width, "case", "note"))
    for status, group, label, note in ROWS:
        print("%-4s %-9s %-*s %s" % (status, group, width, label, note))
    print("")
    print("%d passed, %d failed, of %d." % (len(ROWS) - FAILURES, FAILURES, len(ROWS)))
    print("Practice wikis and sandboxed homes are left in place:")
    for w in WIKIS:
        print("  %s" % w)
    print("Run on %s" % datetime.date.today().isoformat())
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
