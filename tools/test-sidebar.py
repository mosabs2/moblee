#!/usr/bin/env python3
"""Tests for the sidebar setup (0.17.0), the optional `sidebar` item: the Hub
recipe sidebar-sorter, set up by the assistant in conversation in Claude's
Code tab. Every case runs in a throwaway home folder; nothing on this Mac is
read or changed, and nothing reaches GitHub.

What is checked:
  1. the checklist's entry: a "say" item with its three cards, a recommendation,
     its cost, the Hub it needs, and that it is not for ChatGPT or claude.ai;
  2. where it stands, read from files alone: ChatGPT, no wiki, no Hub, a copied
     hub folder, a Hub without the recipe, ready, half set up, and set up;
  3. the Terminal checklist's hand-off: it installs nothing, says how to join
     the Hub when there is none, and says what to say when there is;
  4. the page of what the wiki can do lists it as said to Claude;
  5. the check-up's F75: the page and the rules-file section belong together;
  6. the band above the prompt, which the recipe leans on, never clears a
     conversation by itself (the recipe's 1.2.0 rule).

Run from the Moblee folder: python3 tools/test-sidebar.py
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
SETUP = PKG / "scripts" / "moblee-setup.py"
DOCTOR = PKG / "scripts" / "moblee-doctor.py"
CATALOGUE = PKG / "scripts" / "catalogue-page.py"
PASSED = 0
FAILED: list[str] = []
SNIPPET = "# Wiki rules\n\n## Tools\n\nSomething.\n\n## The sidebar\n\n**Every Claude Code chat files itself.**\n"


def check(cond: bool, what: str) -> None:
    global PASSED
    if cond:
        PASSED += 1
        print(f"  ok    {what}")
    else:
        FAILED.append(what)
        print(f"  FAIL  {what}")


def load(path: Path, name: str, home: Path | None = None):
    """A fresh copy of a script, as if it ran in `home`: the setup script reads
    the home folder once, when it is loaded."""
    old = os.environ.get("HOME")
    if home is not None:
        os.environ["HOME"] = str(home)
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        if old is not None:
            os.environ["HOME"] = old
    return mod


def make_home(root: Path, assistant: str = "claude", wiki: bool = True) -> tuple[Path, Path]:
    home = root / "home"
    vault = home / "Wiki" / "Test Wiki"
    cfg = home / ".config" / "moblee"
    cfg.mkdir(parents=True)
    (cfg / "assistant").write_text(assistant + "\n")
    if wiki:
        (vault / "wiki").mkdir(parents=True)
        (vault / "wiki" / "Index.md").write_text("# Index\n")
        (vault / "CLAUDE.md").write_text("# Wiki rules\n\n## Tools\n\nSomething.\n")
        (cfg / "vault-path").write_text(str(vault) + "\n")
    return home, vault


def link_hub(vault: Path, recipe: bool = True) -> None:
    """A hub folder as a linked clone looks to the item: a git folder with a
    hub.json, and the recipe on its shelf."""
    hub = vault / "hub"
    (hub / ".git").mkdir(parents=True)
    (hub / "hub.json").write_text(json.dumps({"name": "Test Hub", "address": "https://github.com/test/hub.git"}))
    if recipe:
        (hub / "recipes" / "sidebar-sorter").mkdir(parents=True)
        (hub / "recipes" / "sidebar-sorter" / "recipe.json").write_text(json.dumps({"id": "sidebar-sorter", "version": "1.2.0"}))


def state(home: Path) -> tuple[str, str, tuple]:
    ms = load(SETUP, "ms", home)
    word, detail = ms.sidebar_state()
    return word, detail, ms.check_sidebar()


def hand_off(home: Path, answer: str | None) -> tuple[bool, str]:
    """install_sidebar, as the Terminal checklist runs it, with the owner's answer."""
    ms = load(SETUP, "ms", home)
    ms.ask = lambda prompt: answer
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        ok = ms.install_sidebar()
    return ok, out.getvalue()


