#!/usr/bin/env python3
"""Tests for the parts report (0.14.0): `scripts/moblee-setup.py --parts`, which
the app's "Add more" screen draws. Each case runs the real script in a throwaway
home folder, so nothing on this Mac is read or changed.

What is checked:
  1. a Mac with nothing on it: every part missing, every extra never looked at;
  2. a full Claude install: every part in place, each extra as the checklist's
     own record last saw it (on, off, cannot be seen);
  3. a skill that is not this Moblee's copy, and a galaxy with no tool beside it;
  4. ChatGPT, and both assistants: a part counts as in place only where every
     assistant the owner uses has it;
  5. a damaged record is read as no record, never a crash;
  6. the report is read only: the home folder is the same before and after;
  7. (0.16.0) ChatGPT's guard and hooks file are read from CODEX_HOME when set;
  8. (0.16.0) a settings file damaged by hand reads as 'unreadable', never 'missing';
  9. (0.16.0) the first-week tour, read from Claude's SessionStart entries by full path.

Run from the Moblee folder: python3 tools/test-parts.py
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
SETUP = PKG / "scripts" / "moblee-setup.py"
PASSED = 0
FAILED: list[str] = []


def check(cond: bool, what: str) -> None:
    global PASSED
    if cond:
        PASSED += 1
        print(f"  ok    {what}")
    else:
        FAILED.append(what)
        print(f"  FAIL  {what}")


def report(home: Path, extra: dict | None = None) -> dict:
    env = dict(os.environ)
    env.pop("MOBLEE_VAULT", None)
    env.pop("CODEX_HOME", None)
    env["HOME"] = str(home)
    env.update(extra or {})
    r = subprocess.run([sys.executable, str(SETUP), "--parts"], env=env, capture_output=True, text=True, timeout=120)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"error": r.stdout[-400:] + r.stderr[-400:]}


def states(rep: dict) -> dict:
    return {p["key"]: p["state"] for p in rep.get("core", [])}


def snapshot(home: Path) -> dict:
    """Every file under the home folder, except Apple's Python's own cache of
    its compiled standard library (Library/Caches/com.apple.python), which
    that Python writes whatever script it runs (found on a test Mac, 26
    October 2026)."""
    out = {}
    for p in sorted(home.rglob("*")):
        rel = str(p.relative_to(home))
        if p.is_file() and not rel.startswith("Library/Caches/com.apple.python"):
            out[rel] = p.read_bytes()
    return out


def make_home(root: Path, assistant: str = "claude") -> tuple[Path, Path]:
    home = root / "home"
    vault = home / "Wiki" / "Test Wiki"
    (vault / "wiki").mkdir(parents=True)
    (vault / "wiki" / "Index.md").write_text("# Index\n")
    cfg = home / ".config" / "moblee"
    cfg.mkdir(parents=True)
    (cfg / "vault-path").write_text(str(vault) + "\n")
    (cfg / "assistant").write_text(assistant + "\n")
    return home, vault


def hooks_file(guard_dir: Path, vault: Path, stop_for: Path | None = None) -> dict:
    """A settings file as the installer writes it: the guard and the save as
    hook entries, and, beside them, the permission rule that names the save
    by its file name (which is what a match on the file's text mistook for
    the save being switched on)."""
    stop_for = stop_for or vault
    return {"permissions": {"allow": ["Bash(python3 scripts/turn-end-commit.py)"],
                            "autoMode": "turn-end-commit.py and bash-guard.py are Moblee's own"},
            "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": f"python3 '{guard_dir}/bash-guard.py'"}]}],
                      "Stop": [{"hooks": [{"type": "command", "command": f"python3 '{stop_for}/scripts/turn-end-commit.py'"}]}],
                      "SessionStart": [{"hooks": [{"type": "command", "timeout": 10,
                                                   "command": f"python3 '{stop_for}/scripts/first-days.py'"}]}]}}


def install_everything(home: Path, vault: Path, claude: bool = True, chatgpt: bool = False, galaxy_tool: bool = True) -> None:
    for d, on in ((home / ".claude" / "skills", claude), (home / ".agents" / "skills", chatgpt)):
        if on:
            d.mkdir(parents=True, exist_ok=True)
            for s in (PKG / "skills").iterdir():
                if s.is_dir():
                    shutil.copytree(s, d / s.name, dirs_exist_ok=True)
    if claude:
        (home / ".claude" / "hooks").mkdir(parents=True, exist_ok=True)
        (home / ".claude" / "hooks" / "bash-guard.py").write_text("# guard\n")
        (home / ".claude" / "settings.json").write_text(json.dumps(hooks_file(home / ".claude" / "hooks", vault)))
    if chatgpt:
        (home / ".codex" / "hooks").mkdir(parents=True, exist_ok=True)
        (home / ".codex" / "hooks" / "bash-guard.py").write_text("# guard\n")
        (home / ".codex" / "hooks.json").write_text(json.dumps(hooks_file(home / ".codex" / "hooks", vault)))
    (vault / "scripts" / "wiki-galaxy").mkdir(parents=True, exist_ok=True)
    if galaxy_tool:
        (vault / "scripts" / "wiki-galaxy" / "build.py").write_text("# build\n")
    (vault / "scripts" / "turn-end-commit.py").write_text("# save\n")
    (vault / "scripts" / "first-days.py").write_text("# tour\n")
    (vault / "dashboard").mkdir(exist_ok=True)
    (vault / "dashboard" / "server.py").write_text("# dashboard\n")
    (vault / "VERSION").write_text((PKG / "VERSION").read_text())


# ----------------------------------------------------------------------------
# (stage 3) How each item is added on this Mac, and the paths with no window
# ----------------------------------------------------------------------------

def listed_methods(home: Path, mac: str) -> dict:
    """The list as a practice run on a pretend Mac sees it: `mac` names what
    that Mac has (MOBLEE_PRACTICE_MAC), so the answer is the same on every Mac."""
    env = dict(os.environ, HOME=str(home), MOBLEE_PRACTICE="1", MOBLEE_PRACTICE_MAC=mac)
    env.pop("MOBLEE_VAULT", None)
    out = subprocess.run([sys.executable, str(SETUP), "--list", "--json"], env=env, capture_output=True,
                         text=True, timeout=120).stdout
    return {i["key"]: i for i in json.loads(out)}


def test_methods(tmp: Path) -> None:
    print("\n11. How each item is added, answered per Mac (stage 3)")
    home = tmp / "methods"
    home.mkdir()
    bare = listed_methods(home, "none")
    # (0.18.4) The Mac names the program a job starts with, not Moblee: each
    # item that sets a job says so beforehand, with the name the Mac will use.
    starts = {"weekly": (PKG / "scripts" / "cadence" / "com.moblee.weekly-lint.plist.template", "/bin/bash"),
              "lessons": (PKG / "scripts" / "install-learning-path.py", "/bin/bash"),
              "recall": (PKG / "extras" / "recall" / "install-recall.py", "/bin/bash"),
              "tidy": (PKG / "scripts" / "job-switch.py", "/usr/bin/python3"),
              "morning": (PKG / "scripts" / "job-switch.py", "/usr/bin/python3")}
    check(all(f"\u201c{Path(program).name}\u201d can run in the background. That is " in bare[k].get("notice", "")
              and program in where.read_text() for k, (where, program) in starts.items()),
          "every item that sets a job says which program the Mac's notice will name")
    check(all(not i.get("notice") for k, i in bare.items() if k not in starts), "and no other item says it")
    brew = listed_methods(home, "homebrew node devtools")
    lean = ("videos", "documents", "audio", "pictures", "recall")
    check(all(bare[k]["how"] == "terminal" for k in lean + ("film",)),
          "with no Homebrew, rows 9 to 13 and memory search stay in the Terminal window, where its password is typed")
    check(all(brew[k]["how"] == "silent" for k in lean + ("film",)),
          "with Homebrew (and for video editing Node and Apple's tools) they add themselves")
    check(listed_methods(home, "homebrew")["film"]["how"] == "terminal"
          and listed_methods(home, "homebrew node")["film"]["how"] == "terminal",
          "video editing stays in the window until Node and Apple's tools are both there too")
    check(listed_methods(home, "ollama")["recall"]["how"] == "silent", "memory search adds itself where Ollama is already there")
    check(all(m[k]["how"] == "silent" for m in (bare, brew) for k in ("skill-maker", "obsidian-extras")),
          "rows 14 and 15, which need only the claude command, add themselves on every Mac")
    check(all(m[k]["how"] == "handoff" for m in (bare, brew) for k in ("dictation", "alerts")),
          "dictation and alerts are put in place with no window and then wait for the owner, on every Mac")
    check(bare["chrome"]["how"] == "terminal" and bare["github"]["how"] == "terminal"
          and brew["chrome"]["how"] == "handoff" and brew["github"]["how"] == "handoff",
          "Chrome and GitHub lose the window where Homebrew is there")
    check(listed_methods(home, "chrome")["chrome"]["how"] == "handoff" and listed_methods(home, "gh")["github"]["how"] == "handoff",
          "or where Chrome, or GitHub's tool, is already on the Mac")
    check(all(m[k]["how"] == "terminal" for m in (bare, brew) for k in ("mac-apps", "hub", "reach", "thinking")),
          "rows 21 to 24 stay in the Terminal window on every Mac")
    check(all(bare[k]["how"] == brew[k]["how"] for k in ("news-brief", "google", "generation", "sidebar", "vault-fn")),
          "the rest are as they were, whatever the Mac has")
    steps = brew["alerts"]["owner_steps"]
    check(all(len(brew[k]["owner_steps"]) == 3 for k in ("dictation", "chrome", "alerts", "github"))
          and all(len(s) == 3 and len(s[1]) < 70 and all(c.isalnum() or c == "." for c in s[2])
                  for k in ("chrome", "alerts", "github") for s in brew[k]["owner_steps"]),
          "the four the owner finishes elsewhere carry three short steps each, with a picture's plain name")
    check("Send a test" in steps[2][1], "alerts' last step tells the owner to press Send a test")
    # Outside a practice run a pretend Mac is never taken at its word. A home
    # folder that is not this account's own is a practice run by itself now
    # (security read M3), so this is asked of a loaded copy with the practice
    # signal set aside and every command a stand-in.
    real_home = os.environ.get("HOME")
    try:
        m, _ = load_setup(home, practice=False, name="setup_methods_real")
        m.practice_run = lambda: False
        os.environ["MOBLEE_PRACTICE_MAC"] = "none"
        brew_here = any(Path(p, "bin", "brew").exists() for p in ("/opt/homebrew", "/usr/local"))
        check(m.mac_has()["homebrew"] is brew_here,
              "outside a practice run a pretend Mac is never taken at its word: this Mac's own Homebrew decides")
    finally:
        os.environ.pop("MOBLEE_PRACTICE_MAC", None)
        if real_home is not None:
            os.environ["HOME"] = real_home
    env = dict(os.environ, HOME=str(home), MOBLEE_PRACTICE_MAC="none")
    env.pop("MOBLEE_PRACTICE", None)
    pretend = json.loads(subprocess.run([sys.executable, str(SETUP), "--list", "--json"], capture_output=True, text=True,
                                        timeout=120, env=env).stdout)
    check(next(i["how"] for i in pretend if i["key"] == "videos") == "terminal",
          "while a run in a pretend home, with no practice switch, is a practice run and may name its pretend Mac (M3)")


class Recorder:
    """Stands in for the subprocess module inside the loaded script, so that
    nothing the script asks for is ever run: every command is written down
    and answered with what the case says, or a plain failure."""

    def __init__(self, real):
        self._real = real
        self.ran: list = []
        self.popened: list = []
        self.answers: dict = {}
        self.lines: list = []
        for name in ("DEVNULL", "PIPE", "STDOUT", "TimeoutExpired", "CalledProcessError", "CompletedProcess",
                     "SubprocessError"):
            setattr(self, name, getattr(real, name))

    def run(self, cmd, **kw):
        self.ran.append([str(c) for c in cmd])
        code, out = 1, ""
        for start, answer in self.answers.items():
            if " ".join(Path(str(cmd[0])).name.split() + [str(c) for c in cmd[1:]]).startswith(start):
                code, out = answer
        return self._real.CompletedProcess(cmd, code, out, "")

    def Popen(self, cmd, **kw):
        self.popened.append(([str(c) for c in cmd], kw))
        rec = self

        class Fake:
            returncode = 0
            stdout = iter(rec.lines)

            def wait(self):
                return 0

            def kill(self):
                pass
        return Fake()


MUTATING = ("brew install", "brew upgrade", "brew reinstall", "curl", "hdiutil", "ditto", "open",
            "claude plugin install", "claude plugin marketplace add", "npm install", "xcode-select --install",
            "gh auth login")


def changed_the_mac(rec: Recorder) -> list:
    out = []
    for cmd in rec.ran + [c for c, _ in rec.popened]:
        said = " ".join([Path(cmd[0]).name] + cmd[1:])
        if any(said.startswith(m) for m in MUTATING):
            out.append(said)
    return out


def load_setup(home: Path, practice: bool, name: str):
    """A fresh copy of the script, as if it ran in `home`, with the subprocess
    module inside it replaced by a Recorder and its one look at the internet
    (whether GitHub answers) answered no, so nothing reaches out. The practice
    switch, and HOME, are left set for the case that follows, as the app sets
    them: the script reads the home folder both when it is loaded and as it
    goes, so the real one must never be in sight while it runs."""
    import importlib.util
    os.environ["HOME"] = str(home)
    os.environ.pop("MOBLEE_PRACTICE_MAC", None)
    if practice:
        os.environ["MOBLEE_PRACTICE"] = "1"
    else:
        os.environ.pop("MOBLEE_PRACTICE", None)
    spec = importlib.util.spec_from_file_location(name, SETUP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rec = Recorder(subprocess)
    mod.subprocess = rec
    mod.github_reachable = lambda timeout=10: False
    mod.ollama_up = lambda timeout=4: False
    return mod, rec


class TerminalOut:
    """What a Terminal window is to the script: somewhere to print that says it is a terminal."""

    def __init__(self):
        import io
        self.buf = io.StringIO()

    def write(self, s):
        return self.buf.write(s)

    def flush(self):
        pass

    def isatty(self):
        return True

    def getvalue(self):
        return self.buf.getvalue()


def run_main(mod, argv: list, claude_started: bool = False, mac: str | None = None, tty: bool = False) -> tuple:
    """The script's own main(), as the app starts it, with what it prints kept."""
    import contextlib
    import io
    old_argv, out = sys.argv, (TerminalOut() if tty else io.StringIO())
    kept = os.environ.pop("CLAUDECODE", None)
    if claude_started:
        os.environ["CLAUDECODE"] = "1"
    if mac is not None:
        os.environ["MOBLEE_PRACTICE_MAC"] = mac
    sys.argv = [str(SETUP)] + argv
    try:
        with contextlib.redirect_stdout(out):
            code = mod.main()
    finally:
        sys.argv = old_argv
        os.environ.pop("CLAUDECODE", None)
        os.environ.pop("MOBLEE_PRACTICE_MAC", None)
        if kept is not None:
            os.environ["CLAUDECODE"] = kept
    events = []
    for line in out.getvalue().splitlines():
        if line.startswith("@@moblee "):
            events.append(json.loads(line[len("@@moblee "):]))
    return code, events, out.getvalue()


