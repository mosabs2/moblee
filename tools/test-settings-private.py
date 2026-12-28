#!/usr/bin/env python3
"""Claude's settings files, left open to a Mac's other accounts by an earlier
Moblee, are made private again (make_private_again() in safety/install-safety.py,
0.18.4), and only where Moblee's own kept copy shows they were private.

    python3 tools/test-settings-private.py
    python3 tools/test-settings-private.py --installer <another copy of it>

Each case has a home folder of its own in the temporary folder, and HOME is set
inside it before the installer is loaded. The real home is never read. The
folder is left in place and named at the end.
"""
import argparse
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--installer", default=str(PACK / "safety" / "install-safety.py"))
INSTALLER = Path(ap.parse_args().installer)
ROOT = Path(tempfile.mkdtemp(prefix="moblee-settings-private-"))
passed, failed, count = 0, [], 0
# odd spacing, no last line ending: a file that was written again would show it
WORDS = b'{"theme":   "dark",\n "env": {"KEY": "caf\xc3\xa9"}}'


def check(what, ok, note=""):
    global passed
    if ok:
        passed += 1
        print(f"  ok    {what}")
    else:
        failed.append(what)
        print(f"  FAIL  {what}  [{str(note)[:300]}]")


def mode(p):
    return oct(p.stat().st_mode & 0o777)


class Home:
    def __init__(self):
        global count
        count += 1
        self.dir = ROOT / f"home-{count}"
        self.backups = self.dir / ".config" / "moblee" / "backups"
        self.backups.mkdir(parents=True)
        (self.dir / ".claude").mkdir()
        self.settings = self.dir / ".claude" / "settings.json"
        self.state = self.dir / ".claude.json"
        os.environ["HOME"] = str(self.dir)
        spec = importlib.util.spec_from_file_location(f"safety_{count}", INSTALLER)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)

    def live(self, path, bits, words=WORDS):
        path.write_bytes(words)
        path.chmod(bits)

    def kept(self, stamp, name, bits):
        (self.backups / stamp / name).parent.mkdir(parents=True, exist_ok=True)
        self.live(self.backups / stamp / name, bits, b"{}")

    def run(self, dry_run=False):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            getattr(self.mod, "make_private_again", lambda _dry: None)(dry_run)
        return said.getvalue()


def left_alone(what, h, said, path=None, bits="0o644"):
    path = path or h.settings
    check(what, mode(path) == bits and said == "" and path.read_bytes() == WORDS, f"{mode(path)} {said}")


h = Home()
h.live(h.settings, 0o644)
h.live(h.state, 0o644)
h.kept("20260101-100000", "settings.json", 0o644)
h.kept("20260102-100000", "settings.json", 0o600)
h.kept("20260102-100000", ".claude.json", 0o600)
said = h.run(dry_run=True)
check("a dry run says what it would do, and does nothing",
      "Moblee would close" in said and mode(h.settings) == "0o644", said)
said = h.run()
check("an open file with a private kept copy is made private again",
      mode(h.settings) == "0o600" and mode(h.state) == "0o600", f"{mode(h.settings)} {mode(h.state)}")
check("the owner is told in one line, naming both files",
      said.count("\n") == 1 and "~/.claude/settings.json and ~/.claude.json" in said, said)
check("the contents are byte for byte the same", h.settings.read_bytes() == h.state.read_bytes() == WORDS)
check("a second run says nothing", h.run() == "" and mode(h.settings) == "0o600")
h.settings.chmod(0o644)
left_alone("and a file the owner opens up afterwards stays open", h, h.run())

h = Home()
h.live(h.settings, 0o644)
h.kept("20260101-100000", "settings.json", 0o600)
h.kept("20260102-100000", "settings.json", 0o644)
said = h.run()
check("a file opened up by one update and kept open by the next is made private again",
      mode(h.settings) == "0o600" and said.count("\n") == 1, said)

h = Home()
h.live(h.settings, 0o644)
h.kept("20260101-100000", "settings.json", 0o644)
h.kept("20260102-100000", "settings.json", 0o644)
left_alone("a file that was open in every kept copy is left", h, h.run())

