#!/usr/bin/env python3
"""Tests for scripts/history-copy.py, the copy of a wiki's history kept outside it.

    python3 tools/test-history-copy.py

Every case builds a throwaway practice wiki under $TMPDIR, a real git
repository, and a pretend home folder beside it, so that the copy lands in
<pretend home>/Library/Application Support/Moblee/history/ and this Mac's own
home folder is never written. Nothing is deleted, here or anywhere: a history
that has to go missing is put out of reach by other means (its .git made
unreadable, or the pages laid out again in a new folder), and the practice
wikis are left where they are and named at the end.

The groups:

  first     The first copy: a bare repository holding the wiki's branches, a
            record of when and to which save, folders for this account only,
            and nothing of it inside the wiki.
  more      A later save is fetched in; a refresh with nothing new says so.
  rewrite   A branch wound back, or a save rewritten, in the wiki: the copy
            keeps the earlier position under a name of its own and records it
            before it follows the wiki. A branch gone from the wiki stays in
            the copy.
  restore   The wiki's .git made unreadable, emptied, or missing from a wiki
            whose folder moved: brought back from the copy with every page
            exactly as it was, the history whole, the wiki's own settings back,
            and the damaged one kept, not deleted. Refused over a healthy .git.
  kept      The earlier history the copy kept, added back to the wiki as
            branches of their own, changing nothing else.
  doctor    The check-up's F77 in each state: no copy, a fresh one, one behind,
            a history wound back, and a history gone with a copy to bring back.
  space     (0.18.4) Too little free space for what is to be copied: skipped with
            a plain reason, recorded, said by the check-up, and nothing half made.
  exclude   (0.18.4) The wiki's own list of folders to leave alone comes back
            with a restored history.
  leftover  (0.18.4) What interrupted copies left, counted only when it is old.
  name      (0.18.4) A wiki whose folder's name ends in a space.
  index     (0.18.4) git's list of what to save next no longer reads: said, and
            mended when the owner asks, with nothing lost.
  turnend   The end-of-reply save makes the copy, and a copy that fails or runs
            out of time never fails the save.
  hook      git's post-commit hook in Moblee's runtime folder refreshes the
            copy by itself, through the launcher.
  practice  A practice wiki in the temporary folder, with this Mac's real home,
            is never copied anywhere.
  privacy   Nothing in the copy script sends anything off the Mac.

Prints a pass/fail table and exits non-zero on any failure.
"""
import contextlib
import datetime
import hashlib
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK = HERE.parent
SCRIPT = PACK / "scripts" / "history-copy.py"
DOCTOR = PACK / "scripts" / "moblee-doctor.py"
TURN_END = PACK / "scripts" / "turn-end-commit.py"
RUNTIME_INSTALLER = PACK / "scripts" / "install-runtime.py"
MARK = "@@moblee-history"

ROWS = []
FAILURES = 0
WIKIS = []


def check(group, label, passed, note=""):
    global FAILURES
    if not passed:
        FAILURES += 1
    ROWS.append(("PASS" if passed else "FAIL", group, label, " ".join(str(note).split())[:70]))
    return passed


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HC = load(SCRIPT, "history_copy_under_test")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def env_for(home, vault=None):
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    for leftover in ("MOBLEE_VAULT", "MOBLEE_TURN_END_STATE", "MOBLEE_TURN_END_LOG",
                     "MOBLEE_HISTORY_COPY_SECONDS", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(leftover, None)
    if vault is not None:
        env["MOBLEE_VAULT"] = str(vault)
    return env


def g(where, home, *args, extra=None):
    env = env_for(home)
    env.update(extra or {})
    return subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True,
                          env=env, timeout=120)


def hc(vault, home, *args, extra=None):
    """The copy script, run as a person or the hooks run it."""
    env = env_for(home)
    env.update(extra or {})
    done = subprocess.run([sys.executable, str(SCRIPT), "--vault", str(vault), *args],
                          capture_output=True, text=True, env=env, timeout=300)
    return done.returncode, done.stdout + done.stderr


