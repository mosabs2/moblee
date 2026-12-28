#!/usr/bin/env python3
"""fence-guard.py - each step of a run nobody is watching, checked against the wiki's walls.

Moblee starts Claude with nobody at the screen in two places: a scheduled job
that asks the assistant (think-job.py, beside this file) and the dashboard's
Ask box (dashboard/server.py, which keeps an identical copy of this file
beside it). Both give Claude a short list of permission rules, and both start
Claude with this file as a hook that runs before every step. It only ever
narrows: a step it lets through must still pass the rules.

Why rules alone are not enough. A rule names a command by how it starts, so it
cannot say "git commit, but not -F <a file anywhere on the Mac>" or "git log,
but not --output=<a file anywhere>"; and a rule such as
Bash(python3 scripts/log-append.py:*) matches that script in any folder the
shell has moved into. Both were shown on a live run of a 0.17.0 job.

(After 0.17.1) Every tool, not only the ones it knows. The hook is installed
for every tool ("*"), and a tool it does not judge below, or name as
harmless, is refused, so a tool added to Claude later is refused before
anyone has heard of it. The run is also started with only the tools honest work needs
(--tools) and the rest on its never list, so this file is one of three walls.

What it lets through.

  A skill (the Ask box only: a scheduled job has no skills) when it is one
  installed in a folder named in MOBLEE_FENCE_READ or the wiki's own
  .claude/skills, by a plain name, and nothing in its folder asks Claude to
  run a command as the skill loads (!`...` or a ```! block), since that
  command would not come through this hook. A skill built into Claude or
  from a plugin is refused. The run's settings also switch that kind of
  command off, where Claude knows the setting.

  TodoWrite and ToolSearch, which touch no file and run nothing (a tool that
  ToolSearch loads is judged here when it is used).

  The file tools (Read, Grep, Glob, Edit, Write, MultiEdit, NotebookEdit) may
  name only paths inside the wiki, after following links, or inside a folder
  named in MOBLEE_FENCE_READ for reading. Reading anything inside the wiki is
  allowed, hub/, scripts/ and hidden files included. A write never goes into a
  hidden file or folder, scripts/, hub/, the dashboard's own files (its
  charts list apart), a thing's fence, prompt or app.json, the dashboard's
  record of its runs, a program or scheduler file (scripts, JavaScript,
  anything inside an .app or .workflow), a web page (.html, .svg), the
  wiki's VERSION or a template (_TEMPLATE.md), or the wiki's rules
  (CLAUDE.md, AGENTS.md, CLAUDE.local.md, at any depth). Any other page in
  the wiki may be written, those the assistant reads as instructions
  included. What a page holds is not judged. A Mac's disk does not tell SCRIPTS from scripts, nor an s from
  the long s (U+017F), so every name is compared as the disk names it where
  it exists, and otherwise folded (NFKC and case folding); a write to a
  folder or file that is a protected one under another name (the same device
  and inode) is refused too.

  The shell runs one plain command at a time, of at most 64 words and 4,000
  characters, in the wiki's own folder: no
  chains, pipes, redirections, $, backticks, wildcards, cd or zsh's =word.
  Only these shapes pass, each with paths inside the wiki:
    date with a format, an adjustment such as -v-1d, and pwd;
    git status, log, diff, show and add with the options listed below,
    git commit with a message (-m) and nothing else, git mv, and only in a
    wiki with its own .git folder;
    ls, and mkdir -p;
    mv from raw/ or Clippings/ to raw/ or Clippings/;
    a move (mv or git mv) of plain files only: never a folder or a link,
    never onto a file that is there, each end held to the write walls by
    the path it ends at; and no script is given a folder but the wiki's own;
    python3 scripts/<name>.py, the copy in the wiki's own scripts/ folder:
      log-append.py with --type, --title and --body as text and --body-file
        a file inside the wiki with no hidden part;
      compact-rotate.py --vault <the wiki>; lint-v2.py, with --out only
        inside outputs/; weekly-card.py, with --week only a date;
      none of Moblee's other scripts (the check-up, the Hub tool, the
        end-of-reply save and the rest), which nothing unwatched needs;
      a script of the owner's own with every argument that could be a path
        (a word, an --opt= or joined -x value, and each piece of it between
        = , and :) held to the walls a write is held to, or the wiki's own
        folder.

    MOBLEE_FENCE_VAULT   the wiki's folder, set by whoever started the run;
                         without it every step is refused
    MOBLEE_FENCE_READ    more folders that may be read, one a line (the
                         dashboard names the installed skills)

    fence-guard.py               the hook: reads the step on stdin
    fence-guard.py --settings    the --settings JSON that installs it

Exit 2 refuses the step, with the reason on stderr, which Claude is shown.
A step not judged within DEADLINE seconds is refused, and every slow path in
this file is bounded.
Anything unexpected refuses too, since a hook that fails any other way would
let the step through; and the command that installs it ends "|| exit 2", so a
damaged copy of this file, or no Python where the command names it, refuses
every step rather than letting each one through. Standard-library Python
only; works on the Mac's own Python 3.9.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import signal
import stat
import sys
import unicodedata

HERE = os.path.dirname(os.path.realpath(__file__))
FILE_TOOLS = ("Read", "Grep", "Glob", "Edit", "Write", "MultiEdit", "NotebookEdit")
WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
# (After 0.17.1) The hook is installed for every tool, and verdict() refuses
# any tool it does not judge or name here.
MATCHER = "*"
HARMLESS_TOOLS = ("TodoWrite", "ToolSearch")
# Settings that go with the hook: a skill may not run a command as it loads
# (Claude Code 2.1 and later know this setting; an older one ignores it, and
# this file refuses such a skill anyway).
EXTRA_SETTINGS = {"disableSkillShellExecution": True}
# Program files a write may never make or change, whatever the letter case.
PROGRAM_SUFFIXES = (".py", ".pyc", ".sh", ".bash", ".zsh", ".command", ".applescript", ".scpt", ".plist",
                    ".js", ".mjs", ".cjs", ".terminal", ".tool")
# Folders whose contents the Mac runs as a program when they are opened.
BUNDLE_SUFFIXES = (".app", ".workflow")
# Pages a browser runs code in when they are opened (the dashboard serves the
# Wiki Galaxy's, and a thing's server its own).
PAGE_SUFFIXES = (".html", ".htm", ".xhtml", ".svg")
# The wiki's rules, which every later run and conversation reads and obeys.
RULE_FILES = ("claude.md", "agents.md", "claude.local.md")
# (After 0.17.1) Files the updater owns (scripts/update.sh) that no honest
# run writes: the wiki's VERSION, and in dashboard/ everything but the charts
# list the dashboard's README invites an ask to add to.
DASHBOARD_WRITABLE = ("dashboard-charts.json",)
# Seconds a step may take to judge; the settings give the hook 20.
DEADLINE = 8
# The longest shell command judged, in words and in characters.
MAX_WORDS, MAX_COMMAND = 64, 4000
# A thing's own files under apps/<name>/ that say what its job does.
JOB_FILES = ("fence.json", "prompt.md", "app.json")
# Characters a word may hold outside quotes. Everything else outside quotes
# (; & | < > ( ) $ ` * ? [ ] { } ! # \ and a ~ that would expand) is refused.
PLAIN = re.compile(r"[A-Za-z0-9_@%+=:,./^-]")


def hook_command(guard: str, python: str = "/usr/bin/python3") -> str:
    """The hook's command line. Claude lets a step through when a hook ends
    any way but exit 2, so every failure (a damaged guard, no Python there
    after a macOS upgrade) is turned into exit 2. think-job.py and the
    dashboard's server.py build the same line."""
    return f"{shlex.quote(python)} {shlex.quote(guard)} || exit 2"


