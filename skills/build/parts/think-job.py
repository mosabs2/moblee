#!/usr/bin/env python3
"""think-job.py - a scheduled job that asks the assistant.

Moblee's shape for anything that runs on a schedule and needs Claude to think:
a morning page, a weekly tidy, a check that reads and writes. It stays in the
build skill's folder and is pointed at a thing's folder:

    python3 think-job.py --app <wiki>/apps/<name>           # run it now
    python3 think-job.py --app <wiki>/apps/<name> --dry-run # say what it would run

The thing's folder holds what the job needs:

    prompt.md      what to ask, written by the assistant with the owner; the
                   wiki's folder and the day it runs are filled in for
                   __VAULT__ and __TODAY__
    fence.json     what the assistant may do while it runs: a list of allowed
                   tools and rules in Claude's own form, a time limit in
                   minutes, the lowest battery level it will start at, and
                   whether to alert the phone when it finishes or fails
    state/         last-run.json and job-log.txt, as every job keeps, and
                   last-answer.md, the assistant's reply in full

What it does, in order. It will not start on battery below the level in the
fence (the owner's laptop may be closed and unplugged: the job then waits for
the next wake, which the Mac's scheduler gives it). It finds Claude's engine:
the one inside the Claude app, newest first, else `claude` on the path. It
reads a long-lived sign-in from ~/.config/moblee/claude-token if the owner
made one with `claude setup-token` (without it the engine uses the Mac's own
sign-in, which a scheduled job may not reach). It runs the engine once, with
the prompt, inside the wiki folder, with the fence as its only permissions and
no way to ask anybody anything, and stops it at the time limit. The wiki's own
.claude/settings.local.json is left out of the run, because Claude adds its
allow list to the fence rather than replacing it. It records the run as every
job does, keeps the answer, and sends one line to the phone if the fence says
so: that the job finished or did not, and the path of the file to read, never
anything Claude wrote.

Rules it keeps. It never deletes. The delete guard is registered in the
owner's own Claude settings, which the run keeps, so it still checks every
command when nobody is watching (tested with Claude Code 2.1). The fence does
not lean on it: the fence is a list of what is allowed (reading and writing in
the wiki, and a few plain commands), never a list of what is not, and anything
else written into fence.json is dropped and named; the prompt is told the same.

(After 0.17.0) The wiki's walls. A run reads, writes and runs commands only
inside the wiki. A fence written before this (the bare Read, Grep, Glob, Edit
and Write, which let a run read and write anywhere on the Mac) is read the new
way at every run, so a job switched on before needs no change and keeps its
pin: Read, Edit and Write become Read(./**) and Edit(./**), the wiki's own
folder; cat, head, tail, wc and grep are dropped, since the file tools read
the wiki and those commands could read any file; and nothing may be written
into hub/, which the owner's next Hub send would carry. Rules alone cannot say
"git commit, but not -F <a file anywhere>", nor tell the wiki's scripts/ from
a scripts/ folder somewhere else, nor hold Grep and Glob to a folder, so
every step also goes through fence-guard.py beside this file, a hook that
refuses anything that leaves the wiki (see that file). Without the guard the
run has no shell and no search. The run is told which wiki it is in
(MOBLEE_FENCE_VAULT, which log-append.py also reads), its shell is kept in
the wiki's folder between commands, it has no web tools and none of the
owner's connections to other apps (--strict-mcp-config), and the first-week tour and the tutor's
tip stay quiet (MOBLEE_NO_TOUR), since nobody is there and a job's run is not
a day of the owner's use.

(After 0.17.1) Deny by default. 0.17.1 put the guard on the shell and the
file tools by name, and another of Claude's tools ran a command the check did
not see. Now the run is given only the
tools its fence allows (--tools: the shell, Read, Edit and Write, Grep and
Glob), so no other tool of Claude's exists for it; the guard sees every step
of every tool and refuses any tool it does not judge; and the never list
names the tools that run a command, start a helper, schedule or send.

It never retries a failed run on its own: a failed run is recorded and
alerted, and the owner or the assistant looks. It runs once per start,
however many scheduled hours were missed while the laptop slept.
"""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path(os.path.expanduser("~"))
TOKEN_FILE = HOME / ".config" / "moblee" / "claude-token"
DEFAULT_FENCE = {
    "allowed_tools": ["Read(./**)", "Grep", "Glob", "Edit(./**)",
                      "Bash(git add:*)", "Bash(git commit:*)", "Bash(git status:*)", "Bash(git log:*)",
                      "Bash(ls:*)", "Bash(date:*)", "Bash(python3 scripts/log-append.py:*)"],
    "minutes": 20,
    "battery_floor": 30,
    "alert": True,
    "model": "",
}


