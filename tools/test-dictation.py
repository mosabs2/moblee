#!/usr/bin/env python3
"""Tests for the dictation extra (0.17.0): Handy, a free and open-source
speech-to-text app that types into any text field.

What is checked:
  1. the item on the checklist: its group, its place beside the read-aloud,
     its plain words, its cost and the room it takes, and that it works with
     any assistant, so an owner on ChatGPT alone may add it by name;
  2. the install step, with a stand-in `brew` on the PATH that only writes
     down what it was asked and lays a folder where the app would go: the
     cask by its exact name, the owner's three steps said, Handy opened only
     after its signature check, and nothing opened when that check fails;
  3. the signature check itself, read from a stand-in `codesign`;
  4. the check afterwards: not installed, not running, no speech model, and
     working, each said in plain words;
  5. the keys: Handy's own keys read from its settings file, said in words,
     and a warning when ChatGPT's app or superwhisper, which start on the same
     keys, is on the Mac; a note, not a guess, for other dictation apps.

Nothing is installed, opened or downloaded: every program the steps run is a
stand-in in a throwaway folder, and the home folder is a throwaway too.

Run from the Moblee folder: python3 tools/test-dictation.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
SETUP = PKG / "scripts" / "moblee-setup.py"
PASSED = 0
FAILED: list = []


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


def script(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(0o755)
    return path


def handy_settings(home: Path, keys: str | None = "option+space", model: str = "") -> None:
    folder = home / "Library" / "Application Support" / "com.pais.handy"
    folder.mkdir(parents=True, exist_ok=True)
    s = {"selected_model": model}
    if keys is not None:
        s["bindings"] = {"transcribe": {"id": "transcribe", "default_binding": "option+space", "current_binding": keys}}
    (folder / "settings_store.json").write_text(json.dumps({"settings": s}))


def test_item(m, tmp: Path) -> None:
    print("1. The item on the checklist")
    items = m.build_items()
    keys = [it.key for it in items]
    it = next((i for i in items if i.key == "dictation"), None)
    check(it is not None, "the checklist has a dictation item")
    if it is None:
        return
    check(keys.index("dictation") == keys.index("audio") + 1 and it.group == "Read and make things",
          "it sits beside the read-aloud, in Read and make things")
    check("Handy" in it.title and "any app" in it.what and "this Mac" in it.what and "Recommended" in it.what,
          "its words say what it does, where the model runs, and recommend it")
    check(len(it.what) <= 200 and all(c.isalnum() or c in " .,;/'!?-:()&" for c in it.what),
          "they fit the app's row unchanged (plain characters, 200 at most)")
    check(it.cost.startswith("free") and "MB" in it.cost and not it.cost.startswith("PAID"),
          "it is free, and the cost line names the model's download size")
    check(it.space_mb == m.HANDY_APP_MB + m.HANDY_MODEL_MB, "the room it takes is the app and the model together")
    check(it.needs == [] and it.signin and "Microphone" in it.signin and "Accessibility" in it.signin,
          "it needs no Homebrew first, and says what only the owner can do")
    check(m.how("dictation") == "terminal", "its from-scratch way is still recorded as terminal, though the app now adds it with no window and then shows the owner's steps")
    steps = m.OWNER_STEPS["dictation"]
    check([s[0] for s in steps] == ["Choose a speech model", "Allow Microphone", "Allow Accessibility"]
          and all(len(s[1]) < 70 for s in steps) and m.model_size_mb() in steps[0][1],
          "the owner's three cards: model, Microphone, Accessibility, each short, the model's size on the first")
    check("type your words for you" in steps[2][1], "the Accessibility card says why it is needed: so Handy can type for them")
    listed = json.loads(subprocess.run([sys.executable, str(SETUP), "--list", "--json"], capture_output=True, text=True,
                                       env=dict(os.environ, HOME=str(tmp / "list-home"))).stdout)
    entry = next((e for e in listed if e["key"] == "dictation"), {})
    check(entry.get("any_assistant") is True and entry.get("owner_steps") == steps,
          "the app's list carries it as working with any assistant, with the three cards")
    check([e["key"] for e in listed if e.get("any_assistant")] == ["dictation"], "and no other item is marked so")
    check(m.is_new("dictation", "0.17.0") and m.is_new("dictation", "0.17.4") and not m.is_new("dictation", "0.18.0")
          and not m.is_new("videos", "0.17.0"),
          "it is new for the 0.17 releases only, and nothing else is")

    print("   An owner on ChatGPT alone")
    home = tmp / "chatgpt-home"
    (home / ".config" / "moblee").mkdir(parents=True)
    (home / ".config" / "moblee" / "assistant").write_text("chatgpt\n")
    env = dict(os.environ, HOME=str(home))
    env.pop("CLAUDECODE", None)
    r = subprocess.run([sys.executable, str(SETUP)], capture_output=True, text=True, env=env, input="", timeout=120)
    check(r.returncode == 0 and "nothing here for you to add today" in r.stdout
          and "In the Moblee app, press Add more, then Read and make things." in r.stdout
          and "Talk instead of typing (Handy)" in r.stdout and "--only dictation" not in r.stdout,
          "the full checklist still stops, and sends them to dictation's row in the Moblee app, by its title")
    r = subprocess.run([sys.executable, str(SETUP), "--only", "videos"], capture_output=True, text=True, env=env,
                       input="", timeout=120)
    check("nothing here for you to add today" in r.stdout, "an item for Claude alone is still not added for them")
    gate = SETUP.read_text(encoding="utf-8")
    check("only_any = bool(args.only) and" in gate and "<= EVERY_ASSISTANT" in gate,
          "only a list made of items for any assistant gets past the stop")


def test_install(m, d, tmp: Path) -> None:
    print("2. The install step, with a stand-in brew on the PATH")
    apps = tmp / "Applications"
    apps.mkdir()
    prefix = tmp / "brew"
    asked = tmp / "brew-asked.txt"
    script(prefix / "bin" / "brew",
           f'echo "$@" >> "{asked}"\n'
           'if [ "$1" = install ] && [ "$2" = --cask ] && [ "$3" = handy ]; then\n'
           f'  mkdir -p "{apps}/Handy.app/Contents/MacOS"\n'
           'fi\nexit 0\n')
    said: list = []
    opened: list = []
    saved = {k: getattr(m, k) for k in ("brew_prefix", "say", "rule", "wait_for_return", "open_app", "handy_signed",
                                        "APPLICATIONS", "HOME", "install_handy_download", "PGREP")}
    m.brew_prefix = lambda: prefix
    m.say, m.rule = (lambda s="": said.append(s)), (lambda t: said.append(t))
    m.wait_for_return = lambda *a, **k: True
    m.open_app = lambda app: opened.append(app)
    m.APPLICATIONS, m.HOME = apps, tmp / "home"
    downloads: list = []
    m.install_handy_download = lambda: downloads.append(1) or False
    m.PGREP = str(script(tmp / "bin" / "pgrep-no", "exit 1\n"))
    try:
        m.handy_signed = lambda app, full=True: False
        result = m.install_dictation()
        check(asked.read_text().split("\n")[0] == "install --cask handy",
              "Homebrew is asked for the cask by its exact name, once")
        check(result is False and not opened, "a copy that fails the signature check is never opened")
        check(any("did not pass" in s for s in said) and (apps / "Handy.app").is_dir(),
              "the owner is told so plainly, and nothing is removed")
        said.clear()
        m.handy_signed = lambda app, full=True: True
        result = m.install_dictation()
        check(result is True and opened == [apps / "Handy.app"], "a signed copy is opened, once")
        check(asked.read_text().count("install") == 1, "Handy already in Applications is not installed again")
        text = "\n".join(said)
        check(all(t in text for t in ("Choose a speech model", "Allow Microphone", "Allow Accessibility")),
              "the owner's three steps are said in the window")
        check(m.model_size_mb() in text and "cannot read" in text,
              "with the model's size, and what Moblee cannot check, said plainly")
        check(not downloads, "with Homebrew there, the project's own download is not used")

        apps2 = tmp / "Applications-nobrew"
        apps2.mkdir()
        m.APPLICATIONS = apps2
        m.brew_prefix = lambda: None
        result = m.install_dictation()
        check(downloads == [1] and result is False, "without Homebrew, the project's own download is used instead")
    finally:
        for k, v in saved.items():
            setattr(m, k, v)

    print("3. The signature check, from a stand-in codesign")
    runs: list = []
    answers = {"codesign -dv": (0, "Identifier=com.pais.handy\nTeamIdentifier=" + d.TEAM_ID + "\n"),
               "codesign --verify": (0, ""), "spctl": (0, "accepted\n")}

    def fake_run(cmd, timeout=None, **kw):
        cmd = [Path(cmd[0]).name] + list(cmd[1:])   # the Mac's own tools are named by full path
        runs.append(cmd)
        for k, v in answers.items():
            if " ".join(cmd).startswith(k):
                return v
        return 1, ""

    kept = m.run
    m.run = fake_run
    try:
        app = tmp / "Applications" / "Handy.app"
        check(m.handy_signed(app) is True, "the maker's team, codesign's strict check and Gatekeeper: signed")
        req = d.MAKER_REQUIREMENT
        check(req == 'anchor apple generic and certificate leaf[subject.OU] = "' + d.TEAM_ID + '"'
              and all(c[1:2] != ["-dv"] for c in runs)
              and all("-R" in c and c[c.index("-R") + 1] == "=" + req for c in runs if c[0] == "codesign"),
              "(0.18.0 review) the maker's team is a requirement codesign must prove; -dv's lines are never read")
        # An ad-hoc signature can put "TeamIdentifier=<the maker's>" on a line
        # of its own (codesign -i with a newline in it): -dv says it, and the
        # requirement does not hold.
        answers["codesign -dv"] = (0, "Identifier=x\nTeamIdentifier=" + d.TEAM_ID + "\nTeamIdentifier=not set\n")
        answers["codesign --verify"] = (3, "test-requirement: code failed to satisfy specified code requirement(s)\n")
        check(m.handy_signed(app) is False and m.handy_signed(app, full=False) is False,
              "a copy whose -dv lines name the maker's team but which fails the requirement is refused, in both forms")
        answers["codesign --verify"] = (0, "")
        answers["spctl"] = (3, "rejected\n")
        check(m.handy_signed(app) is False and m.handy_signed(app, full=False) is True,
              "a copy Gatekeeper rejects is refused at install; the quick check proves the requirement only")
        answers["codesign --verify"] = (1, "code object is not signed at all\n")
        check(m.handy_signed(app, full=False) is False, "an unsigned copy is refused")
    finally:
        m.run = kept


def test_check(m, d, tmp: Path) -> None:
    print("4. The check afterwards")
    home = tmp / "check-home"
    apps = tmp / "check-apps"
    apps.mkdir()
    saved = {k: getattr(m, k) for k in ("HOME", "APPLICATIONS", "handy_signed", "PGREP")}
    m.HOME, m.APPLICATIONS = home, apps
    m.handy_signed = lambda app, full=True: True
    yes, no = str(script(tmp / "bin" / "pgrep-yes", "exit 0\n")), str(script(tmp / "bin" / "pgrep-no2", "exit 1\n"))
    try:
        m.PGREP = yes
        ok, said = m.check_dictation()
        check(ok is False and "not installed" in said, "no Handy: not installed")
        (apps / "Handy.app" / "Contents" / "MacOS").mkdir(parents=True)
        m.PGREP = no
        ok, said = m.check_dictation()
        check(ok is False and "not running" in said and "open Handy" in said, "installed but not running: says to open it")
        m.PGREP = yes
        ok, said = m.check_dictation()
        check(ok is False and "no speech model" in said, "running, never opened: no speech model yet")
        handy_settings(home, model="")
        ok, said = m.check_dictation()
        check(ok is False and "no speech model" in said, "running with no model chosen: says to choose one")
        handy_settings(home, model="handy-computer/parakeet-unified-en-0.6b-gguf/parakeet-unified-en-0.6b-Q8_0.gguf")
        ok, said = m.check_dictation()
        check(ok is True and "Option and Space" in said, "a model chosen: works, and says which keys to hold")
        (home / "Library" / "Application Support" / "com.pais.handy" / "settings_store.json").write_text("{broken")
        ok, said = m.check_dictation()
        check(ok is None and "cannot be told" in said, "settings that cannot be read: cannot tell, never not working")
        m.handy_signed = lambda app, full=True: False
        ok, said = m.check_dictation()
        check(ok is False and "not signed" in said, "a copy not signed by its maker: not working, and said")
    finally:
        for k, v in saved.items():
            setattr(m, k, v)


def test_keys(m, d, tmp: Path) -> None:
    print("5. The keys")
    check(d.say_keys("option+space") == "Option and Space"
          and d.say_keys("option_left+command_left") == "left Option and left Command"
          and d.say_keys("ctrl+shift+d") == "Control, Shift and D", "keys are said in words")
    check(d.same_keys("option+space", "alt+space") and d.same_keys("space+option", "option+space")
          and d.same_keys("option_left+space", "option+space") and not d.same_keys("option_left+space", "option_right+space")
          and not d.same_keys("option+space", "option+shift+space") and not d.same_keys("", "option+space"),
          "the same press is the same keys, however it is written")
    check(d.hotkey({}) == "option+space" and d.hotkey({"bindings": {"transcribe": {"current_binding": "F13"}}}) == "f13",
          "Handy's keys are its own setting, or Option and Space when it has none yet")

    home = tmp / "keys-home"
    apps = tmp / "keys-apps"
    (apps / "Handy.app" / "Contents" / "MacOS").mkdir(parents=True)
    no = str(script(tmp / "bin" / "pgrep-no3", "exit 1\n"))
    handy_settings(home, keys="option+space", model="m")
    r = d.reading(home, [apps], no)
    check(r["warnings"] == [] and r["notes"] == [], "nothing else on the Mac: no warning")
    (apps / "ChatGPT.app").mkdir()
    r = d.reading(home, [apps], no)
    check(len(r["warnings"]) == 1 and "ChatGPT's app" in r["warnings"][0] and "Option and Space" in r["warnings"][0],
          "ChatGPT's app on the Mac, on the same keys: a warning naming it and the keys")
    (apps / "superwhisper.app").mkdir()
    r = d.reading(home, [apps], no)
    check(len(r["warnings"]) == 2 and any("superwhisper" in w for w in r["warnings"]), "superwhisper too: a second warning")
    handy_settings(home, keys="option_left+command_left", model="m")
    r = d.reading(home, [apps], no)
    check(r["warnings"] == [], "Handy moved to other keys: no warning")
    (apps / "VoiceInk.app").mkdir()
    r = d.reading(home, [apps], no)
    check(r["warnings"] == [] and len(r["notes"]) == 1 and "cannot read" in r["notes"][0],
          "another dictation app whose keys cannot be read: a plain note, never a guessed warning")
    names = [n for n, _ in d.OTHER_DICTATION]
    check(names == sorted(names, key=str.lower), "the other dictation apps are listed alphabetically, favouring none")
    check("cannot read" in d.LIMITS and "Dictation" in d.LIMITS, "the offer says plainly what the check cannot see")

    saved = {k: getattr(m, k) for k in ("HOME", "APPLICATIONS", "handy_signed", "PGREP")}
    m.HOME, m.APPLICATIONS = home, apps
    m.handy_signed = lambda app, full=True: True
    m.PGREP = str(script(tmp / "bin" / "pgrep-yes2", "exit 0\n"))
    try:
        handy_settings(home, keys="option+space", model="m")
        ok, said = m.check_dictation()
        check(ok is True and "Warning:" in said and "ChatGPT's app" in said, "the check afterwards carries the warning")
    finally:
        for k, v in saved.items():
            setattr(m, k, v)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="moblee-dictation."))
    os.environ["HOME"] = str(tmp / "home")
    (tmp / "home").mkdir()
    # (0.18.0 review) the stand-in brew's folder, named, so the practice run
    # lets it run: nothing else in the throwaway folder counts as a stand-in
    os.environ["MOBLEE_PRACTICE_STAND_INS"] = str(tmp / "brew" / "bin")
    print(f"Moblee dictation tests (throwaway folder {tmp})")
    m = load("moblee_setup_dictation", SETUP)
    d = m.dictation()
    test_item(m, tmp)
    test_install(m, d, tmp)
    test_check(m, d, tmp)
    test_keys(m, d, tmp)
    print(f"\n{PASSED} passed, {len(FAILED)} failed")
    for f in FAILED:
        print("  failed:", f)
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
