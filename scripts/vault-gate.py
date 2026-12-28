#!/usr/bin/env python3
"""vault-gate.py — write-time commit gate for a Moblee wiki vault.

INSTALLATION
    This script runs as the git pre-commit hook of the vault's repository.
    From 0.17.0 the hook lives in Moblee's own runtime folder outside the
    wiki (~/Library/Application Support/Moblee/runtime/<version>/hooks/,
    from scripts/runtime/hooks/ in the pack). It runs this script through
    the launcher there, moblee-run.py, which checks Moblee's files before
    anything runs. The Moblee installer and updater point git at that folder
    (scripts/install-runtime.py sets core.hooksPath); there is no step to do
    by hand, and the safety guard refuses setting core.hooksPath by a
    command. A wiki whose git still runs the old copy in scripts/hooks/ has
    not had the 0.17.0 update: the check-up says so, and the update puts it
    right. core.hooksPath is local git configuration, so a vault synced to a
    second machine needs the update run there too. Do not also copy the gate
    into .git/hooks/, or it runs twice.

WHAT IT DOES
    The periodic lint's detectors run days after an error lands; this gate
    runs the cheap, deterministic subset against the STAGED DIFF in under two
    seconds, so the commonest error classes are caught before the commit
    exists instead of at the next lint.

Checks (hard failures block the commit):
  G1  New log headers carry the mandatory `HH:MM ±TZ` tail.
  G2  No new log header (or staged `as of` line) is future-dated (> today+1).
  G3  Always-loaded files stay under their caps when staged
      (_context.md ≤ 12k tok, CLAUDE.md ≤ 16k, Index.md ≤ 8k; chars/4).
      The CLAUDE.md cap applies to the instruction file in use: AGENTS.md
      where that is the real file, never a symlink to the other.
  G4  Newly added cluster notes carry a `Source:`/`Sources:` line
      (skipped when the vault has no `wiki/* Cluster Notes/` folders).
  G5  No staged non-restricted wiki page adds a wikilink into a restricted
      folder (wiki/Private/ or wiki/Ghost Reconstructions/, one-direction
      rule; skipped when the vault has no restricted folders;
      log/Context Archive/Index exempt as records).
  G6  Wikilinks ADDED by this commit to a wiki/ page resolve to a page that
      exists somewhere in the vault (Obsidian resolves by basename). The
      periodic lint finds dangling links days later; this catches them
      before the commit exists. Scoped to the staged diff, so pre-existing
      debt elsewhere never blocks a commit, and to wiki/ only: raw/ staging
      notes routinely name pages that do not exist yet. Exempt: file embeds
      (`![[...]]`), attachment links (.png, .pdf ...), memory-slug pointers,
      restricted folders, links inside code spans, and wiki/log.md (append-
      only, so a historical entry's link cannot be corrected). A link whose
      target is a folder rather than a page is advisory (W2), not blocking.
  G7  Rows added to a `.csv` file under wiki/ have as many fields as the
      file's own header row. One comma left unquoted — in a page title, say —
      splits a row into the wrong columns, and everything read from that line
      down is then wrong. Scoped to the rows this commit adds, as G6 is.
  G8  A page whose frontmatter (the `---` block at the top) this commit
      touches still reads as valid YAML. An unquoted `: ` inside a plain
      value ends the block early and the page silently loses every property,
      with no error anywhere. Scoped to wiki/ pages whose own frontmatter
      lines this commit changed, with wiki/log.md exempt as append-only. The
      full parse is done by PyYAML where it is installed, and by a test for
      that one fault where it is not; a page in a restricted folder is named
      by its folder only, never by its title.
  Every check sees the real name of every file, whatever it is written in: the
  gate reads git's paths with -z and core.quotepath=false, so a page named in
  Arabic, Chinese or Greek, or one holding a space or a quote mark, is read as
  it stands rather than coming back escaped and matching nothing.
Advisory (printed, never blocks):
  W1  Superlative phrasing in added lines (first/largest/only/densest/
      on record ...) — grep the corpus before letting these stand.
  W2  Folder links added by this commit (target is a directory with no index
      page) — Obsidian will not resolve them, but they are a naming
      convention rather than a broken reference, so they never block.

Escape hatch for a deliberate exception: VAULT_GATE_SOFT=1 git commit ...
(reports everything, exits 0).
"""
from __future__ import annotations