def settings(guard: str | None = None) -> dict:
    """The settings that install this hook, for Claude's --settings."""
    command = hook_command(guard or os.path.join(HERE, "fence-guard.py"))
    return dict(EXTRA_SETTINGS, hooks={"PreToolUse": [
        {"matcher": MATCHER, "hooks": [{"type": "command", "command": command, "timeout": 20}]}]})


def real(path: str) -> str:
    return os.path.realpath(path)


def within(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def parts_of(path: str, vault: str) -> list:
    rel = os.path.relpath(path, vault)
    return [] if rel == "." else rel.split(os.sep)


def fold(name: str) -> str:
    """A name as a Mac's disk might match it: compatibility forms and letter
    case folded (the long s is an s, SCRIPTS is scripts). Folding too much
    only ever refuses more."""
    return unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", name).casefold())


_LISTED: dict = {}


def listed(parent: str) -> tuple:
    """(names, folded names) of a folder, read once per step."""
    if parent not in _LISTED:
        names = os.listdir(parent)
        _LISTED[parent] = (names, [fold(n) for n in names])
    return _LISTED[parent]


def entry_name(parent: str, part: str) -> str:
    """The name the disk itself gives the entry `part` reaches in `parent`."""
    try:
        names, folded = listed(parent)
        if part in names:
            return part
        want = os.lstat(os.path.join(parent, part))
    except OSError:
        return part
    f = fold(part)
    alike = [n for n, g in zip(names, folded) if g == f]
    # (after 0.17.1) every other name is tried only in a small folder
    for n in alike + ([n for n in names if n not in alike] if len(names) <= 2000 else []):
        try:
            s = os.lstat(os.path.join(parent, n))
        except OSError:
            continue
        if (s.st_dev, s.st_ino) == (want.st_dev, want.st_ino):
            return n
    return part


def disk_parts(path: str, vault: str) -> list:
    """The parts of a resolved path below the wiki, each part that exists
    named as the disk names it, the rest as given."""
    cur, out, there = vault, [], True
    for part in parts_of(path, vault):
        nxt = os.path.join(cur, part)
        if there and os.path.lexists(nxt):
            part = entry_name(cur, part)
            nxt = os.path.join(cur, part)
        else:
            there = False
        out.append(part)
        cur = nxt
    return out


def folded_parts(path: str, vault: str) -> list:
    return [fold(p) for p in disk_parts(path, vault)]


def hidden(path: str, vault: str) -> bool:
    """A hidden part anywhere below the wiki, whether or not it exists yet."""
    return any(p.startswith(".") for p in folded_parts(path, vault))


# Folders a write never reaches, compared by device and inode as well as by name.
PROTECTED_DIRS = (("scripts",), ("hub",), (".git",), (".claude",), ("dashboard", "vendor"))


def same_as_protected(path: str, vault: str) -> str | None:
    """A write into a protected folder reached under another name (the same
    device and inode), or to a file that has another name too (a hard link,
    which could be one of the wiki's scripts)."""
    ids = set()
    for rel in PROTECTED_DIRS:
        try:
            s = os.stat(os.path.join(vault, *rel))
            ids.add((s.st_dev, s.st_ino))
        except OSError:
            pass
    p = path
    while within(p, vault) and p != vault:
        try:
            s = os.lstat(p)
        except OSError:
            p = os.path.dirname(p)
            continue
        if p == path and stat.S_ISREG(s.st_mode) and s.st_nlink > 1:
            return "a run with nobody watching never writes a file that also has another name"
        if (s.st_dev, s.st_ino) in ids:
            return "a run with nobody watching never writes into a protected folder, by any name"
        p = os.path.dirname(p)
    return None


def write_refusal(path: str, vault: str) -> str | None:
    """Why a write to this resolved path is refused, or None. Each name is
    compared as the disk names it, or folded, since the Mac's disk ignores
    letter case and more."""
    low = folded_parts(path, vault)
    if not low:
        return "that is the wiki's own folder"
    if any(p.startswith(".") for p in low):
        return "a run with nobody watching never writes a hidden file or folder"
    if low[0] in ("scripts", "hub"):
        return f"a run with nobody watching never writes into {low[0]}/"
    if low[-1].endswith(PROGRAM_SUFFIXES) or any(p.endswith(BUNDLE_SUFFIXES) for p in low):
        return "a run with nobody watching never writes a program file"
    if low[-1].endswith(PAGE_SUFFIXES):
        return "a run with nobody watching never writes a web page, which could run code when it is opened"
    if low[-1] in RULE_FILES or low[-1] == "_template.md":
        return "a run with nobody watching never changes the wiki's rules or templates"
    if low == ["version"]:
        return "a run with nobody watching never changes the wiki's VERSION, which Moblee's updater keeps"
    if low[0] == "dashboard" and not (len(low) == 2 and low[1] in DASHBOARD_WRITABLE):
        return "a run with nobody watching never changes the dashboard's own files, its charts list apart"
    if low[0] == "apps" and len(low) == 3 and low[2] in JOB_FILES:
        return "a run with nobody watching never changes what a thing's job does"
    if low[0] == "outputs" and len(low) >= 2 and (low[1] == "dashboard-runs.log" or low[1] == "dashboard-audit"):
        return "a run with nobody watching never changes the record of its own runs"
    return same_as_protected(path, vault)


def path_refusal(raw: str, base: str, vault: str, reads: list, write: bool) -> str | None:
    if not isinstance(raw, str) or not raw:
        return None
    if "\0" in raw:
        return "a path with a null in it"
    p = real(os.path.join(base, os.path.expanduser(raw)))
    if write:
        if not within(p, vault):
            return f"{raw} is outside the wiki, and a run with nobody watching writes only inside it"
        return write_refusal(p, vault)
    if within(p, vault) or any(within(p, r) for r in reads):
        return None
    return f"{raw} is outside the wiki, and a run with nobody watching reads only inside it"


def file_tool(tool: str, inp: dict, cwd: str, vault: str, reads: list) -> str | None:
    write = tool in WRITE_TOOLS
    base = cwd if within(real(cwd), vault) else vault
    for key in ("file_path", "notebook_path", "path"):
        why = path_refusal(inp.get(key), base, vault, reads, write)
        if why:
            return why
    if tool in ("Glob", "Grep"):
        # a pattern or file filter may not climb out of the folder it searches;
        # ".." is refused anywhere in it, since braces ({..,x}) hide a climb
        for key in ("pattern", "glob"):
            v = inp.get(key)
            if tool == "Grep" and key == "pattern":
                continue   # Grep's pattern is the text searched for, not a path
            if isinstance(v, str) and (v.startswith(("/", "~")) or ".." in v or re.search(r"[{,]\s*[/~]", v)):
                return f"the {key} {v} reaches outside the folder it searches"
    return None


def words_of(command: str):
    """The words of one plain command, as the shell would pass them, or None
    when the command is anything more than one plain command."""
    if any(c in command for c in "\n\r\0"):
        return None
    words, cur, have, i, n = [], [], False, 0, len(command)
    while i < n:
        c = command[i]
        if c in " \t":
            if have:
                words.append("".join(cur))
                cur, have = [], False
            i += 1
        elif c == "'":
            j = command.find("'", i + 1)
            if j < 0:
                return None
            cur.append(command[i + 1:j])
            have = True
            i = j + 1
        elif c == '"':
            j, buf = i + 1, []
            while j < n and command[j] != '"':
                ch = command[j]
                if ch in "$`!":
                    return None
                if ch == "\\":
                    if j + 1 < n and command[j + 1] in '"\\':
                        buf.append(command[j + 1])
                        j += 2
                        continue
                    return None
                buf.append(ch)
                j += 1
            if j >= n:
                return None
            cur.append("".join(buf))
            have = True
            i = j + 1
        elif c == "~" and cur and cur[-1][-1:] not in ("=", ":", ""):
            cur.append(c)   # HEAD~2: a tilde inside a word does not expand
            i += 1
        elif c == "=" and (i == 0 or command[i - 1] in " \t=:"):
            # zsh turns =ssh into the program's full path, and with
            # MAGIC_EQUAL_SUBST does the same after an = or a :
            return None
        elif PLAIN.match(c):
            cur.append(c)
            have = True
            i += 1
        else:
            return None
    if have:
        words.append("".join(cur))
    return words


def paths_ok(words: list, cwd: str, vault: str, write: bool = False, hidden_ok: bool = True) -> str | None:
    for w in words:
        p = real(os.path.join(cwd, w))
        if not within(p, vault):
            return f"{w} is outside the wiki"
        if write:
            why = write_refusal(p, vault)
            if why:
                return f"{w}: {why}"
        elif not hidden_ok and hidden(p, vault):
            return f"{w} is a hidden file or folder"
    return None


def move_refusal(srcs: list, dest: str, cwd: str, vault: str) -> str | None:
    """(After 0.17.1) A move (mv or git mv) moves plain files only, never a
    folder or a link, and never onto a file that is there already. Each file
    it takes away and each file it makes is held to the walls a write is held
    to, by the path it ends at, since the walls name paths."""
    if not srcs:
        return "a move here names the files and where they go"
    targets = []
    d = os.path.abspath(os.path.join(cwd, dest))
    into = os.path.isdir(d) and not os.path.islink(d)
    if not into and len(srcs) > 1:
        return "a move of several files goes into a folder that is there already"
    if not into and os.path.lexists(d):
        return f"{dest} is there already, and a move never replaces a file"
    for w in srcs:
        s = os.path.abspath(os.path.join(cwd, w))
        try:
            st = os.lstat(s)
        except OSError:
            return f"{w} is not there to move"
        if not stat.S_ISREG(st.st_mode):
            return f"{w} is not a plain file, and a move here moves plain files only, never a folder or a link"
        t = os.path.join(real(d), os.path.basename(s)) if into else real(d)
        if into and os.path.lexists(t):
            return f"{os.path.basename(s)} is in {dest} already, and a move never replaces a file"
        targets.append((w, real(s)))
        targets.append((dest, t))
    for w, p in targets:
        if not within(p, vault):
            return f"{w} is outside the wiki"
        why = write_refusal(p, vault)
        if why:
            return f"{w}: {why}"
    return None


# git: for each subcommand, the options it may take, exactly or by how they
# start. Anything else beginning with - is refused, so --output, --no-index,
# -F, --file, --amend, --no-verify, --pathspec-from-file and the rest never pass.
GIT_EXACT = {
    "status": {"-s", "--short", "-b", "--branch", "-sb", "--porcelain", "--porcelain=v1", "--porcelain=v2",
               "-u", "-uno", "-unormal", "-uall", "--untracked-files=no", "--untracked-files=normal",
               "--untracked-files=all", "--ignored", "--"},
    "log": {"--oneline", "--stat", "--shortstat", "--name-only", "--name-status", "-p", "--patch", "--reverse",
            "--no-merges", "--first-parent", "--follow", "--graph", "--decorate", "--no-decorate", "--all",
            "-i", "--regexp-ignore-case", "--no-patch", "-s", "--"},
    "diff": {"--stat", "--shortstat", "--name-only", "--name-status", "--cached", "--staged", "-p", "--patch",
             "--word-diff", "--no-color", "--color=never", "--"},
    "show": {"--stat", "--shortstat", "--name-only", "--name-status", "--oneline", "-p", "--patch",
             "--no-patch", "-s", "--no-color", "--"},
    "add": {"-A", "--all", "-u", "--update", "--"},
    "mv": {"-k", "--"},
}
GIT_PREFIX = {
    "log": ("--max-count=", "--since=", "--until=", "--after=", "--before=", "--author=", "--grep=",
            "--format=", "--pretty=", "--date="),
    "show": ("--format=", "--pretty=", "--date="),
    "diff": ("-U", "--unified="),
}


GIT_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
           "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR")


