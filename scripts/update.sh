#!/usr/bin/env bash
# update.sh - Bring an existing Moblee vault up to this version of the pack.
#
# Run from the root of a freshly downloaded Moblee package:
#
#   bash scripts/update.sh                 # vault from ~/.config/moblee/vault-path
#   bash scripts/update.sh ~/Wiki/MyWiki   # or name the vault
#   bash scripts/update.sh --assistant both   # (v0.9) change which assistant the wiki is for
#
# The assistant (claude, chatgpt or both) is read from ~/.config/moblee/assistant;
# no file means claude. --assistant changes it, and the instruction file follows
# by renaming or linking only: CLAUDE.md is what Claude reads, AGENTS.md what
# ChatGPT reads, and for both AGENTS.md is a link to CLAUDE.md. For ChatGPT alone
# AGENTS.md is the real file and CLAUDE.md a link to it, so that an older copy
# of the Moblee app, which knows a wiki only by its CLAUDE.md, still does. For Claude the
# skills go to ~/.claude/skills/ and for ChatGPT to ~/.agents/skills/; where the
# steps below say CLAUDE.md they mean whichever of the two is the real file.
#
# What it does, in order. Nothing in the vault's own content (wiki/, raw/,
# Clippings/, Daily Notes/, the log) is touched, and nothing is deleted:
# every file that is replaced is first copied to ~/.config/moblee/backups/<stamp>/.
#
#   1. Checks the folder is a vault and reads its current version. (0.18.4) A
#      wiki on a newer Moblee than this one is left exactly as it is.
#   2. Replaces the vault tooling in scripts/ and dashboard/ with the new copies,
#      lays down Moblee's own code that runs on its own (the end-of-reply save,
#      the first-week tour, the git hooks and Claude's own additions) in
#      ~/Library/Application Support/Moblee/runtime/<version>/, outside the
#      wiki, and brings the band above the prompt up to date from there.
#   3. Points git at that folder's hooks (the commit gate), moving any old
#      .git/hooks/pre-commit aside so only one gate runs. (Until 0.16.1 it was
#      scripts/hooks/ in the wiki; that copy is left where it is, unused.)
#   4. Replaces the bundled skills in ~/.claude/skills/ (old copies kept).
#   5. Installs the safety layer: delete guard, hook registration, permission rules.
#   6. Adds the four reference pages the rules file links to, then brings
#      CLAUDE.md up to date: Moblee's own sections are replaced with the
#      current wording, or dropped where their content has moved to one of
#      those pages, and anything the owner has written is left exactly as it
#      is. The pages go first, because a section may only be dropped once the
#      page that carries it is there.
#   7. Adds wiki/Identity.md if the vault has none, the starting memories, and
#      (v0.7) the Habits and Tools page the companion's first conversation fills in.
#      (0.16.0) Adds the Mail Pass page if absent, writes the page of what the
#      wiki can do (What Your Wiki Can Do.md, generated), and gives the daily
#      note template the Plan's two extra parts where it has neither.
#   8. Offers the weekly health-check schedule (Mac).
#   9. Offers the optional learning path (refreshes it if already added).
#  10. Writes the new VERSION and commits the update in the vault.
#
# Safe to run twice: every step checks what is already there.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
NEW_VERSION="$(cat "$PACKAGE_ROOT/VERSION" 2>/dev/null || echo unknown)"
STAMP="$(date '+%Y%m%d-%H%M%S')"
BACKUP="$HOME/.config/moblee/backups/$STAMP"
# (v0.9.2) The closing banner names this folder as where everything replaced
# was kept, and three of the scripts this one runs were each minting a folder
# of their own, a second or two apart, so an owner who went looking for their
# previous rules file opened the folder they were told about and found it empty
# or absent. They now all write here, because they are told where here is.
export MOBLEE_BACKUP="$BACKUP"

# ----- progress lines for the Moblee app (--progress, anywhere on the line) ----
# (v0.9) and --assistant <value>, likewise anywhere on the line
PROGRESS=0
ARG_ASSISTANT=""; ASSISTANT_FLAG=0; TAKE_ASSISTANT=0
ARGS=()
for a in "$@"; do
  if [[ $TAKE_ASSISTANT -eq 1 ]]; then ARG_ASSISTANT="$a"; TAKE_ASSISTANT=0
  elif [[ "$a" == "--progress" ]]; then PROGRESS=1
  elif [[ "$a" == "--assistant" ]]; then ASSISTANT_FLAG=1; TAKE_ASSISTANT=1; ARG_ASSISTANT=""   # with no value after it, it is refused below
  elif [[ "$a" == --assistant=* ]]; then ASSISTANT_FLAG=1; ARG_ASSISTANT="${a#--assistant=}"
  else ARGS+=("$a"); fi
done
set -- ${ARGS[@]+"${ARGS[@]}"}
if [[ $ASSISTANT_FLAG -eq 1 ]]; then
  case "$ARG_ASSISTANT" in
    claude|chatgpt|both) ;;
    *)
      echo "The assistant must be one of: claude, chatgpt, both. \"$ARG_ASSISTANT\" is not one of them."
      echo "Nothing was changed."
      exit 2
      ;;
  esac
fi
USTEP=""; USTEP_N=0; USTEP_TOTAL=9
RECORDING=0   # (0.18.4) 1 while what each step changed is noted as it closes; see record_what_is_left
emit() {
  [[ $PROGRESS -eq 1 ]] || return 0
  printf '@@moblee {"step":"%s","state":"%s","n":%d,"of":%d}\n' "$1" "$2" "$USTEP_N" "$USTEP_TOTAL"
}
emit_trust() {
  # (v0.9) not one of the nine steps, so it carries no count: ChatGPT will not
  # run the delete guard until its owner trusts the hook in ChatGPT's settings
  [[ $PROGRESS -eq 1 ]] || return 0
  printf '@@moblee {"step":"trust","state":"needed","assistant":"chatgpt"}\n'
}
# The same plain diary the installer keeps (~/.config/moblee/install-diary.txt):
# no names, the home folder written as "~". It is what the app shows, and what
# the check-up reads, when an update stops part-way.
DIARY="$HOME/.config/moblee/install-diary.txt"
# (v0.9.1) Where the closing-commit step leaves word if git refuses it. The
# commit runs in a subshell, which cannot set a variable the rest of the script
# would see, so it writes the staged paths here instead. Cleared at the start of
# every run so a refusal from a previous update is never reported as this one's.
COMMIT_REFUSED="$HOME/.config/moblee/.commit-refused"
mkdir -p "$HOME/.config/moblee"
: > "$COMMIT_REFUSED" 2>/dev/null || true
diary() {
  local line="$*"
  if [[ -n "${VAULT:-}" ]]; then
    # (0.18.2) quoted, so a wiki named "Notes*" or "Sam [Wiki]" is matched as written
    local vault_base
    vault_base="$(basename "$VAULT")"
    line="${line//\/private"$VAULT"/<wiki>}"
    line="${line//"$VAULT"/<wiki>}"
    line="${line//"$vault_base"/<wiki>}"
  fi
  # (0.18.2) the "~" is held in a variable: a bare ~ in the replacement is
  # turned back into the home folder by bash 4 and later (Homebrew's bash,
  # which `env bash` finds first when it is installed), undoing the line
  local tilde='~'
  line="${line//\/private"$HOME"/$tilde}"
  line="${line//"$HOME"/$tilde}"
  printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$line" >> "$DIARY" 2>/dev/null || true
}
# (v0.9.2) A step whose work failed used to close saying "done". `ustep` closes
# the step before it unconditionally, and the work inside a step is deliberately
# written `|| true` or `|| echo "(… not …)"` so that one part failing never stops
# an update that is otherwise fine. That much is right. What was wrong is that
# the screen said so and the diary did not, so the check-up — which reads the
# diary and not the screen — reported a clean update over a step that had not
# done its job. A failure is now noted against the step it happened in, the step
# closes saying so, and the run says so at the end.
#
# Only a genuine failure is noted. A step the owner declined, or one the Mac has
# no way to run, is a choice and not a fault: an advisory that fires on the
# owner's own decisions is the kind that teaches people to ignore advisories.
USTEP_NOTES=()
RUN_NOTES=()
ustep_note() {
  USTEP_NOTES+=("$1")
  RUN_NOTES+=("${USTEP:-starting}: $1")
  diary "update step $USTEP_N of $USTEP_TOTAL, ${USTEP:-starting}: DID NOT FINISH — $1"
}
# (v0.10.0) `4 thing(s)` asks the reader to choose the right word out of the
# brackets, which is a programmer's shortcut for not choosing, in a product whose
# own rules tell every assistant to use plain words.
things() { if [[ "$1" == 1 ]]; then echo "1 thing"; else echo "$1 things"; fi; }

ustep_close() {
  [[ -n "$USTEP" ]] || return 0
  if [[ ${#USTEP_NOTES[@]} -gt 0 ]]; then
    emit "$USTEP" partial
    diary "update step $USTEP_N of $USTEP_TOTAL, $USTEP: done, except $(things ${#USTEP_NOTES[@]}) named above"
  else
    emit "$USTEP" ok
    diary "update step $USTEP_N of $USTEP_TOTAL, $USTEP: done"
  fi
  USTEP_NOTES=()
  if [[ $RECORDING -eq 1 ]]; then record_what_is_left; fi
}
ustep() {
  # closes the step before, opens the next
  ustep_close
  USTEP="$1"; USTEP_N=$((USTEP_N+1)); emit "$USTEP" start
  diary "update step $USTEP_N of $USTEP_TOTAL, $USTEP: started"
}
on_exit() {
  local code=$?
  if [[ $code -ne 0 ]]; then
    diary "the update stopped during \"${USTEP:-starting}\" with exit code $code; the wiki's own pages were not touched"
    if [[ -n "$USTEP" ]]; then emit "$USTEP" fail; emit "$USTEP" stopped; fi
    if [[ $RECORDING -eq 1 ]]; then record_what_is_left || true; fi
  fi
}
trap on_exit EXIT

# ----- find the vault ---------------------------------------------------------
VAULT="${1:-}"
if [[ -z "$VAULT" && -n "${MOBLEE_VAULT:-}" ]]; then
  VAULT="$MOBLEE_VAULT"
fi
if [[ -z "$VAULT" && -f "$HOME/.config/moblee/vault-path" ]]; then
  VAULT="$(cat "$HOME/.config/moblee/vault-path")"
fi
VAULT="${VAULT/#\~/$HOME}"
# (v0.9) A wiki made for ChatGPT alone carries AGENTS.md as its real rules file.
# CLAUDE.md marks a Moblee vault as it always has; AGENTS.md marks one only
# beside wiki/Index.md or a VERSION file, since many folders that are not wikis
# carry an AGENTS.md of their own.
IS_VAULT=0
if [[ -n "$VAULT" && -d "$VAULT/wiki" ]]; then
  if [[ -f "$VAULT/CLAUDE.md" ]]; then IS_VAULT=1
  elif [[ -f "$VAULT/AGENTS.md" ]] && [[ -f "$VAULT/wiki/Index.md" || -f "$VAULT/VERSION" ]]; then IS_VAULT=1
  fi
fi
if [[ $IS_VAULT -eq 0 ]]; then
  echo "Could not find the vault. Run: bash scripts/update.sh <path to your vault>"
  exit 1
fi
# ----- one name for the wiki, and its mark in the diary (0.18.4) ---------------
# scripts/wiki-place.py says what the two are and why. The diary is one for the
# whole Mac, so each run says which wiki it was for, by the mark alone. It is
# written straight into the diary: diary() blanks the wiki's folder name out of
# every line, and a folder called "wiki" would blank this one.
WIKI_SAID="$(python3 "$SCRIPT_DIR/wiki-place.py" "$VAULT" 2>/dev/null || true)"
WIKI_PLACE="$(printf '%s\n' "$WIKI_SAID" | sed -n 1p)"
WIKI_MARK="$(printf '%s\n' "$WIKI_SAID" | sed -n 2p)"
if [[ -z "$WIKI_PLACE" ]]; then WIKI_PLACE="$(cd "$VAULT" && pwd -P)"; fi
diary_wiki() {
  [[ -n "$WIKI_MARK" ]] || return 0
  printf '%s  wiki: %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$WIKI_MARK" >> "$DIARY" 2>/dev/null || true
}

OLD_VERSION="$(cat "$VAULT/VERSION" 2>/dev/null || echo 'before 0.5')"

# ----- the wiki is on a newer Moblee than this one (0.18.4) --------------------
# A wiki kept in step between two Macs is brought up to date by whichever Mac
# updates first. An older Moblee run on the other one then put its own older
# scripts, dashboard and VERSION back over the newer ones, and committed that.
# It stops here instead, before a step has run and before the choice of
# assistant is written.
#
# Only two plain version numbers are ever compared. "before 0.5", an empty or
# unreadable VERSION and anything odd in one are never "newer": those wikis are
# updated, as they always were. scripts/install.sh carries the same test.
version_newer() {
  # version_newer <a> <b> : succeeds when a is a later version than b
  local plain='^[0-9]{1,3}(\.[0-9]{1,4}){1,3}$' i x y a b
  [[ "$1" =~ $plain && "$2" =~ $plain ]] || return 1
  local IFS=.
  a=($1)
  b=($2)
  for i in 0 1 2 3; do
    x=$((10#${a[$i]:-0})); y=$((10#${b[$i]:-0}))   # 10#: "08" is eight, not a bad octal number
    if [[ $x -gt $y ]]; then return 0; fi
    if [[ $x -lt $y ]]; then return 1; fi
  done
  return 1
}
WIKI_VERSION="$(printf '%s' "$OLD_VERSION" | tr -d ' \t\r')"
if version_newer "$WIKI_VERSION" "$NEW_VERSION"; then
  # The heading is not "update begins": no update began, and the check-up goes
  # on speaking of the last one that did.
  printf '\n' >> "$DIARY" 2>/dev/null || true
  diary "=== Moblee update not started ==="
  diary_wiki
  diary "the wiki is on Moblee $WIKI_VERSION, which is newer than the Moblee on this Mac ($NEW_VERSION), so nothing in it was changed; update the Moblee app on this Mac"
  echo ""
  echo "This wiki is on Moblee $WIKI_VERSION, which is newer than the Moblee on this Mac ($NEW_VERSION)."
  echo "The update did not start, and nothing in the wiki was changed."
  echo "Update the Moblee app on this Mac: open Moblee and choose Check for Updates…"
  echo "in the Moblee menu at the top of the screen."
  # the app shows this as an update that stopped, with the wiki's pages not touched
  if [[ $PROGRESS -eq 1 ]]; then
    printf '@@moblee {"step":"starting","state":"fail","n":0,"of":%d,"why":"wiki-newer"}\n' "$USTEP_TOTAL"
  fi
  trap - EXIT
  exit 1
fi

printf '\n' >> "$DIARY" 2>/dev/null || true
diary "=== Moblee update begins ==="
diary_wiki
diary "from version $OLD_VERSION to $NEW_VERSION; macOS $(sw_vers -productVersion 2>/dev/null || echo unknown), chip $(uname -m); started from $([[ $PROGRESS -eq 1 ]] && echo 'the app' || echo 'Terminal')"

# ----- which assistant the wiki is for (v0.9) ---------------------------------
# One word in ~/.config/moblee/assistant; no file means claude. --assistant
# changes it, and the file is written before any step runs, so every program
# called below, given the option or reading the file, sees the same choice.
ASSISTANT_FILE="$HOME/.config/moblee/assistant"
OLD_ASSISTANT=""
if [[ -f "$ASSISTANT_FILE" ]]; then
  OLD_ASSISTANT="$(head -1 "$ASSISTANT_FILE" 2>/dev/null | tr -d '[:space:]' || true)"
fi
instr_real()   { [[ -f "$VAULT/$1" && ! -L "$VAULT/$1" ]]; }
instr_absent() { [[ ! -e "$VAULT/$1" && ! -L "$VAULT/$1" ]]; }
# A wiki made for ChatGPT alone, told from what is on the disk: AGENTS.md is
# the real rules file, and CLAUDE.md is either not there or is the link to it
# that 0.9 lays down. No wiki from before 0.9 looks like this: those all have a
# real CLAUDE.md. Where CLAUDE.md is a link, two more things are asked, so that
# an owner of Claude who made such a link by hand is never taken for an owner
# of ChatGPT: the wiki's VERSION is 0.9 or later, and the permission rules
# Moblee writes for Claude (.claude/settings.local.json) are not in it.
looks_made_for_chatgpt() {
  instr_real AGENTS.md || return 1
  if instr_absent CLAUDE.md; then return 0; fi
  [[ -L "$VAULT/CLAUDE.md" && "$VAULT/CLAUDE.md" -ef "$VAULT/AGENTS.md" ]] || return 1
  [[ ! -f "$VAULT/.claude/settings.local.json" && -f "$VAULT/VERSION" ]] || return 1
  case "$OLD_VERSION" in
    0.[0-8]|0.[0-8].*|"before 0.5"|"") return 1 ;;
  esac
  return 0
}
INFERRED_ASSISTANT=0
case "$OLD_ASSISTANT" in
  claude|chatgpt|both) ;;
  *)
    # No choice on record (no file, or a word that is not one of the three).
    # That means claude, as it always has, except where the wiki itself shows
    # it was made for ChatGPT alone: a second Mac, or a Mac restored without
    # its ~/.config folder. Then the wiki is kept for ChatGPT, not turned into
    # one for Claude, and ChatGPT's guard is kept up to date.
    if looks_made_for_chatgpt; then
      OLD_ASSISTANT="chatgpt"; INFERRED_ASSISTANT=1
    else
      OLD_ASSISTANT="claude"
    fi
    ;;
esac
ASSISTANT="$OLD_ASSISTANT"
if [[ $ASSISTANT_FLAG -eq 1 ]]; then
  ASSISTANT="$ARG_ASSISTANT"
  echo "$ASSISTANT" > "$ASSISTANT_FILE"
elif [[ $INFERRED_ASSISTANT -eq 1 ]]; then
  echo "$ASSISTANT" > "$ASSISTANT_FILE"
  echo "No choice of assistant was on record on this Mac. The wiki is laid out for ChatGPT"
  echo "alone, so it is kept that way, and the choice has been recorded."
  diary "no choice of assistant was on record; the wiki is laid out for ChatGPT alone (AGENTS.md is the real rules file), so chatgpt was recorded"
fi
diary "assistant: $ASSISTANT"
if [[ "$ASSISTANT" != "$OLD_ASSISTANT" ]]; then
  diary "    the assistant was changed on this run, from $OLD_ASSISTANT to $ASSISTANT"
fi
# how the assistant is named in the sentences below
case "$ASSISTANT" in
  chatgpt) ASSISTANT_LABEL="ChatGPT" ;;
  both)    ASSISTANT_LABEL="your assistant" ;;
  *)       ASSISTANT_LABEL="Claude" ;;
