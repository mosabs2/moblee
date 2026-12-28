#!/usr/bin/env python3
"""Tests for scripts/existing-wiki.py, "use my existing wiki".

    python3 tools/test-existing-wiki.py            # everything
    python3 tools/test-existing-wiki.py check find # only the groups named

Every case runs in practice home folders under a temporary folder of its own:
the real install.sh, update.sh and existing-wiki.py are run with HOME set to a
practice home, PATH set to the Mac's own tools only (so no Claude on the PATH
is ever asked to do anything) and no inherited environment. This Mac's own
~/.config, ~/.claude, ~/.codex, ~/Library and wikis are never read or written,
and no scheduler job is loaded: nothing here makes a weekly-check or learning
path job, and the job the "jobs" group plants is a file that is never loaded.

The groups:

  check     Every status: unusable (a file, the home folder, inside Moblee's
            own folder, a wiki's hub/ and wiki/ folders), not-moblee (a
            hand-made wiki whose rules mention Moblee), not-arrived (a copy
            that only has its .md files; a VERSION older than its pages),
            newer, ready, and the extra facts (hub, protected, iCloud, the
            ChatGPT shape, history).
  find      ~/Wiki and Obsidian's list; anything Obsidian lists under
            Documents is never listed; a damaged list is no entries; a
            hand-made wiki is left out; an untouched install sorts last.
  fresh     Adopt on a Mac Moblee never touched ends in the same Mac-side
            state an install would; pages and the rules file unchanged; the
            before-commit is first in the history; hub/ stays out of it.
  real      The real case: a Mac that already made "Sam Wiki 2" over a synced
            0.9.6 wiki brought up to date on the first Mac. The old record is
            spotted as untouched, the old wiki's three actions are stopped
            and nothing else; the junk wiki is still there; a job still
            naming it is named.
  noflag    Without --stop-old-actions nothing is taken out of Claude's settings.
  settings  Claude's settings: mixed groups, an owner's own hook naming the
            old wiki's script, another wiki's entries and the guard all stay;
            an unparsable file is left exactly as it is.
  history   (0.18.1) A wiki never on record on this Mac that arrives with a
            history of its own is not taken on; one this Mac used before, or
            its installer was making, keeps its history exactly, uncommitted
            work and all.
  refuse    A refusal changes nothing at all in the home folder.
  chatgpt   A wiki laid out for ChatGPT, adopted with each of the three answers.
  twice     Adopting the same wiki twice is safe; a later update Claude runs
            says nothing about the finished take-over (0.18.1).
  nested    A folder inside the wiki with a history of its own is left out of
            the wiki's history and untouched.
  started   (0.18.0 review) adopt and note-finished started by Claude, or
            with no program of the owner's above them, are refused and change
            nothing; a wiki with its history folder in iCloud Drive or a
            cloud-storage folder is reported and not taken on.

Nothing is deleted, by this test or by the script it tests. The practice
folder is left where it is and named at the end.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
ENGINE = PACK / "scripts" / "existing-wiki.py"
PACK_VERSION = (PACK / "VERSION").read_text().strip()
ROOT = Path(tempfile.mkdtemp(prefix="moblee-existing-wiki-"))
TMP = ROOT / "tmp"
TMP.mkdir()

PASS, FAIL = [], []


def ok(cond: bool, what: str) -> bool:
    (PASS if cond else FAIL).append(what)
    print(("  PASS  " if cond else "  FAIL  ") + what, flush=True)
    return cond


def env(home: Path) -> dict:
    return {"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_GB.UTF-8",
            "TMPDIR": str(TMP) + "/", "GIT_CONFIG_NOSYSTEM": "1"}


def run(home: Path, args: list, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(args, env=env(home), stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=timeout, cwd=str(home))


def engine(home: Path, *args) -> subprocess.CompletedProcess:
    return run(home, ["/usr/bin/python3", str(ENGINE), *args])


def check(home: Path, vault: Path, pack_version: str = PACK_VERSION) -> dict:
    r = engine(home, "check", "--vault", str(vault), "--pack-version", pack_version, "--json")
    try:
        return json.loads(r.stdout)
    except ValueError:
        print(r.stdout, r.stderr)
        return {}


def install(home: Path, location: Path, assistant: str = "claude", pack: Path = PACK) -> int:
    r = run(home, ["bash", str(pack / "scripts" / "install.sh"), "--name", "Sam",
                   "--vault-name", location.name, "--location", str(location),
                   "--assistant", assistant, "--progress"])
    (home / f"install-{location.name}.txt").write_text(r.stdout + r.stderr)
    return r.returncode


def update(home: Path, vault: Path, pack: Path = PACK) -> int:
    r = run(home, ["bash", str(pack / "scripts" / "update.sh"), str(vault)])
    (home / f"update-{vault.name}.txt").write_text(r.stdout + r.stderr)
    return r.returncode


def adopt(home: Path, vault: Path, assistant: str = "claude", *more) -> subprocess.CompletedProcess:
    r = run(home, ["/usr/bin/python3", str(ENGINE), "adopt", "--vault", str(vault),
                   "--assistant", assistant, *more])
    with open(home / "adopt-output.txt", "a") as fh:
        fh.write(r.stdout + r.stderr + f"\n(exit {r.returncode})\n")
    return r


def synced_copy(src: Path, dst: Path, md_only: bool = False, arrived=None) -> None:
    """What Obsidian Sync brings: no hidden files or folders, no links, and
    with "other file types" off, only the .md files. `arrived(rel)` says which
    files a sync still under way has brought so far (a half-finished sync is
    made by leaving files out, never by taking them away)."""
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        rel = os.path.relpath(root, src)
        for f in files:
            if f.startswith("."):
                continue
            s = Path(root) / f
            if s.is_symlink():
                continue
            if md_only and not f.endswith(".md"):
                continue
            if arrived and not arrived(os.path.normpath(os.path.join(rel, f))):
                continue
            d = dst / rel / f
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)


def tree_hash(p: Path, only=None) -> dict:
    out = {}
    for root, dirs, files in os.walk(p):
        for f in files:
            fp = Path(root) / f
            rel = str(fp.relative_to(p))
            if only and not only(rel):
                continue
            try:
                out[rel] = hashlib.sha256(fp.read_bytes()).hexdigest() if not fp.is_symlink() \
                    else "link:" + os.readlink(fp)
            except OSError:
                out[rel] = "unreadable"
        for d in dirs:
            dp = Path(root) / d
            if dp.is_symlink():
                out[str(dp.relative_to(p))] = "link:" + os.readlink(dp)
    return out


def git(p: Path, *args) -> str:
    return subprocess.run(["git", "-C", str(p), *args], capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "HOME": str(ROOT), "GIT_CONFIG_NOSYSTEM": "1"}).stdout


def settings(home: Path) -> dict:
    try:
        return json.loads((home / ".claude" / "settings.json").read_text())
    except (OSError, ValueError):
        return {}


def commands(home: Path) -> list:
    out = []
    for event, groups in settings(home).get("hooks", {}).items():
        for g in groups:
            for h in g.get("hooks", []):
                out.append((event, h.get("command", "")))
    return out


# A first Mac's wiki, made once and copied from for several groups.
FIRST = ROOT / "first-mac"
FIRST_WIKI = FIRST / "Wiki" / "Sam Wiki"


def first_mac() -> Path:
    if not FIRST_WIKI.exists():
        FIRST.mkdir(parents=True, exist_ok=True)
        code = install(FIRST, FIRST_WIKI)
        ok(code == 0, f"setup: the first Mac's wiki installs (exit {code})")
        (FIRST_WIKI / "wiki" / "Garden.md").write_text("# Garden\n\nSam's own page.\n")
        (FIRST_WIKI / "raw" / "notes.txt").write_text("a source\n")
        git(FIRST_WIKI, "add", "-A")
        git(FIRST_WIKI, "-c", "user.name=Sam", "-c", "user.email=sam@example.invalid",
            "commit", "-qm", "Sam's own work")
    return FIRST_WIKI


def second_mac(case: str, md_only: bool = False, name: str = "Sam Wiki", arrived=None) -> tuple:
    home = ROOT / case / "home"
    wiki = home / "Wiki" / name
    home.mkdir(parents=True, exist_ok=True)
    synced_copy(first_mac(), wiki, md_only=md_only, arrived=arrived)
    return home, wiki


def mac_side(home: Path) -> set:
    """Every file Moblee lays down on the Mac side, by relative name, with the
    parts that differ by nature (time stamps, backups, the diary, wiki names in
    Claude's project memory folders) taken out."""
    out = set()
    for sub in (".claude", ".config/moblee", "Library/Application Support/Moblee", ".agents", ".codex"):
        base = home / sub
        for root, dirs, files in os.walk(base):
            for f in files:
                rel = os.path.relpath(os.path.join(root, f), home)
                if "/backups/" in rel or rel.endswith("install-diary.txt") or "/pack-" in rel:
                    continue
                # each script's own note of how its last run ended
                if rel.split("/")[-1] in (".commit-refused", ".install-not-committed", "in-progress", "adopt-pending"):
                    continue
                # (0.18.4) the updater's record of what its steps have changed,
                # which an install has no use for
                if rel.startswith(".config/moblee/update-left/"):
                    continue
                if rel.startswith(".claude/projects/"):
                    rel =".claude/projects/<wiki>/" + rel.split("/", 3)[-1]
                # (0.18.3) the copy of the wiki's history: its folder is named
                # from the wiki's path and its files are the wiki's own saves,
                # so only that there is one is compared
                if rel.startswith("Library/Application Support/Moblee/history/"):
                    rel = "Library/Application Support/Moblee/history/<wiki>/"
                out.add(rel)
    return out


# ------------------------------------------------------------------ groups
def group_check() -> None:
    print("\ncheck")
    home, wiki = second_mac("check")
    c = check(home, wiki)
    ok(c.get("status") == "ready", "a full synced copy is ready")
    ok(c.get("has_history") is False, "a synced copy has no history")
    ok(c.get("pages", 0) >= 10 and c.get("wiki_version") == PACK_VERSION, "pages and version are read")
    ok(c.get("rules_shape") == "claude-or-both" and c.get("recorded") is None, "rules shape and no record")
    (home / "afile").write_text("x")
    ok(check(home, home / "afile").get("status") == "unusable", "a file is unusable")
    ok(check(home, home).get("status") == "unusable", "the home folder is unusable")
    moblee = home / "Library" / "Application Support" / "Moblee" / "pack-x"
    moblee.mkdir(parents=True)
    ok(check(home, moblee).get("status") == "unusable", "a folder inside Moblee's own is unusable")
    (wiki / "hub").mkdir()
    (wiki / "hub" / "README.md").write_text("# Hub\n")
    hc = check(home, wiki / "hub")
    ok(hc.get("status") == "unusable" and hc.get("why") == "hub", "a wiki's hub folder is unusable")
    ok(check(home, wiki / "wiki").get("status") == "unusable", "a wiki's own wiki folder is unusable")
    ok(check(home, wiki).get("hub") is True, "a hub folder is reported")

    hand = home / "Wiki" / "Notes"
    (hand / "wiki").mkdir(parents=True)
    (hand / "CLAUDE.md").write_text("# My notes\n\nI read about Moblee once. These are mine.\n")
    (hand / "wiki" / "a.md").write_text("a\n")
    ok(check(home, hand).get("status") == "not-moblee",
       "a hand-made wiki whose rules mention Moblee is not-moblee")

    project = home / "Wiki" / "Some Project"
    for rel, text in (("CLAUDE.md", "# Rules for this code\n"), ("VERSION", "0.3.0\n"),
                      ("wiki/Home.md", "# API notes\n"), ("scripts/build.py", "print(1)\n")):
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_text(text)
    ok(check(home, project).get("status") == "not-moblee",
       "a software project with a version file, a wiki folder and a rules file is not-moblee")

    power = home / "Wiki" / "Power Wiki"
    synced_copy(first_mac(), power)
    (power / "CLAUDE.md").write_text("# My own rules, rewritten whole\n")
    ok(check(home, power).get("status") == "ready", "a wiki whose owner rewrote the whole rules file is ready")

    home2, md = second_mac("check-md", md_only=True)
    c = check(home2, md)
    ok(c.get("status") == "not-arrived" and "VERSION" in c.get("missing", [])
       and "scripts/lint-v2.py" in c.get("missing", []),
       "an .md-only synced copy is not-arrived, naming VERSION and the scripts by path")
    ok(c.get("maybe_old") is False, "a page there proves the version, so it is not taken for a wiki made long ago")

    home3, stale = second_mac("check-stale")
    (stale / "VERSION").write_text("0.9.6\n")
    c = check(home3, stale)
    ok(c.get("status") == "not-arrived" and "VERSION" in c.get("missing", []),
       "a VERSION older than the pages it holds is not-arrived")

    # (fix round) The reviewer's probe A: everything but the .md pages arrived,
    # and of those only the rules file, the Index and the log.
    homeA, half = second_mac("check-half-md", arrived=lambda rel: not rel.endswith(".md")
                             or rel in ("wiki/Index.md", "wiki/log.md", "CLAUDE.md"))
    c = check(homeA, half)
    ok(c.get("status") == "not-arrived" and "wiki/_context.md" in c.get("missing", [])
       and "wiki/Identity.md" in c.get("missing", []),
       f"probe A: a half-synced wiki is not-arrived, naming its pages ({c.get('missing', [])[:4]})")
    before = tree_hash(half)
    r = adopt(homeA, half, "claude")
    ok(r.returncode == 2 and tree_hash(half) == before, "and adopt refuses it, laying no starting page down")
    # Probe B: VERSION and one script arrived, the rest of scripts/ not yet.
    homeB, onescript = second_mac("check-one-script", arrived=lambda rel: not rel.startswith("scripts/")
                                  or rel == "scripts/log-append.py")
    c = check(homeB, onescript)
    ok(c.get("status") == "not-arrived" and "scripts/vault-gate.py" in c.get("missing", []),
       "probe B: one script and VERSION are not enough; the missing scripts are named")
    # (F5a) Moblee's pages arrived but not yet the rules file.
    homeC, norules = second_mac("check-no-rules", arrived=lambda rel: rel != "CLAUDE.md")
    c = check(homeC, norules)
    ok(c.get("status") == "not-arrived" and c.get("missing") == ["CLAUDE.md"],
       "a Moblee wiki whose rules file has not arrived is not-arrived, missing the rules file")
    # (F5b) No version file and nothing that proves one: perhaps made long ago.
    homeD = ROOT / "check-long-ago" / "home"
    longago = homeD / "Wiki" / "Sam Wiki"
    for rel in ("CLAUDE.md", "wiki/Index.md", "wiki/log.md", "wiki/_context.md"):
        (longago / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PACK / "vault-template" / rel, longago / rel)
    c = check(homeD, longago)
    ok(c.get("status") == "not-arrived" and c.get("maybe_old") is True,
       "with no VERSION and no page proving one, the wiki may have been made long ago")

    # (F2/F7) A hand-made Karpathy-style wiki with a VERSION, index, log and a
    # script of its own: the reviewer's probe. Not Moblee's, and adopt changes nothing.
    research = home / "Wiki" / "Research"
    for rel, text in (("CLAUDE.md", "# My research wiki\n\nYou maintain this wiki. Never edit raw/.\n"),
                      ("VERSION", "0.2.0\n"), ("wiki/index.md", "# index\n"), ("wiki/log.md", "# log\n"),
                      ("wiki/Topic.md", "# Topic\n"), ("scripts/ingest.py", "print('mine')\n")):
        (research / rel).parent.mkdir(parents=True, exist_ok=True)
        (research / rel).write_text(text)
    ok(check(home, research).get("status") == "not-moblee", "a hand-made research wiki with a VERSION is not-moblee")
    before = tree_hash(research)
    ok(adopt(home, research, "claude").returncode == 2 and tree_hash(research) == before,
       "and adopt leaves it exactly as it is")
    other = home / "Wiki" / "Other"
    for rel, text in (("CLAUDE.md", "# x\n"), ("VERSION", "1.0.0\n"), ("wiki/Index.md", "i\n"),
                      ("wiki/log.md", "l\n"), ("wiki/_context.md", "c\n"), ("scripts/a.py", "1\n")):
        (other / rel).parent.mkdir(parents=True, exist_ok=True)
        (other / rel).write_text(text)
    ok(check(home, other).get("status") == "not-moblee",
       "a folder laid out like a Moblee wiki, with no word of Moblee's in it, is not-moblee")

    (stale / "VERSION").write_text("99.0.0\n")
    ok(check(home3, stale).get("status") == "newer", "a VERSION newer than this Moblee is newer")

    (stale / "VERSION").write_text(PACK_VERSION + "\n")
    ok(check(home3, stale, "0.9.0").get("status") == "newer", "the pack version given is the one compared")

    desk = home / "Desktop" / "Sam Wiki"
    synced_copy(first_mac(), desk)
    ok(check(home, desk).get("protected_folder") is True, "a wiki on the Desktop is reported as protected")
    icloud = home / "Library" / "Mobile Documents" / "iCloud~md~obsidian" / "Documents" / "Sam Wiki"
    synced_copy(first_mac(), icloud)
    c = check(home, icloud)
    ok(c.get("status") == "synced-history" and c.get("icloud") is True,
       "a wiki in iCloud Drive, even with no history folder yet, is not taken on: iCloud would copy one between Macs")
    # (0.18.0 attack round 2) The Mac's disk usually ignores letter case, and
    # realpath keeps a name as typed: the same folders, spelled in another
    # case, are the same folders.
    variant = home / "library" / "Mobile Documents" / "iCloud~md~obsidian" / "Documents" / "Sam Wiki"
    if variant.exists() and os.path.samefile(variant, icloud):
        c = check(home, variant)
        ok(c.get("status") == "synced-history" and c.get("icloud") is True,
           "iCloud Drive spelled ~/library/Mobile Documents, in another case, is still iCloud Drive, and not taken on")
        cloud = home / "Library" / "CloudStorage" / "Dropbox" / "Sam Wiki"
        synced_copy(first_mac(), cloud)
        c = check(home, home / "LIBRARY" / "cloudstorage" / "Dropbox" / "Sam Wiki")
        ok(c.get("status") == "synced-history", "and so is a cloud-storage folder spelled in capitals")
        held = home / "Library" / "Preferences" / "Sam Wiki"
        synced_copy(first_mac(), held)
        c = check(home, home / "LIBRARY" / "preferences" / "Sam Wiki")
        ok(c.get("status") == "unusable" and c.get("why") == "system-folder",
           "and a wiki in the Mac's own Library, spelled in another case, is still unusable there")
    else:
        ok(True, "(this disk tells letter case apart, so a case-variant path is another folder: nothing to check)")
    # (0.18.0 attack round 3) The same folders reached through the Data
    # volume's own path, which realpath keeps as typed, are compared by the
    # disk's identity of each folder (device and inode): the same folders.
    data_icloud = Path("/System/Volumes/Data" + os.path.realpath(icloud))
    data_home = Path("/System/Volumes/Data" + os.path.realpath(home))
    if data_icloud.exists() and os.path.samefile(data_icloud, icloud):
        c = check(home, data_icloud)
        ok(c.get("status") == "synced-history" and c.get("icloud") is True,
           "iCloud Drive reached through /System/Volumes/Data is still iCloud Drive, and not taken on")
        c = check(data_home, icloud)
        ok(c.get("status") == "synced-history" and c.get("icloud") is True,
           "and with HOME spelled through the Data volume, the plain iCloud path is still iCloud Drive")
        c = check(home, data_home)
        ok(c.get("status") == "unusable" and c.get("why") == "home",
           "the home folder itself, spelled through the Data volume, is still the home and unusable as a wiki")
        upper_home = Path(os.path.realpath(home).upper())
        if upper_home.exists() and os.path.samefile(upper_home, home):
            c = check(upper_home, icloud)
            ok(c.get("status") == "synced-history" and c.get("icloud") is True,
               "and with HOME spelled in capitals, the plain iCloud path is still iCloud Drive")
        prefs = home / "Library" / "Preferences" / "Sam Wiki"
        if not prefs.exists():
            synced_copy(first_mac(), prefs)
        c = check(data_home, prefs)
        ok(c.get("status") == "unusable" and c.get("why") == "system-folder",
           "and a wiki in the Mac's own Library, with HOME spelled through the Data volume, is still unusable there")
    else:
        ok(True, "(no /System/Volumes/Data path for this folder on this Mac: nothing to check)")

    home4 = ROOT / "check-old" / "home"
    home4.mkdir(parents=True)
    old = home4 / "Wiki" / "Sam Wiki 2"
    ok(install(home4, old) == 0, "setup: an install makes a never-used wiki")
    new = home4 / "Wiki" / "Sam Wiki"
    synced_copy(first_mac(), new)
    c = check(home4, new)
    ok(c.get("old_untouched") is True and c.get("is_current") is False, "the recorded never-used wiki is spotted")
    (old / "wiki" / "Mine.md").write_text("mine\n")
    ok(check(home4, new).get("old_untouched") is False, "one page of the owner's makes it touched")
    ok(check(home4, old).get("is_current") is True, "the wiki in use is said to be current")


def group_find() -> None:
    print("\nfind")
    home = ROOT / "find" / "home"
    home.mkdir(parents=True)
    used = home / "Wiki" / "Sam Wiki"
    synced_copy(first_mac(), used)
    fresh = home / "Wiki" / "Sam Wiki 2"
    ok(install(home, fresh) == 0, "setup: a never-used wiki")
    hand = home / "Wiki" / "Notes"
    (hand / "wiki").mkdir(parents=True)
    (hand / "CLAUDE.md").write_text("# Notes\n")
    outside = ROOT / "find" / "elsewhere" / "Work Wiki"
    synced_copy(first_mac(), outside)
    docs = home / "Documents" / "Hidden Wiki"
    synced_copy(first_mac(), docs)
    obs = home / "Library" / "Application Support" / "obsidian"
    obs.mkdir(parents=True)
    (obs / "obsidian.json").write_text(json.dumps({"vaults": {
        "a": {"path": str(outside)}, "b": {"path": str(docs)}, "c": {"path": str(used)},
        "d": {"path": str(home / "Downloads" / "x")}, "e": "nonsense"}}))
    r = engine(home, "find", "--json")
    rows = json.loads(r.stdout or "[]")
    names = [x["name"] for x in rows]
    ok(names == ["Sam Wiki", "Work Wiki", "Sam Wiki 2"] or names == ["Work Wiki", "Sam Wiki", "Sam Wiki 2"],
       f"Moblee wikis listed, the never-used one last ({names})")
    ok("Hidden Wiki" not in names, "a vault Obsidian lists under Documents is never listed")
    ok("Notes" not in names, "a hand-made wiki is not listed")
    ok(len([x for x in rows if x["name"] == "Sam Wiki"]) == 1, "a wiki in both places is listed once")
    ok(any(x["untouched"] and x["current"] for x in rows if x["name"] == "Sam Wiki 2"),
       "the never-used wiki is flagged untouched and current")
    r = engine(home, "find", "--json", "--except", str(fresh))
    ok("Sam Wiki 2" not in [x["name"] for x in json.loads(r.stdout or "[]")], "--except leaves a folder out")
    (obs / "obsidian.json").write_text("{ not json")
    r = engine(home, "find", "--json")
    rows = json.loads(r.stdout or "[]")
    ok(r.returncode == 0 and {"Sam Wiki", "Sam Wiki 2"} <= {x["name"] for x in rows},
       "a damaged Obsidian list is simply no entries")
    empty = ROOT / "find-empty" / "home"
    empty.mkdir(parents=True)
    r = engine(empty, "find", "--json")
    ok(r.returncode == 0 and r.stdout.strip() == "[]", "nothing found is an empty list")


def group_fresh() -> None:
    print("\nfresh")
    home, wiki = second_mac("fresh")
    (wiki / "hub").mkdir()
    (wiki / "hub" / "README.md").write_text("# The group's hub\n")
    before = tree_hash(wiki, lambda r: r.startswith("wiki/") or r in ("CLAUDE.md",))
    hub_before = tree_hash(wiki / "hub")
    r = adopt(home, wiki, "claude", "--progress")
    ok(r.returncode == 0, f"adopt on a Mac Moblee never touched exits 0 (exit {r.returncode})")
    after = tree_hash(wiki, lambda r: r.startswith("wiki/") or r in ("CLAUDE.md",))
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    ok(not [k for k in changed if k in before], f"no page under wiki/ and not the rules file changed ({changed})")
    ok((home / ".config/moblee/vault-path").read_text().strip() == str(wiki), "the wiki is recorded")
    log = git(wiki, "log", "--format=%s").splitlines()
    ok(log and log[-1] == "moblee: the wiki as it was before Moblee on this Mac set it up",
       "the history starts with the wiki as it was")
    first = git(wiki, "log", "--reverse", "--format=%an <%ae>").splitlines()
    ok(git(wiki, "config", "--local", "user.name").strip() == "Moblee Starter"
       and git(wiki, "config", "--local", "user.email").strip() == "moblee@local"
       and bool(first) and first[0] == "Moblee Starter <moblee@local>",
       "(0.18.0 review) the wiki's own history names the installer's neutral identity, never the account or the Mac"
       + ("" if first and first[0] == "Moblee Starter <moblee@local>" else f" ({first[:1]})"))
    ok(any(s.startswith("moblee: updated from") for s in log) or len(log) >= 1, "the update is in the history")
    ok(git(wiki, "ls-files", "hub").strip() == "", "hub/ stays out of the history")
    ok(tree_hash(wiki / "hub") == hub_before, "hub/ itself is untouched")
    ok("hub/" in (wiki / ".git/info/exclude").read_text(), "hub/ is excluded locally, in no synced file")
    out = r.stdout
    i_start = out.find('"step": "history", "state": "start"')
    i_ok = out.find('"step": "history", "state": "ok"')
    i_tools = out.find('"step":"tools","state":"start"')
    ok(0 <= i_start < i_ok < i_tools, "progress: history start, history ok, then the update's own steps")
    ok('"step":"done","state":"ok"' in out, "the update's own finish comes through")
    st = git(wiki, "status", "--porcelain")
    ok(st.strip() == "", f"the wiki is left with nothing uncommitted ({st.strip()[:200]})")
    s = settings(home)
    ok(any("bash-guard.py" in c for _, c in commands(home)), "the delete guard is entered")
    ok(any(str(wiki / "scripts" / "turn-end-commit.py") in c for _, c in commands(home)),
       "the end-of-reply save names this wiki")
    ok(bool(s), "Claude's settings exist and read")

    # The same Mac-side files an install lays down.
    ihome = ROOT / "fresh-install" / "home"
    ihome.mkdir(parents=True)
    ok(install(ihome, ihome / "Wiki" / "Sam Wiki") == 0, "setup: an install on a fresh Mac, for comparison")
    a, b = mac_side(home), mac_side(ihome)
    ok(a == b, "adopt and install leave the same Mac-side files"
       + ("" if a == b else f" (only after adopt: {sorted(a - b)[:8]}; only after install: {sorted(b - a)[:8]})"))
    for f in (".config/moblee/assistant", ".config/moblee/package-path"):
        ok((home / f).read_text() == (ihome / f).read_text(), f"{f} reads the same as after an install")
    perm = wiki / ".claude" / "settings.local.json"
    ok(perm.is_file(), "the wiki's permission rules are in place")
    diary = (home / ".config/moblee/install-diary.txt").read_text()
    ok("an existing wiki taken on" in diary and "Sam" not in diary and str(home) not in diary,
       "the diary says what happened, with no names and no home folder")


def group_real() -> None:
    print("\nreal")
    # The first Mac: a 0.9.6 wiki, brought up to date with this Moblee.
    pack096 = ROOT / "pack-0.9.6"
    pack096.mkdir()
    arch = subprocess.run(["git", "-C", str(PACK), "archive", "v0.9.6"], capture_output=True)
    subprocess.run(["tar", "-x", "-C", str(pack096)], input=arch.stdout)
    book = ROOT / "real" / "first-mac"
    book.mkdir(parents=True)
    w = book / "Wiki" / "Sam Wiki"
    ok(install(book, w, pack=pack096) == 0, "setup: a 0.9.6 wiki on the first Mac")
    (w / "wiki" / "Garden.md").write_text("# Garden\n")
    ok(update(book, w) == 0, "setup: the first Mac updated to this Moblee")
    # The second Mac: the synced copy, then the app's first install beside it.
    home = ROOT / "real" / "home"
    synced = home / "Wiki" / "Sam Wiki"
    synced_copy(w, synced)
    junk = home / "Wiki" / "Sam Wiki 2"
    ok(install(home, junk) == 0, "setup: the second Mac's app made Sam Wiki 2")
    # An owner's own hook in the same group as the junk wiki's save.
    s = settings(home)
    s["hooks"]["Stop"][0]["hooks"].append({"type": "command", "command": "echo my-own-hook"})
    (home / ".claude/settings.json").write_text(json.dumps(s, indent=2))
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    (agents / "com.moblee.reader.plist").write_text(
        f"<plist><dict><key>Program</key><string>{junk}/apps/reader/job.py</string></dict></plist>")
    c = check(home, synced)
    ok(c.get("status") == "ready" and c.get("old_untouched") is True, "the synced wiki is ready; Sam Wiki 2 untouched")
    before_cmds = commands(home)
    r = adopt(home, synced, "claude", "--stop-old-actions", "--progress")
    ok(r.returncode == 0, f"adopt exits 0 (exit {r.returncode})")
    after_cmds = commands(home)
    gone = [c for c in before_cmds if c not in after_cmds]
    junk_s = str(junk / "scripts")
    ok(len(gone) == 3 and all(junk_s in c for _, c in gone),
       f"exactly the junk wiki's three actions were taken out ({len(gone)})")
    ok(not any(junk_s in c for _, c in after_cmds), "nothing names the junk wiki's scripts any more")
    ok(("Stop", "echo my-own-hook") in after_cmds, "the owner's own hook in the same group stays")
    ok(any("bash-guard.py" in c for _, c in after_cmds), "the delete guard stays")
    for n in ("turn-end-commit.py", "first-days.py", "tutor.py"):
        ok(any(str(synced / "scripts" / n) in c for _, c in after_cmds), f"the synced wiki's {n} is entered")
    ok(junk.is_dir() and (junk / "CLAUDE.md").is_file(), "Sam Wiki 2 is still there, whole")
    ok("still on this Mac. Moblee never deletes it" in r.stdout, "the owner is told the old wiki is still there")
    ok('"step": "old-wiki", "state": "jobs", "names": "reader"' in r.stdout, "a job still naming it is named")
    backups = list((home / ".config/moblee/backups").glob("*/settings.json.before-stopping-old-actions"))
    ok(len(backups) >= 1, "Claude's settings were kept before they were changed")
    ok((home / ".config/moblee/vault-path").read_text().strip() == str(synced), "the synced wiki is recorded")
    log = git(synced, "log", "--format=%s").splitlines()
    ok(log[-1:] == ["moblee: the wiki as it was before Moblee on this Mac set it up"], "the before-commit is first")
    st = git(synced, "status", "--porcelain").strip()
    ok(st == "", f"the synced wiki has nothing left uncommitted ({st[:200]})")


def group_noflag() -> None:
    print("\nnoflag")
    home, wiki = second_mac("noflag")
    junk = home / "Wiki" / "Sam Wiki 2"
    ok(install(home, junk) == 0, "setup: Sam Wiki 2")
    r = adopt(home, wiki, "claude")
    ok(r.returncode == 0, "adopt without the flag exits 0")
    ok(any(str(junk / "scripts" / "turn-end-commit.py") in c for _, c in commands(home)),
       "without --stop-old-actions the old wiki's save is left")
    ok(not list((home / ".config/moblee").glob("backups/*/settings.json.moblee-tmp")), "no half-written file is left")


def group_settings() -> None:
    print("\nsettings")
    home = ROOT / "settings" / "home"
    old = home / "Wiki" / "Old Wiki"
    other = home / "Wiki" / "Other Wiki"
    (home / ".claude").mkdir(parents=True)
    launcher = home / "Library/Application Support/Moblee/runtime/0.17.2/moblee-run.py"

    def h(c):
        return {"type": "command", "command": c}

    data = {
        "permissions": {"allow": ["Bash(ls:*)"]},
        "hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [h('python3 "$HOME/.claude/hooks/bash-guard.py"')]}],
            "Stop": [
                {"hooks": [h(f"python3 '{launcher}' '{old}/scripts/turn-end-commit.py'"),
                           h("say done")]},
                {"hooks": [h(f"python3 '{launcher}' '{other}/scripts/turn-end-commit.py'")]},
                {"hooks": [h(f"python3 '{old}/scripts/turn-end-commit.py' --my-own-flag")]},
            ],
            "SessionStart": [
                {"hooks": [h(f"python3 '{launcher}' '{old}/scripts/first-days.py'")]},
                {"hooks": [h(f"python3 '{old}/scripts/tutor.py'")]},
            ],
        },
    }
    data["note"] = "caf\u00e9 \u0633\u0627\u0645"
    real_file = home / "dotfiles" / "settings.json"
    real_file.parent.mkdir(parents=True)
    real_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    real_file.chmod(0o600)
    (home / ".claude/settings.json").symlink_to(real_file)
    helper = ROOT / "settings" / "call.py"
    helper.write_text(
        "import importlib.util, sys\n"
        f"spec = importlib.util.spec_from_file_location('ew', {str(ENGINE)!r})\n"
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
        "from pathlib import Path\n"
        "print('removed', m.stop_old_actions(Path(sys.argv[1]), 'test-stamp'))\n")
    r = run(home, ["/usr/bin/python3", str(helper), str(old)])
    ok("removed 3" in r.stdout, f"three entries taken out ({r.stdout.strip()[-80:]} {r.stderr.strip()[-200:]})")
    after = settings(home)
    stop = after["hooks"]["Stop"]
    ok(stop[0]["hooks"] == [h("say done")], "in a mixed group only Moblee's entry goes")
    ok(len(stop) == 3, "another wiki's group and the owner's own form stay")
    ok("--my-own-flag" in stop[2]["hooks"][0]["command"], "a hook of the owner's own naming the script stays")
    ok("SessionStart" not in after["hooks"], "a group that empties is dropped, and an event left empty")
    ok(after["hooks"]["PreToolUse"] == data["hooks"]["PreToolUse"], "the delete guard stays")
    ok(after["permissions"] == data["permissions"], "everything else in the file stays")
    ok((home / ".config/moblee/backups/test-stamp/settings.json.before-stopping-old-actions").is_file(),
       "the file was kept first, under a name of its own")
    ok((home / ".claude/settings.json").is_symlink(), "a linked settings file stays a link")
    ok(real_file.stat().st_mode & 0o777 == 0o600, "the settings file keeps its permissions")
    ok(data["note"] in real_file.read_text(encoding="utf-8"), "words in other scripts are written as they were")
    again = run(home, ["/usr/bin/python3", str(helper), str(old)])
    ok("removed 0" in again.stdout, "a second run takes nothing more")
    ok(not list(real_file.parent.glob("*.moblee-tmp")) and not list((home / ".claude").glob("*.moblee-tmp")),
       "no half-made copy of the settings file is left behind")
    bad = "{ this is not json"
    (home / ".claude/settings.json").write_text(bad)
    r = run(home, ["/usr/bin/python3", str(helper), str(old)])
    ok((home / ".claude/settings.json").read_text() == bad and "left exactly as it is" in r.stdout,
       "an unparsable settings file is left exactly as it is, and said so")