class InHome:
    """The copy script's own functions, called here with the pretend home as
    HOME, and whatever was patched for the case put back afterwards."""

    def __init__(self, home, path=None):
        self.home, self.path, self.saved = home, path, {}

    def __enter__(self):
        for key in ("HOME", "GIT_CONFIG_NOSYSTEM", "PATH"):
            self.saved[key] = os.environ.get(key)
        os.environ["HOME"] = str(self.home)
        os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
        if self.path:
            os.environ["PATH"] = self.path
        self.patched = {name: getattr(HC, name) for name in ("git", "refresh_locked", "wanted_since")}
        return self

    def __exit__(self, *exc):
        for name, value in self.patched.items():
            setattr(HC, name, value)
        HC.DETACHED = False
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def said_by(fn, *args):
    """What one of the script's functions prints, and what it hands back."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = fn(*args)
    return result, out.getvalue()


def tree_digest(path):
    """Every file under a folder, or the one file, by name and content."""
    h = hashlib.sha256()
    path = Path(path)
    if path.is_file():
        return hashlib.sha256(path.read_bytes()).hexdigest()
    for p in sorted(path.rglob("*")):
        if p.is_file() and not p.is_symlink():
            h.update(str(p.relative_to(path)).encode("utf-8") + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def fake_git(root, words):
    """A folder holding a git that only says `words` and fails, as git does
    when macOS has taken away its command line tools."""
    bin_dir = root / "fake-bin"
    script = bin_dir / "git"
    write(script, "#!/bin/sh\necho '%s' >&2\nexit 1\n" % words)
    os.chmod(str(script), 0o755)
    return str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


def new_root(name):
    root = Path(tempfile.mkdtemp(prefix="history-copy-%s-" % name,
                                 dir=os.environ.get("TMPDIR") or None))
    WIKIS.append(root)
    home = root / "home"
    home.mkdir()
    return root, home


def lay_pages(vault):
    write(vault / "CLAUDE.md", "# How to keep this wiki\n\nPlain rules.\n")
    write(vault / "wiki" / "Index.md", "# Index\n\nOne line per page.\n")
    write(vault / "wiki" / "_context.md", "# Working state\n\n## Active threads\n\n- None.\n")
    write(vault / "wiki" / "log.md",
          "# Log\n\n## [2026-10-01 09:00 +01] note | The first entry\n\nBody.\n")
    write(vault / "wiki" / "Garden.md", "# Garden\n\nRoses by the gate.\n")


def new_wiki(name, separate=False):
    """A practice wiki with two saves on main, and a pretend home beside it."""
    root, home = new_root(name)
    vault = root / "Practice Wiki"
    lay_pages(vault)
    if separate:
        g(root, home, "init", "-q", "-b", "main", "--separate-git-dir", str(root / "store.git"), str(vault))
    else:
        g(vault, home, "init", "-q", "-b", "main")
    g(vault, home, "config", "user.email", "practice@example.invalid")
    g(vault, home, "config", "user.name", "Practice Wiki")
    g(vault, home, "config", "commit.gpgsign", "false")
    g(vault, home, "add", "-A")
    g(vault, home, "commit", "-q", "-m", "the first save")
    write(vault / "wiki" / "Garden.md", "# Garden\n\nRoses by the gate. Tulips in spring.\n")
    g(vault, home, "commit", "-q", "-am", "the second save")
    return root, vault, home


def save(vault, home, page, text, message, extra=None):
    write(vault / "wiki" / page, text)
    g(vault, home, "add", "-A")
    return g(vault, home, "commit", "-q", "-m", message, extra=extra)


def head(vault, home, ref="HEAD"):
    return g(vault, home, "rev-parse", ref).stdout.strip()


def folder_of(vault, home):
    return home / "Library" / "Application Support" / "Moblee" / "history" / HC.copy_name(vault)


def copy_refs(vault, home, folder=None):
    folder = folder or folder_of(vault, home)
    out = g(folder / "copy.git", home, "for-each-ref", "--format=%(objectname) %(refname)").stdout
    return {line.split(" ", 1)[1]: line.split(" ", 1)[0] for line in out.splitlines() if " " in line}


def state_of(vault, home, folder=None):
    try:
        return json.loads(((folder or folder_of(vault, home)) / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def pages_digest(vault):
    """Every file in the wiki outside .git, by name and content."""
    h = hashlib.sha256()
    for p in sorted(vault.rglob("*")):
        rel = p.relative_to(vault)
        # .git, and the histories set aside or half-made beside it
        if rel.parts and rel.parts[0].startswith(".git"):
            continue
        if p.is_file() and not p.is_symlink():
            h.update(str(rel).encode("utf-8") + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def count_saves(vault, home, ref="HEAD"):
    out = g(vault, home, "rev-list", "--count", ref).stdout.strip()
    return int(out) if out.isdigit() else -1


# --- the cases ---------------------------------------------------------------

def test_first_copy():
    root, vault, home = new_wiki("first")
    code, out = hc(vault, home)
    folder = folder_of(vault, home)
    check("first", "a first copy is made and said", code == 0 and MARK + " copied" in out, out.strip()[-60:])
    check("first", "it is a bare repository holding the wiki's main",
          (folder / "copy.git" / "HEAD").is_file()
          and copy_refs(vault, home).get("refs/heads/main") == head(vault, home))
    st = state_of(vault, home)
    check("first", "the record names the save and the time", st.get("tip") == head(vault, home)
          and bool(st.get("copied_at")) and st.get("branch") == "refs/heads/main", st)
    hist = folder.parent
    mode = lambda p: stat.S_IMODE(p.stat().st_mode)
    check("first", "the history folder and the wiki's copy folder are this account's only (0700)",
          mode(hist) == 0o700 and mode(folder) == 0o700, "%o %o" % (mode(hist), mode(folder)))
    check("first", "nothing of the copy is inside the wiki",
          not str(folder.resolve()).startswith(str(vault.resolve()) + os.sep)
          and not any("copy.git" in str(p) for p in vault.rglob("*")))
    check("first", "the copy is under ~/Library/Application Support/Moblee/history/",
          str(folder).startswith(str(home / "Library" / "Application Support" / "Moblee" / "history")))
    gc = g(folder / "copy.git", home, "config", "gc.auto").stdout.strip()
    prune = g(folder / "copy.git", home, "config", "gc.pruneExpire").stdout.strip()
    check("first", "git is told never to tidy or prune the copy", gc == "0" and prune == "never", gc + " " + prune)
    check("first", "the wiki's own settings are kept beside it",
          "Practice Wiki" in (folder / "config.saved").read_text(encoding="utf-8"))
    check("first", "the copy's name is the wiki folder's name and a fingerprint of its path",
          folder.name.startswith("practice-wiki-") and len(folder.name) == len("practice-wiki-") + 10, folder.name)
    return root, vault, home


def test_more(vault, home):
    first_objects = sum(1 for _ in (folder_of(vault, home) / "copy.git" / "objects").rglob("*") if _.is_file())
    save(vault, home, "Kitchen.md", "# Kitchen\n\nThe blue kettle.\n", "a third save")
    code, out = hc(vault, home)
    check("more", "a later save is fetched into the copy",
          code == 0 and copy_refs(vault, home).get("refs/heads/main") == head(vault, home), out.strip()[-60:])
    check("more", "and the record moves to it", state_of(vault, home).get("tip") == head(vault, home))
    later = sum(1 for _ in (folder_of(vault, home) / "copy.git" / "objects").rglob("*") if _.is_file())
    check("more", "only what is new is added (the earlier objects stay where they were)",
          later > first_objects, "%d then %d" % (first_objects, later))
    code, out = hc(vault, home)
    check("more", "a refresh with nothing new changes nothing and says so",
          code == 0 and MARK + " unchanged" in out, out.strip()[-60:])


def test_rewrite(vault, home):
    before = head(vault, home)
    first = g(vault, home, "rev-list", "--max-parents=0", "HEAD").stdout.strip()
    # Wound back to the first save, then a different save on top.
    g(vault, home, "update-ref", "refs/heads/main", first)
    g(vault, home, "read-tree", "HEAD")
    g(vault, home, "checkout", "-q", "--", ".")
    save(vault, home, "Shed.md", "# Shed\n\nThe mower.\n", "a save on a history wound back")
    code, out = hc(vault, home)
    refs = copy_refs(vault, home)
    kept = {r: o for r, o in refs.items() if r.startswith("refs/moblee-kept/")}
    check("rewrite", "the copy follows the wiki's new main", refs.get("refs/heads/main") == head(vault, home))
    check("rewrite", "the earlier main is kept under a name of its own",
          before in kept.values() and any(r.endswith("/heads/main") for r in kept), sorted(kept))
    check("rewrite", "and recorded, with both positions", any(
        k.get("old") == before and k.get("new") == head(vault, home) for k in state_of(vault, home).get("kept", [])))
    check("rewrite", "the refresh says the earlier history was kept", "kept in the copy" in out, out.strip()[-60:])
    amended_from = head(vault, home)
    g(vault, home, "commit", "-q", "--amend", "-m", "the same save, reworded")
    hc(vault, home)
    refs = copy_refs(vault, home)
    folder = folder_of(vault, home)
    check("rewrite", "a reworded save is kept too, beside the first one kept",
          amended_from in refs.values() and before in refs.values()
          and len([r for r in refs if r.startswith("refs/moblee-kept/")]) == 2, len(refs))
    check("rewrite", "every kept save can still be read in the copy",
          all(g(folder / "copy.git", home, "cat-file", "-e", o + "^{commit}").returncode == 0
              for o in (before, amended_from)))
    g(vault, home, "branch", "-q", "side")
    hc(vault, home)
    g(vault, home, "branch", "-q", "-D", "side")
    hc(vault, home)
    check("rewrite", "a branch gone from the wiki stays in the copy", "refs/heads/side" in copy_refs(vault, home))
    return before, amended_from


def test_bring_back_kept(vault, home, before, amended_from):
    main_was = head(vault, home)
    code, out = hc(vault, home, "--bring-back-kept")
    branches = g(vault, home, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads/kept").stdout
    check("kept", "the earlier histories come back as branches of their own",
          code == 0 and before in branches and amended_from in branches, out.strip()[-60:])
    check("kept", "main is not moved", head(vault, home) == main_was)
    code, out = hc(vault, home, "--bring-back-kept")
    check("kept", "asked twice, nothing is added twice", code == 0 and
          len(g(vault, home, "for-each-ref", "refs/heads/kept").stdout.splitlines()) == 2)


def test_restore_damaged():
    root, vault, home = new_wiki("damaged")
    save(vault, home, "Kitchen.md", "# Kitchen\n\nThe blue kettle.\n", "a third save")
    # A side branch wound back, so the copy holds a kept history of its own.
    g(vault, home, "branch", "-q", "side")
    hc(vault, home)
    g(vault, home, "update-ref", "refs/heads/side", g(vault, home, "rev-list", "--max-parents=0", "HEAD").stdout.strip())
    hc(vault, home)
    has_kept = any(r.startswith("refs/moblee-kept/") for r in copy_refs(vault, home))
    tip, saves = head(vault, home), count_saves(vault, home)
    # Work not yet saved when the history is lost.
    write(vault / "wiki" / "Garden.md", "# Garden\n\nRoses by the gate. Tulips in spring. Unsaved line.\n")
    write(vault / ".git" / "HEAD", "this is not what git keeps here\n")
    pages = pages_digest(vault)
    check("restore", "the practice history really is unreadable", HC.history_health(vault) == "damaged",
          HC.history_health(vault))
    code, out = hc(vault, home, "--restore")
    check("restore", "a damaged history is brought back from the copy",
          code == 0 and MARK + " restored" in out, out.strip()[-70:])
    check("restore", "not one page is changed", pages_digest(vault) == pages)
    check("restore", "the history is whole: the same last save and every save before it",
          head(vault, home) == tip and count_saves(vault, home) == saves, "%s %d" % (tip[:8], saves))
    check("restore", "the wiki is back on main", g(vault, home, "symbolic-ref", "HEAD").stdout.strip()
          == "refs/heads/main")
    status = g(vault, home, "status", "--porcelain").stdout.strip()
    check("restore", "only the unsaved page shows as changed", status == "M wiki/Garden.md", status)
    check("restore", "the log page is intact", "The first entry" in (vault / "wiki" / "log.md").read_text())
    check("restore", "the wiki's own settings are back (its name for saves)",
          g(vault, home, "config", "user.name").stdout.strip() == "Practice Wiki"
          and g(vault, home, "config", "core.bare").stdout.strip() == "false")
    check("restore", "nothing points the wiki back at the copy",
          g(vault, home, "config", "--get-regexp", "remote").stdout.strip() == "")
    aside = list(vault.glob(".git-set-aside-*"))
    check("restore", "the damaged .git is kept beside it in the wiki (the same disk), not deleted",
          len(aside) == 1 and (aside[0] / "HEAD").read_text().startswith("this is not"), aside)
    check("restore", "and git is told to leave it alone, so no save takes it in",
          ".git-set-aside" not in status and "/.git-set-aside-*" in (vault / ".git" / "info" / "exclude").read_text())
    check("restore", "nothing half-made is left beside it", not list(vault.glob(".git-restoring-*")))
    wiki_refs = g(vault, home, "for-each-ref", "--format=%(refname)").stdout.split()
    check("restore", "only branches and tags come back: what the copy kept from rewrites stays in the copy",
          has_kept and "refs/heads/side" in wiki_refs and not any(r.startswith("refs/moblee-kept/") for r in wiki_refs)
          and not any(r.startswith("refs/remotes/") for r in wiki_refs), wiki_refs)
    check("restore", "what it prints names no account, no copy folder and no wiki folder",
          str(home) not in out and HC.copy_name(vault) not in out and "practice-wiki-" not in out
          and "Practice Wiki" not in out and "/" not in out.replace("~/", ""), out.strip()[-70:])
    save(vault, home, "Garden.md", "# Garden\n\nAfter the restore.\n", "a save after the restore")
    check("restore", "and the wiki saves again as before", count_saves(vault, home) == saves + 1)
    return root, vault, home


def test_restore_refused(vault, home):
    tip = head(vault, home)
    aside_before = sorted(vault.glob(".git-set-aside-*"))
    code, out = hc(vault, home, "--restore")
    check("restore", "refused over a healthy .git, and says so", code == 1 and MARK + " refused healthy" in out,
          out.strip()[-60:])
    check("restore", "and nothing is moved or changed", head(vault, home) == tip and
          sorted(vault.glob(".git-set-aside-*")) == aside_before)


def test_restore_emptied():
    root, vault, home = new_wiki("emptied", separate=True)
    hc(vault, home)
    tip = head(vault, home)
    g(root, home, "init", "-q", str(root / "begun-again"))
    write(vault / ".git", "gitdir: %s\n" % (root / "begun-again" / ".git"))
    pages = pages_digest(vault)
    check("restore", "a .git begun again with no saves reads as emptied", HC.history_health(vault) == "empty",
          HC.history_health(vault))
    code, out = hc(vault, home, "--restore")
    check("restore", "an emptied history is brought back too", code == 0 and head(vault, home) == tip,
          out.strip()[-60:])
    check("restore", "the pages are untouched", pages_digest(vault) == pages)
    check("restore", "the .git file that was there is kept, not deleted",
          any(p.is_file() and "begun-again" in p.read_text() for p in vault.glob(".git-set-aside-*")))


def test_restore_missing_moved():
    root, vault, home = new_wiki("moved")
    hc(vault, home)
    tip, saves = head(vault, home), count_saves(vault, home)
    moved = root / "Practice Wiki Moved"
    shutil.copytree(str(vault), str(moved), ignore=shutil.ignore_patterns(".git"))
    pages = pages_digest(moved)
    check("restore", "a wiki folder with no .git at all reads as missing", HC.history_health(moved) == "missing")
    code, out = hc(moved, home, "--restore")
    check("restore", "a copy made for another folder is not taken without being named",
          code == 1 and MARK + " no-copy" in out and "1 other wiki folder" in out, out.strip()[-60:])
    check("restore", "and the other wiki's copy is not named on the screen",
          HC.copy_name(vault) not in out and "practice-wiki-" not in out, out.strip()[-60:])
    code, out = hc(moved, home, "--restore", "--from", HC.copy_name(vault))
    check("restore", "named with --from, the missing history is brought back",
          code == 0 and head(moved, home) == tip and count_saves(moved, home) == saves, out.strip()[-60:])
    check("restore", "the moved wiki's pages are untouched", pages_digest(moved) == pages)
    check("restore", "and nothing was set aside, there being nothing there",
          not list(moved.glob(".git-set-aside-*")))


def test_restore_fails_safely():
    """A restore that fails at any step leaves the wiki's history exactly as
    it was: before the swap (the copy back cannot be made: a full disk, git
    run out of time) and after it (the history put in place does not read)."""
    root, vault, home = new_wiki("restore-fails")
    hc(vault, home)
    tip = head(vault, home)
    write(vault / ".git" / "HEAD", "this is not what git keeps here\n")
    before = tree_digest(vault / ".git")
    with InHome(home):
        real = HC.git

        def full_disk(where, *args, **kw):
            done = real(where, *args, **kw)
            if "clone" in args:
                return subprocess.CompletedProcess(done.args, 128, "", "fatal: write error: No space left on device")
            return done
        HC.git = full_disk
        code, out = said_by(HC.restore, vault)
    check("failsafe", "a copy back that cannot be made changes nothing in the wiki's history",
          code == 1 and MARK + " failed clone" in out and tree_digest(vault / ".git") == before
          and not list(vault.glob(".git-set-aside-*")), out.strip()[-70:])
    half = list(vault.glob(".git-restoring-*"))
    check("failsafe", "and what was half-made is left with a .gitignore that keeps it out of every save",
          len(half) == 1 and (half[0] / ".gitignore").read_text() == "*\n", half)
    with InHome(home):
        real = HC.git

        def bad_index(where, *args, **kw):
            if "read-tree" in args:
                return subprocess.CompletedProcess(["git"], 128, "", "fatal: index file corrupt")
            return real(where, *args, **kw)
        HC.git = bad_index
        code, out = said_by(HC.restore, vault)
    check("failsafe", "a history that does not read once in place is taken out, and the old one put back exactly",
          code == 1 and MARK + " failed check" in out and tree_digest(vault / ".git") == before
          and not list(vault.glob(".git-set-aside-*")), out.strip()[-70:])
    with InHome(home):
        ran_out = HC.git(vault, "status", timeout=0.0001)
    check("failsafe", "a git command that runs out of time comes back as a failure, never an error",
          ran_out.returncode == 124, ran_out.stderr[:60])
    code, out = hc(vault, home, "--restore")
    status = g(vault, home, "status", "--porcelain", "--untracked-files=all").stdout
    check("failsafe", "after all that, the history still comes back, and nothing half-made shows to git",
          code == 0 and head(vault, home) == tip and ".git-restoring" not in status, status.strip()[:70])


def test_git_will_not_run():
    root, vault, home = new_wiki("no-git")
    hc(vault, home)
    path = fake_git(root, "xcrun: error: invalid active developer path (/Library/Developer/CommandLineTools), "
                          "missing xcrun")
    code, out = hc(vault, home, "--health", extra={"PATH": path})
    check("nogit", "git not running reads as unknown, never as damaged, and nothing is lost",
          MARK + " health=unknown copy=no lost=no why=tools" in out, out.strip()[-70:])
    code, out = hc(vault, home, "--restore", extra={"PATH": path})
    check("nogit", "and a restore is refused, changing nothing", code == 1 and MARK + " refused unknown" in out
          and head(vault, home) and not list(vault.glob(".git-set-aside-*")), out.strip()[-70:])
    check("nogit", "a folder git will not read for its owner is unknown too",
          HC.trouble_in("fatal: detected dubious ownership in repository at '/x'") == "owner"
          and HC.trouble_in("fatal: not a git repository") == "")


def test_health_line():
    """The one reading the app and the script share (--health)."""
    root, vault, home = new_wiki("health")
    code, out = hc(vault, home, "--health")
    check("health", "no copy yet: not lost", MARK + " health=healthy copy=no lost=no" in out, out.strip())
    hc(vault, home)
    write(vault / ".git" / "HEAD", "garbage\n")
    code, out = hc(vault, home, "--health")
    check("health", "damaged, with a copy: lost", MARK + " health=damaged copy=yes lost=yes" in out, out.strip())
    code, out = hc(root / "Not Plugged In", home, "--health")
    check("health", "a wiki folder that is not there (a disk not plugged in) is absent, not lost",
          MARK + " health=absent copy=no lost=no" in out, out.strip())
    bare_folder = root / "No Wiki Folder"
    bare_folder.mkdir()
    code, out = hc(bare_folder, home, "--health")
    check("health", "and so is a folder with no wiki/ in it", MARK + " health=absent" in out, out.strip())
    _, detached, dhome = new_wiki("health-detached")
    hc(detached, dhome)
    g(detached, dhome, "checkout", "-q", "--detach")
    g(detached, dhome, "branch", "-q", "-D", "main")
    code, out = hc(detached, dhome, "--health")
    check("health", "a detached HEAD with no branch left reads properly, so it is not lost (one definition)",
          MARK + " health=healthy copy=yes lost=no" in out, out.strip())


def test_tag_moved(vault, home):
    g(vault, home, "tag", "v1", "HEAD")
    hc(vault, home)
    old = head(vault, home, "refs/tags/v1")
    save(vault, home, "Attic.md", "# Attic\n\nThe trunk.\n", "a save the tag moves to")
    g(vault, home, "tag", "-f", "v1", "HEAD")
    code, out = hc(vault, home)
    refs = copy_refs(vault, home)
    check("tag", "a tag moved forward is followed, not refused", code == 0 and MARK + " copied" in out
          and refs.get("refs/tags/v1") == head(vault, home), out.strip()[-60:])
    check("tag", "and where it was is kept under a name of its own",
          any(r.endswith("/tags/v1") and o == old for r, o in refs.items() if r.startswith("refs/moblee-kept/")))
    save(vault, home, "Attic.md", "# Attic\n\nThe trunk. The lamp.\n", "a save after the tag moved")
    code, out = hc(vault, home)
    check("tag", "and every later refresh still works", code == 0 and MARK + " copied" in out
          and copy_refs(vault, home).get("refs/heads/main") == head(vault, home), out.strip()[-60:])


def test_installers_check_the_line():
    for name in ("install.sh", "update.sh"):
        text = (PACK / "scripts" / name).read_text(encoding="utf-8")
        start = text.index("history-copy.py\" --vault")
        part = text[start:start + 2200]
        check("install", "%s judges the copy by the script's last line, and says when none was made" % name,
              '"@@moblee-history copied"|"@@moblee-history unchanged"' in part and "the next save tries again" in part and "moblee-history busy" in part
              and "is fine" in part)


def test_detached_no_limit():
    root, vault, home = new_wiki("detached")
    seen = []
    with InHome(home):
        real_run = HC.subprocess.run

        def spy(cmd, **kw):
            seen.append(kw.get("timeout"))
            return real_run(cmd, **kw)
        HC.subprocess.run = spy
        try:
            HC.DETACHED = True
            HC.git(vault, "status")
            HC.DETACHED = False
            HC.git(vault, "status")
        finally:
            HC.subprocess.run = real_run
    check("detached", "run detached, the long git commands have no time limit (by hand they keep one)",
          seen == [None, HC.GIT_TIMEOUT], seen)


def test_spelling_and_moves():
    root, vault, home = new_wiki("spelling")
    hc(vault, home)
    other = vault.parent / "practice wiki"
    check("spelling", "the copy's name is the same however the folder's capitals are typed",
          not other.exists() or HC.copy_name(other) == HC.copy_name(vault), HC.copy_name(other))
    accented = root / unicodedata.normalize("NFC", "Café Wiki")
    accented.mkdir()
    nfd = root / unicodedata.normalize("NFD", "Café Wiki")
    check("spelling", "and however its accents are written", HC.copy_name(accented) == HC.copy_name(nfd),
          "%s %s" % (HC.copy_name(accented), HC.copy_name(nfd)))
    folder = folder_of(vault, home)
    renamed = folder.parent / "practice-wiki-0000000000"
    os.rename(str(folder), str(renamed))
    st = state_of(vault, home, renamed)
    st["wiki"] = str(other if other.exists() else vault)
    write(renamed / "state.json", json.dumps(st))
    with InHome(home):
        found = HC.choose_copy(vault, None)
    check("spelling", "a record naming the same folder under another spelling is matched by the disk",
          found is not None and found.name == renamed.name, found)
    # The wiki's whole folder moved somewhere else.
    _, moving, mhome = new_wiki("moved-by-id")
    hc(moving, mhome)
    copies_before = sorted(p.name for p in folder_of(moving, mhome).parent.iterdir())
    (moving.parent / "Elsewhere").mkdir()
    moved = moving.parent / "Elsewhere" / moving.name
    os.rename(str(moving), str(moved))
    save(moved, mhome, "Porch.md", "# Porch\n\nThe bench.\n", "a save after the move")
    code, out = hc(moved, mhome)
    copies = sorted(p.name for p in folder_of(moving, mhome).parent.iterdir())
    st = state_of(moved, mhome, folder_of(moving, mhome).parent / copies_before[0])
    check("moved", "a wiki whose folder moved keeps its own copy, found by its first save",
          code == 0 and copies == copies_before and st.get("wiki") == str(moved.resolve())
          and copy_refs(moved, mhome, folder_of(moving, mhome).parent / copies[0]).get("refs/heads/main")
          == head(moved, mhome), out.strip()[-60:])
    tip = head(moved, mhome)
    os.rename(str(moved / ".git"), str(moved / ".git-hidden-by-this-test"))
    (moving.parent / "Third").mkdir()
    third = moving.parent / "Third" / moving.name
    os.rename(str(moved), str(third))
    code, out = hc(third, mhome, "--restore")
    check("moved", "moved again with no history left, its copy is found by the wiki's name and brought back",
          code == 0 and head(third, mhome) == tip, out.strip()[-60:])


def test_busy_rechecked():
    root, vault, home = new_wiki("busy")
    hc(vault, home)
    folder = folder_of(vault, home)
    with InHome(home):
        with HC.Locked(folder) as got:
            result = HC.refresh(vault)
        check("busy", "a refresh that finds the copy busy leaves word for the one running",
              got and result.get("result") == "busy" and (folder / ".again").is_file(), result)
        runs = []
        real_locked, real_wanted = HC.refresh_locked, HC.wanted_since
        looks = []

        def running(v, f):
            runs.append(1)
            done = real_locked(v, f)
            if len(runs) == 1:
                # A save lands while this refresh runs; its own refresh finds
                # the copy busy and leaves word just after this one looked.
                save(vault, home, "Late.md", "# Late\n\nArrived during the refresh.\n", "a save during a refresh")
                HC.mark_again(f)
            return done

        def looked(f, started):
            looks.append(1)
            return False if len(looks) == 1 else real_wanted(f, started)
        HC.refresh_locked, HC.wanted_since = running, looked
        result = HC.refresh(vault)
    check("busy", "word left just after the running refresh looked is still acted on, once it lets go",
          len(runs) == 2 and copy_refs(vault, home).get("refs/heads/main") == head(vault, home), len(runs))


def doctor_rows(doctor, vault, home, which="history"):
    was = os.environ.get("HOME")
    os.environ["HOME"] = str(home)
    try:
        f = doctor.Findings()
        if which == "vault":
            doctor.check_vault(f, vault, PACK)
        else:
            doctor.check_history(f, vault)
        return f.rows
    finally:
        if was is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = was


def f77(rows, level=None):
    return [r for r in rows if r.get("guide") == "F77" and (level is None or r["level"] == level)]


def test_doctor():
    doctor = load(DOCTOR, "moblee_doctor_for_history")
    root, vault, home = new_wiki("doctor")
    rows = doctor_rows(doctor, vault, home)
    check("doctor", "no copy yet: LOOK, F77", len(f77(rows, "LOOK")) == 1
          and "No copy" in f77(rows, "LOOK")[0]["text"], rows)
    hc(vault, home)
    rows = doctor_rows(doctor, vault, home)
    check("doctor", "a fresh copy: OK, and no F77", not f77(rows) and any(
        r["level"] == "OK" and "brought up to date" in r["text"] for r in rows), rows)
    later = str(int(time.time()) + 5 * 86400)
    when = {"GIT_COMMITTER_DATE": later + " +0000", "GIT_AUTHOR_DATE": later + " +0000"}
    # No hooks are wired in this practice wiki, so the copy is not refreshed
    # after this save and falls five days behind it.
    save(vault, home, "Pond.md", "# Pond\n\nFrogs.\n", "a save five days on", extra=when)
    rows = doctor_rows(doctor, vault, home)
    behind = f77(rows, "LOOK")
    check("doctor", "a copy five days behind the last save: LOOK, F77",
          len(behind) == 1 and "behind" in behind[0]["text"], rows)
    check("doctor", "the copy's folder path is never printed (it carries the wiki's name)",
          not any("practice-wiki-" in r["text"] or "Practice Wiki" in r["text"] for r in rows))
    hc(vault, home)
    first = g(vault, home, "rev-list", "--max-parents=0", "HEAD").stdout.strip()
    g(vault, home, "update-ref", "refs/heads/main", first)
    hc(vault, home)
    rows = doctor_rows(doctor, vault, home)
    wound = [r for r in f77(rows, "LOOK") if "wound back" in r["text"]]
    check("doctor", "a history wound back in the last 30 days: LOOK, F77, with the way back",
          len(wound) == 1 and "bring back my wiki's history" in wound[0]["text"], rows)
    write(vault / ".git" / "HEAD", "garbage\n")
    rows = doctor_rows(doctor, vault, home)
    gone = f77(rows, "PROBLEM")
    check("doctor", "a damaged history with a copy: PROBLEM, F77, saying how to bring it back",
          len(gone) == 1 and "Put back" in gone[0]["text"] and "No page is changed" in gone[0]["text"], rows)
    check("doctor", "and the card's line for it names no page and no path",
          "sendable" in gone[0] and "/" not in gone[0]["sendable"])
    root2, home2 = new_root("doctor-none")
    bare_pages = root2 / "Practice Wiki"
    lay_pages(bare_pages)
    rows = doctor_rows(doctor, bare_pages, home2, which="vault")
    check("doctor", "no history and no copy: the old F04 still says so",
          any(r.get("guide") == "F04" for r in rows), [r.get("guide") for r in rows])
    rows = doctor_rows(doctor, bare_pages, home2)
    check("doctor", "and F77 adds nothing to it", not f77(rows), rows)
    # A wiki with no .git at all whose copy is on record for its folder: the
    # copy of another practice wiki, its record pointed at this folder, which
    # is how a copy made under another spelling of the same path is found.
    _, copied_vault, copied_home = new_wiki("doctor-copy")
    hc(copied_vault, copied_home)
    pages_only = copied_vault.parent / "Pages Only"
    lay_pages(pages_only)
    folder = folder_of(copied_vault, copied_home)
    st = state_of(copied_vault, copied_home)
    st["wiki"] = str(pages_only)
    write(folder / "state.json", json.dumps(st))
    rows = doctor_rows(doctor, pages_only, copied_home, which="vault")
    check("doctor", "a missing history with a copy on record: F04 gives way",
          not any(r.get("guide") == "F04" for r in rows), [r.get("guide") for r in rows])
    rows = doctor_rows(doctor, pages_only, copied_home)
    check("doctor", "and F77 says it is missing, at PROBLEM, with the way back",
          len(f77(rows, "PROBLEM")) == 1 and "is missing" in f77(rows, "PROBLEM")[0]["text"]
          and "Your pages are not touched by this." in f77(rows, "PROBLEM")[0]["text"], rows)
    # Damaged, and no copy: the way forward is the assistant, and .git stays put.
    _, lone, lone_home = new_wiki("doctor-lone")
    write(lone / ".git" / "HEAD", "garbage\n")
    rows = doctor_rows(doctor, lone, lone_home)
    lone_rows = f77(rows, "PROBLEM")
    check("doctor", "damaged with no copy: PROBLEM, F77, ending with what to do and not to do",
          len(lone_rows) == 1 and lone_rows[0]["text"].endswith(
              "Do not move or delete the .git folder. Ask your assistant to look at it.")
          and "Your pages are not touched by this." in lone_rows[0]["text"], rows)
    # git will not run (the Command Line Tools gone after a macOS update): the
    # history is not called damaged, and F77 says how to mend git.
    _, healthy, healthy_home = new_wiki("doctor-no-git")
    hc(healthy, healthy_home)
    path = fake_git(healthy.parent, "xcrun: error: invalid active developer path (/Library/Developer/"
                                    "CommandLineTools), missing xcrun")
    was = os.environ.get("PATH", "")
    os.environ["PATH"] = path
    try:
        rows = doctor_rows(doctor, healthy, healthy_home)
    finally:
        os.environ["PATH"] = was
    broken = f77(rows, "PROBLEM")
    check("doctor", "git not running: F77 says git is not working and how to mend it, never 'damaged'",
          len(broken) == 1 and "xcode-select --install" in broken[0]["text"]
          and "does not read properly" not in broken[0]["text"] and "Put back" not in broken[0]["text"], rows)


def turn_end(vault, home, extra=None):
    payload = json.dumps({"session_id": "s-history", "hook_event_name": "Stop"})
    env = env_for(home, vault)
    env.update(extra or {})
    done = subprocess.run([sys.executable, str(TURN_END), "--now"], input=payload,
                          capture_output=True, text=True, env=env, timeout=300)
    try:
        record = json.loads(done.stdout)
    except ValueError:
        record = {}
    return done.returncode, record


def test_turn_end():
    root, vault, home = new_wiki("turn-end")
    write(vault / "wiki" / "Kitchen.md", "# Kitchen\n\nThe blue kettle.\n")
    code, record = turn_end(vault, home)
    tip = head(vault, home)
    deadline = time.time() + 60
    while time.time() < deadline and copy_refs(vault, home).get("refs/heads/main") != tip:
        time.sleep(0.5)
    check("turnend", "the end-of-reply save makes the copy (started detached, not waited for)",
          code == 0 and record.get("state") == "committed"
          and copy_refs(vault, home).get("refs/heads/main") == tip, record.get("state"))
    source = TURN_END.read_text(encoding="utf-8")
    body = source[source.index("def refresh_history_copy"):]
    body = body[:body.index("\nif __name__")]
    check("turnend", "with no time limit, in a session of its own, so a large first copy is never cut short",
          "start_new_session=True" in body and "timeout" not in body.split('"""')[-1]
          and "HISTORY_COPY_SECONDS" not in source)
    # The history folder made impossible to create: a plain file in its place.
    root2, vault2, home2 = new_wiki("turn-end-fails")
    blocker = home2 / "Library" / "Application Support" / "Moblee" / "history"
    write(blocker, "not a folder\n")
    write(vault2 / "wiki" / "Kitchen.md", "# Kitchen\n\nThe blue kettle.\n")
    code, record = turn_end(vault2, home2)
    check("turnend", "a copy that cannot be made never fails the save",
          code == 0 and record.get("state") == "committed" and record.get("commits"), record.get("state"))