import csv
import datetime
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

try:  # optional: with it, G8 does the full YAML parse; without it, a simpler test
    import yaml
except ImportError:
    yaml = None


def find_vault_root() -> Path:
    """Locate the vault: MOBLEE_VAULT env var, then ~/.config/moblee/vault-path,
    then walking up from the current working directory (a pre-commit hook runs
    at the repository root, so the walk-up finds the vault in normal use)."""
    # As a git hook, the gate must judge the repository the commit is happening
    # in, never a different vault recorded in the config file (an owner with two
    # vaults would otherwise have one gated against the other's files).
    git_dir = os.environ.get("GIT_DIR")
    if git_dir:
        p = Path(git_dir).resolve().parent
        if (p / "wiki" / "Index.md").is_file():
            return p
    cur = Path.cwd()
    for candidate in [cur, *cur.parents]:
        if (candidate / ".git").exists() and (candidate / "wiki" / "Index.md").is_file():
            return candidate
    env = os.environ.get("MOBLEE_VAULT")
    if env:
        p = Path(env).expanduser()
        if (p / "wiki" / "Index.md").is_file():
            return p
        print(
            "[gate] error: MOBLEE_VAULT is set to a path that is not a Moblee "
            f"vault (no wiki/Index.md at {env}). Fix or unset the variable.",
            file=sys.stderr,
        )
        sys.exit(1)
    cfg = Path.home() / ".config" / "moblee" / "vault-path"
    if cfg.is_file():
        try:
            recorded = cfg.read_text(encoding="utf-8").strip()
        except OSError:
            recorded = ""
        if recorded:
            p = Path(recorded).expanduser()
            if (p / "wiki" / "Index.md").is_file():
                return p
    cur = Path.cwd()
    for candidate in [cur, *cur.parents]:
        if (candidate / "wiki" / "Index.md").is_file():
            return candidate
    print(
        "[gate] error: could not find your wiki vault (no wiki/Index.md found "
        "via MOBLEE_VAULT, ~/.config/moblee/vault-path, or walking up from "
        f"{cur}). Run the commit from inside the vault, or set MOBLEE_VAULT.",
        file=sys.stderr,
    )
    sys.exit(1)


def instruction_file(vault: Path) -> Path:
    """The vault's instruction file: CLAUDE.md if it is a regular file, else
    AGENTS.md if it is a regular file, else CLAUDE.md. Where both assistants
    are in use CLAUDE.md is the real file and AGENTS.md is a symlink to it, so
    the cap below is applied once, to the real file."""
    for name in ("CLAUDE.md", "AGENTS.md"):
        p = vault / name
        if p.is_file() and not p.is_symlink():
            return p
    return vault / "CLAUDE.md"


VAULT = find_vault_root()
# (v0.9.1) The instruction file's cap was 10,000 tokens against a rules file the
# pack itself ships at about 9,100, leaving an owner 900 tokens of their own
# before every commit in their vault — not Moblee's commits, every commit —
# started being refused. An owner crossed that line in testing through
# no fault of their own, and the updater's own patcher can add up to about 2,500
# more. A cap a pack sets and then all but fills itself is not a discipline, it
# is a trap, so the figure is derived rather than guessed: the shipped file
# (~9,100) plus the patcher's worst case (~2,500) plus room for the owner's own
# rules (~4,400). The other two caps are unchanged; nothing ships into those
# files, so their headroom is entirely the owner's.
INSTRUCTION_CAP = 16000
CAPS = {"wiki/_context.md": 12000, instruction_file(VAULT).name: INSTRUCTION_CAP, "wiki/Index.md": 8000}
RESTRICTED_DIRS = ("wiki/Private/", "wiki/Ghost Reconstructions/")
EXEMPT_LINK_SOURCES = {"wiki/log.md", "wiki/Wiki Operations/Context Archive.md",
                       "wiki/Index.md", "wiki/_context.md"}
