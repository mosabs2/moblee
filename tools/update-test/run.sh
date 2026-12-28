#!/usr/bin/env bash
# run.sh — run the real updater end to end against throwaway wikis and check
# what it actually did.
#
#   bash tools/update-test/run.sh            # every case
#   bash tools/update-test/run.sh refused    # one case by name
#
# Why this exists. Until 23 September 2026 the pack had no way to run
# scripts/update.sh from start to finish outside a real person's Mac, so every
# change to it was tested a piece at a time and shipped on reasoning. The faults
# fixed in v0.9.1 were all found by an owner after release, on their own wiki,
# which is the most expensive place to find them. A release that touches the
# updater runs this first.
#
# SAFETY. The updater writes to the HOME it is given: ~/.claude/skills,
# ~/.config/moblee, ~/.codex. On a machine where ~/.claude/skills is a symlink
# into a live vault, running it with a real HOME would overwrite real skills.
# Every case here therefore runs with HOME set to a throwaway directory under
# TMPDIR, and the script refuses to start if that is not so. Nothing outside
# that directory is written or removed.
#
# The wikis under test are built by copying fixtures/old-wiki, so the shapes
# being tested can be read as files rather than dug out of this script.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_ROOT="$(cd "$HERE/../.." && pwd)"
FIXTURES="$HERE/fixtures"
WANT="${1:-all}"
# (0.17.0) TMPDIR on a Mac ends with a slash. Python writes the home folder
# with one slash where the shell would write two, so the scratch folder is
# named with one, or a path the installer wrote is never found as written.
SCRATCH_BASE="${TMPDIR:-/tmp}"
SCRATCH_BASE="${SCRATCH_BASE%/}"
ROOT="$SCRATCH_BASE/moblee-update-test-$(date '+%Y%m%d-%H%M%S')"
PASS=0; FAIL=0; FAILED=()
CASE="(none)"

red()   { printf '\033[31m%s\033[0m\n' "$*"; }
green() { printf '\033[32m%s\033[0m\n' "$*"; }
ok()    { PASS=$((PASS+1)); printf '    ok    %s\n' "$*"; }
bad()   { FAIL=$((FAIL+1)); FAILED+=("$CASE: $*"); red "    FAIL  $*"; }

has()     { if grep -qF -- "$2" "$1" 2>/dev/null; then ok "$3"; else bad "$3 — not in $(basename "$1"): $2"; fi; }
hasnt()   { if grep -qF -- "$2" "$1" 2>/dev/null; then bad "$3 — unexpectedly present: $2"; else ok "$3"; fi; }
isfile()  { if [[ -f "$1" ]]; then ok "$2"; else bad "$2 — missing: $1"; fi; }
same()    { if [[ "$1" == "$2" ]]; then ok "$3"; else bad "$3 — expected [$2], got [$1]"; fi; }

# make_wiki <home> <sandbox> [fixture] — a wiki as it stands before an update.
# The fixture defaults to old-wiki, a stub of a rules file that says little. Pass
# old-wiki-0.9.3 for a wiki whose CLAUDE.md is the real v0.9.3 template, word for
# word as it shipped: the section engine added in v0.9.4 only touches a section
# whose body matches something Moblee shipped, so a stub proves nothing about it.
make_wiki() {
  local home="$1" sbx="$2" fixture="${3:-old-wiki}"
  mkdir -p "$sbx" "$home/.config/moblee"
  cp -R "$FIXTURES/$fixture/." "$sbx/"
  mkdir -p "$sbx/raw" "$sbx/wiki/Wiki Operations"
  ( cd "$sbx" && git init -q && git config user.email t@example.com && git config user.name Test \
      && git add -A && git commit -qm "the owner's wiki before the update" ) >/dev/null 2>&1
  printf '%s\n' "$sbx" | tee "$home/.config/moblee/vault-path" >/dev/null
}

# run_update <home> <sandbox> [args...] — runs the updater and sets RC.
#
# stdin comes from /dev/null, and that is not a detail. The updater asks three
# questions (the weekly health check, the learning path, the checklist) and is
# written to take its default when input ends. Left attached to a terminal it
# waits for an answer for ever, and because output was redirected the question
# was invisible: the run simply appeared to hang after printing the case name.
# That is what the first run of this rig did on 23 September 2026.
#
# It sets a variable rather than echoing the exit code, and that is deliberate.
# Called as rc=$(run_update …) the command substitution waits for every writer
# to the pipe to finish, and the background timeout below is one of them: the
# rig then sat silent for the whole timeout after the updater had already
# finished, which looked exactly like the hang it was meant to catch. Setting a
# variable keeps it out of a subshell entirely. (Found on 23 September 2026,
# twice in one afternoon, by the owner watching a cursor not blink.)
#
# The updater's own progress is shown as it happens as well as captured, so a
# real hang is obvious: the last line printed says which step it stopped on.
UPDATE_TIMEOUT="${UPDATE_TIMEOUT:-240}"
RC=0
run_update() {
  local home="$1" sbx="$2"; shift 2
  ( cd "$PACKAGE_ROOT" && HOME="$home" bash scripts/update.sh "$sbx" "$@" ) \
    < /dev/null 2>&1 | tee "$home/update-output.txt" | sed 's/^/      | /' &
  local pid=$!
  # The killer must not hold the pipeline open, hence its own redirection, and
  # it is disowned so that the shell does not print "Terminated: 15" every time
  # the timeout is cancelled, which it is on every ordinary run.
  ( sleep "$UPDATE_TIMEOUT"; kill -9 "$pid" 2>/dev/null ) >/dev/null 2>&1 &
  local killer=$!
  disown "$killer" 2>/dev/null
  wait "$pid"; RC=$?
  kill "$killer" >/dev/null 2>&1
  if [[ $RC -ge 128 ]]; then
    bad "the updater did not finish within ${UPDATE_TIMEOUT}s and was stopped"
  fi
}

start() {
  CASE="$1"
  HOME_DIR="$ROOT/$CASE/home"; SBX="$ROOT/$CASE/wiki"
  mkdir -p "$HOME_DIR" "$SBX"
  printf '\n  %s\n' "$CASE"
}

wanted() { [[ "$WANT" == "all" || "$WANT" == "$1" ]]; }

[[ "$ROOT" == "$SCRATCH_BASE/"* ]] || { red "refusing: scratch dir is not under TMPDIR"; exit 2; }

# --------------------------------------------------------------------------
# An ordinary update: it runs, it commits, it says so, and it leaves the
# owner's own content alone.
case_happy() {
  start happy
  make_wiki "$HOME_DIR" "$SBX"
  run_update "$HOME_DIR" "$SBX"; local rc=$RC
  same "$rc" "0" "the updater exits cleanly"
  same "$(cat "$SBX/VERSION")" "$(cat "$PACKAGE_ROOT/VERSION")" "the wiki is on the new version"
  has   "$HOME_DIR/.config/moblee/install-diary.txt" "=== Moblee update finished ===" "the diary records a finish"
  has   "$HOME_DIR/.config/moblee/install-diary.txt" "  wiki: $(python3 "$PACKAGE_ROOT/scripts/wiki-place.py" "$SBX" | sed -n 2p)" "and says which wiki it was for, by its mark"
  hasnt "$HOME_DIR/.config/moblee/install-diary.txt" "NOT COMMITTED" "and does not report a refused commit"
  ( cd "$SBX" && git log -1 --format=%s ) | tee "$HOME_DIR/last-subject.txt" >/dev/null
  has   "$HOME_DIR/last-subject.txt" "moblee: updated" "the update committed itself"
  same  "$(cd "$SBX" && git status --porcelain | wc -l | tr -d ' ')" "0" "nothing is left staged"
  has   "$SBX/wiki/log.md" "the owner wrote this" "the owner's own content is untouched"
  has   "$SBX/wiki/Golf.md" "A page of the owner's own" "and so are their own pages"
  # the wiki's folder is marked as the owner's own in Claude's state file
  has   "$HOME_DIR/.claude.json" "hasTrustDialogAccepted" "the wiki's folder is marked trusted in Claude's state file"
  # (0.17.0) sending asks, and no broad runtime is allowed
  has   "$SBX/.claude/settings.local.json" '"Bash(curl:*)"' "sending asks"
  hasnt "$SBX/.claude/settings.local.json" '"Bash(python3:*)"' "the broad python3 rule is not written"
  # (v0.9.4) This fixture's rules file is nothing the v0.9.4 engine recognises,
  # so the engine rewrites none of it and removes none of it. The rules that
  # stop harm must still reach it: they only ever ADD, and a file Moblee cannot
  # read is the last one that should be left without the never-delete rule.
  has   "$SBX/CLAUDE.md" "A placeholder the updater's own patcher replaces." \
        "a rules file Moblee does not recognise keeps every word of itself"
  has   "$SBX/CLAUDE.md" "never deletes, empties or discards" "and still gains the never-delete rule"
  has   "$SBX/CLAUDE.md" "Shell commands are composed plainly" "and the shell rule"
}