esac
# The vault's instruction file: CLAUDE.md if it is a regular file, else
# AGENTS.md if it is a regular file, else CLAUDE.md. A link is never the answer.
instruction_name() {
  if [[ -f "$VAULT/CLAUDE.md" && ! -L "$VAULT/CLAUDE.md" ]]; then echo "CLAUDE.md"
  elif [[ -f "$VAULT/AGENTS.md" && ! -L "$VAULT/AGENTS.md" ]]; then echo "AGENTS.md"
  else echo "CLAUDE.md"; fi
}
INSTR_NAME="$(instruction_name)"

echo ""
echo "==================================================================="
echo "  Moblee updater"
echo "==================================================================="
echo ""
echo "Vault:            $VAULT"
echo "Current version:  $OLD_VERSION"
echo "Updating to:      $NEW_VERSION"
echo "Backups go to:    $BACKUP"
if [[ "$ASSISTANT" != "claude" || $ASSISTANT_FLAG -eq 1 ]]; then
  case "$ASSISTANT" in
    chatgpt) echo "Assistant:        ChatGPT" ;;
    both)    echo "Assistant:        Claude and ChatGPT" ;;
    *)       echo "Assistant:        Claude" ;;
  esac
fi
echo ""

# ----- can the wiki's history take a save just now? (0.18.4) -------------------
# The closing commit used to be tried whatever state git was in. With another
# program's lock in the way every `git add` failed, and each failure was
# silenced, so nothing was staged, "nothing staged" read as "nothing new to
# commit", and the update was reported as finished with none of it in the
# history. In the middle of a merge or a rebase, or with the history not on a
# branch, a commit would land inside the unfinished change or be lost
# afterwards. These are the states scripts/turn-end-commit.py stands aside for.
# A lock is waited for and never taken away: Moblee does not delete.
GIT_LOCK_WAIT=20   # seconds; a git command in a wiki takes a moment
# An end-of-reply save holds .git/turn-end-commit.lock for as long as it runs,
# and one may run for an hour: git's own lock is then old and still in use, and
# must never be called left behind. The file stays after a save, so what counts
# is whether it is held, which only asking for it can tell.
save_is_running() {
  [[ -f "$VAULT/.git/turn-end-commit.lock" ]] || return 1
  python3 - "$VAULT/.git/turn-end-commit.lock" <<'PY' 2>/dev/null
import fcntl, sys
with open(sys.argv[1]) as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(0)
sys.exit(1)
PY
}
git_lock_gone() {
  local lock="$VAULT/.git/index.lock" waited=0
  while true; do
    if ! save_is_running; then
      if [[ ! -e "$lock" ]]; then return 0; fi
      # one older than five minutes belongs to no running command, so waiting is no use
      if [[ -n "$(find "$lock" -mmin +5 2>/dev/null)" ]]; then return 1; fi
    fi
    if [[ $waited -ge $GIT_LOCK_WAIT ]]; then return 1; fi
    sleep 1
    waited=$((waited+1))
  done
}
# The reasons below are read by the owner, on the screen and in the check-up,
# so they are in plain words; field guide F34 and F49 say what each one is.
git_lock_why() {
  if save_is_running; then
    echo "your wiki was still being saved after a reply; run the update again when that has finished"
  elif [[ -n "$(find "$VAULT/.git/index.lock" "$VAULT/.git/HEAD.lock" "$VAULT/.git/refs/heads" -name '*.lock' -mmin +5 2>/dev/null)" ]]; then
    echo "an earlier save stopped part-way, and nothing more can be saved there until that is put right"
  else
    echo "another program was using the history at that moment; run the update again in a few minutes"
  fi
}
history_not_ready() {
  # prints why the history cannot take a save now, and succeeds; fails when it can
  local m rc=0
  for m in MERGE_HEAD rebase-merge rebase-apply CHERRY_PICK_HEAD REVERT_HEAD BISECT_LOG; do
    if [[ -e "$VAULT/.git/$m" ]]; then
      echo "an earlier change to the history was started and is not finished, so nothing can be saved there yet"
      return 0
    fi
  done
  git -C "$VAULT" symbolic-ref -q HEAD >/dev/null 2>&1 || rc=$?
  if [[ $rc -eq 1 ]]; then
    echo "the history is away from its main line at the moment, and a save made now could be lost"
    return 0
  elif [[ $rc -ne 0 ]]; then
    echo "the history could not be read"
    return 0
  fi
  if ! git_lock_gone; then git_lock_why; return 0; fi
  return 1
}
# What an update that could not be saved leaves changed is Moblee's own work,
# and the next update has to commit it rather than call it the owner's. Every
# path the closing commit would have named, and exactly how each was left, is
# written here: the wiki, then a line for each path with its fingerprint ("gone"
# for one that is not there), the fingerprint of the copy in the history, and
# its name. A path is taken for Moblee's only while both still match, so one
# word of the owner's in it since makes it theirs. One record for each wiki,
# named from its place, however the folder was typed: an owner with two may have
# an unsaved update in both. It is written as each step closes, so an update
# that is killed part-way has said what it had done by then.
LEFT_FOLDER="$HOME/.config/moblee/update-left"
LEFT_WIKI="$WIKI_PLACE"
LEFT_RECORD="$LEFT_FOLDER/$(printf '%s' "$LEFT_WIKI" | git hash-object --stdin 2>/dev/null || echo wiki)"
print_of() {
  if [[ -e "$VAULT/$1" || -L "$VAULT/$1" ]]; then
    git -C "$VAULT" hash-object --no-filters -- "$1" 2>/dev/null || true
  else
    echo gone
  fi
}
print_in_history() { git -C "$VAULT" rev-parse -q --verify "HEAD:$1" 2>/dev/null || echo none; }
# LEFT_LINES: the record as this run found it. LEFT_PATHS: the paths in it that
# are still as they were left, asked now, before this run writes to any of them.
LEFT_LINES=()
LEFT_PATHS=()
LEFT_TAB=$'\t'   # bash 3.2 does not read $'...' inside a quoted ${...}
if [[ -d "$VAULT/.git" && -s "$LEFT_RECORD" && "$(head -n 1 "$LEFT_RECORD")" == "$LEFT_WIKI" ]]; then
  while IFS=$'\t' read -r sum old name; do
    if [[ -z "$name" ]]; then continue; fi
    LEFT_LINES+=("$sum"$'\t'"$old"$'\t'"$name")
    if [[ -n "$sum" && "$sum" == "$(print_of "$name")" && "$old" == "$(print_in_history "$name")" ]]; then
      LEFT_PATHS+=("$name")
    fi
  done < <(tail -n +2 "$LEFT_RECORD")
fi
left_by_update() {
  local q
  for q in ${LEFT_PATHS[@]+"${LEFT_PATHS[@]}"}; do
    if [[ "$q" == "$1" ]]; then return 0; fi
  done
  return 1
}

# Three files can be told for Moblee's own with no record at all (0.18.4): a wiki
# kept in step between two Macs, each with its own history, meets on one Mac
# what the other's update did, and an update may be killed before a step closes.
# The rules file, where bringing it up to date gives, to the letter, what
# bringing the last saved one up to date gives: whatever is unsaved in it is
# then only what this update would have done to it. The owner's own checks and
# the ignore list, where they are still, to the letter, the file Moblee lays
# down and were never saved; and the ignore list where all that is unsaved in it
# is lines of Moblee's own (below, in this file) added at its end.
only_moblees_lines_added() {
  # only_moblees_lines_added <the last saved copy of .gitignore>
  local size
  size="$(wc -c < "$1" | tr -d ' ')"
  head -c "$size" "$VAULT/.gitignore" | cmp -s - "$1" || return 1
  ! tail -c "+$((size + 1))" "$VAULT/.gitignore" | grep -v '^[[:space:]]*$' | grep -vxF -f <(
    { sed -n "s/^ *'\(.*\)'.*$/\1/p" "$SCRIPT_DIR/update.sh" | sed "s/'\"'\"'/'/g"
      cat "$PACKAGE_ROOT/vault-template/.gitignore"; } 2>/dev/null | grep -v '^[[:space:]]*$') >/dev/null
}
as_moblee_makes_it() {
  local last shipped="$SCRIPT_DIR/orient-extras.sh.example"
  case "$1" in
    CLAUDE.md|AGENTS.md)
      [[ "$1" == "$INSTR_NAME" && -f "$VAULT/$1" && ! -L "$VAULT/$1" ]] || return 1
      last="$(mktemp)" || return 1
      git -C "$VAULT" show "HEAD:$1" > "$last" 2>/dev/null || return 1
      python3 "$SCRIPT_DIR/patch-claude-md.py" --vault "$VAULT" --assistant "$ASSISTANT" --same-as "$last" >/dev/null 2>&1 ;;
    scripts/orient-extras.sh|.gitignore)
      if [[ "$1" == .gitignore ]]; then
        shipped="$PACKAGE_ROOT/vault-template/.gitignore"
        last="$(mktemp)" || return 1
        if [[ -f "$VAULT/$1" ]] && git -C "$VAULT" show "HEAD:$1" > "$last" 2>/dev/null; then
          only_moblees_lines_added "$last"; return
        fi
      fi
      [[ "$(print_in_history "$1")" == none ]] && cmp -s "$shipped" "$VAULT/$1" ;;
    *) return 1 ;;
  esac
}

# The version the wiki is coming from, where VERSION was put down by an update
# that was killed before its save, is the last one saved (0.18.4).
if left_by_update VERSION; then
  OLD_VERSION="$(git -C "$VAULT" show HEAD:VERSION 2>/dev/null || echo 'before 0.5')"
fi

# (v0.9.1) The closing commit stages four pages the assistant is told to write
# to, so an owner's half-finished work on any of them was being committed under
# "moblee: updated from X to Y" — their words, in a commit message that names
# Moblee. The rules file and the Index already get this care; these did not.
# Recorded here, before any step runs, because "was it the owner's already?"
# cannot be asked once the update has written to it. Two lists, one index apart,
# rather than a map: this has to run under the bash 3.2 that ships with macOS.
COMMITTED_PAGES=(wiki/Identity.md "wiki/Wiki Operations/Habits and Tools.md" "wiki/Wiki Operations/Moblee Learning Path.md"
                 "wiki/Wiki Operations/Assistant Memory.md" "wiki/Wiki Operations/Wiki Conventions.md"
                 "wiki/Wiki Operations/Git and Commits.md" "wiki/Wiki Operations/Tools and Connections.md"
                 "wiki/Wiki Operations/Readwise.md" "wiki/Wiki Operations/What Your Wiki Can Do.md"
                 "wiki/Wiki Operations/Mail Pass.md")
# (0.18.4) A Mac finds a folder by any capitals, and git does not: with Scripts/
# in the history, "git add scripts" takes in nothing and says nothing. Where the
# history spells one of the names this script uses in other capitals, git is
# told to take them by any, and the comparisons here do the same.
any_capitals() {
  shopt -s nocasematch
  git() {
    local a args=() ours=0 names=0
    for a in "$@"; do
      if [[ $names -eq 1 ]]; then
        case "$a" in ":("*) a=":(icase,${a#??}" ;; *) a=":(icase)$a" ;; esac
      elif [[ "$a" == "--" ]]; then names=$ours
      else
        case "$a" in add|status|diff|ls-files|commit|rm) ours=1 ;; esac
      fi
      args+=("$a")
    done
    command git "${args[@]}"
  }
}
if [[ -d "$VAULT/.git" && "$(git -C "$VAULT" config --bool core.ignorecase 2>/dev/null || true)" == true ]]; then
  NAMES=(VERSION CLAUDE.md AGENTS.md .gitignore .moblee/seed-state.json "Daily Notes/_TEMPLATE.md"
         wiki/Index.md wiki/log.md wiki/_context.md "${COMMITTED_PAGES[@]}")
  ANY_NAMES=(':(icase)scripts' ':(icase)dashboard' ':(icase).claude')
  for p in "${NAMES[@]}"; do ANY_NAMES+=(":(icase)$p"); done
  if git -C "$VAULT" -c core.quotepath=false ls-files -- "${ANY_NAMES[@]}" 2>/dev/null \
     | grep -vE '^(scripts|dashboard|[.]claude)(/|$)' | grep -vxF -f <(printf '%s\n' "${NAMES[@]}") >/dev/null; then
    any_capitals
  fi
fi
OWNER_DIRTY=()
OWNER_SUM=()
if [[ -d "$VAULT/.git" ]]; then
  for p in "${COMMITTED_PAGES[@]}"; do
    if git -C "$VAULT" ls-files --error-unmatch -- "$p" >/dev/null 2>&1; then
      if ! git -C "$VAULT" diff --quiet -- "$p" 2>/dev/null || ! git -C "$VAULT" diff --cached --quiet -- "$p" 2>/dev/null; then
        # (0.18.4) unless it is just as an update that could not be saved left it
        if left_by_update "$p"; then continue; fi
        OWNER_DIRTY+=("$p")
        OWNER_SUM+=("$(cksum < "$VAULT/$p" 2>/dev/null || true)")
      fi
    fi
  done
