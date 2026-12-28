#!/usr/bin/env python3
"""Test suite for the dashboard's reading of _context.md items (0.16.1).

The dashboard's Active threads, Open decisions and Watch list cards read the
items under those headings in wiki/_context.md. Owners' wikis write an item
either as a dashed line (`- **Title.** ...`) or as its own bold paragraph
(`**Title.** ...`); before 0.16.1 only the dashed form was read, and a wiki
written the other way showed empty cards. These cases build a practice wiki
whose _context.md uses every shape, load dashboard/server.py against it, and
check what build_state() reports: both shapes read, mixed in one section,
struck-out items and plain lines left out, a wikilink and a closing colon
cleaned from a title, and a later section never read.

(0.17.0) It also checks what the run button may do: the command it builds,
its own short list of tools in dashboard/run-settings.json, the read-only
fallback, and the log and count of every tool call, through a stand-in
claude so nothing reaches the network.

The server is imported, never started. Usage:  python3 tools/test-dashboard-items.py
Prints a pass/fail table and exits non-zero on any failure. Nothing is
deleted: the practice wiki is left in the temp area, its path printed.
"""
import importlib.util
import os
import pathlib
import sys
import tempfile

PACK = pathlib.Path(__file__).resolve().parent.parent
SERVER = PACK / "dashboard" / "server.py"
ROOT = pathlib.Path(tempfile.mkdtemp(prefix="dashboard-items-test-"))

rows, failures = [], 0


def check(group, label, ok, detail=""):
    global failures
    rows.append(("ok" if ok else "FAIL", group, label + ("" if ok or not detail else f" ({detail})")))
    if not ok:
        failures += 1


CONTEXT = """# Context

Last refreshed: 29 October 2026 23:58

## Active threads

(Each thread named in bold, as its own paragraph.)

**Garden plan.** Beds measured, seeds ordered.

**The [[Kitchen]] refit:** quotes in from two firms.

~~**Old thread.**~~ Closed.

- **A dashed thread.** Written as a list.
  **Note:** a wrapped line inside the dashed item, not an item of its own.
- ~~**A struck dashed thread.**~~ Closed.
- **~~Struck inside the bold~~** closed too.

```
**Code sample.** Inside a code block, never an item.
```

## Open decisions

**Which school for the autumn.** Two visits left.

## Watch list

- **Train strike dates.** Watch the union's notice.

## Recent significant additions

**Not a thread.** This section is not read.
"""

wiki = ROOT / "wiki"
wiki.mkdir(parents=True)
(wiki / "Index.md").write_text("# Index\n", encoding="utf-8")
(wiki / "_context.md").write_text(CONTEXT, encoding="utf-8")
os.environ["MOBLEE_VAULT"] = str(ROOT)

spec = importlib.util.spec_from_file_location("moblee_dashboard_test", SERVER)
dash = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dash)
state = dash.build_state()


def titles(key):
    return [i["title"] for i in state[key]]


check("threads", "bold paragraphs and dashed lines both read, in order",
      titles("active") == ["Garden plan", "The Kitchen refit", "A dashed thread"], repr(titles("active")))
check("threads", "struck-out items left out, either shape",
      not any("Old" in t or "struck" in t for t in titles("active")), repr(titles("active")))
check("threads", "a plain line in brackets is not an item",
      not any(t.startswith("(") for t in titles("active")), repr(titles("active")))
check("decisions", "a decision written as a bold paragraph",
      titles("decisions") == ["Which school for the autumn"], repr(titles("decisions")))
check("watch", "a dashed watch item, as before",
      titles("watch") == ["Train strike dates"], repr(titles("watch")))
check("sections", "a bold paragraph in another section is never read",
      "Not a thread" not in titles("active") + titles("decisions") + titles("watch"))
check("titles", "a wikilink and a closing colon are cleaned from a title",
      "The Kitchen refit" in titles("active"), repr(titles("active")))
check("threads", "an indented bold line inside an item is not an item",
      "Note" not in titles("active"), repr(titles("active")))