def git_refusal(words: list, cwd: str, vault: str) -> str | None:
    if len(words) < 2 or words[1] not in GIT_EXACT and words[1] != "commit":
        return "that git command is not one a run with nobody watching may use"
    # A wiki with no .git of its own inside another repository would have git
    # read, and commit to, that other repository; so would a GIT_DIR set elsewhere.
    dot_git = os.path.join(vault, ".git")
    if os.path.islink(dot_git) or not os.path.isdir(dot_git):
        return "git runs here only in a wiki with its own .git folder"
    if any(os.environ.get(k) for k in GIT_ENV):
        return "git runs here only on the wiki's own history, with no GIT_DIR or the like set"
    sub, rest = words[1], words[2:]
    if sub == "commit":
        i = 0
        while i < len(rest):
            w = rest[i]
            if w in ("-m", "--message") and i + 1 < len(rest):
                i += 2
            elif w.startswith("--message=") or w in ("-q", "--quiet", "--allow-empty"):
                i += 1
            else:
                return "a commit here takes a message (-m) and nothing else"
        if "-m" not in rest and "--message" not in rest and not any(w.startswith("--message=") for w in rest):
            return "a commit here takes a message (-m)"
        return None
    plain, after_dashes, i = [], False, 0
    while i < len(rest):
        w = rest[i]
        if after_dashes or not w.startswith("-"):
            plain.append(w)
        elif w == "--":
            after_dashes = True
        elif sub == "log" and w == "-n" and i + 1 < len(rest) and rest[i + 1].isdigit():
            i += 1
        elif sub == "log" and re.fullmatch(r"-n?\d+", w):
            pass
        elif w in GIT_EXACT[sub] or w.startswith(GIT_PREFIX.get(sub, ("\0",))):
            pass
        else:
            return f"git {sub} {w} is not an option a run with nobody watching may use"
        i += 1
    if sub == "mv":
        return move_refusal(plain[:-1], plain[-1] if plain else "", cwd, vault)
    if sub == "add":
        return paths_ok(plain, cwd, vault)
    # a revision (HEAD~2, a commit, HEAD:wiki/page.md) or a path in the wiki
    for w in plain:
        if ":" in w:
            continue   # rev:path is read from git's own history, which is the wiki's
        if (w.startswith(("/", "~")) or ".." in w.split("/")) and paths_ok([w], cwd, vault):
            return f"{w} is outside the wiki"
    return None