def test_post_commit_hook():
    root, vault, home = new_wiki("hook")
    env = env_for(home)
    laid = subprocess.run([sys.executable, str(RUNTIME_INSTALLER)], capture_output=True, text=True,
                          env=env, timeout=120)
    wired = subprocess.run([sys.executable, str(RUNTIME_INSTALLER), "--vault", str(vault)],
                           capture_output=True, text=True, env=env, timeout=120)
    check("hook", "the runtime folder is laid down and git pointed at its hooks",
          laid.returncode == 0 and wired.returncode == 0, (laid.stdout + wired.stdout + wired.stderr)[-60:])
    runtime = list((home / "Library" / "Application Support" / "Moblee" / "runtime").glob("*/history-copy.py"))
    check("hook", "the copy script is in the runtime folder, on its list",
          len(runtime) == 1 and "history-copy.py" in (runtime[0].parent / "manifest.json").read_text())
    done = save(vault, home, "Kitchen.md", "# Kitchen\n\nThe blue kettle.\n", "a save the hook sees")
    tip = head(vault, home)
    deadline = time.time() + 60
    while time.time() < deadline:
        if copy_refs(vault, home).get("refs/heads/main") == tip:
            break
        time.sleep(0.5)
    check("hook", "after a commit the copy brings itself up to date, with nobody asking",
          done.returncode == 0 and copy_refs(vault, home).get("refs/heads/main") == tip,
          (done.stderr or "")[-60:])


