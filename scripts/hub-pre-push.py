#!/usr/bin/env python3
# Moblee: the private-words check before anything leaves for the Hub.
"""hub-pre-push.py - git's pre-push hook for the owner's copy of the Hub.

Moblee copies this file to hub/.git/hooks/pre-push when the owner joins the
Hub, and the updater and the check-up put it back if it goes missing. It lives
in the copy's own .git folder, so it is never shared through the Hub and no
other member can change it.

Before every push from hub/, git runs it. It reads the owner's private words
from ~/.config/moblee/private-words.txt (the Hub's old tools/private-words.txt
when that is all there is) and looks, without regard to case, at everything
the push would send: every line each outgoing commit adds, every file name it
touches, its message, and the names and email addresses of its author and
committer. A merge is looked at for what it adds itself: anything that is in
none of the saves it joins. If any word is there, the push is refused and the
owner is told the word and where it is. Nothing is changed and nothing is sent.

File names are read as they are, in any alphabet: git is asked for them
unquoted, so a name in Arabic is looked at as the words it is.

The owner's own name is allowed in one place only: as the name on their own
saves (the author and the committer). It is taken from this Mac alone, the
member id in hub/app/state/me.json and the name git uses in this copy, never
from a file in the Hub, which any member can change. Everywhere else the
owner's words are looked for like any other.

A list that is missing or empty lets everything through; the check-up says so.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ZERO = "0" * 40
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
WORDS_FILE = Path.home() / ".config" / "moblee" / "private-words.txt"
ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}
SAME = object()


def git(*args: str) -> tuple[int, str]:
    # core.quotepath=false: a name outside plain English letters comes back as
    # it is, not as quoted octal, so the words in it can be found.
    try:
        p = subprocess.run(["git", "-c", "core.quotepath=false", *args], capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return p.returncode, p.stdout.decode("utf-8", errors="replace")


def unquote(name: str) -> str:
    """A path as git prints it in a patch: as it is, or, for a name with a
    quote, a backslash or a control character in it, in C-style quotes."""
    if len(name) < 2 or not (name.startswith('"') and name.endswith('"')):
        return name
    raw = name[1:-1].encode("utf-8", errors="replace")
    out = bytearray()
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == 92 and i + 1 < len(raw):
            nxt = chr(raw[i + 1])
            octal = raw[i + 1:i + 4]
            if len(octal) == 3 and all(48 <= b <= 55 for b in octal):
                out.append(int(octal.decode("ascii"), 8) & 0xFF)
                i += 4
                continue
            if nxt in ESCAPES:
                out.append(ESCAPES[nxt])
                i += 2
                continue
        out.append(c)
        i += 1
    return out.decode("utf-8", errors="replace")


def hub_folder() -> Path:
    code, out = git("rev-parse", "--show-toplevel")
    return Path(out.strip()) if code == 0 and out.strip() else Path.cwd()


def read_words(hub: Path) -> list[str]:
    for f in (WORDS_FILE, hub / "tools" / "private-words.txt"):
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:
            continue
        words = [w.strip() for w in text.splitlines() if w.strip() and not w.strip().startswith("#")]
        if words:
            return words
    return []


def own_names(hub: Path) -> set[str]:
    """The owner's member id and the name git uses in this copy, as this Mac
    alone knows them: never from the Hub's shared members files."""
    out: set[str] = set()
    try:
        mid = json.loads((hub / "app" / "state" / "me.json").read_text(encoding="utf-8")).get("id")
    except (OSError, ValueError, AttributeError):
        mid = None
    if isinstance(mid, str) and mid.strip():
        out.add(mid.strip().lower())
    code, name = git("-C", str(hub), "config", "--local", "--get", "user.name")
    name = name.strip() if code == 0 else ""
    if name:
        out.update(w.lower() for w in name.split())
        out.add(name.lower())
    return out


def pattern(words: list[str], skip: set[str] = frozenset()):
    keep = [w for w in words if w.lower() not in skip]
    if not keep:
        return None
    alts = "|".join(re.escape(w) for w in sorted(set(keep), key=len, reverse=True))
    return re.compile(r"(?<![A-Za-z0-9])(" + alts + r")(?![A-Za-z0-9])", re.I)


