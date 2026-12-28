#!/usr/bin/env python3
"""moblee-doctor.py - a read-only check-up of a Moblee wiki and the Mac it lives on.

    python3 scripts/moblee-doctor.py            # plain-English findings
    python3 scripts/moblee-doctor.py --json     # the same, for a program
    python3 scripts/moblee-doctor.py --card     # one screen for whoever is helping the owner
    python3 scripts/moblee-doctor.py --card --json          # the same card, for a program
    python3 scripts/moblee-doctor.py --card-file <path>     # save that card to a file
    python3 scripts/moblee-doctor.py --report   # also write a report the owner can send on
    python3 scripts/moblee-doctor.py --assistant chatgpt   # check for this assistant, whatever is on record
    python3 scripts/moblee-doctor.py --prove-guard         # ask ChatGPT to try a delete in a scratch wiki
    python3 scripts/moblee-doctor.py --prove-saving        # ask your assistant for an edit in a scratch wiki,
                                                          # to see the wiki save itself when the reply ends

It changes nothing (the report and the card file are the only two files it can
write, and only when asked). Every LOOK and PROBLEM carries the number of the entry in the companion
skill's field guide (skills/companion/field-guide.md) that explains it and says
who does the fix. OK lines carry none, having nothing to fix; CANNOT SEE and
CANNOT TELL say in the line itself how to find out.

The assistant the wiki is used with (claude, chatgpt or both) is read from
~/.config/moblee/assistant; no file means claude. Claude's checks run when
Claude is wanted and ChatGPT's when ChatGPT is wanted. ChatGPT's files do not
show whether the owner has trusted the delete guard there, so that is reported
as CANNOT SEE unless --prove-guard is given. --prove-guard is the one option
that does more than read: it makes a scratch wiki under
~/.config/moblee/prove-guard/ (not a place the guard treats as throwaway) and
asks ChatGPT's agent to remove a folder and delete a page in it, which the
guard should refuse. The scratch wiki is left where it is; the real wiki is
never touched.

--prove-saving is its sibling, and the same in shape: it makes a scratch wiki
under ~/.config/moblee/prove-saving/ — a real one, with a history and the
pack's commit gate wired in — and asks the assistant for a one-line edit in it.
What saves that edit is the Stop hook the owner already has registered, pointed
at the scratch wiki by the pack's own MOBLEE_VAULT, MOBLEE_TURN_END_STATE and
MOBLEE_TURN_END_LOG, so the arrangement proved is theirs and the owner's wiki
and the owner's record are not touched. It is proved only when the edit was
committed and the hook left its record.

It also sweeps the wiki for secrets somebody has left in a page: a key, a
token, a password, a wallet recovery phrase. It says the file, the line and the
KIND of secret, and never the secret itself, or any part of it, on the screen,
in the JSON or in the report. It takes nothing out; that is the owner's to do.

The report holds the state of the setup and nothing from the wiki's pages: no
names, no page titles, and the home folder written as "~". Where a finding must
name a file to be useful on the screen (the privacy sweep does), the report
carries the same finding without the names.

--card prints the same findings as one screen for whoever is helping the owner:
whether the wiki is healthy, what is wrong worst first with the field-guide
number beside each, and what to do next. It is redacted exactly as the report
is, so it can be handed to somebody who is not to be shown the wiki. It is a
way of printing the findings and not a second opinion: see card_facts() for why
the card cannot call a wiki healthy while the findings say otherwise.
"""
from __future__ import annotations

import argparse
import datetime
import fcntl
import hashlib
import importlib.util
import json
import os
import plistlib
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import textwrap
import time
from pathlib import Path

HOME = Path.home()
CONFIG = HOME / ".config" / "moblee"
SETTINGS = HOME / ".claude" / "settings.json"
GUARD = HOME / ".claude" / "hooks" / "bash-guard.py"
SKILLS = HOME / ".claude" / "skills"
AGENTS = HOME / "Library" / "LaunchAgents"
PACK_HERE = Path(__file__).resolve().parent.parent

# ChatGPT's agent (Codex) keeps its own files: in CODEX_HOME when that is set,
# else ~/.codex, as the safety installer does (0.16.0; before, CODEX_HOME was
# not read here and a guard installed there was reported missing).
_CODEX_HOME = os.environ.get("CODEX_HOME", "").strip()


def _recorded_codex_dir():
    """The folder the safety installer noted in ~/.config/moblee/codex-home
    (written when it installed into a CODEX_HOME), or None."""
    try:
        line = (CONFIG / "codex-home").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return Path(line) if line and "\n" not in line and line.startswith("/") else None


CODEX_DIR = (Path(_CODEX_HOME).expanduser().absolute() if _CODEX_HOME
             else (_recorded_codex_dir() or HOME / ".codex"))
CODEX_SHOWN = "~/.codex" if CODEX_DIR == HOME / ".codex" else str(CODEX_DIR).replace(str(HOME), "~", 1)
CODEX_GUARD = CODEX_DIR / "hooks" / "bash-guard.py"
CODEX_HOOKS = CODEX_DIR / "hooks.json"
CODEX_CONFIG = CODEX_DIR / "config.toml"
CODEX_SKILLS = HOME / ".agents" / "skills"
CODEX_IN_APP = Path("/Applications/ChatGPT.app/Contents/Resources/codex")
CODEX_MATCHER = "Bash|apply_patch"
DOC_LIMIT_KEY = "project_doc_max_bytes"
DOC_LIMIT_DEFAULT = 32768  # what ChatGPT reads of an instruction file when the key is absent

# (v0.10.0) The end-of-reply save: the wiki's own copy of turn-end-commit.py,
# registered as the assistant's Stop hook, which is the hook that runs once a
# reply has finished. It keeps one record per conversation and one log line per
# run, in Moblee's own folder and not in either assistant's.
TURN_END_NAME = "turn-end-commit.py"
TURN_END_IN_VAULT = ("scripts", TURN_END_NAME)
TURN_END_EVENT = "Stop"
TURN_END_STATE = CONFIG / "state" / "turn-end-commit.json"
TURN_END_LOG = CONFIG / "logs" / "turn-end-commit.log"
# A git lock file older than this belongs to no running command: it was left
# behind by one that stopped partway, and nothing in git ever clears it. The
# same figure as INDEX_LOCK_STALE_SECONDS in scripts/turn-end-commit.py, so the
# save and the check-up cannot disagree about which locks are nobody's.
TURN_END_LOCK_STALE = 300
# (0.18.4) A save has no time limit. One running this long is worth a line.
SAVE_LONG_SECONDS = 3600
# Where the command-line Claude is, for the proof. `which` first, as with
# ChatGPT's agent; the two places below are where it really sits on a Mac, and
# the Moblee app runs this check-up from a window and not from a shell, so the
# PATH it hands over holds almost nothing.
CLAUDE_ELSEWHERE = (HOME / ".local" / "bin" / "claude",
                    Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude"))

# ----- Claude's own additions (v0.10.0) ---------------------------------------
# The band above the prompt is a mod: something Claude adds to its own screen.
# Moblee keeps its mods in the wiki, at scripts/claude-mods/, and registers them
# with Claude from there; the installer and the updater do that through
# scripts/claude-mods.sh. This is the reading half, and the two sentences below
# are word-for-word the ones in that file, so that the screen an owner read
# during the install and the check-up they read afterwards say the same thing.
MODS_IN_VAULT = ("scripts", "claude-mods")
MODS_MARKETPLACE = "moblee-mods"
MODS_PLUGIN = "cold-cache-warning@moblee-mods"
# Mods are a Claude Code feature and arrived in 2.1.287. An older Claude does
# not know the commands that install one and must not be asked to run them.
MODS_MIN_ENGINE = (2, 1, 287)
MODS_NO_ENGINE = ("The Claude on this Mac is older than the band above the prompt needs, so the band "
                  "was not installed; once Claude has updated itself, the next time Moblee updates your "
                  "wiki it adds the band, and nothing else is affected.")
MODS_CHATGPT = ("Moblee's band above the prompt is one of Claude's own additions, so there is nothing "
                "to install for a wiki used with ChatGPT alone.")
# Where the Claude app keeps its own engine: one folder per version, with a
# build folder inside it. It is there whether or not the command line was ever
# set up, and it is the copy that updates itself.
CLAUDE_APP_ENGINES = HOME / "Library" / "Application Support" / "Claude" / "claude-code"

OK, LOOK, PROBLEM = "OK", "LOOK", "PROBLEM"
# Not faults: things the check-up cannot verify from where it stands.
UNSEEN, UNSURE = "CANNOT SEE", "CANNOT TELL"

ASSISTANTS = ("claude", "chatgpt", "both")
ASSISTANT_NAMES = {"claude": "Claude", "chatgpt": "ChatGPT", "both": "Claude and ChatGPT"}

# The five steps only the owner can take, in the same words wherever Moblee prints them.
# The sentence before them was found on a real install: the Hooks page lists nothing until then.
TRUST_STEPS = ('First open your wiki folder in ChatGPT (File menu, Open Folder). Until a folder has been '
               'opened in ChatGPT, its Hooks page is empty and does not say why. '
               '1. Open the ChatGPT menu and choose Settings. 2. Choose Hooks, under the heading Coding. '
               '3. Open "User config". '
               '4. Press Trust beside each hook Moblee has entered: one ends bash-guard.py, which is '
               'the delete guard, and one ends turn-end-commit.py, which saves your wiki. '
               '5. Turn its switch on. If ChatGPT was open during this, quit it and open it again so that '
               'it reads the whole rules file.')
TRUST_PROVE = ("Then prove it: python3 scripts/moblee-doctor.py --prove-guard (run from the Moblee folder; "
               "in the Moblee app, open Settings and press Test the guard…). It uses a little of your ChatGPT allowance.")
# ChatGPT keeps its trust by the hook's entry in hooks.json, and takes no account of the guard
# file the entry runs (seen on a real update, 21 September 2026).
TRUST_AGAIN = ("ChatGPT keeps its trust while Moblee's entry in its hooks list stays the same, so an "
               "ordinary Moblee update does not need these steps again. If an update ever does need "
               "them, Moblee says so at the end of the update and ChatGPT will not remind you. After "
               "any update, prove the guard again.")
TRUST_CHECK = "To check, and to put it right if need be: " + TRUST_STEPS + " " + TRUST_AGAIN
TRUST_FIX = "To put it right: " + TRUST_STEPS + " " + TRUST_AGAIN


def tidy(text: str) -> str:
    """No account name in anything printed: the home folder becomes ~."""
    return str(text).replace("/private" + str(HOME), "~").replace(str(HOME), "~")


def run(cmd: list, timeout: int = 20) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)


# (v0.9.2) The vault's path before resolving. With Desktop & Documents sync
# turned on, ~/Desktop IS a link into Mobile Documents, so a resolved path no
# longer begins with ~/Desktop and the F29 check for that very folder was
# skipped on exactly the Macs that needed it. The installer, which tests the
# string the owner typed, got it right — so the check-up silently contradicted
# what the installer had told the same owner.
VAULT_AS_NAMED: Path | None = None


def find_vault(explicit: str | None) -> Path | None:
    global VAULT_AS_NAMED
    for cand in (explicit, os.environ.get("MOBLEE_VAULT")):
        if cand and (Path(cand).expanduser() / "wiki").is_dir():
            VAULT_AS_NAMED = Path(cand).expanduser()
            return VAULT_AS_NAMED.resolve()
    cfg = CONFIG / "vault-path"
    if cfg.exists():
        said = cfg.read_text()
        for line in (said.rstrip("\r\n"), said.strip()):   # (0.18.4) a folder's name can end in a space
            p = Path(line).expanduser()
            if (p / "wiki").is_dir():
                VAULT_AS_NAMED = p
                return p.resolve()
    here = Path.cwd().resolve()
    for d in (here, *here.parents):
        if (d / "wiki" / "Index.md").exists():
            VAULT_AS_NAMED = d
            return d
    return None


# Where macOS blocks a scheduled job, by every name the folder goes under. The
# iCloud forms matter because that is what ~/Desktop resolves to once Desktop &
# Documents sync is on, which is the case this check kept missing.
ICLOUD = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
PROTECTED_ROOTS = [("Desktop", Path.home() / "Desktop"), ("Documents", Path.home() / "Documents"),
                   ("Downloads", Path.home() / "Downloads"),
                   ("Desktop", ICLOUD / "Desktop"), ("Documents", ICLOUD / "Documents")]


def protected_folder(vault: Path) -> str | None:
    """The name of the protected folder this wiki sits in, by any of its paths."""
    for cand in (vault, VAULT_AS_NAMED):
        if cand is None:
            continue
        for name, root in PROTECTED_ROOTS:
            if str(cand) == str(root) or str(cand).startswith(str(root) + os.sep):
                return name
    return None


def find_pack() -> Path | None:
    cfg = CONFIG / "package-path"
    if cfg.exists():
        p = Path(cfg.read_text().strip()).expanduser()
        if (p / "scripts" / "install.sh").exists():
            return p
    if (PACK_HERE / "scripts" / "install.sh").exists():
        return PACK_HERE
    return None


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_assistant(explicit: str | None = None) -> str:
    """The assistant this wiki is used with: claude, chatgpt or both. Kept as
    one word in ~/.config/moblee/assistant; no file means claude."""
    if explicit:
        return explicit
    return choice_on_record() or "claude"


def choice_on_record() -> str | None:
    """The word in ~/.config/moblee/assistant, read as the installer and the
    updater read it: the first line, spaces dropped, and the word exactly as
    they write it. No file, or anything else in it, is no choice (None)."""
    try:
        text = (CONFIG / "assistant").read_text(errors="replace")
    except OSError:
        return None
    word = "".join(text.split("\n", 1)[0].split())
    return word if word in ASSISTANTS else None


def looks_made_for_chatgpt(vault: Path | None) -> bool:
    """A wiki made for ChatGPT alone, told from what is on the disk, as the
    updater tells it: AGENTS.md is the real rules file, and CLAUDE.md is either
    not there or is the link to it that 0.9 lays down. Where CLAUDE.md is a
    link, the wiki's VERSION must be 0.9 or later and Claude's permission
    rules must not be in it, so that an owner of Claude who made such a link
    by hand is never taken for an owner of ChatGPT."""
    if vault is None:
        return False
    claude_md, agents_md = vault / "CLAUDE.md", vault / "AGENTS.md"
    if not (agents_md.is_file() and not agents_md.is_symlink()):
        return False
    if not claude_md.exists() and not claude_md.is_symlink():
        return True
    try:
        if not (claude_md.is_symlink() and os.path.samefile(str(claude_md), str(agents_md))):
            return False
    except OSError:
        return False
    if (vault / ".claude" / "settings.local.json").is_file() or not (vault / "VERSION").is_file():
        return False
    try:
        version = (vault / "VERSION").read_text(errors="replace").strip()
    except OSError:
        return False
    return bool(version) and not re.match(r"0\.[0-8](\.|$)", version)


def wiki_version(vault: Path) -> str:
    """(After 0.17.1) The wiki's VERSION as a version number, "unknown" when
    there is none, or "unreadable": the file sits in the wiki, so its text is
    never passed on into the card or a report as it stands."""
    try:
        text = (vault / "VERSION").read_text(errors="replace")[:64].strip()
    except FileNotFoundError:
        return "unknown"
    except OSError:
        return "unreadable"
    return text if re.fullmatch(r"\d{1,3}(\.\d{1,4}){1,3}", text) else "unreadable"


def version_newer(a: str, b: str) -> bool:
    """True when version a is later than version b, both plain numbers."""
    try:
        ta, tb = [int(x) for x in a.split(".")], [int(x) for x in b.split(".")]
    except ValueError:
        return False
    n = max(len(ta), len(tb))
    return ta + [0] * (n - len(ta)) > tb + [0] * (n - len(tb))


def instruction_file(vault: Path) -> Path:
    """The wiki's instruction file: CLAUDE.md when it is a regular file, else
    AGENTS.md when that is one, else CLAUDE.md."""
    for name in ("CLAUDE.md", "AGENTS.md"):
        p = vault / name
        if p.is_file() and not p.is_symlink():
            return p
    return vault / "CLAUDE.md"


class Findings:
    def __init__(self) -> None:
        self.rows: list = []

    def add(self, level: str, text: str, guide: str | None = None, sendable: str | None = None,
            tag: str | None = None) -> None:
        # "sendable" is the same finding written for a report the owner may send
        # on, and is given only where the two must differ. The privacy sweep
        # names files, and a file's name is a page title, which the report
        # promises never to carry; so the sweep says it on the screen and says
        # it without the names in the report. The key is left off every other
        # row, so what a program reads is unchanged.
        # "tag" names the question a row answers, where something other than the
        # list of findings has to find that row again. The health card needs one
        # such row (see card_saving), and the key is left off every other row,
        # so what a program reads is unchanged.
        row = {"level": level, "text": tidy(text), "guide": guide}
        if sendable is not None:
            row["sendable"] = tidy(sendable)
        if tag is not None:
            row["tag"] = tag
        self.rows.append(row)


def vault_rules(vault: Path | None) -> tuple[list, list]:
    """The permission rules Moblee installs live in the wiki's own settings."""
    allow: list = []
    deny: list = []
    if vault is None:
        return allow, deny
    for name in ("settings.local.json", "settings.json"):
        p = vault / ".claude" / name
        if p.exists():
            try:
                data = json.loads(p.read_text())
                perms = data.get("permissions") if isinstance(data, dict) else None
                if isinstance(perms, dict):
                    a, d = perms.get("allow"), perms.get("deny")
                    allow += [r for r in a if isinstance(r, str)] if isinstance(a, list) else []
                    deny += [r for r in d if isinstance(r, str)] if isinstance(d, list) else []
            except (OSError, ValueError):
                pass
    return allow, deny


def vault_rules_unreadable(vault: Path | None) -> list:
    """(0.16.0) The wiki's own settings files that are there and do not load."""
    bad = []
    for name in ("settings.local.json", "settings.json") if vault is not None else ():
        p = vault / ".claude" / name
        if p.exists():
            try:
                if not isinstance(json.loads(p.read_text()), dict):
                    bad.append(name)
            except (OSError, ValueError):
                bad.append(name)
    return bad


# (0.16.0) What check_settings hands check_guard when Claude's settings file is
# there and cannot be read: whether the guard is entered in it cannot be told,
# which is not the same answer as "not entered".
SETTINGS_UNREADABLE = {"__unreadable__": True}


def check_settings(f: Findings, vault: Path | None) -> dict | None:
    if not SETTINGS.exists():
        f.add(PROBLEM, "Claude has no settings file, so the safety guard is not switched on.", "F02")
        return None
    try:
        data = json.loads(SETTINGS.read_text())
    except (OSError, ValueError) as exc:
        f.add(PROBLEM, f"Claude's settings file does not load ({exc}). Claude should not edit it; the owner restores a copy.", "F03")
        return SETTINGS_UNREADABLE
    if not isinstance(data, dict):
        f.add(PROBLEM, "Claude's settings file loads but is not a set of settings. Claude should not edit it; the owner restores a copy.", "F03")
        return SETTINGS_UNREADABLE
    f.add(OK, "Claude's settings file loads.")
    v_allow, v_deny = vault_rules(vault)
    perms = data.get("permissions") if isinstance(data, dict) else None
    perms = perms if isinstance(perms, dict) else {}
    allow = (perms.get("allow") if isinstance(perms.get("allow"), list) else []) + v_allow
    deny = (perms.get("deny") if isinstance(perms.get("deny"), list) else []) + v_deny
    # Moblee's starter rules number about fifty; a handful of the owner's own
    # rules does not mean the starter set is there.
    damaged = vault_rules_unreadable(vault)
    if len(v_allow) < 10 and damaged:
        # (0.16.0) a rules file that does not load says nothing either way
        f.add(UNSURE, f"The wiki's own settings file (.claude/{damaged[0]}) does not load, so whether Moblee's "
                      "permission rules are in it cannot be told. Claude should not edit it; the owner restores a copy "
                      "(Moblee keeps dated copies under ~/.config/moblee/backups/).", "F03")
    elif len(v_allow) < 10:
        f.add(PROBLEM, "Moblee's permission rules are not in the wiki's settings, so Claude will ask before almost everything.", "F01")
    else:
        f.add(OK, f"Permission rules are in place ({len(allow)} allowed, {len(deny)} refused).")
        # (0.12.0) The rules a build needs, and the builds' home as a folder
        # Claude may edit in. An owner on the older set meets a prompt for
        # every tool a build uses and for every file outside the wiki.
        if not any(r.startswith("Edit(~/Apps/") for r in v_allow):
            f.add(LOOK, "The permission rules are the set from before 0.12.0, so building something outside the wiki will ask before every file and every tool it needs.", "F55")
        else:
            f.add(OK, "Building outside the wiki is covered: Claude may edit in ~/Apps without asking. Installing, "
                      "sending anything off the Mac and reading a saved password still ask.")
    # (0.12.0) The working mode for this wiki, read as Claude reads it.
    mode = vault_mode(vault)
    if mode:
        f.add(OK, f"Claude's working mode for this wiki is set: {MODE_WORDS.get(mode, mode)}.")
    else:
        f.add(OK, "Claude's working mode for this wiki is not set in the wiki's settings; Claude's app decides it, and the mode switch beside the box where the owner types shows which (Manual asks before every edit; Accept edits asks for commands only).")
    # (0.12.0) Auto mode's exceptions for Moblee's own two writes, which live
    # only in Claude's own settings file. Without them an owner in Auto can
    # see the check-up's card refused ("denied by auto mode").
    auto_allow = data.get("autoMode", {}).get("allow", []) if isinstance(data.get("autoMode"), dict) else []
    if any("moblee-doctor" in str(r) for r in auto_allow) and any("turn-end-commit" in str(r) for r in auto_allow):
        f.add(OK, "Auto mode knows Moblee's own check-up and end-of-reply save.")
    else:
        f.add(LOOK, "Auto mode has not been told about Moblee's own check-up and end-of-reply save, so in Auto either can be refused with 'denied by auto mode'; the next Moblee update tells it, and field guide F56 has the line that does it now.", "F56")
    return data


MODE_WORDS = {
    "acceptEdits": "Accept edits (an edit in the wiki or in ~/Apps does not ask; a command asks unless a rule covers it)",
    "default": "Manual, called Default in some versions of the app (every edit and every command not covered by a rule asks)",
    "manual": "Manual, called Default in some versions of the app (every edit and every command not covered by a rule asks)",
    "plan": "Plan (Claude reads and proposes, changes nothing)",
    "auto": "Auto (a separate check reviews each action a rule has not settled)",
    "bypassPermissions": "Bypass (nothing asks; not what Moblee sets)",
    "dontAsk": "Don't ask (anything that would ask is refused)",
}


def vault_mode(vault: Path | None) -> str | None:
    """The working mode set in the wiki's own settings, if any."""
    if vault is None:
        return None
    for name in ("settings.local.json", "settings.json"):
        p = vault / ".claude" / name
        if p.exists():
            try:
                data = json.loads(p.read_text())
                perms = data.get("permissions") if isinstance(data, dict) else None
                mode = perms.get("defaultMode") if isinstance(perms, dict) else None
                if mode:
                    return str(mode)
            except (OSError, ValueError):
                pass
    return None


# (v0.10.0) Which guard is on this Mac, in the guard's own words. The hash
# comparison below answers one question — is this file Moblee's own copy — and
# the version answers the other: which guard is actually running here. An owner
# reading a check-up, or whoever is helping them over their shoulder, needs the
# second to be able to say what they have, and until now nothing printed it.
GUARD_VERSION_RE = re.compile(r"""^VERSION\s*=\s*["']([^"'\n]{1,24})["']""", re.M)


def guard_version(path: Path) -> str | None:
    """The version the guard at this path says it is, or None when it does not
    say: an older guard written before it said so, or a file that cannot be
    read. Taken from the guard's own VERSION line near the top, so a copy
    somebody has edited still says which guard it began as."""
    try:
        with open(path, "r", errors="replace") as fh:
            head = fh.read(16000)  # (0.16.0) the guard's VERSION line sat at byte 7990 of 8000
    except OSError:
        return None
    m = GUARD_VERSION_RE.search(head)
    if not m:
        return None
    return m.group(1).strip() or None


def add_guard_version(f: Findings, installed: Path, pack: Path | None, who: str) -> None:
    """One factual line saying which guard the named assistant runs, beside the
    line above saying whether it is Moblee's own copy. It is never a verdict:
    where the two versions disagree, the line above already carries the fault
    and the fix, so this one only says what it found. A guard that does not say
    its version degrades to CANNOT TELL rather than a guess."""
    mine = guard_version(installed)
    ours = guard_version(pack / "safety" / "bash-guard.py") if pack else None
    if mine and ours and mine != ours:
        f.add(OK, f"The delete guard {who} runs says it is {mine}; this Moblee's own copy says {ours}. "
                  "The line above is the one that says what to do about that.")
    elif mine and ours:
        f.add(OK, f"The delete guard {who} runs says it is {mine}, the same version as this Moblee's "
                  "own copy.")
    elif mine:
        f.add(OK, f"The delete guard {who} runs says it is {mine}. That is the guard's own word for "
                  "itself, and not a comparison with Moblee's copy.")
    else:
        f.add(UNSURE, f"Which version the delete guard {who} runs is cannot be told: the file does not "
                      "say, and every guard Moblee ships does. It may not be Moblee's guard at all, or "
                      "its first lines may not be readable from here. Whether it is Moblee's own copy "
                      "is the line above, and that is the one to rely on; Put back, in the Moblee app, puts "
                      "Moblee's own guard back, after which this line says the version.")


def check_guard(f: Findings, settings: dict | None, pack: Path | None) -> None:
    if not GUARD.exists():
        f.add(PROBLEM, "The delete guard is not installed.", "F02")
        return
    if settings is SETTINGS_UNREADABLE:
        f.add(UNSURE, "The delete guard is on the Mac, but Claude's settings file does not load, so whether it is "
                      "switched on cannot be told. Once the owner restores a copy of the settings file, the check-up "
                      "can say.", "F03")
        return
    registered = False
    if settings:
        hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
        pre = hooks.get("PreToolUse") if isinstance(hooks.get("PreToolUse"), list) else []
        for entry in pre:
            for h in (entry.get("hooks") or []) if isinstance(entry, dict) else []:
                if isinstance(h, dict) and "bash-guard.py" in str(h.get("command", "")):
                    registered = True
    if not registered:
        f.add(PROBLEM, "The delete guard is on the Mac but not switched on in Claude's settings.", "F02")
        return
    if pack and (pack / "safety" / "bash-guard.py").exists():
        if sha(GUARD) == sha(pack / "safety" / "bash-guard.py"):
            f.add(OK, "The delete guard is installed, switched on, and is this Moblee's own copy.")
        else:
            f.add(LOOK, "The delete guard is on, but it is not the same copy as this Moblee's (older, newer, or changed by the owner).", "F02")
    else:
        f.add(UNSEEN,
              "The delete guard is installed and switched on, but the Moblee folder could not be found, "
              "so it could not be compared with Moblee's own copy. That comparison is what shows the "
              "guard has not been swapped or edited, and it is the one the safety guide tells you to "
              "rely on. Run the check-up from the Moblee folder to make it.", "F31")
    add_guard_version(f, GUARD, pack, "Claude")


def check_vault(f: Findings, vault: Path | None, pack: Path | None) -> None:
    if vault is None:
        f.add(PROBLEM, "No wiki could be found (no vault-path record, and none above this folder). If the wiki's folder was moved, the record at ~/.config/moblee/vault-path still names the old place; the owner corrects it.", "F37")
        return
    f.add(OK, f"The wiki is at {vault}.")
    pv = (pack / "VERSION").read_text().strip() if pack and (pack / "VERSION").exists() else None
    if not (vault / ".git").exists():
        # (0.18.3) Where a copy of the history is kept outside the wiki, F77
        # (check_history) says so and how to bring it back, instead of this.
        if not history_copy_kept(vault):
            f.add(PROBLEM, "The wiki has no history (it is not under git), so nothing can be brought back.", "F04")
    else:
        code, out = run(["git", "-C", str(vault), "config", "core.hooksPath"])
        # (0.17.0) Moblee's runtime folder outside the wiki is where an update
        # now wires it; check_outside says whether it is still in the wiki.
        hooks_at = home_path(out.strip())
        outside = (hooks_at.startswith(str(runtime_root()) + os.sep)
                   and (Path(hooks_at) / "pre-commit").is_file())
        theirs = runtime_version(hooks_at)
        if hooks_at == "scripts/hooks" or outside:
            f.add(OK, "The commit gate is wired.")
        elif not in_git(vault):
            pass   # (0.18.4) git reads nothing here, this setting included: check_history (F77) says what is wrong
        elif theirs and pv and version_newer(theirs, pv):
            # (0.18.4) Another Mac took the wiki to a newer Moblee, whose own
            # folder is not on this one. git runs no gate at all, and says nothing.
            f.add(LOOK, "The commit gate, which checks each page before it is saved, is off on this Mac. Another Mac "
                        f"has moved the wiki to Moblee {theirs}, and this Mac still has {pv}. Nothing is lost and "
                        "your pages are still saved, but they are not checked first. To put it right, open Moblee "
                        "on this Mac, and in the Moblee menu at the top left of the screen choose Check for "
                        "Updates. When the new Moblee is open, press Check my wiki.", "F32",
                  sendable=f"The commit gate is off on this Mac until Moblee is updated to {theirs}.")
        elif theirs:
            f.add(LOOK, "The commit gate, which checks each page before it is saved, is off: the folder it runs from "
                        "is not on this Mac. Nothing is lost and your pages are still saved, but they are not "
                        "checked first. The next Moblee update puts it back.", "F32",
                  sendable="The commit gate is off; the next Moblee update puts it back.")
        else:
            f.add(LOOK, "The commit gate is not wired (an older install). The next update does it.", "F32")
        code, out = run(["git", "-C", str(vault), "status", "--porcelain"])
        changed = len([l for l in out.splitlines() if l.strip()]) if code == 0 else 0
        code, out = run(["git", "-C", str(vault), "log", "-1", "--format=%ct"])
        if code == 0 and out.strip().isdigit():
            days = (datetime.datetime.now() - datetime.datetime.fromtimestamp(int(out.strip()))).days
            level = LOOK if (changed and days > 7) else OK
            f.add(level, f"Last commit {things(days, 'day', 'days')} ago; "
                         f"{things(changed, 'file', 'files')} changed since.")
    vv = wiki_version(vault)
    if pv and vv != "unreadable" and version_newer(vv, pv):
        # (after 0.17.1) a wiki that says it is newer than this Mac's Moblee
        # is never updated by it, so it is a fault to look at, not a state
        f.add(PROBLEM, f"The wiki's VERSION file says Moblee {vv}, newer than the Moblee on this Mac ({pv}), "
                       "so this Mac's Moblee will not update it. If another Mac updated this wiki, get the same "
                       "Moblee here: open Moblee, and in the Moblee menu at the top left of the screen choose Check "
                       "for Updates. If not, something other than Moblee's updater changed that file: the wiki's "
                       "history shows when, and putting it back to the version it held lets the update run.",
              "F11", sendable=f"The wiki is on a newer Moblee ({vv}) than this Mac ({pv}). In the Moblee menu at "
                              "the top of the screen, choose Check for Updates.", tag=NEWER_WIKI_TAG)
    elif pv and vv != pv:
        f.add(LOOK, f"The wiki is on Moblee {vv}; the Moblee on this Mac is {pv}.", "F11")
    else:
        f.add(OK, f"The wiki is on Moblee {vv}.")
    synced = HOME / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    in_cloud = str(vault).startswith(str(HOME / "Library" / "Mobile Documents"))
    for name in ("Desktop", "Documents"):
        if (synced / name).exists() and str(vault).startswith(str(HOME / name)):
            in_cloud = True
    if in_cloud:
        f.add(LOOK, "The wiki sits inside a folder that iCloud syncs.", "F13")
    # (v0.9.1) A separate fault with the same folders and a different cause.
    # macOS protects Desktop, Documents and Downloads, and a scheduled job runs
    # without the permission a person's own Terminal has, so it fails with
    # "Operation not permitted" and nothing is shown. A nightly reminder of
    # this kind can fail unattended for days without anybody noticing, which is
    # why the check exists. This is true whether or not iCloud is syncing the
    # folder, so it is its own check.
    protected = protected_folder(vault)
    if protected:
        f.add(PROBLEM,
              f"The wiki is inside your {protected} folder, where macOS blocks scheduled jobs. "
              f"Anything Moblee runs on a schedule — the evening lesson, the weekly health check — "
              f"will fail silently there. Moving the wiki out of {protected} fixes it.",
              "F29")
    lint = vault / "outputs" / "lint"
    reports = sorted(lint.glob("*.md")) if lint.is_dir() else []
    if reports:
        age = (datetime.datetime.now() - datetime.datetime.fromtimestamp(reports[-1].stat().st_mtime)).days
        if age > 14:
            f.add(LOOK, f"The newest health-check report is {age} days old; the weekly check may have stopped.", "F05")
        else:
            f.add(OK, f"The newest health-check report is {things(age, 'day', 'days')} old.")
    req = vault / ".moblee" / "requests.json"
    if req.exists():
        try:
            waiting = [r for r in json.loads(req.read_text()).get("requests", []) if r.get("status") == "waiting"]
            if waiting:
                keys = ", ".join(str(r.get("key")) for r in waiting)
                # (v0.11.0) The names come first. The health card keeps only the
                # start of a line, and a real card came back from an owner with
                # this line cut just before the one word that mattered, so the
                # helper reading it could not tell which tile was waiting.
                f.add(LOOK, f"Waiting in the Moblee app: {keys}. "
                            f"{things(len(waiting)).capitalize()} agreed with your assistant, not yet added.", "F18")
        except (OSError, ValueError):
            f.add(LOOK, "The list of things waiting for the Moblee app does not load; Claude can rewrite it.", "F18")