def now() -> datetime.datetime:
    return datetime.datetime.now()


def record(state: Path, started: datetime.datetime, ok: bool, message: str) -> None:
    state.mkdir(parents=True, exist_ok=True)
    finished = now()
    (state / "last-run.json").write_text(json.dumps({
        "started": started.isoformat(timespec="seconds"),
        "finished": finished.isoformat(timespec="seconds"),
        "ok": ok,
        "message": message,
        "thinking": True,
    }, indent=2) + "\n", encoding="utf-8")
    with open(state / "job-log.txt", "a", encoding="utf-8") as fh:
        fh.write(f"{finished.strftime('%Y-%m-%d %H:%M:%S')} {'ok' if ok else 'FAILED'} {message}\n")


def on_battery_below(floor: int) -> tuple[bool, str]:
    """True if the Mac is on battery and below the floor. A Mac with no
    battery, or whose state cannot be read, is never held back."""
    if floor <= 0:
        return False, "no battery floor set"
    try:
        r = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False, "battery state unreadable; running"
    text = r.stdout
    if "Battery Power" not in text:
        return False, "on mains power, or no battery"
    m = re.search(r"(\d{1,3})%", text)
    if not m:
        return False, "battery level unreadable; running"
    level = int(m.group(1))
    if level < floor:
        return True, f"on battery at {level}%, below the {floor}% it waits at; it will run at the next wake on power"
    return False, f"on battery at {level}%"


def find_engine() -> str | None:
    """Claude's engine: the one inside the Claude app, newest version first,
    else `claude` on the path. The app's copy is what every Moblee owner has."""
    override = os.environ.get("MOBLEE_ENGINE")
    if override:
        return override
    pattern = str(HOME / "Library" / "Application Support" / "Claude" / "claude-code" / "*" / "*"
                  / "claude.app" / "Contents" / "MacOS" / "claude")
    found = []
    for p in glob.glob(pattern):
        parts = Path(p).parts
        try:
            version = parts[-6]
        except IndexError:
            version = "0"
        key = tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", version))
        found.append((key, p))
    if found:
        found.sort()
        return found[-1][1]
    return shutil.which("claude")