def test_entry(tmp: Path) -> None:
    print("\n1. The checklist's entry")
    home = tmp / "entry"
    home.mkdir()
    env = dict(os.environ, HOME=str(home))
    env.pop("MOBLEE_VAULT", None)
    listed = subprocess.run([sys.executable, str(SETUP), "--list", "--json"], env=env, capture_output=True, text=True, timeout=120)
    items = {i["key"]: i for i in json.loads(listed.stdout)}
    it = items.get("sidebar", {})
    check(bool(it), "the sidebar setup is on the list, under the key 'sidebar'")
    check(it.get("how") == "say", "it is a 'say' item: the assistant sets it up in conversation")
    steps = it.get("steps", [])
    check(len(steps) == 3 and all(len(s) == 2 and len(s[1]) < 70 for s in steps),
          "it has the three cards the app shows, each with a short title and a line under seventy characters")
    check(steps[1][1].startswith("Say or type: set up my sidebar.") if len(steps) == 3 else False,
          "the second card gives the words to say or type")
    what = it.get("what", "")
    check(what.startswith("Recommended") and len(what) <= 200,
          "its line starts with the recommendation and fits the app's two hundred characters")
    check("Hub" in what and "ChatGPT" in what and "claude.ai" in what,
          "its line says it needs the Hub and is not for ChatGPT or claude.ai")
    check(it.get("paid") is False and it.get("cost", "").startswith("free") and "allowance" in it.get("cost", ""),
          "its cost is said: free, with a little of the Claude allowance")
    check(it.get("minutes") == 15 and it.get("needs") == [], "about 15 minutes, and it stands on no Homebrew or Node")
    check(it.get("group") == "Looking after the wiki", "it sits with the wiki's habits")
    plain = subprocess.run([sys.executable, str(SETUP), "--list"], env=env, capture_output=True, text=True, timeout=120).stdout
    check(any(line.startswith("sidebar ") for line in plain.splitlines()), "the plain list prints it too")
    rep = subprocess.run([sys.executable, str(SETUP), "--parts"], env=env, capture_output=True, text=True, timeout=120)
    extras = json.loads(rep.stdout).get("extras", {})
    check(extras.get("sidebar") == "unknown", "the parts report the Add more screen draws carries it, never looked at yet")
    # (stage 3) The list now answers how each item is added on the Mac at hand.
    # The sidebar is set up in conversation whatever the Mac has.
    hows = set()
    for mac in ("none", "homebrew node devtools chrome gh ollama"):
        practice = dict(env, MOBLEE_PRACTICE="1", MOBLEE_PRACTICE_MAC=mac)
        out = subprocess.run([sys.executable, str(SETUP), "--list", "--json"], env=practice, capture_output=True,
                             text=True, timeout=120).stdout
        hows.add(next((i["how"] for i in json.loads(out) if i["key"] == "sidebar"), None))
        steps_now = next((i["steps"] for i in json.loads(out) if i["key"] == "sidebar"), [])
        hows.add("same steps" if steps_now == steps else "other steps")
    check(hows == {"say", "same steps"}, "on a Mac with nothing and on one with everything, it is the same 'say' item with the same three cards")
    gate = SETUP.read_text(encoding="utf-8")
    check('"sidebar": "say"' in gate and 'ALWAYS_QUIET = {' in gate and '"sidebar"' not in gate.split("ALWAYS_QUIET = {", 1)[1].split("}", 1)[0],
          "and it is never one the app adds with no window: the assistant sets it up with the owner")


