#!/usr/bin/env python3
"""stamp-starter-dates.py: put the real date where the starter pages say "[Date]".

The starter's log opens with an entry headed `[YYYY-MM-DD HH:MM ±TZ]`, and its
working-state page and index say `[Date]`. Left as they are, the log's first
entry is dated "YYYY-MM-DD" for ever (the log is append-only, so nobody corrects
it later) and the dashboard shows it that way (install test, 20 September 2026).

Used by the installer, which stamps the moment of the install, and by the
updater, which corrects a wiki made before this script existed and dates it
from the wiki's first commit. Only the starter's own three placeholder lines
are touched, and only while they still hold the placeholder; a line anyone has
since written over is left as it is.

    python3 scripts/stamp-starter-dates.py --vault <path> [--from-history]
"""
from __future__ import annotations

import argparse
import datetime
import os
import re
import subprocess
import tempfile
from pathlib import Path

LOG_PLACEHOLDER = re.compile(r"^## \[YYYY-MM-DD HH:MM [^\]]*\] initialised \|", re.MULTILINE)
DATE_LINE = re.compile(r"^(Last (?:refreshed|updated): )\[Date\]", re.MULTILINE)


def short_zone(moment: datetime.datetime) -> str:
    """+0100 -> +01; a zone with minutes keeps them (+0530). As log-append.py."""
    z = moment.strftime("%z")
    return z[:3] if z[3:5] in ("", "00") else z[:5]


def first_commit(vault: Path) -> datetime.datetime | None:
    """When the wiki's log was first committed. Asked of the log's own path, so
    that a wiki sitting inside some larger repository is not dated from that
    repository's beginning."""
    try:
        r = subprocess.run(["git", "-C", str(vault), "log", "--reverse", "--format=%aI", "--", "wiki/log.md"],
                           capture_output=True, text=True, timeout=60)
        first = r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else ""
        return datetime.datetime.fromisoformat(first) if first else None
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", required=True)
    ap.add_argument("--from-history", action="store_true",
                    help="date the pages from the wiki's first commit (the updater), not from now")
    a = ap.parse_args()
    vault = Path(a.vault).expanduser().resolve()

    began = first_commit(vault) if a.from_history else None
    moment = began or datetime.datetime.now().astimezone()
    stamp = f"{moment.strftime('%Y-%m-%d %H:%M')} {short_zone(moment)}"
    day = moment.strftime("%-d %B %Y")

    jobs = [
        (vault / "wiki" / "_context.md", DATE_LINE, rf"\g<1>{day}"),
        (vault / "wiki" / "Index.md", DATE_LINE, rf"\g<1>{day}"),
    ]
    # An older wiki with no history to date it from keeps its placeholder log
    # header: today's date on the log's FIRST entry would sit above every later
    # one, the health check would call the log out of order every week, and the
    # log is append-only, so nobody could put it right.
    if began or not a.from_history:
        jobs.insert(0, (vault / "wiki" / "log.md", LOG_PLACEHOLDER, f"## [{stamp}] initialised |"))
    done = []
    for path, pattern, replacement in jobs:
        try:
            # newline="": the file's own line endings come back exactly as they were
            with open(path, encoding="utf-8", newline="") as fh:
                text = fh.read()
        except (OSError, ValueError):   # missing, unreadable, or not text this script can read: left alone
            continue
        new, n = pattern.subn(replacement, text, count=1)
        if n:
            # whole or not at all: these are the owner's log and Index
            page = path.resolve()   # the page itself, where it is a link
            mode = page.stat().st_mode & 0o777
            fd, tmp = tempfile.mkstemp(dir=str(page.parent), prefix=".tmp-")
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
                fh.write(new)
            os.chmod(tmp, mode)
            os.replace(tmp, page)
            done.append(path.name)
    print("dated: " + ", ".join(done) if done else "starter dates already filled in; nothing changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
