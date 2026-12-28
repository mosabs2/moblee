# ──────────────────────────────────────────────────────────────────────────────
# vault — session-start ritual for your Moblee wiki.
#
# Append this whole block to ~/.zshrc (the Moblee installer offers to do this
# for you), then open a new Terminal or run `source ~/.zshrc`. At the start of
# any session, type `vault` and press Enter before doing anything else.
#
# Configuration:
#   The function reads the vault path from ~/.config/moblee/vault-path first.
#   If that file is missing, it falls back to $HOME/Wiki/MyWiki. Override by
#   editing the path file or by setting $MOBLEE_VAULT_DIR in your shell.
#
# What it does, in order:
#   1. cd into the vault.
#   2. Show what changed since the last commit (`git status --short`).
#   3. If the working tree is dirty, auto-commit with a
#      "session start <timestamp>: commit pending Cowork changes" message.
#      (0.18.4) A lock file in the way (.git/index.lock) is waited for, and
#      then said, in the check-up's words: it is never taken away, because a
#      git command may be using it. A folder with a history of its own is left
#      out, since git would record a bare marker for it and none of its files.
#   4. Print the last 5 commits so recent history is visible.
#   5. Confirm you're ready to start your assistant.
#
# You do not need to remember individual pending-commit scripts; git itself
# tracks every change and `vault` commits whatever has accumulated.
# ──────────────────────────────────────────────────────────────────────────────

vault() {
  local vault_dir

  # --- Resolve the vault path ---------------------------------------------------
  if [[ -n "${MOBLEE_VAULT_DIR:-}" ]]; then
    vault_dir="$MOBLEE_VAULT_DIR"
  elif [[ -f "$HOME/.config/moblee/vault-path" ]]; then
    vault_dir="$(cat "$HOME/.config/moblee/vault-path")"
  else
    vault_dir="$HOME/Wiki/MyWiki"
  fi

  # --- Step 1: cd into the vault ------------------------------------------------
  if ! cd "$vault_dir" 2>/dev/null; then
    print -u2 "vault: could not cd into $vault_dir"
    print -u2 "       (configure the path in ~/.config/moblee/vault-path or"
    print -u2 "        set \$MOBLEE_VAULT_DIR in your shell)"
    return 1
  fi

  printf '\n── Vault ──\n'
  printf '%s\n' "$PWD"

  # --- Step 2: verify we are inside a git repo ---------------------------------
  if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    print -u2 "vault: $vault_dir is not a git repository."
    return 1
  fi

  # --- Step 3: surface git author identity hint (non-fatal) --------------------
  if [[ -z "$(git config user.name 2>/dev/null)" || -z "$(git config user.email 2>/dev/null)" ]]; then
    printf '\nNote: git user.name / user.email not configured.\n'
    printf '      Set with: git config --global user.name  "Your Name"\n'
    printf '               git config --global user.email "you@example.com"\n'
  fi

  # --- Step 4: show what's changed since the last commit -----------------------
  printf '\n── Git status ──\n'
  git status --short

  # --- Step 5: auto-commit if dirty -------------------------------------------
  if [[ -n "$(git status --porcelain 2>/dev/null)" ]]; then
    # A git command that is running holds this file for a moment; one that
    # stopped part-way leaves it for good. One over five minutes old is left
    # behind, unless an end-of-reply save is running, which has no time limit.
    # The save holds a lock on a file of its own; asking for that one, in a
    # shell that ends at once, is how the check-up tells too.
    local lock saving waited=0 left_behind="" minutes
    lock="$(git rev-parse --git-path index.lock)"
    saving="$(git rev-parse --git-path turn-end-commit.lock)"
    while [[ -e "$lock" ]]; do
      if [[ -n "$(find "$lock" -mmin +5 2>/dev/null)" ]] \
         && { [[ ! -e "$saving" ]] || ( zmodload zsh/system && zsystem flock -t 0 "$saving" ) 2>/dev/null }; then
        left_behind=yes
        break
      fi
      (( waited >= ${MOBLEE_LOCK_WAIT:-20} )) && break
      sleep 1
      waited=$(( waited + 1 ))
    done
    if [[ -n "$left_behind" ]]; then
      minutes=$(( ( $(date +%s) - $(/usr/bin/stat -f %m "$lock") ) / 60 ))
      print -u2 "vault: Nothing was saved. A lock file left behind by a git command that is no longer"
      print -u2 "       running is stopping every save in this wiki, and has been for $minutes minutes. Until it"
      print -u2 "       is taken away, nothing is saved. Nothing is lost, and nothing in the wiki is changed"
      print -u2 "       by it; the file is .git/index.lock inside the wiki. Say to your assistant:"
      print -u2 "       \"read me field guide F49, and follow it\"."
      return 1
    elif [[ -e "$lock" ]]; then
      print -u2 "vault: Nothing was saved, because a git command in the wiki is still running. Type vault"
      print -u2 "       again in a few minutes."
      return 1
    fi

    # Folders with a history of their own: the ones git does not hold (a /
    # at the end of the name), and the ones it holds as a marker already.
    local entry
    local -a apart
    for entry in "${(@0)$(git status --porcelain=v1 -z --untracked-files=all)}"; do
      [[ "$entry" == '?? '*/ ]] && apart+=(":(exclude,top,literal)${${entry#???}%/}")
    done
    for entry in "${(@0)$(git ls-files -s -z)}"; do
      [[ "$entry" == '160000 '* ]] && apart+=(":(exclude,top,literal)${entry#*$'\t'}")
    done

    local stamp
    stamp="$(date '+%Y-%m-%d %H:%M %Z')"

    printf '\n── Auto-commit ──\n'
    printf 'Staging all changes…\n'
    if ! git add -- . "${apart[@]}"; then
      print -u2 "vault: git add failed."
      return 1
    fi

    if git diff --cached --quiet; then
      printf 'Nothing to save: what is left is in folders that keep a history of their own.\n'
    elif git commit -m "session start ${stamp}: commit pending Cowork changes"; then
      printf 'Pending changes committed.\n'
    else
      print -u2 "vault: git commit failed. Inspect manually."
      return 1
    fi
  else
    printf '\nWorking tree clean — nothing to commit.\n'
  fi

  # --- Step 6: show recent history --------------------------------------------
  printf '\n── Last 5 commits ──\n'
  git log --oneline -5

  # --- Step 7: ready signal ----------------------------------------------------
  # The ChatGPT line below: <!-- verify on testdev -->
  printf '\nReady.\n'
  printf 'With Claude: run `claude` to start Claude Code.\n'
  printf 'With ChatGPT: open ChatGPT and, from its File menu, choose Open Folder and pick your wiki folder.\n'
  printf 'Make sure Work is chosen at the top of the window, and not Chat, before you type.\n\n'
}
