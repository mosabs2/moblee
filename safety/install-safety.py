#!/usr/bin/env python3
"""install-safety.py — put the delete guard and the permission rules in place.

Run by the Moblee installer and updater; safe to run by hand and safe to
run twice:

    python3 safety/install-safety.py                 # vault from ~/.config/moblee/vault-path
    python3 safety/install-safety.py --vault ~/Wiki/MyWiki
    python3 safety/install-safety.py --dry-run       # say what would change, change nothing
    python3 safety/install-safety.py --assistant chatgpt   # claude (default), chatgpt or both

Without --assistant the choice is read from ~/.config/moblee/assistant; with
no such file it is claude, and everything below happens exactly as it always
has.

What it does for Claude, in order, stopping at the first failure:

  1. Copies bash-guard.py to ~/.claude/hooks/ and makes it executable.
  2. Proves the guard works by feeding it a delete command (must be
     refused, exit code 2) and a harmless command (must pass, exit code 0).
  3. Registers the guard in ~/.claude/settings.json as a PreToolUse hook on
     Bash, and the end-of-reply save (turn-end-commit.py) as a Stop hook, and
     (0.16.0) the first-week tour (first-days.py) as a SessionStart hook, and
     (0.17.0) the tutor's weekly tip (tutor.py) as a second one, after it. The
     file is backed up first; existing hooks are kept; the result is parsed
     again before it is accepted. (0.17.0) The save, the tour and the tip run from
     Moblee's runtime folder outside the wiki, through a launcher that checks
     every file there before it runs one (scripts/install-runtime.py lays it
     down, and this step makes sure it is there and that the wiki's git runs
     its hooks from it). This wiki's entries that still run the wiki's own
     copies are pointed at the launcher in place.
  4. Merges the starter permission rules into <vault>/.claude/settings.local.json:
     the allow list that stops the constant permission prompts, and the
     deny ring that refuses deletion, history rewriting and force pushes at
     the permission layer as well. Nothing already in the file is removed.
  5. Tells Auto mode about Moblee's own two tools, in ~/.claude/settings.json.
  6. Marks the wiki's folder as the owner's own in Claude's state file
     (~/.claude.json, backed up first), so Claude reads the rules from step
     4, and says so to the owner in one plain line.

What it does for ChatGPT, in order, stopping at the first failure:

  1. Copies bash-guard.py to ~/.codex/hooks/ and makes it executable, then
     proves it the same way, with one more test: a file-editing patch that
     deletes a page must be refused too.
  2. Registers the guard in ~/.codex/hooks.json as a PreToolUse hook on
     Bash and apply_patch, and the end-of-reply save as a Stop hook. Each
     entry is only ever added at the end of its own list: ChatGPT remembers
     the owner's trust hook by hook, and a hook that moves is switched off
     until it is trusted again. Nothing already in the file is reordered,
     removed or rewritten.
  3. Makes sure ~/.codex/config.toml sets project_doc_max_bytes, so ChatGPT
     reads the whole instruction file. The line goes in at the top of the
     file; no existing line is altered.

Where CODEX_HOME is set, that folder is used in place of ~/.codex, as ChatGPT
itself does. Before anything is changed the script stops, with exit code 1,
if config.toml already sets up hooks of its own ([hooks] tables) or turns
hooks off (hooks = false under [features]): Moblee does not change ChatGPT's
hook arrangement by itself. Each file is read again just before it is
written, and left alone if it changed in the meantime.

ChatGPT runs a hook only after the owner trusts it, and it keeps that trust by
the hook's entry in hooks.json (its command, matcher, timeout and place in the
list). It takes no account of the contents of the guard file the entry runs.
So the step is needed only when this run has added an entry; a run that only
brings the guard file up to date leaves the trust as it was, and says so. When
the step is needed the last line printed is "@@moblee-trust-needed chatgpt",
which the app and the updater read; it is printed even when a later step fails.
Two entries of Moblee's can be waiting there — the delete guard and the
end-of-reply save — and each is trusted on its own.

THE END-OF-REPLY SAVE (v0.10.0)
    scripts/turn-end-commit.py is copied into the wiki by the installer and the
    updater, and is registered here as a Stop hook: the hook that runs once a
    reply has finished. It saves whatever the reply left unsaved, under the
    conversation's own title, through the wiki's commit gate as on any other
    save. For ChatGPT the Stop event was checked against OpenAI's current Codex
    hooks documentation (https://learn.chatgpt.com/docs/hooks), which documents
    Stop — "runs when a chat turn stops" — on the same hooks.json mechanism the
    delete guard already uses, alongside PreToolUse, PermissionRequest,
    PostToolUse, PreCompact, PostCompact, UserPromptSubmit, SubagentStart,
    SubagentStop, SessionStart, SessionEnd and Interrupt. Its message carries
    session_id, transcript_path (a string or null), cwd, hook_event_name,
    turn_id, stop_hook_active, last_assistant_message and permission_mode,
    which is what the script reads.

    The hook is registered only when the script is really in the wiki. A hook
    whose command cannot be found fails on every reply, and an owner would see
    the failure and not the cause.

Everything here is standard-library Python; nothing is downloaded.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GUARD_SRC = HERE / "bash-guard.py"
RULES_SRC = HERE / "starter-permissions.json"
# (0.12.0) Claude's own values for the working mode, in the words the owner
# sees on the mode switch beside the box where they type.
MODE_NAMES = {"acceptEdits": "Accept edits", "default": "Manual", "manual": "Manual",
              "plan": "Plan", "auto": "Auto", "bypassPermissions": "Bypass",
              "dontAsk": "Don't ask"}
HOOKS_DIR = Path.home() / ".claude" / "hooks"
GUARD_DST = HOOKS_DIR / "bash-guard.py"
SETTINGS = Path.home() / ".claude" / "settings.json"
GUARD_CMD = 'python3 "$HOME/.claude/hooks/bash-guard.py"'
BACKUP_ROOT = Path.home() / ".config" / "moblee" / "backups"

# The end-of-reply save. Unlike the guard it is not copied into an assistant's
# folder: it lives in the wiki, at <wiki>/scripts/turn-end-commit.py, where the
# installer and the updater put it beside the commit gate, and it takes the wiki
# to be the folder its own folder sits in. So the hook command names it by its
# full path. $HOME is not relied on here, as it is for the guard: the wiki is
# usually not under $HOME at all, and a hook command that cannot be found fails
# on every reply.
TURN_END_NAME = "turn-end-commit.py"
TURN_END_IN_VAULT = ("scripts", TURN_END_NAME)
TURN_END_EVENT = "Stop"           # the hook that runs once a reply has finished
# Stop takes no tool name, so there is nothing to match on; ChatGPT's hooks file
# wants the key all the same, and "*" is its own word for "whatever this is".
CODEX_STOP_MATCHER = "*"

# (0.16.0) The first-week tour. Like the end-of-reply save it lives in the wiki
# (<wiki>/scripts/first-days.py) and is named by its full path; it is entered
# and identified exactly as that one is, by the whole path and never by name.
# It runs when a conversation starts and adds one line of context on the first
# five days of use, and nothing after.
#
# For Claude only, for now. OpenAI's Codex hooks page
# (https://learn.chatgpt.com/docs/hooks) does document SessionStart, with the
# same hookSpecificOutput.additionalContext shape. It is not entered for
# ChatGPT because ChatGPT runs a new hook only after the owner trusts it in its
# settings, so entering it would ask every ChatGPT owner for the Trust steps
# again on update (and the steps the installer and the updater print name two
# hooks, not three), for a tour whose extras are Claude's only. That is a
# decision for a later version, not something to slip in.
FIRST_DAYS_NAME = "first-days.py"
FIRST_DAYS_IN_VAULT = ("scripts", FIRST_DAYS_NAME)
FIRST_DAYS_EVENT = "SessionStart"

# (0.17.0) The tutor's weekly tip (tutor.py). A second SessionStart hook,
# entered and identified exactly as the tour is: through the launcher in
# Moblee's runtime folder, naming <wiki>/scripts/tutor.py by its whole path.
# Claude only, for the same reason as the tour.
TUTOR_NAME = "tutor.py"
TUTOR_IN_VAULT = ("scripts", TUTOR_NAME)

# ChatGPT (its agent, Codex, keeps its settings under ~/.codex, or under
# CODEX_HOME when that is set)
CODEX_DEFAULT_DIR = Path.home() / ".codex"
# (0.16.0) Where a CODEX_HOME came from the environment, the folder is also
# written to ~/.config/moblee/codex-home, because the Moblee app opened from
# the Dock never sees a shell's variables; the app, the setup checklist and the
# check-up read that file when CODEX_HOME is not set. Order: CODEX_HOME, then
# the file (one absolute path), then ~/.codex.
CODEX_RECORD = Path.home() / ".config" / "moblee" / "codex-home"


def _recorded_codex_dir():
    try:
        line = CODEX_RECORD.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    if line and "\n" not in line and line.startswith("/"):
        return Path(line)
    return None


_CODEX_HOME = os.environ.get("CODEX_HOME", "").strip()
CODEX_FROM_ENV = bool(_CODEX_HOME)
CODEX_DIR = (Path(_CODEX_HOME).expanduser().absolute() if _CODEX_HOME
             else (_recorded_codex_dir() or CODEX_DEFAULT_DIR))
CODEX_HOOKS_DIR = CODEX_DIR / "hooks"
CODEX_GUARD_DST = CODEX_HOOKS_DIR / "bash-guard.py"
CODEX_HOOKS_JSON = CODEX_DIR / "hooks.json"
CODEX_CONFIG = CODEX_DIR / "config.toml"
CODEX_MATCHER = "Bash|apply_patch"
CODEX_GUARD_MARK = ".codex/hooks/bash-guard.py"
CODEX_GUARD_BACKUP = "codex-bash-guard.py"  # Claude's guard has the same file name
CODEX_DOC_KEY = "project_doc_max_bytes"
CODEX_DOC_VALUE = "65536"
CODEX_DOC_COMMENT = "# added by Moblee: lets ChatGPT read the whole wiki instruction file"
TRUST_LINE = "@@moblee-trust-needed chatgpt"

ASSISTANT_FILE = Path.home() / ".config" / "moblee" / "assistant"
ASSISTANTS = ("claude", "chatgpt", "both")


def say(msg: str) -> None:
    print(msg, flush=True)


def short(p: Path) -> str:
    s = str(p)
    home = str(Path.home())
    return "~" + s[len(home):] if s.startswith(home) else s


def read_assistant(explicit: str | None) -> str:
    """The owner's choice of assistant: --assistant when given, otherwise the
    one word kept in ~/.config/moblee/assistant, otherwise claude."""
    if explicit is not None and explicit.strip():
        value, where = explicit.strip().lower(), "--assistant"
    else:
        try:
            value = ASSISTANT_FILE.read_text().strip().lower()
        except (OSError, ValueError):
            value = ""
        where = short(ASSISTANT_FILE)
        if not value:
            return "claude"
    if value not in ASSISTANTS:
        print(f"'{value}' ({where}) is not an assistant Moblee knows. "
              "Use claude, chatgpt or both.", file=sys.stderr, flush=True)
        sys.exit(2)
    return value


def find_vault(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("MOBLEE_VAULT")
    if env:
        return Path(env).expanduser().resolve()
    cfg = Path.home() / ".config" / "moblee" / "vault-path"
    if cfg.exists():
        p = cfg.read_text().strip()
        if p:
            return Path(p).expanduser().resolve()
    here = Path.cwd().resolve()
    for cand in (here, *here.parents):
        if (cand / "wiki" / "Index.md").exists():
            return cand
    sys.exit("Could not find the vault. Pass --vault <path> or run from inside it.")


def backup(path: Path, stamp: str, name: str | None = None) -> Path | None:
    if not path.exists():
        return None
    dst_dir = BACKUP_ROOT / stamp
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / (name or path.name)
    # (0.17.0) One run, one stamp: a file backed up twice in the same run (the
    # settings file is, once before the hooks are written and once before Auto
    # mode is told about Moblee's tools) keeps its first copy, the one from
    # before this run changed anything. The updater shares its stamp, so a copy
    # it made first is kept too.
    if dst.exists() or dst.is_symlink():
        return dst
    shutil.copy2(path, dst)
    return dst


# (0.18.4) The end of every sentence that stops here: who does what, and the
# button as the app calls it. It is read under Show details, or in Terminal.
AGAIN = ("go back to Moblee and press Try again, or Put back if that is the button there "
         "(in Terminal, run the same line once more).")
ASK_THEN = "Ask your assistant what is wrong in that file and how to put it right, then " + AGAIN


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        sys.exit(f"{path} could not be read as settings ({e}). {ASK_THEN}")
    if not isinstance(data, dict):
        sys.exit(f"{path} does not hold the expected settings object. {ASK_THEN}")
    return data


def check_hook_shape(settings: dict) -> None:
    """Stop with one plain sentence if the hooks section has a shape this
    script cannot merge into, before anything on the machine is changed."""
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        sys.exit("~/.claude/settings.json has a 'hooks' section that is not the usual "
                 "shape (a list where an object was expected). Nothing was changed. " + ASK_THEN)
    for event, entries in hooks.items():
        if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
            sys.exit(f"~/.claude/settings.json has an unexpected shape under hooks/{event}. "
                     "Nothing was changed. " + ASK_THEN)
        for e in entries:
            if not isinstance(e.get("hooks", []), list):
                sys.exit(f"~/.claude/settings.json has an unexpected shape under hooks/{event}. "
                         "Nothing was changed. " + ASK_THEN)


class ChangedMeanwhile(SystemExit):
    """A settings file changed while Moblee was writing to it. Caught nowhere,
    it stops the run with its one plain sentence."""


def change_json(path: Path, change) -> dict:
    """Make one change to a settings file that Claude writes to as well.

    (0.18.4) `change` is given the settings as they are on the disk at that
    moment and alters them in place. If the file has changed by the time the
    new one is ready, nothing is written: the change is made again, to the
    fresh contents. That is safe because every change made here looks for what
    is already there first, so making it twice is the same as making it once.
    After five goes it stops, and the file is as Claude left it. ValueError
    means the file is not a settings object. Returns what was written.

    Until 0.18.4 the settings read at the start were written back whole, some
    seconds later, over whatever Claude had saved in between; a file kept
    somewhere else behind a link was replaced by a plain one; and a private
    file came back readable by the Mac's other accounts."""
    for _ in range(5):
        raw = read_utf8(path)
        data = {} if raw is None else json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("it does not hold the expected settings object")
        change(data)
        try:
            write_text_checked(path, json.dumps(data, indent=2) + "\n", raw, data)
        except ChangedMeanwhile:
            continue
        return data
    raise ChangedMeanwhile(f"{short(path)} kept changing while Moblee was adding to it, so it was left "
                           "exactly as it is. Quit Claude, then " + AGAIN)