HEADER_FULL = re.compile(r"^## \[(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2}) ([^\]]+)\] .+\|")
HEADER_ANY = re.compile(r"^## \[(\d{4}-\d{2}-\d{2})([^\]]*)\] ")
# (v0.9.1) This fired on every ordinary use of "first" and "every" — three times
# in one real owner's update, ten at once in v0.5.1 — and an advisory that is
# almost always wrong teaches people to ignore the gate, which is worse than not
# having it. What it is actually for is an unearned claim of record or primacy,
# so it now wants a superlative doing that job: "the first time", "the largest
# ever", "the only one". Ordinary uses — "the first section", "first, do this",
# "every morning" — no longer match.
SUPERLATIVE = re.compile(
    r"\b(?:"
    r"(?:the\s+)?first\s+(?:ever|time|person|man|woman|country|state)\b"
    # up to two words may sit between the superlative and what makes it a claim,
    # so "the largest bag ever recorded" is caught as well as "the largest ever"
    r"|(?:the\s+)?(?:largest|biggest|densest|smallest|longest|greatest|worst|best)\s+"
    r"(?:\w+\s+){0,2}(?:ever|on record|in history|of all time)\b"
    r"|highest ever|lowest ever|on record|never before|unprecedented"
    r"|the only (?:one|person|country|time|way)\b"
    r")",
    re.IGNORECASE)
# Pages the pack itself installs. Their wording is the pack's, so a style advisory on
# them is noise the owner can do nothing about (an update printed ten at once in v0.5.1).
PACK_PAGES = {"wiki/Identity.md", "wiki/Wiki Operations/Moblee Learning Path.md"}  # exempt from W1 only in the commit that adds them
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
# G6 link-resolution exemptions, kept in step with scripts/lint-v2.py.
ATTACHMENT_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".pdf", ".excalidraw", ".canvas",
}
NON_PAGE_LINK_PREFIXES = ("reference-", "reference_", "feedback-", "feedback_", "project-", "memory/")
ANY_WIKILINK = re.compile(r"(!?)\[\[([^\]]+)\]\]")
# G8: one `key: value` line of a page's frontmatter. Used only where PyYAML is
# not installed, to find the one fault that causes nearly all of these — a
# colon-and-space left unquoted inside the value.
FM_KEY = re.compile(r"^([A-Za-z_][\w-]*):[ \t]+(.+?)\s*$")


def strip_code(text: str) -> str:
    """Blank fenced blocks and inline code spans; a [[link]] in backticks is syntax, not a reference."""
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return re.sub(r"`[^`\n]*`", "", text)


def composed(name: str) -> str:
    """(0.18.4) A name with its accents made as one letter each. A disk can
    hold them as two, and what is typed in a page, or kept by git, is one."""
    return unicodedata.normalize("NFC", name)


def vault_page_names() -> tuple[set[str], set[str]]:
    """(markdown basenames, directory names) across the whole vault — Obsidian resolves by basename.

    (0.18.4) The wiki's history is stepped over, not walked and then left out:
    .git, and beside it a history Moblee set aside or is bringing back. git
    tidies .git by itself after a large save and takes folders away as it
    goes, and the walk this used to be ended in an error when one went while
    it looked: the save then held back a page there was nothing wrong with.
    os.walk passes over a folder that is no longer there.

    (0.18.4) A folder in wiki/ that is a link to one kept elsewhere is looked
    in as well: its pages are there to read, though git cannot hold them. No
    link inside it is followed, nor one to a folder the vault itself is in."""
    pages: set[str] = set()
    folders: set[str] = set()
    vault = os.path.realpath(VAULT)
    places = [str(VAULT)]
    for place in places:   # grows as links are found, and only while the first is walked
        for where, dirs, files in os.walk(place):
            dirs[:] = [d for d in dirs if d != ".git" and not d.startswith((".git-set-aside-", ".git-restoring-"))]
            folders.update(map(composed, dirs))
            pages.update(composed(n[:-3]) for n in dirs + files if n.endswith(".md"))
            if place != places[0] or not (where + os.sep).startswith(os.path.join(place, "wiki", "")):
                continue
            for d in dirs:
                if os.path.islink(os.path.join(where, d)):
                    real = os.path.realpath(os.path.join(where, d))
                    if real not in places and not (vault + os.sep).startswith(os.path.join(real, "")):
                        places.append(real)
    return pages, folders