check("threads", "a bold line inside a code block is not an item",
      "Code sample" not in titles("active"), repr(titles("active")))

# A _context.md saved in another encoding (Latin-1 here) must not stop the
# dashboard: before 0.16.1 it raised UnicodeDecodeError and no card loaded.
latin = ROOT / "latin1.md"
latin.write_bytes(b"## Active threads\n\n**Caf\xe9 plan.** Saved in Latin-1.\n")
try:
    read_ok = "plan" in dash.read_file(str(latin))
except UnicodeDecodeError:
    read_ok = False
check("encoding", "a file in another encoding is read, not a crash", read_ok)

# --- (0.17.0) What a dashboard run may do, and the record of what it did -----
# The run button used to start `claude -p` with the wiki's whole allow list
# and showed nothing of the tools it used. These cases check the command it
# now builds, its own short list of tools, the fallback when that list is
# missing, and the log and count of every tool call, through a stand-in
# claude so nothing reaches the network.
import io
import json
import stat

cmd = dash.run_command("hello", "abc-123")
check("run", "a run leaves the wiki's local settings out",
      cmd[cmd.index("--setting-sources") + 1] == "user,project", repr(cmd))
check("run", "a run refuses what its list does not name, without asking",
      cmd[cmd.index("--permission-mode") + 1] == "dontAsk", repr(cmd))
# (after 0.17.0) the settings are given as text: the list in run-settings.json
# and the hook that checks every step against the wiki's walls
given = json.loads(cmd[cmd.index("--settings") + 1])
check("run", "a run is given the dashboard's own list of tools",
      given["permissions"] == json.loads((SERVER.parent / "run-settings.json").read_text())["permissions"],
      repr(given)[:300])
hook = given.get("hooks", {}).get("PreToolUse", [{}])[0]
check("run", "and every step goes through the fence's guard beside the server first",
      str(SERVER.parent / "fence-guard.py") in hook.get("hooks", [{}])[0].get("command", ""), repr(hook))
# (after 0.17.1) every step of every tool, not only the shell and the file
# tools: 0.17.1's matcher named those and let another way to run a command by
check("run", "(after 0.17.1) the guard is installed for every tool, not a list of names",
      hook.get("matcher") == "*", repr(hook))
tools_given = cmd[cmd.index("--tools") + 1].split(",") if "--tools" in cmd else []
check("run", "(after 0.17.1) an ask is given only the tools it needs, and none that runs a command another way",
      sorted(tools_given) == sorted(["Bash", "Read", "Edit", "Write", "Glob", "Grep", "Skill"]), repr(tools_given))
check("run", "(after 0.17.1) and no skill may run a command as it loads",
      given.get("disableSkillShellExecution") is True, repr(given)[:200])
denied = given["permissions"].get("deny", [])
check("run", "(after 0.17.1) the deny list names the tools that run a command, start a helper, schedule or send",
      all(t in denied for t in ("Monitor", "Agent", "Task", "Workflow", "CronCreate", "RemoteTrigger",
                                "PushNotification", "SendMessage", "EnterWorktree", "WebFetch", "WebSearch")),
      repr(denied))
check("run", "(after 0.17.1) an ask has none of the owner's own connections to other apps",
      "--strict-mcp-config" in cmd and "--strict-mcp-config" in dash.run_command("hi"), repr(cmd))
# (after 0.17.1) a hook that ends any way but exit 2 lets the step through:
# the command, run exactly as written through a shell, must refuse when the
# guard is damaged or the Python it names is missing
import shutil
import subprocess
hook_dir = ROOT / "hook check"
hook_dir.mkdir()
(ROOT / ".git").mkdir(exist_ok=True)
damaged = hook_dir / "fence-guard.py"
damaged.write_text("this is not Python (\n", encoding="utf-8")
kept_guard_path = dash.RUN_GUARD
step = json.dumps({"tool_name": "Bash", "tool_input": {"command": "pwd"}, "cwd": str(ROOT)})


