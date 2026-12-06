#!/usr/bin/env python3
"""install-runtime.py - put Moblee's automatic code outside the wiki, and check it.

    python3 scripts/install-runtime.py                   # lay down this version's runtime folder
    python3 scripts/install-runtime.py --vault <wiki>    # and point the wiki's git at its hooks
    python3 scripts/install-runtime.py --check           # say whether it is in place and matches
    python3 scripts/install-runtime.py --dry-run         # say what would be done, do nothing

Run from the Moblee folder by the installer, the updater and the safety step.
Safe to run twice.

(0.17.0) Code that runs on its own (the end-of-reply save at the end of every
reply, the first-week tour when a conversation starts, the commit gate at every
commit, and Claude's own additions) used to run from inside the wiki, where
the assistant may change a file without asking. It now runs from

    ~/Library/Application Support/Moblee/runtime/<version>/

    moblee-run.py        the launcher every hook goes through
    manifest.json        the SHA-256 of every file below, written here
    turn-end-commit.py   the end-of-reply save
    first-days.py        the first-week tour
    tutor.py             the tutor's weekly tip
    vault-gate.py        the commit gate
    history-copy.py      (0.18.3) the copy of the wiki's history outside the wiki
    hooks/               git's pre-commit and post-commit hooks
    claude-mods/         Claude's own additions (the band above the prompt)

Before a hook runs, the launcher checks what that hook depends on against
manifest.json: itself, the hook's own script and hooks/. Claude's own
additions are checked by the check-up, on a list of their own, and a change
there stops nothing else. --check here looks at every file on the list, since
laying the folder down again puts all of it back.
The files are written read-only. The folders stay writable, because Claude
writes its own type files into the folder it reads a mod from.

A version's folder is built beside the old one and swapped in whole, so a hook
never finds half a folder. A folder that already matches is left alone. One
that differs (an earlier build of the same version, or one somebody changed)
is moved aside to runtime/.set-aside/, never deleted. Folders of other versions
are left where they are: another wiki on the same Mac, or a job switched on
under that version, may still use them.

With --vault, git in that wiki is pointed at the hooks folder here
(core.hooksPath). The copies the wiki holds in scripts/ are left where they
are, unused by the hooks.

The last line printed is "@@moblee-runtime <folder>", for the scripts that run
this. Exit code 0 when the folder is in place and matches, 1 otherwise.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
MARK = "@@moblee-runtime"

# What goes into the folder: its name there, where it comes from in the pack,
# and whether it is run directly (git runs the hooks; launchd runs the launcher).
FILES = (
    ("moblee-run.py", "scripts/runtime/moblee-run.py", True),
    ("hooks/pre-commit", "scripts/runtime/hooks/pre-commit", True),
    ("hooks/post-commit", "scripts/runtime/hooks/post-commit", True),
    ("turn-end-commit.py", "scripts/turn-end-commit.py", False),
    ("first-days.py", "scripts/first-days.py", False),
    ("tutor.py", "scripts/tutor.py", False),
    ("vault-gate.py", "scripts/vault-gate.py", False),
    # (0.18.3) the copy of the wiki's history outside the wiki, refreshed by
    # the post-commit hook and the end-of-reply save
    ("history-copy.py", "scripts/history-copy.py", False),
)
MODS_FROM = "mods"
MODS_TO = "claude-mods"
SKIP = {"__pycache__", ".DS_Store"}


def say(line: str = "") -> None:
    print(line, flush=True)


def runtime_root() -> Path:
    return Path.home() / "Library" / "Application Support" / "Moblee" / "runtime"


def pack_version(pack: Path = PACK) -> str:
    try:
        v = (pack / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        v = ""
    if not v or "/" in v or v.startswith("."):
        sys.exit("The Moblee folder has no readable VERSION file, so the runtime folder cannot be named.")
    return v


def runtime_dir(version: str) -> Path:
    return runtime_root() / version


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def wanted(pack: Path = PACK) -> dict:
    """{name in the runtime folder: (source file, run directly)}."""
    out = {}
    for name, src, run in FILES:
        p = pack / src
        if not p.is_file():
            sys.exit(f"The Moblee folder is missing {src}, so the runtime folder cannot be made.")
        out[name] = (p, run)
    mods = pack / MODS_FROM
    if mods.is_dir():
        for p in sorted(mods.rglob("*")):
            rel = p.relative_to(mods)
            if any(part in SKIP for part in rel.parts) or not p.is_file():
                continue
            out[f"{MODS_TO}/{rel.as_posix()}"] = (p, False)
    return out


def verify(folder: Path) -> list:
    """Every way in which the folder differs from its own manifest, in plain
    words; an empty list when everything listed is there and matches. The
    same test the launcher makes before it runs anything."""
    try:
        data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        files = data["files"]
        if not isinstance(files, dict) or not files:
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        return ["the list of files (manifest.json) is missing or does not read"]
    problems = []
    for rel, want in sorted(files.items()):
        try:
            if sha256(folder / rel) != want:
                problems.append(f"{rel} has changed")
        except OSError:
            problems.append(f"{rel} is missing")
    return problems


def matches_pack(folder: Path, want: dict) -> bool:
    """Whether the folder is exactly this pack's: the manifest lists exactly
    these files, with these contents, and every file matches it."""
    try:
        files = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if not isinstance(files, dict) or set(files) != set(want):
        return False
    for name, (src, _run) in want.items():
        if files.get(name) != sha256(src):
            return False
    return not verify(folder)


def build(target: Path, want: dict, version: str) -> None:
    target.mkdir(parents=True)
    listed = {}
    for name, (src, run) in sorted(want.items()):
        dst = target / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        os.chmod(dst, 0o555 if run else 0o444)
        listed[name] = sha256(dst)
    manifest = target / "manifest.json"
    manifest.write_text(json.dumps({
        "moblee": version,
        "made": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "files": listed}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(manifest, 0o444)


def lay_down(pack: Path = PACK, dry_run: bool = False) -> tuple:
    """(folder, what was done): same, added or replaced (would-add and
    would-replace in a dry run)."""
    version = pack_version(pack)
    folder = runtime_dir(version)
    want = wanted(pack)
    if folder.is_dir() and matches_pack(folder, want):
        return folder, "same"
    there = folder.exists()
    if dry_run:
        return folder, "would-replace" if there else "would-add"
    root = runtime_root()
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    fresh = root / f".{version}.new-{os.getpid()}"
    if fresh.exists():
        fresh.rename(root / f".{version}.unfinished-{stamp}-{os.getpid()}")
    build(fresh, want, version)
    problems = verify(fresh)
    if problems:
        sys.exit(f"The runtime folder did not check out after it was written ({problems[0]}); "
                 "the one in use was left as it was.")
    if there:
        aside = root / ".set-aside" / f"{version}-{stamp}-{os.getpid()}"
        aside.parent.mkdir(parents=True, exist_ok=True)
        folder.rename(aside)
    fresh.rename(folder)
    return folder, "replaced" if there else "added"


def git(vault: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(vault), *args], capture_output=True, text=True)


def hooks_setting(folder: Path) -> str:
    """The value core.hooksPath is given: written from ~ when the folder is in
    the home folder, which git expands itself, so that a wiki whose history is
    opened on a second Mac with another account name still finds the hooks
    that Mac's own Moblee laid down there."""
    home = str(Path.home())
    hooks = str(folder / "hooks")
    return "~" + hooks[len(home):] if hooks.startswith(home + os.sep) else hooks


