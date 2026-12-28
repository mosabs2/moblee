#!/usr/bin/env python3
"""Test suite for Moblee's starter permission rules (0.17.0).

Before 0.17.0 the starter rules pre-approved commands that send data off the
Mac, install software or read the Keychain (curl, gh api, npm, npx, node, pip3,
security, and the whole of python3 and bash), while the documents said those
asked. This suite pins the rules so that cannot come back:

  * the starter allow list holds nothing that starts with a sending,
    installing or Keychain command, no bare python3 or bash, no WebFetch;
  * the ask list holds the sending, installing and Keychain commands, and
    the Edit rules for the wiki's scripts/ and .claude/ folders;
  * every vault script the rules file, the skills and the patcher's blocks
    tell the assistant to run is covered by a narrow allow rule, so routine
    work does not start asking;
  * safety/install-safety.py, run as a separate program against a throwaway
    home folder, takes Moblee's old broad rules out of a wiki's settings by
    their exact words, keeps every rule the owner added (an owner's deny rule
    in the same words included), adds the ask list, keeps the true
    pre-install copy of Claude's settings file, and marks the wiki's folder
    as the owner's own in ~/.claude.json, saying so in one plain line;
  * (0.18.4) a settings file kept behind a link stays a link, a private one
    stays private, a new one is private, and what Claude saves while the
    installer is at work is kept;
  * backup() never overwrites a copy made earlier under the same stamp;
  * the advice to change Claude's mode switch to get past a refusal is gone
    from the rules file, and the section engine brings an owner's 0.16.1
    section up to the new wording.

Usage:  python3 tools/test-permissions.py
Prints a pass/fail table and exits non-zero on any failure. Nothing is
deleted: the practice folders are left in the temp area, paths printed.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

PACK = pathlib.Path(__file__).resolve().parent.parent
RULES = PACK / "safety" / "starter-permissions.json"
INSTALLER = PACK / "safety" / "install-safety.py"
PATCHER = PACK / "scripts" / "patch-claude-md.py"
TEMPLATE = PACK / "vault-template" / "CLAUDE.md"
KNOWN = PACK / "scripts" / "claude-md-known.json"
ROOT = pathlib.Path(tempfile.mkdtemp(prefix="permissions-test-"))

rows, failures = [], 0


def check(group, label, ok, detail=""):
    global failures
    rows.append(("ok" if ok else "FAIL", group, label + ("" if ok or not detail else f" ({detail})")))
    if not ok:
        failures += 1


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def bash_inner(rule):
    """The command text of a Bash(...) rule, or None for any other tool."""
    if rule.startswith("Bash(") and rule.endswith(")"):
        return rule[len("Bash("):-1]
    return None


def starts(inner, word):
    """True when the command begins with this program or program-and-subcommand."""
    return inner == word or inner.startswith(word + " ") or inner.startswith(word + ":")


rules = json.loads(RULES.read_text(encoding="utf-8"))
allow, ask, deny = rules["allow"], rules.get("ask", []), rules["deny"]
retired, retired_allow = rules.get("retired", []), rules.get("retired_allow", [])

# Commands that send, fetch code, install or read the Keychain. None of these
# may ever be pre-approved again.
FORBIDDEN = ["curl", "wget", "scp", "sftp", "ssh", "gh api", "gh gist", "security", "npx", "npm", "node",
             "pip", "pip3", "python3 -m pip", "brew install", "brew upgrade", "git push", "git clone",
             "git remote add", "git remote set-url", "osacompile"]


def rules_file():
    for r in allow:
        inner = bash_inner(r)
        if r.startswith("WebFetch"):
            check("allow", f"no WebFetch rule in the allow list: {r}", False)
        if inner is None:
            continue
        bad = [w for w in FORBIDDEN if starts(inner, w)]
        check("allow", f"not a sending, installing or Keychain command: {r}", not bad, ", ".join(bad))
        if starts(inner, "python3") or starts(inner, "bash"):
            prog = "python3" if starts(inner, "python3") else "bash"
            rest = inner[len(prog):].lstrip(" ")
            narrow = bool(re.match(r'^"?(__VAULT__/)?scripts/[\w./-]+\.(py|sh)"?( [a-z][a-z-]*)?(:\*)?$', rest))
            check("allow", f"{prog} only for a named vault script: {r}", narrow, rest or "(bare)")
        if starts(inner, "open"):
            check("allow", f"open only for the galaxy page or to reveal in Finder: {r}",
                  "galaxy/index.html" in inner or inner.startswith("open -R"))
        check("allow", f"no wildcard in place of the program: {r}", not inner.startswith("*"))
    check("allow", "the bare forms are gone: python3:*, bash:*, open:*, git remote:*",
          not {"Bash(python3:*)", "Bash(bash:*)", "Bash(open:*)", "Bash(git remote:*)"} & set(allow))
    for w in ("curl", "gh api", "security", "npm", "npx", "pip3", "git push", "git clone"):
        check("ask", f"the ask list holds {w}", any(starts(bash_inner(r) or "", w) for r in ask))
    check("ask", "edits to the wiki's scripts/ ask", "Edit(/__VAULT__/scripts/**)" in ask)
    check("ask", "edits to the wiki's .claude/ ask", "Edit(/__VAULT__/.claude/**)" in ask)
    check("ask", "edits to the wiki's .git/ are refused outright (deny wins over ask)",
          "Edit(/__VAULT__/.git/**)" in deny)
    check("ask", "nothing is both allowed and asked", not set(allow) & set(ask), str(set(allow) & set(ask)))
    check("ask", "no Write(...) rule, which Claude Code does not read", not [r for r in allow + ask if r.startswith("Write(")])
    h3 = ["Bash(curl:*)", "Bash(gh api:*)", "Bash(security find-generic-password:*)", "Bash(npx:*)",
          "Bash(npm:*)", "Bash(node:*)", "Bash(pip3:*)", "Bash(python3:*)", "Bash(bash:*)"]
    check("retired", "every broad rule the review named is retired from the allow list",
          all(r in retired_allow for r in h3), str([r for r in h3 if r not in retired_allow]))
    check("retired", "a retired rule is not also in the allow list", not set(retired_allow) & set(allow))
    check("retired", "the older retired list is unchanged in meaning (deny and allow both)",
          "Bash(rm:*)" in retired and "Bash(python3:*)" not in retired)


# Scripts the assistant is told to run that are run from the Moblee folder
# and install things or change the Mac: they ask on purpose. moblee-tip.sh is
# run by the scheduler, never by the assistant.
ASKS_ON_PURPOSE = {"moblee-setup.py", "install.sh", "update.sh", "install-skills.sh",
                   "install-learning-path.py", "job-switch.py", "moblee-tip.sh"}
CALL = re.compile(r'\b(python3|bash)\s+"?(?:<vault>/|<wiki>/|\$VAULT/|\{vault\}/)?scripts/([\w./-]+\.(?:py|sh))')


def named_scripts():
    sources = list((PACK / "vault-template").rglob("*.md")) + list((PACK / "skills").rglob("*.md"))
    sources += list((PACK / "skills").rglob("*.json")) + [PATCHER, PACK / "skills" / "build" / "parts" / "think-job.py"]
    found = {}
    for f in sources:
        for m in CALL.finditer(f.read_text(encoding="utf-8", errors="replace")):
            found.setdefault((m.group(1), m.group(2)), set()).add(str(f.relative_to(PACK)))
    return found


def scripts_covered():
    found = named_scripts()
    check("scripts", "the search finds the scripts routine work runs",
          {("python3", "log-append.py"), ("python3", "moblee-doctor.py"), ("bash", "vault-orient-preflight.sh"),
           ("python3", "wiki-galaxy/build.py"), ("python3", "lint-v2.py")} <= set(found), str(sorted(found)))
    for (prog, name), where in sorted(found.items()):
        if name == "hub-safety.py":
            continue   # allowed action by action, not whole; checked in new_scripts and hub_calls
        if name in ASKS_ON_PURPOSE:
            check("scripts", f"{name} is not pre-approved: it installs or changes the Mac",
                  f"Bash({prog} scripts/{name}:*)" not in allow)
            continue
        check("scripts", f"{prog} scripts/{name} runs without asking", f"Bash({prog} scripts/{name}:*)" in allow,
              "named in " + ", ".join(sorted(where)))
        check("scripts", f"scripts/{name} is a script the pack ships", (PACK / "scripts" / name).is_file())
    for name in ("weekly-card.py", "compact-rotate.py", "turn-end-commit.py", "catalogue-page.py", "first-days.py",
                 "patch-claude-md.py", "tutor.py"):
        check("scripts", f"python3 scripts/{name} runs without asking", f"Bash(python3 scripts/{name}:*)" in allow)
    check("scripts", "the galaxy runs by the full path the skill writes, quoted",
          'Bash(python3 "__VAULT__/scripts/wiki-galaxy/build.py":*)' in allow
          and 'Bash(open "__VAULT__/outputs/galaxy/index.html")' in allow)
    think = (PACK / "skills" / "build" / "parts" / "think-job.py").read_text(encoding="utf-8")
    for pre in re.findall(r'"(python3 scripts/[\w.-]+\.py)"', think):
        check("scripts", f"the morning job's {pre} is also a starter rule", f"Bash({pre}:*)" in allow)


# (0.17.0) Scripts the rest of this release added. The Hub's safety script
# reads without asking (incoming fetches and says what is new, diff shows it;
# neither changes the wiki or the Hub); what brings saves in, accepts the Hub's
# rules or mends the copy asks. What Claude Code or git runs by itself (the
# hooks and the launcher in Moblee's runtime folder, the Hub's pre-push check)
# and the runtime installer the installer runs are in no rule at all: a hook is
# never asked about, so a rule would only let the assistant run it by hand.
HUB_READS = ("incoming", "diff")
HUB_ASKS = ("pull", "accept-rules", "repair")


def new_scripts():
    hub = PACK / "scripts" / "hub-safety.py"
    text = hub.read_text(encoding="utf-8") if hub.is_file() else ""
    check("new", "the Hub's safety script is one the pack ships", hub.is_file())
    for sub in HUB_READS + HUB_ASKS:
        check("new", f"hub-safety.py has the {sub} action", f'"{sub}"' in text)
    for sub in HUB_READS:
        check("new", f"python3 scripts/hub-safety.py {sub} runs without asking",
              f"Bash(python3 scripts/hub-safety.py {sub}:*)" in allow)
    for sub in HUB_ASKS:
        check("new", f"python3 scripts/hub-safety.py {sub} asks: it changes the Hub copy or what is accepted",
              not [r for r in allow if (bash_inner(r) or "").startswith(f"python3 scripts/hub-safety.py {sub}")])
    check("new", "no rule pre-approves hub-safety.py whatever it is asked to do",
          not [r for r in allow if (bash_inner(r) or "").replace('"', "").startswith("python3 scripts/hub-safety.py:")])
    runtime = PACK / "scripts" / "runtime"
    ran_by_themselves = sorted(p.relative_to(PACK / "scripts").as_posix() for p in runtime.rglob("*")
                               if p.is_file() and "__pycache__" not in p.parts)
    check("new", "the search finds the runtime folder's launcher and hooks",
          {"runtime/moblee-run.py", "runtime/hooks/pre-commit", "runtime/hooks/post-commit"} <= set(ran_by_themselves),
          str(ran_by_themselves))
    for rel in ran_by_themselves + ["install-runtime.py", "hub-pre-push.py"]:
        base = rel.rsplit("/", 1)[-1]
        named = [r for r in allow + ask if base in r or "scripts/runtime" in r]
        check("new", f"scripts/{rel} is in no permission rule: it runs by itself or from the installer",
              not named, str(named))


def rule_matches(rule, cmd):
    """Whether a Bash(...) rule covers this command as Claude Code reads it: a
    rule ending :* covers the words before it and anything after a space; any
    other rule covers that exact command only."""
    inner = bash_inner(rule)
    if inner is None:
        return False
    if inner.endswith(":*"):
        head = inner[:-2]
        return cmd == head or cmd.startswith(head + " ")
    return cmd == inner


# Every way the pack writes a call to the Hub's safety script for the
# assistant: python3, the script by whatever path, the action, then its options.
HUB_CALL = re.compile(r'python3\s+("[^"\n`]*hub-safety\.py"|[^\s`"]*hub-safety\.py)\s+([a-z][a-z-]*)'
                      r'((?:\s+--?[a-z][\w-]*(?:\s+<[\w ]+>|\s+\{[^}]*\})?)*)')


def hub_calls():
    """(0.17.0) Every documented call to hub-safety.py that only reads (incoming,
    diff) is written in the wiki's form and is covered by an allow rule, and by
    no ask rule, so it runs without a question; every call at a yes-moment
    (pull, accept-rules, repair) is covered by no allow rule, so it asks."""
    sources = [p for d in ("skills", "vault-template", "docs", "learning-path", "clinic")
               for p in (PACK / d).rglob("*.md") if (PACK / d).is_dir()]
    sources += [PATCHER, PACK / "scripts" / "hub-safety.py", PACK / "scripts" / "update.sh",
                PACK / "scripts" / "install.sh", PACK / "scripts" / "moblee-setup.py"]
    found = []
    for f in sources:
        text = f.read_text(encoding="utf-8", errors="replace")
        for m in HUB_CALL.finditer(text):
            cmd = " ".join(("python3", m.group(1), m.group(2), *m.group(3).split()))
            found.append((cmd, m.group(2), str(f.relative_to(PACK))))
    seen = {sub for _, sub, _ in found}
    check("hub", "the search finds the Hub calls the companion and the rules file document",
          {"incoming", "diff", "accept-rules"} <= seen and any(w.startswith("skills/companion/") for _, _, w in found)
          and any(w == "scripts/patch-claude-md.py" for _, _, w in found), str(sorted(seen)))
    bash_allow = [r for r in allow if bash_inner(r)]
    bash_ask = [r for r in ask if bash_inner(r)]
    for cmd, sub, where in sorted(set(found)):
        if sub in HUB_READS:
            check("hub", f"runs without a question: {cmd} ({where})",
                  any(rule_matches(r, cmd) for r in bash_allow) and not any(rule_matches(r, cmd) for r in bash_ask))
        elif sub in HUB_ASKS:
            check("hub", f"asks: {cmd} ({where})", not any(rule_matches(r, cmd) for r in bash_allow))
        else:
            check("hub", f"a documented action hub-safety.py has: {cmd} ({where})", False)
    check("hub", "the rule reader itself: the read form matches, the Moblee folder's form does not",
          rule_matches("Bash(python3 scripts/hub-safety.py diff:*)", "python3 scripts/hub-safety.py diff")
          and not rule_matches("Bash(python3 scripts/hub-safety.py diff:*)",
                               'python3 "<moblee folder>/scripts/hub-safety.py" diff')
          and not rule_matches("Bash(python3 scripts/hub-safety.py diff:*)", "python3 scripts/hub-safety.py diffx"))
    for script in ("install.sh", "update.sh"):
        text = (PACK / "scripts" / script).read_text(encoding="utf-8")
        loop = [l for l in text.splitlines() if l.startswith("for tool in ") and "tutor.py" in l]
        check("hub", f"{script} copies hub-safety.py into the wiki with the other tools",
              len(loop) == 1 and " hub-safety.py " in loop[0], str(loop))



# The allow list Moblee 0.16.1 wrote, as an owner's wiki has it today.
OLD_ALLOW = ["Read(/__VAULT__/**)", "Edit(/__VAULT__/**)", "Bash(git add:*)", "Bash(git commit:*)",
             "Bash(git clone:*)", "Bash(git remote:*)", "Bash(open:*)", "Bash(python3:*)", "Bash(bash:*)",
             "Bash(npm:*)", "Bash(npx:*)", "Bash(node:*)", "Bash(pip3:*)", "Bash(curl:*)", "Bash(chmod:*)",
             "Bash(osacompile:*)", "Bash(gh api:*)", "Bash(security find-generic-password:*)"]
OWNERS_ALLOW = ["Bash(python3 tools/my-own.py:*)", "Bash(node --version)", "Bash(curl -s https://example.org/x)"]


def run_installer(home, vault, stamp):
    env = dict(os.environ, HOME=str(home), MOBLEE_BACKUP=str(home / ".config" / "moblee" / "backups" / stamp))
    env.pop("CODEX_HOME", None)
    p = subprocess.run([sys.executable, str(INSTALLER), "--vault", str(vault), "--assistant", "claude"],
                       capture_output=True, text=True, env=env, timeout=120)
    return p.returncode, p.stdout + p.stderr


def merge():
    home = ROOT / "home"
    vault = home / "Wiki" / "Test Wiki"
    (vault / "wiki").mkdir(parents=True)
    (vault / "wiki" / "Index.md").write_text("# Index\n")
    (vault / "CLAUDE.md").write_text("# Rules\n")
    (vault / ".claude").mkdir()
    (home / ".claude").mkdir(parents=True)
    before_settings = json.dumps({"permissions": {}, "theme": "dark"}, indent=2) + "\n"
    # (0.18.4) kept elsewhere behind a link, as an owner who keeps their settings
    # in a folder of their own has it, and private
    kept_elsewhere = home / "my settings" / "claude.json"
    kept_elsewhere.parent.mkdir()
    kept_elsewhere.write_text(before_settings)
    kept_elsewhere.chmod(0o600)
    (home / ".claude" / "settings.json").symlink_to(kept_elsewhere)
    # the installer names the wiki by its real path (/var is /private/var)
    v = str(vault.resolve())
    local = vault / ".claude" / "settings.local.json"
    local.write_text(json.dumps({"permissions": {
        "allow": [r.replace("__VAULT__", v) for r in OLD_ALLOW] + OWNERS_ALLOW,
        "deny": ["Bash(rm:*)", "Bash(curl:*)", "Bash(git gc:*)"],
        "ask": ["Bash(git push origin main)"],
        "defaultMode": "acceptEdits"}}, indent=2))
    # Claude's own state file, with things of its own in it that must survive
    state = home / ".claude.json"
    before_state = json.dumps({"numStartups": 4, "projects": {"/elsewhere": {"hasTrustDialogAccepted": False,
                                                                             "allowedTools": []}}}, indent=2)
    state.write_text(before_state)
    state.chmod(0o600)
    local.chmod(0o600)
    code, out = run_installer(home, vault, "20990101-000001")
    check("merge", "the installer runs", code == 0, out[-400:])
    check("settings", "the whole run keeps a linked settings file a link",
          (home / ".claude" / "settings.json").is_symlink() and "hooks" in kept_elsewhere.read_text())
    modes = [oct(p.stat().st_mode & 0o777) for p in (kept_elsewhere, state, local)]
    check("settings", "and Claude's settings, its state file and the wiki's rules, private before, are private after",
          modes == ["0o600"] * 3, str(modes))
    perms = json.loads(local.read_text())["permissions"]
    a, d, k = perms["allow"], perms["deny"], perms.get("ask", [])
    left = [r for r in retired_allow if r.replace("__VAULT__", v) in a]
    check("merge", "Moblee's old broad allow rules are taken out by their exact words", not left, str(left))
    check("merge", "the owner's own allow rules are kept, even ones that start the same way",
          all(r in a for r in OWNERS_ALLOW), str([r for r in OWNERS_ALLOW if r not in a]))
    check("merge", "an owner's deny rule in the same words as a retired allow rule is kept", "Bash(curl:*)" in d)
    check("merge", "the older retired deny rule still comes out", "Bash(rm:*)" not in d)
    check("merge", "the owner's own ask rule is kept", "Bash(git push origin main)" in k)
    want_ask = [r.replace("__VAULT__", v) for r in ask]
    check("merge", "Moblee's ask rules are added", all(r in k for r in want_ask), str([r for r in want_ask if r not in k]))
    check("merge", "the scripts/ ask rule names the wiki by its absolute path",
          f"Edit(/{v}/scripts/**)" in k)
    want_allow = [r.replace("__VAULT__", v) for r in allow]
    check("merge", "every starter allow rule is in place", all(r in a for r in want_allow))
    check("merge", "the galaxy rule names the wiki's real folder",
          f'Bash(python3 "{v}/scripts/wiki-galaxy/build.py":*)' in a)
    check("merge", "the installer says sending and installing ask", "ask first" in out and "always ask" in out, out[-600:])
    # The folder is marked as the owner's own, and the owner is told so plainly.
    projects = json.loads(state.read_text()).get("projects", {})
    check("trust", "the installer marks the wiki's folder trusted in ~/.claude.json, by its real path",
          projects.get(v, {}).get("hasTrustDialogAccepted") is True, str(projects)[:300])
    after_state = json.loads(state.read_text())
    check("trust", "everything else in Claude's state file is kept",
          after_state.get("numStartups") == 4
          and after_state["projects"].get("/elsewhere") == {"hasTrustDialogAccepted": False, "allowedTools": []})
    check("trust", "the installer says what it did, in one plain line",
          "Moblee has told Claude that this wiki folder is your own, so Claude reads the wiki's rules." in out,
          out[-600:])
    check("trust", "and which button to press if Claude asks all the same",
          "If Claude ever asks whether to trust the folder, choose \"Yes, I trust this folder\"." in out)
    kept_state = home / ".config" / "moblee" / "backups" / "20990101-000001" / ".claude.json"
    check("trust", "Claude's state file is backed up first",
          kept_state.is_file() and kept_state.read_text() == before_state)
    kept = home / ".config" / "moblee" / "backups" / "20990101-000001" / "settings.json"
    check("backup", "the backup of Claude's settings is the one from before the run",
          kept.is_file() and kept.read_text() == before_settings, kept.read_text()[:200] if kept.is_file() else "missing")
    hooked = json.loads((home / ".claude" / "settings.json").read_text())
    check("backup", "while the settings themselves did change in that run", "hooks" in hooked)

    first = local.read_bytes()
    code, out = run_installer(home, vault, "20990101-000002")
    check("merge", "a second run is clean", code == 0, out[-400:])
    check("merge", "and leaves the wiki's rules byte for byte", local.read_bytes() == first)
    check("trust", "a second run says the folder is already marked, and changes nothing",
          "already knows this wiki folder is your own" in out and json.loads(state.read_text()) == after_state)

    # an ask list of the wrong shape is left as it is; the rest still merges
    odd = home / "Wiki" / "Odd Wiki"
    (odd / "wiki").mkdir(parents=True)
    (odd / "wiki" / "Index.md").write_text("# Index\n")
    (odd / "CLAUDE.md").write_text("# Rules\n")
    (odd / ".claude").mkdir()
    (odd / ".claude" / "settings.local.json").write_text(json.dumps(
        {"permissions": {"allow": ["Bash(python3:*)"], "ask": "not a list"}}))
    code, out = run_installer(home, odd, "20990101-000003")
    perms = json.loads((odd / ".claude" / "settings.local.json").read_text())["permissions"]
    check("merge", "an ask value that is not a list is left as the owner had it",
          code == 0 and perms.get("ask") == "not a list", out[-300:])
    check("merge", "and the broad rule still comes out", "Bash(python3:*)" not in perms["allow"])


def backup_unit():
    os.environ["HOME"] = str(ROOT / "unit-home")
    mod = load(INSTALLER, "install_safety_unit")
    mod.BACKUP_ROOT = ROOT / "unit-backups"
    f = ROOT / "settings-under-test.json"
    f.write_text("first\n")
    b1 = mod.backup(f, "s1")
    f.write_text("second\n")
    b2 = mod.backup(f, "s1")
    check("backup", "a second backup of the same file under the same stamp keeps the first copy",
          b1 == b2 and b2.read_text() == "first\n", b2.read_text() if b2 else "none")
    b3 = mod.backup(f, "s2")
    check("backup", "a new stamp takes a new copy", b3 is not None and b3.read_text() == "second\n")
    b4 = mod.backup(f, "s1", "other-name.json")
    check("backup", "a different name under the same stamp is its own copy", b4.read_text() == "second\n")
    check("backup", "a file that is not there is not backed up", mod.backup(ROOT / "absent.json", "s1") is None)


def trust_unit():
    """mark_trusted on its own: both spellings of a folder reached through a
    link, a dry run that writes nothing, and a state file it cannot use."""
    os.environ["HOME"] = str(ROOT / "unit-home")
    mod = load(INSTALLER, "install_safety_trust")
    mod.BACKUP_ROOT = ROOT / "unit-backups"
    real = ROOT / "trust-real" / "My Wiki"
    real.mkdir(parents=True)
    via = ROOT / "trust-link"
    via.symlink_to(real)
    mod.CLAUDE_JSON = ROOT / "trust-state.json"
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        mod.mark_trusted(via, "t1", True)
    check("trust", "a dry run writes nothing and says what it would do",
          not mod.CLAUDE_JSON.exists() and "would tell Claude" in said.getvalue(), said.getvalue())
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        mod.mark_trusted(via, "t1", False)
    projects = json.loads(mod.CLAUDE_JSON.read_text()).get("projects", {})
    check("trust", "a folder reached through a link is marked under both spellings",
          projects.get(str(via), {}).get("hasTrustDialogAccepted") is True
          and projects.get(os.path.realpath(str(via)), {}).get("hasTrustDialogAccepted") is True, str(projects))
    check("trust", "with no state file yet, it is made and the owner is told",
          "Moblee has told Claude that this wiki folder is your own" in said.getvalue(), said.getvalue())
    mod.CLAUDE_JSON.write_text("[]")
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        mod.mark_trusted(via, "t2", False)
    check("trust", "a state file of another shape is left as it is, with the fallback said",
          mod.CLAUDE_JSON.read_text() == "[]" and "Yes, I trust this folder" in said.getvalue(), said.getvalue())


def settings_unit():
    """(0.18.4) How a settings file is written: a linked file stays a link, a
    private one stays private, a new one is private, and what Claude saves
    while Moblee is at work is kept. Until 0.18.4 none of the four held."""
    os.environ["HOME"] = str(ROOT / "unit-home")
    mod = load(INSTALLER, "install_safety_settings")
    mod.BACKUP_ROOT = ROOT / "unit-backups"
    here = ROOT / "settings-files"
    (here / "elsewhere").mkdir(parents=True)

    def mode(p):
        return oct(p.stat().st_mode & 0o777)

    def made(name, text, bits):
        p = here / name
        p.write_text(text)
        p.chmod(bits)
        return p

    def add(d):
        d["added"] = True

    behind = made("elsewhere/real.json", '{"a": 1}', 0o600)
    link = here / "linked.json"
    link.symlink_to(behind)
    mod.change_json(link, add)
    check("settings", "a linked settings file stays a link, and the file behind it is the one changed",
          link.is_symlink() and json.loads(behind.read_text()) == {"a": 1, "added": True}, behind.read_text())
    check("settings", "and keeps its permissions", mode(behind) == "0o600", mode(behind))
    private, shared = made("private.json", '{"a": 1}', 0o600), made("shared.json", '{"a": 1}', 0o644)
    mod.change_json(private, add)
    mod.change_json(shared, add)
    check("settings", "a private file stays private, and any other keeps what it had",
          (mode(private), mode(shared)) == ("0o600", "0o644"), f"{mode(private)} {mode(shared)}")
    mod.change_json(here / "new.json", add)
    check("settings", "a file made for the first time is private", mode(here / "new.json") == "0o600",
          mode(here / "new.json"))

    busy, goes = made("busy.json", '{"a": 1}', 0o600), []

    def once(d):
        goes.append(1)
        if len(goes) == 1:
            busy.write_text('{"a": 2, "claude": "saved this"}')
        add(d)

    mod.change_json(busy, once)
    check("settings", "what Claude saves in the meantime is kept, with Moblee's change made to it",
          json.loads(busy.read_text()) == {"a": 2, "claude": "saved this", "added": True}, busy.read_text())

    def always(d):
        goes.append(1)
        busy.write_text(json.dumps({"turn": len(goes)}))
        add(d)

    said = ""
    try:
        mod.change_json(busy, always)
    except mod.ChangedMeanwhile as e:
        said = str(e)
    check("settings", "a file that never keeps still is left as Claude last saved it, with a plain sentence",
          "kept changing" in said and json.loads(busy.read_text()) == {"turn": len(goes)}, said or busy.read_text())
    check("settings", "and the button is called what the app calls it", "Put back" in said and "Put it back" not in said, said)

    # (0.18.4) What a file that cannot be used is told as: who does what, and which button.
    broken = made("broken.json", "{not settings", 0o600)
    said = ""
    try:
        mod.change_settings(broken, add)
    except SystemExit as e:
        said = str(e)
    check("settings", "a settings file that does not read is told in plain words, with who does it",
          "Ask your assistant" in said and "press Try again" in said and "left exactly as it is" in said
          and broken.read_text() == "{not settings", said)
    source = (PACK / "safety" / "install-safety.py").read_text(encoding="utf-8").split('"""', 2)[2]
    check("settings", "and no sentence of the safety step says to re-run anything", "re-run" not in source.lower(),
          [l.strip() for l in source.splitlines() if "re-run" in l.lower()][:3])

    opened, real_open = [], os.fdopen

    def look(fd, *more):
        opened.append(oct(os.fstat(fd).st_mode & 0o777))
        return real_open(fd, *more)

    os.fdopen = look
    try:
        mod.change_json(shared, lambda d: d.update(more=1))
    finally:
        os.fdopen = real_open
    check("settings", "the copy being written is private before a word is in it", opened == ["0o600"], str(opened))

    mod.CLAUDE_JSON = made("state.json", '{"numStartups": 1}', 0o600)
    kept = mod.backup

    def claude_saves_then(path, stamp):
        mod.CLAUDE_JSON.write_text('{"numStartups": 2}')
        return kept(path, stamp)

    mod.backup = claude_saves_then
    with contextlib.redirect_stdout(io.StringIO()):
        mod.mark_trusted(ROOT / "a wiki", "settings", False)
    state = json.loads(mod.CLAUDE_JSON.read_text())
    check("settings", "Claude's own state file is marked without losing what Claude saved meanwhile, and stays private",
          state.get("numStartups") == 2 and state["projects"][str(ROOT / "a wiki")]["hasTrustDialogAccepted"] is True
          and mode(mod.CLAUDE_JSON) == "0o600", f"{state} {mode(mod.CLAUDE_JSON)}")
    check("settings", "no half-made copy is left behind", not list(here.rglob("*tmp*")), str(list(here.rglob("*tmp*"))))


