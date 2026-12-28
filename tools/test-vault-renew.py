#!/usr/bin/env python3
"""The `vault` command an earlier Moblee put in ~/.zshrc is brought up to date
(renew_vault_command() in safety/install-safety.py, 0.18.4), and only where it
is word for word what a published Moblee wrote.

    python3 tools/test-vault-renew.py
    python3 tools/test-vault-renew.py --installer <another copy of it>

The two published texts are in update-test/fixtures/. Each case has a home
folder of its own in the temporary folder, and HOME is set inside it before the
installer is loaded; the real home is never read. No other program is started.
The folder is left in place and named at the end.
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
ROOT = Path(tempfile.mkdtemp(prefix="moblee-vault-renew-"))
FIXTURES = PACK / "tools" / "update-test" / "fixtures"
OLDEST = (FIXTURES / "vault-command-0.1-to-0.8.1.txt").read_bytes()
OLDER = (FIXTURES / "vault-command-0.9.0-to-0.18.3.txt").read_bytes()
NOW = (PACK / "scripts" / "vault.sh").read_bytes()
BEGIN, END = b"# >>> moblee vault function >>>\n", b"# <<< moblee vault function <<<\n"
BEFORE = "export PATH=/x:$PATH   \n# café\n\n\n".encode()
AFTER = b"\nalias ll='ls -l'\n\n# no line ending after this"
passed, failed, count = 0, [], 0


def check(what, ok, note=""):
    global passed
    if ok:
        passed += 1
        print(f"  ok    {what}")
    else:
        failed.append(what)
        print(f"  FAIL  {what}  [{str(note)[:300]}]")


def by_installer(text):       # as install.sh wrote it, to 0.5
    return b"\n" + BEGIN + text + END


def by_checklist(text):       # as moblee-setup.py has written it since 0.6
    return b"\n" + BEGIN + text + b"\n" + END


def go(data, bits=0o644, dry_run=False, link=False, meanwhile=None):
    """(what was said, ~/.zshrc, the home folder) after one run"""
    global count
    count += 1
    home = ROOT / f"home-{count}"
    home.mkdir()
    os.environ["HOME"] = str(home)
    for name in ("CODEX_HOME", "MOBLEE_BACKUP"):   # never this Mac's own
        os.environ.pop(name, None)
    spec = importlib.util.spec_from_file_location(f"safety_{count}", INSTALLER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    zshrc = home / ".zshrc"
    if data is not None:
        real = home / "my zshrc" if link else zshrc
        real.write_bytes(data)
        real.chmod(bits)
        if link:
            zshrc.symlink_to(real)
    if meanwhile is not None:
        own = mod.backup

        def saved_meanwhile(path, stamp, name=None):
            kept = own(path, stamp, name)
            zshrc.write_bytes(meanwhile)
            return kept

        mod.backup = saved_meanwhile

    def run(stamp="20260102-100000"):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            getattr(mod, "renew_vault_command", lambda *_a: None)(stamp, dry_run)
        return said.getvalue()

    go.again, go.module = run, mod
    return run(), zshrc, home


def left_alone(what, data, **how):
    said, zshrc, home = go(data, **how)
    kept = list((home / ".config").rglob("*zshrc*")) if (home / ".config").exists() else []
    check(what, zshrc.read_bytes() == data and said == "" and not kept, said or kept)


for name, text, wrote in (("0.1 to 0.5, by the installer", OLDEST, by_installer),
                          ("0.6 to 0.8.1, by the checklist", OLDEST, by_checklist),
                          ("0.9.0 to 0.18.3, by the checklist", OLDER, by_checklist),
                          ("0.9.0 to 0.18.3, by an installer that wrote it the first way", OLDER, by_installer)):
    data = BEFORE + wrote(text) + AFTER
    said, zshrc, home = go(data)
    check(f"the command as {name} wrote it is brought up to date, and nothing around it changes",
          zshrc.read_bytes() == BEFORE + by_checklist(NOW) + AFTER, zshrc.read_bytes()[-200:])
kept = home / ".config" / "moblee" / "backups" / "20260102-100000" / ".zshrc"
check("the file as it was is kept with Moblee's other copies", kept.is_file() and kept.read_bytes() == data)
check("the owner is told in one line", said.count("\n") == 1 and "vault command in Terminal" in said, said)
check("a second run says nothing and changes nothing",
      go.again("20260103-100000") == "" and zshrc.read_bytes() == BEFORE + by_checklist(NOW) + AFTER)
check("and nothing is left beside the file", sorted(p.name for p in home.iterdir()) == [".config", ".zshrc"],
      list(home.iterdir()))
said, zshrc, home = go(by_checklist(OLDER)[1:])
check("a file that holds nothing else, the block on its first line", zshrc.read_bytes() == by_checklist(NOW)[1:])

old = BEFORE + by_checklist(OLDER) + AFTER
said, zshrc, home = go(old, bits=0o600, link=True)
check("a file kept elsewhere behind a link stays there, with the permissions it had",
      zshrc.is_symlink() and (home / "my zshrc").read_bytes() == BEFORE + by_checklist(NOW) + AFTER
      and (home / "my zshrc").stat().st_mode & 0o777 == 0o600)
said, zshrc, home = go(old, dry_run=True)
check("a dry run says what it would do, and does nothing", zshrc.read_bytes() == old and said.startswith("Would "), said)
mine = old + b"\n# saved just then\n"
said, zshrc, home = go(old, meanwhile=mine)
check("a file saved by the owner at that moment is left as they saved it, for the next update",
      zshrc.read_bytes() == mine and said == "", said)

left_alone("one word of the owner's in the block, and it is left", old.replace(b"Ready.", b"Ready, me."))
left_alone("so is one with a space added at the end of a line", old.replace(b"vault() {\n", b"vault() { \n"))
left_alone("so is one with a line added before the end mark", old.replace(END, b"echo hello\n" + END))
left_alone("a block with no end mark is left", old.replace(END, b""))
left_alone("a file with the block twice is left, since which one runs is the owner's doing",
           BEFORE + by_checklist(OLDER) + by_checklist(OLDER))
left_alone("the command pasted in by hand, with no marks round it, is left", BEFORE + OLDER + AFTER)
left_alone("marks inside a longer line are not marks", old.replace(BEGIN, b"echo '" + BEGIN))
left_alone("a file with Windows line endings is left", old.replace(b"\n", b"\r\n"))
left_alone("a file that is not plain text is left", b"\xff\xfe" + old)
left_alone("this Moblee's own command is left as it is", BEFORE + by_checklist(NOW) + AFTER)
left_alone("a file without the command is left", BEFORE + AFTER)
# the safety step's own way in, as an update runs it, with the parts that are
# not about this command left out
for assistant in ("claude", "chatgpt"):
    go(None)
    home = Path(os.environ["HOME"])
    (home / ".zshrc").write_bytes(old)
    (home / "vault" / "wiki").mkdir(parents=True)
    (home / "vault" / "CLAUDE.md").write_text("# Rules\n")
    mod = go.module
    mod.claude_branch = lambda *_a: None
    mod.chatgpt_branch = lambda *_a: 0
    argv, sys.argv = sys.argv, ["install-safety.py", "--vault", str(home / "vault"), "--assistant", assistant]
    said = io.StringIO()
    try:
        with contextlib.redirect_stdout(said):
            mod.main()
    except (SystemExit, Exception) as exc:   # what is left out may stop it further on
        said.write(f" stopped: {exc!r}")
    finally:
        sys.argv = argv
    check(f"the safety step does it at every update, for a wiki used with {assistant}",
          (home / ".zshrc").read_bytes() == BEFORE + by_checklist(NOW) + AFTER, said.getvalue()[-300:])

said, zshrc, home = go(None)
check("with no ~/.zshrc, none is made", said == "" and not zshrc.exists())
check("this Moblee's text is not one of those to be replaced", NOW not in (OLDEST, OLDER) and b"rm -f" not in NOW)

print(f"\n{passed} passed, {len(failed)} failed. Practice folder, left in place: {ROOT}")
for f in failed:
    print("  - " + f)
sys.exit(1 if failed else 0)