def wire_git(vault: Path, folder: Path, dry_run: bool = False) -> str:
    """Point the wiki's git at the hooks here. Returns what was done:
    no-git, same, would-set or set."""
    if not (vault / ".git").is_dir():
        return "no-git"
    want = hooks_setting(folder)
    now = git(vault, "config", "--local", "core.hooksPath").stdout.strip()
    if now == want:
        return "same"
    if dry_run:
        return "would-set"
    r = git(vault, "config", "--local", "core.hooksPath", want)
    if r.returncode != 0:
        sys.exit("git would not take the new place of the commit gate: "
                 + (r.stderr.strip() or "no reason given")[:200])
    return "set"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vault", help="also point this wiki's git at the hooks here")
    ap.add_argument("--check", action="store_true", help="say whether it is in place and matches; change nothing")
    ap.add_argument("--dry-run", action="store_true", help="say what would be done, do nothing")
    ap.add_argument("--pack", help=argparse.SUPPRESS)  # the tests name a pack of their own
    a = ap.parse_args()
    pack = Path(a.pack).resolve() if a.pack else PACK
    version = pack_version(pack)
    folder = runtime_dir(version)
    shown = str(folder).replace(str(Path.home()), "~", 1)

    if a.check:
        if not folder.is_dir():
            say(f"Moblee's runtime folder for {version} is not there ({shown}).")
            say(f"{MARK} {folder}")
            return 1
        problems = verify(folder)
        if problems:
            say(f"Moblee's runtime folder for {version} does not match its list: " + "; ".join(problems[:5]))
            say(f"{MARK} {folder}")
            return 1
        same = matches_pack(folder, wanted(pack))
        say(f"Moblee's runtime folder for {version} is in place and matches its list"
            + ("." if same else ", but it is not this Moblee folder's copy; running this again replaces it."))
        say(f"{MARK} {folder}")
        return 0 if same else 1

    folder, done = lay_down(pack, a.dry_run)
    words = {
        "same": f"Moblee's own code outside the wiki is in place and checks out ({shown})",
        "added": f"Moblee's own code outside the wiki is in place, checked, at {shown}",
        "replaced": f"Moblee's own code outside the wiki was brought up to date at {shown}; "
                    "the earlier copy was set aside, not deleted",
        "would-add": f"would put Moblee's own code outside the wiki, at {shown}",
        "would-replace": f"would bring Moblee's own code outside the wiki up to date, at {shown}",
    }
    say(words[done])
    if a.vault:
        vault = Path(a.vault).expanduser().resolve()
        wired = wire_git(vault, folder, a.dry_run)
        say({"no-git": "the wiki has no history yet, so git was not pointed at the commit gate",
             "same": "git already runs the commit gate from there",
             "would-set": "would point git at the commit gate there",
             "set": "git now runs the commit gate from there, not from the wiki's scripts/hooks"}[wired])
    say(f"{MARK} {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