OLD_SENTENCE = ("Say so, and offer the ways round it: say exactly what is to be done, naming what is read and where "
                "it is written; press Check my wiki in the Moblee app; or move the mode switch beside the box where "
                "they type to Accept edits or Manual. Never argue with the check.")


def wording():
    template = TEMPLATE.read_text(encoding="utf-8")
    check("words", "the rules file no longer advises changing the mode switch", "move the mode switch" not in template)
    check("words", "and says never to", "Never advise changing the mode switch" in template)
    for rel in ("docs/13-when-claude-asks.md", "skills/companion/field-guide.md"):
        text = (PACK / rel).read_text(encoding="utf-8")
        check("words", f"{rel} no longer advises moving the switch past a refusal",
              "Move the switch to Accept edits or Manual" not in text
              and "moves the mode switch to Manual or Accept edits" not in text)
    for rel in ("docs/09-safety.md", "docs/13-when-claude-asks.md", "docs/12-building-things.md",
                "docs/03-first-conversation.md", "skills/companion/field-guide.md"):
        text = (PACK / rel).read_text(encoding="utf-8")
        check("words", f"{rel} no longer says a build's tools are allowed in advance",
              "said yes in advance to the tools a build" not in text and "the tools a build needs, as" not in text)
    for rel in ("docs/09-safety.md", "docs/13-when-claude-asks.md"):
        text = (PACK / rel).read_text(encoding="utf-8")
        check("words", f"{rel} calls the guard a seatbelt against accidents", "seatbelt" in text and "accidents" in text)
    for rel in ("docs/03-first-conversation.md", "docs/09-safety.md", "docs/12-building-things.md",
                "docs/13-when-claude-asks.md", "skills/companion/field-guide.md"):
        text = (PACK / rel).read_text(encoding="utf-8")
        check("words", f"{rel} says Moblee marks the folder as the owner's own, and the button if Claude asks",
              "your own" in text and "Yes, I trust this folder" in text)

    patch = load(PATCHER, "patch_claude_md_perm")
    known = json.loads(KNOWN.read_text(encoding="utf-8"))["headings"]
    old = template.replace(template[template.index("Say so, and say what"):template.index("never argue with the check.")
                                    + len("never argue with the check.")], OLD_SENTENCE)
    check("words", "the 0.16.1 wording is rebuilt for the test", OLD_SENTENCE in old and old != template)

    def tools_digest(text):
        for name, body in patch.split_sections(text)[1]:
            if patch.heading_key(name) == "tools":
                return patch.digest_body(body)
        return None
    check("words", "the 0.16.1 Tools section is recorded as one Moblee shipped", tools_digest(old) in known["Tools"])
    check("words", "and so is the new one, for the update after this", tools_digest(template) in known["Tools"])

    v = ROOT / "patch-vault"
    (v / "wiki" / "Wiki Operations").mkdir(parents=True)
    (v / "wiki" / "Index.md").write_text("# Index\n")
    for page in patch.REFERENCE_PAGES:
        (v / "wiki" / "Wiki Operations" / f"{page}.md").write_text("x\n")
    (v / "CLAUDE.md").write_text(old)
    oldargv = sys.argv
    sys.argv = ["patch-claude-md.py", "--vault", str(v), "--assistant", "claude"]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            patch.main()
    finally:
        sys.argv = oldargv
    out = (v / "CLAUDE.md").read_text()
    check("words", "an owner's 0.16.1 rules file is brought to the new wording on update",
          "move the mode switch" not in out and "Never advise changing the mode switch" in out)


def main():
    rules_file()
    scripts_covered()
    new_scripts()
    hub_calls()
    backup_unit()
    trust_unit()
    settings_unit()
    merge()
    wording()
    width = max(len(g) for _, g, _ in rows)
    for status, group, label in rows:
        print(f"{status:4}  {group:<{width}}  {label}")
    print(f"\n{len(rows) - failures} passed, {failures} failed. Practice folders: {ROOT}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