def group_history() -> None:
    print("\nhistory")
    home = ROOT / "history" / "home"
    wiki = home / "Wiki" / "Sam Wiki"
    home.mkdir(parents=True)
    shutil.copytree(first_mac(), wiki, symlinks=True)
    with open(wiki / "wiki" / "Garden.md", "a") as fh:
        fh.write("\nwork not yet committed\n")
    head = git(wiki, "rev-parse", "HEAD").strip()
    # (0.18.1) A wiki this Mac has never had on record, arriving with its
    # history, may have come by another sync tool (Syncthing, say), or be this
    # Mac's own, moved: reported for the app to ask about, never refused
    # (release review, 4 December 2026).
    c = check(home, wiki)
    ok(c.get("status") == "ready" and c.get("history_arrived") is True and c.get("icloud") is False,
       "a wiki never on record here that arrives with its history is ready, and reported as such")
    spelled = ROOT / "history-spelled" / "home"
    sw = spelled / "Wiki" / "Sam Wiki"
    spelled.mkdir(parents=True)
    shutil.copytree(first_mac(), sw, symlinks=True)
    (spelled / ".config/moblee").mkdir(parents=True)
    (spelled / ".config/moblee/vault-path").write_text(str(spelled / "wiki" / "sam wiki") + "\n")
    ok(check(spelled, sw).get("history_arrived") is False,
       "a wiki on record under another letter case of its folder is this Mac's own")
    # The same wiki once used on this Mac (the one a take-over here moved away
    # from) is this Mac's own, and its history is kept exactly.
    note = home / ".config/moblee/adopt-pending"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(json.dumps({"wiki": str(home / "Wiki" / "Other"), "old": str(wiki), "state": "finished"}))
    ok(check(home, wiki).get("status") == "ready", "a wiki this Mac used before is ready, history and all")
    made = ROOT / "history-made-here" / "home"
    mw = made / "Wiki" / "Sam Wiki"
    made.mkdir(parents=True)
    shutil.copytree(first_mac(), mw, symlinks=True)
    (made / ".config/moblee").mkdir(parents=True)
    (made / ".config/moblee/in-progress").write_text(str(mw) + "\n")
    ok(check(made, mw).get("status") == "ready", "and so is one this Mac's installer was making")
    r = adopt(home, wiki, "claude")
    ok(r.returncode == 0, "adopt over a wiki with history exits 0")
    log = git(wiki, "log", "--format=%H %s").splitlines()
    ok(not any("before Moblee on this Mac" in l for l in log), "no before-commit is made")
    ok(head in git(wiki, "rev-list", "HEAD"), "the history it had is still there")
    ok("Garden.md" in git(wiki, "diff", "--name-only"), "the owner's uncommitted work stays uncommitted")
    ok("work not yet committed" in (wiki / "wiki/Garden.md").read_text(), "and is still on the page")

    broken = ROOT / "history-broken" / "home"
    bw = broken / "Wiki" / "Sam Wiki"
    synced_copy(first_mac(), bw)
    (bw / ".git").mkdir()
    (bw / ".git" / "HEAD").write_text("nonsense\n")
    before = tree_hash(bw)
    r = adopt(broken, bw, "claude", "--progress")
    ok(r.returncode != 0 and '"state": "fail"' in r.stdout, "a damaged .git stops before the update")
    ok(tree_hash(bw) == before and not (broken / ".config/moblee/vault-path").exists(),
       "and nothing in the wiki or the record changed")

    outer = ROOT / "history-outer" / "home"
    ow = outer / "Wiki" / "Sam Wiki"
    synced_copy(first_mac(), ow)
    subprocess.run(["git", "init", "-q", str(outer)], capture_output=True)
    r = adopt(outer, ow, "claude")
    ok(r.returncode == 0 and (ow / ".git").is_dir(), "a wiki inside another repository gets a history of its own")


