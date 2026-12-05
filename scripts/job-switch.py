#!/usr/bin/env python3
"""job-switch.py - switch a built thing's scheduled job on or off, from the Moblee app.

    python3 scripts/job-switch.py --vault <wiki> --name <name> --status [--json]
    python3 scripts/job-switch.py --vault <wiki> --name <name> --on [--json]
    python3 scripts/job-switch.py --vault <wiki> --name <name> --off [--json]

The build skill lays a scheduler file (com.moblee.<name>.plist) in apps/<name>/.
Until 0.12.0 the owner switched it on with two Terminal lines. Now the Moblee
app does the same two things when the owner presses the tile: copies the file
into ~/Library/LaunchAgents/ and asks the Mac's scheduler to take it. The
assistant never runs this with --on or --off: switching on a job that runs
when nobody is watching is the owner's act, and the app is their hand. (0.18.0
review) --on now checks it, as the checklist does (scripts/owner-start.py): a
run Claude Code started, or one with no Moblee app or terminal app of the
owner's above it, is refused and changes nothing.

--status says, in JSON with --json: whether the file is in place, whether the
scheduler has it loaded, when it last ran and whether that run succeeded (from
state/last-run.json), and whether it is a thinking job.

A laptop that was asleep at the job's hour runs it at the next wake: that is
how the Mac's scheduler treats a calendar time it missed, once, however many
were missed. --off unloads and leaves the copy in LaunchAgents in place but
renamed with ".off", so nothing is deleted.

(0.17.0) A job's files live in the wiki, where the assistant may change a file
without asking, and the scheduler used to run job.py from there whatever it
had become. So --on now pins the job: it records the SHA-256 of the files the
job runs or reads (job.py, the scheduler file, prompt.md and fence.json for a
thinking job, and the notify.py and keychain.py helpers), and of the ones that
are absent, which must stay absent, in ~/.config/moblee/job-pins/<label>.json,
outside the wiki. The copy put in LaunchAgents does not run the job directly:
it runs Moblee's launcher in the runtime folder outside the wiki, which checks
those files against the record before every run and refuses a changed one with
one plain line in the job's last-run record, the one the Moblee app shows. To
take a change, look at it, then press Switch on again on the job's tile in the
Moblee app, which runs --on again and pins the files as they are now. --status
says "changed" (and the first thing that changed) when the files differ from
the pin, which is when the app shows that tile.

    python3 scripts/job-switch.py --vault <wiki> --repin-old [--json] [--dry-run]

(0.17.0) Run by the updater, never by the assistant. A job of this wiki's that
was switched on before 0.17.0 runs its job.py directly, with no check. Each one
is pinned as it stands, the same as --on, so it goes on running after the
update with its files checked from now on. A job whose copy in LaunchAgents is
not the same job as its scheduler file in the wiki is left as it is, and the
check-up says so.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

HOME =Path(os.path.expanduser("~"))
AGENTS = HOME / "Library" / "LaunchAgents"
PACK = Path(__file__).resolve().parent.parent
# (0.17.0) where a switched-on job's pinned files are recorded, outside the wiki
PINS = HOME / ".config" / "moblee" / "job-pins"
# The files a job runs or reads, besides its scheduler file: job.py for a plain
# job, prompt.md and fence.json for a thinking job, and the two helpers either
# may run or import. One that is absent at switch-on is recorded as absent and
# must stay so.
PINNED_FILES = ("job.py", "prompt.md", "fence.json", "notify.py", "keychain.py")
# Moblee's launcher runs from the Mac's own Python, whatever the scheduler file
# names for the job itself.
LAUNCH_PYTHON = "/usr/bin/python3"


MAC_LAUNCHCTL = "/bin/launchctl"

# (0.18.0 review) Switching a job on is the owner's act: the same check as the
# checklist's (scripts/owner-start.py), CLAUDECODE and the run's parents. A
# test stands in its own looks at the process list here.
OWNER_PS = None
OWNER_PROGRAM = None
OWNER_SIGNED = None


def owner_refusal(pretend: bool | None = None) -> str | None:
    """The sentence to stop on when this run was not started by the owner."""
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location("moblee_owner_start", PACK / "scripts" / "owner-start.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except (OSError, ImportError, SyntaxError, AttributeError):
        return "Moblee could not load its own check of who started this, so nothing was changed."
    return mod.refusal(HOME, OWNER_PS, OWNER_PROGRAM, pretend, OWNER_SIGNED)


def scheduler() -> str | None:
    """(stage 3, security reads H1, S5, S6) The scheduler program to ask.
    A real run asks the Mac's own, by its full path, never one found first on
    the PATH. A practice run (MOBLEE_PRACTICE=1), or any run whose home folder
    is not this account's own, never asks the Mac's own to load or unload
    anything, since launchd's gui/<uid> session is the real Mac's whatever
    HOME says: it asks only a test's stand-in, named in MOBLEE_PRACTICE_LAUNCHCTL,
    when that is a plain file (not a link) inside the pretend home. None: ask
    nothing."""
    import pwd
    try:
        own = pwd.getpwuid(os.getuid()).pw_dir
    except (KeyError, OSError):
        own = None
    # (0.18.0 attack round 3) Asked of the disk (device and inode), never of
    # the spelling: /System/Volumes/Data/Users/<name> or another letter case
    # is the real home. A home that cannot be looked at is taken as the real one.
    pretend = own is not None and _stat(HOME) is not None and not same_folder(HOME, own)
    if not (pretend or os.environ.get("MOBLEE_PRACTICE") == "1"):
        return MAC_LAUNCHCTL
    named = os.environ.get("MOBLEE_PRACTICE_LAUNCHCTL", "")
    if not (pretend and named and os.path.isabs(named)) or os.path.islink(named) or not os.path.isfile(named):
        return None
    return named if is_under(named, HOME) and not same_folder(named, HOME) else None


def _stat(path):
    try:
        return os.stat(str(path))
    except (OSError, ValueError, TypeError):
        return None


def same_folder(a, b) -> bool:
    """Two paths reach one folder, by the disk's identity of it (device and
    inode), never by spelling. A path that cannot be looked at is not the same."""
    sa, sb = _stat(a), _stat(b)
    return bool(sa and sb and os.path.samestat(sa, sb))


def is_under(path, folder) -> bool:
    """`path` is `folder` or inside it: its links read, then each folder above
    it compared with `folder` by the disk's identity. A path that cannot be
    looked at is under nothing."""
    fs = _stat(folder)
    if fs is None:
        return False
    try:
        p = os.path.realpath(str(path))
    except (OSError, ValueError):
        return False
    while True:
        st = _stat(p)
        if st is None:
            return False
        if os.path.samestat(st, fs):
            return True
        parent = os.path.dirname(p)
        if parent == p:
            return False
        p = parent


def practice_scheduler_refused() -> bool:
    return scheduler() is None


def launchctl_change(*args: str):
    """bootstrap or bootout, unless this is a practice run (see above)."""
    program = scheduler()
    if program is None:
        return subprocess.CompletedProcess([MAC_LAUNCHCTL, *args], 1, "",
                                           "a practice run never loads or unloads anything in this Mac's scheduler")
    return subprocess.run([program, *args], capture_output=True, text=True, timeout=30)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def runtime_launcher() -> Path | None:
    """This Moblee's launcher outside the wiki, laid down first if it is not
    there or does not check out. None when it cannot be."""
    try:
        version = (PACK / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    launcher = HOME / "Library" / "Application Support" / "Moblee" / "runtime" / version / "moblee-run.py"

    def good() -> bool:
        if not launcher.is_file():
            return False
        try:
            r = subprocess.run([sys.executable, str(launcher), "--check"],
                               capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return False
        return r.returncode == 0

    if good():
        return launcher
    installer = PACK / "scripts" / "install-runtime.py"
    if installer.is_file():
        try:
            subprocess.run([sys.executable, str(installer)], capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            return None
    return launcher if good() else None


def pin_files(app: Path, plist: Path, thinking: bool) -> dict:
    """{name in the thing's folder: SHA-256, or None for a file that is absent}."""
    files = {}
    for name in (plist.name, *PINNED_FILES):
        if name == "job.py" and thinking:
            continue   # a thinking job runs Moblee's think-job.py, not a job.py
        p = app / name
        if p.is_symlink():
            raise ValueError(f"{name} is a link to somewhere else")
        files[name] = sha256(p) if p.is_file() else None
    return files


def write_whole(path: Path, data: bytes) -> None:
    """Write a file whole or not at all: a temporary file beside it, swapped in.
    (0.17.0 review) The file keeps the mode it had (a new one gets the usual
    0644, where a bare temporary file would be 0600). A link is refused, not
    replaced by a file: swapping one in would quietly cut the link."""
    if path.is_symlink():
        raise OSError(f"{path.name} is a link to somewhere else, so it was left as it is")
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        mode = 0o644
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def pin_changes(pin_path: Path) -> list:
    """How a switched-on job's files differ from its pin, in the launcher's
    own words; an empty list when they are as they were. The same test
    moblee-run.py --job makes before every run."""
    try:
        pin = json.loads(Path(pin_path).read_text(encoding="utf-8"))
        app = Path(pin["app"])
        files = pin["files"]
        if not isinstance(files, dict):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return ["Moblee's record of what was switched on is missing or does not read"]
    changed = []
    for rel, want in sorted(files.items()):
        p = app / rel
        if want is None:
            if os.path.lexists(p):
                changed.append(f"{rel} has been added")
            continue
        try:
            if p.is_symlink() or sha256(p) != want:
                changed.append(f"{rel} has changed")
        except OSError:
            changed.append(f"{rel} is missing")
    return changed


def pin_of(installed: Path):
    """The pin file a copy in LaunchAgents names, or None."""
    try:
        with open(installed, "rb") as fh:
            args = plistlib.load(fh).get("ProgramArguments") or []
    except Exception:  # noqa: BLE001
        return None
    if len(args) >= 4 and str(args[1]).endswith("/moblee-run.py") and args[2] == "--job":
        return Path(str(args[3]))
    return None


def write_pin(label: str, record: dict) -> Path:
    """The record of a switched-on job's files, outside the wiki."""
    path = PINS / f"{label}.json"
    write_whole(path, (json.dumps(record, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    return path


def is_pinned(installed: Path) -> bool:
    """Whether the copy in LaunchAgents runs through Moblee's launcher."""
    try:
        with open(installed, "rb") as fh:
            args = plistlib.load(fh).get("ProgramArguments") or []
    except Exception:  # noqa: BLE001
        return False
    return len(args) >= 4 and str(args[1]).endswith("/moblee-run.py") and args[2] == "--job"


def say(d: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(d, indent=2))
    else:
        for k, v in d.items():
            print(f"{k}: {v}")


def think_jobs() -> set:
    """The only copies of think-job.py a schedule may run: the installed
    skill's, and the pack's own."""
    out = set()
    home = Path(os.path.expanduser("~"))
    cands = [home / ".claude" / "skills" / "build" / "parts" / "think-job.py"]
    try:
        pack = (home / ".config" / "moblee" / "package-path").read_text(encoding="utf-8").strip()
        if pack:
            cands.append(Path(pack).expanduser() / "skills" / "build" / "parts" / "think-job.py")
    except OSError:
        pass
    pack_here = Path(__file__).resolve().parent.parent / "skills" / "build" / "parts" / "think-job.py"
    cands.append(pack_here)
    for c in cands:
        try:
            if c.is_file():
                out.add(c.resolve())
        except OSError:
            pass
    return out


def loaded(label: str) -> bool:
    try:
        # a look only: the practice stand-in if there is one, else the Mac's own by its full path
        r = subprocess.run([scheduler() or MAC_LAUNCHCTL, "print", f"gui/{os.getuid()}/{label}"],
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def plain_name(name: str) -> bool:
    return bool(name) and all(c.isalnum() or c == "-" for c in name)


def act(vault: Path, name: str, mode: str, dry_run: bool) -> tuple:
    """(exit code, status) for one thing's job: mode is status, on or off."""
    app = vault / "apps" / name
    plist = app / f"com.moblee.{name}.plist"
    label = f"com.moblee.{name}"
    manifest = {}
    try:
        manifest = json.loads((app / "app.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        pass
    title = manifest.get("title") if isinstance(manifest, dict) else None
    title = title if isinstance(title, str) and title.strip() else name   # (0.18.2) a string, or the name
    job = manifest.get("job") if isinstance(manifest, dict) else None
    thinking = bool(isinstance(job, dict) and job.get("thinking"))
    installed = AGENTS / plist.name
    last = {}
    try:
        # (0.18.2) a plain file only: a FIFO left in its place would hang the read
        rec = app / "state" / "last-run.json"
        if rec.is_file() and not rec.is_symlink():
            last = json.loads(rec.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):   # (0.18.2) a record nested too deep is no record
        pass
    if not isinstance(last, dict):
        last = {}
    status = {
        "ok": True, "title": title, "name": name, "label": label,
        "file": plist.exists(), "in_place": installed.exists(), "loaded": loaded(label),
        "thinking": thinking,
        # (0.17.0) whether the copy in place checks the job's files before each run
        "pinned": installed.exists() and is_pinned(installed),
        "last_run": last.get("finished") if isinstance(last, dict) else None,
        "last_ok": last.get("ok") if isinstance(last, dict) else None,
        "last_message": last.get("message") if isinstance(last, dict) else None,
        # (0.17.0 review) a pinned job whose files differ from the pin, which
        # the launcher refuses; the app shows "Switch on again" for it
        "changed": False,
        "changed_what": None,
    }
    if status["pinned"]:
        pin = pin_of(installed)
        changes = pin_changes(pin) if pin is not None else ["Moblee's record of what was switched on is missing"]
        if changes:
            status.update(changed=True, changed_what=changes[0])
    if mode == "status":
        return 0, status
    if not plist.exists():
        status.update(ok=False, why="This thing has no schedule to switch on. Tell Claude.")
        return 1, status
    try:
        with open(plist, "rb") as fh:
            loaded_plist = plistlib.load(fh)
    except Exception as exc:
        status.update(ok=False, why=f"the scheduler file does not read as one ({exc})")
        return 1, status
    # the file must be this thing's own: its label, and a program that is the
    # thing's job or Moblee's own thinking job
    args = loaded_plist.get("ProgramArguments") if isinstance(loaded_plist, dict) else None
    program_ok = False
    if isinstance(args, list) and len(args) >= 2 and all(isinstance(x, str) for x in args) \
            and args[0].endswith("python3"):
        program = Path(args[1])
        try:
            if program.resolve() == (app / "job.py").resolve():
                program_ok = len(args) == 2
            elif program.resolve() in think_jobs():
                # Moblee's own thinking job, pointed at this thing and nothing else
                program_ok = args[2:] == ["--app", str(app)] or args[2:] == ["--app", str(app.resolve())]
        except OSError:
            program_ok = False
    # (0.17.0) The program it starts with must not itself be in the wiki, and
    # the file may not name a Program of its own: the scheduler runs that in
    # place of the first argument, which would step round the check below.
    if program_ok:
        try:
            first = os.path.realpath(args[0])
            program_ok = not (first == os.path.realpath(vault)
                              or first.startswith(os.path.realpath(vault) + os.sep))
        except (OSError, ValueError):
            program_ok = False
    if not isinstance(loaded_plist, dict) or loaded_plist.get("Label") != label or not program_ok \
            or "EnvironmentVariables" in loaded_plist or "Program" in loaded_plist:
        status.update(ok=False, why="This thing's schedule file is not its own. Tell Claude.")
        return 1, status
    if dry_run:
        status.update(would=("switch on" if mode == "on" else "switch off"))
        return 0, status
    AGENTS.mkdir(parents=True, exist_ok=True)
    if mode == "on":
        # (0.17.0) Pin the job's files, outside the wiki, and put in place a copy
        # of its scheduler file that runs Moblee's launcher, which checks them
        # before every run, in place of the job itself.
        launcher = runtime_launcher()
        if launcher is None:
            status.update(ok=False, why="Moblee's own files outside the wiki are not in place, so this job "
                                        "could not be switched on safely. Press Check my wiki in the Moblee "
                                        "app, then try again.")
            return 1, status
        try:
            files = pin_files(app, plist, thinking)
        except (OSError, ValueError) as exc:
            status.update(ok=False, why=f"This thing's files could not be pinned ({exc}). Tell Claude.")
            return 1, status
        spec = dict(loaded_plist)
        try:
            pin = write_pin(label, {
                "label": label, "app": str(app), "argv": list(args), "files": files,
                # (after 0.18.1) the name an alert gives the job, as it was when switched on
                "title": title,
                "pinned_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            })
            spec["ProgramArguments"] = [LAUNCH_PYTHON, str(launcher), "--job", str(pin)]
            wanted = plistlib.dumps(spec)
            if installed.is_symlink():
                raise OSError(f"{installed.name} in LaunchAgents is a link to somewhere else, "
                              "so it was left as it is")
            if installed.exists() and installed.read_bytes() != wanted:
                # the copy in place is older: keep it beside under a dated name, never over
                keep = installed.with_name(installed.name + ".before-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
                shutil.copy2(installed, keep)
            write_whole(installed, wanted)
        except OSError as exc:
            status.update(ok=False, why=f"It could not be switched on ({exc}). Tell Claude.")
            return 1, status
        status.update(pinned=True, changed=False, changed_what=None)
        if loaded(label):
            launchctl_change("bootout", f"gui/{os.getuid()}/{label}")
        r = launchctl_change("bootstrap", f"gui/{os.getuid()}", str(installed))
        status.update(in_place=True, loaded=loaded(label))
        if r.returncode != 0 and not status["loaded"]:
            status.update(ok=False, why=(r.stderr.strip() or "the scheduler did not take it")[:200])
            return 1, status
        return 0, status
    # --off: unload, and set the copy aside under a new name rather than delete it
    if loaded(label):
        launchctl_change("bootout", f"gui/{os.getuid()}/{label}")
    if installed.exists():
        aside = installed.with_name(installed.name + ".off")
        n = 1
        while aside.exists():
            n += 1
            aside = installed.with_name(f"{installed.name}.off{n}")
        installed.rename(aside)
    status.update(in_place=False, loaded=loaded(label))
    return 0, status


def same_job(installed_args, wiki_args) -> bool:
    """Whether the copy in LaunchAgents runs the same job as the scheduler file
    in the wiki: the same words, each path read as the folder it names."""
    if not (isinstance(installed_args, list) and isinstance(wiki_args, list)
            and len(installed_args) == len(wiki_args)):
        return False
    for a, b in zip(installed_args, wiki_args):
        if not (isinstance(a, str) and isinstance(b, str)):
            return False
        if a == b:
            continue
        if a.startswith("/") and b.startswith("/") and os.path.realpath(a) == os.path.realpath(b):
            continue
        return False
    return True


def repin_old(vault: Path, dry_run: bool) -> list:
    """(0.17.0 review) Pin every job of this wiki's that was switched on before
    0.17.0, trusting its files as they stand, so that it goes on running after
    the update. One line per job, in plain words; nothing when there are none.
    Only the copies in LaunchAgents that run this wiki's own job are touched,
    and only through act(), the same path as --on."""
    lines = []
    if not AGENTS.is_dir():
        return lines
    for installed in sorted(AGENTS.glob("com.moblee.*.plist")):
        if installed.is_symlink() or not installed.is_file():
            continue
        label = installed.name[:-len(".plist")]
        name = label[len("com.moblee."):]
        if not plain_name(name) or is_pinned(installed):
            continue
        app = vault / "apps" / name
        wiki_plist = app / installed.name
        try:
            with open(installed, "rb") as fh:
                there = plistlib.load(fh).get("ProgramArguments")
            with open(wiki_plist, "rb") as fh:
                here = plistlib.load(fh).get("ProgramArguments")
        except Exception:  # noqa: BLE001 - not this wiki's, or not readable: left as it is
            continue
        words = [w for w in (there if isinstance(there, list) else []) if isinstance(w, str)]
        home_of = os.path.realpath(app)
        ours = len(words) >= 2 and (
            os.path.realpath(words[1]).startswith(home_of + os.sep)          # its own job.py
            or any(os.path.realpath(w) == home_of for w in words[2:]))       # a thinking job's --app
        if not ours:
            continue   # another wiki's job, or not a job built here
        if not same_job(there, here):
            lines.append(f"left as it is: the job {name} that is switched on is not the same as its "
                         "scheduler file in the wiki; the check-up says what to do")
            continue
        code, status = act(vault, name, "on", dry_run)
        title = status.get("title") or name
        if dry_run and code == 0:
            lines.append(f"would pin {title}, so it runs only while its files are as they are now")
        elif code == 0:
            lines.append(f"pinned {title}: it goes on running, and runs only while its files are as they are now")
        else:
            lines.append(f"could not pin {title} ({status.get('why', 'no reason given')}); "
                         "press Switch on again on its tile in the Moblee app")
    return lines


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vault", required=True)
    ap.add_argument("--name")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--status", action="store_true")
    g.add_argument("--on", action="store_true")
    g.add_argument("--off", action="store_true")
    g.add_argument("--repin-old", action="store_true",
                   help="(the updater) pin this wiki's jobs switched on before 0.17.0, as they stand")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="say what would be done, do nothing")
    a = ap.parse_args()

    vault = Path(a.vault).expanduser().resolve()
    if a.repin_old:
        lines = repin_old(vault, a.dry_run)
        if a.json:
            print(json.dumps({"ok": True, "said": lines}, indent=2))
        else:
            for line in lines:
                print(line)
        return 0
    name = a.name or ""
    if not plain_name(name):
        say({"ok": False, "why": "the name is letters, digits and hyphens"}, a.json)
        return 2
    mode = "status" if a.status else ("on" if a.on else "off")
    if mode == "on" and not a.dry_run:
        why = owner_refusal()
        if why:
            say({"ok": False, "why": why}, a.json)
            return 1
    code, status = act(vault, name, mode, a.dry_run)
    say(status, a.json)
    return code


if __name__ == "__main__":
    sys.exit(main())
