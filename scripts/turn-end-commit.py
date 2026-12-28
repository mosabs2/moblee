#!/usr/bin/env python3
"""turn-end-commit.py — save the wiki at the end of every reply.

An owner can walk away from a conversation at any moment, and whatever the
assistant had changed up to that point is left unsaved. The next message in
that conversation then has to be "save everything", and in a conversation that
has been left for a few hours that is the dearest message of the day: the
assistant re-reads the whole conversation from the beginning before it can do
anything at all. This script removes the need for that message. The assistant
still saves each piece of finished work itself, under its own description; this
catches whatever is left over when a reply ends.

INSTALLATION
    The script lives inside the wiki, at

        <wiki>/scripts/turn-end-commit.py

    and is wired as the assistant's Stop hook — the hook that runs once a reply
    has finished:

        python3 "<wiki>/scripts/turn-end-commit.py"

    The Moblee installer does that wiring. Nothing else needs setting: the
    script takes the wiki to be the folder that its own folder sits in, which is
    the same rule the commit gate and the other in-wiki scripts follow, so a
    wiki that is moved, copied or renamed needs no change here.

WHAT IT DOES
    It reads the hook's message from its standard input, detaches at once so
    that a reply never waits for it, and saves in up to two parts:

      * the files the conversation changed itself (its own file edits, and
        those of any helper it started), under the conversation's own title;
      * everything else that has changed in the wiki — files a script, another
        conversation or another machine may have written — as changes found.

    The commit gate (scripts/vault-gate.py) runs exactly as it does on any
    other save. When the gate stops a part, the part is offered again in two
    halves, and each half that is stopped is halved again, so that one unhappy
    file cannot hold back the rest and is found in a handful of saves however
    many files there are; the files the gate still stops are left unsaved and
    are named in the record, each with the gate's reason, so the owner can be
    told which they are. The script never bypasses the gate,
    never deletes anything and never sends anything anywhere. One run holds the
    wiki at a time, and a run waits for a git command another conversation is
    running to finish.

    (0.18.3) Once the record is written, the copy of the wiki's history kept
    outside the wiki (scripts/history-copy.py) is brought up to date, started
    detached and not waited for, with no time limit, so the first copy of a
    large wiki can finish. A copy that cannot be started is noted in the log
    and changes nothing about the save.

WHAT IT LEAVES ALONE, AND WHY
    This hook saves a wiki's pages. It does not save work that is the owner's
    own, and it does not touch a snapshot somebody made deliberately.

      * The rules file, the ignore list and the files in Moblee's own folders
        are the owner's. Where one of those is found changed and the
        conversation did not change it itself, it is left for the owner's own
        next commit and named in the record, so that the check-up can tell
        them. (A file the conversation DID change itself is its own work and
        goes in under its own title, as any other file does.) This is the line
        scripts/update.sh has drawn since v0.9.6, in owners_own_file(), and it
        is drawn here for the same reason: an update can print "nothing of
        yours was committed" and the reply can end seconds later, and the two
        must not contradict each other.
      * (0.18.4) VERSION, while a file in scripts/ or dashboard/ is unsaved. It
        says which Moblee the wiki is on, and an update saves it together with
        that Moblee's files. Saved here by itself, it made the history name a
        version whose files it did not hold. Whether the unsaved file is
        Moblee's or the owner's cannot be told from here, so either holds it
        back: that costs nothing, since the next update saves it.
      * A file somebody has staged AND changed again since is left exactly as
        it is. Naming a path in a commit takes what is on the disk, so saving
        it would throw away the half of it they staged on purpose. The record
        names it and the check-up says it is not saved yet.
      * (0.18.4) A folder inside the wiki with a history (a .git) of its own is
        left out and named in the record. git records such a folder as a bare
        pointer, with none of its files, so a save that took it in would say
        "saved" of files that are in no history and in no copy of one.
      * Nothing at all is saved while the wiki's history is not on a branch.
        A save made then would belong to no branch and would be lost from the
        wiki as soon as it went back to one.

    One honest limitation: a save at the end of one reply can carry another
    open conversation's unfinished work under the heading "changes found in the
    wiki". Nothing is lost by that, and the other conversation's own save takes
    whatever is left after it.

WHERE IT KEEPS ITS RECORDS
    ~/.config/moblee/state/turn-end-commit.json
        One record per conversation, and one for each wiki where the Mac has
        two (0.18.4) — what was saved, what the gate stopped —
        kept for 30 days. Dropping an old record rewrites this one file; no
        file is ever deleted.
    ~/.config/moblee/logs/turn-end-commit.log
        One line per run. Both assistants write to the same two places, and
        neither is inside an assistant's own folder, which the pack's rules
        keep clear.

BY HAND
    python3 scripts/turn-end-commit.py --now < message.json   run and wait
    python3 scripts/turn-end-commit.py --status <id>          print one record
    python3 scripts/turn-end-commit.py --help

    MOBLEE_VAULT overrides which wiki is worked on, and
    MOBLEE_TURN_END_STATE and MOBLEE_TURN_END_LOG override the two files
    above. The pack's own tests use all three; ordinary use needs none of them.
"""
from __future__ import annotations

import datetime
import errno
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