def hook_exit(command):
    env = dict(os.environ, MOBLEE_FENCE_VAULT=str(ROOT))
    return subprocess.run(["/bin/sh", "-c", command], input=step, capture_output=True, text=True,
                          env=env, cwd=str(ROOT), timeout=30).returncode


def hook_line():
    return json.loads(dash.run_settings_arg())["hooks"]["PreToolUse"][0]["hooks"][0]["command"]


healthy = hook_line()
dash.RUN_GUARD = str(damaged)
broken_line = hook_line()
dash.RUN_GUARD = kept_guard_path
check("run", "(after 0.17.1) the hook command lets an ordinary step through", hook_exit(healthy) == 0, healthy)
check("run", "(after 0.17.1) and refuses every step when the guard is damaged", hook_exit(broken_line) == 2,
      broken_line)
check("run", "(after 0.17.1) and when its Python is missing",
      hook_exit(healthy.replace("/usr/bin/python3", str(ROOT / "no-python" / "python3"), 1)) == 2, healthy)
check("run", "a follow-up resumes its conversation",
      cmd[cmd.index("--resume") + 1] == "abc-123" and "--resume" not in dash.run_command("hi"))

rs = json.loads((SERVER.parent / "run-settings.json").read_text(encoding="utf-8"))
allow, deny = rs["permissions"]["allow"], rs["permissions"]["deny"]
check("run settings", "nothing in the list is a bare tool that reaches past the wiki",
      not any(r in ("Bash", "Edit", "Write", "Read", "WebFetch", "WebSearch") or r.startswith("mcp__")
              or r.startswith("Bash(*") for r in allow), repr(allow))
check("run settings", "no command in the list fetches, installs or runs code",
      not any(any(w in r for w in ("curl", "wget", "npm", "npx", "pip", "bash", "sh:", "node", "osascript",
                                   "security", "gh ", "python3:", "open:", "git push"))
              for r in allow if r.startswith("Bash(")), repr(allow))
check("run settings", "file changes are kept inside the wiki",
      "Edit(./**)" in allow and not any(r.startswith(("Edit(/", "Edit(~")) for r in allow), repr(allow))
check("run settings", "a run cannot change its own list, its log, the wiki's settings or its scripts",
      all(r in deny for r in ("Edit(dashboard/run-settings.json)", "Edit(outputs/dashboard-runs.log)",
                              "Edit(.claude/**)", "Edit(scripts/**)", "Edit(**/*.py)", "Edit(.git/**)")), repr(deny))

kept_file = dash.RUN_SETTINGS_FILE
dash.RUN_SETTINGS_FILE = str(ROOT / "no-such-run-settings.json")
fallback = dash.run_settings_arg()
broken = ROOT / "broken-run-settings.json"
broken.write_text("{ not json", encoding="utf-8")
dash.RUN_SETTINGS_FILE = str(broken)
fallback2 = dash.run_settings_arg()
dash.RUN_SETTINGS_FILE = kept_file
check("run settings", "a missing or damaged list leaves a run able only to read",
      json.loads(fallback)["permissions"] == {"allow": ["Read(./**)"]} and fallback2 == fallback, fallback)
kept_guard = dash.RUN_GUARD
dash.RUN_GUARD = str(ROOT / "no-such-guard.py")
no_guard = dash.run_settings_arg()
no_guard_cmd = dash.run_command("hi")
dash.RUN_GUARD = kept_guard
check("run settings", "(after 0.17.1) and is given Read and no other tool",
      "--tools" in no_guard_cmd and no_guard_cmd[no_guard_cmd.index("--tools") + 1] == "Read", repr(no_guard_cmd))
check("run settings", "(after 0.17.0) with no guard beside the server, a run may only read",
      json.loads(no_guard) == {"permissions": {"allow": ["Read(./**)"]}}, no_guard)
env = dash.run_env({"PATH": "/usr/bin", "TERM": "xterm", "CLAUDE_CODE_ENTRYPOINT": "claude-desktop",
                    "__CFBundleIdentifier": "com.anthropic.claudefordesktop", "CLAUDECODE": "1"})