def outgoing(local_sha: str, remote_sha: str) -> list[str]:
    if remote_sha != ZERO and git("cat-file", "-e", remote_sha + "^{commit}")[0] == 0:
        code, out = git("rev-list", f"{remote_sha}..{local_sha}")
    else:
        code, out = git("rev-list", local_sha, "--not", "--remotes")
    return out.split() if code == 0 else []


def names(out: str) -> list[str]:
    return [n for n in out.split("\0") if n]


def search(rx, text: str):
    if rx is None:
        return None
    m = rx.search(text)
    return m.group(0) if m else None


def find(rx, commit: str, rx_names=SAME):
    """(word, where) for the first private word in this commit, or None.
    rx_names is the pattern for the author's and committer's names and
    addresses, which leaves out the owner's own name (None: nothing to look
    for there); rx is used everywhere else."""
    if rx_names is SAME:
        rx_names = rx
    short = commit[:7]
    code, meta = git("show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", commit)
    if code == 0:
        fields = meta.split("\x00")
        labels = ["the author's name", "the author's email address", "the committer's name",
                  "the committer's email address", "the save's message"]
        for i, (label, value) in enumerate(zip(labels, fields)):
            hit = search(rx if i == 4 else rx_names, value)
            if hit:
                return hit, f"{label} (save {short})"
    code, parents = git("rev-list", "--parents", "-n", "1", commit)
    parts = parents.split()
    if len(parts) > 2:
        return find_in_merge(rx, commit, len(parts) - 1)
    base = parts[1] if len(parts) > 1 else EMPTY_TREE
    # Every file the save adds or changes, its name as it is (-z: never quoted).
    code, out = git("diff", "-z", "--name-only", "--diff-filter=d", base, commit)
    for name in names(out) if code == 0 else []:
        hit = search(rx, name)
        if hit:
            return hit, f"the file name {name} (save {short})"
    code, diff = git("diff", "--no-color", "--no-ext-diff", "--no-textconv", "--text", base, commit)
    if code != 0:
        return None
    return scan_patch(rx, diff, f"save {short}", columns=1)


def find_in_merge(rx, commit: str, joined: int):
    """A merge, looked at for what it adds itself. The combined diff (--cc)
    shows only the places where the result differs from every save it joins,
    and a line marked as added against each of them is new in the merge: an
    owner's own hand in settling a clash. What came from either side is
    already on GitHub or is swept in its own save."""
    short = commit[:7]
    code, out = git("diff-tree", "-z", "--cc", "--name-only", "--no-commit-id", commit)
    for name in names(out) if code == 0 else []:
        hit = search(rx, name)
        if hit:
            return hit, f"the file name {name} (the merge {short})"
    code, diff = git("diff-tree", "--cc", "--no-commit-id", "--no-color", "--no-ext-diff", "--no-textconv",
                     "--text", commit)
    if code != 0:
        return None
    return scan_patch(rx, diff, f"the merge {short}", columns=joined)


def scan_patch(rx, diff: str, where: str, columns: int):
    """The first private word on a line the patch adds. A merge's combined
    patch has one mark column for each save it joins; only a line added
    against all of them counts."""
    current = "?"
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            m = re.match(r'diff --git (?:"a/.*"|a/.*) ("b/.*"|b/.*)$', line)
            target = unquote(m.group(1)) if m else line[11:]
            current = target[2:] if target.startswith("b/") else target
            continue
        if line.startswith("diff --cc ") or line.startswith("diff --combined "):
            current = unquote(line.split(" ", 2)[2])
            continue
        if line.startswith("+++ "):
            target = line[4:]
            if target != "/dev/null":
                target = unquote(target)
                current = target[2:] if target.startswith("b/") else target
            continue
        if line.startswith("--- ") or line.startswith("@@"):
            continue
        if line[:columns] == "+" * columns:
            hit = search(rx, line[columns:])
            if hit:
                return hit, f"{current} ({where})"
    return None


def main() -> int:
    hub = hub_folder()
    words = read_words(hub)
    rx = pattern(words) if words else None
    if rx is None:
        return 0
    rx_names = pattern(words, own_names(hub))
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[1] == ZERO:
            continue
        for commit in outgoing(parts[1], parts[3]):
            hit = find(rx, commit, rx_names)
            if hit:
                word, where = hit
                sys.stderr.write(
                    f"\nMoblee stopped this send. The private word '{word}' is in {where}.\n"
                    "Nothing was sent. Take the word out, save again, then send.\n"
                    "The list of private words is ~/.config/moblee/private-words.txt.\n\n")
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