def bash(command: str, cwd: str, vault: str) -> str | None:
    if not isinstance(command, str) or not command.strip():
        return "no command"
    if real(cwd or "") != vault:
        return "the shell is not in the wiki's own folder"
    if len(command) > MAX_COMMAND:
        return f"a command here is at most {MAX_COMMAND} characters"
    words = words_of(command)
    if words is not None and len(words) > MAX_WORDS:
        return f"a command here is at most {MAX_WORDS} words; do the work in smaller steps"
    if words is None:
        return ("one plain command at a time: no chains, pipes, redirections, $, backticks, "
                "wildcards, cd or a word that starts with =")
    if not words:
        return "no command"
    head = words[0]
    if head == "date":
        return date_refusal(words[1:])
    if head == "pwd":
        return None if len(words) == 1 else "pwd takes nothing"
    if head == "git":
        return git_refusal(words, cwd, vault)
    if head == "ls":
        opts = [w for w in words[1:] if w.startswith("-")]
        # not -R or -L, which would follow a link in the wiki out of it
        if any(not re.fullmatch(r"-[A-KM-QS-Za-z1@]+", o) for o in opts):
            return "ls takes its usual letters only, and never -R or -L"
        return paths_ok([w for w in words[1:] if not w.startswith("-")] or ["."], cwd, vault)
    if head == "mkdir":
        rest = [w for w in words[1:] if w != "-p"]
        if not rest or any(w.startswith("-") for w in rest):
            return "mkdir takes -p and folders only"
        return paths_ok(rest, cwd, vault, write=True)
    if head == "mv":
        rest = words[1:]
        if len(rest) < 2 or any(w.startswith("-") for w in rest):
            return "mv takes the files and where they go, and no options"
        why = move_refusal(rest[:-1], rest[-1], cwd, vault)
        if why:
            return why
        for w in rest:
            top = (folded_parts(real(os.path.join(cwd, w)), vault) or [""])[0]
            if top not in ("raw", "clippings"):
                return "mv here moves only from raw/ or Clippings/ to raw/ or Clippings/"
        return None
    if head in ("python3", "/usr/bin/python3"):
        if len(words) < 2 or words[1].startswith("-"):
            return "python3 runs one of the wiki's own scripts and nothing else"
        script = real(os.path.join(cwd, words[1]))
        name = os.path.basename(script)
        if (not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.py", name)
                or script != real(os.path.join(vault, "scripts", name)) or not os.path.isfile(script)):
            return "python3 runs only a script in the wiki's own scripts/ folder"
        return script_refusal(name, words[2:], cwd, vault)
    return "that command is not one a run with nobody watching may use"