def change_settings(path: Path, change) -> dict:
    """change_json, stopping with one plain sentence where the file is not
    settings at all."""
    try:
        return change_json(path, change)
    except ValueError as e:
        sys.exit(f"{short(path)} could not be read as settings ({e}), so it was left exactly as it is. "
                 + ASK_THEN)


def hook_count(hooks: dict) -> dict:
    return {k: sum(len(g.get("hooks", [])) for g in v) for k, v in hooks.items()}


def prove_guard(guard: Path) -> None:
    def run(cmd: str) -> int:
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}})
        r = subprocess.run([sys.executable, str(guard)], input=payload,
                           capture_output=True, text=True)
        return r.returncode
    blocked = run("rm -rf wiki/Something")
    passed = run("ls wiki")
    if blocked != 2 or passed != 0:
        sys.exit(f"The guard did not behave as expected (delete test exit {blocked}, "
                 f"harmless test exit {passed}). Nothing else was changed.")
    say("  guard proven: a delete command is refused, a harmless one passes")


# ------------------------------------------------------------------ ChatGPT
def read_utf8(path: Path) -> str | None:
    """The file's text exactly as it sits on disk (line endings kept), or None
    when there is no such file."""
    if not path.exists():
        return None
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, ValueError) as e:
        sys.exit(f"{short(path)} could not be read ({e}). Nothing was changed. "
                 + ASK_THEN)


def write_text_checked(path: Path, text: str, original: str | None, expected=None) -> None:
    """Write beside the real file, check the copy, then swap it in. `original`
    is the text this script read at the start (None for no file): the file is
    read again just before the swap and left alone if it no longer matches,
    so a change made meanwhile (by ChatGPT itself, say) is never lost: that
    raises ChangedMeanwhile. With `expected`, the copy must parse as JSON to
    exactly that. A file that is a link stays a link, and the file keeps its
    permissions. (0.18.4) The copy is private from the moment it exists,
    before a word is in it, and a file that was not there before stays
    private: these files can hold keys."""
    real = Path(os.path.realpath(path))
    real.parent.mkdir(parents=True, exist_ok=True)
    # mkstemp makes the file readable by this account alone, under a name of its own
    fd, name = tempfile.mkstemp(prefix=real.name + ".", suffix=".moblee-tmp", dir=str(real.parent))
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(text.encode("utf-8"))
        if tmp.read_bytes().decode("utf-8") != text:
            sys.exit(f"Refusing to write {short(path)}: the copy did not read back the same.")
        if expected is not None and json.loads(text) != expected:
            sys.exit(f"Refusing to write {short(path)}: the result is not what was intended.")
        if real.exists():
            shutil.copymode(real, tmp)
        if read_utf8(path) != original:
            raise ChangedMeanwhile(f"{short(path)} changed while Moblee was working, so it was left "
                                   "exactly as it now is. To finish, " + AGAIN)
        os.replace(tmp, real)
    finally:
        if tmp.exists():
            tmp.unlink()   # this run's own copy, never swapped in


_CODEX_PYTHON = None


def codex_python() -> str:
    """The Python that ChatGPT will start the guard with: the one that comes
    with the Mac when it really is a Python. Without Apple's command line
    tools /usr/bin/python3 is a stand-in that only offers to install them, and
    a guard started with it would never run. It is not started here to find
    out (that opens Apple's install window); xcode-select says whether the
    tools are there. Otherwise the Python running this script is used."""
    global _CODEX_PYTHON
    if _CODEX_PYTHON is None:
        stock = "/usr/bin/python3"
        usable = os.access(stock, os.X_OK)
        if usable and sys.platform == "darwin":
            running = os.path.realpath(sys.executable)
            if not running.startswith(("/usr/bin/", "/Library/Developer/",
                                       "/Applications/Xcode")):
                try:
                    r = subprocess.run(["/usr/bin/xcode-select", "-p"],
                                       capture_output=True, text=True, timeout=20)
                    usable = r.returncode == 0
                except (OSError, subprocess.SubprocessError):
                    usable = False
        _CODEX_PYTHON = stock if usable else sys.executable
    return _CODEX_PYTHON


def codex_guard_cmd() -> str:
    # The full path is written out. The hooks documentation never says that
    # $HOME is expanded in a hook command, and a guard that cannot be found
    # does not stop anything.
    return f"{shlex.quote(codex_python())} {shlex.quote(str(CODEX_GUARD_DST))}"


def codex_entry() -> dict:
    return {"matcher": CODEX_MATCHER,
            "hooks": [{"type": "command", "command": codex_guard_cmd(), "timeout": 10}]}


def turn_end_script(vault: Path) -> Path:
    return vault.joinpath(*TURN_END_IN_VAULT)


# (0.17.0) The hooks no longer run the wiki's own copies. A file in the wiki may
# be changed by the assistant without asking, and a hook that ran it made that
# edit code that ran every turn. They run Moblee's copies in its runtime folder
# outside the wiki, through the launcher there, which checks every file against
# its list (manifest.json, SHA-256) before it runs one. scripts/install-runtime.py
# lays the folder down. The command still names the wiki's script by its full
# path, after the launcher: that says which wiki and which script, in the words
# every reader of these entries already understands (stop_state() here, the
# check-up), while the copy that runs is always the launcher's own.
RUNTIME_INSTALLER = HERE.parent / "scripts" / "install-runtime.py"
LAUNCHER_NAME = "moblee-run.py"