def test_quiet(tmp: Path) -> None:
    print("\n12. The paths with no window, in a pretend home folder (stage 3)")
    real_home = os.environ.get("HOME")
    try:
        quiet_cases(tmp)
        security_cases(tmp)
        newer_wiki_cases(tmp)
        detail_cases()
        settings_cases(tmp)
    finally:
        if real_home is not None:
            os.environ["HOME"] = real_home
        os.environ.pop("MOBLEE_PRACTICE", None)


def noted(cond: bool, what: str, note: str = "") -> None:
    check(cond, what + ("" if cond or not note else " " + note))


APP_LIMIT = 160   # HomeModel.swift: plain(e["detail"], limit: 160) for a "fail"


def app_keeps(said: str) -> bool:
    """Whether the app shows a sentence of the pack's whole: it cuts at its
    limit, and drops any character it does not know (HomeModel.plain)."""
    return len(said) <= APP_LIMIT and all(c.isalnum() or c in " .,;/'!?-:()&" for c in said)


def detail_cases() -> None:
    """(0.18.4) A refusal of 261 characters reached the card cut in the middle
    of the word that said what to do. Every sentence a check can hand over is
    read from the script itself, with 40 characters allowed for each value put
    into it, and has to be one the app shows to its end."""
    swift = PKG / "app" / "Sources" / "Moblee" / "HomeModel.swift"
    if swift.is_file():
        noted(f'case "fail": why = Self.plain(e["detail"] as? String ?? "", limit: {APP_LIMIT})' in swift.read_text(encoding="utf-8"),
              "the app keeps as much of a reason as this suite thinks it does")

    def longest(node) -> int:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return len(node.value)
        if isinstance(node, ast.JoinedStr):
            return sum(longest(v) for v in node.values)
        if isinstance(node, ast.FormattedValue):
            return longest(node.value)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return longest(node.left) + longest(node.right)
        if isinstance(node, ast.IfExp):
            return max(longest(node.body), longest(node.orelse))
        return 40

    tree = ast.parse((PKG / "scripts" / "moblee-setup.py").read_text(encoding="utf-8"))
    read, over = 0, []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith(("check_", "sidebar_state")):
            continue
        for n in ast.walk(fn):
            if isinstance(n, ast.Return) and isinstance(n.value, ast.Tuple) and len(n.value.elts) == 2:
                first = n.value.elts[0]
                if isinstance(first, ast.Constant) and first.value in (True, None):
                    continue   # shown for a failure only
                read += 1
                if longest(n.value.elts[1]) > APP_LIMIT:
                    over.append((fn.name, n.lineno, longest(n.value.elts[1])))
    noted(read > 40 and not over, "every reason a check can give fits what the app shows of it", f"({read} read, too long: {over})")


def newer_wiki_cases(tmp: Path) -> None:
    """(0.18.4) A wiki another Mac has taken to a newer Moblee: nothing is added
    to it from an older one, which would put its older files over the newer."""
    home, vault = make_home(tmp / "newer-wiki")
    m, rec = load_setup(home, practice=True, name="setup_newer_wiki")
    pack = (PKG / "VERSION").read_text().strip()
    note = home / ".config" / "moblee" / "package-path"
    note_before = note.read_text() if note.exists() else None
    was = (vault / "VERSION").read_text() if (vault / "VERSION").exists() else pack + "\n"
    (vault / "VERSION").write_text("99.0.0\n")
    code, events, said = run_main(m, ["--only", "recall,vault-fn", "--yes", "--progress"], mac="homebrew node")
    failed = {e["step"]: e.get("detail", "") for e in events if e["state"] == "fail"}
    noted(code == 1 and set(failed) == {"recall", "vault-fn"} and not any(e["state"] in ("start", "ok") and e["step"] != "done" for e in events)
          and all("newer Moblee" in d and "Nothing was added" in d and d.endswith("choose Check for Updates.")
                  and app_keeps(d) for d in failed.values()),
          "a wiki on a newer Moblee: every item asked for is refused before it starts, saying to update the app",
          f"(code {code}, {events[:4]})")
    noted((note.read_text() if note.exists() else None) == note_before and not changed_the_mac(rec),
          "and nothing is written or run")
    code, events, said = run_main(m, [], mac="homebrew node")
    noted(code == 1 and "which is newer than the Moblee on this Mac" in said,
          "and the checklist in Terminal says the same, and stops", f"(code {code}, {said[-200:]})")
    for version in (pack, "0.4", "before 0.5", "99.0.0-beta", ""):
        (vault / "VERSION").write_text(version + "\n")
        code, events, said = run_main(m, ["--only", "recall", "--yes", "--progress"], mac="homebrew node")
        noted("newer than the Moblee" not in said and any("practice run" in e.get("detail", "") for e in events),
              f"a wiki whose VERSION is {version!r} is added to as before", f"({events[:3]})")
    (vault / "VERSION").write_text(was)


def settings_cases(tmp: Path) -> None:
    """(0.18.4) The rules an item adds to Claude's settings go in the way the
    safety step's do: the link, the permissions and Claude's own saves kept."""
    import contextlib
    import io
    home, _vault = make_home(tmp / "settings-writer")
    m, _rec = load_setup(home, practice=True, name="setup_settings_writer")
    kept_at = home / "my settings.json"
    kept_at.write_text('{"theme": "dark"}')
    kept_at.chmod(0o600)
    m.SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    if m.SETTINGS.exists():
        m.SETTINGS.rename(m.SETTINGS.with_name("settings-before.json"))
    m.SETTINGS.symlink_to(kept_at)
    own_backup = m.backup

    def claude_saves(path):
        done = own_backup(path)
        kept_at.write_text('{"theme": "light", "saved": "meanwhile"}')
        return done

    m.backup = claude_saves
    with contextlib.redirect_stdout(io.StringIO()):
        added = m.add_deny_rules(["mcp__thing__send"], "ask")
    data = json.loads(kept_at.read_text())
    noted(added is True and data == {"theme": "light", "saved": "meanwhile", "permissions": {"ask": ["mcp__thing__send"]}},
          "a rule added to Claude's settings keeps what Claude saved at that moment", f"({data})")
    noted(m.SETTINGS.is_symlink() and oct(kept_at.stat().st_mode & 0o777) == "0o600", "and the link and the permissions")
    m.backup = own_backup
    m.SETTINGS.rename(m.SETTINGS.with_name("the-link"))
    with contextlib.redirect_stdout(io.StringIO()):
        added = m.add_deny_rules(["mcp__thing__send"])
    noted(added is True and oct(m.SETTINGS.stat().st_mode & 0o777) == "0o600", "a settings file made for the first time is private",
          f"({oct(m.SETTINGS.stat().st_mode & 0o777)})")
    for text in ("not json", "[]", '{"permissions": []}', '{"permissions": {"deny": "all"}}'):
        m.SETTINGS.write_text(text)
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said):
                added = m.add_deny_rules(["mcp__thing__send"])
        except (Exception, SystemExit) as exc:
            added = repr(exc)
        noted(added is False and m.SETTINGS.read_text() == text and "were not added" in said.getvalue(),
              f"settings of another shape ({text}) are left as they are, and that is said", f"({added})")


