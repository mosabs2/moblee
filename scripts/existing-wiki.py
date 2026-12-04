#!/usr/bin/env python3
"""existing-wiki.py — let this Mac use a Moblee wiki that is already here.

A wiki made on one Mac reaches a second Mac by a sync tool (Obsidian Sync,
usually), but the record of which wiki this Mac uses, ~/.config/moblee/vault-path,
is not in the wiki and does not travel. Without this, the app on the second Mac
did a first install and quietly made "<Name> Wiki 2" beside the real one. This
script is the one engine the app's "I have a wiki already" and "Use a different
wiki" run; the app only draws what it says.

    python3 scripts/existing-wiki.py find  [--except PATH] [--json]
    python3 scripts/existing-wiki.py check --vault PATH --pack-version V [--json]
    python3 scripts/existing-wiki.py adopt --vault PATH --assistant claude|chatgpt|both
                                           [--stop-old-actions] [--progress]

find    Lists the Moblee wikis on this Mac: the folders in ~/Wiki, and the
        vaults Obsidian knows about, except any under Desktop, Documents,
        Downloads or Library, which are never even looked at (reading them makes
        macOS ask the owner for permission). The owner can still choose one of
        those with the folder chooser. Most pages first; a wiki made by an
        install and never used ("untouched") last.

check   Says whether one folder can be taken on: ready, not-arrived (the sync
        has not brought every file yet), not-moblee (Moblee did not make it, so
        it is left alone), newer (a newer Moblee made it), synced-history (it
        is in iCloud Drive or a cloud-storage folder, which copy its history
        folder between Macs, so it is not taken on) or unusable. From 0.18.1
        "history_arrived" is set on a wiki this Mac has never had on record
        that already has a history, which Obsidian Sync never brings: a
        warning the app asks the owner about, not a refusal.

adopt   Takes the wiki on. In order, and stopping at the first thing that fails:
          1. check; anything but "ready" refuses and changes nothing;
          2. the wiki's history: a wiki with no history of its own (a synced
             copy has none, since sync tools leave .git behind) is committed
             once, as it was, before anything in it is changed;
          3. scripts/update.sh from this same Moblee folder brings it up to date
             and records it as this Mac's wiki;
          4. with --stop-old-actions, and only when the wiki used before was a
             different one: Moblee's own three automatic actions for that wiki
             (the end-of-reply save, the first-week tour, the tutor's tip) are
             taken out of Claude's settings. Nothing else in that file is
             touched, and ChatGPT's list of hooks is never edited;
          5. the scheduled jobs that still name the old wiki are named.
        The old wiki and every file in it stay exactly where they are.

Standard-library Python only; runs on the python3 that comes with the Mac.
Everything honours $HOME, so the tests run it in a practice home folder.
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK = HERE.parent
HOME = Path(os.path.expanduser("~"))
CONFIG = HOME / ".config" / "moblee"
RECORD = CONFIG / "vault-path"
DIARY = CONFIG / "install-diary.txt"
MOBLEE_SUPPORT = HOME / "Library" / "Application Support" / "Moblee"
OBSIDIAN_LIST = HOME / "Library" / "Application Support" / "obsidian" / "obsidian.json"
# Reading in these makes macOS ask the owner for permission, so a vault Obsidian
# lists there is never looked at by `find`.
PRIVATE_PLACES = ("Desktop", "Documents", "Downloads", "Library")
PROTECTED_PLACES = ("Desktop", "Documents", "Downloads")

# The installer's own two commits (scripts/install.sh, the history step and the
# finishing step). A wiki whose history is only these, and nothing more, was
# made by an install and never used.
INSTALL_COMMITS = ("initial vault from Moblee starter pack",
                   "moblee: safety layer, settings and chosen options")
BEFORE_COMMIT = "moblee: the wiki as it was before Moblee on this Mac set it up"

# (0.18.0 review) Who a wiki's first commit here is by, when its history folder
# names nobody: the installer's own neutral identity.
NEUTRAL_NAME = "Moblee Starter"
NEUTRAL_EMAIL = "moblee@local"

# The three hook scripts whose entries --stop-old-actions may take out.
OWN_ACTIONS = ("turn-end-commit.py", "first-days.py", "tutor.py")

# Text only Moblee's own rules file carries, from 0.4.2 to now. A bare mention
# of the word "Moblee" is NOT enough: an owner's own hand-made wiki may well
# talk about Moblee, and Moblee only takes over wikis Moblee made.
RULES_FIRST_LINE = "# CLAUDE.md, or AGENTS.md"            # 0.9.0 onwards
RULES_PHRASES = (
    "The `companion` skill is the owner's standing guide",   # 0.8.1 onwards
    "`dashboard/` in the Moblee install",                     # 0.4.2 to 0.8.1
    "the scheduled job Moblee installed",                     # 0.5.0 to 0.8.1
    "scripts/moblee-doctor.py",
    ".moblee/requests.json",
)

# Pages Moblee lays down, with the version that first shipped each, and the
# words that show the page is Moblee's own. A wiki holding one of these with
# an older VERSION than that is a wiki whose VERSION file has not caught up:
# the sync brought the pages and not the other files.
PROVING_PAGES = (
    ("wiki/Wiki Operations/What Your Wiki Can Do.md", "generated_by: moblee", "0.16.0"),
    ("wiki/Wiki Operations/Mail Pass.md", "built into Moblee", "0.16.0"),
    ("wiki/Wiki Operations/Wiki Conventions.md",
     "Reference detail the assistant reads when the work calls for it", "0.9.4"),
)

# Moblee's own words in files every Moblee wiki has, from 0.4.2 to now (read
# from every release's vault-template/ and scripts/): the first entry of the
# log, which the log never loses because it is only ever added to, and the
# opening line of two of the wiki's own scripts. Any one of them, or of the
# rules-file phrases or pages above, marks a wiki Moblee made, so a wiki whose
# owner rewrote the whole rules file is still known. A version file, an Index
# and a log are NOT marks: plenty of folders that are not Moblee's have them.
FILE_MARKS = (
    ("wiki/log.md", "wiki created from the Moblee starter"),
    ("wiki/log.md", "Wiki initialised from the Moblee starter pack"),
    ("scripts/lint-v2.py", "structural-conventions verifier for a Moblee wiki vault"),
    ("scripts/vault-gate.py", "write-time commit gate for a Moblee wiki vault"),
)

# The files every Moblee wiki has whatever its version.
ALWAYS_THERE = ("wiki/Index.md", "wiki/log.md", "wiki/_context.md")

# (F1) Every file this pack's scripts/update.sh makes when it is missing, with
# the release from which every wiki of that version or later certainly has it
# (installed then, or brought up to it by that release's own updater). A wiki
# at that version or later that lacks one is a wiki the sync has not finished
# bringing: running the updater over it would lay Moblee's starting copy where
# the first Mac's own copy has not arrived yet, and the sync could then carry
# the starting copy back over the real one. Derived from the releases
# themselves by tools/existing-wiki-history.py --table; conditional files (the
# learning path, the ChatGPT memory page, extras) are not in it.
ARRIVED_BY_VERSION = {
    'Daily Notes/_TEMPLATE.md': '0.5.0',
    'dashboard/README.md': '0.5.0',
    'dashboard/dashboard-charts.json': '0.5.0',
    'dashboard/dashboard.html': '0.5.0',
    'dashboard/server.py': '0.5.0',
    'dashboard/vendor/marked.min.js': '0.5.0',
    'dashboard/vendor/purify.min.js': '0.5.0',
    'dashboard/vendor/vega-embed.min.js': '0.5.0',
    'dashboard/vendor/vega-lite.min.js': '0.5.0',
    'dashboard/vendor/vega.min.js': '0.5.0',
    'scripts/lint-v2.py': '0.5.0',
    'scripts/log-append.py': '0.5.0',
    'scripts/vault-gate.py': '0.5.0',
    'scripts/vault-orient-preflight.sh': '0.5.0',
    'scripts/wiki-galaxy/build.py': '0.5.0',
    'scripts/wiki-galaxy/vendor/galaxy-libs.min.js': '0.5.0',
    'scripts/wiki-galaxy/viewer/galaxy.html': '0.5.0',
    'wiki/Identity.md': '0.5.0',
    'wiki/Wiki Operations/Habits and Tools.md': '0.7.0',
    'scripts/weekly-card.py': '0.9.6',
    'wiki/Wiki Operations/Git and Commits.md': '0.9.6',
    'wiki/Wiki Operations/Readwise.md': '0.9.6',
    'wiki/Wiki Operations/Tools and Connections.md': '0.9.6',
    'wiki/Wiki Operations/Wiki Conventions.md': '0.9.6',
    'scripts/turn-end-commit.py': '0.10.0',
    'scripts/compact-rotate.py': '0.12.0',
    'scripts/catalogue-page.py': '0.16.0',
    'scripts/first-days.py': '0.16.0',
    'scripts/mail-list-unread.applescript': '0.16.0',
    'scripts/mail-tidy.applescript': '0.16.0',
    'wiki/Wiki Operations/Mail Pass.md': '0.16.0',
    'wiki/Wiki Operations/What Your Wiki Can Do.md': '0.16.0',
    'dashboard/run-settings.json': '0.17.0',
    'scripts/hub-safety.py': '0.17.0',
    'scripts/tutor.py': '0.17.0',
    'dashboard/fence-guard.py': '0.17.1',
}

VERSION_RE = re.compile(r"^\d{1,3}(\.\d{1,4}){1,3}$")


# ------------------------------------------------------------------ helpers
def real(p) -> str:
    return os.path.realpath(os.path.expanduser(str(p)))


def fold(path: str) -> str:
    """(0.18.0 attack round 2) A path as the Mac's disk compares it. The disk
    usually ignores letter case and accent form, and realpath keeps a name as
    it was typed, so ~/library/Mobile Documents reaches iCloud Drive as
    surely as ~/Library/Mobile Documents does."""
    return unicodedata.normalize("NFC", str(path)).casefold()


def _stat(path):
    try:
        return os.stat(str(path))
    except (OSError, ValueError, TypeError):
        return None


def same_folder(a, b) -> bool:
    """(0.18.0 attack round 3) Two paths reach one folder: spelled alike (letter
    case and accent form aside), or one folder to the disk itself (its device
    and inode), so /System/Volumes/Data/Users/<name> is the home it reaches.
    A path that cannot be looked at is not the same as anything."""
    if fold(a) == fold(b):
        return True
    sa, sb = _stat(a), _stat(b)
    return bool(sa and sb and os.path.samestat(sa, sb))


def under_any(path: str, folders) -> bool:
    """`path` is one of `folders` or inside one. First by spelling; then by
    the disk's own identity of each folder above it (device and inode), so
    /System/Volumes/Data/Users/<name>/Library/Mobile Documents is iCloud
    Drive. Walked from the top down and stopped at the first folder that
    matches, so nothing inside a matched folder (Documents, say, which macOS
    guards) is ever looked at. A path that cannot be looked at is not under
    anything it is not spelled under."""
    folders = [str(f) for f in folders]
    for folder in folders:
        p, f = fold(path), fold(folder)
        if p == f or p.startswith(f.rstrip("/") + "/"):
            return True
    marks = [s for s in (_stat(f) for f in folders) if s]
    if not marks:
        return False
    parts = os.path.normpath(str(path)).split("/")
    if parts[:1] != [""]:
        return False                     # only full paths are compared
    for k in range(2, len(parts) + 1):
        st = _stat("/".join(parts[:k]))
        if st is None:
            return False
        if any(os.path.samestat(st, m) for m in marks):
            return True
    return False


def under(path: str, folder: str) -> bool:
    return under_any(path, (folder,))


def read_text(p: Path, limit: int = 2_000_000) -> str:
    try:
        with open(p, "rb") as fh:
            return fh.read(limit).decode("utf-8", "replace")
    except OSError:
        return ""


def plain_version(p: Path) -> str:
    v = read_text(p / "VERSION", 200).strip()
    return v if VERSION_RE.match(v) else ""


def vparts(v: str) -> list:
    out = []
    for part in v.split("."):
        out.append(int(part) if part.isdigit() else 0)
    while len(out) < 4:
        out.append(0)
    return out


def newer(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return vparts(a) > vparts(b)


def recorded() -> str | None:
    t = read_text(RECORD, 10_000).strip()
    return t or None


def rules_file(p: Path) -> Path | None:
    """The wiki's rules file, CLAUDE.md or AGENTS.md, file or link; the one
    that can be read, CLAUDE.md first."""
    found = None
    for name in ("CLAUDE.md", "AGENTS.md"):
        f = p / name
        if os.path.lexists(f):
            if f.is_file():
                return f
            found = found or f
    return found


def rules_shape(p: Path) -> str:
    agents, claude = p / "AGENTS.md", p / "CLAUDE.md"
    agents_real = agents.is_file() and not agents.is_symlink()
    claude_absent_or_link = (not os.path.lexists(claude)) or claude.is_symlink()
    return "chatgpt" if agents_real and claude_absent_or_link else "claude-or-both"


def moblee_marks(p: Path) -> list:
    """Why this folder is a Moblee wiki; empty when it is not."""
    # Only evidence unique to Moblee counts. The rules file is not required
    # here: a wiki whose rules file has not arrived yet is still Moblee's, and
    # `check` says the rules file is what is missing.
    if not (p / "wiki").is_dir():
        return []
    why = []
    rules = rules_file(p)
    text = read_text(rules) if rules is not None and rules.is_file() else ""
    first = next((l.strip() for l in text.splitlines() if l.strip()), "")
    if first == RULES_FIRST_LINE or any(s in text for s in RULES_PHRASES):
        why.append("rules")
    for rel, mark, _ in PROVING_PAGES:
        if mark in read_text(p / rel, 20_000):
            why.append("page")
            break
    for rel, mark in FILE_MARKS:
        if mark in read_text(p / rel, 200_000):
            why.append("page" if rel.startswith("wiki/") else "script")
            break
    return why


def proved_version(p: Path) -> str:
    """The newest version a Moblee page in the wiki proves it has reached."""
    best = ""
    for rel, mark, since in PROVING_PAGES:
        if mark in read_text(p / rel, 20_000) and (not best or newer(since, best)):
            best = since
    return best


def missing_files(p: Path, version: str) -> list:
    """The files a wiki at this version certainly has and this one does not."""
    out = []
    if rules_file(p) is None or not rules_file(p).is_file():
        out.append("CLAUDE.md")
    for rel in ALWAYS_THERE:
        if not (p / rel).is_file():
            out.append(rel)
    if version:
        for rel, since in sorted(ARRIVED_BY_VERSION.items()):
            if not newer(since, version) and not (p / rel).is_file() and rel not in out:
                out.append(rel)
    return out


def page_count(p: Path) -> int:
    n = 0
    for root, dirs, files in os.walk(p / "wiki"):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        n += sum(1 for f in files if f.endswith(".md") and not f.startswith("."))
    return n


def git(p: Path, *args, env=None) -> subprocess.CompletedProcess:
    e = dict(os.environ)
    if env:
        e.update(env)
    return subprocess.run(["git", "-C", str(p), *args], capture_output=True, text=True, env=e)


def own_repo(p: Path) -> bool:
    """The folder has a git repository of its own (not one it sits inside)."""
    if not os.path.lexists(p / ".git"):
        return False
    r = git(p, "rev-parse", "--show-toplevel")
    return r.returncode == 0 and real(r.stdout.strip()) == real(p)


def has_commit(p: Path) -> bool:
    return own_repo(p) and git(p, "rev-parse", "--verify", "--quiet", "HEAD").returncode == 0


def template_files(sub: str) -> set:
    out = set()
    base = PACK / "vault-template" / sub
    for root, _, files in os.walk(base):
        for f in files:
            if f != ".DS_Store":
                out.add(os.path.relpath(os.path.join(root, f), base))
    return out


def untouched(p: Path) -> bool:
    """Made by an install and never used. Strict on purpose: anything unsure
    is not untouched."""
    try:
        if not has_commit(p):
            return False
        r = git(p, "log", "--format=%s")
        if r.returncode != 0:
            return False
        subjects = [s for s in r.stdout.splitlines()]
        if subjects not in ([INSTALL_COMMITS[0]], [INSTALL_COMMITS[1], INSTALL_COMMITS[0]]):
            return False
        s = git(p, "status", "--porcelain", "--untracked-files=all")
        if s.returncode != 0 or s.stdout.strip():
            return False
        for sub in ("raw", "Clippings"):
            shipped = template_files(sub)
            for root, dirs, files in os.walk(p / sub):
                for f in files:
                    if f == ".DS_Store":
                        continue
                    rel = os.path.relpath(os.path.join(root, f), p / sub)
                    if rel not in shipped:
                        return False
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ find
def candidates() -> list:
    out = []
    wiki_root = HOME / "Wiki"
    try:
        for child in sorted(wiki_root.iterdir()):
            if not child.name.startswith(".") and child.is_dir():
                out.append(child)
    except OSError:
        pass
    try:
        data = json.loads(read_text(OBSIDIAN_LIST, 5_000_000))
        vaults = data.get("vaults", {}) if isinstance(data, dict) else {}
        if isinstance(vaults, dict):
            for entry in vaults.values():
                path = entry.get("path") if isinstance(entry, dict) else None
                if not isinstance(path, str) or not path.startswith("/"):
                    continue
                norm = os.path.normpath(path)
                # Never stat'd at all when it is somewhere macOS guards (the
                # walk stops at the guarded folder, never looking inside it).
                if under_any(norm, [HOME / place for place in PRIVATE_PLACES]):
                    continue
                out.append(Path(norm))
    except (ValueError, AttributeError):
        pass   # a damaged list is no entries
    return out


def find(except_path: str | None) -> list:
    seen, rows = set(), []
    skip = real(except_path) if except_path else None
    current = recorded()
    current_real = real(current) if current else None
    for c in candidates():
        try:
            if not c.is_dir():
                continue
            key = real(c)
            if key in seen or key == skip:
                continue
            seen.add(key)
            if not moblee_marks(c):
                continue
            rows.append({
                "path": str(c),
                "name": c.name,
                "wiki_version": plain_version(c),
                "pages": page_count(c),
                "current": key == current_real,
                "untouched": untouched(c),
            })
        except OSError:
            continue
    rows.sort(key=lambda r: (r["untouched"], -r["pages"], r["name"].lower()))
    return rows


# ------------------------------------------------------------------ check
PENDING = CONFIG / "adopt-pending"

# (0.18.0 review) Said, by `check` and by `adopt`, of a wiki whose history
# folder is inside iCloud Drive or a cloud-storage folder. The app has the
# same words (AdoptScreen.swift, syncedHistory).
SYNCED_HISTORY = ("This wiki is in iCloud Drive or a cloud-storage folder, which copies its history between Macs, "
                  "and two Macs saving into one copied history damage it. Use it only on the Mac that made it, "
                  "or on that Mac move it into the Wiki folder in your home folder.")

# (0.18.1) Said of a wiki this Mac has never had on record that came with a
# history already in it (`check` sets "history_arrived"). Obsidian Sync never
# brings the history, so another sync tool may be copying it between Macs, and
# two Macs saving into one copied history damage it. A warning, not a refusal:
# `adopt` says it and goes on; the app's `AdoptReport.historyArrived` carries
# the same sentence beside a tick the owner must give.
COPIED_HISTORY = ("This wiki came with its history. If another sync tool (such as Syncthing or Dropbox) "
                  "keeps it in step between Macs, two Macs saving into one copied history damage it. "
                  "Use Obsidian Sync alone, or use the wiki on one Mac only.")
IN_PROGRESS = CONFIG / "in-progress"


def read_pending() -> dict | None:
    """(F4) The note an adopt leaves before it runs the updater: which wiki
    it is taking on, which one was in use before, and whether it finished.
    The updater rewrites the record of this Mac's wiki early, so a run that
    stopped part-way would otherwise leave nothing saying which wiki to stop
    using when it is tried again."""
    try:
        d = json.loads(read_text(PENDING, 20_000))
    except ValueError:
        return None
    return d if isinstance(d, dict) and isinstance(d.get("wiki"), str) else None


def write_pending(d: dict) -> None:
    CONFIG.mkdir(parents=True, exist_ok=True)
    tmp = PENDING.with_name(PENDING.name + ".moblee-tmp")
    tmp.write_text(json.dumps(d) + "\n", encoding="utf-8")
    os.replace(tmp, PENDING)        # rewritten whole, never deleted


def unfinished_for(p: Path) -> dict | None:
    """The note of a take-over of this wiki that has not finished. "pending" is
    offered again when the app opens; "set-aside" is one the owner said Not now
    to, which is not offered again unasked but still remembers the wiki used
    before, for when they choose to finish it."""
    d = read_pending()
    if d and d.get("state") in ("pending", "set-aside") and real(d["wiki"]) == real(p):
        return d
    return None


def note_finished(vault: str) -> None:
    """An ordinary update of this wiki succeeded, so there is nothing left to
    finish. Run by update.sh. Where the owner had asked for the old wiki's
    automatic actions to be stopped and the run stopped before that, it is done
    now: closing the note without it would lose what they asked for."""
    d = unfinished_for(Path(vault))
    if d:
        old = d.get("old")
        if old and d.get("stop_old"):
            stop_old_actions(Path(old), datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
        write_pending(dict(d, state="finished", finished_by="update"))


def known_here(p: Path) -> bool:
    """(0.18.1) This Mac has had this wiki on record: it is the wiki the record
    names, the one a take-over's note names (or the wiki that take-over moved
    away from), or the one the installer's own note says it was making. A
    history in any of these may well be this Mac's own."""
    names = [recorded()]
    d = read_pending()
    if d:
        names += [d.get("wiki"), d.get("old")]
    names.append(read_text(IN_PROGRESS, 10_000).split("\n", 1)[0].strip())
    # Matched as the rest of this script matches folders: letter case and
    # accent form aside, or the same folder on disk (release review).
    return any(isinstance(n, str) and n and same_folder(n, p) for n in names)