# date: a format, -u, -R, -I, -j, and the adjustments -v-1d, -v+1w, -v-mon and
# their like (yesterday's note), never a time to set the clock to.
DATE_ADJUST = re.compile(r"[+-]?(\d{1,4}[ymwdHMS]|(mon|tue|wed|thu|fri|sat|sun|jan|feb|mar|apr|may|jun|jul|aug"
                         r"|sep|oct|nov|dec)[a-z]*)", re.IGNORECASE)


def date_refusal(rest: list) -> str | None:
    i = 0
    while i < len(rest):
        w = rest[i]
        if w.startswith("+") or w in ("-u", "-R", "-I", "-j"):
            i += 1
        elif w == "-v" and i + 1 < len(rest) and DATE_ADJUST.fullmatch(rest[i + 1]):
            i += 2
        elif w.startswith("-v") and DATE_ADJUST.fullmatch(w[2:]):
            i += 1
        else:
            return "date takes a format and an adjustment such as -v-1d only, and never sets the clock"
    return None


# python3 scripts/<name>.py. Of Moblee's own scripts, only these run in a run
# nobody watches, each with its arguments known exactly; Python's parser would
# take a shortened option (--body-fi for --body-file), so an option not named
# here is refused. Every other script Moblee ships is refused by name (the
# check-up, whose --card-file overwrites a file and --prove-saving starts a
# Claude run of its own; the Hub tool, which can send; the end-of-reply save;
# and the installers). Any other name is the owner's own script.
SCRIPT_RULES = {
    # flags, options that take text, options that take a file to read
    "log-append.py": ({"--dry-run", "--strict", "-h", "--help"}, {"--type", "--title", "--body"}, {"--body-file"}),
    "compact-rotate.py": ({"--dry-run", "-h", "--help"}, set(), set()),
}
MOBLEE_SCRIPTS = {
    "add-habits-page.py", "add-identity.py", "add-made-skill.py", "add-plan-parts.py", "add-reference-pages.py",
    "catalogue-page.py", "dictation.py", "first-days.py", "hub-pre-push.py", "hub-safety.py",
    "install-learning-path.py", "install-runtime.py", "job-switch.py", "moblee-doctor.py", "moblee-setup.py",
    "patch-claude-md.py", "seed-memory.py", "stamp-starter-dates.py", "test-patch-claude-md.py",
    "turn-end-commit.py", "tutor.py", "vault-gate.py", "existing-wiki.py", "owner-start.py",
    # (0.18.3) the copy of the wiki's history outside the wiki: its --restore
    # moves .git aside, and the refresh already runs outside Claude, from the
    # post-commit hook, so an unattended run never needs it
    "history-copy.py", "wiki-place.py",
}