# The tools the assistants use to change a file. A conversation's own edits are
# what gets saved under its title; everything else is saved as changes found.
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
KEEP_DAYS = 30            # how long one conversation's record is kept
LIST_MAX = 40             # how many file names a commit message names
TITLE_MAX = 80            # a conversation title is one line, this long at most
PLAIN_TITLE = "a conversation"   # used when the hook's message gives no title
LOCK_WAIT_SECONDS = 90    # how long to wait for another run to finish
INDEX_LOCK_WAIT_SECONDS = 20   # how long to wait for someone else's git command
# (0.18.4) How long a git command that only reads may take. The ones that write
# have no limit at all: see git() below.
GIT_READ_SECONDS = 120
GIT_WRITES = ("add", "commit", "restore")
# A git command in a wiki takes a moment. A lock file older than this belongs
# to no running command: it was left behind by one that stopped partway, and
# nothing in git ever clears it. Said in the record so the check-up can tell
# the owner, who is the one who takes it away: this script never deletes.
INDEX_LOCK_STALE_SECONDS = 300
LOG_MAX_BYTES = 400_000   # above this the log is rewritten, keeping the last
LOG_KEEP_LINES = 2000     # this many lines

# The things git leaves behind while it is halfway through a change of its own.
# A save made in the middle of one of these would land in the middle of it.
MID_CHANGE = ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD",
              "REVERT_HEAD", "BISECT_LOG")

# (0.18.4) What git says when the disk has no room left, and when it is git
# itself that will not run or may not look; and how Python begins an error of
# a program's own, which is how a gate that failed is told from one that
# stopped a page.
DISK_FULL = ("no space left", "out of diskspace", "disk quota exceeded")
NOT_THE_HISTORY = ("xcrun: error", "developer path", "no developer tools", "dubious ownership", "safe.directory")
CRASH = "Traceback (most recent call last):"

# (v0.10.0) What in a Moblee wiki is the owner's own, rather than the wiki's
# pages. The same line scripts/update.sh draws in owners_own_file(): the rules
# files, the ignore list, and what sits in Moblee's own folders.
#
# One difference, and it is deliberate. The updater can ask whether the pack
# ships a file of a given name, because it is running from the pack; this hook
# runs from inside the wiki, where there is no pack to ask. So it treats
# everything in those folders as the owner's. Erring that way leaves a file
# unsaved and named, which the check-up reports; erring the other way commits
# the owner's half-finished work in Moblee's name, which is the fault this is
# here to stop.
OWNER_OWN_FILES = ("CLAUDE.md", "AGENTS.md", ".gitignore")
OWNER_OWN_FOLDERS = ("scripts/", "dashboard/", ".claude/")
# The two in those folders that the pack writes and commits itself, named the
# same way round as the updater names them.
NOT_OWNER_OWN = ("VERSION", ".claude/settings.local.json")


def owners_own(path: str) -> bool:
    """Whether this path, named from the top of the wiki, is the owner's own
    work rather than one of the wiki's pages. See OWNER_OWN_FILES above.
    (0.18.4) By any capitals: a folder renamed Scripts is still that folder."""
    path = name_key(path)
    if path in map(name_key, NOT_OWNER_OWN):
        return False
    if path in map(name_key, OWNER_OWN_FILES):
        return True
    return path.startswith(OWNER_OWN_FOLDERS)


