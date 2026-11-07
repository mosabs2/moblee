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
check("run", "a run is given the dashboard's own settings file",
      cmd[cmd.index("--settings") + 1] == str(SERVER.parent / "run-settings.json"), repr(cmd))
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
      json.loads(fallback) == {"permissions": {"allow": ["Read(./**)"]}} and fallback2 == fallback, fallback)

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

width = max(len(g) for _, g, _ in rows)
for status, group, label in rows:
    print(f"{status:4}  {group:{width}}  {label}")
print(f"\n{len(rows) - failures} of {len(rows)} passed. Practice wiki: {ROOT}")
sys.exit(1 if failures else 0)