def option_pairs(args: list, flags: set, valued: set):
    """(option, value) for each option given, value None for a flag; None if
    any word is not one of the options named."""
    got, i = [], 0
    while i < len(args):
        w = args[i]
        if w.startswith("--") and "=" in w:
            k, v = w.split("=", 1)
            if k not in valued:
                return None
            got.append((k, v))
            i += 1
        elif w in flags:
            got.append((w, None))
            i += 1
        elif w in valued and i + 1 < len(args) and not args[i + 1].startswith("-"):
            got.append((w, args[i + 1]))
            i += 2
        else:
            return None
    return got


def read_arg_refusal(value: str, cwd: str, vault: str) -> str | None:
    if not value or value.startswith("~"):
        return f"{value or 'an empty path'} is not a file in the wiki"
    p = real(os.path.join(cwd, value))
    if not within(p, vault):
        return f"{value} is outside the wiki"
    if hidden(p, vault):
        return f"{value} is a hidden file or folder"
    return None


def write_arg_refusal(value: str, cwd: str, vault: str, under: str | None = None) -> str | None:
    if not value or value.startswith("~"):
        return f"{value or 'an empty path'} is not a place in the wiki"
    p = real(os.path.join(cwd, value))
    if not within(p, vault):
        return f"{value} is outside the wiki"
    if under and (folded_parts(p, vault) or [""])[0] != under:
        return f"{value}: a script's output here goes only inside {under}/"
    if os.path.isdir(os.path.join(cwd, value)):
        # (after 0.17.1) a script never gets a folder to move or replace
        return f"{value} is a folder, and a script here is given files only"
    why = write_refusal(p, vault)
    return f"{value}: {why}" if why else None


