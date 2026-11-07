#!/usr/bin/env python3
"""hub-safety.py - what keeps the owner's copy of the Hub safe to bring in and to send from.

The installer and the updater put a copy in the wiki's scripts/ folder, and the
assistant runs that copy from the wiki, as python3 scripts/hub-safety.py: that
is the form the wiki's allow rules name, so incoming and diff run without a
question and pull, accept-rules and repair still ask. The updater and setup run
the Moblee folder's copy. The wiki is --vault, else MOBLEE_VAULT, else the wiki
this copy sits in, else the one Moblee recorded in ~/.config/moblee/vault-path.

    python3 scripts/hub-safety.py incoming
        Asks GitHub what is new in the Hub (git fetch: nothing on this Mac
        changes) and says it in one line: how many saves, who made them, and
        the files they touch, with the Hub's code and its rules named apart
        from notes and recipes. Then whether the Hub's rules are still the
        ones the owner accepted. Used at orient and by "check the hub".
    python3 scripts/hub-safety.py diff
        Shows exactly what the new saves change in the Hub's code and rules,
        and how the rules on this Mac differ from the ones the owner accepted.
    python3 scripts/hub-safety.py pull --expect <id> [--accept-rules]
        Brings the new saves in. Only on the owner's yes in the conversation,
        and only when what is waiting is still what they were shown (the id
        the incoming line gave). --accept-rules records the Hub's new rules as
        accepted: pass it only when the owner was shown the change to the rules
        and said yes to it. It brings nothing in while the owner has changes
        not yet saved to a file the new saves change too, and names them; after
        bringing in, a clash left behind or a change set aside is said plainly.
    python3 scripts/hub-safety.py accept-rules
        Records the Hub's rules as they are on this Mac now, on the owner's yes.
    python3 "<moblee folder>/scripts/hub-safety.py" repair
        What the updater runs: moves the private words out of the Hub, gives the
        copy a private git identity of its own if it has none, puts the
        private-words check in place before every send, and records the Hub's
        rules if nothing was recorded yet. Each thing done is said.

The record of accepted rules is ~/.config/moblee/hub-accepted.json and the
private words are ~/.config/moblee/private-words.txt: both outside the Hub, so
no member can change them. The check before every send is git's pre-push hook
in hub/.git/hooks/, which lives in this copy alone and is never shared.

It never pulls without being asked to, never sends anything, never rewrites a
save that exists, and never takes a file away.
"""
from __future__ import annotations

import argparse
import datetime
import difflib
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = Path.home() / ".config" / "moblee"
WORDS = CONFIG / "private-words.txt"
ACCEPTED = CONFIG / "hub-accepted.json"
HOOK_SOURCE = HERE / "hub-pre-push.py"
HOOK_MARK = "Moblee: the private-words check before anything leaves for the Hub."
RULES_FILES = ("CLAUDE.md", "AGENTS.md")
# The Hub's rules and settings: what the assistant follows, the recipe standard
# it overrides with, the manifest that says where the Hub lives, and git's own.
RULES = {"claude.md", "agents.md", "rulebook.md", "hub.json", ".gitignore", ".gitattributes"}
# Anything that runs on a member's Mac: the page, the tools, the join kit, and
# any script, page or job file anywhere, recipes included.
CODE_FOLDERS = {"app", "tools", "join", ".github"}
CODE_SUFFIXES = {".py", ".sh", ".bash", ".zsh", ".command", ".js", ".mjs", ".cjs", ".ts", ".html", ".htm",
                 ".css", ".applescript", ".scpt", ".swift", ".rb", ".pl", ".php", ".plist", ".exe", ".app"}
PRIVATE_DOMAINS = ("@users.noreply.github.com", ".invalid")
ID_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-")


# ---------- small things ----------

