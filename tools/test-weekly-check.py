#!/usr/bin/env python3
"""Tests for the word an owner gets when the weekly check fails (0.18.4).

scripts/cadence/run-weekly-lint.sh used to write a failure to its own log and
nowhere else. It now tells the owner through Moblee's launcher
(moblee-run.py --tell weekly-check failed), as a switched-on job's failure is
told (tools/test-job-alerts.py). These cases run it as its schedule runs it, in
a pretend home, and fail if a failure is not told, is told twice in a day, is
told with job-alerts-off in place, or changes how the check itself ends.

    /usr/bin/python3 tools/test-weekly-check.py

The pretend home makes every run a practice run, so nothing shows on this Mac
and nothing is sent: the notifier is a stand-in that records its words and ntfy
a stand-in server. Nothing is deleted; the throwaway folder's path is printed.
"""
from __future__ import annotations

import json
import plistlib
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
PY = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
LINE = ("Your wiki's Saturday check did not finish its last run. Ask your assistant why: "
        "it can read the job's log.")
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


class Phone(BaseHTTPRequestHandler):
    posts: list = []

    def do_POST(self):
        Phone.posts.append(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="moblee-weekly-check."))
    home = root / "home"
    vault = home / "Wiki"
    config = home / ".config" / "moblee"
    for d in (vault / "wiki", vault / "scripts", config):
        d.mkdir(parents=True)
    (vault / "wiki" / "Index.md").write_text("# Index\n")
    (config / "vault-path").write_text(f"{vault}\n")
    lint = vault / "scripts" / "lint-v2.py"
    good = ("import datetime, pathlib\np = pathlib.Path('outputs/lint')\np.mkdir(parents=True, exist_ok=True)\n"
            "(p / f'lint-v2-{datetime.date.today()}.md').write_text('report')\n")
    seen_file = root / "seen.txt"
    notifier = root / "notifier"
    notifier.write_text(f"#!{PY}\nimport json, sys\n"
                        f"open({str(seen_file)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n")
    notifier.chmod(0o755)
    srv = HTTPServer(("127.0.0.1", 0), Phone)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_GB.UTF-8",
           "MOBLEE_PRACTICE_NOTIFIER": str(notifier),
           "MOBLEE_PRACTICE_NTFY": f"http://127.0.0.1:{srv.server_address[1]}/"}
    runner = PKG / "scripts" / "cadence" / "run-weekly-lint.sh"
    note = config / "job-alerts" / "com.moblee.weekly-lint.json"

    def run() -> int:
        return subprocess.run(["/bin/bash", str(runner)], cwd=str(home), env=env, capture_output=True,
                              text=True, timeout=60).returncode

    def told() -> list:
        return [json.loads(x)[-1] for x in seen_file.read_text().splitlines()] if seen_file.exists() else []

    def forget(days: int) -> None:
        """The note as it would read that many days on."""
        note.parent.mkdir(exist_ok=True)
        d = json.loads(note.read_text()) if note.exists() else {}
        d["at"] = d.get("at", 0) - days * 86400
        note.write_text(json.dumps(d))

    lint.write_text("raise SystemExit(3)\n")
    check(run() == 3 and told() == [], "with Moblee's launcher not on this Mac, a failed check still ends as it did")
    r = subprocess.run([PY, str(PKG / "scripts" / "install-runtime.py")], env=env, capture_output=True,
                       text=True, timeout=120)
    check(r.returncode == 0, "(Moblee's runtime folder is laid down in the practice home)")
    # a launcher from before --tell, in a folder with a later number
    old = home / "Library" / "Application Support" / "Moblee" / "runtime" / "99.0.0"
    old.mkdir()
    (old / "moblee-run.py").write_text(f"open({str(seen_file)!r}, 'a').write('[\"an old launcher was asked\"]\\n')\n")

    code = run()
    check(code == 3 and told() == [LINE], f"a check that fails is told on the Mac, and keeps its exit code ({code}, {told()})")
    check(Phone.posts == [], "and no line goes to a phone when the owner has not chosen alerts there")
    check(run() == 3 and len(told()) == 1, "and not again the same day")
    lint.write_text("pass\n")
    forget(7)
    (config / "ntfy-topic").write_text("moblee-testtopic\n")
    check(run() == 1 and len(told()) == 2 and Phone.posts == [LINE],
          "a week later, a check that leaves no report is told, and on the phone too once chosen")
    lint.write_text(good)
    check(run() == 0 and len(told()) == 2 and note.exists() and json.loads(note.read_text()).get("problem") is None,
          "a check that finishes says nothing and clears it")
    if (vault / "outputs").exists():
        (vault / "outputs").rename(root / "outputs-set-aside")
    lint.rename(root / "lint-set-aside.py")
    check(run() == 1 and len(told()) == 3, "so the next failure is told at once (the check's program is missing)")
    forget(7)
    (config / "vault-path").write_text("/no/such/wiki\n")
    check(run() == 1 and len(told()) == 4, "and so is a wiki that cannot be found")
    forget(7)
    env["MOBLEE_PRACTICE_NOTIFIER"] = str(root / "no-such-notifier")
    check(run() == 1, "an alert that cannot be shown changes nothing about how the check ends")
    env["MOBLEE_PRACTICE_NOTIFIER"] = str(notifier)
    forget(7)
    (config / "job-alerts-off").write_text("off\n")
    posts = len(Phone.posts)
    check(run() == 1 and len(told()) == 4 and len(Phone.posts) == posts,
          "with job-alerts-off in place, nothing is shown or sent")
    r = subprocess.run([PY, str(PKG / "scripts" / "runtime" / "moblee-run.py"), "--tell", "/Users/alice/x", "failed"],
                       env=env, capture_output=True, text=True, timeout=60)
    check(r.returncode == 2 and len(told()) == 4, "only the names Moblee knows can be told")

    # (0.18.4) What the check-up says of it. An update sets the job again, and
    # the Mac's scheduler then says 0 for its last run, as this stand-in does.
    stand_in = root / "bin"
    stand_in.mkdir()
    (stand_in / "launchctl").write_text("#!/bin/sh\nprintf -- '-\\t0\\tcom.moblee.weekly-lint\\n'\n")
    (stand_in / "launchctl").chmod(0o755)
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    (agents / "com.moblee.weekly-lint.plist").write_bytes(plistlib.dumps({"Label": "com.moblee.weekly-lint"}))

    def checkup() -> str:
        code = ("import importlib.util, sys\n"
                "s = importlib.util.spec_from_file_location('doctor', sys.argv[1])\n"
                "d = importlib.util.module_from_spec(s)\nsys.modules['doctor'] = d\ns.loader.exec_module(d)\n"
                "f = d.Findings()\nd.check_jobs(f)\n"
                "print('\\n'.join(r['level'] + ' ' + r['text'] for r in f.rows))\n")
        r = subprocess.run([PY, "-c", code, str(PKG / "scripts" / "moblee-doctor.py")],
                           env=dict(env, PATH=f"{stand_in}:/usr/bin:/bin"), capture_output=True, text=True, timeout=60)
        return r.stdout.strip() or r.stderr
    said = checkup()
    check(said.startswith("LOOK") and "The Saturday check did not finish the last time it ran" in said,
          f"the check-up still says the last check did not finish, though the scheduler has forgotten ({said})")
    (config / "vault-path").write_text(f"{vault}\n")
    lint.write_text(good)
    check(run() == 0 and checkup() == "OK The scheduled job com.moblee.weekly-lint is loaded.",
          f"and stops saying it once a check has finished ({checkup()})")
    log = max((config / "logs").glob("weekly-lint-*.log"))
    log.write_text(log.read_text() + "2026-12-27 09:04 FAILED: the weekly copy of the wiki's history could not be made "
                   "(see the lines above); the check goes on\n2026-12-27 09:05 done: report written to x\n")
    check(checkup().startswith("OK"), "a week whose copy failed but whose check finished is not called unfinished")

    # (0.18.4) The Mac's notice about "bash" is said beforehand, and once.
    alone = root / "alone"
    (alone / "Library").mkdir(parents=True)
    def schedule() -> str:
        return subprocess.run(["/bin/bash", str(PKG / "scripts" / "install-schedule.sh")], cwd=str(alone),
                              env=dict(env, HOME=str(alone), MOBLEE_PRACTICE="1"), capture_output=True, text=True,
                              timeout=60).stdout
    notice = "a notice that \u201cbash\u201d can run in the background. That is Moblee's Saturday check"
    first = schedule()
    check(notice in first and first.index(notice) < first.index("Schedule written"),
          "the first time, the schedule says what the Mac's notice is before it is set")
    check(notice not in schedule(), "and an update that sets it again does not")

    srv.shutdown()
    print(f"\n{PASSED} passed, {len(FAILED)} failed")
    for f in FAILED:
        print(f"  FAIL  {f}")
    print(f"(the throwaway folder is {root})")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