def read_fence(app: Path) -> dict:
    fence = dict(DEFAULT_FENCE)
    try:
        loaded = json.loads((app / "fence.json").read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            for k in DEFAULT_FENCE:
                if k in loaded:
                    fence[k] = loaded[k]
    except (OSError, ValueError):
        pass
    tools = fence.get("allowed_tools")
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
        tools = list(DEFAULT_FENCE["allowed_tools"])
    # The fence is a list of what is allowed, never a list of what is not: a
    # tool is kept only if it is one of the file tools, or a command rule of
    # the exact form Bash(<prefix>:*) whose prefix is one this job may run.
    # Anything else written into the file, however spelt, is dropped and named.
    # (After 0.17.0) A file tool is kept as the rule for the wiki's own folder,
    # whichever way the fence spells it, so a fence written before, with the
    # bare names that reached the whole Mac, is read the new way at every run.
    kept, dropped, retired = [], [], []
    for t in tools:
        t = t.strip()
        if t in PLAIN_TOOLS:
            rule = PLAIN_TOOLS[t]
            if rule not in kept:
                kept.append(rule)
            continue
        m = re.fullmatch(r"Bash\(([^()*:]+):\*\)", t)
        if m and " ".join(m.group(1).split()) in BASH_PREFIXES:
            rule = "Bash(" + " ".join(m.group(1).split()) + ":*)"
            if rule not in kept:
                kept.append(rule)
            continue
        if m and " ".join(m.group(1).split()) in RETIRED_PREFIXES:
            retired.append(t)
            continue
        dropped.append(t)
    fence["allowed_tools"] = kept
    fence["dropped"] = dropped
    fence["retired"] = retired
    try:
        fence["minutes"] = max(1, min(int(fence["minutes"]), 120))
    except (TypeError, ValueError):
        fence["minutes"] = DEFAULT_FENCE["minutes"]
    try:
        fence["battery_floor"] = max(0, min(int(fence["battery_floor"]), 100))
    except (TypeError, ValueError):
        fence["battery_floor"] = DEFAULT_FENCE["battery_floor"]
    alert = fence.get("alert", True)
    if isinstance(alert, str):
        alert = alert.strip().lower() in ("yes", "true", "on", "1")
    fence["alert"] = bool(alert) if isinstance(alert, (bool, int)) else True
    model = str(fence.get("model") or "").strip()
    fence["model"] = model if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.\-]{0,63}", model) else ""
    return fence


# (After 0.17.0) Each file tool, and the rule it becomes. Read and Edit become
# the rules for the wiki's own folder, the run's working folder (a bare name
# let a run read or write any file on the Mac; Edit rules cover Write). Grep
# and Glob are kept by name, since Claude offers no search tool the fence does
# not name, and the guard holds every search to the wiki; with no guard they
# are dropped with the shell.
PLAIN_TOOLS = {"Read": "Read(./**)", "Read(./**)": "Read(./**)", "Grep": "Grep", "Glob": "Glob",
               "Edit": "Edit(./**)", "Write": "Edit(./**)", "Edit(./**)": "Edit(./**)"}
NEEDS_GUARD = ("Bash(", "Grep", "Glob")
# (0.17.0) The settings Claude reads for a job: the owner's own and the
# wiki's shared ones, never the wiki's local file, whose allow list would
# otherwise be added to the fence.
FENCE_SETTING_SOURCES = "user,project"
NEVER_TOOLS = ["Edit(scripts/**)", "Write(scripts/**)", "Edit(apps/**/fence.json)", "Write(apps/**/fence.json)",
               "Edit(apps/**/prompt.md)", "Write(apps/**/prompt.md)", "Edit(.claude/**)", "Write(.claude/**)",
               "Edit(.git/**)", "Write(.git/**)", "Edit(.gitignore)", "Write(.gitignore)",
               "Edit(**/*.py)", "Write(**/*.py)", "Edit(**/*.sh)", "Write(**/*.sh)",
               # (after 0.17.0) the Hub copy: the owner's next Hub send commits
               # everything in it and pushes it to the group
               "Edit(hub/**)", "Write(hub/**)",
               "Bash(git commit --amend:*)", "Bash(git commit -a:*)",
               # (after 0.17.0) and nothing fetched from or sent to the web,
               # whatever the owner's own settings allow elsewhere
               "WebFetch", "WebSearch"] + [
               # (after 0.17.1) and none of Claude's other tools that run a
               # command, start a helper, schedule, publish or send, by name,
               # although --tools leaves them out already and the guard refuses
               # any tool it does not judge
               "Monitor", "PowerShell", "Agent", "Task", "Workflow", "Skill", "SlashCommand",
               "CronCreate", "CronDelete", "ScheduleWakeup", "RemoteTrigger", "PushNotification",
               "SendMessage", "DesignSync", "EnterWorktree", "ExitWorktree", "NotebookEdit",
               # and never the wiki's rules, which every later run obeys
               "Edit(**/CLAUDE.md)", "Write(**/CLAUDE.md)", "Edit(**/AGENTS.md)", "Write(**/AGENTS.md)",
               "Edit(**/CLAUDE.local.md)", "Write(**/CLAUDE.local.md)",
               # nor the files the updater owns
               "Edit(VERSION)", "Write(VERSION)", "Edit(dashboard/**)", "Write(dashboard/**)"]