fi
# (v0.9.6) The same care for everything else the closing commit stages. It
# names whole folders (scripts, dashboard, .claude) and files the update
# rewrites (the rules file, .gitignore), so an owner's own uncommitted work in
# any of them was being committed under "moblee: updated from X to Y" (found by
# the unanchored review of 27 September 2026, by running it). What counts as
# the owner's: the rules file and .gitignore, and in Moblee's own folders any
# file the pack does not ship, where either has work that is not yet saved.
# (0.18.4) Staged or not: work that was staged and no more used to be taken for
# what an update whose commit was refused had left, and went into Moblee's save
# without a word. What such an update left is known by its record, or by
# as_moblee_makes_it.
PRE_DIRTY=()
owners_own_file() {
  case "$1" in
    CLAUDE.md|AGENTS.md|.gitignore) return 0 ;;
    VERSION|.claude/settings.local.json) return 1 ;;
    # (0.18.4) a copy an update was stopped in the middle of; see put_file
    *.moblee-new) return 1 ;;
    # (0.18.4) the two files of the dashboard the owner's own choices are kept
    # in: theirs from the moment they differ from what the pack ships
    dashboard/dashboard-charts.json|dashboard/settings.json)
      if cmp -s "$VAULT/$1" "$PACKAGE_ROOT/$1"; then return 1; fi
      return 0 ;;
    # (v0.10.0) Claude's own additions are the one thing the pack ships under
    # one name and lays into the wiki under another: mods/ at the pack root
    # becomes scripts/claude-mods/ in the wiki. The test below asks whether the
    # pack ships a file of this name, which for these can only ever be no, so
    # without this every one of them would read as the owner's own work — and
    # each would be named on the screen as theirs and left out of the update's
    # commit, which is to say the band would never be committed into the wiki.
    scripts/claude-mods/*)
      if [[ -e "$PACKAGE_ROOT/mods/${1#scripts/claude-mods/}" ]]; then return 1; fi
      return 0 ;;
    # (0.18.4) the same for memory search, which the pack keeps in extras/recall/
    scripts/recall/*)
      if [[ -e "$PACKAGE_ROOT/extras/recall/${1##*/}" ]]; then return 1; fi
      return 0 ;;
  esac
  [[ -e "$PACKAGE_ROOT/$1" || -e "$PACKAGE_ROOT/vault-template/$1" ]] && return 1
  return 0
}
own_files_changed() {
  # the names of those files, each ended by a NUL
  local entry
  while IFS= read -r -d '' entry; do
    if owners_own_file "${entry:3}"; then printf '%s\0' "${entry:3}"; fi
  done < <(git -C "$VAULT" status --porcelain -z --no-renames --untracked-files=all -- scripts dashboard VERSION CLAUDE.md AGENTS.md .gitignore .claude "Daily Notes/_TEMPLATE.md" 2>/dev/null)
}
EXTRAS_LEFT=0
if [[ -d "$VAULT/.git" ]]; then
  while IFS= read -r -d '' q; do
    # (0.18.4) unless it is just as an update that could not be saved left it
    if left_by_update "$q"; then continue; fi
    if as_moblee_makes_it "$q"; then LEFT_PATHS+=("$q"); else PRE_DIRTY+=("$q"); fi
  done < <(own_files_changed)
  if left_by_update scripts/orient-extras.sh || as_moblee_makes_it scripts/orient-extras.sh; then EXTRAS_LEFT=1; fi
fi
pre_dirty() {
  local q
  for q in ${PRE_DIRTY[@]+"${PRE_DIRTY[@]}"}; do
    if [[ "$q" == "$1" ]]; then return 0; fi
  done
  return 1
}
# owner_dirty_sum <path> : print what the file held before this run, and succeed,
# if the owner had uncommitted work in it; fail silently if they did not.
owner_dirty_sum() {
  local q i=0
  for q in ${OWNER_DIRTY[@]+"${OWNER_DIRTY[@]}"}; do
    if [[ "$q" == "$1" ]]; then printf '%s' "${OWNER_SUM[$i]}"; return 0; fi
    i=$((i+1))
  done
  return 1
}