def test_state(tmp: Path) -> None:
    print("\n2. Where it stands, read from files alone")
    home, _ = make_home(tmp / "chatgpt", "chatgpt")
    word, detail, (ok, _) = state(home)
    check(word == "chatgpt" and not ok and "ChatGPT" in detail and "Code tab" in detail,
          "ChatGPT alone: nothing to set up, and it says it is for Claude's Code tab only")

    home, _ = make_home(tmp / "no-wiki", wiki=False)
    word, _, (ok, _) = state(home)
    check(word == "no-wiki" and not ok, "no wiki: not set up, and nothing breaks")

    home, vault = make_home(tmp / "no-hub")
    word, detail, (ok, _) = state(home)
    check(word == "no-hub" and not ok, "no Hub: not set up")
    check("needs the Moblee Hub" in detail and "Add more" in detail and "keeper" in detail,
          "and it says plainly that it needs the Hub, and how to join")

    home, vault = make_home(tmp / "copied-hub")
    (vault / "hub").mkdir()
    (vault / "hub" / "hub.json").write_text("{}")
    check(state(home)[0] == "no-hub", "a hub folder that was copied, not joined, is no Hub")

    home, vault = make_home(tmp / "no-recipe")
    link_hub(vault, recipe=False)
    word, detail, _ = state(home)
    check(word == "no-recipe" and "check the hub" in detail,
          "a joined Hub without the recipe yet: it says to check the Hub")

    home, vault = make_home(tmp / "ready")
    link_hub(vault)
    word, detail, (ok, _) = state(home)
    check(word == "ready" and not ok and "set up my sidebar" in detail and "Code tab" in detail,
          "a joined Hub with the recipe: not set up yet, and it says what to say and where")

    home, vault = make_home(tmp / "both-ready", "both")
    link_hub(vault)
    check(state(home)[0] == "ready", "an owner with both assistants is offered it, for Claude")

    home, vault = make_home(tmp / "page-only")
    (vault / "wiki" / "Sidebar Sorter.md").write_text("# Sidebar Sorter\n")
    word, detail, (ok, _) = state(home)
    check(word == "half" and not ok and "rules file" in detail, "the page without its section: half set up, and says which half")

    home, vault = make_home(tmp / "section-only")
    (vault / "CLAUDE.md").write_text(SNIPPET)
    word, detail, (ok, _) = state(home)
    check(word == "half" and not ok and "page" in detail, "the section without its page: half set up, and says which half")

    home, vault = make_home(tmp / "mention-only")
    (vault / "wiki" / "Sidebar Sorter.md").write_text("# Sidebar Sorter\n")
    (vault / "CLAUDE.md").write_text("# Wiki rules\n\nSee ## The sidebar below, one day.\n### The sidebar\n")
    check(state(home)[0] == "half", "a mention, or a smaller heading, is not the section")

    home, vault = make_home(tmp / "on")
    (vault / "wiki" / "Projects").mkdir()
    (vault / "wiki" / "Projects" / "Sidebar Sorter.md").write_text("# Sidebar Sorter\n")
    (vault / "CLAUDE.md").write_text(SNIPPET)
    word, detail, (ok, _) = state(home)
    check(word == "on" and ok and "sort the sidebar" in detail,
          "the page (kept in a folder of the wiki) and the section: set up, with no Hub needed to say so")


def test_hand_off(tmp: Path) -> None:
    print("\n3. The Terminal checklist's hand-off")
    home, vault = make_home(tmp / "off-nohub")
    before = sorted(str(p.relative_to(home)) for p in home.rglob("*"))
    ok, said = hand_off(home, "")
    check(not ok and "needs the Moblee Hub" in said and "Add more" in said,
          "with no Hub it stops, and says it needs the Hub and how to join")
    check(sorted(str(p.relative_to(home)) for p in home.rglob("*")) == before, "and nothing on the Mac changes")

    home, _ = make_home(tmp / "off-chatgpt", "chatgpt")
    ok, said = hand_off(home, "")
    check(not ok and "ChatGPT" in said, "for ChatGPT alone it stops, and says why")

    home, vault = make_home(tmp / "off-ready")
    link_hub(vault)
    before = sorted(str(p.relative_to(home)) for p in home.rglob("*"))
    ok, said = hand_off(home, "")
    check(ok and "Say or type: set up my sidebar" in said and "Front Desk" in said and "Nothing is installed" in said,
          "with the Hub it says where to go, what to say and how to tell it worked, and installs nothing")
    check(sorted(str(p.relative_to(home)) for p in home.rglob("*")) == before, "and nothing on the Mac changes")
    ok, _ = hand_off(home, None)
    check(not ok, "no answer is never taken as done")
    ok, _ = hand_off(home, "s")
    check(not ok, "and a skip is a skip")


def test_catalogue(tmp: Path) -> None:
    print("\n4. The page of what the wiki can do")
    cp = load(CATALOGUE, "cp")
    item = {"key": "sidebar", "group": "Looking after the wiki", "title": "A sidebar that sorts itself",
            "what": "Recommended if you keep many Claude Code chats.", "minutes": 15, "cost": "free", "paid": False, "how": "say"}
    group = cp.place(item, "off")
    line = cp.extra_line(item, "off", group)
    check(group == "window" and "say it to Claude in its Code tab" in line,
          "it is listed with the bigger ones, said to Claude in its Code tab")
    parts = {"assistant": "chatgpt", "core": [], "extras": {"sidebar": "off"}}
    import datetime
    page = cp.build_page(parts, [item], datetime.date(2026, 11, 7), False)
    check("A sidebar that sorts itself" not in page, "a wiki for ChatGPT alone is not offered it")


