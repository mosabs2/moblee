#!/usr/bin/env python3
"""The parts of scripts/update.sh and scripts/install.sh that decide, tried one
at a time against practice wikis.

    python3 tools/update-test/test-pieces.py
    python3 tools/update-test/test-pieces.py --update <file> --install <file>

run.sh beside this file runs the whole updater, and is the proof that counts.
This suite takes named parts out of the two scripts, word for word, and runs
those alone: the version check before anything is changed, what counts as the
owner's own uncommitted work, the closing commit, and what is said about it.
It needs no answers, no network and no whole update, so it can be run while
the scripts are being worked on. The two options read the parts from another
copy of a script, to see how an older one behaves.

  diary     (0.18.4) Each run in the diary says which wiki it was for, without
            giving its name away.
  dashboard (0.18.4) An update stopped while it copies the dashboard leaves the
            owner's own two files in it as they were.
  version   (0.18.4) A wiki on a newer Moblee is left as it is; every other
            version, plain or odd, still goes ahead.
  saving    (0.18.4) A lock in the way, a merge, a history not on a branch, a
            file git cannot take in: the closing commit is not made, and the
            screen, the diary and the app are all told so.
  theirs    (0.18.4) What is the owner's is never staged, so an update killed as
            it closes leaves nothing for the next one to commit as Moblee's.
  for ever  (0.18.4) A folder this history cannot hold, or a file git will not
            take, does not keep the wiki asking for the update for ever: the
            rest is saved, and what is left out is named.
  capitals  (0.18.4) A history that spells scripts/ or the dashboard in other
            capitals still gets the update, and none of the owner's work in it.
  links     (0.18.4) A file that is a link stays one, and one that could be run
            still can; the copy kept is of what a link leads to.
  killed    (0.18.4) An update that is killed, or stops, part-way has already
            noted what its steps had changed. The wiki may be named another way
            the next time. What another Mac's update did is known for Moblee's.
  history   (0.18.4) A copy of the history that is being made at that moment is
            not said to be missing, and one that could not be made says why.
  read back (0.18.4) What an update writes about itself, in the diary and in
            its record, is read by the check-up as it was meant.
  next      (0.18.4) After such a stop, the next update commits what Moblee
            left changed, and still leaves alone what the owner has changed.

Everything is built in a folder of its own in the temporary folder, with HOME
set inside it. Nothing is deleted; the folder is named at the end.
"""
import argparse
import fcntl
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--update", default=str(PACK / "scripts" / "update.sh"))
ap.add_argument("--install", default=str(PACK / "scripts" / "install.sh"))
opts = ap.parse_args()
UPDATE_FILE = Path(opts.update)
UPDATE = UPDATE_FILE.read_text(encoding="utf-8")
INSTALL = Path(opts.install).read_text(encoding="utf-8")
ROOT = Path(tempfile.mkdtemp(prefix="moblee-update-pieces-"))
PACK_VERSION = "0.18.4"
passed, failed = 0, []


def check(what, ok, note=""):
    global passed
    if ok:
        passed += 1
        print(f"  ok    {what}")
    else:
        failed.append(what)
        print(f"  FAIL  {what}" + (f"  [{str(note)[:400]}]" if note else ""))


def part(text, start, end):
    """The script's own lines from `start` up to `end`; `start` may be a list,
    the first one found being used, for a part an older copy opens otherwise."""
    for s in ([start] if isinstance(start, str) else start):
        i = text.find(s)
        if i >= 0:
            j = text.find(end, i + len(s))
            if j < 0:
                break
            return text[i:j]
    raise SystemExit(f"could not find this part of the script: {start!r} to {end!r}")


def newer_part(text, start, end):
    """The same, for a part an older copy of the script does not have at all."""
    return part(text, start, end) if start in text else ""


PLACE = newer_part(UPDATE, "# ----- one name for the wiki, and its mark in the diary", "OLD_VERSION=\"$(cat")
PLACE_IN_INSTALL = newer_part(INSTALL, "# (0.18.4) Which wiki this run is for, in the diary",
                              "# ----- which assistant the wiki is for (v0.9)")
TOP = part(UPDATE, "USTEP=\"\"; USTEP_N=0", "trap on_exit EXIT")
VERSION = part(UPDATE, "OLD_VERSION=\"$(cat \"$VAULT/VERSION\"", "# ----- which assistant the wiki is for (v0.9)")
OWNERS = part(UPDATE, ["# ----- can the wiki's history take a save just now? (0.18.4)",
                       "# (v0.9.1) The closing commit stages four pages"], "keep_copy() {")
CLOSING = part(UPDATE, ["# (0.18.4) Where the history cannot take a save", "if [[ -d \"$VAULT/.git\" ]]; then\n  (\n"],
               "# (0.18.3) The copy of the wiki's history outside the wiki")
SAID = part(UPDATE, "# (v0.9.1) Read the note the subshell may have left", "# (v0.9) An install of this wiki that stopped part-way")
HISTORY = part(UPDATE, "if [[ -f \"$SCRIPT_DIR/history-copy.py\"", "# (v0.9.1) Read the note the subshell")
HISTORY_IN_INSTALL = part(INSTALL, "if [[ -f \"$SCRIPT_DIR/history-copy.py\"", "# (v0.9.1) Read whatever the subshells left")
HELPERS = part(UPDATE, "keep_copy() {", "# ----- 2. tooling ---")
DASHBOARD = part(UPDATE, "if [[ -d \"$PACKAGE_ROOT/dashboard\" ]]; then", "# ----- Claude's own additions (v0.10.0)")
EXTRAS = part(UPDATE, "EXTRAS_ADDED=$EXTRAS_LEFT", "# (0.12.0) A wiki that has chosen memory search")
IN_INSTALL = part(INSTALL, "# ----- an existing Moblee vault at this location is updated",
                  "# ----- safety: refuse to overwrite")

n = 0


def new_home():
    global n
    n += 1
    home = ROOT / f"{n:02d}" / "home"
    (home / ".config" / "moblee").mkdir(parents=True)
    pack = ROOT / f"{n:02d}" / "pack"
    (pack / "scripts").mkdir(parents=True)
    (pack / "VERSION").write_text(PACK_VERSION + "\n")
    (pack / "scripts" / "tool.py").write_text("# Moblee's tool\n")
    if (PACK / "scripts" / "wiki-place.py").exists():
        shutil.copy(PACK / "scripts" / "wiki-place.py", pack / "scripts")
    # where the installer hands over, so that the hand-over can be seen
    (pack / "scripts" / "update.sh").write_text('echo "handed over: $*"\n')
    return home, pack


def git(vault, *args):
    r = subprocess.run(["git", "-C", str(vault), *args], capture_output=True, text=True,
                       env=dict(os.environ, HOME=str(vault.parent / "home")))
    return r.stdout.strip()


def make_wiki(home, version="0.18.3\n"):
    v = home.parent / "wiki"
    (v / "wiki").mkdir(parents=True)
    (v / "scripts").mkdir()
    (v / "wiki" / "Index.md").write_text("# Index\n")
    (v / "wiki" / "Wiki Operations").mkdir()
    (v / "wiki" / "Wiki Operations" / "What Your Wiki Can Do.md").write_text("what an older Moblee can do\n")
    (v / "CLAUDE.md").write_text("# Rules\n")
    (v / ".gitignore").write_text("outputs/\n")
    (v / "scripts" / "tool.py").write_text("# an older tool\n")
    if version is not None:
        (v / "VERSION").write_text(version)
    git(v, "init", "-q", "-b", "main")
    git(v, "config", "user.name", "Test")
    git(v, "config", "user.email", "t@example.com")
    git(v, "add", "-A")
    git(v, "commit", "-qm", "the wiki before the update")
    return v


def bash(home, pack, vault, *parts):
    """The parts, run by the Mac's own bash with the settings update.sh has."""
    head = "\n".join([
        "set -euo pipefail",
        f'PACKAGE_ROOT="{pack}"', f'SCRIPT_DIR="{pack}/scripts"', f'NEW_VERSION="{PACK_VERSION}"',
        f'VAULT="{vault}"', "PROGRESS=1", 'ASSISTANT="claude"', 'ASSISTANT_LABEL="Claude"',
        'INSTR_NAME="CLAUDE.md"', ""])
    f = home / f"part-{time.time_ns()}.sh"
    f.write_text(head + TOP + "\n" + PLACE + "\n" + "\n".join(parts) + "\n", encoding="utf-8")
    # a session of its own, so that a part can kill the whole run and nothing else
    r = subprocess.run(["/bin/bash", str(f)], capture_output=True, text=True, stdin=subprocess.DEVNULL, start_new_session=True,
                       env=dict(os.environ, HOME=str(home)), timeout=120)
    return r.returncode, r.stdout + r.stderr


def diary_of(home):
    f = home / ".config" / "moblee" / "install-diary.txt"
    return f.read_text() if f.exists() else ""