# (0.18.4) What this run has changed so far that was not the owner's before it,
# for the next update to know as Moblee's own (see left_by_update). The paths are
# those the closing commit names, staged or not; a renamed file is two of them.
# What a step has done to a page is known by these, which the steps set.
EXTRAS_ADDED=0; RULES_DIRTY=0; RULES_RENAMED=0
INDEX_CLEAN_BEFORE=0; INDEX_SUM_BEFORE=""; INDEX_SEEDED=0
MAIL_PASS_ADDED=0; MAIL_PASS_REFRESHED=0; PLAN_PARTS_ADDED=0; DAILY_NOTES_ADDED=0
STAMP_CLEAN=()
not_the_owners() {
  local c
  if pre_dirty "$1" || owner_dirty_sum "$1" >/dev/null; then return 1; fi
  if left_by_update "$1"; then return 0; fi
  case "$1" in
    CLAUDE.md) [[ $RULES_DIRTY -eq 0 ]] ;;
    AGENTS.md) [[ $RULES_DIRTY -eq 0 && ( "$ASSISTANT" != "claude" || -L "$VAULT/AGENTS.md" || $RULES_RENAMED -eq 1 ) ]] ;;
    scripts/orient-extras.sh) [[ $EXTRAS_ADDED -eq 1 ]] ;;
    "Daily Notes/_TEMPLATE.md") [[ $DAILY_NOTES_ADDED -eq 1 || $PLAN_PARTS_ADDED -eq 1 ]] ;;
    "wiki/Wiki Operations/Mail Pass.md") [[ $MAIL_PASS_ADDED -eq 1 || $MAIL_PASS_REFRESHED -eq 1 ]] ;;
    wiki/Index.md|wiki/log.md|wiki/_context.md)
      if [[ "$1" == "wiki/Index.md" ]]; then
        if [[ $INDEX_SEEDED -eq 1 ]]; then return 0; fi
        # not yet asked in full: a step has added its line to a clean Index
        if [[ $INDEX_CLEAN_BEFORE -eq 1 && "$(cksum < "$VAULT/$1" 2>/dev/null || true)" != "$INDEX_SUM_BEFORE" ]]; then return 0; fi
      fi
      for c in ${STAMP_CLEAN[@]+"${STAMP_CLEAN[@]}"}; do
        if [[ "$c" == "$1" ]]; then return 0; fi
      done
      return 1 ;;
    *) return 0 ;;
  esac
}
changed_now() {
  # every path of those that differs from the last save, each ended by a NUL,
  # with the fingerprint of the copy in the history before it ("none" for one
  # that is not there) and a space between.
  # Asked at every step, so without the lock git would take to tidy up as it
  # looks: a save after a reply may be running, and would find it in its way.
  local entry i
  while IFS= read -r -d '' entry; do
    case "$entry" in
      "? "*) printf 'none %s\0' "${entry:2}" ;;
      "1 "*)   # 1 XY sub mH mI mW <in the history> <staged> <path>
        for i in 1 2 3 4 5 6; do entry="${entry#* }"; done
        if [[ "${entry%% *}" =~ ^0+$ ]]; then printf 'none %s\0' "${entry#* * }"
        else printf '%s %s\0' "${entry%% *}" "${entry#* * }"; fi ;;
      "u "*)   # one in the middle of a merge: ten fields, then the path
        for i in 1 2 3 4 5 6 7 8 9 10; do entry="${entry#* }"; done
        printf '%s %s\0' "$(print_in_history "$entry")" "$entry" ;;
    esac
  done < <(git --no-optional-locks -C "$VAULT" status --porcelain=v2 -z --no-renames --untracked-files=all -- \
             scripts dashboard VERSION CLAUDE.md AGENTS.md .gitignore .claude .moblee/seed-state.json "Daily Notes/_TEMPLATE.md" \
             wiki/Index.md wiki/log.md wiki/_context.md "${COMMITTED_PAGES[@]}" 2>/dev/null)
}
note_what_is_left() {
  local q old line i
  local names=() olds=() prints=()
  printf '%s\n' "$LEFT_WIKI"
  while IFS= read -r -d '' q; do
    old="${q%% *}"; q="${q#* }"
    if ! not_the_owners "$q"; then
      # an earlier run's line for a path the owner has changed since is kept
      for line in ${LEFT_LINES[@]+"${LEFT_LINES[@]}"}; do
        if [[ "${line#*$LEFT_TAB*$LEFT_TAB}" == "$q" ]]; then printf '%s\n' "$line"; fi
      done
    elif [[ -f "$VAULT/$q" && "$q" != '"'* && "$q" != *$'\n'* ]]; then
      names+=("$q"); olds+=("$old")
    else   # not there any more, or a name that git would not read as it is
      printf '%s\t%s\t%s\n' "$(print_of "$q")" "$old" "$q"
    fi
  done < <(changed_now)
  if [[ ${#names[@]} -eq 0 ]]; then return 0; fi
  # their fingerprints asked for all at once: a Mac that is busy takes a while
  # to start a program, and this is done at every step
  while IFS= read -r line; do prints+=("$line"); done \
    < <(printf '%s\n' "${names[@]}" | git -C "$VAULT" hash-object --no-filters --stdin-paths 2>/dev/null)
  for ((i = 0; i < ${#names[@]}; i++)); do
    # one that cannot be read ends git's answer there; then each is asked alone
    if [[ ${#prints[@]} -eq ${#names[@]} ]]; then line="${prints[$i]}"; else line="$(print_of "${names[$i]}")"; fi
    printf '%s\t%s\t%s\n' "$line" "${olds[$i]}" "${names[$i]}"
  done
}
# After a run that was saved: a path in the record that is still not in the
# history was left out because the owner has changed it since. That is said, and
# its line is kept for as long as it is so.
keep_what_is_skipped() {
  local q line
  printf '%s\n' "$LEFT_WIKI"
  while IFS= read -r -d '' q; do
    q="${q#* }"
    for line in ${LEFT_LINES[@]+"${LEFT_LINES[@]}"}; do
      if [[ "${line#*$LEFT_TAB*$LEFT_TAB}" == "$q" ]]; then printf '%s\n' "$line"; fi
    done
  done < <(changed_now)
}
write_record() {
  # write_record <what prints it> : whole, or the old one stays
  mkdir -p "$LEFT_FOLDER" 2>/dev/null || true
  "$1" > "$LEFT_RECORD.new" 2>/dev/null && mv -f "$LEFT_RECORD.new" "$LEFT_RECORD" 2>/dev/null || true
}
record_what_is_left() { write_record note_what_is_left; }
if [[ -d "$VAULT/.git" ]]; then RECORDING=1; fi

keep_copy() {
  # keep_copy <path inside vault or home> : copy to the backup folder, keeping the relative name
  local src="$1"
  if [[ -e "$src" ]]; then
    local rel="${src#$VAULT/}"
    rel="${rel#$HOME/}"
    mkdir -p "$BACKUP/$(dirname "$rel")"
    cp -RH "$src" "$BACKUP/$rel"   # -H: where it is a link, what it leads to
  fi
}

# (0.18.4) A file is put in place whole or not at all: copied beside its place
# under a name of its own, then given the real name in one step. A copy straight
# over it, stopped by a power cut or a full disk, leaves half a file, or an
# empty one. A name left behind that way is used again by the next run. As with
# a copy straight over it, a link stays a link and the file it leads to is
# written, and one that could be run by its own name still can.
put_file() {
  # put_file <from> <to> [runs] : the last for one that is run by its own name
  local to="$2"
  if [[ -L "$to" ]]; then to="$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$to")" || return 1; fi
  cp "$1" "$to.moblee-new" || return 1
  if [[ "${3:-}" == "runs" || -x "$to" ]]; then chmod +x "$to.moblee-new" 2>/dev/null || true; fi
  mv -f "$to.moblee-new" "$to"
}
put_folder() {
  # put_folder <from> <to> [names in it to leave alone] : the files that differ
  local from="$1" to="$2" f rel n
  shift 2
  while IFS= read -r -d '' f; do
    rel="${f#"$from"/}"
    for n in "$@"; do
      if [[ "$n" == "$rel" ]]; then continue 2; fi
    done
    if cmp -s "$f" "$to/$rel"; then continue; fi
    mkdir -p "$(dirname "$to/$rel")"
    put_file "$f" "$to/$rel"
  done < <(find "$from" -name __pycache__ -prune -o -type f -print0)
}

# ----- 2. tooling --------------------------------------------------------------
ustep tools
echo "1. Vault tooling"
mkdir -p "$VAULT/scripts"
# (v0.9.1) The owner's own orientation checks, shipped once and never again.
# scripts/vault-orient-preflight.sh below is replaced whole at every update, so
# anything an owner added to it disappeared quietly — one owner lost a freshness
# check at v0.5.0 and did not notice for five days. The preflight now runs
# scripts/orient-extras.sh if it exists, and that file is the owner's: copied in
# only when absent and never overwritten. The run that lays it down commits its
# own stub with the update, because at that moment it is Moblee's copy and not
# yet the owner's work, and because a file left untracked for ever shows in
# every `git status` they run and would be swept into their own next `git add`
# anyway. From then on it is theirs: no later commit of Moblee's stages it, so
# what they write in it is never carried into "moblee: updated from X to Y".
EXTRAS_ADDED=$EXTRAS_LEFT   # (0.18.4) or laid down by an update that was not saved
# A wiki being taken over on a second Mac (existing-wiki.py sets this) may
# still be arriving by sync. This file is the owner's once it exists, so a
# blank one made here could be carried back over the first Mac's own. It is not
# made on that run; the next ordinary update makes it if there really is none.
TAKING_OVER="${MOBLEE_TAKING_OVER:-0}"
if [[ "$TAKING_OVER" != "1" && -f "$SCRIPT_DIR/orient-extras.sh.example" && ! -f "$VAULT/scripts/orient-extras.sh" ]]; then
  put_file "$SCRIPT_DIR/orient-extras.sh.example" "$VAULT/scripts/orient-extras.sh" runs
  EXTRAS_ADDED=1
  echo "   added scripts/orient-extras.sh (yours from here on; updates never change it)"
  diary "added scripts/orient-extras.sh, the owner's own orientation checks"
fi

# (0.12.0) A wiki that has chosen memory search carries copies of its three
# scripts under scripts/recall/; an update refreshes them the same way, each
# old copy kept. A wiki without them is left without them: the item is the
# owner's choice.
if [[ -f "$VAULT/scripts/recall/recall.py" ]]; then
  for tool in recall.py recall-inject.py rebuild-index.sh; do
    if [[ -f "$SCRIPT_DIR/../extras/recall/$tool" ]] && ! cmp -s "$SCRIPT_DIR/../extras/recall/$tool" "$VAULT/scripts/recall/$tool"; then
      [[ -f "$VAULT/scripts/recall/$tool" ]] && keep_copy "$VAULT/scripts/recall/$tool"
      # whole or not at all: a refresh running in the background never reads a half-written script
      put_file "$SCRIPT_DIR/../extras/recall/$tool" "$VAULT/scripts/recall/$tool" runs
      echo "   refreshed scripts/recall/$tool (memory search) — if you had edited it, your copy is in ~${BACKUP#$HOME}"
      diary "refreshed scripts/recall/$tool"
    fi
  done
fi

# (v0.10.0) turn-end-commit.py joins the list: the end-of-reply save lives in
# the wiki beside the commit gate, and the safety step (step 4 below) registers
# it as the assistant's Stop hook once it is there.
# (0.16.0) first-days.py, the first-week tour, which the safety step registers
# as Claude's SessionStart hook; catalogue-page.py, which writes the page of
# everything the wiki can do; and the two Mail scripts the morning pass uses
# once the owner has said yes to it.
# (0.17.0) tutor.py, the tutor's weekly tip and Tutor page: the wiki's copy is
# for the tutor's by-hand commands (--built, --said-no and the rest); the tip
# itself runs from the runtime folder, like the tour.
# (0.17.0) hub-safety.py, so the assistant runs the Hub's read-only checks
# (incoming, diff) from the wiki as python3 scripts/hub-safety.py, the form the
# allow rules name; bringing saves in and accepting rules still ask. The
# updater's own repair step below still runs the Moblee folder's copy.
for tool in lint-v2.py vault-gate.py vault-orient-preflight.sh log-append.py weekly-card.py turn-end-commit.py history-copy.py compact-rotate.py first-days.py tutor.py hub-safety.py catalogue-page.py mail-list-unread.applescript mail-tidy.applescript; do
  if [[ -f "$SCRIPT_DIR/$tool" ]]; then
    if [[ -f "$VAULT/scripts/$tool" ]] && ! cmp -s "$SCRIPT_DIR/$tool" "$VAULT/scripts/$tool"; then
      keep_copy "$VAULT/scripts/$tool"
      # (v0.9.1) Say which file and where the old one went. "old copy kept" on
      # its own told an owner nothing about what he had just lost.
      echo "   replaced scripts/$tool — if you had edited it, your copy is in ~${BACKUP#$HOME}"
      [[ "$tool" == "vault-orient-preflight.sh" ]] && \
        echo "     (own checks belong in scripts/orient-extras.sh, which updates never touch)"
    elif [[ ! -f "$VAULT/scripts/$tool" ]]; then
      echo "   added scripts/$tool"
    else
      continue   # identical already: not rewritten, so its date does not suggest a change that did not happen
    fi
    put_file "$SCRIPT_DIR/$tool" "$VAULT/scripts/$tool"
  fi
done
# (0.17.0) scripts/hooks is no longer refreshed in the wiki: git runs the hooks
# from Moblee's runtime folder outside it (the commit gate step below). An old
# copy in the wiki is left exactly where it is, unused.
for dir in wiki-galaxy; do
  if [[ -d "$SCRIPT_DIR/$dir" ]]; then
    if [[ -d "$VAULT/scripts/$dir" ]]; then
      if diff -rq -x __pycache__ "$SCRIPT_DIR/$dir" "$VAULT/scripts/$dir" >/dev/null 2>&1; then
        continue
      fi
      keep_copy "$VAULT/scripts/$dir"
      echo "   refreshed scripts/$dir (old copy kept)"
    else
      echo "   added scripts/$dir"
    fi
    put_folder "$SCRIPT_DIR/$dir" "$VAULT/scripts/$dir"
  fi
done
# (0.17.0) Moblee's own code that runs on its own (the end-of-reply save, the
# first-week tour, the commit gate and Claude's own additions) goes outside the
# wiki, where an edit made without asking cannot reach it, and is checked
# before every run. A newer version gets a folder of its own, laid down whole;
# the hooks, git and Claude are pointed at it below and in the safety step.
RUNTIME_READY=0
if [[ -f "$SCRIPT_DIR/install-runtime.py" ]]; then
  if python3 "$SCRIPT_DIR/install-runtime.py" | grep -v '^@@' | sed 's/^/   /'; then
    RUNTIME_READY=1
    diary "runtime: Moblee's own code is in place outside the wiki"
  else
    echo "   (Moblee's own code outside the wiki was not put in place; the safety step tries again)"
    diary "runtime: NOT laid down; the safety step tries again"
  fi
fi
# (0.17.0 review) A job of this wiki's switched on before 0.17.0 ran its job.py
# with no check. It is pinned as it stands, the same as pressing Switch on
# again, so it goes on running after the update and is checked from now on.
# Jobs pinned already keep their pin. Says nothing when there are none.
if [[ $RUNTIME_READY -eq 1 && -f "$SCRIPT_DIR/job-switch.py" ]]; then
  REPINNED="$(python3 "$SCRIPT_DIR/job-switch.py" --vault "$VAULT" --repin-old 2>&1 || true)"
  if [[ -n "$REPINNED" ]]; then
    printf '%s\n' "$REPINNED" | sed 's/^/   /'
    diary "jobs: $(printf '%s' "$REPINNED" | tr '\n' ' ')"
  fi
fi
if [[ -d "$PACKAGE_ROOT/dashboard" ]]; then
  if [[ -d "$VAULT/dashboard" ]] && diff -rq -x __pycache__ "$PACKAGE_ROOT/dashboard" "$VAULT/dashboard" >/dev/null 2>&1; then
    :
  else
    if [[ -d "$VAULT/dashboard" ]]; then
      keep_copy "$VAULT/dashboard"
      echo "   refreshed dashboard/ (old copy kept)"
    else
      echo "   added dashboard/"
    fi
    # (0.12.0) The owner's own dashboard files survive the refresh: the chart
    # list their assistant adds to, and the settings the page writes (read
    # aloud on or off). One owner's read-aloud choice was undone by an update
    # that replaced the page wholesale.
    # (0.18.4) They are never written to, not even for a moment. They used to be
    # copied over with the rest and put back afterwards, so an update that
    # stopped in between left the shipped list, or an empty file, where theirs
    # had been, and the next update took that for theirs and saved it.
    dash_kept=()
    for f in dashboard-charts.json settings.json; do
      if [[ -f "$VAULT/dashboard/$f" ]] && ! cmp -s "$VAULT/dashboard/$f" "$PACKAGE_ROOT/dashboard/$f" 2>/dev/null; then
        dash_kept+=("$f")
        echo "   kept your own dashboard/$f (the update never replaces it)"
        diary "kept the owner's own dashboard/$f through the refresh"
      fi
    done
    # (the ${arr[@]+"${arr[@]}"} form: an empty array under `set -u` is an
    # error on the Mac's bash 3.2, and this list is empty for most owners)
    put_folder "$PACKAGE_ROOT/dashboard" "$VAULT/dashboard" ${dash_kept[@]+"${dash_kept[@]}"}
  fi
fi
# ----- Claude's own additions (v0.10.0) ---------------------------------------
# mods/ sits at the pack root, like dashboard/ above and unlike the folders in
# the loop before it, so it is read from $PACKAGE_ROOT and not from $SCRIPT_DIR.
# (0.17.0) It is laid down with the runtime folder above, outside the wiki, as
# claude-mods/; a wiki's own scripts/claude-mods/ from before is left where it
# is, unused. Claude is pointed at the runtime copy (adding the marketplace
# again from there repoints the one it knows) and the band above the prompt
# brought up to date. The engine-finding
# and the plugin commands live in scripts/claude-mods.sh, which the installer
# sources too, so an install and an update do exactly the same thing.
#
# None of it can stop an update. The band is an addition to Claude's own screen
# and no part of the wiki depends on it: an owner whose Claude is too old gets
# the band later, and is told so here, in the diary and by the check-up.
if [[ -f "$SCRIPT_DIR/claude-mods.sh" ]]; then
  # shellcheck source=claude-mods.sh
  . "$SCRIPT_DIR/claude-mods.sh"
  mods_do "$PACKAGE_ROOT" "$VAULT" "$ASSISTANT" update "   "
  if [[ "$MODS_STATE" == "failed" ]]; then
    ustep_note "Claude's band above the prompt could not be registered (the diary says what Claude replied)"
  fi
fi
mkdir -p "$HOME/.config/moblee"
echo "$VAULT" > "$HOME/.config/moblee/vault-path"

# ----- 3. git hooks -----------------------------------------------------------
ustep gate
echo "2. Commit gate"
if [[ -d "$VAULT/.git" ]]; then
  # (0.17.0) git runs the hooks from Moblee's runtime folder outside the wiki,
  # not from the wiki's scripts/hooks/ as until 0.16.1. The copy in the wiki is
  # left where it is, unused. A later update points git at its own version's
  # folder the same way.
  GATE_WIRED=0
  if [[ $RUNTIME_READY -eq 1 ]]; then
    if GATE_SAID="$(python3 "$SCRIPT_DIR/install-runtime.py" --vault "$VAULT")"; then
      GATE_WIRED=1
      case "$GATE_SAID" in
        *"git now runs"*) echo "   git now runs the gate from Moblee's own folder outside the wiki, where it is checked before it runs" ;;
        *)                echo "   git already runs the gate from Moblee's own folder outside the wiki" ;;
      esac
      diary "commit gate: git runs it from Moblee's runtime folder outside the wiki"
    fi
  fi
  if [[ $GATE_WIRED -eq 0 ]]; then
    # The old arrangement is left as it was rather than switched off: a gate
    # running from the wiki is better than none. The check-up says so.
    echo "   the gate was left as it was, because Moblee's own folder outside the wiki is not in place; the check-up says how to put it right"
    ustep_note "the commit gate still runs from inside the wiki"
  elif [[ -f "$VAULT/.git/hooks/pre-commit" ]]; then
    keep_copy "$VAULT/.git/hooks/pre-commit"
    mv "$VAULT/.git/hooks/pre-commit" "$VAULT/.git/hooks/pre-commit.before-$STAMP"
    echo "   the older gate in .git/hooks/ moved aside so only one runs"
  fi
  # ----- (0.17.0) the Hub's pre-push hook ----------------------------------------
  # The Hub's own pre-push check (private words before every push), put into the
  # hub clone's .git/hooks/ by hub-safety.py, with the copy's private git identity
  # and the record of the Hub's rules. It does nothing for a wiki with no Hub,
  # says each thing it did, and never stops the update.
  python3 "$SCRIPT_DIR/hub-safety.py" repair --vault "$VAULT" 2>&1 | sed 's/^/   /' || true
  # ----- end of the Hub's pre-push hook ------------------------------------------
else
  echo "   this vault is not under git; skipped (ask $ASSISTANT_LABEL to set git up)"
fi

# ----- the instruction file follows the choice (v0.9) -------------------------
# Not a step of its own (the count of steps is what the app shows), and placed
# here so that the rename's commit passes through the gate just brought up to
# date. Claude reads CLAUDE.md and ChatGPT reads AGENTS.md. A change of choice
# renames or links and does nothing else; nothing is ever deleted:
#   claude to both    AGENTS.md is added as a relative link to CLAUDE.md
#   chatgpt to both   AGENTS.md is renamed to CLAUDE.md (git mv, so its history
#                     goes with it), then the link is added
#   both to claude    the link is left where it is, harmless, and that is said
# The changes the list does not name go the same way, towards the one layout
# that serves either assistant: a wiki made for ChatGPT that is now for Claude
# is renamed and linked as above, and a wiki made for Claude that is now for
# ChatGPT gains the link. A wiki already laid out for both is left as it is.
#
# For ChatGPT alone the layout is the other way about: AGENTS.md is the real
# file and CLAUDE.md a relative link to it, which an older copy of the Moblee
# app needs in order to know the wiki. A wiki for ChatGPT alone that lacks the
# link (made before the link was part of the layout, or the link lost in
# syncing) gains it. When such a wiki becomes one for Claude or for both, the
# rename takes the place of that link and of nothing else: CLAUDE.md is
# checked to be a link, never a file of its own, before it is replaced.
#
# RULES_DIRTY=1: the owner had uncommitted changes of their own in AGENTS.md
# when it was renamed. Their changes travel with the file, and neither name is
# committed by this run: the rename is left staged for their own next commit.
RULES_DIRTY=0
RULES_RENAMED=0
rename_agents_to_claude() {
  local over_link=0
  if [[ -L "$VAULT/CLAUDE.md" ]]; then
    over_link=1
  elif [[ -e "$VAULT/CLAUDE.md" ]]; then
    echo "   (CLAUDE.md is a file of its own, so AGENTS.md was not renamed; nothing was changed.)"
    return 1
  fi
  keep_copy "$VAULT/AGENTS.md"
  if [[ -d "$VAULT/.git" ]] && git -C "$VAULT" ls-files --error-unmatch -- AGENTS.md >/dev/null 2>&1; then
    local dirty=0
    if ! git -C "$VAULT" diff --quiet -- AGENTS.md 2>/dev/null || ! git -C "$VAULT" diff --cached --quiet -- AGENTS.md 2>/dev/null; then
      if ! left_by_update AGENTS.md; then dirty=1; fi
    fi
    # -f only where CLAUDE.md is the link, which the rename then takes the place of
    if [[ $over_link -eq 1 ]]; then
      if ! git -C "$VAULT" mv -f -- AGENTS.md CLAUDE.md; then
        echo "   (AGENTS.md could not be renamed to CLAUDE.md; nothing was changed. The message above says why.)"
        return 1
      fi
    elif ! git -C "$VAULT" mv -- AGENTS.md CLAUDE.md; then
      echo "   (AGENTS.md could not be renamed to CLAUDE.md; nothing was changed. The message above says why.)"
      return 1
    fi
    if [[ $dirty -eq 1 ]]; then
      # a commit naming the file would take the owner's unfinished changes with it
      RULES_DIRTY=1
      echo "   AGENTS.md renamed to CLAUDE.md. It held changes of yours that were not yet committed, so"
      echo "   the rename is left for your own next commit, with those changes; nothing of yours was committed."
      diary "    AGENTS.md held uncommitted changes of the owner's; the rename was left staged, not committed"
    # The rename is committed by itself, naming only these two paths, so that
    # the file's history follows it plainly and none of the owner's other
    # staged work is swept in. If the commit does not go through, the rename
    # stays staged and goes into the updater's own commit at the end.
    # (0.18.4) Not tried while the history cannot take a save.
    elif ! history_not_ready >/dev/null \
         && git -C "$VAULT" commit --quiet -m "moblee: AGENTS.md renamed to CLAUDE.md, so that Claude and ChatGPT read one file" -- AGENTS.md CLAUDE.md >/dev/null 2>&1; then
      echo "   AGENTS.md renamed to CLAUDE.md (its history goes with it; committed)"
    else
      echo "   AGENTS.md renamed to CLAUDE.md (its history goes with it; committed with the update below)"
    fi
  else
    # mv -f over the link, which a rename replaces as the link it is; -n otherwise
    if [[ $over_link -eq 1 ]]; then
      if ! mv -f "$VAULT/AGENTS.md" "$VAULT/CLAUDE.md"; then
        echo "   (AGENTS.md could not be renamed to CLAUDE.md; nothing was changed. The message above says why.)"
        return 1
      fi
    elif ! mv -n "$VAULT/AGENTS.md" "$VAULT/CLAUDE.md" || [[ -e "$VAULT/AGENTS.md" ]]; then
      echo "   (AGENTS.md could not be renamed to CLAUDE.md; nothing was changed. The message above says why.)"
      return 1
    fi
    echo "   AGENTS.md renamed to CLAUDE.md"
  fi
  RULES_RENAMED=1
  diary "    the instruction file AGENTS.md was renamed to CLAUDE.md (old copy kept)"
}
link_claude_to_agents() {
  if ( cd "$VAULT" && ln -s AGENTS.md CLAUDE.md ); then
    echo "   CLAUDE.md added as a link to AGENTS.md, so that an older copy of the Moblee app still knows this wiki"
    diary "    CLAUDE.md was added as a link to AGENTS.md"
  else
    echo "   (the link from CLAUDE.md to AGENTS.md could not be made; run the updater again later)"
  fi
}
link_agents_to_claude() {
  if ( cd "$VAULT" && ln -s CLAUDE.md AGENTS.md ); then
    echo "   AGENTS.md added as a link to CLAUDE.md, so ChatGPT reads the same instructions as Claude"
    diary "    AGENTS.md was added as a link to CLAUDE.md"
  else
    echo "   (the link from AGENTS.md to CLAUDE.md could not be made; run the updater again later)"
  fi
}
if instr_real AGENTS.md && { instr_absent CLAUDE.md || [[ -L "$VAULT/CLAUDE.md" && "$VAULT/CLAUDE.md" -ef "$VAULT/AGENTS.md" ]]; }; then
  # made for ChatGPT alone
  if [[ "$ASSISTANT" == "claude" || "$ASSISTANT" == "both" ]]; then
    # Where CLAUDE.md is already a link to AGENTS.md, either assistant reads
    # the one text, so the rename is made only when the choice was named on
    # this run: an owner who made such a link by hand, and changed nothing,
    # finds it as they left it.
    if instr_absent CLAUDE.md || [[ $ASSISTANT_FLAG -eq 1 ]]; then
      if rename_agents_to_claude; then link_agents_to_claude; fi
    fi
  elif instr_absent CLAUDE.md; then
    link_claude_to_agents
  fi
elif instr_real CLAUDE.md && instr_absent AGENTS.md; then
  # made for Claude alone
  if [[ "$ASSISTANT" == "chatgpt" || "$ASSISTANT" == "both" ]]; then
    link_agents_to_claude
  fi
elif instr_real CLAUDE.md && [[ -L "$VAULT/AGENTS.md" ]]; then
  # already laid out for both
  if [[ "$ASSISTANT" == "claude" && "$OLD_ASSISTANT" != "claude" ]]; then
    echo "   AGENTS.md stays where it is, as a link to CLAUDE.md. It does no harm, and nothing is removed."
    diary "    the assistant is now claude; the AGENTS.md link was left in place"
  fi
elif instr_real CLAUDE.md && instr_real AGENTS.md; then
  if [[ "$ASSISTANT" != "claude" ]]; then
    echo "   CLAUDE.md and AGENTS.md are two separate files in this wiki. Both were left as they are,"
    echo "   and nothing was written over. ChatGPT reads AGENTS.md only, and Moblee writes its rules and"
    echo "   rule updates into CLAUDE.md only, so ChatGPT is not getting Moblee's rules or its updates"
    echo "   until the two are made one."
    if cmp -s "$VAULT/CLAUDE.md" "$VAULT/AGENTS.md"; then
      echo "   The two are the same, word for word: most likely AGENTS.md was a link to CLAUDE.md and the"
      echo "   link was lost in syncing, which left a copy in its place."
    fi
    echo "   The field guide, entry F28, says how to put it right (skills/companion/field-guide.md in the"
    echo "   Moblee folder)."
    diary "    CLAUDE.md and AGENTS.md are separate files here; both left as they are; ChatGPT is not getting Moblee's rule updates (field guide F28)"
  fi
fi
INSTR_NAME="$(instruction_name)"

# ----- 4. skills --------------------------------------------------------------
ustep skills
echo "3. Skills"
if ! bash "$SCRIPT_DIR/install-skills.sh" --update --assistant "$ASSISTANT" | sed 's/^/   /'; then
  echo ""
  echo "The skills did not update, so the updater stopped here. The vault tooling"
  echo "and the commit gate are already updated (old copies in $BACKUP)."
  echo "The message above says why. Fix it and run the updater again; it is safe to repeat."
  exit 1
fi

# ----- 5. safety --------------------------------------------------------------
ustep safety
echo "4. Safety layer"
# (v0.9) what the safety installer printed is kept as well as shown, since it
# says on a line of its own when ChatGPT's guard waits for the owner's trust
SAFETY_OUT="$(mktemp)"
TRUST_NEEDED=0
# ChatGPT runs a hook only once its owner has trusted it, and only the owner can
# do that. It is passed on at once, so it is not lost if a later step stops (a
# second run would not say it again), and spelled out in the closing summary.
# It is looked for when the safety step failed as well: the guard may be
# registered before a later part of that step fails.
relay_trust() {
  if grep -q '^@@moblee-trust-needed chatgpt' "$SAFETY_OUT" 2>/dev/null; then
    TRUST_NEEDED=1
    diary "    ChatGPT's delete guard is in place and waits for the owner to trust it in ChatGPT's settings"
    emit_trust
  fi
}
# The five steps only the owner can take, in the same words wherever they are printed.
print_trust_steps() {
  local pad="$1"
  # (v0.9) found on a real install: the Hooks page lists nothing until then
  echo "${pad}First open your wiki folder in ChatGPT (File menu, Open Folder). Until a folder has been opened in ChatGPT, its Hooks page is empty and does not say why."
  echo "${pad}1. Open the ChatGPT menu and choose Settings."
  echo "${pad}2. Choose Hooks, under the heading Coding."
  echo "${pad}3. Open \"User config\"."
  echo "${pad}4. Press Trust beside each hook Moblee has entered: one ends bash-guard.py, which is the delete guard, and one ends turn-end-commit.py, which saves your wiki."
  echo "${pad}5. Turn its switch on."
  # (v0.10.0) Moblee now enters two hooks, and ChatGPT trusts them one at a time:
  # an owner who pressed Trust once would leave the second one switched off.
  echo "${pad}Moblee enters two hooks of its own: one whose command ends bash-guard.py, which is the delete guard, and one whose command ends turn-end-commit.py, which saves your wiki at the end of every reply. Do steps 4 and 5 for each Moblee hook the page lists; ChatGPT trusts them one at a time."
  echo "${pad}If ChatGPT was open during this, quit it and open it again so that it reads the whole rules file."
  echo "${pad}Then prove it: python3 scripts/moblee-doctor.py --prove-guard (run from the Moblee folder; in the Moblee app, open Settings and press Test the guard…). It uses a little of your ChatGPT allowance."
  echo "${pad}ChatGPT keeps its trust while Moblee's entry in its hooks list stays the same, so an ordinary Moblee update does not need these steps again. If an update ever does need them, Moblee says so at the end of the update and ChatGPT will not remind you. After any update, prove the guard again."
}
if ! python3 "$PACKAGE_ROOT/safety/install-safety.py" --vault "$VAULT" --assistant "$ASSISTANT" | tee "$SAFETY_OUT" | sed 's/^/   /'; then
  relay_trust
  echo ""
  echo "The safety layer did not install, so the updater stopped here."
  echo "Steps 1 to 3 have already run: the vault tooling, the commit gate and the"
  echo "skills are updated, with the old copies in $BACKUP."
  echo "$INSTR_NAME, the identity file, the schedules and VERSION are unchanged."
  echo "The message above says why. Fix it and run the updater again; it is safe"
  echo "to repeat and carries on from here."
  if [[ $TRUST_NEEDED -eq 1 ]]; then
    echo ""
    echo "ChatGPT's delete guard was put in place before the step stopped. One step is"
    echo "yours alone. Until it is done, the delete guard does not run in ChatGPT:"
    print_trust_steps "  "
  fi
  exit 1
fi
relay_trust

# (v0.9) For ChatGPT the starting-memories step links a page from one line of
# wiki/Index.md, and (v0.9.4) the reference-pages step adds a line of its own.
# Whether the Index held uncommitted work of the owner's is looked at BEFORE
# either runs: a clean Index that a step then changed goes into the updater's
# own commit, so the wiki is not left with a change nobody committed; an Index
# the owner was in the middle of changing gets the link too, but is left, whole,
# for their own next commit. This snapshot used to sit lower down, in the
# identity step; it moved up here when the reference pages became the first
# thing in the run that can touch the Index.
INDEX_CLEAN_BEFORE=0
INDEX_DIRTY_BEFORE=0
INDEX_SEEDED=0
INDEX_SUM_BEFORE=""
if [[ -f "$VAULT/wiki/Index.md" ]]; then
  INDEX_SUM_BEFORE="$(cksum < "$VAULT/wiki/Index.md" 2>/dev/null || true)"
  # an Index git does not know is neither: it is left as it always was
  if [[ -d "$VAULT/.git" ]] && git -C "$VAULT" ls-files --error-unmatch -- wiki/Index.md >/dev/null 2>&1; then
    if git -C "$VAULT" diff --quiet -- wiki/Index.md 2>/dev/null \
       && git -C "$VAULT" diff --cached --quiet -- wiki/Index.md 2>/dev/null; then
      INDEX_CLEAN_BEFORE=1
    elif left_by_update wiki/Index.md; then
      INDEX_CLEAN_BEFORE=1   # (0.18.4) changed, but only by an update that could not be saved
    else
      INDEX_DIRTY_BEFORE=1
    fi
  fi
fi

# ----- 6. CLAUDE.md (AGENTS.md in a wiki made for ChatGPT alone) --------------
ustep rules
echo "5. $INSTR_NAME"
# (v0.9.4) THE ORDER HERE MATTERS AND MUST NOT BE SWAPPED.
#
# In v0.9.4 the rules file was cut from about 9,000 tokens to about 3,700,
# because the assistant reads it at the start of every session. Eleven sections
# left it, and their content now lives on four pages the assistant reads only
# when the work calls for them. patch-claude-md.py is what removes those
# sections. So the pages have to be in the wiki BEFORE it runs: take the
# sections out while the pages are missing and the content is simply gone.
#
# If the pages cannot be put in place, the rules file is not touched at all.
# Leaving it long is a small cost; losing what is in it is not.
REFERENCE_PAGES_OK=1
REFERENCE_PAGES_NEW=()
for p in "Wiki Conventions" "Git and Commits" "Tools and Connections" "Readwise"; do
  if [[ ! -e "$VAULT/wiki/Wiki Operations/$p.md" ]]; then REFERENCE_PAGES_NEW+=("wiki/Wiki Operations/$p.md"); fi
done
python3 "$SCRIPT_DIR/add-reference-pages.py" --vault "$VAULT" | sed 's/^/   /' || REFERENCE_PAGES_OK=0
if [[ $REFERENCE_PAGES_OK -eq 0 ]]; then
  # (v0.9.4) The line above says which page, and why. This one says what that
  # means for the rules file, which is the part the owner cares about.
  echo "   not all four reference pages are in place, so $INSTR_NAME was left exactly as it is."
  echo "   Nothing was lost. Put right what the line above names, then run the updater again;"
  echo "   it is safe to repeat."
  ustep_note "the reference pages were not all added, so $INSTR_NAME was left alone"
  # (v0.9.6) Its sections are left alone, but the rules that only ADD, the
  # never-delete rule among them, still go in: nothing of the owner's is taken
  # out by adding a rule, and a clash over a page name is no reason to leave a
  # wiki without them.
  python3 "$SCRIPT_DIR/patch-claude-md.py" --vault "$VAULT" --assistant "$ASSISTANT" --blocks-only | sed 's/^/   /' \
    || ustep_note "the safety rules could not be added to $INSTR_NAME"
elif ! python3 "$SCRIPT_DIR/patch-claude-md.py" --vault "$VAULT" --assistant "$ASSISTANT" | sed 's/^/   /'; then
  echo ""
  echo "$INSTR_NAME could not be brought up to date, so the updater stopped here."
  echo "The tooling, commit gate, skills and safety layer are already updated."
  echo "The message above says why. Fix it and run the updater again; it is safe to repeat."
  exit 1
fi

# ----- 7. identity and memories ----------------------------------------------
ustep pages
echo "6. Identity file and starting memories"
# The owner's name comes from the vault's git identity, else from the sentence
# the template CLAUDE.md carries, else is left for the opening conversation.
# Written by a script that creates the file only if absent (never overwrites).
python3 "$SCRIPT_DIR/add-identity.py" --vault "$VAULT" --assistant "$ASSISTANT" | sed 's/^/   /' \
  || { echo "   (Identity.md not added; ask $ASSISTANT_LABEL to create it from the template)"; ustep_note "Identity.md was not added"; }
# (v0.9) the page the starting memories go to for ChatGPT is committed by this
# run only when this run made it; once it exists it is the owner's and the
# assistant's to add to, and any later addition is left for their own commit
MEMORY_PAGE_NEW=0
if [[ ! -e "$VAULT/wiki/Wiki Operations/Assistant Memory.md" ]]; then MEMORY_PAGE_NEW=1; fi
# (v0.9) For ChatGPT the same step links that page from one line of
# wiki/Index.md. The snapshot that decides whether the updater may commit that
# line is taken further up, before the reference-pages step, which is now the
# first thing in the run that can touch the Index.
# On a take-over only Claude's starting memories are seeded: they live on this
# Mac. ChatGPT's live on a page in the wiki, which is the owner's and may not
# have arrived yet, so that page is neither made nor added to on this run.
SEED_FOR="$ASSISTANT"
if [[ "$TAKING_OVER" == "1" ]]; then
  case "$ASSISTANT" in
    both)    SEED_FOR="claude" ;;
    chatgpt) SEED_FOR="" ;;
  esac
fi
if [[ -n "$SEED_FOR" ]]; then
  python3 "$SCRIPT_DIR/seed-memory.py" --vault "$VAULT" --assistant "$SEED_FOR" | sed 's/^/   /' \
    || { echo "   (starting memories not seeded; harmless)"; ustep_note "the starting memories were not seeded"; }
fi
python3 "$SCRIPT_DIR/add-habits-page.py" --vault "$VAULT" | sed 's/^/   /' \
  || { echo "   (Habits and Tools page not added; ask $ASSISTANT_LABEL to create it from the template)"; ustep_note "the Habits and Tools page was not added"; }
# (0.16.0) The morning pass's method page, added only where the wiki has none;
# a page of that name already there is the owner's and is left alone. The pass
# itself stays off until the owner says yes to it.
MAIL_PASS_ADDED=0
MAIL_PASS_REL="wiki/Wiki Operations/Mail Pass.md"
# A page of that name anywhere in the wiki counts: two pages of one name
# confuse Obsidian's links, so Moblee's is not added beside the owner's.
MAIL_PASS_ELSEWHERE="$(find "$VAULT/wiki" -name 'Mail Pass.md' -print 2>/dev/null | head -1 || true)"
if [[ -z "$MAIL_PASS_ELSEWHERE" && -f "$PACKAGE_ROOT/vault-template/$MAIL_PASS_REL" ]]; then
  # A page that cannot be written (a folder the owner locked) is noted and
  # the update goes on, as the Habits and Tools page is.
  if mkdir -p "$VAULT/wiki/Wiki Operations" 2>/dev/null \
     && put_file "$PACKAGE_ROOT/vault-template/$MAIL_PASS_REL" "$VAULT/$MAIL_PASS_REL" 2>/dev/null; then
    MAIL_PASS_ADDED=1
    echo "   added $MAIL_PASS_REL (the morning mail pass; off until you say yes to it)"
    diary "added the Mail Pass page; the pass stays off until the owner says yes"
  else
    echo "   (Mail Pass page not added; ask $ASSISTANT_LABEL to create it from the template)"
    ustep_note "the Mail Pass page was not added"
  fi
fi
# (0.18.4) A Mail Pass page already there gets the newer wording, line by line,
# and only where a line is still Moblee's own word for word: the page also holds
# the owner's answers. Not while the owner has unsaved work in it, nor while the
# history cannot take a save, when the change would be left lying in their page;
# the next update does it then. Not on a take-over either, where the page may
# still be arriving by sync.
MAIL_PASS_REFRESHED=0
if [[ $MAIL_PASS_ADDED -eq 0 && "$TAKING_OVER" != "1" && -f "$VAULT/$MAIL_PASS_REL" ]]; then
  MAIL_PASS_SAID="$(python3 "$SCRIPT_DIR/add-reference-pages.py" --vault "$VAULT" --refresh-mail-pass --check 2>/dev/null || true)"
  if [[ "$MAIL_PASS_SAID" == "would refresh"* ]]; then
    MAIL_PASS_STATE=""
    if [[ -d "$VAULT/.git" ]]; then
      MAIL_PASS_STATE="$(git -C "$VAULT" status --porcelain --untracked-files=all -- "$MAIL_PASS_REL" 2>/dev/null || echo unknown)"
    fi
    if [[ -n "$MAIL_PASS_STATE" ]]; then
      echo "   $MAIL_PASS_REL has changes not yet saved in the wiki's history, so its newer wording waits for the next update"
      diary "    the Mail Pass page held uncommitted work; its newer wording was left for the next update"
    elif [[ -d "$VAULT/.git" ]] && history_not_ready >/dev/null; then
      echo "   the newer wording for $MAIL_PASS_REL waits for the next update"
    else
      keep_copy "$VAULT/$MAIL_PASS_REL"
      MAIL_PASS_SAID="$(python3 "$SCRIPT_DIR/add-reference-pages.py" --vault "$VAULT" --refresh-mail-pass 2>&1 || true)"
      if [[ "$MAIL_PASS_SAID" == refreshed* ]]; then
        MAIL_PASS_REFRESHED=1
        echo "   $MAIL_PASS_SAID (old copy kept)"
        diary "refreshed Moblee's own wording on the Mail Pass page"
      else
        echo "   (the Mail Pass page keeps its older wording; harmless)"
        ustep_note "the Mail Pass page was not refreshed"
      fi
    fi
  fi
fi
# (0.16.0) The page of everything the wiki can do, generated from this pack's
# own checklist. It is written whole each time and only where it carries
# Moblee's generated mark; a page of that name without the mark is left alone.
CATALOGUE_REL="wiki/Wiki Operations/What Your Wiki Can Do.md"
python3 "$SCRIPT_DIR/catalogue-page.py" --vault "$VAULT" --package "$PACKAGE_ROOT" 2>&1 | sed 's/^/   /' \
  || ustep_note "the page of what the wiki can do was not refreshed"
if [[ ! -e "$VAULT/$CATALOGUE_REL" && -f "$PACKAGE_ROOT/vault-template/$CATALOGUE_REL" ]]; then
  # could not be generated here: the template's short page stands in, so the
  # links to it resolve, until the owner says "show me everything"
  put_file "$PACKAGE_ROOT/vault-template/$CATALOGUE_REL" "$VAULT/$CATALOGUE_REL" 2>/dev/null \
    || ustep_note "the page of what the wiki can do was not added"
fi
# (0.16.0) The Plan's three parts in the daily note template: two subheadings
# added at the end of its Plan, only where neither is there yet.
# Committed with the update only where the template held no uncommitted work
# of the owner's beforehand; otherwise it is left with their work for their
# own next commit, as the other pages are.
PLAN_PARTS_ADDED=0
PLAN_TEMPLATE_CLEAN=1
if [[ -d "$VAULT/.git" && -f "$VAULT/Daily Notes/_TEMPLATE.md" ]]; then
  if ! git -C "$VAULT" diff --quiet -- "Daily Notes/_TEMPLATE.md" 2>/dev/null \
     || ! git -C "$VAULT" diff --cached --quiet -- "Daily Notes/_TEMPLATE.md" 2>/dev/null; then
    PLAN_TEMPLATE_CLEAN=0
  fi
fi
PLAN_PARTS_OUT="$(python3 "$SCRIPT_DIR/add-plan-parts.py" --vault "$VAULT" 2>&1 || true)"
if [[ -n "$PLAN_PARTS_OUT" ]]; then echo "   $PLAN_PARTS_OUT"; fi
if [[ "$PLAN_PARTS_OUT" == added* ]]; then
  if [[ $PLAN_TEMPLATE_CLEAN -eq 1 ]]; then
    PLAN_PARTS_ADDED=1
  else
    echo "   Daily Notes/_TEMPLATE.md held changes of yours that were not yet committed, so the two"
    echo "   new parts are left for your own next commit, with those changes."
    diary "    Daily Notes/_TEMPLATE.md held uncommitted changes of the owner's; the Plan's parts were left for their own commit"
  fi
fi
# A wiki made before 0.8.1 still has a first log entry headed "YYYY-MM-DD".
# It is dated from the wiki's first commit; a line already written over is left
# alone. Each of the three pages that had no uncommitted work of the owner's
# before this goes into the updater's own commit, with the correction named in
# the commit message and the diary, since the log is otherwise append-only. A
# page the owner was in the middle of changing is dated too, but left for their
# own next commit with the rest of their work.
STAMP_CLEAN=()
if [[ -d "$VAULT/.git" ]]; then
  for p in wiki/log.md wiki/_context.md wiki/Index.md; do
    if git -C "$VAULT" diff --quiet -- "$p" 2>/dev/null && git -C "$VAULT" diff --cached --quiet -- "$p" 2>/dev/null; then
      STAMP_CLEAN+=("$p")
    fi
  done
fi
STAMP_OUT="$(python3 "$SCRIPT_DIR/stamp-starter-dates.py" --vault "$VAULT" --from-history 2>&1 || true)"
if [[ -z "$STAMP_OUT" ]]; then STAMP_OUT="(the dates on the starter pages were left as they are; harmless)"; fi
echo "   $STAMP_OUT"
STAMP_NOTE=""
if [[ "$STAMP_OUT" == dated:* ]]; then
  STAMP_NOTE="; the starter pages' placeholder dates filled in from the wiki's first commit"
  diary "the starter pages' placeholder dates were filled in (${STAMP_OUT#dated: }), from the wiki's first commit"
fi
# so the owner's Claude can point back at the checklist in this folder
mkdir -p "$HOME/.config/moblee"
echo "$PACKAGE_ROOT" > "$HOME/.config/moblee/package-path"
# Vaults from before v0.4 have no Daily Notes layer; the brain skill's daily
# patterns need the template. Added only when absent; nothing is overwritten.
DAILY_NOTES_ADDED=0
if [[ ! -f "$VAULT/Daily Notes/_TEMPLATE.md" && -f "$PACKAGE_ROOT/vault-template/Daily Notes/_TEMPLATE.md" ]]; then
  mkdir -p "$VAULT/Daily Notes"
  put_file "$PACKAGE_ROOT/vault-template/Daily Notes/_TEMPLATE.md" "$VAULT/Daily Notes/_TEMPLATE.md"
  echo "   added Daily Notes/_TEMPLATE.md (the brain skill's daily patterns need it)"
  # (v0.9.1) Commit it with the update. Left out of the commit list, this
  # template arrived as an untracked folder and sat in every owner's working
  # tree afterwards, looking like work of theirs they had forgotten.
  DAILY_NOTES_ADDED=1
fi

# ----- 8. schedule ------------------------------------------------------------
ustep weekly
echo "7. Weekly health check"
if [[ "$(uname)" == "Darwin" && -f "$SCRIPT_DIR/install-schedule.sh" ]]; then
  if [[ -f "$HOME/Library/LaunchAgents/com.moblee.weekly-lint.plist" ]]; then
    bash "$SCRIPT_DIR/install-schedule.sh" | sed 's/^/   /' \
      || { echo "   (the weekly health check was not re-scheduled)"; ustep_note "the weekly health check was not re-scheduled"; }
  elif [[ ! -t 0 ]]; then
    # no Terminal to ask in (for example, run by Claude for a clinic note): never
    # schedule unasked, and never stop the updater on an unanswerable question
    echo "   not scheduled (no Terminal to ask in); run bash \"$SCRIPT_DIR/install-schedule.sh\" to add it"
  else
    read -r -p "   Schedule the weekly health check to run every Saturday? [Y/n]: " INSTALL_SCHED || INSTALL_SCHED="n"  # no answer (end of input): never schedule unasked, never stop
    if [[ ! "$INSTALL_SCHED" =~ ^[Nn]$ ]]; then
      bash "$SCRIPT_DIR/install-schedule.sh" | sed 's/^/   /' \
        || { echo "   (schedule not installed; ask $ASSISTANT_LABEL to set it up later)"; ustep_note "the weekly health check was not scheduled"; }
    else
      echo "   skipped; ask $ASSISTANT_LABEL to set it up whenever you like"
    fi
  fi
else
  echo "   not available on this system; skipped"
fi

# ----- 9. learning path (optional, v0.5.1) ------------------------------------
ustep lessons
echo "8. Learning path"
if [[ -f "$VAULT/wiki/Wiki Operations/Moblee Learning Path.md" ]]; then
  # already chosen: refresh the reminder script and make sure the rule is present;
  # the lessons page and its Progress list are never replaced
  if [[ -f "$HOME/Library/LaunchAgents/com.moblee.nightly-tip.plist" ]]; then
    python3 "$SCRIPT_DIR/install-learning-path.py" --vault "$VAULT" --assistant "$ASSISTANT" | sed 's/^/   /' \
      || { echo "   (the learning path was not refreshed)"; ustep_note "the learning path was not refreshed"; }
  else
    python3 "$SCRIPT_DIR/install-learning-path.py" --vault "$VAULT" --assistant "$ASSISTANT" --no-reminder | sed 's/^/   /' \
      || { echo "   (the learning path was not refreshed)"; ustep_note "the learning path was not refreshed"; }
  fi
elif [[ -t 0 ]]; then
  echo "   Thirty-two short lessons on getting the most from this wiki, one an evening,"
  echo "   with a reminder at 9 pm on a Mac."
  read -r -p "   Add the learning path? [y/N]: " INSTALL_LESSONS || INSTALL_LESSONS=""  # no answer: skip, and carry on
  if [[ "$INSTALL_LESSONS" =~ ^[Yy]$ ]]; then
    python3 "$SCRIPT_DIR/install-learning-path.py" --vault "$VAULT" --assistant "$ASSISTANT" | sed 's/^/   /' \
      || { echo "   (not fully added; run the updater again later)"; ustep_note "the learning path was not fully added"; }
  else
    echo "   skipped; add it any time with: python3 \"$SCRIPT_DIR/install-learning-path.py\" --vault \"$VAULT\""
  fi
else
  echo "   not added (the updater was not run in a Terminal window that can ask);"
  echo "   add it any time with: python3 \"$SCRIPT_DIR/install-learning-path.py\" --vault \"$VAULT\""
fi

# (v0.9.2) Three steps can add a line to wiki/Index.md — the starting memories,
# the habits page and the learning path — and this comparison has now been moved
# twice to keep up with them. At v0.9.1 it sat between the first two, so it saw
# one link and not the other; it then sat after both, and the learning path,
# which runs three steps later, was still outside it. It now sits after every
# step that can touch the Index and before the commit that would carry it, which
# is the only place it cannot go stale again. The owner's own uncommitted work is
# protected exactly as before: an Index that was already dirty is left alone.
if [[ -n "$INDEX_SUM_BEFORE" && -f "$VAULT/wiki/Index.md" ]] \
   && [[ "$(cksum < "$VAULT/wiki/Index.md" 2>/dev/null || true)" != "$INDEX_SUM_BEFORE" ]]; then
  if [[ $INDEX_CLEAN_BEFORE -eq 1 ]]; then
    INDEX_SEEDED=1
  elif [[ $INDEX_DIRTY_BEFORE -eq 1 ]]; then
    echo "   wiki/Index.md held changes of yours that were not yet committed, so the new link in it"
    echo "   is left for your own next commit, with those changes; nothing of yours was committed."
    diary "    wiki/Index.md held uncommitted changes of the owner's; the link added to it was left for their own commit"
  fi
fi

# ----- 10. version and commit -------------------------------------------------
ustep finish
echo "9. Version and commit"
if [[ ! -f "$VAULT/.gitignore" && -f "$PACKAGE_ROOT/vault-template/.gitignore" ]]; then
  put_file "$PACKAGE_ROOT/vault-template/.gitignore" "$VAULT/.gitignore"
  echo "   added .gitignore (keeps reports, editor state and caches out of git)"
elif [[ -f "$VAULT/.gitignore" ]]; then
  # (v0.9.4) Every wiki installed before now already has a .gitignore, so the
  # copy above reached nobody, and two fixes billed as "a wiki with nothing left
  # unsaved" reached nobody either. The file is the owner's: it is never
  # replaced, never rewritten and never reordered. Lines are only ever ADDED to
  # the end of it, in the same spirit as the blocks the rules-file patcher adds,
  # each one guarded by a line of its own that says it is already there. What
  # goes in is printed, so the owner is told rather than left to find out.
  #
  # is this path ignored in the vault? git decides where there is a repository;
  # where there is not, the file is read for a line that shuts outputs/ out.
  vault_ignores() {
    if [[ -d "$VAULT/.git" ]]; then
      git -C "$VAULT" check-ignore -q -- "$1" 2>/dev/null
    else
      grep -qE '^!?/?outputs/?\*?$' "$VAULT/.gitignore"
    fi
  }
  GITIGNORE_ADDED=()
  if ! grep -qxF -- '.moblee/requests.json' "$VAULT/.gitignore"; then
    printf '%s\n' \
      '' \
      '# (v0.9.4) What the assistant and the owner agreed to add, waiting for the' \
      '# Moblee app to add it. It is a queue the app empties, not a page, and' \
      '# leaving it untracked made every `git status` in the wiki look as though' \
      '# something were unsaved. The record beside it, .moblee/seed-state.json,' \
      '# IS kept: it says which starting notes the owner has taken out.' \
      '.moblee/requests.json' >> "$VAULT/.gitignore"
    GITIGNORE_ADDED+=(".moblee/requests.json, a queue for the app that was making the wiki look unsaved")
  fi
  # (0.12.0) What a built thing writes about itself as it runs, and its web
  # copy, which is a small repository of its own: neither belongs in the
  # wiki's history. Added only where the lines are missing, at the end.
  if ! grep -qxF -- 'apps/*/site/' "$VAULT/.gitignore"; then
    printf '%s\n' \
      '' \
      '# (0.12.0) Things built beside the wiki: what one writes about itself as it' \
      '# runs, anything installed, and its web copy, which is a small repository' \
      '# of its own, are not the wiki'"'"'s to keep.' \
      'apps/*/state/' \
      'apps/*/node_modules/' \
      'apps/*/.venv/' \
      'apps/*/venv/' \
      'apps/*/__pycache__/' \
      'apps/*/site/' >> "$VAULT/.gitignore"
    GITIGNORE_ADDED+=("apps/*/site/ and the folders a built thing writes as it runs")
  fi
  # The weekly card is the only record that the owner was offered one that week.
  # Kept out of git it does not survive a restore, and the offer is made again.
  # The owner's own `outputs/` line is left where it is: these three lines put
  # the exception in after it, which is the only way to do it without taking a
  # line of theirs out. outputs/ comes back, everything under it goes again, and
  # the weekly folder alone is let through.
  if ! grep -qxF -- '!outputs/weekly/' "$VAULT/.gitignore" \
     && vault_ignores "outputs/weekly/2026-01-03.md"; then
    printf '%s\n' \
      '' \
      '# (v0.9.4) The weekly card is the exception to the line above. It is the' \
      '# only record that the owner was offered a card that week, so git has to' \
      '# hold it: without it a restore loses that memory and the same week is' \
      '# offered all over again.' \
      '!outputs/' \
      'outputs/*' \
      '!outputs/weekly/' >> "$VAULT/.gitignore"
    # Checked afterwards rather than assumed, because gitignore's rules about
    # re-including something under an excluded folder are easy to get wrong and
    # a silent failure here loses the card. Only git can answer this, so a vault
    # that is not a repository yet is taken at its word.
    if [[ -d "$VAULT/.git" ]] && git -C "$VAULT" check-ignore -q -- "outputs/weekly/2026-01-03.md" 2>/dev/null; then
      echo "   .gitignore: the weekly card could not be brought into git; it is still ignored."
      ustep_note "the weekly card is still outside git; outputs/weekly/ in .gitignore needs a hand"
    else
      GITIGNORE_ADDED+=("outputs/weekly/, so the weekly card is kept in git and a restore cannot lose it")
    fi
  fi
  if [[ ${#GITIGNORE_ADDED[@]} -gt 0 ]]; then
    echo "   added to your .gitignore (nothing in it was changed or moved):"
    for g in "${GITIGNORE_ADDED[@]}"; do
      echo "     - $g"
      diary "    .gitignore gained: $g"
    done
  fi
fi
# (0.18.4) Where the history cannot take a save, nothing is staged at all: an
# add in the middle of a merge would mark the owner's own conflict as settled.
NOT_SAVED_WHY=""
if [[ -d "$VAULT/.git" ]]; then
  NOT_SAVED_WHY="$(history_not_ready || true)"
fi
# VERSION is put down only with the save that holds the rest, and is put back
# below where that save is not made (0.18.4). It used to be left on the new
# number, the next end-of-reply save took it in by itself, and the history then
# named a version whose scripts it did not hold. It also means the wiki goes on
# asking for the update that finishes the job.
VERSION_WAS="$(cat "$VAULT/VERSION" 2>/dev/null || true; echo .)"   # the dot keeps the line ends
if left_by_update VERSION; then
  # put down by an update that was killed before its save: the last saved one is meant
  VERSION_WAS="$(git -C "$VAULT" show HEAD:VERSION 2>/dev/null || true; echo .)"
fi
if [[ -z "$NOT_SAVED_WHY" ]]; then echo "$NEW_VERSION" > "$VAULT/VERSION"; fi
if [[ $RECORDING -eq 1 ]]; then
  record_what_is_left
  RECORDING=0   # from here on, only once it is known whether the update was saved
fi
if [[ -d "$VAULT/.git" && -z "$NOT_SAVED_WHY" ]]; then
  (
    cd "$VAULT"
    # (0.18.4) What is the owner's is named to git as left out, both as the files
    # are taken in and in the commit itself. It used to be taken in with the
    # folder it is in and out again afterwards, so an update that was killed in
    # between, or a lock in the way of the second half, left it staged, and the
    # next update committed it as Moblee's without a word.
    THEIRS=(${PRE_DIRTY[@]+"${PRE_DIRTY[@]}"})
    leave_out() {
      # leave_out <path ...> : into LEAVE, what of the owner's is inside these.
      # Only what is inside: given one that is elsewhere, with a shorter name
      # than the folder of the path it is to take in, git takes in nothing and
      # says nothing. ("literal": a name with a * or a [ in it is that one file.)
      local q p
      LEAVE=()
      for q in ${THEIRS[@]+"${THEIRS[@]}"}; do
        for p in "$@"; do
          if [[ "$q" == "$p/"* ]]; then LEAVE+=(":(exclude,literal)$q"); break; fi
        done
      done
    }
    # (0.18.4) What git says when a lock is in its way names the lock.
    # LOCK_WHY is asked for at that moment: a save, or its lock, may well
    # be over by the time it is told.
    LOCK_WHY=""
    a_lock_did_it() {
      # a_lock_did_it <what git said>
      if save_is_running || [[ -e .git/index.lock || "$1" == *".lock': File exists"* ]]; then
        if [[ -z "$LOCK_WHY" ]] || save_is_running; then LOCK_WHY="$(git_lock_why)"; fi
        return 0
      fi
      return 1
    }
    # (0.18.4) VERSION waits for the save, so a reason that never ends would
    # have the wiki asking for this update for ever. There are two such kinds,
    # and neither stops the save of the rest.
    # One: a folder this history cannot hold, since it is a link to another
    # place, or has a history of its own. Told once for each folder.
    ELSEWHERE=()
    kept_elsewhere() {
      # kept_elsewhere <path>
      local d="$1" e why=""
      while :; do
        if [[ -L "$d" && -d "$d" ]]; then why=link
        elif [[ -d "$d" && -e "$d/.git" ]]; then
          # unless this history holds the files in it all the same
          e="$(git ls-files -- "$d" 2>/dev/null | sed -n 1p)"
          if [[ "$e" != "$d/"* && "$e" != "\"$d/"* ]]; then why=own; fi
        fi
        if [[ -n "$why" ]]; then break; fi
        if [[ "$d" != */* ]]; then return 1; fi
        d="${d%/*}"
      done
      for e in ${ELSEWHERE[@]+"${ELSEWHERE[@]}"}; do
        if [[ "$e" == "$why $d" ]]; then return 0; fi
      done
      ELSEWHERE+=("$why $d")
    }
    # Two: one file git will not take, where git itself can save. It may want a
    # program this Mac does not have, or be told to leave that part alone.
    git_can_save() {
      printf 'moblee %s %s\n' "$$" "$(date +%s)" | git hash-object -w --stdin >/dev/null 2>&1 \
        && git update-index --force-write-index >/dev/null 2>&1
    }
    UNTAKEN=()
    UNTAKEN_SAID=""
    one_by_one() {
      # one_by_one <path> : what has changed in it, each by itself. LEAVE is set.
      local f said
      git_can_save || return 1
      while IFS= read -r -d '' f; do
        if said="$(git add -A -- ":(literal)$f" 2>&1)"; then continue; fi
        if a_lock_did_it "$said"; then return 1; fi
        UNTAKEN+=("$f")
        UNTAKEN_SAID="${UNTAKEN_SAID:-$said}"
        THEIRS+=("$f")   # left out of the save itself, as the owner's are
      done < <(git ls-files -z -m -o --exclude-standard -- "$1" ${LEAVE[@]+"${LEAVE[@]}"} 2>/dev/null)
    }
    untaken() {
      local f
      for f in ${UNTAKEN[@]+"${UNTAKEN[@]}"}; do
        if [[ "$f" == "$1" ]]; then return 0; fi
      done
      return 1
    }
    # stage <path> : fails where the save is not to name it. A path git is told
    # to ignore is no failure. Any other is tried once more, when a lock that has
    # just appeared is gone, and is then remembered. The first to fail settles
    # it, so a lock that stays is waited for once and not for each path.
    ADD_FAILED=()
    stage() {
      local said
      if [[ ${#ADD_FAILED[@]} -gt 0 ]]; then return 0; fi
      if kept_elsewhere "$1"; then return 1; fi
      leave_out "$1"
      if said="$(git add -A -- "$1" ${LEAVE[@]+"${LEAVE[@]}"} 2>&1)"; then return 0; fi
      if git check-ignore -q -- "$1" 2>/dev/null; then return 0; fi
      a_lock_did_it "$said" || true
      if git_lock_gone && said="$(git add -A -- "$1" ${LEAVE[@]+"${LEAVE[@]}"} 2>&1)"; then return 0; fi
      if ! a_lock_did_it "$said"; then
        LOCK_WHY=""
        if one_by_one "$1"; then
          if untaken "$1"; then return 1; fi
          return 0
        fi
      fi
      ADD_FAILED+=("$1")
    }
    # Only what the update touched is committed; the owner's own uncommitted
    # work stays uncommitted, for them and their Claude to commit as they see fit.
    # One path per git add: a single missing path makes git stage nothing at all.
    # wiki/Index.md is left out of the list below on purpose, since it may hold
    # the owner's own uncommitted edits; a learning-path line added there is
    # committed with them. (v0.9) It goes in further down in one case only: it
    # was clean before the starting memories step, and that step changed it.
    # (v0.9) AGENTS.md sits beside CLAUDE.md: whichever of the two exists is
    # staged (-L as well, since AGENTS.md may be a link), and so is the page
    # the starting memories are written to for ChatGPT.
    # The commit names its paths, so anything else the owner had staged stays
    # staged for their own commit and is not swept into this one.
    #
    # (v0.9.1) scripts/orient-extras.sh is the owner's from the moment it lands.
    # The list below names the whole scripts folder, so every update committed
    # whatever the owner had written in it, under "moblee: updated from X to Y".
    # Any run but the one that laid it down leaves it out. That run does commit
    # its own stub: see the step that lays it down, further up this file.
    if [[ $EXTRAS_ADDED -eq 0 ]]; then THEIRS+=(scripts/orient-extras.sh); fi
    COMMIT_PATHS=()
    for p in scripts dashboard VERSION CLAUDE.md AGENTS.md .gitignore .claude wiki/Identity.md "wiki/Wiki Operations/Moblee Learning Path.md" "wiki/Wiki Operations/Habits and Tools.md" "wiki/Wiki Operations/Assistant Memory.md" "Daily Notes/_TEMPLATE.md"; do
      # in a wiki for Claude alone, an AGENTS.md that is a file of its own is the
      # owner's, kept for some other tool, and is left for them to commit
      if [[ "$p" == "AGENTS.md" && "$ASSISTANT" == "claude" && ! -L "$p" ]]; then continue; fi
      if [[ -e "$p" ]] && kept_elsewhere "$p"; then continue; fi
      # (v0.9.1) the Daily Notes template goes in only when this run added it,
      # so an owner's own notes folder is never swept into Moblee's commit
      # (0.16.0) or when it gained the Plan's two parts and was clean beforehand
      if [[ "$p" == "Daily Notes/_TEMPLATE.md" && $DAILY_NOTES_ADDED -eq 0 && $PLAN_PARTS_ADDED -eq 0 ]]; then continue; fi
      # a rules file renamed while it held the owner's uncommitted changes is
      # left, under both names, for the owner's own next commit
      if [[ $RULES_DIRTY -eq 1 && ( "$p" == "CLAUDE.md" || "$p" == "AGENTS.md" ) ]]; then continue; fi
      # (v0.9.1) a page the owner had uncommitted work in before this run is
      # theirs, and stays theirs; if the update also wrote to it, say so
      if SUM_BEFORE="$(owner_dirty_sum "$p")"; then
        if [[ "$(cksum < "$p" 2>/dev/null || true)" != "$SUM_BEFORE" ]]; then
          echo "   $p held changes of yours that were not yet committed, so what this update added to it"
          echo "   is left for your own next commit, with those changes; nothing of yours was committed."
          diary "    $p held uncommitted changes of the owner's; what the update added was left for their own commit"
        fi
        continue
      fi
      if pre_dirty "$p"; then continue; fi   # the owner's; named to them below
      if [[ -e "$p" || -L "$p" ]]; then
        # named in the commit only if git now knows it: a path git ignores
        # would otherwise make the whole commit fail
        if stage "$p" && git ls-files --error-unmatch -- "$p" >/dev/null 2>&1; then COMMIT_PATHS+=("$p"); fi
      fi
    done
    # AGENTS.md renamed above, its own commit not made and the link not made
    # either: the old name's removal belongs in this commit with the new name
    if [[ $RULES_RENAMED -eq 1 && $RULES_DIRTY -eq 0 && ! -e AGENTS.md && ! -L AGENTS.md ]] && ! git diff --cached --quiet -- AGENTS.md 2>/dev/null; then
      COMMIT_PATHS+=("AGENTS.md")
    fi
    # (v0.9) the Index, where the starting memories step added its link and the
    # owner had no uncommitted work of their own in it beforehand
    if [[ $INDEX_SEEDED -eq 1 && -e wiki/Index.md ]]; then
      if stage wiki/Index.md && git ls-files --error-unmatch -- wiki/Index.md >/dev/null 2>&1; then COMMIT_PATHS+=("wiki/Index.md"); fi
    fi
    # (v0.9.4) the four reference pages, and only the ones THIS run laid down.
    # Once a page exists it is the owner's and the assistant's to add to, and a
    # later addition of theirs is never carried into "moblee: updated from X to
    # Y": the same care the starting-memories page has had since v0.9.
    # (v0.9.6) All four, not only those this run laid down: a run stopped
    # before its commit left them untracked, and the next run, finding them
    # present, never committed them. A page the owner has uncommitted work in
    # is still left for them.
    # (0.16.0) and the page of what the wiki can do, which the update writes
    # whole each time; the Mail Pass page only on the run that added it, or
    # (0.18.4) that gave it newer wording.
    TOUR_PAGES=("wiki/Wiki Operations/What Your Wiki Can Do.md")
    if [[ $MAIL_PASS_ADDED -eq 1 || $MAIL_PASS_REFRESHED -eq 1 ]]; then TOUR_PAGES+=("wiki/Wiki Operations/Mail Pass.md"); fi
    for p in "wiki/Wiki Operations/Wiki Conventions.md" "wiki/Wiki Operations/Git and Commits.md" "wiki/Wiki Operations/Tools and Connections.md" "wiki/Wiki Operations/Readwise.md" "${TOUR_PAGES[@]}"; do
      if owner_dirty_sum "$p" >/dev/null; then continue; fi
      if [[ -e "$p" ]]; then
        if stage "$p" && git ls-files --error-unmatch -- "$p" >/dev/null 2>&1; then COMMIT_PATHS+=("$p"); fi
      fi
    done
    # (v0.9.4) the record of which starting notes the owner has taken out, which
    # the seeding step writes into the vault. The updater creates it, so the
    # updater commits it; left untracked it would sit in the owner's wiki as a
    # change they never made, which is the fault v0.9.2 fixed for the Index.
    if [[ -e ".moblee/seed-state.json" ]]; then
      if stage ".moblee/seed-state.json" && git ls-files --error-unmatch -- ".moblee/seed-state.json" >/dev/null 2>&1; then
        COMMIT_PATHS+=(".moblee/seed-state.json")
      fi
    fi
    # the starter pages the updater dated, where the owner had no uncommitted work of their own
    for p in ${STAMP_CLEAN[@]+"${STAMP_CLEAN[@]}"}; do
      if [[ -e "$p" ]]; then
        if stage "$p" && git ls-files --error-unmatch -- "$p" >/dev/null 2>&1; then COMMIT_PATHS+=("$p"); fi
      fi
    done
    # (0.18.4) whatever an update that could not be saved left, still as it left
    # it: the pages above among it, which are otherwise named only by the run
    # that writes them
    for p in ${LEFT_PATHS[@]+"${LEFT_PATHS[@]}"}; do
      if [[ $RULES_DIRTY -eq 1 && ( "$p" == "CLAUDE.md" || "$p" == "AGENTS.md" ) ]]; then continue; fi
      # a rename is saved whole or not at all: the old name is never taken out
      # of the history while the new one is left for the owner
      if [[ "$p" == "AGENTS.md" && ! -e "$p" && ! -L "$p" ]] && ! left_by_update CLAUDE.md; then continue; fi
      if [[ -e "$p" || -L "$p" ]] || git ls-files --error-unmatch -- "$p" >/dev/null 2>&1; then
        if ! stage "$p"; then continue; fi
      fi
      # known to git now, or gone from it since the last save
      if git ls-files --error-unmatch -- "$p" >/dev/null 2>&1 || git cat-file -e "HEAD:$p" 2>/dev/null; then
        COMMIT_PATHS+=("$p")
      fi
    done
    # (v0.9.6) Paths the owner had uncommitted work in before this run are
    # theirs. What the update wrote into them is left with their work for their
    # own next commit, and they are told.
    leave_out ${COMMIT_PATHS[@]+"${COMMIT_PATHS[@]}"}
    COMMIT_PATHS+=(${LEAVE[@]+"${LEAVE[@]}"})
    for q in ${PRE_DIRTY[@]+"${PRE_DIRTY[@]}"}; do
      echo "   $q held changes of yours that were not yet committed, so it is left for your own"
      echo "   next commit, with anything this update added to it; nothing of yours was committed."
      diary "    $q held uncommitted work of the owner's; left out of the update's commit"
    done
    # (0.18.4) Something git would not take in. A commit without it would put
    # the new version number in the history with part of the update missing, so
    # none is made, and it is said the way a refused commit is.
    if [[ ${#ADD_FAILED[@]} -gt 0 ]]; then
      WHY="${LOCK_WHY:-${ADD_FAILED[0]}, or something in it, could not be added to the history}"
      printf '@why %s\n' "$WHY" > "$COMMIT_REFUSED" 2>/dev/null || true
      exit 0
    fi
    for q in ${ELSEWHERE[@]+"${ELSEWHERE[@]}"}; do
      if [[ "$q" == "link "* ]]; then
        echo "   ${q#* }/ is a link to a folder kept somewhere else, so what is in it is not kept in this"
      else
        echo "   ${q#* }/ has a history of its own, so what is in it is not kept in this"
      fi
      echo "   wiki's history. What this update changed there is in place."
      diary "    ${q#* }/ is kept outside this wiki's history (${q%% *}); what the update changed there is not in its save"
    done
    if [[ ${#UNTAKEN[@]} -gt 0 ]]; then
      echo "   git would not take these into the wiki's history. They are in place, but not saved there:"
      for q in "${UNTAKEN[@]}"; do
        echo "     - $q"
        diary "    $q: git would not take it in; left out of the update's save"
      done
      echo "   The rest of the update is saved without them. Tell $ASSISTANT_LABEL what git said:"
      printf '%s\n' "$UNTAKEN_SAID" | sed 's/^/     | /'
    fi
    # (v0.9.6) The app's queue file, where git is already keeping it. The line
    # added to .gitignore above does nothing for a file git already tracks, and
    # a wiki whose assistant commits everything has been tracking this one since
    # it first appeared, so it went on showing as changed every time the app
    # used it. It stops being tracked in a commit of its own, made from a
    # scratch copy of the index holding only what HEAD holds, so nothing the
    # owner has staged goes with it and the file itself is never moved or
    # touched. A commit that names its paths could not do this: it reads them
    # from the disk, and would put the file straight back.
    QUEUE_FILE=".moblee/requests.json"
    if git rev-parse -q --verify HEAD >/dev/null 2>&1 \
       && git ls-files --error-unmatch -- "$QUEUE_FILE" >/dev/null 2>&1 \
       && git check-ignore -q --no-index -- "$QUEUE_FILE" 2>/dev/null; then
      SCRATCH_INDEX="$(git rev-parse --git-dir)/moblee-untrack-index"
      OLD_HEAD="$(git rev-parse HEAD)"
      if GIT_INDEX_FILE="$SCRATCH_INDEX" git read-tree HEAD \
         && GIT_INDEX_FILE="$SCRATCH_INDEX" git rm --cached -q -- "$QUEUE_FILE" >/dev/null 2>&1 \
         && NEW_TREE="$(GIT_INDEX_FILE="$SCRATCH_INDEX" git write-tree)" \
         && NEW_COMMIT="$(git commit-tree "$NEW_TREE" -p "$OLD_HEAD" -m "moblee: the app's queue file is no longer kept in git")" \
         && git update-ref -m "moblee: queue file untracked" HEAD "$NEW_COMMIT" "$OLD_HEAD"; then
        git rm --cached -q -- "$QUEUE_FILE" >/dev/null 2>&1 || true
        echo "   git no longer keeps .moblee/requests.json, the app's own list; the file is where it was"
        diary "    stopped git keeping .moblee/requests.json; the file itself untouched"
      fi
      rm -f -- "$SCRATCH_INDEX"
    fi
    if [[ ${#COMMIT_PATHS[@]} -eq 0 ]] || git diff --cached --quiet -- "${COMMIT_PATHS[@]}"; then
      if [[ "$OLD_VERSION" == "$NEW_VERSION" ]]; then
        echo "   already at $NEW_VERSION; nothing to change"
      else
        echo "   nothing new to commit"
      fi
    else
      # (v0.9.1) A refused commit used to be reported and then forgotten: the
      # step was marked done, the diary said the update had finished, and the
      # check-up agreed, while the owner was left with the update staged and
      # never committed. It happened to a real owner on 21 September 2026, whose
      # CLAUDE.md had grown past the commit gate's size cap. The subshell cannot
      # set a variable the rest of the script will see, so it leaves a note.
      # (0.18.4) A lock that appears just here is waited for once, and is told
      # as the lock it is: the gate has refused nothing.
      close_it() { git commit --quiet -m "moblee: updated from $OLD_VERSION to $NEW_VERSION$STAMP_NOTE" -- "${COMMIT_PATHS[@]}" 2>&1; }
      SAID=""; CLOSED=0
      if SAID="$(close_it)"; then CLOSED=1
      elif [[ "$SAID" == *".lock': File exists"* ]] && a_lock_did_it "$SAID"; then
        if git_lock_gone && SAID="$(close_it)"; then CLOSED=1; fi
      fi
      if [[ -n "$SAID" && ( $CLOSED -eq 1 || -z "$LOCK_WHY" ) ]]; then printf '%s\n' "$SAID"; fi
      if [[ $CLOSED -eq 1 ]]; then
        echo "   committed: moblee: updated from $OLD_VERSION to $NEW_VERSION"
      elif [[ -n "$LOCK_WHY" ]]; then
        printf '@why %s\n' "$LOCK_WHY" > "$COMMIT_REFUSED" 2>/dev/null || true
      else
        echo "   the closing commit was refused; the update is staged but not committed"
        # the files by name, so that the number told is of files
        git diff --cached --name-only -- "${COMMIT_PATHS[@]}" > "$COMMIT_REFUSED" 2>/dev/null || true
        if [[ ! -s "$COMMIT_REFUSED" ]]; then printf '%s\n' "${COMMIT_PATHS[@]}" > "$COMMIT_REFUSED" 2>/dev/null || true; fi
      fi
    fi
    # (0.18.4) Looked at once more, so that nothing of Moblee's is called saved
    # when it is not. What has been told above is not told again.
    if [[ ! -s "$COMMIT_REFUSED" ]]; then
      while IFS= read -r -d '' q; do
        q="${q#* }"
        if ! not_the_owners "$q" || untaken "$q" || kept_elsewhere "$q"; then continue; fi
        echo "   $q is in place, but is not saved in the wiki's history yet."
        diary "    $q: still not in the history after the update's save"
      done < <(changed_now)
    fi
  )
fi
# (0.18.3) The copy of the wiki's history outside the wiki
# (~/Library/Application Support/Moblee/history/): the first one for a wiki
# updated to 0.18.3, brought up to date for any other. Every later commit
# refreshes it. It never stops the update: one that cannot be made now is made
# at the next save, and the check-up says so meanwhile (F77).
# Judged by the script's last line, not its exit: one that was skipped, or
# found another refresh running, exits 0 having made no copy. (0.18.4) "busy"
# is that other refresh, the one the save just above began: the copy is being
# made as this is asked, and is there a moment later.
if [[ -f "$SCRIPT_DIR/history-copy.py" && -d "$VAULT/.git" ]]; then
  HISTORY_OUT="$(python3 "$SCRIPT_DIR/history-copy.py" --vault "$VAULT" 2>/dev/null)" || true
  HISTORY_SAID="$(printf '%s\n' "$HISTORY_OUT" | tail -n 1)"
  HISTORY_WHY="$(printf '%s\n' "$HISTORY_OUT" | sed -n -e "s/^No copy of the wiki's history was made: //p" -e "s/^The copy of the wiki's history could not be refreshed: //p" | head -n 1)"
  HISTORY_WHY="${HISTORY_WHY%.}"
  case "$HISTORY_SAID" in
    "@@moblee-history copied"|"@@moblee-history unchanged")
      echo "   a copy of the wiki's history is kept outside the wiki, refreshed after every save"
      diary "history copy: brought up to date outside the wiki" ;;
    "@@moblee-history busy")
      echo "   the copy of the wiki's history that is kept outside the wiki is being brought up to date now"
      diary "history copy: being brought up to date outside the wiki at this moment" ;;
    *)
      echo "   the copy of the wiki's history outside the wiki was not made this time: ${HISTORY_WHY:-it did not say why}."
      echo "   The next save tries again. (The update itself is fine.)"
      diary "history copy: NOT made this time (${HISTORY_WHY:-it did not say why}); the next save tries again" ;;
  esac
fi

# (v0.9.1) Read the note the subshell may have left, and tell the truth about it
# everywhere the owner or their assistant might look: the step state the app
# shows, the diary the check-up reads, and the screen.
COMMIT_WAS_REFUSED=0
if [[ -n "$NOT_SAVED_WHY" ]]; then
  COMMIT_WAS_REFUSED=1
elif [[ -s "$COMMIT_REFUSED" ]]; then
  COMMIT_WAS_REFUSED=1
  # (0.18.4) a commit that was never tried leaves its reason, not a list of paths
  NOT_SAVED_WHY="$(sed -n 's/^@why //p' "$COMMIT_REFUSED")"
  REFUSED_COUNT=$(wc -l < "$COMMIT_REFUSED" | tr -d ' ')
fi
# (0.18.4) not saved, so not on the new version yet: see VERSION_WAS above. A
# wiki that had no VERSION keeps the one it was given: nothing is deleted.
if [[ $COMMIT_WAS_REFUSED -eq 1 && "$VERSION_WAS" != "." && "$VERSION_WAS" != "$(cat "$VAULT/VERSION" 2>/dev/null || true; echo .)" ]]; then
  printf '%s' "${VERSION_WAS%.}" > "$VAULT/VERSION"
  git -C "$VAULT" add -- VERSION >/dev/null 2>&1 || true
fi
# What this run could not save is in the record already, and is put there once
# more as the last look found it. After a run that was saved, the record keeps
# only what was left out of it.
if [[ $COMMIT_WAS_REFUSED -eq 1 ]]; then
  record_what_is_left
elif [[ -s "$LEFT_RECORD" ]]; then
  write_record keep_what_is_skipped
  while IFS=$'\t' read -r _sum _old q; do
    if [[ -z "$q" || ! ( -e "$VAULT/$q" || -L "$VAULT/$q" ) ]]; then continue; fi
    if left_by_update "$q"; then continue; fi   # nobody has changed it: git would not take it, and that is told
    TOLD=0
    for c in ${PRE_DIRTY[@]+"${PRE_DIRTY[@]}"}; do
      if [[ "$c" == "$q" ]]; then TOLD=1; fi   # said as the commit was made
    done
    if [[ $TOLD -eq 0 ]]; then
      echo "   $q has changed since the last update, which could not be saved, so it is left for"
      echo "   your own next save, with what that update added to it."
    fi
    diary "    $q: changed since an update that was not saved; left out of this update's commit"
  done < <(tail -n +2 "$LEFT_RECORD" 2>/dev/null)
fi

if [[ -n "$USTEP" ]]; then
  if [[ $COMMIT_WAS_REFUSED -eq 1 ]]; then
    emit "$USTEP" needs-commit
    if [[ -n "$NOT_SAVED_WHY" ]]; then
      diary "update step $USTEP_N of $USTEP_TOTAL, $USTEP: the files are in place but the closing commit was NOT MADE: $NOT_SAVED_WHY."
    else
      diary "update step $USTEP_N of $USTEP_TOTAL, $USTEP: the files are in place but the closing commit was REFUSED; $REFUSED_COUNT file(s) staged and not committed"
    fi
    USTEP_NOTES=()
  else
    ustep_close
  fi
  USTEP=""
fi
# (v0.9.2) Everything a step could not finish, said once at the end where the
# owner is actually looking, and written into the diary the check-up reads.
if [[ ${#RUN_NOTES[@]} -gt 0 ]]; then
  diary "=== $(things ${#RUN_NOTES[@]}) in this update did not finish ==="
  echo
  echo "   The update is done, but $(things ${#RUN_NOTES[@]}) in it did not finish:"
  for n in ${RUN_NOTES[@]+"${RUN_NOTES[@]}"}; do
    echo "     - $n"
    diary "    | $n"
  done
  echo "   Nothing of yours was changed by them. Tell $ASSISTANT_LABEL what it says here."
  echo
fi
if [[ $COMMIT_WAS_REFUSED -eq 1 ]]; then
  diary "=== Moblee update finished, BUT THE UPDATE IS NOT COMMITTED ==="
  echo
  echo "   One thing is not finished."
  if [[ -n "$NOT_SAVED_WHY" ]]; then
    echo "   The new files are all in place, but they could not be saved in the wiki's history:"
    echo "   $NOT_SAVED_WHY."
  else
    echo "   The new files are all in place, but the closing commit was refused,"
    echo "   so $REFUSED_COUNT file(s) are staged and not committed."
  fi
  if [[ "$NOT_SAVED_WHY" == *"run the update again"* ]]; then
    # a save that was only still running: the reason has said what to do already
    echo "   There is nothing to mend, and nothing to ask $ASSISTANT_LABEL."
    if [[ "$OLD_VERSION" != "$NEW_VERSION" ]]; then
      echo "   Until the update has been run again, your wiki goes on saying it is on version $OLD_VERSION."
    fi
  else
    echo "   Tell $ASSISTANT_LABEL: \"the Moblee update did not commit, please look and commit it\"."
    if [[ "$OLD_VERSION" != "$NEW_VERSION" ]]; then
      echo "   Then run the update again. It finishes the job, and until it has, your wiki goes on"
      echo "   saying it is on version $OLD_VERSION."
    fi
  fi
  echo
else
  diary "=== Moblee update finished ==="
fi
# (v0.9) An install of this wiki that stopped part-way has now been finished by
# the updater, so its note is closed. Left open, a later run of the installer
# would take the wiki for one still being made and finish it "from the top".
IN_PROGRESS="$HOME/.config/moblee/in-progress"
if [[ -f "$IN_PROGRESS" ]] && ! grep -q "^finished " "$IN_PROGRESS" 2>/dev/null; then
  IN_PROGRESS_VAULT="$(head -1 "$IN_PROGRESS" 2>/dev/null || true)"
  # the same folder, however the two were written
  if [[ -n "$IN_PROGRESS_VAULT" ]] && [[ "$IN_PROGRESS_VAULT" == "$VAULT" || "$IN_PROGRESS_VAULT" -ef "$VAULT" ]]; then
    echo "finished $(date '+%Y-%m-%d %H:%M') (by the updater)" >> "$IN_PROGRESS" 2>/dev/null || true
    diary "the unfinished-install note for this wiki was closed"
  fi
fi
# A take-over of this wiki that stopped part-way has now been finished by an
# ordinary update, so its note is closed and the app stops asking about it.
# (A take-over closes its own note, after its last steps.) (0.18.1) The note
# stays for good, so this runs only while it says something is unfinished, and
# existing-wiki.py looks for that first too: with nothing to finish it says
# nothing, rather than "This has to be started by the owner" to an update the
# assistant ran.
if [[ "$TAKING_OVER" != "1" && -f "$HOME/.config/moblee/adopt-pending" && -f "$SCRIPT_DIR/existing-wiki.py" ]] \
   && grep -Eq '"state"[[:space:]]*:[[:space:]]*"(pending|set-aside)"' "$HOME/.config/moblee/adopt-pending" 2>/dev/null; then
  python3 "$SCRIPT_DIR/existing-wiki.py" note-finished --vault "$VAULT" || true
fi
if [[ $PROGRESS -eq 1 ]]; then
  # (v0.9.1) The run-level signal must agree with the step that just spoke. It
  # used to say done/ok unconditionally, moments after the closing step had
  # reported needs-commit, so the app heard "finished" last and showed the owner
  # a green screen over an update that was never committed. The whole point of
  # the state below is that the app can tell the difference.
  if [[ $COMMIT_WAS_REFUSED -eq 1 ]]; then
    printf '@@moblee {"step":"done","state":"needs-commit","n":%d,"of":%d}\n' "$USTEP_TOTAL" "$USTEP_TOTAL"
  else
    printf '@@moblee {"step":"done","state":"ok","n":%d,"of":%d}\n' "$USTEP_TOTAL" "$USTEP_TOTAL"
  fi
fi

echo ""
echo "==================================================================="
if [[ $COMMIT_WAS_REFUSED -eq 1 ]]; then
  echo "  The files of $NEW_VERSION are in place, but the update is not finished."
else
  echo "  Updated to $NEW_VERSION."
fi
echo "==================================================================="
echo ""
echo "Your wiki's content was not touched."
# (v0.9.2) Named only when there is something in it. The folder is made by the
# first thing that copies into it, so a run that replaced nothing leaves no
# folder at all, and the banner was sending owners to one that was not there.
if [[ -d "$BACKUP" ]] && [[ -n "$(ls -A "$BACKUP" 2>/dev/null)" ]]; then
  echo "Everything it replaced was kept at:"
  echo "  $BACKUP"
fi
echo ""
# ----- (0.18.3) things built for the phone before the phone link had a key ----
# A thing's own server is copied into apps/<name>/ when it is built, and an
# update never changes a thing's files, so one built for the phone before
# 0.18.3 still answers anyone on the network the phone uses, once a phone
# route is chosen (only then does it listen beyond the Mac). It is named here,
# and the assistant gives it the new server and its key on the owner's word
# (the build skill, step 10). Nothing is changed by this.
OLD_REACH=()
for _manifest in "$VAULT"/apps/*/app.json; do
  [[ -f "$_manifest" && -f "$HOME/.config/moblee/reach.json" ]] || continue
  _thing="${_manifest%/app.json}"
  if grep -Eq '"reach"[[:space:]]*:[[:space:]]*true' "$_manifest" \
     && [[ -f "$_thing/server.py" ]] && ! grep -q 'REACH_KEY_FILE' "$_thing/server.py"; then
    # The thing's own title from its app.json; the folder's name if it has none.
    _title="$(python3 -c 'import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
print(str(m.get("title") or "").strip() if isinstance(m, dict) else "")' "$_manifest" 2>/dev/null || true)"
    OLD_REACH+=("${_title:-${_thing##*/}}")
  fi
done
if [[ ${#OLD_REACH[@]} -gt 0 ]]; then
  _reach_names=""
  for _n in "${OLD_REACH[@]}"; do _reach_names="${_reach_names:+$_reach_names, }$_n"; done
  echo "One thing worth knowing about what you open from your phone."
  echo ""
  echo "  Built to open from your phone before this version: $_reach_names."
  echo "  Until given a key, each opens for anything on the network your phone uses"
  echo "  to reach this Mac. On Tailscale that is only your own devices; on a home"
  echo "  network or a router's remote access it is everyone on it. From this"
  echo "  version a phone link carries a key. Nothing has been changed yet."
  echo "  Ask $ASSISTANT_LABEL: \"give my phone things their key\". You are then given"
  echo "  the address of each one's phone page, to open on this Mac for the new link."
  echo "  Your old bookmark stops working until you open the new link once on the phone."
  echo ""
  diary "$(things ${#OLD_REACH[@]}) built for the phone still had the server from before the phone key; the owner was told"
fi
# ----- the wiki is somewhere macOS will not let jobs read (v0.9.1) ------------
# The installer warns about this while the location can still be typed again.
# An owner already in one of these folders never sees that warning, because
# they run the updater and not the installer — and that is exactly the owner
# this warning was written for: the fault was found on the wiki of a man whose
# nightly reminder had almost certainly never run once, unnoticed for five days.
# Nothing is moved: relocating a person's wiki would break their Obsidian vault,
# their recorded path and anything pointing at the old one, and moving an
# owner's files without asking is the fault this version exists to remove. So
# it is said plainly, at the end, where the last thing read is the thing done.
for _protected in Desktop Documents Downloads; do
  if [[ "$VAULT" == "$HOME/$_protected" || "$VAULT" == "$HOME/$_protected/"* ]]; then
    echo "One thing worth knowing about where your wiki lives."
    echo ""
    echo "  It is inside your $_protected folder, which macOS protects. Anything"
    echo "  Moblee runs on a schedule cannot read files there, so it fails and"
    echo "  says nothing: the evening lesson reminder, the weekly health check,"
    echo "  and anything else you have put on a schedule. They may never have run."
    echo ""
    echo "  Moving the wiki out of $_protected fixes it, to somewhere like ~/Wiki."
    echo "  Nothing here has moved it: that is yours to decide."
    echo "  Ask $ASSISTANT_LABEL: \"my wiki is in $_protected, walk me through moving it\"."
    echo ""
    diary "the wiki is under ~/$_protected, where macOS blocks scheduled jobs; the owner was told (F29)"
    break
  fi
done
# ----- the step only the owner can take (v0.9) --------------------------------
if [[ $TRUST_NEEDED -eq 1 ]]; then
  echo "One step is yours alone. Until it is done, the delete guard does not run"
  echo "in ChatGPT:"
  print_trust_steps "  "
  echo ""
fi
# ----- the checklist (v0.6; from v0.7 nothing is ticked in advance) ----------
# The usual way to choose extras is now the "get me started" conversation with
# Claude in the vault, which asks how the owner works and gives them a command
# that opens the checklist with the fitting items ticked. It can still be
# opened here by owners who would rather choose alone.
if [[ -f "$SCRIPT_DIR/moblee-setup.py" ]]; then
  case "$ASSISTANT" in
    chatgpt)
      echo "To carry on: open ChatGPT and, from its File menu, choose Open Folder and"
      echo "pick your wiki folder. Make sure Work is chosen at the top of the window,"
      echo "and not Chat, before you type."
      echo "Then say: get me started (if you have never done it)."
      echo "Moblee's optional extras (Calendar, Mail, Google, videos and the rest) are"
      echo "set up for Claude. Moblee does not set them up for ChatGPT yet."
      echo "New in 0.17.0: dictation works with ChatGPT too. You talk, and your words"
      echo "are typed in any app. In the Moblee app, press Add more, then"
      echo "Talk instead of typing (Handy)."
      ;;
    both)
      echo "New in this version: your assistant can suggest which extras suit you. Open"
      echo "Claude or ChatGPT in your wiki (for ChatGPT: open ChatGPT and, from its File"
      echo "menu, choose Open Folder and pick your wiki folder; make sure Work is chosen"
      echo "at the top of the window, and not Chat, before you type) and say: review my"
      echo "setup (or, if you have never done it, get me started). It asks how you use"
      echo "your Mac, suggests only what fits and gives you one command to install it."
      echo "The extras it installs are set up for Claude; Moblee does not set them"
      echo "up for ChatGPT yet, except dictation (new in 0.17.0), which works with both."
      ;;
    *)
      echo "New in this version: Claude can suggest which extras suit you. Open Claude"
      echo "in your wiki and say: review my setup (or, if you have never done it,"
      echo "get me started). It asks how you use your Mac, suggests only what fits"
      echo "and gives you one command to install it."
      ;;
  esac
  # (v0.9) the checklist's items are set up for Claude, so it is not offered to
  # an owner who uses ChatGPT alone
  if [[ -t 0 && "$ASSISTANT" != "chatgpt" ]]; then
    read -r -p "Would you rather choose from the full checklist yourself now? [y/N]: " OPEN_SETUP || OPEN_SETUP="n"  # no answer: do not open
    if [[ "$OPEN_SETUP" =~ ^[Yy]$ ]]; then
      MOBLEE_VAULT="$VAULT" python3 "$SCRIPT_DIR/moblee-setup.py" \
        || echo "  (the checklist stopped early; run it again to carry on)"
    fi
  fi
  echo ""
fi

case "$ASSISTANT" in
  chatgpt) echo "Next time you open your wiki in ChatGPT, say: orient" ;;
  both)    echo "Next time you open Claude Code or ChatGPT in the vault, say: orient" ;;
  *)       echo "Next time you open Claude Code in the vault, say: orient" ;;
esac
echo ""
