#!/usr/bin/env python3
"""Tests for 0.17.0: every install Moblee runs from the internet stays pinned.

An outside review found Homebrew's installer taken from HEAD with no check,
the Mac apps link (which reads Mail, Notes and Calendars) installed at
whatever version was newest, and the PDF packages and a third-party plugin
unpinned. These cases fail if any of those install lines loses its pin:

  1. Homebrew's installer comes from one commit, never HEAD, and its SHA-256
     is checked before it runs: a download that does not match is never run.
  2. The Mac apps link is installed at one exact version.
  3. The PDF packages carry exact versions, the same list in every place that
     installs them or tells an owner how to.
  4. A third-party plugin source is pinned to a tag where it publishes one;
     a source that cannot be pinned is named here, so a new one cannot slip
     in unpinned.
  5. (0.17.0) Dictation (Handy): the cask by its exact name, and the
     project's own download at one version with its SHA-256 checked before
     the disk image is opened.

The setup script is loaded as a module and its install steps are run with
stand-ins, so nothing is installed and nothing reaches the network.

Run from the Moblee folder: python3 tools/test-pins.py
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import os
import re
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
SETUP = PKG / "scripts" / "moblee-setup.py"
PASSED = 0
FAILED: list = []

# Plugin sources that publish no tags, so Claude Code cannot hold them to one
# version (it reads "owner/repo#ref" as a branch or tag, and refuses a bare
# commit). Each is named so that adding a new unpinned source fails here.
UNPINNABLE_PLUGIN_SOURCES = {
    "anthropics/skills": "first-party, no tags",
    "anthropics/claude-plugins-official": "first-party, no tags",
    "remotion-dev/claude-code-plugin": "no tags; its catalogue points the plugin at the repository itself",
    "kepano/obsidian-skills": "no tags",
}


def check(cond: bool, what: str) -> None:
    global PASSED
    if cond:
        PASSED += 1
        print(f"  ok    {what}")
    else:
        FAILED.append(what)
        print(f"  FAIL  {what}")


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def exact(spec: str) -> bool:
    return re.fullmatch(r"[A-Za-z0-9_.\-]+==\d+(\.\d+)*", spec) is not None


def pip_lines(text: str) -> list:
    """Every pip install line in a file that names weasyprint."""
    return [ln.strip() for ln in text.splitlines()
            if "pip" in ln and "install" in ln and "weasyprint" in ln]


def test_homebrew(m, tmp: Path) -> None:
    print("Homebrew's installer")
    check(re.fullmatch(r"[0-9a-f]{40}", m.HOMEBREW_INSTALLER_COMMIT) is not None,
          "the installer is pinned to a full commit")
    check(m.HOMEBREW_INSTALLER.startswith("https://raw.githubusercontent.com/Homebrew/install/")
          and m.HOMEBREW_INSTALLER_COMMIT in m.HOMEBREW_INSTALLER and "/HEAD/" not in m.HOMEBREW_INSTALLER,
          "it is fetched at that commit, never HEAD")
    check(re.fullmatch(r"[0-9a-f]{64}", m.HOMEBREW_INSTALLER_SHA256) is not None,
          "its SHA-256 is written down")

    good = b"#!/bin/bash\necho the reviewed installer\n"
    bad = b"#!/bin/bash\necho something else\n"
    kept = m.HOMEBREW_INSTALLER_SHA256
    m.HOMEBREW_INSTALLER_SHA256 = hashlib.sha256(good).hexdigest()
    ran: list = []
    said: list = []

    def fake_run(cmd, timeout=None, interactive=False, **kw):
        ran.append(list(cmd))
        if cmd and cmd[0] == "curl":
            Path(cmd[cmd.index("-o") + 1]).write_bytes(serve["body"])
            return 0, ""
        return 0, ""

    serve = {"body": bad}
    saved = {k: getattr(m, k) for k in ("run", "say", "homebrew_ok", "wait_for_return", "brew_prefix",
                                        "ensure_brew_on_path", "rule")}
    m.run, m.say = fake_run, lambda s="": said.append(s)
    m.homebrew_ok, m.wait_for_return = (lambda: False), (lambda *a, **k: True)
    m.brew_prefix, m.ensure_brew_on_path, m.rule = (lambda: Path("/opt/homebrew")), (lambda: None), (lambda *a: None)
    try:
        result = m.install_homebrew()
        check(result is False and not any(c[:1] == ["/bin/bash"] for c in ran),
              "a download that does not match is never run")
        check(any("did not match" in s for s in said), "and the owner is told so, plainly")
        ran.clear()
        serve["body"] = good
        result = m.install_homebrew()
        check(result is True and any(c[:1] == ["/bin/bash"] for c in ran),
              "the matching download runs")
        check(any(c[:1] == ["curl"] and m.HOMEBREW_INSTALLER in c for c in ran),
              "the download asks for the pinned address")
    finally:
        for k, v in saved.items():
            setattr(m, k, v)
        m.HOMEBREW_INSTALLER_SHA256 = kept
    check(m.homebrew_installer_matches(tmp / "no-such-file") is False, "a missing download does not match")


def test_orchard(m, text: str) -> None:
    print("The Mac apps link")
    check(m.ORCHARD_PACKAGE == "@l22-io/orchard-mcp", "the package is the one reviewed")
    check(re.fullmatch(r"\d+\.\d+\.\d+", m.ORCHARD_VERSION) is not None,
          f"it has one exact version ({m.ORCHARD_VERSION})")
    calls = [ln.strip() for ln in text.splitlines() if '"install", "-g"' in ln]
    check(len(calls) == 1 and 'ORCHARD_PACKAGE + "@" + ORCHARD_VERSION' in calls[0],
          "the npm install names that version")
    check(not re.search(r'"install",\s*"-g",\s*ORCHARD_PACKAGE\s*\]', text),
          "no install line names the package without its version")


def test_pdf(m, tmp: Path, text: str) -> None:
    print("The PDF packages")
    pins = list(m.PDF_PACKAGES)
    names = [p.split("==")[0].lower() for p in pins]
    check(names == ["weasyprint", "markdown", "jinja2", "pyyaml", "pypdf"],
          "the list is the five the renderer imports")
    check(all(exact(p) for p in pins), f"each has an exact version ({' '.join(pins)})")
    check('"weasyprint", "markdown"' not in text, "the setup script holds no unpinned list")

    captured: list = []
    saved = {k: getattr(m, k) for k in ("brew_install", "pdf_python", "renders_pdfs", "run_logged",
                                        "install_plugin", "CONFIG_DIR", "PDF_PYTHON_FILE")}
    m.brew_install = lambda *a, **k: True
    m.pdf_python = lambda: "/opt/homebrew/bin/python3"
    renders = iter([False, True])
    m.renders_pdfs = lambda py: next(renders, True)
    m.run_logged = lambda cmd, *a, **k: captured.append(list(cmd)) or True
    m.install_plugin = lambda *a, **k: True
    m.CONFIG_DIR = tmp / "config"
    m.PDF_PYTHON_FILE = tmp / "config" / "pdf-python"
    try:
        m.install_documents()
    finally:
        for k, v in saved.items():
            setattr(m, k, v)
    pip = [c for c in captured if "pip" in c]
    check(len(pip) == 1 and pip[0][-len(pins):] == pins, "the setup installs exactly those versions")

    sh = (PKG / "scripts" / "install-skills.sh").read_text(encoding="utf-8")
    arr = re.search(r"^\s*PDF_PACKAGES=\(([^)]*)\)", sh, re.M)
    check(arr is not None and arr.group(1).split() == pins,
          "install-skills.sh holds the same list")
    sh_installs = [ln.strip() for ln in sh.splitlines()
                   if re.search(r'(\$PIP_CMD"|pip) install --user', ln)]
    check(len(sh_installs) == 2 and all('"${PDF_PACKAGES[@]}"' in ln for ln in sh_installs)
          and not pip_lines(sh),
          "both of its pip lines install that list and nothing unpinned")

    want = "pip install --break-system-packages " + " ".join(pins)
    for rel in ("skills/README.md", "skills/wiki-to-pdf/README.md", "skills/wiki-to-pdf/SKILL.md"):
        lines = pip_lines((PKG / rel).read_text(encoding="utf-8"))
        check(lines == [want], f"{rel} tells an owner the same versions")


def test_plugins(m, text: str, tree) -> None:
    print("Plugins")
    check(m.VIDEO_PLUGIN_SOURCE.startswith("bradautomates/claude-video#v")
          and re.fullmatch(r"[^#]+#v\d+(\.\d+)*", m.VIDEO_PLUGIN_SOURCE) is not None,
          f"the video plugin is pinned to a release tag ({m.VIDEO_PLUGIN_SOURCE})")
    sources = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "install_plugin" and node.args:
            a = node.args[0]
            if isinstance(a, ast.Constant):
                sources.append(a.value)
            elif isinstance(a, ast.Name):
                sources.append(getattr(m, a.id, a.id))
            else:
                sources.append("<computed>")
    check(len(sources) >= 5, f"every plugin install is found ({len(sources)})")
    loose = [s for s in sources if "#" not in s and s not in UNPINNABLE_PLUGIN_SOURCES]
    check(not loose, "every plugin source is pinned or named as one that cannot be"
          + (f" (loose: {', '.join(loose)})" if loose else ""))


def test_handy(m, tmp: Path, text: str) -> None:
    """(0.17.0) The dictation extra: Homebrew's cask by its one name, and,
    where Homebrew is absent, the project's own download at one version,
    checked before it is opened."""
    print("Dictation (Handy)")
    check(m.HANDY_CASK == "handy", "Homebrew's cask is named exactly (handy)")
    check(re.fullmatch(r"\d+\.\d+\.\d+", m.HANDY_VERSION) is not None, f"the download has one exact version ({m.HANDY_VERSION})")
    ok_urls = all(url == ("https://github.com/cjpais/Handy/releases/download/v" + m.HANDY_VERSION + "/Handy_"
                          + m.HANDY_VERSION + ("_aarch64.dmg" if arch == "arm64" else "_x64.dmg"))
                  for arch, (url, _) in m.HANDY_DOWNLOADS.items())
    check(set(m.HANDY_DOWNLOADS) == {"arm64", "x86_64"} and ok_urls,
          "both chips' downloads come from the project's own release at that version")
    check(all(re.fullmatch(r"[0-9a-f]{64}", sha) for _, sha in m.HANDY_DOWNLOADS.values())
          and len({sha for _, sha in m.HANDY_DOWNLOADS.values()}) == 2,
          "each has its own SHA-256 written down")
    check(re.fullmatch(r"[A-Z0-9]{10}", m.dictation().TEAM_ID) is not None, "the maker's signing team is written down")
    check(m.HANDY_MODEL_BYTES > 100_000_000 and m.HANDY_MODEL_MB == round(m.HANDY_MODEL_BYTES / 1_000_000),
          "the speech model's size is the project's own byte count, not a round guess")
    check(not re.search(r'brew_install\(\["handy"\]', text) and "brew_install([HANDY_CASK], cask=True)" in text,
          "the cask is installed by its pinned name, as a cask")

    good = b"a reviewed disk image\n"
    bad = b"something else\n"
    kept = dict(m.HANDY_DOWNLOADS)
    for k in list(m.HANDY_DOWNLOADS):
        m.HANDY_DOWNLOADS[k] = (m.HANDY_DOWNLOADS[k][0], hashlib.sha256(good).hexdigest())
    ran: list = []
    said: list = []
    serve = {"body": bad}
    apps = tmp / "handy-apps"
    apps.mkdir()

    def fake_run(cmd, timeout=None, interactive=False, **kw):
        # the steps name the Mac's own tools by full path; read them by name
        cmd = [Path(cmd[0]).name] + list(cmd[1:])
        ran.append(cmd)
        if cmd[0] == "curl":
            Path(cmd[cmd.index("-o") + 1]).write_bytes(serve["body"])
        elif cmd[0] == "hdiutil" and cmd[1] == "attach":
            disk = Path(cmd[cmd.index("-mountpoint") + 1])
            (disk / "Handy.app" / "Contents" / "MacOS").mkdir(parents=True)
        elif cmd[0] == "ditto":
            (Path(cmd[2]) / "Contents" / "MacOS").mkdir(parents=True)
        return 0, ""

    saved = {k: getattr(m, k) for k in ("run", "say", "APPLICATIONS")}
    m.run, m.say, m.APPLICATIONS = fake_run, (lambda s="": said.append(s)), apps
    try:
        result = m.install_handy_download()
        check(result is False and not any(c[:2] == ["hdiutil", "attach"] for c in ran),
              "a download that does not match is never opened")
        check(any("did not match" in s for s in said), "and the owner is told so, plainly")
        check(any(c[0] == "curl" and m.handy_download()[0] in c for c in ran), "the download asks for the pinned address")
        ran.clear()
        serve["body"] = good
        result = m.install_handy_download()
        check(result is True and (apps / "Handy.app").is_dir(),
              "the matching download is opened and Handy copied into Applications")
        check(any(c[:2] == ["hdiutil", "detach"] for c in ran), "and the disk image is closed again")
    finally:
        for k, v in saved.items():
            setattr(m, k, v)
        m.HANDY_DOWNLOADS.clear()
        m.HANDY_DOWNLOADS.update(kept)


def test_quiet_paths(m, tmp: Path, text: str) -> None:
    """(stage 3) The installs the Moblee app now runs with no window take the
    same pinned lines as the Terminal window: Handy's cask by its name or the
    project's own checked download, Ollama's cask, and no new place in the
    script that fetches from the internet. Homebrew's own installer is never
    reached from a run with no window."""
    print("The paths with no window (stage 3)")
    asked: list = []
    saved = {k: getattr(m, k) for k in ("brew_install", "install_handy_download", "homebrew_ok", "say", "rule",
                                        "handy_signed", "APPLICATIONS", "HOME", "QUIET", "install_homebrew")}
    apps = tmp / "quiet-apps"
    apps.mkdir()
    m.QUIET = True
    m.say, m.rule = (lambda s="": None), (lambda t: None)
    m.handy_signed = lambda app, full=True: True
    m.APPLICATIONS, m.HOME = apps, tmp / "home"
    homebrew_installer: list = []
    m.install_homebrew = lambda: homebrew_installer.append(1) or False

    def fake_brew(formulas, cask=False):
        asked.append((list(formulas), cask))
        (apps / "Handy.app" / "Contents" / "MacOS").mkdir(parents=True, exist_ok=True)
        return True
    try:
        m.brew_install = fake_brew
        m.homebrew_ok = lambda: True
        m.install_handy_download = lambda: asked.append("download") or False
        got = m.install_dictation()
        check(asked == [([m.HANDY_CASK], True)] and got == m.WAITING,
              "with Homebrew, the quiet dictation add asks for the same cask by its pinned name, as a cask")
        asked.clear()
        apps2 = tmp / "quiet-apps-nobrew"
        apps2.mkdir()
        m.APPLICATIONS = apps2
        m.homebrew_ok = lambda: False
        got = m.install_dictation()
        check(asked == ["download"] and got is False,
              "without Homebrew it uses the project's own download, which checks its SHA-256 before opening it")
        check(not homebrew_installer, "and Homebrew's own installer is never started from a run with no window")
    finally:
        for k, v in saved.items():
            setattr(m, k, v)
    check(text.count("HOMEBREW_INSTALLER_SHA256 = ") == 1 and text.count("HANDY_DOWNLOADS = {") == 1
          and text.count('ORCHARD_VERSION = "') == 1 and text.count("PDF_PACKAGES = [") == 1,
          "each pin is written in one place only, so a quiet path cannot carry a copy of its own")
    check('brew_install(["ollama"], cask=True)' in text and '["brew", "install", "--cask", "ollama"]' in text,
          "memory search's quiet add asks Homebrew for the same Ollama cask the Terminal window does")
    fetches = [ln.strip() for ln in text.splitlines() if 'run(["curl"' in ln]
    check(len(fetches) == 2 and all("HOMEBREW_INSTALLER" in ln or "url" in ln for ln in fetches),
          "the script still fetches with curl in exactly two places: Homebrew's pinned installer and Handy's pinned download")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="moblee-pins."))
    os.environ["HOME"] = str(tmp / "home")
    (tmp / "home").mkdir()
    print(f"Moblee pinned-install tests (throwaway folder {tmp})")
    m = load("moblee_setup_pins", SETUP)
    text = SETUP.read_text(encoding="utf-8")
    tree = ast.parse(text)
    test_homebrew(m, tmp)
    test_orchard(m, text)
    test_pdf(m, tmp, text)
    test_plugins(m, text, tree)
    test_handy(m, tmp, text)
    test_quiet_paths(m, tmp, text)
    print(f"\n{PASSED} passed, {len(FAILED)} failed")
    for f in FAILED:
        print("  failed:", f)
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
