#!/usr/bin/env python3
"""moblee-run.py - check Moblee's own files, then run one of them.

(0.17.0) The code that runs on its own, at the end of every reply, when a
conversation starts and at every commit, used to run from inside the wiki. The
assistant may change a file in the wiki without asking, so one bad edit there
became code that ran every turn. That code now lives outside the wiki, in

    ~/Library/Application Support/Moblee/runtime/<version>/

beside this launcher and a list of what each file should be (manifest.json,
SHA-256 of every file). The installer and the updater put the folder there
(scripts/install-runtime.py in the Moblee folder). Every hook goes through this
launcher, and the launcher checks what that hook depends on before it runs
anything: the launcher itself, the hook's own script and git's hooks/ folder.
A change anywhere else (another hook's script, or Claude's own additions in
claude-mods/, which Claude reads and this launcher never runs) does not stop
it; the check-up reports those. A file that does not match is not run, and the
owner is told in one plain line to press Check my wiki in the Moblee app.

How the hooks call it:

    moblee-run.py <wiki>/scripts/turn-end-commit.py     the end-of-reply save (Stop)
    moblee-run.py <wiki>/scripts/first-days.py          the first-week tour (SessionStart)
    moblee-run.py <wiki>/scripts/tutor.py               the tutor's weekly tip (SessionStart)
    moblee-run.py --soft <wiki>/scripts/vault-gate.py   the commit gate (git pre-commit)

The path names which wiki and which script, in the same words a hook used
before 0.17.0, so that everything that reads the hook entries still knows which
wiki a hook belongs to. The copy that runs is always the one beside this
launcher, never the one in the wiki. The wiki is passed on as MOBLEE_VAULT,
unless that is set already (the check-up's proof sets it to a practice wiki).

    moblee-run.py --check            check Moblee's own files only; exit 0 when they
                                     all match (a change in Claude's own additions
                                     is printed on lines of its own, and does not
                                     change the answer)
    moblee-run.py --job <pin file>   run a switched-on job, after checking this
                                     launcher and the files that were pinned when
                                     it was switched on

--soft makes a refusal exit 0: a commit gate that cannot be checked lets the
commit through unchecked, as it did before when the gate was missing, rather
than stopping every save. The end-of-reply save and the tour exit 1 on a
refusal, which Claude shows as one line and does not treat as a reason to stop.

Standard-library Python only; works on the Mac's own Python 3.9.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(os.path.realpath(__file__)).parent
MANIFEST = HERE / "manifest.json"

# What may be run, and what each is called when the owner is told about it.
RUNNABLE = {
    "turn-end-commit.py": "end-of-reply save",
    "first-days.py": "first-week tour",
    "tutor.py": "tutor's weekly tip",
    "vault-gate.py": "commit gate",
}
FIX = "Press Check my wiki in the Moblee app, which says how to put them back."
JOB_FIX = ("Look at what changed. If you want the change, press Switch on again on the job's tile "
           "in the Moblee app.")
# Claude's own additions, read by Claude itself and never run by this launcher:
# a change there is reported by the check-up on a list of its own, and does not
# stop the save, the tour, the tip or the gate.
MODS = "claude-mods/"


def core_only(rel: str) -> bool:
    return not rel.startswith(MODS)


def for_hook(name: str):
    """(0.17.0) What one hook depends on: this launcher, its own script, and
    git's hooks. A change anywhere else (another hook's script, Claude's own
    additions) is not a reason to stop this one."""
    return lambda rel: rel in ("moblee-run.py", name) or rel.startswith("hooks/")


def for_job(rel: str) -> bool:
    """A switched-on job runs its own files, checked against its pin; of
    Moblee's it needs only this launcher."""
    return rel == "moblee-run.py"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def check_runtime(wanted=core_only, needs: tuple = ()) -> list:
    """Every way in which this folder differs from its manifest, in plain
    words, for the files `wanted` picks out (by default all but Claude's own
    additions). An empty list means every one of them is there and matches.
    `needs` names files the list must hold. Files not on the list are not
    looked at: Claude writes its own type files into the folder it reads a
    mod from."""
    try:
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        files = data["files"]
        if not isinstance(files, dict) or not files:
            raise ValueError("no files listed")
    except (OSError, ValueError, KeyError, TypeError):
        return ["the list of Moblee's files (manifest.json) is missing or does not read"]
    problems = []
    if "moblee-run.py" not in files:
        problems.append("the list does not name this launcher")
    for rel in needs:
        if rel not in files:
            problems.append(f"the list does not name {rel}")
    for rel, want in sorted(files.items()):
        if not isinstance(rel, str) or not wanted(rel):
            continue
        p = HERE / rel
        if ".." in Path(rel).parts or Path(rel).is_absolute():
            problems.append(f"the list names a file outside the folder ({rel})")
            continue
        try:
            got = sha256(p)
        except OSError:
            problems.append(f"{rel} is missing")
            continue
        if got != want:
            problems.append(f"{rel} has changed")
    return problems