def with_free(free, vault, home):
    """One refresh, with the disk saying it has this much free."""
    with InHome(home):
        was = getattr(HC, "free_space", None)
        HC.free_space = lambda folder: free
        try:
            return HC.refresh(vault)
        finally:
            HC.free_space = was


def test_space():
    doctor = load(DOCTOR, "moblee_doctor_for_space")
    root, vault, home = new_wiki("space")
    write(vault / "raw" / "scan.bin", "")
    (vault / "raw" / "scan.bin").write_bytes(os.urandom(3_000_000))
    g(vault, home, "add", "-A")
    g(vault, home, "commit", "-q", "-m", "a large scan")
    result = with_free(501_000_000, vault, home)
    check("space", "a first copy larger than the room left is skipped, with a plain reason",
          result.get("result") == "skipped" and "not enough free space" in result.get("why", ""), result)
    check("space", "and nothing is fetched", copy_refs(vault, home) == {}, copy_refs(vault, home))
    check("space", "the reason is on record", "not enough free space" in state_of(vault, home).get("last_error", ""))
    rows = f77(doctor_rows(doctor, vault, home), "LOOK")
    check("doctor", "no copy yet, and the last try's reason is given in plain words",
          len(rows) == 1 and "No copy" in rows[0]["text"] and "not enough free space" in rows[0]["text"]
          and "Error" not in rows[0]["text"], rows[0]["text"][-200:] if rows else "")
    result = with_free(504_000_000, vault, home)
    check("space", "with room for it, the copy is made and the reason goes",
          result.get("result") == "copied" and state_of(vault, home).get("last_error") == "", result)
    save(vault, home, "Kitchen.md", "# Kitchen\n\nThe blue kettle.\n", "a small save")
    result = with_free(501_000_000, vault, home)
    check("space", "a later small save asks only for what is new, not for the whole wiki again",
          result.get("result") == "copied", result)
    # Wound back with no room: the earlier position is not kept again and
    # again under a new name at every save that cannot be copied.
    first = g(vault, home, "rev-list", "--max-parents=0", "HEAD").stdout.strip()
    g(vault, home, "update-ref", "refs/heads/main", first)
    save(vault, home, "Shed.md", "# Shed\n\nA new roof.\n", "a save after winding back")
    for _ in range(2):
        with_free(1000, vault, home)
    kept = [r for r in copy_refs(vault, home) if r.startswith("refs/moblee-kept/")]
    check("space", "a skipped copy leaves nothing behind in the copy, however often it is tried", kept == [], kept)
    # A git too old to say what is new: the size of the whole history.
    with InHome(home):
        real = HC.git

        def old_git(where, *args, **kw):
            if "--disk-usage" in args:
                return subprocess.CompletedProcess(args, 129, "", "usage: git rev-list")
            return real(where, *args, **kw)
        HC.git = old_git
        whole = HC.space_needed(vault, HC.refs_of(vault), {}) if hasattr(HC, "space_needed") else 0
    check("space", "with a git too old to say, a first copy asks for the size of the whole history",
          2_900_000 < whole < 4_000_000, whole)
    check("space", "the real reading of free space is a number of bytes",
          callable(getattr(HC, "free_space", None)) and HC.free_space(root) > 0)


