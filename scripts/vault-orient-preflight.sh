#!/usr/bin/env bash
# vault-orient-preflight.sh — vault-health probe run before a session-start
# orientation. Purpose: detect stale-vault conditions (Obsidian not running,
# unusually old working files, uncommitted work) before an orientation
# returns misleading state.
#
# Invoke with `bash scripts/vault-orient-preflight.sh` — do not rely on the
# executable bit, which some sync tools drop.
#
# Vault detection, in order of precedence:
#   1. the MOBLEE_VAULT environment variable (absolute path to the vault);
#   2. ~/.config/moblee/vault-path (single line, absolute path — the Moblee
#      installer writes it);
#   3. walking up from the current working directory looking for a folder
#      containing wiki/Index.md.

set -uo pipefail

# --- Vault detection ---
VAULT_ROOT=""
if [ -n "${MOBLEE_VAULT:-}" ]; then
  if [ -f "${MOBLEE_VAULT}/wiki/Index.md" ]; then
    VAULT_ROOT="$MOBLEE_VAULT"
  else
    echo "[ERROR] MOBLEE_VAULT is set to '$MOBLEE_VAULT', but that folder does not contain wiki/Index.md."
    echo "        A vault is a folder containing wiki/Index.md. Fix or unset MOBLEE_VAULT."
    exit 1
  fi
fi

CONFIG_FILE="$HOME/.config/moblee/vault-path"
if [ -z "$VAULT_ROOT" ] && [ -f "$CONFIG_FILE" ]; then
  candidate=""
  IFS= read -r candidate < "$CONFIG_FILE" || true
  if [ -n "$candidate" ] && [ -f "$candidate/wiki/Index.md" ]; then
    VAULT_ROOT="$candidate"
  elif [ -n "$candidate" ]; then
    echo "[NOTE] $CONFIG_FILE points at '$candidate', which is not a vault (no wiki/Index.md there); searching upward from the current directory instead."
  fi
fi

if [ -z "$VAULT_ROOT" ]; then
  dir="$PWD"
  while [ "$dir" != "/" ]; do
    if [ -f "$dir/wiki/Index.md" ]; then
      VAULT_ROOT="$dir"
      break
    fi
    dir="${dir%/*}"
    [ -z "$dir" ] && dir="/"
  done
fi

if [ -z "$VAULT_ROOT" ]; then
  echo "[ERROR] Could not find your wiki vault."
  echo "        Tried, in order: the MOBLEE_VAULT environment variable (not set),"
  echo "        the path recorded in $CONFIG_FILE (missing or invalid),"
  echo "        and walking up from $PWD looking for a folder containing wiki/Index.md."
  echo "        Fix: run this from inside your vault, set MOBLEE_VAULT to the vault's"
  echo "        absolute path, or re-run the Moblee installer so it records the path."
  exit 1
fi

WIKI_DIR="$VAULT_ROOT/wiki"
LOG_FILE="$WIKI_DIR/log.md"
CONTEXT_FILE="$WIKI_DIR/_context.md"

now=$(date "+%Y-%m-%d %H:%M:%S %Z")
now_epoch=$(date +%s)

echo "=== Vault Orient Preflight — $now ==="
echo ""

# --- A. Obsidian process health (a paused Obsidian means any sync service it
# runs is paused too, and edits made in it since the last save may be pending) ---
if pgrep -x "Obsidian" >/dev/null 2>&1; then
  echo "[OK] Obsidian process running"
else
  echo "[INFO] Obsidian process NOT running — fine if you work through your assistant only; if you use Obsidian Sync or edit in Obsidian, restart it before trusting current state."
fi

# --- B. File freshness for the two orientation-critical files ---
check_freshness() {
  local f="$1"
  local fname
  fname=$(basename "$f")
  if [[ -f "$f" ]]; then
    local mt age_h
    mt=$(stat -f "%m" "$f" 2>/dev/null || stat -c "%Y" "$f")
    age_h=$(( (now_epoch - mt) / 3600 ))
    if (( age_h > 24 )); then
      echo "[INFO] $fname is ${age_h}h old — no working session has touched it in over a day; treat its state as possibly behind recent conversation."
    else
      echo "[OK] $fname is ${age_h}h old"
    fi
  else
    echo "[ERROR] $f not found"
  fi
}
check_freshness "$LOG_FILE"
check_freshness "$CONTEXT_FILE"

# --- C. Git state ---
if git -C "$VAULT_ROOT" rev-parse --git-dir >/dev/null 2>&1; then
  last_commit=$(git -C "$VAULT_ROOT" log -1 --format='%ci %h %s' 2>/dev/null || echo "no commits yet")
  [ -z "$last_commit" ] && last_commit="no commits yet"
  echo "[OK] Last commit: $last_commit"
  dirty=$(git -C "$VAULT_ROOT" status --short 2>/dev/null | wc -l | tr -d ' ')
  if (( dirty > 0 )); then
    echo "[INFO] $dirty uncommitted change(s) in working tree — content awaiting a commit at the next natural close of work"
  else
    echo "[OK] Working tree clean"
  fi