def git(hub: Path, *args: str, timeout: int = 60, env: dict | None = None, data: str | None = None) -> tuple[int, str]:
    full = dict(os.environ)
    full["GIT_TERMINAL_PROMPT"] = "0"
    # A path is a path, never a pattern: a name with * or [ in it means itself.
    full["GIT_LITERAL_PATHSPECS"] = "1"
    if env:
        full.update(env)
    # core.quotepath=false: a name outside plain English letters (Arabic, say)
    # comes back as it is, not as quoted octal that reads as neither code nor
    # notes. Lists of names are asked for with -z as well, which never quotes.
    try:
        p = subprocess.run(["git", "-C", str(hub), "-c", "core.quotepath=false", *args], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout, env=full, input=data)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    return p.returncode, (p.stdout if p.returncode == 0 else p.stdout + p.stderr)


def name_list(hub: Path, *args: str) -> list[str] | None:
    """The paths a git command lists with -z, exactly as they are; None when
    git could not answer."""
    code, out = git(hub, *args)
    return [p for p in out.split("\0") if p] if code == 0 else None


def own_wiki() -> Path | None:
    """The wiki this copy sits in (<wiki>/scripts/hub-safety.py), or None for
    the Moblee folder's copy."""
    root = HERE.parent
    if HERE.name == "scripts" and (root / "wiki").is_dir() and any(
            (root / f).is_file() for f in ("CLAUDE.md", "AGENTS.md")):
        return root
    return None


def find_vault(explicit: str | None) -> Path | None:
    for cand in (explicit, os.environ.get("MOBLEE_VAULT")):
        if cand:
            return Path(cand).expanduser()
    mine = own_wiki()
    if mine is not None:
        return mine
    try:
        return Path((CONFIG / "vault-path").read_text(encoding="utf-8").strip()).expanduser()
    except OSError:
        return None


def linked(hub: Path) -> bool:
    return (hub / ".git").exists() and (hub / "hub.json").exists()


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def member(hub: Path) -> tuple[str | None, str | None]:
    """(member id, the name the group calls them), as this Mac knows them."""
    me = read_json(hub / "app" / "state" / "me.json")
    mid = me.get("id") if isinstance(me, dict) else None
    if not (isinstance(mid, str) and mid and set(mid) <= ID_CHARS):
        return None, None
    m = read_json(hub / "members" / f"{mid}.json")
    name = m.get("name") if isinstance(m, dict) and isinstance(m.get("name"), str) else None
    return mid, name


def listed(paths: list[str], most: int = 6) -> str:
    shown = ", ".join(paths[:most])
    return shown + (f" and {len(paths) - most} more" if len(paths) > most else "")


# ---------- what is new ----------

def kind(path: str) -> str:
    """'rules', 'code' or 'notes', for one path in the Hub."""
    parts = path.split("/")
    low = path.lower()
    if len(parts) == 1 and low in RULES:
        return "rules"
    if parts[0].lower() in CODE_FOLDERS or os.path.splitext(low)[1] in CODE_SUFFIXES:
        return "code"
    return "notes"


def upstream(hub: Path) -> str | None:
    code, out = git(hub, "rev-parse", "--verify", "-q", "@{u}")
    return out.strip() if code == 0 and out.strip() else None


def unsent(hub: Path) -> list[str]:
    """This copy's saves not on GitHub. A save already sent under another id
    (a send made while the copy was behind) is not counted."""
    code, out = git(hub, "rev-list", "--cherry-pick", "--right-only", "--no-merges", "@{u}...HEAD")
    return out.split() if code == 0 else []


def incoming_paths(hub: Path) -> list[str] | None:
    """Every path the saves waiting on GitHub change, as it is."""
    return name_list(hub, "diff", "-z", "--name-only", "--no-renames", "HEAD...@{u}")


def changed_here(hub: Path) -> list[str]:
    """Paths the owner has changed in this copy and not saved: edited, staged
    or new. A pull would set these aside and try to put them back on top."""
    edited = name_list(hub, "diff", "-z", "--name-only", "--no-renames", "HEAD") or []
    new = name_list(hub, "ls-files", "-z", "--others", "--exclude-standard") or []
    return sorted(set(edited) | set(new))


