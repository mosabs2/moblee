#!/usr/bin/env python3
"""history-copy.py - keep a second copy of the wiki's history outside the wiki.

(0.18.3) A wiki's pages can always be brought back from its history, the
hidden .git folder inside it. The history itself cannot: if .git is deleted or
damaged, every earlier version of every page goes with it, and Obsidian Sync
does not carry .git to another Mac. The delete guard stops most of what could
do that, but a guard that reads commands can never be sure of all of them. So
Moblee keeps a copy of the history somewhere the wiki's own folder does not
reach, refreshed after every save, and can bring it back from there.

WHERE THE COPY IS
    ~/Library/Application Support/Moblee/history/<wiki-name>-<id>/
        copy.git/      the copy itself: a bare git repository
        state.json     when it was last refreshed, and to which save
        config.saved   the wiki's own git settings, as they were at that time
        exclude.saved  the wiki's own list of folders git leaves alone (0.18.4)
        log.txt        one line per refresh

    <id> is taken from the wiki's folder path as it is spelt on the disk, so
    it can still be worked out when the wiki's .git is gone. A wiki whose
    folder was moved finds its copy again by what state.json records (its
    first save and its folder's name). The folders are readable by this
    account only (mode 0700). Nothing here is inside the wiki, inside iCloud
    Drive or in anything Obsidian Sync carries, and nothing is ever sent off
    this Mac.

HOW IT IS KEPT
    Each refresh fetches only what is new. A branch that has moved somewhere
    its old position does not lead to (history rewritten, reset or begun
    again), and any tag that has moved at all, is never simply overwritten in
    the copy: the old position is first kept under refs/moblee-kept/<when>/...,
    recorded in state.json, and only then does the copy follow the wiki.
    Nothing in the copy is ever pruned or garbage-collected away, and a branch
    deleted in the wiki stays in the copy.

    (0.18.4) Before anything is fetched, the free space is compared with the
    size of what is new and a margin. Where there is too little, nothing is
    fetched and the reason is recorded: a fetch that fills the disk stops
    part-way, and since nothing here is ever thrown away, what it had written
    would stay.

WHEN IT RUNS
    After every commit, from git's post-commit hook in Moblee's runtime folder
    (outside the wiki), detached so a save never waits for it; again at the
    end of every reply, from the end-of-reply save, detached as well; and by
    the installer and the updater, which make the first copy. Run detached
    (--after-commit) it has no time limit, so the first copy of a large wiki
    can finish. It never fails a save: a refresh that cannot be made is
    written to log.txt and state.json and left for the next one. Not a hook
    inside .git, which would go with .git.

BY HAND
    python3 history-copy.py                refresh the copy now and say what it did
    python3 history-copy.py --after-commit the same, silently, always exiting 0 (the hooks)
    python3 history-copy.py --status       print what is known about the copy (JSON)
    python3 history-copy.py --health       one line, for the Moblee app:
        @@moblee-history health=<h> copy=<yes|no> lost=<yes|no>[ why=<w>]
        h is healthy, missing, empty, damaged, unknown (git will not run, so
        nothing can be said) or absent (no wiki in the folder: a disk not
        plugged in, say). lost=yes means Put back can bring the history back.
    python3 history-copy.py --restore      bring back a missing or damaged .git
                                           from the copy, without touching any page
    python3 history-copy.py --bring-back-kept
                                           add each history the copy kept from a
                                           rewrite to the wiki, as a branch of its own
    --vault <wiki>  names the wiki (else MOBLEE_VAULT, else the wiki this file sits
                    in, else ~/.config/moblee/vault-path)
    --from <name>   with --restore: use the copy folder of that name, for a wiki
                    whose folder has been moved since the copy was made

--restore refuses while the wiki's .git is healthy, and while git will not run.
It makes the history again beside .git first (.git-restoring-<when>), checks
it, and only then swaps it in; a damaged .git is set aside beside it in the
wiki as .git-set-aside-<when>, on the same disk, never deleted. If anything
fails on the way, the wiki's history is left exactly as it was, and a
half-made copy is left beside it with a .gitignore of its own that ignores all
of it. The pages are never written, and nothing is ever deleted. Both names
are hidden folders, which Obsidian and Obsidian Sync leave alone, and the
restored history's info/exclude tells git to leave them alone.

Standard-library Python only; works on the Mac's own Python 3.9.
"""
from __future__ import annotations

import datetime
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

MARK = "@@moblee-history"
KEPT_NS = "refs/moblee-kept"
# Beside .git inside the wiki: the same disk, so a move is a rename that
# cannot fail half-way, wherever the wiki is kept.
SET_ASIDE_PREFIX = ".git-set-aside-"
RESTORING_PREFIX = ".git-restoring-"
EXCLUDE_LINES = ("/" + SET_ASIDE_PREFIX + "*", "/" + RESTORING_PREFIX + "*")
GIT_TIMEOUT = 600          # the long commands (fetch, clone), run by hand or by an installer
DETACHED = False           # --after-commit: no time limit on the long commands
# (0.18.4) Left free on the disk after a fetch, whatever its size.
SPACE_MARGIN = 500_000_000
# A part-made file git has not written to for this long belongs to a fetch that
# was interrupted, and not to one still running.
LEFTOVER_SECONDS = 3600
LOG_MAX_BYTES = 200_000
LOG_KEEP_LINES = 1000
# The copy's own settings: nothing in it is ever thrown away by git itself.
COPY_CONFIG = (
    ("gc.auto", "0"),
    ("gc.autoPackLimit", "0"),
    ("maintenance.auto", "false"),
    ("gc.pruneExpire", "never"),
    ("gc.worktreePruneExpire", "never"),
    ("gc.reflogExpire", "never"),
    ("gc.reflogExpireUnreachable", "never"),
    ("core.logAllRefUpdates", "always"),
    ("fetch.prune", "false"),
    ("fetch.pruneTags", "false"),
    ("receive.denyDeletes", "true"),
    ("receive.denyNonFastForwards", "true"),
)
# The variables git sets for a hook, which would point every git command run
# from here at the wiki instead of at the copy. Cleared for every command.
GIT_LOCAL_ENV = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_PREFIX",
    "GIT_NAMESPACE", "GIT_IMPLICIT_WORK_TREE", "GIT_GRAFT_FILE",
    "GIT_SHALLOW_FILE", "GIT_REPLACE_REF_BASE", "GIT_NO_REPLACE_OBJECTS",
    "GIT_QUARANTINE_PATH", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT",
)
# What git says when it is git that will not work, not the history: the
# Command Line Tools gone after a macOS update, or a folder owned by another
# account. A history is never called damaged for these.
TROUBLE_WORDS = (
    ("xcrun: error", "tools"),
    ("invalid active developer path", "tools"),
    ("no developer tools were found", "tools"),
    ("dubious ownership", "owner"),
    ("safe.directory", "owner"),
)
TROUBLE_SAID = {
    "tools": "git will not run on this Mac just now: its command line tools need installing again, "
             "which usually follows a macOS update",
    "owner": "git will not read the wiki's folder, because the folder belongs to another account on this Mac",
    "missing": "git is not on this Mac",
    "stuck": "git did not answer in time",
}