def cluster_folders() -> tuple[str, ...]:
    """Cluster-note folders actually present in this vault (may be empty), in
    small letters: git can have a folder by other capitals than the disk."""
    wiki = VAULT / "wiki"
    if not wiki.is_dir():
        return ()
    return tuple(
        composed(f"wiki/{d.name}/").casefold() for d in sorted(wiki.iterdir())
        if d.is_dir() and d.name.endswith(" Cluster Notes")
    )


def git(*args: str) -> str:
    """Run git inside the vault and hand back what it printed, as text.

    core.quotepath=false is what lets the gate see a file whose name is not
    plain English. Left at git's default, a page named in Arabic, Chinese or
    Greek — or one with an accent in it — comes back wrapped in quotes and
    spelled out as octal escapes (`"\\303\\250"` and the like), which matches no
    file on the disk, so every check below passed silently over that page and
    the owner was never told.

    The output is decoded as UTF-8 here rather than left to whatever text
    setting the machine happens to have, because a commit can be started by a
    program that sets none (a desktop git client, or a scheduled job), and a
    gate that fails on the name of a file is worse than no gate.
    """
    done = subprocess.run(["git", "-C", str(VAULT), "-c", "core.quotepath=false", *args],
                          capture_output=True)
    return done.stdout.decode("utf-8", errors="replace")


def git_paths(*args: str) -> list[str]:
    """File paths from git, one entry per file, asked for with -z.

    -z tells git to separate the paths with a zero byte and print each one
    exactly as it is. That is the only form that survives every name: read line
    by line instead, a name holding a quote mark or a space comes back quoted
    and backslash-escaped, and matches nothing. A zero byte cannot appear in a
    file name, so splitting on it is safe.
    """
    return [p for p in git(*args, "-z").split("\0") if p]


def staged_files() -> list[str]:
    return git_paths("diff", "--cached", "--name-only")


def staged_text(path: str) -> str | None:
    """What this commit will actually hold for a path, or None where the commit
    removes it. Read from the index rather than the disk, so a half-staged file
    is judged on the part being committed."""
    done = subprocess.run(["git", "-C", str(VAULT), "show", f":{path}"],
                          capture_output=True)
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", errors="replace")


def added_lines(path: str) -> list[str]:
    # --literal-pathspecs tells git the name is a name and not a pattern. A page
    # called "Star *.md" otherwise matches "Star x.md" as well, and the gate
    # would read one page's lines as the other's and name the wrong file.
    out = git("--literal-pathspecs", "diff", "--cached", "--unified=0", "--", path)
    return [l[1:] for l in out.splitlines()
            if l.startswith("+") and not l.startswith("+++")]


def restricted_stems() -> set[str]:
    stems = set()
    for d in RESTRICTED_DIRS:
        p = VAULT / d
        if p.is_dir():
            stems.update(composed(f.stem) for f in p.rglob("*.md"))
    # Folder-index stems are navigation, catalogued on Index by design.
    stems.discard("Ghost Reconstructions")
    stems.discard("Private")
    return stems


