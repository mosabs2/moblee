#!/usr/bin/env python3
"""Tests for the alerts a switched-on job gives when it is paused or fails (after 0.18.1).

An owner running a Mac mini as an always-on server found that a job Moblee had
paused, because its program changed, quietly did not run for three nights:
only the job's tile in the app said so. Moblee's launcher (scripts/runtime/
moblee-run.py --job) now tells the owner. These cases fail if that goes:

  alerts     A job switched on as the app switches it on (job-switch.py, its
             scheduler a stand-in) and run as the scheduler runs it, through
             Moblee's launcher: a paused job shows one notification on the
             Mac, its words passed to osascript as arguments; one line goes to
             ntfy only when the owner has chosen alerts, and it names the job
             and what to do, never a path; the same problem is not told again
             within a day, a different one is told at once; a job that runs
             and fails is told with its exit code kept; a success clears the
             note, which is kept outside the wiki; a notifier that fails or is
             missing, ntfy out of reach or a note that cannot be written never
             changes the job's exit code; the phone is not told twice when the
             job's own notify.py already told it; job-alerts-off stops them;
             a record of what was switched on that does not read is told too.

The pretend home makes every run a practice run, which never shows a
notification on this Mac or sends to ntfy.sh: the notifier is a stand-in that
records its arguments and ntfy is a stand-in server on this Mac. Nothing here
deletes anything; the throwaway folder is the system's temporary one.

    /usr/bin/python3 tools/test-job-alerts.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
PARTS = PKG / "skills" / "build" / "parts"
PY = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
PASSED = 0
FAILED: list = []


def check(cond: bool, what: str) -> None:
    global PASSED
    if cond:
        PASSED += 1
        print(f"  ok    {what}")
    else:
        FAILED.append(what)
        print(f"  FAIL  {what}")


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_alerts(root: Path) -> None:
    print("alerts")
    base = root / "job-alerts"
    vault = base / "Alert Wiki"
    for d in ("wiki", "scripts", "apps"):
        (vault / d).mkdir(parents=True, exist_ok=True)
    (vault / "wiki" / "Canary Page.md").write_text("INSIDE-CANARY\n")
    home = base / "home"
    (home / ".config" / "moblee").mkdir(parents=True)
    name, label = "morning-notes", "com.moblee.morning-notes"
    app = vault / "apps" / name
    app.mkdir(parents=True)
    job = app / "job.py"
    shutil.copy2(PARTS / "job.py", job)
    kept = job.read_text()
    (app / "app.json").write_text(json.dumps({"title": "Morning Notes", "job": {}}) + "\n")
    (app / f"{label}.plist").write_bytes(plistlib.dumps({
        "Label": label, "ProgramArguments": ["/usr/bin/python3", str(job)],
        "StartCalendarInterval": {"Hour": 2, "Minute": 0}}))
    stand_in = home / "stand-in-launchctl"
    stand_in.write_text("#!/bin/sh\nexit 0\n")
    stand_in.chmod(0o755)
    env = dict(os.environ, HOME=str(home))
    for k in ("MOBLEE_VAULT", "MOBLEE_FENCE_VAULT", "MOBLEE_FENCE_READ", "MOBLEE_PRACTICE",
              "MOBLEE_PRACTICE_NOTIFIER", "MOBLEE_PRACTICE_NTFY"):
        env.pop(k, None)
    r = subprocess.run([PY, str(PKG / "scripts" / "install-runtime.py")], env=env, capture_output=True,
                       text=True, timeout=120)
    check(r.returncode == 0, "Moblee's runtime folder is laid down in the practice home")

    def with_home(fn):
        was = {k: os.environ.get(k) for k in ("HOME", "MOBLEE_PRACTICE_LAUNCHCTL")}
        os.environ.update(HOME=str(home), MOBLEE_PRACTICE_LAUNCHCTL=str(stand_in))
        try:
            return fn()
        finally:
            for k, v in was.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    js = with_home(lambda: load("job_switch_alerts", PKG / "scripts" / "job-switch.py"))

    def switch_on() -> list:
        """job-switch.py --on as the app runs it, its scheduler a stand-in; the
        copy it puts in LaunchAgents names what the scheduler runs."""
        with_home(lambda: js.act(vault, name, "on", False))
        installed = home / "Library" / "LaunchAgents" / f"{label}.plist"
        return plistlib.loads(installed.read_bytes())["ProgramArguments"]

    args = switch_on()
    pin = json.loads(Path(args[3]).read_text()) if len(args) == 4 else {}
    check(len(args) == 4 and args[2] == "--job" and pin.get("title") == "Morning Notes",
          f"switching the job on pins it with its title, for its alerts ({pin.get('title')})")

    seen_file = base / "notifier-seen.txt"
    notifier = base / "notifier"
    notifier.write_text(f"#!{PY}\nimport json, os, sys\n"
                        "open(os.environ['ALERT_SEEN'], 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
                        "sys.exit(int(os.environ.get('ALERT_EXIT', '0')))\n")
    notifier.chmod(0o755)
    posts = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            posts.append((self.path, self.headers.get("Title"), self.rfile.read(n).decode("utf-8")))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    def serve() -> HTTPServer:
        s = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return s

    srv = serve()
    run_env = dict(env, MOBLEE_PRACTICE_NOTIFIER=str(notifier), ALERT_SEEN=str(seen_file),
                   MOBLEE_PRACTICE_NTFY=f"http://127.0.0.1:{srv.server_address[1]}/")
    note = home / ".config" / "moblee" / "job-alerts" / f"{label}.json"
    topic = home / ".config" / "moblee" / "ntfy-topic"

    def run(**extra) -> subprocess.CompletedProcess:
        """The job as the scheduler runs it: Moblee's launcher with its pin."""
        e = dict(run_env)
        for k, v in extra.items():
            if v is None:
                e.pop(k, None)
            else:
                e[k] = v
        return subprocess.run(args, cwd=str(home), env=e, capture_output=True, text=True, timeout=60)

    def notes() -> list:
        try:
            return [json.loads(x) for x in seen_file.read_text().splitlines() if x.strip()]
        except OSError:
            return []

    def age_note() -> None:
        d = json.loads(note.read_text())
        d["at"] = d["at"] - 25 * 3600
        note.write_text(json.dumps(d))

    def last_run() -> dict:
        try:
            return json.loads((app / "state" / "last-run.json").read_text())
        except (OSError, ValueError):
            return {}

    try:
        r = run()
        check(r.returncode == 0 and last_run().get("ok") is True and notes() == [] and not note.exists(),
              f"a job that runs well says nothing {r.stderr[-160:]}")

        job.write_text(kept + "\n# a change since it was switched on\n")
        r = run()
        got = notes()
        line = got[-1][-1] if got else ""
        check(r.returncode == 1 and len(got) == 1 and last_run().get("refused") is True,
              f"a paused job is refused as before, and shows one notification on the Mac ({len(got)})")
        check(line == "Moblee paused Morning Notes to be safe, because its program changed. "
                      "To let it run, open Moblee and press Switch on again.",
              f"which names the job by its title and says what to do: {line}")
        check(bool(got) and got[-1][:7] == ["-e", "on run argv", "-e",
                                            "display notification (item 2 of argv) with title (item 1 of argv)",
                                            "-e", "end run", "Moblee"],
              "the words reach osascript as arguments, never built into its script")
        check(posts == [], "no line goes to ntfy when the owner has not chosen alerts on the phone")
        check(note.is_file() and not str(note).startswith(str(vault)),
              "the note of what was said is kept outside the wiki")

        r = run()
        check(r.returncode == 1 and len(notes()) == 1, "the same refusal again within a day does not alert again")
        age_note()
        r = run()
        check(r.returncode == 1 and len(notes()) == 2, "a day later, still paused, it alerts once more")

        topic.write_text("moblee-alerttopic\n")
        age_note()
        r = run()
        check(r.returncode == 1 and len(notes()) == 3 and len(posts) == 1, "with alerts chosen, the phone is told too")
        path, head, body = posts[-1] if posts else ("", "", "")
        check(path == "/moblee-alerttopic" and head == "Moblee" and body == line,
              f"one line to the owner's own topic, titled Moblee ({path}, {head})")
        check("/" not in body and str(home) not in body and str(vault) not in body and "job.py" not in body
              and "INSIDE-CANARY" not in body, f"and it names no path, no file and nothing from the wiki: {body}")

        job.write_text(kept)
        helper = app / "keychain.py"
        helper.write_text("print('hello')\n")
        r = run()
        check(r.returncode == 1 and len(notes()) == 4 and len(posts) == 2,
              "a different problem is told at once, without waiting a day")
        helper.rename(base / "keychain-set-aside.py")

        r = run()
        cleared = json.loads(note.read_text()) if note.exists() else {}
        check(r.returncode == 0 and len(notes()) == 4 and cleared.get("problem") is None,
              f"a run that succeeds says nothing and clears the note {cleared}")

        failing = kept.replace("def work() -> str:\n", "def work() -> str:\n    raise RuntimeError('demo failure')\n", 1)
        check(failing != kept, "(a version of the job that fails, switched on as the owner would)")
        job.write_text(failing)
        args = switch_on()
        r = run()
        got = notes()
        check(r.returncode == 1 and len(got) == 5 and len(posts) == 3 and last_run().get("ok") is False,
              f"a job that runs and fails keeps its exit code and alerts, on the Mac and the phone ({len(got)}, {len(posts)})")
        check(bool(got) and got[-1][-1] == "Morning Notes did not finish its last run. Ask your assistant why: "
                                           "it can read the job's log.",
              f"in plain words: {got[-1][-1] if got else ''}")
        r = run()
        check(r.returncode == 1 and len(notes()) == 5 and len(posts) == 3, "failing again at the next run does not nag")

        # an alert that cannot be shown or sent changes nothing about the job
        age_note()
        before = note.read_text()
        srv.shutdown()
        srv.server_close()
        r = run(ALERT_EXIT="1")
        check(r.returncode == 1 and note.read_text() == before,
              "with the notifier failing and ntfy unreachable, the job still exits 1, and the alert is tried again next run")
        r = run(MOBLEE_PRACTICE_NOTIFIER=str(base / "no-such-notifier"))
        check(r.returncode == 1, "a notifier that is missing changes nothing either")
        alerts_dir = note.parent
        alerts_dir.rename(base / "alerts-set-aside")
        alerts_dir.write_text("not a folder\n")
        r = run()
        check(r.returncode == 1, "a note that cannot be written changes nothing")
        job.write_text(kept)
        args = switch_on()
        r = run()
        check(r.returncode == 0, "and a job that runs well still exits 0 when its note cannot be cleared")
        alerts_dir.rename(base / "alerts-not-a-folder")
        (base / "alerts-set-aside").rename(alerts_dir)

        # the job's own notify.py told the phone during this run: not twice
        srv = serve()
        run_env["MOBLEE_PRACTICE_NTFY"] = f"http://127.0.0.1:{srv.server_address[1]}/"
        r = run()
        check(r.returncode == 0 and json.loads(note.read_text()).get("problem") is None, "(cleared by a good run)")
        told = kept.replace("def work() -> str:\n", "def work() -> str:\n"
                            "    STATE.mkdir(parents=True, exist_ok=True)\n"
                            "    open(STATE / 'alerts-log.txt', 'a').write(datetime.datetime.now().strftime("
                            "'%Y-%m-%d %H:%M:%S ') + 'sent: Morning Notes: did not finish\\n')\n"
                            "    raise RuntimeError('demo failure')\n", 1)
        job.write_text(told)
        args = switch_on()
        n_posts, n_notes = len(posts), len(notes())
        r = run()
        check(r.returncode == 1 and len(notes()) == n_notes + 1 and len(posts) == n_posts,
              "when the job's own alert reached the phone this run, the Mac is told and the phone is not told twice")

        # alerts switched off; a practice run with no stand-ins named
        job.write_text(kept)
        args = switch_on()
        run()
        job.write_text(kept + "\n# another change\n")
        off = home / ".config" / "moblee" / "job-alerts-off"
        off.write_text("alerts off\n")
        n_posts, n_notes = len(posts), len(notes())
        r = run()
        check(r.returncode == 1 and len(notes()) == n_notes and len(posts) == n_posts,
              "with job-alerts-off in place, nothing is shown or sent")
        off.rename(base / "job-alerts-off-set-aside")
        r = run(MOBLEE_PRACTICE_NOTIFIER=None, MOBLEE_PRACTICE_NTFY=None)
        check(r.returncode == 1 and len(notes()) == n_notes and len(posts) == n_posts,
              "a practice run with no stand-ins named shows nothing on this Mac and sends nothing")
        r = run()
        check(r.returncode == 1 and len(notes()) == n_notes + 1 and len(posts) == n_posts + 1,
              "and the alert it could not give is given at the next run")

        # a record of what was switched on that does not read
        bad_pin = home / ".config" / "moblee" / "job-pins" / "com.moblee.lost-job.json"
        bad_pin.write_text("not json\n")
        r = subprocess.run([args[0], args[1], "--job", str(bad_pin)], cwd=str(home), env=run_env,
                           capture_output=True, text=True, timeout=60)
        got = notes()
        check(r.returncode == 1 and bool(got) and got[-1][-1].startswith("Moblee did not run lost-job because its record"),
              f"a job whose record does not read is told too, by its name {got[-1][-1] if got else ''}")
        deep_pin = home / ".config" / "moblee" / "job-pins" / "com.moblee.deep-job.json"
        deep_pin.write_text("[" * 200000)
        r = subprocess.run([args[0], args[1], "--job", str(deep_pin)], cwd=str(home), env=run_env,
                           capture_output=True, text=True, timeout=60)
        got = notes()
        check(r.returncode == 1 and "Traceback" not in r.stderr and bool(got)
              and got[-1][-1].startswith("Moblee did not run deep-job because its record"),
              "a record nested too deep to read is told as unreadable, with no crash")

        # (0.18.2 review) the title is the one pinned when the owner switched
        # it on: app.json changed since is never sent to the phone
        job.write_text(kept)
        args = switch_on()
        run()
        (app / "app.json").write_text(json.dumps({"title": "/Users/alice alice@example.com", "job": {}}) + "\n")
        job.write_text(kept + "\n# a third change\n")
        r = run()
        got = notes()
        check(r.returncode == 1 and bool(got) and "alice" not in got[-1][-1] and "Morning Notes" in got[-1][-1],
              f"a title changed in the wiki after switch-on is not what is sent: {got[-1][-1] if got else ''}")
        (app / "app.json").write_text(json.dumps({"title": "Morning Notes", "job": {}}) + "\n")

        # a job whose own record is nested too deep to read: the launcher carries on
        deep = kept.replace("def work() -> str:\n", "def work() -> str:\n"
                            "    STATE.mkdir(parents=True, exist_ok=True)\n"
                            "    (STATE / 'last-run.json').write_text('[' * 200000)\n"
                            "    raise SystemExit(0)\n", 1)
        job.write_text(deep)
        args = switch_on()
        r = run()
        check(r.returncode == 0 and "Traceback" not in r.stderr,
              f"a job that writes an unreadable record of its own still exits 0, with no crash ({r.returncode})")

        # (0.18.2 review) a stop sent to the launcher (Switch off, logging out)
        # is passed on to the job and is not told as a failure
        slow = kept.replace("def work() -> str:\n", "def work() -> str:\n"
                            "    import time\n    time.sleep(30)\n", 1)
        job.write_text(slow)
        args = switch_on()
        run()
        n_notes = len(notes())
        p = subprocess.Popen(args, cwd=str(home), env=run_env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        import time as _t
        _t.sleep(2)
        p.terminate()
        code = p.wait(timeout=30)
        check(code == 143 and len(notes()) == n_notes,
              f"a job stopped by the scheduler ends with 128+15 and no alert ({code}, {len(notes()) - n_notes} new)")

        # (0.18.2 review, round 2) the stop reaching the job before the launcher
        selfstop = kept.replace("def work() -> str:\n", "def work() -> str:\n"
                                "    import os, signal\n    os.kill(os.getpid(), signal.SIGTERM)\n", 1)
        job.write_text(selfstop)
        args = switch_on()
        n_notes = len(notes())
        r = run()
        check(r.returncode == 143 and len(notes()) == n_notes,
              f"a job ended by a stop signal it got first is a stop, not a failure ({r.returncode})")

        # a FIFO left where the job's record goes never hangs the launcher
        fifo = kept.replace("def work() -> str:\n", "def work() -> str:\n"
                            "    import os\n    STATE.mkdir(parents=True, exist_ok=True)\n"
                            "    p = STATE / 'last-run.json'\n"
                            "    p.unlink() if p.exists() else None\n"
                            "    os.mkfifo(str(p))\n    raise SystemExit(2)\n", 1)
        job.write_text(fifo)
        args = switch_on()
        try:
            r = run()
            check(r.returncode == 2, f"a FIFO in place of the job's record does not hang the launcher ({r.returncode})")
        except subprocess.TimeoutExpired:
            check(False, "a FIFO in place of the job's record does not hang the launcher (it hung)")
        (app / "state" / "last-run.json").rename(base / "fifo-set-aside")
        job.write_text(kept)
        args = switch_on()
    finally:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:  # noqa: BLE001
            pass

    launcher = load("moblee_run_alerts", PKG / "scripts" / "runtime" / "moblee-run.py")
    check(launcher.plain_title('Nightly "Filing"\n\x07 now', "x") == 'Nightly "Filing" now'
          and len(launcher.plain_title("a" * 200, "x")) == 60 and launcher.plain_title("  ", "fallback") == "fallback",
          "a title becomes one short line of printable words")


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="moblee-job-alerts."))
    home_was = os.environ.get("HOME", "")
    try:
        test_alerts(root)
    finally:
        os.environ["HOME"] = home_was
    print(f"\n{PASSED} passed, {len(FAILED)} failed")
    for f in FAILED:
        print(f"  FAIL  {f}")
    print(f"(the throwaway folder is {root})")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