def name_key(path: str) -> str:
    """(0.18.4) A name as a Mac compares names. It finds a file by any
    capitals, and by an accent made as one letter or as two, while git goes on
    using the name it first met, so the two can be spelled differently and be
    one file."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", path).casefold())


def names_in_git(vault: Path, paths: list[str]) -> list[str]:
    """(0.18.4) These files by the names git has them under. A new page in a
    folder whose capitals have changed is listed by the disk's name and taken
    in under the old one, and git then knows no file by the first."""
    known = set(git(vault, "ls-files", "-z").stdout.split("\0"))
    if not any(p not in known and os.path.lexists(vault / p) for p in paths):
        return paths
    by_key = {name_key(k): k for k in known if k}

    def named(p: str) -> str:
        other = by_key.get(name_key(p))
        return other if p not in known and other and same_place(vault / p, vault / other) else p
    return [named(p) for p in paths]


def find_vault() -> Path:
    """The wiki this script belongs to.

    Installed, the script sits at <wiki>/scripts/turn-end-commit.py, so the
    wiki is the parent of the folder holding the script — the same rule the
    commit gate's hook uses. MOBLEE_VAULT, the variable used throughout the
    pack, overrides it; the tests work that way. (0.17.0) The Stop hook runs
    the copy in Moblee's runtime folder outside the wiki, through its
    launcher, which sets MOBLEE_VAULT to the wiki the hook names.
    """
    env = os.environ.get("MOBLEE_VAULT")
    if env:
        return Path(env).expanduser()
    return Path(__file__).resolve().parent.parent


def state_path() -> Path:
    """The file holding one record per conversation."""
    env = os.environ.get("MOBLEE_TURN_END_STATE")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".config" / "moblee" / "state" / "turn-end-commit.json"


def log_path() -> Path:
    """The file holding one line per run."""
    env = os.environ.get("MOBLEE_TURN_END_LOG")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".config" / "moblee" / "logs" / "turn-end-commit.log"


def now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def log(line: str) -> None:
    """Add one line to the log. A log that cannot be written is not a reason to
    fail: the save itself matters more than the note about it."""
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {line}\n")
        if path.stat().st_size > LOG_MAX_BYTES:
            # Trimmed by rewriting this one file in place, never by deleting it.
            kept = path.read_text(encoding="utf-8", errors="replace").splitlines()
            path.write_text("\n".join(kept[-LOG_KEEP_LINES:]) + "\n", encoding="utf-8")
    except OSError:
        pass


def git(vault: Path, *args: str, stdin: str | None = None,
        check: bool = False) -> subprocess.CompletedProcess:
    """Run one git command inside the wiki and hand back what it printed.

    core.quotepath=false and literal pathspecs are what let a page named in
    Arabic, Chinese or Greek — or one holding a space, a quote mark or a square
    bracket — be read and named exactly as it stands. GIT_TERMINAL_PROMPT=0
    makes sure git can never sit waiting for someone to type something: this
    runs with nobody watching it.

    (0.18.4) A command that writes has no time limit. There was one of 120
    seconds on every command, and Python ends a command that outlasts its limit
    with a signal git cannot catch: git then leaves .git/index.lock behind, and
    that file stops every later save in the wiki. A first save of a large wiki
    is slow, not stuck. The save's own lock is held meanwhile, so other replies
    stand aside, and its date says since when, for the check-up. A command that only
    reads keeps a limit, because `git status` takes the same lock for a moment;
    one that runs out is asked to stop and waited for, so git takes its lock
    away itself. (The limit counts time the Mac is awake; it does not run out
    in a sleep.)

    What git prints goes to files with no name rather than down a pipe, so
    that something a hook of the owner's leaves running cannot keep a finished
    command from being seen to finish.
    """
    env = dict(os.environ, GIT_LITERAL_PATHSPECS="1", GIT_TERMINAL_PROMPT="0")
    cmd = ["git", "-C", str(vault), "-c", "core.quotepath=false", *args]
    limit = None if args[0] in GIT_WRITES else GIT_READ_SECONDS
    with tempfile.TemporaryFile() as given, tempfile.TemporaryFile() as out, \
            tempfile.TemporaryFile() as err:
        given.write((stdin or "").encode("utf-8"))
        given.seek(0)
        running = subprocess.Popen(cmd, stdin=given, stdout=out, stderr=err, env=env)
        try:
            running.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            running.terminate()
            running.wait()
            raise
        out.seek(0)
        err.seek(0)
        done = subprocess.CompletedProcess(
            cmd, running.returncode, out.read().decode("utf-8", errors="replace"),
            err.read().decode("utf-8", errors="replace"))
    if check:
        done.check_returncode()
    return done


def off_its_branch(vault: Path) -> dict:
    """Nothing where the wiki's history is on a branch at this moment, and
    otherwise what to record.

    git calls the other state a detached HEAD, and it is an ordinary thing to
    reach: looking at an older version of a page with `git checkout <save>`,
    a `git bisect`, or Obsidian's own git plugin doing either. A save made
    while detached is attached to nothing. The moment the wiki goes back to a
    branch it is gone from the wiki, reachable only through git's reflog, which
    expires — so it is not a save at all, and must not be recorded as one.
    (0.18.4) git says nothing when that is so. Where it says something, it is
    that it could not read the history at all, which is quite another thing.
    """
    out = git(vault, "symbolic-ref", "-q", "HEAD")
    if out.returncode == 0:
        return {}
    if out.stderr.strip():
        return unreadable(vault, out.stderr)
    return {"state": "detached",
            "reason": "the wiki's history is not on a branch at the moment, so nothing "
                      "was saved: a save made now would belong to no branch and would "
                      "go from the wiki as soon as it was back on one. Everything is "
                      "still there on the disk, exactly as the reply left it"}


def unreadable(vault: Path, said: str) -> dict:
    """(0.18.4) What to record where git could not tell what has changed: that
    the history does not read, or only git's list of what to save next (its
    index), or, where it is neither, what git said. `trouble` says which, for
    the check-up; how each is put right is told there (field guide F77)."""
    if not any(w in said.lower() for w in NOT_THE_HISTORY):
        if git(vault, "rev-parse", "--git-dir").returncode:
            return {"state": "error", "trouble": "history",
                    "reason": "the wiki's history could not be read, so nothing was saved"}
        if git(vault, "ls-files").returncode:
            return {"state": "error", "trouble": "index",
                    "reason": "a file that saving works from is damaged, so nothing was saved"}
        if git(vault, "rev-parse", "-q", "--verify", "HEAD^{commit}").returncode:
            return {"state": "error", "trouble": "history",
                    "reason": "the wiki's last save could not be read, so nothing was saved"}
    return {"state": "error", "reason": short_reason(said)}


def head_name(vault: Path) -> str:
    """The short name of the save at the top of the wiki's history, or "" where
    there is none yet. Compared before and after a commit, so that a commit
    that did not happen is never written down as one."""
    out = git(vault, "rev-parse", "--short", "HEAD")
    return out.stdout.strip() if out.returncode == 0 else ""


def lock_verdict(lock: Path) -> dict:
    """What to record when a git lock file is still in the way after the wait.

    Two quite different things look the same from here, and the owner needs to
    be told which. A lock a moment old belongs to a git command that really is
    running, and the next reply's save takes whatever this one missed. A lock
    minutes or days old belongs to nothing: a command stopped partway and left
    it, and git has no way of clearing it, so every save in this wiki from now
    until somebody takes it away does exactly nothing. This script never
    deletes, so saying which it is, is the whole of what it can do.
    """
    try:
        age = max(time.time() - lock.stat().st_mtime, 0.0)
    except OSError:
        age = None
    if age is not None and age >= INDEX_LOCK_STALE_SECONDS:
        return {"state": "locked",
                "reason": "nothing was saved, and nothing will be: a lock file left "
                          "behind by a git command that is no longer running "
                          f"(.git/index.lock, about {age / 60:.0f} minutes old) is "
                          "stopping every save in this wiki until it is taken away"}
    return {"state": "busy",
            "reason": "a git command in the wiki was still running after "
                      f"{INDEX_LOCK_WAIT_SECONDS:g} seconds, so nothing was saved "
                      "this time"}


def markers(vault: Path) -> list[str]:
    """(0.18.4) The folders the wiki's history, or its index, holds as a bare
    pointer to a history of their own, and never as files."""
    out = git(vault, "ls-files", "-s", "-z", check=True).stdout
    return sorted(e.split("\t", 1)[1] for e in out.split("\0") if e.startswith("160000 "))


def wiki_changes(vault: Path) -> tuple[list[str], list[str], set[str], list[str], set[str]]:
    """What git finds changed in the wiki, in five parts:

      * every changed, new or gone file git is not told to ignore, named from
        the top of the wiki, that this hook may offer for saving;
      * the files somebody has staged AND changed again since, which it may
        not: naming a path in a commit takes what is on the disk, so saving one
        of these would throw away the half of it they staged on purpose. They
        are held back and named instead;
      * the files already staged with nothing changed since, so that this run
        can tell the index entries it made itself from the ones it found;
      * (0.18.4) the folders with a history of their own that the wiki's
        history does not hold, which saving would record as a bare pointer.
        Asked for every untracked file by name, git names a folder only when
        it is one of these, with a / at the end;
      * the files git has not met before.

    Read with -z so that every file name survives whole. A folder held as a
    pointer already is not asked about (--ignore-submodules=all): saving could
    only move the pointer, and never take a file. See markers() above.
    """
    out = git(vault, "status", "--porcelain=v1", "-z", "--untracked-files=all",
              "--ignore-submodules=all", check=True).stdout
    parts, paths, half, staged, nested, new, i = out.split("\0"), [], [], set(), [], set(), 0
    while i < len(parts):
        entry = parts[i]
        i += 1
        if len(entry) < 4:
            continue
        status, path = entry[:2], entry[3:]
        here = [path]
        if "R" in status or "C" in status:
            # A file given a new name carries its old name in the next entry.
            # Both are saved: the new one as it stands, the old one by naming it.
            if i < len(parts) and parts[i]:
                here.append(parts[i])
            i += 1
        index_side, tree_side = status[0], status[1]
        if path.endswith("/"):
            nested.append(path.rstrip("/"))
        elif index_side not in " ?" and tree_side != " ":
            # Staged, and then changed again. Also where an unfinished merge
            # leaves a file (both sides read "U"), which is left alone too.
            half += here
        else:
            paths += here
            if index_side not in " ?":
                staged.update(here)
            elif index_side == "?":
                new.update(here)
    return sorted(set(paths)), sorted(set(half)), staged, sorted(set(nested)), new - staged


def one_line(text: str) -> str:
    """A title fit for the first line of a commit message."""
    return " ".join(str(text).split())[:TITLE_MAX]


def transcript_facts(vault: Path, transcript, session: str) -> tuple[str, set[str]]:
    """The conversation's title, and the files it changed itself.

    The hook's message points at the conversation's own record of itself. Where
    that record is missing, is written in a shape this cannot read (the two
    assistants do not write the same one), or cannot be opened at all, the
    answer is a plain title and no files — so everything found in the wiki is
    saved as changes found, which is the safe outcome, never an error.
    """
    title, prompt, edited = "", "", set()
    if not transcript or not isinstance(transcript, str):
        return PLAIN_TITLE, edited
    main = Path(transcript)
    helpers = sorted((main.parent / main.stem / "subagents").glob("*.jsonl"))
    for f in [main] + helpers:
        try:
            lines = f.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with lines:
            for line in lines:
                if ('"custom-title"' not in line and '"last-prompt"' not in line
                        and '"tool_use"' not in line):
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue   # not a shape this can read; the fallback covers it
                if not isinstance(d, dict):
                    continue
                if d.get("type") == "custom-title" and f == main:
                    title = d.get("customTitle") or title
                elif d.get("type") == "last-prompt" and f == main and not prompt:
                    prompt = d.get("lastPrompt") or ""
                elif d.get("type") == "assistant":
                    message = d.get("message")
                    blocks = (message or {}).get("content") if isinstance(message, dict) else None
                    for block in blocks or []:
                        if not isinstance(block, dict) or block.get("type") != "tool_use":
                            continue
                        if block.get("name") not in EDIT_TOOLS:
                            continue
                        given = block.get("input") or {}
                        if not isinstance(given, dict):
                            continue
                        p = given.get("file_path") or given.get("notebook_path")
                        if p and isinstance(p, str):
                            edited.add(p)
    # Only files inside the wiki are the wiki's business.
    inside, root = set(), str(vault.resolve()) + os.sep
    for p in edited:
        full = os.path.realpath(p if os.path.isabs(p) else os.path.join(vault, p))
        if full.startswith(root):
            inside.add(full[len(root):])
        elif os.path.abspath(p).startswith(str(vault) + os.sep):
            inside.add(os.path.abspath(p)[len(str(vault)) + 1:])
        elif name_key(full).startswith(name_key(root)):   # the wiki's folder in other capitals
            inside.update(str(Path(full).relative_to(up)) for up in Path(full).parents if same_place(up, vault))
    if not title:
        # No title was given to the conversation, so what the owner last asked
        # for stands in for one.
        flat = " ".join(str(prompt).split())
        title = flat[:TITLE_MAX] + "…" if len(flat) > TITLE_MAX else flat
    return one_line(title) or PLAIN_TITLE, inside


def put_index_back(vault: Path, paths: list[str]) -> None:
    """Put the index back as this run found it, for these paths only.

    The index belongs to whoever is working in the wiki. Where a commit does
    not happen, it must leave nothing behind in theirs. This run stages no
    contents (see attempt() below), so what there is to put back is only the
    names of new files. Paths somebody else staged are never named here — a
    snapshot they made is never undone — and no file on the disk is written,
    moved or taken away. Where the wiki has no save yet, git has nothing to go
    back to and the names stay, which holds nothing back: a name with no
    contents behind it is offered again like any other changed file.
    """
    if not paths:
        return
    git(vault, "restore", "--staged", "--pathspec-from-file=-",
        "--pathspec-file-nul", stdin="\0".join(paths) + "\0")


def commit(vault: Path, paths: list[str], subject: str, intro: str,
           already_staged: set[str] | None = None, new: set[str] | None = None,
           record: dict | None = None) -> tuple[list[str], list[str], str]:
    """Save these files and no others.

    A snapshot somebody staged on purpose is never overwritten: the files both
    staged and changed again since are held back before this is called, and the
    ones staged with nothing changed since are saved as they stand. Where a
    commit does not happen, the index is left exactly as this run found it.

    `new` names the files git has not met before. Hands back (what was saved,
    what is still unsaved, why it was stopped). Where the run's record is
    given, the reason for each file still unsaved is put in it, and which of
    them it was git and not the gate that would not take.
    """
    found_staged, unmet = already_staged or set(), new or set()

    def attempt(group: list[str], subj: str) -> tuple[str, str]:
        """("saved", the new save's name), ("nothing", "") where there was
        nothing left to save, ("refused", what was said) where the gate
        stopped it, ("crashed", its last line) where the gate itself failed,
        or ("git", what git said) where git itself would not."""
        # (0.18.4) Naming a file in a commit saves what is on the disk, so
        # nothing is staged first. It used to be, and a save stopped between
        # the two, by a restart say, left every page staged: one changed after
        # that read as a snapshot made on purpose and was held back for good.
        # A brand-new file does have to be known to git to be named; -N tells
        # it the name and none of the contents. A file that has gone, or the
        # old name of a file that has a new one, is saved by naming it too.
        ours = [p for p in group if p not in found_staged]
        unknown = [p for p in ours if p in unmet and os.path.lexists(vault / p)]
        if unknown:
            added = git(vault, "add", "-N", "--pathspec-from-file=-",
                        "--pathspec-file-nul", stdin="\0".join(unknown) + "\0")
            if added.returncode:
                put_index_back(vault, ours)
                return "git", added.stderr.strip()
            group = names_in_git(vault, group)
            ours = [p for p in group if p not in found_staged]
        shown = group[:LIST_MAX]
        if len(group) > LIST_MAX:
            shown = shown + [f"... and {len(group) - LIST_MAX} more"]
        message = (f"{subj}\n\n{intro}\n\n"
                   + "\n".join(f"- {p}" for p in shown) + "\n")
        was = head_name(vault)
        done = git(vault, "commit", "-q", "-m", message,
                   "--pathspec-from-file=-", "--pathspec-file-nul", stdin="\0".join(group) + "\0")
        now_at = head_name(vault)
        if done.returncode == 0 and now_at and now_at != was:
            return "saved", now_at
        said = (done.stdout + done.stderr).strip()
        put_index_back(vault, ours)
        changed, half, _, _, _ = wiki_changes(vault)
        # By name_key(): put back as it was, git gives a file the disk's name again.
        if not set(map(name_key, group)) & set(map(name_key, changed + half)):
            # Another run got there first. Nothing is wrong, and nothing was
            # saved: the name at the top of the history belongs to that other
            # run, and writing it down here would report a save this run did
            # not make. (0.18.4) git is asked whether anything is left. Its
            # words used to be looked for in what was printed, where the gate
            # names pages, and a page can be called anything.
            return "nothing", ""
        # git ends with 1 where a hook stopped the commit, and otherwise says
        # no for a reason of its own.
        if done.returncode != 1:
            return "git", said
        if CRASH in said.splitlines() and "[GATE]" not in said:
            return "crashed", short_reason(said)
        return "refused", said

    saved, left, reasons = [], [], []

    def leave(group: list[str], how: str, info: str) -> None:
        left.extend(group)
        reasons.append(info)
        if record is not None:
            record["left_reasons"].update((p, short_reason(info)) for p in group)
            if how == "git":
                record["git_refused"] += group
                if any(w in info.lower() for w in DISK_FULL):
                    record["trouble"] = "disk"
            elif how == "crashed":
                record["gate_crashed"] += group
                record["trouble"] = record["trouble"] or "crash"

    def offer(group: list[str], subj: str, tried: tuple[str, str] | None = None) -> None:
        """Save this group, or, where the gate stops it, each half of it.

        (0.18.4) The files used to be offered one by one, which made a save
        for every page of a large import with one bad link in it. Halving
        finds the bad page in about as many saves as the number of files can
        be halved, and every other page still goes in. Where it is git that
        will not, or the gate itself that fails, and the very same is said of
        the whole and of both halves (no name set for the saves, a full disk),
        it is not about any page, and no page is looked for."""
        how, info = tried or attempt(group, subj)
        if how == "crashed" and len(group) == 1:
            how, info = attempt(group, subj)   # it was not the page: once more
        if how == "saved":
            saved.append(info)
        elif how != "nothing" and len(group) == 1:
            leave(group, how, info)
        elif how != "nothing":
            middle = len(group) // 2
            halves = [(half, f"{subject} ({half[0].rsplit('/', 1)[-1]})" if len(half) == 1
                       else f"{subject} (part, {len(half)} files)")
                      for half in (group[:middle], group[middle:])]
            found = [attempt(*h) for h in halves] if how in ("git", "crashed") else [None, None]
            if found == [(how, info)] * 2:
                leave(group, how, info)
                return
            for (half, name), result in zip(halves, found):
                offer(half, name, result)

    offer(paths, subject)
    return saved, left, (reasons[0] if reasons else "")


def short_reason(text: str) -> str:
    """The one line of the gate's answer worth repeating to a person. Where a
    program failed, that is the last: Python begins with the same words
    whatever went wrong."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if CRASH in lines and "[GATE]" not in text:
        return lines[-1][:200]
    plain = [l for l in lines
             if l.startswith(("G", "[GATE", "error", "fatal")) or "block" in l.lower()]
    return (plain or lines or ["unknown"])[0][:200]


def read_records() -> dict:
    """Every conversation's record. A file that cannot be read is treated as
    empty, so one bad character can never stop a save."""
    try:
        return json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def key_for(session: str, wiki: str) -> str:
    """The name a record goes by where the conversation's plain id is taken by
    another wiki's. See write_record()."""
    return f"{session} {wiki}"


def same_place(one, other) -> bool:
    """Whether two paths are one folder, judged by the disk: a Mac finds a
    folder by any capitals."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return str(one) == str(other)


def write_record(session: str, record: dict, where=None) -> None:
    """Keep this conversation's record, and drop the ones over 30 days old.

    (0.18.4) Every wiki on the Mac is saved at the end of every reply, for the
    one conversation, and each used to write over the other's record. Now each
    wiki has its own. The wiki the conversation is held in (`where`, the folder
    the hook names) goes by the conversation's plain id, which is what the band
    above the prompt looks for; another wiki's has the wiki in its name too.

    Dropping them rewrites this one file in place. Nothing is deleted: the
    pack's safety guard refuses to run a script that deletes, and this script
    has to stay runnable by hand.
    """
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / (path.name + ".lock")).open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        records = read_records()
        wiki, there = record.get("wiki") or "", records.get(session)
        held_by = there.get("wiki") if isinstance(there, dict) else None
        key = session
        if held_by and wiki and not same_place(held_by, wiki):
            here = Path(os.path.realpath(where)) if isinstance(where, str) and where else None
            if here and any(same_place(p, wiki) for p in (here, *here.parents)):
                records[key_for(session, held_by)] = there
                records = {k: v for k, v in records.items() if k != key_for(session, wiki)}
            else:
                key = key_for(session, wiki)
        records[key] = record
        cutoff = (datetime.datetime.now().astimezone()
                  - datetime.timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
        records = {k: v for k, v in records.items()
                   if isinstance(v, dict) and str(v.get("at", "")) >= cutoff}
        path.write_text(json.dumps(records, indent=1, ensure_ascii=False) + "\n",
                        encoding="utf-8")


def blank_record(session: str, title: str) -> dict:
    """One conversation's record.

    own_left     files of the conversation's own that the gate stopped
    other_left   files found in the wiki that the gate stopped
    yours_left   files that are the owner's own, left for their own next commit,
                 and VERSION where it waits for the files that go with it
    staged_left  files somebody staged and changed again, left exactly as they are
    nested_left  folders with a history of their own, left out of the wiki's
    markers      folders the wiki's history holds only as a pointer
    left_reasons for each file stopped, the reason
    git_refused  which of the files stopped it was git that would not take, not the gate
    gate_crashed which of them the gate itself failed on, having stopped nothing
    trouble      what was wrong, where it was no page: "disk" (full), "crash" (the
                 gate failed), "history" or "index" (git could not read it)
    wiki         which wiki this is about
    """
    return {"session": session, "wiki": str(find_vault().resolve()), "title": title,
            "at": now(), "state": "clean",
            "commits": [], "own_left": [], "other_left": [], "yours_left": [],
            "staged_left": [], "nested_left": [], "markers": [], "left_reasons": {},
            "git_refused": [], "gate_crashed": [], "trouble": "", "reason": ""}


def state_with_no_save(record: dict) -> str:
    """What to call a run that saved nothing and was refused nothing. Which of
    the three it is matters: an empty wiki is clean; a wiki whose only unsaved
    work is the owner's is not, and must not be reported as though it were; and
    (0.18.4) a page held back, or a folder whose files the wiki's history does
    not hold, is not the owner's own work and must not be called that either."""
    if record["staged_left"] or record["nested_left"] or record["markers"]:
        return "held"
    return "yours" if record["yours_left"] else "clean"


def run(hook: dict) -> dict:
    """Do the saving, and hand back the record of what happened."""
    vault = find_vault()
    session = str(hook.get("session_id") or "unknown")
    title, edited = transcript_facts(vault, hook.get("transcript_path"), session)
    record = blank_record(session, title)
    git_dir = vault / ".git"
    if not git_dir.is_dir():
        record.update(state="error",
                      reason=f"there is no wiki with a history at {vault}")
        return record
    # Opened to add to, so that a run which only waits leaves the file's date.
    lock_file = git_dir / "turn-end-commit.lock"
    lock = lock_file.open("a")
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while True:   # one run at a time, across every conversation
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() > deadline:
                record.update(state="busy",
                              reason="another end-of-reply save was still running")
                return record
            time.sleep(0.2)
    try:
        # (0.18.4) The file's date says since when this run has held the wiki,
        # for the check-up: a save has no time limit, so one that is stuck has
        # to be seen.
        os.utime(lock_file)
        for marker in MID_CHANGE:
            if (git_dir / marker).exists():
                record.update(state="paused",
                              reason="the wiki is in the middle of something git is doing "
                                     f"({marker}), so nothing was saved this time")
                return record
        away = off_its_branch(vault)
        if away:
            # A save made off a branch would be lost from the wiki the moment
            # it went back to one, so none is made, and the record says so
            # rather than saying the work was saved.
            record.update(away)
            return record
        waited = 0.0
        while (git_dir / "index.lock").exists():
            # Someone else's git command is running. Wait for it rather than
            # fight it; the next reply's save will pick up anything missed.
            if waited >= INDEX_LOCK_WAIT_SECONDS:
                record.update(**lock_verdict(git_dir / "index.lock"))
                return record
            time.sleep(0.2)
            waited += 0.2
        try:
            dirty, staged_left, already, nested, new = wiki_changes(vault)
            pointers = markers(vault)
        except subprocess.CalledProcessError as e:
            record.update(unreadable(vault, e.stderr or ""))
            return record
        # (0.18.4) A page replaced by a folder of the same name: git takes no
        # folder by its name, and the page goes from the history by itself
        # when the first file in the folder is saved.
        dirty = [p for p in dirty if (vault / p).is_symlink() or not (vault / p).is_dir()]
        record["staged_left"] = staged_left
        # The Hub's folder is a repository of its own by design: left out too,
        # and not worth a word.
        record["nested_left"] = [p for p in nested if p != "hub"]
        record["markers"] = [p for p in pointers if p != "hub"]
        by_key = {name_key(p): p for p in edited}
        own = [p for p in dirty if p in edited or name_key(p) in by_key
               and same_place(vault / p, vault / by_key[name_key(p)])]
        rest = sorted(set(dirty) - set(own))
        # (v0.10.0) The owner's own work is not this hook's to commit. See
        # owners_own() and WHAT IT LEAVES ALONE at the top of this file.
        yours = [p for p in rest if owners_own(p)]
        other = [p for p in rest if not owners_own(p)]
        if ((vault / "VERSION").is_file()
                and any(name_key(p).startswith(("scripts/", "dashboard/")) for p in yours + staged_left)):
            # (0.18.4) See VERSION under WHAT IT LEAVES ALONE at the top.
            yours += [p for p in own + other if p == "VERSION"]
            own = [p for p in own if p != "VERSION"]
            other = [p for p in other if p != "VERSION"]
        record["yours_left"] = yours
        if not own and not other:
            record["state"] = state_with_no_save(record)   # nothing this hook may save
            return record
        reasons = []
        if own:
            saved, left, why = commit(
                vault, own, f"saved automatically: {title}",
                f'Saved automatically when the conversation "{title}" finished a '
                "reply: files that conversation changed itself and had not yet saved.",
                already, new, record)
            record["commits"] += saved
            record["own_left"] = left
            if why:
                reasons.append(short_reason(why))
        if other:
            saved, left, why = commit(
                vault, other, "saved automatically: changes found in the wiki",
                f'Saved automatically when the conversation "{title}" finished a '
                "reply. That conversation did not change these files itself: a script, "
                "another conversation or another machine may have. The rules file, the "
                "ignore list and the files in Moblee's own folders are not saved here: "
                "where one of those held work that was not yet committed, it was left "
                "for the owner's own next commit.",
                already, new, record)
            record["commits"] += saved
            record["other_left"] = left
            if why:
                reasons.append(short_reason(why))
        left = set(record["own_left"]) | set(record["other_left"])
        record["state"] = ("blocked" if left
                           else "committed" if record["commits"] else state_with_no_save(record))
        record["reason"] = "; ".join(reasons)
        if record["trouble"] and not left - set(record["git_refused"]) - set(record["gate_crashed"]):
            # Nothing was stopped by the gate, and nothing is wrong with a page.
            record["state"] = "error"
            record["reason"] = ("the disk is full" if record["trouble"] == "disk"
                                else "the commit gate itself failed: " + record["reason"])
        return record
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


HELP = """turn-end-commit.py — save the wiki at the end of every reply.

Run by the assistant's Stop hook, with the hook's message on standard input,
from Moblee's own folder outside the wiki, which is checked before each run (a
copy in the wiki at <wiki>/scripts/turn-end-commit.py is for running by hand).
It saves the files the conversation changed under the conversation's title, and
everything else it finds changed as changes found. The commit gate runs as usual, nothing
is ever deleted and nothing is ever sent anywhere.

It leaves five things alone, and names them in the record instead: the owner's
own work (the rules file, the ignore list, Moblee's own folders), the wiki's
VERSION while a file in scripts/ or dashboard/ is not saved yet, a file
somebody has staged and changed again since, a folder with a history of its
own, and the whole wiki while its history is not on a branch.

    python3 scripts/turn-end-commit.py                 as the hook runs it
    python3 scripts/turn-end-commit.py --now           run and wait, print the record
    python3 scripts/turn-end-commit.py --status <id>   print one conversation's record
    python3 scripts/turn-end-commit.py --help          this text

Records:  ~/.config/moblee/state/turn-end-commit.json  (kept 30 days)
Log:      ~/.config/moblee/logs/turn-end-commit.log
"""


def main() -> int:
    args = sys.argv[1:]
    if "--help" in args or "-h" in args:
        print(HELP)
        return 0
    if args[:1] == ["--status"]:
        if len(args) != 2:
            print("usage: turn-end-commit.py --status <conversation id>",
                  file=sys.stderr)
            return 2
        records, wiki = read_records(), str(find_vault().resolve())
        record = records.get(args[1], {})
        if not same_place(record.get("wiki") or "", wiki):   # this wiki's, where the conversation saved two
            record = records.get(key_for(args[1], wiki), record)
        print(json.dumps(record, indent=1, ensure_ascii=False))
        return 0
    unknown = [a for a in args if a != "--now"]
    if unknown:
        print(f"turn-end-commit.py: {unknown[0]} is not something this "
              "understands. Try --help.", file=sys.stderr)
        return 2
    try:
        hook = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        hook = {}
    if not isinstance(hook, dict):
        hook = {}
    if "--now" not in args:
        # Detach, so that the reply is never held up: the first parent hands
        # control straight back to the assistant and the work carries on here.
        if os.fork():
            return 0
        os.setsid()
        if os.fork():
            os._exit(0)
        nowhere = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(nowhere, fd)
    session = str(hook.get("session_id") or "unknown")
    try:
        record = run(hook)
    except Exception as e:   # a run always leaves a record, whatever happened
        record = blank_record(session, "")
        record.update(state="error", reason=f"{type(e).__name__}: {e}"[:300])
        if isinstance(e, OSError) and e.errno in (errno.ENOSPC, errno.EDQUOT):
            record.update(trouble="disk", reason="the disk is full")
    try:
        write_record(session, record, hook.get("cwd"))
    except OSError:
        pass
    left = len(record.get("own_left") or []) + len(record.get("other_left") or [])
    yours = len(record.get("yours_left") or [])
    held = len(record.get("staged_left") or []) + len(record.get("nested_left") or [])
    log(f"{session[:8]} {record['state']} "
        f"saved={','.join(record['commits']) or '-'} left={left} yours={yours} held={held}"
        f"{' reason=' + record['reason'] if record['reason'] else ''} "
        f"| {record['title'][:60]}")
    if "--now" in args:
        print(json.dumps(record, indent=1, ensure_ascii=False))
        sys.stdout.flush()
    refresh_history_copy(find_vault())
    return 0


def refresh_history_copy(vault: Path) -> None:
    """(0.18.3) Bring the copy of the wiki's history kept outside the wiki up
    to date (scripts/history-copy.py). git's post-commit hook does this after
    every commit already; this is the second way, for a wiki whose git is not
    pointed at Moblee's hooks. It is started after the record is written,
    detached in a session of its own and not waited for, with no time limit
    (a time limit here once stopped the first copy of a large wiki part-way at
    every save, so it began again from nothing each time). Nothing it does or
    fails to do changes this run's record or its exit: the save matters more
    than the copy of it. The copy script keeps one refresh at a time itself.

    From Moblee's runtime folder it goes through the launcher beside this
    file, which checks the copy script against its list before running it;
    run by hand from the wiki, the wiki's own copy beside this one runs."""
    here = Path(__file__).resolve().parent
    script = here / "history-copy.py"
    launcher = here / "moblee-run.py"
    if not script.is_file():
        return
    if launcher.is_file():
        cmd = [sys.executable, str(launcher), str(vault / "scripts" / "history-copy.py"),
               "--after-commit"]
    else:
        cmd = [sys.executable, str(script), "--after-commit"]
    try:
        subprocess.Popen(cmd, env=dict(os.environ, MOBLEE_VAULT=str(vault)),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
    except Exception as e:   # noqa: BLE001 - never a reason for the save to fail
        log(f"history copy: not started ({type(e).__name__}); the next save tries again")


if __name__ == "__main__":
    sys.exit(main())