def test_doctor(tmp: Path) -> None:
    print("\n5. The check-up (F75)")
    doc = load(DOCTOR, "doc")

    def rows(vault: Path | None, assistant: str = "claude") -> list:
        f = doc.Findings()
        doc.check_sidebar(f, vault, assistant)
        return f.rows

    _, vault = make_home(tmp / "doc")
    r = rows(vault, "chatgpt")
    check(r == [], "nothing is said for ChatGPT alone")
    check(rows(None) == [], "nor with no wiki")
    r = rows(vault)
    check(len(r) == 1 and r[0]["level"] == "OK" and "not chosen" in r[0]["text"], "not chosen: one OK line")
    (vault / "CLAUDE.md").write_text(SNIPPET)
    r = rows(vault)
    check(len(r) == 1 and r[0]["guide"] == "F75" and r[0]["level"] == "LOOK" and "set up my sidebar" in r[0]["text"],
          "the section without its page is F75, with what to say")
    (vault / "wiki" / "Sidebar Sorter.md").write_text("# Sidebar Sorter\n")
    r = rows(vault)
    check(len(r) == 1 and r[0]["level"] == "OK" and r[0]["guide"] is None, "both in place: one OK line")
    (vault / "CLAUDE.md").write_text("# Wiki rules\n")
    r = rows(vault)
    check(len(r) == 1 and r[0]["guide"] == "F75", "the page without its section is F75")
    check(all("Sidebar Sorter" not in row["text"] for row in r), "no page title is named, so the line can be sent on")
    guide = (PKG / "skills" / "companion" / "field-guide.md").read_text()
    check("## F75." in guide, "the field guide has F75")


def test_band() -> None:
    print("\n6. The band above the prompt never clears by itself")
    mod = PKG / "mods" / "cold-cache-warning" / "hooks" / "register.tsx"
    src = mod.read_text()
    # `on('command.run', ...)` answers the band's own /cache; `$.command.run(...)`
    # would run one of the app's commands, /clear among them. (1.1.0) The mod
    # notices a /clear the owner typed (`e.reason === 'clear'` on session.end),
    # so the word itself may appear; running one may not.
    check("$.command.run(" not in src and "command: 'clear'" not in src and 'command: "clear"' not in src,
          "the pack's band runs none of the app's commands, so it never clears a conversation (the recipe's 1.2.0 rule)")
    check("DESK_TITLE = 'Front Desk'" in src and "DESK_SHOW = 30_000" in src,
          "the Front Desk is found by its title, and its band offers the owner's clear from 30,000 tokens")
    check("type /clear" in src and "front-desk-brief.md" in src,
          "the band says to type /clear and how to give the brief again")
    # (0.17.0, mod 1.1.1) The band speaks of a long history, not tokens, gives
    # the one line to type after a clear, and claims nothing it has not checked
    # about what a clear keeps.
    check("'read hub/recipes/sidebar-sorter/kit/front-desk-brief.md and do as it says'" in src
          and "keeps the pin" not in src and "tokens of history. Once" not in src,
          "the band gives the line to type after a clear, says 'a long history' and not tokens, and claims nothing unchecked")
    manifest = PKG / "mods" / "cold-cache-warning" / ".claude-plugin" / "plugin.json"
    check(json.loads(manifest.read_text()).get("version") == "1.1.1",
          "the mod's version is 1.1.1, so a wiki that has 1.1.0 takes the new words")
    market = json.loads((PKG / "mods" / ".claude-plugin" / "marketplace.json").read_text())
    check(any(p.get("name") == "cold-cache-warning" for p in market.get("plugins", [])),
          "and it is in the pack's mods, which every Claude wiki is given through the mods route")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="moblee-sidebar-test."))
    print(f"Moblee sidebar setup tests (throwaway folders under {tmp})")
    os.environ.pop("MOBLEE_VAULT", None)
    test_entry(tmp)
    test_state(tmp)
    test_hand_off(tmp)
    test_catalogue(tmp)
    test_doctor(tmp)
    test_band()
    print(f"\n{PASSED} passed, {len(FAILED)} failed")
    for what in FAILED:
        print("  FAIL  " + what.splitlines()[0])
    print(f"(the throwaway folder is {tmp}; the system clears it in time)")
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