h = Home()
h.live(h.settings, 0o644)
left_alone("a file with no kept copy is left", h, h.run())

h = Home()
h.live(h.settings, 0o644)
h.kept("20260102-100000", "dashboard/settings.json", 0o600)
h.kept("20260102-100000", ".claude/settings.json", 0o600)
h.kept("20260102-100000", "settings.json.before-stopping-old-actions", 0o600)
left_alone("another file of that name, kept from inside the wiki, is not taken for it", h, h.run())

h = Home()
h.live(h.settings, 0o644)
h.kept("20260102-100000", "settings.json", 0o600)
h.kept("put here by hand", "settings.json", 0o600)
left_alone("a copy in a folder with no date leaves it in doubt, so the file is left", h, h.run())

h = Home()
h.live(h.settings, 0o644)
h.live(h.dir / "elsewhere", 0o600)
(h.backups / "20260102-100000").mkdir()
os.symlink(h.dir / "elsewhere", h.backups / "20260102-100000" / "settings.json")
left_alone("a kept copy that is only a link proves nothing, so the file is left", h, h.run())

h = Home()
real = h.dir / "my settings" / "claude.json"
real.parent.mkdir()
h.live(real, 0o644)
os.symlink(real, h.settings)
h.kept("20260102-100000", "settings.json", 0o600)
said = h.run()
check("a file kept elsewhere behind a link is made private, and the link stays",
      h.settings.is_symlink() and os.readlink(h.settings) == str(real) and mode(real) == "0o600"
      and real.read_bytes() == WORDS and "~/.claude/settings.json" in said, f"{mode(real)} {said}")

h = Home()
local = h.dir / "settings.local.json"
h.live(local, 0o644)
h.kept("20260102-100000", "settings.local.json", 0o600)
left_alone("the wiki's own rules file is left: its copy does not say which wiki's it is", h, h.run(), local)

h = Home()
h.live(h.settings, 0o600)
h.kept("20260102-100000", "settings.json", 0o600)
left_alone("a file that is private already is not spoken of", h, h.run(), bits="0o600")

# the whole Claude step, as an update runs it: asked before this run's own copy
h = Home()
h.live(h.settings, 0o644, b"{}")
h.kept("20260102-100000", "settings.json", 0o600)
vault = h.dir / "wiki-vault"
(vault / "wiki").mkdir(parents=True)
h.mod.runtime_ready = lambda *_a: False   # no runtime folder is laid down here
said = io.StringIO()
with contextlib.redirect_stdout(said):
    h.mod.claude_branch(vault, h.mod.load_json(h.settings), "20260103-100000", False)
kept = h.backups / "20260103-100000" / "settings.json"
check("the whole step makes the file private before it keeps a copy, and leaves it private",
      mode(h.settings) == "0o600" and kept.is_file() and mode(kept) == "0o600"
      and said.getvalue().startswith("Moblee has closed") and b"bash-guard" in h.settings.read_bytes(),
      f"{mode(h.settings)} {said.getvalue()}")

# Moblee's own folder, where the kept copies and the records are
h = Home()
own = h.backups.parent
own.chmod(0o755)
h.mod.close_own_folder(True)
check("a dry run leaves Moblee's own folder as it is", mode(own) == "0o755", mode(own))
h.mod.close_own_folder(False)
check("Moblee's own folder, with the copies in it, is closed to the Mac's other accounts",
      mode(own) == "0o700", mode(own))
elsewhere = h.dir / "kept elsewhere"
elsewhere.mkdir()
elsewhere.chmod(0o755)
os.symlink(elsewhere, h.dir / "linked")
h.mod.BACKUP_ROOT = h.dir / "linked" / "backups"
h.mod.close_own_folder(False)
check("a folder that is a link is left as it is", mode(elsewhere) == "0o755", mode(elsewhere))

print(f"\n{passed} passed, {len(failed)} failed. Practice folder, left in place: {ROOT}")
for f in failed:
    print("  - " + f)
sys.exit(1 if failed else 0)