def stash_count(hub: Path) -> int:
    code, out = git(hub, "stash", "list")
    return len([line for line in out.splitlines() if line.strip()]) if code == 0 else 0


def left_unsettled(hub: Path) -> list[str]:
    """Paths left holding both versions after bringing saves in."""
    out = name_list(hub, "diff", "-z", "--name-only", "--diff-filter=U") or []
    return sorted(set(out))


def incoming(hub: Path, fetch: bool = True) -> dict:
    info = {"fetched": True, "upstream": None, "saves": 0, "who": [], "rules": [], "code": [], "notes": [],
            "unsent": 0}
    if fetch:
        code, _ = git(hub, "fetch", "-q", timeout=120)
        info["fetched"] = code == 0
    up = upstream(hub)
    info["upstream"] = up
    if up is None:
        return info
    # A save of this copy's own, sent on top of the group's, is not news.
    code, out = git(hub, "log", "--format=%an", "--cherry-pick", "--left-only", "@{u}...HEAD")
    names = [n for n in out.splitlines() if n.strip()] if code == 0 else []
    info["saves"] = len(names)
    info["who"] = sorted(set(names), key=names.index)
    if names:
        for path in incoming_paths(hub) or []:
            info[kind(path)].append(path)
    info["unsent"] = len(unsent(hub))
    return info


def summary(info: dict) -> str:
    if not info["fetched"]:
        head = "Hub: GitHub could not be reached just now, so nothing new was looked for."
    elif info["upstream"] is None:
        head = "Hub: this copy has no branch on GitHub to compare with (field guide F62)."
    elif not info["saves"]:
        head = "Hub: nothing new from the group."
    else:
        bits = [f"Hub: {info['saves']} new save{'s' if info['saves'] != 1 else ''} from {', '.join(info['who'])}."]
        if info["notes"]:
            bits.append(f"Notes and recipes: {listed(info['notes'])}.")
        if info["code"]:
            bits.append(f"CODE: {listed(info['code'])}.")
        if info["rules"]:
            bits.append(f"RULES: {listed(info['rules'])}.")
        bits.append("Nothing has been brought in.")
        head = " ".join(bits)
    if info["unsent"]:
        head += (f" {info['unsent']} save{'s' if info['unsent'] != 1 else ''} of yours "
                 f"{'is' if info['unsent'] == 1 else 'are'} not sent yet.")
    return head


# ---------- the Hub's rules ----------

def digest(text: str | None) -> str | None:
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text is not None else None


def rules_now(hub: Path) -> dict:
    out = {}
    for name in RULES_FILES:
        try:
            out[name] = (hub / name).read_text(encoding="utf-8")
        except OSError:
            out[name] = None
    return out


def accepted() -> dict | None:
    data = read_json(ACCEPTED)
    return data if isinstance(data, dict) and isinstance(data.get("files"), dict) else None


def rules_state(hub: Path) -> tuple[str, list[str]]:
    """('match' | 'mismatch' | 'none', the rules files that differ)."""
    rec = accepted()
    if rec is None:
        return "none", []
    now = rules_now(hub)
    differ = []
    for name in RULES_FILES:
        kept = rec["files"].get(name) or {}
        if kept.get("sha256") != digest(now[name]):
            differ.append(name)
    return ("mismatch" if differ else "match"), differ


def record_rules(hub: Path) -> None:
    now = rules_now(hub)
    data = {
        "about": "The Hub's rules this owner accepted. Moblee compares hub/CLAUDE.md and hub/AGENTS.md "
                 "with these before any Hub work and stops when they differ.",
        "recorded": datetime.datetime.now().isoformat(timespec="seconds"),
        "hub": str(hub),
        "files": {name: {"sha256": digest(text), "text": text} for name, text in now.items()},
    }
    CONFIG.mkdir(parents=True, exist_ok=True)
    ACCEPTED.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def rules_diff(hub: Path) -> str:
    rec = accepted() or {"files": {}}
    now = rules_now(hub)
    out = []
    for name in RULES_FILES:
        old = (rec["files"].get(name) or {}).get("text")
        if digest(old) == digest(now[name]):
            continue
        out += difflib.unified_diff((old or "").splitlines(keepends=True), (now[name] or "").splitlines(keepends=True),
                                    f"accepted/{name}", f"hub/{name}")
    return "".join(out)