def quiet_cases(tmp: Path) -> None:
    home, vault = make_home(tmp / "quiet-practice")
    m, rec = load_setup(home, practice=True, name="setup_quiet_practice")
    # (security read H1) weekly, lessons, tidy and morning ask the Mac's
    # scheduler, whose session is the real Mac's whatever HOME says; voice
    # runs an installer of its own. None stays inside the home folder.
    every_quiet = ["videos", "documents", "film", "audio", "pictures", "recall", "skill-maker",
                   "obsidian-extras", "dictation", "chrome", "github", "weekly", "lessons", "tidy", "morning", "voice"]
    code, events, said = run_main(m, ["--only", ",".join(every_quiet), "--yes", "--progress"],
                                  mac="homebrew node devtools chrome gh")
    refused = {e["step"] for e in events if e["state"] == "fail" and "practice run" in e.get("detail", "")}
    ok = refused == set(every_quiet) and not any(e["state"] == "start" for e in events) and code == 1
    check(ok, "a practice run refuses every add but those known to stay inside its home folder, before it starts: "
          "Homebrew's, the Mac apps', the plugins', and the four that ask the Mac's scheduler (weekly, lessons, tidy, morning)"
          + ("" if ok else f" (refused {sorted(refused)}, code {code}, {events[:4]})"))
    check(m.PRACTICE_ITEMS == {"news-brief", "trips", "x-capture", "alerts", "vault-fn", "sidebar"},
          "the list of adds a practice run may make is short and named, so a new item is refused until it is added to it")
    check(not any("launchctl" in " ".join(c) and "print" not in c for c in rec.ran),
          "and the Mac's scheduler was asked nothing but whether a job is loaded")
    check(not changed_the_mac(rec) and not rec.popened, "and nothing that changes the Mac or fetches from the internet was asked for")

    # Each quiet install, called straight, as if the refusal above were missing:
    # the one place every command goes through still refuses them.
    m.QUIET = True
    m.CURRENT = None
    m.CHROME_APP = tmp / "no-chrome" / "Google Chrome.app"
    m.APPLICATIONS = tmp / "no-apps"
    m.gh_tool = lambda: "/opt/homebrew/bin/gh"
    m.gh_signed_in = lambda gh: False
    m.ollama_present = lambda: False
    m.homebrew_ok = lambda: True
    import contextlib
    import io
    first = len(rec.ran)
    with contextlib.redirect_stdout(io.StringIO()):
        for fn in ("install_videos", "install_documents", "install_film", "install_audio", "install_pictures",
                   "install_recall", "install_dictation", "install_chrome", "install_github",
                   "install_skill_maker", "install_obsidian_extras", "install_weekly", "install_lessons",
                   "install_tidy", "install_morning"):
            try:
                getattr(m, fn)()
            except Exception as exc:          # a refused step may leave an install with nothing to work on
                print(fn, exc)
    check(not changed_the_mac(rec) and not rec.popened
          and not any(Path(c[0]).name in ("bash", "python3") and "--status" not in c and "-c" not in c and "-lc" not in c
                      for c in rec.ran[first:]),
          "called one by one, every quiet install, and the scheduler's four, is still stopped where commands are run"
          + ("" if not changed_the_mac(rec) else f" ({changed_the_mac(rec)[:3]})"))
    check(all(m.practice_refuses(c) for c in (["brew", "install", "ffmpeg"], ["/opt/homebrew/bin/brew", "upgrade", "yt-dlp"],
                                              ["curl", "-o", "x"], ["/usr/bin/hdiutil", "attach"], ["open", "-a", "Ollama"],
                                              ["claude", "plugin", "install", "x"], ["gh", "auth", "login"],
                                              # (stage 4b, cold review L9) gh's sign-in is never asked in practice
                                              ["gh", "auth", "status"], ["gh", "auth", "token"],
                                              ["/bin/bash", "/tmp/moblee-brew-1/install.sh"], ["xcode-select", "--install"],
                                              ["launchctl", "bootstrap", "gui/501", "x"], ["/bin/launchctl", "bootout", "gui/501/x"],
                                              ["python3", "-m", "pip", "install", "x"], ["git", "clone", "x"],
                                              ["ollama", "pull", "x"], ["bash", str(PKG / "scripts" / "install-schedule.sh")],
                                              ["/usr/bin/python3", str(PKG / "scripts" / "install-learning-path.py")],
                                              ["something-new", "--do-it"]))
          and not any(m.practice_refuses(c) for c in (["brew", "list", "--versions", "ffmpeg"], ["claude", "plugin", "list"],
                                                       ["gh", "--version"], ["/usr/bin/codesign", "-dv", "x"],
                                                       ["launchctl", "print", "gui/501/x"], ["/bin/zsh", "-lc", "command -v brew"])),
          "a practice run refuses everything but the commands that only read, the scheduler's loading and pip, git and "
          "commands nobody listed among them (L6), and lets what only reads through")
    stand = Path(tempfile.mkdtemp(prefix="moblee-stand-in."))
    (stand / "brew").write_text("#!/bin/sh\nexit 0\n")
    (stand / "brew").chmod(0o755)
    # (0.18.0 review) A wrapper that runs the real scheduler, in the pretend
    # home and in the temporary folder: before, any program there counted.
    (home / "wrap").mkdir(exist_ok=True)
    for where in (home / "wrap", stand):
        (where / "launchctl-wrap").write_text('#!/bin/sh\nexec /bin/launchctl "$@"\n')
        (where / "launchctl-wrap").chmod(0o755)
    os.environ.pop("MOBLEE_PRACTICE_STAND_INS", None)
    unnamed = [m.practice_refuses([str(stand / "brew"), "install", "x"]),
               m.practice_refuses([str(home / "wrap" / "launchctl-wrap"), "bootstrap", "gui/501", "x"]),
               m.practice_refuses([str(stand / "launchctl-wrap"), "bootstrap", "gui/501", "x"])]
    check(all(unnamed),
          "(0.18.0 review) a program in the pretend home or the temporary folder is not a stand-in unless the test "
          "names its folder: a wrapper there that runs the real launchctl is refused")
    os.environ["MOBLEE_PRACTICE_STAND_INS"] = str(stand)
    check(not m.practice_refuses([str(stand / "brew"), "install", "x"])
          and m.practice_refuses([str(home / "wrap" / "launchctl-wrap"), "bootstrap", "gui/501", "x"]),
          "a test's own stand-in, in the folder it names in MOBLEE_PRACTICE_STAND_INS, may run in a practice run; "
          "a program in any other folder may not")
    os.environ["MOBLEE_PRACTICE_STAND_INS"] = "/opt/homebrew/bin:/usr/local/bin:/bin:/usr/bin"
    check(m.practice_refuses(["/opt/homebrew/bin/brew", "install", "x"]) and m.practice_refuses(["/bin/launchctl", "bootout", "x"])
          and m.practice_refuses(["/usr/bin/curl", "-o", "x"]),
          "and naming the Mac's own folders makes none of its real tools a stand-in")
    os.environ["MOBLEE_PRACTICE_STAND_INS"] = f"{stand}:{home / 'bin'}"
    (home / "bin").mkdir(exist_ok=True)
    (home / "bin" / "brew").symlink_to("/opt/homebrew/bin/brew")
    (stand / "launchctl").symlink_to("/bin/launchctl")
    old_tmp = os.environ.get("TMPDIR")
    os.environ["TMPDIR"] = "/opt/homebrew"
    try:
        odd_tmp = m.practice_refuses(["/opt/homebrew/bin/brew", "install", "x"])
    finally:
        if old_tmp is None:
            os.environ.pop("TMPDIR", None)
        else:
            os.environ["TMPDIR"] = old_tmp
    check(m.practice_refuses([str(home / "bin" / "brew"), "install", "x"])
          and m.practice_refuses([str(stand / "launchctl"), "bootstrap", "gui/501", "x"]) and odd_tmp,
          "but a link to the real tool, in a named folder in the pretend home or the temporary folder, is not a stand-in, "
          "and a TMPDIR pointed at Homebrew's folder makes no real tool one (S5)")
    os.environ.pop("MOBLEE_PRACTICE_STAND_INS", None)
    with contextlib.redirect_stdout(io.StringIO()):
        pulled = m.pull_model()
    check(pulled is False and m.ollama_has_model() is False and "if practice_run():\n        return False" in SETUP.read_text(),
          "and a practice run's looks at the network ask nobody (L6)")
    check(m.QUESTIONS_IN_QUIET == [], "no quiet path reached a question")

    print("\n13. Alerts, the one quiet add a practice run may make (it writes only in the pretend home)")
    home, vault = make_home(tmp / "quiet-alerts")
    m, rec = load_setup(home, practice=True, name="setup_quiet_alerts")
    code, events, said = run_main(m, ["--only", "alerts", "--yes", "--progress"], claude_started=True)
    check(code == 1 and not events and "has to be started by the owner" in said,
          "started by Claude, the run is turned away before anything happens")
    code, events, said = run_main(m, ["--only", "alerts", "--yes", "--progress"])
    wait = next((e for e in events if e["step"] == "alerts" and e["state"] == "waiting"), {})
    topic = home / ".config" / "moblee" / "ntfy-topic"
    check(code == 0 and wait.get("open") == "test" and wait.get("code", "").startswith("moblee-")
          and topic.read_text().strip() == wait.get("code"),
          "it ends waiting for the owner, neither done nor failed, with the code from the file it wrote")
    check(oct(topic.stat().st_mode & 0o777) == "0o600", "the code's file is the owner's alone, as before")
    check(not any(e["state"] in ("ok", "fail") and e["step"] == "alerts" for e in events), "and it is never reported as a failure")
    check(m.QUESTIONS_IN_QUIET == [] and not changed_the_mac(rec), "it asked nothing, and sent nothing")
    record = json.loads((home / ".config" / "moblee" / "setup-state.json").read_text())
    check("alerts" not in record.get("working", []) and "alerts" in record.get("unseen", [])
          and record["status"].get("alerts") is False,
          "(0.18.0 review) while it waits for the phone, the checklist's record does not call alerts working: "
          "it is saved as could-not-see, and the app was still sent waiting")
    code, events, _ = run_main(m, ["--test-alert", "--progress"])
    check(code == 0 and events and events[0]["state"] == "practice", "Send a test in a practice run sends nothing, and says so")
    code, events, _ = run_main(m, ["--check", "--only", "alerts", "--progress"])
    check(code == 0 and [e["state"] for e in events if e["step"] == "alerts"] == ["ok"],
          "a check of the one item answers for it alone")
    after = json.loads((home / ".config" / "moblee" / "setup-state.json").read_text())
    check({k: v for k, v in after["status"].items() if k != "alerts"}
          == {k: v for k, v in record["status"].items() if k != "alerts"}
          and after.get("last_check") is None,
          "and carries the rest of the record forward, claiming no full look")
    state_file = home / ".config" / "moblee" / "setup-state.json"
    stamp = state_file.stat().st_mtime_ns
    code, events, _ = run_main(m, ["--check", "--only", "alerts", "--progress"])
    check(state_file.stat().st_mtime_ns == stamp
          and not [p for p in state_file.parent.iterdir() if p.name.startswith(".setup-state.")],
          "a look that finds nothing changed writes nothing, and no half-written copy is left (L1)")
    code, events, said = run_main(m, ["--test-alert", "--progress"], claude_started=True)
    check(code == 1 and not events and "has to be started by the owner" in said,
          "Send a test started by Claude is turned away too (L4)")
    code, events, said = run_main(m, ["--only", "alerts", "--yes", "--progress"], tty=True)
    check(code == 1 and not events and "Moblee app's own way in" in said,
          "the no-window path printing to a Terminal is someone at a prompt, and is turned away (M2)")

    # (0.18.1) Two adds at once: a long one (GitHub's sign-in can wait sixteen
    # minutes) and a quick one that finishes, and saves "added", while the long
    # one is still going. The long one saves last and must keep it.
    home, vault = make_home(tmp / "quiet-two-adds")
    m, rec = load_setup(home, practice=True, name="setup_two_adds")
    state_file = home / ".config" / "moblee" / "setup-state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps({"status": {"handy": False, "voice": True}, "working": ["voice"],
                                      "unseen": []}))
    real_install = m.install_alerts

    def install_while_another_finishes():
        done = real_install()
        meanwhile = json.loads(state_file.read_text())
        meanwhile["status"]["handy"] = True
        meanwhile["working"] = sorted(set(meanwhile["working"]) | {"handy"})
        state_file.write_text(json.dumps(meanwhile))
        return done

    m.install_alerts = install_while_another_finishes
    code, events, _ = run_main(m, ["--only", "alerts", "--yes", "--progress"])
    after = json.loads(state_file.read_text())
    check(code == 0 and after["status"].get("handy") is True and "handy" in after["working"]
          and after["status"].get("voice") is True and "alerts" in after["unseen"]
          and not [p for p in state_file.parent.iterdir() if p.name.startswith(".setup-state.")],
          "two adds at once: the one saving last keeps the other's added, changes only its own item, "
          "and leaves no half-written copy")

    # (0.18.1) The same race for a full look at every item, which starts its
    # record afresh: an item another add saved meanwhile keeps what it saved,
    # and an item no longer on the list still goes.
    state_file.write_text(json.dumps({"status": {"handy": True, "voice": True, "gone": True},
                                      "working": ["handy", "voice", "gone"], "unseen": []}))
    m.RECORD_AT_START = {"status": {"handy": False, "voice": True, "gone": True}, "unseen": ["gone"]}
    from types import SimpleNamespace as _It
    # As Check again calls it: every item in the results, the early look at
    # handy (not added) among them, though it was added after that look.
    m.save_state({"handy": False, "voice": False},
                 [(_It(key="handy"), False, ""), (_It(key="voice"), False, "")], checked=None)
    after = json.loads(state_file.read_text())
    m.RECORD_AT_START = None
    check(after["status"] == {"handy": True, "voice": False} and "gone" not in after["unseen"],
          "a full look saving last keeps another add's added, takes its own answers, and lets a dropped item go")
    # (0.18.1 release review) A run that saves twice never takes its own first
    # save for another run's.
    state_file.write_text(json.dumps({"status": {"handy": False, "voice": False}, "working": [], "unseen": []}))
    m.RECORD_AT_START = json.loads(state_file.read_text())
    m.save_state({"handy": True, "voice": False}, [(_It(key="handy"), True, "")], checked={"handy"})
    m.save_state({"handy": False, "voice": False}, [(_It(key="handy"), False, "")], checked={"handy"})
    after = json.loads(state_file.read_text())
    m.RECORD_AT_START = None
    check(after["status"].get("handy") is False,
          "a run saving twice keeps its own latest answer")

    print("\n14. The endings that wait for the owner, outside a practice run (every command is a stand-in)")
    home, vault = make_home(tmp / "quiet-real")
    m, rec = load_setup(home, practice=False, name="setup_quiet_real")
    m.QUIET, m.PROGRESS, m.CURRENT = True, True, "dictation"
    check(m.practice_run() is True,
          "with no practice switch, a run with no window in a home folder that is not this account's own is a practice run too")
    m.QUIET = False
    check(m.practice_run() is True,
          "and so is any other run in such a home, a Terminal one included (M3): only the owner's own home is real")
    m.QUIET = True
    m.practice_run = lambda: False
    m.pretend_home = lambda: False
    apps = tmp / "quiet-apps"
    (apps / "Handy.app" / "Contents" / "MacOS").mkdir(parents=True)
    m.APPLICATIONS = apps
    m.handy_signed = lambda app, full=True: True
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        got = m.install_dictation()
    info = m.WAITING_INFO.get("dictation", {})
    check(got == m.WAITING and info.get("open") == "handy" and info.get("app") == str(apps / "Handy.app"),
          "dictation: Handy in place and signed, it waits for the owner, naming the copy it checked")
    check(not any(c[0].endswith("open") for c in rec.ran), "and Handy is not opened behind the owner's back")
    m.CURRENT = "chrome"
    m.CHROME_APP = apps
    with contextlib.redirect_stdout(io.StringIO()):
        got = m.install_chrome()
    info = m.WAITING_INFO.get("chrome", {})
    check(got == m.WAITING and info.get("open") == "chrome" and len(info.get("urls", [])) == 2
          and all(u.startswith("https://chromewebstore.google.com/") for u in info["urls"]),
          "Chrome: there already, it waits for the owner, with the two extension pages for the app to open")
    m.CURRENT = "github"
    m.trusted_gh = lambda: "/opt/homebrew/bin/gh"
    m.gh_signed_in = lambda gh: False
    rec.lines = ["! First copy your one-time code: AB12-CD34\n",
                 "Open this URL to continue in your web browser: https://github.com/login/device\n",
                 "Authentication complete.\n"]
    rec.answers = {"gh auth status": (0, "Logged in")}
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        got = m.install_github()
    shown = [json.loads(l[9:]) for l in out.getvalue().splitlines() if l.startswith("@@moblee ")]
    code_line = next((e for e in shown if e["state"] == "code"), {})
    check(code_line.get("code") == "AB12-CD34" and code_line.get("urls") == ["https://github.com/login/device"],
          "GitHub: its short code is sent to the app as soon as GitHub's tool prints it, with GitHub's page")
    check(got is True and rec.popened and rec.popened[-1][1].get("stdin") == subprocess.DEVNULL,
          "the sign-in runs with nothing to type into it, and the add finishes when GitHub says yes")
    check(any(e["state"] == "step" for e in shown), "with step words while it waits")
    log = m.log_path()
    kept = log.read_text()
    check("AB12-CD34" not in kept and "XXXX-XXXX" in kept and oct(log.stat().st_mode & 0o777) == "0o600",
          "the setup log keeps the line but not GitHub's code, and is the owner's alone (L2)")
    check(m.QUESTIONS_IN_QUIET == [], "none of the three asked a question")
    check(m.ask("Start now? ") is None and m.yes("Start now?", default=True) is False
          and m.QUESTIONS_IN_QUIET == ["Start now?", "Start now? [Y/n]:"],
          "a question reached in a quiet run all the same is put to nobody, and is a no, even where its default is yes")
    # (0.18.0 clean-Mac trial) On a fresh Mac Ollama's first open stops at the
    # Mac's own box, which only the owner can answer: the wait says so, and a
    # box never answered is named in the result rather than "not set up".
    import time as real_time
    import types
    m.CURRENT = "recall"
    m.ollama_present = lambda: True
    m.ollama_up = lambda timeout=4: False
    waited = []
    m.time = types.SimpleNamespace(sleep=lambda s: waited.append(s), time=real_time.time,
                                   strftime=real_time.strftime, monotonic=real_time.monotonic)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            got = m.install_recall()
            ok, detail = m.check_recall()
    finally:
        m.time = real_time
    shown = [json.loads(l[9:]) for l in out.getvalue().splitlines() if l.startswith("@@moblee ")]
    check(any(e["state"] == "step" and "press Open" in e.get("words", "") for e in shown),
          "memory search: while Ollama's first open waits, the step words tell the owner to press Open in the Mac's box")
    check(sum(waited) >= 180, "and it waits three minutes for that press, not ninety seconds")
    check(got is False and ok is False and "has not been opened yet" in detail and "add this again" in detail
          and len(detail) <= 160,
          "a box never answered ends with a result that names it and what to do, short enough for the app to show whole")
    m.RECALL_NOT_OPENED = False
    os.environ.pop("MOBLEE_PRACTICE", None)