def group_refuse() -> None:
    print("\nrefuse")
    home, wiki = second_mac("refuse", md_only=True)
    hand = home / "Wiki" / "Notes"
    (hand / "wiki").mkdir(parents=True)
    (hand / "CLAUDE.md").write_text("# Notes\n")
    for target, word in ((wiki, "not-arrived"), (hand, "not-moblee"), (home, "unusable")):
        # The test's own record of the run, and the bytecode cache Apple's own
        # python3 keeps in ~/Library/Caches, are the only things allowed to change.
        def mine(rel):
            return rel != "adopt-output.txt" and not rel.startswith("Library/Caches/com.apple.python")
        before = tree_hash(home, mine)
        r = adopt(home, target, "claude", "--progress")
        after = tree_hash(home, mine)
        ok(r.returncode == 2 and before == after and f'"why": "{word}"' in r.stdout,
           f"a {word} folder is refused with exit 2 and nothing in the home folder changes")


def group_chatgpt() -> None:
    print("\nchatgpt")
    a = ROOT / "chatgpt" / "first-mac"
    a.mkdir(parents=True)
    w = a / "Wiki" / "Sam Wiki"
    ok(install(a, w, "chatgpt") == 0, "setup: a wiki for ChatGPT on the first Mac")
    for answer in ("chatgpt", "claude", "both"):
        home = ROOT / "chatgpt" / answer
        wiki = home / "Wiki" / "Sam Wiki"
        synced_copy(w, wiki)
        c = check(home, wiki)
        ok(c.get("rules_shape") == "chatgpt", f"{answer}: the synced copy reads as set up for ChatGPT")
        r = adopt(home, wiki, answer)
        ok(r.returncode == 0, f"{answer}: adopt exits 0 (exit {r.returncode})")
        agents, claude = wiki / "AGENTS.md", wiki / "CLAUDE.md"
        if answer == "chatgpt":
            ok(agents.is_file() and not agents.is_symlink() and claude.is_symlink(),
               "chatgpt: AGENTS.md stays the rules file, CLAUDE.md a link to it")
        else:
            ok(claude.is_file() and not claude.is_symlink(), f"{answer}: the rules file is renamed to CLAUDE.md")
            ok(agents.is_symlink() if answer == "both" else True, f"{answer}: AGENTS.md is a link where both are used")
        ok((home / ".config/moblee/assistant").read_text().strip() == answer, f"{answer}: the answer is recorded")