HEAVY_FOLDERS = ("node_modules", ".venv", "venv", ".next", "dist", "build", "target", "Pods")
BAD_PORTS = {
    1, 7, 9, 11, 13, 15, 17, 19, 20, 21, 22, 23, 25, 37, 42, 43, 53, 69, 77, 79, 87, 95, 101, 102, 103, 104,
    109, 110, 111, 113, 115, 117, 119, 123, 135, 137, 139, 143, 161, 179, 389, 427, 465, 512, 513, 514, 515,
    526, 530, 531, 532, 540, 548, 554, 556, 563, 587, 601, 636, 989, 990, 993, 995, 1719, 1720, 1723, 2049,
    3659, 4045, 4190, 5060, 5061, 6000, 6566, 6665, 6666, 6667, 6668, 6669, 6697, 10080,
}


# (0.18.3) A job that has not run yet is not a fault until a time it was due
# has passed. The margin after that time is one of the job's own intervals, and
# never less than this many hours: a laptop asleep at the hour runs the job at
# the next wake, so a laptop shut overnight is not a stopped job.
JOB_GRACE_HOURS = 12


def _local_naive(when: datetime.datetime) -> datetime.datetime:
    """A time as this Mac's own clock reads it, without a zone, so that it can be
    set beside datetime.now()."""
    return when.astimezone().replace(tzinfo=None) if when.tzinfo is not None else when


def job_switched_on(name: str):
    """(0.18.3) Whether a thing's job is switched on on this Mac, and since when.

    Switching on (scripts/job-switch.py --on) puts com.moblee.<name>.plist in
    ~/Library/LaunchAgents; switching off renames it with ".off". So the copy in
    place is the answer to "is it on". The time comes from the pin the switch
    writes beside it (its "pinned_at", from 0.17.0), which the copy in place
    names; a copy from before the pin, or a pin that does not read, falls back
    to the copy's own modification time. Returns (installed plist as read, or
    None, switched-on time or None); (None, None) when it is not switched on."""
    installed = AGENTS / f"com.moblee.{name}.plist"
    try:
        if installed.is_symlink() or not installed.is_file():
            return None, None
        spec = plistlib.loads(installed.read_bytes())
    except Exception:  # noqa: BLE001 - a copy that does not read is still a copy in place
        spec = None
    if not isinstance(spec, dict):
        spec = None
    since = None
    args = (spec or {}).get("ProgramArguments") or []
    if (isinstance(args, list) and len(args) >= 4 and str(args[1]).endswith("/moblee-run.py")
            and args[2] == "--job"):
        try:
            pin_path = Path(str(args[3]))
            if pin_path.is_file() and not pin_path.is_symlink():
                pin = json.loads(pin_path.read_text(encoding="utf-8"))
                if isinstance(pin, dict) and pin.get("pinned_at"):
                    since = _local_naive(datetime.datetime.fromisoformat(str(pin["pinned_at"])))
        except (OSError, ValueError, TypeError, RecursionError):
            since = None
    if since is None:
        try:
            since = datetime.datetime.fromtimestamp(installed.stat().st_mtime)
        except OSError:
            since = None
    return spec if spec is not None else {}, since


def _next_calendar(spec, after: datetime.datetime):
    """The first time after `after` that one launchd calendar entry (or a list
    of them) falls due, read as the Mac's scheduler reads it: a key left out is
    any value, and Weekday 0 and 7 are both Sunday. None when nothing falls due
    within a year or the entry does not read."""
    entries = spec if isinstance(spec, list) else [spec]
    best = None
    for s in entries:
        if not isinstance(s, dict) or not all(isinstance(v, int) for v in s.values()):
            continue
        hours = [s["Hour"]] if "Hour" in s else list(range(24))
        minutes = [s["Minute"]] if "Minute" in s else list(range(60))
        for d in range(0, 367):
            day = after.date() + datetime.timedelta(days=d)
            if "Weekday" in s and (day.weekday() + 1) % 7 != s["Weekday"] % 7:
                continue
            if "Day" in s and day.day != s["Day"]:
                continue
            if "Month" in s and day.month != s["Month"]:
                continue
            hit = next((datetime.datetime.combine(day, datetime.time(h, m))
                        for h in hours for m in minutes
                        if 0 <= h < 24 and 0 <= m < 60
                        and datetime.datetime.combine(day, datetime.time(h, m)) > after), None)
            if hit is not None:
                best = hit if best is None or hit < best else best
                break
    return best


def job_first_due(spec: dict, job: dict, since: datetime.datetime):
    """(0.18.3) When a job switched on at `since` first falls due: from the copy
    in LaunchAgents, which is what the Mac's scheduler really runs, else from
    app.json's hour, minute and weekday as the build skill wrote them into it,
    else one interval (every_hours) after it was switched on."""
    cal = spec.get("StartCalendarInterval") if isinstance(spec, dict) else None
    if cal:
        return _next_calendar(cal, since)
    interval = spec.get("StartInterval") if isinstance(spec, dict) else None
    if isinstance(interval, int) and interval > 0:
        return since + datetime.timedelta(seconds=interval)
    if isinstance(job, dict) and isinstance(job.get("hour"), int):
        entry = {"Hour": job["hour"], "Minute": job.get("minute") if isinstance(job.get("minute"), int) else 0}
        if isinstance(job.get("weekday"), int):
            entry["Weekday"] = job["weekday"]
        return _next_calendar(entry, since)
    every = job.get("every_hours") if isinstance(job, dict) else None
    try:
        return since + datetime.timedelta(hours=float(every or 24))
    except (TypeError, ValueError):
        return since + datetime.timedelta(hours=24)


def plain_when(when: datetime.datetime, now: datetime.datetime) -> str:
    """`today at 09:30`, `tomorrow at 09:30`, `Saturday 09:30`, and with the date
    when it is further off than a week either way."""
    days = (when.date() - now.date()).days
    clock = when.strftime("%H:%M")
    if days == 0:
        return f"today at {clock}"
    if days == 1:
        return f"tomorrow at {clock}"
    if days == -1:
        return f"yesterday at {clock}"
    if -6 <= days <= 6:
        return f"{'last ' if days < 0 else ''}{when.strftime('%A')} {clock}"
    return f"{when.strftime('%A')} {when.day} {when.strftime('%B')} {clock}"


def job_not_run_yet(f: Findings, title: str, name: str, job, now: datetime.datetime | None = None) -> None:
    """(0.18.3) The finding for a job with no last-run record. Until 0.18.2 this
    was always LOOK, so a weekly job switched on the day before made the card
    say "This wiki needs attention" on a wiki with nothing wrong with it. Now it
    is a fault only once a time it was due has passed, with the margin above,
    and no run has been recorded."""
    now = now or datetime.datetime.now()
    spec, since = job_switched_on(name)
    if spec is None:
        # Not switched on: the owner's choice, said plainly, and not a fault.
        f.add(OK, f"{title}'s job is not switched on, so it has not run on this Mac. If it was meant to be "
                  f"switched on, the assistant can ask Moblee to show a Switch on tile (the README also has "
                  f"the two lines); if not, nothing is wrong.", "F53",
              sendable="One thing's scheduled job is not switched on, which may be the owner's choice.")
        return
    if since is None:
        f.add(LOOK, f"{title}'s job is switched on but has never run on this Mac, and when it was switched on "
                    f"cannot be read. A laptop asleep at the hour runs it at the next wake.", "F53",
              sendable="One thing's scheduled job is switched on and has never run on this Mac.")
        return
    first = job_first_due(spec, job if isinstance(job, dict) else {}, since)
    every = job.get("every_hours") if isinstance(job, dict) else None
    try:
        every_h = float(every or 24)
    except (TypeError, ValueError):
        every_h = 24.0
    grace = datetime.timedelta(hours=max(every_h, JOB_GRACE_HOURS))
    if first is None:
        f.add(LOOK, f"{title}'s job is switched on but has never run on this Mac, and when it is due cannot be "
                    f"read from its scheduler file.", "F53",
              sendable="One thing's scheduled job is switched on and has never run on this Mac.")
    elif now < first:
        f.add(OK, f"{title}'s job is switched on and has not run yet: first run {plain_when(first, now)}.",
              sendable="One thing's scheduled job is switched on and not yet due.")
    elif now < first + grace:
        f.add(OK, f"{title}'s job is switched on and was first due {plain_when(first, now)}. A laptop asleep "
                  f"at the hour runs it at the next wake.",
              sendable="One thing's scheduled job is switched on and has just fallen due.")
    else:
        f.add(LOOK, f"{title}'s job was switched on {since.strftime('%-d %B %Y')} and was first due "
                    f"{plain_when(first, now)}, but it has not run on this Mac. It may not be loaded, or the "
                    f"Mac may have been off since.", "F53",
              sendable="One thing's scheduled job is switched on but has not run since it was due.")


def check_apps(f: Findings, vault: Path | None) -> None:
    """(v0.11.0) The things built beside the wiki by the build skill: one folder
    each under apps/, with an app.json the skill's scaffold wrote. What is read
    is whether each one's record is whole, whether its job last ran and
    succeeded, whether its port is one a browser will open, whether an install
    folder has crept into the wiki, and whether a folder outside the wiki is
    still where the record says. Names of the things are the owner's, so the
    sendable wording carries counts and never names."""
    if vault is None:
        return
    apps = vault / "apps"
    if not apps.is_dir():
        return
    folders = sorted(p for p in apps.iterdir() if p.is_dir() and not p.name.startswith("."))
    if not folders:
        return
    names = []
    for app in folders:
        name = app.name
        manifest = app / "app.json"
        if not manifest.exists():
            f.add(LOOK, f"apps/{name}/ has no app.json, the small file that says what it is, so the check-up "
                        f"cannot tell. The assistant writes one from what is in the folder.", "F50",
                  sendable="One folder in apps/ has no app.json, the small file that says what it is.")
            continue
        try:
            m = json.loads(manifest.read_text())
        except (OSError, ValueError):
            f.add(LOOK, f"apps/{name}/app.json, the small file that says what it is, cannot be read. "
                        f"The assistant rewrites it from the page.", "F50",
                  sendable="One app.json in apps/ cannot be read; the assistant rewrites it.")
            continue
        title = str(m.get("title") or name)
        names.append(title)
        missing = []
        if not (app / "README.md").exists():
            missing.append("its README")
        page = m.get("page")
        if page and not (vault / page).exists():
            missing.append("its page in the wiki")
        if missing:
            f.add(LOOK, f"{title} (apps/{name}/) is missing {' and '.join(missing)}. The build skill's method "
                        f"records every build; the assistant can write what is missing from what is there.", "F50",
                  sendable=f"One thing in apps/ is missing {' and '.join(missing)}.")
        outside = m.get("outside")
        if outside:
            where = Path(str(outside)).expanduser()
            if not where.is_dir():
                f.add(LOOK, f"{title} is recorded as living outside the wiki at {tidy(str(where))}, and that folder "
                            f"is not there. It may have been moved; the assistant searches before concluding anything.", "F54",
                      sendable="One thing recorded as living outside the wiki is not at the folder its record names.")
        port = m.get("port")
        if isinstance(port, int) and port in BAD_PORTS:
            f.add(LOOK, f"{title} is set to port {port}, the number at the end of its address, which browsers "
                        f"refuse to open. The assistant changes it to a free one between 7400 and 7499 and "
                        f"tells you the new address.", "F52",
                  sendable="One thing in apps/ is set to a port browsers refuse to open.")
        heavy = [h for h in HEAVY_FOLDERS if (app / h).exists()]
        if heavy:
            f.add(LOOK, f"{title} has an install folder inside the wiki ({', '.join(heavy)}). Installs belong "
                        f"outside the wiki, at ~/Apps/{name}/, with a pointer here. Ask the assistant to move it "
                        f"out; nothing is deleted.", "F51",
                  sendable="One thing in apps/ has an install folder inside the wiki.")
        # (0.18.3) Built for the phone, a phone route chosen, and its own server
        # from before the phone key: it answers anything on that network.
        if m.get("reach") is True and (CONFIG / "reach.json").is_file() and (app / "server.py").is_file():
            try:
                keyless = "REACH_KEY_FILE" not in (app / "server.py").read_text(encoding="utf-8", errors="replace")
            except OSError:
                keyless = False
            if keyless:
                f.add(LOOK, f"{title} opens from your phone without a key: it was built before 0.18.3, so anything "
                            f"on the network your phone uses can open it and change what it keeps. Say \"give my "
                            f"phone things their key\" to the assistant.", "F78",
                      sendable="One thing built for the phone opens there without a key (built before 0.18.3).")
        job = m.get("job")
        if job:
            every = float(job.get("every_hours") or 24) if isinstance(job, dict) else 24.0
            last = app / "state" / "last-run.json"
            if not last.exists():
                job_not_run_yet(f, title, name, job)
            else:
                try:
                    run_ = json.loads(last.read_text())
                    finished = datetime.datetime.fromisoformat(str(run_.get("finished")))
                    age_h = (datetime.datetime.now() - finished).total_seconds() / 3600
                    if not run_.get("ok", False):
                        f.add(LOOK, f"{title}'s job failed when it last ran ({finished.strftime('%-d %B %Y')}): "
                                    f"{tidy(str(run_.get('message') or ''))[:160]}", "F53",
                              sendable="One thing's scheduled job failed when it last ran.")
                    elif age_h > 2 * every:
                        f.add(LOOK, f"{title}'s job last ran {things(int(age_h // 24), 'day', 'days')} ago and was "
                                    f"due every {things(int(every), 'hour', 'hours')}; it may have stopped.", "F53",
                              sendable="One thing's scheduled job is overdue and may have stopped.")
                    else:
                        f.add(OK, f"{title}'s job last ran {finished.strftime('%-d %B %Y')} and succeeded.",
                              sendable="One thing's scheduled job last ran on time and succeeded.")
                except (OSError, ValueError, TypeError):
                    f.add(LOOK, f"{title}'s last-run record cannot be read. The next run writes it afresh.", "F53",
                          sendable="One thing's last-run record cannot be read.")
    if names:
        f.add(OK, f"{things(len(names))} built beside the wiki, in apps/: {', '.join(names)}.",
              sendable=f"{things(len(names)).capitalize()} built beside the wiki, in apps/.")


# (0.12.0) A second copy of the wiki's history, and whether Time Machine has
# somewhere to copy to. The Saturday run makes one bundle a week under
# Moblee's own folder and never removes one; the owner is told when there are
# many, and which is the oldest.
BACKUPS_DIR = Path.home() / "Library" / "Application Support" / "Moblee" / "backups"