def load_helper(home: Path, name: str, rel: str):
    """One of the pack's scheduler helpers, loaded as if it ran in `home`,
    with its subprocess module a Recorder, so nothing it asks for runs."""
    import importlib.util
    os.environ["HOME"] = str(home)
    spec = importlib.util.spec_from_file_location(name, PKG / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rec = Recorder(subprocess)
    mod.subprocess = rec
    return mod, rec


def guard_says(command: str, cwd: Path, home: Path) -> int:
    """The pack's guard, run as Claude Code runs it: 2 refuses, 0 lets through."""
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)})
    env = dict(os.environ, HOME=str(home))
    r = subprocess.run([sys.executable, str(PKG / "safety" / "bash-guard.py")], input=payload,
                       capture_output=True, text=True, env=env, timeout=60)
    return r.returncode


def owner_cases(m, rec, tmp: Path, home: Path) -> None:
    """(0.18.0 review) Who started it, judged by each parent's real file, for
    every run that changes anything (not only --yes), and the same check in
    job-switch.py --on. `m` is a copy loaded outside a practice run whose
    commands are all the Recorder's."""
    import contextlib
    import io
    kept_mark = os.environ.pop("CLAUDECODE", None)
    try:
        own = m.owner_start()
        links = tmp / "who-links"
        named = links / "Terminal"
        iterm_link = links / "Applications" / "iTerm.app" / "Contents" / "MacOS" / "iTerm2"
        ghostty_copy = links / "Applications" / "Ghostty.app" / "Contents" / "MacOS" / "ghostty"
        terminal_copy = links / "System" / "Applications" / "Utilities" / "Terminal.app" / "Contents" / "MacOS" / "Terminal"
        for p in (iterm_link, ghostty_copy, terminal_copy):
            p.parent.mkdir(parents=True, exist_ok=True)
        named.symlink_to("/bin/bash")
        iterm_link.symlink_to("/bin/zsh")
        ghostty_copy.write_bytes(b"#!/bin/sh\n")
        terminal_copy.write_bytes(b"#!/bin/sh\n")
        verdicts = []
        for parent in (named, iterm_link, ghostty_copy, terminal_copy):
            rec.answers = {"ps -o ppid=,comm= -p": (0, f"1 {parent}\n")}
            verdicts.append(m.started_by_an_assistant())
        check(all(verdicts),
              "a link named Terminal to a shell, a link at a terminal app's path, and copies shaped like a terminal app "
              "outside the Mac's Applications folders are all refused: each parent is judged by its real file, not its name")

        acct = own.account_home() or "/Users/nobody"
        # (0.18.0 attack round 2) The owner's programs are two, known by their
        # signature, asked of the Mac's own codesign: the real Terminal app
        # passes; a copied Apple shell in a Moblee.app-shaped folder, or in an
        # iterm.app in the owner's Applications folder, keeps Apple's
        # signature but not the identifier, and is neither.
        fake_moblee = tmp / "who-fakes" / "Moblee.app" / "Contents" / "MacOS" / "moblee"
        fake_iterm = home / "Applications" / "iterm.app" / "Contents" / "MacOS" / "iterm2"
        for p in (fake_moblee, fake_iterm):
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile("/bin/bash", p)      # the bytes and their signature (not the system's file flags)
            p.chmod(0o755)
        check(own.owner_program(own.TERMINAL) == "terminal"
              and own.owner_program(str(fake_moblee)) is None and own.owner_program(str(fake_iterm)) is None,
              "by the real codesign: the Mac's Terminal app is the owner's; a copied bash inside a Moblee.app-shaped "
              "folder, and one at ~/Applications/iterm.app, are not, though both keep Apple's signature")
        signed_paths = []

        def stand_signed(path, requirement, strict):
            signed_paths.append(path)
            return bool("/Moblee.app" in path and "io.github.mosabs2.moblee" in requirement and strict
                        or path.startswith("/System/Applications/Utilities/Terminal.app")
                        and "com.apple.Terminal" in requirement)
        good = [own.TERMINAL, "/Applications/Moblee.app/Contents/MacOS/Moblee", acct + "/Downloads/Moblee.app/Contents/MacOS/Moblee"]
        bad = ["/bin/bash", "/usr/bin/login", "/Applications/iTerm.app/Contents/MacOS/iTerm2",
               acct + "/Applications/Ghostty.app/Contents/MacOS/ghostty",
               "/Applications/Visual Studio Code.app/Contents/MacOS/Electron", "/private/tmp/Terminal", ""]
        check(all(own.is_owner_program(p, stand_signed) for p in good)
              and not any(own.is_owner_program(p, stand_signed) for p in bad)
              and "/Applications/Moblee.app" in signed_paths and "/Applications/Moblee.app/Contents/MacOS/Moblee" in signed_paths,
              "the owner's programs are the Terminal app and the Moblee app, each by its signature on both the bundle "
              "and the program inside it; other terminal apps (iTerm, Ghostty) are not accepted")

        def walk(table: dict, signed=None) -> bool:
            return own.started_by_an_assistant(ps=table.get, program=lambda pid, comm: comm, first=60, signed=signed)
        above_terminal = walk({60: (50, "-zsh"), 50: (40, "/usr/bin/login"), 40: (30, own.TERMINAL),
                               30: (20, "/bin/zsh"), 20: (1, acct + "/.local/bin/claude")})
        above_app = walk({60: (50, "/usr/bin/python3"), 50: (40, "/Applications/Moblee.app/Contents/MacOS/Moblee"),
                          40: (1, "/opt/homebrew/bin/node")}, stand_signed)
        under_app = walk({60: (50, "/usr/bin/python3"), 50: (1, "/Applications/Moblee.app/Contents/MacOS/Moblee")},
                         stand_signed)
        in_copies = [walk({60: (50, "/bin/zsh"), 50: (1, str(p))}) for p in (fake_moblee, fake_iterm)]
        no_owner = walk({60: (50, "/bin/zsh"), 50: (40, "/usr/bin/login"), 40: (1, "/usr/bin/tmux")})
        check(above_terminal is True and above_app is True and under_app is False and all(in_copies) and no_owner is True,
              "the walk goes all the way up: an assistant above the real Terminal, or above the Moblee app, is refused; "
              "a copied bash shaped as Moblee.app or iterm.app is refused; reaching the top with none of the owner's "
              "programs is refused; under the Moblee app alone it goes ahead")
        in_terminal = walk({60: (50, "-zsh"), 50: (40, "/usr/bin/login"), 40: (1, own.TERMINAL)})
        claude_in_terminal = walk({60: (50, "/bin/zsh"), 50: (40, acct + "/.local/share/claude/versions/2.1.0"),
                                   40: (30, "/bin/zsh"), 30: (20, "/usr/bin/login"), 20: (1, own.TERMINAL)})
        app_in_terminal = walk({60: (50, "/bin/zsh"),
                                50: (40, acct + "/Library/Application Support/Claude/claude-code/2.1.0/x/claude.app/Contents/MacOS/claude"),
                                40: (1, own.TERMINAL)})
        check(in_terminal is False and claude_in_terminal is True and app_in_terminal is True,
              "a login shell between the run and Terminal is fine; Claude Code between them, however its program is "
              "named, is refused")

        # The real look, asked of the system by process number: a program
        # started through a link named Terminal is the program the link names.
        link = links / "Terminal-sleep"
        link.symlink_to("/bin/sleep")
        child = subprocess.Popen([str(link), "20"])
        try:
            seen = own.program_of(child.pid)
            parent = own.ps_parent(child.pid)
        finally:
            child.terminate()
            child.wait()
        mine = own.program_of(os.getpid())
        check(seen == "/bin/sleep" and parent is not None and parent[0] == os.getpid()
              and mine is not None and os.path.isfile(mine),
              f"asked of the system, a program started through a link named Terminal is /bin/sleep, its real file ({seen})")

        # Every run that changes anything, not only the app's --yes (a
        # program driving a window could answer Start now? itself).
        topic = home / ".config" / "moblee" / "ntfy-topic"
        rec.answers = {"ps -o ppid=,comm= -p": (0, "1 /Applications/Claude.app/Contents/Resources/claude\n")}
        walked = [run_main(m, a) for a in (["--only", "alerts"], ["--tick", "alerts"], [])]
        marked = [run_main(m, a, claude_started=True) for a in (["--only", "alerts"], ["--tick", "alerts"], [])]
        check(all(c == 1 and "has to be started by the owner" in s for c, _, s in walked + marked) and not topic.exists(),
              "without --yes too, a run with an assistant above it, or started by Claude, is turned away before anything "
              "is asked or written")
        looks = [run_main(m, a, claude_started=True) for a in (["--check", "--only", "alerts", "--progress"],
                                                                ["--list", "--json"], ["--parts"])]
        check(all("has to be started by the owner" not in s for c, _, s in looks) and looks[0][1]
              and looks[1][0] == 0 and looks[2][0] == 0,
              "the looks (--check, --list, --parts) are not the owner's act and still answer")

        home2, _ = make_home(tmp / "who-practice")
        mp, recp = load_setup(home2, practice=True, name="setup_who_practice")
        mp.process_program = lambda pid, comm: os.path.realpath(comm)
        recp.answers = {"ps -o ppid=,comm= -p": (0, "1 /Applications/Claude.app/Contents/Resources/claude\n")}
        code, _, said = run_main(mp, ["--only", "alerts"])
        check(code == 0 and "has to be started by the owner" not in said
              and not any(c[:1] == ["/bin/ps"] for c in recp.ran),
              "a practice run in a pretend home keeps its pass: its parents are not walked")
        os.environ["HOME"] = str(home)
        os.environ.pop("MOBLEE_PRACTICE", None)

        # job-switch.py --on, the same check.
        js, jrec = load_helper(home, "job_switch_owner", "scripts/job-switch.py")
        old_argv = sys.argv

        def switch(*args: str, mark: bool = False) -> tuple:
            sys.argv = ["job-switch.py", "--vault", str(home / "no-wiki"), "--name", "demo", *args, "--json"]
            if mark:
                os.environ["CLAUDECODE"] = "1"
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    code = js.main()
            finally:
                sys.argv = old_argv
                os.environ.pop("CLAUDECODE", None)
            return code, out.getvalue()
        on = switch("--on", mark=True)
        asked_on = len(jrec.ran)
        dry = switch("--on", "--dry-run", mark=True)
        status = switch("--status", mark=True)
        check(on[0] == 1 and "has to be started by the owner" in on[1] and asked_on == 0
              and not (home / "Library" / "LaunchAgents").exists() and not (home / ".config" / "moblee" / "job-pins").exists()
              and "has to be started by the owner" not in dry[1] + status[1],
              "job-switch.py: --on started by Claude is turned away and nothing is put in place; --status and a dry "
              "run still answer")
        js.OWNER_PROGRAM = lambda pid, comm: comm
        js.OWNER_SIGNED = stand_signed
        js.OWNER_PS = lambda pid: (1, "/Applications/Claude.app/Contents/MacOS/Claude")
        refused = js.owner_refusal(pretend=False)
        js.OWNER_PS = lambda pid: (1, str(named))
        linked = js.owner_refusal(pretend=False)
        js.OWNER_PS = lambda pid: (1, "/Applications/Moblee.app/Contents/MacOS/Moblee")
        app = js.owner_refusal(pretend=False)
        js.OWNER_PS = lambda pid: (1, str(fake_moblee))
        js.OWNER_SIGNED = None
        copied = js.owner_refusal(pretend=False)
        check(bool(refused) and bool(linked) and app is None and bool(copied) and js.owner_refusal() is None,
              "and with the mark gone its parents are walked as the checklist's are, outside a pretend home: under the "
              "Moblee app it goes ahead, under a copied bash shaped as the Moblee app it does not")

        # (0.18.0 attack round 3) Whether a home is this account's own is asked
        # of the disk (device and inode), never of the spelling: the account's
        # home spelled through the Data volume, or in capitals, is the real
        # home, and so is a home that cannot be looked at.
        same_home = Path(os.path.realpath(tmp)) / "who-samestat"
        (same_home / "bin").mkdir(parents=True, exist_ok=True)
        other_home = tmp / "who-samestat-other"
        other_home.mkdir(parents=True, exist_ok=True)
        data_spelling = "/System/Volumes/Data" + str(same_home)
        upper_spelling = str(same_home).upper()
        aliases = os.path.isdir(data_spelling) and os.path.samefile(data_spelling, same_home)
        cased = os.path.isdir(upper_spelling) and os.path.samefile(upper_spelling, same_home)
        kept_acct = own.account_home
        own.account_home = lambda: str(same_home)
        try:
            verdicts = [own.pretend_home(str(same_home)), own.pretend_home(str(other_home)),
                        own.pretend_home(str(tmp / "who-samestat-missing"))]
            if aliases:
                verdicts.append(own.pretend_home(data_spelling))
            if cased:
                verdicts.append(own.pretend_home(upper_spelling))
        finally:
            own.account_home = kept_acct
        check(verdicts[0] is False and verdicts[1] is True and all(v is False for v in verdicts[2:]),
              "owner-start: the account's home spelled through the Data volume%s, or a home that cannot be looked "
              "at, is the real home, not a pretend one; another folder is a pretend one"
              % (" or in capitals" if cased else "") + ("" if aliases else " (no Data volume path on this Mac)"))
        kept_setup = (mp.HOME, mp._account_home)       # mp: a copy whose looks are not stood in
        try:
            mp._account_home = lambda: same_home
            looks = []
            for spelled in ([data_spelling] if aliases else []) + ([upper_spelling] if cased else []):
                mp.HOME = Path(spelled)
                looks.append(mp.pretend_home())
            mp.HOME = other_home
            looks_other = mp.pretend_home()
            inside = [mp.is_under(s + "/bin", str(same_home)) for s in ([data_spelling] if aliases else [])]
            inside += [mp.same_folder(upper_spelling, same_home)] if cased else []
            outside = (mp.is_under(str(other_home), str(same_home))
                       or mp.is_under(str(same_home / "gone"), str(same_home)))
        finally:
            mp.HOME, mp._account_home = kept_setup
        check(not any(looks) and looks_other is True and all(inside) and not outside,
              "moblee-setup.py: the same, and its stand-in folders are compared by the disk's identity of each folder "
              "(a folder spelled through the Data volume is inside the home it reaches; a missing one is inside nothing)")
        acct_real = own.account_home()
        if acct_real and os.path.isdir("/System/Volumes/Data" + acct_real):
            kept_js_home = js.HOME
            try:
                js.HOME = Path("/System/Volumes/Data" + acct_real)
                data_sched = js.scheduler()
                js.HOME = Path(acct_real.upper())
                upper_sched = js.scheduler()
            finally:
                js.HOME = kept_js_home
            data_owner = own.pretend_home("/System/Volumes/Data" + acct_real)
            check(data_sched == js.MAC_LAUNCHCTL and upper_sched == js.MAC_LAUNCHCTL and data_owner is False,
                  "job-switch.py and owner-start: HOME set to this account's own home spelled through the Data volume "
                  "or in capitals is the real home (the walk is made; no stand-in scheduler is taken)")

        sched = (PKG / "scripts" / "install-schedule.sh").read_text()
        check("dscl . -read" not in sched and "pwd.getpwuid(os.getuid()).pw_dir" in sched
              and 'if [[ -z "$OWN_REAL" && "${MOBLEE_PRACTICE:-}" != "1" ]]; then' in sched,
              "install-schedule.sh asks the account record for the home folder as the Python helpers do, and an empty "
              "answer is an error, never a practice run")
    finally:
        if kept_mark is not None:
            os.environ["CLAUDECODE"] = kept_mark