# (After 0.17.1) The only tools the run is given at all (Claude's --tools):
# what the fence allows, and nothing else of Claude's. A tool not named here
# does not exist for the run, so a tool Claude adds later is not offered.
RULE_TOOLS = (("Bash(", ("Bash",)), ("Read(", ("Read",)), ("Edit(", ("Edit", "Write")),
              ("Grep", ("Grep",)), ("Glob", ("Glob",)))


def run_tools(allowed: list) -> str:
    """The --tools list for a fence's allow list: Bash for a command rule,
    Read for Read(./**), Edit and Write for Edit(./**), Grep and Glob."""
    names = []
    for rule in allowed:
        for start, tools in RULE_TOOLS:
            if rule.startswith(start):
                names += [t for t in tools if t not in names]
    return ",".join(names or ["Read"])


BASH_PREFIXES = {"git add", "git commit", "git status", "git log", "git diff", "git show",
                 "ls", "date", "pwd",
                 "python3 scripts/log-append.py", "python3 scripts/lint-v2.py",
                 "python3 scripts/compact-rotate.py", "python3 scripts/weekly-card.py"}
# (After 0.17.0) Commands a fence written before may still name, dropped
# quietly: each could read any file on the Mac, and the file tools read the wiki.
# (After 0.17.1) The check-up too: its --card-file overwrites a file and its
# --prove-saving starts a Claude run of its own, and no job Moblee ships uses it.
RETIRED_PREFIXES = {"cat", "head", "tail", "wc", "grep", "python3 scripts/moblee-doctor.py"}
# The hook every step of the run goes through (see fence-guard.py), and the
# variables that tell it, and log-append.py, which wiki the run is in.
GUARD = Path(os.path.realpath(__file__)).parent / "fence-guard.py"
# Desktop-app markers a run started from the Claude app would otherwise pass
# on to the job's own Claude, as the dashboard already strips them.
STRIP_ENV = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "__CFBundleIdentifier")


def vault_of(app: Path) -> Path | None:
    """The wiki this thing lives in: apps/<name>/ directly under it, and
    nowhere else, so a folder that merely sits below a wiki somewhere is not
    run in that wiki."""
    if app.parent.name != "apps":
        return None
    p = app.parent.parent
    if (p / "wiki").is_dir() and any((p / f).is_file() for f in ("CLAUDE.md", "AGENTS.md")):
        return p
    return None


def guard_settings() -> dict:
    """The --settings that put fence-guard.py before every step of the run.
    (After 0.17.1) Claude lets a step through when a hook ends any way but
    exit 2, so the command turns every failure (a damaged guard, no Python
    there after a macOS upgrade) into exit 2, as fence-guard.py's own
    hook_command() does.
    (After 0.17.1) For every tool ("*"), not only the shell and the file
    tools: another of Claude's tools ran a command the check did not see, and
    the guard now refuses any tool it does not judge. And no skill runs a command as it
    loads, where Claude knows the setting."""
    command = shlex.quote("/usr/bin/python3") + " " + shlex.quote(str(GUARD)) + " || exit 2"
    return {"disableSkillShellExecution": True, "hooks": {"PreToolUse": [
        {"matcher": "*", "hooks": [{"type": "command", "command": command, "timeout": 20}]}]}}