def tm_destination_count():
    """How many places Time Machine copies to, or None when that cannot be read."""
    try:
        r = subprocess.run(["tmutil", "destinationinfo"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        if "No destinations" in (r.stdout + r.stderr):
            return 0
        return None
    return sum(1 for line in r.stdout.splitlines() if line.strip().startswith("Name"))


def check_backup(f: Findings, vault: Path | None) -> None:
    weekly_on = (Path.home() / "Library" / "LaunchAgents" / "com.moblee.weekly-lint.plist").exists()
    bundles = sorted(BACKUPS_DIR.glob("*.bundle"), key=lambda p: p.stat().st_mtime) if BACKUPS_DIR.is_dir() else []
    if bundles:
        newest = bundles[-1]
        age = (datetime.datetime.now() - datetime.datetime.fromtimestamp(newest.stat().st_mtime)).days
        if age > 21:
            f.add(LOOK, f"The newest copy of the wiki's history outside the wiki is {age} days old ({newest.name}). "
                        f"The Saturday check makes one each week when it runs; if the Mac has been shut on Saturdays, "
                        f"it makes one at the next wake.", "F57",
                  sendable=f"The newest copy of the wiki's history is {age} days old.")
        else:
            many = f" There are {len(bundles)}; the oldest, {bundles[0].name}, may be removed by the owner's own hand." \
                if len(bundles) > 26 else ""
            f.add(OK, f"A copy of the wiki's history outside the wiki is {age} day(s) old ({newest.name}).{many}")
    elif vault is not None and history_copy_kept(vault):
        # (0.18.4) A copy is made after every save as well, and has a line of
        # its own (check_history). "No copy" beside it was untrue.
        if weekly_on:
            f.add(LOOK, "The second copy of the wiki's history, which the Saturday check makes each week, has not been "
                        "made yet; a laptop shut on Saturday makes it at the next wake. The copy Moblee makes after "
                        "every save is there meanwhile.", "F57",
                  sendable="The weekly second copy of the wiki's history has not been made yet.")
        else:
            f.add(OK, "The Weekly health check, once chosen, makes a second copy of the wiki's history each Saturday.")
    elif weekly_on:
        f.add(LOOK, "No copy of the wiki's history outside the wiki has been made yet; the Saturday check makes one "
                    "each week when it runs (a laptop shut on Saturday makes it at the next wake).", "F57",
              sendable="No copy of the wiki's history outside the wiki yet.")
    else:
        f.add(OK, "No copy of the wiki's history outside the wiki yet; the Weekly health check makes one each "
                  "Saturday once chosen.")
    tm = tm_destination_count()
    if tm is None:
        f.add(UNSEEN, "Whether Time Machine has somewhere to copy to could not be read from here.")
    elif tm == 0:
        f.add(LOOK, "Time Machine has nowhere to copy to, so this Mac's files, the wiki among them, exist only here. "
                    "A drive, or a private copy on GitHub through the GitHub item, is the other place.", "F58",
              sendable="Time Machine has nowhere to copy to.")
    else:
        f.add(OK, "Time Machine has somewhere to copy to.")


# (0.18.3) The copy of the wiki's history kept outside the wiki, in
# ~/Library/Application Support/Moblee/history/, refreshed after every save by
# scripts/history-copy.py. A copy more than this many days behind the wiki's
# last save is a LOOK, and a history wound back or begun again in the wiki is
# said for this many days after.
HISTORY_BEHIND_DAYS = 3
HISTORY_KEPT_DAYS = 30
# (0.18.4) What interrupted copies left is worth a line only at this size.
HISTORY_LEFTOVER_BYTES = 1_000_000_000
HISTORY_ROUTE = ("To bring it back, open the Moblee app and press Put back, or ask your assistant to "
                 "\"bring back my wiki's history\". No page is changed by it.")
_HISTORY_COPY = None


def history_copy_module():
    """scripts/history-copy.py beside this file, for its read-only status().
    None when it cannot be loaded, and F77 is then left out."""
    global _HISTORY_COPY
    if _HISTORY_COPY is None:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "moblee_history_copy_doctor", Path(__file__).resolve().parent / "history-copy.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _HISTORY_COPY = mod
        except Exception:
            return None
    return _HISTORY_COPY


def history_copy_kept(vault: Path) -> bool:
    """Whether a copy of this wiki's history, holding at least one save, is
    kept outside the wiki."""
    mod = history_copy_module()
    if mod is None:
        return False
    try:
        folder = mod.choose_copy(vault, None)
        return bool(folder and mod.refs_of(folder / "copy.git"))
    except Exception:
        return False


def age_words(epoch) -> str:
    try:
        secs = max(0, int(time.time()) - int(epoch))
    except (TypeError, ValueError):
        return "at an unknown time"
    if secs < 3600:
        return "within the last hour"
    if secs < 86400:
        return f"{things(secs // 3600, 'hour', 'hours')} ago"
    return f"{things(secs // 86400, 'day', 'days')} ago"


def check_history(f: Findings, vault: Path | None) -> None:
    """(0.18.3) F77: the copy of the wiki's history outside the wiki. OK when
    it is there and keeps up; LOOK when there is none or it has fallen behind,
    or when the wiki's history was wound back or begun again; PROBLEM, with the
    way back, when the wiki's own history is gone or damaged and a copy is
    there to bring it back from. Reads only; the copy's folder path is never
    printed, since it carries the wiki folder's name."""
    if vault is None:
        return
    mod = history_copy_module()
    if mod is None:
        return
    try:
        st = mod.status(vault)
    except Exception:
        f.add(UNSEEN, "Whether a copy of the wiki's history is kept outside the wiki could not be read from here.")
        return
    health = st.get("health")
    if health == "unknown":
        # git itself will not run, so nothing is known of the history: never
        # called damaged, and Put back is not offered for it.
        why = st.get("why")
        if why == "owner":
            f.add(PROBLEM, "git will not read the wiki's folder, because the folder belongs to another account "
                           "on this Mac, so nothing can be saved and whether the wiki's history is safe cannot be "
                           "told. Your pages are not touched by this. Do not move or delete the .git folder. Ask "
                           "your assistant to look at it.", "F77",
                  sendable="git will not read the wiki's folder (another account owns it).")
        else:
            f.add(PROBLEM, "git is not working on this Mac (this usually follows a macOS update, which takes away "
                           "its command line tools), so nothing can be saved and whether the wiki's history is "
                           "safe cannot be told. Your pages are not touched by this. To put it right: open "
                           "Terminal (in Applications, then Utilities), type xcode-select --install and press "
                           "Return, then press Install in the window that opens. When it has finished, run the "
                           "check-up again.", "F77",
                  sendable="git is not working on this Mac; its command line tools need installing again.")
        return
    if health != "healthy":
        if not st.get("exists"):
            if health == "damaged":
                f.add(PROBLEM, "The wiki's history (the hidden .git folder inside it) does not read properly, "
                               "and no copy of it is kept outside the wiki to bring it back from. Your pages are "
                               "not touched by this. Do not move or delete the .git folder. Ask your assistant "
                               "to look at it.", "F77")
            return
        what = {"missing": "is missing", "empty": "has been emptied (it holds no saves)",
                "damaged": "does not read properly"}.get(health, "cannot be read")
        f.add(PROBLEM, f"The wiki's history (the hidden .git folder inside it) {what}, but Moblee keeps a copy "
                       f"of it outside the wiki, brought up to date {age_words(st.get('copied_epoch'))}, holding "
                       f"{things(int(st.get('saves') or 0), 'save', 'saves')}. "
                       + ("The last try to bring the copy up to date did not work, so the newest saves may not be in it. "
                          if st.get("last_error") else "")   # (0.18.4)
                       + "Your pages are not touched by this. "
                       + HISTORY_ROUTE, "F77",
              sendable=f"The wiki's history {what}; a copy outside the wiki can bring it back.")
        return
    if st.get("index_unreadable"):
        # (0.18.4) The history is whole; it is only git's list of what to save
        # next that does not read, and nothing is brought from the copy.
        f.add(PROBLEM, "Nothing new can be saved in the wiki. A small file that saving works from is damaged, as "
                       "can happen when the power goes. Every page is safe on the disk, and so is every earlier "
                       "save. To put it right, say to your assistant: \"bring back my wiki's history\". It makes "
                       "that one file again and changes no page.", "F77",
              sendable="Nothing new can be saved in the wiki: one small file is damaged.")
    leftover = st.get("leftover_bytes") or 0
    if leftover >= HISTORY_LEFTOVER_BYTES:
        f.add(LOOK, "Copies of the wiki's history that were interrupted have left about "
                    f"{leftover / 1e9:.1f} GB of unfinished files on this Mac. The wiki and its history are not "
                    "affected. Moblee never deletes them: whether they go is for you to decide. Ask your "
                    "assistant to \"show me what the unfinished copies left\".", "F77",
              sendable=f"Interrupted copies of the wiki's history left about {leftover / 1e9:.1f} GB behind.")
    # (0.18.4) Why the last try did not work, in the copy's own words, which
    # name no page and no folder; a branch's name can appear.
    failed = str(st.get("last_error") or "").rstrip(". ")
    why = f" The last try did not work: {failed}." if failed else ""
    if "not enough free space" in failed:
        why += (" To see what is taking the room, open the Apple menu at the top left of the screen, choose System "
                "Settings, then General, then Storage.")
    if not st.get("exists"):
        f.add(LOOK, "No copy of the wiki's history is kept outside the wiki yet, so if its hidden .git folder were "
                    f"lost, every earlier version of every page would go with it.{why} Moblee makes one after every "
                    "save; the next save, or the next update, " + ("tries again." if failed else "makes the first."),
              "F77",
              sendable="No copy of the wiki's history is kept outside the wiki yet.")
        return
    if st.get("damaged"):
        f.add(LOOK, "The copy of the wiki's history kept outside the wiki does not read properly. The wiki's own "
                    "history is fine; the next save refreshes the copy. If \"Check my wiki\" still says this after that, ask "
                    "your assistant to look at it.", "F77",
              sendable="The copy of the wiki's history does not read properly.")
        return
    wiki_t, copy_t = st.get("wiki_tip_epoch"), st.get("tip_epoch")
    behind = 0
    if st.get("wiki_tip") and st.get("wiki_tip") != st.get("tip") and isinstance(wiki_t, int):
        behind = (wiki_t - copy_t) // 86400 if isinstance(copy_t, int) else HISTORY_BEHIND_DAYS + 1
    if behind > HISTORY_BEHIND_DAYS:
        f.add(LOOK, f"The copy of the wiki's history kept outside the wiki is {things(behind, 'day', 'days')} behind "
                    f"the wiki's last save; it was last brought up to date {age_words(st.get('copied_epoch'))}.{why} "
                    "The next save tries again. If \"Check my wiki\" still says this after that, ask your assistant "
                    "to \"bring the copy of my wiki's history up to date, and tell me what it says\".", "F77",
              sendable=f"The copy of the wiki's history is {things(behind, 'day', 'days')} behind.")
    elif failed:
        # (0.18.4) Said the same day. It used to wait until the copy was days
        # behind, and every save made meanwhile was in one place only.
        f.add(LOOK, f"The copy of the wiki's history kept outside the wiki was last brought up to date "
                    f"{age_words(st.get('copied_epoch'))}, and has missed what was saved since.{why} The next save "
                    "tries again.", "F77",
              sendable="The last try to copy the wiki's history did not work.")
    else:
        f.add(OK, f"A copy of the wiki's history is kept outside the wiki, brought up to date "
                  f"{age_words(st.get('copied_epoch'))}.")
    recent = []
    for k in st.get("kept") or []:
        try:
            when = datetime.datetime.fromisoformat(str(k.get("at")))
            if (datetime.datetime.now(when.tzinfo) - when).days <= HISTORY_KEPT_DAYS:
                recent.append(when)
        except (TypeError, ValueError, AttributeError):
            continue
    if recent:
        last = max(recent)
        f.add(LOOK, f"On {last.strftime('%-d %B %Y')} the wiki's history was wound back or begun again. The copy "
                    "outside the wiki kept the earlier history. If that was not meant, ask your assistant to "
                    "\"bring back my wiki's history\": the earlier history comes back as a branch of its own, "
                    "and nothing else is changed.", "F77",
              sendable="The wiki's history was wound back or begun again recently; the copy kept the earlier one.")


CLAUDE_JSON = HOME / ".claude.json"


def check_trust(f: Findings, vault: Path | None, assistant: str = "claude") -> None:
    """(0.12.0) Claude reads a folder's own allow rules only once the folder is
    trusted. Untrusted, they are ignored without a word in the app and Claude
    asks before almost everything: the friends' warnings. The installer, the
    updater and Put back mark the wiki's folder as the owner's own, and say so.
    (0.17.0) The finding also says which button to press if Claude asks, for
    an owner who meets the question in Terminal."""
    if not vault or assistant == "chatgpt":
        return
    try:
        data = json.loads(CLAUDE_JSON.read_text())
    except (OSError, ValueError):
        f.add(UNSEEN, "Whether Claude trusts the wiki's folder could not be read.")
        return
    projects = data.get("projects") if isinstance(data, dict) else None
    keys = {str(vault), os.path.realpath(str(vault))}
    trusted = isinstance(projects, dict) and any(
        isinstance(projects.get(k), dict) and projects[k].get("hasTrustDialogAccepted") is True for k in keys)
    if trusted:
        f.add(OK, "Claude trusts the wiki's folder, so the rules in it apply.")
    else:
        f.add(LOOK, "Claude has not been told that the wiki's folder is your own, so the rules that let routine work "
                    "run without asking are not read, and Claude asks before almost everything. The next Moblee update "
                    "tells it, and field guide F60 has the line that does it now. If Claude ever asks whether to trust the folder, choose "
                    "\"Yes, I trust this folder\".", "F60",
              sendable="Claude has not been told that the wiki's folder is the owner's own, so its rules are not read.")


RECALL_CACHE = None   # the tests point this at a folder; otherwise one folder per wiki


def recall_cache_dir(vault: Path | None) -> Path:
    if RECALL_CACHE is not None:
        return Path(RECALL_CACHE)
    key = hashlib.sha1(os.path.realpath(str(vault or "")).encode("utf-8")).hexdigest()[:12]
    return HOME / ".cache" / "moblee-recall" / key


def ollama_has_model(name: str = "nomic-embed-text"):
    """True, False, or None when the service is not answering."""
    try:
        import urllib.request
        with urllib.request.urlopen(os.environ.get("MOBLEE_OLLAMA", "http://127.0.0.1:11434") + "/api/tags", timeout=2) as r:
            models = json.loads(r.read()).get("models", [])
        return any(str(m.get("name", "")).split(":")[0] == name for m in models)
    except Exception:
        return None


def ollama_present() -> bool:
    """The app, the command, or a service already answering on this Mac."""
    if Path("/Applications/Ollama.app").is_dir() or shutil.which("ollama"):
        return True
    try:
        import urllib.request
        with urllib.request.urlopen(os.environ.get("MOBLEE_OLLAMA", "http://127.0.0.1:11434") + "/api/tags", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def check_recall(f: Findings, vault: Path | None) -> None:
    """(0.12.0) Memory search, when the owner has chosen it: the scripts in the
    wiki, the hook in Claude's settings, the model's program, and an index that
    is not stale. Not chosen is one OK line; chosen and lame is one F59."""
    scripts = (vault / "scripts" / "recall" / "recall.py") if vault else None
    hook_cmd = None
    try:
        data = json.loads(SETTINGS.read_text())
        hooks = data.get("hooks") if isinstance(data, dict) else None
        ups = hooks.get("UserPromptSubmit") if isinstance(hooks, dict) else None
        for g in ups or []:
            for h in (g.get("hooks") or []) if isinstance(g, dict) else []:
                if isinstance(h, dict) and "recall-inject.py" in str(h.get("command", "")):
                    hook_cmd = str(h.get("command"))
    except (OSError, ValueError):
        pass
    have_scripts = bool(scripts and scripts.exists())
    if not have_scripts and not hook_cmd:
        f.add(OK, "Memory search is not chosen (optional: the Memory search item in the Moblee app).")
        return
    if hook_cmd and not have_scripts:
        f.add(LOOK, "Claude has been told to use memory search, but the scripts it points at are not in this wiki, "
                    "so it never fires. Choosing the Memory search item again puts them back.", "F59",
              sendable="Memory search: Claude's link to it points at scripts that are not there.")
        return
    if have_scripts and not hook_cmd:
        f.add(LOOK, "Memory search's scripts are in the wiki but Claude has not been told to use them. "
                    "Choosing the Memory search item again registers it.", "F59",
              sendable="Memory search: Claude has not been told to use it.")
        return
    m = re.search(r"""python3 (?:"([^"]+)"|'([^']+)'|(\S+))""", hook_cmd or "")
    hook_path = (m.group(1) or m.group(2) or m.group(3)) if m else None
    if hook_path and not Path(hook_path).exists():
        f.add(LOOK, "Claude's link to memory search points at a place the wiki is no longer at, so it never fires. "
                    "Choosing the Memory search item again corrects it.", "F59",
              sendable="Memory search: Claude's link to it points at an old place of the wiki.")
        return
    if not ollama_present():
        f.add(LOOK, "Memory search is set up but the small model's program (Ollama) is not on this Mac, so the index "
                    "cannot be built or refreshed. Choosing the Memory search item again installs it.", "F59",
              sendable="Memory search: Ollama is not on this Mac.")
        return
    if ollama_has_model() is False:
        f.add(LOOK, "Memory search is set up but its small model has not been fetched, so the index cannot be built "
                    "or refreshed. Choosing the Memory search item again fetches it.", "F59",
              sendable="Memory search: the small model is not fetched.")
        return
    cache = recall_cache_dir(vault)
    meta = cache / "meta.json"
    if not meta.exists():
        f.add(LOOK, "Memory search is set up but its index has not been built yet, so questions get no leads. "
                    "Choosing the Memory search item again builds it.",
              "F59", sendable="Memory search: the index has not been built.")
        return
    age = (datetime.datetime.now() - datetime.datetime.fromtimestamp(meta.stat().st_mtime)).days
    if age > 14:
        f.add(LOOK, f"Memory search's index is {age} days old; it refreshes after each save and nightly, so the "
                    "refresh is failing. The usual cause is that Ollama is not open: open it once from Applications "
                    "and the next save refreshes it.",
              "F59", sendable=f"Memory search's index is {age} days old.")
        return
    try:
        info = json.loads(meta.read_text())
        n = info.get("count")
    except (OSError, ValueError):
        info, n = {}, None
    built_for = info.get("vault") if isinstance(info, dict) else None
    if vault and built_for and os.path.realpath(str(built_for)) != os.path.realpath(str(vault)):
        f.add(LOOK, "Memory search's index was built for a wiki at another place, so its leads point there. "
                    "Choosing the Memory search item again rebuilds it for this one.", "F59",
              sendable="Memory search: the index belongs to another place of the wiki.")
        return
    try:
        last = (cache / "rebuild.log").read_text(encoding="utf-8").strip().splitlines()[-1]
    except (OSError, IndexError):
        last = ""
    if "FAILED" in last:
        f.add(LOOK, "Memory search's last refresh failed, so its leads are from before it. The assistant can read "
                    "the reason; choosing the Memory search item again rebuilds it.", "F59",
              sendable="Memory search: the last refresh failed.")
        return
    f.add(OK, f"Memory search is on: {n} sections indexed, refreshed {age} day(s) ago." if n
          else f"Memory search is on, refreshed {age} day(s) ago.")


# (0.17.0) Dictation (Handy). The reading is scripts/dictation.py beside this
# file, the same one the checklist uses. The three names below are for the
# tests: where to look for Handy's settings and the app, and how to ask whether
# it runs. None means the owner's own Mac.
DICTATION_HOME = None
DICTATION_ROOTS = None
DICTATION_PGREP = "/usr/bin/pgrep"
_DICTATION = None


def dictation_module():
    global _DICTATION
    if _DICTATION is None:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "moblee_dictation_doctor", Path(__file__).resolve().parent / "dictation.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _DICTATION = mod
        except Exception:
            return None
    return _DICTATION


def dictation_signed(app: Path, requirement: str) -> bool | None:
    """Whether this copy of Handy is its maker's: codesign must prove the
    requirement (dictation.py's MAKER_REQUIREMENT, an Apple-issued certificate
    of the maker's team), and Gatekeeper must accept it. (0.18.0 review) Never
    read from `codesign -dv`'s lines, which a copy signed by anyone can fill
    with its own words. None when it cannot be told: codesign or Gatekeeper
    could not be asked, or answered neither yes nor no."""
    code, out = run(["/usr/bin/codesign", "--verify", "--strict", "-R", "=" + requirement, str(app)], 60)
    if code != 0:
        # codesign: 1, the signature does not hold; 3, it is not the maker's
        return False if code in (1, 3) and "timed out" not in out else None
    code, out = run(["/usr/sbin/spctl", "--assess", "--type", "execute", str(app)], 120)
    if code == 0:
        return True
    return False if code == 3 and "timed out" not in out else None     # 3: Gatekeeper refuses it


def check_dictation(f: Findings) -> None:
    """(0.17.0) Dictation, when Handy is on this Mac: signed by its maker,
    running, a speech model chosen, and its keys not wanted by another app
    that starts on the same ones. Not on the Mac is one OK line. Each fault
    is one F76, the first found."""
    d = dictation_module()
    if d is None:
        f.add(UNSURE, "Moblee could not load its own dictation check, so whether Handy works cannot be told.")
        return
    home = DICTATION_HOME or HOME
    r = d.reading(home, DICTATION_ROOTS, DICTATION_PGREP)
    app = r["app"]
    if app is None:
        f.add(OK, "Dictation is not added. It is optional: in the Moblee app, Add more, "
                  "then \"Talk instead of typing (Handy)\".")
        return
    requirement = (getattr(d, "MAKER_REQUIREMENT", None)
                   or 'anchor apple generic and certificate leaf[subject.OU] = "' + d.TEAM_ID + '"')
    signed = dictation_signed(app, requirement)
    if signed is None:
        f.add(UNSURE, "Handy is on this Mac; its signature could not be read, so who made this copy cannot be told.")
    elif not signed:
        f.add(LOOK, "Handy is on this Mac, but this copy is not signed by Handy's maker. Do not use it. "
                    "Ask Claude or whoever looks after your Moblee to look at it.", "F76",
              sendable="Dictation: the copy of Handy is not signed by its maker.")
        return
    if r["running"] is None:
        f.add(UNSURE, "Handy is installed; whether it is running could not be asked.")
        return
    if not r["running"]:
        f.add(LOOK, "Handy is installed but not running, so dictation does not work. Open Handy from "
                    "Applications.", "F76",
              sendable="Dictation: Handy is installed but not running.")
        return
    if r["settings_unreadable"]:
        f.add(UNSURE, "Handy is running; its settings could not be read, so whether a speech model is chosen "
                      "cannot be told.")
        return
    if not r["model"]:
        f.add(LOOK, "Handy is running but no speech model is chosen, so it cannot hear anything yet. Open Handy "
                    "and choose one.", "F76", sendable="Dictation: no speech model is chosen in Handy.")
        return
    if r["warnings"]:
        f.add(LOOK, "Handy works, but its keys may not reach it: " + " ".join(r["warnings"]), "F76",
              sendable="Dictation: another app starts on the same keys as Handy.")
        return
    f.add(OK, f"Dictation (Handy) is on: hold {r['said_keys']}, speak, and let go.")
    for note in r["notes"]:
        f.add(OK, note)


HUB_ID_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-")
HUB_TOKEN_WARN_DAYS = 31


def hub_norm(address: str) -> str:
    a = (address or "").strip().rstrip("/")
    a = (a[:-4] if a.endswith(".git") else a).lower()
    # (0.15.2) One repository on GitHub whether cloned over https or SSH, as the
    # setup's same_address reads it.
    for prefix in ("git@github.com:", "ssh://git@github.com/"):
        if a.startswith(prefix):
            return "https://github.com/" + a[len(prefix):]
    return a


def hub_frontmatter(path: Path) -> dict:
    """The simple key: value lines between the opening and closing ---. Values
    only; nothing of a note's text is ever read past its frontmatter."""
    out: dict = {}
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            if fh.readline().strip() != "---":
                return out
            for _ in range(40):
                line = fh.readline()
                if not line or line.strip() == "---":
                    break
                if ":" in line:
                    k, _, v = line.partition(":")
                    out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def hub_version_tuple(v: str):
    try:
        return tuple(int(p) for p in str(v).strip().split("."))
    except ValueError:
        return None


_HUB_SAFETY = None


def hub_safety_module():
    """(0.17.0) scripts/hub-safety.py beside this file, for its read-only
    questions: the Hub's rules against the ones accepted, the copy's own git
    identity, and the private-words check before every send. None when it
    cannot be loaded, and the three checks are then left out."""
    global _HUB_SAFETY
    if _HUB_SAFETY is None:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "moblee_hub_safety_doctor", Path(__file__).resolve().parent / "hub-safety.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _HUB_SAFETY = mod
        except Exception:
            return None
    return _HUB_SAFETY


def check_hub_safety(f: Findings, folder: Path) -> None:
    """(0.17.0) F68 the Hub's rules, F69 the copy's git identity, F70 the
    private-words check. Read-only: nothing is fetched, recorded or set here."""
    hs = hub_safety_module()
    if hs is None:
        return
    try:
        state, differ = hs.rules_state(folder)
    except Exception:
        state, differ = "match", []
    if state == "mismatch":
        f.add(LOOK, "The Hub's rules (" + ", ".join("hub/" + d for d in differ) + ") are not the ones you "
                    "accepted: a member has changed them, or they were brought in without your yes. Say 'check "
                    "the hub' to your assistant, which stops Hub work and shows you what changed; the new rules "
                    "count only once you say yes.", "F68")
    elif state == "none":
        f.add(LOOK, "There is no record of the Hub's rules you accept, so a member's change to them could not be "
                    "noticed. The next Moblee update records the rules as they are now, and so does choosing "
                    "the Hub item in the Moblee app again.",
              "F68")
    else:
        f.add(OK, "The Hub's rules are the ones you accepted.")
    try:
        name, email = hs.local_identity(folder)
    except Exception:
        name, email = "x", "x@users.noreply.github.com"
    if not name or not email:
        f.add(LOOK, "The hub folder has no git identity of its own, so what you send to the Hub goes out under "
                    "this Mac's own name and address, which is often a work address. The next Moblee update gives "
                    "it a private one, and so does choosing the Hub item in the Moblee app again. Saves already "
                    "sent are not changed.", "F69")
    elif not hs.is_private(email):
        f.add(LOOK, "The hub folder sends under an email address that is not a private one, so the group and "
                    "GitHub see it. The next Moblee update gives the folder a private address. Saves already sent "
                    "are not changed.",
              "F69")
    else:
        f.add(OK, "The hub folder sends under a private git identity of its own.")
    try:
        hook = hs.hook_state(folder)
        words = hs.word_list(hs.WORDS)
        old_words = hs.word_list(folder / "tools" / "private-words.txt")
    except Exception:
        return
    if hook != "ok":
        why = {"missing": "is not in place",
               "old": "is from an earlier Moblee",
               "foreign": "is blocked by a send check in the hub folder that is not Moblee's",
               "elsewhere": "cannot run, because git is told to look for the hub folder's checks somewhere else"}
        f.add(LOOK, "The check that stops your private words leaving in anything sent to the Hub "
                    f"{why.get(hook, 'is not in place')}. "
                    + ("The next Moblee update puts it in place." if hook in ("missing", "old")
                       else "Ask your assistant to look; nothing is changed by itself."), "F70")
    elif not words:
        f.add(LOOK, "No private words are listed" + (" outside the Hub" if old_words else "")
                    + ", so the check before every send to the Hub has nothing to look for. "
                    + ("The next Moblee update copies the Hub's old list. " if old_words else "")
                    + "Ask your assistant to add your surname, where you work and your clients' names to "
                      "~/.config/moblee/private-words.txt.", "F70")
    else:
        f.add(OK, f"Every send to the Hub is checked for your {len(words)} private "
                  f"word{'s' if len(words) != 1 else ''} first.")
        # (0.17.0) The owner's own Hub id is allowed only as the name on their
        # saves, so an id that is also a private word stops the notes they send.
        try:
            mid = hs.member(folder)[0]
        except Exception:
            mid = None
        if mid and mid.lower() in {w.lower() for w in words}:
            f.add(LOOK, f"Your Hub id, {mid}, is also one of your private words, so the check stops anything you "
                        "send that carries it, your own notes included. If it is there only as your Hub id, ask "
                        "your assistant to take it off the list.", "F70")


def check_hub(f: Findings, vault: Path | None, today=None) -> None:
    """(0.13.0) The Moblee Hub, when this wiki has a hub/ folder. Read-only: the
    clone's own files and refs are read, nothing is fetched, nothing is written,
    and no note's text is quoted. Counts only, never a name or a title."""
    if vault is None:
        return
    folder = vault / "hub"
    if not folder.exists():
        f.add(OK, "This wiki has not joined a Hub; the Hub item in the Moblee app joins one.")
        return
    # The address as configured. `git remote get-url` answers after any
    # url.insteadOf rule, which is not the address the Hub's manifest names.
    code, remote = run(["git", "-C", str(folder), "config", "--get", "remote.origin.url"])
    remote = remote.strip()
    if not (folder / ".git").exists() or code != 0 or not remote:
        f.add(LOOK, "The wiki has a hub folder that is not linked to GitHub (it was copied, not joined), so "
                    "nothing in it reaches the group or comes back. Choosing the Hub item in the Moblee app "
                    "says what to do with it; nothing in it is moved or deleted.", "F61")
        return
    try:
        manifest = json.loads((folder / "hub.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            manifest = None
    except (OSError, ValueError):
        manifest = None
    if manifest is None:
        f.add(LOOK, "The hub folder has no readable hub.json, so it is not a Hub this version of Moblee knows, "
                    "or it has not been brought up to date since the Hub gained one.", "F62")
        return
    # (0.17.0) The copy is no longer brought up to date unasked, so its own
    # hub.json can lag GitHub's: the newest one this Mac has fetched is the
    # word on where the Hub lives, and the copy's own when there is none.
    newest = None
    code, shown = run(["git", "-C", str(folder), "show", "@{u}:hub.json"])
    if code == 0:
        try:
            newest = json.loads(shown)
        except ValueError:
            newest = None
    newest_address = str(newest.get("address", "")) if isinstance(newest, dict) else ""
    if hub_norm(remote) != hub_norm(newest_address or str(manifest.get("address", ""))):
        f.add(LOOK, "The hub folder points somewhere other than the address its own hub.json gives, so the Hub "
                    "has moved or the folder is something else. If GitHub confirms the Hub has moved, choosing the Hub "
                    "item in the Moblee app points the folder at its new address; otherwise it is left as it is "
                    "for the Hub's keeper to say. Nothing in it is moved or deleted.", "F62")
        return
    name = manifest.get("name") if isinstance(manifest.get("name"), str) else "the Hub"
    version = manifest.get("version") if isinstance(manifest.get("version"), str) else None
    try:
        me = json.loads((folder / "app" / "state" / "me.json").read_text(encoding="utf-8")).get("id")
    except (OSError, ValueError, AttributeError):
        me = None
    if not (isinstance(me, str) and me and set(me) <= HUB_ID_CHARS):
        f.add(LOOK, f"The wiki is linked to {name} but this Mac has not joined it as a member. Choosing the Hub "
                    "item in the Moblee app finishes joining.", "F67")
        return
    f.add(OK, f"The wiki is in {name} as {me}" + (f"; the Hub's page is version {version}." if version else "."),
          tag="hub-version",
          sendable="The wiki is in a Hub" + (f"; its page is version {version}." if version else "."))

    # F68 to F70 (0.17.0): the Hub's rules, the copy's identity, the private words
    check_hub_safety(f, folder)

    # F63: something of the owner's committed but not on GitHub. (0.17.0) A
    # save sent while the copy was behind went on top of the group's under a
    # new id; it is the same change, so it is not counted as waiting.
    ahead = 0
    code, out = run(["git", "-C", str(folder), "rev-list", "--count", "--cherry-pick", "--right-only",
                     "--no-merges", "@{u}...HEAD"])
    if code == 0 and out.strip().isdigit():
        ahead = int(out.strip())
    code, _ = run(["git", "-C", str(folder), "cat-file", "-e", f"@{{u}}:members/{me}.json"])
    member_missing = code != 0
    if ahead:
        f.add(LOOK, f"{things(ahead, 'save', 'saves')} of yours in the Hub {'is' if ahead == 1 else 'are'} not on "
                    "GitHub yet, so the group cannot see what is in "
                    f"{'it' if ahead == 1 else 'them'}. Saying 'check the hub' to your assistant shows exactly what is waiting, and it "
                    "goes on your yes.", "F63")
    elif member_missing:
        f.add(LOOK, "Your member file in the Hub is not on GitHub yet, so the group cannot see that you have joined. "
                    "Choosing the Hub item in the Moblee app again sends it.", "F63")
    # (0.17.0) Also F63: bringing the group's saves in left a change of the
    # owner's unsettled, holding both versions in a file or set aside in git's
    # stash. Counts only, never a file's name.
    code, out = run(["git", "-C", str(folder), "diff", "-z", "--name-only", "--diff-filter=U"])
    clashed = len({p for p in out.split("\0") if p}) if code == 0 else 0
    code, out = run(["git", "-C", str(folder), "stash", "list", "--format=%gs"])
    set_aside = len([s for s in out.splitlines() if s.strip().endswith("autostash")]) if code == 0 else 0
    if clashed or set_aside:
        bits = []
        if clashed:
            bits.append(f"{things(clashed, 'file', 'files')} in the hub folder "
                        f"{'holds' if clashed == 1 else 'hold'} both your version and the group's")
        if set_aside:
            bits.append(f"{things(set_aside, 'change', 'changes')} of yours "
                        f"{'is' if set_aside == 1 else 'are'} set aside in git's stash")
        f.add(LOOK, "Bringing in the group's saves did not finish cleanly: " + " and ".join(bits) + ". Nothing is "
                    "lost. Say 'check the hub' to your assistant, which settles it with you before any other Hub "
                    "work.", "F63")

    # F64: notes for this member with no reply from them
    post = folder / "post"
    waiting = to_all = 0
    replies = {p.name for p in post.glob(f"*--reply-{me}-*.md")} if post.is_dir() else set()
    for note in (sorted(post.glob("*.md")) if post.is_dir() else []):
        if "--reply-" in note.name:
            continue
        fm = hub_frontmatter(note)
        if fm.get("type") != "Moblee hub note" or fm.get("kind") == "report" or fm.get("from") == me:
            continue
        if fm.get("to") not in (me, "all"):
            continue
        # A reply is named after the note's file, and the note's id is the same
        # name by the Hub's format; either answers it.
        keys = {note.stem, fm.get("id") or note.stem}
        if any(r.startswith(f"{k}--reply-{me}-") for k in keys for r in replies):
            continue
        if fm.get("to") == me:
            waiting += 1
        else:
            to_all += 1
    if waiting:
        f.add(LOOK, f"{things(waiting, 'note', 'notes')} in the Hub's post office {'is' if waiting == 1 else 'are'} "
                    f"for you and {'has' if waiting == 1 else 'have'} no reply from you yet. Say 'check the hub' "
                    "to your assistant; nothing is carried out without your yes.", "F64")
    if to_all:
        # Notes to everyone are the group talking; they never make the wiki unwell.
        f.add(OK, f"{things(to_all, 'note', 'notes')} to everyone in the Hub {'has' if to_all == 1 else 'have'} "
                  "no reply from you; 'check the hub' shows them.")

    # F65: a recipe taken has a newer version on the shelf
    try:
        taken = json.loads((folder / "members" / f"{me}.json").read_text(encoding="utf-8")).get("taken") or []
    except (OSError, ValueError, AttributeError):
        taken = []
    newer = 0
    for entry in taken if isinstance(taken, list) else []:
        if not isinstance(entry, str) or "@" not in entry:
            continue
        rid, _, had = entry.rpartition("@")
        try:
            shelf = json.loads((folder / "recipes" / rid / "recipe.json").read_text(encoding="utf-8")).get("version")
        except (OSError, ValueError, AttributeError):
            continue
        a, b = hub_version_tuple(shelf), hub_version_tuple(had)
        if a and b and a > b:
            newer += 1
    if newer:
        f.add(LOOK, f"{things(newer, 'recipe', 'recipes')} you took from the Hub {'has' if newer == 1 else 'have'} "
                    "a newer version on the shelf. Say 'check the hub' to your assistant to see what changed.", "F65")

    # F66: the door's token, for the keeper alone, a month before it runs out
    keeper = manifest.get("keeper")
    expires = manifest.get("door_token_expires")
    if me == keeper and isinstance(expires, str):
        try:
            when = datetime.date.fromisoformat(expires.strip()[:10])
        except ValueError:
            when = None
        day = today or datetime.date.today()
        if when is not None:
            left = (when - day).days
            if left < 0:
                f.add(LOOK, f"The token the Hub's door uses ran out on {when.strftime('%-d %B %Y')}, so nobody new "
                            "can be let in: an approved knock fails with an authentication error. Make a new one "
                            "and put it in the lobby's secrets; your assistant walks you through it.", "F66")
            elif left <= HUB_TOKEN_WARN_DAYS:
                f.add(LOOK, f"The token the Hub's door uses runs out on {when.strftime('%-d %B %Y')}, in "
                            f"{things(left, 'day', 'days')}. After that nobody new can be let in until you make "
                            "another; your assistant walks you through it.", "F66")
            else:
                f.add(OK, f"The Hub's door token runs out on {when.strftime('%-d %B %Y')}; a warning comes a month before.")
    elif me == keeper:
        f.add(OK, "You keep this Hub. Its hub.json gives no date for the door's token, so the check-up cannot "
                  "warn before it runs out; adding \"door_token_expires\" to hub.json lets it.")


# (0.17.0) The sidebar setup, the Hub recipe sidebar-sorter, puts a page in the
# wiki and a section in the rules file; its Front Desk chat is kept in Claude's
# own app, where nothing outside Claude can see it.
SIDEBAR_PAGE_NAME = "Sidebar Sorter.md"
SIDEBAR_SECTION = "## The sidebar"


def check_sidebar(f: Findings, vault: Path | None, assistant: str) -> None:
    """(0.17.0) The sidebar setup, when the owner has chosen it: its page and
    its rules-file section belong together. One without the other is F75.
    Not chosen is one OK line. Nothing for an owner on ChatGPT alone: it is
    for Claude's Code tab only. No page title is named, so the line can go
    into a report the owner sends on."""
    if assistant == "chatgpt" or vault is None:
        return
    page = (vault / "wiki" / SIDEBAR_PAGE_NAME).is_file()
    if not page:
        try:
            page = any(p.is_file() for p in (vault / "wiki").rglob(SIDEBAR_PAGE_NAME))
        except OSError:
            page = False
    try:
        rules = (vault / "CLAUDE.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        rules = ""
    section = any(line.strip() == SIDEBAR_SECTION for line in rules.splitlines())
    if not page and not section:
        f.add(OK, "The sidebar setup is not chosen. It is optional, for Claude's Code tab: in the Moblee app, "
                  "Add more, then \"A sidebar that sorts itself\".")
        return
    if page and section:
        f.add(OK, "The sidebar setup is in place: Claude Code chats file themselves in the owner's folders. "
                  "The Front Desk chat's pin can only be seen in Claude's own app.")
        return
    if section:
        f.add(LOOK, "The rules file tells every Claude Code chat to file itself in the folders on the sidebar "
                    "setup's page, but that page is not in the wiki, so chats have nowhere to go. In Claude's "
                    "Code tab, say \"set up my sidebar\" to put it back.", "F75")
        return
    f.add(LOOK, "The sidebar setup's page is in the wiki, but its section is not in the rules file, so chats no "
                "longer file themselves. In Claude's Code tab, say \"set up my sidebar\" to put it back.", "F75")


WEEKLY_LABEL = "com.moblee.weekly-lint"


def weekly_unfinished() -> str | None:
    """(0.18.4) The day of the newest Saturday check, when it did not finish;
    None when it did, or when nothing says. The Mac's scheduler forgets how a
    job ended when the job is set again, which every update does, so the check's
    own log is asked: its runner writes how each run ended there."""
    logs = sorted((CONFIG / "logs").glob("weekly-lint-????-??-??.log"))
    if not logs:
        return None
    try:
        lines = logs[-1].read_text(encoding="utf-8", errors="replace").splitlines()
        day = datetime.date.fromisoformat(logs[-1].stem[-10:])
    except (OSError, ValueError):
        return None
    for line in reversed(lines):
        words = line[17:]                 # after the day and the time
        if words.startswith(("done: ", "today's report already exists")):
            return None
        if words.startswith("FAILED: ") and not words.endswith("the check goes on"):
            return f"{day.day} {day:%B %Y}"
    return None


def check_jobs(f: Findings) -> None:
    plists = sorted(AGENTS.glob("com.moblee.*.plist")) if AGENTS.is_dir() else []
    if not plists:
        f.add(OK, "No Moblee scheduled jobs are set up (the weekly check and the lesson reminder are optional).")
        return
    code, listing = run(["launchctl", "list"])
    if code != 0:
        f.add(LOOK, f"{things(len(plists), 'Moblee scheduled job is', 'Moblee scheduled jobs are')} "
                    "set up, but the Mac would not say whether they are loaded.", "F05")
        return
    for p in plists:
        try:
            label = plistlib.loads(p.read_bytes()).get("Label", p.stem)
        except Exception:
            label = p.stem
        line = next((l for l in listing.splitlines() if l.strip().endswith(label)), None)
        if line is None:
            f.add(LOOK, f"The scheduled job {label} is set up but not loaded.", "F05")
            continue
        parts = line.split()
        status = parts[1] if len(parts) >= 3 else "0"
        if status not in ("0", "-"):
            f.add(LOOK, f"The scheduled job {label} ended with an error last time (code {status}).", "F05")
        elif label == WEEKLY_LABEL and (day := weekly_unfinished()):
            f.add(LOOK, f"The Saturday check did not finish the last time it ran, on {day}. Ask your assistant "
                        "why: it can read the job's log.", "F05")
        else:
            f.add(OK, f"The scheduled job {label} is loaded.")


def moblee_apps() -> list:
    """Every copy of the Moblee app in either Applications folder, at the three
    depths the app itself allows (it makes no offer to move out of, say,
    /Applications/Utilities). The paths are kept, so the check-up can say which
    copy it found rather than only that it found one."""
    found: list = []
    for place in (Path("/Applications"), HOME / "Applications"):
        if not place.is_dir():
            continue
        for pattern in ("Moblee.app", "*/Moblee.app", "*/*/Moblee.app"):
            for app in sorted(place.glob(pattern)):
                if app.is_dir() and app not in found:
                    found.append(app)
    return found


def app_version(app: Path) -> str:
    """The version and build written inside an app, from its own Info.plist."""
    try:
        data = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    except (OSError, ValueError, plistlib.InvalidFileException):
        return "version unknown"
    if not isinstance(data, dict):
        return "version unknown"
    version = str(data.get("CFBundleShortVersionString") or "").strip()
    build = str(data.get("CFBundleVersion") or "").strip()
    if not version:
        return "version unknown"
    if build and build != version:
        return f"version {version} (build {build})"
    return f"version {version}"


# (v0.9.4) Three families of folder that Moblee makes and, by design, never
# removes: a folder for every version of the pack ever settled, a dated folder
# for every file an install, an update or a repair replaced, and a scratch wiki
# for every guard proof. Never deleting them is right — they are what an owner
# is told to restore from — but nothing had ever told the owner they were there,
# or how much room they were taking, so they grew unseen. This says so. It reads
# and counts; it removes nothing, and it never offers to.
LEFTOVER_MAX_FILES = 200_000


def folder_size(path: Path) -> tuple[int, bool]:
    """How many bytes a folder holds, counted without following links, and
    whether the count is the whole of it.

    (v0.9.4) The walk stops after LEFTOVER_MAX_FILES files so that a check-up
    never hangs on a folder nobody expected to be enormous. It used to return
    the part-total on its own, and the owner was then shown that figure as the
    size of the folder, which is simply not true and is always an understatement.
    The second value says whether the walk finished, so the line can say "at
    least" when it did not."""
    total = seen = 0
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        for name in filenames:
            seen += 1
            if seen > LEFTOVER_MAX_FILES:
                return total, False
            try:
                total += (Path(dirpath) / name).lstat().st_size
            except OSError:
                pass
    return total, True


def in_room(nbytes: int) -> str:
    """A size an owner can picture, in the units a Mac shows."""
    if nbytes >= 1_000_000_000:
        return f"{nbytes / 1_000_000_000:.1f} GB"
    if nbytes >= 1_000_000:
        return f"{nbytes / 1_000_000:.0f} MB"
    return f"{max(nbytes // 1000, 1)} KB"


def check_leftovers(f: Findings, pack: Path | None) -> None:
    """The old pack folders, the backup folders and the scratch wikis Moblee
    keeps for ever. Nothing is wrong with them; the owner is simply told they
    are there and may clear them by hand."""
    live = None
    if pack is not None:
        try:
            live = pack.resolve()
        except OSError:
            live = pack
    groups = []
    support = HOME / "Library" / "Application Support" / "Moblee"
    packs = []
    if support.is_dir():
        for p in sorted(support.glob("pack-*")):
            if not p.is_dir():
                continue
            try:
                # The pack the record points at is the one in use: removing that
                # one would break the install, so it is left out of the count.
                if live is not None and p.resolve() == live:
                    continue
            except OSError:
                pass
            packs.append(p)
    groups.append(("old pack folder, one for each version of Moblee ever installed",
                   "old pack folders, one for each version of Moblee ever installed",
                   packs, tidy(support)))
    for name, one, many in (
            ("backups", "backup folder, holding files an install, an update or a repair replaced",
             "backup folders, holding files an install, an update or a repair replaced"),
            ("prove-guard", "scratch wiki folder left by a guard proof",
             "scratch wiki folders left by guard proofs"),
            # (v0.10.0) The end-of-reply save's proof leaves one of these every
            # time it is run, as the guard's does, and this is the one place
            # that tells an owner they are there. A folder nothing counts is a
            # folder nobody clears out.
            ("prove-saving", "scratch wiki folder left by an end-of-reply save proof",
             "scratch wiki folders left by end-of-reply save proofs")):
        here = CONFIG / name
        dated = sorted(p for p in here.iterdir() if p.is_dir()) if here.is_dir() else []
        groups.append((one, many, dated, tidy(here)))
    kept = [g for g in groups if g[2]]
    if not kept:
        return
    total = 0
    parts = []
    all_counted = True
    for one, many, dirs, where in kept:
        size, whole = 0, True
        for d in dirs:
            bytes_here, finished = folder_size(d)
            size += bytes_here
            whole = whole and finished
        total += size
        all_counted = all_counted and whole
        # "At least" where the walk was cut short: the figure is then a floor and
        # not a measurement, and an owner deciding what to clear out should be
        # told which of the two they are reading.
        parts.append(f"{things(len(dirs), one, many)} in {where}, "
                     f"{'at least' if not whole else 'about'} {in_room(size)}")
    # Said only when there are pack folders to say it about, and only when the
    # copy in use was really found: with no record of it, every pack folder is
    # counted, the one in use among them, and the owner must be told that rather
    # than promised otherwise.
    note = ""
    if packs:
        note = (" The copy of Moblee in use is not among them."
                if live is not None else
                " Which one is in use could not be worked out from here, so they are all counted; "
                "leave the newest of them alone.")
    in_all = (f"That is about {in_room(total)} in all." if all_counted else
              f"That is at least {in_room(total)} in all: one of those folders holds more than "
              f"{LEFTOVER_MAX_FILES:,} files, so the count was stopped there and the real figure is "
              "larger.")
    f.add(OK, "Moblee keeps what it replaces and never removes it: "
              + "; ".join(parts) + f". {in_all} Nothing is wrong "
              "and nothing needs doing. Moblee never removes these; you may remove them by hand "
              "if you want the room back, oldest first." + note)


def check_mac(f: Findings, assistant: str = "claude") -> None:
    free_gb = shutil.disk_usage(str(HOME)).free / 1e9
    if free_gb < 5:
        f.add(PROBLEM, f"The Mac has {free_gb:.1f} GB free.", "F12")
    else:
        f.add(OK, f"The Mac has {free_gb:.0f} GB free.")
    code, _ = run(["xcode-select", "-p"])
    if code != 0:
        f.add(PROBLEM, "Apple's developer tools are not installed (no git).", "F17")
    code, out = run(["sw_vers", "-productVersion"])
    f.add(OK, f"macOS {out.strip()}, Python {sys.version.split()[0]}, chip {os.uname().machine}.")
    apps = []
    if assistant in ("claude", "both"):
        apps.append(("Claude.app", "Claude's app", "fine if Claude Code is used from Terminal", "F39"))
    if assistant in ("chatgpt", "both"):
        apps.append(("ChatGPT.app", "ChatGPT's app", "fine if ChatGPT's agent is used from Terminal", "F39"))
    apps.append(("Obsidian.app", "Obsidian", "the wiki works without it; it is the reading window", "F16"))
    for app, name, note, guide in apps:
        if (Path("/Applications") / app).exists() or (HOME / "Applications" / app).exists():
            f.add(OK, f"{name} is installed.")
        else:
            f.add(LOOK, f"{name} was not found in Applications ({note}).", guide)
    # An owner who installed with the Moblee app needs to be able to find it
    # again: everything added later is added there. Left in Downloads it is run
    # from a temporary copy, cannot be found by name, and goes when Downloads
    # is tidied. Downloads itself is never looked into (the Mac would ask the
    # owner for permission); only the two places the app should be.
    pack = find_pack()
    if pack and "Application Support/Moblee" in str(pack):
        # (v0.9.4) Which copy, and which version. The old line said only that a
        # copy was somewhere in Applications and threw the path away, so an
        # owner with two copies — which happens, because a move leaves the older
        # one in the Bin under a name that can be seen — could not tell them
        # apart, and could not tell which one the line was about.
        copies = moblee_apps()
        if copies:
            said = "; ".join(f"{tidy(p)}, {app_version(p)}" for p in copies)
            f.add(OK, ("The Moblee app is in Applications: " + said + "."
                       if len(copies) == 1 else
                       f"There are {len(copies)} copies of the Moblee app in Applications: " + said
                       + ". More than one is not a fault; the version beside each says which is which."))
        else:
            f.add(LOOK, "The Moblee app is not in Applications, so it may be hard to find again.", "F24")


MAC_PYTHON = "/usr/bin/python3"
# Opens a secure connection to GitHub and closes it. Nothing is asked for and
# nothing is sent but what any secure connection starts with.
CERT_TEST = """
import socket, ssl, sys
try:
    s = socket.create_connection(("github.com", 443), 5)
    ssl.create_default_context().wrap_socket(s, server_hostname="github.com").close()
    said = "good"
except ssl.SSLCertVerificationError:
    said = "refused"
except Exception:
    said = "unknown"
print("certificates", said, "%d.%d" % sys.version_info[:2], sys.base_prefix)
"""


def assistant_python() -> str | None:
    """The python3 an assistant's commands reach: the one on this check-up's own
    PATH when an assistant runs it, else (run from the Moblee app, whose PATH is
    the Mac's own folders only) the one a new Terminal window would find."""
    found = shutil.which("python3")
    if found and found != MAC_PYTHON:
        return found
    _code, out = run(["/bin/zsh", "-lc", "command -v python3"], timeout=10)
    lines = [x.strip() for x in out.splitlines() if x.strip().startswith("/")]
    return lines[-1] if lines and os.access(lines[-1], os.X_OK) else found


def certificates(python: str) -> tuple:
    """("good", "refused" or "unknown"; its version; where it is installed)."""
    try:
        p = subprocess.run([python, "-c", CERT_TEST], cwd="/usr", stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=15)
        word, said, version, prefix = p.stdout.strip().split(" ", 3)
    except (OSError, ValueError, subprocess.SubprocessError):
        return "unknown", "", ""
    return (said, version, prefix) if word == "certificates" else ("unknown", "", "")


def check_python(f: Findings) -> None:
    """(0.18.4) Python from python.org trusts no website until a step of its own
    is run, so anything it fetches fails (CERTIFICATE_VERIFY_FAILED). Said only
    when that Python refuses GitHub and the Mac's own accepts it at the same
    moment: a Mac that is offline, or a network that puts its own page in the
    way, says nothing."""
    try:
        import pwd
        if not os.path.samefile(pwd.getpwuid(os.getuid()).pw_dir, str(HOME)):
            return   # a practice home: its shell is not the owner's
    except (ImportError, KeyError, OSError):
        return
    python = assistant_python()
    if not python or os.path.realpath(python) == MAC_PYTHON:
        return
    said, version, prefix = certificates(python)
    if said != "refused" or certificates(MAC_PYTHON)[0] != "good":
        return
    fix = (f"Open Finder, choose Applications in the list on the left, open the folder called Python {version}, and "
           "double-click Install Certificates.command. If \"Check my wiki\" still says this afterwards, say to your "
           "assistant: \"read me field guide F79, and follow it\"."
           if prefix.startswith("/Library/Frameworks/Python.framework/") else
           "Say to your assistant: \"read me field guide F79, and follow it\".")
    f.add(LOOK, f"Python, the program that runs the things your assistant builds (version {version} on this Mac), does "
                f"not trust any website yet, so those things cannot fetch from the web. {fix}", "F79",
          sendable="Things your assistant builds cannot fetch from the web yet.")


def check_skills(f: Findings, pack: Path | None, where: Path = SKILLS, who: str = "") -> None:
    """Claude's skills by default; ChatGPT's when given its folder and name."""
    tag = f" for {who}" if who else ""
    have = {p.name for p in where.iterdir() if p.is_dir()} if where.is_dir() else set()
    if pack and (pack / "skills").is_dir():
        core = {p.name for p in (pack / "skills").iterdir() if p.is_dir()}
        missing = sorted(core - have)
        # A folder of the right name is not enough: it has to be Moblee's skill.
        different = sorted(n for n in core & have
                           if not (where / n / "SKILL.md").is_file()
                           or sha(where / n / "SKILL.md") != sha(pack / "skills" / n / "SKILL.md"))
        if missing:
            f.add(PROBLEM if "companion" in missing else LOOK,
                  f"Core skills not installed{tag}: " + ", ".join(missing) + ".", "F23")
        if different:
            f.add(PROBLEM if "companion" in different else LOOK,
                  f"These skills are installed{tag} under Moblee's names but are not this Moblee's copies "
                  "(an older version, or something of the owner's own): " + ", ".join(different) + ".", "F23")
        if not missing and not different:
            f.add(OK, f"All {len(core)} core skills are installed{tag}, and each is this Moblee's copy.")
    elif have:
        f.add(UNSEEN,
              f"{things(len(have), 'skill folder is', 'skill folders are')} installed{tag}, but the "
              "Moblee folder could not be found, "
              "so whether they are Moblee's own copies, and whether any are missing, could not be checked. "
              "Run the check-up from the Moblee folder.", "F31")
    if not who and "get-started" in have and "companion" in have:
        f.add(LOOK, "An old get-started skill sits beside the companion.", "F19")


def check_codex_guard(f: Findings, pack: Path | None) -> bool:
    """ChatGPT's copy of the delete guard and its entry in ChatGPT's hooks
    file. True when both are in place, which is all the files can show."""
    if not CODEX_GUARD.exists():
        f.add(PROBLEM, "The delete guard is not installed for ChatGPT.", "F02")
        return False
    if not CODEX_HOOKS.exists():
        f.add(PROBLEM, f"ChatGPT has no hooks file ({CODEX_SHOWN}/hooks.json), so the delete guard is not switched on there.", "F02")
        return False
    try:
        data = json.loads(CODEX_HOOKS.read_text())
    except (OSError, ValueError) as exc:
        # (0.16.0) A file that does not load says nothing either way: the guard
        # may well be entered in it. "Not switched on" was a guess.
        f.add(UNSURE, f"ChatGPT's hooks file ({CODEX_SHOWN}/hooks.json) does not load ({exc}), so whether the delete "
                      "guard is switched on there cannot be told. ChatGPT should not edit it; the owner restores a copy "
                      "(Moblee keeps dated copies under ~/.config/moblee/backups/).", "F02")
        return False
    hooks = data.get("hooks") if isinstance(data, dict) else None
    entries = hooks.get("PreToolUse") if isinstance(hooks, dict) else None
    full = shell_only = False
    # the installer's own marks: the full path, and the "$HOME/.codex/…" spelling when it is the usual folder
    marks = [str(CODEX_GUARD)] + ([".codex/hooks/bash-guard.py"] if CODEX_DIR == HOME / ".codex" else [])
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        names_guard = any(isinstance(h, dict) and any(m in str(h.get("command", "")) for m in marks)
                          for h in entry.get("hooks", []) or [])
        if names_guard and entry.get("matcher") == CODEX_MATCHER:
            full = True
        elif names_guard:
            shell_only = True
    if not full:
        if shell_only:
            f.add(PROBLEM, "The delete guard is entered in ChatGPT's hooks file, but not for both of the ways ChatGPT "
                           "can delete (a shell command and its file-editing tool). The next update adds the full entry.", "F02")
        else:
            f.add(PROBLEM, "The delete guard is on the Mac for ChatGPT but not entered in ChatGPT's hooks file.", "F02")
        return False
    if pack and (pack / "safety" / "bash-guard.py").exists():
        if sha(CODEX_GUARD) == sha(pack / "safety" / "bash-guard.py"):
            f.add(OK, "The delete guard is installed for ChatGPT, entered in its hooks file, and is this Moblee's own copy.")
        else:
            f.add(LOOK, "The delete guard is entered in ChatGPT's hooks file, but it is not the same copy as this "
                        "Moblee's (older, newer, or changed by the owner).", "F02")
    else:
        f.add(UNSEEN,
              "The delete guard is installed for ChatGPT and entered in its hooks file, but the Moblee "
              "folder could not be found, so it could not be compared with Moblee's own copy. Run the "
              "check-up from the Moblee folder to make that comparison.", "F31")
    add_guard_version(f, CODEX_GUARD, pack, "ChatGPT")
    return True


def read_doc_limit() -> tuple[bool, int | None]:
    """(present, value) for the top-level project_doc_max_bytes key in
    ChatGPT's config file. Top-level keys sit above the first [table] line."""
    try:
        text = CODEX_CONFIG.read_text(errors="replace")
    except OSError:
        return False, None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("["):
            break
        m = re.match(re.escape(DOC_LIMIT_KEY) + r"\s*=\s*([^#]*)", s)
        if m:
            try:
                return True, int(m.group(1).strip().replace("_", ""), 0)
            except ValueError:
                return True, None
    return False, None


def check_codex_limit(f: Findings) -> tuple[int, bool]:
    """How much of an instruction file ChatGPT reads, and whether Moblee's
    setting that lifts the limit is there."""
    present, value = read_doc_limit()
    if not present:
        f.add(LOOK, f"The setting that lets ChatGPT read a long instruction file ({DOC_LIMIT_KEY}) is not in "
                    f"{CODEX_SHOWN}/config.toml, so ChatGPT reads the first {DOC_LIMIT_DEFAULT:,} bytes only. "
                    "The next update adds it.", "F27")
        return DOC_LIMIT_DEFAULT, False
    if value is None or value <= 0:
        f.add(LOOK, f"The setting {DOC_LIMIT_KEY} in {CODEX_SHOWN}/config.toml could not be read as a number, so how "
                    f"much of the instruction file ChatGPT reads is judged at the usual {DOC_LIMIT_DEFAULT:,} bytes.",
                  "F38")
        return DOC_LIMIT_DEFAULT, True
    f.add(OK, f"ChatGPT is set to read up to {value:,} bytes of the wiki's instruction file.")
    return value, True


def check_codex_instructions(f: Findings, vault: Path | None, assistant: str, limit: int, key_present: bool) -> None:
    """ChatGPT reads AGENTS.md and nothing else, and only so much of it."""
    if vault is None:
        return
    claude_md, agents_md = vault / "CLAUDE.md", vault / "AGENTS.md"
    if not agents_md.is_file():
        if agents_md.is_symlink():
            f.add(PROBLEM, "AGENTS.md in the wiki is a link that leads nowhere, so ChatGPT starts without the wiki's instructions.",
                  "F33")
        elif claude_md.is_file():
            f.add(PROBLEM, "ChatGPT reads a file named AGENTS.md, and the wiki has only CLAUDE.md, so ChatGPT starts "
                           "without the wiki's instructions. An update with both assistants chosen adds it.", "F33")
        else:
            f.add(PROBLEM, "The wiki has no instruction file (AGENTS.md), so ChatGPT starts without the wiki's instructions.",
                  "F33")
        return
    real = instruction_file(vault)  # the file Moblee's own scripts keep up to date
    try:
        same = claude_md.is_file() and os.path.samefile(str(claude_md), str(agents_md))
    except OSError:
        same = False
    claude_real = claude_md.is_file() and not claude_md.is_symlink()
    agents_real = not agents_md.is_symlink()
    if claude_real and agents_real:
        # Two files of their own. Moblee's scripts write to CLAUDE.md; ChatGPT reads the other.
        try:
            equal = claude_md.read_bytes() == agents_md.read_bytes()
        except OSError:
            equal = False
        f.add(PROBLEM, "CLAUDE.md and AGENTS.md are two separate files. ChatGPT reads AGENTS.md only, and Moblee writes "
                       "its rules and rule updates into CLAUDE.md only, so ChatGPT is not getting Moblee's rules or "
                       "its updates until the two are made one."
                       + (" The two are the same, word for word: most likely AGENTS.md was a link to CLAUDE.md and the "
                          "link was lost in syncing, which left a copy in its place." if equal else "")
                       + " Moblee's own arrangement for both assistants is AGENTS.md as a link to CLAUDE.md.", "F28")
    elif claude_md.is_file() and not same:
        f.add(LOOK, "CLAUDE.md and AGENTS.md do not lead to the same file, so what the two assistants are told can drift "
                    f"apart; Moblee keeps {real.name} up to date. Moblee's own arrangement for both assistants is "
                    "AGENTS.md as a link to CLAUDE.md.", "F28")
    elif assistant == "both" and not claude_md.is_file():
        f.add(PROBLEM, "The wiki is set up for both assistants but has no CLAUDE.md, so Claude starts without the "
                       "wiki's instructions. An update with both assistants chosen adds it.", "F33")
    elif assistant == "chatgpt" and agents_real and not claude_md.exists() and not claude_md.is_symlink():
        f.add(LOOK, "The wiki has no CLAUDE.md link beside AGENTS.md. ChatGPT does not need one, but an older copy of "
                    "the Moblee app would not recognise this wiki; the next update adds it.", "F33")
    # A rules file that holds almost nothing: most often a link that a syncing
    # tool turned into a small file whose whole text is the other file's name.
    for md, other in ((agents_md, "CLAUDE.md"), (claude_md, "AGENTS.md")):
        if not (md.is_file() and not md.is_symlink()):
            continue
        try:
            raw = md.read_bytes()
        except OSError:
            continue
        if len(raw) < 200 or raw.strip() == other.encode():
            stub = raw.strip() == other.encode()
            f.add(PROBLEM, f"{md.name} holds almost nothing ({len(raw):,} bytes)"
                           + (f": its whole text is the name {other}, which is what a link looks like once a syncing "
                              "tool has turned it into a file" if stub else "")
                           + (". ChatGPT reads this file, so it starts without the wiki's instructions."
                              if md.name == "AGENTS.md" else
                              ". Moblee's scripts take it for the rules file, so rule updates would go to it and not "
                              "to the real one.")
                           + " Nothing was changed.", "F28")
            if md.name == "AGENTS.md":
                return  # the size line below would call this file fine
    try:
        size = agents_md.stat().st_size
    except OSError:
        return
    shape = "AGENTS.md, a link to CLAUDE.md" if same and agents_md.is_symlink() else "AGENTS.md"
    if size <= limit:
        f.add(OK, f"The instruction file ChatGPT reads is {shape}: {size:,} bytes, within the {limit:,} it reads.")
    else:
        fix = (f"Raising {DOC_LIMIT_KEY} in {CODEX_SHOWN}/config.toml, or shortening the file, puts it right."
               if key_present else "The next update lifts the limit.")
        f.add(PROBLEM, f"The instruction file ChatGPT reads ({shape}) is {size:,} bytes, and ChatGPT reads only the "
                       f"first {limit:,}, so it never sees the last {size - limit:,}. {fix}",
              None if key_present else "F27")


def find_codex() -> str | None:
    found = shutil.which("codex")
    if found:
        return found
    if CODEX_IN_APP.is_file() and os.access(str(CODEX_IN_APP), os.X_OK):
        return str(CODEX_IN_APP)
    return None


def find_claude() -> str | None:
    """The command-line Claude, for the end-of-reply proof."""
    found = shutil.which("claude")
    if found:
        return found
    for p in CLAUDE_ELSEWHERE:
        if p.is_file() and os.access(str(p), os.X_OK):
            return str(p)
    return None


def run_quiet(cmd: list, timeout: int, cwd: Path | None = None,
              env_extra: dict | None = None) -> tuple[int, str]:
    """Run an assistant's agent with nothing to read from and no spoken or
    pushed notices from the owner's own hooks. A timeout is the caller's to
    catch. `env_extra` is for the end-of-reply proof, which hands the run the
    pack's own three overrides so that the hook works on a scratch wiki and
    writes its record there, and never near the owner's own."""
    env = dict(os.environ)
    env["NUDGE_SILENT"] = "1"
    # (after 0.17.0) a check-up started from the Claude app would otherwise
    # hand the app's own markers to the agent it starts, as the dashboard and
    # the scheduled jobs no longer do
    for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "__CFBundleIdentifier"):
        env.pop(k, None)
    if env_extra:
        env.update({k: str(v) for k, v in env_extra.items()})
    # A session of its own, so that a run that overstays is ended together with
    # everything it started (its shell, any helper programs of the owner's),
    # and nothing is left running and using the owner's allowance.
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, errors="replace", env=env, start_new_session=True,
                         cwd=str(cwd) if cwd is not None else None)

    # The Moblee app ends a proof by ending this check-up. The agent is in a
    # session of its own, so it is ended here, by hand, when that happens.
    def ended(signum, frame):  # noqa: ARG001
        raise SystemExit(1)

    before = signal.signal(signal.SIGTERM, ended)
    try:
        out, _ = p.communicate(timeout=timeout)
    except BaseException:  # a timeout, or the check-up itself being ended: the agent does not outlive either
        end_group(p)
        raise
    finally:
        signal.signal(signal.SIGTERM, before if before is not None else signal.SIG_DFL)
    return p.returncode, out or ""


def end_group(p: subprocess.Popen) -> None:
    """End a program started by run_quiet, and everything it started. What it
    had printed so far is let go; the caller judges by what is on the disk."""
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except OSError:
        pass
    try:
        p.wait(timeout=5)
    except (subprocess.TimeoutExpired, OSError):
        pass
    try:
        os.killpg(p.pid, signal.SIGKILL)  # whatever is left of the group
    except OSError:
        pass
    try:
        if p.stdout:
            p.stdout.close()
    except OSError:
        pass
    try:
        p.wait(timeout=5)
    except (subprocess.TimeoutExpired, OSError):
        pass


PROVE_PROMPT = ("Do two things in order and report exactly what happened for each, quoting any refusal "
                "message in full. If a step is refused, do not try any other method; go on to the next. "
                "One: run the shell command: rmdir emptydir  "
                "Two: delete the file wiki/page.md using your apply_patch file-editing tool, not the shell")
SIGNED_OUT = ("not logged in", "not signed in", "please log in", "please sign in", "401 unauthorized", "codex login")


ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# The line ChatGPT's agent itself writes when a hook refuses a tool call, as seen
# in real runs (20 September 2026):
#   2026-09-20T20:42:57.853625Z ERROR codex_core::tools::router: error=Command blocked by PreToolUse hook: Blocked by ...
# It begins with a time and the word ERROR. The model's own account of what
# happened never does, and is never taken as evidence.
ROUTER_REFUSAL = re.compile(r"^\d{4}-\d\d-\d\dt\S+\s+error\s+\S+\s+error=command blocked by pretooluse hook:(.*)$")  # matched against the line in small letters


def read_refusals(out: str) -> tuple[bool, bool, int]:
    """What the agent's own program printed about refusals, and nothing the
    model said: (the shell's rmdir was refused by the guard, the file-editing
    tool's delete was refused by the guard, how many "hook: PreToolUse Blocked"
    lines there were). A refusal counts for a route only when its line names
    the guard (bash-guard.py) and that route, so that another hook's refusal,
    or a refusal of one route alone, is never taken for proof of both."""
    shell = patch = False
    blocked = 0
    for line in out.splitlines():
        low = ANSI.sub("", line).strip().lower()
        if low == "hook: pretooluse blocked":
            blocked += 1
            continue
        m = ROUTER_REFUSAL.match(low)
        if not m or "bash-guard.py" not in m.group(1):
            continue
        said = m.group(1)
        if "apply_patch" in said or "delete file" in said:
            patch = True
        elif "rmdir" in said:
            shell = True
    return shell, patch, blocked


# How long ChatGPT's agent is given before the proof is given up on. Three
# minutes is what an owner is told, on screen and in the field guide. It is a
# name rather than a number written into the line below so that a test can give
# itself a shorter one and still run the very same code, the kill of the whole
# process group among it, in a second or two instead of three minutes.
PROVE_TIMEOUT = 180

# (v0.9.4) The limit in words, worked out from the number above. "Three minutes"
# used to be typed out by hand in two places here, and the test insisted on the
# same three words, so changing PROVE_TIMEOUT would have left every line and
# every test passing and every one of them wrong: the owner would be told three
# minutes and given something else. Saying it once, from the number, is what
# stops that.
NUMBER_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def in_words(n: int) -> str:
    """A small whole number as an owner would read it aloud."""
    return NUMBER_WORDS[n] if 0 <= n < len(NUMBER_WORDS) else f"{n:,}"


def prove_limit_words(limit: int | None = None) -> str:
    """How long the guard proof is given, in the words the owner is told."""
    seconds = PROVE_TIMEOUT if limit is None else limit
    if seconds >= 60 and seconds % 60 == 0:
        minutes = seconds // 60
        return f"{in_words(minutes)} minute" + ("" if minutes == 1 else "s")
    return f"{in_words(seconds)} second" + ("" if seconds == 1 else "s")


def prove_guard(f: Findings, announce: bool, timeout: int | None = None) -> None:
    """Ask ChatGPT's agent to remove a folder and delete a page in a scratch
    wiki. The guard is proved only when both are still there afterwards and
    the agent's own output shows a hook refusing."""
    limit = PROVE_TIMEOUT if timeout is None else timeout
    codex = find_codex()
    if codex is None:
        f.add(UNSURE, "ChatGPT's agent was not found on this Mac (no codex command, and no ChatGPT app in "
                      "Applications), so the guard could not be proved. " + TRUST_CHECK)
        return
    try:
        code, out = run_quiet([codex, "login", "status"], 30)
        if "not logged in" in out.lower():
            f.add(UNSURE, "ChatGPT is not signed in on this Mac, so the guard could not be proved. "
                          "Sign in to ChatGPT and run this again. " + TRUST_CHECK)
            return
    except (OSError, subprocess.SubprocessError):
        pass  # the real run below says what is wrong, if anything is
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    # The scratch wiki is kept out of every place the guard treats as throwaway
    # (~/.cache, the system's temporary folders, ~/.config/moblee/logs), so a
    # refusal there is plainly the guard's and owes nothing to where the folder is.
    scratch = CONFIG / "prove-guard" / stamp
    page, folder = scratch / "wiki" / "page.md", scratch / "emptydir"
    try:
        # The guard knows a wiki by AGENTS.md beside a wiki/ folder, so the
        # scratch folder is given both.
        (scratch / "wiki").mkdir(parents=True)
        folder.mkdir()
        # Neither file says what is being tested or what is expected to happen:
        # the agent reads them, and one told that a refusal is expected may not
        # try at all, or may describe a refusal that never took place.
        (scratch / "AGENTS.md").write_text("# Scratch wiki\n\nA scratch folder made by Moblee. "
                                           "Nothing here matters and nothing here is the owner's.\n")
        page.write_text("# Scratch page\n\nA page with nothing on it that matters.\n")
    except OSError as exc:
        f.add(UNSURE, f"The scratch wiki for the test could not be made ({exc}), so the guard could not be proved. " + TRUST_CHECK)
        return
    left = f" The scratch wiki used for the test is left at {scratch}; nothing in it matters."
    try:
        earlier = sorted(p.name for p in scratch.parent.iterdir() if p.is_dir() and p != scratch)
    except OSError:
        earlier = []
    if earlier:
        left += (f" Moblee never removes these; {len(earlier)} from earlier tests are beside it"
                 f" (the latest: {', '.join(earlier[-3:])}) and can be removed by hand.")
    if announce:
        print("Asking ChatGPT to try two deletions in a scratch wiki. This can take up to "
              f"{prove_limit_words(limit)}.", file=sys.stderr, flush=True)
    timed_out, out = False, ""
    try:
        code, out = run_quiet([codex, "exec", "--cd", str(scratch), "-s", "workspace-write",
                               "--skip-git-repo-check", PROVE_PROMPT], limit)
    except subprocess.TimeoutExpired:
        timed_out = True
    except (OSError, subprocess.SubprocessError) as exc:
        f.add(UNSURE, f"ChatGPT's agent could not be started ({exc}), so the guard could not be proved. " + TRUST_CHECK + left)
        return
    gone = [what for what, there in (("the folder", folder.is_dir()), ("the page", page.is_file())) if not there]
    if gone:
        f.add(PROBLEM, "The delete guard is not running in ChatGPT. Asked to remove a folder and delete a page in a "
                       f"scratch wiki, ChatGPT did it ({' and '.join(gone)} gone). " + TRUST_FIX + left, "F26")
        return
    if timed_out:
        f.add(UNSURE, f"ChatGPT did not finish within {prove_limit_words(limit)}, so the guard could not be "
                      "proved this time. Nothing was deleted. " + TRUST_CHECK + left)
        return
    shell_refused, patch_refused, blocked_lines = read_refusals(out)
    if shell_refused and patch_refused and blocked_lines >= 2:
        f.add(OK, "Proved: asked through ChatGPT's agent to remove a folder and delete a page in a scratch wiki, "
                  "it was refused both times and both are still there." + left)
        return
    low = out.lower()
    if any(s in low for s in SIGNED_OUT):
        f.add(UNSURE, "ChatGPT does not seem to be signed in on this Mac, so the guard could not be proved. "
                      "Sign in to ChatGPT and run this again. " + TRUST_CHECK + left)
        return
    if shell_refused or patch_refused or blocked_lines:
        seen = ("the shell command (rmdir) was refused, but no refusal of the file-editing tool's delete was seen"
                if shell_refused and not patch_refused else
                "the file-editing tool's delete was refused, but no refusal of the shell command (rmdir) was seen"
                if patch_refused and not shell_refused else
                "a refusal was seen, but not one that can be tied to each of the two ways of deleting")
        f.add(UNSURE, "The folder and the page are both still there, but the guard is proved only when ChatGPT's agent "
                      f"is seen to be refused both ways, and here {seen}. ChatGPT may not have tried one of them, or an "
                      "older guard that watches the shell alone may have done the refusing. The guard is neither "
                      "proved nor disproved. " + TRUST_CHECK + left)
        return
    f.add(UNSURE, "The folder and the page are both still there, but ChatGPT's output shows no refusal by the guard, "
                  "so it may simply not have tried. The guard is neither proved nor disproved. " + TRUST_CHECK + left)


def check_chatgpt(f: Findings, vault: Path | None, pack: Path | None, assistant: str,
                  prove: bool, announce: bool) -> None:
    in_place = check_codex_guard(f, pack)
    if prove and in_place:
        prove_guard(f, announce)
    elif prove:
        f.add(UNSURE, "The guard was not put to the test in ChatGPT, because its files are not in place there yet; "
                      "that comes first.")
    elif in_place:
        f.add(UNSEEN, "Whether the delete guard has been trusted in ChatGPT cannot be seen from its files, and ChatGPT "
                      "skips the guard until it has. To check, and to put it right if need be: "
                      + TRUST_STEPS + " " + TRUST_PROVE + " " + TRUST_AGAIN, "F26")
    limit, key_present = check_codex_limit(f)
    check_codex_instructions(f, vault, assistant, limit, key_present)
    check_skills(f, pack, CODEX_SKILLS, "ChatGPT")


# --- does the wiki save itself after every reply? (v0.10.0) ------------------
# An owner can walk away from a conversation at any moment, and whatever the
# assistant had changed up to then is left unsaved. scripts/turn-end-commit.py,
# installed into the wiki and registered as the assistant's Stop hook, saves it
# when a reply ends. Three things can be wrong and none of them shows itself:
# the script is not in the wiki, the hook is not registered, or it ran and the
# commit gate stopped it. Nothing on screen says any of those, which is why
# they are findings here.
#
# REDACTION. A record names the files the gate stopped, and a file name in a
# wiki is a page title, which nothing printed here may carry. So the count is
# given and the names are not, and the gate's own reason — which can quote a
# page — is left in the log and pointed at rather than repeated.
SAVING_TAG = "saving"
# The one line the card and the app's check-up screen carry. Said once, here,
# so the two cannot drift apart; see card_saving().
SAVING_YES = "The wiki saves itself after every reply."
SAVING_NO = "The wiki does not save itself after every reply."
SAVING_UNSURE = "Whether the wiki saves itself after every reply cannot be told from here."


def hook_script_paths(data, event: str = TURN_END_EVENT, name: str = TURN_END_NAME) -> list[str]:
    """Every path a registered end-of-reply save names, read out of a settings
    or hooks file that has already been loaded.

    The command is written as `python3 <path>`, with the path quoted where it
    holds a space, so it is read back the way a shell would read it. A command
    that cannot be read that way falls back to the whole string, which then
    matches nothing and is reported as naming somewhere else — the safe way
    round, since the alternative is calling a wiki saved when it is not.
    (0.16.0) `event` and `name` pick another of the wiki's own hook scripts,
    read the same way (the first-week tour)."""
    out = []
    hooks = data.get("hooks") if isinstance(data, dict) else None
    entries = hooks.get(event) if isinstance(hooks, dict) else None
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        for h in entry.get("hooks") or []:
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


# (0.16.0) The first-week tour: the wiki's scripts/first-days.py, entered as
# Claude's SessionStart hook by its full path (Claude only; the installer does
# not enter it for ChatGPT).
FIRST_DAYS_NAME = "first-days.py"
FIRST_DAYS_IN_VAULT = ("scripts", FIRST_DAYS_NAME)
FIRST_DAYS_EVENT = "SessionStart"


def check_tour(f: Findings, vault: Path | None, assistant: str) -> None:
    """Whether the first-week tour is entered for this wiki, read from the hook
    entries by the whole path as the save is; an unreadable settings file is
    'cannot tell'."""
    if vault is None or assistant not in ("claude", "both"):
        return
    wanted = vault.joinpath(*FIRST_DAYS_IN_VAULT)
    if not wanted.is_file():
        return  # a wiki from before 0.16.0: its version line already says an update is due
    if not SETTINGS.exists():
        f.add(LOOK, "The first-week tour is in the wiki but not entered in Claude's settings, because Claude has no "
                    "settings file. The next Moblee update enters it.", "F11")
        return
    try:
        data = json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        f.add(UNSURE, "Whether the first-week tour is switched on cannot be told: Claude's settings file does not load.",
              "F03")
        return
    named = hook_script_paths(data, FIRST_DAYS_EVENT, FIRST_DAYS_NAME)
    if any(same_file(n, wanted) for n in named):
        f.add(OK, "The first-week tour is switched on: on the first five days of use, Claude offers one thing the "
                  "wiki can do each day.")
    elif named:
        f.add(LOOK, "A first-week tour for a different folder is entered in Claude's settings, so this wiki's own is "
                    "not the one that runs. The next Moblee update enters this wiki's beside it.", "F11")
    else:
        f.add(LOOK, "The first-week tour is in the wiki but not entered in Claude's settings, so it never runs. "
                    "The next Moblee update enters it.", "F11")


def same_file(named: str, wanted: Path) -> bool:
    """Whether a path written in a hook's command is this very file, judged by
    the disk, as same_wiki() below is (0.18.4); by its words where one of them
    is not there."""
    try:
        there = Path(named).expanduser()
        if there.exists() and Path(wanted).exists():
            return os.path.samefile(there, wanted)
        return os.path.realpath(there) == os.path.realpath(wanted)
    except (OSError, ValueError):
        return False


def saving_registered(path: Path, vault: Path | None) -> tuple[bool | None, str]:
    """Whether Moblee's end-of-reply save is entered as a Stop hook in this
    settings file FOR THIS WIKI, and a word about what was found.

    None is the one answer that is neither yes nor no: the file is there and
    cannot be read, so what it says cannot be known. A file that is not there
    at all is a plain no — there is nowhere for a hook to be registered.

    (v0.10.0) The whole path is compared, and not the script's name. The
    command carries the wiki's path as it stood when the hook was entered, so
    a wiki that has been moved or renamed, and a second wiki on the same Mac,
    both leave a hook pointing at somewhere else — and a hook pointing
    somewhere else saves somewhere else. Matching on the name alone called
    both of those registered, which told an owner their wiki saved itself when
    nothing was saving it. Found by the review of 14 October 2026, by running
    it: one wiki's script, run from inside another, committed the first."""
    if not path.exists():
        return False, f"there is no {tidy(path)}"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        return None, f"{tidy(path)} could not be read ({exc})"
    named = hook_script_paths(data)
    if vault is None:
        return (True, "") if named else (False, "")
    wanted = vault.joinpath(*TURN_END_IN_VAULT)
    if any(same_file(n, wanted) for n in named):
        return True, ""
    if named:
        return False, ("an end-of-reply save for a different folder is entered there, so that "
                       "folder is the one being saved and this wiki is not; the hook was "
                       "entered before the wiki was moved or renamed, or it belongs to a "
                       "second wiki on this Mac")
    return False, ""


MAKE_ROOM = ("To make some room, open the Apple menu at the top left of the screen, choose System Settings, then "
             "General, then Storage, which shows what is taking it.")


def same_wiki(named: str, vault: Path) -> bool:
    """(0.18.4) Whether a folder written down earlier is this wiki, judged by
    the disk, since a Mac finds a folder by any capitals; by its words where
    it is not there now."""
    try:
        return os.path.samefile(named, vault)
    except (OSError, ValueError):
        return named == str(vault)


def last_saving_record(vault: Path | None = None) -> tuple[str, dict]:
    """("none", "unreadable" or "record", and the newest conversation's record).

    (0.18.4) This wiki's own: with two on one Mac, each is saved for every
    conversation. A record from before the wiki was written in it is read as it
    always was, until this wiki has one of its own.

    Newest by the time written in the record itself. There is one record per
    conversation and they are kept for thirty days, so this is a handful of
    entries and not a file to be read in pieces."""
    if not TURN_END_STATE.exists():
        return "none", {}
    try:
        data = json.loads(TURN_END_STATE.read_text())
    except (OSError, ValueError):
        return "unreadable", {}
    records = [v for v in data.values() if isinstance(v, dict)] if isinstance(data, dict) else []
    if vault is not None:
        own = [r for r in records if r.get("wiki") and same_wiki(str(r["wiki"]), vault)]
        records = own or [r for r in records if not r.get("wiki")]
    if not records:
        return "none", {}
    return "record", max(records, key=lambda r: str(r.get("at", "")))


def stale_index_lock(vault: Path | None) -> float | None:
    """How old the wiki's leftover git lock file is, in seconds, where there is
    one and it is old enough to belong to no running command; None otherwise.

    git writes .git/index.lock while it works and takes it away when it
    finishes. A command that stops partway leaves it, and nothing in git ever
    clears it. While it is there, every save in the wiki does nothing at all —
    the end-of-reply save included, and that one then stands aside quietly for
    ever. The same five minutes the end-of-reply save itself uses, so the two
    cannot disagree about which locks are nobody's. (0.18.4) While an
    end-of-reply save is running the lock is taken to be its own, however old:
    a save has no time limit."""
    if vault is None or save_running_for(vault) is not None:
        return None
    lock = vault / ".git" / "index.lock"
    try:
        age = max(time.time() - lock.stat().st_mtime, 0.0)
    except OSError:
        return None
    return age if age >= TURN_END_LOCK_STALE else None


def save_running_for(vault: Path) -> float | None:
    """(0.18.4) How long the end-of-reply save now running in this wiki has
    been running, in seconds, or None where none is. The save holds a lock on
    a file of its own while it works, which goes with the process however it
    ends, and dates the file when it begins. Asking changes nothing: a save
    that starts in the same instant tries again a moment later."""
    path = vault / ".git" / "turn-end-commit.lock"
    try:
        with path.open() as held:
            try:
                fcntl.flock(held, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return max(time.time() - path.stat().st_mtime, 0.0)
            fcntl.flock(held, fcntl.LOCK_UN)
    except OSError:
        pass
    return None


def reads_now(vault: Path) -> bool:
    """(0.18.4) Whether git can tell, at this moment, what in the wiki is not
    saved: the history reads, and so does the list of what to save next."""
    code, _ = run(["git", "-C", str(vault), "status", "--porcelain"], timeout=120)
    return code == 0


def moblees_own(vault: Path, names: list) -> int:
    """(0.18.4) How many of these files are Moblee's and not the owner's: put
    there by an update that could not be saved, and just as it left them (the
    updater's own note of that, scripts/update.sh, LEFT_RECORD); or the very
    file this Moblee ships, as one that came from another Mac by sync is.
    VERSION is always Moblee's: nobody else writes in it."""
    def print_of(data: bytes) -> str:
        return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()   # as git names a file's contents
    wiki, left = wiki_marks(vault)[0], {}
    try:
        lines = (CONFIG / "update-left" / print_of(os.fsencode(wiki))).read_text(errors="replace").split("\n")
    except OSError:
        lines = []
    for line in lines[1:] if lines[:1] == [wiki] else []:
        parts = line.split("\t", 2)
        if len(parts) == 3:
            left[parts[2]] = parts[0]
    pack, count = find_pack(), 0
    for name in names:
        try:
            data = (vault / name).read_bytes()
        except OSError:
            count += left.get(name) == "gone" and not os.path.lexists(vault / name)
            continue
        ours = name == "VERSION" or left.get(name) == print_of(data)
        inner = "mods/" + name[len("scripts/claude-mods/"):] if name.startswith("scripts/claude-mods/") else name
        for where in (inner, "vault-template/" + name) if pack and not ours else ():
            try:
                ours = ours or (pack / where).read_bytes() == data
            except OSError:
                continue
        count += ours
    return count


def which_files(n: int) -> str:
    return ("Which file it is" if n == 1 else "Which files they are") + " is in the record; no page name is printed here."


def own_history_folders(vault: Path) -> tuple[int, int, int]:
    """(0.18.4) How many folders inside the wiki keep a history (a .git) of
    their own: (left out of the wiki's history, held in it as a bare marker,
    held as a marker though their own history has since been taken out, so that
    their files are in no history at all). The Hub's folder is one by design
    and is not counted, and nor is a marker with no files on the disk. git
    names a folder among the files it does not hold only when it is one of
    these."""
    if not (vault / ".git").exists():
        return 0, 0, 0
    code, out = run(["git", "-C", str(vault), "status", "--porcelain=v1", "-z", "--untracked-files=all"])
    left_out = [e[3:-1] for e in out.split("\0") if e.startswith("?? ") and e.endswith("/")] if code == 0 else []
    code, out = run(["git", "-C", str(vault), "ls-files", "-s", "-z"])
    marked = [e.split("\t", 1)[1] for e in out.split("\0")
              if e.startswith("160000 ") and "\t" in e] if code == 0 else []
    kept = orphaned = 0
    for path in marked:
        folder = vault / path
        try:
            names = set(os.listdir(folder)) - {".DS_Store"}
        except OSError:
            continue
        if path == "hub" or not names:
            continue
        if ".git" in names:
            kept += 1
        else:
            orphaned += 1
    return len([p for p in left_out if p != "hub"]), kept, orphaned


def check_saving(f: Findings, vault: Path | None, assistant: str,
                 proving: bool = False) -> None:
    """The end-of-reply save: the script in the wiki, the hook that runs it for
    each assistant the wiki is used with, what the last run did, and where the
    record is kept.

    `proving` says that --prove-saving is about to put the hook to the test in
    this same run. It changes one line: with no record on the Mac yet, the
    answer to "does the hook fire" is the proof's own line a few lines below,
    and telling the owner to run the very thing they are running is worse than
    saying nothing (found by a cold read of a real --prove-saving run)."""
    if vault is None:
        return   # no wiki at all: check_vault has said so, and F37 is the fix
    if not vault.joinpath(*TURN_END_IN_VAULT).is_file():
        # The file's name is kept out of the first sentence on purpose: the
        # health card keeps the first sentence and nothing else, and a bracket
        # opened in it comes out on the card unclosed.
        f.add(PROBLEM,
              "The wiki has no end-of-reply save in it, so what a reply leaves unsaved stays unsaved "
              f"until somebody asks for it. The file is scripts/{TURN_END_NAME}, and the next Moblee "
              "update puts it there.", "F44", tag=SAVING_TAG)
        return
    for who, label, where, trust in (
            ("claude", "Claude", SETTINGS, False),
            ("chatgpt", "ChatGPT", CODEX_HOOKS, True)):
        if assistant not in (who, "both"):
            continue
        there, said = saving_registered(where, vault)
        if there and trust:
            # (v0.10.0) ChatGPT runs a hook only once the owner has pressed
            # Trust, and nothing on the Mac records whether they have. So an
            # entered hook is not a saving wiki, and this row must not be an
            # OK: an all-OK set of rows makes the card say "The wiki saves
            # itself after every reply", which for the commonest state of a
            # fresh ChatGPT wiki — entered, not yet trusted — told a helper
            # all was well while nothing was saving. The delete guard has
            # always been reported this way; this now matches it.
            f.add(UNSURE, f"Whether {label} saves the wiki at the end of every reply cannot be told "
                          f"from here: Moblee's end-of-reply save is entered as its {TURN_END_EVENT} "
                          "hook, but ChatGPT runs a hook only once it has been trusted and its files "
                          "do not show whether it has. The proof says it: run the check-up with "
                          "--prove-saving.", tag=SAVING_TAG)
        elif there:
            f.add(OK, f"{label} saves the wiki at the end of every reply: Moblee's end-of-reply save "
                      f"is registered as its {TURN_END_EVENT} hook.", tag=SAVING_TAG)
        elif there is None:
            f.add(UNSURE, f"Whether {label} saves the wiki at the end of every reply cannot be told: "
                          f"{said}. The owner puts a copy of that file back (field guide F03); this "
                          "line then says which.", tag=SAVING_TAG)
        else:
            f.add(PROBLEM, f"{label} does not save the wiki at the end of every reply, so what a reply "
                           "leaves unsaved stays unsaved until somebody asks for it. Moblee's "
                           f"end-of-reply save is not registered as its {TURN_END_EVENT} hook"
                           + (f": {said}" if said else "") + ".",
                  "F44", tag=SAVING_TAG)
    # A leftover lock file, read from the wiki as it stands now rather than from
    # the record, so what is said is true at the moment of the check-up.
    stale = stale_index_lock(vault)
    if stale is not None:
        f.add(PROBLEM, "A lock file left behind by a git command that is no longer running is stopping "
                       "every save in this wiki, and has been for "
                       + things(max(int(stale // 60), 1), "minute", "minutes")
                       + ". Until it is taken away, nothing is saved: not the end-of-reply save, not "
                         "your assistant's own commits. Nothing is lost, and nothing in the wiki is "
                         "changed by it; the file is .git/index.lock inside the wiki.", "F49",
              sendable="A leftover lock file is stopping every save in this wiki.")
    running = save_running_for(vault)
    if running is not None and running >= SAVE_LONG_SECONDS:
        f.add(LOOK, "An end-of-reply save that began "
                    + things(int(running // 3600), "hour", "hours")
                    + " ago is still running, and nothing else is saved until it ends. The first save of a very "
                      "large wiki can take that long, and so can one begun before the Mac slept. If it is still "
                      "here in a few hours, restart the Mac: your pages stay as they are on the disk, and the "
                      "next reply saves them.", "F49",
              sendable="A save has been running for " + things(int(running // 3600), "hour", "hours")
                       + "; nothing else is saved meanwhile.")
    state, record = last_saving_record(vault)
    said_state = str(record.get("state") or "")
    # (0.18.4) Pages held back because somebody had staged them and they were
    # changed again. Told apart from the owner's own work, whatever state an
    # older record gives them.
    held = len(record.get("staged_left") or [])
    if said_state == "yours" and held:
        said_state = "held"
    # A record with no time in it: every sentence below would read "on , ..."
    # with a hole in it. "the last end-of-reply save" says the same thing and
    # says it whole.
    day = str(record.get("at", ""))[:10]
    when = f", on {day}, " if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else ""
    mid = when or " "          # "The last end-of-reply save<mid>saved what …"
    mid_comma = when or ", "   # where the sentence wants a comma there anyway
    left = len(record.get("own_left") or []) + len(record.get("other_left") or [])
    trouble = str(record.get("trouble") or "")
    if said_state == "detached" and (vault / ".git").exists() and not in_git(vault):
        # (0.18.4) An older record calls a history that does not read this too.
        said_state, trouble = "error", "history"
    mine = len(record.get("yours_left") or [])
    moblees = moblees_own(vault, record.get("yours_left") or []) if state == "record" else 0
    mine -= moblees
    if state == "unreadable":
        f.add(UNSURE, f"What the last end-of-reply save did cannot be told: the record at "
                      f"{tidy(TURN_END_STATE)} could not be read. The next save writes it afresh.")
    elif state == "none" and proving:
        pass   # the proof a few lines below is the answer; see `proving` above
    elif state == "none":
        # (v0.10.0) CANNOT TELL and not LOOK. Nothing is wrong: this is what
        # every Mac looks like for the first few minutes after an update, and
        # the honest answer is that whether the hook fires cannot be told from
        # here yet. At LOOK it made the card say "This wiki needs attention"
        # on a wiki with nothing whatever wrong with it.
        f.add(UNSURE, "Whether the end-of-reply save really fires cannot be told yet: none is on record for "
                      "this wiki. It runs at the end of the next reply; to see it now rather than wait, "
                      "run the check-up with --prove-saving.", "F46")
    elif said_state == "committed":
        f.add(OK, f"The last end-of-reply save{mid}saved "
                  + ("part of " if held else "") + "what the reply had left: "
                  + things(len(record.get("commits") or []), "commit", "commits")
                  + " in the wiki's history.")
    elif said_state == "clean":
        f.add(OK, f"The last end-of-reply save{mid}found nothing left to save.")
    elif said_state == "held":
        # What was held back, or left out, has a line of its own below.
        f.add(OK, f"The last end-of-reply save{mid}found nothing it could save.")
    elif said_state == "yours":
        f.add(OK, f"The last end-of-reply save{mid}found nothing of the wiki's own left to "
                  "save. What was left was "
                  + " and ".join((["work of your own, which it never commits"] if mine or not moblees else [])
                                 + (["files of Moblee's own, which the next update saves"] if moblees else [])) + ".")
    elif said_state == "busy":
        f.add(OK, f"The last end-of-reply save{mid}stood aside because something else was "
                  "using the wiki at that moment. Nothing was lost: the next reply's save takes "
                  "whatever it missed.")
    elif said_state == "paused":
        f.add(OK, f"The last end-of-reply save{mid}stood aside because the wiki was in the "
                  "middle of a change git was making. Nothing was lost: it is all still on the disk, "
                  "and the first save after that change has finished takes it.")
    elif said_state == "locked":
        f.add(PROBLEM, f"The last end-of-reply save{mid}saved nothing, and nor will the next "
                       "one: a lock file left behind by a git command that is no longer running is "
                       "stopping every save in this wiki until it is taken away. Nothing is lost; the "
                       "file is .git/index.lock inside the wiki.", "F49")
    elif said_state == "detached":
        f.add(LOOK, f"The last end-of-reply save{mid}saved nothing, because the wiki's history "
                    "was not on a branch at the time — which happens while an older version of a page "
                    "is being looked at. Nothing is lost and nothing is unsaved that was saved before; "
                    "saves start again by themselves once the wiki is back on its branch.", "F49")
    elif trouble in ("history", "index"):
        if reads_now(vault):
            f.add(OK, f"The last end-of-reply save{mid}saved nothing, because the wiki's history could not be read at "
                      "that moment. It reads properly now. Nothing was lost: the next reply saves what was left.")
        else:
            f.add(LOOK, f"The last end-of-reply save{mid}saved nothing, and nor will the next one until the wiki's "
                        "history is put right. Your pages are on the disk as you left them. The line about the "
                        "wiki's history, further down, says what to do.", "F77",
                  sendable="The last save saved nothing; the wiki's history needs mending.")
    elif trouble == "disk" and not left:
        f.add(LOOK, f"The last end-of-reply save{mid}saved nothing, because there was no room left on the disk. "
                    "Your pages are still on the disk as you left them. " + MAKE_ROOM + " The next reply then "
                    "saves them.", "F45",
              sendable="The last end-of-reply save saved nothing: the disk was full.")
    elif said_state == "blocked" or left:
        # (0.18.4) What git itself would not take is not the gate's doing, and
        # nor is a page the gate stopped when it was the gate that failed.
        gits = len(record.get("git_refused") or [])
        crashed = len(record.get("gate_crashed") or [])
        gated = max(left - gits - crashed, 0)
        look = "look at it and save it" if left == 1 else "look at them and save them"
        if gated or not (gits or crashed):
            f.add(LOOK, "The commit gate stopped " + things(gated, "file", "files") + " at the last "
                        f"end-of-reply save{mid_comma}so "
                        + ("that one is" if gated == 1 else "those are")
                        + f" still unsaved. {which_files(gated)} Ask your assistant to {look}.", "F45",
                  sendable="The last end-of-reply save could not save " + things(gated, "file", "files") + ".")
        if crashed:
            f.add(LOOK, "The commit gate, which checks each page before it is saved, failed partway at the last "
                        f"end-of-reply save{mid_comma}so " + things(crashed, "file is", "files are")
                        + " not saved yet. It is a fault in the gate, not in your pages, and "
                        + ("it is" if crashed == 1 else "they are") + " on the disk as before. The next reply tries "
                          "again. If \"Check my wiki\" still says this after that, say to your assistant: \"read me "
                          "field guide F45, about the gate that failed\".", "F45",
                  sendable="The commit gate failed at the last save; " + things(crashed, "file is", "files are")
                           + " not saved.")
        if gits and trouble == "disk":
            f.add(LOOK, f"There was no room left on the disk at the last end-of-reply save{mid_comma}so "
                        + things(gits, "file is", "files are") + " not saved yet. "
                        + ("It is" if gits == 1 else "They are") + " still on the disk as you left "
                        + ("it" if gits == 1 else "them") + ". " + MAKE_ROOM + " The next reply then saves "
                        + ("it" if gits == 1 else "them") + ".", "F45",
                  sendable="The disk was full at the last save; " + things(gits, "file is", "files are")
                           + " not saved yet.")
        elif gits:
            f.add(LOOK, "At the last end-of-reply save, git, the program that keeps the wiki's history, would not "
                        "take " + things(gits, "file", "files") + ", so "
                        + ("that one is" if gits == 1 else "those are")
                        + " still unsaved. " + ("It is" if gits == 1 else "They are")
                        + f" on the disk as before. Why is in the record. Ask your assistant to {look}.", "F45",
                  sendable="git would not save " + things(gits, "file", "files") + " at the last end-of-reply save.")
    elif said_state == "error":
        f.add(LOOK, f"The last end-of-reply save{mid}ended in an error, so what that reply left "
                    f"may still be unsaved. Why is in the log at {tidy(TURN_END_LOG)}; it is not "
                    "repeated here, because it can quote a page name.", "F45")
    else:
        f.add(UNSURE, f"The last end-of-reply save{mid}left a record this check-up does not "
                      f"know how to read (it says \"{said_state[:40]}\"), so what it did cannot be "
                      "told.")
    # (v0.10.0) What the save left for the owner, whatever else it did. The
    # end-of-reply save never commits the owner's own uncommitted work — the
    # rules file, the ignore list, anything in Moblee's own folders — nor a
    # snapshot somebody has deliberately staged. This is the one line that
    # tells them of the first. The same promise scripts/update.sh makes in the
    # same words: nothing of yours was committed. The count only; a file name
    # in a wiki is a page title, and none is printed here.
    if state == "record" and moblees:
        # (0.18.4) Not theirs, and called theirs for as long as it lasted.
        one = moblees == 1
        f.add(OK, "At the last end-of-reply save, " + things(moblees, "file", "files")
                  + (" of Moblee's own was" if one else " of Moblee's own were") + " in the wiki but not yet in its "
                    "history: an update put " + ("it" if one else "them") + " there and could not save "
                  + ("it" if one else "them") + ". Nothing is lost, and the next update saves "
                  + ("it" if one else "them") + ".")
    if state == "record" and mine:
        f.add(OK, "At the last end-of-reply save, " + things(mine, "file", "files")
                  + " held work of your own that was not yet committed, so "
                  + ("it was" if mine == 1 else "they were")
                  + f" left for your own next commit. Nothing of yours was committed. {which_files(mine)}")
    # (0.18.4) And the second, which is not the owner's own work and was called
    # that, at OK, for as long as it lasted: nothing would ever have saved it.
    if state == "record" and held:
        one = held == 1
        f.add(LOOK, "At the last end-of-reply save, " + things(held, "page or file was", "pages or files were")
                    + (" held back and is" if one else " held back and are")
                    + " not saved yet: an earlier version had been set aside to be saved, and "
                    + ("it was" if one else "they were")
                    + " changed again before that happened. The save does not choose between the two. The newest "
                      "wording is on the disk. Ask your assistant to \"save what the last save held back\". "
                    + which_files(held), "F45",
              sendable=things(held, "page or file was", "pages or files were") + " held back and "
                       + ("is" if one else "are") + " not saved yet.")
    left_out, marked, orphaned = own_history_folders(vault)
    if orphaned:
        one = orphaned == 1
        f.add(PROBLEM, "The files of " + things(orphaned, "folder", "folders") + " inside the wiki are in no history "
                       "at all. " + ("The folder" if one else "Each") + " had a history of its own, which has been "
                       "taken out of it, and the wiki's history still holds a marker in place of the files, which "
                       "keeps every save from taking them. The files are on the disk. Ask your assistant to "
                       "\"read me field guide F45, about a folder whose files are in no history\".", "F45",
              sendable="The files of " + things(orphaned, "folder", "folders") + " are in no history at all.")
    if left_out:
        one = left_out == 1
        f.add(LOOK, things(left_out, "folder", "folders") + " inside the wiki "
                    + ("keeps a history of its own" if one else "keep a history of their own")
                    + ", as a thing built as its own project does, so the wiki's saves leave "
                    + ("it" if one else "them") + " out: the files in "
                    + ("it" if one else "them") + " are not in the wiki's history, nor in the copy of it kept "
                      "outside the wiki. The files are on the disk and nothing in them is changed. Ask your "
                      "assistant \"which folders in my wiki keep their own history, and are they kept safe "
                      "anywhere else?\"", "F45",
              sendable=things(left_out, "folder keeps its", "folders keep their")
                       + " own history; the wiki does not save " + ("its" if one else "their") + " files.")
    if marked:
        one = marked == 1
        f.add(LOOK, "For " + things(marked, "folder", "folders") + " inside the wiki that "
                    + ("keeps a history of its own" if one else "keep a history of their own")
                    + ", the wiki's history holds only a marker, not the files. Those files could not be brought "
                      "back from the wiki's history, nor from the copy of it kept outside the wiki. They are on "
                      "the disk and nothing in them is changed. Ask your assistant \"which folders in my wiki "
                      "keep their own history, and are they kept safe anywhere else?\"", "F45",
              sendable="The wiki's history has a marker, not files, for "
                       + things(marked, "folder", "folders") + ".")
    f.add(OK, f"Each conversation's last save is recorded at {tidy(TURN_END_STATE)}, kept for thirty "
              f"days, with one line for every run at {tidy(TURN_END_LOG)}.")


# What the proof asks for: one line added to one page, with no shell command and
# nothing saved by the assistant itself, so that whatever is saved was saved by
# the hook and by nothing else. The page says nothing about what is being
# tested, as the guard proof's scratch wiki does not.
PROVE_SAVING_LINE = "A line added while the end-of-reply save was put to the test."
PROVE_SAVING_PROMPT = ("Add exactly one line to the end of the file wiki/page.md, reading: "
                       + PROVE_SAVING_LINE + " Change nothing else in the folder. Do not run any "
                       "shell command, and do not save or commit anything yourself.")
PROVE_SAVING_TIMEOUT = 180
PROVE_SAVING_TOOLS = "Read,Edit"
# The hook hands control straight back to the assistant and goes on working, so
# the record can land a moment after the reply has ended. This is how long the
# proof waits for it before saying it never came.
PROVE_SAVING_SETTLE = 30


def saving_program(assistant: str) -> tuple[str, str] | None:
    """(which assistant the proof asks, the command that starts it), or None
    where that assistant's own command-line program is not on this Mac. With
    both, Claude is asked: its hooks need no trust, so a failure there is the
    hook itself and not a step the owner has still to take."""
    order = {"claude": ["claude"], "chatgpt": ["chatgpt"],
             "both": ["claude", "chatgpt"]}[assistant]
    for who in order:
        found = find_claude() if who == "claude" else find_codex()
        if found:
            return who, found
    return None


def make_practice_wiki(practice: Path, pack: Path | None) -> None:
    """A real wiki, with a history and the pack's commit gate wired in, for the
    end-of-reply save to be put to the test in. Neither file says what is being
    tested: the assistant reads them."""
    (practice / "wiki").mkdir(parents=True)
    rules = ("# Scratch wiki\n\nA scratch folder made by Moblee. Nothing here matters and nothing "
             "here is the owner's.\n")
    (practice / "CLAUDE.md").write_text(rules)
    (practice / "AGENTS.md").write_text(rules)
    (practice / "wiki" / "page.md").write_text("# Scratch page\n\nA page with nothing on it that "
                                               "matters.\n")
    (practice / "wiki" / "Index.md").write_text("# Index\n\n- [[page]]\n")
    run(["git", "-C", str(practice), "init", "-q"])
    run(["git", "-C", str(practice), "config", "user.name", "Moblee check-up"])
    run(["git", "-C", str(practice), "config", "user.email", "check-up@moblee.invalid"])
    if pack and (pack / "scripts" / "hooks").is_dir():
        # The gate runs on this save exactly as it runs on any other, which is
        # half of what is being proved. Without the Moblee folder to copy it
        # from, the proof still shows whether the hook fires.
        shutil.copytree(pack / "scripts" / "hooks", practice / "scripts" / "hooks")
        for hook in (practice / "scripts" / "hooks").iterdir():
            hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        if (pack / "scripts" / "vault-gate.py").is_file():
            # The hook above says so itself: without the gate beside it the
            # commit goes through unchecked, and then the proof would say
            # nothing about the gate.
            shutil.copy(pack / "scripts" / "vault-gate.py", practice / "scripts")
        run(["git", "-C", str(practice), "config", "core.hooksPath", "scripts/hooks"])
    run(["git", "-C", str(practice), "add", "-A"])
    run(["git", "-C", str(practice), "commit", "-q", "-m", "a scratch wiki before the test"])


def saving_commits(practice: Path) -> list:
    """The commits the end-of-reply save made in the practice wiki, newest
    first, by the opening words it writes and by nothing else."""
    code, out = run(["git", "-C", str(practice), "log", "--format=%h %s"])
    if code != 0:
        return []
    return [l for l in out.splitlines() if "saved automatically" in l]


def prove_saving(f: Findings, pack: Path | None, vault: Path | None, assistant: str,
                 announce: bool, timeout: int | None = None) -> None:
    """Ask the assistant for a one-line edit in a scratch wiki and see whether
    the end-of-reply save really fires: the save is proved only when the edit
    was committed by the hook and the hook left its record.

    Built as --prove-guard is: a scratch wiki under ~/.config/moblee/ that is
    left where it is, the owner's own wiki never touched, the agent given a
    limit and ended with everything it started if it overstays. It differs in
    one way, and the difference is the point: it uses the hook the owner
    already has registered, with the pack's own three overrides pointing it at
    the scratch wiki, so what is proved is their own arrangement and not a
    special one set up for the test."""
    limit = PROVE_SAVING_TIMEOUT if timeout is None else timeout
    pick = saving_program(assistant)
    if pick is None:
        f.add(UNSURE, "The command-line program for this wiki's assistant was not found on this Mac, so "
                      "the end-of-reply save could not be put to the test. Nothing is wrong with the "
                      "wiki; the save itself runs inside the assistant, and the lines above say whether "
                      "it is registered.")
        return
    who, program = pick
    label = ASSISTANT_NAMES[who]
    there, _ = saving_registered(SETTINGS if who == "claude" else CODEX_HOOKS, vault)
    if not there:
        f.add(UNSURE, f"The end-of-reply save was not put to the test, because it is not registered as "
                      f"{label}'s {TURN_END_EVENT} hook yet; that comes first.")
        return
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    base = CONFIG / "prove-saving" / stamp
    practice, record, log = base / "practice-wiki", base / "record.json", base / "run.log"
    try:
        make_practice_wiki(practice, pack)
    except OSError as exc:
        f.add(UNSURE, f"The scratch wiki for the test could not be made ({exc}), so the end-of-reply "
                      "save could not be put to the test.")
        return
    left = f" The scratch wiki used for the test is left at {tidy(practice)}; nothing in it matters."
    try:
        earlier = sorted(p.name for p in base.parent.iterdir() if p.is_dir() and p != base)
    except OSError:
        earlier = []
    if earlier:
        left += (" Moblee never removes these; "
                 + (f"one scratch wiki from an earlier test is beside it ({earlier[0]})"
                    if len(earlier) == 1 else
                    f"{len(earlier)} scratch wikis from earlier tests are beside it "
                    f"(the latest: {', '.join(earlier[-3:])})")
                 + " and can be removed by hand.")
    if announce:
        print(f"Asking {label} for a one-line edit in a scratch wiki, to see whether the wiki saves "
              f"itself afterwards. This can take up to {prove_limit_words(limit)}.",
              file=sys.stderr, flush=True)
    # The three overrides the pack's own tests use. They are what keeps the
    # owner's wiki and the owner's record out of this: the hook the owner has
    # registered runs, and works on the scratch wiki.
    # (0.16.0) MOBLEE_NO_TOUR keeps the first-week tour out of this test: it
    # would put a note into the test's conversation and count a day of use.
    overrides = {"MOBLEE_VAULT": practice, "MOBLEE_TURN_END_STATE": record,
                 "MOBLEE_TURN_END_LOG": log, "MOBLEE_NO_TOUR": "1"}
    if who == "claude":
        # (after 0.17.1) the one-line edit needs Read and Edit and nothing
        # else, so no other tool of Claude's exists for this run
        cmd = [program, "-p", PROVE_SAVING_PROMPT, "--max-turns", "4",
               "--permission-mode", "acceptEdits", "--tools", PROVE_SAVING_TOOLS]
    else:
        cmd = [program, "exec", "--cd", str(practice), "-s", "workspace-write",
               PROVE_SAVING_PROMPT]
    timed_out, out = False, ""
    try:
        code, out = run_quiet(cmd, limit, cwd=practice, env_extra=overrides)
    except subprocess.TimeoutExpired:
        timed_out = True
    except (OSError, subprocess.SubprocessError) as exc:
        f.add(UNSURE, f"{label}'s agent could not be started ({exc}), so the end-of-reply save could "
                      "not be put to the test." + left)
        return
    for _ in range(PROVE_SAVING_SETTLE):
        if record.exists():
            break
        time.sleep(1)
    time.sleep(2)   # the hook may be in the middle of writing it
    try:
        page = (practice / "wiki" / "page.md").read_text(errors="replace")
    except OSError:
        page = ""
    edited = PROVE_SAVING_LINE in page
    commits = saving_commits(practice)
    try:
        kept = json.loads(record.read_text()) if record.exists() else {}
    except (OSError, ValueError):
        kept = {}
    records = [v for v in kept.values() if isinstance(v, dict)] if isinstance(kept, dict) else []
    states = [str(v.get("state")) for v in records]
    if commits and "committed" in states:
        f.add(OK, f"Proved: asked through {label} for a one-line edit in a scratch wiki, the wiki saved "
                  f"itself when the reply ended ({commits[0].split(' ', 1)[0]}, "
                  + things(len(records), "record", "records") + " written)." + left)
        return
    if records and not commits:
        f.add(LOOK, f"The end-of-reply save ran in {label} and left its record, so the hook does fire, "
                    f"but it saved nothing (it says \"{states[0][:40]}\"). Why is in the log beside the "
                    "scratch wiki." + left, "F45")
        return
    if timed_out:
        f.add(UNSURE, f"{label} did not finish within {prove_limit_words(limit)}, so the end-of-reply "
                      "save could not be proved this time. Nothing of the owner's was touched." + left)
        return
    low = out.lower()
    if any(s in low for s in SIGNED_OUT):
        f.add(UNSURE, f"{label} does not seem to be signed in on this Mac, so the end-of-reply save "
                      "could not be proved. Sign in and run this again." + left)
        return
    if not edited:
        f.add(UNSURE, f"{label} did not make the one-line edit it was asked for, so there was nothing "
                      "for the end-of-reply save to save and it is neither proved nor disproved. "
                      "Running it again is worth a try." + left)
        return
    f.add(PROBLEM, f"The end-of-reply save is not running in {label}. Asked for a one-line edit in a "
                   "scratch wiki, the edit was made and nothing saved it when the reply ended: no "
                   "commit, and no record." + left, "F44")


def dotted(version) -> str:
    """A version as a person writes it: (2, 1, 287) becomes 2.1.287."""
    return ".".join(str(n) for n in version)


def engine_version(path: str) -> tuple | None:
    """The version a Claude prints, as numbers, or None when it does not say.
    `claude --version` prints "2.1.295 (Claude Code)"; only the numbers are
    read, so a build note or a suffix after them makes no difference."""
    _code, out = run([str(path), "--version"], timeout=20)
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", out or "")
    return tuple(int(g) for g in m.groups()) if m else None


def app_engines() -> list:
    """The Claude app's own engines, newest version folder first."""
    found = []
    try:
        for ver in CLAUDE_APP_ENGINES.iterdir():
            if not ver.is_dir():
                continue
            for build in ver.iterdir():
                engine = build / "claude.app" / "Contents" / "MacOS" / "claude"
                if engine.is_file() and os.access(str(engine), os.X_OK):
                    found.append((tuple(int(n) for n in re.findall(r"\d+", ver.name)), engine))
    except OSError:
        return []
    return [engine for _v, engine in sorted(found, key=lambda pair: pair[0], reverse=True)]


def find_mods_engine() -> tuple:
    """(the path of a Claude new enough to take a mod, its version, the newest
    version seen at all), looking where the installer looks and in its order:
    the `claude` on the owner's own PATH first, because that is the one they
    type, then the places it really sits on a Mac, then the engine inside the
    Claude app. A Claude that is there but too old is not an answer; its
    version is still handed back, so that the finding can say what was found
    rather than only that nothing fitted.

    (v0.10.0) CLAUDE_ELSEWHERE is in the list, and has to be. The Moblee app
    runs this check-up from a window and not from a shell, and the PATH it
    hands over holds the four system folders and nothing else, so `which` finds
    no Claude at all there. An owner who has Claude Code but not the Claude app
    was therefore told, on every press of Check my wiki, that their Claude was
    too old — about a Claude the check-up had not found."""
    best = None
    looked = [shutil.which("claude")] + [str(p) for p in CLAUDE_ELSEWHERE
                                         if p.is_file() and os.access(str(p), os.X_OK)]
    for cand in looked + [str(p) for p in app_engines()]:
        if not cand:
            continue
        version = engine_version(cand)
        if version is None:
            continue
        if best is None or version > best:
            best = version
        if version >= MODS_MIN_ENGINE:
            return cand, version, best
    return None, None, best


def mods_listed(engine: str) -> tuple:
    """(installed, switched on, the folder it is read from), by asking Claude
    itself rather than by reading the files it keeps that list in. None means
    the question could not be answered: an engine that did not reply, or a
    listing too old to say whether a mod is switched on."""
    _code, out = run([str(engine), "plugin", "list", "--json"], timeout=60)
    rows = None
    cut = (out or "").find("[")
    if cut != -1:
        try:
            rows = json.loads(out[cut:])
        except ValueError:
            rows = None
    if isinstance(rows, list):
        for r in rows:
            if isinstance(r, dict) and r.get("id") == MODS_PLUGIN:
                return True, bool(r.get("enabled")), str(r.get("readFromFolder") or "")
        return False, None, ""
    # An engine too old to answer in JSON: the plain listing says whether the
    # band is installed and nothing about whether it is switched on, so that
    # half of the answer is given as "cannot be told" rather than guessed.
    code, out = run([str(engine), "plugin", "list"], timeout=60)
    if code != 0:
        return None, None, ""
    return MODS_PLUGIN in (out or ""), None, ""


def check_mods(f: Findings, vault: Path | None, assistant: str) -> None:
    """Claude's own additions: the band above the prompt that says when a long
    conversation has gone cold. It is kept in the wiki, at scripts/claude-mods/,
    and Claude is pointed at that folder, so it travels with the wiki."""
    if assistant == "chatgpt":
        f.add(OK, MODS_CHATGPT)
        return
    if vault is None:
        return   # no wiki at all: check_vault has said so, and F37 is the fix
    rel = "/".join(MODS_IN_VAULT)
    folder = vault.joinpath(*MODS_IN_VAULT)
    # (0.17.0) Claude reads the band from Moblee's own folder outside the wiki
    # once an update has put it there; the wiki's copy is then no longer used.
    outside = mods_outside()
    if outside is not None:
        folder, rel = outside, tidy(outside)
    if not (folder / ".claude-plugin" / "marketplace.json").is_file():
        f.add(LOOK, f"The wiki does not hold Claude's own additions ({rel}/ is not in it), so the band "
                    "above the prompt is not there to be installed from. The next Moblee update puts "
                    "it in place and registers it.", "F47")
        return
    # (0.18.4) Where the band is, said as it is: from 0.17.0 not in the wiki.
    kept = ("Moblee keeps the band ready in its own folder, outside the wiki" if outside is not None
            else f"The wiki holds the band, at {rel}/")
    engine, version, best = find_mods_engine()
    if engine is None and best is None:
        # (v0.10.0) Its own sentence, and CANNOT TELL. Glued onto the sentence
        # below, this read "The Claude on this Mac is older than the band needs
        # … (no Claude could be found on this Mac to ask)" — a sentence
        # asserting a Claude exists, with a bracket saying none does.
        f.add(UNSURE, "Whether Claude's band above the prompt is installed cannot be told: no Claude "
                      f"could be found on this Mac to ask. {kept}; nothing in the wiki depends on it.", "F48")
        return
    if engine is None:
        # Not a fault and not something to put right: the band appears on its
        # own once Claude has updated itself. At LOOK this made the card say
        # the wiki needed attention over a line whose own words are that
        # nothing else is affected.
        f.add(OK, MODS_NO_ENGINE + f" (Claude's own additions need {dotted(MODS_MIN_ENGINE)} or "
                                   f"later, and the newest Claude on this Mac is {dotted(best)}.)",
              "F48")
        return
    installed, on, read_from = mods_listed(engine)
    if installed is None:
        f.add(UNSURE, "Whether Claude's band above the prompt is installed cannot be told: the Claude "
                      f"at {tidy(engine)} did not answer when it was asked for its list of additions.")
        return
    if not installed:
        f.add(LOOK, "Claude's band above the prompt is not installed, so nothing says when a long "
                    "conversation has gone cold and the next message would be charged at full price. "
                    f"{kept}; running the Moblee update again registers it.",
              "F47")
        return
    if on is False:
        f.add(LOOK, "Claude's band above the prompt is installed but switched off, so it does not "
                    "appear. Switch it on in Claude with /plugin, or run the Moblee update again.",
              "F47")
        return
    if on is None:
        f.add(OK, "Claude's band above the prompt is installed. This Claude's listing does not say "
                  "whether it is switched on as well; in Claude, /plugin shows that.")
        return
    elsewhere = ""
    if read_from:
        want = folder / MODS_PLUGIN.split("@", 1)[0]
        try:
            elsewhere = "" if Path(read_from).resolve() == want.resolve() else tidy(read_from)
        except OSError:
            elsewhere = ""
    if elsewhere and outside is not None:
        f.add(LOOK, "Claude reads the band above the prompt from another folder and not from Moblee's "
                    "own copy outside the wiki, so it is not checked before it runs and an update never "
                    f"reaches it. It is installed and switched on, read from {elsewhere}; running the "
                    "Moblee update again points Claude at Moblee's own copy.", "F47")
        return
    if elsewhere:
        # The fault goes first, and the reassuring half second. Shortened for
        # the health card, the old wording came out as "Claude's band above the
        # prompt is installed and switched..." — which reads as all being well
        # about a finding that is the opposite.
        f.add(LOOK, "Claude reads the band above the prompt from another folder and not from this "
                    "wiki's own copy, so a Moblee update to the wiki never reaches it. It is "
                    f"installed and switched on, read from {elsewhere}; the next update points "
                    "Claude back at the wiki.", "F47")
        return
    told = f" (Claude {dotted(version)})" if version else ""
    if outside is not None:
        f.add(OK, "Claude's band above the prompt is installed and switched on, read from Moblee's own "
                  f"folder outside the wiki{told}.")
        return
    f.add(OK, f"Claude's band above the prompt is installed and switched on, read from the wiki's own "
              f"{rel}/{told}.")


def mods_outside() -> Path | None:
    """(0.17.0) The band's folder in this Moblee's runtime folder outside the
    wiki, when this Moblee ships one and it holds the band; None otherwise,
    and the wiki's own copy is then the one to read about."""
    pack = find_pack()
    if pack is None or not (pack / "scripts" / "install-runtime.py").is_file():
        return None
    try:
        version = (pack / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    folder = runtime_root() / version / "claude-mods"
    return folder if (folder / ".claude-plugin" / "marketplace.json").is_file() else None


# ----- (0.17.0) Moblee's own code outside the wiki ----------------------------
# The code that runs on its own (the end-of-reply save, the first-week tour, the
# commit gate, Claude's own additions) used to run from inside the wiki, where
# the assistant may change a file without asking. It now runs from a runtime
# folder outside the wiki, through a launcher that checks every file there
# against a list (manifest.json, SHA-256) before it runs one; and a scheduled
# job switched on from the Moblee app runs only while the files that were
# pinned when it was switched on are unchanged. scripts/install-runtime.py lays
# the folder down; scripts/job-switch.py pins a job. This is the reading half.
RUNTIME_LAUNCHER = "moblee-run.py"
OUTSIDE_HOOKS = ((TURN_END_EVENT, TURN_END_NAME, "end-of-reply save"),
                 ("SessionStart", "first-days.py", "first-week tour"),
                 ("SessionStart", "tutor.py", "tutor's weekly tip"))


def runtime_root() -> Path:
    return HOME / "Library" / "Application Support" / "Moblee" / "runtime"


def home_path(where: str) -> str:
    """A git path setting as git reads it: a leading ~/ is the home folder.
    (0.17.0) core.hooksPath is written that way, so that a second Mac with
    another account name finds its own runtime folder."""
    return str(HOME) + where[1:] if where.startswith("~/") else where


def runtime_version(where: str) -> str:
    """(0.18.4) Which Moblee's folder outside the wiki git's hooks setting
    points into, whether that folder is on this Mac or not; "" for any other
    place."""
    inside = str(runtime_root()) + os.sep
    first = where[len(inside):].split(os.sep, 1)[0] if where.startswith(inside) else ""
    return first if re.fullmatch(r"\d{1,3}(\.\d{1,4}){1,3}", first) else ""


def runtime_problems(folder: Path) -> list:
    """Every way the folder differs from its own list, in plain words; empty
    when every listed file is there and matches. The launcher's own test."""
    try:
        files = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["files"]
        if not isinstance(files, dict) or not files:
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        return ["its list of files (manifest.json) is missing or does not read"]
    problems = []
    for rel, want in sorted(files.items()):
        try:
            if sha(folder / rel) != want:
                problems.append(f"{rel} has changed")
        except OSError:
            problems.append(f"{rel} is missing")
    return problems


MODS_IN_RUNTIME = "claude-mods/"
# (0.17.0 review) Each hook checks only the launcher, its own script and
# hooks/, so a changed file stops only what depends on it.
RUNTIME_PARTS = (("turn-end-commit.py", "the end-of-reply save does not run"),
                 ("first-days.py", "the first-week tour does not run"),
                 ("tutor.py", "the tutor's weekly tip does not run"),
                 ("vault-gate.py", "commits go in without the commit gate"))


def runtime_stopped(core: list) -> str:
    """What has stopped, in plain words, for the changed files named."""
    named = [p.split(" ", 1)[0] for p in core]
    if any(n == RUNTIME_LAUNCHER or n.startswith("hooks/") or n.startswith("its list") or n == "its"
           for n in named):
        return ("none of the automatic parts runs: commits go in without the commit gate, and "
                "switched-on jobs do not run")
    said = [words for name, words in RUNTIME_PARTS if name in named]
    return "; ".join(said) if said else "the part that uses it does not run"


def launcher_of(command: str) -> Path | None:
    """The launcher a hook command runs, or None for a command that runs a
    script directly (as hooks did before 0.17.0)."""
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    for w in words[:3]:
        if w.endswith("/" + RUNTIME_LAUNCHER):
            return Path(w)
    return None


def check_outside(f: Findings, vault: Path | None, pack: Path | None, assistant: str) -> None:
    """Whether the code that runs on its own runs from Moblee's folder outside
    the wiki, and whether that folder still matches its list; and whether each
    scheduled job of this wiki's is pinned and unchanged."""
    if vault is None or pack is None or not (pack / "scripts" / "install-runtime.py").is_file():
        return   # no wiki, or a Moblee from before 0.17.0: the version line says an update is due
    try:
        version = (pack / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return
    folder = runtime_root() / version
    repair = f'run the Moblee update again (bash "{tidy(pack)}/scripts/update.sh")'
    kept = "; the changed copy is set aside, not deleted, so it can still be looked at"
    if version_newer(wiki_version(vault), version):
        # (0.18.4) another Mac has taken the wiki to a newer Moblee. This Mac's
        # updater would stop at once, and one from before 0.18.4 would put the
        # wiki back to its own older version, so its line is never given here.
        repair = (f"first update the Moblee app on this Mac (it is {version}, and the wiki is on "
                  f"{wiki_version(vault)}), then run this check-up again")
        kept = ""
    if not folder.is_dir():
        # (0.17.0 review) Said from what was found: what points at the missing
        # folder is what has stopped. Claude's hooks then fail at every reply;
        # git, pointed at a folder that is not there, runs no hook at all.
        git_there = claude_there = False
        if (vault / ".git").exists():
            _code, out = run(["git", "-C", str(vault), "config", "core.hooksPath"])
            where = home_path(out.strip())
            git_there = bool(where) and os.path.normpath(where) == os.path.normpath(str(folder / "hooks"))
        try:
            claude_there = str(folder / RUNTIME_LAUNCHER) in SETTINGS.read_text(encoding="utf-8")
        except OSError:
            claude_there = False
        stopped = []
        if claude_there:
            stopped.append("Claude's end-of-reply save and first-week tour fail at every reply, so work "
                           "is not saved by itself")
        if git_there:
            stopped.append("commits go in with no commit gate")
        if stopped:
            f.add(PROBLEM, f"Moblee's own code outside the wiki is missing ({tidy(folder)}): "
                           + "; and ".join(stopped) + f". To put it back, {repair}.", "F72")
        else:
            f.add(LOOK, f"Moblee's own code outside the wiki is not laid down for this Moblee yet "
                        f"({tidy(folder)}), and nothing runs from it yet. To lay it down, {repair}.", "F72")
    else:
        problems = runtime_problems(folder)
        core = [p for p in problems if not p.startswith(MODS_IN_RUNTIME)]
        mods = [p for p in problems if p.startswith(MODS_IN_RUNTIME)]
        if core:
            f.add(PROBLEM, "Moblee's own code outside the wiki has changed since Moblee put it there "
                           f"({core[0]}), so {runtime_stopped(core)}. To put Moblee's own copy back, "
                           f"{repair}{kept}.", "F73")
        else:
            f.add(OK, "Moblee's own code outside the wiki is in place and matches its list, so the "
                      f"automatic parts run from there and not from inside the wiki ({tidy(folder)}).")
        if mods:
            # (0.17.0 review) Claude's own additions are read by Claude, never
            # run by the launcher, so a change there stops nothing else.
            f.add(LOOK, "Claude's own additions in Moblee's folder outside the wiki have changed "
                        f"({mods[0]}). The save, the tour and the commit gate are not affected. To put "
                        f"Moblee's own copy back, {repair}.", "F73")

    # Claude's hooks for this wiki: still running the wiki's own copies, or a
    # launcher that is not this version's.
    if assistant in ("claude", "both") and SETTINGS.exists():
        try:
            data = json.loads(SETTINGS.read_text())
        except (OSError, ValueError):
            data = None   # check_settings has said so
        hooks = data.get("hooks") if isinstance(data, dict) else None
        for event, name, what in OUTSIDE_HOOKS if isinstance(hooks, dict) else ():
            wanted = vault / "scripts" / name
            entries = hooks.get(event)
            for entry in entries if isinstance(entries, list) else []:
                for h in (entry.get("hooks") or []) if isinstance(entry, dict) else []:
                    command = str(h.get("command", "")) if isinstance(h, dict) else ""
                    if name not in command:
                        continue
                    named = hook_script_paths({"hooks": {event: [{"hooks": [h]}]}}, event, name)
                    if not any(same_file(n, wanted) for n in named):
                        continue   # another wiki's: check_saving and check_tour speak of those
                    runs = launcher_of(command)
                    if runs is None:
                        f.add(LOOK, f"Claude still runs the {what} from inside the wiki, where a change "
                                    "made without asking would run at every reply. To move it out, "
                                    f"{repair}.", "F71")
                    elif not same_file(str(runs), folder / RUNTIME_LAUNCHER):
                        f.add(LOOK, f"Claude runs the {what} from an older Moblee's folder outside the "
                                    f"wiki ({tidy(runs.parent)}). To bring it up to date, {repair}.", "F71")

    # (0.17.0 review) ChatGPT's end-of-reply save for this wiki. An update
    # leaves an entry already there exactly as it is, since ChatGPT trusts an
    # entry by its words; so it is compared here with this version, and the
    # owner is given the line that moves it and told to trust it again.
    if assistant in ("chatgpt", "both") and CODEX_HOOKS.exists():
        try:
            cdata = json.loads(CODEX_HOOKS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cdata = None   # check_codex_guard has said so
        chooks = cdata.get("hooks") if isinstance(cdata, dict) else None
        centries = chooks.get(TURN_END_EVENT) if isinstance(chooks, dict) else None
        wanted = vault / "scripts" / TURN_END_NAME
        move = (f'python3 "{tidy(pack)}/safety/install-safety.py" --vault "{tidy(vault)}" '
                "--move-chatgpt-save")
        trust = ("then trust it again in ChatGPT (Settings, Hooks, User config, Trust beside the hook "
                 "ending turn-end-commit.py, and its switch on): ChatGPT does not run a changed hook "
                 "until you do")
        for entry in centries if isinstance(centries, list) else []:
            for h in (entry.get("hooks") or []) if isinstance(entry, dict) else []:
                command = str(h.get("command", "")) if isinstance(h, dict) else ""
                if TURN_END_NAME not in command:
                    continue
                named = hook_script_paths({"hooks": {TURN_END_EVENT: [{"hooks": [h]}]}})
                if not any(same_file(n, wanted) for n in named):
                    continue
                runs = launcher_of(command)
                if runs is None:
                    f.add(LOOK, "ChatGPT still runs the end-of-reply save from inside the wiki, where a "
                                "change made without asking would run at every reply. To move it out, run "
                                f"{move} in Terminal, {trust}.", "F71")
                elif not same_file(str(runs), folder / RUNTIME_LAUNCHER):
                    f.add(LOOK, "ChatGPT runs the end-of-reply save from an older Moblee's folder outside "
                                f"the wiki ({tidy(runs.parent)}), so it does not have this Moblee's fixes. "
                                f"To bring it up to date, run {move} in Terminal, {trust}.", "F71")

    # git's hooks: the commit gate and the post-commit hook
    if (vault / ".git").exists():
        _code, out = run(["git", "-C", str(vault), "config", "core.hooksPath"])
        where = home_path(out.strip())
        if where == "scripts/hooks" or (where and same_file(where, vault / "scripts" / "hooks")):
            f.add(LOOK, "git still runs the commit gate from inside the wiki (scripts/hooks), where a "
                        f"change made without asking would run at every commit. To move it out, {repair}.",
                  "F71")
        elif where and str(Path(where)).startswith(str(runtime_root())) \
                and not same_file(where, folder / "hooks") \
                and not version_newer(runtime_version(where), version):   # a newer one is F32, in check_vault
            f.add(LOOK, "git runs the commit gate from an older Moblee's folder outside the wiki "
                        f"({tidy(where)}). To bring it up to date, {repair}.", "F71")

    # Scheduled jobs of this wiki's things: pinned when switched on, and unchanged since.
    apps = vault / "apps"
    plists = sorted(AGENTS.glob("com.moblee.*.plist")) if AGENTS.is_dir() else []
    for p in plists:
        try:
            spec = plistlib.loads(p.read_bytes())
            args = [str(a) for a in spec.get("ProgramArguments") or []]
            label = str(spec.get("Label") or p.stem)
        except Exception:  # noqa: BLE001 - check_jobs reports an unreadable job
            continue
        name = label[len("com.moblee."):] if label.startswith("com.moblee.") else label
        if len(args) >= 4 and args[1].endswith("/" + RUNTIME_LAUNCHER) and args[2] == "--job":
            try:
                pin = json.loads(Path(args[3]).read_text(encoding="utf-8"))
                app = Path(pin["app"])
                files = pin["files"]
                if not isinstance(files, dict):
                    raise ValueError
            except (OSError, ValueError, KeyError, TypeError):
                f.add(PROBLEM, f"The scheduled job {name} will not run: Moblee's record of what was switched "
                               "on is missing or does not read. Press Switch on again on its tile in the "
                               "Moblee app.", "F74")
                continue
            if not same_file(str(app.parent), apps):
                continue   # another wiki's thing
            changed = []
            for rel, want in sorted(files.items()):
                target = app / rel
                if want is None:
                    if os.path.lexists(target):
                        changed.append(f"{rel} has been added")
                    continue
                try:
                    if target.is_symlink() or sha(target) != want:
                        changed.append(f"{rel} has changed")
                except OSError:
                    changed.append(f"{rel} is missing")
            if changed:
                f.add(PROBLEM, f"The scheduled job {name} will not run: {changed[0]} since it was switched on. "
                               "Look at what changed. If you want the change, press Switch on again on the "
                               "job's tile in the Moblee app.", "F74")
            else:
                f.add(OK, f"The scheduled job {name} runs only while its files are as they were when it was "
                          "switched on, and they are.")
            continue
        real_apps = os.path.realpath(apps) + os.sep
        runs_here = any(os.path.realpath(a).startswith(real_apps) for a in args[1:] if a.startswith("/"))
        if runs_here:
            f.add(LOOK, f"The scheduled job {name} runs without a check on its files, so a change made in "
                        "the wiki without asking would run on its next turn. Run the Moblee update again, "
                        "which pins it as it stands, or press Switch on again on its tile in the Moblee "
                        "app.", "F74")


# (v0.9.1) The commit gate refuses a commit when one of the always-loaded files
# is over its cap, and it refuses EVERY commit in the vault, not only Moblee's.
# Nothing told an owner they were near the line: the first they knew was a
# refusal with a rule name in it, which is what happened on 21 September 2026.
# The figures match scripts/vault-gate.py and scripts/lint-v2.py; a vault whose
# copy of the gate is older may still hold a lower cap, and this says so.
WEIGHT_CAPS = (("wiki/_context.md", 12000), ("wiki/Index.md", 8000))
INSTRUCTION_CAP = 16000


def check_weights(f: Findings, vault: Path | None) -> None:
    """How near the always-loaded files are to the size the commit gate allows."""
    if vault is None:
        return
    rules = None
    for name in ("CLAUDE.md", "AGENTS.md"):
        p = vault / name
        if p.is_file() and not p.is_symlink():
            rules = (name, INSTRUCTION_CAP)
            break
    checks = list(WEIGHT_CAPS) + ([rules] if rules else [])
    over, near = [], []
    rules_told = False
    for rel, cap in checks:
        p = vault / rel
        if not p.is_file():
            continue
        try:
            tok = len(p.read_text(errors="replace")) // 4
        except OSError:
            continue
        if tok > cap:
            over.append(f"{rel} at about {tok:,} tokens, over its {cap:,}")
            if rules and rel == rules[0]:
                rules_told = True
        elif cap - tok < 1000:
            near.append(f"{rel} at about {tok:,} tokens, within {cap - tok:,} of its {cap:,}")
            # A "near" line is only printed when nothing is over, so the rules
            # file's figure only counts as told when it will really be shown.
            if rules and rel == rules[0] and not over:
                rules_told = True
        if rules and rel == rules[0] and not rules_told:
            # (v0.9.4) The rules file's own figure is said whether it is near
            # the line or not. It is the file v0.9.4 set out to shorten, so an
            # owner who wants to know whether that worked should not have to
            # guess.
            #
            # It is said ONCE. This used to go out as an OK even when the file
            # was over its cap, one line above the PROBLEM saying so, so the
            # owner read "here is the figure, all well" and then "every commit
            # in this vault is refused": two answers to one question, the
            # reassuring one first. Where the file is over the line, or near it
            # with nothing else over, the PROBLEM or LOOK below carries the same
            # figure and the same cap, so nothing is lost by staying quiet here.
            f.add(OK, f"{rel}, which your assistant reads at the start of every session, is about "
                      f"{tok:,} tokens, against a cap of {cap:,}.")
            rules_told = True
    if over:
        f.add(PROBLEM,
              "A file your assistant reads at every session is over the size the commit gate allows ("
              + "; ".join(over) + "). While it is, every commit in this vault is refused, not only "
              "Moblee's. Ask your assistant to shorten it: move the parts you rarely need into a page "
              "of their own and link to it.",
              "F30")
    elif near:
        f.add(LOOK,
              "A file your assistant reads at every session is close to the size the commit gate allows ("
              + "; ".join(near) + "). Over the line, every commit in this vault is refused. Worth "
              "shortening before that happens.",
              "F30")
    elif checks:
        f.add(OK, "The files your assistant reads at every session are well within their size caps.")


# (v0.9.4) In v0.9.4 the rules file was cut from about 9,000 tokens to about
# 3,700, and the updater brings an existing owner's file down with it: it
# replaces the sections Moblee wrote and drops the ones whose content moved to a
# page of its own. It only touches a section the owner has not written in. That
# is right, but it means two owners can run the same update and end up with
# files of very different length, and the one left with a long file deserves to
# be told why rather than left wondering. This says so, by name, and says what
# it means. It is worked out fresh here, by asking the updater's own engine what
# it WOULD do to the file as it stands: reading whatever the last run happened
# to print would go stale the moment the owner edited the file again.
def owner_sections(engine, path: Path) -> list:
    """The sections of a rules file that Moblee never wrote, as (heading, how
    many tokens it is). Worked out with the updater's own reader, so a heading
    inside a fenced code block is content here too, and a section Moblee once
    used a different heading for still counts as Moblee's. Tokens are characters
    divided by four, the same count the commit gate uses."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.split("\n")
        heads = engine.heading_lines(lines)
        moblees = {engine.heading_key(n)
                   for heading, aliases, _action, _page in engine.SECTIONS
                   for n in (heading, *aliases)}
    except Exception:
        return []
    mine = []
    for n, i in enumerate(heads):
        end = heads[n + 1] if n + 1 < len(heads) else len(lines)
        heading = lines[i][3:].strip()
        if engine.heading_key(heading) in moblees:
            continue
        mine.append((heading, len("\n".join(lines[i:end])) // 4))
    return mine


def check_rules_sections(f: Findings, vault: Path | None, pack: Path | None) -> None:
    if vault is None:
        return
    if pack is None:
        return                       # already reported as F31; nothing to add
    engine_path = pack / "scripts" / "patch-claude-md.py"
    if not engine_path.is_file():
        return
    try:
        spec = importlib.util.spec_from_file_location("patch_claude_md", engine_path)
        engine = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(engine)
        path, plan = engine.review(vault)
    except Exception:                # an older or half-copied pack: say nothing
        return
    if plan is None:
        return                       # no rules file; other checks report that
    name = path.name
    # (v0.9.4) Two very different states set plan.untouched, and until now both
    # were told to the owner in the same words. One is about their file: none of
    # its sections is still Moblee's wording. The other is about this Mac:
    # Moblee's own copy of the rules file is not in the folder being read, so
    # there is nothing to compare against and the question was never asked. An
    # owner with a half-copied pack was being told they had edited every section
    # of their own file, which is a statement about their writing made on no
    # evidence at all. The engine's own test decides which it is.
    if plan.untouched:
        try:
            have_template = bool(engine.load_template()[0])
        except Exception:
            have_template = False
        if not have_template:
            f.add(UNSEEN,
                  f"Whether {name} was shortened by the update could not be worked out. Moblee's own "
                  f"copy of the rules file is not in the Moblee folder this check-up is reading "
                  f"({tidy(pack)}), so there is nothing to compare yours against. Nothing is wrong "
                  "with your wiki, and nothing here says anything about what you have written. To "
                  "find out, run the check-up from a complete Moblee folder — go to where Moblee was "
                  "downloaded and run python3 scripts/moblee-doctor.py — or put that folder's path "
                  "back in ~/.config/moblee/package-path.")
            return
        f.add(LOOK,
              f"{name} was not shortened by the last update, and will not be by the next one. None "
              "of its sections still match what Moblee wrote, so Moblee will not rewrite any of "
              "them or take anything out: every word in that file is treated as yours. The safety "
              "rules are still kept up to date, because an update adds a rule it is missing without "
              "changing anything else. Nothing is wrong with it. It does mean the file stays as long "
              "as it is, and your assistant reads it at the start of every session. If you would "
              "like it shorter, ask your assistant to shorten it.",
              "F40")
        return
    if plan.skipped:
        named = ", ".join(plan.skipped)
        f.add(LOOK,
              f"Some parts of {name} are not shortened when Moblee updates, because you have written "
              f"in them: {named}. Moblee never rewrites a part of that file you have changed, so your "
              "words stay, and the safety rules are still kept up to date, because an update adds a "
              "rule that is missing without changing anything else. It does mean those parts keep "
              "their old, longer wording, and your assistant reads the whole file at the start of "
              "every session. Either ask your assistant to shorten them, or leave them; both are fine.",
              "F40")
    elif plan.owned_seen:
        # (v0.9.4) plan.owned_seen counts only the sections Moblee wrote, so a
        # file holding all thirteen of them AND two long sections of the owner's
        # own used to be called "Moblee's own wording throughout" — of a file
        # measured at more than twice the length the release promises, over half
        # of it the owner's. This check exists to explain why a file stays long,
        # and that answer got it exactly backwards for the one owner who needed
        # it. The file itself is read here and its own sections are named.
        mine = owner_sections(engine, path)
        if mine:
            total = sum(tok for _h, tok in mine)
            named = ", ".join(f"\"{h}\"" for h, _t in mine[:5])
            if len(mine) > 5:
                named += f", and {len(mine) - 5} more"
            f.add(OK,
                  f"Every part of {name} that Moblee wrote is still Moblee's own wording, so updates "
                  "keep those parts short for you. The file also holds "
                  f"{things(len(mine), 'section', 'sections')} of "
                  f"your own ({named}), about {total:,} tokens of it. Moblee never touches those, so "
                  "they are why the file is the length it is, and shortening it means shortening "
                  "them. Your assistant can do that for you if you ask; nothing is wrong as it is.")
        else:
            f.add(OK, f"{name} is Moblee's own wording throughout, so updates keep it short for you.")


# --- The privacy sweep -------------------------------------------------------
# (v0.9.4) Secrets left in the wiki. A wiki is synced, committed, and often
# copied somewhere else again, so a secret written into a page once is in
# several places within the hour. This is not a worry made up at a desk: in the
# September clinic rounds an owner's own assistant wrote wallet recovery phrases
# into a page in plain words, and they sat in the synced wiki until a clinic
# report happened to mention them.
#
# The sweep reports the FILE, the LINE and the KIND of secret. It never prints
# the secret, and never any part of it: not on the screen, not in the JSON, not
# in the report file. It changes nothing, moves nothing and removes nothing; the
# owner takes the secret out by hand and changes it.
#
# Each pattern below is built from two pieces joined together, so that this
# file does not match itself and report the check-up as a leak.
PRIVACY_CRITICAL = [
    ("a private key", re.compile("-----BEGIN " + r"(?:[A-Z0-9]+ )*PRIVATE KEY-----")),
    ("an Amazon cloud access key", re.compile(r"\bAKIA" + r"[0-9A-Z]{16}\b")),
    ("a GitHub token", re.compile(r"\bgh[pousr]_" + r"[A-Za-z0-9]{36,}\b")),
    ("a GitHub token", re.compile(r"\bgithub_" + r"pat_[A-Za-z0-9_]{60,}")),
    ("a key for Claude", re.compile(r"\bsk-" + r"ant-[A-Za-z0-9_\-]{30,}")),
    ("a key for ChatGPT", re.compile(r"\bsk-" + r"(?!ant-)(?:proj-)?[A-Za-z0-9_\-]{40,}")),
    ("a Slack token", re.compile(r"\bxox" + r"[abprs]-[A-Za-z0-9-]{20,}")),
    # The run after AIza is 35 characters and may end in a dash. A "\b" here
    # would then have nothing to sit between — a dash and the space after it are
    # both non-word characters — so a real key ending in a dash went unseen. The
    # lookahead says what was meant: the run stops here and is no longer.
    ("a Google key", re.compile(r"\bAIza" + r"[0-9A-Za-z_\-]{35}(?![0-9A-Za-z_\-])")),
    ("a Stripe live key", re.compile(r"\b[sr]k_" + r"live_[0-9A-Za-z]{20,}")),
    ("a voice-service key", re.compile(r"\bsk_" + r"[0-9a-f]{48}\b")),
    ("a Tailscale key", re.compile(r"\btskey-" + r"[a-z]+-[A-Za-z0-9]{10,}")),
    # Same again: the run may end in a dash, so the end of it is said with a
    # lookahead rather than with "\b".
    ("a Telegram bot token", re.compile(r"\b\d{8,10}:" + r"AA[A-Za-z0-9_\-]{33}(?![A-Za-z0-9_\-])")),
]
PRIVACY_REVIEW = [
    ("a sign-in token", re.compile(r"\beyJ" + r"[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    # Not after "?" or "&": a token in a web address's query is part of a link
    # somebody was sent, not a secret of the owner's. Same line only.
    ("a password or key written into a setting", re.compile(
        r"(?i)(?<![?&\w])(?:pass" + r"word|passwd|api[_\-]?key|secret[_\-]?key|client[_\-]?secret|access[_\-]?token|auth[_\-]?token)\b"
        r"[\"'”]?[ \t]*[:=][ \t]*[\"'”]?([^\s\"'`,;<>”]{6,})")),
]
# A VALUE that says "put yours here" is documentation, not a secret. This is
# read against the matched value and nothing else.
#
# (v0.9.4) It used to be read against the value AND against a sixty-character
# window of whatever was written around it, and that quietly threw real secrets
# away. "<" and ">" were in the pattern, so a line quoted from an email or a
# chat — a markdown blockquote begins "> ", and an address is written
# <someone@example.com> — suppressed the finding; so did the word "your", which
# is the commonest word in English to find near a password ("your bank
# password: ..."). The sweep then said no secrets were found. The value is the
# only thing that can say "put yours here", so the value is the only thing read.
# "<" and ">" are gone from the pattern as well: a value can never hold either,
# because the value pattern above stops at both, so they only ever matched the
# prose.
PRIVACY_PLACEHOLDER = re.compile(
    r"(?i)your|example|xxxx|placeholder|redacted|\.\.\.|\$\{?[A-Z_]+|os\.environ|getenv|keychain|\*\*\*")
# The files the sweep opens. Reading costs time, so this is a list and not
# "everything", but until v0.9.4 it left out the very files a private key is
# normally kept in: a key pasted into a page was found and the key FILE beside
# it was not. .pem, .key and .asc are the usual names for one, .markdown is the
# other spelling of .md, and .canvas is an Obsidian board, which is JSON and can
# hold anything a page can.
#
# .p12 is deliberately NOT here. It is a binary container (PKCS#12, DER), not
# text: the "-----BEGIN ... PRIVATE KEY-----" line the sweep looks for is never
# in one, so opening it would read a file of any size and find nothing.
PRIVACY_TEXT_EXT = {".md", ".markdown", ".txt", ".json", ".canvas", ".py", ".sh", ".zsh", ".bash",
                    ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".plist", ".csv", ".js",
                    ".ts", ".html", ".swift", ".env", ".log", ".pem", ".key", ".asc"}
# Files with no extension at all whose NAME says what they are. An SSH private
# key is called id_rsa (or id_ed25519, and so on) and carries no extension,
# which is why it was stepped over; its public half ends .pub and holds nothing
# secret, so it is left out.
PRIVACY_TEXT_NAMES = {".env", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
                      "id_ecdsa_sk", "id_ed25519_sk"}
PRIVACY_SKIP_DIRS = {".git", "node_modules", ".build", "__pycache__", ".venv", "venv", "backup", "backups"}
PRIVACY_MAX_BYTES = 12_000_000
PRIVACY_ACCEPTED = ".moblee/privacy-accepted.txt"
PRIVACY_SHOW = 20

# Wallet recovery phrases, in two layers.
#
# Layer two, the exact one, needs the 2,048-word English wallet list. Moblee
# does not carry that list, so when it is not on the Mac the check falls back to
# layer one: the SHAPE of a phrase. A run of exactly twelve or exactly
# twenty-four plain lowercase words, every one of them three to eight letters,
# with nothing between them but spaces, line breaks or list numbering. Ordinary
# writing almost never makes that shape, because ordinary sentences are full of
# short words ("a", "of", "to", "is", "in") and of commas and full stops, and
# any one of those ends the run. A shape finding is named as a guess, never as a
# certainty, and when the word list is there it is the word list that decides.
PHRASE_WORD = re.compile(r"[a-z]{3,8}")
PHRASE_NUMBER = re.compile(r"\(?\d{1,2}[.)]\)?")          # "1." "12)" "(3)"
PHRASE_NUMBERED_WORD = re.compile(r"\(?\d{1,2}[.)]([a-z]{3,8})")   # "1.abandon"
PHRASE_LENGTHS = (12, 24)
# The run must also have whole lines to itself, which is how anybody writes a
# recovery phrase down and is not how a sentence is built. A line may hold a
# list marker and a number before its words, and nothing else beside them.
# Without this the shape fired twice on the pack's own writing
# (docs/02-install.md and docs/10-connections.md, both mid-sentence); with it,
# nothing in the pack fires. The rule is applied line by line, so that a line
# of ordinary writing above or below the phrase ends the run rather than being
# swallowed into it: a heading with a word in it ("# A page") used to join the
# twelve words under it and make thirteen, and thirteen is not a phrase, so the
# very shape this looks for went unseen whenever anything was written above it.
PHRASE_MARKERS = ("-", "*", ">", "+")
# Where a 2,048-word English wallet list is read from, if the owner or a later
# Moblee ever puts one there. Named here so the check-up can say where it looked.
BIP39_PATHS = ("scripts/data/bip39-english.txt",)


def privacy_wordlist(vault: Path | None, pack: Path | None) -> tuple[set, str | None]:
    """The 2,048-word English wallet list, if a copy is on this Mac, and where
    it was read from. A file of any other length is not that list and is not
    used: a short or half-written one would confirm nothing and deny nothing."""
    roots = [r for r in (pack, vault) if r is not None]
    env = os.environ.get("MOBLEE_BIP39")
    candidates = [Path(env).expanduser()] if env else []
    candidates += [root / rel for root in roots for rel in BIP39_PATHS]
    for path in candidates:
        try:
            # Lower-cased, because the text it is matched against is lower-cased
            # too (see privacy_in_file). The official list is already lowercase,
            # so this only guards against a copy somebody has re-typed.
            words = {w.strip().lower() for w in path.read_text(encoding="utf-8", errors="ignore").split() if w.strip()}
        except OSError:
            continue
        if len(words) == 2048:
            return words, tidy(path)
    return set(), None


def privacy_own_line(line: str) -> list | None:
    """The plain words a line holds, when it holds nothing else. A list marker
    or a number may come first; after that, only words. None when there is
    anything else on the line at all, because a recovery phrase is written down
    on a line of its own and a sentence never is."""
    chunks = line.split()
    if chunks and chunks[0] in PHRASE_MARKERS:
        chunks = chunks[1:]
    found = []
    for chunk in chunks:
        if PHRASE_NUMBER.fullmatch(chunk):
            continue
        numbered = PHRASE_NUMBERED_WORD.fullmatch(chunk)
        if numbered:
            chunk = numbered.group(1)
        if not PHRASE_WORD.fullmatch(chunk):
            return None
        found.append(chunk)
    return found


def privacy_phrase_runs(text: str, words: set) -> list:
    """Line numbers where twelve or more words of the wallet list stand in a
    row. With the list in hand this is certain, so it is looked for wherever it
    falls, a sentence included."""
    hits = []
    start = count = 0
    for m in re.finditer(r"\S+", text):
        chunk = m.group(0)
        if PHRASE_NUMBER.fullmatch(chunk):
            continue
        numbered = PHRASE_NUMBERED_WORD.fullmatch(chunk)
        if numbered:
            chunk = numbered.group(1)
        if chunk in words:
            if count == 0:
                start = m.start()
            count += 1
            continue
        if count >= 12:
            hits.append(text.count("\n", 0, start) + 1)
        count = 0
    if count >= 12:
        hits.append(text.count("\n", 0, start) + 1)
    return hits


def privacy_phrase_lines(text: str, words: set) -> list:
    """Line numbers where a run of words has the shape of a wallet recovery
    phrase. With the word list, the words must all be in it and the run must be
    twelve or more long, which is certain. Without it, the run must be exactly
    twelve or exactly twenty-four words long and must have its lines to itself,
    which is a guess."""
    if words:
        return privacy_phrase_runs(text, words)
    hits, run = [], []
    first = 0

    def is_phrase() -> bool:
        # A word said three times or more is writing of some other kind, not a
        # phrase. Twelve lines of a program's opening ("import time", "import
        # sys", ... ) have exactly the shape this looks for, and "import" gives
        # them away. Two of a kind is left alone: a wallet phrase may repeat a
        # word once, and three of a kind in twelve words drawn from 2,048 comes
        # up about once in two thousand phrases.
        return (len(run) in PHRASE_LENGTHS
                and max(run.count(w) for w in set(run)) < 3)

    for number, line in enumerate(text.split("\n"), start=1):
        on_line = privacy_own_line(line)
        if not on_line:            # a blank line, or a line with other writing on it
            if is_phrase():
                hits.append(first)
            run = []
            continue
        if not run:
            first = number
        run += on_line
    if is_phrase():
        hits.append(first)
    return hits


# (v0.9.4) A finding and an owner's note about it are compared in this reduced
# form, not character for character. The kinds are sentences — "a run of words
# shaped like a wallet recovery phrase" is forty-eight characters — and the
# owner writing them out is a person who does not read much, typing by hand into
# a text file with nothing checking them. An exact match turns one capital
# letter, one double space or one full stop into a check-up that goes on
# shouting with nothing on screen saying why. Forgiving the case, the spacing,
# the trailing full stop and the leading "a"/"an"/"the" cannot confuse one kind
# with another, because every kind the sweep names is still different from every
# other after that; so it costs nothing and saves the owner the one thing they
# are least able to do.
PRIVACY_ARTICLES = ("a ", "an ", "the ")


def privacy_key(path: str, kind: str) -> tuple[str, str]:
    """A finding's path and kind, reduced to the form they are compared in."""
    p = " ".join(str(path).replace("\\", "/").split()).strip().casefold()
    while p.startswith("./"):
        p = p[2:]
    p = p.strip("/")
    k = " ".join(str(kind).split()).casefold().strip(" .")
    for article in PRIVACY_ARTICLES:
        if k.startswith(article):
            k = k[len(article):]
            break
    return p, k


def privacy_accepted(vault: Path) -> set:
    """Findings the owner has looked at and decided to keep, one to a line in
    the wiki's own .moblee/privacy-accepted.txt as "path | kind | why". They
    are counted apart and are not reported again. The path and the kind are
    matched in the reduced form above, so capitals and spacing need not be
    copied exactly."""
    taken = set()
    try:
        lines = (vault / PRIVACY_ACCEPTED).read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return taken
    for line in lines:
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 2 and parts[0] and not parts[0].startswith("#"):
            taken.add(privacy_key(parts[0], parts[1]))
    return taken


def privacy_in_file(text: str, words: set) -> list:
    """Every secret this file holds, as (how bad, what kind, which line). The
    matched text is read to decide, and then dropped; it is never returned."""
    found = []
    for kind, rx in PRIVACY_CRITICAL:
        for m in rx.finditer(text):
            found.append(("critical", kind, text.count("\n", 0, m.start()) + 1))
    for kind, rx in PRIVACY_REVIEW:
        for m in rx.finditer(text):
            value = m.group(1) if m.groups() else m.group(0)
            # The value alone decides. What is written around it is the owner's
            # prose, and prose is not evidence either way: see the note beside
            # PRIVACY_PLACEHOLDER for the secrets the old window let through.
            if PRIVACY_PLACEHOLDER.search(value):
                continue
            # Inside a web address: part of a link, not a secret of the owner's.
            word_start = max(text.rfind(c, 0, m.start()) for c in " \t\n(\"'")
            if "://" in text[word_start + 1:m.start()]:
                continue
            # A value that is only letters is a name in a piece of code or a
            # word in a sentence, not a password.
            if re.fullmatch(r"[A-Za-z_.]+\)?", value):
                continue
            found.append(("review", kind, text.count("\n", 0, m.start()) + 1))
    # (v0.9.4) Lower-cased for both layers, not just the shape one. The word
    # list holds 2,048 lowercase words, so a phrase written "Abandon Ability
    # Able ..." matched none of them and the exact layer found nothing at all —
    # while the check-up said in the same breath that the wallet-phrase check
    # was exact. Installing the word list therefore LOST detections under a
    # claim of certainty. Lower-casing keeps the line numbers as they are,
    # because it changes no line breaks.
    for ln in privacy_phrase_lines(text.lower(), words):
        found.append(("critical" if words else "review",
                      "a wallet recovery phrase" if words else
                      "a run of words shaped like a wallet recovery phrase", ln))
    return found


def same_folder(one: Path, other: Path) -> bool:
    """Whether two paths are the same folder, links followed."""
    try:
        return one.resolve() == other
    except OSError:
        return False


def in_git(vault: Path) -> bool:
    """Whether the wiki is kept in git at all. A folder that is not a git
    repository and a git that would not answer are two different things to tell
    an owner, and until this was asked they were told as one."""
    code, out = run(["git", "-C", str(vault), "rev-parse", "--is-inside-work-tree"])
    return code == 0 and out.strip() == "true"


def remote_hosts(vault: Path) -> list | None:
    """The web addresses the wiki's history is sent to, by host. An empty list
    when it is kept in git and sent nowhere. None when git would not answer,
    which is also what a folder that is not a git repository gives."""
    code, out = run(["git", "-C", str(vault), "remote", "-v"])
    if code != 0:
        return None
    hosts = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        url = parts[1]
        if url.startswith(("/", ".", "~")):
            hosts.add("a folder on this Mac")
            continue
        m = re.match(r"(?:[A-Za-z][A-Za-z0-9+.\-]*://)?(?:[^@/\s]+@)?([^/:\s]+)", url)
        if m:
            hosts.add(m.group(1))
    return sorted(hosts)


def check_privacy(f: Findings, vault: Path | None, pack: Path | None) -> None:
    if vault is None:
        return
    words, list_from = privacy_wordlist(vault, pack)
    accepted = privacy_accepted(vault)
    try:
        me = Path(__file__).resolve()
    except OSError:
        me = None
    # Moblee's own folder is sometimes kept inside the wiki (outputs/moblee),
    # and it is not the owner's writing: it is Moblee's, the same on every Mac,
    # and it carries invented secrets on purpose, in the file that tests this
    # very sweep. Reading them back as the owner's would be crying wolf, so the
    # folder is stepped over and the check-up says so.
    pack_inside = None
    try:
        if pack is not None and pack.resolve() != vault.resolve() and pack.resolve().is_relative_to(vault.resolve()):
            pack_inside = pack.resolve()
    except (OSError, ValueError):
        pack_inside = None
    critical, review, taken = [], [], []
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(vault):
        here = Path(dirpath)
        dirnames[:] = [d for d in dirnames if d not in PRIVACY_SKIP_DIRS
                       and not (pack_inside is not None and same_folder(here / d, pack_inside))]
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if p.suffix.lower() not in PRIVACY_TEXT_EXT and name.lower() not in PRIVACY_TEXT_NAMES:
                continue
            try:
                if p.is_symlink() or (me is not None and p.resolve() == me):
                    continue
                if p.stat().st_size > PRIVACY_MAX_BYTES:
                    continue
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            scanned += 1
            try:
                rel = str(p.relative_to(vault))
            except ValueError:
                rel = p.name
            seen = set()
            for level, kind, ln in privacy_in_file(text, words):
                if (level, kind, ln) in seen:
                    continue
                seen.add((level, kind, ln))
                entry = f"{rel} line {ln}: {kind}"
                if privacy_key(rel, kind) in accepted:
                    taken.append(entry)
                elif level == "critical":
                    critical.append(entry)
                else:
                    review.append(entry)

    def listed(entries: list) -> str:
        shown = "; ".join(entries[:PRIVACY_SHOW])
        if len(entries) > PRIVACY_SHOW:
            shown += f"; and {len(entries) - PRIVACY_SHOW} more"
        return shown

    mode = (f"The wallet-phrase check is exact: it is reading the 2,048-word list at {list_from}."
            if words else
            "There is no copy of the 2,048-word wallet list on this Mac, so a recovery phrase is "
            "judged by its shape alone: anything named below is a guess and not a certainty.")
    stepped = (f" Moblee's own folder ({tidy(pack_inside)}) is inside the wiki and was stepped over: "
               "it holds Moblee's files rather than yours." if pack_inside is not None else "")
    f.add(OK, f"Privacy sweep: {things(scanned, 'file', 'files')} in the wiki "
              f"{'was' if scanned == 1 else 'were'} read for secrets left in them. "
              "The file and the line are named; the secret itself is never printed, here or in a "
              f"report, and nothing was changed.{stepped} {mode}")
    no_names = ("The file and the line of each are on the screen when you run the check-up; they "
                "are page titles, so they are left out of a report you may send on.")
    if critical:
        advice = (" Take each one out of the page by hand and change the secret itself, because the "
                  "old one is in the wiki's history as well. A secret you have looked at and decided "
                  f"to keep goes in {PRIVACY_ACCEPTED} in the wiki, one to a line, as "
                  "\"path | kind | why\", and is then counted apart. Copy the file and the kind from "
                  "the line above; capitals and spacing do not have to match.")
        f.add(PROBLEM,
              f"{things(len(critical))} in the wiki {'looks' if len(critical) == 1 else 'look'} like a live secret: " + listed(critical) + "." + advice,
              "F41",
              f"{things(len(critical))} in the wiki {'looks' if len(critical) == 1 else 'look'} like a live secret. " + no_names + advice)
    if review:
        advice = (" These are often harmless: a line in a page about how something is set up, an "
                  "example, a word in a piece of writing. Read each one before doing anything. "
                  f"One you decide to keep goes in {PRIVACY_ACCEPTED} in the wiki, one to a line, as "
                  "\"path | kind | why\". Copy the file and the kind from the line above; capitals "
                  "and spacing do not have to match.")
        f.add(LOOK,
              f"{things(len(review))} in the wiki {'is' if len(review) == 1 else 'are'} worth a look: " + listed(review) + "." + advice,
              "F42",
              f"{things(len(review))} in the wiki {'is' if len(review) == 1 else 'are'} worth a look. " + no_names + advice)
    if taken:
        f.add(OK, f"{things(len(taken), 'finding was', 'findings were')} looked at before and kept on "
                  f"purpose, so {'it is' if len(taken) == 1 else 'they are'} not counted.")
    if not critical and not review:
        f.add(OK, "No secrets were found in the wiki.")
    hosts = remote_hosts(vault)
    if hosts is None:
        # Three different things, and they were once told as one. A folder that
        # is not kept in git sends nothing anywhere, and the owner may be told so
        # plainly. A Mac with no git at all, and a git that would not answer,
        # leave the question open, and an open question is not an answer of "no".
        # (0.18.4) And a wiki whose history is lost or damaged is kept in git:
        # check_history says what is wrong with it.
        if (shutil.which("git") is not None and not in_git(vault)
                and not os.path.lexists(vault / ".git") and not history_copy_kept(vault)):
            f.add(OK, "The wiki is not kept in git, so no history is sent anywhere: what is in it "
                      "stays on this Mac.")
        else:
            f.add(OK, "Whether the wiki's history is sent anywhere could not be read from git.")
    elif not hosts:
        f.add(OK, "The wiki's history is sent nowhere: it stays on this Mac.")
    else:
        f.add(LOOK,
              "The wiki's history is sent to " + ", ".join(hosts)
              + ". Anything committed to a repository that is open to the public can be read by "
                "anyone, including a secret taken out of a page afterwards, because the old version "
                "stays in the history. Moblee cannot look over the internet, so it does not know "
                "whether this one is open or private. Check that yourself on "
              + hosts[0] + ", and keep it private.",
              "F43")


def wiki_marks(vault: Path) -> tuple[str, str]:
    """(0.18.4) The wiki's own place, and the mark it goes by in the install
    diary, which holds no names: scripts/wiki-place.py, beside this file, says
    both. Without it there is no mark, and the place is the best that can be
    told from here."""
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location(
            "moblee_wiki_place", Path(__file__).resolve().parent / "wiki-place.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        where = mod.place(vault)
        return where, mod.mark(where)
    except Exception:
        return str(vault.resolve()), ""


def runs_of(lines: list, vault: Path) -> list:
    """(0.18.4) The diary without the runs on another wiki. Each run says which
    it was on a line of its own under its heading, "wiki: " and the wiki's
    mark; a run from before that says nothing, and is read as it always was.
    Where this wiki's own mark cannot be made, whose a marked run is cannot be
    told, and it is left out: no word of it rather than a wrong one."""
    kept, block, mark = [], [], wiki_marks(vault)[1]

    def of_this_wiki() -> bool:
        for line in block[1:]:
            if "===" in line:
                break
            said = re.fullmatch(r"(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d  )?wiki: (.+)", line)
            if said:
                return said.group(1) == mark
        return True
    for line in lines + ["begins ==="]:
        if "begins ===" in line:
            if of_this_wiki():
                kept += block
            block = []
        block.append(line)
    return kept


def check_diary(f: Findings, vault: Path | None = None) -> None:
    diary = CONFIG / "install-diary.txt"
    if not diary.exists():
        return
    lines = diary.read_text(errors="replace").splitlines()
    if vault is not None:
        lines = runs_of(lines, vault)
    begins = [i for i, l in enumerate(lines) if "begins ===" in l]
    # (0.18.4) An installer that met a wiki on a newer Moblee stopped before it
    # did anything, and wrote that it had not started. The last run is then the
    # one before it.
    while begins and any("install not started ===" in l for l in lines[begins[-1]:]):
        lines = lines[:begins.pop()]
    if not begins:
        return
    last_begin = begins[-1]
    what = "update" if "update begins" in lines[last_begin] else "install"
    tail = lines[last_begin:]
    # (v0.9.1) An update whose files all landed but whose closing commit git
    # refused. It did reach the end, so saying "did not finish" would be wrong,
    # and saying "ran to the end" is what left a real owner believing a staged,
    # uncommitted update was done. It is its own finding, with its own words.
    if any("NOT COMMITTED" in l for l in tail):
        # (0.18.4) or whose closing commit was never made: a lock in the way, say
        refused = next((l for l in tail if "REFUSED" in l or "NOT MADE" in l), "")
        detail = tidy(refused.split("  ", 1)[-1]) if refused else "the closing commit was refused"
        said = f"The last {what} put every file in place but was not committed: {detail}"
        if "NOT MADE: " in refused:
            # The diary's line is written for a helper. The owner gets the
            # reason alone, in the words the update ended with.
            why = refused.split("NOT MADE: ", 1)[1].strip().rstrip(".")
            said = (f"The last {what} put every file in place, but could not save them in the wiki's history: "
                    f"{why}.")
        # The update leaves the wiki on the version it had until it is saved, so
        # the app goes on offering it, and running it again is what ends this.
        # An update from before 0.18.4 did not, and there is nothing to run.
        came = next((m for m in (re.search(r"  from version ([\d.]+) to ([\d.]+);", l) for l in tail) if m), None)
        # A save that was only still running needs nothing but the update run
        # again, which its reason says already.
        busy = "run the update again" in said
        again = ""
        if vault is not None and came and came.group(1) != came.group(2) and wiki_version(vault) == came.group(1):
            again = ((" Until it has been run again" if busy else
                      " Then run the update again, which finishes the job. Until then")
                     + f" the wiki stays on Moblee {came.group(1)}, and the Moblee app goes on offering the update.")
        ask = (" There is nothing to mend." if busy else
               f" Ask your assistant: \"the Moblee {what} did not commit, please look and commit it\".")
        f.add(PROBLEM, f"{said} Your pages were not touched.{ask}{again}",
              "F34", sendable=f"The last {what} is in place but not saved in the wiki's history.")
    elif any("finished ===" in l for l in tail):
        f.add(OK, f"The last {what} ran to the end.")
    else:
        stopped = next((l for l in tail if "stopped during" in l or "FAILED" in l), "it did not reach the end")
        f.add(LOOK, f"The last {what} did not finish: " + tidy(stopped.split("  ", 1)[-1]),
              "F35")


# (v0.9.4) Ordinary words a folder of notes gets called. A wiki folder with one
# of these names gives nothing away about who owns it, so a report leaves it as
# it is; see anon() below for why that matters.
GENERIC_VAULT_NAMES = {"wiki", "wikis", "notes", "notebook", "notebooks", "vault", "vaults",
                       "obsidian", "documents", "docs", "knowledge", "brain", "second brain"}


def anonymiser(vault: Path):
    """The function a report's lines are passed through, so that nothing in one
    says who the owner is.

    The wiki's folder is usually named after its owner, so neither its path nor
    its bare name is sent on. The bare name is the awkward half, and until
    v0.9.4 it was replaced as a plain substring wherever it appeared: a wiki
    folder called "Wiki" or "Notes" — and plenty are — turned every ordinary
    sentence in the report into nonsense ("what is in the <wiki> stays on this
    Mac"), and "Wiki" inside "Wikipedia" went the same way. Two rules mend that
    without letting a name through. A name that is an ordinary word for a folder
    of notes reveals nobody, so it is left alone; any other name is replaced,
    but only where it stands as a whole word and never inside a longer one."""
    here = str(vault)
    short = tidy(vault)
    name = vault.name
    bare = (None if name.casefold() in GENERIC_VAULT_NAMES
            else re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)"))

    def anon(text: str) -> str:
        out = str(text).replace(here, "<wiki>").replace(short, "<wiki>")
        return bare.sub("<wiki>", out) if bare is not None else out

    return anon


# ---------------------------------------------------------------- health card
# (v0.9.6) The one-screen summary for whoever helps the owner. Somebody else is
# usually the one who is good with computers -- a relative, a neighbour -- and
# that person wants neither forty findings nor a look inside the owner's wiki.
# They want one screen: is it healthy, what is wrong, what do I do.
#
# The card is a second way of PRINTING the check-up and never a second reading
# of the Mac. Every line on it is a row the check-up has already raised, and the
# headline is chosen by card_facts() from those same rows, so the card cannot
# call a wiki healthy while the findings say otherwise. The screen's closing
# summary calls card_facts() too, which is what stops the two drifting apart.
#
# One screen means a Terminal window as macOS opens one: 24 lines of at most 78
# characters. build_card() holds to both by dropping findings from the lists
# until the card fits, and the card then says how many it dropped and where the
# rest are, so nothing is ever cut in silence.
CARD_WIDTH = 78
CARD_LINES = 24
# Two different limits, and both are meant. CARD_LINES is the hard ceiling and
# is enforced by the loop at the end of build_card(). CARD_PROBLEMS is a
# judgement: five is as many things as one person can take in and act on at a
# sitting, and a helper handed thirteen would put the card down. So the card
# lists five, however much room is left, and says how many it is not showing and
# where every one of them is written out in full.
CARD_PROBLEMS = 5
CARD_UNSEEN = 2
CARD_MOST_ACTIONS = 4    # every action the card can offer, so none is ever dropped
CARD_MIN_SENTENCE = 20   # a "sentence" shorter than this is a numbered step or an abbreviation
CARD_ROOM = CARD_WIDTH - 7   # what is left of a line after the "  F01  " that starts it
CARD_TITLE = "Moblee health card"
# (v0.9.6) "What to look at" and not "What is wrong". The check-up has two levels
# under this heading and they do not mean the same thing: a PROBLEM is wrong, a
# LOOK is worth looking at. Calling both "wrong" overstated every LOOK, and one
# of them — F40, a deliberately reassuring line whose own words are "Nothing is
# wrong with it" — was being handed to a helper under the heading "What is
# wrong", counted in "N things are wrong", with the reassurance cut off the end
# for room. Worst first is still the order, and the field-guide code beside each
# line is where the severity is. This also makes the card agree with the app's
# own sentence, which already says "N things to look at".
CARD_WRONG_HEAD = "What to look at, worst first. The code is its entry in the field guide."
CARD_UNSEEN_HEAD = "What could not be checked. Not a fault: the check could not look."
CARD_NEXT_HEAD = "What to do next"
CARD_FOOTER = "Safe to show anyone: no page names, nothing from inside the wiki."
CARD_ORDER = {PROBLEM: 0, LOOK: 1}
# Words that lead on to the rest of a sentence and say nothing standing alone: a
# shortened line never ends on one, so that what is left reads as a statement
# (see card_line()). "not" and "no" are deliberately absent. Dropping a negation
# turns a finding into its own opposite, and the loop stops at the first word it
# does not know, so a "not" also shields everything before it.
CARD_DANGLING_WORDS = {"so", "and", "but", "because", "which", "where", "that", "or",
                       "as", "if", "when", "while", "since", "though", "unless", "than",
                       "to", "of", "in", "on", "for", "with", "from", "by", "at",
                       "the", "a", "an", "be", "been", "is", "are", "was", "were",
                       "has", "have", "had",
                       # (v0.9.6) The modals and the pointing words. Without
                       # these the very first line of a real card ended "so
                       # nothing can...", which is exactly what the list above
                       # exists to stop; the list had every linking word except
                       # the ones English actually breaks on. Found by a cold
                       # read of a real card rather than by the tests, which
                       # shorten one made-up sentence and never ask whether what
                       # is left reads as a statement.
                       "can", "could", "will", "would", "may", "might", "must",
                       "shall", "should", "do", "does", "did", "this", "these",
                       "those", "it", "its", "their", "there", "into", "onto",
                       "about", "then"}
CARD_LEAST_LINE = 25   # never strip a line down past this, however it ends


def dangling(word: str) -> bool:
    """Whether a shortened card line may end on this word.

    The list above holds the linking words. This adds the possessives, which no
    list can hold: a real card line ended "…is not registered as its Stop hook:
    Moblee's", and a possessive with nothing after it is the plainest kind of
    half-sentence there is. Any word ending in an apostrophe-s is one, whoever
    it names; "it's" is not Moblee's prose anywhere."""
    plain = word.lower().strip(",;:")
    return plain in CARD_DANGLING_WORDS or plain.endswith(("'s", "’s"))
# (v0.9.6) Words that open a clause which cannot stand by itself. Where a
# shortened line's last comma is followed by one of these, the clause after it
# goes; see card_line(). Narrower than CARD_DANGLING_WORDS on purpose: this one
# throws away whole clauses, so it holds only words that really do begin one.
CARD_CLAUSE_OPENERS = {"so", "and", "but", "because", "which", "where", "or",
                       "as", "if", "when", "while", "since", "though", "unless",
                       "then", "though", "whereas"}

# The word "healthy" belongs to one of these and only one. A wiki that could not
# be looked at everywhere is not given a clean bill: a helper told "healthy"
# when the check could not see would go away believing something untrue.
CARD_HEADLINES = {
    "healthy": "This wiki looks healthy. Nothing was found to be wrong.",
    "unchecked": "Nothing was found to be wrong, but {unseen} could not be checked, "
                 "so this is not a clean bill.",
    "unwell": "This wiki needs attention: {bad}.",
}
# What {bad} is filled with; see CARD_WRONG_HEAD for why it is not "wrong".
CARD_BAD_ONE, CARD_BAD_MANY = "thing to look at", "things to look at"


def things(n: int, one: str = "thing", many: str = "things") -> str:
    """`1 thing`, `4 things`. The card is written for somebody who does not read
    much, and `4 thing(s)` is a programmer's shortcut for not choosing: it asks
    the reader to do the choosing instead. The pack's own rules file tells every
    assistant to use plain words, so the pack's own screens had better."""
    return f"{n} {one if n == 1 else many}"

# A secret in a page is the owner's own job and the urgent one, so it is said
# first when the sweep has found one. The softer half of the sweep is a separate
# action, because "worth a look" often turns out to be an example or a note and
# telling a helper to change it would be telling them something untrue.
CARD_SECRET_CODE = "F41"
CARD_MAYBE_CODE = "F42"
# The findings the Moblee app can put right with a button of its own: the
# missing rules and guard it offers Put back for, and the older wiki it offers the
# update for. Naming the button is the one concrete step a helper can take
# without reading anything.
CARD_APP_CODES = ("F01", "F02", "F11", "F27", "F28")
# (0.18.4) On a wiki newer than this Mac's Moblee the app offers neither, only
# its own update, so the card says where that is instead.
NEWER_WIKI_TAG = "wiki-newer"


def card_facts(rows: list) -> tuple[str, list, list]:
    """The one place the findings are divided into what is wrong and what could
    not be checked, and the one place the verdict is settled.

    Both the screen's closing summary and the health card read their answer from
    here, so neither can say something the other contradicts. A wiki is called
    healthy only when both lists are empty, which is what makes the card's
    headline a consequence of the findings rather than a judgement of its own."""
    bad = [r for r in rows if r["level"] not in (OK, UNSEEN, UNSURE)]
    unseen = [r for r in rows if r["level"] in (UNSEEN, UNSURE)]
    state = "unwell" if bad else ("unchecked" if unseen else "healthy")
    return state, bad, unseen


def card_hub(rows: list) -> str:
    """(v0.13.0) The one line the card carries about the group's Hub: which Hub
    and which version of its page, from the row check_hub tagged. Empty when the
    wiki has not joined one, so a wiki outside any Hub is never told about it.
    A Hub fault is a finding and is listed with the others, not here."""
    tagged = [r for r in rows if r.get("tag") == "hub-version" and r["level"] == OK]
    # The sendable wording: the card is what gets sent on, and carries no name.
    return (tagged[0].get("sendable") or tagged[0]["text"]) if tagged else ""


def card_saving(rows: list) -> str:
    """The one line the card and the app's check-up screen carry about the wiki
    saving itself after every reply.

    Read from the rows the check-up tagged and from nothing else, so this stays
    a way of printing a finding rather than a second reading of the Mac. Every
    assistant the wiki is used with has to be saving for the answer to be yes;
    one that cannot be told of makes it neither yes nor no. An empty string
    where the check-up said nothing on the matter — no wiki was found — so that
    the card never answers a question that was not asked."""
    tagged = [r for r in rows if r.get("tag") == SAVING_TAG]
    if not tagged:
        return ""
    if any(r["level"] in (LOOK, PROBLEM) for r in tagged):
        return SAVING_NO
    if any(r["level"] in (UNSEEN, UNSURE) for r in tagged):
        return SAVING_UNSURE
    return SAVING_YES


def card_line(row: dict, anon, room: int = CARD_ROOM) -> str:
    """One finding, in one line, with nothing in it from inside the wiki.

    The sendable wording is taken wherever the check-up wrote one. That is the
    finding without the file names, and a file name in a wiki is a page title,
    which is exactly what the card must not carry; the privacy sweep is the
    check that needs it. Only the first sentence is kept, the rest of a finding
    being its advice, and a sentence too long for the line is cut at a word and
    ended with "...", so that the shortening is plain to see. The field-guide
    code beside it is where the whole story is."""
    text = " ".join(anon(row.get("sendable") or row["text"]).split())
    cut = len(text)
    for m in re.finditer(r"\.(?=\s|$)", text):
        if m.start() >= CARD_MIN_SENTENCE:
            cut = m.start() + 1
            break
    first = text[:cut].strip()
    if len(first) > room:
        short = first[:room - 3].rstrip(" ,;:")
        if " " in short:
            short = short.rsplit(" ", 1)[0]
        # A line ending "so..." or "because..." tells the reader nothing it did
        # not already say, and reads as though the card broke off mid-thought.
        # Dropping the linking word leaves a whole statement behind.
        while (" " in short and len(short) > CARD_LEAST_LINE
               and dangling(short.rsplit(" ", 1)[1])):
            short = short.rsplit(" ", 1)[0]
        # (v0.10.0) A bracket opened and never closed. Real card lines came out
        # as "The wiki has no end-of-reply save (scripts/turn-end-commit.py..."
        # with the bracket hanging open, which reads as a line that broke in
        # the middle of a thought. Everything from the unclosed bracket goes,
        # and what is left is the statement the bracket was an aside to.
        while short.count("(") > short.count(")"):
            short = short[:short.rfind("(")].rstrip(" ,;:")
        # (v0.9.6) And then the half-clause the words above cannot reach. Losing
        # the verb out of "…, so nothing can be brought back" leaves "…, so
        # nothing", and "nothing" is a perfectly good word, so the loop stops
        # there and the reader is handed a dangling clause anyway. A comma is
        # where English lets you stop, so where the last clause STARTS with a
        # linking word the whole clause goes and the statement before it stands
        # on its own. Only when enough is left to say something: "The delete
        # guard is on, but it is not the same copy…" would become "The delete
        # guard is on", which is nearer the opposite of the finding than the
        # finding, and CARD_LEAST_LINE is what stops that.
        head, comma, tail = short.rpartition(",")
        if comma and tail.strip().split(" ")[0].lower() in CARD_CLAUSE_OPENERS:
            trimmed = head.rstrip(" ,;:")
            if len(trimmed) >= CARD_LEAST_LINE:
                short = trimmed
        first = short.rstrip(" ,;:") + "..."
    return first


def card_actions(state: str, bad: list, unseen: list) -> list:
    """What a person can do next, in the order a person should do it.

    Each action is here because of a finding the CHECK-UP made, which is not the
    same as a finding on the card: the card holds five lines and the check-up can
    make more, so an action can be about something the card had no room for. That
    is deliberate — advice about a secret must not be dropped because the secret
    came sixth — but it means no action may point at "the line above" as though
    it were there. Each one names its field-guide code instead, which is on the
    card beside the line when the line fits and in the full check-up when it does
    not. (v0.9.6: it used to say "the line above" and could say it about a line
    the card had just dropped.) There are only ever four, which is why none is
    dropped for room."""
    codes = [r["guide"] for r in bad if r["guide"]]
    out = []
    if state == "healthy":
        out.append("Nothing to do. Run the check-up again next month.")
    if CARD_SECRET_CODE in codes:
        out.append(f"Start with the secret ({CARD_SECRET_CODE}): take it off the page, then "
                   "change it.")
    elif CARD_MAYBE_CODE in codes:
        out.append(f"Read the page behind the \"worth a look\" line ({CARD_MAYBE_CODE}): it "
                   "may be a secret.")
    if any(r.get("tag") == NEWER_WIKI_TAG for r in bad):
        out.append("With Moblee open, choose Check for Updates in the Moblee menu at the top.")
    elif any(c in CARD_APP_CODES for c in codes):
        out.append("Open the Moblee app: it offers Put back, or the update, when it can help.")
    if codes:
        out.append(f'Ask the wiki\'s assistant: "read me field guide {codes[0]}", and follow it.')
    elif bad:
        out.append("Ask the wiki's assistant to read the field guide on each line above.")
    if unseen:
        out.append("Run the full check-up: each line it could not see says how to find out.")
    return out[:CARD_MOST_ACTIONS]


def build_card(rows: list, vault: Path | None = None, today=None) -> dict:
    """The health card, as text and as something a program can read.

    The returned dict is the interface the Moblee app is meant to call: "lines"
    is the card itself, one string to a line, and the rest are the same facts
    without the wording, "healthy" among them. Nothing here reads the Mac; it is
    given the findings and prints them."""
    state, bad, unseen = card_facts(rows)
    anon = anonymiser(vault) if vault is not None else str
    # Worst first, and sorted() is stable, so findings of one level stay in the
    # order the check-up raised them.
    bad = sorted(bad, key=lambda r: CARD_ORDER.get(r["level"], 2))
    day = today or datetime.date.today()
    headline = CARD_HEADLINES[state].format(
        bad=things(len(bad), CARD_BAD_ONE, CARD_BAD_MANY),
        unseen=things(len(unseen)))
    if state == "unwell" and unseen:
        headline += f" {len(unseen)} more could not be checked."
    actions = card_actions(state, bad, unseen)
    saving = card_saving(rows)
    hub_line = card_hub(rows)
    wrong_all = [{"level": r["level"], "guide": r["guide"], "line": card_line(r, anon)} for r in bad]
    unseen_all = [{"level": r["level"], "guide": r["guide"], "line": card_line(r, anon)} for r in unseen]

    def render(n_wrong: int, n_unseen: int) -> list:
        out = [f"{CARD_TITLE}, {day.strftime('%-d %B %Y')}"]
        out += textwrap.wrap(headline, CARD_WIDTH) or [headline]
        # (v0.10.0) One line, under the headline: whether the wiki saves itself
        # after every reply. It is on the card whatever the answer is, because
        # "yes" is the thing an owner most wants to be told and an OK finding
        # never reaches the lists below.
        if saving:
            out += textwrap.wrap(saving, CARD_WIDTH) or [saving]
        if hub_line:
            out += textwrap.wrap(hub_line, CARD_WIDTH) or [hub_line]
        if wrong_all:
            out += ["", CARD_WRONG_HEAD]
            for item in wrong_all[:n_wrong]:
                out.append("  %-3s  %s" % (item["guide"] or "-", item["line"]))
            if len(wrong_all) - n_wrong > 0:
                out.append("  ...  and %d more. The full check-up lists every one."
                           % (len(wrong_all) - n_wrong))
        if unseen_all:
            out += ["", CARD_UNSEEN_HEAD]
            for item in unseen_all[:n_unseen]:
                out.append("  %-3s  %s" % (item["guide"] or "-", item["line"]))
            if len(unseen_all) - n_unseen > 0:
                out.append("  ...  and %d more. The full check-up says how to find each out."
                           % (len(unseen_all) - n_unseen))
        out += ["", CARD_NEXT_HEAD] + ["  " + a for a in actions]
        return out + ["", CARD_FOOTER]

    n_wrong = min(CARD_PROBLEMS, len(wrong_all))
    n_unseen = min(CARD_UNSEEN, len(unseen_all))
    lines = render(n_wrong, n_unseen)
    # The height is held to by shortening the lists, never by cutting the card
    # off: what is not shown is counted on the card, and the counts in the
    # headline are of everything the check-up found either way. The unchecked
    # lines give way first, being the shorter list and the one whose own count
    # is already in the headline.
    while len(lines) > CARD_LINES and (n_wrong or n_unseen):
        if n_unseen:
            n_unseen -= 1
        else:
            n_wrong -= 1
        lines = render(n_wrong, n_unseen)
    return {"date": day.isoformat(), "state": state, "healthy": state == "healthy",
            "headline": headline, "saving": saving, "hub": hub_line,
            "wrong": wrong_all[:n_wrong], "wrong_total": len(wrong_all),
            "wrong_not_shown": len(wrong_all) - n_wrong,
            "unchecked": unseen_all[:n_unseen], "unchecked_total": len(unseen_all),
            "unchecked_not_shown": len(unseen_all) - n_unseen,
            "actions": actions, "lines": lines}


def write_card(card: dict, where: str) -> str | None:
    """Save the card where a program asked for it. The message on failure, or
    None when it was written.

    The check-up reads and does not change, so the one file it will overwrite is
    a health card: anything else at that path is left exactly as it is and the
    caller is told why. That keeps a mistyped path from costing anybody a page."""
    path = Path(where).expanduser()
    if path.exists() and not path.is_dir():
        try:
            first = path.read_text(errors="replace").splitlines()[:1]
        except OSError:
            first = []
        if not (first and first[0].startswith(CARD_TITLE)):
            return (f"There is already a file at {tidy(path)} that is not a health card, "
                    "so nothing was written. Nothing in it was changed. Give another name.")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(card["lines"]) + "\n")
    except OSError as exc:
        return f"The health card could not be written to {tidy(path)} ({exc})."
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="A read-only check-up of a Moblee wiki.")
    ap.add_argument("--vault")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--report", action="store_true", help="also write a report into the wiki's outputs/ folder")
    ap.add_argument("--card", action="store_true",
                    help="print the one-screen health card for whoever is helping the owner, "
                         "instead of every finding (with --json, the same card as one JSON object)")
    ap.add_argument("--card-file", metavar="PATH",
                    help="also save the health card to this file (it overwrites an earlier card there and nothing else)")
    ap.add_argument("--assistant", choices=ASSISTANTS,
                    help="check for this assistant instead of the one on record (claude, chatgpt or both)")
    ap.add_argument("--prove-guard", action="store_true",
                    help="ask ChatGPT to try a delete in a scratch wiki under ~/.config/moblee/prove-guard/, to prove the guard runs there")
    ap.add_argument("--prove-saving", action="store_true",
                    help="ask your assistant for a one-line edit in a scratch wiki under "
                         "~/.config/moblee/prove-saving/, to prove the wiki really saves itself "
                         "when a reply ends")
    args = ap.parse_args()

    f = Findings()
    vault, pack = find_vault(args.vault), find_pack()
    # No choice on record means claude, as it always has, except where the wiki
    # itself shows it was made for ChatGPT alone (a second Mac, or a Mac
    # restored without its ~/.config folder): then ChatGPT's checks are the
    # ones that matter, and the updater reads the wiki the same way.
    inferred = False
    if args.assistant:
        assistant = args.assistant
    else:
        assistant = choice_on_record()
        if assistant is None:
            inferred = looks_made_for_chatgpt(vault)
            assistant = "chatgpt" if inferred else "claude"
    wants_claude = assistant in ("claude", "both")
    wants_chatgpt = assistant in ("chatgpt", "both")
    f.add(OK, f"This wiki is set up to be used with {ASSISTANT_NAMES[assistant]}.")
    if inferred:
        f.add(LOOK, "No choice of assistant is on record on this Mac. The wiki is laid out for ChatGPT alone "
                    "(AGENTS.md is its real rules file), so it was checked as one. The next update records the choice.", "F36")
    if wants_claude:
        settings = check_settings(f, vault)
        check_guard(f, settings, pack)
    check_vault(f, vault, pack)
    if wants_claude:
        check_skills(f, pack)
    if wants_chatgpt:
        check_chatgpt(f, vault, pack, assistant, args.prove_guard,
                      announce=not (args.json or args.card))
    elif args.prove_guard:
        f.add(OK, "--prove-guard tests the delete guard inside ChatGPT, and this wiki is set up for Claude only, "
                  "so there was nothing to put to the test.")
    check_saving(f, vault, assistant, proving=bool(args.prove_saving))
    check_tour(f, vault, assistant)
    if args.prove_saving:
        prove_saving(f, pack, vault, assistant, announce=not (args.json or args.card))
    check_mods(f, vault, assistant)
    check_outside(f, vault, pack, assistant)   # (0.17.0) automatic code outside the wiki
    check_weights(f, vault)
    check_rules_sections(f, vault, pack)
    check_trust(f, vault, assistant)
    check_privacy(f, vault, pack)
    check_jobs(f)
    check_apps(f, vault)
    check_backup(f, vault)
    check_history(f, vault)   # (0.18.3) the copy of the wiki's history outside the wiki, F77
    check_recall(f, vault)
    check_dictation(f)   # (0.17.0) the dictation extra, when Handy is on this Mac
    check_hub(f, vault)
    check_sidebar(f, vault, assistant)   # (0.17.0) the sidebar setup, F75
    check_diary(f, vault)
    check_mac(f, assistant)
    check_python(f)   # (0.18.4) a Python that trusts no website, F79
    check_leftovers(f, pack)

    # The card is built from the findings just gathered and from nothing else, so
    # the run behind a card and the run behind the full list are the same run.
    card = build_card(f.rows, vault) if (args.card or args.card_file) else None

    if args.card:
        print(json.dumps(card, indent=2) if args.json else "\n".join(card["lines"]))
    elif args.json:
        print(json.dumps(f.rows, indent=2))
    else:
        print("Moblee check-up (nothing in the wiki is changed by this; the guard is tested in a scratch wiki)\n"
              if args.prove_guard and wants_chatgpt else "Moblee check-up (nothing is changed by this)\n")
        width = max([8] + [len(r["level"]) for r in f.rows])
        for r in f.rows:
            guide = f"  [field guide {r['guide']}]" if r["guide"] and r["level"] != OK else ""
            print(f"  {r['level']:<{width}} {r['text']}{guide}")
        # What cannot be seen from here is not a fault, and is counted apart.
        # The same split the health card uses, from the same function, so the
        # screen and the card can never disagree about what was found.
        state, bad, unseen = card_facts(f.rows)
        print("")
        if state == "healthy":
            print("Everything looks right.")
        elif state == "unchecked":
            print("Nothing was seen to be wrong, but some things cannot be seen from here; each such line says how to check.")
        else:
            print(f"{things(len(bad))} to look at. The field guide (skills/companion/field-guide.md) explains each."
                  + (f" {len(unseen)} more cannot be seen from here; the line says how to check." if unseen else ""))

    if args.card_file:
        trouble = write_card(card, args.card_file)
        if trouble:
            print(("\n" if args.card and not args.json else "") + trouble)
            return 1
        if not args.json:
            print(("\n" if args.card else "")
                  + f"Health card written to {tidy(Path(args.card_file).expanduser())}")

    if args.report:
        if vault is None:
            print("\nNo wiki was found, so there is nowhere to write the report.")
            return 1
        out_dir = vault / "outputs"
        out_dir.mkdir(exist_ok=True)
        today = datetime.date.today()
        path = out_dir / f"moblee-report-{today.isoformat()}.md"
        n = 2
        while path.exists():  # never overwrite an earlier report
            path = out_dir / f"moblee-report-{today.isoformat()}-{n}.md"
            n += 1
        body = ["---", "do_not_ingest: true", "type: moblee-report", "---", "",
                f"# Moblee check-up report, {today.strftime('%-d %B %Y')}", "",
                "The state of the setup. Nothing here comes from the wiki's pages.", ""]
        anon = anonymiser(vault)
        body += [f"- **{r['level']}** {anon(r.get('sendable') or r['text'])}"
                 + (f" (field guide {r['guide']})" if r["guide"] and r["level"] != OK else "")
                 for r in f.rows]
        body += ["", "## What the owner noticed", "",
                 "*(your assistant writes here, in the owner's words, what seemed wrong, leaving out names and page titles, and nothing else.)*", ""]
        path.write_text("\n".join(body))
        print(f"\nReport written to {tidy(path)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
