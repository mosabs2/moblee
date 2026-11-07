#!/usr/bin/env python3
"""Read the dictation extra's facts from their sources, at release time, and
say whether the pack's pinned copies still match (0.17.0).

    python3 tools/handy-facts.py

It reads, over the network and changing nothing:

  - Homebrew's cask for Handy (formulae.brew.sh/api/cask/handy.json): its
    version, and the address and SHA-256 of the download for each chip;
  - GitHub's own record of that release's assets (their SHA-256 digests);
  - Handy's model catalogue at that version (src-tauri/src/catalog/catalog.json):
    the size in bytes of the model it suggests first for English.

and compares them with HANDY_VERSION, HANDY_DOWNLOADS and HANDY_MODEL_BYTES in
scripts/moblee-setup.py. It never edits the setup script: a pin is moved by a
person who has read what changed. Exit 0 when everything matches, 1 when
something differs, 2 when a source could not be read.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import urllib.request
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
CASK = "https://formulae.brew.sh/api/cask/handy.json"
RELEASE = "https://api.github.com/repos/cjpais/Handy/releases/tags/v{v}"
CATALOGUE = "https://raw.githubusercontent.com/cjpais/Handy/v{v}/src-tauri/src/catalog/catalog.json"
FIRST_FOR_ENGLISH = "parakeet-unified-en-0.6b"


def fetch(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "moblee-handy-facts"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> int:
    spec = importlib.util.spec_from_file_location("moblee_setup_facts", PKG / "scripts" / "moblee-setup.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    try:
        cask = fetch(CASK)
        version = cask["version"]
        intel = cask.get("variations", {}).get("sonoma", {})
        live = {"arm64": (cask["url"], cask["sha256"]), "x86_64": (intel.get("url"), intel.get("sha256"))}
        assets = {a["name"]: (a.get("digest") or "").replace("sha256:", "") for a in fetch(RELEASE.format(v=version))["assets"]}
        models = fetch(CATALOGUE.format(v=version))["models"]
        first = next(x for x in models if x["id"] == FIRST_FOR_ENGLISH)
        size = first["files"][first["quant"]]["size"]
    except Exception as exc:
        print(f"A source could not be read: {exc}")
        return 2
    differs = []
    print(f"Homebrew's cask: Handy {version}   (pinned: {m.HANDY_VERSION})")
    if version != m.HANDY_VERSION:
        differs.append("version")
    for chip, (url, sha) in live.items():
        name = (url or "").rsplit("/", 1)[-1]
        github = assets.get(name, "")
        print(f"  {chip}: {url}\n    cask {sha}\n    GitHub {github or '(no digest)'}")
        if github and github != sha:
            differs.append(f"{chip}: the cask and GitHub disagree")
        if (url, sha) != tuple(m.HANDY_DOWNLOADS.get(chip, ("", ""))):
            differs.append(f"{chip} download")
    print(f"First model for English ({FIRST_FOR_ENGLISH}, {first['quant']}): {size} bytes   (pinned: {m.HANDY_MODEL_BYTES})")
    if size != m.HANDY_MODEL_BYTES:
        differs.append("model size")
    print("")
    print("Everything matches." if not differs else "Differs: " + "; ".join(differs))
    return 0 if not differs else 1


if __name__ == "__main__":
    sys.exit(main())