# --- where things are --------------------------------------------------------

def history_root() -> Path:
    return Path.home() / "Library" / "Application Support" / "Moblee" / "history"


def on_disk(path: Path) -> str:
    """The folder's full path as the disk spells it: each part's capitals and
    accents as stored, whichever way the path was typed (macOS finds a folder
    by any capitals, and by either form of an accent), in one Unicode form."""
    full = os.path.realpath(str(path))
    parts = Path(full).parts
    cur = parts[0] if parts else os.sep
    for part in parts[1:]:
        actual = part
        try:
            names = os.listdir(cur)
        except OSError:
            names = []
        if part not in names:
            want = unicodedata.normalize("NFC", part).casefold()
            for name in names:
                if unicodedata.normalize("NFC", name).casefold() == want:
                    try:
                        if os.path.samefile(os.path.join(cur, name), os.path.join(cur, part)):
                            actual = name
                            break
                    except OSError:
                        continue
        cur = os.path.join(cur, actual)
    return unicodedata.normalize("NFC", cur)


def copy_name(vault: Path) -> str:
    """A stable name for this wiki's copy: the folder's name, made safe, and a
    short fingerprint of its full path as spelt on the disk. Worked out from
    the path alone, so it can be found again when the wiki's .git is gone."""
    full = on_disk(vault)
    slug = re.sub(r"[^A-Za-z0-9]+", "-", Path(full).name).strip("-").lower()[:40] or "wiki"
    return f"{slug}-{hashlib.sha256(full.encode('utf-8')).hexdigest()[:10]}"


def copy_folder(vault: Path) -> Path:
    return history_root() / copy_name(vault)


def same_folder(a, b) -> bool:
    try:
        return os.path.samefile(str(a), str(b))
    except (OSError, TypeError, ValueError):
        return False


def find_vault(explicit: str | None) -> Path | None:
    for cand in (explicit, os.environ.get("MOBLEE_VAULT")):
        if cand:
            return Path(cand).expanduser().resolve()
    here = Path(__file__).resolve().parent
    if here.name == "scripts" and (here.parent / "wiki").is_dir():
        return here.parent
    rec = Path.home() / ".config" / "moblee" / "vault-path"
    try:
        said = rec.read_text(encoding="utf-8")
    except OSError:
        return None
    p = Path(said.rstrip("\r\n")).expanduser()   # a folder's name can end in a space
    if not p.is_dir():
        p = Path(said.strip()).expanduser()
    return p.resolve() if str(p) else None


def from_home(path: Path) -> str:
    """A path written from ~, so no account name is printed."""
    full, home = str(path), str(Path.home())
    return "~" + full[len(home):] if full == home or full.startswith(home + os.sep) else full


def tidy(text: str, vault: Path | None = None) -> str:
    """git's own words, fit to print: no account name, no wiki folder name and
    no copy folder name in them, since what this prints reaches a chat and
    the diary."""
    text = " ".join(str(text or "").split())
    # A copy's own folder first: its name is made from the wiki's.
    text = re.sub(re.escape(str(history_root())) + r"/[A-Za-z0-9-]+", "the copy's folder", text)
    swaps = [(str(history_root()), "the copy's folder")]
    if vault is not None:
        swaps.append((str(vault), "the wiki"))
    swaps.append((str(Path.home()), "~"))
    for long, short in swaps:
        if long:
            text = text.replace(long, short)
    return text[:300]


def now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def stamp() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%dT%H%M%S")


def real_home_is_home() -> bool:
    """Whether HOME is this account's own home folder, judged by the disk."""
    try:
        import pwd
        own = pwd.getpwuid(os.getuid()).pw_dir
        return os.path.samestat(os.stat(own), os.stat(str(Path.home())))
    except (ImportError, KeyError, OSError):
        return True


def in_temp_folder(path: Path) -> bool:
    full = os.path.realpath(str(path))
    roots = {os.path.realpath(tempfile.gettempdir()), "/private/tmp", "/private/var/folders"}
    return any(full == r or full.startswith(r + os.sep) for r in roots)


# --- git ---------------------------------------------------------------------

def git_env() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCAL_ENV
           and not k.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def git(where: Path, *args: str, timeout: float | None = None) -> subprocess.CompletedProcess:
    """One git command. core.hooksPath=/dev/null: no hook, from any settings
    file on this Mac, runs inside the copy or during a restore. Without a
    timeout of its own, a command gets GIT_TIMEOUT, or none at all when run
    detached. Never raises: a git that cannot be run, or runs out of time,
    comes back as a failed command (127, 124)."""
    limit = timeout if timeout is not None else (None if DETACHED else GIT_TIMEOUT)
    cmd = ["git", "-C", str(where), "-c", "core.hooksPath=/dev/null", "-c", "core.quotepath=false", *args]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, env=git_env(), timeout=limit,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", f"git ran out of time ({limit} seconds)")
    except OSError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", f"git could not be run: {exc.strerror or exc}")