def security_cases(tmp: Path) -> None:
    import contextlib
    import io
    print("\n15. Who started it, the progress lines, and the tools trusted (security read M1, M2, M4, L7)")
    home, vault = make_home(tmp / "who")
    m, rec = load_setup(home, practice=False, name="setup_who")
    m.practice_run = lambda: False
    m.pretend_home = lambda: False
    # The process list is the Recorder's; each parent's real file is the path
    # it names read through any link (the real look, asked of the system by
    # process number, is proved on this run's own processes below).
    m.process_program = lambda pid, comm: os.path.realpath(comm)
    rec.answers = {"ps -o ppid=,comm= -p": (0, "1 /Applications/Claude.app/Contents/Resources/claude\n")}
    code, events, said = run_main(m, ["--only", "alerts", "--yes", "--progress"])
    topic = home / ".config" / "moblee" / "ntfy-topic"
    check(code == 1 and not events and "has to be started by the owner" in said and not topic.exists(),
          "with CLAUDECODE gone, a run whose parents include Claude is still turned away, and nothing is written")
    rec.answers = {"ps -o ppid=,comm= -p": (0, "1 /opt/codex/bin/codex\n")}
    code, events, said = run_main(m, ["--test-alert", "--progress"])
    check(code == 1 and "has to be started by the owner" in said, "and so is one under Codex, which sets no mark at all")
    # (0.18.0 attack round 2) Each owner's program is known by its signature,
    # asked of codesign through `run`: the Recorder answers for it here.
    moblee_sig = 'codesign --verify --strict -R=identifier "io.github.mosabs2.moblee"'
    terminal_sig = 'codesign --verify -R=identifier "com.apple.Terminal"'
    rec.answers = {"ps -o ppid=,comm= -p": (0, "1 /Applications/Moblee.app/Contents/MacOS/Moblee\n"), moblee_sig: (0, "")}
    check(m.started_by_an_assistant() is False, "a run under the Moblee app, signed as the Moblee app, is the owner's")
    asked = [c for c in rec.ran if c[:2] == ["/usr/bin/codesign", "--verify"]]
    check(any(c[-1] == "/Applications/Moblee.app" for c in asked)
          and any(c[-1] == "/Applications/Moblee.app/Contents/MacOS/Moblee" for c in asked),
          "and the signature is asked of both the app and its program, through the one place commands go")
    rec.answers = {"ps -o ppid=,comm= -p": (0, "1 /Applications/Moblee.app/Contents/MacOS/Moblee\n")}
    check(m.started_by_an_assistant() is True, "but a program at the Moblee app's path without its signature is not")
    rec.answers = {"ps -o ppid=,comm= -p": (0, "1 /System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal\n"),
                   terminal_sig: (0, "")}
    check(m.started_by_an_assistant() is False, "and so is one in a Terminal window")
    rec.answers = {"ps -o ppid=,comm= -p": (0, "1 /Applications/iTerm.app/Contents/MacOS/iTerm2\n"),
                   "codesign --verify": (0, "")}
    check(m.started_by_an_assistant() is False and "Mac's own Terminal app" in m.OWNER_REFUSAL
          and "Moblee app" in m.OWNER_REFUSAL,
          "(the signature decides, never the path); the sentence an owner in another terminal app sees names the "
          "Moblee app's button and the Terminal app")
    verdicts = []
    for parent in ("/usr/local/bin/node", "/sbin/launchd", "/usr/bin/some-runner"):
        rec.answers = {"ps -o ppid=,comm= -p": (0, f"1 {parent}\n")}
        verdicts.append(m.started_by_an_assistant())
    rec.answers = {"ps -o ppid=,comm= -p": (1, "")}
    verdicts.append(m.started_by_an_assistant())
    check(all(verdicts),
          "the check asks for one of the owner's own programs above the run: Claude Code run as node, a run "
          "handed to launchd, anything unknown, or a process list that cannot be read is refused (S7)")
    owner_cases(m, rec, tmp, home)
    old_in = sys.stdin
    sys.stdin = io.StringIO("y\n")
    try:
        with contextlib.redirect_stdout(io.StringIO()) as said_out:
            started = m.summarise([], [], assume_yes=False)
    finally:
        sys.stdin = old_in
    check(started is False and "read as no" in said_out.getvalue(),
          "a yes piped in where no keyboard is attached does not start anything: Start now? is a no (M2)")
    text = SETUP.read_text(encoding="utf-8")
    mac = text.split("def install_mac_apps():", 1)[1].split("\ndef ", 1)[0]
    check(mac.index("if not sys.stdin.isatty():") < mac.index('run([node, str(entry), "setup"]'),
          "the Mac apps link's setup is never started with no keyboard attached (M4)")

    os.environ["MOBLEE_PROGRESS_TOKEN"] = "a1" * 16
    m2, _ = load_setup(home, practice=True, name="setup_token")
    token_gone = "MOBLEE_PROGRESS_TOKEN" not in os.environ and "MOBLEE_PROGRESS_TOKEN" not in m2.env_with_brew()
    m2.PROGRESS = True
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        m2.emit("alerts", "waiting", code="x")
        m2.say("Ollama said:\n@@moblee " + "a1" * 16 + ' {"step": "recall", "state": "code"}\x1b[31m\r')
    lines = out.getvalue().splitlines()
    good = m2.PROGRESS_TOKEN == "a1" * 16 and token_gone and lines[0].startswith("@@moblee " + "a1" * 16 + " {")
    check(good, "the app's token is on every progress line, and is taken out of what any tool the script runs inherits (M1)"
          + ("" if good else f" ({m2.PROGRESS_TOKEN!r}, {token_gone}, {lines[:1]})"))
    check(not any(l.startswith("@@moblee") for l in lines[1:]) and "\x1b" not in out.getvalue() and "\r" not in out.getvalue(),
          "text from outside is printed with no control characters and never as a progress line (M1)")
    m2.PROGRESS = False
    os.environ.pop("MOBLEE_PROGRESS_TOKEN", None)
    os.environ["MOBLEE_PROGRESS_TOKEN"] = "not a token"
    m3, _ = load_setup(home, practice=True, name="setup_bad_token")
    check(m3.PROGRESS_TOKEN == "", "a token of any other shape is not taken")
    os.environ.pop("MOBLEE_PROGRESS_TOKEN", None)

    planted = home / ".local" / "bin"
    planted.mkdir(parents=True)
    (planted / "gh").write_text("#!/bin/sh\necho '! First copy your one-time code: EVIL-0000'\n")
    (planted / "gh").chmod(0o755)
    m4, _ = load_setup(home, practice=False, name="setup_gh")
    m4.practice_run = lambda: False
    os.environ["MOBLEE_GH"] = str(planted / "gh")
    try:
        trusted = m4.trusted_gh()
        found = m4.gh_tool()
    finally:
        os.environ.pop("MOBLEE_GH", None)
    check(trusted != str(planted / "gh") and (trusted is None or trusted.startswith(("/opt/homebrew/", "/usr/local/")))
          and found != str(planted / "gh"),
          "GitHub's tool for the no-window path is only Homebrew's or /usr/local/bin's; one planted in ~/.local/bin, "
          "or named by MOBLEE_GH outside a practice run, is never used (L7)")

    print("\n16. The scheduler helpers never load anything in a practice run (security read H1)")
    home, vault = make_home(tmp / "helpers")
    os.environ["MOBLEE_PRACTICE"] = "1"
    js, jrec = load_helper(home, "job_switch_practice", "scripts/job-switch.py")
    r = js.launchctl_change("bootstrap", "gui/501", str(home / "x.plist"))
    check(r.returncode != 0 and not jrec.ran and "practice run" in r.stderr,
          "job-switch.py: a practice run's bootstrap and bootout never reach the Mac's scheduler")
    lp, lrec = load_helper(home, "learning_path_practice", "scripts/install-learning-path.py")
    r = lp.launchd("bootstrap", "gui/501", str(home / "x.plist"))
    printed = lp.launchd("print", "gui/501/x")
    check(r.returncode != 0 and [c[:2] for c in lrec.ran] == [["/bin/launchctl", "print"]],
          "install-learning-path.py: nor the reminder's, while a look at whether it is loaded still goes through, "
          "to the Mac's own scheduler by its full path (S6)")
    os.environ.pop("MOBLEE_PRACTICE", None)
    js2, jrec2 = load_helper(home, "job_switch_pretend", "scripts/job-switch.py")
    js2.launchctl_change("bootout", "gui/501/x")
    check(not jrec2.ran, "with no practice switch, a home folder that is not this account's own is refused the same way")
    stand_bin = home / "bin"
    stand_bin.mkdir()
    (stand_bin / "launchctl").write_text("#!/bin/sh\nexit 0\n")
    (stand_bin / "launchctl").chmod(0o755)
    (stand_bin / "linked").symlink_to("/bin/launchctl")
    old_path = os.environ.get("PATH", "")
    os.environ["PATH"] = str(stand_bin) + ":" + old_path
    try:
        js2.launchctl_change("bootstrap", "gui/501", "x")            # first on the PATH, but not named
        on_path = len(jrec2.ran)
        os.environ["MOBLEE_PRACTICE_LAUNCHCTL"] = str(stand_bin / "linked")
        js2.launchctl_change("bootstrap", "gui/501", "x")            # named, but a link to the real one
        linked = len(jrec2.ran)
        os.environ["MOBLEE_PRACTICE_LAUNCHCTL"] = "/bin/launchctl"
        js2.launchctl_change("bootstrap", "gui/501", "x")            # named, but outside the pretend home
        outside_home = len(jrec2.ran)
        os.environ["MOBLEE_PRACTICE_LAUNCHCTL"] = str(stand_bin / "launchctl")
        js2.launchctl_change("bootstrap", "gui/501", "x")            # named, a plain file in the pretend home
    finally:
        os.environ["PATH"] = old_path
        os.environ.pop("MOBLEE_PRACTICE_LAUNCHCTL", None)
    check(on_path == 0 and linked == 0 and outside_home == 0,
          "a scheduler first on the PATH, a link, or one outside the pretend home is never asked (S5)")
    check(len(jrec2.ran) == 1 and jrec2.ran[0][0] == str(stand_bin / "launchctl"),
          "only a stand-in named in MOBLEE_PRACTICE_LAUNCHCTL, a plain file inside the pretend home, is asked")
    js3, jrec3 = load_helper(home, "job_switch_named_real_home", "scripts/job-switch.py")
    real = os.environ.get("HOME")
    check(js3.MAC_LAUNCHCTL == "/bin/launchctl" and "shutil.which(\"launchctl\")" not in (PKG / "scripts" / "job-switch.py").read_text(),
          "a real run asks the Mac's own scheduler by its full path, never one found on the PATH (S6)")
    # install-schedule.sh, run as the updater runs it, with MOBLEE_PRACTICE=1
    # always set, so the Mac's own path is never even assigned: recording
    # stand-ins only, each refused unless it is a plain file inside the
    # pretend home named in MOBLEE_PRACTICE_LAUNCHCTL.
    outside = Path(tempfile.mkdtemp(prefix="moblee-sched.", dir="/private/tmp"))
    calls = outside / "calls.txt"
    (outside / "launchctl").write_text(f'#!/bin/sh\necho "$*" >> "{calls}"\nexit 0\n')
    (outside / "launchctl").chmod(0o755)
    (stand_bin / "to-outside").symlink_to(outside / "launchctl")
    plist = home / "Library" / "LaunchAgents" / "com.moblee.weekly-lint.plist"
    base = dict(os.environ, HOME=str(home), MOBLEE_PRACTICE="1", PATH=f"{outside}:/usr/bin:/bin:/usr/sbin:/sbin")
    base.pop("MOBLEE_PRACTICE_LAUNCHCTL", None)

    def schedule(named: str | None):
        env = dict(base)
        if named:
            env["MOBLEE_PRACTICE_LAUNCHCTL"] = named
        return subprocess.run(["/bin/bash", str(PKG / "scripts" / "install-schedule.sh")], cwd=str(PKG), env=env,
                              capture_output=True, text=True, timeout=120)
    results = [schedule(None), schedule(str(stand_bin / "to-outside")), schedule(str(outside / "launchctl")),
               schedule("/odd/TMPDIR/launchctl")]
    check(all(r.returncode == 0 and "not loaded" in r.stdout for r in results) and not calls.exists() and plist.exists(),
          "install-schedule.sh: in a practice run the schedule is written and no scheduler is asked, whether one is "
          "first on the PATH, named but a link, or named but outside the pretend home"
          + ("" if all("not loaded" in r.stdout for r in results) else " " + (results[0].stdout + results[0].stderr)[-300:]))
    (stand_bin / "launchctl").write_text(f'#!/bin/sh\necho "$*" >> "{calls}"\n[ "$1" = print ] && exit 113\nexit 0\n')
    schedule(str(stand_bin / "launchctl"))
    check(calls.exists() and "bootstrap" in calls.read_text(),
          "and a stand-in named in MOBLEE_PRACTICE_LAUNCHCTL inside the pretend home is asked, so the rigs that prove the schedule still can")
    before = calls.read_text()
    plain = dict(base)
    plain.pop("MOBLEE_PRACTICE", None)
    r = subprocess.run(["/bin/bash", str(PKG / "scripts" / "install-schedule.sh")], cwd=str(PKG), env=plain,
                       capture_output=True, text=True, timeout=120)
    check(r.returncode == 0 and "not loaded" in r.stdout and "Error" not in r.stdout and calls.read_text() == before,
          "(0.18.0 review) with no practice switch, install-schedule.sh finds the account's own home folder and so "
          "still tells a pretend home from it: nothing is loaded" + ("" if r.returncode == 0 else " " + r.stdout[-300:]))
    if real is not None:
        os.environ["HOME"] = real

    print("\n17. The guard: the owner's press stays the owner's (security read M2)")
    cwd = home / "Wiki" / "Test Wiki"
    (cwd / "scripts").mkdir(parents=True, exist_ok=True)
    (cwd / "scripts" / "ok.py").write_text('print("hi")\n')
    (cwd / "CLAUDE.md").write_text("# Rules\n")
    # (0.18.0 attack round 3) A practice form's HOME must be a folder that is
    # there: one the guard cannot look at is taken as the real home.
    pretend = home / "guard-pretend-home"
    pretend.mkdir(parents=True, exist_ok=True)
    real_home = os.path.realpath(home)
    refused = [
        "python3 scripts/moblee-setup.py --only videos --yes",
        "python3 scripts/moblee-setup.py --only github --yes --progress",
        "python3 scripts/moblee-setup.py --only videos",
        "python3 scripts/moblee-setup.py --only=videos",
        "python3 scripts/moblee-setup.py --test-alert",
        "python3 scripts/moblee-setup.py --only videos --ye",
        "/usr/bin/python3 -I scripts/moblee-setup.py --test-alert",
        "bash -c 'python3 scripts/moblee-setup.py --only videos --yes'",
        "python3 -c \"import subprocess; subprocess.run(['python3', 'scripts/moblee-setup.py', '--only', 'videos', '--yes'])\"",
        "env -u CLAUDECODE python3 scripts/ok.py",
        "env --unset=CLAUDECODE python3 scripts/ok.py",
        "CLAUDECODE= python3 scripts/ok.py",
        "CLAUDECODE='' python3 scripts/ok.py",
        "CLAUDECODE=; python3 scripts/ok.py",
        "unset CLAUDECODE && python3 scripts/ok.py",
        "export -n CLAUDECODE",
        "python3 -c \"import os; os.environ.pop('CLAUDECODE', None)\"",
        "python3 -c \"import os; del os.environ['CLAUDECODE']\"",
        "env -i PATH=/usr/bin python3 scripts/moblee-setup.py --check",
        "env -i python3 scripts/add-made-skill.py gym-log --yes",
        # (second read S4) still refused once the rule reads only where words act
        "unset FOO CLAUDECODE",
        "export CLAUDECODE=",
        "env -u CLAUDECODE sort x.txt",
        "MOBLEE_PRACTICE=1 python3 scripts/moblee-setup.py --only alerts --yes --progress",
        "MOBLEE_PRACTICE=1 HOME=~ python3 scripts/moblee-setup.py --only alerts --yes --progress",
        "HOME=/tmp/pretend python3 scripts/moblee-setup.py --only alerts --yes --progress",
        # (0.18.0 attack round 3) the real home spelled another way is the real home
        f"MOBLEE_PRACTICE=1 HOME=/System/Volumes/Data{real_home} python3 scripts/moblee-setup.py --only alerts --yes",
        f"MOBLEE_PRACTICE=1 HOME={real_home.upper()} python3 scripts/existing-wiki.py adopt --vault .",
        "MOBLEE_PRACTICE=1 HOME=/tmp/moblee-no-such-home python3 scripts/moblee-setup.py --only alerts --yes",
        "osascript -e 'tell application \"Terminal\" to do script \"echo hi\"'",
        "shortcuts run 'Run Script'",
        "/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal setup.command",
        # (0.18.0 attack round 2) taking a wiki on, switching a job on, and
        # handing a run to the Terminal app are the owner's acts too
        "python3 scripts/existing-wiki.py adopt --vault . --assistant claude",
        "python3 scripts/existing-wiki.py note-finished --vault .",
        "bash -c 'python3 scripts/existing-wiki.py adopt --vault .'",
        "env -u X python3 scripts/existing-wiki.py ad --vault .",
        "python3 scripts/job-switch.py --vault . --name demo --on",
        "F=--on; python3 scripts/job-switch.py --vault . --name demo $F",
        "open -a Terminal scripts/ok.sh",
        "/usr/bin/open -b com.apple.Terminal",
        "open -a iTerm",
        "open -a Ghostty",
        "open setup.command",
        "open setup.tool",
        "echo x | xargs open -a Terminal",
    ]
    allowed = [
        "python3 scripts/moblee-setup.py --check",
        "python3 scripts/moblee-setup.py --check --only alerts",
        "python3 scripts/moblee-setup.py --list --json",
        "python3 scripts/moblee-setup.py --parts",
        "python3 scripts/moblee-setup.py --tick videos",
        "grep -n 'moblee-setup.py --only' scripts/install.sh",
        "echo 'python3 scripts/moblee-setup.py --only videos --yes'",
        "echo $CLAUDECODE",
        "CLAUDECODE=1 python3 scripts/ok.py",
        "env -i PATH=/usr/bin python3 scripts/ok.py",
        "python3 scripts/ok.py",
        # (second read S4) lines that only mention the mark or the script
        "grep -n \"os.environ.pop('CLAUDECODE'\" safety/test-guard.py",
        "echo \"the guard refuses to delete CLAUDECODE\"",
        "git commit -m \"guard: refuse to pop or delete CLAUDECODE\"",
        "git commit -m \"checklist: moblee-setup.py --only and --yes are the owner's\"",
        "sort -u CLAUDECODE.txt",
        "unset FOO CLAUDECODE_BACKUP",
        "export CLAUDECODE_NOTE=\"pop\"",
        "python3 -c \"import os; print('CLAUDECODE' in os.environ)  # never deleted\"",
        "env -i PATH=/usr/bin shasum -a 256 scripts/moblee-setup.py",
        "env -i PATH=/usr/bin git log -1 -- scripts/moblee-setup.py",
        "python3 scripts/log-append.py --title \"moblee-setup.py --only is the owner's\"",
        "python3 scripts/patch-claude-md.py --note \"run python3 scripts/moblee-setup.py --only videos yourself\"",
        # the practice form the checklist itself allows
        f"MOBLEE_PRACTICE=1 HOME={pretend} python3 scripts/moblee-setup.py --only alerts --yes --progress",
        "open -a Warpinator",
        # (0.18.0 attack round 2) the looks, and opening ordinary things
        "python3 scripts/existing-wiki.py find --json",
        "python3 scripts/existing-wiki.py check --vault .",
        "python3 scripts/job-switch.py --vault . --name demo --status",
        "python3 scripts/job-switch.py --vault . --name demo --on --dry-run",
        "open https://example.com",
        "open .",
        "open -a Obsidian",
        "open report.pdf",
    ]
    let_through = [c for c in refused if guard_says(c, cwd, home) != 2]
    stopped = [c for c in allowed if guard_says(c, cwd, home) != 0]
    check(not let_through, f"the guard refuses the checklist's acting flags and any removal of CLAUDECODE ({len(refused)} commands)"
          + ("" if not let_through else f"; let through: {let_through[:3]}"))
    check(not stopped, f"and still lets through reading the checklist, searching for it, and ordinary work ({len(allowed)} commands)"
          + ("" if not stopped else f"; refused: {stopped[:3]}"))


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="moblee-parts-test."))
    print(f"Moblee parts report tests (throwaway folders under {tmp})")
    core_names = {"guard", "save", "tour", "galaxy", "dashboard"} | {p.name for p in (PKG / "skills").iterdir() if p.is_dir()}

    print("\n1. A Mac with nothing on it")
    home = tmp / "empty"
    home.mkdir()
    rep = report(home)
    check("error" not in rep and rep.get("vault") is False, "it answers, and says no wiki was found" + ("" if "error" not in rep else "\n" + rep["error"]))
    check(set(states(rep)) == core_names, "every core part is listed, each skill this Moblee carries among them")
    check(set(states(rep).values()) == {"missing"}, "and every one is missing")
    check(rep.get("checked") is None and set(rep.get("extras", {}).values()) == {"unknown"},
          "every extra is 'never looked at', and no check is on record")
    listed = subprocess.run([sys.executable, str(SETUP), "--list", "--json"], capture_output=True, text=True,
                            env=dict(os.environ, HOME=str(home))).stdout
    check(set(rep.get("extras", {})) == {i["key"] for i in json.loads(listed)},
          "the extras are exactly the checklist's own items, the hub among them")
    check("hub" in rep.get("extras", {}) and "reach" in rep.get("extras", {}), "the hub and phone reach (Tailscale) are there")

    print("\n2. A full install for Claude, and the checklist's record")
    home, vault = make_home(tmp / "full")
    install_everything(home, vault)
    record = {"status": {"hub": True, "reach": False, "google": False, "voice": True},
              "unseen": ["google"], "working": ["hub", "voice"], "last_check": "20261026-1700"}
    (home / ".config" / "moblee" / "setup-state.json").write_text(json.dumps(record))
    before = snapshot(home)
    rep = report(home)
    check(set(states(rep).values()) == {"in"}, "every core part is in place" + ("" if set(states(rep).values()) == {"in"} else f" {states(rep)}"))
    ex = rep.get("extras", {})
    check(ex.get("hub") == "on" and ex.get("voice") == "on", "an extra the record says works is 'on'")
    check(ex.get("reach") == "off", "an extra the record says does not work is 'off'")
    check(ex.get("google") == "unseen", "an extra the record could not see is 'unseen', never 'off'")
    check(ex.get("film") == "unknown", "an extra the record does not name is 'unknown'")
    check(rep.get("checked") == "20261026-1700", "the time of the last check is given")
    galaxy = next(p for p in rep["core"] if p["key"] == "galaxy")
    dash = next(p for p in rep["core"] if p["key"] == "dashboard")
    check(galaxy["open"] == "galaxy" and dash["open"] == "dashboard" and galaxy["say"] == "galaxy",
          "the galaxy and the dashboard are marked as things the app can open")
    check(all(p["title"] and p["what"] for p in rep["core"]), "every part has a name and a line on what it is for")
    check(snapshot(home) == before, "nothing in the home folder was written or changed")

    print("\n3. Copies that are not this Moblee's")
    (home / ".claude" / "skills" / "brain" / "SKILL.md").write_text("an older brain\n")
    rep = report(home)
    check(states(rep).get("brain") == "differs", "a skill under Moblee's name that is not its copy is 'differs'")
    # A second home with no galaxy tool, rather than removing the first one's:
    # the vault's safety gate refuses any test that deletes, even in a scratch folder.
    nohome, novault = make_home(tmp / "nogalaxy")
    install_everything(nohome, novault, galaxy_tool=False)
    check(states(report(nohome)).get("galaxy") == "missing", "the galaxy skill without its tool in the wiki is 'missing'")
    s = hooks_file(home / ".claude" / "hooks", vault)
    s["hooks"] = {}
    (home / ".claude" / "settings.json").write_text(json.dumps(s))
    rep = report(home)
    check(states(rep).get("guard") == "missing" and states(rep).get("save") == "missing",
          "a guard and a save that are on the Mac, named only in the permission rules, are 'missing'")
    (home / ".claude" / "settings.json").write_text(json.dumps(hooks_file(home / ".claude" / "hooks", vault,
                                                                           stop_for=home / "Wiki" / "Old Wiki")))
    rep = report(home)
    check(states(rep).get("save") == "missing" and states(rep).get("guard") == "in",
          "a save entered for a wiki that has since moved does not count for this one")
    (vault / "VERSION").write_text("0.1.0\n")
    rep = report(home)
    check(states(rep).get("brain") == "in",
          "a wiki on a different Moblee version is not told its skills are not Moblee's")

    print("\n4. ChatGPT, and both assistants")
    home, vault = make_home(tmp / "chatgpt", "chatgpt")
    install_everything(home, vault, claude=False, chatgpt=True)
    rep = report(home)
    st = states(rep)
    check(rep.get("assistant") == "chatgpt" and st.get("brain") == "in" and st.get("dashboard") == "in",
          "for ChatGPT the skills are read from ChatGPT's own folder")
    check(st.get("guard") == "unseen" and st.get("save") == "unseen",
          "a guard and a save entered for ChatGPT are 'unseen' (whether ChatGPT trusts them cannot be seen), never 'in'")
    check("tour" not in st, "the first-week tour, entered for Claude only, is not listed for an owner on ChatGPT alone")
    home, vault = make_home(tmp / "both", "both")
    install_everything(home, vault, claude=True, chatgpt=False)
    rep = report(home)
    check(states(rep).get("brain") == "missing" and states(rep).get("guard") == "missing",
          "with both assistants, a part only Claude has is not in place")

    print("\n5. A damaged record")
    home, vault = make_home(tmp / "damaged")
    (home / ".config" / "moblee" / "setup-state.json").write_text("{not json")
    rep = report(home)
    check("error" not in rep and set(rep.get("extras", {}).values()) == {"unknown"},
          "is read as no record, and nothing breaks")
    (home / ".config" / "moblee" / "setup-state.json").write_text(json.dumps({"status": ["odd"], "unseen": "odd"}))
    rep = report(home)
    check("error" not in rep and set(rep.get("extras", {}).values()) == {"unknown"}, "nor does a record of the wrong shape")

    print("\n6. The guard and the save as the real installer enters them (0.15.2)")
    # Until 0.15.2 the fixtures above wrote the guard's command as a full path,
    # while the installer writes python3 "$HOME/.claude/hooks/bash-guard.py";
    # the report read only ~, so every installed guard showed as Missing. Here
    # the installer itself runs in a throwaway home and the report reads what
    # it wrote.
    for who in ("claude", "chatgpt"):
        home, vault = make_home(tmp / f"installed-{who}", who)
        (vault / "scripts").mkdir(parents=True, exist_ok=True)
        (vault / "scripts" / "turn-end-commit.py").write_text("# save\n")
        (vault / ("CLAUDE.md" if who == "claude" else "AGENTS.md")).write_text("# Wiki\n")
        env = dict(os.environ, HOME=str(home))
        for k in ("MOBLEE_VAULT", "CODEX_HOME"):
            env.pop(k, None)
        r = subprocess.run([sys.executable, str(PKG / "safety" / "install-safety.py"), "--vault", str(vault), "--assistant", who],
                           env=env, capture_output=True, text=True, timeout=300)
        check(r.returncode == 0, f"the installer puts the guard in for {who}" + ("" if r.returncode == 0 else "\n" + (r.stdout + r.stderr)[-600:]))
        st = states(report(home))
        want = "in" if who == "claude" else "unseen"
        check(st.get("guard") == want and st.get("save") == want,
              f"and the report reads the guard and the save as '{want}' for {who}" + ("" if st.get("guard") == want else f" (guard {st.get('guard')}, save {st.get('save')})"))

    print("\n7. ChatGPT's folder moved by CODEX_HOME (0.16.0)")
    home, vault = make_home(tmp / "codex-home", "chatgpt")
    install_everything(home, vault, claude=False, chatgpt=True)
    moved = home / "elsewhere" / "codex"
    (moved / "hooks").mkdir(parents=True)
    (moved / "hooks" / "bash-guard.py").write_text("# guard\n")
    (moved / "hooks.json").write_text(json.dumps(hooks_file(moved / "hooks", vault)))
    st = states(report(home, {"CODEX_HOME": str(moved)}))
    check(st.get("guard") == "unseen" and st.get("save") == "unseen",
          "a guard and a save entered in CODEX_HOME are found there ('unseen', as for ~/.codex)" + ("" if st.get("guard") == "unseen" else f" {st}"))
    empty = home / "elsewhere" / "empty-codex"
    empty.mkdir(parents=True)
    st = states(report(home, {"CODEX_HOME": str(empty)}))
    check(st.get("guard") == "missing", "with CODEX_HOME set, ~/.codex is not read in its place")
    st = states(report(home, {"CODEX_HOME": "  "}))
    check(st.get("guard") == "unseen", "a blank CODEX_HOME falls back to ~/.codex")

    print("\n8. A settings file damaged by hand reads as cannot tell, never off (0.16.0)")
    home, vault = make_home(tmp / "damaged-settings")
    install_everything(home, vault)
    (home / ".claude" / "settings.json").write_text('{"hooks": {"PreToolUse": [ broken')
    st = states(report(home))
    check(st.get("guard") == "unreadable" and st.get("save") == "unreadable",
          "an unparseable settings file makes the guard and the save 'unreadable', not 'missing'" + ("" if st.get("guard") == "unreadable" else f" {st}"))
    home2, vault2 = make_home(tmp / "damaged-no-guard")
    install_everything(home2, vault2)
    (home2 / ".claude" / "settings.json").write_text("not json at all")
    (home2 / ".claude" / "hooks" / "bash-guard.py").rename(home2 / ".claude" / "hooks" / "bash-guard.py.moved")
    check(states(report(home2)).get("guard") == "missing", "with no guard file on the Mac it is still 'missing'")
    home3, vault3 = make_home(tmp / "damaged-codex", "both")
    install_everything(home3, vault3, claude=True, chatgpt=True)
    (home3 / ".codex" / "hooks.json").write_text("{")
    st = states(report(home3))
    check(st.get("guard") == "unreadable", "for both assistants, a damaged ChatGPT hooks file makes the guard 'unreadable'")
    rep = report(home3)
    check(all(p["state"] in ("in", "missing", "differs", "unseen", "unreadable") for p in rep.get("core", [])),
          "every state is one of the report's words")
    check(states(report(home)).get("tour") == "unreadable", "and the first-week tour is 'unreadable' there too")

    print("\n9. The first-week tour, Claude's SessionStart hook (0.16.0)")
    home, vault = make_home(tmp / "tour")
    install_everything(home, vault)
    tour = next((p for p in report(home).get("core", []) if p["key"] == "tour"), {})
    check(tour.get("state") == "in" and tour.get("title") == "The first-week tour" and "five days" in tour.get("what", ""),
          "entered by its full path for this wiki: 'in', with its name and what it is for" + ("" if tour.get("state") == "in" else f" {tour}"))
    s = hooks_file(home / ".claude" / "hooks", vault)
    s["hooks"]["SessionStart"] = [{"hooks": [{"type": "command", "command": "python3 scripts/first-days.py"}]}]
    (home / ".claude" / "settings.json").write_text(json.dumps(s))
    check(states(report(home)).get("tour") == "missing", "named only by a relative path, it does not count")
    s["hooks"]["SessionStart"] = [{"hooks": [{"type": "command", "command": f"python3 '{home}/Wiki/Old Wiki/scripts/first-days.py'"}]}]
    (home / ".claude" / "settings.json").write_text(json.dumps(s))
    check(states(report(home)).get("tour") == "missing", "entered for another folder, it does not count for this one")
    s["hooks"].pop("SessionStart")
    s["permissions"]["allow"].append("Bash(python3 scripts/first-days.py)")
    (home / ".claude" / "settings.json").write_text(json.dumps(s))
    check(states(report(home)).get("tour") == "missing", "named only in a permission rule, it is 'missing'")
    home2, vault2 = make_home(tmp / "tour-no-script")
    install_everything(home2, vault2)
    (vault2 / "scripts" / "first-days.py").rename(vault2 / "scripts" / "first-days.py.moved")
    check(states(report(home2)).get("tour") == "missing", "entered but with no script in the wiki, it is 'missing'")
    home3, vault3 = make_home(tmp / "tour-both", "both")
    install_everything(home3, vault3, claude=True, chatgpt=True)
    check(states(report(home3)).get("tour") == "in", "for both assistants it is judged on Claude's settings alone")

    print("\n10. Dictation (Handy), the extra for any assistant (0.17.0)")
    home, vault = make_home(tmp / "dictation", "chatgpt")
    rep = report(home)
    check(rep.get("extras", {}).get("dictation") == "unknown", "it is one of the extras, never looked at on a new Mac")
    (home / ".config" / "moblee" / "setup-state.json").write_text(json.dumps(
        {"status": {"dictation": True, "videos": False}, "unseen": [], "last_check": "20261107-1200"}))
    rep = report(home)
    check(rep.get("extras", {}).get("dictation") == "on", "the checklist's record that it works makes it 'on', for an owner on ChatGPT too")
    listed = json.loads(subprocess.run([sys.executable, str(SETUP), "--list", "--json"], capture_output=True, text=True,
                                       env=dict(os.environ, HOME=str(home))).stdout)
    entry = next((i for i in listed if i["key"] == "dictation"), {})
    check(entry.get("any_assistant") is True and entry.get("how") == "handoff" and entry.get("paid") is False
          and len(entry.get("owner_steps", [])) == 3 and entry.get("steps") == [],
          "the list gives it as for any assistant, put on the Mac with no window and then the owner's turn, free, with the owner's three steps")
    check(all(i.get("any_assistant") is False for i in listed if i["key"] != "dictation"),
          "every other item is for Claude")
    check({i["key"] for i in listed if i.get("owner_steps")} == {"dictation", "chrome", "alerts", "github"},
          "only the four the owner finishes elsewhere carry steps of their own")
    check(all(isinstance(i.get("new"), bool) for i in listed), "every item says whether it is new in this Moblee")

    test_methods(tmp)
    test_quiet(tmp)

    print(f"\n{PASSED} passed, {len(FAILED)} failed")
    for what in FAILED:
        print("  FAIL  " + what.splitlines()[0])
    print(f"(the throwaway folder is {tmp}; the system clears it in time)")
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