# --------------------------------------------------------------------------
# The v0.9.1 fault: git refuses the closing commit, and every place that
# reports on the update must say so rather than claim a finish.
case_refused() {
  start refused
  make_wiki "$HOME_DIR" "$SBX"
  # Trip the pack's OWN commit gate, by giving the wiki a rules file past its
  # size cap — which is exactly what happened to a real owner. An earlier
  # version of this case installed a pre-commit hook of its own; the updater
  # moved it aside, as it is written to do so that only one gate runs, and the
  # case passed while testing nothing. Found by running the rig, 23 September.
  python3 "$FIXTURES/make-oversized-claude-md.py" "$SBX/CLAUDE.md" >/dev/null
  ( cd "$SBX" && git add -A && git commit -qm "the owner's rules file grows past the cap" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  local diary="$HOME_DIR/.config/moblee/install-diary.txt"
  has   "$diary" "NOT COMMITTED" "the diary says the update is not committed"
  has   "$diary" "REFUSED" "and names the refusal on the closing step"
  hasnt "$diary" "finish: done" "and does not also mark that step done"
  has   "$HOME_DIR/update-output.txt" "closing commit was refused" "the screen says so too"
  local staged; staged=$(cd "$SBX" && git diff --cached --name-only | wc -l | tr -d ' ')
  if [[ "$staged" -gt 0 ]]; then ok "the work is staged, not lost ($staged files)"; else bad "nothing staged"; fi
  # (0.18.4) not saved, so not said to be on the new version, on the disk or in
  # what the next save after a reply would take in
  same "$(cat "$SBX/VERSION")" "$(cat "$FIXTURES/old-wiki/VERSION")" "the wiki does not say it is on the new version"
  same "$(cd "$SBX" && git status --porcelain -- VERSION | wc -l | tr -d ' ')" "0" "and its version is not left for another save to take in"
  hasnt "$HOME_DIR/update-output.txt" "  Updated to" "nor does the screen"
}

# --------------------------------------------------------------------------
# The owner's own orientation checks must survive an update untouched.
case_extras() {
  start extras
  make_wiki "$HOME_DIR" "$SBX"
  run_update "$HOME_DIR" "$SBX"
  isfile "$SBX/scripts/orient-extras.sh" "the owner's extras file is created"
  has "$SBX/scripts/vault-orient-preflight.sh" "orient-extras.sh" "the preflight knows to run it"
  # (v0.9.1) The run that lays the stub down commits it, so it is in git from
  # the start and does not sit untracked in every `git status` the owner runs.
  ( cd "$SBX" && git ls-files -- scripts/orient-extras.sh ) > "$HOME_DIR/tracked.txt" 2>/dev/null
  has "$HOME_DIR/tracked.txt" "scripts/orient-extras.sh" "and the run that laid it down put it in git"
  # From here it is the owner's. What they write in it must never be carried into
  # a commit that says "moblee: updated from X to Y", which is what the closing
  # commit's `git add -A -- scripts` used to do.
  cp "$FIXTURES/owners-own-check.sh" "$SBX/scripts/orient-extras.sh"
  cp "$FIXTURES/old-wiki/VERSION" "$SBX/VERSION"
  # the VERSION is committed and the owner's check is NOT: the second update has
  # real work to do, and their edit is uncommitted when it runs, which is the case
  # the sweep used to take
  ( cd "$SBX" && git add -- VERSION && git commit -qm "back to the old version" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  has "$SBX/scripts/orient-extras.sh" "the owner wrote this check himself" \
      "and a second update leaves it exactly as they left it"
  ( cd "$SBX" && git log -1 --format=%s ) > "$HOME_DIR/last-subject.txt" 2>/dev/null
  has  "$HOME_DIR/last-subject.txt" "moblee: updated" "the second update did make a commit of its own"
  ( cd "$SBX" && git log -1 --name-only --format= ) > "$HOME_DIR/committed-files.txt" 2>/dev/null
  hasnt "$HOME_DIR/committed-files.txt" "scripts/orient-extras.sh" "and their check is not in it"
  ( cd "$SBX" && git status --porcelain -- scripts/orient-extras.sh ) > "$HOME_DIR/theirs-to-commit.txt" 2>/dev/null
  has "$HOME_DIR/theirs-to-commit.txt" "scripts/orient-extras.sh" "which is still theirs to commit"
}

# (0.12.0) The owner's own dashboard files: the chart list their assistant adds
# to, and the settings the page writes. An update that replaced dashboard/
# wholesale undid one owner's read-aloud choice.
case_dashboard_kept() {
  start dashboard_kept
  make_wiki "$HOME_DIR" "$SBX"
  run_update "$HOME_DIR" "$SBX"
  isfile "$SBX/dashboard/dashboard-charts.json" "the dashboard's chart list is laid down"
  printf '{"charts": [{"id": "mine", "title": "A chart of my own"}]}\n' > "$SBX/dashboard/dashboard-charts.json"
  printf '{"read_aloud": false}\n' > "$SBX/dashboard/settings.json"
  ( cd "$SBX" && git add -A -- dashboard && git commit -qm "my dashboard" ) >/dev/null 2>&1
  cp "$FIXTURES/old-wiki/VERSION" "$SBX/VERSION"
  ( cd "$SBX" && git add -- VERSION && git commit -qm "back to the old version" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  has "$SBX/dashboard/dashboard-charts.json" "A chart of my own" "the owner's chart list survives the refresh"
  has "$SBX/dashboard/settings.json" "read_aloud" "and so does the dashboard's settings file"
  has "$HOME_DIR/update-output.txt" "kept your own dashboard/dashboard-charts.json" "and the run says so"
  isfile "$SBX/dashboard/server.py" "while the dashboard's own code is still refreshed"
  # (0.18.4) and through an update that stops while it copies the dashboard: a
  # file of it cannot be written, then can
  printf 'an older one\n' > "$SBX/dashboard/server.py"
  chflags uchg "$SBX/dashboard/server.py"
  run_update "$HOME_DIR" "$SBX"; local stopped=$RC
  chflags nouchg "$SBX/dashboard/server.py"
  if [[ $stopped -ne 0 ]]; then ok "a dashboard file that cannot be written stops the update"; else bad "a dashboard file that cannot be written stops the update"; fi
  has "$SBX/dashboard/dashboard-charts.json" "A chart of my own" "and the owner's chart list is as it was"
  run_update "$HOME_DIR" "$SBX"
  has "$SBX/dashboard/dashboard-charts.json" "A chart of my own" "and still is after the update that finishes the job"
  if cmp -s "$PACKAGE_ROOT/dashboard/server.py" "$SBX/dashboard/server.py"; then ok "which refreshes the file that would not copy"; else bad "which refreshes the file that would not copy"; fi
}

# --------------------------------------------------------------------------
# (0.12.0) A wiki that chose memory search carries copies of its scripts under
# scripts/recall/. An update refreshes an older copy and keeps it; a wiki that
# never chose the item is left without them.
case_recall_refreshed() {
  start recall_refreshed
  make_wiki "$HOME_DIR" "$SBX"
  run_update "$HOME_DIR" "$SBX"
  if [[ -e "$SBX/scripts/recall" ]]; then bad "a wiki that never chose memory search gets no scripts/recall/"; else ok "a wiki that never chose memory search gets no scripts/recall/"; fi
  mkdir -p "$SBX/scripts/recall"
  printf '# an older recall.py\n' > "$SBX/scripts/recall/recall.py"
  cp "$PACKAGE_ROOT/extras/recall/recall-inject.py" "$SBX/scripts/recall/recall-inject.py"
  ( cd "$SBX" && git add -A -- scripts && git commit -qm "memory search chosen" ) >/dev/null 2>&1
  cp "$FIXTURES/old-wiki/VERSION" "$SBX/VERSION"
  ( cd "$SBX" && git add -- VERSION && git commit -qm "back to the old version" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  if cmp -s "$PACKAGE_ROOT/extras/recall/recall.py" "$SBX/scripts/recall/recall.py"; then ok "the older recall.py is refreshed to the pack's"; else bad "the older recall.py is refreshed to the pack's"; fi
  has "$HOME_DIR/update-output.txt" "refreshed scripts/recall/recall.py" "and the run says so"
  if [[ -x "$SBX/scripts/recall/rebuild-index.sh" ]]; then ok "the missing rebuild-index.sh is added, executable"; else bad "the missing rebuild-index.sh is added, executable"; fi
  if grep -q "refreshed scripts/recall/recall-inject.py" "$HOME_DIR/update-output.txt"; then bad "a copy already current is left alone"; else ok "a copy already current is left alone"; fi
  if ls "$HOME_DIR"/.config/moblee/backups/*/recall.py >/dev/null 2>&1 || find "$HOME_DIR" -name 'recall.py*' -path '*backup*' | grep -q .; then ok "the older copy is kept"; else bad "the older copy is kept"; fi
}

# --------------------------------------------------------------------------
# The four pages the assistant is told to write to are staged by the closing
# commit, so an owner's half-finished work on one of them was going into a
# commit message that names Moblee. The rules file and the Index already had
# this care; these did not.
case_owners_pages() {
  start owners_pages
  make_wiki "$HOME_DIR" "$SBX"
  run_update "$HOME_DIR" "$SBX"           # the first update lays Identity.md down and commits it
  isfile "$SBX/wiki/Identity.md" "the first update adds Identity.md"
  # The VERSION goes back and is COMMITTED, so the second update has real work
  # and makes a commit of its own. Without that it finds nothing to change, makes
  # no commit, and an assertion reading `git log -1` is answered by the FIRST
  # update's commit, which legitimately contains Identity.md: the case then fails
  # while the behaviour under test is correct. (Found by running it, 23 September.)
  cp "$FIXTURES/old-wiki/VERSION" "$SBX/VERSION"
  ( cd "$SBX" && git add -- VERSION && git commit -qm "back to the old version" ) >/dev/null 2>&1
  printf '\n\nThe owner was in the middle of writing this.\n' >> "$SBX/wiki/Identity.md"
  run_update "$HOME_DIR" "$SBX"
  ( cd "$SBX" && git log -1 --format=%s ) > "$HOME_DIR/last-subject.txt" 2>/dev/null
  has "$HOME_DIR/last-subject.txt" "moblee: updated" "the second update makes a commit of its own"
  ( cd "$SBX" && git log -1 --name-only --format= ) > "$HOME_DIR/committed-files.txt" 2>/dev/null
  hasnt "$HOME_DIR/committed-files.txt" "wiki/Identity.md" "a page the owner had half-written is not in it"
  has "$SBX/wiki/Identity.md" "The owner was in the middle of writing this" "and their words are still in the file"
  ( cd "$SBX" && git diff --name-only -- wiki/Identity.md ) > "$HOME_DIR/still-dirty.txt" 2>/dev/null
  has "$HOME_DIR/still-dirty.txt" "wiki/Identity.md" "and still theirs to commit"
}

# --------------------------------------------------------------------------
# A step whose work failed used to close saying "done": `ustep` closes the step
# before it whatever happened, and the work inside is written `|| true` so that
# one part failing never stops an otherwise sound update. The screen said so and
# the diary did not, so the check-up — which reads the diary — reported a clean
# update over a step that had not done its job.
#
# The failure is made real rather than simulated: python3 is put out of reach for
# the run, so the three scripts the `pages` step calls cannot start. The wiki is
# not harmed by that, which is exactly the shape the swallowing was written for.
case_partly() {
  start partly
  make_wiki "$HOME_DIR" "$SBX"
  # The learning path is already in this wiki, which is the branch most owners
  # take: the update refreshes it rather than offering it. Then the folder those
  # two steps write into is made read-only, which fails add-habits-page.py in
  # step 6 and install-learning-path.py in step 8 and nothing else. Both are
  # written `|| true` or `|| echo` so that one part failing never stops an
  # otherwise sound update, which is right, and is why their failure has to be
  # carried to the end instead of being swallowed.
  #
  # The first version of this case put python3 out of reach for the run. That
  # killed the safety step, which correctly stops the update at step 4, so the
  # instrumented steps never ran at all and four checks failed over code that
  # was working. The failure has to be narrow or it tests nothing.
  cp "$FIXTURES/old-wiki/VERSION" "$SBX/wiki/Wiki Operations/Moblee Learning Path.md"
  chmod 500 "$SBX/wiki/Wiki Operations"
  run_update "$HOME_DIR" "$SBX" --progress
  chmod 700 "$SBX/wiki/Wiki Operations"
  local diary="$HOME_DIR/.config/moblee/install-diary.txt"
  has  "$diary" "DID NOT FINISH" "the diary names what did not finish"
  has  "$diary" "done, except" "and the step says it finished all but that"
  has  "$HOME_DIR/update-output.txt" "did not finish" "the screen says so at the end"
  has  "$HOME_DIR/update-output.txt" '"state":"partial"' "and the app is told, so it can say so too"
  has  "$HOME_DIR/update-output.txt" "Habits and Tools page" "and names which thing it was"
  # The note belongs to the step it happened in and must not spread to the next.
  # The learning-path step runs three steps later and finishes properly here: it
  # leaves an existing lessons page alone and writes only outside the folder this
  # case made read-only, so there is nothing for it to fail at. That is the code
  # being right, and an assertion that expected it to fail was the test being
  # wrong (23 September 2026, the second time this case was written).
  has  "$HOME_DIR/update-output.txt" '"step":"pages","state":"partial"' "the note lands on the step it happened in"
  has  "$HOME_DIR/update-output.txt" '"step":"lessons","state":"ok"' "and a later step that finished properly still closes clean"
  hasnt "$diary" "=== Moblee update finished, BUT" "the update itself still finished"
}

# --------------------------------------------------------------------------
# The closing banner names one folder as where everything replaced was kept.
# Three of the scripts the updater runs were each minting a folder of their own,
# a second or two apart, so an owner who went looking for their previous rules
# file opened the folder they were told about and found it empty or absent.
case_backups() {
  start backups
  make_wiki "$HOME_DIR" "$SBX"
  run_update "$HOME_DIR" "$SBX"
  local named; named=$(grep -A 1 "Everything it replaced was kept at" "$HOME_DIR/update-output.txt" | tail -1 | tr -d ' ')
  if [[ -z "$named" ]]; then
    # a run that replaced nothing names no folder, which is the other half of it
    hasnt "$HOME_DIR/update-output.txt" "Everything it replaced was kept at" \
          "a run that replaced nothing names no backup folder"
  else
    if [[ -d "$named" ]]; then ok "the folder the banner names exists"; else bad "the folder the banner names exists — $named"; fi
    if [[ -n "$(ls -A "$named" 2>/dev/null)" ]]; then ok "and has what was replaced in it"; else bad "and has what was replaced in it"; fi
    # everything one run replaced in one folder, not three a second apart
    same "$(ls -d "$HOME_DIR/.config/moblee/backups"/*/ 2>/dev/null | wc -l | tr -d ' ')" "1" \
         "and it is the only backup folder the run made"
  fi
}

# --------------------------------------------------------------------------
# An Index that already keeps a Wiki Operations line must not gain a second.
case_index() {
  start index
  make_wiki "$HOME_DIR" "$SBX"
  run_update "$HOME_DIR" "$SBX"
  same "$(grep -c '^- Wiki Operations' "$SBX/wiki/Index.md" 2>/dev/null | tr -d ' ')" "1" \
       "the Index keeps exactly one Wiki Operations line"
}

# --------------------------------------------------------------------------
# A wiki already inside a folder macOS protects. The installer warns while the
# location can still be typed again; an owner already there runs the UPDATER and
# would never see that warning, which is the owner the warning was written for.
case_protected() {
  start protected
  # The wiki goes inside the sandbox HOME's own Desktop, so $VAULT really is
  # under $HOME/Desktop from the updater's point of view.
  SBX="$HOME_DIR/Desktop/wiki"
  make_wiki "$HOME_DIR" "$SBX"
  run_update "$HOME_DIR" "$SBX"
  has "$HOME_DIR/update-output.txt" "inside your Desktop folder" "the update tells the owner about the folder"
  has "$HOME_DIR/update-output.txt" "may never have run" "and says the schedules may never have run"
  has "$HOME_DIR/update-output.txt" "Nothing here has moved it" "and makes clear nothing was moved"
  has "$HOME_DIR/.config/moblee/install-diary.txt" "macOS blocks scheduled jobs" "and the diary records it"
  isfile "$SBX/VERSION" "the wiki is still where the owner put it"
}

# --------------------------------------------------------------------------
# Running the same update twice must change nothing the second time.
case_twice() {
  start twice
  make_wiki "$HOME_DIR" "$SBX"
  run_update "$HOME_DIR" "$SBX"
  local first; first=$(cd "$SBX" && git rev-parse HEAD)
  run_update "$HOME_DIR" "$SBX"
  same "$(cd "$SBX" && git rev-parse HEAD)" "$first" "a second run makes no new commit"
  same "$(cd "$SBX" && git status --porcelain | wc -l | tr -d ' ')" "0" "and leaves nothing staged"
}

# --------------------------------------------------------------------------
# (v0.9.4) The rules file shrinks. CLAUDE.md went from about 9,000 tokens to
# about 3,700, because the assistant reads it at the start of every session, and
# eleven of its sections moved to four pages it reads only when it needs them.
# An owner whose file is untouched Moblee wording must actually GET that, or the
# safety rule below could pass by never replacing anything at all.
case_shrink() {
  start shrink
  make_wiki "$HOME_DIR" "$SBX" old-wiki-0.9.3
  local before; before=$(( $(wc -c < "$SBX/CLAUDE.md") / 4 ))
  run_update "$HOME_DIR" "$SBX"; local rc=$RC
  same "$rc" "0" "the updater exits cleanly"
  local after; after=$(( $(wc -c < "$SBX/CLAUDE.md") / 4 ))
  # (0.16.0) 5,000, as in scripts/test-patch-claude-md.py: the orient section took in the day's Plan and the mail pass
  if [[ "$after" -lt 5000 ]]; then ok "the rules file is under 5,000 tokens (was $before, now $after)";
  else bad "the rules file is under 5,000 tokens — was $before, now $after"; fi
  # the four pages the content moved to
  for p in "Wiki Conventions" "Git and Commits" "Tools and Connections" "Readwise"; do
    isfile "$SBX/wiki/Wiki Operations/$p.md" "the $p page arrived"
  done
  has  "$SBX/CLAUDE.md" "[[Wiki Conventions]]" "and the rules file points at them"
  hasnt "$SBX/CLAUDE.md" "## Readwise conventions" "a section that moved is out of the rules file"
  hasnt "$SBX/CLAUDE.md" "## Compaction discipline" "and so is another"
  has  "$SBX/CLAUDE.md" "## Plain words" "the new section is in"
  has  "$SBX/CLAUDE.md" "## Three layers" "a renamed section carries its new name"
  hasnt "$SBX/CLAUDE.md" "## Three-layer architecture" "and not its old one"
  has  "$HOME_DIR/update-output.txt" "is now on wiki/Wiki Operations/Readwise.md" \
       "the run says in plain words where each moved section went"
  same "$(grep -c '^- Wiki Operations' "$SBX/wiki/Index.md" 2>/dev/null | tr -d ' ')" "1" \
       "the Index still keeps exactly one Wiki Operations line"
  same "$(cd "$SBX" && git status --porcelain | wc -l | tr -d ' ')" "0" "nothing is left staged"
}

# --------------------------------------------------------------------------
# (v0.9.4) The hard one. An owner's rules file carries their own words as well
# as Moblee's, and the section engine may only replace what Moblee wrote. This
# wiki has the real v0.9.3 template with the owner's words in three places: a
# bullet inside one Moblee section, a paragraph at the end of another, and a
# whole section of their own. Every one of those must still be there, word for
# word, afterwards; the two sections they wrote in must be reported as left
# alone; and the sections they never touched must still have been brought up to
# date, or the safety rule would be passing by doing nothing.
case_owners_words() {
  start owners_words
  make_wiki "$HOME_DIR" "$SBX" old-wiki-0.9.3
  python3 "$FIXTURES/add-owner-words.py" "$SBX/CLAUDE.md" > "$HOME_DIR/owner-words.txt"
  ( cd "$SBX" && git add -A && git commit -qm "the owner writes in their own rules file" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"; local rc=$RC
  same "$rc" "0" "the updater exits cleanly"

  # 1, 2 and 3: every line the owner wrote is still in the file, word for word
  local n=0
  while IFS= read -r line; do
    n=$((n+1))
    has "$SBX/CLAUDE.md" "$line" "the owner's own words survive, line $n of 3"
  done < "$HOME_DIR/owner-words.txt"
  same "$n" "3" "all three of the owner's additions were put in by the fixture"
  has "$SBX/CLAUDE.md" "## How the owner files receipts" "the owner's own section is still there"

  # the two sections they wrote in are left whole, and named as left alone
  has "$SBX/CLAUDE.md" "Identity disambiguation in source notes" \
      "the section they wrote in keeps the rest of what it said"
  has "$HOME_DIR/update-output.txt" "because you have written in it" \
      "the run says some sections were left alone"
  has "$HOME_DIR/update-output.txt" "Hard rules" "and names Hard rules as one of them"
  has "$HOME_DIR/update-output.txt" "House style" "and House style as the other"

  # the sections they never touched were still brought up to date
  has  "$SBX/CLAUDE.md" "## Plain words" "a section they never touched was added"
  has  "$SBX/CLAUDE.md" "## Three layers" "and a renamed one was renamed"
  hasnt "$SBX/CLAUDE.md" "## Readwise conventions" "and a moved one moved"
  isfile "$SBX/wiki/Wiki Operations/Wiki Conventions.md" "the pages it moved to arrived"
  isfile "$SBX/wiki/Wiki Operations/Readwise.md" "all four of them"

  # nothing of the owner's own, anywhere in the wiki, was lost
  has "$SBX/wiki/log.md" "the owner wrote this" "the owner's log is untouched"
  has "$SBX/wiki/Golf.md" "A page of the owner's own" "and so are their pages"
  # the file they had before the run is kept, so any of this can be undone
  local kept; kept=$(grep -A 1 "Everything it replaced was kept at" "$HOME_DIR/update-output.txt" | tail -1 | tr -d ' ')
  isfile "$kept/CLAUDE.md" "the rules file as it was before the run is kept"
  has "$kept/CLAUDE.md" "## Readwise conventions" "with everything that left it still in it"
}

# --------------------------------------------------------------------------
# (v0.9.4) The .gitignore of a wiki that already has one. Until now the updater
# copied the template only where there was no .gitignore at all, so every wiki
# installed before v0.9.4 — which is all of them — got none of the lines added
# to it, including the two fixes billed as "a wiki with nothing left unsaved".
# The file is the owner's, so lines are only ever ADDED to the end of it: this
# case checks that what they had is still there, in the order they had it, that
# the queue file is now ignored, and that the weekly card is now in git.
case_gitignore() {
  start gitignore
  make_wiki "$HOME_DIR" "$SBX"
  # the .gitignore a wiki installed before v0.9.4 has, plus a line of the
  # owner's own in the middle of it, to prove nothing is reordered
  printf '%s\n' '# Moblee vault: what git does not need to keep.' 'outputs/' \
    '.obsidian/workspace.json' 'my-own-notes.txt' '__pycache__/' '.DS_Store' \
    > "$SBX/.gitignore"
  mkdir -p "$SBX/outputs/weekly" "$SBX/outputs/lint" "$SBX/.moblee"
  printf '# This week\n' > "$SBX/outputs/weekly/2026-09-26.md"
  printf '# Lint\n'      > "$SBX/outputs/lint/lint-v2-2026-09-26.md"
  printf '[]\n'          > "$SBX/.moblee/requests.json"
  ( cd "$SBX" && git add -A && git commit -qm "the owner's .gitignore" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"; local rc=$RC
  same "$rc" "0" "the updater exits cleanly"
  has "$SBX/.gitignore" "my-own-notes.txt" "the owner's own line is still in the file"
  same "$(head -2 "$SBX/.gitignore" | tail -1)" "outputs/" \
       "and their lines are in the order they left them"
  has "$SBX/.gitignore" ".moblee/requests.json" "the queue file is now ignored"
  has "$SBX/.gitignore" "!outputs/weekly/" "and the weekly card is let through"
  has "$HOME_DIR/update-output.txt" "added to your .gitignore" "the screen says what it added"
  has "$HOME_DIR/update-output.txt" "nothing in it was changed or moved" "and that nothing was taken out"
  # what git actually does with it, which is the only thing that matters
  ( cd "$SBX" && git check-ignore -q -- outputs/weekly/2026-09-26.md ) \
    && bad "the weekly card is still ignored by git" || ok "git now keeps the weekly card"
  ( cd "$SBX" && git check-ignore -q -- outputs/lint/lint-v2-2026-09-26.md ) \
    && ok "and still ignores the lint reports" || bad "the lint reports are no longer ignored"
  ( cd "$SBX" && git check-ignore -q -- .moblee/requests.json ) \
    && ok "and still ignores the app's queue file" || bad "the app's queue file is not ignored"
  # (v0.9.6) the queue file stops being tracked without ever being moved, and
  # what was in it is still in it
  same "$(cat "$SBX/.moblee/requests.json")" "[]" "the queue file itself is untouched"
  same "$(cd "$SBX" && git ls-files -- .moblee/requests.json | wc -l | tr -d ' ')" "0" "and git no longer keeps it"
  same "$(ls -a "$SBX/.moblee" | grep -c 'requests.json.moblee')" "0" "and nothing was left moved aside"
  ( cd "$SBX" && git log --format=%s ) > "$HOME_DIR/subjects.txt"
  has "$HOME_DIR/subjects.txt" "queue file is no longer kept in git" "in a commit of its own"
  # running it again must add nothing a second time
  local sum; sum=$(cksum < "$SBX/.gitignore")
  run_update "$HOME_DIR" "$SBX"
  same "$(cksum < "$SBX/.gitignore")" "$sum" "a second update adds nothing a second time"
}

# --------------------------------------------------------------------------
# (v0.9.4) The owner already keeps a page called Readwise of their own, which is
# the likely clash: the pack assumes a Readwise feed, so an owner may well have
# written their own notes about it. Matching by filename alone, the updater took
# that page as Moblee's, never wrote Moblee's, said it had added four pages when
# it had added three, and pointed [[Readwise]] at the owner's unrelated page.
# The rules file must be left alone in that case, and the clash named.
case_name_clash() {
  start name_clash
  make_wiki "$HOME_DIR" "$SBX" old-wiki-0.9.3
  printf '# Readwise\n\nThe owner keeps their own notes about the Readwise app here.\n' \
    > "$SBX/wiki/Readwise.md"
  ( cd "$SBX" && git add -A && git commit -qm "the owner's own Readwise page" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  has "$HOME_DIR/update-output.txt" "already has a page called Readwise" "the run names the clash"
  has "$HOME_DIR/update-output.txt" "wiki/Readwise.md" "and says exactly where the other page is"
  has "$HOME_DIR/update-output.txt" "Rename one of the two" "and what to do about it"
  hasnt "$HOME_DIR/update-output.txt" "the four pages were added" "and claims nothing it did not do"
  has "$SBX/wiki/Readwise.md" "their own notes about the Readwise app" "the owner's page is untouched"
  hasnt "$SBX/wiki/Index.md" "[[Readwise]]" "the Index is not pointed at it"
  # the rules file keeps everything, because a section may only be dropped once
  # the page carrying it is really there
  has "$SBX/CLAUDE.md" "## Readwise conventions" "the rules file keeps the section that would have moved"
  has "$SBX/CLAUDE.md" "## Compaction discipline" "and every other one with it"
  has "$HOME_DIR/update-output.txt" "was left exactly as it is" "and the run says the rules file was left alone"
  # and the clash is fixable: rename the owner's page and run it again
  ( cd "$SBX" && git mv wiki/Readwise.md "wiki/My Readwise Notes.md" ) >/dev/null 2>&1
  printf '# My Readwise Notes\n\nThe owner keeps their own notes about the Readwise app here.\n' \
    > "$SBX/wiki/My Readwise Notes.md"
  ( cd "$SBX" && git add -A && git commit -qm "the owner renames their page" ) >/dev/null 2>&1
  cp "$FIXTURES/old-wiki/VERSION" "$SBX/VERSION"
  ( cd "$SBX" && git add -- VERSION && git commit -qm "back to the old version" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  isfile "$SBX/wiki/Wiki Operations/Readwise.md" "once renamed, Moblee's page arrives"
  hasnt "$SBX/CLAUDE.md" "## Readwise conventions" "and the section moves out of the rules file"
}


# --------------------------------------------------------------------------
# (v0.9.6) The owner's own uncommitted work, anywhere the closing commit looks.
# Until v0.9.6 only eight wiki pages had this care; an unfinished edit to the
# rules file, a script of the owner's own and a line added to .gitignore were
# all committed under "moblee: updated from X to Y" (found by the unanchored
# review of 27 September 2026, by running it on a vault path with a space and
# Arabic in it, which this case uses too).
case_owners_uncommitted() {
  start owners_uncommitted
  SBX="$ROOT/owners_uncommitted/ويكي My Wiki"
  make_wiki "$HOME_DIR" "$SBX" old-wiki-0.9.3
  printf '\nMy own rule, not yet saved.\n' >> "$SBX/CLAUDE.md"
  mkdir -p "$SBX/scripts"
  printf 'print("mine")\n' > "$SBX/scripts/mine.py"
  printf 'my-unsaved-line\n' >> "$SBX/.gitignore"
  run_update "$HOME_DIR" "$SBX"; local rc=$RC
  same "$rc" "0" "the updater exits cleanly on a path with a space and Arabic in it"
  ( cd "$SBX" && git log -1 --format=%s ) > "$HOME_DIR/last-subject.txt"
  has "$HOME_DIR/last-subject.txt" "moblee: updated" "the update still committed its own work"
  ( cd "$SBX" && git show --name-only --format= HEAD ) > "$HOME_DIR/committed.txt"
  hasnt "$HOME_DIR/committed.txt" "scripts/mine.py" "the owner's own script is not in Moblee's commit"
  hasnt "$HOME_DIR/committed.txt" "CLAUDE.md" "nor their half-finished rules file"
  # (v0.10.0) By its whole name: the band ships an ignore file of its own inside
  # scripts/claude-mods/, which the update rightly commits, and a substring test
  # read that as the owner's.
  same "$(grep -c -x '.gitignore' "$HOME_DIR/committed.txt" || true)" "0" "nor their unsaved .gitignore"
  has "$SBX/CLAUDE.md" "My own rule, not yet saved." "their words are still in the rules file"
  has "$SBX/.gitignore" "my-unsaved-line" "and their line in .gitignore"
  ( cd "$SBX" && git status --porcelain --untracked-files=all ) > "$HOME_DIR/status.txt"
  has "$HOME_DIR/status.txt" "scripts/mine.py" "the script is still theirs to commit"
  has "$HOME_DIR/status.txt" "CLAUDE.md" "and so is the rules file"
  has "$HOME_DIR/update-output.txt" "held changes of yours that were not yet committed" "and the screen tells them so"
}

# --------------------------------------------------------------------------
# (v0.9.6) What a refused commit leaves staged is Moblee's, not the owner's, and
# the next run commits it. Staged-only changes are therefore never counted as
# the owner's uncommitted work.
case_staged_leftovers() {
  start staged_leftovers
  make_wiki "$HOME_DIR" "$SBX"
  # (0.18.4) what a refused update leaves in the rules file is what the patcher
  # writes there, and no more: the owner's own words, staged, are the owner's
  HOME="$HOME_DIR" python3 "$PACKAGE_ROOT/scripts/patch-claude-md.py" --vault "$SBX" > /dev/null 2>&1
  ( cd "$SBX" && git add -- CLAUDE.md ) >/dev/null 2>&1
  if ( cd "$SBX" && git diff --cached --quiet -- CLAUDE.md ); then bad "the patcher changed nothing, so there is nothing to try"; fi
  run_update "$HOME_DIR" "$SBX"
  ( cd "$SBX" && git show --name-only --format= HEAD ) > "$HOME_DIR/committed.txt"
  has "$HOME_DIR/committed.txt" "CLAUDE.md" "a rules file left staged by a refused update is committed this time"
  hasnt "$HOME_DIR/update-output.txt" "CLAUDE.md held changes of yours" "and is not called the owner's"
  start staged_owners
  make_wiki "$HOME_DIR" "$SBX"
  mkdir -p "$SBX/scripts"
  printf '\nAlways call me by my first name.\n' >> "$SBX/CLAUDE.md"
  printf 'mine\n' > "$SBX/scripts/my plan.py"
  ( cd "$SBX" && git add -A ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  has "$HOME_DIR/update-output.txt" "CLAUDE.md held changes of yours" "the owner's own words, staged and not saved, are named"
  has "$HOME_DIR/update-output.txt" "scripts/my plan.py held changes of yours" "and a script of theirs"
  ( cd "$SBX" && git log -p --format=%s ) > "$HOME_DIR/history.txt"
  hasnt "$HOME_DIR/history.txt" "Always call me by my first name" "neither is in Moblee's save"
  hasnt "$HOME_DIR/history.txt" "my plan.py" "nor by its name"
  same "$(cat "$SBX/VERSION")" "$(cat "$PACKAGE_ROOT/VERSION")" "and the update is finished"
}

# --------------------------------------------------------------------------
# (0.18.4) Pages kept in a folder elsewhere, with a link to it in the wiki: this
# history cannot hold them, and the update finishes all the same. The rules
# file, a link too, stays one.
case_linked() {
  start linked
  make_wiki "$HOME_DIR" "$SBX"
  mkdir -p "$SBX/wiki/Wiki Operations"
  mv "$SBX/wiki/Wiki Operations" "$ROOT/linked/pages"
  ln -s "$ROOT/linked/pages" "$SBX/wiki/Wiki Operations"
  mv "$SBX/CLAUDE.md" "$ROOT/linked/rules.md"
  ln -s "$ROOT/linked/rules.md" "$SBX/CLAUDE.md"
  ( cd "$SBX" && git add -A && git commit -qm "kept elsewhere" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  same "$(cat "$SBX/VERSION")" "$(cat "$PACKAGE_ROOT/VERSION")" "a wiki whose pages are kept through a link is brought up to date"
  hasnt "$HOME_DIR/update-output.txt" "One thing is not finished" "and the update says it is finished"
  has "$HOME_DIR/update-output.txt" "wiki/Wiki Operations/ is a link to a folder kept somewhere else" "the pages kept elsewhere are named"
  if [[ -L "$SBX/CLAUDE.md" ]]; then ok "a rules file that is a link stays one"; else bad "the link to the rules file was replaced by a plain file"; fi
  has "$ROOT/linked/rules.md" "never deletes, empties or discards" "and the file it leads to has the new rules"
}

# --------------------------------------------------------------------------
# (v0.9.6) A clash over the Readwise page leaves the rules file's sections
# alone, and the rules that only add still go in. With a rules file that lacks
# them, v0.9.4 to v0.9.5 left the wiki without the never-delete rule until the
# owner renamed their page.
case_clash_keeps_safety() {
  start clash_keeps_safety
  make_wiki "$HOME_DIR" "$SBX"
  printf '# Readwise\n\nNotes of the owner'"'"'s own about the app.\n' > "$SBX/wiki/Readwise.md"
  ( cd "$SBX" && git add -A && git commit -qm "the owner's own Readwise page" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  has "$HOME_DIR/update-output.txt" "already has a page called Readwise" "the clash is named"
  has "$SBX/CLAUDE.md" "never deletes, empties or discards" "and the never-delete rule still goes in"
  has "$SBX/CLAUDE.md" "Shell commands are composed plainly" "with the shell rule"
  has "$SBX/CLAUDE.md" "A placeholder the updater's own patcher replaces." "and every word of theirs kept"
}

# --------------------------------------------------------------------------
# (v0.9.6) The same wiki on a second Mac, a new Mac, or after ~/.claude is
# reset. The record of starting notes travels with the wiki; the memory folder
# does not. v0.9.4 to v0.9.5 read the empty folder as the owner having taken
# every note out, said so, and never gave them on the second Mac.
case_second_mac() {
  start second_mac
  make_wiki "$HOME_DIR" "$SBX"
  run_update "$HOME_DIR" "$SBX"
  local first; first=$(find "$HOME_DIR/.claude/projects" -path "*/memory/*.md" 2>/dev/null | wc -l | tr -d ' ')
  if [[ "$first" -gt 1 ]]; then ok "the first Mac is given its starting notes ($first files)"; else bad "the first Mac got no starting notes"; fi
  local home2="$ROOT/second_mac/home2"
  mkdir -p "$home2/.config/moblee"
  printf '%s\n' "$SBX" > "$home2/.config/moblee/vault-path"
  cp "$FIXTURES/old-wiki/VERSION" "$SBX/VERSION"
  ( cd "$SBX" && git add -- VERSION && git commit -qm "an older Moblee on the second Mac" ) >/dev/null 2>&1
  run_update "$home2" "$SBX"
  local second; second=$(find "$home2/.claude/projects" -path "*/memory/*.md" 2>/dev/null | wc -l | tr -d ' ')
  same "$second" "$first" "the second Mac is given the same starting notes"
  hasnt "$home2/update-output.txt" "you took this one out" "and is not told the owner took them out"
}

# --------------------------------------------------------------------------
# (v0.9.6) A ChatGPT owner whose memory page already exists. What the update
# adds to it was left uncommitted on every run.
case_chatgpt_memory() {
  start chatgpt_memory
  make_wiki "$HOME_DIR" "$SBX"
  printf '# Assistant Memory\n\nWhat the assistant has learnt so far.\n' > "$SBX/wiki/Wiki Operations/Assistant Memory.md"
  ( cd "$SBX" && git add -A && git commit -qm "the memory page as it stood" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX" --assistant chatgpt; local rc=$RC
  same "$rc" "0" "the updater exits cleanly for ChatGPT"
  ( cd "$SBX" && git status --porcelain -- "wiki/Wiki Operations/Assistant Memory.md" ) > "$HOME_DIR/mem-status.txt"
  same "$(wc -c < "$HOME_DIR/mem-status.txt" | tr -d ' ')" "0" "nothing the update wrote to the memory page is left uncommitted"
  has "$SBX/wiki/Wiki Operations/Assistant Memory.md" "What the assistant has learnt so far." "and what was there is kept"
}
# --------------------------------------------------------------------------
# (v0.10.0) The end-of-reply save. A 0.9.6 wiki, with the delete guard already
# entered as an earlier Moblee left it and a hook of the owner's own beside it,
# must come out of this update with the save in the wiki and registered as the
# Stop hook — and with the guard's entry exactly as it was, because ChatGPT
# keeps its trust by that entry and a guard whose entry moves is switched off
# until it is trusted again. The owner's own unsaved work must stay theirs, as
# it must through any update (case_owners_uncommitted).
case_saving() {
  start saving
  make_wiki "$HOME_DIR" "$SBX"
  # A wiki as 0.9.6 left it: that version had no end-of-reply save at all, so
  # this is the update every existing owner will run.
  printf '0.9.6\n' > "$SBX/VERSION"
  ( cd "$SBX" && git add -- VERSION && git commit -qm "the wiki as 0.9.6 left it" ) >/dev/null 2>&1
  # Claude's settings as an earlier Moblee left them, with a hook of the
  # owner's own after the guard.
  mkdir -p "$HOME_DIR/.claude"
  printf '%s\n' \
    '{' \
    '  "hooks": {' \
    '    "PreToolUse": [' \
    '      { "matcher": "Bash", "hooks": [ { "type": "command", "command": "python3 \"$HOME/.claude/hooks/bash-guard.py\"" } ] }' \
    '    ],' \
    '    "PostToolUse": [' \
    '      { "matcher": "Write", "hooks": [ { "type": "command", "command": "echo a hook of the owner own" } ] }' \
    '    ]' \
    '  }' \
    '}' > "$HOME_DIR/.claude/settings.json"
  local settings="$HOME_DIR/.claude/settings.json"
  local guard_before owner_before
  guard_before=$(python3 "$FIXTURES/read-hooks.py" "$settings" PreToolUse)
  owner_before=$(python3 "$FIXTURES/read-hooks.py" "$settings" PostToolUse)
  # the owner's own unsaved work, in a page and in a script of their own
  printf '\nThe owner was in the middle of writing this.\n' >> "$SBX/wiki/Golf.md"
  mkdir -p "$SBX/scripts"
  printf 'print("mine")\n' > "$SBX/scripts/mine.py"
  run_update "$HOME_DIR" "$SBX"; local rc=$RC
  same "$rc" "0" "the updater exits cleanly"

  # 1. the save is in the wiki, beside the commit gate
  isfile "$SBX/scripts/turn-end-commit.py" "the end-of-reply save is copied into the wiki"
  has "$SBX/scripts/turn-end-commit.py" "save the wiki at the end of every reply" \
      "and it is the pack's own copy of it"
  has "$HOME_DIR/update-output.txt" "scripts/turn-end-commit.py" "and the run says it added it"

  # 2. it is registered as Claude's Stop hook, with its full path
  has "$settings" "turn-end-commit.py" "it is registered in Claude's settings"
  same "$(python3 "$FIXTURES/read-hooks.py" "$settings" Stop | grep -o 'turn-end-commit.py' | wc -l | tr -d ' ')" "1" \
       "as a Stop hook, once and not twice"
  # (v0.10.0) As the Mac resolves it: the hook names the path with every link
  # followed (/var is /private/var on macOS), so a wiki reached through a link
  # still saves itself, and the test reads the path the same way.
  has "$settings" "$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$SBX/scripts/turn-end-commit.py")" "named by its full path, so it can be found"

  # 3. the guard's entry is exactly as it was, and so is the owner's own hook
  same "$(python3 "$FIXTURES/read-hooks.py" "$settings" PreToolUse)" "$guard_before" \
       "the delete guard's entry is left exactly as it was"
  same "$(python3 "$FIXTURES/read-hooks.py" "$settings" PostToolUse)" "$owner_before" \
       "and so is the hook of the owner's own"

  # 4. nothing of the owner's is swept into Moblee's commit
  ( cd "$SBX" && git log -1 --format=%s ) > "$HOME_DIR/last-subject.txt" 2>/dev/null
  has "$HOME_DIR/last-subject.txt" "moblee: updated" "the update committed its own work"
  ( cd "$SBX" && git show --name-only --format= HEAD ) > "$HOME_DIR/committed.txt" 2>/dev/null
  has   "$HOME_DIR/committed.txt" "scripts/turn-end-commit.py" "with the end-of-reply save in it"
  hasnt "$HOME_DIR/committed.txt" "wiki/Golf.md" "and the page the owner was half-way through is not"
  hasnt "$HOME_DIR/committed.txt" "scripts/mine.py" "nor their own script"
  has "$SBX/wiki/Golf.md" "The owner was in the middle of writing this" "their words are still in the page"
  ( cd "$SBX" && git status --porcelain --untracked-files=all ) > "$HOME_DIR/status.txt" 2>/dev/null
  has "$HOME_DIR/status.txt" "wiki/Golf.md" "which is still theirs to commit"
  has "$HOME_DIR/status.txt" "scripts/mine.py" "and so is their script"

  # 5. the same wiki for ChatGPT as well. Its hooks file is the one where the
  #    order matters: ChatGPT keeps its trust by the entry and its place in the
  #    list, so Moblee's guard entry must come out of this untouched and the new
  #    one must be added after it — and the owner must be told to trust it.
  mkdir -p "$HOME_DIR/.codex/hooks"
  printf '%s\n' \
    '{' \
    '  "hooks": {' \
    '    "PreToolUse": [' \
    "      { \"matcher\": \"Bash|apply_patch\", \"hooks\": [ { \"type\": \"command\", \"command\": \"/usr/bin/python3 $HOME_DIR/.codex/hooks/bash-guard.py\", \"timeout\": 10 } ] }" \
    '    ]' \
    '  }' \
    '}' > "$HOME_DIR/.codex/hooks.json"
  cp "$PACKAGE_ROOT/safety/bash-guard.py" "$HOME_DIR/.codex/hooks/bash-guard.py"
  local codex="$HOME_DIR/.codex/hooks.json"
  local codex_guard_before; codex_guard_before=$(python3 "$FIXTURES/read-hooks.py" "$codex" PreToolUse)
  cp "$FIXTURES/old-wiki/VERSION" "$SBX/VERSION"
  ( cd "$SBX" && git add -- VERSION && git commit -qm "back to the old version" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX" --assistant both
  has "$codex" "turn-end-commit.py" "the save is entered in ChatGPT's hooks file too"
  same "$(python3 "$FIXTURES/read-hooks.py" "$codex" Stop | grep -o 'turn-end-commit.py' | wc -l | tr -d ' ')" "1" \
       "as a Stop hook there, once and not twice"
  same "$(python3 "$FIXTURES/read-hooks.py" "$codex" PreToolUse)" "$codex_guard_before" \
       "and ChatGPT's guard entry is left exactly as it was, so its trust holds"
  has "$HOME_DIR/update-output.txt" "turn-end-commit.py" \
      "the run tells the owner about the second hook to trust"
  has "$HOME_DIR/update-output.txt" "Press Trust beside each hook Moblee has entered" \
      "and gives the five steps again, because an entry was added"
}

# --------------------------------------------------------------------------
# (0.17.0) An update from 0.16.1 moves the code that runs on its own out of the
# wiki. Until then the end-of-reply save, the first-week tour, the git hooks and
# Claude's own additions ran from the wiki's scripts/ folder, where an edit made
# without asking became code that ran every turn. After the update they run from
# Moblee's runtime folder in ~/Library/Application Support, checked before each
# run; the copies in the wiki are left where they are, unused. A second update
# to a newer version gets a folder of its own and moves everything to it.
#
# Claude is a stub on the PATH that reports the band installed and read from the
# wiki's old folder, so the update has to point it at the new one.
mods_engine_stub() {
  local path="$1" calls="$2" listed="$3"
  mkdir -p "$(dirname "$path")"
  cat > "$path" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >> "$calls"
if [ "\$1" = "--version" ]; then printf '2.1.295 (Claude Code)\n'; exit 0; fi
case "\$*" in
  "plugin list --json")       printf '[{"id":"cold-cache-warning@moblee-mods","enabled":true}]\n'; exit 0 ;;
  "plugin marketplace list")  printf 'moblee-mods\n  Source: Folder (%s)\n' "$listed"; exit 0 ;;
esac
exit 0
STUB
  chmod +x "$path"
}

# runtime_of <home> <version> — that version's runtime folder in that home.
runtime_of() { printf '%s' "$1/Library/Application Support/Moblee/runtime/$2"; }

# outside_now <rt> <label> — the wiki's hooks all run from that runtime folder.
outside_now() {
  local rt="$1" label="$2" settings="$HOME_DIR/.claude/settings.json" real
  real="$(cd "$SBX" && pwd -P)"
  same "$(HOME="$HOME_DIR" git -C "$SBX" config --path core.hooksPath)" "$rt/hooks" \
       "$label: git runs the commit gate from Moblee's own folder outside the wiki"
  python3 "$FIXTURES/read-hooks.py" "$settings" Stop > "$HOME_DIR/stop.txt"
  has  "$HOME_DIR/stop.txt" "$rt/moblee-run.py" "$label: the end-of-reply save runs through the launcher there"
  has  "$HOME_DIR/stop.txt" "'$rt/moblee-run.py'" "$label: with the launcher's path quoted, since Application Support holds a space"
  has  "$HOME_DIR/stop.txt" "$real/scripts/turn-end-commit.py" "$label: still named as this wiki's save"
  same "$(grep -o "$real/scripts/turn-end-commit.py" "$HOME_DIR/stop.txt" | wc -l | tr -d ' ')" "1" \
       "$label: once, and not twice"
  has  "$HOME_DIR/stop.txt" "Another Wiki/scripts/turn-end-commit.py" "$label: another wiki's save is left as it was"
  python3 "$FIXTURES/read-hooks.py" "$settings" SessionStart > "$HOME_DIR/start.txt"
  has  "$HOME_DIR/start.txt" "$rt/moblee-run.py" "$label: and so does the first-week tour"
  if HOME="$HOME_DIR" python3 "$rt/moblee-run.py" --check >/dev/null 2>&1; then
    ok "$label: the runtime folder matches its own list"
  else
    bad "$label: the runtime folder matches its own list"
  fi
}

case_moved_out() {
  start moved_out
  make_wiki "$HOME_DIR" "$SBX"
  # the wiki as 0.16.1 left it: the save, the tour, the gate, the hooks and the
  # mods in scripts/, and git pointed at scripts/hooks
  mkdir -p "$SBX/scripts/claude-mods"
  cp -R "$PACKAGE_ROOT/scripts/hooks" "$SBX/scripts/hooks"
  chmod +x "$SBX"/scripts/hooks/*
  for t in turn-end-commit.py first-days.py vault-gate.py; do cp "$PACKAGE_ROOT/scripts/$t" "$SBX/scripts/$t"; done
  cp -R "$PACKAGE_ROOT/mods/." "$SBX/scripts/claude-mods/"
  printf '0.16.1\n' > "$SBX/VERSION"
  ( cd "$SBX" && git add -A && git commit -qm "the wiki as 0.16.1 left it" \
      && git config core.hooksPath scripts/hooks ) >/dev/null 2>&1
  python3 "$FIXTURES/hooks-0161.py" "$HOME_DIR/.claude/settings.json" "$SBX" "$ROOT/moved_out/Another Wiki"
  local calls="$HOME_DIR/engine-calls.txt" was_path="$PATH" real
  real="$(cd "$SBX" && pwd -P)"
  mods_engine_stub "$HOME_DIR/bin/claude" "$calls" "$real/scripts/claude-mods"
  PATH="$HOME_DIR/bin:$PATH"
  run_update "$HOME_DIR" "$SBX"; local rc=$RC
  PATH="$was_path"
  same "$rc" "0" "the updater exits cleanly over a 0.16.1 wiki"
  local rt; rt="$(runtime_of "$HOME_DIR" "$(cat "$PACKAGE_ROOT/VERSION")")"
  outside_now "$rt" "after the update"
  has    "$calls" "plugin marketplace add $rt/claude-mods" \
         "Claude is pointed at Moblee's own copy of the mods, outside the wiki"
  isfile "$SBX/scripts/hooks/pre-commit" "the old hooks in the wiki are left where they are"
  isfile "$SBX/scripts/claude-mods/.claude-plugin/marketplace.json" "and so are the old mods"
  isfile "$SBX/scripts/turn-end-commit.py" "and the wiki's own copy of the save"
  # the gate really runs from there: a link to a page that does not exist is
  # refused (G6), and the same page without it goes in
  printf '# After the update\n\nSee [[A page that is nowhere at all]].\n' > "$SBX/wiki/After the update.md"
  if ( cd "$SBX" && HOME="$HOME_DIR" git add -A && HOME="$HOME_DIR" git commit -q -m "after" ) >/dev/null 2>"$HOME_DIR/commit.txt"; then
    bad "the gate, run from outside the wiki, refuses a link to a page that does not exist"
  else
    has "$HOME_DIR/commit.txt" "G6" "the gate, run from outside the wiki, refuses a link to a page that does not exist"
  fi
  printf '# After the update\n\nA plain page.\n' > "$SBX/wiki/After the update.md"
  if ( cd "$SBX" && HOME="$HOME_DIR" git add -A && HOME="$HOME_DIR" git commit -q -m "after" ) >/dev/null 2>"$HOME_DIR/commit.txt"; then
    ok "and lets an ordinary commit through"
  else
    bad "and lets an ordinary commit through — $(head -3 "$HOME_DIR/commit.txt")"
  fi

  # A second update, to a newer version: a folder of its own, laid down whole,
  # and everything pointed at it; the older folder is left for anything else.
  local newer="$ROOT/moved_out/newer-pack"
  mkdir -p "$newer"
  ( cd "$PACKAGE_ROOT" && tar --exclude ./.git -cf - . ) | ( cd "$newer" && tar -xf - )
  printf '9.9.9\n' > "$newer/VERSION"
  local was_root="$PACKAGE_ROOT"
  PACKAGE_ROOT="$newer"
  PATH="$HOME_DIR/bin:$PATH"
  run_update "$HOME_DIR" "$SBX"; rc=$RC
  PATH="$was_path"
  PACKAGE_ROOT="$was_root"
  same "$rc" "0" "a second update, to a newer version, exits cleanly"
  local rt2; rt2="$(runtime_of "$HOME_DIR" 9.9.9)"
  outside_now "$rt2" "after the next update"
  hasnt  "$HOME_DIR/stop.txt" "$rt/moblee-run.py" "nothing runs from the older version's folder any more"
  has    "$calls" "plugin marketplace add $rt2/claude-mods" "and Claude reads the mods from the newer folder"
  isfile "$rt/moblee-run.py" "the older version's folder is left where it is, not deleted"
}

# (0.17.0 review) A job switched on before 0.17.0 runs its job.py directly, with
# no check. The update pins it as it stands, so it goes on running and the
# check-up has no F74 to report. The Mac's scheduler is a stand-in first on the
# PATH: nothing is ever loaded into this Mac's real one.
launchctl_stub() {
  local dir="$1"
  mkdir -p "$dir"
  cat > "$dir/launchctl" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >> "$dir/launchctl-calls.txt"
case "\$1" in
  print) [ -f "$dir/loaded" ] && exit 0 || exit 113 ;;
  bootstrap) : > "$dir/loaded"; exit 0 ;;
  bootout) exit 0 ;;
esac
exit 0
STUB
  chmod +x "$dir/launchctl"
}

case_old_job() {
  start old_job
  make_wiki "$HOME_DIR" "$SBX"
  local real app agents plist was_path="$PATH"
  real="$(cd "$SBX" && pwd -P)"
  app="$real/apps/tides"
  mkdir -p "$app"
  printf '{"name": "tides", "title": "Tide Times"}\n' > "$app/app.json"
  printf 'open("%s/job-ran.txt", "a").write("ran\\n")\n' "$HOME_DIR" > "$app/job.py"
  printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>' \
    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
    '<plist version="1.0"><dict>' \
    '<key>Label</key><string>com.moblee.tides</string>' \
    "<key>ProgramArguments</key><array><string>/usr/bin/python3</string><string>$app/job.py</string></array>" \
    '<key>StartCalendarInterval</key><dict><key>Hour</key><integer>7</integer></dict>' \
    '</dict></plist>' > "$app/com.moblee.tides.plist"
  ( cd "$SBX" && git add -A && git commit -qm "a job built before 0.17.0" ) >/dev/null 2>&1
  agents="$HOME_DIR/Library/LaunchAgents"
  mkdir -p "$agents"
  cp "$app/com.moblee.tides.plist" "$agents/com.moblee.tides.plist"   # as 0.16.1 switched it on
  launchctl_stub "$HOME_DIR/bin"
  # (stage 3) The scheduler helpers no longer take launchctl from the PATH:
  # under a pretend home they ask only a stand-in named here, a plain file
  # inside that home, and never the Mac's own.
  PATH="$HOME_DIR/bin:$PATH"
  export MOBLEE_PRACTICE_LAUNCHCTL="$HOME_DIR/bin/launchctl"
  run_update "$HOME_DIR" "$SBX"; local rc=$RC
  unset MOBLEE_PRACTICE_LAUNCHCTL
  PATH="$was_path"
  same "$rc" "0" "the updater exits cleanly over a wiki with a job switched on before 0.17.0"
  local rt; rt="$(runtime_of "$HOME_DIR" "$(cat "$PACKAGE_ROOT/VERSION")")"
  plist="$agents/com.moblee.tides.plist"
  python3 -c 'import plistlib,sys; print("\n".join(plistlib.load(open(sys.argv[1],"rb"))["ProgramArguments"]))' \
    "$plist" > "$HOME_DIR/job-args.txt" 2>&1
  has  "$HOME_DIR/job-args.txt" "$rt/moblee-run.py" "the job now runs through Moblee's launcher outside the wiki"
  has  "$HOME_DIR/job-args.txt" "--job" "with its files pinned"
  isfile "$HOME_DIR/.config/moblee/job-pins/com.moblee.tides.json" "the pin is kept outside the wiki"
  has  "$HOME_DIR/update-output.txt" "pinned Tide Times" "the update says so in plain words"
  has  "$HOME_DIR/bin/launchctl-calls.txt" "bootstrap" "and the stand-in scheduler was asked to take it again"
  if ls "$agents" | grep -q 'com.moblee.tides.plist.before-'; then
    ok "the copy that was in place is kept beside it"
  else
    bad "the copy that was in place is kept beside it"
  fi
  if ( cd "$app" && HOME="$HOME_DIR" "$(sed -n 1p "$HOME_DIR/job-args.txt")" "$(sed -n 2p "$HOME_DIR/job-args.txt")" \
         "$(sed -n 3p "$HOME_DIR/job-args.txt")" "$(sed -n 4p "$HOME_DIR/job-args.txt")" ) >/dev/null 2>&1 \
     && [[ -f "$HOME_DIR/job-ran.txt" ]]; then
    ok "run as the scheduler runs it, the job goes on running"
  else
    bad "run as the scheduler runs it, the job goes on running"
  fi
  run_update "$HOME_DIR" "$SBX"; rc=$RC
  same "$rc" "0" "a second update exits cleanly"
  hasnt "$HOME_DIR/update-output.txt" "pinned Tide Times" "and has no old job left to pin"
}

# --------------------------------------------------------------------------
# (0.18.4) A wiki kept in step between two Macs, brought up to date on the
# other one, and an older Moblee run on this one. Until 0.18.4 the older one put
# its own scripts, dashboard and VERSION back over the newer ones and committed
# that. The owner names a different assistant too, which must not be taken in.
case_newer() {
  start newer
  make_wiki "$HOME_DIR" "$SBX"
  printf '99.0.0\n' > "$SBX/VERSION"
  printf '# a newer tool\n' > "$SBX/scripts/lint-v2.py"
  ( cd "$SBX" && git add -A && git commit -qm "the wiki as a newer Moblee left it" ) >/dev/null 2>&1
  local first; first=$(cd "$SBX" && git rev-parse HEAD)
  run_update "$HOME_DIR" "$SBX" --assistant both --progress
  local diary="$HOME_DIR/.config/moblee/install-diary.txt" out="$HOME_DIR/update-output.txt"
  same  "$(cat "$SBX/VERSION")" "99.0.0" "the wiki keeps its newer version number"
  has   "$SBX/scripts/lint-v2.py" "a newer tool" "and its newer scripts"
  same  "$(cd "$SBX" && git rev-parse HEAD)" "$first" "nothing is committed"
  same  "$(cd "$SBX" && git status --porcelain | wc -l | tr -d ' ')" "0" "and nothing in the wiki is changed"
  has   "$out" "Update the Moblee app on this Mac" "the screen says what to do"
  has   "$out" '"why":"wiki-newer"' "the app is told it stopped, and why"
  hasnt "$out" '"step":"done"' "and never that it finished"
  has   "$diary" "=== Moblee update not started ===" "the diary says no update started"
  hasnt "$diary" "=== Moblee update begins ===" "so the check-up goes on speaking of the last one that did"
  if [[ -e "$HOME_DIR/.config/moblee/assistant" ]]; then bad "the choice of assistant is left as it was"; else ok "the choice of assistant is left as it was"; fi
}

# --------------------------------------------------------------------------
# (0.18.4) A lock file left behind by a git command that stopped part-way. Every
# `git add` failed in silence, "nothing staged" read as "nothing new to commit",
# and the diary, the app and the check-up all said the update had finished with
# none of it in the history. Then the next update took the rules file, changed
# by Moblee and never saved, for the owner's own work.
case_locked() {
  start locked
  make_wiki "$HOME_DIR" "$SBX"
  local first; first=$(cd "$SBX" && git rev-parse HEAD)
  touch -t 202601010000 "$SBX/.git/index.lock"
  run_update "$HOME_DIR" "$SBX" --progress
  local diary="$HOME_DIR/.config/moblee/install-diary.txt" out="$HOME_DIR/update-output.txt"
  same  "$(cd "$SBX" && git rev-parse HEAD)" "$first" "nothing could be saved"
  has   "$diary" "NOT COMMITTED" "the diary says the update is not committed"
  has   "$diary" "NOT MADE: an earlier save stopped part-way" "and why"
  hasnt "$diary" "finish: done" "and does not mark the closing step done"
  has   "$out" '"step":"finish","state":"needs-commit"' "the app is told so"
  hasnt "$out" '"step":"done","state":"ok"' "and is not told it finished"
  has   "$out" "could not be saved in the wiki's history" "the screen says so too"
  hasnt "$out" "nothing new to commit" "and not that there was nothing to save"
  isfile "$SBX/.git/index.lock" "the lock file is left where it was"
  # put right as the field guide says (F49): moved aside, and the update run again
  mv "$SBX/.git/index.lock" "$SBX/.git/index.lock.old"
  run_update "$HOME_DIR" "$SBX" --progress
  hasnt "$out" "CLAUDE.md held changes of yours" "the next update does not call Moblee's own change to the rules file the owner's"
  ( cd "$SBX" && git log -1 --name-only --format=%s ) > "$HOME_DIR/committed.txt"
  has   "$HOME_DIR/committed.txt" "moblee: updated" "and saves the update"
  has   "$HOME_DIR/committed.txt" "CLAUDE.md" "with the rules file in it"
  has   "$HOME_DIR/committed.txt" "scripts/orient-extras.sh" "and the owner's extras file it had laid down"
  same  "$(cd "$SBX" && git status --porcelain | wc -l | tr -d ' ')" "0" \
        "and leaves nothing it had written unsaved, in the pages either"
}

# --------------------------------------------------------------------------
# (0.18.4) A history not on a branch: a commit made then is lost when the wiki
# goes back to its branch, so none is made, and that is said.
case_detached() {
  start detached
  make_wiki "$HOME_DIR" "$SBX"
  ( cd "$SBX" && git checkout -q --detach ) >/dev/null 2>&1
  local first; first=$(cd "$SBX" && git rev-parse HEAD)
  run_update "$HOME_DIR" "$SBX" --progress
  same  "$(cd "$SBX" && git rev-parse HEAD)" "$first" "no save is made where it would be lost"
  same  "$(cd "$SBX" && git diff --cached --name-only | wc -l | tr -d ' ')" "0" "and nothing is staged"
  has   "$HOME_DIR/.config/moblee/install-diary.txt" "the history is away from its main line" "the diary says why"
  has   "$HOME_DIR/update-output.txt" '"step":"done","state":"needs-commit"' "and the app is told it is not saved"
}

# --------------------------------------------------------------------------
# (0.18.4) The power goes part-way through an update, after the rules file was
# brought up to date. What an update had changed was noted only at its end, so
# the next one took all of that for the owner's own unsaved work, for good. The
# owner has work of their own unsaved as well, which must stay theirs.
case_killed() {
  start killed
  make_wiki "$HOME_DIR" "$SBX" old-wiki-0.9.3
  printf 'print("mine")\n' > "$SBX/scripts/mine.py"
  local out="$HOME_DIR/killed-output.txt" waited=0
  touch "$out"
  ( cd "$PACKAGE_ROOT" && HOME="$HOME_DIR" exec bash scripts/update.sh "$SBX" --progress ) < /dev/null >> "$out" 2>&1 &
  local pid=$!
  while ! grep -q '"step":"pages","state":"start"' "$out" && kill -0 "$pid" 2>/dev/null && [[ $waited -lt 1200 ]]; do
    sleep 0.1; waited=$((waited+1))
  done
  kill -9 "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
  sleep 2   # whatever it had started ends by itself
  hasnt "$out" '"step":"done"' "the update was stopped before its end"
  ( cd "$SBX" && git status --porcelain ) > "$HOME_DIR/left.txt"
  has   "$HOME_DIR/left.txt" " CLAUDE.md" "with the rules file changed and not saved"
  run_update "$HOME_DIR" "$SBX"
  hasnt "$HOME_DIR/update-output.txt" "CLAUDE.md held changes of yours" "the next update does not call that the owner's"
  hasnt "$HOME_DIR/update-output.txt" "orient-extras.sh held changes of yours" "nor the extras file it had laid down"
  has   "$HOME_DIR/update-output.txt" "scripts/mine.py held changes of yours" "it does say so of the owner's own script"
  # a page written to in the moment before the power went is a page like any
  # other: the save after a reply takes it in
  same  "$(cd "$SBX" && git status --porcelain | grep -v ' "*wiki/')" "?? scripts/mine.py" "and saves everything but that"
}

# --------------------------------------------------------------------------
# (0.18.4) One wiki on two Macs, kept in step by sync, with a history on each.
# The other Mac updated first, and what it did arrived here as unsaved changes.
# The pages are taken in by the save after a reply; the rules file and the
# extras file were then called the owner's on this Mac, and never saved.
case_by_sync() {
  start by_sync
  make_wiki "$HOME_DIR" "$SBX" old-wiki-0.9.3
  local other="$ROOT/by_sync/other-mac"
  mkdir -p "$other/home/.config/moblee"
  cp -R "$SBX" "$other/wiki"
  run_update "$other/home" "$other/wiki"
  rsync -a --exclude .git "$other/wiki/" "$SBX/"
  ( cd "$SBX" && git add -A -- wiki "Daily Notes" .moblee VERSION && git commit -qm "saved automatically: what arrived" ) >/dev/null 2>&1
  ( cd "$SBX" && git status --porcelain ) > "$HOME_DIR/arrived.txt"
  has   "$HOME_DIR/arrived.txt" " CLAUDE.md" "the other Mac's rules file arrives here unsaved"
  has   "$HOME_DIR/arrived.txt" "orient-extras.sh" "and so does the extras file"
  run_update "$HOME_DIR" "$SBX"
  hasnt "$HOME_DIR/update-output.txt" "held changes of yours" "the update here calls neither the owner's"
  same  "$(cd "$SBX" && git status --porcelain | wc -l | tr -d ' ')" "0" "and saves them both"
  # one line of the owner's, written on the other Mac, makes it theirs
  start by_sync_owner
  make_wiki "$HOME_DIR" "$SBX" old-wiki-0.9.3
  rsync -a --exclude .git "$other/wiki/" "$SBX/"
  printf '\nA rule of my own, from the other Mac.\n' >> "$SBX/CLAUDE.md"
  ( cd "$SBX" && git add -A -- wiki "Daily Notes" .moblee VERSION && git commit -qm "saved automatically: what arrived" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  has   "$HOME_DIR/update-output.txt" "CLAUDE.md held changes of yours" "with a line of the owner's in it, it is theirs"
  has   "$SBX/CLAUDE.md" "A rule of my own, from the other Mac." "and is as they left it"
}

# --------------------------------------------------------------------------
# (0.18.4) The Mail Pass page is added only where there is none, so an owner who
# had it never got newer wording; and it holds the owner's answers, so it is
# never replaced. The page is laid down here in its 0.18.3 words, by putting
# them back into the page this pack ships.
case_mail_pass() {
  start mail_pass
  make_wiki "$HOME_DIR" "$SBX"
  local page="$SBX/wiki/Wiki Operations/Mail Pass.md" shipped="$PACKAGE_ROOT/vault-template/wiki/Wiki Operations/Mail Pass.md"
  python3 "$FIXTURES/mail-pass-0183.py" "$shipped" "$page"
  printf '\n- My own answer: leave everything from the school unread.\n' >> "$page"
  cp "$page" "$HOME_DIR/page-before.md"
  ( cd "$SBX" && git add -A && git commit -qm "the owner's mail pass" ) >/dev/null 2>&1
  has "$page" "A Gmail move times out" "the page starts in its older words"
  run_update "$HOME_DIR" "$SBX"
  hasnt "$page" "- **A Gmail move times out**" "wording that is still Moblee's own is brought up to date"
  has   "$page" "Marking read or a Gmail move times out" "to what this Moblee says"
  cp "$shipped" "$HOME_DIR/page-wanted.md"
  printf '\n- My own answer: leave everything from the school unread.\n' >> "$HOME_DIR/page-wanted.md"
  if cmp -s "$page" "$HOME_DIR/page-wanted.md"; then ok "and nothing else on the page is changed, the owner's answer included"
  else bad "and nothing else on the page is changed, the owner's answer included"; fi
  if find "$HOME_DIR/.config/moblee/backups" -name 'Mail Pass.md' -exec cmp -s {} "$HOME_DIR/page-before.md" \; -print | grep -q .; then
    ok "the page as it was is kept"; else bad "the page as it was is kept"; fi
  ( cd "$SBX" && git log -1 --name-only --format=%s -- "wiki/Wiki Operations/Mail Pass.md" ) > "$HOME_DIR/mail-commit.txt"
  has   "$HOME_DIR/mail-commit.txt" "moblee: updated" "and the change is in the update's own save"
  cp "$page" "$HOME_DIR/page-after.md"
  run_update "$HOME_DIR" "$SBX"
  if cmp -s "$page" "$HOME_DIR/page-after.md"; then ok "a second update changes nothing on it"; else bad "a second update changes nothing on it"; fi

  # a line the owner has edited, and a page with their work not yet saved
  start mail_pass_edited
  make_wiki "$HOME_DIR" "$SBX"
  page="$SBX/wiki/Wiki Operations/Mail Pass.md"
  python3 "$FIXTURES/mail-pass-0183.py" "$shipped" "$page" "Gmail accounts in Mail are slow." "Mine is slow on Mondays."
  ( cd "$SBX" && git add -A && git commit -qm "the owner's mail pass" ) >/dev/null 2>&1
  run_update "$HOME_DIR" "$SBX"
  has   "$page" "Mine is slow on Mondays." "a line the owner has edited is left alone"
  has   "$page" "Run it in the background and wait for it" "while the others are brought up to date"
  start mail_pass_unsaved
  make_wiki "$HOME_DIR" "$SBX"
  page="$SBX/wiki/Wiki Operations/Mail Pass.md"
  python3 "$FIXTURES/mail-pass-0183.py" "$shipped" "$page"
  ( cd "$SBX" && git add -A && git commit -qm "the owner's mail pass" ) >/dev/null 2>&1
  printf '\nhalf an answer\n' >> "$page"
  cp "$page" "$HOME_DIR/page-before.md"
  run_update "$HOME_DIR" "$SBX"
  if cmp -s "$page" "$HOME_DIR/page-before.md"; then ok "a page with work of the owner's not yet saved is left as it is"
  else bad "a page with work of the owner's not yet saved is left as it is"; fi
}

for c in happy refused extras dashboard_kept recall_refreshed owners_pages partly backups index protected twice shrink owners_words gitignore name_clash owners_uncommitted staged_leftovers linked clash_keeps_safety second_mac chatgpt_memory saving moved_out old_job newer locked detached killed by_sync mail_pass; do
  wanted "$c" && "case_$c"
done

printf '\n'
if [[ $FAIL -eq 0 ]]; then
  green "update-test: $PASS checks passed, 0 failed"
else
  red "update-test: $PASS passed, $FAIL FAILED"
  for f in "${FAILED[@]}"; do red "  - $f"; done
fi
printf 'scratch kept for inspection: %s\n' "$ROOT"
exit $(( FAIL > 0 ? 1 : 0 ))
