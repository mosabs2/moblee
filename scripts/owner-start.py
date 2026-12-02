#!/usr/bin/env python3
"""owner-start.py - whether a run that changes the Mac was started by its owner.

Not run by itself: moblee-setup.py, job-switch.py and existing-wiki.py load it
by its path (as they load the pack's other helpers), so that all three ask the
same question in the same way.

What this is, plainly: a second line. It catches the ordinary ways an
assistant might start one of these by mistake, such as running an installer
straight from its own shell. It is not a wall against a program deliberately
getting round it on the owner's own Mac: an assistant that asks the real
Terminal app to run a script gets a run that looks, from inside, exactly like
one the owner started, and no check of who started a run can tell the two
apart. The delete guard's owner-act rule (safety/bash-guard.py) refuses the
ordinary spellings of that before they run, and is no wall either. This check
backs it up; it does not replace it.

Installing, switching a job on and taking a wiki on are the owner's acts. Two
things are looked at:

  - CLAUDECODE, which Claude Code sets on every command it runs;
  - every parent of the run, all the way to the top of the Mac's process
    list. Each parent is judged by the real file the Mac started it from
    (asked of the system by its process number, then read through any link),
    never by the name it goes by. An assistant anywhere in the line refuses
    the run, even above one of the owner's programs. Reaching the top with no
    program of the owner's met, a run handed to the Mac's scheduler, or a
    process list that cannot be read, refuses it too.

The owner's programs are two, and each is known by its signature, never by
its name or place (a copy of an Apple program keeps Apple's signature, so the
signature's identifier is asked for as well as its signer, and both the app
bundle and the program inside it must meet it):

  - the Mac's own Terminal app (identifier com.apple.Terminal, signed by
    Apple);
  - the Moblee app (its own identifier, signed with its maker's team).

Other terminal apps are not accepted: an owner using one is asked to use the
Moblee app's own button or the Terminal app. The signature looks run once per
run, only for parents that are an app's program.

A practice run in a pretend home folder (one that is not this account's own)
skips the walk: it reaches nothing of the owner's. CLAUDECODE is looked at
even then. Whether a home is this account's own is asked of the disk (the
folder's device and inode), never of how its path is spelled, so
/System/Volumes/Data/Users/<name>, another letter case or a link to the real
home is the real home; a home that cannot be looked at is taken as the real
one.

Standard-library Python only; runs on the python3 that comes with the Mac.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import PurePosixPath

REFUSAL = ("This has to be started by the owner: press its button in the Moblee app, or run it yourself in "
           "the Mac's own Terminal app (other terminal apps are not accepted for this).")

# Programs that are assistants, by the last part of their name or path.
ASSISTANT_NAMES = ("claude", "codex", "node", "bun", "deno", "chatgpt")
ASSISTANT_STARTS = ("claude", "codex", "chatgpt")
# Folders that only an assistant's own program sits in, anywhere in its path
# (Claude Code's own copies live in a folder named claude, its npm copy under
# @anthropic-ai, Codex's under @openai).
ASSISTANT_FOLDERS = ("claude", "claude-code", "claude.app", "codex", "codex.app", "chatgpt.app",
                     "@anthropic-ai", "@openai")

# The Mac's own Terminal, where macOS keeps it (named for the tests and the
# notes; the signature below is what is checked, never this path).
TERMINAL = "/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal"
CODESIGN = "/usr/bin/codesign"
# The owner's two programs, by signature: (which, the requirement, whether
# the look is strict).
TERMINAL_REQUIREMENT = 'identifier "com.apple.Terminal" and anchor apple'
MOBLEE_REQUIREMENT = ('identifier "io.github.mosabs2.moblee" and anchor apple generic and '
                      'certificate leaf[subject.OU] = "WPWTN2G8K6"')
OWNER_SIGNATURES = (("terminal", TERMINAL_REQUIREMENT, False), ("moblee", MOBLEE_REQUIREMENT, True))


def account_home() -> str | None:
    """This account's own home folder, from the Mac's account record (never
    HOME, which anything can set)."""
    import pwd
    try:
        return os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir)
    except (KeyError, OSError):
        return None


def _stat(path):
    try:
        return os.stat(str(path))
    except (OSError, ValueError, TypeError):
        return None


def same_folder(a, b) -> bool:
    """(0.18.0 attack round 3) Whether two paths reach one folder, by the
    disk's own identity of it (device and inode), not by how they are spelled:
    /System/Volumes/Data/Users/<name>, another letter case and a link all
    reach the folder they name. A path that cannot be looked at is not the
    same as anything."""
    sa, sb = _stat(a), _stat(b)
    return bool(sa and sb and os.path.samestat(sa, sb))


def pretend_home(home) -> bool:
    """Whether `home` is not this account's own: a practice run's. A home, or
    an account record, that cannot be looked at is taken as the real home
    (deny by default: the walk is then made)."""
    own = account_home()
    if own is None or not home or _stat(home) is None:
        return False
    return not same_folder(home, own)


def ps_parent(pid: int) -> tuple | None:
    """(parent's process number, the name the process goes by), from the Mac's
    own process list; None when it cannot be read."""
    try:
        r = subprocess.run(["/bin/ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True,
                           timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    parts = r.stdout.strip().split(None, 1) if r.returncode == 0 else []
    if len(parts) < 2:
        return None
    try:
        return int(parts[0]), parts[1].strip()
    except ValueError:
        return None


def program_of(pid: int, comm: str = "") -> str | None:
    """The real file process `pid` was started from: asked of the system
    (libproc's proc_pidpath), then read through any link. None when it cannot
    be asked. `comm` is not used: the name a process goes by is its own to
    choose, so it never decides this."""
    try:
        import ctypes
        lib = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        buf = ctypes.create_string_buffer(4096)
        n = lib.proc_pidpath(ctypes.c_int(pid), buf, ctypes.c_uint32(4096))
        if n <= 0:
            return None
        return os.path.realpath(buf.value.decode("utf-8", "surrogateescape"))
    except (OSError, AttributeError, ValueError):
        return None


def is_assistant(comm: str, real: str) -> bool:
    for path in (comm, real):
        if not path:
            continue
        p = PurePosixPath(path)
        name = p.name.lower().lstrip("-")
        if name in ASSISTANT_NAMES or name.startswith(ASSISTANT_STARTS):
            return True
        if any(part.lower().lstrip(".") in ASSISTANT_FOLDERS for part in p.parts[:-1]):
            return True
    return False


def bundle_of(real: str) -> str | None:
    """The app bundle a program sits in (`X.app` for `X.app/Contents/MacOS/x`),
    or None when it is not an app's program."""
    if not real:
        return None
    p = PurePosixPath(real)
    parts = p.parts
    if len(parts) < 5 or parts[-2] != "MacOS" or parts[-3] != "Contents" or not parts[-4].lower().endswith(".app"):
        return None
    return str(p.parents[2])


def signed_as(path: str, requirement: str, strict: bool = False) -> bool:
    """Whether the Mac's own codesign says `path` meets `requirement`."""
    cmd = [CODESIGN, "--verify"] + (["--strict"] if strict else []) + ["-R=" + requirement, path]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def owner_program(real: str, signed=None) -> str | None:
    """Which of the owner's two programs this real file is ("terminal" or
    "moblee"), or None. The bundle and the program itself must both meet the
    signature, so a copied Apple program in a bundle-shaped folder, or a shell
    put beside a real app's program, is neither. `signed(path, requirement,
    strict)` is the look at a signature (a test stands its own in)."""
    bundle = bundle_of(real)
    if not bundle:
        return None
    signed = signed or signed_as
    for kind, requirement, strict in OWNER_SIGNATURES:
        if signed(bundle, requirement, strict) and signed(real, requirement, strict):
            return kind
    return None


def is_owner_program(real: str, signed=None) -> bool:
    return owner_program(real, signed) is not None


def started_by_an_assistant(ps=None, program=None, first: int | None = None, signed=None) -> bool:
    """Whether this run is NOT plainly the owner's: walking every parent to the
    top, an assistant appears anywhere, or no program of the owner's is met at
    all. `ps`, `program` and `signed` are the looks at the process list and at
    signatures (a test stands its own in); deny by default."""
    ps = ps or ps_parent
    program = program or program_of
    pid = os.getppid() if first is None else first
    owners = False
    for _ in range(256):
        if pid <= 1:
            return not owners                # the top: the owner's only if one of theirs was met
        got = ps(pid)
        if not got:
            return True                      # cannot be told: not taken as the owner's
        ppid, comm = got
        real = program(pid, comm)
        if is_assistant(comm, real or ""):
            return True                      # an assistant anywhere, even above the owner's program
        if real and not owners and is_owner_program(real, signed):
            owners = True
        pid = ppid
    return True


def refusal(home, ps=None, program=None, pretend: bool | None = None, signed=None) -> str | None:
    """The sentence to stop on, or None when the owner started this run.
    `pretend` is whether this is a practice run's home folder; asked of
    `home` when not given."""
    if os.environ.get("CLAUDECODE"):
        return REFUSAL
    if pretend is None:
        pretend = pretend_home(home)
    if not pretend and started_by_an_assistant(ps, program, signed=signed):
        return REFUSAL
    return None