def test_failed_with_a_copy():
    """(0.18.4 data review) With an earlier copy in place, a try that did not
    work was not mentioned until the copy was more than three days behind."""
    doctor = load(DOCTOR, "moblee_doctor_for_behind")
    root, vault, home = new_wiki("behind-now")
    hc(vault, home)
    save(vault, home, "Kitchen.md", "# Kitchen\n\nThe blue kettle.\n", "a save with no room for its copy")
    with_free(1000, vault, home)
    rows = doctor_rows(doctor, vault, home)
    said = f77(rows, "LOOK")
    check("doctor", "a copy in place, and the last try had no room: LOOK the same day, with the reason",
          len(said) == 1 and "not enough free space" in said[0]["text"] and "brought up to date" in said[0]["text"],
          rows)
    check("doctor", "with where to make room, and no OK line saying the copy is fine",
          bool(said) and "System Settings" in said[0]["text"] and "Storage" in said[0]["text"]
          and not [r for r in rows if r["level"] == "OK"], rows)
    line = doctor.card_line(said[0], str) if said else "..."
    check("doctor", "and its line on the health card is whole", not line.endswith("..."), line)
    # The history is lost while the copy is behind: what comes back is not all of it.
    write(vault / ".git" / "HEAD", "this is not what git keeps here\n")
    said = f77(doctor_rows(doctor, vault, home), "PROBLEM")
    check("doctor", "a history to be brought back from a copy that is behind: that is said",
          len(said) == 1 and "newest saves may not be in it" in said[0]["text"], said)
    write(vault / ".git" / "HEAD", "ref: refs/heads/main\n")
    hc(vault, home)
    check("doctor", "once a copy has been made it is said no more",
          not f77(doctor_rows(doctor, vault, home)))