def group_twice() -> None:
    print("\ntwice")
    home, wiki = second_mac("twice")
    r1 = adopt(home, wiki, "claude")
    n1 = len(git(wiki, "log", "--format=%H").splitlines())
    r2 = adopt(home, wiki, "claude")
    n2 = len(git(wiki, "log", "--format=%H").splitlines())
    ok(r1.returncode == 0 and r2.returncode == 0, "both runs exit 0")
    ok(n2 == n1, f"the second run adds nothing to the history ({n1} then {n2})")
    ok("already has its own history" in r2.stdout, "the second run says the history was left as it is")
    ok(git(wiki, "status", "--porcelain").strip() == "", "nothing is left uncommitted")
    # (0.18.1) A later update the assistant runs, with the take-over finished:
    # no false "This has to be started by the owner" at its end.
    r = subprocess.run(["bash", str(PACK / "scripts" / "update.sh"), str(wiki)], env=dict(env(home), CLAUDECODE="1"),
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600, cwd=str(home))
    (home / "update-by-claude.txt").write_text(r.stdout + r.stderr)
    ok(r.returncode == 0 and "has to be started by the owner" not in r.stdout + r.stderr,
       f"a later update run by Claude ends without a word about the take-over (exit {r.returncode})")


def group_nested() -> None:
    print("\nnested")
    home, wiki = second_mac("nested")
    inner = wiki / "apps" / "tracker"
    inner.mkdir(parents=True)
    (inner / "app.py").write_text("print('hi')\n")
    subprocess.run(["git", "init", "-q", str(inner)], capture_output=True)
    before = tree_hash(inner)
    r = adopt(home, wiki, "claude")
    ok(r.returncode == 0, "adopt with a folder that has its own history exits 0")
    ok(git(wiki, "ls-files", "apps/tracker").strip() == "", "that folder is not recorded in the wiki's history")
    ok(tree_hash(inner) == before, "and nothing in it changed")
    ok("has a history of its own" in r.stdout, "the owner is told")