check("run env", "(after 0.17.0) the child is told which wiki it is in and keeps its shell there",
      env.get("MOBLEE_FENCE_VAULT") == dash.VAULT and env.get("MOBLEE_VAULT") == dash.VAULT
      and env.get("CLAUDE_BASH_MAINTAIN_PROJECT_WORKING_DIR") == "1"
      and env.get("MOBLEE_FENCE_READ", "").endswith("/.claude/skills"), repr(env))
check("run env", "and gets none of the desktop app's markers or the terminal",
      not any(k in env for k in ("TERM", "CLAUDE_CODE_ENTRYPOINT", "__CFBundleIdentifier", "CLAUDECODE")), repr(env))
check("run settings", "(after 0.17.0) the guard beside the server is the build skill's own, word for word",
      (SERVER.parent / "fence-guard.py").read_bytes()
      == (PACK / "skills" / "build" / "parts" / "fence-guard.py").read_bytes())

# (after 0.17.1) nothing the dashboard shows loads from elsewhere by itself:
# every response carries a policy that allows this dashboard's own address
# only, and the page takes remote addresses out of what it renders
csp = getattr(dash, "CSP", "")
directives = dict((d.strip().split(" ", 1) + [""])[:2] for d in csp.split(";") if d.strip())
check("no remote loads", "(after 0.17.1) every response carries a policy that loads from the dashboard only",
      "Content-Security-Policy" in (SERVER.read_text(encoding="utf-8").split("def end_headers", 1)[-1][:300])
      and '"X-DNS-Prefetch-Control", "off"' in (SERVER.read_text(encoding="utf-8").split("def end_headers", 1)[-1][:300])
      and directives.get("default-src") == "'self'"
      and all("http" not in directives.get(k, "x") and "*" not in directives.get(k, "x")
              for k in ("img-src", "media-src", "font-src", "connect-src", "style-src", "script-src"))
      and directives.get("frame-src") == "'none'" and directives.get("form-action") == "'self'", csp)
page = (SERVER.parent / "dashboard.html").read_text(encoding="utf-8")
check("no remote loads", "(after 0.17.1) the page loads nothing from the web and strips remote addresses it renders",
      "fonts.googleapis" not in page and "addHook('afterSanitizeAttributes'" in page
      and "DOMPurify.sanitize(html,PURIFY)" in page, "")

event = {"type": "assistant", "message": {"content": [
    {"type": "text", "text": "Looking."},
    {"type": "tool_use", "name": "Bash", "input": {"command": "git status\ngit log -1", "description": "x"}},
    {"type": "tool_use", "name": "Edit", "input": {"file_path": "/w/wiki/A.md", "old_string": "a", "new_string": "b"}},
    {"type": "tool_use", "name": "Grep", "input": {"pattern": "garden\tplan"}}]}}
check("run log", "each tool call is read with the first line of its input",
      dash.tool_calls(event) == [("Bash", "git status"), ("Edit", "/w/wiki/A.md"), ("Grep", "garden plan")],
      repr(dash.tool_calls(event)))
final = {"type": "result", "permission_denials": [
    {"tool_name": "Bash", "tool_input": {"command": "curl -s https://example.com"}}]}
check("run log", "a refused call is read from the run's last event",
      dash.refused_calls(final) == [("Bash", "curl -s https://example.com")] and dash.tool_calls(final) == [])
check("run log", "the count under a reply names the tools and the refusals",
      dash.tools_summary([("Read", "a"), ("Read", "b"), ("Edit", "c")], [("Bash", "d")])
      == "3 tools used (Read 2, Edit 1). 1 refused. Each one is listed in outputs/dashboard-runs.log."
      and dash.tools_summary([], []) == "No tools used.",
      dash.tools_summary([("Read", "a"), ("Read", "b"), ("Edit", "c")], [("Bash", "d")]))