def say(line: str) -> None:
    try:
        print(line, file=sys.stderr, flush=True)
    except OSError:
        pass


def run_hook(target: str, rest: list, soft: bool) -> int:
    named = Path(target)
    name = named.name
    what = RUNNABLE.get(name)
    if what is None or named.parent.name != "scripts":
        say(f"moblee-run.py: {target} is not something Moblee runs.")
        return 0 if soft else 1
    problems = check_runtime(for_hook(name), needs=(name,))
    if problems:
        say(f"Moblee did not run its {what}: its own files outside the wiki have changed "
            f"({problems[0]}). {FIX}")
        return 0 if soft else 1
    vault = named.parent.parent
    os.environ.setdefault("MOBLEE_VAULT", str(vault))
    script = HERE / name
    os.execv(sys.executable, [sys.executable, str(script), *rest])
    return 1   # not reached


def record_refusal(app: Path, message: str) -> None:
    """Leave the refusal where the Moblee app reads a job's last run, so the
    tile says it. A record that cannot be written is not a reason to fail."""
    state = app / "state"
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    try:
        if state.is_symlink():
            return
        state.mkdir(parents=True, exist_ok=True)
        (state / "last-run.json").write_text(json.dumps({
            "started": stamp, "finished": stamp, "ok": False, "message": message,
            "refused": True}, indent=2) + "\n", encoding="utf-8")
        with open(state / "job-log.txt", "a", encoding="utf-8") as fh:
            fh.write(f"{stamp.replace('T', ' ')} FAILED {message}\n")
    except OSError:
        pass


def run_job(pin_path: str) -> int:
    try:
        pin = json.loads(Path(pin_path).read_text(encoding="utf-8"))
        app = Path(pin["app"])
        argv = pin["argv"]
        files = pin["files"]
        if not (isinstance(argv, list) and argv and all(isinstance(a, str) for a in argv)
                and isinstance(files, dict)):
            raise ValueError("badly formed")
    except (OSError, ValueError, KeyError, TypeError):
        say(f"Moblee did not run this job: its record of what was switched on ({pin_path}) "
            "is missing or does not read. Press Switch on again on the job's tile in the Moblee app.")
        return 1
    problems = check_runtime(for_job)
    if problems:
        message = (f"Not run: Moblee's own files outside the wiki have changed ({problems[0]}). {FIX}")
        record_refusal(app, message)
        say(message)
        return 1
    changed = []
    for name, want in sorted(files.items()):
        p = app / name
        if want is None:
            if os.path.lexists(p):
                changed.append(f"{name} has been added")
            continue
        try:
            if p.is_symlink() or sha256(p) != want:
                changed.append(f"{name} has changed")
        except OSError:
            changed.append(f"{name} is missing")
    if changed:
        message = (f"Not run: {changed[0]} since this job was switched on. {JOB_FIX}")
        record_refusal(app, message)
        say(message)
        return 1
    try:
        os.chdir(str(app))
    except OSError:
        pass
    os.execv(argv[0], argv)
    return 1   # not reached


USAGE = ("usage: moblee-run.py [--soft] <wiki>/scripts/<script> [arguments]\n"
         "       moblee-run.py --check\n"
         "       moblee-run.py --job <pin file>")


def main() -> int:
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if args[0] == "--check":
        # Moblee's own files decide the answer; Claude's own additions are
        # listed apart, for the check-up, and do not change it.
        problems = check_runtime()
        mods = check_runtime(lambda rel: not core_only(rel))
        mods = [m for m in mods if m.startswith(MODS)]
        for p in problems:
            print(p)
        for m in mods:
            print(f"Claude's own additions: {m}")
        if problems:
            return 1
        print(f"Moblee's own files at {HERE} all match their list.")
        return 0
    if args[0] == "--job":
        if len(args) != 2:
            say(USAGE)
            return 2
        return run_job(args[1])
    soft = False
    if args[0] == "--soft":
        soft = True
        args = args[1:]
    if not args:
        say(USAGE)
        return 0 if soft else 2
    return run_hook(args[0], args[1:], soft)


if __name__ == "__main__":
    sys.exit(main())