else
  echo "[INFO] Not a git repository — skipping commit check (version history is recommended; run 'git init' in the vault to enable it)"
fi

# --- D. Vault identity ---
echo ""
echo "[INFO] Vault root: $VAULT_ROOT"

# --- D2. A newer Moblee (0.18.4) ---------------------------------------------
# The Moblee app says when a newer version is out, but only when it is opened.
# This asks the same public list of releases the same way (app/Sources/Moblee/
# NewerRelease.swift): it sends nothing about the owner, waits five seconds at
# most, and says nothing when it is offline or the answer is odd in any way.
# Only a plain version number (digits and dots) is taken from the answer. The
# line shows at most once in seven days, and never for a version the owner
# chose to skip (Skip this version, in the app's Settings; its Not now only
# hides the app's own line until the app is next opened). Once the app or this
# has had an answer today, nobody asks again that day. A practice run (MOBLEE_PRACTICE=1, or a home
# folder that is not this account's own) asks only the address a test names in
# MOBLEE_PRACTICE_RELEASE, and a real run ignores that.
command -v python3 >/dev/null 2>&1 && python3 -I - "$VAULT_ROOT" 2>/dev/null <<'PY'
import datetime, json, os, pwd, re, subprocess, sys
from pathlib import Path

URL = "https://api.github.com/repos/mosabs2/moblee/releases/latest"
config = Path(os.path.expanduser("~")) / ".config" / "moblee"
today = datetime.date.today()


def plain(text):
    """A plain version as numbers, or None: two to four parts of digits."""
    text = text.strip()
    if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4}){1,3}", text):
        return None
    n = [int(p) for p in text.split(".")]
    return tuple(n + [0] * (4 - len(n)))


def read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read(200).strip()
    except (OSError, ValueError):
        return ""


def days_since(text):
    try:
        return (today - datetime.date(*map(int, text.split("-")))).days
    except (TypeError, ValueError):
        return None


url = URL
own = pwd.getpwuid(os.getuid()).pw_dir
if os.environ.get("MOBLEE_PRACTICE") == "1" or not os.path.samefile(own, os.path.expanduser("~")):
    url = os.environ.get("MOBLEE_PRACTICE_RELEASE", "")
have = plain(read(Path(sys.argv[1]) / "VERSION"))
said = config / "state" / "newer-release-said"
ago = days_since(read(said))
if not url or have is None or (ago is not None and 0 <= ago < 7):
    sys.exit(0)

note = config / "latest-release"          # the app's own note: "2026-09-24 0.9.3"
parts = read(note).split()
if len(parts) == 2 and days_since(parts[0]) == 0 and plain(parts[1]):
    latest = parts[1]
else:
    r = subprocess.run(["/usr/bin/curl", "-q", "-sf", "--max-time", "5", "--max-filesize", "2000000",
                        "-A", "Moblee", "-H", "Accept: application/vnd.github+json",
                        "-H", "Accept-Language: en", url],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=8)
    if r.returncode != 0:
        sys.exit(0)
    answer = json.loads(r.stdout.decode("utf-8"))
    latest = re.sub("^v", "", answer["tag_name"])
    names = [a.get("name") for a in answer.get("assets", [])]
    if (answer.get("draft") or answer.get("prerelease") or not plain(latest) or latest != latest.strip()
            or f"Moblee-{latest}.zip" not in names or "appcast.xml" not in names):
        sys.exit(0)
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(f"{today} {latest}\n", encoding="utf-8")

passed_over = plain(read(config / "release-set-aside"))
if plain(latest) <= have or (passed_over and plain(latest) <= passed_over):
    sys.exit(0)
said.parent.mkdir(parents=True, exist_ok=True)
said.write_text(f"{today}\n", encoding="utf-8")   # first: a line that cannot be noted is not said
print(f"[INFO] Moblee {latest} is out, and this wiki has {read(Path(sys.argv[1]) / 'VERSION')}. "
      "Tell the owner in one line of the sitrep: to get it, open the Moblee app and press the update it offers: "
      "Update Moblee, or Update my wiki.")
PY

# --- E. The owner's own checks (v0.9.1) -------------------------------------
# This file is the pack's, and an update replaces it whole. Anything an owner
# added here was therefore lost at the next update, quietly: one owner's own
# freshness check disappeared at v0.5.0 and was not missed for five days.
# scripts/orient-extras.sh is the owner's, the updater never touches it, and
# whatever it prints appears here. Add checks there, not in this file.
if [ -f "$VAULT_ROOT/scripts/orient-extras.sh" ]; then
  echo ""
  echo "--- Your own checks ---"
  # Run it in a subshell so a mistake in it cannot stop the preflight, and give
  # it the vault root it will almost certainly want.
  ( VAULT_ROOT="$VAULT_ROOT" sh "$VAULT_ROOT/scripts/orient-extras.sh" ) \
    || echo "[WARN] scripts/orient-extras.sh exited with an error — the rest of the preflight is unaffected"
fi

echo ""
echo "=== Preflight complete ==="