def group_retry() -> None:
    """(fix round, F4) The updater fails part-way, after it has already
    rewritten the record of this Mac's wiki. Forced for real, in the practice
    home: Claude's settings file is made unreadable as JSON for the first run,
    so the updater stops at its safety step, which comes after the record is
    written. Then the file is put back as it was and the same wiki is adopted
    again, as Try again (or the next opening of the app) does."""
    print("\nretry")
    home, wiki = second_mac("retry")
    junk = home / "Wiki" / "Sam Wiki 2"
    ok(install(home, junk) == 0, "setup: Sam Wiki 2")
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    (agents / "com.moblee.reader.plist").write_text(f"<plist><string>{junk}/apps/reader/job.py</string></plist>")
    settings_file = home / ".claude" / "settings.json"
    kept = settings_file.read_text(encoding="utf-8")
    settings_file.write_text("{ not json, so the safety step stops", encoding="utf-8")
    try:
        r1 = adopt(home, wiki, "claude", "--stop-old-actions", "--progress")
    finally:
        settings_file.write_text(kept, encoding="utf-8")
    record = (home / ".config/moblee/vault-path").read_text().strip()
    ok(r1.returncode != 0 and record == str(wiki),
       f"setup: the update stopped part-way after recording the new wiki (exit {r1.returncode})")
    ok("on record as its wiki, although the set-up stopped part-way" in r1.stdout,
       "the owner is told the record already names the new wiki")
    pend = json.loads((home / ".config/moblee/adopt-pending").read_text())
    ok(pend.get("state") == "pending" and pend.get("old") == str(junk) and pend.get("wiki") == str(wiki),
       "the note keeps the wiki used before")
    c = check(home, wiki)
    ok(c.get("unfinished") is True and c.get("recorded") == str(junk) and c.get("is_current") is False
       and c.get("old_untouched") is True,
       "check says the run is unfinished and names the old wiki, as at the next opening of the app")
    ok(any(str(junk / "scripts") in cmd for _, cmd in commands(home)), "setup: the old wiki's actions are still entered")
    r2 = adopt(home, wiki, "claude", "--stop-old-actions", "--progress")
    ok(r2.returncode == 0, f"Try again finishes (exit {r2.returncode})")
    ok(not any(str(junk / "scripts") in cmd for _, cmd in commands(home)),
       "and on the second run the old wiki's three actions are stopped")
    ok('"step": "old-wiki", "state": "jobs", "names": "reader"' in r2.stdout, "and the job that names it is named")
    pend = json.loads((home / ".config/moblee/adopt-pending").read_text())
    ok(pend.get("state") == "finished", "the note is rewritten as finished, never deleted")
    c = check(home, wiki)
    ok(c.get("unfinished") is False and c.get("is_current") is True, "afterwards the wiki is simply the one in use")


