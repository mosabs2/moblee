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
    moblee-run.py <wiki>/scripts/history-copy.py --after-commit
                                  (0.18.3) the copy of the wiki's history outside
                                  the wiki (git post-commit, detached)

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
    moblee-run.py --tell weekly-check failed|ok
                                     (0.18.4) the weekly check, which runs on a
                                     schedule of its own, says how it ended: a
                                     failure is told as a job's is, and a check
                                     that finished clears it; always exit 0

--soft makes a refusal exit 0: a commit gate that cannot be checked lets the
commit through unchecked, as it did before when the gate was missing, rather
than stopping every save. The end-of-reply save and the tour exit 1 on a
refusal, which Claude shows as one line and does not treat as a reason to stop.

(after 0.18.1) A switched-on job that is paused (its files changed, or Moblee's own)
or that runs and fails tells the owner without the app being opened: a
notification on this Mac, and a line on the phone too when the owner has
chosen alerts (~/.config/moblee/ntfy-topic). One alert per job per problem,
and again only after a day while the problem lasts; a run that succeeds clears
it. The note of what was last said is kept outside the wiki, in
~/.config/moblee/job-alerts/<label>.json. The line names the job's title and
what to do, and nothing else: no path, no account, nothing the job wrote.
An alert that cannot be shown or sent never changes the job's own outcome or
exit code. ~/.config/moblee/job-alerts-off, if present, stops these alerts.
A practice run (MOBLEE_PRACTICE=1, or a home folder that is not this
account's own) never shows a notification on this Mac or sends to ntfy.sh: it
uses only the stand-ins a test names in MOBLEE_PRACTICE_NOTIFIER and
MOBLEE_PRACTICE_NTFY, and a real run ignores both.

Standard-library Python only; works on the Mac's own Python 3.9.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(os.path.realpath(__file__)).parent
MANIFEST = HERE / "manifest.json"

# What may be run, and what each is called when the owner is told about it.
RUNNABLE = {
    "turn-end-commit.py": "end-of-reply save",
    "first-days.py": "first-week tour",
    "tutor.py": "tutor's weekly tip",
    "vault-gate.py": "commit gate",
    # (0.18.3) run detached by the post-commit hook, and by the end-of-reply save
    "history-copy.py": "copy of the wiki's history",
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


def record_refusal(app: Path, message: str, refused: bool = True) -> None:
    """Leave the refusal where the Moblee app reads a job's last run, so the
    tile says it. A record that cannot be written is not a reason to fail."""
    state = app / "state"
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    record = {"started": stamp, "finished": stamp, "ok": False, "message": message}
    if refused:
        record["refused"] = True
    try:
        if state.is_symlink():
            return
        state.mkdir(parents=True, exist_ok=True)
        (state / "last-run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        with open(state / "job-log.txt", "a", encoding="utf-8") as fh:
            fh.write(f"{stamp.replace('T', ' ')} FAILED {message}\n")
    except OSError:
        pass


# --- (after 0.18.1) telling the owner a job is paused or failed -------------

OSASCRIPT = "/usr/bin/osascript"
NTFY_SERVER = "https://ntfy.sh/"
ALERT_TITLE = "Moblee"
# The same problem is said again only after a day. Twenty hours, not
# twenty-four: a daily job runs again a hair under a day later, and a full
# day's gap would keep the second night silent half the time.
ALERT_GAP = 20 * 60 * 60
READ_CAP = 64 * 1024          # a job's own record is read only this far
# The notification's words are passed to osascript as arguments, never built
# into its script, so nothing in a job's title can become AppleScript.
NOTIFY_SCRIPT = ("on run argv", "display notification (item 2 of argv) with title (item 1 of argv)",
                 "end run")


def config_dir() -> Path:
    return Path(os.path.expanduser("~")) / ".config" / "moblee"


def practice_run() -> bool:
    """MOBLEE_PRACTICE=1, or a home folder that is not this account's own (a
    test's pretend home), judged by the disk (device and inode), never by the
    spelling. A home that cannot be looked at is taken as the real one."""
    if os.environ.get("MOBLEE_PRACTICE") == "1":
        return True
    try:
        import pwd
        own = pwd.getpwuid(os.getuid()).pw_dir
        return not os.path.samestat(os.stat(own), os.stat(os.path.expanduser("~")))
    except (ImportError, KeyError, OSError):
        return False


def plain_title(text, fallback: str) -> str:
    """One short line of printable words, for a notification and the phone."""
    words = " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())
    words = words or fallback
    return words if len(words) <= 60 else words[:59].rstrip() + "…"


def job_title(pin: dict, app: Path, label: str) -> str:
    """The job's title as recorded when the owner switched it on, else its
    name. Never read from the wiki at alert time (app.json can have changed
    since, and whatever it says would go to the phone)."""
    name = label[len("com.moblee."):] if label.startswith("com.moblee.") else label
    title = pin.get("title") if isinstance(pin, dict) else None
    if not (isinstance(title, str) and title.strip()):
        title = None
    return plain_title(title, name or "a scheduled job")


def label_of(pin: dict, pin_path: str) -> str:
    label = pin.get("label") if isinstance(pin, dict) else None
    if not isinstance(label, str):
        label = Path(pin_path).name
        label = label[:-len(".json")] if label.endswith(".json") else label
    label = "".join(c for c in label if c.isalnum() or c in ".-")
    return label or "unnamed"


def alert_on_mac(line: str) -> bool:
    if practice_run():
        stand_in = os.environ.get("MOBLEE_PRACTICE_NOTIFIER", "")
        if not stand_in:
            return False
        program = stand_in
    else:
        program = OSASCRIPT
    args = [program]
    for statement in NOTIFY_SCRIPT:
        args += ["-e", statement]
    args += [ALERT_TITLE, line]
    try:
        r = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=20)
    except Exception:  # noqa: BLE001 - an alert never changes the job's outcome
        return False
    return r.returncode == 0


def ntfy_topic():
    try:
        t = (config_dir() / "ntfy-topic").read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except (OSError, IndexError, UnicodeDecodeError):
        return None
    return t if t and len(t) <= 64 and all(c.isalnum() or c in "-_" for c in t) else None


def alert_on_phone(line: str):
    """True when ntfy took the line, False when it could not be sent, None
    when the owner has not chosen alerts on the phone."""
    topic = ntfy_topic()
    if topic is None:
        return None
    if practice_run():
        server = os.environ.get("MOBLEE_PRACTICE_NTFY", "")
        if not server:
            return False
    else:
        server = NTFY_SERVER
    try:
        import urllib.request
        req = urllib.request.Request(server + topic, data=line.encode("utf-8"), method="POST")
        req.add_header("Title", ALERT_TITLE)
        req.add_header("Content-Type", "text/plain; charset=utf-8")
        with urllib.request.urlopen(req, timeout=15) as r:
            return 200 <= r.status < 300
    except Exception:  # noqa: BLE001 - no network is not the job's failure
        return False


def read_plain(p: Path, cap: int = READ_CAP, tail: bool = False) -> bytes:
    """Up to cap bytes of an ordinary file (the end of it when tail), never
    through a link and never waiting: a FIFO or a device a job left in its
    place is not a file, and opening one to read would hang the launcher.
    Raises OSError for anything that is not a plain file."""
    import stat
    fd = os.open(str(p), os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError("not a plain file")
        if tail and st.st_size > cap:
            os.lseek(fd, st.st_size - cap, os.SEEK_SET)
        return os.read(fd, cap)
    finally:
        os.close(fd)


def alert_note(label: str) -> Path:
    return config_dir() / "job-alerts" / f"{label}.json"


def write_note(path: Path, record: dict) -> None:
    """Whole or not at all, and never through a link: not the note, its
    folder, Moblee's config folder or ~/.config."""
    for p in (path, path.parent, path.parent.parent, path.parent.parent.parent):
        if p.is_symlink():
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(record, indent=1) + "\n")
    os.replace(tmp, path)


def alert(label: str, problem: str, line: str, phone: bool = True) -> None:
    """Tell the owner once about this problem: again only when it is a
    different one, or a day has passed. Never raises."""
    try:
        if (config_dir() / "job-alerts-off").exists():
            return
        path = alert_note(label)
        try:
            was = json.loads(read_plain(path).decode("utf-8"))
        except Exception:  # noqa: BLE001 - a note that does not read is no note
            was = {}
        now = time.time()
        if isinstance(was, dict) and was.get("problem") == problem:
            try:
                if 0 <= now - float(was.get("at", 0)) < ALERT_GAP:
                    return
            except (TypeError, ValueError):
                pass
        on_mac = alert_on_mac(line)
        on_phone = alert_on_phone(line) if phone else None
        if on_mac or on_phone:
            # only what got through counts: a line nobody saw is tried again next run
            write_note(path, {"problem": problem, "at": now,
                              "when": datetime.datetime.now().isoformat(timespec="seconds"),
                              "mac": on_mac, "phone": on_phone})
    except Exception:  # noqa: BLE001 - an alert never changes the job's outcome
        pass


def clear_alert(label: str) -> None:
    """A run that succeeded: the next problem is told at once."""
    try:
        path = alert_note(label)
        if path.exists() and not path.is_symlink():
            write_note(path, {"problem": None,
                              "cleared": datetime.datetime.now().isoformat(timespec="seconds")})
    except Exception:  # noqa: BLE001
        pass


def recorded_failure(app: Path, started: float) -> bool:
    """The job's own record, written during this run, says it failed."""
    p = app / "state" / "last-run.json"
    try:
        if p.lstat().st_mtime < started:
            return False
        rec = json.loads(read_plain(p).decode("utf-8"))
        return isinstance(rec, dict) and rec.get("ok") is False
    except Exception:  # noqa: BLE001 - whatever the job wrote, the launcher carries on
        return False


def phone_told_already(app: Path, started: float) -> bool:
    """The job's own notify.py sent a line to the phone during this run, so
    the phone is not told twice."""
    p = app / "state" / "alerts-log.txt"
    try:
        if p.lstat().st_mtime < started - 1:
            return False
        tail = read_plain(p, 8192, tail=True).decode("utf-8", "replace").splitlines()
        since = datetime.datetime.fromtimestamp(int(started)).strftime("%Y-%m-%d %H:%M:%S")
        return any(len(x) > 20 and x[:19] >= since and x[20:].startswith("sent: ") for x in tail)
    except Exception:  # noqa: BLE001
        return False


def paused_line(title: str) -> str:
    # the action early: a banner shows about two lines
    return (f"Moblee paused {title} to be safe, because its program changed. "
            "To let it run, open Moblee and press Switch on again.")


def runtime_line(title: str) -> str:
    return (f"Moblee did not run {title} because Moblee's own files have changed. "
            "Open Moblee, press More, then Check my wiki, which says how to put them back.")


def failed_line(title: str) -> str:
    # no tile shows a plain failure, so the line sends the owner to the job's log
    return f"{title} did not finish its last run. Ask your assistant why: it can read the job's log."


def unreadable_line(title: str) -> str:
    return (f"Moblee did not run {title} because its record of what was switched on is missing. "
            "Open Moblee and press Switch on again on its tile.")


def run_job(pin_path: str) -> int:
    pin = {}
    try:
        pin = json.loads(Path(pin_path).read_text(encoding="utf-8"))
        app = Path(pin["app"])
        argv = pin["argv"]
        files = pin["files"]
        if not (isinstance(argv, list) and argv and all(isinstance(a, str) for a in argv)
                and isinstance(files, dict)):
            raise ValueError("badly formed")
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        say(f"Moblee did not run this job: its record of what was switched on ({pin_path}) "
            "is missing or does not read. Press Switch on again on the job's tile in the Moblee app.")
        label = label_of(pin, pin_path)
        name = label[len("com.moblee."):] if label.startswith("com.moblee.") else label
        alert(label, "unreadable", unreadable_line(plain_title(name, "a scheduled job")))
        return 1
    label = label_of(pin, pin_path)
    title = job_title(pin, app, label)
    problems = check_runtime(for_job)
    if problems:
        message = (f"Not run: Moblee's own files outside the wiki have changed ({problems[0]}). {FIX}")
        record_refusal(app, message)
        say(message)
        alert(label, "runtime: " + problems[0], runtime_line(title))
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
        alert(label, "paused: " + changed[0], paused_line(title))
        return 1
    try:
        os.chdir(str(app))
    except OSError:
        pass
    # (after 0.18.1) The job runs as a child, no longer in this launcher's
    # place, so that its exit is seen and a failure told. A stop the scheduler
    # sends this launcher is passed on to the job.
    started = time.time()
    try:
        child = subprocess.Popen(argv)
    except OSError as exc:
        message = f"Not run: the job's program could not be started ({exc.strerror or exc})."
        record_refusal(app, message, refused=False)
        say(message)
        alert(label, "failed", failed_line(title))
        return 1

    # A stop sent to this launcher (Switch off, Switch on again, logging out,
    # shutting down) is passed on and is not a failure to tell. The job stays
    # in the launcher's process group, so the scheduler's clean-up still
    # reaches it; Ctrl-C at a Terminal already reaches the whole group, so
    # SIGINT is noted and not sent a second time. A job ended by SIGTERM,
    # SIGHUP or SIGINT, whoever sent it first, is a stop too. SIGKILL is not:
    # the Mac kills a program that way when memory runs short or its signature
    # fails, which the owner should hear about, and a scheduler's SIGKILL
    # after a stop comes once this launcher has had the SIGTERM.
    stopped = []
    STOPS = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)

    def pass_on(signum, _frame):
        stopped.append(signum)
        if signum == signal.SIGINT:
            return
        try:
            child.send_signal(signum)
        except OSError:
            pass

    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            signal.signal(s, pass_on)
        except (OSError, ValueError):
            pass
    code = child.wait()
    if stopped or (code < 0 and -code in STOPS):
        pass
    elif code != 0 or recorded_failure(app, started):
        alert(label, "failed", failed_line(title), phone=not phone_told_already(app, started))
    else:
        clear_alert(label)
    return code if code >= 0 else 128 - code


# (0.18.4) What may be told from outside a job run: a fixed name, with its
# label and the words the owner sees, so a caller never supplies either.
TELLABLE = {"weekly-check": ("com.moblee.weekly-lint", "Your wiki's Saturday check")}


def tell(name: str, how: str) -> int:
    label, title = TELLABLE[name]
    if how == "ok":
        clear_alert(label)
    else:
        alert(label, "failed", failed_line(title))
    return 0


USAGE = ("usage: moblee-run.py [--soft] <wiki>/scripts/<script> [arguments]\n"
         "       moblee-run.py --check\n"
         "       moblee-run.py --job <pin file>\n"
         "       moblee-run.py --tell weekly-check failed|ok")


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
    if args[0] == "--tell":
        if len(args) != 3 or args[1] not in TELLABLE or args[2] not in ("failed", "ok"):
            say(USAGE)
            return 2
        return tell(args[1], args[2])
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