# ------------------------------------------------------------------ diary
def marks(home):
    """Each run's heading in the diary with the mark on the line below it."""
    lines = [l.split("  ", 1)[-1] for l in diary_of(home).splitlines()]
    return [(l, (re.fullmatch(r"wiki: ([0-9a-f]{12})", lines[i + 1]) or [None, None])[1])
            for i, l in enumerate(lines[:-1]) if l.startswith("=== Moblee")]


def diary():
    print("diary")
    home, pack = new_home()
    # a name the diary's own blanking would make a mess of, and one that is a person's
    v = make_wiki(home).rename(home.parent / "Sam Wiki")
    other = make_wiki(home)
    (home.parent / "link").symlink_to(v)
    for named in (v, f"{v}/", home.parent / "link", f"{v}/../Sam Wiki", home.parent / "sam wiki"):
        bash(home, pack, named, VERSION)
    said = marks(home)
    check("every update's heading is followed by its wiki's mark", len(said) == 5 and all(m for _, m in said), diary_of(home))
    check("    the same one however the wiki's folder was typed", len({m for _, m in said}) == 1, said)
    bash(home, pack, other, VERSION)
    check("    another wiki, called \"wiki\", has one of its own, whole",
          marks(home)[-1][1] not in (None, said[0][1]), diary_of(home))
    check("    and no name is in the diary", "sam" not in diary_of(home).lower() and str(home) not in diary_of(home),
          diary_of(home))
    (v / "VERSION").write_text("99.0.0\n")
    bash(home, pack, v, VERSION)
    check("a run that did not start says which wiki it was for as well",
          "not started" in marks(home)[-1][0] and marks(home)[-1][1] == said[0][1], marks(home))
    before = diary_of(home)
    code, out = bash(home, pack, v, f'VAULT_LOCATION="{v}"', PLACE_IN_INSTALL)
    check("the installer writes the same mark for the same wiki",
          diary_of(home)[len(before):].strip().endswith(f"wiki: {said[0][1]}"), out + diary_of(home)[len(before):])
    new = home.parent / "Not There Yet" / "Wiki"
    before = diary_of(home)
    bash(home, pack, v, f'VAULT_LOCATION="{new}"', PLACE_IN_INSTALL)
    first = diary_of(home)[len(before):].split("  ", 1)[-1]
    new.mkdir(parents=True)
    before = diary_of(home)
    bash(home, pack, v, f'VAULT_LOCATION="{new}"', PLACE_IN_INSTALL)
    check("    and for one it is about to make, the mark it has once it is there",
          first.startswith("wiki: ") and diary_of(home)[len(before):].split("  ", 1)[-1] == first, diary_of(home))


# ------------------------------------------------------------------ dashboard
MINE = '{"charts": [{"title": "a chart of my own"}]}\n'
# The power goes at the nth file: half of it is written where cp was told to
# write it, or, when cp is given a whole folder, half of each file.
POWER_CUT = """
LEFT_TO_GO=%d
cp() {
  if [[ "$*" == *"$PACKAGE_ROOT"* ]]; then
    LEFT_TO_GO=$((LEFT_TO_GO-1))
    if [[ $LEFT_TO_GO -eq 0 ]]; then
      if [[ "$1" == "-R" ]]; then
        for f in "${2%%/.}"/*; do head -c 20 "$f" > "$3$(basename "$f")"; done
      else
        head -c 20 "$1" > "$2"
      fi
      kill -9 $$
    fi
  fi
  command cp "$@"
}
"""


def dashboard():
    print("dashboard")

    def there():
        home, pack = new_home()
        v = make_wiki(home)
        for folder, what in ((pack / "dashboard", "new"), (v / "dashboard", "old")):
            (folder / "vendor").mkdir(parents=True)
            for name in ("README.md", "dashboard-charts.json", "dashboard.html", "server.py", "vendor/lib.js"):
                (folder / name).write_text(f"{what}: {name}, as Moblee ships it\n")
        (v / "dashboard" / "dashboard-charts.json").write_text(MINE)
        (v / "dashboard" / "settings.json").write_text('{"read_aloud": false}\n')
        return home, pack, v

    def go(home, pack, v, before=""):
        return bash(home, pack, v, 'BACKUP="$HOME/kept"', HELPERS, before, DASHBOARD, 'echo "WENT ON"')

    def owners(v):
        return ((v / "dashboard" / "dashboard-charts.json").read_text() == MINE
                and (v / "dashboard" / "settings.json").read_text() == '{"read_aloud": false}\n')

    home, pack, v = there()
    code, out = go(home, pack, v)
    names = ("README.md", "dashboard.html", "server.py", "vendor/lib.js")
    check("the dashboard is refreshed, folders in it and all", code == 0 and
          all((v / "dashboard" / f).read_text().startswith("new: ") for f in names), out)
    check("    and the owner's chart list and settings are as they were, which is said",
          owners(v) and "kept your own dashboard/dashboard-charts.json" in out
          and "kept your own dashboard/settings.json" in out, out)
    check("    and nothing is left beside them", sorted(p.name for p in (v / "dashboard").iterdir()) ==
          ["README.md", "dashboard-charts.json", "dashboard.html", "server.py", "settings.json", "vendor"])
    cuts, whole, safe = 0, True, True
    for nth in range(1, 9):
        home, pack, v = there()
        code, out = go(home, pack, v, POWER_CUT % nth)
        if "WENT ON" in out:
            break
        cuts += 1
        safe = safe and owners(v)
        whole = whole and all((v / "dashboard" / f).read_text() in (f"new: {f}, as Moblee ships it\n",
                                                                    f"old: {f}, as Moblee ships it\n") for f in names)
        code, out = go(home, pack, v)
        safe = safe and owners(v) and "WENT ON" in out
        whole = whole and all((v / "dashboard" / f).read_text().startswith("new: ") for f in names) \
            and not list((v / "dashboard").rglob("*.moblee-new"))
    check("the power going at any file of it leaves the owner's two as they were, then and after the next update",
          cuts > 0 and safe, f"{cuts} cuts")
    check("    and every other file whole, the old one or the new one", cuts > 0 and whole, f"{cuts} cuts")
    # a file that will not copy stops the update there
    home, pack, v = there()
    subprocess.run(["chflags", "uchg", str(v / "dashboard" / "server.py")], check=True)
    code, out = go(home, pack, v)
    subprocess.run(["chflags", "nouchg", str(v / "dashboard" / "server.py")], check=True)
    check("a file of it that will not copy stops the update with the owner's two as they were",
          code != 0 and "WENT ON" not in out and owners(v), out)
    home, pack = new_home()
    v = make_wiki(home)
    (pack / "dashboard").mkdir()
    (pack / "dashboard" / "dashboard-charts.json").write_text("new\n")
    code, out = go(home, pack, v)
    check("a wiki with no dashboard gets it, the shipped chart list with it",
          (v / "dashboard" / "dashboard-charts.json").exists() and "added dashboard/" in out, out)


# ------------------------------------------------------------------ version
def version():
    print("version")
    ahead = ["0.18.5\n", "0.18.10\n", "0.19\n", "1.0.0\n", "0.18.4.1\n", " 0.18.5 \r\n", "0.18.08\n"]
    for text in ahead:
        home, pack = new_home()
        v = make_wiki(home, text)
        before = git(v, "rev-parse", "HEAD")
        code, out = bash(home, pack, v, VERSION, 'echo "WENT ON"')
        said = diary_of(home)
        check(f"a wiki on {text.strip()!r} stops {PACK_VERSION}, saying to update the app",
              code == 1 and "WENT ON" not in out and "Update the Moblee app on this Mac" in out
              and "nothing in the wiki was changed" in out, out)
        check("    and the app is told it did not go ahead, and why",
              '"state":"fail"' in out and '"why":"wiki-newer"' in out and '"state":"ok"' not in out, out)
        check("    and the diary says no update started, and says why",
              "update not started" in said and "newer than the Moblee on this Mac" in said
              and "update begins" not in said, said)
        check("    and the wiki is as it was",
              (v / "VERSION").read_bytes() == text.encode() and git(v, "rev-parse", "HEAD") == before
              and git(v, "status", "--porcelain") == "")
    behind = ["0.18.4\n", "0.18.3\n", "0.9.6\n", "0.4\n", None, "", "\n", "unknown\n", "v0.19.0\n", "0.19.0-beta\n",
              "0.18.9\n0.18.3\n", "99999.1\n", "before 0.5\n", "0..19\n", "١.٢\n", "* *\n"]
    for text in behind:
        home, pack = new_home()
        v = make_wiki(home, text)
        code, out = bash(home, pack, v, VERSION, 'echo "WENT ON"')
        check(f"a wiki whose VERSION is {text!r} is still updated", code == 0 and "WENT ON" in out
              and "update begins" in diary_of(home), out)
    home, pack = new_home()
    v = make_wiki(home)
    os.chmod(v / "VERSION", 0)
    code, out = bash(home, pack, v, VERSION, 'echo "WENT ON"')
    os.chmod(v / "VERSION", 0o644)
    check("a VERSION that cannot be read is still updated", code == 0 and "WENT ON" in out, out)