def test_failed_reason():
    """A copy that has never worked says why, and names no folder of the owner's."""
    doctor = load(DOCTOR, "moblee_doctor_for_reason")
    root, vault, home = new_wiki("reason")
    with InHome(home):
        real = HC.git

        def failing(where, *args, **kw):
            if args[:1] == ("fetch",):
                return subprocess.CompletedProcess(
                    args, 128, "", "fatal: unable to write in %s/copy.git/objects" % HC.copy_folder(vault))
            return real(where, *args, **kw)
        HC.git = failing
        HC.refresh(vault)
    rows = f77(doctor_rows(doctor, vault, home), "LOOK")
    text = rows[0]["text"] if rows else ""
    check("doctor", "no copy yet after a fetch that failed: the reason is given",
          "The last try did not work: the fetch failed" in text, text[-200:])
    check("doctor", "with no folder name of the owner's in it", bool(text) and "practice-wiki" not in text
          and "RuntimeError" not in text, text[-200:])


def test_exclude_comes_back():
    root, vault, home = new_wiki("exclude")
    write(vault / ".git" / "info" / "exclude", "# mine\n/apps/seeds/\n")
    write(vault / "apps" / "seeds" / "server.py", "print('seeds')\n")
    hc(vault, home)
    write(vault / ".git" / "HEAD", "garbage\n")
    code, out = hc(vault, home, "--restore")
    text = (vault / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    check("exclude", "the folders the wiki's history leaves out are left out again after a restore",
          code == 0 and "/apps/seeds/" in text.splitlines()
          and "apps/" not in g(vault, home, "status", "--porcelain").stdout, text[-80:])
    check("exclude", "with Moblee's own lines there once", text.count("/.git-set-aside-*") == 1, text)


def test_leftovers():
    doctor = load(DOCTOR, "moblee_doctor_for_leftovers")
    root, vault, home = new_wiki("leftovers")
    hc(vault, home)
    part = folder_of(vault, home) / "copy.git" / "objects" / "pack" / "tmp_pack_ABC123"
    part.write_bytes(b"x" * 60_000_000)
    doctor.HISTORY_LEFTOVER_BYTES = 50_000_000     # a gigabyte, in use
    rows = doctor_rows(doctor, vault, home)
    check("leftover", "a part-made file a moment old belongs to a copy being made: nothing is said",
          not [r for r in rows if "unfinished" in r["text"]], rows)
    old = time.time() - 7200
    os.utime(str(part), (old, old))
    rows = [r for r in doctor_rows(doctor, vault, home) if "unfinished" in r["text"]]
    check("leftover", "hours old and large: LOOK, F77, with the size, and that Moblee does not delete it",
          len(rows) == 1 and rows[0]["level"] == "LOOK" and rows[0]["guide"] == "F77"
          and "0.1 GB" in rows[0]["text"] and "never deletes" in rows[0]["text"], rows)
    check("leftover", "and it is still there", part.exists())
    doctor.HISTORY_LEFTOVER_BYTES = 70_000_000
    check("leftover", "a small one is not worth a word",
          not [r for r in doctor_rows(doctor, vault, home) if "unfinished" in r["text"]])


def test_practice_guard():
    root = Path(tempfile.mkdtemp(prefix="history-copy-real-home-", dir=os.environ.get("TMPDIR") or None))
    WIKIS.append(root)
    vault = root / "Practice Wiki"
    lay_pages(vault)
    real = Path(os.path.expanduser("~"))
    g(vault, real, "init", "-q", "-b", "main")
    g(vault, real, "add", "-A")
    g(vault, real, "-c", "user.email=practice@example.invalid", "-c", "user.name=Practice",
      "commit", "-q", "-m", "a save")
    env = dict(os.environ)
    env.pop("MOBLEE_VAULT", None)
    done = subprocess.run([sys.executable, str(SCRIPT), "--vault", str(vault)], capture_output=True,
                          text=True, env=env, timeout=120)
    target = real / "Library" / "Application Support" / "Moblee" / "history" / HC.copy_name(vault)
    check("practice", "a temporary practice wiki with this Mac's real home is never copied",
          MARK + " skipped" in done.stdout and not target.exists(), done.stdout.strip()[-60:])


def test_privacy():
    text = SCRIPT.read_text(encoding="utf-8")
    check("privacy", "the copy script sends nothing anywhere (no network, no alerts, no Hub)",
          not any(w in text for w in ("urllib", "http://", "https://", "ntfy", "socket", "hub/")))


def test_space_in_the_name():
    """(0.18.4) A wiki whose folder's name ends in a space was never copied,
    and its history was called damaged."""
    root, home = new_root("space")
    vault = root / "Practice Wiki "
    lay_pages(vault)
    g(vault, home, "init", "-q", "-b", "main")
    g(vault, home, "config", "user.email", "practice@example.invalid")
    g(vault, home, "config", "user.name", "Practice Wiki")
    g(vault, home, "add", "-A")
    g(vault, home, "commit", "-q", "-m", "the first save")
    check("name", "a history in a folder whose name ends in a space reads as healthy",
          HC.history_health(vault) == "healthy", HC.history_health(vault))
    code, out = hc(vault, home)
    check("name", "and is copied", code == 0 and head(vault, home) in copy_refs(vault, home).values(), out.strip()[-60:])
    write(home / ".config" / "moblee" / "vault-path", str(vault) + "\n")
    doctor = load(DOCTOR, "doctor_for_space")
    with InHome(home):
        found = HC.find_vault(None)
        doctor.CONFIG = home / ".config" / "moblee"
        other = doctor.find_vault(None)
    check("name", "and is found by its recorded path, by the copy and by the check-up",
          str(found) == str(vault.resolve()) and str(other) == str(vault.resolve()), "%r %r" % (str(found), str(other)))


def test_mend_index():
    """(0.18.4) git's list of what to save next (.git/index) no longer reads,
    after a power cut say: every save failed for ever, the history was called
    healthy, and no way out was offered."""
    doctor = load(DOCTOR, "doctor_for_index")
    root, vault, home = new_wiki("index")
    hc(vault, home)
    tip, saves = head(vault, home), count_saves(vault, home)
    write(vault / "wiki" / "Garden.md", "# Garden\n\nRoses by the gate. Unsaved.\n")
    os.rename(vault / ".git" / "index", root / "index-aside")
    write(vault / ".git" / "index", "not a list git can read\n")
    pages = pages_digest(vault)
    rows = f77(doctor_rows(doctor, vault, home))
    check("index", "the check-up says nothing new can be saved, that nothing is lost, and what to say",
          len(rows) == 1 and rows[0]["level"] == doctor.PROBLEM and "Nothing new can be saved" in rows[0]["text"]
          and "safe" in rows[0]["text"] and "bring back my wiki's history" in rows[0]["text"], rows)
    code, out = hc(vault, home, "--restore")
    check("index", "asked to bring the history back, it mends the list", code == 0 and MARK + " mended" in out,
          out.strip()[-70:])
    check("index", "no page is changed and no save is lost",
          pages_digest(vault) == pages and head(vault, home) == tip and count_saves(vault, home) == saves)
    status = g(vault, home, "status", "--porcelain").stdout.strip()
    check("index", "what was not saved shows as not saved, and nothing else", status == "M wiki/Garden.md", status)
    check("index", "the damaged list is kept, not deleted",
          [p.read_text() for p in (vault / ".git").glob("index.set-aside-*")] == ["not a list git can read\n"])
    rows = f77(doctor_rows(doctor, vault, home))
    check("index", "and the check-up has nothing more to say of it", not [r for r in rows if r["level"] == doctor.PROBLEM],
          rows)
    check("index", "what it prints names no account and no wiki folder", str(home) not in out and "Practice Wiki" not in out)
    # Without a copy outside the wiki it is mended the same: nothing is brought from the copy.
    root, vault, home = new_wiki("index-no-copy")
    os.rename(vault / ".git" / "index", root / "index-aside")
    write(vault / ".git" / "index", "not a list git can read\n")
    code, out = hc(vault, home, "--restore")
    check("index", "and with no copy kept, just the same", code == 0 and MARK + " mended" in out
          and g(vault, home, "status", "--porcelain").stdout == "", out.strip()[-70:])
    # A lock in the way: nothing is moved.
    root, vault, home = new_wiki("index-locked")
    os.rename(vault / ".git" / "index", root / "index-aside")
    write(vault / ".git" / "index", "not a list git can read\n")
    write(vault / ".git" / "index.lock", "")
    code, out = hc(vault, home, "--restore")
    check("index", "with a lock file in the way it is left as it was, and says so",
          code == 1 and (vault / ".git" / "index").read_text() == "not a list git can read\n"
          and not list((vault / ".git").glob("index.set-aside-*")) and "lock" in out, out.strip()[-70:])


def main():
    print("Testing %s" % SCRIPT)
    root, vault, home = test_first_copy()
    test_more(vault, home)
    before, amended_from = test_rewrite(vault, home)
    test_bring_back_kept(vault, home, before, amended_from)
    test_tag_moved(vault, home)
    _, dvault, dhome = test_restore_damaged()
    test_restore_refused(dvault, dhome)
    test_restore_emptied()
    test_restore_missing_moved()
    test_restore_fails_safely()
    test_git_will_not_run()
    test_health_line()
    test_spelling_and_moves()
    test_busy_rechecked()
    test_detached_no_limit()
    test_installers_check_the_line()
    test_doctor()
    test_space()
    test_failed_with_a_copy()
    test_failed_reason()
    test_exclude_comes_back()
    test_leftovers()
    test_space_in_the_name()
    test_mend_index()
    test_turn_end()
    test_post_commit_hook()
    test_practice_guard()
    test_privacy()

    width = max(len(r[2]) for r in ROWS)
    print("")
    print("%-4s %-9s %-*s %s" % ("", "group", width, "case", "note"))
    for status, group, label, note in ROWS:
        print("%-4s %-9s %-*s %s" % (status, group, width, label, note))
    print("")
    print("%d passed, %d failed, of %d." % (len(ROWS) - FAILURES, FAILURES, len(ROWS)))
    print("Practice wikis and pretend homes are left in place:")
    for w in WIKIS:
        print("  %s" % w)
    print("Run on %s" % datetime.date.today().isoformat())
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
