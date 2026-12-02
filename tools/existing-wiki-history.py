#!/usr/bin/env python3
"""Where the "every file has arrived" table in scripts/existing-wiki.py comes
from, and the proof that it locks no real wiki out.

    python3 tools/existing-wiki-history.py --table    # derive the table again
    python3 tools/existing-wiki-history.py            # the proof (slow: many installs)
    python3 tools/existing-wiki-history.py --tags v0.9.6 v0.17.2   # fewer releases

`existing-wiki.py check` calls a wiki ready only when every file is there that
(a) the updater this pack carries would make if it were missing, and (b) every
wiki at the wiki's own version certainly has. A file of (a) that is missing
from a wiki that should have it is a file the sync has not brought yet, and the
updater would lay Moblee's starting copy over the first Mac's own as soon as it
arrived. This script works out both from the releases themselves:

  (a) the visible files this pack's scripts/update.sh creates in a wiki that
      holds nothing but a rules file, Index, log and _context;
  (b) for every release tag that can be unpacked with `git archive`: the visible
      files after a fresh install of it, and after an install of the oldest
      release that installs here followed by that release's own updater, for
      each assistant the release knows. A file is certain at a release when
      every one of those has it, and at every later release too.

The proof then copies every one of those wikis as a sync tool would (no hidden
files, no links) and checks that this pack's existing-wiki.py calls each one
ready.

Everything runs in practice home folders under a temporary folder, with HOME
set to them, PATH set to the Mac's own tools behind a folder of stand-ins for
launchctl, osascript, crontab and open (so an old installer that schedules a job
or opens a window only reaches the stand-in), and no inherited environment.
Nothing is deleted; the folder is named at the end.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
ENGINE = PACK / "scripts" / "existing-wiki.py"
ROOT = Path(tempfile.mkdtemp(prefix="moblee-existing-wiki-history-"))
STUBS = ROOT / "stubs"
TMP = ROOT / "tmp"


def vparts(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in (v.lstrip("v").split(".") + ["0", "0"])[:4])


def tags() -> list:
    out = subprocess.run(["git", "-C", str(PACK), "tag"], capture_output=True, text=True).stdout.split()
    keep = [t for t in out if t.startswith("v") and all(p.isdigit() for p in t[1:].split("."))]
    return sorted(keep, key=vparts)


def env(home: Path) -> dict:
    return {"HOME": str(home), "PATH": f"{STUBS}:/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_GB.UTF-8",
            "TMPDIR": str(TMP) + "/", "GIT_CONFIG_NOSYSTEM": "1"}


def archive(tag: str) -> Path:
    d = ROOT / ("pack-" + tag)
    if not d.exists():
        d.mkdir()
        a = subprocess.run(["git", "-C", str(PACK), "archive", tag], capture_output=True)
        subprocess.run(["tar", "-x", "-C", str(d)], input=a.stdout)
    return d


def assistants(tag: str) -> list:
    return ["claude", "chatgpt", "both"] if vparts(tag) >= (0, 9, 0, 0) else ["claude"]


def install(tag: str, home: Path, loc: Path, assistant: str) -> int:
    pack = archive(tag)
    if vparts(tag) >= (0, 8, 1, 0):
        args = ["bash", str(pack / "scripts/install.sh"), "--name", "Sam", "--vault-name", loc.name,
                "--location", str(loc), "--progress"]
        if vparts(tag) >= (0, 9, 0, 0):
            args += ["--assistant", assistant]
        stdin = ""
    else:
        args = ["bash", str(pack / "scripts/install.sh")]
        stdin = f"Sam\n{loc.name}\n{loc}\n" + "n\n" * 8
    r = subprocess.run(args, env=env(home), input=stdin, capture_output=True, text=True, cwd=str(pack), timeout=900)
    (home / f"install-{tag}.txt").write_text(r.stdout + r.stderr)
    return r.returncode


def update(tag: str, home: Path, wiki: Path, assistant: str) -> int:
    pack = archive(tag)
    args = ["bash", str(pack / "scripts/update.sh"), str(wiki)]
    if vparts(tag) >= (0, 9, 0, 0):
        args += ["--assistant", assistant]
    # An old updater asks its questions whatever is on the other end, and
    # stops at the end of its input; it is answered no to each.
    r = subprocess.run(args, env=env(home), input="n\n" * 12, capture_output=True, text=True,
                       cwd=str(pack), timeout=900)
    (home / f"update-{tag}.txt").write_text(r.stdout + r.stderr)
    return r.returncode


def visible(wiki: Path) -> set:
    out = set()
    for root, dirs, files in os.walk(wiki):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (Path(root) / d).is_symlink()]
        for f in files:
            p = Path(root) / f
            if f.startswith(".") or p.is_symlink():
                continue
            out.add(str(p.relative_to(wiki)))
    return out


def synced_copy(src: Path, dst: Path) -> None:
    for rel in visible(src):
        d = dst / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, d)


def created_by_update() -> set:
    """(a): what this pack's updater makes in a wiki that has only the four."""
    home = ROOT / "d-current" / "home"
    wiki = home / "Wiki" / "Sam Wiki"
    for rel in ("CLAUDE.md", "wiki/Index.md", "wiki/log.md", "wiki/_context.md", "VERSION"):
        (wiki / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PACK / "vault-template" / rel, wiki / rel)
    (wiki / "VERSION").write_text((PACK / "VERSION").read_text())
    before = visible(wiki)
    r = subprocess.run(["bash", str(PACK / "scripts/update.sh"), str(wiki), "--assistant", "claude"],
                       env=env(home), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=900)
    (home / "update.txt").write_text(r.stdout + r.stderr)
    return visible(wiki) - before - {"VERSION"}