# ---------- the private git identity ----------

def local_identity(hub: Path) -> tuple[str, str]:
    name = git(hub, "config", "--local", "--get", "user.name")[1].strip()
    email = git(hub, "config", "--local", "--get", "user.email")[1].strip()
    return name, email


def is_private(email: str) -> bool:
    return bool(email) and email.lower().endswith(PRIVATE_DOMAINS)


def identity_ok(hub: Path) -> bool:
    name, email = local_identity(hub)
    return bool(name) and is_private(email)


def github_login() -> str | None:
    gh = os.environ.get("MOBLEE_GH")
    cands = [gh] if gh else [shutil.which("gh"), "/opt/homebrew/bin/gh", "/usr/local/bin/gh"]
    for tool in cands:
        if not tool or not Path(tool).exists():
            continue
        try:
            p = subprocess.run([tool, "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            continue
        for line in reversed(p.stdout.strip().splitlines()):
            line = line.strip()
            if p.returncode == 0 and line and " " not in line:
                return line
    return None


def set_identity(hub: Path, login: str | None = None) -> tuple[str, str]:
    """The copy's own name and private address, set in hub/ alone. The global
    identity, often a work address, is never read and never changed."""
    mid, name = member(hub)
    who = name or mid or "member"
    email = f"{login}@users.noreply.github.com" if login else f"{mid or 'member'}@members.moblee.invalid"
    git(hub, "config", "--local", "user.name", who)
    git(hub, "config", "--local", "user.email", email)
    return who, email


# ---------- the private words ----------

def word_list(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    return [w.strip() for w in text.splitlines() if w.strip() and not w.strip().startswith("#")]


def migrate_words(hub: Path) -> int:
    """Copy words from the Hub's old list into the owner's own. The old file is
    left exactly where it is. Returns how many words were added."""
    old = word_list(hub / "tools" / "private-words.txt")
    have = word_list(WORDS)
    lower = {w.lower() for w in have}
    new = [w for w in old if w.lower() not in lower]
    if not new and WORDS.exists():
        return 0
    add_words(new)
    return len(new)


def add_words(words: list[str]) -> None:
    have = word_list(WORDS)
    lower = {w.lower() for w in have}
    keep = list(have)
    for w in words:
        if w.strip() and w.strip().lower() not in lower:
            keep.append(w.strip())
            lower.add(w.strip().lower())
    CONFIG.mkdir(parents=True, exist_ok=True)
    head = "# Words that never leave this Mac for the Hub, one to a line. Case does not matter.\n"
    WORDS.write_text(head + "".join(w + "\n" for w in keep), encoding="utf-8")


# ---------- the check before every send ----------

def hooks_dir(hub: Path) -> Path | None:
    """Where git looks for this copy's hooks, or None when it is told to look
    somewhere other than the copy's own folder."""
    code, out = git(hub, "rev-parse", "--git-path", "hooks")
    path = out.strip()
    if code != 0 or not path:
        return None
    where = (hub / path) if not os.path.isabs(path) else Path(path)
    own = (hub / ".git" / "hooks")
    try:
        return where if where.resolve() == own.resolve() else None
    except OSError:
        return None


def hook_state(hub: Path) -> str:
    """'ok', 'missing', 'old' (Moblee's, but not this version's), 'foreign' (a
    pre-push of somebody else's), or 'elsewhere' (git is told to look for hooks
    outside this copy)."""
    folder = hooks_dir(hub)
    if folder is None:
        return "elsewhere"
    hook = folder / "pre-push"
    # A link is never Moblee's, even to a true copy: git runs whatever it
    # points at, which may be a file in the wiki that the assistant can change.
    if hook.is_symlink():
        return "foreign"
    try:
        text = hook.read_text(encoding="utf-8")
    except OSError:
        return "missing"
    if HOOK_MARK not in text:
        return "foreign"
    try:
        same = text == HOOK_SOURCE.read_text(encoding="utf-8")
    except OSError:
        same = True
    if not same:
        return "old"
    return "ok" if os.access(hook, os.X_OK) else "old"


def install_hook(hub: Path) -> str:
    state = hook_state(hub)
    if state in ("ok", "foreign", "elsewhere"):
        return state
    if not HOOK_SOURCE.is_file():
        # The wiki's copy of this tool has no hub-pre-push.py beside it: the
        # check is put in place from the Moblee folder's copy, by the updater.
        return "no-source"
    folder = hooks_dir(hub)
    folder.mkdir(parents=True, exist_ok=True)
    hook = folder / "pre-push"
    hook.write_text(HOOK_SOURCE.read_text(encoding="utf-8"), encoding="utf-8")
    hook.chmod(0o755)
    return "installed" if state == "missing" else "updated"


# ---------- sending one save ----------

def send_last_save(hub: Path, tries: int = 2) -> tuple[bool, str]:
    """Send the save just made, and nothing else. Other saves of the owner's
    waiting to go are left for the assistant to show and send on the owner's
    yes. When the group has sent things since this copy was last brought in,
    the save is sent on top of theirs without bringing theirs in: this copy's
    files stay as they are until the owner says yes to the new saves."""
    code, _ = git(hub, "fetch", "-q", timeout=120)
    if code != 0:
        return False, "GitHub could not be reached just now"
    up = upstream(hub)
    head = git(hub, "rev-parse", "HEAD")[1].strip()
    if up is None:
        return False, "this copy has no branch on GitHub to send to"
    waiting = unsent(hub)
    if not waiting:
        return True, "already on GitHub"
    if waiting != [head]:
        return False, "other saves of yours are waiting to be sent"
    branch = git(hub, "symbolic-ref", "--short", "HEAD")[1].strip()
    remote = git(hub, "config", "--get", f"branch.{branch}.remote")[1].strip() or "origin"
    ref = git(hub, "config", "--get", f"branch.{branch}.merge")[1].strip() or f"refs/heads/{branch}"
    behind = git(hub, "rev-list", "--count", "HEAD..@{u}")[1].strip()
    if behind == "0":
        target = "HEAD"
    else:
        target = save_on_top(hub, up)
        if target is None:
            return False, "the same file was changed in the Hub since this copy was brought in"
    code, out = git(hub, "push", "-q", remote, f"{target}:{ref}", timeout=180)
    if code == 0:
        return True, "sent"
    if "Moblee stopped this send" in out:
        return False, out.strip()
    if tries > 1:
        return send_last_save(hub, tries - 1)
    return False, "GitHub did not take it just now"


def save_on_top(hub: Path, up: str) -> str | None:
    """The last save, made again on top of what is on GitHub, with a scratch
    index so this copy's own files and index are untouched."""
    index = git(hub, "rev-parse", "--git-path", "moblee-send.index")[1].strip()
    env = {"GIT_INDEX_FILE": str((hub / index) if not os.path.isabs(index) else Path(index))}
    if git(hub, "read-tree", up, env=env)[0] != 0:
        return None
    # The raw form, with -z: ":old-mode new-mode old-id new-id status" and then
    # the path exactly as it is, whatever alphabet it is in.
    changed = name_list(hub, "diff-tree", "-r", "-z", "--no-commit-id", "--no-renames", "HEAD")
    if changed is None:
        return None
    for meta, path in zip(changed[0::2], changed[1::2]):
        fields = meta.lstrip(":").split()
        if len(fields) < 5:
            return None
        mode, sha, status = fields[1], fields[3], fields[4]
        before = git(hub, "rev-parse", "-q", "--verify", f"HEAD~1:{path}")[1].strip()
        there = git(hub, "rev-parse", "-q", "--verify", f"{up}:{path}")[1].strip()
        if before != there:
            return None
        if status.startswith("D"):
            ok = git(hub, "update-index", "--force-remove", "--", path, env=env)[0] == 0
        else:
            ok = git(hub, "update-index", "--add", "--cacheinfo", f"{mode},{sha},{path}", env=env)[0] == 0
        if not ok:
            return None
    code, tree = git(hub, "write-tree", env=env)
    if code != 0:
        return None
    message = git(hub, "log", "-1", "--format=%B", "HEAD")[1]
    code, sha = git(hub, "commit-tree", tree.strip(), "-p", up, "-F", "-", data=message)
    return sha.strip() if code == 0 and sha.strip() else None


# ---------- the updater's and the check-up's repair ----------

def repair(hub: Path, login: str | None = None, say=print) -> list[str]:
    """Everything this file keeps in place, done where missing. Says each thing done."""
    done = []
    if not linked(hub):
        return done
    # (0.17.0) Each line in plain words, for the owner reading the updater.
    added = migrate_words(hub)
    if added:
        done.append(f"copied {added} private word{'s' if added != 1 else ''} from the Hub's old list into your "
                    "own list, which stays on this Mac. The old list is left where it is")
    if not identity_ok(hub) and member(hub)[0]:
        who, email = set_identity(hub, login if login is not None else github_login())
        done.append(f"gave the hub folder its own name and private address, {who} <{email}>, so nothing you "
                    "send goes out under another address. Saves already sent are not changed")
    got = install_hook(hub)
    if got == "installed":
        done.append("put in place the check that stops your private words leaving in anything sent to the Hub")
    elif got == "updated":
        done.append("brought up to date the check that stops your private words leaving in anything sent "
                    "to the Hub")
    elif got == "foreign":
        done.append("left alone a send check in the hub folder that is not Moblee's. Moblee's check for "
                    "private words is not in place (field guide F70)")
    elif got == "no-source":
        done.append("could not put the check for private words in place from here. A Moblee update, or "
                    "Repair in the Moblee app, puts it there (field guide F70)")
    if accepted() is None:
        record_rules(hub)
        done.append("recorded the Hub's rules as they are now. If anyone changes them, you are shown the "
                    "change before Claude follows it")
    for line in done:
        say("  " + line)
    return done


# ---------- the command line ----------

def self_command(vault: Path) -> str:
    """How the assistant runs this tool again, in the words it prints: the
    wiki's own copy, run from the wiki, whenever the wiki has one, since that
    is the form the wiki's allow rules name (so diff runs without a question
    and pull still asks); else this copy by its full path."""
    if (vault / "scripts" / "hub-safety.py").is_file():
        return "python3 scripts/hub-safety.py"
    return f"python3 \"{Path(__file__).resolve()}\""


def main() -> int:
    ap = argparse.ArgumentParser(description="Keep the Hub safe to bring in and to send from.")
    ap.add_argument("action", choices=["incoming", "diff", "pull", "accept-rules", "repair"])
    ap.add_argument("--vault")
    ap.add_argument("--no-fetch", action="store_true", help="incoming: use what was last fetched")
    ap.add_argument("--expect", help="pull: the id the incoming line gave")
    ap.add_argument("--accept-rules", action="store_true", help="pull: the owner said yes to the new rules too")
    a, _unknown = ap.parse_known_args()
    vault = find_vault(a.vault)
    hub = vault / "hub" if vault else None
    if hub is None or not linked(hub):
        if a.action == "repair":
            return 0
        print("This wiki has not joined a Hub (no linked hub folder).")
        return 2
    me = self_command(vault)

    if a.action == "repair":
        repair(hub)
        return 0

    if a.action == "accept-rules":
        record_rules(hub)
        print("Recorded the Hub's rules as they are on this Mac now, as the ones you accept.")
        return 0

    if a.action == "diff":
        info = incoming(hub, fetch=False)
        files = info["rules"] + info["code"]
        if files:
            print("What the new saves change in the Hub's code and rules:\n")
            print(git(hub, "diff", "--no-color", "--no-ext-diff", "HEAD...@{u}", "--", *files)[1])
        elif info["saves"]:
            print("The new saves change notes and recipes only:\n")
            print(git(hub, "diff", "--no-color", "--stat", "HEAD...@{u}")[1])
        else:
            print("Nothing new is waiting.")
        local = rules_diff(hub) if accepted() is not None else ""
        if local:
            print("\nHow the Hub's rules on this Mac differ from the ones you accepted:\n")
            print(local)
        return 0

    if a.action == "incoming":
        info = incoming(hub, fetch=not a.no_fetch)
        print(summary(info))
        if info["saves"]:
            if info["code"] or info["rules"]:
                print(f"Show the owner what changes first: {me} diff")
            print(f"Bring them in only on the owner's yes: {me} pull --expect {info['upstream'][:12]}"
                  + (" --accept-rules (only if they said yes to the new rules)" if info["rules"] else ""))
        state, differ = rules_state(hub)
        if state == "none":
            record_rules(hub)
            print("Hub rules: there was no record of them, so they were recorded as they are now. "
                  "A change to them is shown to you from now on.")
        elif state == "mismatch":
            print(f"Hub rules: {', '.join('hub/' + d for d in differ)} on this Mac "
                  f"{'is' if len(differ) == 1 else 'are'} not what the owner accepted. Stop Hub work. "
                  f"Show the owner: {me} diff. Only on their yes: {me} accept-rules")
            return 3
        return 0

    # pull
    if not a.expect:
        print("Say which saves to bring in: --expect with the id the incoming line gave.")
        return 2
    info = incoming(hub)
    if not info["fetched"]:
        print(summary(info))
        return 1
    if not (info["upstream"] or "").startswith(a.expect):
        print("More has arrived since the owner was shown what was waiting, so nothing was brought in.")
        print(summary(info))
        return 3
    # (0.17.0) A change of the owner's not yet saved, to a file the new saves
    # change too, is never set aside to be put back on top: git would report
    # success over a clash and leave the owner's edit in its stash. Stop first,
    # and name the files.
    clash = sorted(set(changed_here(hub)) & set(incoming_paths(hub) or []))
    if clash:
        print("Nothing was brought in. You have changes of your own, not saved yet, to "
              f"{listed(clash)}, and the new saves change {'it' if len(clash) == 1 else 'them'} too.")
        print("Save your changes or put them back first, then bring the new saves in.")
        return 4
    before = rules_state(hub)[0]
    stashes = stash_count(hub)
    code, out = git(hub, "pull", "-q", "--rebase", "--autostash", timeout=300)
    clashed = left_unsettled(hub)
    set_aside = stash_count(hub) > stashes
    if code != 0:
        print("The Hub could not be brought in cleanly, and this copy is as git left it. Nothing was lost.")
        if clashed:
            print(f"These files hold both versions, marked: {listed(clashed)}.")
        print(out.strip())
        return 1
    if clashed or set_aside:
        print("The new saves came in, but a change of yours could not be put back on top of them.")
        if clashed:
            print(f"These files now hold both versions, marked: {listed(clashed)}.")
        if set_aside:
            print("Your change is kept aside in git's stash. Nothing is lost.")
        print("Do no more Hub work until the owner has seen this and you have settled it together.")
        return 1
    print(f"Brought in {info['saves']} save{'s' if info['saves'] != 1 else ''} from {', '.join(info['who'])}.")
    state, differ = rules_state(hub)
    if state == "none":
        record_rules(hub)
        print("Recorded the Hub's rules as they are now. A change to them is shown to you from now on.")
    elif state == "mismatch" and a.accept_rules:
        record_rules(hub)
        print("Recorded the Hub's new rules as the ones you said yes to.")
    elif state == "mismatch":
        print(f"The Hub's rules changed ({', '.join(differ)}) and were not recorded as accepted"
              + (" (they already differed before)" if before == "mismatch" else "")
              + f". Show the owner: {me} diff; record them only on their yes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