def version_in_install():
    print("version, in the installer")
    tail = 'echo "NOT HANDED OVER resume=$RESUME"'

    def go(version_text, note=False, rules=True):
        home, pack = new_home()
        v = make_wiki(home, version_text)
        if not rules:
            (v / "CLAUDE.md").rename(v / "README.md")
        if note:
            (home / ".config" / "moblee" / "in-progress").write_text(f"{v}\n")
        code, out = bash(home, pack, v, "emit() { echo \"EMIT $*\"; }", f'VAULT_LOCATION="{v}"',
                         "ASSISTANT_CHOSEN=0", IN_INSTALL, tail)
        return code, out, diary_of(home)

    code, out, said = go("0.18.9\n")
    check("a newer wiki at the chosen place is not handed to the older updater",
          code == 1 and "handed over" not in out and "Update the Moblee app on this Mac" in out, out)
    check("    and the app and the diary are told", "EMIT starting fail wiki-newer" in out
          and "install not started" in said, out + said)
    code, out, said = go("0.18.9\n", note=True)
    check("nor finished from the top, where an unfinished install is on record for it",
          code == 1 and "resume=1" not in out and "Update the Moblee app on this Mac" in out, out)
    code, out, said = go("0.18.3\n")
    check("an older one is handed over as before", code == 0 and "handed over:" in out, out)
    code, out, said = go("something else\n")
    check("and so is one whose VERSION is odd", code == 0 and "handed over:" in out, out)
    code, out, said = go("0.18.4\n", note=True)
    check("an unfinished install of this version is still finished from the top",
          code == 0 and "resume=1" in out, out)
    code, out, said = go("2.3.1\n", rules=False)
    check("a folder that is not a Moblee wiki is not called one, whatever its VERSION says",
          "Moblee 2.3.1" not in out and "resume=0" in out, out)


# ------------------------------------------------------------------ saving
# What the steps between would have done: Moblee's own edits to the rules file,
# the ignore list and a tool, a file it lays down for the owner, and VERSION.
STEPS = """
STAMP_NOTE=""; STAMP_CLEAN=(); INDEX_SEEDED=0; RULES_DIRTY=0; RULES_RENAMED=0
DAILY_NOTES_ADDED=0; PLAN_PARTS_ADDED=0; MAIL_PASS_ADDED=0 MAIL_PASS_REFRESHED=0
ustep finish
EXTRAS_ADDED="${EXTRAS_LEFT:-0}"
if [[ ! -f "$VAULT/scripts/orient-extras.sh" ]]; then
  printf '# yours from here on\\n' >> "$VAULT/scripts/orient-extras.sh"
  EXTRAS_ADDED=1
fi
grep -q 'a rule of Moblee' "$VAULT/CLAUDE.md" || printf 'a rule of Moblee\\n' >> "$VAULT/CLAUDE.md"
grep -q 'apps/' "$VAULT/.gitignore" || printf 'apps/\\n' >> "$VAULT/.gitignore"
mkdir -p "$VAULT/wiki/Wiki Operations"
for page in "wiki/Identity.md" "wiki/Wiki Operations/Readwise.md"; do   # laid down once
  [[ -e "$VAULT/$page" ]] || printf 'from Moblee\\n' >> "$VAULT/$page"
done
printf 'what this Moblee can do: %s\\n' "$NEW_VERSION" > "$VAULT/wiki/Wiki Operations/What Your Wiki Can Do.md"
if ! grep -q 'Readwise' "$VAULT/wiki/Index.md"; then
  if git -C "$VAULT" diff --quiet HEAD -- wiki/Index.md; then INDEX_SEEDED=1; fi
  printf '[[Readwise]]\\n' >> "$VAULT/wiki/Index.md"
fi
cp "$PACKAGE_ROOT/scripts/tool.py" "$VAULT/scripts/tool.py"
"""
if "VERSION_WAS=" not in CLOSING:   # an older copy put it down before its closing step
    STEPS += 'cp "$PACKAGE_ROOT/VERSION" "$VAULT/VERSION"\n'


def update(home, pack, vault, before_closing="", wait=2, before_steps=""):
    came_from = "OLD_VERSION=\"$(cat \"$VAULT/VERSION\" 2>/dev/null || echo 'before 0.5')\""   # as the script's own first look
    return bash(home, pack, vault, came_from, OWNERS, f"GIT_LOCK_WAIT={wait}", before_steps, STEPS, before_closing, CLOSING, SAID,
                'echo "REFUSED=$COMMIT_WAS_REFUSED"')


def told_the_truth(label, home, out, vault, before):
    said = diary_of(home)
    check(f"{label}: no save is made", git(vault, "rev-parse", "HEAD") == before, git(vault, "log", "--oneline"))
    check("    the diary says the update is not committed, and why",
          "NOT COMMITTED" in said and "NOT MADE" in said and "finish: done" not in said, said)
    check("    the app is told the same", '"step":"finish","state":"needs-commit"' in out
          and '"step":"finish","state":"ok"' not in out, out)
    check("    and the screen", "One thing is not finished" in out and "could not be saved in the wiki's history" in out
          and "nothing new to commit" not in out, out)
    check("    in plain words", not any(w in out for w in ("NOT MADE", "lock file", "index.lock", "branch", "F49")), out)
    check("    and the files are in place", (vault / "scripts" / "tool.py").read_text() == "# Moblee's tool\n")
    check("    but the wiki does not say it is on the new version before it is", (vault / "VERSION").read_text() == "0.18.3\n"
          and "VERSION" not in git(vault, "status", "--porcelain") and "run the update again" in out, out)