def one_run(job: tuple) -> dict:
    kind, tag, base, assistant = job
    home = ROOT / f"{kind}-{tag}-{base or 'fresh'}-{assistant}" / "home"
    wiki = home / "Wiki" / "Sam Wiki"
    home.mkdir(parents=True)
    if kind == "fresh":
        code = install(tag, home, wiki, assistant)
    else:
        code = install(base, home, wiki, "claude")
        if code == 0:
            code = update(tag, home, wiki, assistant)
    return {"job": job, "code": code, "home": str(home), "wiki": str(wiki),
            "files": sorted(visible(wiki)) if wiki.is_dir() else []}


def check(home: Path, wiki: Path) -> dict:
    r = subprocess.run(["/usr/bin/python3", str(ENGINE), "check", "--vault", str(wiki), "--json"],
                       env=env(home), capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"status": "no answer", "missing": [r.stderr[-200:]]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--table", action="store_true")
    ap.add_argument("--tags", nargs="*")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    STUBS.mkdir(parents=True)
    TMP.mkdir()
    for name in ("launchctl", "osascript", "crontab", "open"):
        s = STUBS / name
        s.write_text("#!/bin/sh\necho \"$0 $*\" >> \"$HOME/stand-ins.txt\"\nexit 0\n")
        s.chmod(0o755)

    # Releases with an updater (0.5.0 on); a wiki from the oldest release that
    # installs here (0.4.2, which has no VERSION file) and from 0.5.0 is then
    # brought up to each of them by that release's own updater.
    every = [t for t in tags() if vparts(t) >= (0, 5, 0, 0)]
    wanted = a.tags or every
    bases = [t for t in tags() if (0, 4, 2, 0) <= vparts(t) <= (0, 5, 0, 0)]
    jobs = [("fresh", bases[0], None, "claude")] if not a.tags else []
    for t in wanted:
        for asst in assistants(t):
            jobs.append(("fresh", t, None, asst))
            for b in bases:
                if vparts(b) < vparts(t):
                    jobs.append(("update", t, b, asst))
    print(f"{len(jobs)} wikis to make, from {len(wanted)} releases; practice folder {ROOT}", flush=True)
    for t in sorted({*bases, *wanted}, key=vparts):
        archive(t)          # unpacked once, before any run, so no run finds one half-made
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        results = list(ex.map(one_run, jobs))
    broken = [r for r in results if r["code"] != 0]
    for r in broken:
        print(f"  could not make: {r['job']} (exit {r['code']}; see {r['home']})")

    if a.table:
        d = created_by_update()
        certain = {}
        if broken:
            print("Some wikis could not be made, so no table is printed.")
            return 1
        for t in wanted:
            sets = [set(r["files"]) for r in results if r["job"][1] == t and r["code"] == 0]
            certain[t] = set.intersection(*sets) if sets else set()
        table = {}
        for x in sorted(d):
            since = None
            for i, t in enumerate(wanted):
                if all(x in certain[u] for u in wanted[i:]):
                    since = t.lstrip("v")
                    break
            if since:
                table[x] = since
        print("# made by this pack's updater when missing:", len(d))
        print("ARRIVED_BY_VERSION = {")
        for x, v in sorted(table.items(), key=lambda kv: (vparts(kv[1]), kv[0])):
            print(f"    {x!r}: {v!r},")
        print("}")
        print("# made by the updater but not certain in every wiki (left out):")
        for x in sorted(d - set(table)):
            print("#   " + x)
        return 0

    bad = 0
    for r in results:
        if r["code"] != 0:
            continue
        home = Path(r["home"]).parent / "second-mac"
        wiki = home / "Wiki" / "Sam Wiki"
        synced_copy(Path(r["wiki"]), wiki)
        c = check(home, wiki)
        if vparts(r["job"][1]) < (0, 5, 0, 0):
            # A wiki from before the version file: never called ready, and
            # the owner is told to update it on its first Mac first.
            ok = c.get("status") == "not-arrived" and c.get("maybe_old") is True
        else:
            ok = c.get("status") == "ready"
        bad += 0 if ok else 1
        print(("  ready      " if ok else "  NOT READY  ") + f"{r['job']}  {c.get('status')} {c.get('missing')}", flush=True)
    made = len(results) - len(broken)
    print(f"\n{made - bad} of {made} synced wikis ready, {bad} not; {len(broken)} could not be made")
    print(f"practice folder (left in place): {ROOT}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
