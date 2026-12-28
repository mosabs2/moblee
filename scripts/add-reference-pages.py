#!/usr/bin/env python3
"""add-reference-pages.py: give an existing vault the four reference pages the
v0.9.4 rules file links to.

In v0.9.4 CLAUDE.md was cut from about 9,000 tokens to about 3,700, because the
assistant reads it at the start of every session. The detail it used to carry
now lives on four pages the assistant reads only when the work calls for them:

    wiki/Wiki Operations/Wiki Conventions.md
    wiki/Wiki Operations/Git and Commits.md
    wiki/Wiki Operations/Tools and Connections.md
    wiki/Wiki Operations/Readwise.md

The updater runs this BEFORE scripts/patch-claude-md.py, and stops that script
running if this one fails. That order is the whole point: the patcher removes
those sections from CLAUDE.md, and removing them while the pages are missing
would lose the content.

Written the same way as add-habits-page.py:

  1. Each page is copied from the template ONLY if wiki/Wiki Operations/ has no
     page of that name already. A page the owner has edited is never touched
     and never overwritten.
  2. One line in wiki/Index.md links them, so the weekly check does not call
     them orphans. If the Index already keeps a Wiki Operations line, that line
     is extended rather than a second one added.
  3. (v0.9.4) A page of the owner's own carrying one of these four names,
     anywhere else under wiki/, stops that name dead. Readwise is the likely
     one, because the pack assumes a Readwise feed and an owner may well keep
     their own notes about it. Two pages of one name make [[Readwise]] point at
     whichever of them Obsidian picks, so Moblee's page is not added, no link
     to it is written, and the run says so and exits non-zero. The updater then
     leaves the rules file exactly as it is: a rules file that sends the
     assistant to the wrong page is worse than a long one.

    python3 scripts/add-reference-pages.py --vault <path>
    python3 scripts/add-reference-pages.py --vault <path> --check   # say, change nothing

(0.18.4) With --refresh-mail-pass it does one other thing and nothing above: the
Mail Pass page, which the updater adds only where there is none, gets its newer
wording. That page also holds the owner's own answers, so it is never replaced:
see refresh_mail_pass(). --check works with it too.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
PAGES = ("Wiki Conventions", "Git and Commits", "Tools and Connections", "Readwise")
PAGE_DIR = Path("wiki") / "Wiki Operations"


# (0.18.4) The lines of the Mail Pass page that have newer wording, each as it
# was from 0.16.0 to 0.18.3, with where its successor stands in the template:
# from the line that starts one way, up to the line that starts the other (None
# for that line alone). The new words are read from the template and not kept
# here, so there is one copy of them.
MAIL_PASS = PAGE_DIR / "Mail Pass.md"
MAIL_PASS_OLD = (
    (
        '1. **List.** `osascript scripts/mail-list-unread.applescript > "<scratch folder>/unread.txt"`. Each line is account, id, sender, subject and date, separated by tabs, and the end has one `# account: N unread; mailboxes: ...` line per account. It changes nothing. Use the session\'s scratch folder, never the wiki.',
        "1. **List.** ", None),
    (
        '4. **Act.** Mark read: `osascript scripts/mail-tidy.applescript read "<account>" none "<file>"`. News: `osascript scripts/mail-tidy.applescript news "<account>" "News" "<file>"`, which makes the mailbox first if the account has none. Each prints `read <account>: N of M`; N should equal M. Write account names exactly as the list prints them, in quotes. At most four `osascript` calls in one command.',
        "4. **Act.** ", None),
    (
        '- **A Gmail move times out** ("AppleEvent timed out"). Gmail accounts in Mail are slow. Run the same command again: it only acts on messages still unread in the inbox.',
        "- **The list stops with ", "- **`End of file error"),
)


def index_line(names) -> str:
    return ("- Wiki Operations: the reference pages the rules file links to on demand: "
            + ", ".join(f"[[{p}]]" for p in names) + "\n")


def write_atomic(path: Path, text: str) -> None:
    path = path.resolve()   # the file itself, where it is a link
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp, mode)  # keep the file's own permissions, not mkstemp's owner-only ones
    os.replace(tmp, path)


def collisions(vault: Path) -> dict[str, list[str]]:
    """name -> the owner's own pages of that name, outside wiki/Wiki Operations/.

    Matching by filename alone, the way the earlier version did, cannot tell
    Moblee's page from a page of the owner's that happens to share its name: it
    saw the name, took the page as present, and linked it. So the two are told
    apart by where they sit. Only wiki/Wiki Operations/<name>.md is Moblee's.
    """
    found: dict[str, list[str]] = {}
    wanted = {f"{name}.md": name for name in PAGES}
    mine = vault / PAGE_DIR
    for p in (vault / "wiki").rglob("*.md"):
        name = wanted.get(p.name)
        if name is None or p.parent == mine:
            continue
        found.setdefault(name, []).append(str(p.relative_to(vault)))
    for paths in found.values():
        paths.sort()
    return found


def add_pages(vault: Path, check: bool, clashing: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    """(added, could not add). A page already in place is left exactly as it is."""
    added, failed = [], []
    for name in PAGES:
        src = PACKAGE_ROOT / "vault-template" / PAGE_DIR / f"{name}.md"
        if name in clashing:
            continue        # named in the report instead; see main()
        if (vault / PAGE_DIR / f"{name}.md").is_file():
            continue
        if not src.is_file():
            failed.append(name)
            continue
        if check:
            added.append(name)
            continue
        try:
            dest = vault / PAGE_DIR / f"{name}.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
        except OSError:
            failed.append(name)
            continue
        added.append(name)
    return added, failed


def add_index_line(vault: Path, check: bool, linkable: list[str]) -> str:
    """Link the pages from wiki/Index.md, in one line, once.

    Only pages that are really in the wiki are linked. A link to a page that is
    not there is a dangling wikilink, and the pack's own commit gate refuses a
    commit that adds one, which would turn a page that could not be copied into
    an update that will not save."""
    index = vault / "wiki" / "Index.md"
    if not index.exists():
        return ""
    text = index.read_text(encoding="utf-8")
    missing = [p for p in linkable if f"[[{p}]]" not in text and f"[[{p}|" not in text]
    if not missing:
        return ""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    # An Index that already keeps a Wiki Operations line gains no second one:
    # the same care add-habits-page.py takes, for the same reason.
    for i, l in enumerate(lines):
        if l.lstrip().startswith("- Wiki Operations"):
            bare = l.rstrip("\r\n")
            ending = l[len(bare):] or "\n"
            lines[i] = (bare.rstrip().rstrip(",") + ", "
                        + ", ".join(f"[[{p}]]" for p in missing) + ending)
            if not check:
                write_atomic(index, "".join(lines))
            # Named one by one, and counted from what was really linked. The
            # earlier wording said "the four pages" whatever it had done, so a
            # run that linked three told the owner it had linked four.
            return ("added to the Wiki Operations line of wiki/Index.md: "
                    + ", ".join(missing))
    # otherwise at the end of the Subfolder pages section, or of the file
    at = None
    for i, l in enumerate(lines):
        if l.strip().lower().startswith("## subfolder"):
            at = len(lines)
            for j in range(i + 1, len(lines)):
                if lines[j].startswith("## "):
                    at = j
                    break
            break
    new_line = index_line(missing)
    if at is None:
        lines += ["\n", new_line]
    else:
        while at > 0 and lines[at - 1].strip() == "":
            at -= 1
        lines.insert(at, new_line if lines[at - 1].startswith("- ") else "\n" + new_line)
    if not check:
        write_atomic(index, "".join(lines))
    return "a line was added to wiki/Index.md for: " + ", ".join(missing)


def refresh_mail_pass(vault: Path, check: bool) -> int:
    """Give the Mail Pass page its newer wording, a line at a time.

    A line is changed only where it is still Moblee's own, word for word, and
    stands on the page once. A line the owner or the assistant has edited, and
    everything else on the page, the owner's answers among it, stays exactly as
    it is, line endings included. Prints "refreshed" when it changed the page,
    so the updater knows to commit it."""
    page = Path(os.path.realpath(vault / MAIL_PASS))
    source = PACKAGE_ROOT / "vault-template" / MAIL_PASS
    try:
        before = page.read_bytes()
        lines = before.decode("utf-8").splitlines(keepends=True)
        template = source.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        print("the Mail Pass page could not be read; left as it is")
        return 1
    changed = 0
    for old, first, until in MAIL_PASS_OLD:
        start = next((i for i, l in enumerate(template) if l.startswith(first)), None)
        if start is None:
            continue
        end = start + 1
        if until is not None:
            end = next((i for i in range(start, len(template)) if template[i].startswith(until)), None)
            if end is None:
                continue
        new = template[start:end]
        at = [i for i, l in enumerate(lines) if l.rstrip("\r\n") == old]
        if len(at) != 1 or new == [old]:
            continue
        ending = lines[at[0]][len(old):]
        fresh = [l + (ending or "\n") for l in new]
        if not ending:   # the page's last line, with no line ending of its own
            fresh[-1] = new[-1]
        lines[at[0]:at[0] + 1] = fresh
        changed += 1
    if not changed:
        print("the Mail Pass page has no wording to bring up to date; left as it is")
        return 0
    if check:
        print("would refresh Moblee's own wording on the Mail Pass page")
        return 0
    try:
        page = page.resolve()   # the page itself, where it is a link
        fd, tmp = tempfile.mkstemp(dir=str(page.parent), prefix=".tmp-")
        with os.fdopen(fd, "wb") as fh:
            fh.write("".join(lines).encode("utf-8"))
        os.chmod(tmp, page.stat().st_mode & 0o777)
        if page.read_bytes() != before:
            os.unlink(tmp)   # this run's own copy; the page was saved meanwhile
            print("the Mail Pass page was being changed just then; left as it is")
            return 1
        os.replace(tmp, page)
    except OSError:
        print("the Mail Pass page could not be written; left as it is")
        return 1
    print("refreshed Moblee's own wording on the Mail Pass page; your answers and changes there are as they were")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Add the four reference pages to an existing Moblee vault.")
    ap.add_argument("--vault", required=True)
    ap.add_argument("--check", action="store_true", help="say what would happen; change nothing")
    ap.add_argument("--refresh-mail-pass", action="store_true",
                    help="only give the Mail Pass page its newer wording, where it is still Moblee's own")
    args = ap.parse_args()
    vault = Path(os.path.expanduser(args.vault))
    if not (vault / "wiki").is_dir():
        print(f"No wiki/ folder at {vault}; nothing added.")
        return 1
    if args.refresh_mail_pass:
        return refresh_mail_pass(vault, args.check)
    clashing = collisions(vault)
    added, failed = add_pages(vault, args.check, clashing)
    here = {p for p in PAGES if (vault / PAGE_DIR / f"{p}.md").is_file()}
    # A page is linked only once it is really at wiki/Wiki Operations/<name>.md.
    # A name the owner has used elsewhere is never linked, so [[Readwise]] can
    # never be made to point at a page of theirs that has nothing to do with it.
    linkable = [p for p in PAGES
                if p not in clashing and (p in here or (args.check and p in added))]
    note = add_index_line(vault, args.check, linkable)
    if added:
        print(("would add" if args.check else "added") + " the reference pages: " + ", ".join(added))
    if note:
        print(note)
    if not added and not note and not clashing:
        print("the four reference pages are already in this wiki; left as they are")
    for name in PAGES:
        if name not in clashing:
            continue
        where = " and ".join(clashing[name])
        print(f"not added: this wiki already has a page called {name}, at {where}. "
              f"Two pages of one name make [[{name}]] point at whichever one Obsidian "
              f"picks, so Moblee's {name} page was left out and nothing links to it. "
              f"Rename one of the two, then run the updater again.")
    if failed:
        print("could not add: " + ", ".join(failed))
        return 1
    if clashing:
        return 1
    # Every one of the four has to be there before CLAUDE.md may lose the
    # sections whose content they carry, so this is checked and not assumed.
    absent = [p for p in PAGES if p not in here]
    if absent and not args.check:
        print("still missing: " + ", ".join(absent))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
