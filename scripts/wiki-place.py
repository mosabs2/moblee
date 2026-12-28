#!/usr/bin/env python3
"""wiki-place.py - one name for a wiki's folder, however it was typed (0.18.4).

    python3 scripts/wiki-place.py <the wiki's folder>

prints two lines: the folder's own place, and a mark of twelve letters and
figures made from it.

The same wiki can be named with a slash at the end, through a link, with ".."
in it, or in other capitals, and a Mac takes all of them for one folder. What
Moblee remembers about a wiki outside it was found by the words typed, so an
update that named it another way found nothing. The place printed here is the
one the Mac itself keeps, with the name as it is on the disk.

The mark is for where the place must not be written. The install diary promises
to hold no names, and a wiki is often named after its owner, so each run in it
is headed by the mark and never the folder:

    2026-12-28 09:15:02  === Moblee update begins ===
    2026-12-28 09:15:02  wiki: 3f9a0c51d2e8

A reader of the diary makes the mark of its own wiki with mark(place(folder))
and takes the runs that carry it. A folder that is not there yet, as when the
installer is about to make it, is named from the nearest one that is.
"""
import fcntl
import hashlib
import os
import sys


def place(folder) -> str:
    """The folder's own place on this Mac."""
    path, rest = os.path.realpath(os.path.expanduser(str(folder))), []
    while not os.path.exists(path) and os.path.dirname(path) != path:
        path, last = os.path.split(path)
        rest.insert(0, last)
    if sys.platform == "darwin":
        # F_GETPATH: realpath follows links but keeps the capitals as typed
        try:
            fd = os.open(path, os.O_RDONLY)
            try:
                path = os.fsdecode(fcntl.fcntl(fd, 50, bytes(1024)).split(b"\0", 1)[0]) or path
            finally:
                os.close(fd)
        except (OSError, ValueError):
            pass   # a folder that cannot be opened keeps the name realpath gave
    return os.path.join(path, *rest)


def mark(where: str) -> str:
    """Twelve letters and figures that stand for a place and do not give it away."""
    return hashlib.sha1(os.fsencode(where)).hexdigest()[:12]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 scripts/wiki-place.py <the wiki's folder>")
    here = place(sys.argv[1])
    print(here)
    print(mark(here))
