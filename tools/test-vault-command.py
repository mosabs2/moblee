#!/usr/bin/env python3
"""Tests for scripts/vault.sh, the `vault` command an owner may type in Terminal.

    python3 tools/test-vault-command.py

(0.18.4) The command took away .git/index.lock without looking whether a git
command was using it, and its `git add .` recorded a folder with a history of
its own as a bare marker. Each case is a throwaway practice wiki under $TMPDIR
with a pretend home folder, and the command run in zsh as Terminal runs it,
without this Mac's own zsh settings. Nothing is deleted; the practice wikis are
left where they are.

Prints a pass/fail table and exits non-zero on any failure.
"""
import fcntl
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
SCRIPT = PACK / "scripts" / "vault.sh"
ROWS = []


def check(label, passed, note=""):
    ROWS.append(("PASS" if passed else "FAIL", label, " ".join(str(note).split())[:150]))


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def env_for(home, vault):
    env = dict(os.environ, HOME=str(home), MOBLEE_VAULT_DIR=str(vault), GIT_CONFIG_NOSYSTEM="1",
               MOBLEE_LOCK_WAIT="2")
    env.pop("ZDOTDIR", None)
    return env


def g(where, home, *args):
    return subprocess.run(["git", "-C", str(where), "-c", "core.quotepath=false", *args], capture_output=True,
                          text=True, env=env_for(home, where), timeout=60).stdout


def new_wiki(name):
    root = Path(tempfile.mkdtemp(prefix="vault-command-%s-" % name, dir=os.environ.get("TMPDIR") or None))
    vault, home = root / "Practice Wiki", root / "home"
    home.mkdir()
    write(vault / "wiki" / "Index.md", "# Index\n")
    begin(vault, home)
    return vault, home


def begin(folder, home):
    g(folder, home, "init", "-q", "-b", "main")
    g(folder, home, "config", "user.email", "practice@example.invalid")
    g(folder, home, "config", "user.name", "Practice")
    g(folder, home, "add", "-A")
    g(folder, home, "commit", "-q", "-m", "the first save")


def vault_command(vault, home):
    done = subprocess.run(["/bin/zsh", "-f", "-c", "source '%s'; vault" % SCRIPT], capture_output=True, text=True,
                          env=env_for(home, vault), timeout=120)
    return done.returncode, done.stdout + done.stderr


def saves(vault, home):
    return len(g(vault, home, "log", "--format=%H").split())


def main():
    vault, home = new_wiki("plain")
    write(vault / "wiki" / "Página [1].md", "# Page\n")
    code, out = vault_command(vault, home)
    check("with nothing in the way it saves, as before",
          code == 0 and saves(vault, home) == 2 and g(vault, home, "status", "--porcelain") == "", out[-150:])

    for name, age in (("live", 0), ("old", 3 * 3600)):
        vault, home = new_wiki(name)
        write(vault / "wiki" / "Pond.md", "# Pond\n")
        lock = vault / ".git" / "index.lock"
        write(lock, "held\n")
        when = time.time() - age
        os.utime(lock, (when, when))
        code, out = vault_command(vault, home)
        check("a lock %s is left where it is" % ("in use" if name == "live" else "left behind"),
              lock.exists() and lock.read_text() == "held\n", out[-150:])
        check("and nothing is saved, which it says", code != 0 and saves(vault, home) == 1
              and "othing was saved" in out, out[-200:])
        if name == "live":
            check("one in use is called that", "still running" in out and "left behind" not in out, out[-200:])
        else:
            check("one left behind is told in the check-up's words",
                  "A lock file left behind by a git command that is no longer running is stopping every save in this "
                  "wiki" in " ".join(out.split()) and ".git/index.lock" in out, out[-300:])

    vault, home = new_wiki("long-save")
    write(vault / "wiki" / "Pond.md", "# Pond\n")
    lock = vault / ".git" / "index.lock"
    write(lock, "held\n")
    when = time.time() - 3 * 3600
    os.utime(lock, (when, when))
    with (vault / ".git" / "turn-end-commit.lock").open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        code, out = vault_command(vault, home)
    check("an old lock while an end-of-reply save is running is not called left behind",
          code != 0 and lock.exists() and "still running" in out and "left behind" not in out, out[-200:])

    vault, home = new_wiki("goes")
    write(vault / "wiki" / "Pond.md", "# Pond\n")
    lock = vault / ".git" / "index.lock"
    write(lock, "held\n")
    running = subprocess.Popen(["/bin/zsh", "-f", "-c", "source '%s'; vault" % SCRIPT], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, env=dict(env_for(home, vault), MOBLEE_LOCK_WAIT="20"))
    time.sleep(1.5)
    held = not saves(vault, home) == 2
    if lock.exists():
        os.rename(lock, vault / ".git" / "index.lock.finished")
    code = running.wait(timeout=60)
    check("it waits for a lock in use, and saves once that has gone", held and code == 0 and saves(vault, home) == 2)

    vault, home = new_wiki("nested")
    write(vault / "apps" / "old one" / "server.py", "one\n")
    begin(vault / "apps" / "old one", home)
    g(vault, home, "add", "apps/old one")
    g(vault, home, "commit", "-q", "-m", "a marker from before")
    was = g(vault, home, "ls-tree", "HEAD", "apps/old one")
    write(vault / "apps" / "old one" / "server.py", "two\n")
    g(vault / "apps" / "old one", home, "commit", "-q", "-a", "-m", "its own second save")
    write(vault / "apps" / "seeds [1]" / "server.py", "seeds\n")
    begin(vault / "apps" / "seeds [1]", home)
    write(vault / "wiki" / "Pond.md", "# Pond\n")
    code, out = vault_command(vault, home)
    tree = g(vault, home, "ls-tree", "-r", "HEAD")
    check("a folder with a history of its own is not recorded as a marker",
          code == 0 and "seeds" not in tree and "wiki/Pond.md" in tree, tree)
    check("and a marker already there is not moved", bool(was) and was in tree, tree)
    before = saves(vault, home)
    code, out = vault_command(vault, home)
    check("with only such folders left it says there is nothing to save, and does not fail",
          code == 0 and saves(vault, home) == before and "failed" not in out, out[-300:])

    width = max(len(r[1]) for r in ROWS)
    for status, label, note in ROWS:
        print("%-4s %-*s %s" % (status, width, label, note))
    bad = len([r for r in ROWS if r[0] == "FAIL"])
    print("\n%d passed, %d failed, of %d." % (len(ROWS) - bad, bad, len(ROWS)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