def main() -> int:
    files = staged_files()
    if not files:
        return 0
    hard: list[str] = []
    warn: list[str] = []
    today = datetime.date.today()
    limit = today + datetime.timedelta(days=1)

    # G1 + G2 — new log headers
    if "wiki/log.md" in files:
        for line in added_lines("wiki/log.md"):
            m = HEADER_ANY.match(line)
            if not m:
                continue
            if not HEADER_FULL.match(line):
                hard.append(f"G1 log header missing HH:MM ±TZ: {line[:90]}")
            try:
                d = datetime.date.fromisoformat(m.group(1))
                if d > limit:
                    hard.append(f"G2 future-dated log header ({d}): {line[:90]}")
            except ValueError:
                hard.append(f"G2 unparseable date in log header: {line[:90]}")

    # G2b — future 'as of' lines anywhere staged (cheap regex over added lines)
    asof = re.compile(r"[Aa]s of\s+(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})")
    months = {m.lower(): i for i, m in enumerate(
        ["January", "February", "March", "April", "May", "June", "July",
         "August", "September", "October", "November", "December"], 1)}
    for f in files:
        if not f.endswith(".md") or f == "wiki/log.md":
            continue
        for line in added_lines(f):
            for m in asof.finditer(line):
                mn = months.get(m.group(2).lower())
                if not mn:
                    continue
                try:
                    d = datetime.date(int(m.group(3)), mn, int(m.group(1)))
                except ValueError:
                    hard.append(f"G2 impossible as-of date in {f}: {m.group(0)!r}")
                    continue
                if d > limit:
                    hard.append(f"G2 future as-of date in {f}: {m.group(0)!r}")

    # G3 — caps on always-loaded files (only when staged)
    for rel, cap in CAPS.items():
        if rel in files:
            p = VAULT / rel
            if p.exists():
                tok = len(p.read_text(encoding="utf-8", errors="ignore")) // 4
                if tok > cap:
                    hard.append(f"G3 {rel} at ~{tok} tok, over its {cap} cap — fold or compact before committing")

    # G4 — new cluster notes need attribution (skipped if the vault has no
    # cluster-note folders yet)
    cluster_dirs = cluster_folders()
    if cluster_dirs:
        new_files = git_paths("diff", "--cached", "--name-only", "--diff-filter=A")
        index_stems = {Path(c).name.rstrip("/") for c in cluster_dirs}
        for f in new_files:
            if composed(f).casefold().startswith(cluster_dirs) and f.endswith(".md"):
                if composed(Path(f).stem).casefold() in index_stems:
                    continue  # folder index page
                text = (VAULT / f).read_text(encoding="utf-8", errors="ignore") if (VAULT / f).exists() else ""
                if not re.search(r"(?mi)^#*\s*\**\s*sources?\b", text):
                    hard.append(f"G4 new cluster note without a Source line: {f}")

    # G5 — no new inbound links into restricted folders (skipped if the vault
    # has no restricted folders: restricted_stems() is empty then)
    stems = restricted_stems()
    if stems:
        for f in files:
            if not f.endswith(".md") or f in EXEMPT_LINK_SOURCES:
                continue
            if f.startswith(RESTRICTED_DIRS):
                continue
            for line in added_lines(f):
                for m in WIKILINK.finditer(line):
                    if composed(m.group(1).strip()) in stems:
                        hard.append(f"G5 {f} adds a link into a restricted folder: [[{m.group(1).strip()[:50]}]]")

    # G6 — wikilinks added by this commit must resolve. Scope: wiki/ only
    # (raw/ staging notes name target pages that may not exist yet, and
    # Clippings/ is source material). The log is exempt as append-only.
    link_files = [f for f in files
                  if f.endswith(".md")
                  and f.startswith("wiki/")
                  and f != "wiki/log.md"
                  and not f.startswith(RESTRICTED_DIRS)]
    if link_files:
        md_basenames, folder_names = vault_page_names()
        for f in link_files:
            for line in added_lines(f):
                for m in ANY_WIKILINK.finditer(strip_code(line)):
                    if m.group(1) == "!":          # file embed, not a page reference
                        continue
                    target = composed(m.group(2).split("|")[0].split("#")[0].strip())
                    if target.endswith("\\"):     # table-escaped [[Page\|alias]]
                        target = target[:-1].strip()
                    if not target or target in md_basenames:
                        continue
                    if target.startswith(NON_PAGE_LINK_PREFIXES):
                        continue
                    if Path(target).suffix.lower() in ATTACHMENT_SUFFIXES:
                        continue
                    basename = target.split("/")[-1]
                    if basename in md_basenames:
                        continue
                    if basename in folder_names or target in folder_names:
                        if len(warn) < 10:
                            warn.append(f"W2 folder link (Obsidian will not resolve it) in {f}: [[{target[:50]}]]")
                        continue
                    hard.append(f"G6 {f} adds a link to a page that does not exist: [[{target[:60]}]]")

    # G7 — a row this commit adds to a CSV under wiki/ must have as many fields
    # as the file's own header row. A comma left unquoted inside a value — in a
    # page title, or in a sum written "1,200" — pushes everything after it into
    # the wrong column, and the file reads wrong from that line down without
    # looking broken. Only the rows this commit adds are judged, as G6 is, so an
    # older row further up the file never blocks a commit.
    for f in files:
        if not (f.startswith("wiki/") and f.endswith(".csv")):
            continue
        staged = staged_text(f)
        if not staged or not staged.strip():
            continue
        header = staged.splitlines()[0].rstrip("\r")
        try:
            width = len(next(csv.reader([header])))
        except (csv.Error, StopIteration):
            continue  # no readable header to measure against
        for line in added_lines(f):
            line = line.rstrip("\r")
            if not line.strip() or line == header:
                continue
            # An odd number of quote marks means the row is one line of a value
            # that runs over several lines, which is allowed and cannot be
            # counted on its own, so it is left alone.
            if line.count('"') % 2:
                continue
            try:
                found = len(next(csv.reader([line])))
            except (csv.Error, StopIteration):
                continue
            if found != width:
                hard.append(f"G7 {f}: an added row reads as {found} columns against the "
                            f"header's {width} (a comma that needs quoting?): {line[:70]}")

    # G8 — a page whose frontmatter this commit touches must still read as
    # YAML. The `---` block at the top of a page holds its properties; a colon
    # followed by a space inside a plain value ends the block early, and
    # Obsidian then shows the page with no properties at all rather than an
    # error, so nobody notices. PyYAML does the full parse where it happens to
    # be installed; where it is not, the plain-value colon test below catches
    # the fault that causes nearly all of these.
    for f in files:
        if not (f.startswith("wiki/") and f.endswith(".md")) or f == "wiki/log.md":
            continue
        staged = staged_text(f)
        if not staged or not staged.startswith("---\n"):
            continue
        end = staged.find("\n---", 4)
        if end < 0:
            continue  # no closing marker: not a frontmatter block
        block = staged[4:end]
        if not set(added_lines(f)) & set(block.split("\n")):
            continue  # this commit changed the page but not its frontmatter
        # A restricted page is named by its folder only: the gate's output can
        # end up in a terminal log, and the title of a private page is private.
        label = "a restricted page" if f.startswith(RESTRICTED_DIRS) else f
        problem = None
        if yaml is not None:
            try:
                yaml.safe_load(block)
            except yaml.YAMLError as exc:
                problem = str(exc).split("\n")[0]
        else:
            for ln in block.split("\n"):
                m = FM_KEY.match(ln)
                if m and m.group(2)[0] not in "'\"[{|>&*!" and (": " in m.group(2) or m.group(2).endswith(":")):
                    problem = f"unquoted ': ' in the value of {m.group(1)!r}"
                    break
        if problem:
            hard.append(f"G8 the properties at the top of {label} no longer read as YAML "
                        f"({problem}) — put the value in quotes")

    newly_added = set(git_paths("diff", "--cached", "--name-only", "--diff-filter=A"))
    # W1 — superlatives in added prose (advisory)
    # Scope: wiki/ only. raw/ and Clippings/ hold source material the user
    # dropped in and Claude must not rewrite, so flagging its wording is noise;
    # a first-time user adding "my first note" to raw/ should not be answered
    # with a style warning on their first commit.
    for f in files:
        if not f.endswith(".md"):
            continue
        if not f.startswith("wiki/"):
            continue
        if f in PACK_PAGES and f in newly_added:
            continue  # the pack's own first copy of the page (v0.5.2); later edits are checked as usual
        for line in added_lines(f):
            if line.lstrip().startswith(("#", "|")):
                continue
            sm = SUPERLATIVE.search(line)
            if sm and len(warn) < 10:
                warn.append(f"W1 superlative in {f}: …{line.strip()[max(sm.start()-30,0):sm.start()+60]}…")

    for w in warn:
        print(f"[gate advisory] {w}")
    if hard:
        for h in hard:
            print(f"[GATE] {h}", file=sys.stderr)
        if os.environ.get("VAULT_GATE_SOFT") == "1":
            print("[gate] VAULT_GATE_SOFT=1 — reporting only, commit allowed", file=sys.stderr)
            return 0
        print(f"[gate] {len(hard)} blocking issue(s) — fix and re-commit "
              "(deliberate exception: VAULT_GATE_SOFT=1 git commit …)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
