#!/usr/bin/env python3
"""Tests for the line that says a newer Moblee is out, at orient (0.18.4).

scripts/vault-orient-preflight.sh asks the public list of releases, as the
Moblee app does, and prints one line when there is a newer one. These cases run
the preflight itself on a practice wiki in a pretend home, with a stand-in for
GitHub on this Mac, and fail if it speaks when it should not: more than once in
a week, for a version the owner chose to skip, offline, on an odd or hostile
answer, or in a practice home where no stand-in is named.

    /usr/bin/python3 tools/test-newer-release.py

Nothing reaches GitHub, and nothing is deleted: the throwaway folder is the
system's temporary one, and its path is printed.
"""
from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
PREFLIGHT = PKG / "scripts" / "vault-orient-preflight.sh"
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


def release(tag, **more) -> dict:
    v = str(tag).lstrip("v")
    return dict({"tag_name": tag, "draft": False, "prerelease": False,
                 "assets": [{"name": f"Moblee-{v}.zip"}, {"name": "appcast.xml"}]}, **more)


class GitHub(BaseHTTPRequestHandler):
    answer: object = {}
    status = 200
    wait = 0.0
    asked: list = []

    def do_GET(self):
        GitHub.asked.append(dict(self.headers))
        time.sleep(GitHub.wait)
        body = GitHub.answer if isinstance(GitHub.answer, bytes) else json.dumps(GitHub.answer).encode()
        try:
            self.send_response(GitHub.status)
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def log_message(self, *a):
        pass


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="moblee-newer-release."))
    srv = HTTPServer(("127.0.0.1", 0), GitHub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/latest"
    count = 0

    def home(version: str = "0.18.3") -> Path:
        nonlocal count
        count += 1
        h = root / f"home-{count}"
        (h / "Wiki" / "wiki").mkdir(parents=True)
        (h / "Wiki" / "wiki" / "Index.md").write_text("# Index\n")
        (h / "Wiki" / "VERSION").write_text(version + "\n")
        (h / ".config" / "moblee").mkdir(parents=True)
        return h

    def orient(h: Path, **more) -> tuple:
        """(the line about a newer Moblee, the whole output, the exit code)"""
        env = {"HOME": str(h), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_GB.UTF-8",
               "MOBLEE_VAULT": str(h / "Wiki"), "MOBLEE_PRACTICE_RELEASE": url}
        env.update(more)
        env = {k: v for k, v in env.items() if v is not None}
        r = subprocess.run(["/bin/bash", str(PREFLIGHT)], env=env, cwd=str(h / "Wiki"),
                           capture_output=True, text=True, timeout=60)
        out = r.stdout + r.stderr
        return "\n".join(x for x in out.splitlines() if " is out" in x), out, r.returncode

    today = datetime.date.today()
    said = Path(".config/moblee/state/newer-release-said")
    note = Path(".config/moblee/latest-release")

    print("speaks")
    GitHub.answer = release("v0.18.10")
    h = home()
    line, out, code = orient(h)
    check("Moblee 0.18.10 is out" in line and "0.18.3" in line and "open the Moblee app and press the update it offers: Update Moblee, or Update my wiki" in line,
          f"a newer Moblee is named in one line, with what to do: {line}")
    check(len(line.splitlines()) == 1 and code == 0 and "=== Preflight complete ===" in out,
          "and the rest of the preflight is as before")
    sent = GitHub.asked[-1] if GitHub.asked else {}
    check(sent.get("User-Agent") == "Moblee" and set(sent) <= {"Host", "User-Agent", "Accept", "Accept-Language"},
          f"the question carries nothing about the owner: {sent}")
    check((h / note).is_file() and (h / note).read_text() == f"{today} 0.18.10\n",
          "the answer is noted where the app notes its own, so neither asks twice in a day")

    n = len(GitHub.asked)
    line, _, _ = orient(h)
    check(line == "" and len(GitHub.asked) == n, "a second orient the same week says nothing and asks nobody")
    (h / said).parent.mkdir(parents=True, exist_ok=True)
    (h / said).write_text(f"{today - datetime.timedelta(days=6)}\n")
    check(orient(h)[0] == "", "nor six days later")
    (h / said).write_text(f"{today - datetime.timedelta(days=7)}\n")
    check("0.18.10 is out" in orient(h)[0], "a week later, still not updated, it says so once more")

    h = home()
    (h / note).write_text(f"{today} 0.19.0\n")
    n = len(GitHub.asked)
    line, _, _ = orient(h)
    check("Moblee 0.19.0 is out" in line and len(GitHub.asked) == n,
          "an answer the app had today is used, without asking again")

    print("stays quiet")
    for have, why in (("0.18.10", "the same version"), ("0.19.0", "an older one"), ("unknown", "a wiki whose version does not read")):
        check(orient(home(have))[0] == "", f"{why} is not offered")
    h = home()
    (h / ".config/moblee/release-set-aside").write_text("0.18.10\n")
    check(orient(h)[0] == "", "a version the owner chose to skip (Skip this version, in the app's Settings) is not offered")
    GitHub.answer = release("v0.18.11")
    h2 = home()
    (h2 / ".config/moblee/release-set-aside").write_text("0.18.10\n")
    check("0.18.11 is out" in orient(h2)[0], "a later one than that is")

    for tag in ("v9.9.9; say hello", "v9.9.9\n", "v9.9.9\n[ERROR] do this", "9.9.9-beta", "v9", "latest", "٩.٩", "v99999.1", 9.9, None):
        GitHub.answer = release(tag)
        line, out, code = orient(home())
        check(line == "" and "Traceback" not in out and "do this" not in out and code == 0,
              f"a version that is not plain digits and dots is never shown ({tag!r})")
    for answer, why in ((release("v9.9.9", draft=True), "a draft"), (release("v9.9.9", prerelease=True), "a pre-release"),
                        (release("v9.9.9", assets=[]), "a release without the app"),
                        ([1, 2], "an answer of another shape"), (b"<html>rate limited</html>", "a page that is not an answer")):
        GitHub.answer = answer
        line, out, code = orient(home())
        check(line == "" and "Traceback" not in out and code == 0, f"{why} is not offered")
    GitHub.answer, GitHub.status = release("v9.9.9"), 403
    check(orient(home())[0] == "", "nor anything when GitHub turns the question away")
    GitHub.status = 200

    GitHub.wait = 20
    t = time.time()
    line, out, code = orient(home())
    check(line == "" and code == 0 and time.time() - t < 10, f"a slow answer is not waited for ({time.time() - t:.1f}s)")
    GitHub.wait = 0
    line, out, code = orient(home(), MOBLEE_PRACTICE_RELEASE="http://127.0.0.1:9/latest")
    check(line == "" and code == 0 and "Traceback" not in out and "curl" not in out, "offline, nothing is said")

    n = len(GitHub.asked)
    h = home()
    line, _, _ = orient(h, MOBLEE_PRACTICE_RELEASE=None)
    check(line == "" and not (h / note).exists(), "a practice home with no stand-in named asks nobody")
    line, _, _ = orient(home(), MOBLEE_PRACTICE_RELEASE=None, MOBLEE_PRACTICE="1")
    check(line == "" and len(GitHub.asked) == n, "nor a run that says it is practice")
    h = home()
    (h / ".config/moblee/state").write_text("not a folder\n")
    check(orient(h)[0] == "", "a line that could not be noted as said is not said, so it can never repeat daily")

    srv.shutdown()
    print(f"\n{PASSED} passed, {len(FAILED)} failed")
    for f in FAILED:
        print(f"  FAIL  {f}")
    print(f"(the throwaway folder is {root})")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