# A whole run through the handler, with a stand-in claude on the PATH that
# records how it was started and answers in stream-json.
fakebin = ROOT / "fakebin"
fakebin.mkdir()
args_file = ROOT / "claude-args.json"
lines = [
    {"type": "system", "subtype": "init", "session_id": "sess-1"},
    {"type": "assistant", "session_id": "sess-1", "message": {"content": [
        {"type": "text", "text": "The answer."},
        {"type": "tool_use", "name": "Read", "input": {"file_path": "wiki/Index.md"}}]}},
    {"type": "assistant", "session_id": "sess-1", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": "git add ."}}]}},
    {"type": "result", "session_id": "sess-1", "permission_denials": [
        {"tool_name": "WebFetch", "tool_input": {"url": "https://example.com/x"}}]},
]
fake = fakebin / "claude"
fake.write_text("#!/usr/bin/python3\nimport json, sys\n"
                f"with open({str(args_file)!r}, 'a') as fh:\n"
                "    json.dump(sys.argv[1:], fh)\n"
                f"for line in {json.dumps([json.dumps(x) for x in lines])}:\n"
                "    print(line, flush=True)\n", encoding="utf-8")
fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
os.environ["PATH"] = str(fakebin) + os.pathsep + os.environ.get("PATH", "")
# (0.18.4) a pretend home, so the Claude app on the Mac running this is never found
REAL_HOME = os.environ.get("HOME", "")
os.environ["HOME"] = str(ROOT / "home")
(ROOT / "home").mkdir()
os.environ.pop("MOBLEE_ENGINE", None)

h = dash.Handler.__new__(dash.Handler)
h.wfile = io.BytesIO()
h.request_version, h.requestline, h.command = "HTTP/1.1", "POST /api/run HTTP/1.1", "POST"
h.client_address = ("127.0.0.1", 0)
h._stream_run("What is in the index?")
body = h.wfile.getvalue().decode("utf-8", "replace")
started = json.loads(args_file.read_text()) if args_file.exists() else []
check("run", "the run starts with its own list, local settings left out, and dontAsk",
      "--settings" in started and "dontAsk" in started and "user,project" in started, repr(started))
check("run", "the reply streams, with the count of tools under it",
      "The answer." in body and "2 tools used (Read 1, Bash 1). 1 refused." in body, body[-300:])
run_log = ROOT / "outputs" / "dashboard-runs.log"
log_rows = [ln.split("\t") for ln in run_log.read_text(encoding="utf-8").splitlines()] if run_log.exists() else []
check("run log", "every tool call is in outputs/dashboard-runs.log with time, tool and input",
      [r[1:] for r in log_rows] == [["Read", "wiki/Index.md"], ["Bash", "git add ."],
                                    ["refused WebFetch", "https://example.com/x"]]
      and all(len(r[0]) == 19 for r in log_rows), repr(log_rows))
audit_dir = ROOT / "outputs" / "dashboard-audit"
audit = "".join(p.read_text(encoding="utf-8") for p in audit_dir.glob("*.md")) if audit_dir.is_dir() else ""
check("run log", "the day's audit names the tools too",
      "- Tools: 2 tools used (Read 1, Bash 1). 1 refused." in audit, audit[-300:])

# --- (0.18.4) Ask, when the Moblee app started the server ---------------------
# The app hands the server the Mac's own four folders as its PATH, so a bare
# `claude` was never found and the reply blamed an automatic update. The server
# runs here as the app runs it, in a pretend home, and each case asks it over
# the network the way the page does.
import http.client
import socket
import time

APP_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
STAND_IN = ("#!/bin/sh\n"
            "echo '{\"type\": \"system\", \"session_id\": \"s\"}'\n"
            "echo '{\"type\": \"assistant\", \"session_id\": \"s\", \"message\": "
            "{\"content\": [{\"type\": \"text\", \"text\": \"Answered by %s.\"}]}}'\n")


def stand_in(path, name, text=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(STAND_IN % name if text is None else text, encoding="utf-8")
    path.chmod(0o755)


def in_app(home, version):
    return (home / "Library" / "Application Support" / "Claude" / "claude-code" / version / "b1"
            / "claude.app" / "Contents" / "MacOS" / "claude")


def ask_as_the_app(home):
    """What the page is sent for one ask, from a server started as the app starts it."""
    home.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    env = {"HOME": str(home), "PATH": APP_PATH, "LANG": "en_GB.UTF-8",
           "MOBLEE_VAULT": str(ROOT), "MOBLEE_DASH_PORT": str(port)}
    srv = subprocess.Popen(["/usr/bin/python3", str(SERVER)], env=env, cwd=str(ROOT),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 1).close()
                break
            except OSError:
                time.sleep(0.1)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        try:
            c.request("POST", "/api/run", body=json.dumps({"prompt": "hello"}),
                      headers={"Content-Type": "application/json", "X-Requested-By": "dashboard"})
            return c.getresponse().read().decode("utf-8", "replace")
        except http.client.HTTPException as e:
            return f"the browser could not read the reply: {e!r}"
    finally:
        srv.terminate()
        srv.wait(10)


h1 = ROOT / "home-app"
stand_in(in_app(h1, "2.1.9"), "the older one")
stand_in(in_app(h1, "2.1.10"), "the newer one")
stand_in(h1 / ".local" / "bin" / "claude", "the one of their own")
said = ask_as_the_app(h1)
check("ask", "(0.18.4) with the app's short PATH, the newest Claude inside the Claude app answers",
      "Answered by the newer one." in said, said)

h2 = ROOT / "home-local"
stand_in(h2 / ".local" / "bin" / "claude", "the one of their own")
said = ask_as_the_app(h2)
check("ask", "(0.18.4) and without the app, the one in ~/.local/bin", "Answered by the one of their own." in said, said)

h3 = ROOT / "home-half"
stand_in(in_app(h3, "2.1.10"), "", "\x00\x01half a file")
said = ask_as_the_app(h3)
check("ask", "(0.18.4) a Claude caught half updated is tried again, then said to be updating",
      "It may be updating itself" in said and "No Claude was found" not in said, said)
check("ask", "(0.18.4) and the line, which is kept in the wiki too, names no folder of theirs",
      "did not start" in said and str(h3) not in said and "claude.app" not in said, said)
check("ask", "(0.18.4) and it is shown as plain sentences, not as an error in brackets",
      "Claude is on this Mac but did not start" in said and "[error" not in said, said)

# A Claude in /opt/homebrew/bin or /usr/local/bin is outside any pretend home,
# so the case with none at all is asked in this process, with those looks
# answering no, and works the same on every Mac.
# Whether the Claude app is here is answered the same way, once each.
dash.find_engine = lambda: None
os.environ["PATH"] = APP_PATH
h.wfile = io.BytesIO()
dash.CLAUDE_APPS = (str(ROOT / "nowhere" / "Claude.app"),)
h._stream_run("hello")
said = h.wfile.getvalue().decode("utf-8", "replace")
check("ask", "(0.18.4) with no Claude app either, it says where to get it, not to open it",
      "No Claude was found on this Mac" in said and "claude.ai/download" in said
      and "Open the Claude app" not in said and "[error" not in said, said)
h.wfile = io.BytesIO()
(ROOT / "apps" / "Claude.app").mkdir(parents=True)
dash.CLAUDE_APPS = (str(ROOT / "apps" / "Claude.app"),)
h._stream_run("hello")
said = h.wfile.getvalue().decode("utf-8", "replace")
check("ask", "(0.18.4) with the Claude app here but never used for code, it says to open it",
      "Open the Claude app" in said and "claude.ai/download" not in said and "[error" not in said, said)
check("ask", "(0.18.4) with no Claude on the Mac the reply says so, and blames no update",
      "No Claude was found on this Mac" in said and "updat" not in said, said)
check("ask", "(0.18.4) and the reply's headers come before that line, so the browser can read it",
      said.startswith("HTTP/"), said[:120])

width = max(len(g) for _, g, _ in rows)
for status, group, label in rows:
    print(f"{status:4}  {group:{width}}  {label}")
print(f"\n{len(rows) - failures} of {len(rows)} passed. Practice wiki: {ROOT}")
sys.exit(1 if failures else 0)