def script_refusal(name: str, args: list, cwd: str, vault: str) -> str | None:
    if name in MOBLEE_SCRIPTS:
        return f"{name} is not one of Moblee's scripts a run with nobody watching may use"
    if name == "lint-v2.py":
        if args == [] or args in (["-h"], ["--help"]):
            return None
        if len(args) == 2 and args[0] == "--out":
            return write_arg_refusal(args[1], cwd, vault, under="outputs")
        return "lint-v2.py takes nothing, or --out and a file inside outputs/"
    if name == "weekly-card.py":
        if args == [] or (len(args) == 2 and args[0] == "--week" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", args[1])):
            return None
        return "weekly-card.py takes nothing, or --week and a date"
    if name == "compact-rotate.py":
        pairs = option_pairs(args, SCRIPT_RULES[name][0], {"--vault"})
        if pairs is None or [k for k, _ in pairs].count("--vault") != 1:
            return "compact-rotate.py takes --vault, the wiki's own folder, and --dry-run"
        for k, v in pairs:
            if k == "--vault" and real(os.path.join(cwd, v)) != vault:
                return "compact-rotate.py --vault names this wiki and no other folder"
        return None
    if name in SCRIPT_RULES:
        flags, text, reads = SCRIPT_RULES[name]
        pairs = option_pairs(args, flags, text | reads)
        if pairs is None:
            return f"{name} takes only {', '.join(sorted(flags | text | reads))}"
        for k, v in pairs:
            if k in reads:
                why = read_arg_refusal(v, cwd, vault)
                if why:
                    return why
        return None
    # The owner's own script: every argument that could be a path is held to
    # the walls a write is held to, since nothing says which one it writes.
    for w in args:
        if w.startswith("--"):
            if "=" not in w:
                continue
            value = w.split("=", 1)[1]
        elif w.startswith("-") and len(w) > 2:
            value = w[2:]   # -b<value>, a short option with its value joined on
        elif w.startswith("-"):
            continue
        else:
            value = w
        for piece in [value] + re.split(r"[=,:]", value):
            if not piece:
                continue
            if real(os.path.join(cwd, piece)) == vault and not piece.startswith("~"):
                continue   # the wiki's own folder may be named
            why = write_arg_refusal(piece, cwd, vault)
            if why:
                return why
    return None


def verdict(event: dict) -> str | None:
    """None to let the step through, else why not."""
    vault_env = os.environ.get("MOBLEE_FENCE_VAULT", "")
    if not vault_env or not os.path.isdir(vault_env):
        return "the run did not say which wiki it is in"
    vault = real(vault_env)
    reads = [real(r) for r in os.environ.get("MOBLEE_FENCE_READ", "").split("\n") if r.strip()]
    tool = event.get("tool_name")
    inp = event.get("tool_input")
    if not isinstance(inp, dict):
        inp = {}
    cwd = event.get("cwd") or os.getcwd()
    if tool == "Bash":
        return bash(inp.get("command"), cwd, vault)
    if tool in FILE_TOOLS:
        return file_tool(tool, inp, cwd, vault, reads)
    if tool == "Skill":
        return skill_refusal(inp, vault, reads)
    if tool in HARMLESS_TOOLS:
        return None
    # (after 0.17.1) every other tool, known today or added to Claude later:
    # another way to run a command, to schedule, to start a helper or to send
    return f"the {str(tool)[:60]} tool is not one a run with nobody watching may use"


# A command a skill asks Claude to run as it loads: !`...` in a line, or a
# fenced block opened with ```!. Claude runs it before any hook sees it.
SKILL_SHELL = re.compile(r"!`|^\s*(```|~~~)\s*!", re.MULTILINE)


def skill_refusal(inp: dict, vault: str, reads: list) -> str | None:
    """A skill installed in a folder this run may read (the Ask box names the
    installed skills) or in the wiki's own .claude/skills, by a plain name,
    whose files ask Claude to run no command as it loads. Nothing else: not a
    skill built into Claude, nor a plugin's, which this file cannot read."""
    name = inp.get("skill")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name) or ".." in name:
        return "a skill here is one of the owner's installed skills, named plainly"
    for folder in reads + [os.path.join(vault, ".claude", "skills")]:
        home = real(os.path.join(folder, name))
        if not within(home, real(folder)) or not os.path.isfile(os.path.join(home, "SKILL.md")):
            continue
        seen = 0
        for top, dirs, files in os.walk(home):
            for f in files:
                if not f.lower().endswith(".md"):
                    continue
                seen += 1
                if seen > 200:
                    return f"the {name} skill holds too many pages to be checked"
                try:
                    with open(os.path.join(top, f), encoding="utf-8", errors="replace") as fh:
                        text = fh.read(2_000_000)
                except OSError:
                    return f"the {name} skill could not be read to be checked"
                if SKILL_SHELL.search(text):
                    return (f"the {name} skill runs a command as it loads, which a run with nobody watching "
                            "never does")
        return None
    return (f"{name} is not one of the owner's installed skills; a skill built into Claude or from a plugin "
            "is not one a run with nobody watching may use")


def main() -> int:
    if sys.argv[1:] == ["--settings"]:
        print(json.dumps(settings()))
        return 0
    def out_of_time(*_):
        # (after 0.17.1) a step not judged in time is refused
        sys.stderr.write("Refused by Moblee's fence: the step took too long to check. Do it in smaller steps "
                         "inside the wiki, or say in one line what could not be done.\n")
        sys.stderr.flush()
        os._exit(2)
    signal.signal(signal.SIGALRM, out_of_time)
    signal.alarm(DEADLINE)
    try:
        event = json.loads(sys.stdin.read() or "{}")
        why = verdict(event if isinstance(event, dict) else {})
    except Exception as exc:  # noqa: BLE001 - anything unexpected refuses
        why = f"Moblee's fence could not read this step ({type(exc).__name__})"
    if why is None:
        return 0
    print(f"Refused by Moblee's fence: {why}. You may do the same work inside the wiki, one plain command "
          "at a time, with any working file inside the wiki; do not try to reach outside it. If it cannot "
          "be done that way, say in one line what could not be done.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