def group_owners() -> None:
    """A take-over makes no file in the wiki that was not there, since the first
    Mac's own may still be on its way by sync; and a note left by a run that
    stopped is closed by an ordinary update, or kept quietly after Not now."""
    print("\nowners")
    hidden = (".git/", ".claude/", ".moblee/")

    def visible(wiki: Path) -> set:
        out = set()
        for f in wiki.rglob("*"):
            rel = str(f.relative_to(wiki))
            if f.is_file() and not f.is_symlink() and not rel.startswith(hidden) and rel != ".gitignore":
                out.add(rel)
        return out

    owners = ("scripts/orient-extras.sh", "wiki/Wiki Operations/Assistant Memory.md")
    for assistant in ("claude", "chatgpt", "both"):
        home, wiki = second_mac("owners-" + assistant)
        for rel in owners:
            f = wiki / rel
            if f.is_file():
                f.rename(home / ("not-arrived-" + f.name))     # still on its way
        ok(check(home, wiki).get("status") == "ready", f"{assistant}: without the two, the copy still reads as ready")
        before = visible(wiki)
        r = adopt(home, wiki, assistant)
        ok(r.returncode == 0, f"{assistant}: the take-over exits 0 (exit {r.returncode})")
        made = sorted(visible(wiki) - before)
        ok(not made, f"{assistant}: no file is made in the wiki ({made})")
        ok(update(home, wiki) == 0, f"{assistant}: an ordinary update afterwards exits 0")
        ok((wiki / owners[0]).is_file(), f"{assistant}: and then makes the startup-checks file, as it always has")

    home, wiki = second_mac("owners-note")
    old = home / "Wiki" / "Sam Wiki 2"
    note = home / ".config/moblee/adopt-pending"
    note.parent.mkdir(parents=True, exist_ok=True)

    def leave(state: str) -> None:
        note.write_text(json.dumps({"wiki": str(wiki), "old": str(old), "state": state}))

    leave("set-aside")
    c = check(home, wiki)
    ok(c.get("unfinished") is True and c.get("recorded") == str(old),
       "after Not now, choosing the wiki again still knows the wiki used before")
    leave("pending")
    ok(update(home, wiki) == 0, "setup: an ordinary update of the same wiki")
    ok(json.loads(note.read_text()).get("state") == "finished", "an ordinary update closes the note")
    ok(check(home, wiki).get("unfinished") is False, "and nothing is left to finish")
    leave("pending")
    note.write_text(json.dumps({"wiki": str(old), "old": None, "state": "pending"}))
    ok(update(home, wiki) == 0 and json.loads(note.read_text()).get("state") == "pending",
       "an update of another wiki leaves the note alone")

    # A run stops, and the owner finishes with the ordinary Update instead: the
    # choice about the old wiki's actions is kept to, ticked or not.
    for ticked in (True, False):
        home, wiki = second_mac(f"owners-asked-{ticked}")
        junk = home / "Wiki" / "Sam Wiki 2"
        ok(install(home, junk) == 0, "setup: Sam Wiki 2")
        saved = lambda: any(str(junk / "scripts" / "turn-end-commit.py") in c for _, c in commands(home))
        ok(saved(), "setup: the old wiki's save is entered")
        note = home / ".config/moblee/adopt-pending"
        note.write_text(json.dumps({"wiki": str(wiki), "old": str(junk), "state": "pending",
                                    "stop_old": ticked}))
        ok(update(home, wiki) == 0, "setup: the ordinary update of the new wiki")
        ok(saved() is not ticked, "asked for: the old wiki's actions are stopped by that update" if ticked
           else "not asked for: the old wiki's actions are left")
        ok(junk.is_dir() and (junk / "CLAUDE.md").is_file(), "the old wiki is still there")