def saving():
    print("saving")
    home, pack = new_home()
    v = make_wiki(home)
    code, out = update(home, pack, v)
    check("an ordinary update saves itself", code == 0 and "REFUSED=0" in out
          and git(v, "log", "-1", "--format=%s") == "moblee: updated from 0.18.3 to 0.18.4"
          and git(v, "status", "--porcelain") == "", out + git(v, "status", "--porcelain"))
    check("    and its diary says the step is done", "finish: done" in diary_of(home)
          and "NOT COMMITTED" not in diary_of(home), diary_of(home))

    # a lock left behind days ago
    home, pack = new_home()
    v = make_wiki(home)
    lock = v / ".git" / "index.lock"
    lock.touch()
    os.utime(lock, (time.time() - 86400, time.time() - 86400))
    before = git(v, "rev-parse", "HEAD")
    t = time.time()
    code, out = update(home, pack, v, wait=20)
    told_the_truth("a lock file left behind", home, out, v, before)
    check("    it is not waited for", time.time() - t < 10, time.time() - t)
    check("    it is never taken away", lock.exists())
    check("    and it is named as left behind", "an earlier save stopped part-way" in out, out)

    # another program's lock that stays, and one that goes
    home, pack = new_home()
    v = make_wiki(home)
    lock = v / ".git" / "index.lock"
    lock.touch()
    before = git(v, "rev-parse", "HEAD")
    code, out = update(home, pack, v)
    told_the_truth("another program's lock that stays", home, out, v, before)
    check("    it is said to be another program, not a leftover",
          "another program was using the history" in out and "stopped part-way" not in out, out)
    check("    and it is never taken away", lock.exists())
    home, pack = new_home()
    v = make_wiki(home)
    lock = v / ".git" / "index.lock"
    lock.touch()
    go = f'( sleep 2; mv "{lock}" "{lock}.gone" ) &'
    code, out = update(home, pack, v, before_closing=go, wait=15)
    check("another program's lock that goes: it is waited for, and the update is saved",
          code == 0 and "REFUSED=0" in out and git(v, "log", "-1", "--format=%s").startswith("moblee: updated"), out)

    # an end-of-reply save that is still running, its lock over five minutes old
    home, pack = new_home()
    v = make_wiki(home)
    lock = v / ".git" / "index.lock"
    lock.touch()
    os.utime(lock, (time.time() - 1800, time.time() - 1800))
    before = git(v, "rev-parse", "HEAD")
    with open(v / ".git" / "turn-end-commit.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        code, out = update(home, pack, v)
        told_the_truth("a save still running with an old lock", home, out, v, before)
        check("    it is said to be a save, and never one that stopped", "still being saved after a reply" in out
              and "run the update again when that has finished" in out and "stopped part-way" not in out, out)
        check("    and nobody is told to ask the assistant to commit it", "please look and commit" not in out
              and "Then run the update again" not in out and "nothing to mend" in out, out)
    lock.rename(lock.with_name("index.lock.gone"))
    code, out = update(home, pack, v)
    check("    and with the save over, its lock file alone stops nothing", "REFUSED=0" in out, out)

    # a lock that appears after the look, as the files are being staged
    home, pack = new_home()
    v = make_wiki(home)
    lock = v / ".git" / "index.lock"
    before = git(v, "rev-parse", "HEAD")
    late = ('git() { if [[ "$1" == "add" && ! -e "%s" ]]; then : >> "%s"; fi; command git "$@"; }' % (lock, lock))
    t = time.time()
    code, out = update(home, pack, v, before_closing=late, wait=3)
    told_the_truth("a lock that appears as the files are staged", home, out, v, before)
    check("    and it is waited for once, not once for each file", time.time() - t < 9, time.time() - t)

    # in the middle of a merge
    home, pack = new_home()
    v = make_wiki(home)
    git(v, "checkout", "-q", "-b", "other")
    (v / "wiki" / "Index.md").write_text("# Index\n\nfrom the other\n")
    git(v, "commit", "-qam", "other")
    git(v, "checkout", "-q", "main")
    (v / "wiki" / "Index.md").write_text("# Index\n\nfrom this one\n")
    git(v, "commit", "-qam", "this")
    git(v, "merge", "other")
    before = git(v, "rev-parse", "HEAD")
    check("the practice wiki really is in the middle of a merge", (v / ".git" / "MERGE_HEAD").exists())
    code, out = update(home, pack, v)
    told_the_truth("in the middle of a merge", home, out, v, before)
    check("    and nothing is staged into the merge", "scripts/tool.py" not in git(v, "diff", "--cached", "--name-only"))

    # in the middle of a rebase, and not on a branch
    home, pack = new_home()
    v = make_wiki(home)
    (v / ".git" / "rebase-merge").mkdir()
    before = git(v, "rev-parse", "HEAD")
    code, out = update(home, pack, v)
    told_the_truth("in the middle of a rebase", home, out, v, before)
    home, pack = new_home()
    v = make_wiki(home)
    git(v, "checkout", "-q", "--detach")
    before = git(v, "rev-parse", "HEAD")
    code, out = update(home, pack, v)
    told_the_truth("a history not on a branch", home, out, v, before)

    # something git cannot take in
    home, pack = new_home()
    v = make_wiki(home)
    before = git(v, "rev-parse", "HEAD")
    code, out = update(home, pack, v, before_closing='chmod -R a-w "$VAULT/.git/objects"')
    subprocess.run(["/bin/chmod", "-R", "u+w", str(v / ".git" / "objects")])
    told_the_truth("a history nothing can be written to", home, out, v, before)
    check("    and it is not put down to anybody else", "could not be added to the history" in out
          and "another program" not in out and "after a reply" not in out, out)
    home, pack = new_home()
    v = make_wiki(home)
    (v / "scripts" / "mine.txt").write_text("cannot be read\n")
    os.chmod(v / "scripts" / "mine.txt", 0)
    code, out = update(home, pack, v)
    os.chmod(v / "scripts" / "mine.txt", 0o644)
    check("one of the owner's own that git cannot read holds nothing up", "REFUSED=0" in out
          and git(v, "status", "--porcelain") == "?? scripts/mine.txt", out + git(v, "status", "--porcelain"))

    # a folder the owner has told git to ignore is not a failure
    home, pack = new_home()
    v = make_wiki(home)
    (v / "dashboard").mkdir()
    (v / "dashboard" / "page.html").write_text("x\n")
    (v / ".gitignore").write_text("outputs/\ndashboard/\n")
    git(v, "commit", "-qam", "ignore the dashboard")
    code, out = update(home, pack, v)
    check("a folder the owner has told git to ignore stops nothing", "REFUSED=0" in out
          and git(v, "log", "-1", "--format=%s").startswith("moblee: updated"), out)

    # the gate's refusal is told as it always was
    home, pack = new_home()
    v = make_wiki(home)
    hook = v / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho '[GATE] no'\nexit 1\n")
    hook.chmod(0o755)
    code, out = update(home, pack, v)
    check("a commit the gate refuses is still told as refused", "closing commit was refused" in out
          and "file(s) are staged and not committed" in out and "REFUSED;" in diary_of(home), out)
    check("    and the wiki goes on saying which version it is really on", (v / "VERSION").read_text() == "0.18.3\n"
          and "VERSION" not in git(v, "status", "--porcelain"), git(v, "status", "--porcelain"))
    hook.rename(hook.with_name("pre-commit.off"))
    code, out = update(home, pack, v)
    check("    until the update that finishes the job, which says so in its save",
          git(v, "log", "-1", "--format=%s") == "moblee: updated from 0.18.3 to 0.18.4"
          and (v / "VERSION").read_text() == PACK_VERSION + "\n" and git(v, "status", "--porcelain") == "",
          out + git(v, "log", "-2", "--format=%s") + git(v, "status", "--porcelain"))
    home, pack = new_home()
    v = make_wiki(home, None)
    git(v, "checkout", "-q", "--detach")
    code, out = update(home, pack, v)
    check("a wiki from before there was a VERSION is not given one by an update that is not saved",
          "REFUSED=1" in out and not (v / "VERSION").exists(), out)

    # a save after a reply that comes and goes as the files are taken in: what
    # git said was a lock, and by the time it is told the lock is gone
    locked = "fatal: Unable to create '%s/.git/index.lock': File exists."
    def racing(v, home, what, extra=""):
        return ('git() { if [[ "$1" == "%s" ]]; then %s echo "%s" >&2; return 128; fi; command git "$@"; }'
                % (what, extra, locked % v))
    home, pack = new_home()
    v = make_wiki(home)
    before = git(v, "rev-parse", "HEAD")
    code, out = update(home, pack, v, before_closing=racing(v, home, "add"), wait=3)
    told_the_truth("a lock that comes and goes as the files are staged", home, out, v, before)
    check("    it is told as another program, not as a file that would not go in",
          "another program was using the history" in out and "could not be added" not in out, out)
    home, pack = new_home()
    v = make_wiki(home)
    hold = home / "hold.py"
    hold.write_text("import fcntl, sys, time\nlock = open(sys.argv[1], 'a')\nfcntl.flock(lock, fcntl.LOCK_EX)\n"
                    "open(sys.argv[2], 'w').close()\ntime.sleep(2)\n")
    begun = home / "held"
    save = ('if [[ ! -e "%s" ]]; then python3 "%s" "%s" "%s" >/dev/null 2>&1 & while [[ ! -e "%s" ]]; do sleep 0.1; done; fi;'
            % (begun, hold, v / ".git" / "turn-end-commit.lock", begun, begun))
    before = git(v, "rev-parse", "HEAD")
    code, out = update(home, pack, v, before_closing=racing(v, home, "add", save), wait=15)
    told_the_truth("a save after a reply that is running as the files are staged", home, out, v, before)
    check("    it is told as the save it is", "still being saved after a reply" in out
          and "could not be added" not in out, out)
    home, pack = new_home()
    v = make_wiki(home)
    before = git(v, "rev-parse", "HEAD")
    code, out = update(home, pack, v, before_closing=racing(v, home, "commit"), wait=3)
    told_the_truth("a lock that is there as the save itself is made", home, out, v, before)
    check("    it is not told as a refusal", "refused" not in out and "another program was using" in out, out)
    check("    nor as something for the assistant to commit", "please look and commit" not in out, out)
    home, pack = new_home()
    v = make_wiki(home)
    once = 'if [[ -e "$HOME/once" ]]; then command git "$@"; return; fi; mkdir "$HOME/once";'
    code, out = update(home, pack, v, before_closing=racing(v, home, "commit", once), wait=3)
    check("    and one that has gone when it is tried again stops nothing", "REFUSED=0" in out
          and git(v, "log", "-1", "--format=%s").startswith("moblee: updated"), out)


# ------------------------------------------------------------------ theirs
# The whole run is killed at a moment in the closing step: after the nth time
# git is asked to do the thing named, or before it with "before".
def cut_at(what, nth, before=False):
    cut = 'if [[ "$(wc -l < "$HOME/count" | tr -d " ")" == "%d" ]]; then kill -9 0; fi' % nth
    count = 'printf "x\\n" >> "$HOME/count"'
    if before:
        return 'git() { if [[ "$1" == "%s" ]]; then %s; %s; fi; command git "$@"; }' % (what, count, cut)
    return ('git() { local rc=0; command git "$@" || rc=$?; if [[ "$1" == "%s" ]]; then %s; %s; fi; return $rc; }'
            % (what, count, cut))


THEIR_WORDS = {"CLAUDE.md": "a rule of my own, half written", ".gitignore": "my-own-line",
               "scripts/mine.py": "my own script", "scripts/m[1]*.py": "my own, under an awkward name",
               "scripts/orient-extras.sh": "my own check"}


def theirs():
    print("theirs")

    def busy():
        home, pack = new_home()
        v = make_wiki(home)
        (v / "scripts" / "orient-extras.sh").write_text("# saved before\n")
        (v / "scripts" / "m1x.py").write_text("# an older one of Moblee's\n")
        git(v, "add", "-A")
        git(v, "commit", "-qm", "more of the wiki")
        (pack / "scripts" / "m1x.py").write_text("# a newer one of Moblee's\n")
        for name, words in THEIR_WORDS.items():
            with open(v / name, "a") as f:
                f.write(words + "\n")
        return home, pack, v

    newer = 'cp "$PACKAGE_ROOT/scripts/m1x.py" "$VAULT/scripts/m1x.py"\n'

    def none_of_it_saved(v):
        return all(words not in git(v, "log", "-p", "--format=%s") for words in THEIR_WORDS.values())

    def named(out):
        return all(f"{name} held changes of yours" in out for name in THEIR_WORDS)

    home, pack, v = busy()
    code, out = update(home, pack, v, before_closing=newer)
    check("the owner's unsaved work is left out of an ordinary update, and named",
          "REFUSED=0" in out and none_of_it_saved(v) and named(out), out)
    check("    with the rest saved, a file beside one with an awkward name among it",
          "newer one of Moblee's" in git(v, "show", "HEAD:scripts/m1x.py")
          and git(v, "show", "HEAD:VERSION") == PACK_VERSION, git(v, "status", "--porcelain"))
    check("    and none of it staged", git(v, "diff", "--cached", "--name-only") == "", git(v, "status", "--porcelain"))

    for label, cut in (("as it first takes files in", cut_at("add", 1)), ("a little later", cut_at("add", 3)),
                       ("as it makes its save", cut_at("commit", 1, before=True))):
        home, pack, v = busy()
        code, out = update(home, pack, v, before_closing=newer + cut)
        check(f"an update killed {label}: it was killed, and nothing of the owner's is staged",
              code == -9 and not set(git(v, "diff", "--cached", "--name-only").split("\n")) & set(THEIR_WORDS),
              f"{code} " + git(v, "status", "--porcelain"))
        code, out = update(home, pack, v, before_closing=newer)
        check("    the next one leaves it all for the owner, names it, and saves the rest",
              "REFUSED=0" in out and none_of_it_saved(v) and named(out)
              and "newer one of Moblee's" in git(v, "show", "HEAD:scripts/m1x.py"), out + git(v, "status", "--porcelain"))

    home, pack, v = busy()
    refuse = 'git() { if [[ "$1" == "reset" ]]; then return 128; fi; command git "$@"; }'
    code, out = update(home, pack, v, before_closing=newer + refuse)
    code, out = update(home, pack, v, before_closing=newer)
    check("a git that cannot take a file back out puts none of it in Moblee's save", none_of_it_saved(v)
          and git(v, "diff", "--cached", "--name-only") == "", git(v, "status", "--porcelain"))

    # staged, and no more: the owner was about to save it
    home, pack, v = busy()
    (v / ".claude" / "commands").mkdir(parents=True)
    (v / ".claude" / "commands" / "x.md").write_text("my own command\n")
    (v / "scripts" / "own.py").write_text("kept for years\n")
    git(v, "add", "scripts/own.py")
    git(v, "commit", "-qm", "own", "--", "scripts/own.py")
    git(v, "mv", "scripts/own.py", "scripts/renamed.py")
    git(v, "add", "-A")
    code, out = update(home, pack, v)
    check("the owner's staged work is left out and named the same", "REFUSED=0" in out and saved(v) and none_of_it_saved(v)
          and named(out) and ".claude/commands/x.md held changes of yours" in out
          and "scripts/renamed.py held changes of yours" in out
          and git(v, "show", "HEAD:scripts/own.py") == "kept for years", out + git(v, "status", "--porcelain"))
    check("    and stays staged for their own save", set(THEIR_WORDS) - {"scripts/orient-extras.sh"}
          <= set(git(v, "diff", "--cached", "--name-only").split("\n")), git(v, "status", "--porcelain"))

    # what an older Moblee's refused update left staged, with no record of it
    home, pack = new_home()
    v = make_wiki(home)
    shutil.copy(UPDATE_FILE, pack / "scripts" / "update.sh")
    (pack / "vault-template").mkdir()
    shutil.copy(PACK / "vault-template" / ".gitignore", pack / "vault-template" / ".gitignore")
    (pack / "extras" / "recall").mkdir(parents=True)
    (pack / "extras" / "recall" / "recall.py").write_text("newer\n")
    (v / "scripts" / "recall").mkdir()
    (v / "scripts" / "recall" / "recall.py").write_text("newer\n")
    with open(v / ".gitignore", "a") as f:
        f.write("\n# (0.12.0) Things built beside the wiki: what one writes about itself as it\n"
                "# of its own, are not the wiki's to keep.\napps/*/site/\n")
    git(v, "add", "-A")
    code, out = update(home, pack, v)
    check("Moblee's own lines in the ignore list, left staged by an older one, are saved and not called the owner's",
          "REFUSED=0" in out and "apps/*/site/" in git(v, "show", "HEAD:.gitignore")
          and "held changes of yours" not in out and git(v, "status", "--porcelain") == "", out + git(v, "status", "--porcelain"))
    for label, text in (("a line of the owner's among them", "outputs/\napps/*/site/\nmy-own-line\n"),
                        ("a line of the owner's taken out", "apps/*/site/\n")):
        home, pack = new_home()
        v = make_wiki(home)
        shutil.copy(UPDATE_FILE, pack / "scripts" / "update.sh")
        (v / ".gitignore").write_text(text)
        git(v, "add", "-A")
        code, out = update(home, pack, v)
        check(f"    but {label} makes it theirs", ".gitignore held changes of yours" in out
              and git(v, "show", "HEAD:.gitignore") == "outputs/", out)

    # something of the owner's in a folder that holds nothing of Moblee's
    home, pack = new_home()
    v = make_wiki(home)
    (v / ".claude").mkdir()
    (v / ".claude" / "mine.json").write_text("{}\n")
    code, out = update(home, pack, v)
    check("a folder with only the owner's own in it holds nothing up", "REFUSED=0" in out
          and git(v, "status", "--porcelain", "-uall") == "?? .claude/mine.json", out + git(v, "status", "--porcelain"))

    # the dashboard's own two files are the owner's once they differ
    home, pack = new_home()
    v = make_wiki(home)
    for folder in (pack, v):
        (folder / "dashboard").mkdir()
        (folder / "dashboard" / "dashboard-charts.json").write_text("as Moblee ships it\n")
    git(v, "add", "-A")
    git(v, "commit", "-qm", "with a dashboard")
    (v / "dashboard" / "dashboard-charts.json").write_text(MINE)
    code, out = update(home, pack, v)
    check("a chart list the owner has not saved is theirs, and is named",
          "dashboard/dashboard-charts.json held changes of yours" in out and "my own" not in git(v, "log", "-p"), out)


# ------------------------------------------------------------------ for ever
def saved(v):
    return git(v, "log", "-1", "--format=%s") == "moblee: updated from 0.18.3 to 0.18.4" and git(v, "show", "HEAD:VERSION") == PACK_VERSION


def for_ever():
    print("for ever")
    PAGE = "wiki/Wiki Operations/What Your Wiki Can Do.md"
    writes = f'printf "newer\\n" > "$VAULT/{PAGE}"'

    def linked(v, name):
        away = v.parent / "elsewhere"
        shutil.copytree(v / name, away)
        git(v, "rm", "-rq", name)
        if (v / name).exists():
            (v / name).rename(v.parent / "was")
        (v / name).symlink_to(away)

    for label, name in (("wiki/ is a link", "wiki"), ("a folder inside wiki/ is a link", "wiki/Wiki Operations")):
        home, pack = new_home()
        v = make_wiki(home)
        linked(v, name)
        git(v, "add", "-A")
        git(v, "commit", "-qm", "kept elsewhere")
        code, out = update(home, pack, v, before_closing=writes)
        check(f"{label}: the update finishes", "REFUSED=0" in out and saved(v) and git(v, "status", "--porcelain") == "",
              out + git(v, "status", "--porcelain"))
        check("    and says once that those pages are kept outside this history",
              out.count(f"{name}/ is a link to a folder kept somewhere else") == 1, out)

    # the same, with the pages of before still in the history: the owner has not saved the move
    home, pack = new_home()
    v = make_wiki(home)
    (v / "wiki").rename(v.parent / "elsewhere")
    (v / "wiki").symlink_to(v.parent / "elsewhere")
    code, out = update(home, pack, v, before_closing=writes)
    check("a move to a link that the owner has not saved yet holds nothing up, and is left to them",
          "REFUSED=0" in out and saved(v) and git(v, "show", "HEAD:wiki/Index.md") == "# Index",
          out + git(v, "status", "--porcelain"))

    def own_history(v, name):
        for a in (["init", "-q"], ["add", "-A"], ["-c", "user.name=a", "-c", "user.email=b", "commit", "-qm", "its own"]):
            git(v / name, *a)

    for label, name in (("wiki/", "wiki"), ("scripts/", "scripts")):
        for pointer in (True, False):
            home, pack = new_home()
            v = make_wiki(home)
            git(v, "rm", "-rq", "--cached", name)
            own_history(v, name)
            if pointer:
                git(v, "add", "-A")
            git(v, "commit", "-qm", "a history of its own")
            held = git(v, "ls-files", "-s", name)
            code, out = update(home, pack, v, before_closing=writes)
            check(f"{label} has a history of its own" + ("" if pointer else ", which this one does not know of") + ": the update finishes",
                  "REFUSED=0" in out and saved(v), out)
            check("    says so once, and leaves that history to the owner",
                  out.count(f"{name}/ has a history of its own") == 1 and git(v, "ls-files", "-s", name) == held, out + held)

    home, pack = new_home()
    v = make_wiki(home)
    (v / "scripts" / "theirs").mkdir()
    (v / "scripts" / "theirs" / "a.py").write_text("mine\n")
    git(v / "scripts" / "theirs", "init", "-q")
    code, out = update(home, pack, v)
    check("a project of the owner's with no save of its own yet, inside scripts/, holds nothing up", "REFUSED=0" in out and saved(v)
          and "?? scripts/theirs/" in git(v, "status", "--porcelain"), out + git(v, "status", "--porcelain"))
    home, pack = new_home()
    v = make_wiki(home)
    git(v / "wiki", "init", "-q")
    code, out = update(home, pack, v, before_closing=writes)
    check("a folder this history holds all the same is saved as ever", "REFUSED=0" in out and saved(v)
          and git(v, "show", "HEAD:" + PAGE) == "newer" and "history of its own" not in out, out)

    # one file git will not take, though it can save
    home, pack = new_home()
    v = make_wiki(home)
    (v / ".gitattributes").write_text("*.png filter=big\n")
    git(v, "config", "filter.big.clean", "no-such-program")
    git(v, "config", "filter.big.required", "true")
    git(v, "add", "-A")
    git(v, "commit", "-qm", "big files go another way")
    (pack / "scripts" / "p.png").write_text("a picture\n")
    picture = 'cp "$PACKAGE_ROOT/scripts/p.png" "$VAULT/scripts/p.png"'
    code, out = update(home, pack, v, before_closing=picture)
    check("a file that needs a program this Mac does not have: the rest is saved", "REFUSED=0" in out and saved(v)
          and git(v, "show", "HEAD:scripts/tool.py") == "# Moblee's tool"
          and git(v, "status", "--porcelain") == "?? scripts/p.png", out + git(v, "status", "--porcelain"))
    check("    and it is named, with what git said", "- scripts/p.png" in out and "no-such-program" in out
          and "not saved there" in out and "scripts/p.png: git would not take it in" in diary_of(home), out)
    code, out = update(home, pack, v)
    check("    the next one names it again, and does not call it the owner's", "- scripts/p.png" in out
          and "REFUSED=0" in out and "has changed since" not in out, out)

    home, pack = new_home()
    v = make_wiki(home)
    code, out = update(home, pack, v, before_closing='chmod 000 "$VAULT/scripts/tool.py"')
    os.chmod(v / "scripts" / "tool.py", 0o644)
    check("a file that cannot be read is named, and the rest is saved", "REFUSED=0" in out and saved(v)
          and "- scripts/tool.py" in out, out)

    home, pack = new_home()
    v = make_wiki(home)
    git(v, "sparse-checkout", "set", "wiki")
    (v / "scripts").mkdir(exist_ok=True)
    code, out = update(home, pack, v, before_closing='printf "new\\n" > "$VAULT/scripts/first-days.py"')
    check("a history told to leave scripts/ alone on this Mac holds nothing up", "REFUSED=0" in out and saved(v)
          and "- scripts/first-days.py" in out, out + git(v, "status", "--porcelain"))

    # a lock on the history's own pointer, left behind days ago
    home, pack = new_home()
    v = make_wiki(home)
    lock = v / ".git" / "HEAD.lock"
    lock.touch()
    os.utime(lock, (time.time() - 86400, time.time() - 86400))
    code, out = update(home, pack, v)
    check("an old lock of another kind is not put down to a program that will be done in a minute",
          "REFUSED=1" in out and "an earlier save stopped part-way" in out and lock.exists(), out)


# ------------------------------------------------------------------ capitals
def capitals():
    print("capitals")
    home, pack = new_home()
    if git(make_wiki(home), "config", "core.ignorecase") != "true":
        print("  (this disk tells capitals apart: nothing to try)")
        return
    for disk in ("Scripts", "scripts"):
        home, pack = new_home()
        v = make_wiki(home)
        (pack / "dashboard").mkdir()
        (pack / "dashboard" / "dashboard-charts.json").write_text("[]\n")
        (v / "Dashboard").mkdir()
        (v / "Dashboard" / "dashboard-charts.json").write_text("[]\n")
        git(v, "rm", "-rq", "--cached", "scripts")
        (v / "scripts").rename(v / "s")
        (v / "s").rename(v / "Scripts")
        git(v, "add", "-A")
        git(v, "commit", "-qm", "capitals")
        (v / "Scripts").rename(v / "s")
        (v / "s").rename(v / disk)
        (v / disk / "mine.py").write_text("mine\n")
        (v / disk / "staged.py").write_text("mine\n")
        git(v, "add", "--", disk + "/staged.py")
        (v / "Dashboard" / "dashboard-charts.json").write_text('[{"mine": 1}]\n')
        code, out = update(home, pack, v, before_closing='printf "new\\n" > "$VAULT/scripts/first-days.py"')
        files = git(v, "show", "--name-only", "--format=", "HEAD").split("\n")
        check(f"Scripts/ in the history, {disk}/ on the disk: the update's own changes are saved", "REFUSED=0" in out and saved(v)
              and "Scripts/tool.py" in files and "Scripts/first-days.py" in files, out + str(files))
        check("    the owner's unsaved work is not, and is named", not [f for f in files if "mine" in f or "staged" in f or "charts" in f]
              and all(f"{name} held changes of yours" in out.lower()
                      for name in ("scripts/mine.py", "scripts/staged.py", "dashboard/dashboard-charts.json")), out + str(files))
    home, pack = new_home()
    v = make_wiki(home)
    git(v, "mv", "CLAUDE.md", "c.md")
    git(v, "mv", "c.md", "Claude.md")
    git(v, "commit", "-qm", "capitals")
    with open(v / "Claude.md", "a") as f:
        f.write("a rule of my own\n")
    code, out = update(home, pack, v)
    check("a rule of the owner's in Claude.md stays theirs, and is named", "REFUSED=0" in out and saved(v)
          and "a rule of my own" not in git(v, "log", "-p") and "Claude.md held changes of yours" in out, out)
    # what cannot be told to git at all is at least never called saved
    home, pack = new_home()
    v = make_wiki(home)
    skip = 'git() { if [[ "$1" == "add" && "$4" == "scripts" ]]; then return 0; fi; if [[ "$1" == "commit" ]]; then command git commit -qm "${4}" -- VERSION; return; fi; command git "$@"; }'
    code, out = update(home, pack, v, before_closing=skip)
    check("a file that git passes over without a word is not called saved",
          "scripts/tool.py is in place, but is not saved in the wiki's history yet" in out, out)


# ------------------------------------------------------------------ links
def links():
    print("links")
    home, pack = new_home()
    v = make_wiki(home)
    away = home.parent / "away"
    away.mkdir()
    (away / "gate.py").write_text("the owner's own\n")
    os.chmod(away / "gate.py", 0o755)
    (v / "scripts" / "gate.py").symlink_to(away / "gate.py")
    (away / "dash").mkdir()
    (away / "dash" / "server.py").write_text("my own server\n")
    (v / "dashboard").symlink_to(away / "dash")
    (pack / "scripts" / "gate.py").write_text("newer\n")
    kept = home / "kept"
    code, out = bash(home, pack, v, f'BACKUP="{kept}"', HELPERS,
                     'keep_copy "$VAULT/scripts/gate.py"; keep_copy "$VAULT/dashboard"',
                     'put_file "$PACKAGE_ROOT/scripts/gate.py" "$VAULT/scripts/gate.py"',
                     'put_file "$PACKAGE_ROOT/scripts/tool.py" "$VAULT/scripts/tool.py"')
    check("a file that is a link stays one, and the file it leads to is written", code == 0
          and (v / "scripts" / "gate.py").is_symlink() and (away / "gate.py").read_text() == "newer\n", out)
    check("    it can still be run by its own name, and one that could not still cannot",
          os.access(away / "gate.py", os.X_OK) and not os.access(v / "scripts" / "tool.py", os.X_OK))
    check("the copy kept is of what a link leads to", not (kept / "scripts" / "gate.py").is_symlink()
          and (kept / "scripts" / "gate.py").read_text() == "the owner's own\n"
          and not (kept / "dashboard").is_symlink() and (kept / "dashboard" / "server.py").read_text() == "my own server\n",
          str(list(kept.rglob("*"))))
    for name, call in (
            ("catalogue-page", "m.write_atomic(p, 'newer')"), ("add-habits-page", "m.write_atomic(p, 'newer')"),
            ("add-reference-pages", "m.write_atomic(p, 'newer')"), ("install-learning-path", "m.write_atomic(p, 'newer')"),
            ("seed-memory", "m.write_atomic(p, 'newer')"), ("add-plan-parts", "")):
        real, link = away / (name + ".md"), v / (name + ".md")
        real.write_text("older\n")
        link.symlink_to(real)
        spec = importlib.util.spec_from_file_location(name.replace("-", "_"), PACK / "scripts" / (name + ".py"))
        m = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = m
        spec.loader.exec_module(m)
        if call:
            m.write_atomic(link, "newer")
        else:
            (v / "Daily Notes").mkdir()
            real.write_text((PACK / "vault-template" / "Daily Notes" / "_TEMPLATE.md").read_text().split("### Waiting on others")[0] + "\n## Log\n")
            link = v / "Daily Notes" / "_TEMPLATE.md"
            link.symlink_to(real)
            subprocess.run([sys.executable, str(PACK / "scripts" / "add-plan-parts.py"), "--vault", str(v)], capture_output=True)
        check(f"{name}: a page that is a link stays one", link.is_symlink()
              and ("newer" if call else "### Waiting on others") in real.read_text(), real.read_text()[:300])


# ------------------------------------------------------------------ killed
# A small stand-in for the program that brings the rules file up to date.
PATCHER = """import sys
from pathlib import Path
rule = "a rule of Moblee\\n"
def brought(text):
    return text if rule in text else text + rule
rules = Path(sys.argv[sys.argv.index("--vault") + 1]) / "CLAUDE.md"
other = Path(sys.argv[sys.argv.index("--same-as") + 1])
sys.exit(0 if brought(rules.read_text()) == brought(other.read_text()) else 1)
"""


def killed():
    print("killed")
    early = STEPS.replace("ustep finish\n", "ustep rules\n", 1)

    for label, end, rc in (("killed after a step closed", "ustep weekly\nkill -9 0", -9),
                           ("stopped by a step that failed", "exit 1", 1)):
        home, pack = new_home()
        v = make_wiki(home)
        code, out = bash(home, pack, v, "trap on_exit EXIT", OWNERS, early, end)
        left = git(v, "status", "--porcelain")
        check(f"an update {label} leaves its edits unsaved", code == rc and " CLAUDE.md" in f" {left}"
              and "orient-extras.sh" in left, f"{code} {left}")
        code, out = update(home, pack, v)
        check("    the next one knows them for Moblee's and saves them all", "held changes of yours" not in out
              and "REFUSED=0" in out and git(v, "status", "--porcelain") == "", out + git(v, "status", "--porcelain"))
    home, pack = new_home()
    v = make_wiki(home)
    with open(v / "CLAUDE.md", "a") as f:
        f.write("half-written, by the owner\n")
    bash(home, pack, v, OWNERS, early, "ustep weekly\nkill -9 0")
    code, out = update(home, pack, v)
    check("    and what the owner had not saved before it is still theirs", "CLAUDE.md held changes of yours" in out
          and "half-written" not in git(v, "log", "-p") and "orient-extras.sh held" not in out, out)

    # killed with the new version put down and its save not made
    home, pack = new_home()
    v = make_wiki(home)
    code, out = update(home, pack, v, before_closing=cut_at("commit", 1, before=True))
    check("an update killed just before its save", code == -9 and git(v, "show", "HEAD:VERSION") == "0.18.3", f"{code} {out}")
    lock = v / ".git" / "index.lock"
    lock.touch()
    os.utime(lock, (time.time() - 86400, time.time() - 86400))
    code, out = update(home, pack, v)
    check("    the next one, not saved either, does not leave the wiki on the new version",
          "REFUSED=1" in out and (v / "VERSION").read_text() == "0.18.3\n", out + (v / "VERSION").read_text())
    lock.rename(lock.with_name("index.lock.gone"))
    code, out = update(home, pack, v)
    check("    and the one that is saved says which version it came from, and saves it all",
          git(v, "log", "-1", "--format=%s") == "moblee: updated from 0.18.3 to 0.18.4" and git(v, "status", "--porcelain") == "",
          out + git(v, "log", "-1", "--format=%s") + git(v, "status", "--porcelain"))

    # killed in the middle of laying down the owner's extras file
    home, pack = new_home()
    v = make_wiki(home)
    (pack / "scripts" / "orient-extras.sh.example").write_text("# yours from here on, as Moblee lays it down\n")
    cut = 'cp() { : >> "$2"; head -c 9 "$1" >> "$2"; kill -9 0; }'
    code, out = bash(home, pack, v, OWNERS, HELPERS, cut, "ustep tools", EXTRAS)
    check("an update killed as it lays down the owner's extras file: no part of one is left in its place",
          code == -9 and not (v / "scripts" / "orient-extras.sh").exists(), f"{code} {out}")
    code, out = bash(home, pack, v, OWNERS, HELPERS, "ustep tools", EXTRAS, 'echo "ADDED=$EXTRAS_ADDED"')
    laid = v / "scripts" / "orient-extras.sh"
    check("    and the next one lays it down whole", "ADDED=1" in out and laid.exists() and laid.read_text().endswith("lays it down\n")
          and os.access(laid, os.X_OK) and "held changes" not in out and not list(v.rglob("*.moblee-new")), out)

    # the wiki named another way the next time
    for label, other in (("with a slash at the end", lambda v: f"{v}/"), ("in other capitals", lambda v: v.with_name("WIKI")),
                         ("through a link", lambda v: v.with_name("link")), ("with .. in it", lambda v: f"{v}/../wiki")):
        home, pack = new_home()
        v = make_wiki(home)
        v.with_name("link").symlink_to(v)
        git(v, "checkout", "-q", "--detach")
        update(home, pack, v)
        git(v, "checkout", "-q", "main")
        code, out = update(home, pack, other(v))
        check(f"an update after one that was not saved, the wiki named {label}", "held changes of yours" not in out
              and git(v, "status", "--porcelain") == "", out + git(v, "status", "--porcelain"))

    # what the update on another Mac did, arrived by sync, with no record here
    def arrived(more=""):
        home, pack = new_home()
        v = make_wiki(home)
        (pack / "scripts" / "patch-claude-md.py").write_text(PATCHER)
        (pack / "scripts" / "orient-extras.sh.example").write_text("# yours from here on\n")
        (v / "scripts" / "orient-extras.sh").write_text("# yours from here on\n" + more)
        with open(v / "CLAUDE.md", "a") as f:
            f.write("a rule of Moblee\n" + more)
        return home, pack, v

    home, pack, v = arrived()
    code, out = update(home, pack, v)
    check("what another Mac's update did to the rules file and the extras file is Moblee's, and is saved",
          "held changes of yours" not in out and git(v, "status", "--porcelain") == "", out + git(v, "status", "--porcelain"))
    home, pack, v = arrived("a line of my own\n")
    code, out = update(home, pack, v)
    check("    one line of the owner's in either makes it theirs", "CLAUDE.md held changes of yours" in out
          and "scripts/orient-extras.sh held changes of yours" in out and "my own" not in git(v, "log", "-p"), out)
    home, pack, v = arrived()
    git(v, "add", "-A")
    code, out = update(home, pack, v)
    check("    and an extras file an older update left staged is saved, not left staged for good",
          git(v, "status", "--porcelain") == "", out + git(v, "status", "--porcelain"))


# ------------------------------------------------------------------ history
def history():
    print("history")
    real = (PACK / "scripts" / "history-copy.py").read_text(encoding="utf-8")
    for label, piece in (("the updater", HISTORY), ("the installer", HISTORY_IN_INSTALL)):
        def go(*lines):
            home, pack = new_home()
            v = make_wiki(home)
            for line in lines[:-1]:   # the words the stand-in says are the real one's
                if line.split(": ")[0] not in real:
                    raise SystemExit(f"history-copy.py no longer says: {line}")
            (pack / "scripts" / "history-copy.py").write_text("".join(f"print({line!r})\n" for line in lines))
            code, out = bash(home, pack, v, f'VAULT_LOCATION="{v}"', piece, 'echo "WENT ON"')
            return out, diary_of(home)
        out, said = go("The copy of the wiki's history is being refreshed at this moment.", "@@moblee-history busy")
        check(f"{label}: a copy being made at that moment is said to be", "now" in out and "WENT ON" in out
              and "at this moment" in said, out + said)
        check("    and not to be missing", "not made" not in out and "No copy" not in out and "no copy" not in out
              and "NOT made" not in said, out + said)
        out, said = go("No copy of the wiki's history was made: there is not enough room.", "@@moblee-history skipped")
        check(f"{label}: one that was not made says why, on the screen and in the diary",
              "made" in out and ": there is not enough room.\n" in out and "tries again" in out
              and "NOT made" in said and "(there is not enough room)" in said and "WENT ON" in out, out + said)
        out, said = go("The copy of the wiki's history could not be refreshed: git stopped", "@@moblee-history failed")
        check("    one that failed does too", ": git stopped.\n" in out and "(git stopped)" in said, out + said)
        home, pack = new_home()
        v = make_wiki(home)
        (pack / "scripts" / "history-copy.py").write_text("raise SystemExit(1)\n")
        code, out = bash(home, pack, v, f'VAULT_LOCATION="{v}"', piece, 'echo "WENT ON"')
        check("    and one that says nothing stops nothing", "WENT ON" in out and "NOT made" in diary_of(home), out)


# ------------------------------------------------------------------ the next update
def next_update():
    print("the next update")

    def stopped():
        home, pack = new_home()
        v = make_wiki(home)
        git(v, "checkout", "-q", "--detach")
        update(home, pack, v)
        git(v, "checkout", "-q", "main")
        return home, pack, v

    home, pack, v = stopped()
    check("after a stop, Moblee's edits are there and unsaved", "CLAUDE.md" in git(v, "status", "--porcelain"))
    lines = [l.split("\t") for f in (home / ".config" / "moblee").glob("*update-left*/*") for l in f.read_text().splitlines()[1:]]
    check("    and each is on record as it was left and as it was last saved", len(lines) > 6 and all(
        now == git(v, "hash-object", "--no-filters", "--", name)
        and old == (git(v, "rev-parse", "-q", "--verify", f"HEAD:{name}") or "none") for now, old, name in lines), lines)
    code, out = update(home, pack, v)
    check("the next update does not call Moblee's own edits the owner's", "held changes of yours" not in out, out)
    check("    and saves them all", "REFUSED=0" in out and git(v, "status", "--porcelain") == "",
          git(v, "status", "--porcelain"))
    code, out = update(home, pack, v)
    check("    and the one after that has nothing to do", "nothing" in out and git(v, "status", "--porcelain") == "", out)

    home, pack, v = stopped()
    with open(v / "CLAUDE.md", "a") as f:
        f.write("a rule of my own\n")
    code, out = update(home, pack, v)
    check("one line of the owner's in the rules file since makes it theirs",
          "CLAUDE.md held changes of yours" in out and "CLAUDE.md" in git(v, "status", "--porcelain")
          and ".gitignore held changes" not in out, out)

    home, pack, v = stopped()
    (v / "CLAUDE.md").write_text("# Rules\nsaved by the owner meanwhile\n")
    git(v, "commit", "-qm", "the owner's own save", "--", "CLAUDE.md")
    (v / "CLAUDE.md").write_text("# Rules\na rule of Moblee\n")
    code, out = update(home, pack, v)
    check("nor is it Moblee's once the copy in the history has changed", "CLAUDE.md held changes of yours" in out, out)

    # the owner's own unsaved work before the stopped update stays theirs
    home, pack = new_home()
    v = make_wiki(home)
    with open(v / "CLAUDE.md", "a") as f:
        f.write("half-written, by the owner\n")
    git(v, "checkout", "-q", "--detach")
    update(home, pack, v)
    git(v, "checkout", "-q", "main")
    code, out = update(home, pack, v)
    check("work the owner had not saved before the stop is still theirs after it",
          "CLAUDE.md held changes of yours" in out and "half-written" not in git(v, "show", "HEAD:CLAUDE.md")
          and ".gitignore held changes" not in out, out)

    # another wiki on the same Mac is not taken for this one
    home, pack, v = stopped()
    for record in (home / ".config" / "moblee").glob("*update-left*/*"):
        record.write_text(record.read_text().replace("wiki\n", "wiki two\n", 1))
    code, out = update(home, pack, v)
    check("a record of another wiki counts for nothing here", "CLAUDE.md held changes of yours" in out, out)

    # nor does updating a second wiki lose the first one's record
    home, pack = new_home()
    first = make_wiki(home).rename(home.parent / "the first wiki")
    git(first, "checkout", "-q", "--detach")
    update(home, pack, first)
    git(first, "checkout", "-q", "main")
    update(home, pack, make_wiki(home))
    code, out = update(home, pack, first)
    check("a second wiki updated in between does not make the first one's edits the owner's",
          "held changes of yours" not in out and git(first, "status", "--porcelain") == "",
          out + git(first, "status", "--porcelain"))

    # a commit the gate refuses leaves everything staged, new pages among it
    home, pack = new_home()
    v = make_wiki(home)
    hook = v / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    update(home, pack, v)
    hook.rename(hook.with_name("pre-commit.off"))
    code, out = update(home, pack, v)
    check("after a refused commit the next update saves every page and file it left",
          "REFUSED=0" in out and git(v, "status", "--porcelain") == "", out + git(v, "status", "--porcelain"))
    check("    the owner's extras file it laid down among them",
          "scripts/orient-extras.sh" in git(v, "ls-tree", "-r", "--name-only", "HEAD"))

    # the rules file renamed by an update that could not be saved
    for mine in ("", "a rule of my own\n"):
        home, pack = new_home()
        v = make_wiki(home)
        git(v, "mv", "CLAUDE.md", "AGENTS.md")
        git(v, "commit", "-qm", "for ChatGPT")
        git(v, "checkout", "-q", "--detach")
        # renamed in the middle of the run, as update.sh does it: a rename that was
        # staged before the run began would be the owner's own work
        code, out = update(home, pack, v, before_steps='git -C "$VAULT" mv -- AGENTS.md CLAUDE.md', before_closing="RULES_RENAMED=1")
        check("an update that renamed the rules file, and could not be saved, runs to its end", "REFUSED=1" in out, out)
        git(v, "checkout", "-q", "main")
        with open(v / "CLAUDE.md", "a") as f:
            f.write(mine)
        code, out = update(home, pack, v)
        names = git(v, "ls-tree", "--name-only", "HEAD").split("\n")
        if mine:
            check("a rename left unsaved, with a rule of the owner's added since: neither name is saved without the other",
                  "AGENTS.md" in names and "CLAUDE.md" not in names, f"{names} {out}")
        else:
            check("a rename left unsaved is saved whole by the next update",
                  "CLAUDE.md" in names and "AGENTS.md" not in names and git(v, "status", "--porcelain") == "", f"{names} {out}")

    # one word of the owner's in a page makes the page theirs, and that is said
    home, pack, v = stopped()
    page = v / "wiki" / "Wiki Operations" / "What Your Wiki Can Do.md"
    mine = v / "wiki" / "Index.md"
    with open(mine, "a") as f:
        f.write("a line of my own\n")
    code, out = update(home, pack, v)
    check("a page the owner has added to since is left for them",
          "a line of my own" not in git(v, "show", "HEAD:wiki/Index.md") and "wiki/Index.md" in git(v, "status", "--porcelain"),
          git(v, "status", "--porcelain"))
    check("    which is said, and nothing else is held up", "wiki/Index.md has changed since the last update" in out
          and git(v, "status", "--porcelain").count("\n") == 0, out + git(v, "status", "--porcelain"))
    code, out = update(home, pack, v)
    check("    and said again while it is so", "wiki/Index.md has changed since the last update" in out, out)
    git(v, "commit", "-qam", "the owner's own save")
    code, out = update(home, pack, v)
    check("    and no more once they have saved it", "has changed since" not in out, out)


# ------------------------------------------------------------------ read back
def read_back():
    """The two scripts each had cases of their own for the line that names the
    wiki, both right, and did not agree with each other. Here the run is
    written by the updater's own lines and read by the check-up's."""
    print("read back")
    home, pack = new_home()
    v = make_wiki(home).rename(home.parent / "Sam Wiki")
    other = make_wiki(home)
    (home.parent / "link").symlink_to(v)
    lock = v / ".git" / "index.lock"
    lock.touch()
    bash(home, pack, v, VERSION)          # the heading, the mark and "from version"
    code, out = update(home, pack, v)     # and the closing of the same run
    was = os.environ.get("HOME", "")
    os.environ["HOME"] = str(home)
    try:
        spec = importlib.util.spec_from_file_location("doctor_reads_back", PACK / "scripts" / "moblee-doctor.py")
        doctor = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(doctor)
    finally:
        os.environ["HOME"] = was

    def told(wiki):
        f = doctor.Findings()
        doctor.check_diary(f, wiki)
        return [(r["level"], r["guide"], r["text"]) for r in f.rows]
    for named in (v, home.parent / "link", home.parent / "sam wiki"):
        said = told(named)
        check(f"an update that could not be saved is told of its own wiki, named as {named.name!r}",
              len(said) == 1 and said[0][1] == "F34" and "another program was using the history" in said[0][2], said)
    check("    with the version the wiki stays on, and that the update is to be run again",
          bool(said) and "stays on Moblee 0.18.3" in said[0][2] and "run the update again" in said[0][2], said)
    check("    and nothing is said of another wiki", told(other) == [], told(other))
    left = [n for n in ("scripts/tool.py", "scripts/orient-extras.sh")]
    for named in (v, home.parent / "link", home.parent / "sam wiki"):
        check(f"    and what it left is known for Moblee's, named as {named.name!r}",
              doctor.moblees_own(named, left) == len(left), doctor.moblees_own(named, left))
    bash(home, pack, other, VERSION)
    update(home, pack, other)
    check("another wiki's good run after it is told of that one",
          [(a, b) for a, b, _ in told(other)] == [("OK", None)], told(other))
    check("    and does not hide the one that was not saved", [b for _, b, _ in told(v)] == ["F34"], told(v))
    lock.rename(lock.with_name("index.lock.gone"))
    bash(home, pack, v, VERSION)
    code, out = update(home, pack, v)
    check("and the update run again, saved this time, clears it",
          "REFUSED=0" in out and [(a, b) for a, b, _ in told(v)] == [("OK", None)], told(v))


diary()
dashboard()
version()
version_in_install()
saving()
theirs()
for_ever()
capitals()
links()
killed()
history()
next_update()
read_back()
print(f"\n{passed} passed, {len(failed)} failed. Practice folder, left in place: {ROOT}")
for f in failed:
    print("  - " + f)
sys.exit(1 if failed else 0)