def check(vault: str, pack_version: str) -> dict:
    p = Path(os.path.expanduser(vault))
    r = real(p)
    rec = recorded()
    pend = unfinished_for(p)
    if pend:
        # A run for this wiki stopped part-way after the record was rewritten:
        # the wiki in use before is the one in the note, not the record.
        rec = pend.get("old") or None
    rec_real = real(rec) if rec else None
    out = {
        "status": "", "why": "", "path": str(p), "name": p.name,
        "wiki_version": "", "pack_version": pack_version, "pages": 0,
        "has_history": False, "rules_shape": "", "recorded": rec,
        "is_current": rec_real == r, "older_than_pack": False, "hub": False,
        "protected_folder": False, "icloud": False, "old_untouched": False,
        "unfinished": bool(pend), "maybe_old": False, "missing": [], "synced_history": False,
        "history_arrived": False,
    }

    def unusable(why: str) -> dict:
        out["status"], out["why"] = "unusable", why
        return out

    if not p.is_dir():
        return unusable("not-a-folder")
    if r == "/" or same_folder(r, real(HOME)) or same_folder(r, real(HOME / "Wiki")):
        return unusable("home")
    for inside in (MOBLEE_SUPPORT, PACK):
        if under(r, real(inside)):
            return unusable("moblee-folder")
    # Library holds the Mac's own settings; its two places for synced files
    # (iCloud Drive and the cloud-storage apps) are where a wiki may well live.
    synced = (HOME / "Library" / "Mobile Documents", HOME / "Library" / "CloudStorage")
    for inside in (HOME / ".config", HOME / ".claude", HOME / ".codex", HOME / "Library"):
        if under(r, real(inside)) and not any(under(r, real(s)) for s in synced):
            return unusable("system-folder")
    # A folder inside a Moblee wiki (its hub/, its wiki/, raw/ and the rest) is
    # never a wiki of its own.
    for parent in Path(r).parents:
        if moblee_marks(parent):
            return unusable("hub" if p.name == "hub" else "inside-a-wiki")

    if not moblee_marks(p):
        out["status"] = "not-moblee"
        return out
    out["wiki_version"] = plain_version(p)
    out["pages"] = page_count(p)
    out["has_history"] = has_commit(p)
    out["rules_shape"] = rules_shape(p)
    out["hub"] = (p / "hub").is_dir()
    out["protected_folder"] = any(under(r, real(HOME / f)) for f in PROTECTED_PLACES)
    out["icloud"] = under(r, real(HOME / "Library" / "Mobile Documents"))
    # (0.18.0 review) iCloud Drive and the cloud-storage apps copy a wiki's
    # history folder (.git) between Macs as they copy its pages, so two Macs
    # would save into one copied history and damage it. Such a wiki is not
    # taken on here; the plain sentence says what to do. With no .git yet the
    # answer is the same: the first Mac's may still be on its way, and one
    # made here would be copied back to it.
    out["synced_history"] = any(under(r, real(s)) for s in synced)
    if out["synced_history"]:
        out["status"], out["why"] = "synced-history", SYNCED_HISTORY
        return out
    # (0.18.1) The folders above are not the only things that copy a history:
    # Syncthing, an older Dropbox folder and iCloud's Desktop and Documents do
    # it too, wherever the wiki sits. A wiki this Mac has never had on record
    # that already has a history may have come that way, since Obsidian Sync
    # never brings one. It may equally be this Mac's own, moved or renamed
    # since (the release review found three such cases), so it is reported,
    # not refused: the app asks the owner to tick that nothing else keeps it
    # in step before Use this wiki can be pressed.
    if out["has_history"] and not known_here(p):
        out["history_arrived"] = True
    out["older_than_pack"] = newer(pack_version, out["wiki_version"])
    if rec and rec_real != r and Path(rec).is_dir():
        out["old_untouched"] = untouched(Path(rec))

    proved = proved_version(p)
    missing = []
    if not out["wiki_version"]:
        missing.append("VERSION")
        # Nothing says which version this is: perhaps the file has not
        # arrived, perhaps the wiki was made long ago and never updated.
        out["maybe_old"] = not proved
    elif newer(proved, out["wiki_version"]):
        missing.append("VERSION")           # older than a page it holds proves
    missing += missing_files(p, out["wiki_version"] or proved)
    has_py = False
    for root, dirs, files in os.walk(p / "scripts"):
        if any(f.endswith(".py") for f in files):
            has_py = True
            break
    if not has_py and not any(m.startswith("scripts/") for m in missing):
        missing.append("scripts/")
    if missing:
        out["status"], out["missing"] = "not-arrived", missing
        return out
    if newer(out["wiki_version"], pack_version):
        out["status"] = "newer"
        return out
    out["status"] = "ready"
    return out