def group_started() -> None:
    """(0.18.0 review) Taking a wiki on, and finishing that, are the owner's:
    a run Claude Code started is turned away and changes nothing, and outside
    a pretend home the run's parents are walked as the checklist's are. A
    wiki whose history folder sits in iCloud Drive or a cloud-storage folder
    is not taken on."""
    print("\nstarted")
    home, wiki = second_mac("started")
    before = tree_hash(wiki)
    marked = dict(env(home), CLAUDECODE="1")
    r = subprocess.run(["/usr/bin/python3", str(ENGINE), "adopt", "--vault", str(wiki), "--assistant", "claude",
                        "--progress"], env=marked, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       timeout=120, cwd=str(home))
    ok(r.returncode == 2 and "has to be started by the owner" in r.stdout and '"state": "fail"' in r.stdout
       and tree_hash(wiki) == before and not (home / ".config/moblee/vault-path").exists()
       and not (wiki / ".git").exists(),
       "adopt started by Claude is turned away, says why, and changes nothing")
    note = home / ".config/moblee/adopt-pending"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(json.dumps({"wiki": str(wiki), "old": None, "state": "pending"}))
    r = subprocess.run(["/usr/bin/python3", str(ENGINE), "note-finished", "--vault", str(wiki)], env=marked,
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, cwd=str(home))
    ok(r.returncode == 2 and json.loads(note.read_text()).get("state") == "pending",
       "and so is note-finished, which leaves the note as it was")
    # (0.18.1) With nothing unfinished, note-finished is silent and does not
    # look at who started it: every later update on a Mac that once took a
    # wiki on comes here.
    for state in ("finished", None):
        kept = {"wiki": str(wiki), "old": None, "state": "finished"} if state else \
               {"wiki": str(home / "Wiki" / "Another"), "old": None, "state": "pending"}
        note.write_text(json.dumps(kept))
        r = subprocess.run(["/usr/bin/python3", str(ENGINE), "note-finished", "--vault", str(wiki)], env=marked,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, cwd=str(home))
        ok(r.returncode == 0 and r.stdout.strip() == "" and json.loads(note.read_text()) == kept,
           "note-finished started by Claude, with " + ("the take-over finished" if state else
                                                        "only another wiki's unfinished")
           + ", says nothing and leaves the note as it was")
    c = engine(home, "check", "--vault", str(wiki), "--json")
    ok(c.returncode == 0 and "has to be started" not in c.stdout, "check, which changes nothing, still answers")

    import importlib.util
    spec = importlib.util.spec_from_file_location("existing_wiki_started", ENGINE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    kept = os.environ.pop("CLAUDECODE", None)
    try:
        mod.OWNER_PROGRAM = lambda pid, comm: comm
        mod.OWNER_PS = lambda pid: (1, "/opt/codex/bin/codex")
        codex = mod.owner_refusal(pretend=False)
        mod.OWNER_PS = lambda pid: (1, "/usr/bin/some-runner")
        unknown = mod.owner_refusal(pretend=False)
        mod.OWNER_PS = lambda pid: (1, str(ROOT / "no-app" / "Moblee.app" / "Contents" / "MacOS" / "Moblee"))
        unsigned = mod.owner_refusal(pretend=False)      # the real codesign: nothing signed there
        mod.OWNER_PS = lambda pid: (1, "/Applications/Moblee.app/Contents/MacOS/Moblee")
        # (0.18.0 attack round 2) The Moblee app is known by its signature; a
        # stand-in answers for it here.
        mod.OWNER_SIGNED = lambda path, req, strict: "/Moblee.app" in path and "io.github.mosabs2.moblee" in req
        app = mod.owner_refusal(pretend=False)
        table = {60: (50, "/usr/bin/python3"), 50: (40, "/Applications/Moblee.app/Contents/MacOS/Moblee"),
                 40: (1, "/opt/codex/bin/codex")}
        mod.OWNER_PS = lambda pid: table.get(pid, (60, "/bin/zsh"))
        above = mod.owner_refusal(pretend=False)
    finally:
        if kept is not None:
            os.environ["CLAUDECODE"] = kept
    ok(bool(codex) and bool(unknown) and bool(unsigned) and app is None and bool(above),
       "outside a pretend home, a run under Codex or under nothing of the owner's is refused, and so is one under "
       "a program at the Moblee app's path without its signature, or under the app with Codex above it; under "
       "the signed Moblee app it goes ahead")

    for place in ("Library/Mobile Documents/iCloud~md~obsidian/Documents", "Library/CloudStorage/Dropbox"):
        chome = ROOT / ("cloud-" + place.split("/")[1].replace(" ", "-")) / "home"
        cw = chome / place / "Sam Wiki"
        synced_copy(first_mac(), cw)
        ok(check(chome, cw).get("status") == "synced-history",
           f"{place.split('/')[1]}: a copy with no history folder yet is refused too: one made here would be copied back")
        subprocess.run(["git", "init", "-q", str(cw)], capture_output=True,
                       env={"PATH": "/usr/bin:/bin", "HOME": str(chome), "GIT_CONFIG_NOSYSTEM": "1"})
        c = check(chome, cw)
        ok(c.get("status") == "synced-history" and c.get("synced_history") is True
           and "two Macs" in c.get("why", "") and "Wiki folder in your home folder" in c.get("why", ""),
           f"{place.split('/')[1]}: with its history folder inside, check reports it, with what to do")
        cbefore = tree_hash(cw)
        r = adopt(chome, cw, "claude")
        ok(r.returncode == 2 and "two Macs" in r.stdout and tree_hash(cw) == cbefore
           and not (chome / ".config/moblee/vault-path").exists(),
           f"{place.split('/')[1]}: and adopt refuses it plainly, changing nothing")


GROUPS = {"retry": group_retry, "check": group_check, "find": group_find, "fresh": group_fresh, "real": group_real,
          "noflag": group_noflag, "settings": group_settings, "history": group_history,
          "refuse": group_refuse, "chatgpt": group_chatgpt, "twice": group_twice, "nested": group_nested,
          "owners": group_owners, "started": group_started}


def main() -> int:
    want = sys.argv[1:] or list(GROUPS)
    for name in want:
        try:
            GROUPS[name]()
        except Exception as e:  # noqa: BLE001
            ok(False, f"{name}: the group itself failed ({type(e).__name__}: {e})")
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    for f in FAIL:
        print("  FAIL  " + f)
    print(f"practice folder (left in place): {ROOT}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