def from_wiki(path: Path, vault: Path) -> str:
    """(0.18.3) A file's path from the wiki down (apps/<name>/state/...), for an
    alert. The whole path named the Mac's account (/Users/<account>/...), and an
    alert goes to the phone through ntfy.sh, where anyone with the topic can
    read it."""
    try:
        return path.relative_to(vault).as_posix()
    except ValueError:
        return f"apps/{path.parent.parent.name}/{path.parent.name}/{path.name}"


def notify(app: Path, title: str, line: str) -> None:
    """Through the thing's own notify.py if it has one; silent otherwise."""
    script = app / "notify.py"
    if not script.is_file():
        return
    try:
        subprocess.run([sys.executable, str(script), title, line], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app", required=True, help="the thing's folder, apps/<name> in the wiki")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    app = Path(a.app).expanduser().resolve()
    state = app / "state"
    started = now()
    title = app.name
    try:
        m = json.loads((app / "app.json").read_text(encoding="utf-8"))
        if isinstance(m, dict) and m.get("title"):
            title = str(m["title"])
    except (OSError, ValueError):
        pass
    vault = vault_of(app)
    if vault is None:
        # nothing is written into a folder that is not a thing in a wiki
        print(f"{app} is not apps/<name>/ inside a wiki; nothing was run")
        return 1
    prompt_file = app / "prompt.md"
    if prompt_file.is_symlink():
        record(state, started, False, "prompt.md is a link to somewhere else, which is not read")
        return 1
    if not prompt_file.is_file():
        record(state, started, False, "no prompt.md: the assistant writes what to ask, with the owner")
        return 1
    fence = read_fence(app)
    for t in fence.get("dropped", []):
        print(f"not allowed by this job, and dropped from the fence: {t}")
    if not GUARD.is_file():
        # no guard, no shell and no search: the rules alone cannot keep a
        # command or a search in the wiki
        shell = [t for t in fence["allowed_tools"] if t.startswith(NEEDS_GUARD)]
        fence["allowed_tools"] = [t for t in fence["allowed_tools"] if not t.startswith(NEEDS_GUARD)]
        if shell:
            print("Moblee's fence-guard.py is not beside think-job.py, so this run has no shell and no "
                  f"search: {', '.join(shell)}")
    held, why = on_battery_below(fence["battery_floor"])
    if held:
        record(state, started, True, f"not run: {why}")
        print(f"not run: {why}")
        return 0
    engine = find_engine()
    if not engine:
        record(state, started, False, "Claude could not be started on this Mac: the Claude app was not found")
        notify(app, title, "did not run: Claude could not be started on this Mac; open the Claude app once and tell your assistant")
        return 1
    prompt = prompt_file.read_text(encoding="utf-8")
    prompt = (prompt.replace("__VAULT__", str(vault))
              .replace("__TODAY__", started.strftime("%-d %B %Y")))
    prompt = (prompt.rstrip() + "\n\nYou are running on a schedule with nobody watching. Never delete, move "
              "out of the wiki or rewrite history; append or write new dated files. Read and write only "
              "inside the wiki, with the file tools; the shell runs one plain command at a time from the "
              "wiki's folder. If something cannot be done, say so in one line and stop.\n")
    allowed = fence["allowed_tools"] or ["Read(./**)"]
    # (0.17.0) The fence is the whole allow list. Claude adds the wiki's own
    # .claude/settings.local.json allow list to --allowedTools rather than
    # replacing it (tested with Claude Code 2.1), so the wiki's local settings
    # are left out: "user,project" keeps the owner's own settings, where the
    # delete guard is registered, and the wiki's CLAUDE.md. dontAsk refuses
    # anything the fence does not name, without asking anyone.
    cmd = [engine, "-p", prompt, "--setting-sources", FENCE_SETTING_SOURCES,
           "--permission-mode", "dontAsk", "--output-format", "text",
           # (after 0.17.1) only the tools the fence allows exist for the run
           "--tools", run_tools(allowed),
           "--allowedTools", ",".join(allowed),
           # what no job may ever write, whatever the fence allows: the wiki's
           # own scripts and hooks (a script written and then run is unbounded),
           # its own prompt and fence, Claude's settings, git's own folder, and
           # a commit that rewrites history
           "--disallowedTools", ",".join(NEVER_TOOLS),
           # (after 0.17.0) no connections to other apps or services: the
           # owner's own MCP servers are left out of a run nobody watches
           "--strict-mcp-config"]
    if GUARD.is_file():
        # (after 0.17.0) every step checked against the wiki's walls first
        cmd += ["--settings", json.dumps(guard_settings())]
    if fence["model"]:
        cmd += ["--model", fence["model"]]
    env = dict(os.environ)
    for k in STRIP_ENV:
        env.pop(k, None)
    # (after 0.17.0) which wiki the run is in, for the guard and log-append.py,
    # and the shell kept in the wiki's folder between one command and the next
    env.update(MOBLEE_FENCE_VAULT=str(vault), MOBLEE_VAULT=str(vault),
               CLAUDE_BASH_MAINTAIN_PROJECT_WORKING_DIR="1",
               # nobody is there to be shown the first-week tour or the tutor's
               # tip, and a job's run is not a day of the owner's use
               MOBLEE_NO_TOUR="1")
    env.pop("MOBLEE_FENCE_READ", None)
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if token:
            env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    except OSError:
        pass
    if a.dry_run:
        shown = [c if c is not prompt else f"<prompt, {len(prompt)} characters>" for c in cmd]
        print("would run, in", vault)
        print(" ", " ".join(shown))
        print("  time limit", fence["minutes"], "minutes; battery floor", fence["battery_floor"], "%; alert", fence["alert"])
        print("  sign-in:", "the long-lived token" if "CLAUDE_CODE_OAUTH_TOKEN" in env else "the Mac's own")
        print("  every step checked by", GUARD if GUARD.is_file() else "nothing: fence-guard.py is missing, so no shell")
        return 0
    try:
        r = subprocess.run(cmd, cwd=str(vault), capture_output=True, text=True,
                           timeout=fence["minutes"] * 60, env=env)
    except subprocess.TimeoutExpired:
        record(state, started, False, f"stopped at the {fence['minutes']}-minute limit")
        if fence["alert"]:
            notify(app, title, f"did not finish: stopped at the {fence['minutes']}-minute limit; see {from_wiki(state / 'job-log.txt', vault)}")
        return 1
    except OSError as exc:
        record(state, started, False, f"Claude could not be started ({exc})")
        if fence["alert"]:
            notify(app, title, f"did not run: Claude could not be started; see {from_wiki(state / 'job-log.txt', vault)}")
        return 1
    state.mkdir(parents=True, exist_ok=True)
    (state / "last-answer.md").write_text(
        f"# {title}, {started.strftime('%-d %B %Y %H:%M')}\n\n{r.stdout.strip()}\n", encoding="utf-8")
    if r.returncode != 0:
        tail = (r.stderr.strip().splitlines() or ["no reason given"])[-1][:200]
        record(state, started, False, f"Claude ended with an error: {tail}")
        if fence["alert"]:
            notify(app, title, f"did not finish; see {from_wiki(state / 'job-log.txt', vault)}")
        return 1
    first = (r.stdout.strip().splitlines() or ["finished"])[0][:160]
    record(state, started, True, first)
    if fence["alert"]:
        # (after 0.17.0) the path only: what Claude wrote stays on the Mac.
        # (0.18.3) and the path from the wiki down: the whole one named the account
        notify(app, title, f"finished; the answer is at {from_wiki(state / 'last-answer.md', vault)}")
    print(first)
    return 0


if __name__ == "__main__":
    sys.exit(main())