SENTENCES = {
    "synced-history": SYNCED_HISTORY,
    "unusable": "That folder cannot be used as a wiki.",
    "not-moblee": "Moblee did not make this folder, so it has been left as it is.",
    "not-arrived": "Some of this wiki's files are not on this Mac yet.",
    "newer": "A newer Moblee made this wiki. Get the newest Moblee first.",
}


# ------------------------------------------------------------------ adopt
PROGRESS = False


def emit(step: str, state: str, **extra) -> None:
    if PROGRESS:
        d = {"step": step, "state": state}
        d.update(extra)
        print("@@moblee " + json.dumps(d), flush=True)


def say(msg: str) -> None:
    print(msg, flush=True)


def diary(line: str, vault: Path | None = None, others=()) -> None:
    for v in [vault, *others]:
        if v:
            line = line.replace("/private" + str(v), "<wiki>").replace(str(v), "<wiki>")
            line = line.replace(Path(v).name, "<wiki>")
    line = line.replace("/private" + str(HOME), "~").replace(str(HOME), "~")
    try:
        CONFIG.mkdir(parents=True, exist_ok=True)
        with open(DIARY, "a", encoding="utf-8") as fh:
            fh.write(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "  " + line + "\n")
    except OSError:
        pass


def nested_repos(p: Path) -> list:
    """Folders inside the wiki holding a git history of their own, which
    `git add -A` would record as a bare pointer rather than their files."""
    found = []
    for root, dirs, files in os.walk(p):
        rel_root = os.path.relpath(root, p)
        if rel_root == ".":
            dirs[:] = [d for d in dirs if d not in (".git", "hub")]
            continue
        if ".git" in dirs or ".git" in files:
            found.append(rel_root)
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d != ".git"]
    return found


