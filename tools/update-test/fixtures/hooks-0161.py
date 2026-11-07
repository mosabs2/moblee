#!/usr/bin/env python3
"""Write Claude's settings file as Moblee 0.16.1 left it for one wiki: the
delete guard, the end-of-reply save and the first-week tour, the last two
running the wiki's own copies from its scripts/ folder, plus a save entered for
another wiki, which an update must leave exactly as it is.

    python3 hooks-0161.py <settings file> <wiki> <another wiki>

The paths are written the way 0.16.1 wrote them: the real path of the wiki,
quoted as a shell needs it.
"""
import json
import os
import shlex
import sys

settings, vault, other = sys.argv[1], os.path.realpath(sys.argv[2]), sys.argv[3]


def old(folder, name):
    return "python3 " + shlex.quote(os.path.join(folder, "scripts", name))


data = {"hooks": {
    "PreToolUse": [{"matcher": "Bash", "hooks": [
        {"type": "command", "command": 'python3 "$HOME/.claude/hooks/bash-guard.py"'}]}],
    "Stop": [{"hooks": [{"type": "command", "command": old(vault, "turn-end-commit.py")}]},
             {"hooks": [{"type": "command", "command": old(other, "turn-end-commit.py")}]}],
    "SessionStart": [{"hooks": [{"type": "command", "timeout": 10,
                                 "command": old(vault, "first-days.py")}]}],
}}
os.makedirs(os.path.dirname(settings), exist_ok=True)
with open(settings, "w", encoding="utf-8") as fh:
    json.dump(data, fh, indent=2)
    fh.write("\n")