def trouble_in(text: str) -> str:
    low = str(text or "").lower()
    for words, kind in TROUBLE_WORDS:
        if words in low:
            return kind
    return ""


def git_trouble() -> str:
    """Why git itself will not run here, or "" when it does."""
    ver = git(Path(os.sep), "--version", timeout=60)
    if ver.returncode == 0:
        return ""
    if ver.returncode == 127:
        return "missing"
    if ver.returncode == 124:
        return "stuck"
    return trouble_in(ver.stderr + ver.stdout) or "tools"


def refs_of(repo: Path) -> dict:
    """{ref name: object} for every branch and tag."""
    out = git(repo, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads", "refs/tags")
    refs = {}
    if out.returncode == 0:
        for line in out.stdout.splitlines():
            obj, _, name = line.partition(" ")
            if obj and name:
                refs[name] = obj
    return refs


def read_history(vault: Path) -> tuple:
    """(health, why). health is "healthy", "missing" (no .git at all),
    "empty" (a .git with no saves in it), "damaged" (a .git git cannot read
    a save from) or "unknown" (git itself will not run here, so nothing can
    be said: never taken for damage). why names the trouble for "unknown"."""
    trouble = git_trouble()
    if trouble:
        return "unknown", trouble
    dot = vault / ".git"
    if not os.path.lexists(str(dot)):
        return "missing", ""
    top = git(vault, "rev-parse", "--show-toplevel", timeout=60)
    if top.returncode != 0:
        trouble = trouble_in(top.stderr) or {124: "stuck", 127: "missing"}.get(top.returncode, "")
        return ("unknown", trouble) if trouble else ("damaged", "")
    # git ends the line with a newline, and only that comes off: a folder's name
    # can end in a space, and such a wiki was never copied (0.18.4).
    if not same_folder(top.stdout.rstrip("\n"), vault):
        return "damaged", ""
    head = git(vault, "rev-parse", "--verify", "-q", "HEAD^{commit}", timeout=60)
    if head.returncode == 0:
        tree = git(vault, "cat-file", "-e", "HEAD^{tree}", timeout=60)
        return ("healthy", "") if tree.returncode == 0 else ("damaged", "")
    # No save at HEAD. A history that is merely empty (just begun) says so
    # plainly. One whose HEAD names a branch not yet begun while other
    # branches read properly (git checkout --orphan) is healthy; anything
    # else git cannot read is damaged.
    refs = refs_of(vault)
    if not refs:
        return "empty", ""
    for name in refs:
        if git(vault, "rev-parse", "--verify", "-q", name + "^{commit}", timeout=60).returncode == 0:
            return "healthy", ""
    return "damaged", ""


def index_unreadable(vault: Path) -> bool:
    """(0.18.4) Whether git's list of what to save next (.git/index) is there
    and does not read, in a wiki whose history does. A power cut can do it.
    Every save then fails, while every earlier one is safe. The list is made
    again from the last save by mend_index()."""
    if not (vault / ".git" / "index").is_file():
        return False
    out = git(vault, "ls-files", timeout=120)
    return out.returncode == 128 and not trouble_in(out.stderr)


def history_health(vault: Path) -> str:
    return read_history(vault)[0]


def first_saves(vault: Path) -> list:
    """The wiki's first save(s), which no move of its folder changes."""
    out = git(vault, "rev-list", "--max-parents=0", "HEAD", timeout=300)
    return sorted(out.stdout.split()) if out.returncode == 0 else []


# --- the record --------------------------------------------------------------

def read_state(folder: Path) -> dict:
    try:
        data = json.loads((folder / "state.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(folder: Path, state: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(folder), prefix=".state.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(state, indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, str(folder / "state.json"))


def log(folder: Path, line: str) -> None:
    path = folder / "log.txt"
    try:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {line}\n")
        if path.stat().st_size > LOG_MAX_BYTES:
            kept = path.read_text(encoding="utf-8", errors="replace").splitlines()
            path.write_text("\n".join(kept[-LOG_KEEP_LINES:]) + "\n", encoding="utf-8")
    except OSError:
        pass


def private_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(str(path), 0o700)


class Locked:
    """One refresh or restore of a copy at a time. A run that is stopped lets
    go of it with the process, so a lock is never left behind."""

    def __init__(self, folder: Path, wait: float = 0.0):
        self.path, self.wait, self.fh = folder / ".lock", wait, None

    def __enter__(self):
        self.fh = self.path.open("w")
        deadline = time.time() + self.wait
        while True:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except BlockingIOError:
                if time.time() >= deadline:
                    return False
                time.sleep(0.2)

    def __exit__(self, *exc):
        try:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
        finally:
            self.fh.close()


# --- making the copy ---------------------------------------------------------

def ensure_copy(folder: Path) -> Path:
    repo = folder / "copy.git"
    if not (repo / "HEAD").is_file():
        made = git(folder, "init", "--bare", "-q", str(repo))
        if made.returncode != 0:
            raise RuntimeError("the copy could not be started: " + (made.stderr.strip() or "git init failed"))
    for key, value in COPY_CONFIG:
        git(repo, "config", key, value, timeout=60)
    return repo


def free_space(folder: Path) -> int:
    """Bytes this account may still write on the disk holding the folder."""
    st = os.statvfs(str(folder))
    return st.f_bavail * st.f_frsize


def size_words(n: int) -> str:
    """A size as the Mac's own screens give it."""
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{max(n, 0) / 1e6:.0f} MB"


def space_needed(vault: Path, theirs: dict, ours: dict) -> int:
    """About how many bytes a fetch would write: the size, as the wiki keeps
    it, of everything its branches and tags lead to that the copy has not got.
    A git too old to say (before 2.31) gives the whole history's size for a
    first copy, and 0 for a later one, where only the margin is asked for."""
    out = git(vault, "rev-list", "--objects", "--disk-usage", "--ignore-missing",
              *sorted(set(theirs.values())), "--not", *sorted(set(ours.values())))
    if out.returncode == 0 and out.stdout.strip().isdigit():
        return int(out.stdout.strip())
    if ours:
        return 0
    sizes = dict(line.split(": ", 1) for line in git(vault, "count-objects", "-v").stdout.splitlines()
                 if ": " in line)
    return 1024 * sum(int(sizes[k]) for k in ("size", "size-pack") if sizes.get(k, "").isdigit())


def leftover_bytes(repo: Path) -> int:
    """The size of what interrupted fetches left part-made in the copy. Only
    counted, never thrown away: that is the owner's to decide."""
    total = 0
    for part in (repo / "objects" / "pack").glob("tmp_*"):
        try:
            st = part.stat()
        except OSError:
            continue
        if time.time() - st.st_mtime >= LEFTOVER_SECONDS:
            total += st.st_size
    return total


def keep_beside(vault: Path, inside: str, saved: Path) -> None:
    """Keep one of the wiki's own git files beside the copy, from where git
    keeps it: .git, or the folder a .git file points at."""
    try:
        where = git(vault, "rev-parse", "--git-path", inside, timeout=60).stdout.strip()
        where = Path(where) if os.path.isabs(where) else vault / where
        text = where.read_text(encoding="utf-8")
        if not saved.is_file() or saved.read_text(encoding="utf-8") != text:
            saved.write_text(text, encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        pass


def is_ancestor(vault: Path, old: str, new: str) -> bool:
    """Whether the copy's old position leads to the wiki's new one, asked of
    the wiki, which holds both whenever the move was an ordinary save."""
    return git(vault, "merge-base", "--is-ancestor", old, new, timeout=120).returncode == 0


def mark_again(folder: Path) -> None:
    """Leave word for a refresh that is running: go round again."""
    try:
        (folder / ".again").write_text(str(time.time()), encoding="utf-8")
    except OSError:
        pass


def wanted_since(folder: Path, started: float) -> bool:
    """Whether word was left after a refresh that began at `started`."""
    try:
        return (folder / ".again").stat().st_mtime > started
    except OSError:
        return False


def merged(before: dict | None, result: dict) -> dict:
    if before is None or result.get("result") == "failed":
        return result
    out = dict(result)
    out["kept"] = (before.get("kept") or []) + (result.get("kept") or [])
    if before.get("result") == "copied":
        out["result"] = "copied"
    return out


def refresh(vault: Path, quiet: bool = False) -> dict:
    """Bring the copy up to date with the wiki. Hands back what happened:
    {"result": "copied" | "unchanged" | "skipped" | "busy" | "failed", ...}."""
    vault = vault.resolve()
    if real_home_is_home() and in_temp_folder(vault):
        # A practice wiki under the temporary folder, with this account's real
        # home: a test that forgot its pretend home. Nothing is copied.
        return {"result": "skipped", "why": "a practice wiki in the temporary folder"}
    root = history_root()
    if str(root.resolve() if root.exists() else root).startswith(str(vault) + os.sep):
        return {"result": "skipped", "why": "the copy's folder would be inside the wiki"}
    health, why = read_history(vault)
    if health != "healthy":
        return {"result": "skipped",
                "why": TROUBLE_SAID.get(why, "git will not run") if health == "unknown"
                else f"the wiki's history is {health}"}
    private_folder(root.parent)
    private_folder(root)
    folder = choose_copy(vault, None) or copy_folder(vault)
    private_folder(folder)
    outcome, started = None, 0.0
    for attempt in range(4):
        with Locked(folder) as got:
            if got:
                for _ in range(5):
                    started = time.time()
                    outcome = merged(outcome, refresh_locked(vault, folder))
                    if outcome.get("result") == "failed" or not wanted_since(folder, started):
                        break
        if got:
            # Word left between the last look and letting go of the lock
            # would otherwise be dropped: looked for once more, now the lock
            # is free, and gone round again for.
            if outcome.get("result") == "failed" or not wanted_since(folder, started):
                return outcome
            continue
        if attempt == 0 and outcome is None:
            # Another refresh is running. Leave word for it, then try once
            # more at once: it may have finished just before the word came.
            mark_again(folder)
            continue
        break
    return outcome or {"result": "busy"}


def refresh_locked(vault: Path, folder: Path) -> dict:
    state = read_state(folder)
    state.update(version=1, wiki=str(vault), wiki_name=vault.name, name=folder.name, tried_at=now_iso())
    try:
        repo = ensure_copy(folder)
        theirs = refs_of(vault)
        ours = refs_of(repo)
        changed = any(ours.get(n) != o for n, o in theirs.items())
        if changed:
            # (0.18.4) Asked before anything is written in the copy, so that a
            # disk with no room does not gather a kept position at every save.
            need, free = space_needed(vault, theirs, ours) + SPACE_MARGIN, free_space(folder)
            if free < need:
                reason = (f"there is not enough free space on this Mac's disk (it needs about {size_words(need)} "
                          f"free, and {size_words(free)} is free)")
                state.update(last_error=reason, failed_at=now_iso())
                write_state(folder, state)
                log(folder, "SKIPPED " + reason)
                return {"result": "skipped", "why": reason, "folder": from_home(folder)}
        when, kept = stamp(), []
        rewritten = {}
        for name, new in theirs.items():
            old = ours.get(name)
            # A tag that moves at all is a rewrite: a fetch that is not forced
            # refuses to move a tag, even forwards.
            if old and old != new and (name.startswith("refs/tags/") or not is_ancestor(vault, old, new)):
                rewritten[name] = (old, new)
        existing = set(git(repo, "for-each-ref", "--format=%(refname)", KEPT_NS,
                           timeout=60).stdout.split())
        base, n = when, 1
        while any(r.startswith(f"{KEPT_NS}/{when}/") for r in existing):
            n += 1
            when = f"{base}-{n}"
        for name, (old, new) in sorted(rewritten.items()):
            keep_as = f"{KEPT_NS}/{when}/{name[len('refs/'):]}"
            made = git(repo, "update-ref", "-m", "moblee: kept before the wiki's history moved",
                       keep_as, old, "", timeout=60)
            if made.returncode != 0:
                raise RuntimeError(f"the earlier position of {name} could not be kept: "
                                   + made.stderr.strip()[:200])
            kept.append({"at": now_iso(), "ref": name, "old": old, "new": new, "kept_as": keep_as})
        if changed:
            # Not forced: a branch or tag that moved anywhere but forwards is
            # refused here, which is expected for the ones just kept; their
            # saves still arrive, and they are moved on by hand below.
            fetched = git(repo, "fetch", "--quiet", "--no-tags", "--no-prune", "--no-write-fetch-head",
                          str(vault), "refs/heads/*:refs/heads/*", "refs/tags/*:refs/tags/*")
            if fetched.returncode != 0 and not rewritten:
                raise RuntimeError("the fetch failed: " + (tidy(fetched.stderr, vault) or "no reason given"))
            for name, (old, new) in sorted(rewritten.items()):
                if git(repo, "cat-file", "-e", new, timeout=60).returncode != 0:
                    raise RuntimeError(f"the new position of {name} did not arrive")
                moved = git(repo, "update-ref", "-m", "moblee: followed the wiki after keeping the old position",
                            name, new, old, timeout=60)
                if moved.returncode != 0:
                    raise RuntimeError(f"{name} could not follow the wiki: " + moved.stderr.strip()[:200])
        after = refs_of(repo)
        behind = sorted(n for n, o in refs_of(vault).items() if after.get(n) != o)
        branch = git(vault, "symbolic-ref", "-q", "HEAD", timeout=60).stdout.strip()
        if branch and branch in after:
            git(repo, "symbolic-ref", "HEAD", branch, timeout=60)
        tip = git(vault, "rev-parse", "--verify", "-q", "HEAD^{commit}", timeout=60).stdout.strip()
        tip_time = git(vault, "log", "-1", "--format=%ct", "HEAD", timeout=60).stdout.strip()
        if not state.get("first_saves") or rewritten:
            # What finds this copy again for a wiki whose folder has moved.
            state["first_saves"] = first_saves(vault) or state.get("first_saves") or []
        keep_beside(vault, "config", folder / "config.saved")
        # (0.18.4) existing-wiki.py keeps folders with a history of their own
        # out of the wiki's by naming them here, inside .git.
        keep_beside(vault, "info/exclude", folder / "exclude.saved")
        state.update(copied_at=now_iso(), copied_epoch=int(time.time()), branch=branch,
                     tip=tip if tip in after.values() else state.get("tip", ""),
                     tip_epoch=int(tip_time) if tip_time.isdigit() else state.get("tip_epoch"),
                     refs=len(after), last_error="", behind=behind[:20])
        if kept:
            state["kept"] = (state.get("kept") or []) + kept
        write_state(folder, state)
        log(folder, f"copied tip={tip[:12] or '-'} refs={len(after)}"
                    + (f" kept={len(kept)}" if kept else "") + (f" behind={len(behind)}" if behind else ""))
        return {"result": "copied" if changed else "unchanged", "tip": tip, "kept": kept,
                "folder": from_home(folder)}
    except Exception as exc:  # noqa: BLE001 - a copy that fails is recorded, never raised
        # What this file raises itself is already in words; anything else
        # needs its kind said.
        reason = tidy(str(exc) if type(exc) is RuntimeError else f"{type(exc).__name__}: {exc}", vault)
        state["last_error"] = reason
        state["failed_at"] = now_iso()
        try:
            write_state(folder, state)
        except OSError:
            pass
        log(folder, "FAILED " + reason)
        return {"result": "failed", "why": reason, "folder": from_home(folder)}


# --- what is known -----------------------------------------------------------

def status(vault: Path) -> dict:
    """What a check-up needs: the wiki's history, the copy, and how they stand.
    Reads only; makes nothing."""
    vault = vault.resolve()
    health, why = read_history(vault)
    folder = choose_copy(vault, None) or copy_folder(vault)
    st = read_state(folder)
    repo = folder / "copy.git"
    out = {"folder": from_home(folder), "health": health, "why": why, "exists": False,
           "copied_at": st.get("copied_at"), "copied_epoch": st.get("copied_epoch"),
           "tip": st.get("tip", ""), "tip_epoch": st.get("tip_epoch"),
           "branch": st.get("branch", ""), "kept": st.get("kept") or [],
           "last_error": st.get("last_error", ""), "failed_at": st.get("failed_at"),
           "restored_at": st.get("restored_at")}
    if (repo / "HEAD").is_file():
        out["leftover_bytes"] = leftover_bytes(repo)
        refs = refs_of(repo)
        out["exists"] = bool(refs)
        out["saves"] = 0
        if refs:
            count = git(repo, "rev-list", "--count", "--all", timeout=120)
            out["saves"] = int(count.stdout.strip()) if count.stdout.strip().isdigit() else 0
            if out["tip"] and git(repo, "cat-file", "-e", out["tip"] + "^{commit}", timeout=60).returncode != 0:
                out["damaged"] = True
    if health == "healthy":
        out["index_unreadable"] = index_unreadable(vault)
        t = git(vault, "log", "-1", "--format=%ct", "HEAD", timeout=60).stdout.strip()
        out["wiki_tip_epoch"] = int(t) if t.isdigit() else None
        out["wiki_tip"] = git(vault, "rev-parse", "HEAD", timeout=60).stdout.strip()
    return out


def health_reading(vault: Path) -> dict:
    """The one reading the Moblee app and this script share of whether the
    wiki's history is lost: gone or unreadable, while a copy holding saves is
    kept to bring it back from. Nothing is judged for a folder that is not
    there or holds no wiki (an external disk not plugged in), or while git
    itself will not run."""
    vault = Path(vault)
    if not vault.is_dir() or not (vault / "wiki").is_dir():
        return {"health": "absent", "copy": False, "lost": False, "why": ""}
    vault = vault.resolve()
    health, why = read_history(vault)
    copy = False
    if health != "unknown":
        folder = choose_copy(vault, None)
        copy = bool(folder and refs_of(folder / "copy.git"))
    return {"health": health, "copy": copy, "why": why,
            "lost": copy and health in ("missing", "empty", "damaged")}


def health_line(reading: dict) -> str:
    yes = lambda b: "yes" if b else "no"
    return (f"{MARK} health={reading['health']} copy={yes(reading['copy'])} lost={yes(reading['lost'])}"
            + (f" why={reading['why']}" if reading.get("why") else ""))


# --- bringing it back ----------------------------------------------------------

def has_copy(folder: Path) -> bool:
    return (folder / "copy.git" / "HEAD").is_file()


def choose_copy(vault: Path, named: str | None) -> Path | None:
    """This wiki's copy: by the name worked out from its folder; else by a
    record naming this same folder (however spelt); else, for a wiki whose
    folder has moved, by a record whose folder is gone and whose first save
    (or, with no history left to read, whose folder's name) is this wiki's."""
    if named:
        p = history_root() / Path(named).name
        return p if has_copy(p) else None
    own = copy_folder(vault)
    if has_copy(own):
        return own
    root = history_root()
    if not root.is_dir():
        return None
    folders = []
    for folder in sorted(root.iterdir()):
        if not has_copy(folder):
            continue
        st = read_state(folder)
        if st.get("wiki") and same_folder(st["wiki"], vault):
            return folder
        folders.append((folder, st))
    gone = [(f, st) for f, st in folders if st.get("wiki") and not os.path.lexists(st["wiki"])]
    if not gone:
        return None
    firsts = set(first_saves(vault)) if (vault / ".git").exists() else set()
    if firsts:
        hits = [(f, st) for f, st in gone if firsts & set(st.get("first_saves") or [])]
        if len(hits) > 1:
            hits = [(f, st) for f, st in hits if st.get("wiki_name") == vault.name]
    else:
        hits = [(f, st) for f, st in gone if st.get("wiki_name") == vault.name]
    return hits[0][0] if len(hits) == 1 else None


def other_copies() -> list:
    root = history_root()
    if not root.is_dir():
        return []
    return [f.name for f in sorted(root.iterdir()) if has_copy(f)]


def when_words(epoch) -> str:
    try:
        return datetime.datetime.fromtimestamp(int(epoch)).strftime("%-d %B %Y at %H:%M")
    except (TypeError, ValueError, OSError):
        return "an unknown time"


def leave_inert(made: Path) -> bool:
    """A history this run made beside .git and could not use is not deleted
    (nothing here deletes anything): it is left where it is, a hidden folder
    Obsidian does not show, and told to git as a folder to leave alone, by a
    .gitignore of its own that ignores everything in it, so no save ever
    takes it in. Whether one was left."""
    if not made.is_dir() or made.is_symlink():
        return False
    try:
        (made / ".gitignore").write_text("*\n", encoding="utf-8")
    except OSError:
        pass
    return True


def left_words(made: Path) -> str:
    return (f" A half-made copy was left in the wiki's folder as the hidden folder {made.name}; it changes "
            "nothing, no save takes it in, and it can be thrown away.")


def made_ready(made: Path, folder: Path, st: dict) -> str:
    """Make the history copied back beside .git ready to be the wiki's own:
    read, on its branch, with the wiki's settings, told to leave the
    set-aside folders alone. "" when ready, else what is wrong."""
    at = "--git-dir=" + str(made)
    if not refs_of(made):
        return "the copy that came back holds no saves"
    branch = st.get("branch") or ""
    if branch and git(folder, at, "rev-parse", "--verify", "-q", branch, timeout=60).returncode == 0:
        git(folder, at, "symbolic-ref", "HEAD", branch, timeout=60)
    if git(folder, at, "rev-parse", "--verify", "-q", "HEAD^{commit}", timeout=60).returncode != 0:
        heads = git(folder, at, "for-each-ref", "--format=%(refname)", "refs/heads", timeout=60).stdout.split()
        if heads:
            git(folder, at, "symbolic-ref", "HEAD", heads[0], timeout=60)
    if git(folder, at, "rev-parse", "--verify", "-q", "HEAD^{tree}", timeout=60).returncode != 0:
        return "the copy that came back does not read properly"
    # The wiki's own settings as they were at the last copy (its name and
    # address for saves, where git finds Moblee's hooks). Without them, only
    # the clone's pointer back at the copy is taken out.
    cfg = made / "config"
    try:
        saved = folder / "config.saved"
        put = saved.is_file()
        if put:
            cfg.write_text(saved.read_text(encoding="utf-8"), encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        put = False
    if not put:
        git(folder, "config", "--file", str(cfg), "--remove-section", "remote.origin", timeout=60)
    if git(folder, "config", "--file", str(cfg), "core.bare", "false", timeout=60).returncode != 0:
        return "the wiki's settings could not be written"
    try:
        info = made / "info"
        info.mkdir(exist_ok=True)
        exclude = info / "exclude"
        try:
            # The wiki's own list as it was at the last copy, where one is kept.
            exclude.write_text((folder / "exclude.saved").read_text(encoding="utf-8"), encoding="utf-8")
        except (FileNotFoundError, UnicodeDecodeError):
            pass
        had = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
        missing = [line for line in EXCLUDE_LINES if line not in had.splitlines()]
        if missing:
            with exclude.open("a", encoding="utf-8") as fh:
                fh.write(("" if not had or had.endswith("\n") else "\n")
                         + "# Moblee: a history set aside or being brought back\n" + "\n".join(missing) + "\n")
    except OSError as exc:
        return f"the history's list of things to leave alone could not be written ({exc.strerror or exc})"
    return ""


def restore(vault: Path, named: str | None = None) -> int:
    vault = vault.resolve()
    if not vault.is_dir() or not (vault / "wiki").is_dir():
        print("There is no wiki in the folder named.")
        print(f"{MARK} no-wiki")
        return 1
    health, why = read_history(vault)
    if health == "unknown":
        print(TROUBLE_SAID.get(why, "git will not run on this Mac just now")
              + ", so whether the wiki's history is damaged cannot be told. Nothing was changed. "
              "Once git runs again, the check-up says whether anything needs bringing back.")
        print(f"{MARK} refused unknown")
        return 1
    if health == "healthy" and index_unreadable(vault):
        return mend_index(vault)
    if health == "healthy":
        print("The wiki's history is there and reads properly, so nothing was brought back "
              "and nothing was changed.")
        st = status(vault)
        if st.get("kept"):
            print("The copy also keeps an earlier history from before the wiki's history was "
                  "wound back or begun again. To add it to the wiki as a branch of its own, run "
                  "this again with --bring-back-kept.")
        print(f"{MARK} refused healthy")
        return 1
    folder = choose_copy(vault, named)
    if folder is None:
        others = len(other_copies())
        print("There is no copy of this wiki's history on this Mac to bring back.")
        if others:
            print(f"Copies are kept for {others} other wiki folder{'s' if others != 1 else ''}. If this "
                  "wiki was moved since its copy was made, its copy is one of the folders in "
                  "~/Library/Application Support/Moblee/history; run this again with --from and "
                  "that folder's name.")
        print(f"{MARK} no-copy")
        return 1
    repo = folder / "copy.git"
    if not refs_of(repo):
        print("The copy of this wiki's history holds no saves yet, so there is nothing to bring back.")
        print(f"{MARK} empty-copy")
        return 1
    with Locked(folder, wait=120) as got:
        if not got:
            print("The copy is being refreshed at this moment. Try again in a minute.")
            print(f"{MARK} busy")
            return 1
        return put_back(vault, folder, repo)


def mend_index(vault: Path) -> int:
    """(0.18.4) Make git's list of what to save next again, from the last save.
    The one that does not read is kept beside it under another name. It holds
    no page and no save; what was set aside in it to be saved cannot be read
    by anything, and is on the disk. Left as it was if anything fails."""
    index = vault / ".git" / "index"
    if (vault / ".git" / "index.lock").exists():
        print("Another program is using the wiki's history at this moment, or one stopped partway and left its "
              "lock file (.git/index.lock) behind, so nothing was changed. Try again in a minute; if it says the "
              "same, field guide F49 is the one to follow first.")
        print(f"{MARK} busy")
        return 1
    aside, n = index.with_name("index.set-aside-" + stamp()), 1
    while os.path.lexists(str(aside)):
        n += 1
        aside = index.with_name(f"index.set-aside-{stamp()}-{n}")
    try:
        os.rename(str(index), str(aside))
        made = git(vault, "read-tree", "HEAD", timeout=300)
        git(vault, "update-index", "-q", "--refresh", timeout=300)
        problem = "" if made.returncode == 0 and index.is_file() and not index_unreadable(vault) else \
            (tidy(made.stderr, vault) or "it still does not read")
        if problem:
            os.rename(str(aside), str(index))
    except OSError as exc:
        problem = exc.strerror or str(exc)
    if problem:
        print(f"The damaged file could not be mended, and was left as it was: {problem}.")
        print(f"{MARK} failed mend")
        return 1
    print("The wiki can save again. One small file that saving works from was damaged; it has been made again from "
          "the last save.")
    print("No page was changed and no save was lost. Anything changed since the last save shows as not yet saved, "
          "and is saved at the end of the next reply (with ChatGPT, when you approve the next save).")
    print(f"{MARK} mended")
    return 0


def put_back(vault: Path, folder: Path, repo: Path) -> int:
    """Copy the history back beside .git, check it, then swap it in. The wiki
    is left exactly as it was if anything on the way fails."""
    when = stamp()
    made, aside = vault / (RESTORING_PREFIX + when), vault / (SET_ASIDE_PREFIX + when)
    n = 1
    while os.path.lexists(str(made)) or os.path.lexists(str(aside)):
        n += 1
        made, aside = vault / f"{RESTORING_PREFIX}{when}-{n}", vault / f"{SET_ASIDE_PREFIX}{when}-{n}"
    dot = vault / ".git"
    st = read_state(folder)
    # Branches and tags only: what the copy kept from rewrites stays in the copy.
    cloned = git(folder, "clone", "--bare", "--no-hardlinks", "-q", str(repo), str(made))
    problem = "" if cloned.returncode == 0 else (tidy(cloned.stderr, vault) or "git clone failed")
    if not problem:
        problem = made_ready(made, folder, st)
    if problem:
        left = leave_inert(made)
        print("The history could not be brought back, so the wiki's history was not touched: " + problem + "."
              + (left_words(made) if left else ""))
        print(f"{MARK} failed clone")
        return 1
    had = os.path.lexists(str(dot))
    if had:
        try:
            os.rename(str(dot), str(aside))
        except OSError as exc:
            leave_inert(made)
            print("The damaged history could not be moved out of the way "
                  f"({exc.strerror or exc}), so it was not touched." + left_words(made))
            print(f"{MARK} failed set-aside")
            return 1
    try:
        os.rename(str(made), str(dot))
    except OSError as exc:
        if had:
            os.rename(str(aside), str(dot))
        leave_inert(made)
        print(f"The history could not be put in place ({exc.strerror or exc}), so the wiki's history was "
              "left as it was." + left_words(made))
        print(f"{MARK} failed swap")
        return 1
    # The index is rebuilt from the last save, so that git compares the
    # pages on the disk with it. No page is written.
    index = git(vault, "read-tree", "HEAD", timeout=300)
    git(vault, "update-index", "-q", "--refresh", timeout=300)
    if index.returncode != 0 or history_health(vault) != "healthy":
        reason = tidy(index.stderr, vault) or "it does not read properly"
        undone = vault / (made.name + "-unused")
        try:
            os.rename(str(dot), str(undone))
            if had:
                os.rename(str(aside), str(dot))
            leave_inert(undone)
            print("The history was copied back but " + reason + ", so the wiki's history was put back exactly "
                  "as it was." + left_words(undone))
        except OSError as exc:
            print("The history was copied back but " + reason + ", and the wiki could not be put back as it "
                  f"was ({exc.strerror or exc}). Do not move or delete anything named .git in the wiki's "
                  "folder; ask your assistant to look at it.")
        print(f"{MARK} failed check")
        return 1
    count = git(vault, "rev-list", "--count", "HEAD", timeout=120).stdout.strip()
    tip_t = git(vault, "log", "-1", "--format=%ct", "HEAD", timeout=60).stdout.strip()
    st["restored_at"] = now_iso()
    if had:
        st["set_aside"] = aside.name
    try:
        write_state(folder, st)
    except OSError:
        pass
    log(folder, "RESTORED" + (f" (the damaged one kept beside it as {aside.name})" if had else ""))
    print(f"The wiki's history is back: {count or 'its'} saves, the newest from {when_words(tip_t)}.")
    print("No page was changed. Anything changed since that save shows as not yet saved, "
          "and is saved at the end of the next reply (with ChatGPT, when you approve the next save).")
    if had:
        print("The damaged history that was there has been kept, not deleted, beside it in the wiki's "
              f"folder, as the hidden folder {aside.name}.")
    print(f"{MARK} restored")
    return 0


def bring_back_kept(vault: Path) -> int:
    """Add each earlier history the copy kept to the wiki as a branch of its
    own (kept/<when>/<branch>). Adds branches only: nothing in the wiki is
    moved, replaced or removed."""
    vault = vault.resolve()
    if history_health(vault) != "healthy":
        print("The wiki's history is missing or damaged. Run this with --restore first.")
        print(f"{MARK} refused unhealthy")
        return 1
    folder = choose_copy(vault, None)
    if folder is None:
        print("There is no copy of this wiki's history on this Mac.")
        print(f"{MARK} no-copy")
        return 1
    out = git(folder / "copy.git", "for-each-ref", "--format=%(refname)", KEPT_NS)
    kept = [r for r in out.stdout.splitlines() if r]
    if not kept:
        print("The copy holds no earlier history to bring back.")
        print(f"{MARK} nothing-kept")
        return 0
    specs = []
    for ref in kept:
        rest = ref[len(KEPT_NS) + 1:]
        when, _, inner = rest.partition("/")
        if not inner.startswith("heads/"):
            continue
        specs.append(f"{ref}:refs/heads/kept/{when}/{inner[len('heads/'):]}")
    if not specs:
        print("The copy holds no earlier branch to bring back.")
        print(f"{MARK} nothing-kept")
        return 0
    have = refs_of(vault)
    specs = [s for s in specs if s.split(":", 1)[1] not in have]
    if specs:
        got = git(vault, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head",
                  str(folder / "copy.git"), *specs)
        if got.returncode != 0:
            print("The earlier history could not be added: " + tidy(got.stderr, vault))
            print(f"{MARK} failed")
            return 1
    names = [s.split(":", 1)[1][len("refs/heads/"):] for s in specs]
    print("The earlier history is in the wiki again, as "
          + (", ".join(names) if names else "the branches added before") + ". Nothing else was changed.")
    print(f"{MARK} kept-added")
    return 0


HELP = __doc__


def main(argv: list) -> int:
    global DETACHED
    args = list(argv)
    if "-h" in args or "--help" in args:
        print(HELP)
        return 0
    vault_arg = from_arg = None
    for flag in ("--vault", "--from"):
        if flag in args:
            i = args.index(flag)
            if i + 1 >= len(args):
                print(f"{flag} needs a value.", file=sys.stderr)
                return 2
            value = args[i + 1]
            del args[i:i + 2]
            if flag == "--vault":
                vault_arg = value
            else:
                from_arg = value
    actions = [a for a in args if a in ("--restore", "--status", "--health", "--after-commit",
                                        "--bring-back-kept")]
    unknown = [a for a in args if a not in actions]
    if unknown or len(actions) > 1:
        print("history-copy.py: " + (f"{unknown[0]} is not something this understands"
                                     if unknown else "one thing at a time") + ". Try --help.",
              file=sys.stderr)
        return 2
    action = actions[0] if actions else ""
    vault = find_vault(vault_arg)
    if vault is None:
        if action == "--after-commit":
            return 0
        if action == "--health":
            print(health_line({"health": "absent", "copy": False, "lost": False}))
            return 0
        print("No wiki could be found. Name it with --vault <wiki folder>.")
        return 1
    if action == "--restore":
        return restore(vault, from_arg)
    if action == "--bring-back-kept":
        return bring_back_kept(vault)
    if action == "--status":
        print(json.dumps(status(vault), indent=1, ensure_ascii=False))
        return 0
    if action == "--health":
        print(health_line(health_reading(vault)))
        return 0
    if action == "--after-commit":
        # Detached from the save that started it: no time limit, so the first
        # copy of a large wiki finishes rather than starting again each time.
        DETACHED = True
        try:
            refresh(vault, quiet=True)
        except Exception:  # noqa: BLE001 - never a reason for a save to fail
            pass
        return 0
    result = refresh(vault)
    words = {
        "copied": "The copy of the wiki's history outside the wiki is up to date.",
        "unchanged": "The copy of the wiki's history outside the wiki was already up to date.",
        "busy": "The copy of the wiki's history is being refreshed at this moment.",
        "skipped": "No copy of the wiki's history was made: " + str(result.get("why", "")) + ".",
        "failed": "The copy of the wiki's history could not be refreshed: " + str(result.get("why", "")),
    }
    print(words.get(result.get("result"), str(result)))
    if result.get("kept"):
        print(f"The wiki's history had been wound back or begun again; the earlier history is kept in the copy "
              f"({len(result['kept'])} kept).")
    print(f"{MARK} {result.get('result')}")
    return 1 if result.get("result") == "failed" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