def big_files(p: Path, limit: int = 50 * 1024 * 1024) -> list:
    out = []
    for root, dirs, files in os.walk(p):
        dirs[:] = [d for d in dirs if d not in (".git", "hub")]
        for f in files:
            fp = os.path.join(root, f)
            try:
                if not os.path.islink(fp) and os.path.getsize(fp) > limit:
                    out.append(os.path.relpath(fp, p))
            except OSError:
                pass
    return out


def add_exclude(p: Path, line: str) -> None:
    exclude = p / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    have = read_text(exclude).splitlines()
    if line not in have:
        with open(exclude, "a", encoding="utf-8") as fh:
            if have and not read_text(exclude).endswith("\n"):
                fh.write("\n")
            fh.write(line + "\n")


def history_step(p: Path) -> str | None:
    """Give the wiki a history of its own if it has none. Returns None when it
    is done, or a plain sentence saying why it stopped."""
    if os.path.lexists(p / ".git"):
        if not own_repo(p):
            return ("The wiki's history folder (.git) is damaged or belongs somewhere else, "
                    "so nothing was changed. Ask your assistant to look at it.")
        if has_commit(p):
            say("   The wiki already has its own history; it was left exactly as it is.")
            diary("existing wiki: it already has a history of its own; left as it is", p)
            return None
    # A synced copy: no history, or a history folder with nothing in it yet.
    if not os.path.lexists(p / ".gitignore"):
        src = PACK / "vault-template" / ".gitignore"
        if src.is_file():
            shutil.copyfile(src, p / ".gitignore")
            say("   added .gitignore (keeps reports, editor state and caches out of the history)")
    if not os.path.lexists(p / ".git"):
        r = git(p, "init", "--quiet", "--initial-branch=main")
        if r.returncode != 0:
            r = git(p, "init", "--quiet")
        if r.returncode != 0 or not own_repo(p):
            return "The wiki's history could not be started. The wiki's pages were not changed."
    # Who the commits are by, kept inside this wiki's own history folder only;
    # the Mac's own git settings are never touched. (0.18.0 review) The
    # installer's neutral name, as moblee-prepare-and-init.sh gives it: never
    # the account's name and the Mac's, which would go into the history.
    if not git(p, "config", "user.name").stdout.strip():
        git(p, "config", "user.name", NEUTRAL_NAME)
    if not git(p, "config", "user.email").stdout.strip():
        git(p, "config", "user.email", NEUTRAL_EMAIL)
    if (p / "hub").is_dir():
        add_exclude(p, "hub/")
        say("   the Hub folder is kept out of the wiki's history, as it always is")
    for rel in nested_repos(p):
        if git(p, "check-ignore", "-q", "--", rel + "/").returncode != 0:
            add_exclude(p, "/" + rel + "/")
            say(f"   {rel} has a history of its own, so it is left out of the wiki's history (nothing in it was changed)")
            diary(f"existing wiki: {rel} has its own history; left out of the wiki's", p)
    big = [f for f in big_files(p) if git(p, "check-ignore", "-q", "--", f).returncode != 0]
    if big:
        say(f"   {len(big)} large file(s) go into the history, so this may take a while")
        diary(f"existing wiki: {len(big)} file(s) over 50 MB go into the first commit", p)
    r = git(p, "add", "-A")
    if r.returncode != 0:
        return "The wiki's files could not be added to its history. The wiki's pages were not changed."
    r = git(p, "commit", "--quiet", "--allow-empty", "-m", BEFORE_COMMIT)
    if r.returncode != 0 or not has_commit(p):
        return "The wiki's history could not be saved. The wiki's pages were not changed."
    say("   committed the wiki exactly as it was, before anything in it was changed")
    diary("existing wiki: the wiki was committed as it was, before Moblee changed anything", p)
    return None