def runtime_dir() -> Path:
    """This Moblee version's runtime folder, named as install-runtime.py names it."""
    try:
        version = (HERE.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        version = "unknown"
    return Path.home() / "Library" / "Application Support" / "Moblee" / "runtime" / version


def launcher_cmd(vault: Path, rel: tuple) -> str:
    """The command a hook runs: the launcher outside the wiki, then the wiki's
    script by its full path. Both quoted as a shell needs them, so a folder
    holding a space or a quote mark is run correctly rather than in pieces."""
    return (f"python3 {shlex.quote(str(runtime_dir() / LAUNCHER_NAME))} "
            f"{shlex.quote(str(vault.joinpath(*rel)))}")


def turn_end_cmd(vault: Path) -> str:
    """The command an assistant runs at the end of a reply (0.17.0: through the
    launcher outside the wiki; see launcher_cmd)."""
    return launcher_cmd(vault, TURN_END_IN_VAULT)


_RUNTIME_CHECKED: dict = {}


def runtime_ready(vault: Path, dry_run: bool) -> bool:
    """Make sure this version's runtime folder is in place and checks out,
    laying it down if it is not (a changed one is set aside, not deleted), and
    that the wiki's git runs its hooks from there. False when it could not be,
    in which case the hooks already entered are left exactly as they are.
    Done once a run: a wiki used with both assistants asks twice, and the
    second answer is the first one's, said once."""
    key = (str(vault), dry_run)
    if key not in _RUNTIME_CHECKED:
        _RUNTIME_CHECKED[key] = _runtime_ready(vault, dry_run)
    return _RUNTIME_CHECKED[key]


def _runtime_ready(vault: Path, dry_run: bool) -> bool:
    if dry_run:
        return (runtime_dir() / LAUNCHER_NAME).is_file()
    if not RUNTIME_INSTALLER.is_file():
        say(f"  {RUNTIME_INSTALLER.name} is not in this Moblee folder, so the hooks were left as they are")
        return False
    r = subprocess.run([sys.executable, str(RUNTIME_INSTALLER), "--vault", str(vault)],
                       capture_output=True, text=True)
    lines = [l for l in r.stdout.splitlines() if l.strip() and not l.startswith("@@")]
    for l in lines:
        say(f"  {l}")
    if r.returncode != 0 or not (runtime_dir() / LAUNCHER_NAME).is_file():
        why = (r.stderr.strip().splitlines() or ["no reason given"])[-1]
        say(f"  Moblee's own code outside the wiki could not be put in place ({why[:200]}), so the "
            "hooks were left as they are; run this again, or run the check-up")
        return False
    return True


def move_hooks_out(entries: list, vault: Path, rel: tuple) -> int:
    """(0.17.0) Point this wiki's own entries for one hook script at the
    launcher outside the wiki: the 0.16.1 shape (python3 <wiki>/scripts/x.py)
    and a launcher of another Moblee version alike. Each is changed in place,
    so nothing moves in its list and nothing is added or taken away. Entries
    for another wiki are left exactly as they are. Returns how many changed."""
    want = launcher_cmd(vault, rel)
    target = os.path.realpath(vault.joinpath(*rel))
    changed = 0
    for g in entries:
        if not isinstance(g, dict):
            continue
        for h in g.get("hooks") or []:
            if not isinstance(h, dict):
                continue
            command = str(h.get("command", ""))
            if command == want:
                continue
            for named in hook_script_paths([{"hooks": [h]}], rel[-1]):
                try:
                    mine = os.path.realpath(Path(named).expanduser()) == target
                except (OSError, ValueError):
                    mine = False
                if mine:
                    new = relaunched(command, vault, rel)
                    if new is not None and new != command:
                        h["command"] = new
                        changed += 1
                    break
    return changed


def _spelled_span(command: str, word: str):
    """(start, end) of one word of a command as it is written there (quoted
    the way shlex quotes it, in single or double quotes, or bare), or None."""
    for spelled in (shlex.quote(word), f"'{word}'", f'"{word}"', word):
        i = command.find(spelled)
        if i >= 0:
            return i, i + len(spelled)
    return None


def relaunched(command: str, vault: Path, rel: tuple):
    """(0.17.0 review) The command with only what names the script changed:
    the script word gains this version's launcher in front of it, or an older
    launcher in front of it is swapped for this version's. Everything else the
    owner wrote (an interpreter, a prefix, arguments after it) stays exactly as
    it was. None when the command cannot be read that way; a plain
    `python3 <script>` is then given the whole new command, and anything
    longer is left as it is, for the check-up to point at."""
    launcher = str(runtime_dir() / LAUNCHER_NAME)
    target = os.path.realpath(vault.joinpath(*rel))
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    idx = None
    for i, w in enumerate(words):
        if not w.endswith(rel[-1]):
            continue
        try:
            if os.path.realpath(Path(w).expanduser()) == target:
                idx = i
                break
        except (OSError, ValueError):
            continue
    if idx is None:
        return None
    before = words[idx - 1] if idx > 0 else ""
    if before.endswith("/" + LAUNCHER_NAME):
        if before == launcher:
            return command
        span = _spelled_span(command, before)
        new = None if span is None else command[:span[0]] + shlex.quote(launcher) + command[span[1]:]
    else:
        span = _spelled_span(command, words[idx])
        new = None if span is None else (command[:span[0]] + shlex.quote(launcher) + " "
                                         + command[span[0]:])
    if new is None and len(words) == 2:
        return launcher_cmd(vault, rel)
    return new


def codex_stop_entry(vault: Path) -> dict:
    """The end-of-reply save, in the shape ChatGPT's hooks file takes. Ninety
    seconds: the script detaches at once and hands control straight back, so
    this is a ceiling it never reaches rather than a wait anybody sits through."""
    return {"matcher": CODEX_STOP_MATCHER,
            "hooks": [{"type": "command", "command": turn_end_cmd(vault), "timeout": 90}]}


def codex_entry_present(pre: list) -> bool:
    marks = [str(CODEX_GUARD_DST)]
    if CODEX_DIR == CODEX_DEFAULT_DIR:
        marks.append(CODEX_GUARD_MARK)  # also the "$HOME/.codex/…" spelling
    for g in pre:
        if not isinstance(g, dict) or g.get("matcher") != CODEX_MATCHER:
            continue
        for h in g.get("hooks") or []:
            if isinstance(h, dict) and any(m in str(h.get("command", "")) for m in marks):
                return True
    return False


def hook_script_paths(stop: list, name: str = TURN_END_NAME) -> list:
    """Every path an entered end-of-reply save names, in the order found.
    (0.16.0) `name` picks another of the wiki's own hook scripts, the same way.

    The command is written as `python3 <path>`, with the path quoted where it
    holds a space, so it is read back the way a shell would read it. A command
    that will not read that way is handed back whole, which then matches no
    wiki and is reported as naming somewhere else — the safe way round."""
    out = []
    for g in stop:
        if not isinstance(g, dict):
            continue
        for h in g.get("hooks") or []:
            if not isinstance(h, dict):
                continue
            command = str(h.get("command", ""))
            if name not in command:
                continue
            try:
                words = shlex.split(command)
            except ValueError:
                words = [command]
            named = [w for w in words if w.endswith(name)]
            out += named or [command]
    return out


def stop_state(stop: list, vault: Path, rel: tuple = TURN_END_IN_VAULT) -> tuple:
    """(whether this wiki's own end-of-reply save is entered, the paths of any
    entered for some other folder).

    (v0.10.0) The WHOLE PATH is compared, and not the script's name. The
    command carries the wiki's path as it stood when the hook was entered, so a
    wiki that has been moved or renamed, and a second wiki on the same Mac,
    both leave a hook pointing somewhere else — and a hook pointing somewhere
    else saves somewhere else. Matching on the name alone made this say
    "already registered, nothing to change" about both, so neither an update
    nor the app's Put back could ever put it right, and a second wiki never saved
    itself at all while its conversations committed the first one. Proved by
    running it, 14 October 2026.

    Nothing is taken out on the strength of this. The hook pointing elsewhere
    may be another wiki's and perfectly good, and this script only ever adds at
    the end of a list; so the correction is to enter this wiki's own beside it,
    and to say plainly that the other one is there and was left alone."""
    want = vault.joinpath(*rel)
    mine, others = False, []
    for named in hook_script_paths(stop, rel[-1]):
        try:
            same = os.path.realpath(Path(named).expanduser()) == os.path.realpath(want)
        except (OSError, ValueError):
            same = False
        if same:
            mine = True
        else:
            others.append(named)
    return mine, others


def codex_stop_present(stop: list, vault: Path) -> bool:
    """Whether Moblee's end-of-reply save for THIS wiki is already entered."""
    return stop_state(stop, vault)[0]


def plan_codex_hooks(vault: Path, runtime: bool = True) -> tuple:
    """(settings object, text on disk or None, text wanted or None, settings
    wanted or None, what this run adds, whether the guard is already entered),
    worked out before anything in ChatGPT's settings is changed.

    (0.17.0) runtime says whether Moblee's runtime folder outside the wiki is
    in place: a new end-of-reply save runs through its launcher, so without it
    the save is not entered. An entry already there is left exactly as it is,
    whatever it runs: ChatGPT trusts an entry by its words, and a changed one
    would stop running until the owner trusted it again.

    The third and fourth are None when there is nothing to add. Each entry is
    added to the text as it stands; if that cannot be done the script stops
    rather than write the file out afresh, which could switch off hooks the
    owner has already trusted."""
    data, raw = load_codex_hooks()
    hooks = data.get("hooks", {})
    guard_there = codex_entry_present(hooks.get("PreToolUse", []))
    stop_mine, stop_others = stop_state(hooks.get(TURN_END_EVENT, []), vault)
    wanted = []
    if not guard_there:
        wanted.append(("PreToolUse", codex_entry(), "the delete guard"))
    if not stop_mine and runtime and turn_end_script(vault).is_file():
        # Nothing is said here about a script that is not in the wiki yet:
        # planning happens before a word of the ChatGPT step has been printed,
        # and chatgpt_branch says it in its place.
        wanted.append((TURN_END_EVENT, codex_stop_entry(vault), "the end-of-reply save"))
    if not wanted:
        return data, raw, None, None, [], guard_there, stop_others
    expected = copy.deepcopy(data)
    for event, entry, _ in wanted:
        expected.setdefault("hooks", {}).setdefault(event, []).append(entry)
    added = [what for _, _, what in wanted]
    if raw is None:
        return (data, raw, json.dumps(expected, indent=2) + "\n", expected, added,
                guard_there, stop_others)
    candidate = raw
    try:
        for event, entry, _ in wanted:
            candidate = append_codex_entry_text(candidate, entry, event)
        good = json.loads(candidate) == expected
    except Exception:  # noqa: BLE001
        good = False
    if not good:
        sys.exit(f"{short(CODEX_HOOKS_JSON)} is laid out in a way this script cannot add "
                 "a hook to without writing the whole file out again, and that could "
                 "switch off hooks you have already trusted. Nothing was changed; ask "
                 "your assistant to add Moblee's hooks at the end of the PreToolUse and "
                 "Stop lists by hand, then " + AGAIN)
    return data, raw, candidate, expected, added, guard_there, stop_others


def move_codex_save(vault: Path, stamp: str, dry_run: bool) -> int:
    """(0.17.0 review) --move-chatgpt-save, run by the owner when the check-up
    says ChatGPT's end-of-reply save for this wiki runs from inside the wiki or
    from an older Moblee's folder. Only that entry's command is changed, and in
    it only what names the script (see relaunched); every other character of
    hooks.json stays where it was. ChatGPT trusts an entry by its words, so the
    changed entry must be trusted again, and this says so, with the steps."""
    say(f"ChatGPT's end-of-reply save in {short(CODEX_HOOKS_JSON)}")
    data, raw = load_codex_hooks()
    stop = (data.get("hooks") or {}).get(TURN_END_EVENT, []) if isinstance(data, dict) else []
    if raw is None or not stop_state(stop, vault)[0]:
        say("  no end-of-reply save is entered for this wiki, so there is nothing to move; "
            "the Moblee update enters one")
        return 0
    if not dry_run and not runtime_ready(vault, dry_run):
        return 1
    expected = copy.deepcopy(data)
    before = [str(h.get("command", "")) for g in expected["hooks"][TURN_END_EVENT] if isinstance(g, dict)
              for h in (g.get("hooks") or []) if isinstance(h, dict)]
    moved = move_hooks_out(expected["hooks"][TURN_END_EVENT], vault, TURN_END_IN_VAULT)
    after = [str(h.get("command", "")) for g in expected["hooks"][TURN_END_EVENT] if isinstance(g, dict)
             for h in (g.get("hooks") or []) if isinstance(h, dict)]
    if not moved:
        say("  it already runs from this Moblee's own folder outside the wiki; nothing to change")
        return 0
    candidate = raw
    for old, new in zip(before, after):
        if old == new:
            continue
        for ascii_only in (True, False):
            enc_old = json.dumps(old, ensure_ascii=ascii_only)
            if candidate.count(enc_old) == 1:
                candidate = candidate.replace(enc_old, json.dumps(new, ensure_ascii=ascii_only))
                break
        else:
            candidate = None
            break
    try:
        good = candidate is not None and json.loads(candidate) == expected
    except ValueError:
        good = False
    if not good:
        say(f"  {short(CODEX_HOOKS_JSON)} is laid out in a way this cannot change one entry of without "
            "writing the file out again, which could switch off hooks you have already trusted. Nothing "
            "was changed; ask your assistant to look at that file with you.")
        return 1
    if dry_run:
        say("  would point it at this Moblee's own folder outside the wiki; ChatGPT would then need "
            "you to trust it again")
        return 0
    b = backup(CODEX_HOOKS_JSON, stamp)
    if b:
        say(f"  previous hooks file kept at {short(b)}")
    write_text_checked(CODEX_HOOKS_JSON, candidate, raw, expected)
    say("  it now runs from this Moblee's own folder outside the wiki, where it is checked before it runs")
    say("")
    say_trust(True, added=["the end-of-reply save"])
    return 0


def load_codex_hooks() -> tuple:
    """(settings object, text on disk or None). Stops with one plain sentence,
    before anything is changed, if the file cannot be added to."""
    raw = read_utf8(CODEX_HOOKS_JSON)
    if raw is None:
        return {}, None
    try:
        data = json.loads(raw)
    except Exception as e:  # noqa: BLE001
        sys.exit(f"{short(CODEX_HOOKS_JSON)} could not be read as settings ({e}). Nothing was "
                 "changed. " + ASK_THEN)
    if not isinstance(data, dict):
        sys.exit(f"{short(CODEX_HOOKS_JSON)} does not hold the expected settings object. "
                 "Nothing was changed. " + ASK_THEN)
    hooks = data.get("hooks", {})
    shapely = isinstance(hooks, dict) and all(
        isinstance(hooks.get(event, []), list) for event in ("PreToolUse", TURN_END_EVENT))
    if not shapely:
        sys.exit(f"{short(CODEX_HOOKS_JSON)} has a 'hooks' section that is not the usual "
                 "shape. Nothing was changed. " + ASK_THEN)
    return data, raw


_WS = " \t\r\n"


def _skip_ws(t: str, i: int) -> int:
    while i < len(t) and t[i] in _WS:
        i += 1
    return i


def _skip_string(t: str, i: int) -> int:
    i += 1
    while t[i] != '"':
        i += 2 if t[i] == "\\" else 1
    return i + 1


def _skip_value(t: str, i: int) -> int:
    """Index just past the JSON value that starts at t[i]."""
    if t[i] == '"':
        return _skip_string(t, i)
    if t[i] in "{[":
        depth = 0
        while True:
            c = t[i]
            if c == '"':
                i = _skip_string(t, i)
                continue
            if c in "{[":
                depth += 1
            elif c in "}]":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
    while i < len(t) and t[i] not in ",}]" + _WS:
        i += 1
    return i


def _member_value(t: str, obj: int, key: str) -> int:
    """Index where the value of `key` starts inside the object opening at
    t[obj], or -1 when the object has no such key."""
    i = _skip_ws(t, obj + 1)
    while t[i] != "}":
        end = _skip_string(t, i)
        name = json.loads(t[i:end])
        i = _skip_ws(t, end)        # at the colon
        i = _skip_ws(t, i + 1)      # at the value
        if name == key:
            return i
        i = _skip_ws(t, _skip_value(t, i))
        if t[i] == ",":
            i = _skip_ws(t, i + 1)
    return -1


def _append_in(t: str, open_idx: int, item: str, pad: str) -> str:
    """t with `item` added as the last element of the list or object that
    opens at t[open_idx]. Every original character stays where it was."""
    close = _skip_value(t, open_idx) - 1
    if not t[open_idx + 1:close].strip():
        return t[:close] + "\n" + item + "\n" + pad[2:] + t[close:]
    j = close
    while t[j - 1] in _WS:
        j -= 1
    return t[:j] + ",\n" + item + t[j:]


def _indented(obj, pad: str, key: str | None = None) -> str:
    body = json.dumps(obj, indent=2)
    if key is not None:
        body = json.dumps(key) + ": " + body
    return "\n".join(pad + line for line in body.splitlines())


def append_codex_entry_text(text: str, entry: dict, event: str = "PreToolUse") -> str:
    """The hooks.json text with `entry` added at the end of hooks.<event> and
    not one other character touched, so the hooks the owner has already trusted
    stay exactly as ChatGPT last saw them."""
    top = _skip_ws(text, 0)
    if text[top] != "{":
        raise ValueError("not an object")
    h = _member_value(text, top, "hooks")
    if h < 0:
        return _append_in(text, top, _indented({event: [entry]}, "  ", "hooks"), "  ")
    p = _member_value(text, h, event)
    if p < 0:
        return _append_in(text, h, _indented([entry], "    ", event), "    ")
    return _append_in(text, p, _indented(entry, "      "), "      ")


def _toml_line_state(line: str, depth: int, ml: str | None) -> tuple:
    """Bracket depth and open multi-line string after reading one line."""
    i, n = 0, len(line)
    while i < n:
        if ml:
            j = line.find(ml, i)
            if j < 0:
                return depth, ml
            i, ml = j + 3, None
            continue
        c = line[i]
        if c == "#":
            break
        if line.startswith('"""', i) or line.startswith("'''", i):
            ml = line[i:i + 3]
            i += 3
            continue
        if c == '"':
            i += 1
            while i < n and line[i] != '"':
                i += 2 if line[i] == "\\" else 1
            i += 1
            continue
        if c == "'":
            j = line.find("'", i + 1)
            i = n if j < 0 else j + 1
            continue
        if c in "[{":
            depth += 1
        elif c in "]}":
            depth = max(0, depth - 1)
        i += 1
    return depth, ml


def ensure_top_level_key(text: str, key: str, value_literal: str) -> str:
    """`text` (a TOML file) with `key = value_literal` as a top-level setting.
    If the key is already set above the first [table], the text comes back
    unchanged, whatever its value. Otherwise the comment and the line go in at
    the very top of the file, after a byte-order mark if there is one. The top
    of a file is always outside every table and every value that spans lines,
    so the key cannot land inside one, whatever the rest of the file holds.
    Lines are only ever added; no existing line is altered."""
    bom = "﻿" if text.startswith("﻿") else ""
    body = text[len(bom):]
    cr = "\r" if "\r\n" in body else ""
    key_re = re.compile(r"""^\s*(?:%s|"%s"|'%s')\s*=""" % ((re.escape(key),) * 3))
    depth, ml = 0, None
    for line in body.split("\n"):
        if depth == 0 and ml is None:   # the line starts outside any value
            if line.lstrip().startswith("["):
                break                   # first [table]: the top level ends here
            if key_re.match(line):
                return text
        depth, ml = _toml_line_state(line, depth, ml)
    added = CODEX_DOC_COMMENT + cr + "\n" + f"{key} = {value_literal}" + cr + "\n"
    first = body.split("\n", 1)[0]
    if first.strip():
        added += cr + "\n"              # a blank line before what was the first line
    return bom + added + body


def _toml_clean_lines(text: str):
    """Each line of a TOML file that starts outside any value spanning lines."""
    depth, ml = 0, None
    for line in text.lstrip("﻿").split("\n"):
        if depth == 0 and ml is None:
            yield line
        depth, ml = _toml_line_state(line, depth, ml)


_TOML_HEADER_RE = re.compile(r"^\s*\[\[?\s*([^\]]*?)\s*\]")
_HOOKS_OFF_RE = re.compile(r"""^\s*["']?(?:codex_)?hooks["']?\s*=\s*false\b""")
_TOP_HOOKS_RE = re.compile(r"""^\s*["']?hooks["']?\s*[.=]""")
_TOP_FEATURES_OFF_RE = re.compile(
    r"""^\s*["']?features["']?\s*(?:\.\s*["']?(?:codex_)?hooks["']?\s*=\s*false\b"""
    r"""|=\s*\{.*\b(?:codex_)?hooks["']?\s*=\s*false\b)""")


def codex_config_findings(text: str) -> tuple:
    """(config.toml sets up hooks of its own, config.toml turns hooks off).
    Read line by line, and also with a TOML reader where this Python has one."""
    inline = off = False
    table = ""
    for line in _toml_clean_lines(text):
        m = _TOML_HEADER_RE.match(line)
        if m:
            table = m.group(1).replace('"', "").replace("'", "").replace(" ", "")
            if table == "hooks" or table.startswith("hooks."):
                inline = True
            continue
        if table == "" and _TOP_HOOKS_RE.match(line):
            inline = True
        if table == "" and _TOP_FEATURES_OFF_RE.match(line):
            off = True
        if table == "features" and _HOOKS_OFF_RE.match(line):
            off = True
    try:
        import tomllib
        data = tomllib.loads(text.lstrip("﻿"))
    except Exception:  # noqa: BLE001  (no reader on this Python, or not readable)
        data = {}
    if data.get("hooks"):
        inline = True
    feats = data.get("features")
    if isinstance(feats, dict) and (feats.get("hooks") is False
                                    or feats.get("codex_hooks") is False):
        off = True
    return inline, off


def check_codex_config(raw: str | None, registered: bool) -> None:
    """Stop, before anything is changed, where adding a hook would mean
    rearranging hooks ChatGPT already has, or where the guard could never run."""
    if not raw:
        return
    inline, off = codex_config_findings(raw)
    if off:
        sys.exit(f"{short(CODEX_CONFIG)} turns ChatGPT's hooks off (hooks = false under "
                 "[features]), so the guard would never run, and Moblee will not change "
                 "ChatGPT's hook arrangement by itself; nothing was changed.")
    if inline and not registered:
        sys.exit(f"{short(CODEX_CONFIG)} already sets up hooks of its own (a [hooks] "
                 "section), which ChatGPT would have to merge with a hooks.json file, and "
                 "Moblee will not change ChatGPT's hook arrangement by itself; nothing "
                 "was changed.")


def check_toml_insert(old: str, new: str, key: str) -> None:
    """Where this Python can read TOML (3.11 on), prove the new text is the old
    settings plus the one key, before anything is changed. Older Pythons
    cannot check and rely on ensure_top_level_key alone."""
    try:
        import tomllib
    except ImportError:
        return
    old, new = old.lstrip("﻿"), new.lstrip("﻿")
    try:
        before = tomllib.loads(old)
    except Exception as e:  # noqa: BLE001
        sys.exit(f"{short(CODEX_CONFIG)} could not be read as settings ({e}). Nothing "
                 "was changed. " + ASK_THEN)
    try:
        after = tomllib.loads(new)
    except Exception:  # noqa: BLE001
        after = None
    if (after is None or key not in after
            or {k: v for k, v in after.items() if k != key} != before):
        sys.exit(f"{short(CODEX_CONFIG)} has a layout this script cannot safely add a "
                 f"line to. Nothing was changed; ask your assistant to add the line "
                 f"'{key} = {CODEX_DOC_VALUE}' at the top of that file, then " + AGAIN)


def plan_codex_config(raw: str | None) -> tuple:
    """(text on disk or None, text wanted), worked out before anything on the
    machine is changed. `raw` is config.toml as read, None for no file."""
    new = ensure_top_level_key(raw or "", CODEX_DOC_KEY, CODEX_DOC_VALUE)
    if raw is None or new != raw:
        check_toml_insert(raw or "", new, CODEX_DOC_KEY)
    return raw, new


def prove_codex_guard(guard: Path, vault: Path) -> None:
    python = codex_python()

    def run(payload: dict) -> int:
        try:
            r = subprocess.run([python, str(guard)], input=json.dumps(payload),
                               capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return -1
        return r.returncode
    blocked = run({"tool_name": "Bash", "tool_input": {"command": "rm -rf wiki/Something"}})
    passed = run({"tool_name": "Bash", "tool_input": {"command": "ls wiki"}})
    patch = "*** Begin Patch\n*** Delete File: wiki/x.md\n*** End Patch"
    patched = run({"tool_name": "apply_patch", "tool_input": {"command": patch},
                   "cwd": str(vault)})
    if blocked != 2 or passed != 0 or patched != 2:
        sys.exit(f"The guard did not behave as expected (delete test exit {blocked}, "
                 f"harmless test exit {passed}, file-editing delete test exit {patched}). "
                 "Nothing else was changed.")
    say("  guard proven: a delete command and a file-editing delete are refused, "
        "a harmless command passes")


PROVE_LINE = ("python3 scripts/moblee-doctor.py --prove-guard (run from the Moblee folder; "
              "in the Moblee app, open Settings and press Test the guard…). It uses a little of your ChatGPT "
              "allowance.")


BOTH_HOOKS_LINE = (
    "Moblee enters two hooks of its own: one whose command ends bash-guard.py, which is the delete "
    "guard, and one whose command ends turn-end-commit.py, which saves your wiki at the end of every "
    "reply. Do steps 4 and 5 for each Moblee hook the page lists; ChatGPT trusts them one at a time.")


def say_trust(trust_needed: bool, guard_updated: bool = False,
              added: list | None = None) -> None:
    """The step only the owner can take, and the line the app and the updater
    look for. The steps are the same five every time. The machine-readable
    line is printed only when trust is needed, which is only when this run
    added the entry to hooks.json, and is then the last thing printed. A run
    that only brought the guard file up to date prints no steps: ChatGPT's
    trust follows the entry, and the entry did not change (seen on a real
    update, 21 September 2026)."""
    if guard_updated and not trust_needed:
        say("The delete guard for ChatGPT was updated. ChatGPT keeps the trust you gave it, "
            "because Moblee's entry in ChatGPT's hooks list did not change, so the Trust steps "
            "are not needed again.")
        say("Prove the guard again: " + PROVE_LINE)
        say("If the proof finds the guard not running, it gives the steps.")
        return
    if trust_needed:
        waiting = " and ".join(added) if added else "the guard"
        say(f"One step is yours: ChatGPT will not run {waiting} until you trust it.")
    else:
        say("The guard runs only while it is trusted in ChatGPT. To check that it is, or to "
            "trust it if you have not yet:")
    # (v0.9) found on a real install: the Hooks page lists nothing until then
    say("First open your wiki folder in ChatGPT (File menu, Open Folder). Until a folder has "
        "been opened in ChatGPT, its Hooks page is empty and does not say why.")
    say("  1. Open the ChatGPT menu and choose Settings.")
    say("  2. Choose Hooks, under the heading Coding.")
    say("  3. Open \"User config\".")
    say("  4. Press Trust beside each hook Moblee has entered: one ends bash-guard.py, which is "
        "the delete guard, and one ends turn-end-commit.py, which saves your wiki.")
    say("  5. Turn its switch on.")
    say(BOTH_HOOKS_LINE)
    say("If ChatGPT was open during this, quit it and open it again so that it reads "
        "the whole rules file.")
    say("ChatGPT keeps its trust while Moblee's entry in its hooks list stays the same, so an "
        "ordinary Moblee update does not need these steps again. If an update ever does need "
        "them, Moblee says so at the end of the update and ChatGPT will not remind you. After "
        "any update, prove the guard again.")
    if trust_needed:
        say(TRUST_LINE)


def chatgpt_branch(vault: Path, hooks_plan: tuple, config_plan: tuple,
                   stamp: str, dry_run: bool, progress: dict) -> int:
    """Returns the exit code. progress["trust"] is set the moment the entry is
    added to hooks.json, which is the one thing here the owner must trust, so
    the caller can still say so if a later step fails. A guard file that was
    only brought up to date sets progress["guard_updated"] and nothing more:
    ChatGPT's trust follows the entry, and takes no account of the file."""
    (data, raw, hooks_new, hooks_expected, hooks_added, _guard_there,
     stop_others) = hooks_plan
    config_raw, config_new = config_plan

    # 1. guard file
    say("Delete guard for ChatGPT")
    python = codex_python()
    if python != "/usr/bin/python3":
        say(f"  the Python that comes with the Mac cannot be used here; ChatGPT will "
            f"start the guard with {python}")
    if dry_run:
        say(f"  would copy {GUARD_SRC.name} to {short(CODEX_GUARD_DST)}")
    else:
        CODEX_HOOKS_DIR.mkdir(parents=True, exist_ok=True)
        if CODEX_GUARD_DST.exists() and CODEX_GUARD_DST.read_bytes() == GUARD_SRC.read_bytes():
            say(f"  already installed at {short(CODEX_GUARD_DST)}")
        else:
            if CODEX_GUARD_DST.exists():
                b = backup(CODEX_GUARD_DST, stamp, CODEX_GUARD_BACKUP)
                say(f"  previous guard kept at {short(b)}")
            shutil.copy2(GUARD_SRC, CODEX_GUARD_DST)
            say(f"  installed {short(CODEX_GUARD_DST)}")
            progress["guard_updated"] = True
        CODEX_GUARD_DST.chmod(CODEX_GUARD_DST.stat().st_mode
                              | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        prove_codex_guard(CODEX_GUARD_DST, vault)

    # 2. hook registration: only ever added at the end of the list
    say(f"Hook registration in {short(CODEX_HOOKS_JSON)}")
    if not turn_end_script(vault).is_file():
        say(f"  {TURN_END_NAME} is not in the wiki yet, so the end-of-reply save was not entered; "
            "the installer and the updater put it there, so run this again after one of them")
    elif (not dry_run and not runtime_ready(vault, dry_run)
          and not stop_state((data.get("hooks") or {}).get(TURN_END_EVENT, []) or [], vault)[0]):
        say("  Moblee's own code outside the wiki is not in place, so the end-of-reply save was not "
            "entered; run this again, or run the check-up")
    for named in stop_others:
        # (v0.10.0) An end-of-reply save entered for some other folder. It is
        # left exactly as it is: it may be a second wiki's and perfectly good,
        # and this script only ever adds. This wiki's own goes in beside it.
        say(f"  an end-of-reply save for another folder is already entered ({named}); it is left "
            "as it is, and this wiki's own is entered beside it, so each wiki saves itself")
    if hooks_new is None:
        say("  already registered; nothing to change")
    elif dry_run:
        for what in hooks_added:
            say(f"  would add {what}, after any hooks already there")
    else:
        b = backup(CODEX_HOOKS_JSON, stamp)
        if b:
            say(f"  previous hooks file kept at {short(b)}")
        write_text_checked(CODEX_HOOKS_JSON, hooks_new, raw, hooks_expected)
        progress["trust"] = True
        progress["added"] = list(hooks_added)
        say("  registered: " + " and ".join(hooks_added))
        if raw is None:
            say("  in a new hooks file")
        else:
            say("  after any hooks already there; none of them was moved or changed")

    # 3. let ChatGPT read the whole instruction file
    say(f"Instruction file size limit in {short(CODEX_CONFIG)}")
    if config_raw is not None and config_new == config_raw:
        say(f"  {CODEX_DOC_KEY} is already set; nothing to change")
    elif dry_run:
        say(f"  would add {CODEX_DOC_KEY} = {CODEX_DOC_VALUE}")
    else:
        try:
            b = backup(CODEX_CONFIG, stamp)
            if b:
                say(f"  previous settings kept at {short(b)}")
            write_text_checked(CODEX_CONFIG, config_new, config_raw)
        except OSError as e:
            say(f"  could not write {short(CODEX_CONFIG)} ({e}). The guard is in place. "
                "To finish this step, " + AGAIN)
            return 1
        say(f"  added {CODEX_DOC_KEY} = {CODEX_DOC_VALUE} at the top; no other line was touched")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--assistant", help="claude, chatgpt or both; without it, the choice "
                                        "kept in ~/.config/moblee/assistant, else claude")
    ap.add_argument("--move-chatgpt-save", action="store_true",
                    help="only point ChatGPT's end-of-reply save for this wiki at this Moblee's own "
                         "folder outside the wiki (the check-up says when); it must then be trusted again")
    a = ap.parse_args()
    if a.move_chatgpt_save:
        vault = find_vault(a.vault)
        if not (vault / "wiki").is_dir():
            sys.exit(f"{vault} does not look like a vault (no wiki/).")
        return move_codex_save(vault, time.strftime("%Y%m%d-%H%M%S"), a.dry_run)
    assistant = read_assistant(a.assistant)
    wants_claude = assistant in ("claude", "both")
    wants_chatgpt = assistant in ("chatgpt", "both")
    vault = find_vault(a.vault)
    if wants_chatgpt:
        # ChatGPT reads AGENTS.md; the installer may lay it down before or after this step
        named = (vault / "CLAUDE.md").exists() or (vault / "AGENTS.md").exists()
        if not named or not (vault / "wiki").is_dir():
            sys.exit(f"{vault} does not look like a vault (no CLAUDE.md or AGENTS.md, or no wiki/).")
    elif not (vault / "CLAUDE.md").exists() or not (vault / "wiki").is_dir():
        sys.exit(f"{vault} does not look like a vault (no CLAUDE.md or wiki/).")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    # (0.12.0) The updater names one folder for everything a run replaced and
    # exports it as MOBLEE_BACKUP; a copy kept here goes into that folder, not
    # into one of its own a second apart, which an owner sent to the named
    # folder would find half empty.
    shared = os.environ.get("MOBLEE_BACKUP", "")
    if shared and Path(shared).parent == BACKUP_ROOT and Path(shared).name:
        stamp = Path(shared).name

    say(f"Vault: {short(vault)}")
    close_own_folder(a.dry_run)
    if wants_chatgpt:
        say(f"Assistant: {assistant}")
        if CODEX_DIR != CODEX_DEFAULT_DIR:
            say(f"ChatGPT settings folder: {short(CODEX_DIR)} (from CODEX_HOME, "
                f"in place of {short(CODEX_DEFAULT_DIR)})")
            if CODEX_FROM_ENV and _recorded_codex_dir() != CODEX_DIR:
                try:
                    CODEX_RECORD.parent.mkdir(parents=True, exist_ok=True)
                    CODEX_RECORD.write_text(str(CODEX_DIR) + "\n", encoding="utf-8")
                    say(f"  noted in {short(CODEX_RECORD)}, so the Moblee app finds it too")
                except OSError:
                    say("  (could not note it for the Moblee app; open Moblee from Terminal to see it)")

    # 0. read the settings first, so a file this script cannot merge into stops
    #    it before anything on the machine has changed
    settings = {}
    if wants_claude:
        settings = load_json(SETTINGS)
        check_hook_shape(settings)
    hooks_plan = config_plan = None
    if wants_chatgpt:
        # (0.17.0) The end-of-reply save runs through the launcher in Moblee's
        # runtime folder outside the wiki, so that folder is made sure of
        # before the ChatGPT hooks are planned. It is outside both assistants'
        # settings, so laying it down here changes nothing a later stop would
        # leave half done. Claude's step reuses this answer.
        say("Moblee's own code outside the wiki")
        runtime = runtime_ready(vault, a.dry_run)
        if a.dry_run and not runtime:
            say(f"  would put it at {short(runtime_dir())}")
            runtime = True
        elif runtime:
            say(f"  in place at {short(runtime_dir())}")
        hooks_plan = plan_codex_hooks(vault, runtime)
        config_raw = read_utf8(CODEX_CONFIG)
        # Whether the GUARD is already entered, and not whether there is
        # nothing at all to add: an owner whose config.toml sets up hooks of
        # its own, and whose guard went in before this version, must not be
        # stopped now merely because the end-of-reply save is new.
        check_codex_config(config_raw, registered=hooks_plan[5])
        config_plan = plan_codex_config(config_raw)

    renew_vault_command(stamp, a.dry_run)
    if wants_claude:
        claude_branch(vault, settings, stamp, a.dry_run)
    elif GUARD_DST.exists():
        # The owner chose ChatGPT alone, but Claude on this Mac already runs a
        # Moblee guard from an earlier install. A guard left behind goes stale
        # and later refuses the pack's own newer tools, so its file is kept
        # level. Nothing else of Claude's is touched.
        keep_claude_guard_level(stamp, a.dry_run)
    progress, code = {"trust": False, "guard_updated": False, "added": []}, 0
    if wants_chatgpt:
        # Whatever stops a later step, the owner is still told when there is
        # something to trust: a guard that is registered but not trusted does
        # not run, and nothing else would say so. There is something to trust
        # only when this run added the entry; a guard file brought up to date
        # under an entry already there keeps the trust it had.
        failure = None
        try:
            code = chatgpt_branch(vault, hooks_plan, config_plan, stamp, a.dry_run, progress)
        except SystemExit as e:
            failure = e.code if isinstance(e.code, str) else f"stopped (exit {e.code})"
        except Exception as e:  # noqa: BLE001
            failure = f"{type(e).__name__}: {e}"
        if failure is not None:
            print(f"The ChatGPT step did not finish: {failure}", file=sys.stderr, flush=True)
            if progress["trust"] and not a.dry_run:
                say("")
                say("Part of the ChatGPT step was done before it stopped.")
                say_trust(True, added=progress["added"])
            return 1
    trust_needed = progress["trust"]

    if a.dry_run:
        say("")
        say("Dry run: nothing was changed.")
        return 0
    if wants_claude:
        say("")
        say("Safety layer in place. From now on, in this vault:")
        say("  - Claude cannot delete files, empty folders, move things out of the vault,")
        say("    rewrite git history or force-push, in the forms it knows, including")
        say("    indirect ones. If something must go, Claude tells you what and you")
        say("    remove it yourself.")
        say("  - Routine work (reading, searching, editing inside the vault, committing,")
        say("    and Moblee's own scripts) runs without permission prompts, and so does")
        say("    editing a build outside the wiki, in ~/Apps. Sending anything off the Mac,")
        say("    installing software, reading a saved password and changing Moblee's own")
        say("    scripts always ask. In Moblee's usual mode, running any other program")
        say("    asks too.")
        say("  - The guard is a seatbelt against accidents, not a wall against someone")
        say("    determined to get round it. Read each question before you answer it.")
    if wants_chatgpt:
        say("")
        if code == 0:
            say("Safety layer in place for ChatGPT. ChatGPT runs the guard only once you have")
            say("trusted it. Then prove it with the check-up's --prove-guard option. A guard")
            say("that crashes or takes too long lets the command through, so the written rule")
            say("in the wiki still matters. With the guard running, in this vault:")
            say("  - ChatGPT is refused when it tries to delete files, empty folders, move")
            say("    things out of the vault, rewrite git history or force-push, by a command")
            say("    or with its file-editing tool, in the forms the guard knows, including")
            say("    indirect ones. If something must go, ChatGPT tells you what and you")
            say("    remove it yourself.")
        say_trust(trust_needed, progress["guard_updated"], progress["added"])
    return code


def keep_claude_guard_level(stamp: str, dry_run: bool) -> None:
    """Refresh an existing ~/.claude guard file and nothing else of Claude's."""
    say("Delete guard already on this Mac for Claude")
    if GUARD_DST.read_bytes() == GUARD_SRC.read_bytes():
        say(f"  already this version at {short(GUARD_DST)}")
        return
    if dry_run:
        say(f"  would bring {short(GUARD_DST)} up to this version (the old copy kept)")
        return
    b = backup(GUARD_DST, stamp)
    say(f"  previous guard kept at {short(b)}")
    shutil.copy2(GUARD_SRC, GUARD_DST)
    GUARD_DST.chmod(GUARD_DST.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    prove_guard(GUARD_DST)
    say(f"  brought up to this version at {short(GUARD_DST)}")


def close_own_folder(dry_run: bool) -> None:
    """(0.18.4) ~/.config/moblee holds copies of Claude's settings, and records
    that name the owner's pages and conversations. The copies have whatever
    permissions the files had, so the folder itself is what keeps them from the
    Mac's other accounts. A folder that is a link, or not this account's, is
    left as it is."""
    folder = BACKUP_ROOT.parent
    try:
        if not dry_run:
            folder.mkdir(parents=True, exist_ok=True)
        st = folder.lstat()
        if not dry_run and stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and st.st_mode & 0o077:
            os.chmod(folder, 0o700)
    except OSError:
        pass


def was_kept_private(name: str) -> bool:
    """Whether any copy of `name` in Moblee's backups was private; False where
    that cannot be told for certain. Any copy and not only the newest: a file
    opened up by one update was kept open by the next one, so the newest copy of
    a wiki updated twice says nothing. Only the dated folders are read, and
    only the top of each: a file replaced inside the wiki is kept under its own
    path, never there."""
    private = False
    for folder in sorted(BACKUP_ROOT.iterdir()):
        kept = folder / name
        if not os.path.lexists(kept):
            continue
        st = kept.lstat()
        if not re.fullmatch(r"\d{8}-\d{6}", folder.name) or folder.is_symlink() \
                or not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
            return False
        private = private or stat.S_IMODE(st.st_mode) == 0o600
    return private


def make_private_again(dry_run: bool) -> None:
    """(0.18.4) Put right the two files in the home folder that an earlier
    Moblee could leave readable by the Mac's other accounts: Claude's settings
    and Claude's own state, which can hold keys.

    A copy Moblee keeps has the permissions the file had, so a private copy
    beside an open file shows it was private before. That is the only ground
    acted on. A file with no copy, or whose every copy was open too, may be
    open by the owner's choice and is left alone in silence. So is the wiki's
    settings.local.json: every wiki has one, and its copy does not say whose.

    Asked once on a Mac, and before this run keeps any copy of its own. From
    0.18.4 Moblee no longer opens these files up, so one that is open later was
    opened by somebody, and stays so."""
    asked = BACKUP_ROOT.parent / ".settings-privacy-checked"
    if os.path.lexists(asked) or not BACKUP_ROOT.is_dir():
        return
    if not dry_run:
        try:
            os.close(os.open(asked, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        except OSError:
            return
    done = []
    for path in (SETTINGS, CLAUDE_JSON):
        try:
            if not was_kept_private(path.name):
                continue
            # The file itself, behind any link: opened, looked at and changed as
            # one thing, so that nothing can be put in its place in between.
            fd = os.open(os.path.realpath(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                st = os.fstat(fd)
                if stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_mode & 0o044:
                    if not dry_run:
                        os.fchmod(fd, 0o600)
                    done.append(short(path))
            finally:
                os.close(fd)
        except OSError:
            continue
    if done:
        # Only what the kept copy shows: that the file was private, not what
        # opened it.
        say(("Moblee would close " if dry_run else "Moblee has closed ") + " and ".join(done)
            + " to other people who have an account on this Mac. They were allowed to open "
            + ("them" if len(done) > 1 else "it")
            + ". A copy Moblee kept earlier shows that before then only you were, and an older Moblee may "
            + "have changed that. What is in " + ("them" if len(done) > 1 else "it") + " was not changed.")


# (0.18.4) The `vault` command the checklist offers for Terminal, which the
# owner has in ~/.zshrc between these two lines. The texts are those a published
# Moblee wrote there, by hash: 0.1 to 0.8.1, and 0.9.0 to 0.18.3. A release that
# changes scripts/vault.sh again adds the hash of the text it replaces.
VAULT_COMMAND_BEGIN = b"# >>> moblee vault function >>>\n"
VAULT_COMMAND_END = b"# <<< moblee vault function <<<\n"
VAULT_COMMAND_OLD = {
    "364f1d41fe71489eeb4096b7fc9c6132c7212f7ae6c5ee05dad9c59bef09ce57",
    "5506f733bb7c75c57fb3f5cc534696bb5a0180719b7f1d060815bf035acf1eba",
}


def renew_vault_command(stamp: str, dry_run: bool) -> None:
    """(0.18.4) Bring an earlier Moblee's `vault` command in ~/.zshrc up to
    date. The earlier ones took git's lock file away without looking whether a
    save was using it, and the checklist never replaces a command already there.

    Only a block that is, to the byte, what a published Moblee wrote, standing
    once between Moblee's own two lines. One the owner has changed in any way,
    or anything that leaves a doubt, is left in silence: the file is theirs."""
    zshrc = Path.home() / ".zshrc"
    try:
        new = (HERE.parent / "scripts" / "vault.sh").read_bytes()
        if zshrc.stat().st_uid != os.getuid():
            return
        whole = zshrc.read_bytes()
        text = whole.decode("utf-8")
    except (OSError, ValueError):
        return
    lines = whole.splitlines(keepends=True)
    if lines.count(VAULT_COMMAND_BEGIN) != 1 or lines.count(VAULT_COMMAND_END) != 1:
        return
    first, last = lines.index(VAULT_COMMAND_BEGIN), lines.index(VAULT_COMMAND_END)
    block = b"".join(lines[first + 1:last])
    # 0.5 and before put the end line straight after the text; later ones leave
    # an empty line between
    if not any(hashlib.sha256(b).hexdigest() in VAULT_COMMAND_OLD
               for b in (block, block[:-1] if block.endswith(b"\n\n") else block)):
        return
    if dry_run:
        say(f"Would bring the vault command in Terminal ({short(zshrc)}) up to date")
        return
    try:
        kept = backup(zshrc, stamp)
        write_text_checked(zshrc, b"".join(lines[:first + 1] + [new, b"\n"] + lines[last:]).decode("utf-8"), text)
    except (OSError, ValueError, SystemExit):
        return   # saved by the owner at that moment, say: the next update does it
    say("The vault command in Terminal is brought up to date: it now waits while something else is saving the "
        f"wiki, instead of pushing past it. Nothing else in {short(zshrc)} was changed, and a copy of the file "
        f"as it was is kept at {short(kept)}. Terminal windows already open keep the old command until you close them.")


def claude_branch(vault: Path, settings: dict, stamp: str, dry_run: bool) -> None:
    """Today's behaviour for Claude, step for step."""
    # 0. before this run keeps a copy of anything, which would then be the newest
    make_private_again(dry_run)
    # 1. guard file
    say("Delete guard")
    if dry_run:
        say(f"  would copy {GUARD_SRC.name} to {short(GUARD_DST)}")
    else:
        HOOKS_DIR.mkdir(parents=True, exist_ok=True)
        if GUARD_DST.exists() and GUARD_DST.read_bytes() == GUARD_SRC.read_bytes():
            say(f"  already installed at {short(GUARD_DST)}")
        else:
            if GUARD_DST.exists():
                b = backup(GUARD_DST, stamp)
                say(f"  previous guard kept at {short(b)}")
            shutil.copy2(GUARD_SRC, GUARD_DST)
            say(f"  installed {short(GUARD_DST)}")
        GUARD_DST.chmod(GUARD_DST.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        prove_guard(GUARD_DST)

    # 2. hook registration: the delete guard before a tool runs, and the
    #    end-of-reply save once a reply has finished. Both are only ever added
    #    to the end of their own list, and the file is written once, so a run
    #    that has one of them already still puts the other in.
    #    (0.17.0) The save and the tour run through the launcher in Moblee's
    #    runtime folder outside the wiki (see launcher_cmd). This wiki's own
    #    entries that still run the wiki's copies, as 0.16.1 entered them, or
    #    another version's launcher, are pointed at this version's launcher in
    #    place: the one change this step makes to an entry already there.
    say("Hook registration in ~/.claude/settings.json")
    hooks = settings.get("hooks", {})

    def guard_entered(entries: list) -> bool:
        return any("bash-guard.py" in h.get("command", "")
                   for g in entries for h in g.get("hooks", []))

    present = guard_entered(hooks.get("PreToolUse", []))
    ready = runtime_ready(vault, dry_run)
    if dry_run and not ready:
        say(f"  would put Moblee's own code outside the wiki, at {short(runtime_dir())}")
        ready = True
    # What there is to do is worked out on a copy; enter(), below, does it to
    # the file as it is at that moment.
    work = copy.deepcopy(hooks)
    moved = []
    if ready:
        if move_hooks_out(work.get(TURN_END_EVENT, []) or [], vault, TURN_END_IN_VAULT):
            moved.append("the end-of-reply save")
        if move_hooks_out(work.get(FIRST_DAYS_EVENT, []) or [], vault, FIRST_DAYS_IN_VAULT):
            moved.append("the first-week tour")
        if move_hooks_out(work.get(FIRST_DAYS_EVENT, []) or [], vault, TUTOR_IN_VAULT):
            moved.append("the tutor's weekly tip")
    # Read without putting the key there: a settings file that gains an empty
    # Stop list says a hook arrangement exists where none does.
    # (v0.10.0) Matched on the whole path and not on the script's name; see
    # stop_state() for what matching on the name alone cost.
    stop_present, stop_others = stop_state(work.get(TURN_END_EVENT, []) or [], vault)
    # (0.17.0) What the hook runs is the runtime folder's copy, so that is the
    # one that must be there; the wiki's own copy is no longer run.
    script_there = ready
    # (0.16.0) the first-week tour, entered the same way as the save
    tour_present, tour_others = stop_state(work.get(FIRST_DAYS_EVENT, []) or [], vault,
                                           FIRST_DAYS_IN_VAULT)
    tour_there = ready
    # (0.17.0) the tutor's weekly tip, entered the same way as the tour, after it
    tip_present, tip_others = stop_state(work.get(FIRST_DAYS_EVENT, []) or [], vault, TUTOR_IN_VAULT)
    tip_there = ready and (dry_run or (runtime_dir() / TUTOR_NAME).is_file())
    adding = []
    if not present:
        adding.append("the delete guard, before a command runs")
    if not stop_present and script_there:
        adding.append("the end-of-reply save, once a reply has finished")
    if not tour_present and tour_there:
        adding.append("the first-week tour, when a conversation starts")
    if not tip_present and tip_there:
        adding.append("the tutor's weekly tip, when a conversation starts")
    if present:
        say("  the delete guard is already registered; nothing to change")
    for named in stop_others:
        # Left exactly as it is: it may be a second wiki's and perfectly good,
        # and this script only ever adds. This wiki's own goes in beside it.
        say(f"  an end-of-reply save for another folder is already registered ({named}); it is "
            "left as it is, and this wiki's own is registered beside it, so each wiki saves itself")
    if stop_present and "the end-of-reply save" not in moved:
        say("  the end-of-reply save is already registered; nothing to change")
    elif not script_there:
        say("  the end-of-reply save was not registered, because Moblee's own code outside the "
            "wiki is not in place; run this again, or run the check-up")
    for named in tour_others:
        say(f"  a first-week tour for another folder is already registered ({named}); it is "
            "left as it is, and this wiki's own is registered beside it")
    if tour_present and "the first-week tour" not in moved:
        say("  the first-week tour is already registered; nothing to change")
    elif not tour_there:
        say("  the first-week tour was not registered, because Moblee's own code outside the "
            "wiki is not in place")
    for named in tip_others:
        say(f"  a tutor's weekly tip for another folder is already registered ({named}); it is "
            "left as it is, and this wiki's own is registered beside it")
    if tip_present and "the tutor's weekly tip" not in moved:
        say("  the tutor's weekly tip is already registered; nothing to change")
    elif not tip_there:
        say("  the tutor's weekly tip was not registered, because Moblee's own code outside the "
            "wiki is not in place")
    if not adding and not moved:
        pass
    elif dry_run:
        for what in moved:
            say(f"  would run {what} from Moblee's own folder outside the wiki")
        for what in adding:
            say(f"  would add {what}")
    else:
        b = backup(SETTINGS, stamp)
        if b:
            say(f"  previous settings kept at {short(b)}")

        def enter(fresh: dict) -> None:
            check_hook_shape(fresh)
            now = fresh.setdefault("hooks", {})
            before = hook_count(now)
            if ready:
                move_hooks_out(now.get(TURN_END_EVENT, []) or [], vault, TURN_END_IN_VAULT)
                move_hooks_out(now.get(FIRST_DAYS_EVENT, []) or [], vault, FIRST_DAYS_IN_VAULT)
                move_hooks_out(now.get(FIRST_DAYS_EVENT, []) or [], vault, TUTOR_IN_VAULT)
            pre = now.setdefault("PreToolUse", [])
            if not guard_entered(pre):
                pre.append({"matcher": "Bash", "hooks": [{"type": "command", "command": GUARD_CMD}]})
            if script_there and not stop_state(now.get(TURN_END_EVENT, []) or [], vault)[0]:
                # Stop carries no tool name, so there is nothing to match on and no
                # matcher is written. (0.17.0) The command is the launcher outside
                # the wiki, naming the wiki's script by its full path.
                now.setdefault(TURN_END_EVENT, []).append(
                    {"hooks": [{"type": "command", "command": turn_end_cmd(vault)}]})
            if tour_there and not stop_state(now.get(FIRST_DAYS_EVENT, []) or [], vault, FIRST_DAYS_IN_VAULT)[0]:
                # No matcher: it runs however the conversation started (new,
                # resumed, cleared), and the script itself speaks only once a day.
                # A short ceiling: it reads and writes one small file.
                now.setdefault(FIRST_DAYS_EVENT, []).append(
                    {"hooks": [{"type": "command", "timeout": 10,
                                "command": launcher_cmd(vault, FIRST_DAYS_IN_VAULT)}]})
            if tip_there and not stop_state(now.get(FIRST_DAYS_EVENT, []) or [], vault, TUTOR_IN_VAULT)[0]:
                # The same shape as the tour's, after it: it speaks at most once a
                # week, and only once the tour is over.
                now.setdefault(FIRST_DAYS_EVENT, []).append(
                    {"hooks": [{"type": "command", "timeout": 10,
                                "command": launcher_cmd(vault, TUTOR_IN_VAULT)}]})
            after = hook_count(now)
            for k, n in before.items():
                if after.get(k, 0) < n:
                    sys.exit(f"Refusing to write: hooks under {k} would be lost.")

        hooks = change_settings(SETTINGS, enter)["hooks"]
        if moved:
            say("  now run from Moblee's own folder outside the wiki, where they are checked "
                "before every run: " + " and ".join(moved))
        if adding:
            say("  registered: " + "; ".join(adding))
        say(f"  hook events now: {sorted(hooks.keys())}")

    # 3. permission rules in the vault
    say("Permission rules in the vault")
    rules = json.loads(RULES_SRC.read_text())
    vault_str = str(vault)
    home_str = str(Path.home())
    want_allow = [r.replace("__VAULT__", vault_str) for r in rules["allow"]]
    want_deny = [r.replace("__VAULT__", vault_str) for r in rules["deny"]]
    want_ask = [r.replace("__VAULT__", vault_str) for r in rules.get("ask", [])]
    retired = [r.replace("__VAULT__", vault_str) for r in rules.get("retired", [])]
    # (0.17.0) Moblee's own earlier allow rules that let a command send,
    # install, read the Keychain or run any code without asking. They come out
    # of the allow list only: an owner's deny rule in the same words stays.
    retired_allow = [r.replace("__VAULT__", vault_str) for r in rules.get("retired_allow", [])]
    want_dirs = [d.replace("__HOME__", home_str).replace("__VAULT__", vault_str)
                 for d in rules.get("additionalDirectories", [])]
    want_mode = rules.get("defaultMode")
    local = vault / ".claude" / "settings.local.json"
    data = load_json(local)
    perms = data.setdefault("permissions", {})
    allow = perms.setdefault("allow", [])
    deny = perms.setdefault("deny", [])
    add_allow = [r for r in want_allow if r not in allow]
    add_deny = [r for r in want_deny if r not in deny]
    # (0.17.0) The ask list merges like the other two: Moblee's rules are
    # added where missing, and an owner's own ask rules are kept as they are.
    # Only touched when there is something to add, so a wiki that already has
    # them is left byte for byte.
    ask_shaped = isinstance(perms.get("ask", []), list)
    ask = perms.get("ask", []) if ask_shaped else []
    add_ask = [r for r in want_ask if r not in ask] if ask_shaped else []
    # (0.12.0) Moblee's own earlier rules that now stand in the guard's way:
    # a deny rule refuses a command everywhere before the guard can look, and
    # the guard is the one that knows a build folder from the wiki. Only
    # Moblee's own wording is taken out; an owner's rule is never touched.
    drop_deny = [r for r in retired if r in deny]
    drop_allow = [r for r in retired if r in allow]
    # (0.17.0) Exact strings only, and from the allow list only.
    drop_broad = [r for r in retired_allow if r in allow and r not in drop_allow]
    dirs = perms.setdefault("additionalDirectories", [])
    add_dirs = [d for d in want_dirs if d not in dirs]
    # The working mode is set only where the owner has not chosen one: a mode
    # they set themselves is theirs. Accept edits means an edit inside the
    # wiki, or inside the builds' home, no longer asks; a command still does
    # unless a rule covers it, and the guard reads every command regardless.
    set_mode = want_mode if (want_mode and not perms.get("defaultMode")) else None
    changes = bool(add_allow or add_deny or add_ask or drop_deny or drop_allow or drop_broad
                   or add_dirs or set_mode)
    if not ask_shaped:
        say("  the ask list in the wiki's settings is not a list, so it was left as it is; "
            "sending and installing still ask unless a rule allows them")
    if not changes:
        say("  already in place; nothing to change")
    elif dry_run:
        say(f"  would add {len(add_allow)} allow rules and {len(add_deny)} deny rules")
        if add_ask:
            say(f"  would add {len(add_ask)} ask rules, so sending, installing and reading the Keychain always ask")
        if drop_deny or drop_allow:
            say(f"  would take out {len(drop_deny) + len(drop_allow)} rules matching Moblee's earlier "
                "wording, since the delete guard decides those now")
        if drop_broad:
            say(f"  would take out {len(drop_broad)} broad allow rules that let a command send, install "
                "or read the Keychain without asking, whoever added them: " + ", ".join(drop_broad))
        if add_dirs:
            say("  would add the builds' home as a folder Claude may edit in: " + ", ".join(add_dirs))
        if set_mode:
            say(f"  would set Claude's working mode for this wiki to {MODE_NAMES.get(set_mode, set_mode)}")
    else:
        b = backup(local, stamp)
        if b:
            say(f"  previous rules kept at {short(b)}")

        def merge(fresh: dict) -> None:
            # the same merge as worked out above, made to the file as it is now
            now = fresh.setdefault("permissions", {})
            now_allow = now.setdefault("allow", [])
            now_deny = now.setdefault("deny", [])
            now_allow.extend([r for r in want_allow if r not in now_allow])
            now_deny.extend([r for r in want_deny if r not in now_deny])
            for r in retired:
                if r in now_deny:
                    now_deny.remove(r)
                if r in now_allow:
                    now_allow.remove(r)
            for r in retired_allow:
                while r in now_allow:
                    now_allow.remove(r)
            now_ask = now.get("ask", [])
            if isinstance(now_ask, list):
                missing = [r for r in want_ask if r not in now_ask]
                if missing:
                    now["ask"] = now_ask + missing
            now_dirs = now.setdefault("additionalDirectories", [])
            now_dirs.extend([d for d in want_dirs if d not in now_dirs])
            if want_mode and not now.get("defaultMode"):
                now["defaultMode"] = want_mode

        perms = change_settings(local, merge)["permissions"]
        allow, deny, ask = perms["allow"], perms["deny"], perms.get("ask", [])
        say(f"  allow rules: {len(allow)} (added {len(add_allow)}); "
            f"deny rules: {len(deny)} (added {len(add_deny)}, "
            f"{len(drop_deny) + len(drop_allow)} matching Moblee's earlier wording taken out, "
            "since the delete guard decides those now)")
        if add_ask:
            say(f"  ask rules: {len(ask)} (added {len(add_ask)}), so sending, installing and reading "
                "the Keychain ask first")
        if drop_broad:
            # (0.17.0 review) Taken out by their exact words, whoever wrote
            # them, and said so plainly: an owner's own rule in the same words
            # goes too.
            say(f"  these broad rules were taken out, whoever added them: {', '.join(drop_broad)}. "
                "Add one back only if you are sure.")
        if add_dirs:
            say("  Claude may now edit in the builds' home without asking: " + ", ".join(add_dirs))
        if set_mode:
            say(f"  Claude's working mode for this wiki: {MODE_NAMES.get(set_mode, set_mode)} "
                "(an edit in the wiki or in ~/Apps no longer asks)")
    for d in want_dirs:
        # The builds' home must exist for Claude to count it; an empty folder
        # is all that is made, and never inside the wiki.
        p = Path(d)
        if not p.exists() and not dry_run:
            try:
                p.mkdir(parents=True, exist_ok=True)
                say(f"  made the builds' home {short(p)}")
            except OSError as exc:
                say(f"  could not make {short(p)} ({exc}); a build outside the wiki will ask first")

    # 4. (0.12.0) Auto mode's exceptions for Moblee's own two writes. In auto
    #    mode a separate check reads every action a rule has not settled, and
    #    it has refused the check-up's card (a session that had just read the
    #    owner's chats writing a file into the wiki) in the field. These two
    #    sentences tell it what Moblee's own tools do. They are read only from
    #    this file, never from the wiki's own settings, and "$defaults" keeps
    #    Claude's own list in place.
    say("Telling Auto mode about Moblee's own tools")
    auto_rules = rules.get("autoModeAllow", [])
    if auto_rules:
        auto = settings.get("autoMode")
        if not isinstance(auto, dict):
            auto = {}
        allow_auto = auto.get("allow")
        fresh = not isinstance(allow_auto, list)
        if fresh:
            allow_auto = ["$defaults"]
        add_auto = [r for r in auto_rules if r not in allow_auto]
        if not add_auto:
            say("  already in place; nothing to change")
        elif dry_run:
            say("  would tell Auto mode about Moblee's two tools, the check-up and the end-of-reply save")
        else:
            b = backup(SETTINGS, stamp)
            if b:
                say(f"  previous settings kept at {short(b)}")

            def tell(now: dict) -> None:
                if not isinstance(now.get("autoMode"), dict):
                    now["autoMode"] = {}
                if not isinstance(now["autoMode"].get("allow"), list):
                    now["autoMode"]["allow"] = ["$defaults"]
                told = now["autoMode"]["allow"]
                told.extend([r for r in auto_rules if r not in told])

            change_settings(SETTINGS, tell)
            say("  told Auto mode about Moblee's two tools, the check-up and the end-of-reply save"
                + (" (Claude's own list kept)" if fresh else ""))

    # 5. (0.12.0) The wiki's folder marked as the owner's own. Claude reads a
    #    folder's own allow rules (the file section 3 writes) only once the
    #    owner has answered yes to its question on first opening the folder;
    #    until then every one of them is ignored, silently in the app, with no
    #    question shown there, and with a warning only when run with nobody
    #    watching, and Claude asks before almost everything. That is one of
    #    the things the friends met. Moblee wrote those rules itself and the
    #    owner chose this folder for the wiki, so marking it is honest.
    #    (0.17.0) It is done openly: the owner is told, in one plain line, what
    #    was done, and what to choose if Claude ever asks all the same. The ask
    #    and deny rules apply whether the folder is marked or not.
    say("Telling Claude this wiki's folder is your own")
    mark_trusted(vault, stamp, dry_run)
    return 0


CLAUDE_JSON = Path.home() / ".claude.json"

# (0.17.0) The one line an owner reads about it, and the fallback if Claude
# asks anyway.
TRUST_DONE = "Moblee has told Claude that this wiki folder is your own, so Claude reads the wiki's rules."
TRUST_IF_ASKED = "If Claude ever asks whether to trust the folder, choose \"Yes, I trust this folder\"."


def mark_trusted(vault: Path, stamp: str, dry_run: bool) -> None:
    """Record in Claude's own state file (~/.claude.json, backed up first)
    that the wiki's folder is trusted, under its path as given and its real
    path. Nothing else in that file is changed."""
    keys = [str(vault)]
    real = os.path.realpath(str(vault))
    if real != str(vault):
        keys.append(real)
    left = "  Claude's own state file {}, so this was left. " + TRUST_IF_ASKED
    try:
        data = json.loads(CLAUDE_JSON.read_text(encoding="utf-8")) if CLAUDE_JSON.exists() else {}
    except (OSError, ValueError):
        say(left.format("could not be read"))
        return
    if not isinstance(data, dict):
        say(left.format("is not in the usual shape"))
        return
    projects = data.get("projects")
    if projects is None:
        projects = {}
    if not isinstance(projects, dict):
        say(left.format("is not in the usual shape"))
        return
    todo = [k for k in keys
            if not (isinstance(projects.get(k), dict) and projects[k].get("hasTrustDialogAccepted") is True)]
    if not todo:
        say("  Claude already knows this wiki folder is your own, so it reads the wiki's rules; "
            "nothing to change")
        return
    if dry_run:
        say("  would tell Claude that this wiki folder is your own, so Claude reads the wiki's rules")
        return
    b = backup(CLAUDE_JSON, stamp)
    if b:
        say(f"  previous state kept at {short(b)}")

    def mark(now: dict) -> None:
        if now.get("projects") is None:
            now["projects"] = {}
        if not isinstance(now["projects"], dict):
            raise ValueError("projects is not in the usual shape")
        for k in keys:
            if not isinstance(now["projects"].get(k), dict):
                now["projects"][k] = {}
            now["projects"][k]["hasTrustDialogAccepted"] = True

    try:
        change_json(CLAUDE_JSON, mark)
    except ChangedMeanwhile:
        # Claude writes this file often while it is open. Nothing is lost by
        # leaving it: the owner answers Claude's own question instead.
        say(left.format("kept changing"))
        return
    except ValueError:
        say(left.format("is not in the usual shape"))
        return
    say("  " + TRUST_DONE)
    say("  " + TRUST_IF_ASKED)


if __name__ == "__main__":
    sys.exit(main())
