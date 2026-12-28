#!/usr/bin/env python3
"""Tests for the steps in field guide F45 for a folder whose files are in no history.

    python3 tools/test-marker-steps.py

(0.18.4) The wiki's history holds a bare marker for a folder that once had a
history of its own, and that history has since been taken out of the folder. The
guide has the owner type one git command in Terminal, which takes the marker out
of git's list and touches nothing on the disk, and says the next end-of-reply
save then takes the files. This does exactly that in a practice wiki under
$TMPDIR, and is a suite of its own because the delete guard stops an assistant
from running that command, here as in an owner's wiki.

Prints a pass/fail table and exits non-zero on any failure.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
SAVE = PACK / "scripts" / "turn-end-commit.py"
ROWS = []


def check(label, passed, note=""):
    ROWS.append(("PASS" if passed else "FAIL", label, " ".join(str(note).split())[:150]))


def main():
    root = Path(tempfile.mkdtemp(prefix="marker-steps-", dir=os.environ.get("TMPDIR") or None))
    vault, home = root / "Practice Wiki", root / "home"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), MOBLEE_VAULT=str(vault), GIT_CONFIG_NOSYSTEM="1")
    for name in ("MOBLEE_TURN_END_STATE", "MOBLEE_TURN_END_LOG"):
        env.pop(name, None)

    def g(where, *args):
        done = subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True, env=env, timeout=60)
        return done.stdout + done.stderr

    def begin(folder):
        g(folder, "init", "-q", "-b", "main")
        g(folder, "config", "user.email", "practice@example.invalid")
        g(folder, "config", "user.name", "Practice")
        g(folder, "add", "-A")
        g(folder, "commit", "-q", "-m", "the first save")

    def save():
        done = subprocess.run([sys.executable, str(SAVE), "--now"], input=json.dumps({"session_id": "s"}),
                              capture_output=True, text=True, env=env, timeout=120)
        return json.loads(done.stdout)

    for folder, inside in (("apps/seeds", ("server.py", "data/list one.json")), ("notes [old]", ("a.md",))):
        vault = root / ("Practice Wiki " + folder.split("/")[-1])
        env["MOBLEE_VAULT"] = str(vault)
        (vault / "wiki").mkdir(parents=True)
        (vault / "wiki" / "Index.md").write_text("# Index\n")
        for name in inside:
            (vault / folder / name).parent.mkdir(parents=True, exist_ok=True)
            (vault / folder / name).write_text("kept\n")
        begin(vault / folder)
        begin(vault)
        check("%s: the history holds a marker and no files" % folder,
              "160000" in g(vault, "ls-files", "-s") and inside[0] not in g(vault, "ls-files"))
        os.rename(vault / folder / ".git", root / ("history of " + folder.replace("/", " ")))
        record = save()
        check("%s: until the step is taken the save says it could not save them" % folder,
              record["state"] == "held" and record["markers"] == [folder], record["state"])
        said = g(vault, "rm", "--cached", "--", folder)
        check("%s: git's answer speaks of the folder" % folder, said.strip() == "rm '%s'" % folder, said)
        check("%s: every file is still on the disk" % folder,
              all((vault / folder / name).read_text() == "kept\n" for name in inside))
        record = save()
        tree = g(vault, "-c", "core.quotepath=false", "ls-tree", "-r", "--name-only", "HEAD").splitlines()
        check("%s: the next save takes the files, and nothing is left" % folder,
              record["state"] == "committed" and record["markers"] == [] and g(vault, "status", "--porcelain") == ""
              and all("%s/%s" % (folder, name) in tree for name in inside), "%s %s" % (record["state"], tree))
        check("%s: and the earlier save keeps its marker" % folder, "160000" in g(vault, "ls-tree", "-r", "HEAD~1"))

    for status, label, note in ROWS:
        print("%-4s %-75s %s" % (status, label, note))
    bad = len([r for r in ROWS if r[0] == "FAIL"])
    print("\n%d passed, %d failed, of %d." % (len(ROWS) - bad, bad, len(ROWS)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