def load_safety():
    spec = importlib.util.spec_from_file_location("moblee_install_safety",
                                                  PACK / "safety" / "install-safety.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def is_own_action(command: str, old: Path, safety) -> str | None:
    """The script name when this hook command is one of Moblee's own three for
    the old wiki, in Moblee's own form: `python3 <script>` or
    `python3 <launcher> <script>`. Anything else is the owner's, or another
    wiki's, and is left alone."""
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    if len(words) not in (2, 3) or not os.path.basename(words[0]).startswith("python"):
        return None
    if len(words) == 3 and not words[1].endswith("/" + safety.LAUNCHER_NAME):
        return None
    for name in OWN_ACTIONS:
        named = safety.hook_script_paths([{"hooks": [{"command": command}]}], name)
        if named and named[-1] == words[-1] and real(words[-1]) == real(old / "scripts" / name):
            return name
    return None


def stop_old_actions(old: Path, stamp: str) -> int:
    settings = HOME / ".claude" / "settings.json"
    if not settings.is_file():
        return 0
    before = read_text(settings)
    try:
        data = json.loads(before)
    except ValueError:
        say("   Claude's settings file could not be read, so it was left exactly as it is; "
            f"the automatic actions for “{old.name}” are still there.")
        diary("existing wiki: Claude's settings file could not be read; the old wiki's actions were left", old)
        return 0
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return 0
    safety = load_safety()
    removed = []
    for event in list(hooks.keys()):
        groups = hooks[event]
        if not isinstance(groups, list):
            continue
        kept_groups = []
        for g in groups:
            if not isinstance(g, dict) or not isinstance(g.get("hooks"), list):
                kept_groups.append(g)
                continue
            kept = []
            for h in g["hooks"]:
                name = is_own_action(str(h.get("command", "")), old, safety) if isinstance(h, dict) else None
                if name:
                    removed.append(name)
                else:
                    kept.append(h)
            if kept or not g["hooks"]:
                if len(kept) != len(g["hooks"]):
                    g["hooks"] = kept
                kept_groups.append(g)
        if len(kept_groups) != len(groups):
            hooks[event] = kept_groups
        if not hooks[event] and groups:
            del hooks[event]
    if not removed:
        return 0
    # A name of its own: the updater may share this run's stamp, and its kept
    # copy of the settings is from before the update, not from before this step.
    backup = CONFIG / "backups" / stamp
    backup.mkdir(parents=True, exist_ok=True)
    kept_copy = backup / "settings.json.before-stopping-old-actions"
    if not kept_copy.exists():
        shutil.copy2(settings, kept_copy)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    # Where the settings file is a link, the file it points at is rewritten and
    # the link stays. The new file takes the old one's permissions before a
    # word goes into it: settings can hold private values.
    target = Path(os.path.realpath(settings))
    # Looked at before anything is written, so a file that changed meanwhile
    # leaves no half-made copy behind.
    if read_text(settings) != before:
        say("   Claude's settings changed while Moblee was working, so they were left as they now are.")
        return 0
    tmp = target.with_name(target.name + ".moblee-tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    shutil.copymode(target, tmp)
    json.loads(tmp.read_text(encoding="utf-8"))
    os.replace(tmp, target)
    json.loads(read_text(settings))
    words = {"turn-end-commit.py": "the end-of-reply save", "first-days.py": "the first-week tour",
             "tutor.py": "the tutor's tip"}
    say(f"   stopped Moblee's automatic actions for “{old.name}”: "
        + ", ".join(words[n] for n in removed) + " (Claude's settings were kept first)")
    diary(f"existing wiki: {len(removed)} of the old wiki's own actions taken out of Claude's settings", old)
    return len(removed)


def chatgpt_still_names(old: Path) -> bool:
    codex = Path(os.environ.get("CODEX_HOME") or (HOME / ".codex"))
    text = read_text(codex / "hooks.json")
    return bool(text) and (str(old) in text or real(old) in text)


def jobs_naming(old: Path) -> list:
    names = []
    agents = HOME / "Library" / "LaunchAgents"
    try:
        plists = sorted(agents.glob("com.moblee.*.plist"))
    except OSError:
        return names
    marks = {str(old), real(old)}
    for f in plists:
        text = read_text(f)
        if any(m and m in text for m in marks):
            names.append(f.name[len("com.moblee."):-len(".plist")])
    return names


def adopt(vault: str, assistant: str, stop_old: bool) -> int:
    pack_version = plain_version(PACK)
    p = Path(os.path.expanduser(vault))
    c = check(vault, pack_version)
    if c["status"] != "ready":
        say(SENTENCES.get(c["status"], "That wiki cannot be used.") + " Nothing was changed.")
        emit("history", "fail", why=c["status"])
        return 2
    if c.get("history_arrived"):
        say(COPIED_HISTORY)       # (0.18.1) said, not refused; the app asked first
    p = Path(os.path.abspath(os.path.expanduser(vault)))
    # (F4) Tried again after a run for this same wiki stopped part-way: the
    # updater had already rewritten the record, so the wiki in use before is
    # the one the note kept.
    pend = unfinished_for(p)
    old = (pend.get("old") or None) if pend else recorded()
    old_path = Path(old) if old else None
    different = bool(old) and real(old) != real(p)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")

    try:
        CONFIG.mkdir(parents=True, exist_ok=True)
        with open(DIARY, "a", encoding="utf-8") as fh:
            fh.write("\n")
    except OSError:
        pass
    diary("=== Moblee: an existing wiki taken on ===", p, [old_path] if old_path else [])
    diary(f"wiki version {c['wiki_version']}, this Moblee {pack_version}; assistant: {assistant}; "
          f"another wiki was in use before: {'yes' if different else 'no'}", p)

    say("")
    say("Using the wiki that is already on this Mac.")
    emit("history", "start")
    try:
        stopped = history_step(p)
    except OSError as e:
        stopped = f"The wiki's history could not be started ({e.strerror}). The wiki's pages were not changed."
    if stopped:
        say("   " + stopped)
        diary("existing wiki: STOPPED at the history step: " + stopped, p)
        emit("history", "fail", why="history")
        return 1
    emit("history", "ok")

    note = {"wiki": str(p), "old": old if different else None, "state": "pending", "started": stamp,
            "stop_old": bool(stop_old and different)}
    try:
        write_pending(note)
    except OSError:
        pass

    update = PACK / "scripts" / "update.sh"
    args = ["bash", str(update), str(p), "--assistant", assistant]
    if PROGRESS:
        args.append("--progress")
    sys.stdout.flush()
    # MOBLEE_TAKING_OVER: the updater makes no page or file of the owner's own
    # on this run, since the real one may still be on its way by sync.
    code = subprocess.call(args, env=dict(os.environ, MOBLEE_TAKING_OVER="1"))
    if code != 0:
        now = recorded()
        diary(f"existing wiki: the update stopped (exit {code})", p)
        if now and real(now) == real(p) and different:
            say(f"This Mac now has “{p.name}” on record as its wiki, although the set-up stopped part-way. "
                "Running it again finishes it.")
        return code

    if different and old_path:
        if stop_old:
            n = stop_old_actions(old_path, stamp)
            emit("old-wiki", "actions-stopped", count=n)
            if chatgpt_still_names(old_path):
                say(f"   ChatGPT's list of hooks still names “{old_path.name}”. Moblee does not change that "
                    "list, because ChatGPT trusts each entry by its words. Ask your assistant about it.")
        jobs = jobs_naming(old_path)
        if jobs:
            say(f"   These scheduled jobs on this Mac still name “{old_path.name}”: {', '.join(jobs)}. "
                "Ask your assistant about them.")
            diary(f"existing wiki: {len(jobs)} scheduled job(s) still name the old wiki", old_path)
            emit("old-wiki", "jobs", names=", ".join(jobs))
        if old_path.exists():
            say(f"   “{old_path.name}” is still on this Mac. Moblee never deletes it.")
    try:
        write_pending(dict(note, state="finished",
                           finished=datetime.datetime.now().strftime("%Y%m%d-%H%M%S")))
    except OSError:
        pass
    diary("=== existing wiki taken on ===", p)
    return 0


# ------------------------------------------------------------------ main
# (0.18.0 review) A test stands in its own looks at the process list here.
OWNER_PS = None
OWNER_PROGRAM = None
OWNER_SIGNED = None


def owner_refusal(pretend: bool | None = None) -> str | None:
    """The sentence to stop on when this run was not started by the owner
    (scripts/owner-start.py, the checklist's own check)."""
    try:
        spec = importlib.util.spec_from_file_location("moblee_owner_start", HERE / "owner-start.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except (OSError, ImportError, SyntaxError, AttributeError):
        return "Moblee could not load its own check of who started this."
    return mod.refusal(HOME, OWNER_PS, OWNER_PROGRAM, pretend, OWNER_SIGNED)


def main(argv=None) -> int:
    global PROGRESS
    ap = argparse.ArgumentParser(prog="existing-wiki.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    f = sub.add_parser("find")
    f.add_argument("--except", dest="except_path")
    f.add_argument("--json", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("--vault", required=True)
    c.add_argument("--pack-version", default=None)
    c.add_argument("--json", action="store_true")
    a = sub.add_parser("adopt")
    a.add_argument("--vault", required=True)
    a.add_argument("--assistant", required=True, choices=("claude", "chatgpt", "both"))
    a.add_argument("--stop-old-actions", action="store_true")
    a.add_argument("--progress", action="store_true")
    n = sub.add_parser("note-finished")        # for update.sh
    n.add_argument("--vault", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "note-finished" and not unfinished_for(Path(os.path.expanduser(args.vault))):
        # (0.18.1) Every update on a Mac that once took a wiki on comes here,
        # because the note stays for good. Nothing unfinished means nothing to
        # do and nothing to say: who started the update is not looked at, so
        # an update the assistant runs no longer ends with a false "This has
        # to be started by the owner".
        return 0
    if args.cmd in ("adopt", "note-finished"):
        # (0.18.0 review) Taking a wiki on, and finishing that, change the
        # Mac's record and Claude's settings: the owner's act, checked as the
        # checklist checks it. A practice run in a pretend home is let through.
        why = owner_refusal()
        if why:
            say(why + " Nothing was changed.")
            if args.cmd == "adopt":
                PROGRESS = args.progress
                emit("history", "fail", why="not-the-owner")
            return 2
    if args.cmd == "note-finished":
        note_finished(args.vault)
        return 0
    if args.cmd == "find":
        rows = find(args.except_path)
        if args.json:
            print(json.dumps(rows))
        elif not rows:
            print("No Moblee wiki was found on this Mac.")
        else:
            for r in rows:
                extra = " (in use)" if r["current"] else (" (made and never used)" if r["untouched"] else "")
                print(f"{r['path']}: {r['pages']} pages, version {r['wiki_version'] or 'unknown'}{extra}")
        return 0
    if args.cmd == "check":
        result = check(args.vault, args.pack_version or plain_version(PACK))
        if args.json:
            print(json.dumps(result))
        else:
            print(result["status"] + (": " + ", ".join(result["missing"]) if result["missing"] else ""))
        return 0
    if args.cmd == "adopt":
        PROGRESS = args.progress
        return adopt(args.vault, args.assistant, args.stop_old_actions)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
