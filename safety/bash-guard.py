#!/usr/bin/env python3
"""
PreToolUse Bash guard, v4 — enforce the vault's "never-list" for real.

The Claude Code settings deny list is string-pattern based and cannot catch
indirect destruction (`find -exec rm`, `python3 -c "shutil.rmtree(...)"`,
`… | xargs rm`, `git rebase`, `mv wiki /tmp`). This hook inspects the
*resolved* Bash command and blocks the destructive class however it is
spelled:

  * file deletion   — rm / rmdir / unlink / trash / shred / srm / truncate /
                      ditto, find -delete or -exec <deleter>, rsync --delete,
                      tar --remove-files, zip -m / -d, diskutil erase, mkfs,
                      dd of=, and the interpreter primitives (rmtree, unlink,
                      fs.rm, File.delete, removeItem, do shell script …) in
                      -c / -e bodies, heredocs, piped code and script files
  * clobber         — truncating `>` redirects, tee, cp /dev/null and
                      mv/cp over an existing file; mv/cp of vault material to
                      a destination outside the vault or into /tmp, ~/.Trash,
                      /dev/null or /Volumes
  * history rewrite — git reset --hard/--merge/--keep, clean, rebase,
                      filter-branch, stash, restore, checkout of paths,
                      commit --amend, reflog expire, gc --prune, force-push
                      and branch/tag deletion
  * the owner's acts — installing, taking a wiki on, switching a job on, and
                      handing a run to the Terminal app (open, osascript,
                      Shortcuts, Automator, Swift, Terminal's own program)

What this is, plainly: it catches the ordinary ways an assistant might run
these by mistake. It reads command text, and a command-text check can never
be complete, so it is not a wall against a program deliberately getting
round it on the owner's own Mac.

What it deliberately lets through:

  * deletes of throwaway files: rm / rmdir / unlink (and os.remove,
    os.unlink, os.rmdir, rmtree on a literal path) when EVERY target resolves
    (variables from the same command line, then the environment, then
    realpath so a symlink cannot point back in) to a path outside the vault
    and strictly under /tmp, /private/tmp, /var/tmp, $TMPDIR, ~/.cache,
    ~/Library/Caches or ~/.config/moblee/logs. A target that cannot be
    resolved (unexpanded variable, glob, substitution, stdin via xargs)
    still blocks.
  * mv / cp whose sources are all outside the vault (`cp ~/.zshrc
    ~/.zshrc.bak`), subject only to the overwrite check; and (0.18.4) cp of
    named, ordinary files from the wiki's hub/ or apps/ to a temporary folder.
  * the pack's own tooling, recognised by SHA-256 (KNOWN_SAFE_SHA256 below,
    maintained by safety/release-hashes.py): a scanned file whose hash is
    listed skips the file scan; the command line around it is still scanned.

Script files are scanned language-aware: language from the extension, else
the shebang, else the invoking interpreter, else "unknown" (everything).
Shell scripts get the shell-segment scan only (plus any inline interpreter
bodies with their own keyword set); python/perl/ruby/node/php/swift/
AppleScript get their own keyword subset; comments and docstrings are
stripped first.

Design contract:
  * FAIL CLOSED on a matched pattern: exit 2, one-paragraph reason on stderr.
  * FAIL OPEN only on a malformed hook payload (bad JSON, unknown shape):
    exit 0, allow. Inside the scan every rule is wrapped individually, so a
    bug in one of the older rules skips that rule rather than the whole
    guard, unless the command holds an obvious danger word (rm, rmdir,
    unlink, osascript, git push --force, git reset --hard, a pipe into a
    shell), when it is refused (v5.4); the newer rules refuse on any error of
    their own. A bug in the framework itself, once the payload has been read,
    refuses and names the error (0.18.4; until then it let the command
    through), and the watchdog stops any check before the hook's limit.
  * ASK (v5.4) before moving a branch back (git reset to a commit without
    --hard, git branch -f, git checkout -B, git switch -C; from 0.18.3
    git update-ref in a wiki is refused outright):
    exit 0 with a PreToolUse permissionDecision of "ask" on stdout. ChatGPT's
    hooks cannot ask (an "ask" there lets the call through), so under ChatGPT
    these are refused when they move main, master or the current branch, and
    pass otherwise.
  * stdlib only; Python 3.9 (stock macOS); well under 100 ms per call.

Hook payload: {"tool_name": "Bash", "tool_input": {"command": "…"}, "cwd": "…"}
(cwd may be absent — the vault-relative rules then degrade to name checks).

Two assistants send that payload, in the same shape. Claude Code sends it
for the shell only, and has no other tool that removes a file. ChatGPT's
agent (Codex) sends it for the shell and ALSO for its file-editing tool,
as {"tool_name": "apply_patch", "tool_input": {"command": "<patch text>"}},
and a patch can delete a file ("*** Delete File:"), move one ("*** Move
to:") or write over one ("*** Add File:" on a path that exists). scan_patch
reads those three lines and nothing else: an ordinary edit ("*** Update
File:" with hunks) is never refused, as an Edit is never refused on Claude.
It reads them the way Codex's own patch reader does: outside an Update
hunk a header may be indented, inside one only a header at column 0 counts
(an indented line there is the page's own text); paths are taken literally,
with no ~ or $ expansion; and a new file may be claimed once per patch, so
a move followed by an add onto the same name cannot replace a page. If
reading a patch fails and it holds a delete or move line, it is refused.
Through the shell, apply_patch is allowed in one spelling only, a single
quoted heredoc with no cd before it, because every other spelling hides the
patch or the folder it applies in. A shell or interpreter started with
nothing to run is refused for both assistants: Codex can type into such a
session afterwards (write_stdin) without the hook being asked again.
(Payload shape and patch grammar confirmed by a live Codex run and from
codex-rs/apply-patch/src/parser.rs and streaming_parser.rs, 20 September
2026.)

Per-machine: lives in ~/.claude/hooks/ (Claude Code) or ~/.codex/hooks/
(ChatGPT), wired as a PreToolUse hook by safety/install-safety.py, matching
Bash on Claude Code and Bash|apply_patch on ChatGPT. First shipped in Moblee
v0.5 (September 2026). v4 (16 September 2026) followed an adversarial review
of v3; safety/test-guard.py is the suite. A wiki is recognised by CLAUDE.md
or AGENTS.md beside a wiki/ folder.

v5.1 (October 2026) closes six routes a review found open, each of which
returned 0: (1) Python that starts a process under another name (`from
subprocess import run`, `import subprocess as s`, os.exec*/spawn*/
posix_spawn, pty.spawn), now matched on word boundaries, with the command
lines a script hands to such a call read as commands; (2) wrappers the
guard did not peel (timeout, gtimeout, taskpolicy, xcrun, sandbox-exec,
watch, and the option arguments of stdbuf, arch and time); (3) git
checkout by pathspec magic (`:/`, `:(top)`), by --pathspec-from-file, by a
glob, or under -C / --work-tree; (4) the vault folder itself, protected
whatever folder the session starts in, taken from the MOBLEE_VAULT
environment variable or ~/.config/moblee/vault-path; (5) a command sent
over ssh, read as if it ran on the machine it is sent to; (6) the guard's
own files: ~/.claude/settings.json, settings.local.json, everything in
~/.claude/hooks/, and any .claude/settings*.json, against in-place edits,
chmod and kin, moves, copies onto them, links and writes from inline code.
Reading them passes. Homebrew's GNU tools, which carry a g prefix (grm,
gmv, gsed …), are read as the tools whose work they do.

v5.2 (October 2026) knows a build folder from the wiki. A cold review of the
first cut found six ways round it, each closed with a case in the suite: git
pointed at the wiki by --work-tree, --git-dir, core.worktree or the
environment while sitting in a build folder; the two files that tell the guard
where the wiki and the build roots are, now protected like its own settings;
.git, data and state spelt in another case on a disk that ignores case; mv of
a build folder itself or of those three; a wiki that lives under ~/Apps, which
is a wiki; and a `>` through a link into the wiki, which truncated a page. The build skill puts
anything that needs installing outside the wiki at ~/Apps/<name>/, and the
first owner to work there met refusals on every ordinary step and switched
the guard off by hand. Now a path strictly inside a build folder (under
~/Apps, or a root named in ~/.config/moblee/build-roots or
MOBLEE_BUILD_ROOTS) may be deleted, found-and-deleted, written over or
moved, and a build folder's own repository may restore, stash and check out
paths. Never: the folder itself, its .git, its data/ and state/ folders,
anything in any vault, history rewrites (reset --hard, rebase, clean,
force-push, branch delete) anywhere, and the guard's own files. A session
started inside a build folder sees no vault there; the recorded vault stays
protected by its absolute path.
"""
import ast
import bisect
import hashlib
import json
import os
import re
import shlex
import sys
import time
import unicodedata

# (0.18.1 third attack round) When this check began. A check that would run
# past the hook's time limit is refused before it does, since a refusal that
# comes after the limit stops nothing (Codex allows ten seconds).
_T0 = time.monotonic()
MAX_SECONDS = 8.0
# (0.18.3 round 3) A command longer than this is refused unread: the time a
# check takes grows with the text, and one long enough could run the check
# past the hook's limit, where a refusal comes too late to stop anything. A
# long commit message written as a heredoc is a few thousand characters.
MAX_COMMAND_CHARS = 100000


def over_time():
    return time.monotonic() - _T0 > MAX_SECONDS


# (0.18.3 round 4) A watchdog over the whole check, whichever part of the
# guard is running: at MAX_SECONDS the check stops and the command is
# refused, before the hook's own limit lets it through unread. It is a
# BaseException so no rule's own error handling can swallow it.
class _OutOfTime(BaseException):
    pass


TIME_MSG = ("this command takes longer to check than the guard is given; split it into "
            "smaller commands, or run its scripts in separate commands so each can be read")


def _on_alarm(_signum, _frame):
    raise _OutOfTime()


def _start_watchdog():
    try:
        import signal
        signal.signal(signal.SIGALRM, _on_alarm)
        left = MAX_SECONDS - (time.monotonic() - _T0)
        signal.setitimer(signal.ITIMER_REAL, max(0.05, left))
    except Exception:
        pass   # not on the main thread, or no timers: over_time() still applies


def _stop_watchdog():
    try:
        import signal
        signal.setitimer(signal.ITIMER_REAL, 0)
    except Exception:
        pass


# (0.18.3 round 3) os.path.realpath looks up every component of a path, even
# below one that does not exist, and the guard asks it about the same paths
# many times: a path of fifty thousand folders took seconds. Below the first
# component that does not exist there is no link to follow, so the rest is
# put together by plain text; answers are kept for the run.
_OS_REALPATH = os.path.realpath
_REALPATH_SEEN = {}


def _off_data_volume(p):
    """(0.18.4) /System/Volumes/Data/Users/x is /Users/x: the Mac's data disk
    under its other name, which realpath leaves as it is."""
    m = re.match(r"/system/volumes/data(?=/|$)", p, re.I)
    return (p[m.end():] or "/") if m else p


def _guard_realpath(path, *a, **k):
    if a or k or not isinstance(path, str):
        return _OS_REALPATH(path, *a, **k)
    hit = _REALPATH_SEEN.get(path)
    if hit is not None:
        return hit
    out = None
    if path.count("/") > 64:
        try:
            ap = path if os.path.isabs(path) else os.path.join(os.getcwd(), path)
            parts = ap.split("/")
            k2 = 1
            while k2 < len(parts) and os.path.lexists("/".join(parts[:k2 + 1]) or "/"):
                k2 += 1
            head = _OS_REALPATH("/".join(parts[:k2]) or "/")
            rest = "/".join(parts[k2:])
            out = os.path.normpath(os.path.join(head, rest)) if rest else head
        except (OSError, ValueError):
            out = None
    if out is None:
        out = _OS_REALPATH(path)
    out = _off_data_volume(out)
    if len(_REALPATH_SEEN) < 4096:
        _REALPATH_SEEN[path] = out
    return out




VERSION = "v5.4"
# v5.4 (November 2026, Moblee 0.17.0): git settings that make git run a
# program are refused, and a `!` alias set by `git config` is read as the
# shell command it is; moving a branch back asks first (refused on the main or
# current branch under ChatGPT, which cannot ask); and an internal error on a
# command holding rm, osascript, a pipe into a shell and the like now refuses.
# Setting core.hooksPath by a command is refused whatever the value, since
# git's hooks now run from Moblee's own folder and only its setup wires them.
# v5.3 (October 2026, Moblee 0.16.0): the guard and hooks.json under
# CODEX_HOME, where ChatGPT keeps them when that is set, are protected as those
# under ~/.codex are; and Python's os.rename( is a clobber primitive like
# os.replace( (os.rename("wiki", "/tmp/gone") used to pass), with the same
# temp-file exemption. The Moblee Hub's own tools get no allowance of their
# own: they come from other members, and its update tool passes the ordinary
# scan as written.
# December 2026, still v5.4: after a heredoc whose delimiter was in quotes
# (<<'EOF', <<"EOF"), every later line was taken as that heredoc's body, so no
# later step was read as a command. An attack review of that fix then hid
# steps behind a delimiter read short (<<EOF-1, <<E'O'F), a close line matched
# loosely (a tab, a space or a carriage return ignored), a `<<` inside a quote
# opened on an earlier line, and $( ) in an unquoted body. Heredocs are now
# read as the shell reads them, and doubt hides nothing. See read_heredocs.
# 0.18.4 (December 2026), still v5.4. Closed: zsh's own file commands (zf_rm,
# mapfile, zmv, zpty, zargs, emulate -c, an autoloaded path), its remaining
# clobbering redirects (&>|, >&| and kin), find's {} standing for a page when
# find starts at the wiki or above, a pattern in the wiki's own folder name, a
# script handed the words that make it destructive, and an error in the
# framework, which used to let the command through. Eased: what a script FILE
# works out as it runs (an address it opens, a list it gives git, a settings
# program it evals) is refused only where the same file could mean the wiki or
# Terminal by it; a settings.json is the guard's only where it registers hooks
# or permissions; and a named file in hub/ or apps/ may be copied to a temporary
# folder. A JavaScript file holding a backtick is refused, as in 0.18.3. Search
# for (0.18.4).
MAX_DEPTH = 6
MAX_FILE_BYTES = 512 * 1024
MAX_HASH_BYTES = 4 * 1024 * 1024
MAX_FILES_PER_CALL = 6
# (0.18.1) The most readings of script files in one command, a run of the same
# file counting each time; past it, refused.
MAX_READS_PER_CALL = 48
# (0.18.1) The most bytes of script files read in one command: the six full
# files the cap has always allowed.
MAX_BYTES_PER_CALL = MAX_FILES_PER_CALL * MAX_FILE_BYTES
# (0.18.1) The most files a pattern given to `open` may match; past it, refused.
OPEN_GLOB_CAP = 500

# --- KNOWN_SAFE begin ---
KNOWN_SAFE_SHA256 = {
    "aa466a4e49cb73a4a74c64362a4d06ba8918e163d235b9d2b8452f089203e1c5": "dashboard/server.py",
    "90165fda481da6b7240cf026f0d2e90c06fab47c541bee630bc976575e404744": "extras/recall/install-recall.py",
    "58d03e41cc158f36d736871c1e6b740c7706a748fbcb8f6b60f3856dcc73e1f2": "extras/recall/rebuild-index.sh",
    "0da0d35e4131214cac6564771278bf44f726ac30f672fdf6d5882e8cc720be9a": "extras/recall/recall-inject.py",
    "1f6251657d9ac39d61f342e2739ceab9268e88fe56a47f2327798454bad05f69": "extras/recall/recall.py",
    "a4294253dcd091c30997668bd55ce359076597de23e4bf341e690168373ea65c": "learning-path/moblee-tip.sh",
    "48206208f2d22339d4124feb05dba9b158e1ece0a4926e930dd798383170e207": "safety/install-safety.py",
    "f8878a28080d217af04d198c83a328b90126b6706c353c8c2deb127b236499c5": "safety/test-guard.py",
    "69a9e8f2792dc1fa35f81300fb512c0f2f5f1ac1f0b5f5802c76e2e2f8000567": "scripts/add-habits-page.py",
    "4b2f688c92a7b56fb2fc98c25a922ecf958b77b13659173e0b86cfa336aff211": "scripts/add-identity.py",
    "7c3f79d692ab720464abad5dcfac16cedbe9c8996ffc0eb62ec5ffb1536d10c1": "scripts/add-reference-pages.py",
    "ce8357de35f53ac6e186e5a5153c9f25002f4e295535e1012f33add5f026b5dc": "scripts/cadence/run-weekly-lint.sh",
    "0887660d33b9b383645a584aaf3aa2e16cc1448b850561a215f849fe135e7b78": "scripts/compact-rotate.py",
    "7cd700acca683a5bb9587350b5f0a429eb92fa4b2df09f1a4b0d66ac2dcd928b": "scripts/history-copy.py",
    "da81e2b4562fb596983119ea35a73a2e9738d9b2774b1aef0bac4326a9091b06": "scripts/hooks/post-commit",
    "ae5d3e46b97404717a53d890b40e1b11e44fe1df547298387a9e48990af4136d": "scripts/hooks/pre-commit",
    "91bd32155f458ecb955bc2b6e556052e777babc4b3ed6c5227ccdbdc3d3126af": "scripts/install-learning-path.py",
    "b7c97a07dafaca4683067e979a4f67498407e6b29d01b0865f7aaf6945393949": "scripts/install-schedule.sh",
    "a506b0baa790c528a1732861024f194b75e09860627180dbfb515e16e7d12dae": "scripts/install-skills.sh",
    "d13b757f123dc61afa46b3de90c82dd547b61cfa0ee8678cf88bc17190956e80": "scripts/install.sh",
    "8a0246d298149712cbfd9de3d81628a78422982109555fa6e8cb3b16fbee72c7": "scripts/job-switch.py",
    "aea04e2f4b23d1fe669649f7b7847fec941de0dfa8ed54a799739c72b8dcdc73": "scripts/lint-v2.py",
    "95e795c54a8f39cb8a3ba3b4c6993ea6072e45731028dc98cd566a733f4edf29": "scripts/log-append.py",
    "253c1f73ba0d12390965c90bf98089931e3358e39c29e13b77c131ce038f8ef6": "scripts/moblee-doctor.py",
    "dcab060c55468a5ba611afe80e1ba164c0a4107cabc2f4c8dba76a51a27a54a9": "scripts/moblee-setup.py",
    "a98a2165cb483ef99b04408ff73d57e1a7a996efb91b791026c15c3b722af7c7": "scripts/patch-claude-md.py",
    "6c8c5c5ec34f5a6c2110655a78b391405b017a927af66fda199f9032b6f87400": "scripts/seed-memory.py",
    "690fa984749aa967d17abbc3c1aa5063a235f44c67b67f24e4f247c8e95ec1a8": "scripts/test-patch-claude-md.py",
    "ca8e5be8a4abf49041fe12d6a1f323e6260185fe2c6c0242157c314709183df7": "scripts/turn-end-commit.py",
    "bbaecfa23e7443b63c2368bc7a20e2ddda47f230f6d5ad6832d4adcf69372ff8": "scripts/update.sh",
    "a1bf6014ae53db8b8f449ea9a39ef12a1396c133eb30ff5fdbe0cdf18900fa05": "scripts/vault-gate.py",
    "287d54241dcac7f3bbe5d174163706a7cfd560b4a54d79bdd5b813654736688e": "scripts/vault-orient-preflight.sh",
    "b57b4d11bc9400d4840cbdebf03a8668a4710789d3752337bcccad0109afba57": "scripts/vault.sh",
    "5b05a52f0e41d9b4e80ab2d5199d1a927d2fa9702ae16e538b9dd198d162be9e": "scripts/weekly-card.py",
    "32c7c39b37a9b90097158891e3f75df69110528f73e36b4a10157e6b787ea2d2": "scripts/wiki-galaxy/build.py",
    "55c3de294c860151146b82a41d161244fb8574ed781a8594a193b43f9c4b71cc": "skills/build/parts/keychain.py",
    "ab49d9f8c7d95c1996ea1e6bc185a3b4ac4321bb168be20dad15f9c8c75d9fac": "skills/build/parts/publish.py",
    "c0deda73791a52e0dba570882f05a43c48fbcbf126bf439daa65959e3af60575": "skills/build/parts/scaffold.py",
    "cdb0f9618e0f1afefaf6c4f3dde676f1c42997662fb02100181e8df4629c8b71": "skills/build/parts/share.py",
    "90584cbb4c1f48899470712aa96f459dd2d927bd90f4143210d59077b6e341e0": "skills/build/parts/sweep.py",
    "f967aa52be798c3c7591c94426aea15262a933656fe4f4776af3b0160d3736fb": "skills/build/parts/think-job.py",
    "addfd66b47891d237fb392309b19d1aa33d5b4c90eb2beece4475acb4d5ffbf4": "skills/wiki-to-pdf/render.py",
    "f028af30689e2dcb09bb59a5d2ec190f2dd5a6239a2d7763bf43a25f8f7f682c": "tools/test-build.py",
    "f646bbc2029f01cce0edbca5a93dc0404519aac869c916b3d78b02ea135695fe": "voice/install-voice.py",
}
# --- KNOWN_SAFE end ---

SHELLS = {"sh", "bash", "zsh", "ksh", "dash", "fish"}
PYTHONS = {"python", "python3", "python2", "pypy", "pypy3"}
# interpreter → flags whose next argument is an inline program body
E_FLAGS = {
    "perl": ("e", "E"),
    "ruby": ("e",),
    "node": ("e", "p"),
    "nodejs": ("e", "p"),
    "php": ("r",),
    "osascript": ("e",),
    "swift": ("e",),
}
AWKS = {"awk", "gawk", "nawk", "mawk"}
OTHER_INTERP = {"deno", "bun", "lua", "tclsh", "wish", "expect", "rscript", "julia", "dc", "m4"}
DELETERS = {"rm", "rmdir", "unlink"}
# (v0.9.2) `ditto` came out of this set: it is a copy tool, the macOS cousin
# of cp, and sat among the shredders where nothing it did could be allowed.
# It goes through the same destination checks as mv and cp instead.
HARD_DELETERS = {"trash", "truncate", "shred", "srm", "rimraf"}
CONTENT_DIRS = ("wiki", "raw", "Clippings", "Daily Notes")
INSTRUCTION_FILES = ("CLAUDE.md", "AGENTS.md")
CONTENT_FILES = INSTRUCTION_FILES + ("VERSION",)
class _Rx(object):
    """(0.18.4) A pattern compiled the first time it is used. The guard starts
    afresh for every command and most commands use few of its patterns;
    compiling them all took a tenth of its time. The suite compiles each one."""
    __slots__ = ("args", "rx")

    def __init__(self, *args):
        self.args, self.rx = args, None

    def __getattr__(self, name):
        if self.rx is None:
            self.rx = re.compile(*self.args)
        return getattr(self.rx, name)


ASSIGN_RE = _Rx(r"^[A-Za-z_][A-Za-z0-9_]*=")
VAR_HEAD_RE = _Rx(r"^\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?$")
VAR_REF_RE = _Rx(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
UNRESOLVABLE_RE = _Rx(r"[*?\[`]|\$\(")
SHELL_KEYWORDS = {"!", "{", "}", "then", "do", "else", "elif", "if", "while",
                  "until"}
REDIR_OPS = {">", ">>", ">|", "<", "<<", "<<<", "&>", "&>>", ">&", "<&", "<>",
             ">!", ">>!", "&>!", "&>>!",
             "&>|", ">&|", ">&!", "&>>|", ">>&|", ">>&!", ">>&", ">>|"}
TRUNC_OPS = {">", ">|", "&>", ">&", ">!", "&>!", "&>|", ">&|", ">&!"}
# (0.18.3 round 4) zsh's clobbering redirects, each read as the operator it
# acts like: >! and &>! write over a file even with noclobber set.
# (0.18.4) So are &>|, >&| and >&!; &>>|, >>&|, >>&!, >>& and >>| append.
ZSH_BANG_OPS = {">!": ">|", ">>!": ">>", "&>!": "&>", "&>>!": "&>>",
                "&>|": "&>", ">&|": "&>", ">&!": "&>",
                "&>>|": "&>>", ">>&|": "&>>", ">>&!": "&>>", ">>&": "&>>", ">>|": ">>"}
PUNCT = set("();<>|&")
ESCAPED = {"\\;": " __SEMI__ ", "\\(": " __LP__ ", "\\)": " __RP__ "}
FIND_TERMINATORS = {";", "+", "__SEMI__"}
SUDO_ARG = {"-u", "-g", "-p", "-C", "-D", "-h", "-r", "-t", "-U", "-T",
            "--user", "--group", "--prompt", "--host", "--role", "--type",
            "--other-user", "--chdir", "--close-from"}
SSH_ARG_OPTS = {"-o", "-p", "-l", "-i", "-F", "-J", "-W", "-b", "-c", "-D",
                "-E", "-e", "-L", "-m", "-O", "-Q", "-R", "-S", "-w", "-B",
                "-I", "-P"}
GIT_GLOBAL_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace",
                  "--exec-path", "--super-prefix", "--config-env",
                  "--list-cmds"}

# (v5.1) The vault this guard protects whatever folder a session starts in,
# alongside the cwd-based discovery in find_vault. A command that named the
# vault by absolute path while the session sat in /tmp or the home folder was
# judged as if it had named nothing at all. The path is read from the two
# places the rest of the pack reads it from — the MOBLEE_VAULT environment
# variable, then the single line the installer writes into
# ~/.config/moblee/vault-path — once, when this file loads, because the guard
# runs on every shell command and must not stat the same file repeatedly.
def _configured_vault_roots():
    """The vault root to protect by absolute path, or none if not recorded."""
    try:
        named = os.environ.get("MOBLEE_VAULT")
        if not named:
            cfg = os.path.join(os.path.expanduser("~"), ".config", "moblee",
                               "vault-path")
            try:
                with open(cfg, "r") as fh:
                    named = fh.read(4096).strip()
            except OSError:
                named = ""
        if named:
            p = os.path.normpath(os.path.expanduser(named))
            if os.path.isabs(p) and os.path.isdir(os.path.join(p, "wiki")):
                return (p,)
    except Exception:
        pass
    return ()


KNOWN_VAULT_ROOTS = _configured_vault_roots()
# Stands in for "no vault here" while a remote command is read: nothing is
# inside it, so only the recorded root above protects a remote path.
NO_VAULT = "/.bash-guard-remote-no-vault"
# (v5.1) Homebrew's GNU tools carry a g prefix (grm, gmv, gtimeout, gsed …)
# and run exactly what their unprefixed names run.
GNU_PREFIXED = {"rm", "rmdir", "unlink", "mv", "cp", "ln", "link", "install",
                "dd", "shred", "truncate", "tee", "sort", "uniq", "timeout",
                "stdbuf", "nice", "nohup", "env", "chmod", "chown", "chgrp",
                "touch", "find", "xargs", "sed", "tar", "time"}
# (0.18.4) zsh's own file commands, loaded by `zmodload zsh/files`: zf_rm,
# zf_mv and the rest do what the plain names do.
ZSH_FILES_BUILTINS = {"rm", "rmdir", "mv", "ln", "chmod", "chown", "chgrp", "mkdir", "sync"}
# (v5.1) The guard's own files: the hooks folder (the guard and every hook
# beside it) and the files that register hooks and permissions.
PROTECTED_DIRS_REL = ((".claude", "hooks"), (".codex", "hooks"),
                      # (0.18.3) the copy of each wiki's git history, kept outside
                      # the wiki by scripts/history-copy.py
                      ("Library", "Application Support", "Moblee", "history"))
PROTECTED_FILES_REL = ((".claude", "settings.json"),
                       (".claude", "settings.local.json"),
                       (".codex", "hooks.json"),
                       # (v5.2) the two files that tell the guard where the
                       # wiki is and where build folders live: a line written
                       # into either widens or narrows what may be deleted
                       (".config", "moblee", "vault-path"),
                       (".config", "moblee", "build-roots"))


def _codex_home():
    """(v5.3) ChatGPT keeps its settings in CODEX_HOME when that is set, and the
    installer puts the guard and hooks.json there; protect them there too."""
    ch = os.environ.get("CODEX_HOME", "").strip()
    if not ch:
        return None
    d = os.path.abspath(os.path.expanduser(ch))
    return None if d == os.path.join(os.path.expanduser("~"), ".codex") else d


CODEX_HOME_DIR = _codex_home()
# absolute extras: (folders, files) protected as the hooks folders and hooks files are
CODEX_HOME_PROTECTED = (((os.path.join(CODEX_HOME_DIR, "hooks"),),
                         (os.path.join(CODEX_HOME_DIR, "hooks.json"),))
                        if CODEX_HOME_DIR else ((), ()))
SETTINGS_RE = _Rx(r"(?:^|/)\.claude/settings[^/]*\.json$")
PROTECTED_SPELL_RE = _Rx(
    r"\.claude/+(?:settings[^/\s'\"]*\.json|hooks(?:/|$|[\s'\"]))|\.codex/+hooks"
    r"|\.config/+moblee/+(?:vault-path|build-roots)(?:$|[\s'\"])"
    r"|Library/+Application Support/+Moblee/+history(?:/|$|[\s'\"])", re.I)
LOCAL_HOME = os.path.expanduser("~")
CHMODS = {"chmod", "chown", "chgrp", "chflags", "setfacl", "chacl", "lchmod",
          "lchown"}
EDITORS = {"ed", "red", "ex", "vi", "vim", "nvim", "nano", "pico", "emacs",
           "joe", "micro", "mcedit", "kak", "hx", "sponge"}

# ---------------------------------------------------------------- languages
# Deletion / clobber / shell-out primitives per language. Applied
# case-insensitively to -c / -e bodies, heredoc bodies, piped code and
# scanned script files — never to the plain arguments of a script invocation.
_GETATTR_RE = _Rx(r"getattr\(\s*(os|shutil|pathlib)\b")
_OPEN_W_RE = _Rx(r"open\([^()]*,\s*(?:mode\s*=\s*)?['\"]w[bt+]*['\"]")
# In a scanned file, open() in a truncating mode counts only when the path
# literal names a vault content location (a script writing its own report to
# outputs/ or a temp file is not a clobber), mirroring the redirect rule.
_OPEN_W_CONTENT_RE = _Rx(
    r"open\(\s*(['\"])[^'\"]*(?:wiki/|raw/|clippings/|daily notes/"
    r"|claude\.md|version)[^'\"]*\1\s*,\s*(?:mode\s*=\s*)?['\"]w[bt+]*['\"]")
_WRITEFILESYNC_RE = _Rx(r"writefilesync\([^()]*,\s*(\"\"|''|``)")

# (0.18.3) Finder's (or System Events') delete in any spelling: `delete POSIX
# file …`, `delete f`, JavaScript's Application("Finder").delete(…). Bodies are
# lowercased before this is tried.
class _BothRE(object):
    """(0.18.3 round 3) Two patterns that must both be found, each searched
    once. It replaces a `(?=.*A).*?B` pattern, which searched from every
    position re-reads the rest of the text and grew with the square of its
    length (150 KB took over a minute, past the hook's time limit)."""

    def __init__(self, first, second):
        self.first, self.second = re.compile(first), re.compile(second)

    def search(self, text):
        return self.second.search(text) if self.first.search(text) else None


_AS_FINDER_DELETE_RE = _BothRE(
    r"\b(?:application|app)\s*\(?\s*[\"'](?:finder|system events|"
    r"com\.apple\.finder|com\.apple\.systemevents)[\"']|\bapplication\s+id\s+[\"']"
    r"com\.apple\.(?:finder|systemevents)[\"']",
    # (0.18.3 round 2) delete, empty the trash, move, and typing into
    # another app; the word "empty" in a string is not Finder emptying anything
    r"\bdelete\b|\bempty\s+(?:the\s+)?trash\b|\.empty\s*\(|\bmove\b|\.move\s*\("
    r"|\bkeystroke\b|\bkey\s+code\b")
# (0.18.3 round 2) osascript -l JavaScript: the shell, the Objective-C bridge
# (which reaches NSFileManager and libc), raw Apple events, and an
# application named by text made when it runs.
_JXA_RE = _Rx(
    r"doshellscript|\bobjc\b|\$\s*\.|\$\s*\(|nsfilemanager|«event|\bdelete\s*\(|\bmove\s*\("
    r"|\bkeystroke\s*\(|\bkeycode\s*\(|\bapplication\s*\(\s*(?![\"'][^\"'+]*[\"']\s*\))"
    r"|\bapplication\s*\.\s*currentapplication|\beval\s*\(|\bdoscript\s*\(",
    re.I)
LANGS = {
    "python": {
        "del": ("rmtree", "os.remove", "os.unlink", "os.rmdir", "removedirs",
                "shutil.rm", "shutil.move(", "os.replace(", "os.rename(", "os.truncate(",
                ".truncate(", "unlink", "send2trash", "__dict__[",
                "import_module(", "write_text(\"\")", "write_text('')"),
        "shellout": ("os.system", "subprocess.", "os.popen", "system(", "exec("),
        "res_body": (_GETATTR_RE, _OPEN_W_RE),
        "res_file": (_GETATTR_RE, _OPEN_W_CONTENT_RE),
        "backticks": False,
    },
    "perl": {
        "del": ("unlink", "rmtree", "remove_tree", "truncate("),
        # (v5.1) qx// is perl's backtick under another name
        "shellout": ("system(", "exec \"", "exec '", "exec(", "qx(", "qx{",
                     "qx/", "qx[", "qx'", "qx!", "qx|"),
        "res_body": (), "res_file": (), "backticks": True,
    },
    "ruby": {
        "del": ("file.delete", "fileutils.rm", "unlink", "rm_rf", "rm_r(",
                "remove_entry", ".truncate("),
        # (v5.1) %x() is ruby's backtick; IO.popen and Open3 run a command too
        "shellout": ("system(", "exec \"", "exec '", "exec(", "spawn(", "%x(",
                     "%x{", "%x[", "%x|", "io.popen", "open3"),
        "res_body": (), "res_file": (), "backticks": True,
    },
    "node": {
        "del": ("fs.rm", "rmsync", "rmdirsync", "rimraf", "unlink", ".rm(",
                "truncatesync", ".truncate(", "deno.remove", "deno.truncate", "deno.rename", "bun.write("),
        "shellout": ("child_process", "execsync", "exec(", "spawnsync"),
        "res_body": (_WRITEFILESYNC_RE,), "res_file": (_WRITEFILESYNC_RE,),
        "backticks": True,
    },
    "php": {
        "del": ("unlink", "rmdir(", "ftruncate"),
        "shellout": ("system(", "exec(", "shell_exec", "passthru", "popen(",
                     "proc_open"),
        "res_body": (), "res_file": (), "backticks": True,
    },
    "swift": {
        "del": ("removeitem", "trashitem", "truncate("),
        "shellout": ("process(", "system(", "posix_spawn"),
        "res_body": (), "res_file": (), "backticks": False,
    },
    "awk": {
        "del": (), "shellout": ("system(",),
        "res_body": (), "res_file": (), "backticks": False,
    },
    "applescript": {
        "del": ("do shell script", "to trash", "delete folder", "delete file",
                "removeitem", "trashitem", "«event", "run script", "set eof",
                "keystroke", "key code", "moveitem"),
        "shellout": (), "res_body": (_AS_FINDER_DELETE_RE,),
        "res_file": (_AS_FINDER_DELETE_RE,), "backticks": False,
    },
}
LANGS["r"] = {"del": ("unlink(", "file.remove(", "file.rename(", "system(", "system2(",
                      "shell(", "file.copy("),
              "shellout": (), "res_body": (), "res_file": (), "backticks": False}
LANGS["julia"] = {"del": ("rm(", "mv(", "run(", "cp(", "chmod(", "truncate(", "pipeline("),
                  "shellout": (), "res_body": (), "res_file": (), "backticks": True}
LANGS["tcl"] = {"del": ("file delete", "file rename", "exec ", "open |", "file copy"),
                "shellout": (), "res_body": (), "res_file": (), "backticks": False}
# (0.18.3 round 2) inline code only (not script files): the calls that move,
# empty or reach a function by a built name, per language
_INLINE_RISKY = {
    "python": (re.compile(r"o_trunc|os\.renames\(|\.ftruncate\(|ftruncate\(|vars\(\s*(?:os|shutil|pathlib)\b"
                          r"|\.rename\(|os\.replace\(|\.replace\(\s*['\"][^'\"]*['\"]\s*\)"),),
    "perl": (re.compile(r"\brename\b|\btruncate\b|\bsystem\s|\bexec\s|\beval\s*[\"'$q]|posix::"
                        r"|\$\^i\b|\bopen\s*\(?\s*[\w$]+\s*,\s*(?:['\"]\s*\+?>(?!>)|['\"]\+?>)"),),
    "ruby": (re.compile(r"file\.rename|fileutils\.|file\.write\(|dir\.rmdir|dir\.delete|\$-i\b"
                        r"|file\.open\([^)]*,\s*['\"][wa+]"),),
    "node": (re.compile(r"renamesync|\.rename\(|ftruncatesync|opensync\([^)]*,\s*['\"`](?:w|r\+|a)"
                        r"|copyfilesync\([^,]*,\s*['\"`](?:\./)?(?:wiki|raw|clippings|daily notes)/"
                        r"|createwritestream|deno\.rename|bun\.write\("),),
    "unknown": (),
}
_INLINE_CONTENT_RE = _Rx(
    r"['\"`](?:\./)?(?:wiki|raw|clippings|daily notes)(?:/|['\"`])|claude\.md")
_INLINE_WRITE_RE = _Rx(
    r"\b(?:write\w+|copy\w*|cpsync|rename\w*|move\w*|mv|truncate\w*|unlink\w*|rm\w*|remove\w*"
    r"|os\.replace|createwritestream)\s*\(|\b\w+\s*\([^()]*,\s*(?:mode\s*=\s*)?['\"`][wx]\+?b?['\"`]")
LANGS["unknown"] = {
    "del": tuple(k for lg, spec in LANGS.items() if lg not in ("r", "julia", "tcl") for k in spec["del"]),
    "shellout": tuple(k for lg, spec in LANGS.items() if lg not in ("r", "julia", "tcl") for k in spec["shellout"]),
    "res_body": (_GETATTR_RE, _OPEN_W_RE, _WRITEFILESYNC_RE),
    "res_file": (_GETATTR_RE, _OPEN_W_CONTENT_RE, _WRITEFILESYNC_RE),
    "backticks": True,
}
LANG_ALIAS = {"osascript": "applescript", "nodejs": "node", "python3": "python",
              "python2": "python", "pypy": "python", "pypy3": "python",
              "gawk": "awk", "nawk": "awk", "mawk": "awk", "sh": "shell",
              "bash": "shell", "zsh": "shell", "ksh": "shell", "dash": "shell",
              "fish": "shell", "source": "shell", ".": "shell", "tclsh": "tcl", "wish": "tcl", "expect": "tcl", "rscript": "r", "julia": "julia"}
EXT_LANG = {".sh": "shell", ".bash": "shell", ".zsh": "shell", ".ksh": "shell",
            ".command": "shell", ".py": "python", ".pyw": "python",
            ".pl": "perl", ".pm": "perl", ".rb": "ruby", ".js": "node",
            ".mjs": "node", ".cjs": "node", ".ts": "node", ".php": "php",
            ".swift": "swift", ".scpt": "applescript",
            ".applescript": "applescript", ".awk": "awk"}
SHEBANG_LANG = (("python", "python"), ("perl", "perl"), ("ruby", "ruby"),
                ("node", "node"), ("php", "php"), ("swift", "swift"),
                ("osascript", "applescript"), ("awk", "awk"),
                ("bash", "shell"), ("zsh", "shell"), ("ksh", "shell"),
                ("dash", "shell"), ("/sh", "shell"), ("env sh", "shell"))
# For scanned FILES, a shell-out keyword counts only if the file also names
# a deleter somewhere (subprocess.run(["git", "rm", …]) et al.); a script
# that merely shells out to `date` or `git status` is not destructive.
FILE_DELETER_RE = _Rx(r"(?<![\w./-])(rm|rmdir|unlink|shred|srm|trash|"
                             r"rmtree|--force|--hard|rebase|filter-branch)"
                             r"(?![\w-])", re.I)
# (v5.1) Python APIs that start another process. Used only as a cheap gate (on
# a lower-cased body) before the AST read in py_spawn_hit does the real work,
# and as the fallback when a body does not parse. `subprocess.` as a substring
# missed `from subprocess import run` and `import subprocess as s`; os.exec*,
# os.spawn*, os.posix_spawn and pty.spawn were not listed at all.
PY_SPAWN_RE = _Rx(
    r"\bsubprocess\b"
    r"|\bcreate_subprocess_(?:shell|exec)\b"
    r"|\bpty\s*\.\s*spawn\b|\bpty\b[^\n]{0,30}\bspawn\b"
    r"|\bos\s*\.\s*(?:system|popen\w*|exec\w*|spawn\w*|posix_spawn\w*|forkpty)\b"
    r"|\b(?:popen[234]?|exec(?:l|le|lp|lpe|v|ve|vp|vpe)|spawn(?:l|le|lp|lpe|v|ve|vp|vpe)"
    r"|posix_spawnp?|forkpty)\s*\("
    r"|\bsystem\s*\("
    r"|\bget(?:status)?output\s*\(")
# Bare names (and the module they can come from) that start a process.
PY_SPAWN_NAMES = {"system", "popen", "popen2", "popen3", "popen4", "execv",
                  "execve", "execvp", "execvpe", "execl", "execle", "execlp",
                  "execlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe", "spawnl",
                  "spawnle", "spawnlp", "spawnlpe", "posix_spawn", "posix_spawnp",
                  "forkpty", "run", "call", "check_call", "check_output",
                  "getoutput", "getstatusoutput", "popen", "spawn",
                  "create_subprocess_shell", "create_subprocess_exec"}
PY_SPAWN_MODULES = {"os", "subprocess", "pty", "asyncio", "commands", "sp",
                    "subp", "subproc"}
# Attribute calls that spawn whatever their object (so x.Popen(...), p.run(...)).
PY_SPAWN_ATTRS = {"popen", "run", "call", "check_call", "check_output",
                  "getoutput", "getstatusoutput", "system", "spawn",
                  "create_subprocess_shell", "create_subprocess_exec"}
# getattr(x, "<name>") naming one of these is a spawn/delete call in disguise.
PY_RISKY_ATTRS = {"system", "popen", "remove", "unlink", "rmdir", "removedirs",
                  "rmtree", "truncate", "spawn", "posix_spawn", "posix_spawnp",
                  "forkpty", "execv", "execve", "execvp", "execvpe", "execl",
                  "execle", "execlp", "execlpe", "run", "call", "check_call",
                  "check_output", "getoutput", "getstatusoutput"}
# Fallback when a body does not parse: a spawn call with a literal first argument.
PY_SPAWN_CALL_TEXT_RE = _Rx(
    r"\b(?:run|call|check_call|check_output|popen|system|getoutput|getstatusoutput"
    r"|exec[lv]\w*|spawn[lv]\w*|posix_spawnp?)"
    r"\s*\(\s*(\[[^\]\n]{0,400}\]|[rRbBuUfF]?(['\"])[^'\"\n]*\2)")
# The write must be tied to the protected PATH, not merely present somewhere in
# the body: a script that READS settings.local.json (json.load(open(...))) and
# writes an unrelated output file is not touching the guard. So the check looks
# for a write verb immediately before, or a write mode immediately after, the
# protected literal — not a write verb anywhere in the body.
# A write mode right after the literal: open('<prot>', 'w'), possibly after a
# wrapping call's close paren (open(expanduser('<prot>'),'w')). A read mode
# ('r', 'rb') does not match, so READING the file is not flagged.
SELF_WRITE_AFTER_RE = _Rx(
    r"^\s*(?:\)[^,\n]*)?,\s*(?:mode\s*=\s*)?['\"][rbt]*[wax+]")
# Verbs that only ever write; paired with a protected literal anywhere in the
# body they are a write to the guard (unlike open(), which may be a read).
SELF_WRITE_UNAMBIG_RE = _Rx(
    r"writefilesync|\bwritefile\b|appendfilesync|\bappendfile\b|createwritestream"
    r"|copyfilesync|\bcopyfile\b|\.write_text\s*\(|\.write_bytes\s*\(", re.I)
# A protected path built by joining adjacent string literals ('.claude' /
# 'settings.json', or Path.home()/'.claude'/'hooks'): prose in a wiki page is
# one literal, so it does not match this adjacent-literal-plus-slash shape.
PATHLIB_SELF_RE = _Rx(
    r"['\"]\.?\.?/?\.claude['\"]\s*/\s*['\"](?:hooks|settings[^'\"]*\.json)['\"]"
    r"|['\"]\.codex['\"]\s*/\s*['\"]hooks", re.I)
PATHLIB_WRITE_RE = _Rx(
    r"write_text|write_bytes|open\s*\(|\.rename\s*\(|\.replace\s*\(", re.I)
# Comments and docstrings cannot execute; strip them before scanning a file.
_TRIPLE_RE = _Rx(r"(\"\"\"|''')(?:.*?)\1", re.S)
_HASH_COMMENT_RE = _Rx(r"^[ \t]*#.*$", re.M)
_SLASH_COMMENT_RE = _Rx(r"^[ \t]*//.*$", re.M)
_DASH_COMMENT_RE = _Rx(r"^[ \t]*--.*$", re.M)
# os.remove("literal") and friends: dropped from the body when the literal
# resolves to a throwaway path, so a temp-file cleanup does not trip.
PY_DEL_CALL_RE = _Rx(
    r"(?:os\.remove|os\.unlink|os\.rmdir|(?:shutil\.)?rmtree)\(\s*"
    r"(?:path\s*=\s*)?[rR]?(['\"])([^'\"]*)\1\s*[,)]")

# ---------------------------------------------------------------- state
STATE = {"cwd": None, "vault": None, "files": 0, "chdir": False,
         "remote": False, "no_files": False,
         # (v5.4) internal errors met while scanning, the questions to put to
         # the owner (moving a branch back), and whether ChatGPT is asking
         "errors": 0, "ask": [], "codex": False}


def _safe(fn, *args, **kw):
    """Run one rule; an exception inside it skips that rule only. (v5.4) The
    error is counted, so main() can refuse a command holding an obvious
    danger word (DANGER_RE) that the guard could not read in full."""
    try:
        return fn(*args, **kw)
    except Exception:
        STATE["errors"] = STATE.get("errors", 0) + 1
        return None


CLOSED_MSG = ("the guard could not finish reading this command (%s), and a command it "
              "cannot read is refused; write it more plainly, or split it into smaller commands")


def _closed(fn, *args, **kw):
    """(0.18.3 round 2) The 0.18.3 checks fail closed: an error inside one,
    a recursion limit included, refuses rather than skipping the check."""
    try:
        return fn(*args, **kw)
    except RecursionError:
        return CLOSED_MSG % "it nests deeper than the guard follows"
    except Exception as e:
        return CLOSED_MSG % ("%s in %s" % (type(e).__name__, getattr(fn, "__name__", "a check")))


# ---------------------------------------------------------------- paths
def find_vault(cwd):
    if not cwd:
        return None
    p = os.path.abspath(cwd)
    git_root = None
    while True:
        if (any(os.path.isfile(os.path.join(p, f)) for f in INSTRUCTION_FILES)
                and os.path.isdir(os.path.join(p, "wiki"))):
            return p
        if git_root is None and os.path.exists(os.path.join(p, ".git")):
            git_root = p
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    found = git_root or os.path.abspath(cwd)
    # (v5.2) A folder under a build root with no wiki above it is a build
    # folder, which the guard treats as no vault at all: the recorded vault
    # stays protected by its absolute path wherever the command starts.
    try:
        folder = None if known_root_of(found) else build_folder_of(found)
        if folder and not _wiki_between(_real(os.path.normpath(found)), folder):
            return NO_VAULT
    except Exception:
        pass
    return found


_SHELL_DIR_RE = _Rx(r"\$(?:\{(PWD|OLDPWD)\}|(PWD|OLDPWD)(?![\w]))")


def expand(path, assigns=None):
    if assigns:
        def rep(m):
            name = m.group(1) or m.group(2)
            return assigns.get(name, m.group(0))
        path = VAR_REF_RE.sub(rep, path)
    # (0.18.3 round 2) ~+, ~-, $PWD and $OLDPWD are the folders of the command
    # being read, as followed across its cd's, never the guard's own
    if path.startswith(("~+", "~-")) and (len(path) == 2 or path[2] == "/"):
        base = STATE.get("cwd") if path[1] == "+" else STATE.get("oldcwd")
        if not base:
            return None
        path = base + path[2:]
    if "PWD" in path:
        def dirs(m):
            name = m.group(1) or m.group(2)
            base = STATE.get("cwd") if name == "PWD" else STATE.get("oldcwd")
            return base if base else "$\0" + name   # unknown: unresolvable
        path = _SHELL_DIR_RE.sub(dirs, path)
    path = os.path.expandvars(os.path.expanduser(path))
    if "$" in path:
        return None
    return path


def resolve(path, assigns=None):
    """Absolute, normalised path (None if it cannot be resolved)."""
    p = expand(path, assigns)
    if p is None:
        return None
    if not os.path.isabs(p):
        if not STATE["cwd"]:
            return None
        p = os.path.join(STATE["cwd"], p)
    if ".." in p.split("/"):
        p = _physical_dotdot(p)
    return _off_data_volume(os.path.normpath(p))


def _physical_dotdot(p):
    """(0.18.3 round 4) `..` as the system takes it: after a link it leaves
    the folder the link points to, not the link's own folder, so
    `/tmp/L/../wiki` with /tmp/L a link to the wiki's raw/ is the wiki's wiki/."""
    cur = "/"
    for comp in p.split("/"):
        if comp in ("", "."):
            continue
        if comp == "..":
            try:
                if os.path.islink(cur):
                    cur = _guard_realpath(cur)
            except OSError:
                pass
            cur = os.path.dirname(cur) or "/"
        else:
            cur = os.path.join(cur, comp)
    return cur


def inside(path, root):
    """True if path is root or below it, comparing realpaths (so the
    /var/folders vs /private/var/folders alias does not matter). Relative
    paths are never inside anything: resolving them against the hook
    process's own cwd would be meaningless."""
    if not path or not root or not os.path.isabs(path) or not os.path.isabs(root):
        return False
    rp = _guard_realpath(path)
    rr = _guard_realpath(root)
    return rp == rr or rp.startswith(rr + os.sep)


# (v5.1) A Mac's disk ignores letter case and accent form, so a path spelled
# in another case, or with its accents composed differently, reaches exactly
# the same files as the canonical spelling.
def _fold(p):
    return unicodedata.normalize("NFC", p).casefold()


def _real(p):
    try:
        return _guard_realpath(p)
    except (ValueError, OSError):
        return p


def in_root(path, root):
    """inside(), compared without regard to letter case or accent form, and
    for paths that do not exist on this Mac (a remote vault)."""
    if not path or not root or not os.path.isabs(path) or not os.path.isabs(root):
        return False
    ps = {_fold(os.path.normpath(path)), _fold(_real(path))}
    rs = {_fold(os.path.normpath(root)).rstrip("/"), _fold(_real(root)).rstrip("/")}
    for p in ps:
        for r in rs:
            if p == r or p.startswith(r + "/"):
                return True
    return False


def known_root_of(path):
    """The known vault root an absolute path lies in, or None."""
    if not path:
        return None
    for k in KNOWN_VAULT_ROOTS:
        if in_root(path, k):
            return k
    return None


def _under_content(resolved, root):
    for d in CONTENT_DIRS:
        if in_root(resolved, os.path.join(root, d)):
            return True
    # (0.18.2) both spellings of each side, as in_root does for the folders: a
    # wiki recorded as /var/... is reached as /private/var/... once a link is
    # followed, and its CLAUDE.md must still count
    ps = {_fold(os.path.normpath(resolved)), _fold(_real(resolved))}
    for f in CONTENT_FILES:
        for r in (root, _real(root)):
            if _fold(os.path.join(r, f)) in ps:
                return True
    return False


def tmp_roots():
    roots = ["/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp", "/dev",
             os.path.expanduser("~/.Trash")]
    t = os.environ.get("TMPDIR")
    if t:
        roots.append(t.rstrip("/"))
    return roots


def throwaway_roots():
    roots = ["/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp",
             os.path.expanduser("~/.cache"),
             os.path.expanduser("~/Library/Caches"),
             os.path.expanduser("~/.config/moblee/logs")]
    t = os.environ.get("TMPDIR")
    if t:
        roots.append(t.rstrip("/"))
    return [_guard_realpath(r) for r in roots]


def throwaway_target(target, assigns=None, allow_root=False):
    """True iff target resolves (assignments, env, realpath) to a path outside
    the vault and strictly under a throwaway root (or equal to one when
    allow_root, for find start paths)."""
    if not target or UNRESOLVABLE_RE.search(target):
        return False
    p = resolve(target, assigns)
    if p is None:
        return False
    real = _guard_realpath(p)
    if STATE["vault"] and inside(real, STATE["vault"]):
        return False
    # (v5.1) the known vaults and the guard's own files are never throwaway
    # (0.18.3) a folder holding a protected one (the history copy's parents)
    # is never throwaway either, wherever the home folder lives
    if known_root_of(real) or known_root_of(p) or is_protected(target) or (
            real not in throwaway_roots() and is_protected_or_ancestor(target)):
        return False
    for root in throwaway_roots():
        if real.startswith(root + os.sep) or (allow_root and real == root):
            return True
    return False


# (v5.2) Build folders. The build skill places anything that needs installing
# outside the wiki, at ~/Apps/<name>/, with its own git history and nothing of
# the owner's that is not also in git; the wiki keeps the thing's page, a
# pointer folder and anything worth keeping under wiki/data/<name>/. Ordinary
# work in such a folder means removing a dependencies or build folder, writing
# over a generated file, checking out or stashing in its own repository. The
# guard refused all of these, because its list of throwaway places stopped at
# the temporary folders, and the first owner to meet that switched the guard
# off by hand. So a path strictly inside a build folder is disposable, with
# three exceptions that are never: the folder itself (the owner removes a
# thing by hand), its .git, and its data/ and state/ folders. The wiki is
# never a build folder, whatever folder it lives in, and nothing inside any
# known vault is ever disposable.
BUILD_KEEP = ("data", "state", ".git")


def build_roots():
    """The folders under which build folders live: ~/Apps, plus any named in
    ~/.config/moblee/build-roots (one per line) or MOBLEE_BUILD_ROOTS
    (colon-separated). Read at call time: the guard runs once per command."""
    roots = [os.path.expanduser("~/Apps")]
    try:
        extra = os.environ.get("MOBLEE_BUILD_ROOTS", "")
        for r in extra.split(":"):
            if r.strip():
                roots.append(os.path.expanduser(r.strip()))
        cfg = os.path.join(os.path.expanduser("~"), ".config", "moblee", "build-roots")
        with open(cfg, "r") as fh:
            for line in fh.read(4096).splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    roots.append(os.path.expanduser(line))
    except OSError:
        pass
    except Exception:
        pass
    out = []
    homes = {_fold(_real(h)) for h in _homes()}
    for r in roots:
        if not os.path.isabs(r):
            continue
        n = os.path.normpath(r)
        # a root that would make the disk, a home or a wiki "build material"
        # is no root at all
        if n == "/" or _fold(_real(n)) in homes or known_root_of(n):
            continue
        out.append(n)
    return out


def _is_real_vault(v):
    """True if v is a wiki (recorded, or holding an instruction file beside a
    wiki/ folder) rather than the guard's fallback of "the folder the session
    started in", which from ~ would otherwise swallow ~/Apps."""
    if not v or v == NO_VAULT:
        return False
    if known_root_of(v):
        return True
    try:
        return (any(os.path.isfile(os.path.join(v, f)) for f in INSTRUCTION_FILES)
                and os.path.isdir(os.path.join(v, "wiki")))
    except OSError:
        return False


def _wiki_between(real, folder):
    """True if any folder from real up to and including the build folder is
    a wiki (an instruction file beside wiki/): a wiki that lives under ~/Apps
    is a wiki, never build material."""
    try:
        p = real if os.path.isdir(real) else os.path.dirname(real)
        stop = _fold(folder)
        for _ in range(64):
            if (any(os.path.isfile(os.path.join(p, f)) for f in INSTRUCTION_FILES)
                    and os.path.isdir(os.path.join(p, "wiki"))):
                return True
            if _fold(p) == stop:
                break
            parent = os.path.dirname(p)
            if parent == p:
                break
            p = parent
    except OSError:
        return True
    return False


def build_keep_reason(target, assigns=None):
    """A reason string if target is a build folder itself or one of the parts
    of it that are never disposable (.git, data, state), else None."""
    if not target or UNRESOLVABLE_RE.search(target):
        return None
    p = resolve(target, assigns)
    if p is None:
        return None
    real = _real(os.path.normpath(p))
    folder = build_folder_of(real)
    if not folder:
        return None
    if _fold(real) == _fold(folder):
        return "touches a build folder itself (%s), which only the owner removes or moves" % target
    try:
        first = os.path.relpath(real, folder).split(os.sep)[0]
    except ValueError:
        return None
    if _fold(first) in BUILD_KEEP:
        return "touches a build folder's %s (%s), which is never deleted or moved" % (first, target)
    return None


def build_folder_of(path):
    """The build folder (<root>/<name>) a path is in or under, as a real path,
    or None. The root itself (~/Apps) is not a build folder. Everything is
    compared in real-path form, because a home under /var/folders or a
    symlinked ~/Apps spells the same folder two ways."""
    if not path or not os.path.isabs(path):
        return None
    real = _real(os.path.normpath(path))
    for root in build_roots():
        rb = _real(os.path.normpath(root))
        if not in_root(real, rb):
            continue
        try:
            rel = os.path.relpath(real, rb)
        except ValueError:
            continue
        parts = [p for p in rel.split(os.sep) if p and p != "."]
        if not parts or parts[0] == "..":
            continue
        return os.path.join(rb, parts[0])
    return None


def build_target(target, assigns=None):
    """True iff target resolves to a path strictly inside a build folder,
    outside every vault, and not the folder itself, its .git, data/ or state/."""
    if not target or UNRESOLVABLE_RE.search(target):
        return False
    p = resolve(target, assigns)
    if p is None:
        return False
    real = _real(os.path.normpath(p))
    if _is_real_vault(STATE["vault"]) and inside(real, STATE["vault"]):
        return False
    # (0.18.3) a folder holding a protected one (the history copy's parents)
    # is never throwaway either, wherever the home folder lives
    if known_root_of(real) or known_root_of(p) or is_protected(target) or (
            real not in throwaway_roots() and is_protected_or_ancestor(target)):
        return False
    folder = build_folder_of(real)
    if not folder:
        return False
    if _fold(real) == _fold(folder):
        return False  # the thing itself is the owner's to remove
    try:
        rel = os.path.relpath(real, folder)
    except ValueError:
        return False
    first = rel.split(os.sep)[0]
    if _fold(first) in BUILD_KEEP or first == "..":
        return False
    if _wiki_between(real, folder):
        return False  # a wiki under ~/Apps is a wiki
    return True


def disposable_target(target, assigns=None, allow_root=False):
    """A target that may be deleted: throwaway (under /tmp and kin) or build
    material (strictly inside a build folder)."""
    return throwaway_target(target, assigns, allow_root) or build_target(target, assigns)


def in_build_repo():
    """True iff the command runs inside a build folder (after any cd or
    git -C), which is not a known vault."""
    cwd = STATE.get("cwd")
    if not cwd:
        return False
    real = _real(os.path.normpath(cwd))
    if known_root_of(real) or known_root_of(cwd):
        return False
    if _is_real_vault(STATE["vault"]) and inside(real, STATE["vault"]):
        return False
    folder = build_folder_of(real)
    if folder is None:
        return False
    return not _wiki_between(real, folder)


def forbidden_destination(dest_raw):
    """Reason string if the destination is a tmp / Trash / dev-null / Volumes sink.
    A destination inside the vault root is never a sink, wherever the vault
    itself lives (/tmp, /var/folders, /Volumes, ~/.cache …)."""
    text = expand(dest_raw) or dest_raw
    text = os.path.normpath(text) if text else text
    resolved = resolve(dest_raw)
    if resolved and STATE["vault"] and inside(resolved, STATE["vault"]):
        return None
    cands = [c for c in (text, resolved) if c and os.path.isabs(c)]
    for root in tmp_roots():
        for c in cands:
            if c == root or c.startswith(root + os.sep) or inside(c, root):
                return "goes to a temporary or trash location (%s)" % dest_raw
    if resolved and resolved.startswith("/Volumes/") and not inside(resolved, STATE["vault"]):
        return "goes to an external volume (%s)" % dest_raw
    if text.startswith("/Volumes/") and not STATE["vault"]:
        return "goes to an external volume (%s)" % dest_raw
    return None


def source_touches_vault(sources):
    """True if any source is inside the vault or cannot be resolved."""
    vault = STATE["vault"]
    if not vault or not sources:
        return True
    for s in sources:
        base = re.split(r"[*?\[]", s)[0]
        if base != s:
            base = os.path.dirname(base) or "."
        r = resolve(base or ".")
        if r is None or inside(r, vault):
            return True
    return False


# (v0.9.2) The guard's own file and the files that register it, for both
# assistants. Nothing else the guard protects matters if these can be written
# over: `echo x > ~/.claude/hooks/bash-guard.py` ends every rule in this file,
# and `echo` is allow-listed. The owner changes these in their own Terminal, as
# they always could; what is refused is the assistant doing it.
SELF_PATHS = tuple(os.path.join(os.path.expanduser("~"), *parts) for parts in (
    (".claude", "hooks", "bash-guard.py"),
    (".claude", "settings.json"),
    (".codex", "hooks", "bash-guard.py"),
    (".codex", "hooks.json"),
)) + ((os.path.join(CODEX_HOME_DIR, "hooks", "bash-guard.py"),
       os.path.join(CODEX_HOME_DIR, "hooks.json")) if CODEX_HOME_DIR else ())


_SELF_TAIL_RE = _Rx(r"/\.(?:claude|codex)/hooks/bash-guard\.py$|/\.codex/hooks\.json$"
                           r"|/\.claude/settings[^/]*\.json$"
                           r"|/(?:application support/moblee|plugins|[^/]+\.app)/(?:[^/]+/)*hooks/bash-guard\.py$")


def is_self_path(path_raw):
    """True if the path names the guard itself or the file that registers it."""
    if not path_raw:
        return False
    resolved = resolve(path_raw)
    if resolved and not re.search(r"[*?\[`]", str(path_raw)):
        # (0.18.4) A path the guard can place is judged by where it is, and one
        # still holding a pattern or a backtick is not placed. The
        # spelling test below asked only for the file's name and `.claude`
        # anywhere in the path, so a chat working in wiki/.claude/worktrees/<x>/
        # could not write apps/<y>/settings.json there. What registers hooks or
        # permissions in any folder, .claude/settings*.json, is SETTINGS_RE's.
        for c in {os.path.normpath(resolved), _real(resolved)}:
            if _SELF_TAIL_RE.search(_fold(c)):
                return True
        return any(_guard_realpath(resolved) == _guard_realpath(s) for s in SELF_PATHS)
    for s in SELF_PATHS:
        if resolved and _guard_realpath(resolved) == _guard_realpath(s):
            return True
        # a path the guard cannot resolve is judged on its spelling, since what
        # cannot be read cannot be cleared for writing either
        if os.path.basename(str(path_raw)) == os.path.basename(s) \
                and os.path.dirname(s).split(os.sep)[-1] in str(path_raw):
            return True
    return False


# (v5.1) The wider set: the hooks folder and everything in it, every file that
# registers hooks or permissions (any .claude/settings*.json, wherever it is),
# for this Mac's home and, while a remote command is read, the remote home.
def _homes():
    out = [LOCAL_HOME]
    cur = os.path.expanduser("~")
    if cur and cur not in out:
        out.append(cur)
    return out


def _vault_roots():
    out = list(KNOWN_VAULT_ROOTS)
    v = STATE.get("vault")
    if v and v != NO_VAULT and v not in out:
        out.append(v)
    return out


def protected_concrete():
    """Absolute protected paths (files and folders) for the ancestor test."""
    out = []
    for h in _homes():
        for rel in PROTECTED_FILES_REL + PROTECTED_DIRS_REL:
            out.append(os.path.join(h, *rel))
    out.extend(CODEX_HOME_PROTECTED[0] + CODEX_HOME_PROTECTED[1])
    for root in _vault_roots():
        out.append(os.path.join(root, ".claude", "settings.json"))
        out.append(os.path.join(root, ".claude", "settings.local.json"))
    return out


def _protected_by_name(f):
    """f: a folded, normalised absolute path."""
    if SETTINGS_RE.search(f):
        return True
    for h in _homes():
        for rel in PROTECTED_DIRS_REL:
            d = _fold(os.path.join(h, *rel))
            if f == d or f.startswith(d + "/"):
                return True
        for rel in PROTECTED_FILES_REL:
            if f == _fold(os.path.join(h, *rel)):
                return True
    for d in CODEX_HOME_PROTECTED[0]:
        for c in {d, _real(d)}:
            if f == _fold(c) or f.startswith(_fold(c) + "/"):
                return True
    for p in CODEX_HOME_PROTECTED[1]:
        if f in (_fold(p), _fold(_real(p))):
            return True
    return False


def _same_file_as_protected(resolved):
    """A hard link to a protected file is the same file under another name."""
    try:
        st = os.stat(resolved)
    except (OSError, ValueError):
        return False
    if st.st_nlink < 2 or not os.path.isfile(resolved):
        return False
    cands = []
    for h in _homes():
        for rel in PROTECTED_FILES_REL:
            cands.append(os.path.join(h, *rel))
        for rel in PROTECTED_DIRS_REL:
            d = os.path.join(h, *rel)
            try:
                cands.extend(os.path.join(d, x) for x in os.listdir(d))
            except OSError:
                pass
    cands.extend(CODEX_HOME_PROTECTED[1])
    for d in CODEX_HOME_PROTECTED[0]:
        try:
            cands.extend(os.path.join(d, x) for x in os.listdir(d))
        except OSError:
            pass
    for c in cands:
        try:
            cs = os.stat(c)
        except OSError:
            continue
        if (cs.st_dev, cs.st_ino) == (st.st_dev, st.st_ino):
            return True
    return False


def _placed(path_raw):
    """resolve, and (0.18.4) for a path that starts from a name this command or
    script set (`D=~/.claude; echo {} > "$D/settings.json"`), that name put in."""
    out, word = resolve(path_raw), str(path_raw)
    for _ in range(3):
        if out is None and "$" in word:
            word = _with_known(word, STATE.get("assigns"))
            out = resolve(word)
    return out


def _own_by_name(path_raw):
    """A path that starts from a name set in the command or script comes to the
    guard, a file that registers it or says where the wiki is, or the history
    copy. The hooks folder is left: a hook of the owner's may be put there, or
    keep a note of its own there. (Moving the folder: is_protected_or_ancestor.)"""
    p = _placed(path_raw)
    if p is None:
        return False
    f = _fold(os.path.normpath(p))
    return is_self_path(p) or any(
        f == _fold(c) or c.endswith("/history") and f.startswith(_fold(c) + "/")
        for c in protected_concrete() if not c.endswith("/hooks"))


def is_protected(path_raw):
    """True if the path is one of the guard's own files (see above)."""
    if not path_raw:
        return False
    if is_self_path(path_raw):
        return True
    resolved = resolve(path_raw)
    if resolved is None:
        # judged on its spelling, as is_self_path does
        f = _fold(str(path_raw))
        return bool(SETTINGS_RE.search(f) or PROTECTED_SPELL_RE.search(f)
                    or f.rstrip("/").endswith("/.claude/hooks")) or _own_by_name(path_raw)
    for c in (resolved, _real(resolved)):
        if _protected_by_name(_fold(os.path.normpath(c))):
            return True
    return _same_file_as_protected(resolved)


def is_protected_or_ancestor(path_raw):
    """is_protected, or a folder that holds a protected path (moving or
    locking ~/.claude moves or locks the guard with it). Any .claude folder
    counts, since each can hold a settings file."""
    if is_protected(path_raw):
        return True
    if resolve(path_raw) is None and os.path.basename(_fold(str(path_raw)).rstrip("/")) == ".claude":
        return True
    resolved = _placed(path_raw)
    if resolved is None:
        return False
    for c in (resolved, _real(resolved)):
        f = _fold(os.path.normpath(c)).rstrip("/")
        if os.path.basename(f) == ".claude":
            return True
        for p in protected_concrete():
            pf = _fold(os.path.normpath(p))
            if (pf + "/").startswith(f + "/"):
                return True
    return False


def protected_why(path_raw):
    return ("the delete guard's own files (%s), which would end the rules it "
            "applies. The owner changes these in their own Terminal" % path_raw)


def _known_vault_content(resolved):
    """(v5.1) For a path inside the recorded vault root, True if it is a page
    (or other content file) that exists there, False if it is a new file in
    that vault, None if the path is not in the recorded vault at all. This
    tells an existing page, whose truncation is refused, from a new file,
    which may be written — for a path named by absolute path from anywhere."""
    k = known_root_of(resolved)
    if not k:
        return None
    # (0.18.2, attack round 4) a page that is a link to a file elsewhere, or a
    # wiki/ folder that is a link: the command names it through the wiki's
    # own folder, so it is the wiki's page and emptying it is refused
    if _lexically_content(resolved, k) and os.path.isfile(resolved):
        return True
    try:
        # (v5.2) both in real-path form: a link into the wiki from elsewhere
        # resolved to the root but not to the page, so `> link/Page.md` read
        # as a new file
        rel = os.path.relpath(_real(resolved), _real(k))
        folded = False
        if rel.startswith(".."):
            # (0.18.2) the root named in another letter case or accent form
            # (../MYVAULT/wiki/Index.md): known_root_of matched it folded, so
            # the page's place in it is taken folded too, and counts only when
            # the disk says it is the same file (on a case-sensitive disk
            # ../myvault is another folder)
            rel = os.path.relpath(_fold(_real(resolved)), _fold(_real(k)))
            folded = True
    except ValueError:
        return False
    if rel.startswith(".."):
        return False
    cand = os.path.normpath(os.path.join(k, rel))
    if folded:
        cand = _respelled(resolved, k, rel)
        if not cand:
            return False
    return bool(os.path.isfile(cand) and _under_content(cand, k))


def _same_file(a, b):
    """True when the disk says a and b are one file (device and inode)."""
    try:
        return os.path.samefile(a, b)
    except (OSError, ValueError):
        return False


def _respelled(resolved, root, rel):
    """(0.18.2, attack round 4) The file a folded match names, spelled with
    the command's own letters: rel came from folded paths, so it is in small
    letters, and on a case-sensitive disk wiki/index.md is no file. Its last
    parts are taken from the path as the command gave it (folding changes no
    slash, so the count is the same) and joined to the root. The path counts
    only when the disk says it is the command's file."""
    n = len([p for p in rel.split("/") if p and p != "."])
    parts = [p for p in _real(resolved).split("/") if p]
    if not n or len(parts) < n:
        return None
    cand = os.path.join(_real(root), *parts[-n:])
    return cand if _same_file(cand, resolved) else None


def _lexically_content(resolved, root):
    """True when the path, as written and before any link is followed, runs
    through one of the root's content folders or is one of its instruction
    files, in exact spelling."""
    lex = os.path.normpath(resolved)
    for r in {os.path.normpath(root), _real(root)}:
        for d in CONTENT_DIRS:
            if lex.startswith(os.path.join(r, d) + "/"):
                return True
        for f in CONTENT_FILES:
            if lex == os.path.join(r, f):
                return True
    return False


def is_content_path(path_raw):
    """True if path is (or names) an existing regular file under a content location."""
    resolved = resolve(path_raw)
    vault = STATE["vault"]
    # (v5.1) the recorded vault, whatever folder the command starts in and
    # even over ssh, judged on whether the page exists there
    if resolved:
        known = _known_vault_content(resolved)
        if known is not None:
            return known
        # (v5.2) a wiki that lives under a build root is a wiki: an existing
        # file in it is content wherever the command starts
        real = _real(os.path.normpath(resolved))
        folder = build_folder_of(real)
        if folder and _wiki_between(real, folder):
            return os.path.isfile(real)
    if vault and resolved and vault != NO_VAULT:
        if not os.path.isfile(resolved):
            return False
        for d in CONTENT_DIRS:
            if inside(resolved, os.path.join(vault, d)):
                return True
        for f in CONTENT_FILES:
            if _guard_realpath(resolved) == _guard_realpath(os.path.join(vault, f)):
                return True
        # (0.18.2, attack round 4) a page that is a link to a file elsewhere
        if _lexically_content(resolved, vault):
            return True
        # (0.18.2) another letter case or accent form: on a Mac's disk
        # clippings/Note.md and claude.md in small letters are the same files
        # as Clippings/Note.md and CLAUDE.md, which the exact comparison above
        # read as new ones. The folded spelling counts only when the disk says
        # it is the same file, since on a case-sensitive disk it is not.
        if _under_content(resolved, vault) or _under_content(_real(resolved), _real(vault)):
            try:
                rel = os.path.relpath(_fold(_real(resolved)), _fold(_real(vault)))
            except ValueError:
                return False
            if rel.startswith(".."):
                return False
            return _respelled(resolved, vault, rel) is not None
        return False
    # (v5.1) A path that resolved but is in no known or local vault is not
    # content: the name fallback below is only for a path the guard could not
    # resolve at all (no cwd), where the relative spelling is all it has. This
    # stops a ~/.cache/<x>/raw/... path reading as content on the "/raw/" in it.
    if resolved is not None:
        return False
    text = os.path.normpath(expand(path_raw) or path_raw).lstrip("./")
    for d in CONTENT_DIRS:
        if text.startswith(d + "/") or ("/" + d + "/") in text:
            return True
    return os.path.basename(text) in CONTENT_FILES


# ---------------------------------------------------------------- tokens
def norm_head(t):
    # (v0.9.2) Lowercased. A Mac's filesystem is case-insensitive by default, so
    # `RM -rf wiki` and `/bin/RM` both run rm, while a head compared exactly
    # matched no rule at all. Every command name the guard knows is written in
    # lower case, and the original token is what any path check still uses.
    t = unicodedata.normalize("NFKC", t)
    b = os.path.basename(t).lower()
    # (0.18.3) zsh runs `=rm` as the path of rm (EQUALS expansion)
    if b.startswith("=") and len(b) > 1:
        b = b[1:]
    # (v5.1) grm, gmv, gtimeout … are the GNU tools under Homebrew's prefix
    if b.startswith("g") and b[1:] in GNU_PREFIXED:
        return b[1:]
    # (0.18.4) zsh/files gives zsh its own rm, mv, ln … under these names
    if b.startswith("zf_") and b[3:] in ZSH_FILES_BUILTINS:
        return b[3:]
    return b


_ANSI_C_SIMPLE = {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n",
                  "r": "\r", "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?"}


def _ansi_c(body):
    """The value of a $'…' word's body, decoded by bash's rules; a NUL ends it."""
    out, i, n = [], 0, len(body)
    while i < n:
        ch = body[i]
        if ch != "\\" or i + 1 >= n:
            out.append(ch)
            i += 1
            continue
        c = body[i + 1]
        i += 2
        if c in _ANSI_C_SIMPLE:
            out.append(_ANSI_C_SIMPLE[c])
        elif c in "01234567":
            m = re.match(r"[0-7]{0,2}", body[i:]).group(0)
            out.append(chr(int(c + m, 8) & 0xFF))
            i += len(m)
        elif c == "x":
            m = re.match(r"[0-9A-Fa-f]{1,2}", body[i:])
            if m:
                out.append(chr(int(m.group(0), 16)))
                i += len(m.group(0))
            else:
                out.append("\\x")
        elif c in "uU":
            m = re.match(r"[0-9A-Fa-f]{1,%d}" % (4 if c == "u" else 8), body[i:])
            if m:
                try:
                    out.append(chr(int(m.group(0), 16)))
                except (ValueError, OverflowError):
                    out.append("?")
                i += len(m.group(0))
            else:
                out.append("\\" + c)
        elif c == "c" and i < n:
            out.append(chr(ord(body[i]) & 0x1F))
            i += 1
        else:
            out.append("\\" + c)
    return "".join(out).split("\x00", 1)[0]


def _shell_prepass(text):
    """(0.18.3 round 3) Two things shlex gets wrong, put right before it reads.
    A `#` starts a comment only at the start of a word: shlex also took one
    inside a word (`echo a#b; rm -rf wiki`, a URL's `#top`, `$#`) for a
    comment and hid the rest of the line from every rule. And `$'…'` (ANSI-C
    quoting) is decoded to the plain quoted value it stands for, so
    `$'wiki/A.md'` is read as the page it names, not as a variable."""
    out, i, n = [], 0, len(text)
    q = None
    while i < n:
        ch = text[i]
        if q == "'":
            out.append(ch)
            if ch == "'":
                q = None
            i += 1
            continue
        if q == '"':
            if ch == "\\" and i + 1 < n:
                out.append(text[i:i + 2])
                i += 2
                continue
            out.append(ch)
            if ch == '"':
                q = None
            i += 1
            continue
        if ch == "\\":
            # (0.18.3 round 3) `\;`, `\(` and `\)` become find's markers
            # here, where an escaped backslash is known: `echo \\; rm …` ends
            # the echo at the `;`, which a plain text replace hid.
            pair = text[i:i + 2]
            out.append(ESCAPED.get(pair, pair))
            i += 2
            continue
        if ch == "$" and text[i + 1:i + 2] == "'":
            j, buf = i + 2, []
            while j < n and text[j] != "'":
                if text[j] == "\\" and j + 1 < n:
                    buf.append(text[j:j + 2])
                    j += 2
                    continue
                buf.append(text[j])
                j += 1
            if j >= n:
                out.append(text[i:])   # unclosed: shlex refuses it as before
                break
            out.append("'" + _ansi_c("".join(buf)).replace("'", "'\\''") + "'")
            i = j + 1
            continue
        if ch == "$" and text[i + 1:i + 2] == '"':
            i += 1   # $"…" is a translated "…"
            continue
        if ch in "'\"":
            q = ch
            out.append(ch)
            i += 1
            continue
        if ch == "#" and (i == 0 or text[i - 1] in " \t\n;&|()<>"):
            j = text.find("\n", i)
            if j < 0:
                break
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out)


_BRACE_INT_SEQ_RE = _Rx(r"(-?\d+)\.\.(-?\d+)(?:\.\.(-?\d+))?")
_BRACE_CHR_SEQ_RE = _Rx(r"([A-Za-z])\.\.([A-Za-z])(?:\.\.(-?\d+))?")
BRACE_MAX_WORDS = 512
BRACE_MAX_CHARS = 200000
BRACE_MAX_OPEN = 64
BRACE_TOO_MANY = "$__moblee_too_many_braces__"


class _BraceOverflow(Exception):
    pass


def _brace_seq(inner, budget):
    m = _BRACE_INT_SEQ_RE.fullmatch(inner)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        step = abs(int(m.group(3) or 1)) or 1
        if abs(b - a) // step + 1 > budget:
            raise _BraceOverflow()
        width = 0
        for s in (m.group(1), m.group(2)):
            if re.match(r"-?0\d", s):
                width = max(width, len(m.group(1)), len(m.group(2)))
        vals = range(a, b + 1, step) if a <= b else range(a, b - 1, -step)
        out = []
        for v in vals:
            s = str(abs(v)).zfill(width - (1 if v < 0 else 0)) if width else str(abs(v))
            out.append(("-" if v < 0 else "") + s)
        return out
    m = _BRACE_CHR_SEQ_RE.fullmatch(inner)
    if m:
        a, b = ord(m.group(1)), ord(m.group(2))
        step = abs(int(m.group(3) or 1)) or 1
        vals = range(a, b + 1, step) if a <= b else range(a, b - 1, -step)
        return [chr(v) for v in vals]
    return None


def _brace_close(w, i):
    """(close, commas) for the unquoted `{` at w[i], or (None, None)."""
    depth, commas, q, j, n = 0, [], None, i + 1, len(w)
    while j < n:
        c = w[j]
        if q:
            if c == "\\" and q == '"':
                j += 2
                continue
            if c == q:
                q = None
            j += 1
            continue
        if c == "\\":
            j += 2
            continue
        if c in "'\"":
            q = c
        elif c == "$" and w[j + 1:j + 2] == "{":
            k, d = j + 2, 1
            while k < n and d:
                d += {"{": 1, "}": -1}.get(w[k], 0)
                k += 1
            j = k
            continue
        elif c == "{":
            depth += 1
        elif c == "}":
            if depth == 0:
                return j, commas
            depth -= 1
        elif c == "," and depth == 0:
            commas.append(j)
        j += 1
    return None, None


def _brace_expand_word(w, budget, start=0):
    q, i, n = None, start, len(w)
    while i < n:
        c = w[i]
        if q:
            if c == "\\" and q == '"':
                i += 2
                continue
            if c == q:
                q = None
            i += 1
            continue
        if c == "\\":
            i += 2
            continue
        if c in "'\"":
            q = c
            i += 1
            continue
        if c == "{" and not (i > 0 and w[i - 1] == "$"):
            j, commas = _brace_close(w, i)
            if j is not None:
                if commas:
                    cuts = [i] + commas + [j]
                    parts = [w[cuts[k] + 1:cuts[k + 1]] for k in range(len(cuts) - 1)]
                else:
                    parts = _brace_seq(w[i + 1:j], budget[0])
                if parts is not None:
                    out = []
                    for p in parts:
                        out.extend(_brace_expand_word(w[:i] + p + w[j + 1:], budget, i))
                        budget[1] += len(w) + len(p)
                        if len(out) > budget[0] or budget[1] > BRACE_MAX_CHARS:
                            raise _BraceOverflow()
                    return out
        i += 1
    return [w]


def _expand_braces(text):
    """(0.18.3 round 3) Brace expansion as bash and zsh do it, before the
    words are read: `mv {wiki,/tmp/w}` is `mv wiki /tmp/w`, and
    `rm -rf /tmp/{x,../..$PWD/wiki}` names the wiki. Quoted braces, `${…}`
    and a brace with no comma or sequence (`{}`, `@{u}`) stay as they are.
    A word too big to expand in time (more than BRACE_MAX_WORDS words or
    BRACE_MAX_CHARS characters, or more than BRACE_MAX_OPEN braces) is kept
    and followed by a variable the guard cannot place, so a path rule that
    reads it refuses, and inline code in the word is still read."""
    if "{" not in text:
        return text
    out, i, n, made = [], 0, len(text), 0   # made: characters expanded so far, in all words
    while i < n:
        c = text[i]
        if c in " \t\n;&|()<>":
            out.append(c)
            i += 1
            continue
        j, q, opens = i, None, 0
        while j < n:
            d = text[j]
            if q:
                if d == "\\" and q == '"':
                    j += 2
                    continue
                if d == q:
                    q = None
            elif d == "\\":
                j += 2
                continue
            elif d in "'\"":
                q = d
            elif d == "{":
                opens += 1
            elif d in " \t\n;&|()<>":
                break
            j += 1
        w = text[i:j]
        if opens > BRACE_MAX_OPEN or (opens and made > BRACE_MAX_CHARS):
            out.append(w + " " + BRACE_TOO_MANY)
        elif opens:
            try:
                words = _brace_expand_word(w, [BRACE_MAX_WORDS, made])
            except (_BraceOverflow, RecursionError, ValueError, OverflowError):
                words = [w, BRACE_TOO_MANY]
            joined = " ".join(words)
            made += len(joined)
            out.append(joined)
        else:
            out.append(w)
        i = max(j, i + 1)
    return "".join(out)


def shlex_tokens(text):
    text = _expand_braces(_shell_prepass(text))
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    return list(lex)


_FALLBACK_RE = _Rx(r"[();<>|&]+|[^\s();<>|&]+")


def fallback_tokens(text):
    # (0.18.0 attack round 3) Separators are split out of words too, so a
    # stray quote glued to one (`';rm -rf wiki`) cannot hide the command after it.
    out = []
    for w in _FALLBACK_RE.findall(text):
        if all(ch in PUNCT for ch in w):
            out.append(w)
        else:
            w = w.strip("'\"")
            if w:
                out.append(w)
    return out


class Seg(object):
    # (0.18.3 round 4) prev and nxt are the separators either side, and nest
    # how deep the command sits in ( ), $( ), { }, if, while, for or case:
    # a `cd` is followed only where it is sure to be in force afterwards
    __slots__ = ("toks", "redirs", "piped_in", "line", "prev", "nxt", "nest")

    def __init__(self):
        self.toks = []
        self.redirs = []
        self.piped_in = False
        self.line = None
        self.prev = self.nxt = None
        self.nest = 0


class Line(object):
    __slots__ = ("text", "bodies", "segs", "live", "alone", "cache")

    def __init__(self, text, bodies, live=None, alone=False):
        self.text = text
        self.bodies = bodies
        self.segs = []
        self.live = live or []     # commands an unquoted heredoc body runs
        self.alone = alone         # one physical line, checked on its own
        self.cache = None          # (0.18.3 round 4) pipelines, read once


_GROUP_CMD_AFTER = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "time",
                    "function"}


def _split_groups(tokens, cs):
    """(0.18.3 round 4) zsh closes a `{ … }` group with a `}` word even with no
    `;` before it (`{ mv wiki /tmp/gone }`), and reads `{rm` at a command's start
    as `{ rm` and a trailing `wiki}` in a group as `wiki }`. The `{` and `}` are
    split off as group words, so the command inside is read with its own words
    and the `}` is never taken for an argument."""
    tokens = list(tokens)
    out, at_cmd, i, n = [], True, 0, len(tokens)
    depth = cs.get("group", 0)
    while i < n:
        t = tokens[i]
        if t and all(ch in PUNCT for ch in t):
            out.append(t)
            if t in REDIR_OPS:
                if i + 1 < n:
                    out.append(tokens[i + 1])
                i += 2
                continue
            at_cmd = True
            i += 1
            continue
        if at_cmd and t.startswith("{") and t not in ("{", "{}") and "," not in t \
                and ".." not in t:
            out.append("{")
            depth += 1
            t = t[1:]
            # what is left is read again at the command's start
            tokens[i] = t
            continue
        if at_cmd and t == "{":
            depth += 1
            out.append(t)
            i += 1
            continue
        if at_cmd and t == "}":
            depth = max(0, depth - 1)
            out.append(t)
            i += 1
            continue
        if not at_cmd and depth > 0 and t == "}":
            out.extend([";", "}"])
            depth -= 1
            at_cmd = True
            i += 1
            continue
        if (not at_cmd and depth > 0 and len(t) > 1 and t.endswith("}")
                and t.count("}") > t.count("{")):
            out.extend([t[:-1], ";", "}"])
            depth -= 1
            at_cmd = True
            i += 1
            continue
        out.append(t)
        at_cmd = t in _GROUP_CMD_AFTER or (len(out) >= 2 and out[-2] == "function")
        i += 1
    cs["group"] = depth
    return out


def segment(tokens, line, cstate=None):
    segs, cur = [], Seg()
    cur.line = line
    i, n = 0, len(tokens)
    # (0.18.3 round 2) the patterns of a case statement (`rm)` in
    # `case "$1" in a) …;; rm) …;; esac`) are not command names. A pattern is
    # read only where the shell expects one: after `case WORD in` and after
    # `;;`, `;&` or `;|`. The new layer reads case statements on its own too.
    cs = cstate if cstate is not None else {"depth": 0, "pat": False}
    tokens = _split_groups(tokens, cs)
    n = len(tokens)
    # (0.18.3 round 5) how many words of the piece are not shell keywords,
    # kept as it grows: testing every word again was quadratic on 100K of them
    nonkw = 0
    while i < n:
        t = tokens[i]
        if cs["pat"] and not cur.toks and not cur.redirs:
            cs["pat"] = False
            j = i + 1 if t == "(" else i
            if j < n and tokens[j] == "esac":
                cs["depth"] -= 1
                cs["nest"] = max(0, cs.get("nest", 0) - 1)
                i = j + 1
                continue
            # a pattern is words joined by `|` (a|b|c): two words side by side
            # are not one, so `rm -rf .git)` is never taken for a pattern
            k, want_word = j, True
            while k < n:
                word = not all(ch in PUNCT for ch in tokens[k])
                if (want_word and not word) or (not want_word and tokens[k] != "|"):
                    break
                want_word = not want_word
                k += 1
            if want_word:
                k = -1   # ends on `|` or holds nothing: not a pattern
            if k < n and tokens[k] == ")" and k > j:
                i = k + 1
                continue
            if k == n and k > j:
                # the text ends inside the pattern (a $( ) cut at the
                # pattern's own `)`): what is left is pattern, as before
                i = n
                continue
        if cs["depth"] > 0 and t == "esac" and not cur.toks and not cur.redirs:
            cs["depth"] -= 1
            cs["nest"] = max(0, cs.get("nest", 0) - 1)
            i += 1
            continue
        if t and all(ch in PUNCT for ch in t):
            if cs["depth"] > 0 and (t.startswith(";;") or t in (";&", ";|")):
                cs["pat"] = True
            if t in REDIR_OPS:
                if cur.toks and cur.toks[-1].isdigit():
                    cur.toks.pop()
                    nonkw -= 1
                target = tokens[i + 1] if i + 1 < n else ""
                step = 2
                # (0.18.3 round 4) zsh's clobbering forms >!, >>!, &>! and
                # &>>!: the `!` belongs to the operator, the file comes after
                if t in (">", ">>", "&>", "&>>", ">&", ">>&") and target.startswith("!"):
                    if target == "!":
                        target = tokens[i + 2] if i + 2 < n else ""
                        step = 3
                    else:
                        target = target[1:]
                    t = ZSH_BANG_OPS[t + "!"]
                # (0.18.4) &>|, >&|, >>& and the rest, read as the operator
                # each acts like
                t = ZSH_BANG_OPS.get(t, t)
                cur.redirs.append((t, target))
                i += step
                continue
            # separator (; | || && & ( ) ;; <( >( (( )) and any mix)
            cur.nxt = t
            segs.append(cur)
            cs["nest"] = max(0, cs.get("nest", 0) + t.count("(") - t.count(")"))
            cur = Seg()
            nonkw = 0
            cur.line = line
            cur.prev, cur.nest = t, cs["nest"]
            cur.piped_in = t in ("|", "|&") or t.endswith("|")
            i += 1
            continue
        if nonkw == 0 or (len(cur.toks) == 2 and cur.toks[0] == "function"):
            if t in _NEST_OPEN:
                cs["nest"] = cs.get("nest", 0) + 1
                cur.nest = max(cur.nest, cs["nest"])
            elif t in _NEST_CLOSE:
                cs["nest"] = max(0, cs.get("nest", 0) - 1)
        cur.toks.append(t)
        if t not in _NEST_KW:
            nonkw += 1
        i += 1
        if t == "in" and len(cur.toks) == 3 and cur.toks[0] == "case":
            segs.append(cur)
            cur = Seg()
            nonkw = 0
            cur.line = line
            cur.nest = cs.get("nest", 0)
            cs["depth"] += 1
            cs["pat"] = True
    segs.append(cur)
    return [s for s in segs if s.toks or s.redirs]


_NEST_OPEN = {"if", "while", "until", "for", "case", "select", "{", "repeat"}
_NEST_CLOSE = {"fi", "done", "esac", "}"}
_NEST_KW = SHELL_KEYWORDS | _NEST_OPEN | _NEST_CLOSE | {"time", "coproc"}


# ---------------------------------------------------------------- heredocs
# (December 2026, from an attack review of the first fix) Heredocs are read the
# way the shell reads them, because a heredoc's body is the one stretch of a
# command the guard skips as text, and any line the guard wrongly takes for
# body is a command it never checks. The rules, as bash and zsh apply them:
#
#   * `<<` opens a heredoc only where it is code: not inside quotes (including
#     quotes opened on an earlier line), not in a comment. `<<<` is a
#     here-string, not a heredoc.
#   * the delimiter is the whole word after it, up to the first unquoted blank
#     or one of ;|&<>(), with its quotes removed; it is "quoted" if any part of
#     it was quoted (<<E'O'F is the delimiter EOF, quoted).
#   * the body ends only at a line exactly equal to the delimiter. Leading tabs
#     are stripped for <<- only; spaces and carriage returns are never ignored.
#
# Anything outside what this models exactly is doubt, and doubt hides nothing:
# a heredoc inside $( ), backticks, ${ } or arithmetic, a delimiter with an
# expansion or a line break in it, a body that never ends, unbalanced quotes,
# a line ending in a backslash in a body the shell expands, a `case` inside
# $( ), a comment inside $( ), or a quote inside ${ } (bash and zsh read that
# differently). Then no line is taken out as body, and every
# line is also checked as a command on its own, so a quote the guard misplaced
# cannot fold a later command into a string. That last check can refuse a
# heredoc body that merely holds a destructive line, which is the price.
# Bodies are still handed to the interpreter rules either way.

class _Doubt(Exception):
    """The text holds something the heredoc reader does not model exactly."""


_WORD_STOP = set(" \t\n;|&<>()")


def _read_delim(text, i):
    """The heredoc delimiter word at text[i]: (word, quoted, end)."""
    n = len(text)
    while i < n and text[i] in " \t":
        i += 1
    start, out, quoted = i, [], False
    while i < n and text[i] not in _WORD_STOP:
        ch = text[i]
        if ch == "\\":
            if i + 1 >= n or text[i + 1] == "\n":
                raise _Doubt()
            out.append(text[i + 1])
            quoted = True
            i += 2
        elif ch == "'":
            j = text.find("'", i + 1)
            if j < 0:
                raise _Doubt()
            out.append(text[i + 1:j])
            quoted = True
            i = j + 1
        elif ch == '"':
            j = i + 1
            while j < n and text[j] != '"':
                if text[j] in "$`\\":
                    raise _Doubt()
                out.append(text[j])
                j += 1
            if j >= n:
                raise _Doubt()
            quoted = True
            i = j + 1
        elif ch == "`" or ch == "~" or (ch == "$" and text[i + 1:i + 2] in ("(", "{", "'", '"', "[")):
            raise _Doubt()
        else:
            out.append(ch)
            i += 1
    word = "".join(out)
    if i == start or "\n" in word:
        raise _Doubt()
    return word, quoted, i


def _walk(text, i, stack, on_heredoc=None, on_newline=None, stop_empty=False):
    """Walk shell text from i, tracking quotes and nesting on `stack`.

    Frames are [kind, depth, start]: ' $' " ` (quotes and backticks), $( (a
    command substitution), (( (arithmetic, from (( or $(( ), ${ and $[.
    on_heredoc(i) is called at a `<<` that is code at the top level and
    returns where to carry on; on_newline(i, kind) at every line break,
    kind being the innermost frame ("" at the top level).
    Returns where the walk stopped: the end, or with stop_empty the index
    just past the frame that emptied the stack. Raises _Doubt.
    """
    n = len(text)
    while i < n:
        if stop_empty and not stack:
            return i
        ch = text[i]
        kind = stack[-1][0] if stack else ""
        if ch == "\n":
            if on_newline:
                nxt = on_newline(i, kind)
                if nxt is not None:
                    i = nxt
                    continue
            i += 1
            continue
        if kind == "'":
            if ch == "'":
                stack.pop()
            i += 1
            continue
        if kind in ("$'", '"', "`"):
            if ch == "\\":
                i += 2
                continue
            if ch == {"$'": "'", '"': '"', "`": "`"}[kind]:
                stack.pop()
                i += 1
                continue
            if kind == '"' and ch in "$`":
                i = _open_frame(text, i, stack, code=False)
                continue
            if kind == "`" and text.startswith("<<", i):
                raise _Doubt()  # a heredoc inside backticks
            i += 1
            continue
        # code: the top level, $( ), (( )), ${ } and $[ ]
        if ch == "\\":
            i += 2
            continue
        if kind == "${" and (ch in "'\"" or (ch == "$" and text[i + 1:i + 2] in ("'", '"'))):
            # (0.18.0 attack round 2) A quote inside ${ }, in a double-quoted
            # word or not: bash and zsh disagree on whether it opens a quote
            # there, so where the word ends cannot be told.
            raise _Doubt()
        if ch in "'\"`$":
            i = _open_frame(text, i, stack, code=True)
            continue
        if ch == "#" and kind in ("", "$(") and (i == 0 or text[i - 1] in " \t\n;&|()<>"):
            if kind == "$(":
                raise _Doubt()  # comments inside $( ) end it differently in different shells
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if ch == "<" and text.startswith("<<", i):
            if text.startswith("<<<", i):
                i += 3
                continue
            if kind != "" or on_heredoc is None:
                raise _Doubt()  # a heredoc inside $( ), (( )), ${ } or $[ ]
            i = on_heredoc(i)
            continue
        if ch == "(":
            if kind in ("", "$(") and text.startswith("((", i):
                if not _arith_closes(text, i + 2):
                    raise _Doubt()  # not arithmetic: the shell may read nested subshells
                stack.append(["((", 2, i])
                i += 2
                continue
            if kind in ("$(", "(("):
                stack[-1][1] += 1
        elif ch == ")":
            if kind == "$(":
                if stack[-1][1] == 0:
                    if re.search(r"(?:^|[\s;&|(])case\s", text[stack[-1][2]:i]):
                        raise _Doubt()  # case patterns end in ) and miscount
                    stack.pop()
                else:
                    stack[-1][1] -= 1
            elif kind == "((":
                stack[-1][1] -= 1
                if stack[-1][1] == 0:
                    stack.pop()
        elif kind == "${" and ch in "{}":
            if ch == "{":
                stack[-1][1] += 1
            elif stack[-1][1] == 0:
                stack.pop()
            else:
                stack[-1][1] -= 1
        elif kind == "$[" and ch in "[]":
            if ch == "[":
                stack[-1][1] += 1
            elif stack[-1][1] == 0:
                stack.pop()
            else:
                stack[-1][1] -= 1
        i += 1
    if stop_empty and not stack:
        return i
    if stack:
        raise _Doubt()  # an unclosed quote or substitution
    return i


def _arith_closes(text, j):
    """(0.18.0 attack round 3) True if the `((` or `$((` just before text[j]
    is plainly arithmetic: it closes with `))` before any quote, backtick,
    backslash, line break or `#` at the start of a word. Otherwise the shell
    may read it as nested subshells, where `#` starts a comment and a quote
    can run across lines, so where the code ends cannot be told: doubt."""
    depth, n = 0, len(text)
    while j < n:
        ch = text[j]
        if ch in "'\"`\\\n":
            return False
        if ch == "#" and text[j - 1] in " \t;&|()<>":
            return False
        if ch == "(":
            depth += 1
        elif ch == ")":
            if depth:
                depth -= 1
            else:
                return text.startswith("))", j)
        j += 1
    return False


def _open_frame(text, i, stack, code):
    """Push the frame that starts at text[i] (a quote, `, or a $ form)."""
    ch, nxt = text[i], text[i + 1:i + 2]
    if ch == "`":
        stack.append(["`", 0, i])
        return i + 1
    if ch in "'\"":
        stack.append([ch, 0, i])
        return i + 1
    # ch == "$"
    if text.startswith("$((", i):
        if not _arith_closes(text, i + 3):
            raise _Doubt()  # not arithmetic: the shell may read $( ( ... ) )
        stack.append(["((", 2, i])
        return i + 3
    if nxt == "(":
        stack.append(["$(", 0, i + 2])
        return i + 2
    if nxt == "{":
        stack.append(["${", 0, i])
        return i + 2
    if nxt == "[":
        stack.append(["$[", 0, i])
        return i + 2
    if code and nxt == "'":
        stack.append(["$'", 0, i])
        return i + 2
    if code and nxt == '"':
        stack.append(['"', 0, i])
        return i + 2
    return i + 1


def heredoc_openers(line):
    """[(delimiter, quoted, dash)] for each heredoc a line opens as code."""
    found = []

    def opened(i):
        dash = line.startswith("<<-", i)
        word, quoted, end = _read_delim(line, i + (3 if dash else 2))
        found.append((word, quoted, dash))
        return end
    try:
        _walk(line, 0, [], opened)
    except _Doubt:
        pass
    return found


def heredoc_quoted(text):
    """True if the first heredoc opened in `text` has a quoted delimiter.

    <<'EOF', <<"EOF", <<\\EOF and <<E'O'F all stop the shell rewriting the
    body; a bare <<EOF does not.
    """
    found = heredoc_openers(text)
    return bool(found) and found[0][1]


def unquoted_body_commands(body):
    """Commands the shell runs while expanding an unquoted heredoc's body.

    Quotes mean nothing in such a body, but $( ) and backticks run, so
    `cat <<EOF` holding $(rm -rf wiki) removes the wiki. Each is returned to be
    checked; one whose end cannot be found returns the rest of the body.
    """
    out, i, n = [], 0, len(body)
    while i < n:
        ch = body[i]
        if ch == "\\":
            i += 2
        elif ch == "`":
            j = i + 1
            while j < n and body[j] != "`":
                j += 2 if body[j] == "\\" else 1
            out.append(body[i + 1:j])
            i = j + 1
        elif body.startswith("$(", i):
            try:
                end = _walk(body, i + 2, [["$(", 0, i + 2]], stop_empty=True)
                out.append(body[i + 2:end - 1])
                i = end
            except _Doubt:
                out.append(body[i + 2:])
                break
        else:
            i += 1
    return [c for c in out if c.strip()]


def read_heredocs(text):
    """Find heredoc bodies the way the shell does.

    Returns (kept, bodies, live, code, doubt): the lines that are not body,
    as a list; {kept line index: [body text]}; {kept line index: [commands
    the shell runs while expanding an unquoted body]}; the kept line indices
    the shell starts reading as code (not inside a quote, not a backslash
    continuation); and doubt, True when the text holds anything not modelled
    exactly, in which case every line is kept and the caller also checks each
    line as a command on its own.
    """
    lines = text.split("\n")
    starts = [0]
    for ln in lines[:-1]:
        starts.append(starts[-1] + len(ln) + 1)
    pending, found, skip, code = [], [], set(), set()

    def line_of(i):
        return bisect.bisect_right(starts, i) - 1

    def opened(i):
        dash = text.startswith("<<-", i)
        word, quoted, end = _read_delim(text, i + (3 if dash else 2))
        pending.append((line_of(i), word, quoted, dash))
        return end

    def newline(i, kind):
        if not pending:
            if kind not in ("'", "$'", '"', "`"):
                code.add(line_of(i) + 1)
            return None
        if kind:
            raise _Doubt()  # a line break inside quotes or $( ) before the bodies
        k = line_of(i) + 1
        while pending:
            at, word, quoted, dash = pending[0]
            first, joined = k, False
            while k < len(lines):
                cand = lines[k].lstrip("\t") if dash else lines[k]
                if cand == word:
                    break
                if not quoted and lines[k].endswith("\\"):
                    joined = True  # the shell joins this line to the next
                k += 1
            body = lines[first:k]
            if dash:
                body = [b.lstrip("\t") for b in body]
            pending.pop(0)
            found.append((at, "\n".join(body), quoted))
            if joined or k >= len(lines):
                raise _Doubt()  # the body never ends, or not where it seems to
            skip.update(range(first, k + 1))
            k += 1
        code.add(k)
        return starts[k] if k < len(lines) else len(text)

    doubt = False
    try:
        _walk(text, 0, [], opened, newline)
        if pending:
            raise _Doubt()  # an opener on the last line, with no body after it
    except _Doubt:
        doubt = True
        for at, _word, _quoted, dash in pending:
            body = lines[at + 1:]
            found.append((at, "\n".join(b.lstrip("\t") for b in body) if dash
                          else "\n".join(body), False))
    if doubt:
        skip = set()
    index, kept = {}, []
    for n, ln in enumerate(lines):
        if n not in skip:
            index[n] = len(kept)
            kept.append(ln)
    code = set(index[n] for n in code if n in index)
    bodies, live = {}, {}
    for at, body, quoted in found:
        bodies.setdefault(index[at], []).append(body)
        if not quoted:
            cmds = unquoted_body_commands(body)
            if cmds:
                live.setdefault(index[at], []).extend(cmds)
    return kept, bodies, live, code, doubt


def logical_lines(text):
    """Split on unquoted newlines (join backslash continuations).
    Returns list of (line_text, [physical line indices])."""
    out, cur, q, esc = [], [], None, False
    ln, start = 0, 0
    for ch in text:
        if esc:
            esc = False
            if ch == "\n":
                if cur and cur[-1] == "\\":
                    cur.pop()
                ln += 1
                continue
            cur.append(ch)
            continue
        if ch == "\\" and q != "'":
            esc = True
            cur.append(ch)
            continue
        if q:
            if ch == q:
                q = None
            if ch == "\n":
                ln += 1
            cur.append(ch)
            continue
        if ch in "'\"":
            q = ch
            cur.append(ch)
            continue
        if ch == "\n":
            out.append(("".join(cur), list(range(start, ln + 1))))
            cur = []
            ln += 1
            start = ln
            continue
        cur.append(ch)
    out.append(("".join(cur), list(range(start, ln + 1))))
    return out


_HAS_CASE_RE = _Rx(r"(?:^|[\s;&|(])case\s")
_HAS_IN_RE = _Rx(r"\sin(?:\s|$)")


def parse(command):
    """Full parse of a command string into Line objects with Segs."""
    # Heredocs are found on the text as typed: to the shell a carriage return
    # is an ordinary character, so `EOF\r` does not close <<EOF. Everywhere
    # else in the guard it is a line break, which only ever reads more.
    try:
        kept, hbodies, hlive, hcode, doubt = read_heredocs(command)
    except Exception:
        # a bug in the reader is doubt too: skip nothing, read every line
        kept, hbodies, hlive, hcode, doubt = command.split("\n"), {}, {}, set(), True
    phys_lines, bodies, live, code = [], {}, {}, set()
    for k, kl in enumerate(kept):
        if k in hcode:
            code.add(len(phys_lines))
        for part in kl.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            if k in hbodies:
                bodies[len(phys_lines)] = hbodies[k]
                live[len(phys_lines)] = hlive.get(k, [])
            phys_lines.append(part)
    text = "\n".join(phys_lines)

    cstate = {"depth": 0, "pat": False}

    def lex(line, ltext, cs=None):
        try:
            line.segs = segment(shlex_tokens(ltext), line, cs)
        except ValueError:
            # Unbalanced quoting: lex each physical line coarsely instead.
            for pl in ltext.split("\n"):
                if pl.strip():
                    line.segs.extend(segment(fallback_tokens(pl), line))
        return line

    lines, logical = [], logical_lines(text)
    # A line the shell reads as code that the split below folds into a quoted
    # string from an earlier line ($'\'' is one quote to the shell, two to the
    # split) would never be checked: that is doubt as well.
    if not code <= set(phys[0] for _t, phys in logical):
        doubt = True
    for ltext, phys in logical:
        if not ltext.strip():
            continue
        lb, lv, seen = [], [], []
        for p in phys:
            if p in bodies and not any(bodies[p] is s for s in seen):
                seen.append(bodies[p])
                lb.extend(bodies[p])
                lv.extend(live[p])
        lines.append(lex(Line(ltext, lb, lv), ltext, cstate))
    if doubt:
        # Every physical line is also a command on its own (see read_heredocs).
        # (0.18.3 round 2) where the command holds a case statement, a line
        # may open with one of its patterns (`  rm) echo word ;;`), which is
        # not a command name; only a strict pattern (words joined by `|`)
        # followed by `)` is passed over
        # (0.18.3 round 5) two linear searches, not one `case\s.*?\sin`, which
        # retries from every `case` and took seconds on 100K of them
        m_case = _HAS_CASE_RE.search(text)
        has_case = m_case is not None and _HAS_IN_RE.search(text, m_case.end()) is not None
        for p, pl in enumerate(phys_lines):
            if pl.strip():
                lines.append(lex(Line(pl, list(bodies.get(p, [])), list(live.get(p, [])),
                                      alone=True), pl,
                                 {"depth": 1, "pat": True} if has_case else None))
    return lines


def assignments(lines):
    """NAME → value for every NAME=value token in the command."""
    out = {}
    for line in lines:
        for seg in line.segs:
            for t in seg.toks:
                if ASSIGN_RE.match(t):
                    k, v = t.split("=", 1)
                    out[k] = v
    return out


def blank_single_quotes(text):
    """Same-length text with single-quoted spans blanked (they do not execute)."""
    out, q, esc = [], None, False
    for ch in text:
        if esc:
            esc = False
            out.append(ch)
            continue
        if ch == "\\" and q != "'":
            esc = True
            out.append(ch)
            continue
        if q == "'":
            if ch == "'":
                q = None
                out.append(ch)
            else:
                out.append(" ")
            continue
        if q == '"':
            if ch == '"':
                q = None
            out.append(ch)
            continue
        if ch in "'\"":
            q = ch
        out.append(ch)
    return "".join(out)


def substitutions(text):
    """Inner text of every $(...) and `...` outside single quotes."""
    view = blank_single_quotes(text)
    found = []
    i, n = 0, len(view)
    while i < n:
        if view.startswith("$((", i):
            # (0.18.3) arithmetic, not a command: read on inside it, so a
            # $( ) within is still found and `${#a}` is not taken for a command
            i += 3
            continue
        if view.startswith("$(", i):
            depth, j = 0, i + 1
            while j < n:
                if view[j] == "(":
                    depth += 1
                elif view[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            found.append(text[i + 2:j])
            i = j + 1
            continue
        if view[i] == "`":
            j = view.find("`", i + 1)
            if j == -1:
                break
            found.append(text[i + 1:j])
            i = j + 1
            continue
        i += 1
    return [f for f in found if f.strip()]


QUOTED_RE = _Rx(r"'([^']*)'|\"((?:[^\"\\]|\\.)*)\"")


def quoted_literals(text):
    out = []
    for m in QUOTED_RE.finditer(text):
        s = m.group(1) if m.group(1) is not None else m.group(2)
        if s and s.strip():
            out.append(s)
    return out


# ---------------------------------------------------------------- keyword scan
def drop_throwaway_py_calls(body, assigns):
    def rep(m):
        return " " if disposable_target(m.group(2), assigns) else m.group(0)
    return PY_DEL_CALL_RE.sub(rep, body)


# (v0.9.2) A `del` keyword that is a plain identifier used to be matched as a
# bare substring, so `unlink` fired on `unlinked`, on `unlink_later`, and on the
# word inside a string a script prints. Matching on word boundaries instead
# removes those and removes nothing real: every actual call or statement still
# has a boundary on each side. Keywords carrying a dot or a bracket
# (`os.remove`, `rmdir(`, `do shell script`) are left as substrings.
_BARE_WORD_RE = _Rx(r"^[a-z_][a-z0-9_]*$")
_KW_CACHE = {}


def _kw_present(k, low):
    if k not in _KW_CACHE:
        # `sync` may follow: node's entries are written as the bare verb and
        # its real calls carry that suffix, which the boundary would otherwise
        # reject along with the past participles this is here to drop.
        _KW_CACHE[k] = (re.compile(r"(?<![a-z0-9_])" + re.escape(k) + r"(?:sync)?(?![a-z0-9_])")
                        if _BARE_WORD_RE.match(k) else None)
    rx = _KW_CACHE[k]
    return bool(rx.search(low)) if rx is not None else (k in low)


# The standard atomic write is: make a temp file, write it, then os.replace() it
# over the target. Blocking os.replace( outright refused every carefully written
# Python file in a vault the moment it was edited — including the pack's own —
# and taught its owner to work around the guard. Where the same body shows a
# temp file being made, the replace is read as that idiom and is not a hit on
# its own; everything else in the body is still scanned exactly as before.
_ATOMIC_WRITE_RE = _Rx(r"mkstemp\(|namedtemporaryfile\(|tempfile\.")

# open("literal", "w") whose literal is plainly not vault content. A body used
# to be refused for any truncating open at all, wherever it wrote; a file has
# always been judged on the path. The two now agree, and an unresolvable target
# is still refused, since what cannot be read cannot be cleared.
PY_OPEN_W_CALL_RE = _Rx(
    r"open\(\s*[rR]?(['\"])([^'\"]*)\1\s*,\s*(?:mode\s*=\s*)?['\"]w[bt+]*['\"]")


def drop_safe_open_w(body):
    def rep(m):
        target = m.group(2)
        # (0.18.2) a page is looked for under both spellings: as written (a
        # case-sensitive disk has only that one) and in small letters (an
        # ordinary Mac disk reaches wiki/Index.md through WIKI/Index.md too,
        # which the exact-case comparison below would read as a new file)
        if (UNRESOLVABLE_RE.search(target) or is_content_path(target)
                or is_content_path(target.lower()) or is_protected(target)):
            return m.group(0)
        return " "
    return PY_OPEN_W_CALL_RE.sub(rep, body)


# ---------------------------------------------------------------- python, read
# (v5.1) What a Python body hands to a process, read from its syntax tree.
PY_ARG = "$__py_arg"   # an argument the guard cannot read: never resolvable


def _py_name(func):
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


def _py_str(node, depth=0):
    """The string a node evaluates to when it is written out in full
    ('rm', 'r' + 'm', f'rm', ' '.join(['rm', '-rf'])), else None."""
    if node is None or depth > 20:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _py_str(node.left, depth + 1), _py_str(node.right, depth + 1)
        if a is not None and b is not None:
            return a + b
        return None
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            s = _py_str(v, depth + 1)
            if s is None:
                return None
            parts.append(s)
        return "".join(parts)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "join" and len(node.args) == 1
            and isinstance(node.args[0], (ast.List, ast.Tuple))):
        sep = _py_str(node.func.value, depth + 1)
        items = [_py_str(e, depth + 1) for e in node.args[0].elts]
        if sep is not None and all(i is not None for i in items):
            return sep.join(items)
    return None


def _py_argv(node, names, depth=0):
    """A command line from an argv-shaped list or tuple (or a name bound to
    one, or a sum of them), or a literal string; None when there is none."""
    if node is None or depth > 6:
        return None
    if isinstance(node, ast.Name) and names and node.id in names:
        return _py_argv(names[node.id], None, depth + 1)
    if isinstance(node, (ast.List, ast.Tuple)):
        parts = []
        for e in node.elts:
            s = None if isinstance(e, ast.Starred) else _py_str(e)
            parts.append(shlex.quote(s) if s is not None else PY_ARG)
        return " ".join(parts) if parts else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a = _py_argv(node.left, names, depth + 1)
        b = _py_argv(node.right, names, depth + 1)
        if a is not None or b is not None:
            return "%s %s" % (a or PY_ARG, b or PY_ARG)
        return None
    return _py_str(node)


def _py_import_map(tree):
    """(modules, spawn_names): names bound to a spawn module (import os as o,
    import subprocess as sp) and names bound directly to a spawn function
    (from subprocess import run; from os import system as s)."""
    modules = dict(zip(PY_SPAWN_MODULES, PY_SPAWN_MODULES))
    spawn_names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in PY_SPAWN_MODULES:
                    modules[a.asname or a.name] = a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in PY_SPAWN_MODULES:
                for a in node.names:
                    if a.name in PY_SPAWN_NAMES or a.name == "Popen":
                        spawn_names.add(a.asname or a.name)
                    if a.name in PY_SPAWN_MODULES:
                        modules[a.asname or a.name] = a.name
    return modules, spawn_names


def _is_spawn_call(node, modules, spawn_names):
    """True if this Call node starts a process."""
    f = node.func
    if isinstance(f, ast.Name):
        return f.id in spawn_names or f.id == "Popen"
    if isinstance(f, ast.Attribute):
        if f.attr in PY_SPAWN_ATTRS or f.attr == "Popen" or f.attr in PY_SPAWN_NAMES:
            base = f.value
            if isinstance(base, ast.Name):
                return (base.id in modules or base.id in PY_SPAWN_MODULES
                        or f.attr in ("run", "call", "check_call", "check_output",
                                      "popen", "system", "getoutput")
                        or f.attr.startswith(("exec", "spawn", "posix_spawn")))
            return True
    return False


def _py_path(node, names, depth=0):
    """(0.18.4) The path a Python script works out from its own place, when it
    is written plainly: Path(__file__).resolve().parent / "x", HERE / "x",
    os.path.join(os.path.dirname(__file__), "x"), str() of one. None when any
    part of it is not in the file. names holds what each name is set to; one
    set twice is not followed."""
    if node is None or depth > 12:
        return None
    d = depth + 1
    s = _py_str(node)
    if s is not None:
        return s
    if isinstance(node, ast.Name):
        if node.id == "__file__":
            return (STATE.get("file") or {}).get("path")
        got = names.get(node.id) or ()
        return _py_path(got[0], names, d) if len(got) == 1 else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        a, b = _py_path(node.left, names, d), _py_path(node.right, names, d)
        return os.path.join(a, b) if a is not None and b is not None else None
    if isinstance(node, ast.Attribute) and node.attr == "parent":
        a = _py_path(node.value, names, d)
        return os.path.dirname(a) if a else None
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute)
            and node.value.attr == "parents"):
        k = node.slice if isinstance(node.slice, ast.Constant) else getattr(node.slice, "value", None)
        k = k.value if isinstance(k, ast.Constant) else None
        a = _py_path(node.value.value, names, d)
        if a and isinstance(k, int) and 0 <= k < 12:
            for _ in range(k + 1):
                a = os.path.dirname(a)
            return a
        return None
    if isinstance(node, ast.Call) and not node.keywords:
        f = _py_name(node.func)
        if f in ("Path", "PurePath", "str", "fspath", "abspath", "realpath", "normpath", "expanduser") and (
                len(node.args) == 1):
            a = _py_path(node.args[0], names, d)
            return os.path.expanduser(a) if a and f == "expanduser" else a
        if f == "dirname" and len(node.args) == 1:
            a = _py_path(node.args[0], names, d)
            return os.path.dirname(a) if a else None
        if f in ("resolve", "absolute", "expanduser") and not node.args and isinstance(node.func, ast.Attribute):
            a = _py_path(node.func.value, names, d)
            return os.path.expanduser(a) if a and f == "expanduser" else a
        if f == "home" and not node.args:
            return os.path.expanduser("~")
        if isinstance(node.func, ast.Attribute) and node.args and (
                f == "joinpath" or (f == "join" and _py_str(node.func.value) is None)):
            parts = [_py_path(a, names, d) for a in node.args]
            if f == "joinpath":
                parts.insert(0, _py_path(node.func.value, names, d))
            return os.path.join(*parts) if all(p is not None for p in parts) else None
    return None


def _py_shown(node, names, last, depth=0):
    """True when a value written in a Python file is sure to begin as a web
    address, or (last) to end as a page or a picture does: by the text in plain
    quotes at that end of it, and for a name by every value it is given."""
    if node is None or depth > 12:
        return False
    d = depth + 1
    s = _py_str(node)
    if s is not None:
        return bool(_PAGE_END_RE.search(s) if last else re.match(r"https?://", s, re.I))
    if isinstance(node, ast.Name):
        got = names.get(node.id)
        return bool(got) and all(_py_shown(v, names, last, d) for v in got[:20]) and len(got) <= 20
    if isinstance(node, ast.JoinedStr) and node.values:
        return _py_shown(node.values[-1 if last else 0], names, last, d)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
        return _py_shown(node.right if last else node.left, names, last, d)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        return _py_shown(node.left, names, last, d)   # "http://127.0.0.1:%d/" % port
    if isinstance(node, ast.Call) and not node.keywords:
        f = _py_name(node.func)
        if f in ("str", "Path", "fspath") and len(node.args) == 1:
            return _py_shown(node.args[0], names, last, d)
        if last and f == "join" and isinstance(node.func, ast.Attribute) and len(node.args) > 1:
            return _py_shown(node.args[-1], names, last, d)
        if last and f in ("resolve", "absolute", "as_uri", "as_posix") and not node.args and isinstance(
                node.func, ast.Attribute):
            return _py_shown(node.func.value, names, last, d)
    return False


def _py_opened(node, names):
    """(0.18.4) The command line of a list that runs `open` in a Python FILE,
    with each part the script works out as it runs put as the path it comes to,
    or, where the file says only how it begins or ends, as an address or a page.
    osascript has the text after -e put in, and nothing else. No other program
    is read this way: what is moved or copied is judged by what is written."""
    if isinstance(node, ast.Name):
        got = names.get(node.id) or ()
        node = got[0] if len(got) == 1 else None
    if not isinstance(node, (ast.List, ast.Tuple)) or not node.elts:
        return None
    b = norm_head(_py_str(node.elts[0]) or "")
    if b not in ("open", "osascript"):
        return None
    parts = [b]
    for e in node.elts[1:]:
        named_app = b == "open" and re.fullmatch(r"-[A-Za-z]*a|--application", parts[-1])
        s = None if isinstance(e, ast.Starred) else _py_str(e)
        if s is None and not isinstance(e, ast.Starred) and (b == "open" or parts[-1] == "-e"):
            s = _py_path(e, names)
            if named_app and s and not _app_is_terminal(s):
                s = re.sub(r"\.app/*$", "", os.path.basename(s.rstrip("/")))   # the app is the viewer
            elif s is None and b == "open" and _py_shown(e, names, False):
                s = "https://localhost/"
            elif s is None and b == "open" and _py_shown(e, names, True):
                parts.append('"$__py_page.html"')
                continue
        parts.append(shlex.quote(s) if s is not None else PY_ARG)
    return " ".join(parts)


def py_command_lines(raw, is_file=False):
    """Command lines the spawn calls in a Python body would start, read from
    the syntax tree: the argv/command argument of each, or the program+argv of
    os.exec*/spawn*. PY_ARG stands for a part the guard cannot read."""
    try:
        tree = ast.parse(raw)
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        out = []
        for m in PY_SPAWN_CALL_TEXT_RE.finditer(raw):
            arg = m.group(1)
            if arg[:1] == "[":
                parts = []
                for item in arg[1:-1].split(","):
                    item = item.strip()
                    if not item:
                        continue
                    lit = QUOTED_RE.fullmatch(item.lstrip("rRbBuUfF"))
                    parts.append(shlex.quote(lit.group(1) if lit.group(1) is not None
                                             else lit.group(2)) if lit else PY_ARG)
                if parts:
                    out.append(" ".join(parts))
            else:
                lit = QUOTED_RE.search(arg)
                if lit:
                    out.append(lit.group(1) if lit.group(1) is not None else lit.group(2))
        return out, None
    modules, spawn_names = _py_import_map(tree)
    names, out, unreadable, every, bound = {}, [], False, {}, {}
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            names[node.targets[0].id] = node.value
            every.setdefault(node.targets[0].id, []).append(node.value)
        n = (node.id if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load)
             else node.arg if isinstance(node, ast.arg) else None)
        if n:
            bound[n] = bound.get(n, 0) + 1
        for n in node.names if isinstance(node, (ast.Global, ast.Nonlocal)) else ():
            bound[n] = -10 ** 6
        if isinstance(getattr(node, "name", None), str):   # import, def, class, except … as
            bound[getattr(node, "asname", None) or node.name.split(".")[0]] = -10 ** 6
    # a name is followed to its values only where plain `=`s are all that ever
    # set it, and to a path only where there is one
    once = {} if "*" in bound else {n: v for n, v in every.items() if bound.get(n) == len(v)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not _is_spawn_call(node, modules, spawn_names):
            continue
        fname = _py_name(node.func) or ""
        got = False
        moved = "chdir" in raw or any(kw.arg in ("cwd", None) for kw in node.keywords)
        cands = list(node.args[:1]) + [kw.value for kw in node.keywords
                                       if kw.arg in ("args", "cmd", "command")]
        for a in cands:
            c = (_py_opened(a, once) if is_file and not moved else None) or _py_argv(a, names)
            if c:
                out.append(c)
                got = True
        if fname.startswith(("exec", "spawn", "posix_spawn")):
            consts = [s for s in (_py_str(a) for a in node.args) if s is not None]
            if len(consts) > 1:
                out.append(" ".join(shlex.quote(s) for s in consts[1:]))
                got = True
            for a in node.args:
                if isinstance(a, (ast.List, ast.Tuple)):
                    c = _py_argv(a, names)
                    if c:
                        out.append(c)
                        got = True
        if not got:
            unreadable = True
    # getattr(x, 'system')(...) and the like
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and _py_name(node.func) == "getattr"
                and len(node.args) >= 2):
            s = _py_str(node.args[1])
            if s is None or s.lower() in PY_RISKY_ATTRS:
                unreadable = True
    return out, unreadable


def _scan_lines_quietly(cmds, depth):
    """scan_command over command lines lifted out of code: the folder is left
    as it was and script files are not followed (a literal is read as a
    command line, not chased into further files)."""
    saved = (STATE["cwd"], STATE.get("no_files"), STATE.get("chdir"))
    try:
        STATE["no_files"] = True
        for cmd in cmds:
            if not cmd or not cmd.strip() or len(cmd) > 4000 or cmd == PY_ARG:
                continue
            r = scan_command(cmd, depth)
            STATE["cwd"] = saved[0]
            if r:
                return r
    finally:
        STATE["cwd"], STATE["no_files"], STATE["chdir"] = saved
    return None


def _seen_heads(cmds):
    return [c for c in dict.fromkeys(cmds) if c and c.split(None, 1)[0] != PY_ARG]


def _code_lines_hit(cmds, depth):
    """(0.18.4) The command lines a Python or JavaScript FILE starts. What a
    shell file is let do with variables of its own is for shell files: the
    lines here are read as typed ones are, whatever ran the file; only `open`
    asks what else the file says (STATE["code_file"], see _open_for_owner)."""
    saved = STATE.get("in_file", 0), STATE.get("code_file")
    STATE["in_file"], STATE["code_file"] = 0, True
    try:
        return _scan_lines_quietly(cmds, depth)
    finally:
        STATE["in_file"], STATE["code_file"] = saved


def py_words_hit(source):
    """(0.18.4) The command lines of a Python file with the words it is handed
    put in. Only the lines are judged: a word that is only shown or sent
    ("Take the trash out") is no command."""
    r = _code_lines_hit(_seen_heads(py_command_lines(source, True)[0]), 2)
    return ("starts a process whose command line %s" % r) if r else None


def py_spawn_hit(raw, low, is_file, lang):
    """(v5.1) Python (or unread code) that starts another process to run a
    never-list command. A bare `import subprocess`, or a spawn of an ordinary
    command (git status, date), is not refused: the command line the spawn
    carries is read and scanned, and only a never-list command is blocked.
    A spawn whose argument the guard cannot read is refused when the body also
    names a never-list token, since Bash(python3:*) runs with no prompt."""
    source = (STATE.get("file") or {}).get("source") if is_file and lang == "python" else None
    cmds, unreadable = py_command_lines(raw, bool(source))
    more = py_command_lines(source, True) if source else ([], None)
    # (0.18.4) The text above has its triple-quoted strings taken out, so
    # `["bash", "-c", """…"""]` said nothing. The file is read a second time as
    # it stands, and every line of both readings is judged: the stricter wins.
    # (0.18.3 round 2) In a Python FILE a program held in a variable
    # (subprocess.run([PY, ...])) is not a shell command name made when it
    # runs; as in 0.18.2 it counts only beside a never-list word.
    if is_file:
        headless = [c for c in cmds if c and c.split(None, 1)[0] == PY_ARG]
        if headless:
            cmds = [c for c in cmds if c not in headless]
            if FILE_DELETER_RE.search(raw):
                unreadable = True
    r = (_code_lines_hit if is_file else _scan_lines_quietly)(cmds + _seen_heads(more[0]), 2)
    if r:
        return "starts a process whose command line %s" % r
    # (0.18.3) In inline code (python3 -c) a process started with a command
    # line the guard cannot read is refused outright, as a shell command name
    # made when it runs is: os.system(chr(114)+chr(109)+…) names nothing.
    if unreadable and (not is_file or FILE_DELETER_RE.search(raw)):
        return ("starts a process with a command the guard cannot read, beside a "
                "never-list word")
    return None


def _literal_protected_file(lit):
    """True only when the literal RESOLVES to one of the guard's own files
    (not a loose substring match), so a page whose prose mentions the guard is
    not caught — only a literal that is a path to settings.json or a hook."""
    if not lit or len(lit) > 300:
        return False
    p = resolve(lit)
    if p is None:
        f = _fold(lit)
        return bool(SETTINGS_RE.search(f) or re.search(r"\.claude/+hooks/+[^/\s]+$", f)
                    or f.rstrip("/").endswith("/.claude/hooks")
                    or re.search(r"\.codex/+hooks", f))
    for c in (os.path.normpath(p), _real(p)):
        if _protected_by_name(_fold(c)):
            return True
    return False


def self_write_hit(raw):
    """(v5.1) Inline code that WRITES to one of the guard's own files: a string
    literal resolving to the guard, settings.json/.local.json or a hook, used
    as the target of a write (open(<p>, 'w'), writeFileSync(<p>, …), etc.). A
    literal that merely appears in the body — a page path being edited, prose
    naming the guard, or a settings file being READ — is not enough; the write
    must sit against the protected path."""
    have_protected = False
    unambig = SELF_WRITE_UNAMBIG_RE.search(raw)
    for m in QUOTED_RE.finditer(raw):
        lit = m.group(1) if m.group(1) is not None else m.group(2)
        if not lit or not _literal_protected_file(lit):
            continue
        have_protected = True
        post = raw[m.end():m.end() + 24]
        if SELF_WRITE_AFTER_RE.search(post):   # open('<prot>', 'w') and kin
            return "code that writes to the delete guard's own files (%s)" % lit[:60]
    # A write-only verb anywhere, with a protected literal anywhere: these verbs
    # never read, so the pairing is a write to the guard.
    if have_protected and unambig:
        return "code that writes to the delete guard's own files (%s)" % unambig.group(0)
    # Path.home()/'.claude'/'settings.json' from adjacent literals plus a write.
    if PATHLIB_SELF_RE.search(raw) and PATHLIB_WRITE_RE.search(raw):
        return "code that writes to the delete guard's own files (joined path)"
    return None


def keyword_hit(body, lang=None, is_file=False, assigns=None):
    lang = LANG_ALIAS.get(lang, lang) or "unknown"
    if lang == "shell":
        return None
    spec = LANGS.get(lang, LANGS["unknown"])
    raw_body = body
    if lang in ("python", "unknown"):
        body = drop_throwaway_py_calls(body, assigns)
        # (0.18.2) judged on the body as written: the target is looked up on
        # the disk, and on a case-sensitive volume the lowercased spelling of
        # wiki/Index.md names no file, so the truncation read as harmless
        if not is_file:
            body = drop_safe_open_w(body)
    low = body.lower()
    if lang in ("python", "unknown"):
        if _ATOMIC_WRITE_RE.search(low):
            low = low.replace("os.replace(", " ").replace("os.rename(", " ")
    for k in spec["del"]:
        if _kw_present(k, low):
            return k
    for rx in (spec["res_file"] if is_file else spec["res_body"]):
        m = rx.search(low)
        if m:
            return m.group(0)[:40]
    for k in spec["shellout"]:
        if k in low:
            if is_file and not FILE_DELETER_RE.search(body):
                continue
            return k
    if spec["backticks"] and "`" in body:
        return "backtick command"
    if not is_file:
        # (0.18.3 round 2) inline code that moves, empties or writes over a
        # page: rename, truncate and the write-mode opens in any language
        for rx in _INLINE_RISKY.get(lang, ()):
            m = rx.search(low)
            if m:
                return m.group(0)[:40]
        if _INLINE_CONTENT_RE.search(low) and _INLINE_WRITE_RE.search(low):
            return "code that writes or moves a page (%s)" % _INLINE_WRITE_RE.search(low).group(0)
    # (v5.1) inline code writing to the guard's own files, and code that starts
    # a process to run a never-list command
    if not is_file:
        w = _closed(self_write_hit, raw_body)
        if w:
            return w
    if lang in ("python", "unknown"):
        k = _closed(py_spawn_hit, raw_body, raw_body.lower(), is_file, lang)
        if k:
            return k
    if lang == "node" and is_file:
        return _closed(js_file_hit, raw_body)
    return None


# ---------------------------------------------------------------- script files
def self_bytes():
    """The running guard's own source, so it never blocks itself: the file
    contains every keyword it looks for and cannot carry its own hash."""
    if "self" not in STATE:
        try:
            with open(os.path.abspath(__file__), "rb") as fh:
                STATE["self"] = fh.read()
        except OSError:
            STATE["self"] = None
    return STATE["self"]


def file_language(path, content, invoker):
    ext = os.path.splitext(path)[1].lower()
    if ext in EXT_LANG:
        return EXT_LANG[ext]
    first = content.split("\n", 1)[0]
    if first.startswith("#!"):
        for key, lang in SHEBANG_LANG:
            if key in first:
                return lang
    inv = LANG_ALIAS.get(invoker, invoker)
    if inv == "shell" or inv in LANGS:
        return inv
    return "unknown"


def strip_comments(content, lang):
    if lang == "python":
        content = _TRIPLE_RE.sub("", content)
    if lang in ("python", "shell", "awk", "perl", "ruby", "unknown"):
        content = _HASH_COMMENT_RE.sub("", content)
    if lang in ("node", "php", "swift"):
        content = _SLASH_COMMENT_RE.sub("", content)
    if lang == "applescript":
        content = _DASH_COMMENT_RE.sub("", content)
    return content


# (0.18.4) A script read with the words the command hands it. `bash do.sh 'rm
# -rf wiki'`, with do.sh holding `eval "$1"`, runs the rm; read on its own the
# file names nothing. So a script handed arguments is read a second time with
# them in place of $1, "$@" and the rest (or Python's sys.argv[N] and [N:]).
_POS_PARAM_RE = _Rx(r"\$(?:\{([1-9][0-9]*|[@*])(:?[-=?+][^}]*)?\}|([1-9]|[@*]))")
_PY_ARGV_RE = _Rx(r"(?<![\w.])(?:sys\s*\.\s*)?argv\s*\[\s*(\d+)\s*(:)?\s*\]")


def _pos_values(m, args):
    name, op = m.group(1) or m.group(3), m.group(2) or ""
    if "+" in op or "?" in op:
        return None
    if name in "@*":
        return list(args)
    k = int(name)
    return [args[k - 1]] if k <= len(args) else None


_ARG_NAME_RE = _Rx(r"(?:^|(?<=[\s;]))(?:(?:local|readonly|typeset|export)\s+)?([A-Za-z_]\w*)="
                          r"(?:\"\$\{?(\d)\}?\"|\$\{?(\d)\}?)(?=\s|;|$)")


def _with_shell_args(text, args):
    """text with $1, "$1", ${1}, "$@", $* and the rest replaced by args, quoted
    as the shell would hand them on. `S=$1` makes S that argument, where the
    file sets it once."""
    for m in list(_ARG_NAME_RE.finditer(text))[:20]:
        n = m.group(1)
        if len(re.findall(r"(?<![\w$])%s\+?=|\bfor\s+%s\b|\bread\b[^\n;]*\b%s\b" % (n, n, n), text)) == 1:
            text = re.sub(r"\$(?:\{%s\}|%s(?!\w))" % (n, n), "${%s}" % (m.group(2) or m.group(3)), text)
    out, i, n, q = [], 0, len(text), None
    while i < n:
        c = text[i]
        if q == "'":
            out.append(c)
            if c == "'":
                q = None
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            out.append(text[i:i + 2])
            i += 2
            continue
        if c == "'" and q is None:
            q = "'"
            out.append(c)
            i += 1
            continue
        if c == '"':
            m = _POS_PARAM_RE.match(text, i + 1)
            if q is None and m and text.startswith('"', m.end()):
                vals = _pos_values(m, args)
                if vals is not None:
                    star = (m.group(1) or m.group(3)) == "*"
                    out.append(shlex.quote(" ".join(vals)) if star
                               else " ".join(shlex.quote(v) for v in vals) or "''")
                    i = m.end() + 1
                    continue
            q = None if q == '"' else '"'
            out.append(c)
            i += 1
            continue
        if c == "$":
            m = _POS_PARAM_RE.match(text, i)
            vals = _pos_values(m, args) if m else None
            if vals is not None:
                if q == '"':
                    out.append(re.sub(r'([\\"$`])', r"\\\1", " ".join(vals)))
                else:
                    out.append(" ".join(shlex.quote(p) for v in vals for p in v.split()))
                i = m.end()
                continue
        out.append(c)
        i += 1
    return "".join(out)


def _with_python_args(text, script, args):
    """Python text with sys.argv[N] and sys.argv[N:] replaced by the values
    the command hands the script."""
    full = [script] + list(args)

    def rep(m):
        k = int(m.group(1))
        if m.group(2):
            return repr(full[k:])
        return repr(full[k]) if k < len(full) else m.group(0)
    return _PY_ARGV_RE.sub(rep, text)


_NAME_LINE_RE = _Rx(r"^[ \t]*(?:(?:export|readonly|local|typeset)[ \t]+)?"
                    r"([A-Za-z_]\w*)=(?:\"[^\"\n]*\"|'[^'\n]*'|\$\([^()\n]*\)|[^\s;&|#'\"$`()]*)[ \t]*$", re.M)


def _names_given(f):
    """The lines in which a shell file sets a name, once and plainly: a file it
    takes in with `source` sees those names too."""
    return "\n".join(m.group(0) for m in _NAME_LINE_RE.finditer(f["text"]) if _set_once(m.group(1)))


# (0.18.4) What a script and its helper must not say for the helper to be left
# as 0.18.3 left it: a content folder, the wiki, its history, the guard's files.
_WIKI_WORDS = CONTENT_DIRS + ("vault", "obsidian", "moblee", ".git", ".claude", ".codex", "hooks", "bash-guard")
_SETTINGS_WORD_RE = _Rx(r"settings[\w.-]*\.json|CLAUDE\.md|AGENTS\.md", re.I)
# the folder the command runs in, or all that is in it
_ALL_HERE_RE = _Rx(r"[^\s;&|({][ \t]+[\"']?(?:\.\.?/?[\"']?(?=[\s;&|)]|$)|(?:\.\.?/)?\*)"
                   r"|\$\{?PWD\b|\$\(\s*pwd|`\s*pwd|\bgit\b|\.md\b", re.M | re.I)


def _in_a_wiki(p):
    for q in {os.path.normpath(p), _guard_realpath(p)}:
        if any(in_root(q, r) for r in _vault_roots()):
            return True
        while q != os.path.dirname(q):
            q = os.path.dirname(q)
            if _is_real_wiki(q):
                return True
    return False


def _far_from_wiki(p, args):
    """(0.18.4) A helper found beside the script that takes it in or runs it,
    a file 0.18.3 did not read. True when neither lies in a wiki and nothing
    either says, or is handed, could mean one: `rm -rf "$ROOT/dist"` in a
    project's own helper is then the project's affair, as it was in 0.18.3."""
    if STATE.get("fed") or _in_a_wiki(p):
        return False
    try:
        with open(p, "rb") as fh:
            said = [fh.read(MAX_FILE_BYTES).decode("utf-8", "replace")]
    except OSError:
        return False
    f = STATE.get("file")
    while f:
        if f.get("page_arg") or _in_a_wiki(f["path"]):
            return False
        said += [f["text"], f.get("source") or "", " ".join(f.get("words") or ())]
        f = f.get("up")
    if re.search(r"[|<]", STATE.get("typed") or ""):
        said.append(STATE["typed"])   # what is piped or read in is handed over too
    said += list(args or ()) + [str(v) for v in (STATE.get("assigns") or {}).values()]
    said = _fold("\n".join(said).replace("\\ ", " "))
    words, above = set(_WIKI_WORDS), {"~", "$HOME", "${HOME}"}
    for r in _vault_roots():
        r = os.path.normpath(r)
        home = next((h for h in _homes() if in_root(r, h)), "")
        words.update(x for x in r[len(home):].split("/") if x)
        while r != os.path.dirname(r):
            r = os.path.dirname(r)
            above.add(r)
    cwd = STATE.get("cwd")
    if cwd and _in_a_wiki(os.path.join(cwd, "x")):
        # what it names from the folder it runs in would be the wiki's
        if _ALL_HERE_RE.search(said):
            return False
        try:
            words.update(os.listdir(cwd))
        except OSError:
            return False
    above.discard("/")
    named = any(re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(w), said)
                for w in {_fold(w) for w in words} if w in said)
    top = r"(?<![\w/])(?:%s)[/\"'}]*(?=[\s;&|)*?$\[]|$)" % "|".join(re.escape(_fold(a)) for a in above)
    return not (_SETTINGS_WORD_RE.search(said) or named or re.search(top, said, re.M))


def scan_file(path_raw, invoker, depth, args=None, taken_in=False):
    if over_time():
        return ("this command takes longer to check than the guard is given; "
                "run its scripts in separate commands so each can be read")
    if STATE.get("no_files"):
        return None  # (v5.1) a command line lifted out of code: not followed
    p = resolve(path_raw)
    beside = False
    if p is None and STATE.get("in_file"):
        # (0.18.4) `. "$here/lib.sh"`, `bash "$here/x.sh"`: found from the
        # script's own folder, and read while there is room to
        p = _in_own_folder(path_raw)
        beside = True
    if p is None or not os.path.isfile(p):
        return None
    if beside and (len(STATE.get("counted") or ()) >= MAX_FILES_PER_CALL - 1 or depth > MAX_DEPTH - 3
                   or _far_from_wiki(p, args)):
        return None
    # (0.18.1) Each script file counts once per command towards the cap. In
    # its cautious mode the guard reads every line a second time on its own,
    # and so met each script twice: four scripts and a message block were
    # refused as eight. Every run of a script is still read afresh, never
    # answered from an earlier reading: what a script does depends on the
    # folder it runs in, and a `cd` between two runs of the same script
    # changes that (found in a release review).
    real_p = _guard_realpath(p)
    reads = STATE.get("reads", 0) + 1
    STATE["reads"] = reads
    # (0.18.1 second attack round) And no more bytes in all than the six files
    # the cap always allowed: forty readings of a big script took the check
    # past the hook's time limit, where a late refusal stops nothing.
    try:
        size = min(os.path.getsize(p), MAX_FILE_BYTES)
    except OSError:
        size = 0
    read_bytes = STATE.get("read_bytes", 0) + size
    STATE["read_bytes"] = read_bytes
    if reads > MAX_READS_PER_CALL or read_bytes > MAX_BYTES_PER_CALL:
        return ("this command runs script files more times, or more of them, than the guard reads "
                "in one go; run them in separate commands so each can be read")
    counted = STATE.setdefault("counted", set())
    if real_p not in counted:
        if len(counted) >= MAX_FILES_PER_CALL:
            # (v0.9.2) Reaching the cap used to mean "nothing found", which is
            # the one answer the guard cannot honestly give about a file it has
            # not read: six harmless scripts and a seventh that emptied the wiki
            # went through together. The cap is still a cap; it is a refusal.
            return ("this command runs more script files than the guard reads in one go "
                    "(%d); run them in separate commands so each can be read"
                    % MAX_FILES_PER_CALL)
        counted.add(real_p)
    STATE["files"] = len(counted)
    names = _names_given(STATE["file"]) if beside and taken_in else None
    return read_script(p, path_raw, invoker, depth, args, names)


def read_script(p, path_raw, invoker, depth, args=None, names=None):
    """scan_file's reading of one script file, once it has been counted."""
    try:
        size = os.path.getsize(p)
        with open(p, "rb") as fh:
            data = fh.read(min(size, MAX_HASH_BYTES) if size <= MAX_HASH_BYTES else MAX_FILE_BYTES)
    except OSError:
        return None
    if size <= MAX_HASH_BYTES and hashlib.sha256(data).hexdigest() in KNOWN_SAFE_SHA256:
        return None  # known pack tooling at its released hash
    if data == self_bytes():
        return None  # the guard itself (or a byte-identical copy anywhere)
    content = data[:MAX_FILE_BYTES].decode("utf-8", "replace")
    lang = file_language(p, content, invoker)
    source = content
    content = strip_comments(content, lang)
    if names is not None and lang == "shell":
        # a helper's `rm -f "$LOCK"` is judged by what the script that takes it
        # in sets LOCK to. $$ is the run's own number, always digits, and what
        # mktemp makes, or ${TMPDIR:-/tmp} names, is in a temporary folder
        names = _MKTEMP_VALUE_RE.sub("/tmp/mktemp", names).replace("${TMPDIR:-/tmp}", "/tmp")
        content = (names + "\n" + content).replace("$$", "0")
    # (0.18.4) a file is fresh code: the built-words reading is on for it even
    # when the command naming it was lifted out by the older reader
    saved_off = STATE.get("raw_off", 0)
    STATE["raw_off"] = 0
    jxa = lang == "node" and (invoker == "osascript" or bool(re.match(r"#![^\n]*\bosascript\b", content)))
    launch_arg = any(_names_a_launch(a.split("=", 1)[-1]) or a.lower().rstrip("/").endswith(RUNNING_EXTS)
                     for a in args or ())
    blind = bool(STATE.get("fed")) or any(
        "$" in a or "`" in a or a == "{}" for a in args or ())
    saved_words, STATE["words"] = STATE.get("words"), args
    try:
        r = _script_body(p, path_raw, content, lang, depth, blind, jxa, launch_arg, source)
        if r or not args:
            return r
        if lang in ("shell", "unknown") and _POS_PARAM_RE.search(content):
            filled = _with_shell_args(content, args)
        elif lang == "python" and "argv" in source:
            filled = _with_python_args(source, path_raw, args)
            if filled == source:
                return None
            saved = STATE.get("file")
            STATE["file"] = {"path": p, "text": content, "lang": lang}
            if blind or launch_arg:
                STATE["file"]["launch"] = True
            try:
                r = _closed(py_words_hit, filled)
            finally:
                STATE["file"] = saved
            return ("script file %s %s, with the words this command hands it" % (path_raw, r)) if r else None
        else:
            return None
        if filled == content:
            return None
        r = _script_body(p, path_raw, filled, lang, depth, blind, jxa, launch_arg, own=content)
        return ("%s, with the words this command hands it" % r) if r else None
    finally:
        STATE["raw_off"], STATE["words"] = saved_off, saved_words


# (0.18.4) JavaScript that osascript runs can also hand a line to the shell, or
# have the Finder delete or move: refused as `do shell script` is.
_JXA_FILE_RE = _Rx(r"\bdoShellScript\b|\b(?:removeItem|trashItem|moveItem)\w*|"
                          r"\bfinder\b[^\n;]*\.\s*(?:delete|move)\s*\(", re.I)


def _script_body(p, path_raw, content, lang, depth, blind=False, jxa=False,
                 launch_arg=False, source=None, own=None):
    """One reading of a script file's text. While it runs, STATE["file"] holds
    the file, so a rule can ask what else the same script says. blind: it is
    handed words the guard cannot see, so what it works on may be a page.
    source: the text with nothing taken out. own: the text before the words it
    is handed were put in."""
    saved, saved_code = STATE.get("file"), (STATE.get("code_file"), STATE.get("code_listed"))
    STATE["code_file"] = STATE["code_listed"] = None
    STATE["file"] = {"path": p, "text": content, "lang": lang, "source": source, "own": own,
                     "up": saved, "words": STATE.get("words")}
    if blind:
        STATE["file"]["launch"] = True
    if launch_arg:
        STATE["file"]["launch"] = True
    try:
        if lang != "shell":
            k = _closed(keyword_hit, content, lang, True)
            if not k and jxa:
                m = _JXA_FILE_RE.search(content)
                # a script could not run osascript before 0.18.4, and this kind
                # reaches the Finder and the disk by names of its own
                k = m.group(0) if m else "osascript in a script" if depth > 2 else None
            if k:
                return "script file %s (%s) contains a deletion/clobber primitive (%s)" % (
                    path_raw, lang, k)
        if lang in ("shell", "unknown"):
            STATE["in_file"] = STATE.get("in_file", 0) + 1
            try:
                r = _closed(scan_command, content, depth + 1)
            finally:
                STATE["in_file"] -= 1
            if r:
                return "script file %s: %s" % (path_raw, r)
        return None
    finally:
        STATE["file"] = saved
        STATE["code_file"], STATE["code_listed"] = saved_code


_LAUNCH_NAME_RE = _Rx(r"[\w-]+(?:\.[\w-]+)+")
_SHELL_WORD_RE = _Rx(r"'([^'\n]*)'|\"((?:[^\"\\\n]|\\.)*)\"|([^\s'\"=;&|()<>`]+)")


def _names_a_launch(s):
    """A whole string that is a file macOS runs in Terminal when it is opened,
    or the name or bundle identifier of a terminal app."""
    s = s.strip()
    if not s or "\n" in s:
        return False
    return (s.lower().rstrip("/").endswith(OWNER_OPEN_EXTS) or _terminal_name(s)
            or bool(_LAUNCH_NAME_RE.fullmatch(s) and _terminal_bundle_id(s)
                    and s.lower().startswith(("com.", "dev.", "net.", "org.", "io.", "co."))))


def _file_launches():
    """True when the script being read names, anywhere, a file Terminal runs
    or a terminal app: then an `open` of a value it works out as it runs may
    be that one. No file (a typed command) counts as naming one."""
    f = STATE.get("file")
    if f is None:
        return True
    if "launch" not in f:
        words = None
        if f["lang"] == "python":
            try:
                words = [n.value for n in ast.walk(ast.parse(f["text"]))
                         if isinstance(n, ast.Constant) and isinstance(n.value, str)]
            except (SyntaxError, ValueError, MemoryError, RecursionError):
                words = None
        if words is None:
            words = []
            for line in f["text"].split("\n"):
                if re.match(r"\s*(?:echo|printf|print|say)\b", line):
                    continue   # words it shows, not files it opens
                words.extend(m.group(1) or m.group(2) or m.group(3) or ""
                             for m in _SHELL_WORD_RE.finditer(line))
        f["launch"] = any(_names_a_launch(w) for w in words)
    return f["launch"]




def scan_code_text(text, lang, depth):
    """Code arriving on stdin (pipe, <, <<, heredoc): scan the text as code."""
    k = _closed(keyword_hit, text, lang)
    if k:
        return "piped code contains %s" % k
    r = _closed(scan_command, text, depth + 1)
    if r:
        return "piped code: %s" % r
    return None


def scan_stdin_code(seg, lang, depth):
    """Shell/interpreter with no script and no -c body, reading code from stdin."""
    # (0.18.3) Python, perl and the rest are read as shell here only to find a
    # shell command in them; the built-words reading would take `items[0]`
    # or `print(1)` for a command name, so it is off for them.
    if lang not in ("shell", None):
        saved = STATE.get("raw_off", 0)
        STATE["raw_off"] = saved + 1
        try:
            return _scan_stdin_code(seg, lang, depth)
        finally:
            STATE["raw_off"] = saved
    return _scan_stdin_code(seg, lang, depth)


def _pipeline_of(seg):
    """(segments, text) of the pipeline seg sits in: the commands joined to it
    by `|`, a ( ), { } or $( ) feeding it included, with their words quoted
    again so a quoted string stays one."""
    line = seg.line
    if line.cache is None:
        line.cache = ({id(s): k for k, s in enumerate(line.segs)}, {})
    index, texts = line.cache
    i = index.get(id(seg))
    if i is None:
        # (0.18.3 round 5) a copy of one of the line's commands (ssh reads
        # its stdin through one): the command it copies, by its words
        same = [k for k, s in enumerate(line.segs) if s.toks == seg.toks and s.piped_in]
        i = same[-1] if same else None
    if i is None:
        return [seg], " ".join(shlex.quote(t) for t in seg.toks)
    segs = line.segs
    base = segs[i].nest
    start = i
    while start > 0:
        s, p = segs[start], segs[start - 1]
        if (s.piped_in or p.nest > base
                or (s.nest > base and p.toks and p.toks[-1].endswith("$"))):
            start -= 1
            continue
        break
    if (start, i) not in texts:
        end = i
        while end + 1 < len(segs) and segs[end + 1].piped_in:
            end += 1
        pipe = segs[start:end + 1]
        texts[(start, i)] = (pipe, " | ".join(" ".join(shlex.quote(t) for t in s.toks)
                                              for s in pipe))
    return texts[(start, i)]


def _scan_stdin_code(seg, lang, depth):
    line = seg.line
    for body in (line.bodies if line else []):
        r = scan_code_text(body, lang, depth)
        if r:
            return "heredoc " + r
    for op, target in seg.redirs:
        if op == "<":
            r = scan_file(target, lang, depth)
            if r:
                return r
        elif op == "<<<":
            r = scan_code_text(target, lang, depth)
            if r:
                return r
    if seg.piped_in and line:
        # (0.18.3 round 4) the code is what the pipeline into this program
        # makes, not the whole line: read once per pipeline, the reading no
        # longer grows with every other command on the line
        pipe, text = _pipeline_of(seg)
        k = _closed(keyword_hit, text, lang)
        if k:
            return "code piped into %s contains %s" % (lang or "a shell", k)
        for lit in quoted_literals(text):
            r = _closed(scan_command, lit, depth + 1)
            if r:
                return "code piped into %s: %s" % (lang or "a shell", r)
        for other in pipe:
            if other is seg or not other.toks:
                continue
            r = _closed(scan_command, " ".join(other.toks[1:]), depth + 1)
            if r:
                return "code piped into %s: %s" % (lang or "a shell", r)
    return None


# A shell or interpreter with no script, no inline body and nothing arriving
# on stdin has nothing to run: it sits open, and ChatGPT's agent can type into
# it afterwards (write_stdin) without the hook being asked again.
STDIN_OPS = ("<", "<<", "<<<", "<&", "<>")
SHELL_INFO = {"--version", "--help"}
PY_INFO = {"-V", "-VV", "--version", "-h", "-?", "--help", "--help-all",
           "--help-env", "--help-xoptions"}
PY_BOOL_FLAGS = set("bBdEiIOqsSuvx")
INTERP_SESSION_FLAGS = {"-i", "--interactive", "-a", "-"}


def stdin_supplied(seg):
    """True if this step is given its input in the command itself."""
    if seg is None:
        return False
    return bool(seg.piped_in or any(op in STDIN_OPS for op, _ in seg.redirs))


def bare_session(b):
    return ("starts %s with nothing to run, which leaves a session open that "
            "the guard cannot see into; pass the command with -c (or -e), or "
            "name a script file" % b)


def python_stays_open(rest):
    """True for `python -i …`: the session stays open after the script."""
    i = 0
    while i < len(rest):
        t = rest[i]
        if (not t.startswith("-") or t in ("-", "--")
                or t.startswith("-c") or t.startswith("-m")):
            return False
        if t in ("-W", "-X", "-Q"):
            i += 2
            continue
        if (not t.startswith("--") and "i" in t[1:]
                and all(ch in PY_BOOL_FLAGS for ch in t[1:])):
            return True
        i += 1
    return False


# ---------------------------------------------------------------- wrappers
def peel(toks, assigns, depth=0, writes=None):
    """(basename-head, original head, rest) after peeling wrappers and keywords.
    writes, when given, collects (path, appends) for files a wrapper itself
    writes (script's typescript, time -o)."""
    if writes is None:
        writes = []
    i, n = 0, len(toks)
    while i < n:
        t = toks[i]
        if t in SHELL_KEYWORDS or ASSIGN_RE.match(t):
            i += 1
            continue
        # (0.18.3 round 2) zsh's grammar: `-` (run with a dash in argv[0]),
        # `repeat N`, `coproc` and the short forms `if [[ … ]] cmd`,
        # `while (( … )) cmd` each run the command after them.
        if t in ("-", "coproc"):
            i += 1
            continue
        # (0.18.3 round 4) `function NAME {`, `function NAME() {` and zsh's
        # anonymous `function {`: the body's first command follows the `{`
        if t == "function":
            j = i + 1
            while j < n and not toks[j].startswith("{") and j - i <= 3:
                j += 1
            if j < n and toks[j].startswith("{"):
                if toks[j] != "{":   # `{git` read as `{ git`
                    toks = list(toks[:j]) + ["{", toks[j][1:]] + list(toks[j + 1:])
                    n = len(toks)
                i = j   # the `{` is a keyword, skipped next
                continue
            # no body: the words after the name are judged as a command, as
            # the newer layer reads them, so `function f mv wiki x` is refused
            i += 2
            continue
        if t == "repeat":
            i += 2
            continue
        if t in ("[[", "((") or (t == "(" and i + 1 < n and toks[i + 1] == "("):
            close = "]]" if t == "[[" else "))"
            j = i + 1
            while j < n and toks[j] != close and not (close == "))" and toks[j] == ")"
                                                       and j + 1 < n and toks[j + 1] == ")"):
                j += 1
            if j < n:
                j += 1 if toks[j] == close else 2
                if j < n:
                    i = j
                    continue
        b = norm_head(t)
        if b == "launchctl" and i + 1 < n and toks[i + 1] in ("asuser", "bsexec") and i + 3 < n:
            i += 3   # launchctl asuser UID cmd …
            continue
        if b == "launchctl" and i + 1 < n and toks[i + 1] == "submit":
            j = i + 2
            while j < n and toks[j] != "--":
                j += 1
            if j + 1 < n:
                i = j + 1
                continue
        if b == "screen":
            i += 1
            while i < n and toks[i].startswith("-"):
                i += 2 if toks[i] in ("-S", "-c", "-e", "-h", "-p", "-t", "-X", "-s", "-T",
                                      "-Logfile") else 1
            continue
        if b in ("sudo", "doas"):
            i += 1
            while i < n and toks[i].startswith("-"):
                if toks[i] == "--":
                    i += 1
                    break
                i += 2 if toks[i] in SUDO_ARG else 1
            continue
        if b == "env":
            i += 1
            while i < n:
                t2 = toks[i]
                if ASSIGN_RE.match(t2):
                    i += 1
                    continue
                if t2 == "--":
                    i += 1
                    break
                if t2.startswith("-"):
                    if t2 in ("-u", "-C", "-P", "--unset", "--chdir"):
                        i += 2
                        continue
                    if t2 in ("-S", "--split-string") and i + 1 < n:
                        try:
                            inner = shlex.split(toks[i + 1])
                        except ValueError:
                            inner = toks[i + 1].split()
                        return peel(inner + toks[i + 2:], assigns, depth + 1, writes)
                    if t2.startswith("-S") or t2.startswith("--split-string="):
                        val = t2[2:] if t2.startswith("-S") else t2.split("=", 1)[1]
                        try:
                            inner = shlex.split(val)
                        except ValueError:
                            inner = val.split()
                        return peel(inner + toks[i + 1:], assigns, depth + 1, writes)
                    i += 1
                    continue
                break
            continue
        if b == "nice":
            i += 1
            while i < n and toks[i].startswith("-"):
                i += 2 if toks[i] in ("-n", "--adjustment") else 1
            continue
        if b == "command":
            i += 1
            if i < n and toks[i] in ("-v", "-V"):
                return "command", t, toks[i:]
            while i < n and toks[i].startswith("-"):
                i += 1
            continue
        # (v0.9.2) Three more wrappers that run the command handed to them, in
        # the same way as env and nohup. `arch -x86_64 rm -rf wiki` was read as
        # a call to arch, which has no rule, and went straight through.
        # (v5.1) Their option arguments: `stdbuf -o L rm …` and `arch -d VAR
        # rm …` left L and VAR read as the command.
        if b in ("arch", "stdbuf"):
            i += 1
            while i < n and toks[i].startswith("-"):
                if toks[i] == "--":
                    i += 1
                    break
                if b == "arch" and toks[i] in ("-arch", "-e", "-d"):
                    i += 2
                elif b == "stdbuf" and toks[i] in ("-i", "-o", "-e"):
                    i += 2
                else:
                    i += 1
            continue
        if b == "script":
            # macOS: script [options] [file [command ...]]. The first non-flag
            # is the typescript file and the command comes after it.
            # (v5.1) The typescript is written (truncated unless -a), so it is
            # judged as a redirect target; util-linux script -c runs a string.
            i += 1
            appends = False
            while i < n and toks[i].startswith("-"):
                if toks[i] in ("-c", "--command") and i + 1 < n:
                    try:
                        inner = shlex.split(toks[i + 1])
                    except ValueError:
                        inner = toks[i + 1].split()
                    return peel(inner, assigns, depth + 1, writes)
                if not toks[i].startswith("--") and "a" in toks[i][1:]:
                    appends = True
                i += 2 if toks[i] in ("-t", "-T", "-E", "-I", "-O", "-B") else 1
            if i < n:
                writes.append((toks[i], appends))
                i += 1
            continue
        if b in ("time", "nohup", "builtin", "exec", "caffeinate", "noglob", "nocorrect"):
            i += 1
            appends = False
            while i < n and toks[i].startswith("-"):
                t2 = toks[i]
                if t2 == "--":
                    i += 1
                    break
                if b == "exec" and t2 == "-a":
                    i += 2
                elif b == "caffeinate" and t2 in ("-t", "-w"):
                    i += 2
                elif b == "time" and t2 in ("-o", "--output", "-f", "--format"):
                    # (v5.1) time -o FILE writes FILE; -f takes a format
                    if t2 in ("-o", "--output") and i + 1 < n:
                        writes.append((toks[i + 1], appends))
                    i += 2
                elif b == "time" and t2.startswith("--output="):
                    writes.append((t2.split("=", 1)[1], appends))
                    i += 1
                else:
                    if b == "time" and (t2 in ("-a", "--append")):
                        appends = True
                    i += 1
            continue
        # (v5.1) Wrappers the guard did not peel at all: each runs the command
        # after its options (and, for timeout, after the duration).
        if b == "timeout":
            i += 1
            while i < n and toks[i].startswith("-") and toks[i] != "-":
                t2 = toks[i]
                if t2 == "--":
                    i += 1
                    break
                i += 2 if t2 in ("-s", "--signal", "-k", "--kill-after") else 1
            i += 1  # the duration
            continue
        if b == "taskpolicy":
            i += 1
            while i < n and toks[i].startswith("-"):
                i += 2 if toks[i] in ("-d", "-g", "-c", "-p", "-m", "-j", "-P", "-S",
                                      "-t", "-l") else 1
            continue
        if b == "xcrun":
            i += 1
            while i < n and toks[i].startswith("-"):
                t2 = toks[i]
                if t2 in ("-f", "--find"):
                    return "echo", "echo", []  # prints a tool's path, runs nothing
                if t2 == "--":
                    i += 1
                    break
                i += 2 if t2 in ("--sdk", "-sdk", "--toolchain", "-toolchain") else 1
            continue
        if b == "sandbox-exec":
            i += 1
            while i < n and toks[i].startswith("-"):
                i += 2 if toks[i] in ("-f", "-n", "-p", "-D") else 1
            continue
        if b in ("unbuffer", "chronic"):
            i += 1
            while i < n and toks[i].startswith("-"):
                i += 1
            continue
        if b == "watch":
            # procps watch joins what follows its options and runs it with sh -c
            i += 1
            while i < n and toks[i].startswith("-"):
                if toks[i] == "--":
                    i += 1
                    break
                i += 2 if toks[i] in ("-n", "--interval", "-q", "--equexit") else 1
            try:
                inner = shlex.split(" ".join(toks[i:]))
            except ValueError:
                inner = " ".join(toks[i:]).split()
            if not inner or depth >= 4:
                return "", "", []
            return peel(inner, assigns, depth + 1, writes)
        if b in ("xargs", "parallel"):
            i += 1
            while i < n and toks[i].startswith("-"):
                t2 = toks[i]
                if b == "xargs" and t2 in ("-n", "-P", "-I", "-L", "-s", "-E",
                                           "-J", "-R", "-S", "--max-args",
                                           "--max-procs", "--replace",
                                           "--max-lines", "--delimiter", "-d"):
                    i += 2
                else:
                    i += 1
            if i >= n:
                return "echo", "echo", []
            continue
        m = VAR_HEAD_RE.match(t)
        if m and m.group(1) in assigns and depth < 4:
            val = assigns[m.group(1)]
            try:
                inner = shlex.split(val)
            except ValueError:
                inner = val.split()
            if inner:
                return peel(inner + toks[i + 1:], assigns, depth + 1, writes)
        return b, t, toks[i + 1:]
    return "", "", []


def rule_wrapper_writes(writes):
    """(v5.1) A file a wrapper writes on its own account: script's typescript,
    time -o. Judged as a redirect onto that file would be."""
    for target, appends in writes:
        if is_protected(target):
            return "a wrapper writes over %s" % protected_why(target)
        if not appends and is_content_path(target):
            return "a wrapper writes over the vault file %s" % target
    return None


# ---------------------------------------------------------------- rules
def rule_redirects(seg):
    for op, target in seg.redirs:
        if target == "]]" and "]]" not in seg.toks and next(
                (w for w in seg.toks if w not in ("if", "elif", "while", "until", "!", "{", "then", "do", "else")),
                "") == "[[":
            continue   # (0.18.4) zsh's [[ $n == <-> ]]: the pattern's own `>`
        # Any write at all, not only a truncating one: an append to the file
        # that registers the guard leaves JSON that cannot be parsed, and a
        # registration that cannot be parsed is a guard that does not run.
        if op in REDIR_OPS and op not in ("<", "<<", "<<<", "<&") and target and is_protected(target):
            return ("that writes to the delete guard itself (%s), which would end every "
                    "rule it applies. The owner changes it in their own Terminal" % target)
        if op in TRUNC_OPS and target and is_content_path(target):
            return "a `>` redirect truncates the vault file %s" % target
        if op in TRUNC_OPS and target and _git_or_history_file(target):
            # (0.18.3 round 4) the wiki's .git (its HEAD, index or refs) and
            # the history copy are emptied by a `>` as a page is
            return "a `>` redirect empties %s, part of the wiki's history" % target
        if op in TRUNC_OPS and target and not (op == ">&" and re.fullmatch(r"\d+-?|-", target)) \
                and _dest_unplaced(target):
            return DEST_UNPLACED_MSG % ("a `%s` redirect" % op, target)
    return None


def _remote_scan(home, fn):
    """(v5.1) Run fn as if on the remote Mac: its home, ~ expanding there, the
    folder starting there, and no vault but the known roots."""
    saved = (STATE["cwd"], STATE["vault"], STATE.get("remote"), os.environ.get("HOME"))
    try:
        os.environ["HOME"] = home
        STATE["cwd"] = home
        STATE["remote"] = True
        STATE["vault"] = known_root_of(home) or NO_VAULT
        return fn()
    finally:
        STATE["cwd"], STATE["vault"], STATE["remote"] = saved[:3]
        if saved[3] is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = saved[3]


# ssh -o options whose value is a command: run here (ProxyCommand,
# LocalCommand, KnownHostsCommand) or there (RemoteCommand).
SSH_LOCAL_CMD_OPTS = ("proxycommand", "localcommand", "knownhostscommand")


def rule_ssh(b, rest, depth, seg=None):
    """(v5.1) ssh reads options after the destination as well as before it
    (`ssh host -t cmd`, `ssh host -- cmd`), and the remote command runs in
    the remote home: it is read there, with the known vault roots in force,
    not against this Mac's folder. Code fed to ssh on stdin with no command
    is a script for the remote shell, and is read as one."""
    if b != "ssh":
        return None
    i, n = 0, len(rest)
    host, user, remote, opts_done = None, None, [], False
    remote_opt = None
    while i < n:
        t = rest[i]
        if not opts_done and t == "--":
            opts_done = True
            i += 1
            continue
        if not opts_done and t.startswith("-") and len(t) > 1:
            j, used_next = 1, False
            while j < len(t):
                ch = t[j]
                if ("-" + ch) in SSH_ARG_OPTS:
                    val = t[j + 1:]
                    if not val and i + 1 < n:
                        val = rest[i + 1]
                        used_next = True
                    if ch == "l":
                        user = val
                    if ch == "o" and val:
                        key, _, v = val.partition("=")
                        if not _:
                            key, _, v = val.partition(" ")
                        key = key.strip().lower()
                        v = v.strip()
                        if key in SSH_LOCAL_CMD_OPTS and v:
                            r = scan_command(v, depth + 1)
                            if r:
                                return "ssh -o %s runs a command on this Mac: %s" % (key, r)
                        if key == "remotecommand" and v:
                            remote_opt = v
                    break
                j += 1
            i += 2 if used_next else 1
            continue
        if host is None:
            host = t
            i += 1
            continue
        remote = rest[i:]
        break
    if host is None:
        return None
    if host.lower().startswith("ssh://"):
        host = host[6:].split("/", 1)[0]
        if host.count(":") == 1:
            host = host.split(":", 1)[0]
    if "@" in host:
        user, host = host.rsplit("@", 1)
    if not user:
        # ssh logs in as this Mac's user unless told otherwise
        user = os.environ.get("USER") or os.environ.get("LOGNAME")
    # The folder the remote command starts in: /Users/<user> when a user is
    # named, else this Mac's own home. The guard keeps no list of machines.
    home = (("/Users/" + user if user and re.match(r"^[A-Za-z0-9._-]+$", user)
             else None)
            or LOCAL_HOME)
    text = " ".join(remote) if remote else remote_opt
    if text:
        r = _remote_scan(home, lambda: scan_command(text, depth + 1))
        if r:
            return "ssh remote command: %s" % r
        return None
    if seg is not None and stdin_supplied(seg):
        texts = list(seg.line.bodies) if seg.line else []
        for op, target in seg.redirs:
            if op == "<<<":
                texts.append(target)
            elif op == "<":
                if over_time():
                    return ("this command takes longer to check than the guard is given; "
                            "run its parts in separate commands so each can be read")
                p = resolve(target)  # the file is read here, on this Mac
                if p and os.path.isfile(p):
                    try:
                        with open(p, "rb") as fh:
                            texts.append(fh.read(MAX_FILE_BYTES).decode("utf-8", "replace"))
                    except OSError:
                        pass
        for body in texts:
            r = _remote_scan(home, lambda: scan_command(body, depth + 1))
            if r:
                return "ssh remote shell reading stdin: %s" % r
        if seg.piped_in and seg.line:
            probe = Seg()
            probe.toks, probe.piped_in, probe.line = list(seg.toks), True, seg.line
            r = _remote_scan(home, lambda: scan_stdin_code(probe, "shell", depth))
            if r:
                return "ssh remote shell reading stdin: %s" % r
    return None


# (0.18.4) `eval "$(brew shellenv)"`: how a script takes on settings another
# program prints. What is printed is not in the script, so the guard cannot read
# it; in a script FILE the form passes for the programs below, known to print
# settings and nothing else, called in these words, and for no other. The name
# must be shown to be the program's: nothing is read into the script that could
# give it another meaning, neither the script nor the command that runs it gives
# it one, and wherever either of them mentions PATH it only reads it or sets it,
# in full view, to the system's and Homebrew's own folders.
_ENV_PRINTERS = {
    "brew": ("shellenv",), "pyenv": ("init", "virtualenv-init"), "rbenv": ("init",),
    "nodenv": ("init",), "goenv": ("init",), "jenv": ("init",), "plenv": ("init",),
    "fnm": ("env",), "mise": ("activate",), "direnv": ("hook",), "starship": ("init",), "zoxide": ("init",),
    "conda": ("shell.bash", "shell.zsh", "shell.posix"), "path_helper": ("-s",), "ssh-agent": ("-s",),
}
_EVAL_SUB_RE = _Rx(r"\s*\"?\s*\$\(([\w./ =-]*)\)\s*\"?\s*")
_TAKEN_IN_RE = _Rx(r"\bsource\b|(?:^|[\s;&|({])\.[ \t]", re.M)
_PATH_SET_RE = _Rx(r"(?:^|(?<=[\s;&|({]))(?:PATH|path)\+?="
                          r"((?:\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|()\"'])*|\([^()\n]*\))(?=[\s;&|)]|$)", re.M)
_PATH_READ_RE = _Rx(r"\$(?:PATH|path)\b(?!\[)|\$\{(?:PATH|path)\}")
_PATH_WORD_RE = _Rx(r"(?<![\w/.$-])(?:PATH|path)(?![\w./-])")
_SYSTEM_DIR_RE = _Rx(r"(?:/opt/homebrew|/usr|/bin|/sbin)(?:/(?!\.\.?(?:/|$))[\w.-]+)*/?")


def _path_in_sight(text):
    """Every mention of PATH (or zsh's path) in text reads it, or sets it to the
    system's and Homebrew's folders. `read PATH`, `path[1,0]=` and a value
    worked out as it runs are none of these."""
    def plain(m):
        dirs = [d for d in re.split(r"[:\s()\"']+", m.group(1)) if d]
        return "" if all(_SYSTEM_DIR_RE.fullmatch(d) or _PATH_READ_RE.fullmatch(d) for d in dirs) else m.group(0)
    return not _PATH_WORD_RE.search(_PATH_READ_RE.sub("", _PATH_SET_RE.sub(plain, text)))


def _eval_prints_settings(text):
    f = STATE.get("file")
    if STATE.get("in_file") != 1 or f is None or f["lang"] not in ("shell", "unknown"):
        return False
    m = _EVAL_SUB_RE.fullmatch(text)
    words = m.group(1).split() if m else []
    if len(words) < 2:
        return False
    head = os.path.basename(words[0])
    if words[1] not in _ENV_PRINTERS.get(head, ()) or len(words) > 2 and (
            head in ("ssh-agent", "path_helper") or head == "conda" and words[2:] != ["hook"]):
        return False
    if "/" in words[0]:
        return bool(_SYSTEM_DIR_RE.fullmatch(words[0]))
    n = re.escape(head)
    given = re.compile(r"(?<![\w-])%s\s*(?:\(|=)|\[[\"']?%s[\"']?\]|"
                       r"\b(?:function|alias|hash|enable|autoload)\b[^\n]*(?<![\w-])%s(?![\w-])" % (n, n, n))
    return all(not _TAKEN_IN_RE.search(t) and not given.search(t) and _path_in_sight(t)
               for t in (f["text"], STATE.get("typed") or ""))


def rule_eval(b, rest, depth):
    if b != "eval":
        return None
    if _eval_prints_settings(" ".join(rest)):
        return None
    if ('eval "%s"' % " ".join(rest)) in _RL_EVAL_KNOWN:
        return None   # the pack's own Homebrew line, read already by raw_check
    r = scan_command(" ".join(rest), depth + 1)
    return ("eval body: %s" % r) if r else None


def rule_shell(b, rest, seg, depth):
    if b not in SHELLS:
        return None
    i, n = 0, len(rest)
    c_mode = noexec = False
    while i < n:
        t = rest[i]
        if t == "--":
            i += 1
            break
        if t.startswith("--"):
            i += 1
            continue
        if t.startswith("-") or t.startswith("+"):
            if "c" in t[1:]:
                c_mode = True
            if t.startswith("-") and "n" in t[1:]:
                noexec = True  # -n: syntax check only, the file never runs
            # -o / -O consume the next word, also at the end of a cluster
            # (`-euo pipefail`).
            i += 2 if t[1:] and t[-1] in "oO" else 1
            continue
        break
    if c_mode and i < n:
        r = scan_command(rest[i], depth + 1)
        if not r and i + 2 < n and _POS_PARAM_RE.search(rest[i]):
            # (0.18.4) `sh -c 'eval "$1"' x 'rm -rf wiki'`: the words after the
            # code (from $0) are its positional parameters
            filled = _with_shell_args(rest[i], rest[i + 2:])
            if filled != rest[i]:
                r = scan_command(filled, depth + 1)
        return ("%s -c body: %s" % (b, r)) if r else None
    if noexec:
        return None  # `bash -n file` is a read
    if i < n and rest[i] != "-":
        return scan_file(rest[i], "shell", depth, rest[i + 1:])
    if not stdin_supplied(seg):
        if any(t in SHELL_INFO for t in rest):
            return None  # prints and exits
        return bare_session(b)
    return scan_stdin_code(seg, "shell", depth)


def rule_source(b, rest, depth):
    if b not in ("source", "."):
        return None
    if rest:
        r = scan_file(rest[0], "shell", depth, rest[1:], True)
        return ("sourced " + r) if r else None
    return None


def rule_python(b, rest, seg, depth, assigns):
    if b not in PYTHONS:
        return None
    if python_stays_open(rest) and not stdin_supplied(seg):
        return ("starts %s with -i, which keeps a session open after the "
                "script that the guard cannot see into; run it without -i" % b)
    i, n = 0, len(rest)
    while i < n:
        t = rest[i]
        if t == "-":
            if not stdin_supplied(seg):
                return bare_session(b)
            return scan_stdin_code(seg, "python", depth)
        if t == "--":
            i += 1
            break
        if t in PY_INFO:
            return None  # prints and exits
        if t.startswith("-") and len(t) > 1:
            if t.startswith("-c"):
                body = t[2:] if len(t) > 2 else (rest[i + 1] if i + 1 < n else "")
                k = keyword_hit(body, "python", False, assigns)
                return ("python -c body contains %s" % k) if k else None
            if t.startswith("-m"):
                mod = t[2:] if len(t) > 2 else (rest[i + 1] if i + 1 < n else "")
                if mod in ("py_compile", "compileall"):
                    return None  # compiles the file, never runs it
                cand = mod.replace(".", "/") + ".py"
                return scan_file(cand, "python", depth)
            if t in ("-W", "-X", "-Q"):
                i += 2
                continue
            i += 1
            continue
        break
    if i < n:
        return scan_file(rest[i], "python", depth, rest[i + 1:])
    if not stdin_supplied(seg):
        return bare_session(b)
    return scan_stdin_code(seg, "python", depth)


def rule_interp_e(b, rest, seg, depth):
    flags = E_FLAGS.get(b)
    if flags is None:
        return None
    i, n = 0, len(rest)
    bodies = []
    script = None
    while i < n:
        t = rest[i]
        if t == "--":
            i += 1
            break
        if t.startswith("--eval=") or t.startswith("--print="):
            bodies.append(t.split("=", 1)[1])
            i += 1
            continue
        if t in ("--eval", "--print", "-e", "-E") and i + 1 < n:
            if t == "-E" and b == "swift":
                i += 1
                continue
            bodies.append(rest[i + 1])
            i += 2
            continue
        if t.startswith("-") and len(t) > 1 and not t.startswith("--"):
            cluster = t[1:]
            if b == "perl" and cluster.startswith(("M", "m", "I")):
                i += 1
                continue
            if cluster[-1] in flags and i + 1 < n:
                bodies.append(rest[i + 1])
                i += 2
                continue
            if b == "osascript" and cluster == "l" and i + 1 < n:
                i += 2
                continue
            i += 1
            continue
        if t.startswith("--"):
            i += 1
            continue
        script = t
        break
    for body in bodies:
        k = keyword_hit(body, b)
        if k:
            return "%s -e body contains %s" % (b, k)
        if b in ("node", "nodejs"):
            k = node_code_hit(body)
            if k:
                return "%s -e code %s" % (b, k)
    if bodies and b == "osascript":
        # (0.18.3) the -e lines together are a script, read as a file is
        k = keyword_hit("\n".join(bodies), "applescript", True)
        if k:
            return "osascript -e lines contain %s" % k
        js = any(rest[k2] == "-l" and k2 + 1 < len(rest) and rest[k2 + 1].lower() in (
            "javascript", "js") for k2 in range(len(rest)))
        if js:
            m = _JXA_RE.search("\n".join(bodies))
            if m:
                return ("osascript JavaScript reaches the shell, the Objective-C bridge or "
                        "another app's files (`%s`)" % m.group(0))
    if bodies:
        return None
    if script and script != "-":
        return scan_file(script, b, depth, rest[rest.index(script) + 1:] if script in rest else None)
    if not stdin_supplied(seg):
        # Only the plainly interactive forms: no argument at all, or nothing
        # but a flag that asks for a session (`node --test`, `php -m` and the
        # like do their work and exit).
        if all(t in INTERP_SESSION_FLAGS for t in rest):
            return bare_session(b)
    return scan_stdin_code(seg, b, depth)


# A redirect inside an awk program: `print > "wiki/Index.md"`. Truncating only;
# `>>` appends, as it does in the shell.
AWK_REDIR_RE = _Rx(r"(?<!>)>\s*(['\"])([^'\"]+)\1")
# Applications that run what they are given rather than showing it: the
# terminal apps, by their whole name (TERMINAL_APP_NAMES, below).
# Extensions macOS executes when they are opened.
RUNNING_EXTS = (".command", ".app", ".scpt", ".applescript", ".workflow", ".term")


def rule_open(b, rest):
    """(v0.9.2) `open` hands a file to an application, and some of them run it.

    `open -a Terminal x.sh` runs the script in a window the hook never sees, and
    a .command file runs on being opened at all. Opening a page, a folder or a
    URL is ordinary work and stays so.
    """
    if b != "open":
        return None
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok in ("-a", "--application") and i + 1 < len(rest):
            if _terminal_name(rest[i + 1]):
                return ("open -a %s runs what it is given, in a window outside this "
                        "guard" % rest[i + 1])
            i += 2
            continue
        if not tok.startswith("-"):
            if os.path.splitext(tok)[1].lower() in RUNNING_EXTS:
                return "open runs %s rather than showing it" % tok
        i += 1
    return None


def rule_awk(b, rest, seg, depth):
    if b not in AWKS:
        return None
    i, n = 0, len(rest)
    while i < n:
        t = rest[i]
        if t == "--":
            i += 1
            break
        if t in ("-f", "--file") and i + 1 < n:
            return scan_file(rest[i + 1], "awk", depth)
        if t.startswith("-f") and len(t) > 2 and not t.startswith("--"):
            return scan_file(t[2:], "awk", depth)
        if t in ("-v", "-F") and i + 1 < n:
            i += 2
            continue
        if t.startswith("-"):
            i += 1
            continue
        # (v0.9.2) awk redirects inside its own program — print > "file" — and
        # the shell never sees that `>`, so no redirect rule applied to it.
        for m in AWK_REDIR_RE.finditer(t):
            target = m.group(2)
            if is_content_path(target) or is_protected(target):
                return "awk writes over %s with its own redirect" % target
        k = keyword_hit(t, "awk")
        return ("awk program contains %s" % k) if k else None
    return None


# (0.18.3 round 2) dc's `!` and m4's syscmd run a shell command
LANGS["dc"] = {"del": ("!",), "shellout": (), "res_body": (), "res_file": (), "backticks": False}
LANGS["m4"] = {"del": ("syscmd", "esyscmd"), "shellout": (), "res_body": (), "res_file": (),
               "backticks": False}
LANG_ALIAS.update({"dc": "dc", "m4": "m4", "gm4": "m4"})


def rule_other_interp(b, rest, seg, depth):
    if b not in OTHER_INTERP:
        return None
    lang = LANG_ALIAS.get(b, "unknown")
    if not rest and not stdin_supplied(seg):
        return bare_session(b)
    body = " ".join(rest)
    k = keyword_hit(body, lang if lang in ("r", "julia", "tcl", "dc", "m4") else "unknown")
    if not k and lang != "unknown":
        k = keyword_hit(body, "unknown")
    if not k and b in ("bun", "deno"):
        k = node_code_hit(body)
    if not k and stdin_supplied(seg) and lang in ("tcl", "dc", "m4", "r", "julia"):
        r = scan_stdin_code(seg, lang, depth)
        if r:
            return r
    return ("%s body contains %s" % (b, k)) if k else None


def rule_deleters(b, head, rest, assigns, allow_root=False):
    low = [t.lower() for t in rest]
    if b in DELETERS:
        targets, after_dd = [], False
        for t in rest:
            if not after_dd and t == "--":
                after_dd = True
                continue
            if not after_dd and t.startswith("-") and len(t) > 1:
                continue
            targets.append(t)
        if targets and all(disposable_target(t, assigns, allow_root) for t in targets):
            return None  # every target is throwaway, or build material
        return ("deletes files (`%s`; only throwaway targets under /tmp, "
                "$TMPDIR, ~/.cache or ~/Library/Caches are allowed, or files "
                "inside a build folder under ~/Apps/<name>/ (never the folder "
                "itself, its .git, data or state), and every target must be a "
                "resolvable path. Finished material in the wiki moves, and the "
                "owner removes a thing by hand)" % head)
    if b in HARD_DELETERS:
        return "deletes or truncates files (`%s`)" % head
    if b == "mkfs" or b.startswith("mkfs."):
        return "mkfs formats a disk"
    if b == "dd" and any(t.startswith("of=") for t in low):
        return "dd of= overwrites a device/file"
    if b == "diskutil" and any(t in ("erasedisk", "erasevolume", "reformat",
                                     "secureerase", "zerodisk", "randomdisk",
                                     "partitiondisk", "apfs") for t in low):
        return "diskutil erase/reformat"
    if b == "rsync" and any(t.startswith("--delete") or t == "--remove-source-files"
                            for t in low):
        return "rsync with a delete flag removes files"
    if b == "tar" and "--remove-files" in low:
        return "tar --remove-files deletes the sources"
    if b == "zip":
        for t in rest:
            if t.startswith("-") and not t.startswith("--") and ("m" in t[1:] or "d" in t[1:]):
                return "zip -m/-d deletes files or entries"
            if t in ("--move", "--delete"):
                return "zip -m/-d deletes files or entries"
    if b == "crontab" and any(t.startswith("-") and "r" in t[1:] for t in rest):
        return "crontab -r wipes the crontab"
    return None


def _find_no_page(tests):
    """True when a find's -name can match no page: `-name '*.pdf'`."""
    if any(x in ("!", "-not", "-o", "-or", "(", ")", "\\(", "\\)", "\\!", ",") for x in tests):
        return False
    for a, b in zip(tests, tests[1:]):
        if a in ("-name", "-iname"):
            m = re.search(r"\.[A-Za-z0-9]+$", b)
            if m and m.group(0).lower() != ".md":
                return True
    return False


def _find_stand_ins(start_paths):
    """(0.18.4) For each find start path that is a wiki or a folder above one,
    that wiki's instruction file spelled through the start path: a page that
    find can hand to {}."""
    out = []
    for p in start_paths:
        r = resolve(p)
        if r is None or throwaway_target(p, None, True):
            continue   # a throwaway root is judged as find -delete judges it
        for v in _vault_roots():
            if not _is_real_wiki(v) or not in_root(v, r):
                continue
            rel = os.path.relpath(v, r) if not in_root(r, v) else "."
            name = INSTRUCTION_FILES[0]
            if not os.path.isfile(os.path.join(v, name)) and os.path.isfile(
                    os.path.join(v, INSTRUCTION_FILES[1])):
                name = INSTRUCTION_FILES[1]
            if rel.startswith(".."):   # spelled in another case: name it outright
                cand = os.path.join(v, name)
            else:
                cand = os.path.normpath(os.path.join(p, rel, name))
            if cand not in out:
                out.append(cand)
    return out


# (0.18.4) A word holding a pattern whose fixed folder is outside every wiki
# can still name one: `mv ~/Wi*/wiki /tmp/w`, `echo x > ~/*/wiki/Index.md`. The
# rules place a path by the folder before its first pattern character, so such
# a word was placed at the home folder. It is read again as the paths it stands
# for: by its spelling against each wiki's own path, and by what it matches on
# the disk, up to GLOB_CAP; past that it is taken as a pattern inside the wiki.
# A file in a folder already placed far from every wiki costs next to nothing.
GLOB_CAP = 40000
MAX_WALK_SECONDS = 3.0
_GLOB_CHARS_RE = _Rx(r"[*?\[]|\([^)]*\||<[0-9]*-[0-9]*>")
_ZSH_GLOB_SYNTAX_RE = _Rx(r"[()|<>^#~]")


def _glob_comp_match(pat, name):
    """One path component of a pattern against one name, folded as the Mac's
    disk folds them. zsh syntax this does not translate matches anything."""
    if pat in ("**", "***"):
        return True
    if not _GLOB_CHARS_RE.search(pat):
        return _fold(pat) == _fold(name)
    if _ZSH_GLOB_SYNTAX_RE.search(pat):
        return True
    import fnmatch
    return fnmatch.fnmatchcase(_fold(name), _fold(pat))


# (0.18.4) The walk below looks for links that lead into a wiki. None can be in
# the parts of the disk macOS keeps sealed, or lives inside an app, and a deep
# pattern there (`ls /System/*/*/*/*/*.x`) took longer than the guard has.
_NO_LINKS_RE = _Rx(r"/(?:s?bin|system)(?:/|$)|/usr/(?!local(?:/|$))|.*\.app(?:/|$)", re.I)
_DATA_DISK = "/System/Volumes/Data"   # the same files by a second name


def _glob_walk(d, comps):
    """What glob.iglob gives for the folder d and the rest of a pattern, less
    what lies in a folder that can hold no link to a wiki; None once the check
    has run too long to walk further."""
    import fnmatch
    if _NO_LINKS_RE.match(os.path.normpath(d)):
        return
    if time.monotonic() - _T0 > MAX_WALK_SECONDS:
        yield None
        return
    c, rest = comps[0], comps[1:]
    if _GLOB_CHARS_RE.search(c):
        try:
            names = os.listdir(d)
        except OSError:
            return
        if not c.startswith("."):
            names = [n for n in names if not n.startswith(".")]
        names = fnmatch.filter(names, c)
    else:
        names = [c] if os.path.lexists(os.path.join(d, c)) else []
    for n in names:
        p = os.path.join(d, n)
        if not rest:
            yield p
        elif os.path.isdir(p):
            yield from _glob_walk(p, rest)


def _glob_vault_roots(path_raw):
    """The paths a pattern stands for that are a wiki, in one, or a folder
    holding one; [] when it reaches none, or is not such a pattern."""
    if not path_raw or path_raw.startswith("-") or not _GLOB_CHARS_RE.search(path_raw):
        return []
    e = expand(path_raw)
    if e is None:
        return []
    if not os.path.isabs(e):
        if not STATE.get("cwd"):
            return []
        e = os.path.join(STATE["cwd"], e)
    if e.lower().startswith(_DATA_DISK.lower() + "/"):
        e = e[len(_DATA_DISK):]
    roots = [v for v in _vault_roots() if v and v != NO_VAULT and _is_real_wiki(v)]
    if not roots:
        return []
    comps = [c for c in e.split("/") if c not in ("", ".")]
    k = 0
    while k < len(comps) and not _GLOB_CHARS_RE.search(comps[k]):
        k += 1
    base = "/" + "/".join(comps[:k])
    if any(in_root(base, v) for v in roots):
        return []   # the pattern is inside a wiki: the rules already read it there
    out = []
    for v in roots:
        for vv in {os.path.normpath(v), _real(v), _DATA_DISK + os.path.normpath(v)}:
            vc = [c for c in vv.split("/") if c]
            if any(c in ("**", "***") for c in comps[:len(vc)]):
                j = next(i for i, c in enumerate(comps) if c in ("**", "***"))
                if all(_glob_comp_match(comps[i], vc[i]) for i in range(min(j, len(vc)))):
                    out.append(os.path.join(v, *comps[j:]))
                continue
            m = min(len(comps), len(vc))
            if all(_glob_comp_match(comps[i], vc[i]) for i in range(m)):
                if len(comps) >= len(vc):
                    out.append(os.path.join(v, *comps[len(vc):]) if comps[len(vc):] else v)
                else:
                    out.append("/" + "/".join(vc[:len(comps)]))
    if os.path.isdir(base):
        n, dirs = 0, {}
        froots = set()
        for v in roots:
            froots.add(_fold(os.path.normpath(v)).rstrip("/"))
            froots.add(_fold(_real(v)).rstrip("/"))
        for hit in _glob_walk(base, comps[k:]) if comps[k:] else ():
            n += 1
            if n > GLOB_CAP or hit is None:
                # too many to read, or too long a walk: taken as wiki material,
                # a pattern in it
                out.append(os.path.join(roots[0], CONTENT_DIRS[0], "*"))
                break
            # followed through links, a folder at a time
            d, name = os.path.split(hit)
            if d not in dirs:
                rd = _real(d)
                fd = _fold(os.path.normpath(rd)).rstrip("/")
                dirs[d] = (rd, not any(fr == fd or fd.startswith(fr + "/") or fr.startswith(fd + "/")
                                       for fr in froots))
            rd, far = dirs[d]
            if far and not os.path.islink(hit):
                continue
            rh = _real(hit) if os.path.islink(hit) else os.path.join(rd, name)
            fh = _fold(os.path.normpath(rh)).rstrip("/")
            if any(fh == fr or fh.startswith(fr + "/") or fr.startswith(fh + "/")
                   for fr in froots) and hit not in out:
                out.append(hit)
    return list(dict.fromkeys(out))


def _globbed(word):
    """_glob_vault_roots, asked once for each word in each folder."""
    seen = STATE.setdefault("globbed", {})
    key = (STATE.get("cwd"), word)
    if key not in seen:
        seen[key] = _glob_vault_roots(word)
    return seen[key]


def _vault_glob_seg(seg):
    """seg with each word and redirect target that is a pattern reaching a wiki
    from outside put as the paths it stands for, or None when there is none."""
    changed, toks, redirs = False, [], []
    for t in seg.toks:
        hits = _globbed(t)
        changed = changed or bool(hits)
        toks.extend(hits or [t])
    for op, target in seg.redirs:
        hits = _globbed(target) if isinstance(target, str) else []
        changed = changed or bool(hits)
        redirs.extend((op, h) for h in (hits or [target]))
    if not changed:
        return None
    new = Seg()
    new.toks, new.redirs = toks, redirs
    new.piped_in, new.line, new.prev, new.nxt, new.nest = (
        seg.piped_in, seg.line, seg.prev, seg.nxt, seg.nest)
    return new


def rule_find(b, rest, depth, assigns):
    if b != "find":
        return None
    low = [t.lower() for t in rest]
    start_paths = []
    for t in rest:
        if t.startswith("-") or t in ("__LP__", "!", ","):
            break
        start_paths.append(t)
    if "-delete" in low:
        if start_paths and all(disposable_target(p, assigns, True) for p in start_paths):
            return None
        return ("find -delete removes files (only under throwaway roots or inside "
                "a build folder is it allowed)")
    # (0.18.4) {} is each file found, not the start folder: from `.` in the
    # wiki, or from a folder above one, `sed -i '' d {}` was read as `sed -i
    # '' d .` and passed. A page of that wiki stands in for {} beside the
    # start paths, so the command after -exec is judged on a page.
    # Where -name can match no page it stands aside, except for a program that
    # moves or writes over what it is given: a copy from {} is no such thing.
    stand_ins = _find_stand_ins(start_paths or ["."])
    no_page = _find_no_page(rest)
    i = 0
    while i < len(rest):
        t = low[i]
        if t in ("-exec", "-execdir", "-ok", "-okdir"):
            j = i + 1
            body = []
            # (0.18.0 attack round 2) `open {}` is handed whatever find
            # finds, which cannot be read here: the {} stays as it is.
            prog = norm_head(rest[j]) if j < len(rest) else ""
            opens = prog == "open"
            # a program that runs each file found as a script would be handed
            # the rules page as one: the page stands in only where the file is
            # worked on
            runs_it = prog in SHELLS or prog in PYTHONS or prog in (
                "node", "nodejs", "osascript", "php", "swift", "source", ".")
            # (0.18.3) `-exec {} …` runs each file found as the program, and a
            # name with $ or ` in it is made when it runs; a shell's -c body
            # with {} in it has file names pasted into its code
            if j < len(rest) and ("{}" in rest[j] or re.search(r"[$`]", rest[j])):
                return "find %s runs a program the guard cannot name (%s)" % (t, rest[j])
            if j < len(rest) and norm_head(rest[j]) in SHELLS:
                k = j + 1
                while k < len(rest) and rest[k] not in FIND_TERMINATORS:
                    if "{}" in rest[k] and any("c" in x[1:] for x in rest[j + 1:k]
                                               if x.startswith("-")):
                        return "find %s pastes file names into shell code" % t
                    k += 1
            while j < len(rest) and rest[j] not in FIND_TERMINATORS:
                x = rest[j]
                if x == "{}" and not opens:
                    body.extend(start_paths or ["{}"])
                    if not runs_it and not (no_page and (prog not in _UNSEEN_MOVERS or (
                            prog in ("cp", "gcp", "ditto") and j + 1 < len(rest)
                            and rest[j + 1] not in FIND_TERMINATORS and "{}" not in rest[j + 1]))):
                        body.extend(stand_ins)
                else:
                    body.append(x)
                j += 1
            if body:
                saved_fed = STATE.get("fed")
                STATE["fed"] = True   # a script run here is handed files nobody can see
                try:
                    r = scan_segment_tokens(body, depth + 1, assigns=assigns, allow_root=True)
                finally:
                    STATE["fed"] = saved_fed
                if r:
                    return "find %s: %s" % (t, r)
            i = j + 1
            continue
        if t in ("-fprint", "-fprint0", "-fprintf", "-fls") and i + 1 < len(rest):
            if is_content_path(rest[i + 1]) or is_protected(rest[i + 1]):
                return "find %s overwrites the vault file %s" % (t, rest[i + 1])
        i += 1
    return None


def _source_base(s):
    base = re.split(r"[*?\[]", s)[0]
    if base != s:
        base = os.path.dirname(base) or "."
    return base or "."


def _content_in_known_root(path_raw):
    """True if the path names content (a wiki/raw/Clippings/Daily Notes item or
    folder, or an instruction file) inside a known vault root, wherever the
    session is. outputs/, scripts/, archive/ are not content: copying a render
    out to another drive is ordinary work, moving a page out is not."""
    r = resolve(_source_base(path_raw))
    if r is None:
        return False
    k = known_root_of(r)
    return bool(k and _under_content(r, k))


def _known_root_move(cmd, sources, dest):
    """(v5.1) A source named by absolute path into a known vault must land
    inside that same vault, wherever the session started (cwd /tmp, ~, or a
    remote home). Only fires when the destination RESOLVES and is provably
    outside the vault; an unresolvable destination falls back to the existing
    contract (which allows it), so an in-vault move with a variable in the
    path is not newly refused."""
    rd = resolve(dest)
    if rd is None:
        return None
    for s in sources:
        if not _content_in_known_root(s):
            continue
        k = known_root_of(resolve(_source_base(s)))
        if k and not in_root(rd, k):
            return "%s takes a vault page out of the vault (%s -> %s)" % (cmd, s, dest)
    return None


def _lands_on_protected(src_raw, dest_resolved, contents, by_name=False):
    """Where a copy into a folder puts things: the source's own name in it, or
    (contents=True: `src/`, ditto) each entry of the source folder. by_name: the
    folder was placed by a name the command sets (see _own_by_name)."""
    names = []
    if contents:
        sp = resolve(src_raw)
        if sp and os.path.isdir(sp):
            try:
                names = os.listdir(sp)
            except OSError:
                names = []
    else:
        names = [os.path.basename(src_raw.rstrip("/"))]
    for nm in names:
        if nm and nm not in (".", ".."):
            cand = os.path.join(dest_resolved, nm)
            if (_own_by_name if by_name else is_protected_or_ancestor)(cand):
                return cand
    return None


def _protected_move_copy(cmd, flags, sources, dest):
    """(v5.1) mv/cp/git mv/install/ln and the guard's own files."""
    links = any(f in ("--link", "--symbolic-link") or
                (f.startswith("-") and not f.startswith("--") and
                 ("l" in f[1:] or "s" in f[1:])) for f in flags)
    for s in sources:
        if cmd in ("mv", "git mv") and is_protected_or_ancestor(s):
            return "%s moves %s" % (cmd, protected_why(s))
        if (cmd == "ln" or (cmd == "cp" and links)) and is_protected(s):
            return "%s links to %s" % (cmd, protected_why(s))
    if dest is None:
        return None
    if is_protected(dest) or (cmd == "ln" and is_protected_or_ancestor(dest)):
        return "%s writes over %s" % (cmd, protected_why(dest))
    rd = _placed(dest)
    if rd and (os.path.isdir(rd) or dest.endswith("/")):
        for s in sources:
            contents = s.endswith("/") or s.endswith("/.")
            hit = _lands_on_protected(s, rd, contents, resolve(dest) is None)
            if hit:
                return "%s puts %s in place of %s" % (cmd, s, protected_why(hit))
    return None


_COPY_OUT_FLAGS_RE = _Rx(r"-[pnvXcfi]+")


def _copies_out_plain_files(cmd, flags, sources, dest):
    """(0.18.4) `cp hub/forms/report.md /tmp/x/`: named files, not pages, from
    the wiki's hub/ or apps/ folder to one of the system's temporary folders.
    An assistant told to fill in a form on a copy needs that. True only when
    every part is plain to see: cp (never mv), no option that follows or makes
    links or takes a folder, each source an ordinary file that is there, held
    in hub/ or apps/ itself (a link is followed), not in a .git, and not a
    program, and the destination in a temporary folder and in no wiki."""
    if cmd != "cp" or not sources or not all(_COPY_OUT_FLAGS_RE.fullmatch(f) for f in flags):
        return False
    d = expand(dest)
    # Spelled out in full: $TMPDIR is whatever the command last made it.
    if d is None or not os.path.isabs(d) or re.search(r"[*?\[$`]", dest):
        return False
    rd = _real(os.path.normpath(d))
    roots = [r for r in tmp_roots() if r != "/dev" and not r.endswith("/.Trash")]
    if not any(rd == _real(r) or inside(rd, _real(r)) for r in roots):
        return False
    if known_root_of(rd) or is_content_path(dest) or is_protected_or_ancestor(dest) or any(
            v and in_root(rd, _real(v)) for v in _vault_roots()):
        return False
    wikis = [v for v in _vault_roots() if v and _is_real_wiki(v)]
    for s in sources:
        r = resolve(s)
        if r is None or re.search(r"[*?\[{]", s):
            return False
        rs = _real(r)
        if not os.path.isfile(rs) or os.access(rs, os.X_OK) or "/.git/" in _fold(rs) + "/":
            return False
        if not any(in_root(rs, os.path.join(_real(v), sub)) for v in wikis for sub in ("hub", "apps")):
            return False
        try:
            with open(rs, "rb") as fh:
                if fh.read(4) in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe",
                                  b"\xca\xfe\xba\xbf", b"\x7fELF"):
                    return False
        except OSError:
            return False
    return True


# (0.18.4) A page or content folder moved to a place only known when a script
# runs (`mv wiki "$D/w"`): it may be anywhere. A path that goes on to name a
# folder of the wiki ("$WIKI/raw/processed/") is where such a move belongs.
_VAULT_FOLDER_IN_DEST_RE = _Rx(
    r"/(?:wiki|raw|clippings|daily notes|archive|outputs|processed)(?:/|$)", re.I)


def _clobber_checks(cmd, args, vault_bound, dest_flag_t=True):
    """Shared mv/cp/install/ln destination rules."""
    flags, positional, dest, i = [], [], None, 0
    while i < len(args):
        t = args[i]
        if t == "--":
            positional.extend(args[i + 1:])
            break
        if t.startswith("--target-directory="):
            dest = t.split("=", 1)[1]
            flags.append("-t")
        elif t in ("-t", "--target-directory") and dest_flag_t and i + 1 < len(args):
            dest = args[i + 1]
            flags.append("-t")
            i += 1
        elif t.startswith("-") and len(t) > 1:
            flags.append(t)
        else:
            positional.append(t)
        i += 1
    if dest is None:
        if len(positional) < 2:
            return None
        dest, sources = positional[-1], positional[:-1]
    else:
        sources = positional
    # (v0.9.2) The guard's own file and its registration, whether or not one is
    # there now. An assistant putting a file at that path is replacing the
    # guard just as surely when the path is empty as when it is not.
    if dest is not None and is_self_path(dest):
        return "%s writes over the delete guard itself (%s)" % (cmd, dest)
    r = _protected_move_copy(cmd, flags, sources, dest)
    if r:
        return r
    # (v5.2) a build folder itself, its .git, data and state are never moved
    # by the assistant, whatever the destination; copying them is fine
    if cmd in ("mv", "git mv"):
        for s in sources:
            why = build_keep_reason(s)
            if why:
                return "%s %s" % (cmd, why)
    no_clobber = any((f.startswith("-") and not f.startswith("--") and "n" in f[1:])
                     or f == "--no-clobber" for f in flags)
    if cmd == "ln" and not any(f.startswith("-") and not f.startswith("--") and "f" in f[1:]
                               for f in flags):
        return None
    if cmd == "ln":
        # (0.18.3 round 2b) for ln, -n (and -h) is not "no clobber": with -f it
        # replaces a destination that is a link to a folder instead of going
        # into it. A wiki whose content folder is such a link (a folder kept
        # elsewhere) loses it to `ln -sfn /tmp wiki`; refused whether or not
        # the folder is a link today, since that is not known when it runs.
        no_clobber = False
        if any((f.startswith("-") and not f.startswith("--") and ("n" in f[1:] or "h" in f[1:]))
               or f == "--no-dereference" for f in flags):
            rd = resolve(dest.rstrip("/") or dest)
            vault = STATE.get("vault")
            if rd and vault and vault != NO_VAULT:
                fd = _fold(os.path.normpath(rd))
                for d in CONTENT_DIRS + (".git",):
                    if fd == _fold(os.path.normpath(os.path.join(vault, d))):
                        return ("ln -sfn replaces %s when it is a link to a folder, and the "
                                "pages with it" % dest)
    if vault_bound and _copies_out_plain_files(cmd, flags, sources, dest):
        vault_bound = False
    if vault_bound and source_touches_vault(sources):
        why = forbidden_destination(dest)
        if why:
            return "%s %s" % (cmd, why)
        vault = STATE["vault"]
        resolved = resolve(dest)
        if vault and resolved and not inside(resolved, vault):
            return ("%s destination %s is outside the vault (%s)"
                    % (cmd, dest, vault))
    if vault_bound:
        r = _known_root_move(cmd, sources, dest)
        if r:
            return r
    if cmd == "mv" and STATE.get("in_file") and "$" in dest and resolve(dest) is None \
            and not _VAULT_FOLDER_IN_DEST_RE.search("/" + dest) \
            and not any(v and in_root(resolve(dest.split("$", 1)[0] or "/") or "/", v) for v in _vault_roots()):
        for s in sources:
            if _wiki_material(s):
                return ("mv takes %s to %s, a place only known when the script runs, which may "
                        "be outside the wiki" % (s, dest))
    if no_clobber:
        return None
    if _dest_unplaced(dest):
        return DEST_UNPLACED_MSG % (cmd, dest)
    resolved = resolve(dest)
    if resolved is None:
        return None
    # (v5.2) a generated file inside a build folder may be written over
    if os.path.isfile(resolved):
        if build_target(dest):
            return None
        return "%s would silently overwrite the existing file %s" % (cmd, dest)
    if os.path.isdir(resolved):
        for s in sources:
            if any(ch in s for ch in "*?[$"):
                continue
            cand = os.path.join(resolved, os.path.basename(s.rstrip("/")))
            if os.path.isfile(cand):
                if build_target(cand):
                    continue
                return ("%s would silently overwrite the existing file %s"
                        % (cmd, os.path.join(dest, os.path.basename(s))))
    return None


def rule_move_copy(b, rest):
    if b in ("mv", "cp"):
        return _clobber_checks(b, rest, True)
    if b == "ditto":
        # (v0.9.2) Out of the shredder list, where nothing it did could be
        # allowed, and given the rule its behaviour actually calls for. ditto
        # copies, so copying OUT of the vault — the usual reason anyone reaches
        # for it, making a backup — is ordinary work. Copying IN is refused
        # whatever the destination is, folder as well as file, because ditto
        # writes a whole tree over a destination and what that leaves behind is
        # not something the guard can read off the command line.
        operands = [t for t in rest if not t.startswith("-")]
        for t in reversed(rest):
            if t.startswith("-"):
                continue
            d = resolve(t)
            if d and STATE["vault"] and inside(d, STATE["vault"]):
                return "ditto writes a whole tree into the vault (%s)" % t
            # (v5.1) the known vaults whatever the cwd, and the guard's files
            if d and known_root_of(d):
                return "ditto writes a whole tree into the vault (%s)" % t
            if is_protected_or_ancestor(t) and (is_protected(t) or os.path.basename(
                    _fold(t).rstrip("/")) == ".claude"):
                return "ditto writes into %s" % protected_why(t)
            if d and os.path.isdir(d):
                for s in operands[:-1]:
                    hit = _lands_on_protected(s, d, True)
                    if hit:
                        return "ditto puts %s in place of %s" % (s, protected_why(hit))
            break
        return None
    if b == "install":
        return _clobber_checks(b, rest, False)
    if b == "ln":
        return _clobber_checks(b, rest, False)
    return None


def rule_tee(b, rest):
    if b != "tee":
        return None
    # (v5.1) an append onto the guard's own files is refused as well: one more
    # line in settings.json is JSON that no longer parses, and no guard
    for t in rest:
        if not t.startswith("-") and is_protected(t):
            return "tee writes to %s" % protected_why(t)
    if any(t in ("-a", "--append") or (t.startswith("-") and not t.startswith("--")
                                        and "a" in t[1:]) for t in rest):
        return None
    for t in rest:
        if not t.startswith("-") and is_self_path(t):
            return "tee without -a writes over the delete guard itself (%s)" % t
        if not t.startswith("-") and is_content_path(t):
            return "tee without -a overwrites the vault file %s" % t
        if not t.startswith("-") and _git_or_history_file(t):
            return "tee without -a empties %s, part of the wiki's history" % t
        if not t.startswith("-") and _dest_unplaced(t):
            return DEST_UNPLACED_MSG % ("tee", t)
    return None


def _git_base(d, base):
    """The folder `git -C d` works in, given the folder before it."""
    e = expand(d)
    if e is None:
        return None
    if not os.path.isabs(e):
        anchor = base or STATE["cwd"]
        if not anchor:
            return None
        e = os.path.join(anchor, e)
    return os.path.normpath(e)


# (v5.1) `git -c key=value` with a key whose value git runs as a command.
# (v5.4) The same keys set by `git config`, which keeps them: git then runs
# the program on later commands the guard never sees. Taken from git-config(1)
# and the pages it points to: every key whose value is a program, a shell
# snippet, or a file of further settings. Matched on the key in lower case
# (git compares section and key names without case).
GIT_CMD_CONFIG_RE = _Rx(
    r"^(?:core\.(?:sshcommand|pager|editor|fsmonitor|askpass|hookspath|gitproxy"
    r"|alternaterefscommand)"
    r"|sequence\.editor|diff\.external|interactive\.difffilter"
    r"|gpg\.program|gpg\.[^.]+\.program|gpg\.ssh\.defaultkeycommand"
    r"|credential\.helper|credential\..+\.helper|pager\..+|alias\..+"
    r"|diff\..+\.(?:textconv|command)|merge\..+\.driver"
    r"|filter\..+\.(?:clean|smudge|process)"
    r"|(?:difftool|mergetool|man|browser)\..+\.(?:cmd|path)"
    r"|uploadpack\.packobjectshook|remote\..+\.(?:uploadpack|receivepack)"
    r"|trailer\..+\.(?:command|cmd)|hook\..+\.command|submodule\..+\.update"
    r"|sendemail\.(?:.+\.)?(?:sendmailcmd|tocmd|cccmd|headercmd|smtpserver)"
    r"|include\.path|includeif\..+\.path|protocol\.allow|protocol\.ext\.allow)$")
GIT_CMD_ENV = ("GIT_SSH_COMMAND", "GIT_SSH", "GIT_EDITOR", "GIT_PAGER",
               "GIT_EXTERNAL_DIFF", "GIT_ASKPASS", "GIT_SEQUENCE_EDITOR")
# (v5.4) The sections those keys live in: renaming another section into one of
# them would bring its keys in unread.
GIT_CMD_SECTIONS = {
    "core", "sequence", "diff", "interactive", "gpg", "credential", "pager",
    "alias", "merge", "filter", "difftool", "mergetool", "man", "browser",
    "uploadpack", "remote", "trailer", "hook", "submodule", "sendemail",
    "include", "includeif", "protocol"}
# (v5.4) Values that run nothing worth stopping: a plain viewer or editor for
# the pager and editor keys, given with bare options only.
GIT_PLAIN_VIEWERS = {"cat", "less", "more", "most", "true", "false", "vi", "vim",
                     "nvim", "nano", "pico", "emacs", "code", "subl", "mate"}
GIT_BOOL_VALUES = {"true", "false", "yes", "no", "on", "off", "1", "0"}
_SHELL_META = set(";|&$`<>()\n\\'\"{}!")
_BARE_OPTION_RE = _Rx(r"^--?[A-Za-z0-9][A-Za-z0-9-]*$")


def _plain_words(val):
    """The words of a value with no shell syntax in it, or None."""
    if any(c in _SHELL_META for c in val):
        return None
    words = val.split()
    return words or None


def _git_value_harmless(key, val):
    """(v5.4) True for the few values of a program-running key that run
    nothing of anyone's choosing."""
    v = val.strip()
    lv = v.lower()
    if key == "core.fsmonitor" or key.startswith("pager."):
        if lv in GIT_BOOL_VALUES:
            return True  # the built-in daemon, or pager on and off
    if key.startswith("credential.") and key.endswith(".helper") or key == "credential.helper":
        return not v.startswith("!")  # a named helper, as osxkeychain
    if key.startswith("submodule.") and key.endswith(".update"):
        return not v.startswith("!")  # checkout, rebase, merge, none
    if key == "protocol.ext.allow":
        return lv == "never"
    if key == "protocol.allow":
        return lv != "always"
    if re.match(r"^sendemail\.(?:.+\.)?smtpserver$", key):
        return not v.startswith(("/", "~", "."))  # a host name, not a program
    if key in ("core.pager", "core.editor", "sequence.editor") or key.startswith("pager."):
        words = _plain_words(v)
        return bool(words and os.path.basename(words[0]) in GIT_PLAIN_VIEWERS
                    and all(_BARE_OPTION_RE.match(w) for w in words[1:]))
    if key == "core.sshcommand":
        # ssh with options (a key file, a port), but no option that runs a
        # command (ProxyCommand, LocalCommand, KnownHostsCommand, Match exec)
        # and no other config file (-F) that could hold one
        words = _plain_words(v)
        return bool(words and os.path.basename(words[0]) == "ssh"
                    and not any("command" in w.lower() or "match" in w.lower()
                                or w.startswith("-F") for w in words[1:]))
    return False


GIT_HISTORY_SECTIONS = {"gc", "receive", "transfer", "extensions"}
GIT_CORE_PLAIN = {
    "core.quotepath", "core.autocrlf", "core.safecrlf", "core.eol", "core.filemode",
    "core.whitespace", "core.abbrev", "core.commentchar", "core.commentstring",
    "core.untrackedcache", "core.preloadindex", "core.checkstat", "core.trustctime",
    "core.compression", "core.loosecompression", "core.bigfilethreshold",
    "core.deltabasecachelimit", "core.packedgitlimit", "core.packedgitwindowsize",
    "core.longpaths", "core.multipackindex", "core.fscache", "core.notesref",
    "core.warnambiguousrefs", "core.splitindex", "core.hookspath", "core.symlinks",
    "core.excludesfile", "core.attributesfile"}


def _git_config_set(key, val, depth, via="git -c"):
    """(v5.4) Reason to refuse setting `key` to `val`, by `git -c` (via "git
    -c"), `git config` (via "git config") or the environment, or None."""
    key = key.lower()
    if key == "core.hookspath":
        # (0.17.0) Refused whatever the value, scripts/hooks included: git's
        # hooks run from Moblee's own folder outside the wiki, and only
        # Moblee's own setup writes this setting, directly and never through
        # a command the assistant runs. An empty one-off value (git -c
        # core.hooksPath=) sets nothing and stays allowed.
        if via == "git -c" and not val:
            return None
        return ("%s core.hooksPath re-points git's hooks away from Moblee's commit gate; "
                "only Moblee's own setup sets it, never a command" % via)
    # (0.18.3 round 2b) the settings that decide where the repository and its
    # work tree are, what the index shows, and what gc, receive and transfer
    # keep: set by a command, each can lose or hide history or pages. The
    # display and line-ending settings, and the program-running ones (read
    # below), are not in this class.
    section = key.split(".", 1)[0]
    if ((section in GIT_HISTORY_SECTIONS)
            or (section == "core" and key not in GIT_CORE_PLAIN and not GIT_CMD_CONFIG_RE.match(key))):
        return ("%s sets %s, a setting that decides what the repository keeps or shows; on "
                "the wiki's repository that can lose or hide history or pages. If it is "
                "really needed, the owner sets it in their own Terminal" % (via, key))
    if key.startswith("alias."):
        # `!` makes the alias a shell command; anything else is a git command
        if val.startswith("!"):
            r = scan_command(val[1:], depth + 1)
        else:
            r = scan_command("git " + val, depth + 1)
        return ("git alias to a destructive command: %s" % r) if r else None
    if not GIT_CMD_CONFIG_RE.match(key):
        return None
    if not val.strip() or _git_value_harmless(key, val):
        return None
    shown = val if len(val) <= 60 else val[:57] + "..."
    return ("%s sets %s, a setting that makes git run a program (%s); git would "
            "run it on later commands without the guard seeing it" % (via, key, shown))


def _git_config_value(key, val, depth):
    """`git -c key=value`: refused as `git config` is (v5.4), and a value
    that is a command is still read as one."""
    r = _git_config_set(key, val, depth, "git -c")
    if r:
        return r
    if (not GIT_CMD_CONFIG_RE.match(key.lower()) or key.lower().startswith("alias.")
            or key.lower() == "core.hookspath"):
        return None
    r = scan_command(val, depth + 1)
    return ("git -c %s runs a command that %s" % (key.lower(), r)) if r else None


def _git_config_params(text):
    """(v5.4) The key=value pairs in GIT_CONFIG_PARAMETERS ('k'='v' 'k2'='v2')."""
    out = []
    for m in re.finditer(r"'((?:[^'\\]|\\.)*)'(?:='((?:[^'\\]|\\.)*)')?", text or ""):
        k, v = m.group(1), m.group(2)
        if v is None and "=" in k:
            k, _s, v = k.partition("=")
        out.append((k, v or ""))
    return out


GIT_CONFIG_OPT_ARG = {"-f", "--file", "--blob", "--type", "--default", "--comment",
                      "--value", "--url"}
GIT_CONFIG_READS = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l",
                    "--list", "--get-color", "--get-colorbool", "-e", "--edit"}
GIT_CONFIG_VERBS = {"set", "unset", "get", "list", "edit", "rename-section",
                    "remove-section"}


def _git_config(args, depth):
    """(v5.4) `git config ...`, the old option form and the newer verb form
    (git config set / unset / get / list ...). Reads, unsets and empty
    values pass; setting a key that runs a program is refused."""
    pos, flags, i = [], set(), 0
    while i < len(args):
        a = args[i]
        if a == "--":
            pos.extend(args[i + 1:])
            break
        if a.startswith("-") and len(a) > 1:
            la = a.lower()
            flags.add(la.split("=", 1)[0] if la.startswith("--") else la)
            i += 2 if la in GIT_CONFIG_OPT_ARG else 1
            continue
        pos.append(a)
        i += 1
    verb = pos[0].lower() if pos and pos[0].lower() in GIT_CONFIG_VERBS else None
    if verb:
        pos = pos[1:]
    names = [p.lower() for p in pos]
    if verb in ("get", "list", "edit") or flags & GIT_CONFIG_READS:
        return None
    if verb == "unset" or flags & {"--unset", "--unset-all"}:
        if names and names[0] == "core.hookspath":
            return "git config unsets core.hooksPath"
        return None
    if verb == "remove-section" or "--remove-section" in flags:
        if names and names[0] == "core":
            return "git config removes the core section, and core.hooksPath with it"
        return None
    if verb == "rename-section" or "--rename-section" in flags:
        if len(names) >= 2:
            old, new = names[0].split(".")[0], names[1].split(".")[0]
            if old == "core":
                return "git config renames the core section, and core.hooksPath with it"
            if new in GIT_CMD_SECTIONS and new != old:
                return ("git config renames %s into %s, where settings make git "
                        "run programs" % (pos[0], pos[1]))
        return None
    if len(pos) < 2:
        return None  # `git config key` reads the key
    return _git_config_set(pos[0], pos[1], depth, "git config")


# (0.18.3) The history copy: each wiki's git history kept outside the wiki in
# ~/Library/Application Support/Moblee/history/<name>-<id>/ (a bare copy.git
# beside state.json, log.txt and set-aside/). Its folders are protected as
# the hooks folder is (PROTECTED_DIRS_REL); here, git commands aimed at the
# copy that drop refs or prune what they held. Reading it (git -C <copy> log)
# and Moblee's own scripts/history-copy.py are left alone.
HISTORY_REL = ("Library", "Application Support", "Moblee", "history")
_HISTORY_SPELL_RE = _Rx(r"moblee/+history(?:/|$|[\s'\"])", re.I)
HISTORY_MSG = ("git %s %s the history copy (~/Library/Application Support/Moblee/history), "
               "which keeps the wiki's history should the wiki lose it; only Moblee's own "
               "scripts/history-copy.py changes it")


def _in_history(p):
    if not p:
        return False
    r = resolve(p)
    if r is None:
        return bool(_HISTORY_SPELL_RE.search(_fold(str(p))))
    for c in (r, _real(r)):
        f = _fold(os.path.normpath(c))
        for h in _homes():
            d = _fold(os.path.join(h, *HISTORY_REL))
            if f == d or f.startswith(d + "/"):
                return True
    return False


def rule_history_copy(b, rest, toks=()):
    if b != "git":
        return None
    i, n = 0, len(rest)
    in_copy = _in_history(STATE.get("cwd") or "")
    told_where = False
    cfg = []
    while i < n and rest[i].startswith("-"):
        t = rest[i]
        if t in ("-C", "--git-dir", "--work-tree") and i + 1 < n:
            hit = _in_history(rest[i + 1])
            in_copy = hit if not told_where else (in_copy or hit)
            told_where = True
            i += 2
            continue
        if t.startswith(("--git-dir=", "--work-tree=")):
            in_copy = in_copy or _in_history(t.split("=", 1)[1])
            i += 1
            continue
        if t == "-c" and i + 1 < n:
            cfg.append(rest[i + 1].lower())
            i += 2
            continue
        i += 1
    for t in toks:
        m = re.match(r"GIT_(?:DIR|WORK_TREE|COMMON_DIR)=(.*)", t)
        if m and _in_history(m.group(1)):
            in_copy = True
    if i >= n:
        return None
    sub, args = rest[i], rest[i + 1:]
    flags = [a for a in args if a.startswith("-")]
    plain = [a for a in args if not a.startswith("-")]
    if sub == "push":
        # pushing into the copy: its path is the remote
        if plain and _in_history(plain[0]):
            if (any(f in ("-f", "--force", "--mirror", "--delete", "-d", "--prune")
                    or f.startswith("--force-with-lease") or f.startswith("--force-if-includes")
                    for f in flags)
                    or any(x.startswith(("+", ":")) for x in plain[1:])):
                return HISTORY_MSG % ("push", "forces, deletes or mirrors refs into")
        return None
    if not in_copy:
        return None
    why = None
    if sub == "gc" and (any(f.startswith("--prune") or f == "--aggressive" for f in flags)
                        or any(c.startswith(("gc.", "core.")) for c in cfg)):
        why = "prunes"
    elif sub in ("prune", "filter-branch", "filter-repo", "replace"):
        why = "rewrites or prunes"
    elif sub == "update-ref" and any(f in ("-d", "--stdin") for f in flags):
        why = "drops refs from"
    elif sub == "reflog" and plain and plain[0] in ("expire", "delete"):
        why = "drops reflog entries from"
    elif sub == "branch" and any(f in ("-d", "-D", "--delete", "-f", "--force", "-m", "-M", "-c", "-C")
                                 for f in flags):
        why = "drops or moves branches in"
    elif sub == "tag" and any(f in ("-d", "--delete", "-f", "--force") for f in flags):
        why = "drops or moves tags in"
    elif sub == "symbolic-ref" and any(f in ("-d", "--delete") for f in flags):
        why = "drops refs from"
    elif sub == "remote" and plain and plain[0] in ("prune", "rm", "remove"):
        why = "drops refs from"
    elif sub == "fetch" and (any(f in ("-p", "--prune", "-P", "--prune-tags", "-f", "--force")
                                 for f in flags) or any(x.startswith("+") for x in plain[1:])):
        why = "prunes or forces refs into"
    elif sub in ("config",) and any(re.match(r"(?:gc|core)\.", x, re.I) for x in plain[:1]) and len(plain) > 1:
        why = "changes how git keeps or prunes"
    return (HISTORY_MSG % (sub, why)) if why else None


def rule_patch(b, rest):
    """(0.18.4) `patch < file`, `patch -i file`: read as `git apply file` is."""
    page = _patch_loses_pages([re.sub(r"^(?:-i|--input=)(?=.)", "", t) for t in rest] + (
        STATE.get("fed_files") or []), any(t in ("-R", "--reverse") for t in rest)) if b == "patch" else None
    return "patch deletes or empties %s" % page if page else None


def rule_git(b, rest, depth, assigns=None):
    """(v5.1) -C and --work-tree are followed, so a path is judged in the
    folder git will read it in; `git -c` values git runs are read."""
    if b != "git":
        return None
    i, n = 0, len(rest)
    base, base_bad, worktree = None, False, None
    while i < n and rest[i].startswith("-"):
        t = rest[i]
        if t == "-C" and i + 1 < n:
            nb = _git_base(rest[i + 1], base)
            if nb is None:
                base_bad = True
            else:
                base = nb
            i += 2
            continue
        if t == "--work-tree" and i + 1 < n:
            worktree = rest[i + 1]
            i += 2
            continue
        if t.startswith("--work-tree="):
            worktree = t.split("=", 1)[1]
            i += 1
            continue
        # (v5.2) --git-dir and core.worktree point git at another repository
        # from wherever the command starts, so the folder is not where the
        # command is judged; the build-folder freedoms never apply then
        if t == "--git-dir" and i + 1 < n:
            base_bad = True
            i += 2
            continue
        if t.startswith("--git-dir="):
            base_bad = True
            i += 1
            continue
        if t == "-c" and i + 1 < n:
            key, _sep, val = rest[i + 1].partition("=")
            if key.lower() in ("core.worktree", "core.gitdir"):
                base_bad = True
            if GIT_CMD_CONFIG_RE.match(key.lower()) and val:
                r = _git_config_value(key, val, depth)
                if r:
                    return r
            # (0.18.3 round 2b) core.*, gc.*, receive.*, transfer.* that lose
            # or hide history, set for one command
            sect = key.lower().split(".", 1)[0]
            if sect in GIT_HISTORY_SECTIONS or sect == "core":
                r = _git_config_set(key, val, depth, "git -c")
                if r:
                    return r
            i += 2
            continue
        # (v5.4) --config-env=key=VAR takes the value from the environment,
        # where the guard cannot read it: refused for a program-running key
        if t == "--config-env" or t.startswith("--config-env="):
            spec = t.split("=", 1)[1] if "=" in t else (rest[i + 1] if i + 1 < n else "")
            key = spec.partition("=")[0].lower()
            if GIT_CMD_CONFIG_RE.match(key) or key in ("core.worktree", "core.gitdir"):
                return ("git --config-env sets %s from the environment, where the "
                        "guard cannot read what git would run" % key)
            i += 1 if "=" in t else 2
            continue
        if t in GIT_GLOBAL_ARG or (t.startswith("-c") and len(t) == 2):
            i += 2
        else:
            i += 1
    for name in GIT_CMD_ENV:
        val = (assigns or {}).get(name)
        if val:
            r = scan_command(val, depth + 1)
            if r:
                return "%s runs a command that %s" % (name, r)
    # (v5.4) settings handed to git through the environment, read as `git -c`
    for name, key in sorted((assigns or {}).items()):
        m = re.match(r"^GIT_CONFIG_KEY_(\d+)$", name)
        if m and key:
            val = (assigns or {}).get("GIT_CONFIG_VALUE_" + m.group(1)) or ""
            r = _git_config_value(key, val, depth)
            if r:
                return "%s: %s" % (name, r)
    for key, val in _git_config_params((assigns or {}).get("GIT_CONFIG_PARAMETERS")):
        r = _git_config_value(key, val, depth)
        if r:
            return "GIT_CONFIG_PARAMETERS: %s" % r
    if worktree is None and assigns:
        worktree = assigns.get("GIT_WORK_TREE")
    if assigns and (assigns.get("GIT_DIR") or assigns.get("GIT_WORK_TREE")):
        base_bad = True  # (v5.2) the same, set in the environment
    if i >= n:
        return None
    saved = STATE["cwd"]
    try:
        if base is not None:
            STATE["cwd"] = base
        return _git_sub(rest, i, depth, base_bad, worktree)
    finally:
        STATE["cwd"] = saved


def _git_head_branch():
    """(v5.4) The branch checked out where the command runs, read from the
    repository's HEAD file, or None (detached, no repository, a remote Mac)."""
    p = STATE.get("cwd")
    if not p or STATE.get("remote"):
        return None
    p = os.path.abspath(p)
    while True:
        g = os.path.join(p, ".git")
        if os.path.isfile(g):
            with open(g, encoding="utf-8", errors="replace") as fh:
                line = fh.read(4096).strip()
            if line.startswith("gitdir:"):
                g = line.split(":", 1)[1].strip()
                if not os.path.isabs(g):
                    g = os.path.join(p, g)
        if os.path.isdir(g):
            try:
                with open(os.path.join(g, "HEAD"), encoding="utf-8", errors="replace") as fh:
                    head = fh.read(4096).strip()
            except OSError:
                return None
            if head.startswith("ref: refs/heads/"):
                return head[len("ref: refs/heads/"):]
            return None
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _moves_branch(reason, branch=None, current=False):
    """(v5.4) A step that puts a branch on another commit, which can drop
    commits from its history without a word; git history is the owner's undo
    path. Under Claude Code the owner is asked first (main() puts the
    question). ChatGPT's hooks cannot ask, so there it is refused when it
    moves main, master or the current branch, and passes otherwise.
    branch: the branch moved; "" for a ref that is not a branch (a tag);
    None when it cannot be told (refused under ChatGPT)."""
    if not STATE.get("codex"):
        if reason not in STATE["ask"]:
            STATE["ask"].append(reason)
        return None
    if branch == "":
        return None
    hit = current or branch is None
    if not hit:
        name = branch[len("refs/heads/"):] if branch.startswith("refs/heads/") else branch
        hit = name in ("main", "master") or name == _safe(_git_head_branch)
    if hit:
        return ("%s; ChatGPT cannot ask the owner first, so this is refused on "
                "main, master or the current branch" % reason)
    return None


def _reset_target(args):
    """(v5.4) The commit a `git reset` without --hard moves the current branch
    to, or None when it moves nothing: no commit named (unstaging), paths
    given, --patch, or HEAD itself."""
    pos, after, dd = [], [], False
    for a in args:
        if dd:
            after.append(a)
            continue
        if a == "--":
            dd = True
            continue
        if a.startswith("-") and len(a) > 1:
            la = a.lower()
            if la in ("-p", "--patch") or la.startswith("--pathspec-from-file"):
                return None
            continue
        pos.append(a)
    if after or len(pos) != 1:
        return None
    c = pos[0]
    if c in ("HEAD", "@"):
        return None
    if not dd and c.lower().endswith(".md"):
        return None  # a page, gone from disk: `git reset wiki/Old.md` unstages it
    if not dd:
        p = resolve(c)
        if p and os.path.lexists(p):
            return None  # a file: `git reset wiki/A.md` unstages it
    return c


def _branch_force_target(args, sub):
    """(v5.4) The branch that `git branch -f / -M / -C` or `git switch -C`
    puts on another commit, or None when there is none."""
    names, force, mover, i = [], False, None, 0
    while i < len(args):
        a = args[i]
        if a == "--":
            names.extend(args[i + 1:])
            break
        if sub == "branch":
            if a in ("-f", "--force"):
                force = True
            elif a in ("-M", "-C"):
                mover = a
            elif a.startswith("-") and not a.startswith("--") and len(a) > 2 and "f" in a[1:]:
                force = True
            if not a.startswith("-"):
                names.append(a)
            i += 1
            continue
        if a in ("-C", "--force-create"):
            return args[i + 1] if i + 1 < len(args) else None
        if a.startswith("--force-create="):
            return a.split("=", 1)[1]
        i += 1
    if sub != "branch":
        return None
    if force and names:
        return names[0]
    if mover and len(names) >= 2:
        return names[1]  # -M old new: new is written over if it exists
    return None


# (0.18.3 round 2b) Git plumbing that writes refs, the index or the
# repository's settings past the porcelain's safety: on the wiki's repository
# (or the history copy) each can lose or hide history or pages without a
# word. Ordinary git (status, log, diff, add, commit, push without force,
# pull, fetch, branch and tag create, switch, show, blame) is untouched.
GIT_PLUMB_MSG = ("git %s %s; on the wiki's repository that can lose or hide history or "
                 "pages. If it is really needed, the owner runs it in their own Terminal")


def _git_on_wiki(base_bad):
    """True when the git command works on the wiki's repository, the history
    copy, or a repository the guard cannot place (--git-dir, GIT_DIR)."""
    if base_bad:
        return True
    cwd = STATE.get("cwd")
    if not cwd:
        return True
    if _in_history(cwd):
        return True
    if in_build_repo():
        return False
    vault = STATE.get("vault")
    # (0.18.3 round 5) a real wiki only: find_vault falls back to any git
    # root, and an ordinary repository's plumbing is its owner's business
    if vault and vault != NO_VAULT and in_root(cwd, vault) and _is_real_wiki(vault):
        return True
    return known_root_of(cwd) is not None


_HUNK_RE = _Rx(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _patch_loses_pages(files, reverse):
    """(0.18.3 round 2b) The page a patch (or mailbox) deletes or empties, read
    from the patch files named; None when it does neither, or when a file
    cannot be read (an ordinary patch stays allowed)."""
    for f in files:
        r = resolve(f)
        if not r or not os.path.isfile(r):
            continue
        try:
            with open(r, "rb") as fh:
                text = fh.read(MAX_FILE_BYTES).decode("utf-8", "replace")
        except OSError:
            continue
        cur, gone = None, False
        for line in text.split("\n"):
            if line.startswith("diff --git "):
                parts = line.split()
                cur = parts[-1][2:] if len(parts) >= 4 else None
                gone = False
                continue
            if line.startswith(("--- ", "+++ ")):
                p = line[4:].split("\t")[0].strip()
                if p != "/dev/null":
                    cur = p[2:] if p[:2] in ("a/", "b/") else p
                    continue
                if (line.startswith("+++ ") and not reverse) or (line.startswith("--- ") and reverse):
                    gone = True
            elif line.startswith("deleted file mode") and not reverse:
                gone = True
            elif line.startswith("new file mode") and reverse:
                gone = True
            m = _HUNK_RE.match(line)
            if m:
                new_start, new_len = (m.group(1), m.group(2)) if reverse else (m.group(3), m.group(4))
                if new_start == "0" and new_len == "0":
                    gone = True
            if gone and cur:
                vault = STATE.get("vault")
                cands = [cur]
                if vault and vault != NO_VAULT:
                    cands.append(os.path.join(vault, cur))
                if any(_page_target(c) for c in cands):
                    return cur
    return None


def _git_plumbing(sub, args, low):
    pos = [a for a in args if not a.startswith("-")]
    if sub == "symbolic-ref":
        if any(a in ("-d", "--delete") for a in low) or len(pos) >= 2:
            return GIT_PLUMB_MSG % (sub, "points a ref somewhere else, which hides what it held")
    if sub == "update-ref" and not any(a in ("-h", "--help") for a in low):
        return GIT_PLUMB_MSG % (sub, "writes a ref directly, past every check git makes")
    if sub == "replace" and args and low[0] not in ("-l", "--list"):
        return GIT_PLUMB_MSG % (sub, "makes git show one commit in place of another")
    if sub == "read-tree" and not any(a in ("-n", "--dry-run") for a in low):
        return GIT_PLUMB_MSG % (sub, "replaces the index, and the next commit with it")
    if sub == "update-index" and any(
            a.startswith(("--force-remove", "--remove", "--index-info", "--cacheinfo",
                          "--assume-unchanged", "--skip-worktree", "--info-only"))
            for a in low):
        return GIT_PLUMB_MSG % (sub, "drops or hides entries in the index")
    if sub == "worktree" and low and low[0] == "add":
        k, wpos = 1, []
        while k < len(args):
            a = args[k]
            if a in ("-b", "-B", "--reason"):
                k += 2
                continue
            if not a.startswith("-"):
                wpos.append(a)
            k += 1
        if wpos and (_page_target(wpos[0]) or _in_history(wpos[0])):
            return GIT_PLUMB_MSG % ("worktree add", "puts a checkout onto %s" % wpos[0])
    if sub == "notes" and pos and (pos[0] in ("remove", "prune") or (
            pos[0] in ("add", "copy") and any(a in ("-f", "--force") for a in low))):
        return GIT_PLUMB_MSG % ("notes " + pos[0], "drops or overwrites notes")
    if sub == "submodule" and pos and pos[0] == "deinit":
        return GIT_PLUMB_MSG % ("submodule deinit", "empties a submodule's folder")
    if sub in ("apply", "am"):
        files, k = list(STATE.get("fed_files") or ()), 0
        while k < len(args):
            a = args[k]
            if a in ("-p", "-C", "--directory", "--exclude", "--include", "--whitespace"):
                k += 2
                continue
            if not a.startswith("-"):
                files.append(a)
            k += 1
        page = _patch_loses_pages(files, any(a in ("-r", "--reverse") for a in low))
        if page:
            return GIT_PLUMB_MSG % (sub, "deletes or empties %s" % page)
    return None


def _git_sub(rest, i, depth, base_bad=False, worktree=None):
    sub = rest[i].lower()
    args = rest[i + 1:]
    low = [a.lower() for a in args]
    if _git_on_wiki(base_bad):
        r = _git_plumbing(sub, args, low)
        if r:
            return r
    if sub == "rm":
        return "git rm removes tracked files"
    # (v0.9.2) Three of these have forms that destroy nothing, and refusing
    # them taught their user that the guard is wrong about git — which is how a
    # guard stops being read. `git clean -n` lists and removes nothing;
    # `git rebase --abort` and `--quit` end a rebase and put the branch back;
    # `git restore --staged` unstages and leaves the working tree alone. The
    # destructive forms of all three are refused exactly as before.
    if sub == "clean" and any(a == "--dry-run" or (a.startswith("-") and not a.startswith("--")
                                                   and "n" in a[1:]) for a in low):
        return None
    if sub == "rebase" and any(a in ("--abort", "--quit") for a in low):
        return None
    # -S/-W, not -s/-w: in git restore, -s is --source and takes a tree, so the
    # case matters and `low` cannot be used for this one.
    if sub == "restore" and ("--staged" in low or "-S" in args) \
            and "--worktree" not in low and "-W" not in args:
        return None
    # (v5.2) in a build folder's own repository, restoring a file, stashing
    # and checking out paths are ordinary work; history rewrites stay refused
    if sub == "restore" and worktree is None and not base_bad and in_build_repo():
        return None
    if sub in ("clean", "rebase", "filter-branch", "filter-repo", "prune", "restore"):
        return "git %s rewrites or discards work" % sub
    if sub == "reset":
        for a in low:
            if a.startswith("--") and (
                    ("--hard".startswith(a) and len(a) >= 3)
                    or ("--merge".startswith(a) and len(a) >= 4)
                    or ("--keep".startswith(a) and len(a) >= 3)):
                return "git reset %s discards work" % a
        # (v5.4) --soft and --mixed keep the files but move the branch back
        target = _reset_target(args)
        if target:
            r = _moves_branch("git reset %s moves the current branch to %s, and "
                              "commits after it drop out of its history" % (
                                  " ".join(args), target), current=True)
            if r:
                return r
    if sub == "push":
        for a in low:
            if a in ("-f", "-d", "--delete") or a.startswith("--force"):
                return "git force-push / remote delete"
            if a.startswith("-") and not a.startswith("--") and "f" in a[1:]:
                return "git force-push / remote delete"
            if a.startswith("+") or a.startswith(":"):
                return "git push with a forcing or deleting refspec"
    if sub == "stash":
        if "drop" in low or "clear" in low:
            return "git stash %s discards stashed work" % ("drop" if "drop" in low else "clear")
        if worktree is None and not base_bad and in_build_repo():
            return None
        if not args or low[0] not in ("list", "show"):
            return "git stash hides uncommitted work"
    if sub in ("branch", "tag"):
        for a in low:
            if a in ("--delete", "-d") or (a.startswith("-") and not a.startswith("--")
                                           and ("d" in a[1:] or "D" in a[1:])):
                return "git %s delete" % sub
        for a in args:
            if a.startswith("-") and not a.startswith("--") and "D" in a[1:]:
                return "git %s delete" % sub
    # (git checkout -B was already refused with the other forced checkouts)
    if sub in ("branch", "switch"):
        target = _branch_force_target(args, sub)
        if target:
            r = _moves_branch("git %s %s puts the branch %s on another commit, and "
                              "commits only it held drop out of its history" % (
                                  sub, " ".join(args), target), branch=target)
            if r:
                return r
    if sub == "commit" and "--amend" in low:
        return "git commit --amend rewrites history"
    if sub == "reflog" and low and low[0] in ("expire", "delete"):
        return "git reflog %s destroys the undo path" % low[0]
    if sub == "gc" and any(a.startswith("--prune") for a in low):
        return "git gc --prune destroys the undo path"
    if sub == "worktree" and low and low[0] in ("remove", "prune"):
        return "git worktree %s" % low[0]
    if sub == "switch" and any(a in ("--discard-changes", "-f", "--force") for a in low):
        return "git switch discards changes"
    if sub == "read-tree" and "--reset" in low:
        return "git read-tree --reset discards work"
    if sub == "checkout-index" and any(a in ("-f", "--force") or
                                       (a.startswith("-") and not a.startswith("--")
                                        and "f" in a[1:]) for a in low):
        return "git checkout-index -f overwrites files"
    if sub == "update-ref" and any(a in ("-d", "--delete") for a in low):
        return "git update-ref -d deletes a ref"
    if sub == "update-ref":
        # (v5.4) any other update-ref points a ref at a commit it names
        if "--stdin" in low:
            r = _moves_branch("git update-ref --stdin moves refs the guard cannot see")
            return r
        refs, k = [], 0
        while k < len(args):
            if args[k] == "-m":
                k += 2
                continue
            if not args[k].startswith("-"):
                refs.append(args[k])
            k += 1
        if refs:
            ref = refs[0]
            branch = (None if ref == "HEAD" else ref if ref.startswith("refs/heads/")
                      else "")
            return _moves_branch("git update-ref %s points %s at another commit, which "
                                 "can drop commits from its history" % (
                                     " ".join(args), ref), branch=branch,
                                 current=(ref == "HEAD"))
    if sub == "config":
        # (v5.4) one reader for every form; a `!` alias was read as a git
        # command here, so `git config alias.x "!rm -rf wiki"` passed
        return _git_config(args, depth)
    if sub == "mv":
        return _clobber_checks("git mv", args, True, dest_flag_t=False)
    if sub == "checkout":
        return _git_checkout(args, base_bad, worktree)
    return None


def _exists_here(r):
    """os.path.exists, except on a remote Mac, where it cannot be known and
    a path is taken to be there."""
    return True if STATE.get("remote") else os.path.exists(r)


def _path_like_remote(a):
    return (a in (".", "./") or a.startswith(("/", "./", "../", "~"))
            or "." in os.path.basename(a.rstrip("/")))


def _git_checkout(args, base_bad=False, worktree=None):
    nonflag, paths, i = [], None, 0
    while i < len(args):
        a = args[i]
        if a == "--":
            paths = args[i + 1:]
            break
        if a.startswith("-"):
            if a in ("-f", "--force", "-B", "--orphan", "--ours", "--theirs", "--patch", "-p"):
                return "git checkout %s discards or rewrites work" % a
            if not a.startswith("--") and ("f" in a[1:] or "B" in a[1:]):
                return "git checkout %s discards or rewrites work" % a
            # (v5.1) the paths are in a file (or on stdin) the guard cannot read
            if a == "--pathspec-from-file" or a.startswith("--pathspec-from-file="):
                return ("git checkout --pathspec-from-file takes its paths from a file "
                        "the guard cannot read, and overwrites them")
            if a in ("-b", "--conflict", "--recurse-submodules"):
                i += 2
                continue
            i += 1
            continue
        nonflag.append(a)
        i += 1
    # (v5.1) Pathspec magic (`:/`, `:(top)wiki`, `:!x`) reaches files anywhere
    # in the repository, whatever the folder; a ref name cannot begin with ':'.
    for a in nonflag + (paths or []):
        if a.startswith(":"):
            return ("git checkout %s uses pathspec magic, which reaches files that "
                    "exist anywhere in the repository" % a)
    # (v5.2) a build folder's own repository: checking out a file is ordinary
    if worktree is None and not base_bad and in_build_repo():
        return None
    if paths == [] and STATE.get("fed"):
        return "git checkout -- overwrites the files another program hands it"
    if paths is None:
        if not nonflag:
            return None
        if len(nonflag) == 1:
            a = nonflag[0]
            r = resolve(a)
            if any(ch in a for ch in "*?["):
                paths = [a]  # a glob; a branch name cannot hold one
            elif a in (".", "./") or (r is not None and os.path.exists(r)):
                paths = [a]
            elif STATE.get("remote") and _path_like_remote(a):
                paths = [a]
            elif r is None and ("/" in a or a.endswith(".md")):
                paths = [a]
            else:
                return None
        else:
            paths = nonflag[1:]
    if not paths:
        return None
    for p in paths:
        if any(ch in p for ch in "*?["):
            return ("git checkout %s: git matches that pattern itself, against files "
                    "that exist" % p)
    if base_bad:
        return "git checkout of paths in a folder the guard cannot place (-C)"
    if not STATE["cwd"]:
        return "git checkout of paths overwrites working-tree files"
    wt = None
    if worktree:
        wt = resolve(worktree)
        if wt is None:
            return "git checkout of paths in a work tree the guard cannot place"
    for p in paths:
        r = resolve(p)
        if r is None or _exists_here(r):
            return ("git checkout of %s overwrites a file that exists in the working tree"
                    % p)
        if wt is not None:
            e = expand(p)
            rw = os.path.normpath(e if e and os.path.isabs(e)
                                  else os.path.join(wt, e)) if e is not None else None
            if rw is None or _exists_here(rw):
                return ("git checkout of %s overwrites a file that exists in the work "
                        "tree" % p)
    return None  # pure restore of files that do not currently exist


# apply_patch run as a shell command (ChatGPT's agent puts it on the PATH).
PATCH_HEADS = {"apply_patch", "applypatch"}
CHDIR_HEADS = {"cd", "pushd", "popd", "chdir"}
PATCH_SHELL_WHY = (
    "runs apply_patch through the shell in a form the guard cannot read "
    "(%s); use the file-editing tool itself, or pass the whole patch as one "
    "quoted heredoc, apply_patch <<'EOF' ... EOF, with no cd before it")


def changes_folder(lines, assigns):
    """True if any step of the command changes the working folder."""
    for line in lines:
        for seg in line.segs:
            if not seg.toks:
                continue
            try:
                b = peel(seg.toks, assigns)[0]
            except Exception:
                b = norm_head(seg.toks[0])
            if b in CHDIR_HEADS:
                return True
            if any(t in ("-C", "--chdir") or t.startswith("--chdir=")
                   for t in seg.toks) and any(norm_head(t) == "env" for t in seg.toks):
                return True  # env -C <folder> <command>
    return False


def _apply_patch_shell(rest, seg):
    line = seg.line
    ops = [op for op, _ in seg.redirs]
    if rest:
        why = "the patch is passed as an argument"
    elif seg.piped_in:
        why = "the patch is piped in"
    elif any(op in ("<", "<<<", "<&", "<>") for op in ops):
        why = "the patch is read from a file or a string"
    elif ops.count("<<") != 1 or line is None or len(line.bodies) != 1:
        why = "the patch is not in one heredoc of its own"
    elif "<<-" in line.text:
        why = "a <<- heredoc strips tabs, so the patch is not what it looks like"
    elif STATE.get("chdir"):
        why = "the command changes folder first, so the paths cannot be placed"
    else:
        body = line.bodies[0]
        if not heredoc_quoted(line.text) and ("$" in body or "`" in body):
            why = ("the heredoc is unquoted and the patch holds $ or a "
                   "backtick, which the shell would rewrite")
        else:
            return scan_patch_guarded(body)
    return PATCH_SHELL_WHY % why


def rule_apply_patch(b, rest, seg):
    if b not in PATCH_HEADS:
        return None
    try:
        return _apply_patch_shell(rest, seg)
    except Exception:
        # A bug here must not freeze the assistant, but a visible delete or
        # move line is still refused.
        text = seg.line.text + "\n" + "\n".join(seg.line.bodies) if seg.line else ""
        if loose_patch_line(text):
            return PATCH_SHELL_WHY % "it holds a delete or move line and could not be read"
        return None


def rule_direct_script(b, head, rest, depth):
    """(v0.9.2) A script run as itself, rather than handed to an interpreter.

    `bash scripts/x.sh` was scanned and `./scripts/x.sh` was not, though the
    shebang makes them the same work. Only a path is considered — a bare word is
    a command on PATH and has its own rules — and only a file that reads as a
    script: an extension the guard knows, or a shebang. That keeps the scanner
    away from binaries, whose bytes would otherwise be read as text.
    """
    if "/" not in head:
        return None
    p = resolve(head)
    if not p or not os.path.isfile(p):
        return None
    if os.path.splitext(p)[1].lower() not in EXT_LANG:
        try:
            with open(p, "rb") as fh:
                if fh.read(2) != b"#!":
                    return None
        except OSError:
            return None
    return scan_file(head, "", depth, rest)


# (0.18.4) zsh's own modules and functions that delete, move, write over or run
# things with no program of that name anywhere in the command.
ZSH_RISKY_MODULE_RE = _Rx(
    r"(?:^|/)zsh/(?:files|mapfile|zpty)(?:\.so|\.bundle)?$|/(?:files|mapfile|zpty)\.(?:so|bundle)$",
    re.I)
ZSH_PATTERN_MOVERS = {"zmv", "zcp", "zln"}
ZPTY_READS = {"-L", "-d", "-r", "-t"}
_MAPFILE_WRITE_RE = _Rx(
    r"(?<![\w$-])mapfile\[[^\]\n]*\]\s*\+?=(?!=)"        # mapfile[page]=…
    r"|\$\{[^}\n]*mapfile\[[^\]\n]*\]\s*:{0,2}=(?!=)"     # ${mapfile[page]::=…}
    r"|(?<![\w$-])mapfile\s*\+?=(?!=)"                    # mapfile=( … )
    r"|(?<![\w$-])unset\b[^;&|\n]*(?<![\w$-])mapfile(?![\w-])"
    r"|(?<![\w${-])['\"]?mapfile\[(?!\])")                # a name handed to read, print -v …
_FPATH_SET_RE = _Rx(r"(?<![\w$])(?:fpath|FPATH)(?:\[[^\]\n]*\])?\s*\+?=")
_AUTOLOAD_RE = _Rx(r"(?<![\w-])(?:autoload|functions\s+-[A-Za-z]*u|"
                          r"typeset\s+-[A-Za-z]*f[A-Za-z]*u|typeset\s+-[A-Za-z]*u[A-Za-z]*f)\b")
_MODULE_PATH_SET_RE = _Rx(r"(?<![\w$])(?:module_path|MODULE_PATH)(?:\[[^\]\n]*\])?\s*\+?=")


_ZSH_IF_RE = _Rx(r"\b(?:if|while|until)\s+(\[\[[^\n;{}]*?\]\])\s*\{")
_ZSH_MOVE_RE = _Rx(r"(?:^|(?<=[\s;&|{(]))(?:mv|cp|chmod|chflags|tee|gzip|sed)\s[^\n;&]*")
_ZSH_QUAL_RE = _Rx(r"(?<=[*?\w\]/])\([-./@=*%#^,a-zA-Z0-9\[\]]*\)(?=[\s;)}]|$)")
_ZSH_ALT_RE = _Rx(r"\(([^()\s|'\"]+(?:\|[^()\s|'\"]+)+)\)")


def _zsh_plain(command):
    """(0.18.4) The command with three shapes only zsh reads put as any shell
    writes them: `mv wiki/*(.) d`, `mv (wiki|raw) d` and `if [[ … ]] { … }`.
    None when it has none of them."""
    if "(" not in command and "]]" not in command:
        return None
    new = _ZSH_IF_RE.sub(r"\1; {", command)
    view = blank_single_quotes(new)

    def plain(m):
        s = new[m.start():m.end()]
        if "$(" in s or "`" in s or s != view[m.start():m.end()] or '"' in s:
            return s
        return _ZSH_ALT_RE.sub(lambda a: "{" + a.group(1).replace("|", ",") + "}", _ZSH_QUAL_RE.sub("", s))
    new = _ZSH_MOVE_RE.sub(plain, new)
    return new if new != command else None


def zsh_text_check(command):
    """What zsh does to a whole command, read from its text."""
    if "mapfile" in command:
        # a read is ${mapfile[page]} and nothing else; bash's mapfile -t is
        # its own builtin and passes
        if _MAPFILE_WRITE_RE.search(re.sub(r"\$\{mapfile\[[^\]\n]*\]\}", "", command)):
            return ("this writes or unsets a zsh mapfile entry, which writes over or deletes "
                    "the file it names; write files with your file-writing tool")
    if _FPATH_SET_RE.search(command) and _AUTOLOAD_RE.search(command):
        return ("this changes fpath and autoloads a function, so the function file it runs "
                "is one the guard does not read; run the file with zsh instead")
    if _MODULE_PATH_SET_RE.search(command) and "zmodload" in command:
        return "this changes module_path and loads a zsh module the guard cannot read"
    return None


def _zargs_commands(rest):
    """The commands zargs runs: for each `--`, the words after it with the
    inputs before it appended (or put in place of the -I/-i string)."""
    repl, i, n = None, 0, len(rest)
    while i < n and rest[i].startswith("-") and rest[i] != "--":
        t = rest[i]
        if t in ("-I", "-i", "-e", "-E", "-n", "-s", "-l", "-L", "-P") and i + 1 < n:
            if t == "-I":
                repl = rest[i + 1]
            i += 2
            continue
        if t.startswith(("-I", "--replace=")) and len(t) > 2:
            repl = t[2:] if t.startswith("-I") else t.split("=", 1)[1]
        elif t in ("-i", "--replace"):
            repl = "{}"
        i += 1
    words, out = rest[i:], []
    for k, w in enumerate(words):
        if w != "--":
            continue
        inputs = [x for x in words[:k] if x != "--"]
        cmd = list(words[k + 1:])
        if not cmd:
            continue
        if repl and any(repl in c for c in cmd):
            cmd2 = []
            for c in cmd:
                if c == repl:
                    cmd2.extend(inputs)
                else:
                    cmd2.append(c.replace(repl, inputs[0]) if inputs and repl in c else c)
            out.append(cmd2)
        else:
            out.append(cmd + inputs)
    return out


def _emulate_code(rest):
    """The code after emulate's -c, or None; '' when -c has no word after it."""
    i, n = 0, len(rest)
    while i < n:
        t = rest[i]
        if t in ("-o", "+o") and i + 1 < n:
            i += 2
            continue
        if t.startswith("-") and not t.startswith("--") and "c" in t[1:]:
            tail = t[t.index("c", 1) + 1:]
            if tail:
                return tail
            return rest[i + 1] if i + 1 < n else ""
        i += 1
    return None


def rule_zsh_builtins(b, rest, seg, depth):
    if b == "zmodload":
        if _in_vault_context():
            for t in rest:
                if t.startswith(("-", "+")):
                    continue
                if ZSH_RISKY_MODULE_RE.search(t) or re.search(r"[*?\[]", t):
                    return ("zmodload %s gives zsh commands that delete, write over or run "
                            "what the guard cannot see (zf_rm, mapfile, zpty); not in the "
                            "wiki" % t)
        return None
    if b == "zpty":
        first = next((t for t in rest if t.startswith("-")), None)
        if not rest or (first in ZPTY_READS and rest[0] == first):
            return None   # lists, reads or closes the ptys
        return ("zpty runs a command, or types into one, in a pseudo-terminal the guard "
                "cannot follow; run the command itself")
    if b in ZSH_PATTERN_MOVERS:
        i, dry = 0, False
        while i < len(rest) and rest[i].startswith("-") and rest[i] != "--":
            t = rest[i]
            if len(t) == 2 and t[1] in "opP":
                i += 2
                continue
            if "n" in t[1:] and not re.search(r"[opP]", t[1:]):
                dry = True
            i += 1
        if dry:
            return None   # -n prints what it would do and does nothing
        if _in_vault_context():
            return ("%s moves, copies or links files by a pattern the guard cannot list; in "
                    "the wiki use mv or cp with the files named" % b)
        for t in rest:
            e = expand(t) or t
            if known_root_of(resolve(_source_base(e)) or "") or _glob_vault_roots(e):
                return ("%s moves, copies or links files by a pattern that reaches the wiki "
                        "(%s)" % (b, t))
        return None
    if b == "autoload":
        for t in rest:
            if not t.startswith(("-", "+")) and "/" in t:
                return ("autoload %s loads a function from a file the guard does not read; "
                        "run the file with zsh instead" % t)
        return None
    if b == "emulate":
        code = _emulate_code(rest)
        if code is None:
            return None
        if not code:
            return "emulate -c with no code after it"
        r = scan_command(code, depth + 1)
        return ("emulate -c code: %s" % r) if r else None
    if b == "zargs":
        if rest.count("--") > 40:
            return "zargs is given more lists than the guard reads; run the command itself"
        for cmd in _zargs_commands(rest):
            r = scan_segment_tokens(cmd, depth + 1)
            if r:
                return "zargs runs: %s" % r
        return None
    return None


OWNER_ACT_FLAGS = ("--yes", "--test-alert", "--only")
OWNER_ACT_SCRIPTS = ("moblee-setup.py", "add-made-skill.py", "existing-wiki.py", "job-switch.py")
# (0.18.0 attack round 2) Code that takes a wiki on or switches a job on,
# inside a -c or -e body.
_CODE_WIKI_RE = _Rx(r"existing-wiki\.py")
_CODE_ADOPT_RE = _Rx(r"""['"\s](adopt|note-finished)(?![\w-])""")
_CODE_SWITCH_RE = _Rx(r"job-switch\.py")
_CODE_ON_RE = _Rx(r"""['"\s]--on(?![\w-])""")
# `open` aimed at a terminal: apps by their whole name, any case, with or
# without .app (or a whole part of their bundle identifier), so Warpinator is
# not taken for Warp; files macOS runs in Terminal when opened; scripts an app
# may run; URLs Terminal itself answers.
TERMINAL_APP_NAMES = ("terminal", "iterm", "iterm2", "ghostty", "warp", "alacritty", "kitty", "wezterm",
                      "hyper", "tabby", "rio", "xterm")
OWNER_OPEN_EXTS = (".command", ".tool", ".terminal", ".term")
OPEN_SCRIPT_EXTS = (".sh", ".bash", ".zsh", ".ksh", ".csh", ".tcsh", ".fish", ".py", ".pyw", ".pl", ".rb",
                    ".js", ".php", ".lua", ".tcl")
TERMINAL_URL_SCHEMES = ("ssh", "telnet", "x-man-page", "rlogin", "sftp", "tn3270")
OPEN_VALUE_OPTS = "absuio"       # open's short options that take a value
OPEN_APP_PLACES = ("HOME", "USER", "LOGNAME", "PWD")   # an app's path may start with these
# Code that takes the mark away, inside a -c or -e body: the name whole and
# acted on, not merely mentioned ("'CLAUDECODE' in os.environ" is a look).
_CODE_UNSET_RE = _Rx(
    r"""\.pop\(\s*['"]CLAUDECODE['"]"""
    r"""|\bdel\s+os\.environ\s*\[\s*['"]CLAUDECODE['"]"""
    r"""|unsetenv\(\s*['"]CLAUDECODE['"]"""
    r"""|\[\s*['"]CLAUDECODE['"]\s*\]\s*=\s*(?:''|"")"""
    r"""|\bdelete\s+process\.env(?:\.CLAUDECODE\b|\[\s*['"]CLAUDECODE['"])""")
_CODE_SETUP_RE = _Rx(r"moblee-setup\.py")
_CODE_FLAG_RE = _Rx(r"""['"\s](--(?:yes|test-alert|only))(?![\w-])""")
ENV_ARG_OPTS = {"-u", "--unset", "-C", "--chdir", "-S", "--split-string", "-P"}


def _command_front(words):
    """What stands in front of the program at a command position: the
    assignments (env's included), the names env is told to unset, and
    whether env clears everything."""
    assigns, unset, cleared = {}, set(), False
    i = 0
    while i < len(words):
        w = words[i]
        if ASSIGN_RE.match(w):
            k, v = w.split("=", 1)
            assigns[k] = v
        elif norm_head(w) == "env":
            pass
        elif w in ("-i", "-", "--ignore-environment"):
            cleared = True
        elif w in ("-u", "--unset") and i + 1 < len(words):
            unset.add(words[i + 1])
            i += 1
        elif w.startswith("-u") and len(w) > 2:
            unset.add(w[2:])
        elif w.startswith("--unset="):
            unset.add(w[len("--unset="):])
        elif w in ENV_ARG_OPTS and i + 1 < len(words):
            i += 1
        else:
            break
        i += 1
    return assigns, unset, cleared


def _pretend_home(value):
    """A HOME given in front of a command that is plainly not this account's
    own: the practice form the checklist itself allows."""
    if not value or "$" in value or "`" in value:
        return False
    # (0.18.0 attack round 3) Asked of the disk (device and inode), never of
    # the spelling: /System/Volumes/Data/Users/<name>, another letter case or
    # a link is this account's own home. One that cannot be looked at is
    # taken as the real home.
    try:
        given, own = os.stat(os.path.expanduser(value)), os.stat(LOCAL_HOME)
    except (OSError, ValueError, TypeError):
        return False
    return not os.path.samestat(given, own)


def _flag_is(tok, flag):
    """`tok` names `flag`, whole or by a prefix argparse would take for it."""
    t = tok.split("=", 1)[0]
    return t.startswith("--") and len(t) > 2 and flag.startswith(t)


def _with_known(word, known):
    """`word` with the variables this command itself sets put in."""
    if not known or "$" not in word:
        return word
    return VAR_REF_RE.sub(lambda m: known.get(m.group(1) or m.group(2), m.group(0)), word)


def _terminal_name(value):
    n = os.path.basename(str(value).rstrip("/")).lower()
    if n.endswith(".app"):
        n = n[:-4]
    return n.strip() in TERMINAL_APP_NAMES


def _terminal_bundle_id(value):
    """A bundle identifier with a terminal's name as one whole part of it
    (com.apple.Terminal, com.googlecode.iterm2, dev.warp.Warp-Stable)."""
    return any(p in TERMINAL_APP_NAMES for p in re.split(r"[.\-_\s]+", str(value).lower()))


def _app_is_terminal(value):
    """`open -a` names a terminal app: by its name, or, for an app named by
    its path, by what its own Info.plist says it is (a renamed copy of
    Terminal is still Terminal)."""
    if _terminal_name(value):
        return True
    if "/" not in value and not value.lower().endswith(".app"):
        return False
    p = resolve(value)
    if not p or not os.path.isdir(p):
        return False
    if _terminal_name(_guard_realpath(p)):
        return True
    try:
        import plistlib
        with open(os.path.join(p, "Contents", "Info.plist"), "rb") as fh:
            info = plistlib.load(fh)
    except Exception:
        return True                     # an app that cannot be read is not taken as harmless
    if not isinstance(info, dict):
        return True
    return (_terminal_bundle_id(info.get("CFBundleIdentifier", "")) or _terminal_name(info.get("CFBundleName", ""))
            or _terminal_name(info.get("CFBundleExecutable", "")))


def _opens_to_run(target):
    """`open target` would run it (in Terminal, or the app it is handed to)
    rather than show it: a .command or .tool file, a script, a program, a
    file that cannot be read, or one that is not there yet with no kind."""
    t = target.rstrip("/")
    ext = os.path.splitext(t.lower())[1]
    if ext in OWNER_OPEN_EXTS or ext in OPEN_SCRIPT_EXTS:
        return True
    p = resolve(t)
    if p is None:
        return True
    if os.path.isdir(p):
        return False
    if os.path.isfile(p):
        if os.access(p, os.X_OK):
            return True
        try:
            with open(p, "rb") as fh:
                return fh.read(2) == b"#!"
        except OSError:
            return True
    return not ext


_PAGE_END_RE = _Rx(r"\.(?:html?|pdf|png|jpe?g|gif|svg|webp|heic|md|txt|csv|mp[34]|m4a|mov|wav|ics)$", re.I)


def _shows_a_page(t):
    """(0.18.4) A word a script file opens, part of it not in the file: a web
    address by how it begins, or a page or a picture by how it ends. What a
    variable is called says nothing about what it holds."""
    if "`" in t:
        return False
    if re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", t):
        return bool(re.match(r"https?://", t, re.I))
    return bool(_PAGE_END_RE.search(t))


_OPEN_GROUP_RE = _Rx(
    r"(?:^|[;&|\s])open(?=\s)[^;&\n]*?"
    r"(?:[^\s(=$<>'\"]\([^()\n]*\)"          # joined after a word:  run.(a|b), *(.)
    r"|\s\([^()\n]*\|[^()\n]*\)"            # a group of choices:   (a|b)
    r"|\s\([^()\n]*\)[^\s;&|)])")           # joined before a word: (x.comman)d


def _open_for_owner(words, rest, known):
    """(0.18.0 attack round 2) `open` aimed at the Terminal app (or another
    terminal), or at a file macOS runs there, starts a run outside this guard
    that looks, from inside, like one the owner started. Running things there
    is the owner's own act. Opening a page, a folder, a PDF, a URL or another
    app stays ordinary work."""
    say = ("open %s runs it in a Terminal window outside this guard, which is the owner's own act: "
           "they do it themselves, in the Terminal app or with the Moblee app's button; give them the "
           "command instead")
    fed = any(norm_head(w) in ("xargs", "parallel") for w in words)
    apps, ids, targets, flags, said = [], [], [], set(), {}
    i = 0
    while i < len(rest):
        t = _with_known(rest[i], known)
        if t == "--args":
            break
        if t.startswith("--"):
            k, eq, v = t.partition("=")
            takes = k in ("--arch", "--url", "--stdin", "--stdout", "--stderr", "--env", "--application")
            if takes and not eq:
                v = _with_known(rest[i + 1], known) if i + 1 < len(rest) else ""
                i += 1
            if k == "--application":
                apps.append(v)
            elif k == "--url":
                targets.append(v)
            elif k in ("--reveal", "--header"):
                flags.add("R")
            i += 1
            continue
        if t.startswith("-") and len(t) > 1:
            for j, ch in enumerate(t[1:], 1):
                if ch in OPEN_VALUE_OPTS:
                    v = t[j + 1:]
                    if not v:
                        v = _with_known(rest[i + 1], known) if i + 1 < len(rest) else ""
                        i += 1
                    if ch == "a":
                        apps.append(v)
                    elif ch == "b":
                        ids.append(v)
                    elif ch == "u":
                        targets.append(v)
                    break
                flags.add("R" if ch == "h" else ch)
            i += 1
            continue
        said[t] = rest[i]
        targets.append(t)
        i += 1
    # (0.18.4) In a script FILE an address or a page worked out as the script
    # runs (`open "$url"`, subprocess.run(["open", str(page)])) is ordinary:
    # how a tool shows its result. A value the file says is judged as if it had
    # been typed; one it says in part passes only where that part shows it to be
    # an address or a page, and the file names nothing Terminal runs.
    # No page can be lost by it: `open` shows a file and changes none.
    made = bool(STATE.get("in_file") or STATE.get("code_file")) and not fed and not _file_launches()

    def app_named(v):
        """The app `v` comes to, or None when the file does not say. Only the
        account's own folders are taken from the environment: any other name
        there (TERM_PROGRAM is the terminal itself) can hold any app."""
        if "$" not in v and "`" not in v:
            return v
        v = _known_once(v, known) if made and "`" not in v else None
        if v is None or any((m.group(1) or m.group(2)) not in OPEN_APP_PLACES for m in VAR_REF_RE.finditer(v)):
            return None
        return expand(v)
    for a in apps:
        named = app_named(a)
        if not named or _app_is_terminal(named):
            return say % ("-a " + (a or "(an app named elsewhere)"))
    for b_id in ids:
        named = app_named(b_id)
        if not named or _terminal_bundle_id(named):
            return say % ("-b " + (b_id or "(an app named elsewhere)"))
    if fed and (apps or ids or not targets):
        return say % "fed by xargs"
    if "R" in flags:
        return None                      # shown in the Finder, or a header looked up: nothing is opened
    as_text = bool(flags & {"e", "t", "f"}) and not apps and not ids
    for t in targets:
        if made and "$" in t:
            word = said.get(t, t)   # as the file writes it
            placed = _in_own_folder(word, True) or expand(_known_once(word, known))
            if placed is None:
                shown = _known_once(word, known)
                # a page's name must be in quotes: unquoted, a value with a
                # space in it is more than one file
                if _shows_a_page(shown) and (STATE.get("code_file") or re.match(r"https?:", shown, re.I)
                                             or '"%s"' % word in STATE["file"]["text"]):
                    continue
                return say % t
            t = placed
        if "`" in t or "$(" in t:
            return say % t
        m = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*):", t)
        if m:
            scheme = m.group(1).lower()
            if scheme in TERMINAL_URL_SCHEMES:
                return say % t
            if scheme != "file":
                continue
            from urllib.parse import unquote
            t = unquote(re.sub(r"^file:(//[^/]*)?", "", t, flags=re.I)) or "/"
        if as_text:
            continue
        # (0.18.1 attack review) Shapes the shell widens and Python's glob does
        # not: `{a,b}` and `{1..3}`, zsh's `**` (every level down), `[^x]` (not
        # x), `[[:alpha:]]` and zsh's `(a|b)`. The guard would see fewer files
        # than the shell opens, or none, so these are refused rather than
        # half-read. Braces with no comma or `..` are a plain name to the
        # shell ("notes {draft}.txt"), and parentheses with no `|` likewise
        # ("Report (1).pdf"): both stay ordinary.
        # An unquoted `(a|b)` reaches here cut at its `|`, which the guard
        # reads as a pipe: a target with a `(` and no `)` is that.
        if (re.search(r"\{[^{}]*(,|\.\.)[^{}]*\}", t) or "**" in t or "[^" in t
                or "[[:" in t or "|" in t or t.count("(") != t.count(")")):
            return ("open %s uses a pattern the shell reads differently from this guard; "
                    "name the files, or open the folder itself" % t)
        if any(c in t for c in "*?["):
            import glob as _glob
            pattern = expand(t, known)
            if pattern is None:
                return say % t
            if not os.path.isabs(pattern) and STATE["cwd"]:
                pattern = os.path.join(STATE["cwd"], pattern)
            if os.path.splitext(t.lower())[1] in OWNER_OPEN_EXTS + OPEN_SCRIPT_EXTS:
                return say % t
            # (0.18.1) The matches are looked at one by one as they are found,
            # and no more than OPEN_GLOB_CAP of them. Past the cap the answer is
            # a refusal, never "nothing found": until now only the first 500
            # were looked at, and the rest went through unread.
            import itertools as _it
            seen = 0
            for x in _it.islice(_glob.iglob(pattern), OPEN_GLOB_CAP + 1):
                seen += 1
                if seen > OPEN_GLOB_CAP:
                    return ("open %s names more than %d files, more than the guard looks at in one go; "
                            "open fewer at a time, or the folder itself" % (t, OPEN_GLOB_CAP))
                if _opens_to_run(x):
                    return say % t
            continue
        if expand(t, known) is None or _opens_to_run(expand(t, known)):
            return say % t
    return None


def rule_owners_act(toks, b, rest, known=None, head=None, seg=None):
    """(stage 3, security read M2) Adding something is the owner's press, and
    the checklist turns away a run Claude started by one mark, CLAUDECODE.
    So the assistant may not run the checklist with the flags that act for
    the owner (--yes, --test-alert, or --only, which installs; --check
    --only, which only looks, is let through), and may not unset or blank
    that mark. Reading the checklist (--list, --parts, --check, --tick, which
    asks the owner at a keyboard) is untouched, and so is any command that
    only names the script or the mark (a search, a message, a log title):
    only a run of the script, or a real unsetting at a command position,
    counts. The practice form the checklist allows (MOBLEE_PRACTICE=1 with a
    pretend HOME in front of it) is let through.

    (0.18.0 attack round 2) The same holds for `existing-wiki.py adopt` and
    `note-finished`, for `job-switch.py --on`, and for `open` aimed at the
    Terminal app (or another terminal) or at a file macOS runs there. This
    rule, not the scripts' own check of who started them, is what enforces
    the owner's acts: a run the real Terminal was asked to start looks, from
    inside, exactly like one the owner started (scripts/owner-start.py).
    (0.18.0 attack round 3) The other ordinary routes into Terminal are
    refused as well: osascript (-e, a script file, JavaScript) naming Terminal
    or a file Terminal runs, `shortcuts run`, automator, Swift asking the
    system to open something, and Terminal's own program run directly
    (_terminal_route).

    This is a net for an assistant's mistakes, not a wall against one set on
    getting round it: an assistant that can run commands can run an
    installer without Moblee's script, and no rule about the script touches
    that (docs/09-safety.md says so)."""
    words = [unicodedata.normalize("NFKC", str(t)) for t in toks]
    rest = [unicodedata.normalize("NFKC", str(t)) for t in (rest or [])]
    assigns, unset, cleared = _command_front(words)
    mark = ("this unsets or blanks CLAUDECODE, the mark by which Moblee's scripts tell a run "
            "Claude started from the owner's own; that mark is not the assistant's to remove")
    # The mark, where a word acts on it.
    if "CLAUDECODE" in unset:
        return mark
    if "CLAUDECODE" in assigns and assigns["CLAUDECODE"].strip(" '\"") == "":
        return mark
    if b == "unset" and "CLAUDECODE" in rest:
        return mark
    if b == "export" and ("CLAUDECODE" in rest and "-n" in rest
                          or any(t.startswith("CLAUDECODE=") and t[len("CLAUDECODE="):].strip(" '\"") == ""
                                 for t in rest)):
        return mark
    # The program being run, and its arguments, or the code it is handed.
    pythons = b in PYTHONS or b.startswith("python")
    script, args, body = None, [], None
    if pythons:
        i = 0
        while i < len(rest):
            t = rest[i]
            if t == "-c":
                body = rest[i + 1] if i + 1 < len(rest) else ""
                break
            if t in ("-m", "-W", "-X", "-Q"):
                i += 2
                continue
            if t.startswith("-"):
                i += 1
                continue
            script, args = t, rest[i + 1:]
            break
    elif b in OWNER_ACT_SCRIPTS:
        script, args = b, rest
    elif b in ("node", "nodejs", "perl", "ruby") and "-e" in rest:
        j = rest.index("-e")
        body = rest[j + 1] if j + 1 < len(rest) else ""
    if body is not None and _CODE_UNSET_RE.search(body):
        return mark
    run_name = os.path.basename(_with_known(script, known)).lower() if script else ""
    if cleared and run_name in OWNER_ACT_SCRIPTS:
        return ("`env -i` clears CLAUDECODE, the mark by which Moblee's scripts tell a run Claude "
                "started from the owner's own; run the script without it")
    practice = assigns.get("MOBLEE_PRACTICE") == "1" and _pretend_home(assigns.get("HOME"))
    acting = []
    low = [_with_known(a, known).lower() for a in args]
    if run_name == "moblee-setup.py":
        acting = [f for f in OWNER_ACT_FLAGS if any(_flag_is(a, f) for a in low)]
        if acting == ["--only"] and any(_flag_is(a, "--check") for a in low):
            acting = []
    elif body is not None and _CODE_SETUP_RE.search(body):
        acting = [m.group(1) for m in _CODE_FLAG_RE.finditer(body)]
        if acting and all(a == "--only" for a in acting) and "--check" in body:
            acting = []
    if acting and not practice:
        return ("the Moblee checklist with %s adds or sends something for the owner, and that is the "
                "owner's own press: they do it themselves, with the Moblee app's button or in the Terminal "
                "app; give them the command instead (read-only: --check, --list, --parts)" % acting[0])
    # (0.18.0 attack round 2) Taking a wiki on, finishing that, and switching
    # a job on are the owner's acts as well.
    # Words handed on by xargs or parallel cannot be read here.
    fed = any(norm_head(w) in ("xargs", "parallel") for w in words)
    adopting = None
    if run_name == "existing-wiki.py":
        pos = [a for a in low if not a.startswith("-")]
        first = pos[0] if pos else ""
        if (fed and not first) or "$" in first or "`" in first or (first and first not in ("find", "check") and (
                "adopt".startswith(first) or "note-finished".startswith(first))):
            adopting = "existing-wiki.py %s" % (first or "adopt")
    elif body is not None and _CODE_WIKI_RE.search(body):
        m = _CODE_ADOPT_RE.search(body)
        if m:
            adopting = "existing-wiki.py %s" % m.group(1)
    if adopting and not practice:
        return ("%s takes a wiki on for this Mac, and that is the owner's own act: they do it themselves, "
                "with the Moblee app's button or in the Terminal app; give them the command instead "
                "(read-only: find, check)" % adopting)
    switching = False
    if run_name == "job-switch.py":
        looks = any(_flag_is(a, f) for a in low for f in ("--status", "--off", "--repin-old", "--dry-run"))
        switching = not looks and (fed or any(_flag_is(a, "--on") for a in low)
                                   or any("$" in a or "`" in a for a in low))
    elif body is not None and _CODE_SWITCH_RE.search(body) and _CODE_ON_RE.search(body) and "--dry-run" not in body:
        switching = True
    if switching and not practice:
        return ("job-switch.py --on switches a job on for the owner, and that is the owner's own act: they "
                "do it themselves, with the Moblee app's button or in the Terminal app; give them the "
                "command instead (read-only: --status, --dry-run)")
    if b == "open":
        # (0.18.1 second attack round) zsh reads a bracket group joined to a
        # word, `run.(command|txt)` or `*(.)`, as part of the pattern; the
        # guard's reader splits it at the bracket and the `|`, so it is
        # looked for in the line as written.
        # (0.18.1 third attack round) Read with quoted text and comments set
        # aside, so "file(1).pdf", a quoted link with brackets and an echo's
        # words are names, not patterns; a quoted part joined to a group,
        # "dir/"(a|b), still leaves the group in sight.
        # (0.18.3 round 4) read once for the line, not once for every open on it
        line = seg.line if seg is not None else None
        held = STATE.get("_open_group")
        if held is not None and held[0] is line and line is not None:
            grouped = held[1]
        else:
            raw = line.text if line is not None else ""
            raw = re.sub(r"(^|\s)#.*", r"\1", re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", "Q", raw))
            grouped = bool(_OPEN_GROUP_RE.search(raw))
            STATE["_open_group"] = (line, grouped)
        if grouped:
            return ("open with a pattern group, like name.(a|b), is read differently by the shell and by "
                    "this guard; name the files, or open the folder itself")
        return _open_for_owner(words, rest, known)
    return _terminal_route(b, head, rest, seg, known)


# (0.18.0 attack round 3) The other ordinary routes into the real Terminal:
# AppleScript or JavaScript for Automation telling Terminal to run something
# (or opening a file Terminal runs), Shortcuts and Automator, Swift asking the
# system to open something, and Terminal's own program run directly.
_TERMINAL_CODE_RE = _Rx(
    r"\bterminal\b|com\.apple\.terminal|\bdo\s+script\b|\bdoscript\b|\.(?:command|tool|terminal)\b"
    # (0.18.0 final check) the other terminal apps a script can tell to run a
    # command, by their names and the verbs that make them run one
    r"|\biterm2?\b|com\.googlecode\.iterm2|\bghostty\b|\bwezterm\b|\balacritty\b|\bwrite\s+text\b", re.I)
_SWIFT_TERMINAL_RE = _Rx(r"\bnsworkspace\b|\bterminal\b", re.I)


def _script_text(path_raw, known):
    """What a script file says, for a look at what it names: '' when there
    is no such file (nothing runs), None when the guard cannot tell which
    file it is or cannot read it."""
    p = resolve(path_raw, known)
    if p is None:
        return None
    if os.path.isdir(p):
        p = os.path.join(p, "Contents", "Resources", "Scripts", "main.scpt")   # a .scptd bundle
    if not os.path.lexists(p):
        return ""
    try:
        with open(p, "rb") as fh:
            data = fh.read(4 * 1024 * 1024)
    except OSError:
        return None
    # A compiled script keeps its strings as plain or UTF-16 text.
    return "\n".join((data.decode("latin-1"), data.decode("utf-16-be", "ignore"),
                      data.decode("utf-16-le", "ignore")))


def _stdin_text(seg):
    """The code a program reading stdin is handed in the command itself."""
    out = []
    line = getattr(seg, "line", None) if seg is not None else None
    if line is not None:
        out.extend(line.bodies or [])
        if seg.piped_in:
            out.append(_pipeline_of(seg)[1])
    for op, target in (getattr(seg, "redirs", None) or []):
        if op == "<<<":
            out.append(target)
    return out


# (0.18.4) The ways a shell script says "the folder I am in".
_SELF_0 = r"\"?(?:\$0|\$\{0\}|\$\{?BASH_SOURCE(?:\[0\])?\}?|\$\{BASH_SOURCE\[0\]:-\$0\})\"?"
_SELF_DIR = (r"(?:\$\(\s*cd\s+(?:-P\s+|--\s+)*\"?\$\(\s*dirname\s+(?:--\s+)?" + _SELF_0
             + r"\s*\)(/[\w./-]*)?\"?\s*(?:&?>\s*/dev/null\s*(?:2>&1\s*)?)?&&\s*pwd(?:\s+-P)?\s*\)"
             + r"|\$\(\s*dirname\s+(?:--\s+)?" + _SELF_0 + r"\s*\)|\$\{0:(?:[aA]:)?h\})")
_SELF_ASSIGN_RE = _Rx(r"^[ \t]*(?:(?:export|readonly|local|typeset)\s+)?([A-Za-z_]\w*)=\"?" + _SELF_DIR
                             + r"\"?[ \t]*(?:$|[;#])", re.M)
_SELF_START_RE = _Rx(_SELF_DIR)


def _takes_in(f):
    """True when a shell file reads another file, or a line made as it runs,
    into itself: either could set a name again."""
    if "takes_in" not in f:
        f["takes_in"] = bool(re.search(r"(?m)(?:^|[;&|({]|\bthen|\bdo|\belse)[ \t]*(?:source|\.|eval)[ \t]", f["text"]))
    return f["takes_in"]


def _set_once(name):
    """True when one plain NAME=value is all that sets a name in the shell file
    being read: no second one, no loop, no read and the like."""
    f = STATE.get("file")
    if f is None or f["lang"] not in ("shell", "unknown"):
        return False
    asked = f.setdefault("once", {})
    if name in asked:
        return asked[name]
    n = re.escape(name)
    asked[name] = len(re.findall(
        r"(?<![\w$])%s(?:\[[^\]\n]*\])?\+?=|\b(?:for|select|foreach)\s+%s\b"
        r"|\b(?:read|mapfile|readarray|getopts|unset|vared|printf\s+-v|print\s+-v)\b[^\n;|&]{0,300}(?<![\w$])%s\b"
        % (n, n, n), f["text"])) == 1
    return asked[name]


def _known_once(word, known):
    """word with the names this file sets once, and nowhere else, put in."""
    f = STATE.get("file")
    if f is None or _takes_in(f):
        return word
    for _ in range(4):
        new = VAR_REF_RE.sub(lambda m: (known or {}).get(m.group(1) or m.group(2), m.group(0))
                             if _set_once(m.group(1) or m.group(2)) else m.group(0), word)
        if new == word:
            break
        word = new
    return word


def _in_own_folder(word, sure=False):
    """A word a script file writes as its own folder and a name
    ("$HERE/icon.js", "$(dirname "$0")/icon.js") as the path it comes to, or
    None. A name set more than once in the file is not followed. sure: for
    letting something pass, not only for reading one file more."""
    f = STATE.get("file")
    if f is None or f["lang"] not in ("shell", "unknown") or sure and _takes_in(f):
        return None
    here = os.path.dirname(f["path"])
    if "here" not in f:
        f["here"] = {}
        for m in _SELF_ASSIGN_RE.finditer(f["text"]):
            n = m.group(1)
            if _set_once(n):
                f["here"][n] = os.path.normpath(here + (m.group(2) or ""))
    m = VAR_REF_RE.match(word)
    if m and (m.group(1) or m.group(2)) in f["here"]:
        out = f["here"][m.group(1) or m.group(2)] + word[m.end():]
    else:
        m = _SELF_START_RE.match(word)
        if not m:
            return None
        out = here + (m.group(1) or "") + word[m.end():]
    return None if re.search(r"[$`*?\[]", out) else os.path.normpath(out)


def _file_remakes(script, known):
    """(0.18.4) The script file being read runs an AppleScript that is not
    there yet, or that another of its lines names and so may write: what is on
    the disk now is not what will run."""
    f = STATE.get("file")
    if f is None:
        return False
    p = resolve(script, known)
    if p is None or not os.path.lexists(p):
        return True
    name = os.path.basename(p)
    return any(name in line and not re.search(r"\bosa(?:script|compile)\b", line)
               for line in f["text"].split("\n"))


def _terminal_route(b, head, rest, seg, known):
    say = ("%s starts a run outside this guard (in the Terminal app, or a shortcut or workflow that runs "
           "commands), which is the owner's own act: the owner does this themselves, in the Terminal app or "
           "with the Moblee app's button; give them the command instead")
    rest = [_with_known(t, known) for t in rest]
    h = str(head or "")
    if "/contents/macos/" in h.lower():
        app = h[:h.lower().index("/contents/macos/")]
        real = _real(resolve(h, known) or h)
        if _terminal_name(app) or _terminal_name(b) or _terminal_name(real) or (
                "/contents/macos/" in real.lower()
                and _terminal_name(real[:real.lower().index("/contents/macos/")])):
            return say % ("Running %s's own program" % os.path.basename(h))
    if b == "osascript":
        bodies, script, i = [], None, 0
        while i < len(rest):
            t = rest[i]
            if t == "-e" and i + 1 < len(rest):
                bodies.append(rest[i + 1])
                i += 2
                continue
            if t.startswith("-e") and len(t) > 2:
                bodies.append(t[2:])
            elif t in ("-l", "-s") and i + 1 < len(rest):
                i += 1
            elif t == "-":
                script = "-"
                break
            elif not t.startswith("-"):
                script = t
                break
            i += 1
        if script and script != "-":
            text = _script_text(script, known)
            if text is None or _file_remakes(script, known):
                return say % ("osascript %s (a script the guard cannot read)" % script)
            bodies.append(text)
        elif not bodies:
            bodies.extend(_stdin_text(seg))
        if any(_TERMINAL_CODE_RE.search(x or "") for x in bodies):
            return say % "osascript aimed at Terminal, or at a file Terminal runs,"
        return None
    if b == "shortcuts":
        pos = [t for t in rest if not t.startswith("-")]
        if pos and pos[0].lower() == "run":
            return say % "shortcuts run"
        return None
    if b == "automator":
        if any(t not in ("-h", "--help") for t in rest) or not rest:
            return say % "automator"
        return None
    if b == "swift":
        bodies, i = [], 0
        while i < len(rest):
            t = rest[i]
            if t == "-e" and i + 1 < len(rest):
                bodies.append(rest[i + 1])
                i += 2
                continue
            if t == "-":
                bodies.extend(_stdin_text(seg))
            elif not t.startswith("-") and (t.lower().endswith(".swift") or os.path.isfile(resolve(t, known) or "")):
                text = _script_text(t, known)
                if text is None:
                    return say % ("swift %s (a file the guard cannot read)" % t)
                bodies.append(text)
                break
            elif not t.startswith("-"):
                break                    # a subcommand: swift build, swift test, swift package
            i += 1
        if any(_SWIFT_TERMINAL_RE.search(x or "") for x in bodies):
            return say % "swift asking the system to open something, or naming Terminal,"
        return None
    return None


def rule_text_writers(b, rest):
    """(v0.9.2) Three tools that write a file while looking like readers.

    `sort -o page`, `uniq input page` and awk's own `print > "page"` each empty
    or replace what is there, and every one of these heads was allow-listed, so
    a page could be cleared by a command with no delete word anywhere in it.
    """
    if b == "sort":
        i = 0
        while i < len(rest):
            tok = rest[i]
            if tok in ("-o", "--output") and i + 1 < len(rest):
                if is_content_path(rest[i + 1]) or is_protected(rest[i + 1]):
                    return "sort -o writes over %s" % rest[i + 1]
                i += 2
                continue
            if tok.startswith("--output="):
                target = tok.split("=", 1)[1]
                if is_content_path(target) or is_protected(target):
                    return "sort -o writes over %s" % target
            i += 1
        return None
    if b == "uniq":
        positional = [x for x in rest if not x.startswith("-")]
        # uniq [input [output]] — the second file is written, not read
        if len(positional) >= 2 and (is_content_path(positional[1])
                                     or is_protected(positional[1])):
            return "uniq writes its output over %s" % positional[1]
        return None
    return None


# (0.18.3 round 2b) Permissions and flags that lock the owner out of the wiki
# or hide it: chmod taking the owner's read or write (or entry, on a folder),
# chflags setting immutable, append-only or hidden flags, and xattr writing
# attributes, recursively, on a folder, or on .git. A page made read-only on
# its own, and chmod +x on a script, stay allowed.
_CHFLAGS_BAD = {"uchg", "uchange", "uimmutable", "schg", "schange", "simmutable",
                "uappnd", "uappend", "sappnd", "sappend", "hidden", "sunlnk", "sunlink",
                "uunlnk", "uunlink", "restricted", "opaque"}


def _chmod_takes(mode, folder):
    m = mode.strip()
    if m[:2] in ("+a", "=a") or m.startswith(("+a#", "=a#", "+ai", "-a")):
        return "deny" in m.lower()
    if re.fullmatch(r"[0-7]{1,4}", m):
        owner = int(m.zfill(4)[1])
        need = 7 if folder else 6
        return owner & need != need
    for clause in m.split(","):
        cm = re.match(r"^([ugoa]*)((?:[-+=][rwxXstugo]*)+)$", clause)
        if not cm:
            return True   # a mode the guard cannot read
        who = cm.group(1)
        if who and "u" not in who and "a" not in who:
            continue
        for op, perms in re.findall(r"([-+=])([rwxXstugo]*)", cm.group(2)):
            took = set("rw") | (set("xX") if folder else set())
            if op == "-" and set(perms) & took:
                return True
            if op == "=" and not ({"r", "w"} <= set(perms)):
                return True
    return False


def _perm_targets_wiki(targets, recursive):
    """The first target in the wiki (or a known one) the change reaches as a
    folder, recursively or in .git; '?' for a target the guard cannot place
    when the command runs in the wiki."""
    vault = STATE.get("vault")
    for t in targets:
        if _unknown_path(t):
            if _in_vault_context():
                return t
            continue
        r = resolve(t)
        if not r:
            continue
        in_wiki = (vault and vault != NO_VAULT and in_root(r, vault)) or known_root_of(r)
        if not in_wiki:
            continue
        f = _fold(os.path.normpath(r))
        if recursive or os.path.isdir(r) or "/.git/" in f + "/" :
            return t
    return None


def rule_perms(b, rest):
    b = b[1:] if b in ("gchmod",) else b
    if b == "chmod":
        k, recursive = 0, False
        while k < len(rest) and re.fullmatch(r"-[RfvhHLPcE]+", rest[k]):
            recursive = recursive or "R" in rest[k]
            k += 1
        if k >= len(rest):
            return None
        mode, targets = rest[k], rest[k + 1:]
        hit = _perm_targets_wiki(targets, recursive)
        if hit:
            r = resolve(hit)
            folder = recursive or (r is not None and os.path.isdir(r)) or _unknown_path(hit)
            if _chmod_takes(mode, folder):
                return ("chmod %s takes access to %s away from the owner; on the wiki that "
                        "locks its pages or its history out" % (mode, hit))
        return None
    if b == "chflags":
        k, recursive = 0, False
        while k < len(rest) and re.fullmatch(r"-[RfhvxHLP]+", rest[k]):
            recursive = recursive or "R" in rest[k]
            k += 1
        if k >= len(rest):
            return None
        flags = set(f.strip().lower() for f in rest[k].split(","))
        if flags & _CHFLAGS_BAD:
            hit = _perm_targets_wiki(rest[k + 1:], recursive)
            if hit:
                return ("chflags %s locks or hides %s; on the wiki that locks its pages or its "
                        "history out" % (rest[k], hit))
        return None
    if b == "xattr":
        k, recursive, write = 0, False, False
        files = []
        while k < len(rest):
            t = rest[k]
            if t == "-w" or (t.startswith("-") and not t.startswith("--") and "w" in t[1:]):
                write = True
                recursive = recursive or "r" in t[1:]
                k += 3
                continue
            if t.startswith("-") and len(t) > 1:
                recursive = recursive or "r" in t[1:]
                k += 1
                continue
            files.append(t)
            k += 1
        if write:
            hit = _perm_targets_wiki(files, recursive)
            if hit:
                return ("xattr -w writes attributes onto %s, which can lock or hide it; on the "
                        "wiki that locks its pages or its history out" % hit)
    return None


# (0.18.3 round 2b) GNU sed runs the pattern space as a shell command with the
# `e` flag of s///, and the command it names with the `e` command; neither can
# be read before it runs. (macOS sed has neither, but gsed is often on PATH.)
def _sed_runs_shell(script):
    s, i, n = script, 0, len(script)
    while i < n:
        while i < n and s[i] in " \t\n;{}!":
            i += 1
        # an address: a line number, $, /re/ or \cREc, a range and a step
        for _ in range(2):
            if i < n and s[i].isdigit():
                while i < n and (s[i].isdigit() or s[i] == "~"):
                    i += 1
            elif i < n and s[i] == "$":
                i += 1
            elif i < n and (s[i] == "/" or (s[i] == "\\" and i + 1 < n)):
                d = s[i] if s[i] == "/" else s[i + 1]
                i += 1 if s[i] == "/" else 2
                while i < n and s[i] != d:
                    i += 2 if s[i] == "\\" else 1
                i += 1
                while i < n and s[i] in "IM":
                    i += 1
            if i < n and s[i] == ",":
                i += 1
                continue
            break
        while i < n and s[i] in " \t!":
            i += 1
        if i >= n:
            return False
        c = s[i]
        if c == "e":
            return True
        if c in "btT:":
            while i < n and s[i] not in ";\n":
                i += 1
            continue
        if c in "aicrRwW#":
            while i < n and s[i] != "\n":
                i += 1
            continue
        if c in "sy" and i + 1 < n:
            d = s[i + 1]
            i += 2
            for _part in range(2):
                while i < n and s[i] != d:
                    i += 2 if s[i] == "\\" else 1
                i += 1
            if c == "s":
                fl = ""
                while i < n and s[i] not in ";\n}":
                    if s[i] in "wW":
                        break
                    fl += s[i]
                    i += 1
                if "e" in fl:
                    return True
                if i < n and s[i] in "wW":
                    while i < n and s[i] != "\n":
                        i += 1
            continue
        i += 1
    return False


def rule_sed_exec(b, rest):
    if b not in ("sed", "gsed"):
        return None
    scripts, k, explicit = [], 0, False
    while k < len(rest):
        t = rest[k]
        if t in ("-e", "--expression") and k + 1 < len(rest):
            scripts.append(rest[k + 1])
            explicit = True
            k += 2
            continue
        if t.startswith("--expression="):
            scripts.append(t.split("=", 1)[1])
            explicit = True
        elif t in ("-f", "--file") and k + 1 < len(rest):
            r = resolve(rest[k + 1])
            try:
                with open(r) as fh:
                    scripts.append(fh.read(MAX_FILE_BYTES))
            except (OSError, TypeError):
                return "sed -f reads a script the guard cannot read"
            explicit = True
            k += 2
            continue
        elif t == "-i" and k + 1 < len(rest) and (rest[k + 1] == "" or rest[k + 1].startswith(".")):
            k += 2   # BSD sed -i with its suffix
            continue
        elif (t.startswith("-") and not t.startswith(("--", "-i")) and len(t) > 1
              and "e" in t[1:]):
            # -ne 'script', -Ee 'script'
            if k + 1 < len(rest):
                scripts.append(rest[k + 1])
                explicit = True
                k += 2
                continue
        elif not t.startswith("-") and not explicit:
            scripts.append(t)
            explicit = True
        k += 1
    for sc in scripts:
        if _sed_runs_shell(sc):
            return ("sed's e runs text as a shell command (GNU sed), which the guard cannot "
                    "read before it runs")
    return None


# ---------------------------------------------------------------- self
def _operands(rest):
    out, dd = [], False
    for t in rest:
        if not dd and t == "--":
            dd = True
            continue
        if not dd and t.startswith("-") and len(t) > 1:
            continue
        out.append(t)
    return out


def _cluster_has(t, wanted, stops):
    """True if a short-option cluster sets one of `wanted` before a letter in
    `stops`, whose argument is the rest of the cluster."""
    if not t.startswith("-") or t.startswith("--") or len(t) < 2:
        return False
    for ch in t[1:]:
        if ch in wanted:
            return True
        if ch in stops:
            return False
    return False


def _fetch_targets(b, rest):
    out = []
    for i, t in enumerate(rest):
        nxt = rest[i + 1] if i + 1 < len(rest) else None
        if b == "curl":
            if t in ("-o", "--output") and nxt:
                out.append(nxt)
            elif t.startswith("--output="):
                out.append(t.split("=", 1)[1])
            elif t.startswith("-o") and len(t) > 2 and not t.startswith("--"):
                out.append(t[2:])
        else:
            if t in ("-O", "--output-document", "-a", "--append-output", "-o",
                     "--output-file") and nxt:
                out.append(nxt)
            elif t.startswith(("--output-document=", "--append-output=", "--output-file=")):
                out.append(t.split("=", 1)[1])
            elif t.startswith("-O") and len(t) > 2:
                out.append(t[2:])
    return out


RSYNC_ARG_OPTS = {"-e", "--rsh", "-f", "--filter", "--exclude", "--include",
                  "--exclude-from", "--include-from", "--files-from", "--link-dest",
                  "--compare-dest", "--copy-dest", "--backup-dir", "--suffix",
                  "--chmod", "--chown", "--log-file", "--out-format", "--partial-dir",
                  "-T", "--temp-dir", "--timeout", "--bwlimit", "--max-size",
                  "--min-size", "--port", "--password-file", "-B", "--block-size",
                  "-M", "--remote-option", "--usermap", "--groupmap", "--info",
                  "--debug", "--rsync-path", "--iconv", "--checksum-choice",
                  "--compress-choice", "--max-delete", "--modify-window"}


def rule_protect_self(b, rest):
    """(v5.1) The guard's own files, against every way of changing them that is
    not a redirect, tee, rm or mv/cp (those have their own rules): in-place
    editors, chmod and its kin, links, rsync, ditto-likes, fetchers that write
    a file, archive extraction into ~/.claude, and plutil's writing actions.
    Reading them (cat, grep, jq ., diff, plutil -p) passes."""
    ops = _operands(rest)
    if b in CHMODS or (b == "xattr" and any(
            t in ("-w", "-d", "-c") or _cluster_has(t, "wdc", "") for t in rest)):
        for t in ops:
            if is_protected_or_ancestor(t):
                return "%s changes %s" % (b, protected_why(t))
    if b in EDITORS:
        for t in ops:
            if is_protected(t):
                return "%s edits %s" % (b, protected_why(t))
    if b == "sed":
        inplace = any(t.startswith("--in-place") or _cluster_has(t, "iI", "ef")
                      for t in rest)
        for t in rest:
            if t.startswith("-") and len(t) > 1:
                continue
            if not re.search(r"\s", t) and is_protected(t):
                if inplace:
                    return "sed -i edits %s" % protected_why(t)
                continue
            # a sed program that names one: `w FILE`, `s/x/y/w FILE`
            if PROTECTED_SPELL_RE.search(t) or (re.search(r"\s", t) and SETTINGS_RE.search(
                    _fold(t.split()[-1]))):
                return "a sed program writes to %s" % protected_why(t)
    if b in ("perl", "ruby"):
        stops = "MmIdDxl0CeEVF" if b == "perl" else "IreECF0WxKT"
        if any(_cluster_has(t, "i", stops) for t in rest):
            for t in rest:
                if not t.startswith("-") and is_protected(t):
                    return "%s -i edits %s" % (b, protected_why(t))
    if b == "plutil":
        # these write the file in place, or to -o's path when one is given
        # (-extract included: without -o it overwrites its input)
        if any(t in ("-convert", "-insert", "-replace", "-remove", "-create",
                     "-extract") for t in rest):
            if "-o" in rest and rest.index("-o") + 1 < len(rest):
                targets = [rest[rest.index("-o") + 1]]
            else:
                targets = rest
            for t in targets:
                if t != "-" and is_protected(t):
                    return "plutil writes to %s" % protected_why(t)
    if b in ("curl", "wget"):
        for t in _fetch_targets(b, rest):
            if is_protected(t):
                return "%s writes its download over %s" % (b, protected_why(t))
    if b in ("ln", "link"):
        for t in ops:
            if is_protected_or_ancestor(t):
                return "%s links %s" % (b, protected_why(t))
    if b == "rsync":
        pos, i = [], 0
        while i < len(rest):
            t = rest[i]
            if t.startswith("--") and "=" in t:
                k, v = t.split("=", 1)
                if k in ("--link-dest", "--copy-dest", "--compare-dest") \
                        and is_protected_or_ancestor(v):
                    return "rsync %s links from %s" % (k, protected_why(v))
                i += 1
                continue
            if t in RSYNC_ARG_OPTS and i + 1 < len(rest):
                if t in ("--link-dest", "--copy-dest", "--compare-dest") \
                        and is_protected_or_ancestor(rest[i + 1]):
                    return "rsync %s links from %s" % (t, protected_why(rest[i + 1]))
                i += 2
                continue
            if t.startswith("-") and len(t) > 1:
                i += 1
                continue
            pos.append(t)
            i += 1
        if len(pos) >= 2:
            dest = pos[-1]
            if ":" in dest.split("/", 1)[0]:
                return None  # a remote destination
            if is_protected(dest) or os.path.basename(_fold(dest).rstrip("/")) == ".claude":
                return "rsync writes into %s" % protected_why(dest)
            rd = resolve(dest)
            if rd:
                for s in pos[:-1]:
                    hit = _lands_on_protected(s, rd, s.endswith("/"))
                    if hit:
                        return "rsync puts %s in place of %s" % (s, protected_why(hit))
    if b in ("tar", "bsdtar", "unzip"):
        extracting = b == "unzip" or any(
            t in ("-x", "--extract", "--get") or _cluster_has(t, "x", "fCbTXIs")
            or (not t.startswith("-") and t == rest[0] and "x" in t and t.isalpha())
            for t in rest)
        if extracting:
            dest = None
            for i, t in enumerate(rest):
                if t in ("-C", "--directory", "-d") and i + 1 < len(rest):
                    if b == "unzip" and t != "-d":
                        continue
                    dest = rest[i + 1]
                elif t.startswith("--directory="):
                    dest = t.split("=", 1)[1]
            target = dest if dest is not None else STATE["cwd"]
            if target and (is_protected(target) or os.path.basename(
                    _fold(str(target)).rstrip("/")) == ".claude"):
                return "%s unpacks into %s" % (b, protected_why(target))
    return None


# ---------------------------------------------------------------- built words
# (0.18.3) A review of 0.18.2 found two classes of command the guard did not
# read: a command whose name the shell builds as it runs (from a substitution,
# backticks or variables joined together), and a shell handed text the guard
# cannot read (decoded, piped in or made by a substitution). The tokens the rest of the guard reads have lost their
# quoting and split $( ) apart, so this layer reads the command again as the
# shell does: word by word, each word in parts (plain text, $name, ${…}, $( ),
# `…`, $'…', <( )), with heredoc bodies, case patterns, [[ ]] and (( )) in
# their places. It refuses structural classes, not spellings, because a
# command-text guard never converges against someone hunting for spellings:
#
#   * a command whose command word (after assignments and the wrappers peel()
#     knows) is anything but plain text: an expansion, a substitution, a
#     pattern or a brace list. One exception: `$x` where x is set once, to
#     plain text, by an assignment in the same command, which peel() reads.
#   * a shell, eval, trap, alias, source, an interpreter's inline code, make,
#     ed or ex given code the guard cannot read as plain text: a -c body or a
#     here-string with an expansion in it, a heredoc the shell expands, or a
#     pipe from anything but echo or printf of plain text (or cat of a plain
#     heredoc). The plain text is then checked as the code it is.
#   * the shell's own ways of running a value as code: zsh glob qualifiers
#     (`*(e:…:)`), ${(e)…}, ${x@P}, $~x and GLOB_SUBST, aliases[…]= and
#     BASH_CMDS[…]=, hash -p, and an assigned value holding $( ) that is used
#     again.
#
# Arguments built by the shell stay allowed: `echo "$HOME"`, `ls "$TMPDIR"`.
_RL_OPS = ("&>>|", ">>&|", ">>&!", "&>>!", ">>!", "&>|", ">&|", ">&!", ">>&", ">>|", "&>!", ">!", "&>>",
           ";;&", "<<<", "<<-", "&&", "||", ";;", ";&", "|&", "&>", ">>",
           ">|", ">&", "<&", "<<", "<>", ";", "&", "|", "(", ")", "<", ">")
_RL_REDIR = {"&>>!", ">>!", "&>!", ">!", "&>>", "&>", ">>", ">|", ">&", "<&", "<<<", "<<-", "<<", "<>", "<", ">",
             "&>>|", ">>&|", ">>&!", "&>|", ">&|", ">&!", ">>&", ">>|"}
_RL_SPECIAL = set("@*#?$!-0123456789")
_RL_VAR_RE = _Rx(r"[A-Za-z_][A-Za-z0-9_]*")
_RL_FD_RE = _Rx(r"\d+|\{[A-Za-z_][A-Za-z0-9_]*\}")
_RL_ASSIGN_RE = _Rx(r"([A-Za-z_][A-Za-z0-9_]*)(\[[^\]]*\])?\+?=")
_RL_ARITH_AFTER = ("for", "if", "while", "until", "then", "do", "elif", "else", "!",
                   "{", "&&", "||")
_RL_SKIP_KW = {"!", "{", "}", "then", "do", "else", "elif", "if", "while", "until",
               "fi", "done", "function", "coproc"}
# names a changed PATH cannot reach: the shell runs these itself
_RL_BUILTINS = {"set", "unset", "export", "cd", "echo", "printf", "read", "local", "return",
                "exit", "shift", "test", "[", "true", "false", ":", "type", "builtin",
                "declare", "typeset", "readonly", "pwd", "wait", "trap", "eval", "exec",
                "source", ".", "command", "hash", "alias", "unalias", "let", "getopts"}
_RL_GLOB_RE = _Rx(r"[*?]|\[[^\]]+\]")
_RL_DIR_TOOL_RE = _Rx(r"(?:/[^\"'$`\\*?\[\]{}/\s]+)+")
# the session's own folders, which a program may be named under unquoted
_RL_ENV_DIRS = {"HOME", "TMPDIR", "PWD"}
# programs never reached through a folder variable
_RL_NEVER_PROGS = {"rm", "rmdir", "unlink", "shred", "srm", "trash", "truncate", "dd",
                   "sh", "bash", "zsh", "ksh", "dash", "fish", "csh", "tcsh", "eval"}
_RL_BRACE_RE = _Rx(r"\{[^{}]*(?:,|\.\.)[^{}]*\}")
_RL_NAMEMAP_RE = _Rx(
    r"^(?:aliases|galiases|saliases|functions|functions_source|commands|builtins|"
    r"dis_\w+|BASH_ALIASES|BASH_CMDS)\[")
_RL_DEV_STDIN = ("/dev/stdin", "/proc/self/fd/0", "/dev/fd/0")
# (0.18.3) The one eval of a substitution the pack itself writes (into
# ~/.zprofile, scripts/moblee-setup.py): a fixed program with a fixed argument.
_RL_EVAL_KNOWN = ('eval "$(/opt/homebrew/bin/brew shellenv)"',
                  'eval "$(/usr/local/bin/brew shellenv)"')
BUILT_NAME_MSG = ("the name of the command to run (`%s`) is made when the command "
                  "runs, so the guard cannot know what it runs; name the program plainly "
                  "(run the inner command on its own first and use its output spelled out)")
INNER_FIRST = ("; run the inner command on its own first and use its output spelled out")


class _RW(object):
    """One word as the shell reads it (0.18.3)."""
    __slots__ = ("raw", "val", "parts", "unq", "subs", "body", "hquoted", "arr",
                 "zqual", "arith", "doubt", "bare", "split")

    def __init__(self):
        self.raw, self.val, self.parts, self.unq, self.subs = [], [], [], [], []
        self.body = None
        self.hquoted = self.arr = self.zqual = self.arith = self.doubt = False
        self.bare = False   # a variable outside double quotes (split by the shell)
        # (0.18.3 round 5) a $( ) or backticks outside double quotes, or zsh's
        # $=x, ${=x}, $~x, ${~x} or ${(…)x}: words the shell makes at run time
        self.split = False

    def lit(self, raw, val, quoted):
        self.raw.append(raw)
        self.val.append(val)
        self.unq.append("q" * len(val) if quoted else val)
        if self.parts and self.parts[-1][0] == "lit":
            self.parts[-1] = ("lit", self.parts[-1][1] + val)
        else:
            self.parts.append(("lit", val))

    def part(self, kind, raw, name=None):
        self.raw.append(raw)
        self.val.append(raw)
        self.unq.append("q" * len(raw))
        self.parts.append((kind, raw if name is None else name))

    def done(self):
        self.raw, self.val, self.unq = "".join(self.raw), "".join(self.val), "".join(self.unq)
        return self


def _rw_literal_parts(w):
    return all(p[0] == "lit" for p in w.parts)


def _rw_nonliteral(w):
    return (not _rw_literal_parts(w) or w.doubt or w.zqual or w.arr
            or bool(_RL_GLOB_RE.search(w.unq)) or bool(_RL_BRACE_RE.search(w.unq)))


def _rw_built(w):
    """A word with a substitution, $'…', ${…} or arithmetic in it."""
    return w.doubt or w.zqual or any(p[0] in ("cs", "ansi", "param", "arith") for p in w.parts)


def _short(s):
    s = " ".join(str(s).split())
    return s if len(s) <= 60 else s[:57] + "..."


class _RLex(object):
    """Reads shell text into words and operators as bash and zsh do, as far as
    the checks below need. Never raises on odd text: what it cannot close is
    marked as doubt and read to the end."""

    MAX_LEVEL = 40

    def __init__(self, text, level=0):
        self.text, self.n, self.doubt = text, len(text), False
        self.level = level

    def enter(self):
        # (0.18.3 round 2) nesting past this is refused, never skipped
        self.level += 1
        if self.level > self.MAX_LEVEL:
            raise RecursionError("nesting")

    def lex(self, i, stop):
        self.enter()
        try:
            return self._lex(i, stop)
        finally:
            self.level -= 1

    def _lex(self, i, stop):
        text, n = self.text, self.n
        toks, pending = [], []
        st = {"w": None, "want": None, "case": 0}

        def cur():
            if st["w"] is None:
                st["w"] = _RW()
            return st["w"]

        def flush():
            w = st["w"]
            if w is None:
                return
            st["w"] = None
            w.done()
            if st["want"]:
                pending.append((w.val, st["want"] == "<<-",
                                bool(re.search(r"['\"\\]", w.raw)), w))
                st["want"] = None
            prev = toks[-1] if toks else None
            # (0.18.3 round 2) `case` opens after `{`, `then`, `do` and the
            # like too, where its pattern's `)` must not close a $( )
            if w.raw in ("case", "esac") and (prev is None or isinstance(prev, str)
                                               or prev.raw in _RL_SKIP_KW):
                st["case"] = max(0, st["case"] + (1 if w.raw == "case" else -1))
            toks.append(w)

        while i < n:
            c = text[i]
            if c in " \t":
                flush()
                i += 1
                continue
            if c == "\n":
                flush()
                toks.append("\n")
                i += 1
                if pending:
                    i = self.heredocs(i, pending)
                    del pending[:]
                continue
            if c == "\\":
                if text.startswith("\n", i + 1):
                    i += 2
                    continue
                ch = text[i + 1] if i + 1 < n else ""
                cur().lit("\\" + ch, ch, True)
                i += 2
                continue
            if c == "#" and st["w"] is None:
                j = text.find("\n", i)
                i = n if j < 0 else j
                continue
            if c == "'":
                j = text.find("'", i + 1)
                if j < 0:
                    self.doubt = cur().doubt = True
                    cur().lit(text[i:], text[i + 1:], True)
                    i = n
                    continue
                cur().lit(text[i:j + 1], text[i + 1:j], True)
                i = j + 1
                continue
            if c == '"':
                i = self.dquote(i + 1, cur())
                continue
            if c == "`":
                cur().split = True
                i = self.backtick(i + 1, cur())
                continue
            if c == "$":
                i = self.dollar(i, cur(), False)
                continue
            if c in "<>" and text.startswith("(", i + 1):
                i = self.sub(i + 2, cur(), 2)
                continue
            if c == "=" and st["w"] is None and text.startswith("(", i + 1):
                i = self.sub(i + 2, cur(), 2)   # zsh =( ) process substitution
                continue
            if c == "(" and st["w"] is not None and not text.startswith(")", i + 1):
                # an array (a=( … )) or, to zsh, a pattern group or glob
                # qualifier, which runs code when it holds e:…: or +name
                w = st["w"]
                inner, j = self.lex(i + 1, ")")
                for t in inner:
                    if isinstance(t, _RW):
                        w.subs.extend(t.subs)
                if _RL_ASSIGN_RE.fullmatch("".join(w.raw)):
                    w.arr = True
                elif re.search(r"e[^\w\s|()]|\+", text[i + 1:j - 1]):
                    # (0.18.3 round 2) e:…: after other flags (*(Ne:…:),
                    # *(N.oe:…:)) runs code as surely as a leading one
                    w.zqual = True
                w.part("param", text[i:j])
                i = j
                continue
            if c == "(" and st["w"] is None and text.startswith("((", i):
                prev = toks[-1] if toks else None
                saved = self.doubt
                if ((prev is None or (isinstance(prev, str) and prev != ")")
                        or (isinstance(prev, _RW) and prev.raw in _RL_ARITH_AFTER))
                        and self._arith_closes(i + 2)):
                    self.doubt = saved
                    j = self.arith_end(i + 2)
                    w = cur()
                    w.part("arith", text[i:j])
                    w.arith = True
                    flush()
                    i = j
                    continue
            if c in "|&;()<>":
                w = st["w"]
                if c in "<>" and w is not None and _RL_FD_RE.fullmatch("".join(w.raw)):
                    st["w"] = None   # the file descriptor of a redirect
                flush()
                if c == ")" and stop == ")" and st["case"] <= 0:
                    return toks, i + 1
                op = next(o for o in _RL_OPS if text.startswith(o, i))
                toks.append(op)
                i += len(op)
                if op in ("<<", "<<-"):
                    st["want"] = op
                continue
            cur().lit(c, c, False)
            i += 1
        flush()
        if stop == ")":
            self.doubt = True
        return toks, n

    def heredocs(self, i, pending):
        text, n = self.text, self.n
        for delim, strip, quoted, w in pending:
            lines = []
            while i < n:
                j = text.find("\n", i)
                line = text[i:] if j < 0 else text[i:j]
                i = n if j < 0 else j + 1
                if (line.lstrip("\t") if strip else line) == delim:
                    break
                lines.append(line)
            w.body = "\n".join(lines) + ("\n" if lines else "")
            w.hquoted = quoted
        return i

    def dquote(self, i, w):
        text, n = self.text, self.n
        while i < n:
            c = text[i]
            if c == '"':
                return i + 1
            if c == "\\":
                nx = text[i + 1] if i + 1 < n else ""
                if nx == "\n":
                    i += 2
                    continue
                if nx and nx in '$`"\\':
                    w.lit("\\" + nx, nx, True)
                    i += 2
                    continue
                w.lit("\\", "\\", True)
                i += 1
                continue
            if c == "$":
                i = self.dollar(i, w, True)
                continue
            if c == "`":
                i = self.backtick(i + 1, w)
                continue
            w.lit(c, c, True)
            i += 1
        self.doubt = w.doubt = True
        return n

    def dollar(self, i, w, inq):
        text, n = self.text, self.n
        nx = text[i + 1] if i + 1 < n else ""
        if text.startswith("$((", i):
            j = self.arith_end(i + 3)
            w.part("arith", text[i:j])
            return j
        if nx == "(":
            w.split = w.split or not inq
            return self.sub(i + 2, w, 2)
        if nx == "{":
            j = self.brace_end(i + 2, w, inq)
            inner = text[i + 2:j - 1]
            if _RL_VAR_RE.fullmatch(inner) or (len(inner) == 1 and inner in _RL_SPECIAL):
                w.part("var", text[i:j], inner)
                w.bare = w.bare or not inq
            else:
                w.part("param", text[i:j])
                if not inq and inner[:1] in ("=", "~", "("):
                    w.split = True
            return j
        if nx == "'" and not inq:
            j = i + 2
            while j < n and text[j] != "'":
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                self.doubt = w.doubt = True
            w.part("ansi", text[i:j + 1])
            return min(j + 1, n)
        if nx == '"' and not inq:
            w.part("ansi", "$")
            return self.dquote(i + 2, w)
        m = _RL_VAR_RE.match(text, i + 1)
        if m:
            w.part("var", text[i:m.end()], m.group(0))
            w.bare = w.bare or not inq
            return m.end()
        if nx and nx in _RL_SPECIAL:
            w.part("var", text[i:i + 2], nx)
            w.bare = w.bare or not inq
            return i + 2
        if nx and nx in "~=^+":
            # zsh: $~x (patterns), $=x (splitting), $^x, $+x
            m = _RL_VAR_RE.match(text, i + 2)
            end = m.end() if m else i + 2
            w.part("param", text[i:end])
            if not inq and nx in "=~":
                w.split = True
            return end
        w.lit("$", "$", inq)
        return i + 1

    def sub(self, i, w, opener):
        inner, j = self.lex(i, ")")
        w.subs.append(inner)
        w.part("cs", self.text[i - opener:j])
        return j

    def backtick(self, i, w):
        text, n = self.text, self.n
        j, buf = i, []
        while j < n and text[j] != "`":
            if text[j] == "\\" and j + 1 < n and text[j + 1] in "$`\\":
                buf.append(text[j + 1])
                j += 2
                continue
            buf.append(text[j])
            j += 1
        if j >= n:
            self.doubt = w.doubt = True
        inner_lex = _RLex("".join(buf), self.level)
        inner, _ = inner_lex.lex(0, None)
        if inner_lex.doubt:
            self.doubt = True
        w.subs.append(inner)
        w.part("cs", text[i - 1:j + 1])
        return min(j + 1, n)

    def brace_end(self, i, w, inq=False):
        self.enter()
        try:
            return self._brace_end(i, w, inq)
        finally:
            self.level -= 1

    def _brace_end(self, i, w, inq):
        text, n = self.text, self.n
        depth = 1
        while i < n:
            c = text[i]
            if c == "\\":
                i += 2
                continue
            if c == "'":
                j = text.find("'", i + 1)
                if j < 0:
                    if inq:
                        i += 1   # bash: a plain character inside "${ }"
                        continue
                    break
                if inq and re.search(r"[}\"`$\\]", text[i + 1:j]):
                    # (0.18.3 round 2) inside "…${ }…" zsh takes ' as a quote
                    # and bash as a character; where the two readings end the
                    # word in different places the guard cannot know which runs
                    self.doubt = w.doubt = True
                    return n
                i = j + 1
                continue
            if c == '"' or c == "`" or (c == "$" and text.startswith("(", i + 1)):
                tmp = _RW()
                if c == '"':
                    i = self.dquote(i + 1, tmp)
                elif c == "`":
                    i = self.backtick(i + 1, tmp)
                else:
                    i = self.dollar(i, tmp, True)
                w.subs.extend(tmp.subs)
                continue
            if c == "$" and text.startswith("{", i + 1):
                depth += 1
                i += 2
                continue
            if c == "}":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        self.doubt = w.doubt = True
        return n

    def _arith_closes(self, i):
        """(0.18.3 round 2) True if the (( at i-2 closes plainly with )). One
        that does not is, to zsh and bash, two subshells, read as such."""
        saved = self.doubt
        self.arith_end(i)
        ok = not self.doubt
        self.doubt = saved
        return ok

    def _paren_match(self):
        """Where each `(` in the text closes, by plain counting, worked out
        once: (0.18.3 round 3) each `((` that does not close used to be
        counted out to the end of the text again, so a run of them grew with
        the square of its length and could outlast the hook's time limit."""
        pm = getattr(self, "_pm", None)
        if pm is None:
            pm, stack = {}, []
            for k, c in enumerate(self.text):
                if c == "(":
                    stack.append(k)
                elif c == ")" and stack:
                    pm[stack.pop()] = k
            self._pm = pm
        return pm

    def arith_end(self, i):
        text, n = self.text, self.n
        if i > 0 and text[i - 1] == "(":
            c = self._paren_match().get(i - 1)
            if c is None:
                self.doubt = True
                return n
            if text.startswith(")", c + 1):
                return c + 2
            self.doubt = True
            return c + 1
        depth = 0
        while i < n:
            c = text[i]
            if c == "(":
                depth += 1
            elif c == ")":
                if depth == 0:
                    if text.startswith(")", i + 1):
                        return i + 2
                    self.doubt = True
                    return i + 1
                depth -= 1
            i += 1
        self.doubt = True
        return n


class _RC(object):
    """One simple command: its words, its redirections and what pipes into it."""
    __slots__ = ("words", "redirs", "pipe_from")

    def __init__(self):
        self.words, self.redirs, self.pipe_from = [], [], None


def _rw_trim(w, front, back):
    """A copy of a word with `front` plain characters cut from its start and
    `back` from its end (the caller has checked they are plain text)."""
    n = _RW()
    end = len(w.raw) - back
    n.raw, n.val, n.unq = w.raw[front:end], w.val[front:len(w.val) - back], \
        w.unq[front:len(w.unq) - back]
    parts = list(w.parts)
    if front:
        k, s = parts[0]
        parts[0] = (k, s[front:])
    if back:
        k, s = parts[-1]
        parts[-1] = (k, s[:len(s) - back])
    n.parts = [p for p in parts if not (p[0] == "lit" and p[1] == "")]
    n.subs, n.body = w.subs, w.body
    n.hquoted, n.arr, n.zqual, n.arith, n.doubt, n.bare = (
        w.hquoted, w.arr, w.zqual, w.arith, w.doubt, w.bare)
    n.split = w.split
    return n


def _rw_lead_brace(w):
    """`{rm` at a command's start: zsh reads `{ rm` (0.18.3 round 4)."""
    if (len(w.raw) > 1 and w.raw != "{}" and w.parts and w.parts[0][0] == "lit"
            and w.raw[0] == "{" and w.val[:1] == "{" and w.unq[:1] == "{"
            and not _RL_BRACE_RE.search(w.unq)):
        return _rw_trim(w, 1, 0)
    return None


def _rw_trail_brace(w):
    """`wiki}` inside a `{ … }` group: zsh reads `wiki }` (0.18.3 round 4)."""
    if (len(w.raw) > 1 and w.parts and w.parts[-1][0] == "lit" and w.raw[-1] == "}"
            and w.val[-1:] == "}" and w.unq[-1:] == "}"
            and w.unq.count("}") > w.unq.count("{")):
        return _rw_trim(w, 0, 1)
    return None


def _rbuild(toks, out):
    """Simple commands from tokens, those inside substitutions included.
    (0.18.3 round 4) A `{ … }` group's words are split off as zsh reads them:
    a `}` word closes the group with no `;` before it, `{rm` at a command's
    start is `{ rm`, and `function NAME {` / `function {` open a body."""
    cur, redir, mode, dbr = _RC(), None, [], False
    gdepth, fn_name = 0, False
    for t in toks:
        if isinstance(t, _RW):
            for s in t.subs:
                _rbuild(s, out)
            if redir:
                cur.redirs.append((ZSH_BANG_OPS.get(redir, redir), t))
                redir = None
                continue
            if dbr:
                if t.raw == "]]":
                    dbr = False
                cur.words.append(t)
                continue
            if mode and mode[-1] == "subj":
                if t.raw == "in":
                    mode[-1] = "pat"
                continue
            if mode and mode[-1] == "pat":
                if t.raw == "esac":
                    mode.pop()
                continue
            if cur.words and gdepth > 0:
                if t.raw == "}" and t.unq == "}":
                    out.append(cur)
                    cur, gdepth = _RC(), gdepth - 1
                    continue
                w = _rw_trail_brace(t)
                if w is not None:
                    cur.words.append(w)
                    out.append(cur)
                    cur, gdepth = _RC(), gdepth - 1
                    continue
            if not cur.words:
                if fn_name:
                    fn_name = False
                    if not t.raw.startswith("{"):
                        continue   # the function's name
                if t.raw == "function" and t.unq == "function":
                    fn_name = True
                    continue
                while True:
                    w = _rw_lead_brace(t)
                    if w is None:
                        break
                    gdepth += 1
                    t = w
                if t.raw == "{":
                    gdepth += 1
                    continue
                if t.raw == "}":
                    gdepth = max(0, gdepth - 1)
                    continue
                if t.raw in _RL_SKIP_KW or t.arith:
                    continue
                if t.raw == "esac" and mode:
                    mode.pop()
                    continue
                if t.raw == "case":
                    mode.append("subj")
                    continue
                if t.raw == "[[":
                    dbr = True
            cur.words.append(t)
            continue
        if dbr:
            continue
        if mode and mode[-1] in ("subj", "pat"):
            if t == ")" and mode[-1] == "pat":
                mode[-1] = "body"
            continue
        if t in _RL_REDIR:
            redir = t
            continue
        if t in (";;", ";&", ";;&") and mode:
            mode[-1] = "pat"
        done = cur if (cur.words or cur.redirs) else None
        if done is not None:
            out.append(done)
        cur = _RC()
        if t in ("|", "|&"):
            cur.pipe_from = done if done is not None else "complex"
    if cur.words or cur.redirs:
        out.append(cur)
    return out


def _rlocate(c):
    """(index of the command word, its name, the word) after assignments and
    the wrappers peel() knows; index -1 when a wrapper split a string to find
    it (env -S, script -c, watch), None when there is no command."""
    words = c.words
    i = 0
    while i < len(words) and _RL_ASSIGN_RE.match(words[i].raw):
        i += 1
    vals = [w.val for w in words[i:]]
    if not vals:
        return None, "", "", []
    try:
        b, head, rest = peel(vals, {}, 0, [])
    except Exception:
        b, head, rest = norm_head(vals[0]), vals[0], vals[1:]
    if not b and not head:
        return None, "", "", []
    idx = len(words) - len(rest) - 1
    if i <= idx < len(words) and words[idx].val == head:
        return idx, b, head, rest
    return -1, b, head, rest


class _RCtx(object):
    """What the command itself sets: a name set once to plain text can be
    read; one set twice, by read/for/export/declare and the like, or with IFS
    changed, cannot."""

    def __init__(self, cmds, text):
        self.assign, self.settable, self.code = {}, set(), set()
        for c in cmds:
            lead = True
            for w in c.words:
                m = _RL_ASSIGN_RE.match(w.raw)
                if m and lead:
                    name = m.group(1)
                    val = None
                    if m.group(2) is None and not w.arr and _rw_literal_parts(w):
                        val = w.val.split("=", 1)[1]
                        if "$(" in val or "`" in val:
                            self.code.add(name)
                    self.assign.setdefault(name, []).append(val)
                    continue
                lead = False
                if m:
                    self.settable.add(m.group(1))
                elif _RL_VAR_RE.fullmatch(w.val):
                    self.settable.add(w.val)
                for kind, t in w.parts:
                    if kind == "param":
                        m2 = re.match(r"\$\{([A-Za-z_][A-Za-z0-9_]*):?[=?]", t)
                        if m2:
                            self.settable.add(m2.group(1))
        self.ifs = "IFS" in self.assign or "IFS" in self.settable
        self.text = text
        self.lenient = False
        # (0.18.3 round 5) names filled from input or a list at run time
        self.filled, self.splits = set(), {}
        for c in cmds:
            ws = [w.val for w in c.words if not _RL_ASSIGN_RE.match(w.raw)]
            if not ws:
                continue
            h = norm_head(ws[0])
            if h in ("read", "mapfile", "readarray", "vared", "getopts", "zparseopts"):
                self.filled.update(v for v in ws[1:] if _RL_VAR_RE.fullmatch(v))
            elif h in ("set", "printf", "print", "typeset", "declare", "local"):
                for k, v in enumerate(ws[1:-1], 1):
                    if v in ("-A", "+A", "-v", "-a") and _RL_VAR_RE.fullmatch(ws[k + 1]):
                        self.filled.add(ws[k + 1])

    def value(self, name):
        if self.ifs or name in self.settable or name in self.code:
            return None
        vals = self.assign.get(name)
        if not vals or len(vals) != 1:
            return None
        return vals[0]

    def env(self, name):
        return (bool(_RL_VAR_RE.fullmatch(name)) and name not in self.assign
                and name not in self.settable)


def _rexpand(w, ctx, env_ok, repl=()):
    """The word's text as the shell will make it, or None when the guard
    cannot know it. A name set once to plain text in the command is filled
    in; with env_ok a name from the environment stays as $NAME."""
    if w.doubt or w.zqual or w.arr:
        return None
    out = []
    for kind, t in w.parts:
        if kind == "lit":
            out.append(t)
        elif kind == "var":
            v = ctx.value(t)
            if v is not None:
                out.append(v)
            elif env_ok and ctx.env(t):
                out.append("$" + t)
            else:
                return None
        else:
            return None
    s = "".join(out)
    if any(r in s for r in repl):
        return None
    return s


_ESC_RE = _Rx(r"\\(x[0-9A-Fa-f]{1,2}|u[0-9A-Fa-f]{1,4}|U[0-9A-Fa-f]{1,8}|"
                     r"0[0-7]{0,3}|[0-7]{1,3}|.)", re.S)
_ESC_CHARS = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f",
              "v": "\v", "e": "\x1b", "E": "\x1b", "\\": "\\", "c": ""}


def _unescape(s):
    """echo -e, zsh's echo and printf's reading of backslash escapes."""
    def rep(m):
        e = m.group(1)
        try:
            if e[0] in "xuU":
                return chr(int(e[1:], 16))
            if e[0] in "01234567":
                return chr(int(e, 8) & 0xff)
        except ValueError:
            return ""
        return _ESC_CHARS.get(e, "\\" + e)
    return _ESC_RE.sub(rep, s)


def _mini_printf(vals):
    """printf's output for %s, %b and %% only; None for anything else."""
    if vals and vals[0] == "--":
        vals = vals[1:]
    if not vals:
        return ""
    if vals[0].startswith("-"):
        return None
    fmt, args, out, rounds = vals[0], list(vals[1:]), [], 0
    while True:
        used, k = 0, 0
        while k < len(fmt):
            ch = fmt[k]
            if ch == "%":
                nx = fmt[k + 1:k + 2]
                if nx == "%":
                    out.append("%")
                elif nx in ("s", "b"):
                    a = args.pop(0) if args else ""
                    used += 1
                    out.append(_unescape(a) if nx == "b" else a)
                else:
                    return None
                k += 2
                continue
            if ch == "\\":
                m = _ESC_RE.match(fmt, k)
                if m:
                    out.append(_unescape(m.group(0)))
                    k = m.end()
                    continue
            out.append(ch)
            k += 1
        rounds += 1
        if not args or not used or rounds > 64:
            break
    return "".join(out)


def _dev_stdin(v):
    return v in _RL_DEV_STDIN or v.startswith("/dev/fd/")


def _rproducer(p, ctx):
    """What a command pipes out, when the guard can read it as plain text."""
    if p == "complex":
        return ("unknown", "a group of commands")
    idx, b, head, _rest = _rlocate(p)
    what = ("unknown", "the output of `%s`" % _short(" ".join(w.raw for w in p.words)))
    if idx is None or idx < 0:
        return what
    if any(not _RL_ASSIGN_RE.match(w.raw) for w in p.words[:idx]):
        return what
    vals = []
    for w in p.words[idx + 1:]:
        v = _rexpand(w, ctx, False)
        if v is None or _RL_GLOB_RE.search(w.unq) or _RL_BRACE_RE.search(w.unq):
            return what
        vals.append(v)
    if b == "echo":
        k = 0
        while k < len(vals) and re.fullmatch(r"-[neE]+", vals[k]):
            k += 1
        text = " ".join(vals[k:]) + "\n"
        return ("texts", [text, _unescape(text)])
    if b == "printf":
        t = _mini_printf(vals)
        return ("texts", [t]) if t is not None else what
    if b == "cat" and all(v.startswith("-") for v in vals):
        inner = _rstdin(p, ctx)
        if inner and inner[0] == "texts":
            return inner
    return what


def _rstdin(c, ctx):
    """None (nothing given), ("texts", [...]), ("file", word) or ("unknown",
    what): the input a command is given in the command itself."""
    src = None
    if c.pipe_from is not None:
        src = _rproducer(c.pipe_from, ctx)
    for op, w in c.redirs:
        if op == "<<<":
            v = _rexpand(w, ctx, False)
            src = (("texts", [v + "\n"]) if v is not None else
                   ("unknown", "a here-string made when it runs (`%s`)" % _short(w.raw)))
        elif op in ("<<", "<<-"):
            body = w.body or ""
            if not w.hquoted and re.search(r"[$`\\]", body):
                src = ("unknown", "a heredoc the shell expands")
            else:
                src = ("texts", [body])
        elif op == "<":
            if _rw_built(w) or _dev_stdin(w.val) or _rexpand(w, ctx, True) is None:
                src = ("unknown", "`%s`" % _short(w.raw))
            else:
                src = ("file", w)
        elif op in ("<&", "<>"):
            src = ("unknown", "another file descriptor")
    return src


def _read_small(path_raw, cap=256 * 1024):
    p = resolve(path_raw)
    if not p or not os.path.isfile(p):
        return None
    try:
        with open(p, "rb") as fh:
            return fh.read(cap).decode("utf-8", "replace")
    except OSError:
        return None


def _rtexts(c, ctx, who):
    """The input a command reads as code, as a list of texts, or a refusal."""
    src = _rstdin(c, ctx)
    if src is None:
        return [], None
    if src[0] == "unknown":
        return None, "%s reads code from %s, which the guard cannot read" % (who, src[1])
    if src[0] == "file":
        t = _read_small(src[1].val)
        return ([t] if t else []), None
    return src[1], None


def _rshell(c, idx, b, ctx, depth, repl):
    words = c.words
    j, cmode, smode, noexec = idx + 1, False, False, False
    while j < len(words):
        t = words[j].val
        if t == "--":
            j += 1
            break
        if t in ("--rcfile", "--init-file"):
            j += 2
            continue
        if t.startswith("--"):
            j += 1
            continue
        if len(t) > 1 and t[0] in "-+":
            cmode = cmode or "c" in t[1:]
            smode = smode or (t[0] == "-" and "s" in t[1:])
            noexec = noexec or (t[0] == "-" and "n" in t[1:])
            j += 2 if t[-1] in "oO" else 1
            continue
        break
    if noexec:
        return None
    if cmode:
        if j >= len(words):
            return None
        body = _rcode_text(words[j], ctx, repl)
        if body is None:
            return ("%s -c is given code made when it runs (`%s`), which the guard "
                    "cannot read%s" % (b, _short(words[j].raw), INNER_FIRST))
        r = scan_command(body, depth + 1)
        return ("%s -c body: %s" % (b, r)) if r else None
    if j < len(words) and not smode and words[j].val != "-" and not _dev_stdin(words[j].val):
        w = words[j]
        if (STATE.get("in_file") and not _rw_built(w)
                and sum(1 for p in w.parts if p[0] in ("var", "param")) <= 1
                and all(p[0] in ("var", "param", "lit") for p in w.parts)):
            return None   # `bash "$here/build-app.sh"` in a script file, as files always were
        if _rw_built(w) or _rexpand(w, ctx, True, repl) is None:
            return "%s runs a script named by `%s`, which the guard cannot read" % (b, _short(w.raw))
        return None
    texts, why = _rtexts(c, ctx, b)
    if why:
        return why
    for text in texts:
        r = scan_command(text, depth + 1)
        if r:
            return "code fed to %s: %s" % (b, r)
    return None


def _rsource(c, idx, b, ctx, depth, repl):
    if idx + 1 >= len(c.words):
        return None
    w = c.words[idx + 1]
    if _dev_stdin(w.val):
        texts, why = _rtexts(c, ctx, b)
        if why:
            return why
        for text in texts:
            r = scan_command(text, depth + 1)
            if r:
                return "code fed to %s: %s" % (b, r)
        return None
    if _rw_built(w) or _rexpand(w, ctx, True, repl) is None:
        return "%s reads a file named by `%s`, which the guard cannot read" % (b, _short(w.raw))
    return None


def _rcode_text(w, ctx, repl=()):
    """(0.18.3 round 2) Code handed over in one word, as text the guard can
    check as shell: the word made plain, or, when it holds only the session's
    own variables ($HOME, $TMPDIR) and no $( ) or backticks, the word with
    those left as they are written, for the shell that receives it reads them
    as plain variables too."""
    v = _rexpand(w, ctx, False, repl)
    if v is not None:
        return v
    if w.doubt or w.zqual or w.arr or w.bare or any(r in w.val for r in repl):
        return None
    if all(kind == "lit" or (kind == "var" and ctx.env(t) and not re.fullmatch(r"[\d@*#?$!-]", t))
           for kind, t in w.parts):
        return w.val
    return None


def _rwords_code(c, idx, b, ctx, depth, repl, first=0):
    texts = []
    for w in c.words[idx + 1 + first:]:
        v = _rcode_text(w, ctx, repl)
        if v is None:
            return None, ("%s is given code made when it runs (`%s`), which the guard "
                          "cannot read%s" % (b, _short(w.raw), INNER_FIRST))
        texts.append(v)
    return texts, None


def _reval(c, idx, b, ctx, depth, repl):
    if ctx.text.strip() in _RL_EVAL_KNOWN:
        return None
    if len(c.words) == idx + 2 and _eval_prints_settings(c.words[idx + 1].raw):
        return None
    texts, why = _rwords_code(c, idx, b, ctx, depth, repl)
    if why:
        return why
    r = scan_command(" ".join(texts), depth + 1)
    return ("eval body: %s" % r) if r else None


def _rtrap(c, idx, b, ctx, depth, repl):
    args = c.words[idx + 1:]
    k = 0
    while k < len(args) and args[k].val.startswith("-") and args[k].val != "-":
        k += 1
        if args[k - 1].val == "--":
            break
    if k + 1 >= len(args) or args[k].val == "-":
        return None
    v = _rexpand(args[k], ctx, False, repl)
    if v is None:
        return "trap is given code made when it runs (`%s`), which the guard cannot read" % (
            _short(args[k].raw))
    if STATE.get("in_file"):
        # (0.18.3 round 2) in a script file a trap body that works only on the
        # script's own variables (trap 'rmdir "$LOCK"' EXIT, LOCK set above)
        # is left to the file rules, as in 0.18.2; one with a plain target
        # (trap 'rm -rf .git' EXIT) or the script's arguments is still read
        names = re.findall(r"\$\{?([A-Za-z_]\w*|[\d@*#?$!-])", v)
        if names and all(nm in ctx.assign for nm in names):
            return None
    r = scan_command(v, depth + 1)
    return ("trap action: %s" % r) if r else None


def _ralias(c, idx, b, ctx, depth, repl):
    for w in c.words[idx + 1:]:
        if w.val.startswith("-") or "=" not in w.val:
            continue
        v = _rexpand(w, ctx, False, repl)
        if v is None:
            return "alias is given a definition made when it runs (`%s`)" % _short(w.raw)
        r = scan_command(v.split("=", 1)[1], depth + 1)
        if r:
            return "an alias runs: %s" % r
    return None


def _rhash(c, idx, b, ctx, depth, repl):
    if any(w.val == "-p" or "=" in w.val for w in c.words[idx + 1:]):
        return "hash points a command name at another program"
    return None


def _rinterp(c, idx, b, ctx, depth, repl):
    """(0.18.3) An interpreter's inline code (python -c, perl -e, node -e …)
    or the code it reads from its input must be text the guard can read."""
    words, j, bodies, operand = c.words, idx + 1, [], False
    if b in PYTHONS:
        while j < len(words):
            t = words[j].val
            if t.startswith("-c"):
                bodies.append(words[j] if len(t) > 2 else (words[j + 1] if j + 1 < len(words) else None))
                break
            if t.startswith("-m") or t in PY_INFO:
                operand = True
                break
            if t in ("-W", "-X", "-Q"):
                j += 2
                continue
            if t.startswith("-") and t != "-":
                j += 1
                continue
            operand = t != "-" and not _dev_stdin(t)
            break
        lang = "python"
    elif b in AWKS:
        while j < len(words):
            t = words[j].val
            if t in ("-v", "-F"):
                j += 2
                continue
            if t.startswith(("-f", "--file")):
                return None
            if t == "--":
                j += 1
                break
            if t.startswith("-"):
                j += 1
                continue
            break
        if j < len(words):
            bodies.append(words[j])
        operand, lang = True, "awk"
    else:
        flags = E_FLAGS.get(b, ("e",))
        while j < len(words):
            t = words[j].val
            if t == "--":
                break
            if t.startswith(("--eval=", "--print=")):
                bodies.append(words[j])
                j += 1
                continue
            if t in ("--eval", "--print", "-e", "-E", "eval") and j + 1 < len(words):
                bodies.append(words[j + 1])
                j += 2
                continue
            if (t.startswith("-") and len(t) > 1 and not t.startswith("--")
                    and t[-1] in flags and j + 1 < len(words)):
                bodies.append(words[j + 1])
                j += 2
                continue
            if t.startswith("-"):
                j += 1
                continue
            operand = t != "-" and not _dev_stdin(t)
            break
        lang = b
    for w in bodies:
        if w is None:
            continue
        v = _rexpand(w, ctx, True, repl)
        if v is None and STATE.get("in_file"):
            # (0.18.3 round 2) in a script file, inline code that carries the
            # script's arguments (python3 -c "...'$3'...") is read by the
            # interpreter rules, as in 0.18.2
            continue
        if v is None:
            return ("the code given to %s is made when it runs (`%s`), which the guard "
                    "cannot read" % (b, _short(w.raw)))
        if v != w.val:
            k = _closed(keyword_hit, v, lang)
            if k:
                return "%s code contains %s" % (b, k)
    if bodies or operand or b in OTHER_INTERP:
        return None
    texts, why = _rtexts(c, ctx, b)
    return why


def _red(c, idx, b, ctx, depth, repl):
    texts, why = _rtexts(c, ctx, b)
    if why:
        return why
    for text in texts:
        r = _ed_hit(text, depth)
        if r:
            return r
    return None


def _rvim_stdin(c, idx, b, ctx, depth, repl):
    vals = [w.val for w in c.words[idx + 1:]]
    exmode = b == "ex" or any(re.fullmatch(r"-[sE]*[eE][sE]*", v) for v in vals)
    if not exmode:
        return None
    texts, why = _rtexts(c, ctx, b)
    if why:
        return why
    for text in texts:
        for line in text.split("\n"):
            r = _vim_body_hit(line, depth)
            if r:
                return r
    return None


def _rmake(c, idx, b, ctx, depth, repl):
    words, j, stdin = c.words, idx + 1, False
    while j < len(words):
        t, w = words[j].val, None
        if t in ("-f", "--file", "--makefile") and j + 1 < len(words):
            w, v = words[j + 1], words[j + 1].val
            j += 2
        elif t.startswith(("--file=", "--makefile=")):
            w, v = words[j], t.split("=", 1)[1]
            j += 1
        elif t.startswith("-f") and len(t) > 2:
            w, v = words[j], t[2:]
            j += 1
        else:
            j += 1
            continue
        if v == "-" or _dev_stdin(v):
            stdin = True
        elif _rw_built(w):
            return "make reads a makefile named by `%s`, which the guard cannot read" % _short(w.raw)
    if not stdin:
        return None
    texts, why = _rtexts(c, ctx, b)
    if why:
        return why
    for text in texts:
        r = _make_hit(text, depth)
        if r:
            return r
    return None


_VIMS = {"vi", "vim", "nvim", "ex", "view", "gvim", "mvim", "rvim", "rview", "evim",
         "gview", "vimdiff", "nvimdiff"}
_RCHECKS = {"eval": _reval, "trap": _rtrap, "alias": _ralias, "hash": _rhash,
            "source": _rsource, ".": _rsource, "ed": _red, "red": _red,
            "make": _rmake, "gmake": _rmake}
for _k in SHELLS:
    _RCHECKS[_k] = _rshell
for _k in list(PYTHONS) + list(E_FLAGS) + list(AWKS) + ["bun", "deno"]:
    _RCHECKS[_k] = _rinterp
for _k in _VIMS:
    _RCHECKS[_k] = _rvim_stdin


def _rword_code(w):
    """The shell's own ways of running a value as code."""
    if w.zqual:
        return "a zsh pattern in `%s` runs code (a glob qualifier)" % _short(w.raw)
    for kind, t in w.parts:
        if kind == "param" and (re.match(r"\$\{\([^)]*e", t) or t.endswith("@P}")
                                or t.startswith(("$~", "${~"))):
            return "`%s` expands a value as code or as a pattern" % _short(t)
    if _RL_NAMEMAP_RE.match(w.raw):
        return "`%s` points a command name at something else" % _short(w.raw)
    if re.search(r"glob_?subst", w.val, re.I):
        return "GLOB_SUBST makes every value a pattern, and a pattern can run code"
    return None


# (0.18.3 round 2) Commands that read a name with an array subscript and
# evaluate the subscript as arithmetic, where $( ) and backticks run.
_RL_SUBSCRIPT_HEADS = {"test", "[", "[[", "printf", "read", "declare", "typeset", "local",
                       "export", "readonly", "unset", "let", "mapfile", "readarray", "print",
                       "vared", "getopts", "wait", "set", "shift", "eval"}
_RL_SUBSCRIPT_RE = _Rx(r"\[[^\]]*(?:\$\(|`)")


_RL_SPLIT_VAL_RE = _Rx(r"[\s*?\[]")
_RL_INPLACE_HEADS = {"sed", "gsed", "perl", "ruby"}
_RL_FIND_ACTS = {"-delete", "-exec", "-execdir", "-ok", "-okdir"}


def _rw_unseen(w, ctx):
    """(0.18.3 round 5) A word that stands for words the command does not
    show: an unquoted $( ) or backticks, zsh's $=x, ${=x}, $~x or ${(…)x}, or
    an unquoted variable filled by read, mapfile, set -A and the like, set
    from a substitution, or set here to text holding a space or a pattern."""
    if w.split:
        return True
    if not w.bare:
        return False
    for kind, name in w.parts:
        if kind != "var":
            continue
        hit = ctx.splits.get(name)
        if hit is None:   # each name judged once
            hit = ctx.splits[name] = (
                name in ctx.filled or name in ctx.code
                or any(v is None or _RL_SPLIT_VAL_RE.search(v) is not None
                       for v in ctx.assign.get(name) or ()))
        if hit:
            return True
    return False


def _git_adds_paths(words):
    """(0.18.4) Where the `--` of a `git add … -- $FILES` or `git commit … --
    $FILES` in a shell file stands, or None. What comes after it is only ever a
    path, and neither command takes a page away, so a list there may be one the
    guard cannot see; every word before it is judged as before."""
    f = STATE.get("file")
    if not STATE.get("in_file") or f is None or f["lang"] not in ("shell", "unknown") or "--" not in words:
        return None
    i = 0
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in GIT_GLOBAL_ARG else 1
    k = words.index("--")
    if i >= k or words[i] not in ("add", "commit"):
        return None
    sub, i = words[i], i + 1
    while i < k:
        # `git commit -m -- $ARGS`: there the `--` is the message, and the rest
        # are options. So each word before it must be one known to stand alone
        if sub == "commit" and re.fullmatch(r"-[aqsv]*[mF]|--(?:message|file|author|date)", words[i]):
            i += 1
        elif not re.fullmatch(r"-[AfNuqv]+|--(?:all|force|intent-to-add|update|quiet|verbose)" if sub == "add" else
                              r"-[aqsv]+|--(?:quiet|verbose|all|only|include|signoff|no-edit|allow-empty|message=.*)",
                              words[i], re.S):
            return None
        i += 1
    return k if i == k else None


# (0.18.4) What a JavaScript file may hand the names it lists: programs that
# only read or show what they are given.
_LISTED_READERS = {"cat", "head", "tail", "wc", "grep", "egrep", "fgrep", "rg", "ls", "stat", "file", "basename",
                   "dirname", "echo", "printf", "test", "[", "shasum", "md5", "md5sum", "sha256sum", "cksum", "diff",
                   "cmp", "du", "realpath", "readlink", "jq", "ffprobe", "mdls", "open", "mkdir", "sleep", "kill",
                   "lsof", "ps", "which", "say"}
_GIT_READERS = {"log", "show", "diff", "status", "ls-files", "rev-parse", "blame", "cat-file", "rev-list", "add"}


def _git_only_reads(words):
    i = 0
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in GIT_GLOBAL_ARG else 1
    return i < len(words) and words[i] in _GIT_READERS and not any(w.startswith("--output") for w in words)


def _runseen(words, idx, b, ctx):
    """(0.18.3 round 5) The class behind `mv "$@"`: a program that moves,
    copies over, deletes or rewrites files, or git, handed a word the command
    does not show, in a wiki (a real one, or the recorded vault) only."""
    rest = words[idx + 1:]
    if STATE.get("code_listed") and any("__py_arg" in w.raw for w in rest) and not (
            b in _LISTED_READERS or b == "git" and _git_only_reads([w.raw for w in rest])):
        return ("%s is handed a name the script takes from a folder's list as it runs, and the guard "
                "cannot see that it is not a page" % b)
    if b in _RL_INPLACE_HEADS:
        if not any(re.match(r"-[a-zA-Z]*i", w.val) or w.val.startswith("--in-place")
                   for w in rest):
            return None
    elif b in ("find", "gfind"):
        if not any(w.val in _RL_FIND_ACTS for w in rest):
            return None
    elif b != "git" and b not in _UNSEEN_MOVERS and b not in _LATER_NEVER:
        return None
    k = _git_adds_paths([w.val for w in rest]) if b == "git" else None
    if k is not None:
        rest = rest[:k]
    if not any(_rw_unseen(w, ctx) for w in rest) or not _in_vault_context():
        return None
    if b == "git":
        i = 0
        while i < len(rest):
            v = rest[i].val
            if v in GIT_GLOBAL_ARG:
                i += 2
                continue
            if v.startswith("-") and not _rw_unseen(rest[i], ctx):
                i += 1
                continue
            break
        if i >= len(rest):
            return None
        if _rw_unseen(rest[i], ctx):
            return ("git's subcommand is %s, a value the command does not show, so the guard "
                    "cannot see what git does" % _short(rest[i].raw))
        sub = rest[i].val
        if sub in _GIT_SEEN_OK:
            return None
        rest = rest[i + 1:]
    for w in rest:
        if _rw_unseen(w, ctx):
            return ("%s is handed %s, a list of words the command does not show, so the "
                    "guard cannot see what it moves, copies over, deletes or rewrites"
                    % (b, _short(w.raw)))
    return None


def _rcheck(c, ctx, depth):
    for w in c.words:
        r = _rword_code(w)
        if r:
            return r
    if c.words:
        first = norm_head(c.words[0].val)
        if (first in _RL_SUBSCRIPT_HEADS or c.words[0].raw == "[[" or c.words[0].arith) and any(
                _RL_SUBSCRIPT_RE.search(w.val) for w in c.words):
            return ("an array subscript holding $( ) or backticks is evaluated, and runs "
                    "them; spell the index out")
        k = 0
        while k < len(c.words) and _RL_ASSIGN_RE.match(c.words[k].raw):
            k += 1
        if k < len(c.words) and c.words[k].val in ("foreach", "select", "always", "end"):
            return ("`%s` is a shell form the guard does not read; write the loop with "
                    "for … do … done" % c.words[k].val)
    idx, b, head, rest = _rlocate(c)
    if (idx is None or idx < 0) and c.words:
        # a bare `parallel` (peel() reads it as running echo) runs its input lines
        r = _rparallel(c, len(c.words) - 1, ctx, depth)
        if r:
            return r
    if idx is None:
        return None
    if idx < 0:
        if re.search(r"[$`*?\[]", head) or _RL_BRACE_RE.search(head):
            return BUILT_NAME_MSG % _short(head)
        # a shell found inside a string (env -S 'bash'): one that reads its
        # code from input must be given text the guard can read
        if ((b in SHELLS or b in ("source", ".")) and not ctx.lenient
                and not any(t.startswith("-") and "c" in t[1:] for t in rest)
                and all(t.startswith("-") or _dev_stdin(t) for t in rest)):
            texts, why = _rtexts(c, ctx, b)
            if why:
                return why
            for text in texts:
                r = scan_command(text, depth + 1)
                if r:
                    return "code fed to %s: %s" % (b, r)
        return None
    words = c.words
    r = _rlater_never(words, idx, b)
    if r:
        return r
    r = _runseen(words, idx, b, ctx)
    if r:
        return r
    repl = _rrepl(words, idx)
    cw = words[idx]
    r = _rparallel(c, idx, ctx, depth)
    if r:
        return r
    single = (len(cw.parts) == 1 and cw.parts[0][0] == "var"
              and ctx.value(cw.parts[0][1]) is not None)
    if (not single and len(cw.parts) == 2 and cw.parts[0][0] == "var"
            and cw.parts[1][0] == "lit" and _RL_DIR_TOOL_RE.fullmatch(cw.parts[1][1])
            and norm_head(cw.parts[1][1]) not in _RL_NEVER_PROGS):
        # "$dir/generate_keys", $HOME/bin/tool: one variable and a literal
        # program name after the last slash, which the rules below read as the
        # program, as they read any path; never a never-list program this way.
        # The folder is the session's own (not set in this command), or a
        # literal set once here, or (in a script file) anything quoted.
        name = cw.parts[0][1]
        set_here = name in ctx.assign or name in ctx.settable
        single = ((not set_here and (not cw.bare or name in _RL_ENV_DIRS))
                  or (set_here and ctx.value(name) is not None)
                  or (bool(STATE.get("in_file")) and not cw.bare))
    if STATE.get("in_file") and not single and len(cw.parts) == 1:
        # in a script file, "$@", "$1" and "${list[@]}" as the program are the
        # ordinary wrapper idioms (Homebrew's own brew runs
        # `env -i "${FILTERED_ENV[@]}" /bin/bash ...`): read as files always were
        kind, v = cw.parts[0]
        single = ((kind == "var" and re.fullmatch(r"[@*]|\d+", v) is not None) or
                  (kind == "param" and re.fullmatch(r"\$\{(?:[@*]|\d+|[A-Za-z_]\w*\[[@*]\])\}", v)
                   is not None))
    if ctx.lenient and not single:
        single = (sum(1 for p in cw.parts if p[0] == "var") == 1
                  and all(p[0] in ("var", "lit") for p in cw.parts) and not cw.doubt
                  and not _RL_GLOB_RE.search(cw.unq) and not _RL_BRACE_RE.search(cw.unq))
    if (_rw_nonliteral(cw) and not single) or any(r in cw.val for r in repl):
        return BUILT_NAME_MSG % _short(cw.raw)
    if b == "emulate" and any(w.val in ("sh", "ksh", "bash") for w in words[idx + 1:]):
        return "emulate sh makes every value a pattern, and a pattern can run code"
    r = _rpath(c, idx, cw, ctx, depth)
    if r:
        return r
    if b in ("find", "gfind"):
        r = _rfind_exec(c, idx, ctx, depth)
        if r:
            return r
    if ctx.lenient and b not in ("ed", "red", "make", "gmake") and b not in _VIMS:
        return None
    fn = _RCHECKS.get(b)
    return fn(c, idx, b, ctx, depth, repl) if fn else None


def _rfind_exec(c, idx, ctx, depth):
    """The command after find's -exec (to its ; or +) is read as a command of
    its own, with {} standing for a file name the guard never sees."""
    words, k = c.words, idx + 1
    while k < len(words):
        if words[k].val in ("-exec", "-execdir", "-ok", "-okdir"):
            j = k + 1
            while j < len(words) and words[j].val not in (";", "+"):
                j += 1
            sub = _RC()
            sub.words = words[k + 1:j]
            if sub.words:
                if "{}" in sub.words[0].val:
                    return "find %s runs a program the guard cannot name ({})" % words[k].val
                r = _rcheck(sub, ctx, depth)
                if r:
                    return "find %s: %s" % (words[k].val, r)
            k = j
        k += 1
    return None


def _rparallel(c, idx, ctx, depth):
    """GNU parallel runs its input lines, or its ::: arguments, as commands
    when it is given no command of its own."""
    words = c.words
    for k in range(idx + 1):
        if norm_head(words[k].val) != "parallel":
            continue
        j = k + 1
        while j < len(words) and words[j].val.startswith("-") and words[j].val not in (
                ":::", "::::", ":::+", "::::+"):
            j += 1
        if j < len(words) and words[j].val not in (":::", "::::", ":::+", "::::+"):
            return None   # a command of its own, read as the command word
        if j >= len(words):
            texts, why = _rtexts(c, ctx, "parallel")
            if why:
                return why
        else:
            texts = []
            for w in words[j + 1:]:
                v = _rexpand(w, ctx, False)
                if v is None:
                    return "parallel runs commands made when it runs (`%s`)" % _short(w.raw)
                texts.append(v)
        for text in texts:
            r = scan_command(text, depth + 1)
            if r:
                return "parallel runs: %s" % r
        return None
    return None


def _rat(c, idx, b, ctx, depth, repl):
    """at and batch run the shell code they are given, later."""
    vals = [w.val for w in c.words[idx + 1:]]
    for k, v in enumerate(vals):
        if v == "-f" and k + 1 < len(vals):
            return scan_file(vals[k + 1], "shell", depth)
    if any(v in ("-l", "-r", "-c", "-d") for v in vals):
        return None
    texts, why = _rtexts(c, ctx, b)
    if why:
        return why
    for text in texts:
        r = scan_command(text, depth + 1)
        if r:
            return "%s is given: %s" % (b, r)
    return None


_RCHECKS["at"] = _RCHECKS["batch"] = _rat


def _rpath(c, idx, cw, ctx, depth):
    """(0.18.3) A PATH set in the same command changes which file a plain
    name runs: a name found first in a folder the command added is read as
    the script file it is."""
    vals = ctx.assign.get("PATH")
    if not vals or "/" in cw.val or STATE.get("in_file") or cw.val in _RL_BUILTINS:
        # a script file setting PATH for its own tools is read as script
        # files always were (Homebrew's own `brew` does this)
        return None
    if None in vals or "PATH" in ctx.settable:
        return "PATH is changed by a value made when it runs, so the guard cannot know what `%s` runs" % (
            _short(cw.val))
    known = set(os.environ.get("PATH", "").split(":"))
    for val in vals:
        for d in os.path.expandvars(val).split(":"):
            if not d or d in known:
                continue
            cand = os.path.join(d, cw.val)
            if resolve(cand) and os.path.isfile(resolve(cand)):
                return scan_file(cand, "shell", depth)
    return None


def _rrepl(words, idx):
    """The replacement strings of an xargs or parallel before the command:
    a word holding one is filled in with input the guard never sees."""
    out = []
    for k in range(idx):
        h = norm_head(words[k].val)
        if h not in ("xargs", "parallel"):
            continue
        if h == "parallel":
            out.append("{}")
        j = k + 1
        while j < idx and words[j].val.startswith("-"):
            v = words[j].val
            if v in ("-I", "-J", "--replace") and j + 1 < idx:
                out.append(words[j + 1].val)
                j += 2
                continue
            if v.startswith("--replace="):
                out.append(v.split("=", 1)[1] or "{}")
            elif v.startswith(("-I", "-J")):
                out.append(v[2:])
            elif v.startswith("-i"):
                out.append(v[2:] or "{}")
            j += 1
    return tuple(r for r in out if r)


def raw_check(text, depth):
    """(0.18.3) Reason string if the command, read as the shell reads it, runs
    something the guard cannot read (see `built words` above)."""
    if STATE.get("raw_off"):
        return None
    lx = _RLex(text)
    toks, _ = lx.lex(0, None)
    groups = [_rbuild(toks, [])]
    if lx.doubt and not STATE.get("in_file"):
        # (0.18.3 round 2) Text the reader cannot close, or reads two ways
        # (bash and zsh disagreeing), is refused: the guard cannot know which
        # reading the shell will run.
        return ("the guard cannot read this command the way the shell will (an unclosed "
                "quote, bracket or substitution, or text bash and zsh read differently); "
                "write it plainly")
    if lx.doubt:
        # Text the reader could not close: every line is also read on its own.
        for line in text.split("\n"):
            if line.strip():
                groups.append(_rbuild(_RLex(line).lex(0, None)[0], []))
    # In a script file the reading is the one script files have always had for
    # a shell-out: a program named by one variable ($engine, "$tool"), and code
    # fed to a shell, eval or source, count only when the file also names a
    # never-list word. A substitution, a joined or patterned name and a glob
    # qualifier count everywhere.
    f = STATE.get("file")
    # the script's own words count, not those it is handed: `log.sh "take the
    # trash out"` holds no never-list word
    own = f.get("own") if f is not None else None
    lenient = bool(STATE.get("in_file")) and not FILE_DELETER_RE.search(own or text)
    for cmds in groups:
        ctx = _RCtx(cmds, text)
        ctx.lenient = lenient
        for name in (() if lenient else ctx.code):
            if len(re.findall(r"(?<![\w])" + re.escape(name) + r"(?!\w)", text)) > 1:
                return ("the value of %s holds a command substitution and is used again, "
                        "where the shell may run it" % name)
        for c in cmds:
            if over_time():
                return ("this command takes longer to check than the guard is given; "
                        "split it into smaller commands")
            r = _rcheck(c, ctx, depth)
            if r:
                return r
    return None


# ---------------------------------------------------------------- page editors
# (0.18.3) In-place editors on a page. `: > page`, cp /dev/null and truncate
# were refused while `sed -i '' -e d page`, `perl -pi -e '$_=""' page`, `ex -s
# -c '%d' -c wq page` and `vim -es -c 'g/^/d' -c wq page` emptied it. Pages
# change through your file-editing tool, so these are refused on any content path;
# on files outside the wiki they run as before.
INPLACE_MSG = ("%s edits %s in place; pages change through your file-editing tool, not "
               "sed -i, perl -i, ex, vim or ed")


def _vim_words(text):
    return [p for p in re.split(r"[\s|]+", text) if p and not p.startswith(("-", "+"))]


_UNKNOWN_PATH_RE = _Rx(r"[*?\[\]{}$`]|^~[+-](?:/|$)|^\{\}$")
_FILE_VAR_PATH_RE = _Rx(r"\$\{?[A-Za-z_]\w*\}?(?:/[^*?\[\]{}$`]*)?")


def _page_target(t):
    """(0.18.3 round 2) A path an in-place editor would change: a page, or
    any path under a content folder or naming a content file, whether or not
    it exists yet, compared with the guard's case and Unicode folding."""
    if is_content_path(t):
        return True
    r = resolve(t)
    if not r:
        return False
    roots = []
    vault = STATE.get("vault")
    if vault and vault != NO_VAULT:
        roots.append(vault)
    k = known_root_of(r)
    if k:
        roots.append(k)
    return any(_under_content(r, v) or _under_content(_real(r), _real(v)) for v in roots)


def _in_vault_context():
    """True when the command runs inside a wiki, where a file an editor is
    handed by a pattern, a variable or another program may be a page."""
    cwd, vault = STATE.get("cwd"), STATE.get("vault")
    if not cwd:
        return True
    # (0.18.3 round 4) a real wiki only: find_vault falls back to the git root
    # or the folder itself, and an ordinary repository is not a wiki
    if vault and vault != NO_VAULT and in_root(cwd, vault) and _is_real_wiki(vault):
        return True
    return known_root_of(cwd) is not None


_FOR_LIST_RE = _Rx(r"(?:^|(?<=[\s;&|(]))for\s+([A-Za-z_]\w*)\s+in\s+([^;\n&|()<>`$]*?)\s*[;\n]\s*do\b")
_LOOP_REF_RE = _Rx(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))")


def _loop_var_outside(t):
    """(0.18.3 round 4) `$f` where the command's own `for f in /tmp/*.txt` gives
    f only words whose fixed folder is outside the wiki: such a loop is not
    handed a page. A variable also set another way is not read this way."""
    m = _LOOP_REF_RE.fullmatch(t or "")
    if not m:
        return False
    name = m.group(1) or m.group(2)
    words = (STATE.get("loopvals") or {}).get(name)
    if not words or name in (STATE.get("assigns") or {}):
        return False
    vault = STATE.get("vault")
    for w in words:
        w = w.strip("\"'")
        g = _DEST_PATTERN_RE.search(w)
        fixed = w[:g.start()] if g else w
        if "/" not in fixed:
            return False
        base = fixed.rsplit("/", 1)[0] or "/"
        r = resolve(base)
        if not r:
            return False
        r = _real(os.path.normpath(r))
        if ((vault and vault != NO_VAULT and in_root(r, _real(vault))) or known_root_of(r)
                or is_protected(base) or _in_history(r)):
            return False
    return True


def _git_or_history_file(t):
    """A file inside a real wiki's .git (or a known root's), or in the history
    copy: emptying one loses the wiki's history."""
    try:
        if _in_history(t):
            return True
        vault = STATE.get("vault")
        if not (vault and vault != NO_VAULT and _is_real_wiki(vault)):
            vault = None
        r = resolve(t)
        if r is None:
            return False
        roots = [v for v in (vault, known_root_of(r)) if v]
        ps = {_fold(os.path.normpath(r)), _fold(_real(r))}
        for v in roots:
            for vv in {_fold(os.path.normpath(v)).rstrip("/"), _fold(_real(v)).rstrip("/")}:
                if any(_git_store_part(p, vv) == "inside" for p in ps):
                    return True
    except Exception:
        return False
    return False


# (0.18.3 round 4) The history copy's restore leaves two hidden folders
# beside the wiki's .git: `.git-set-aside-<when>`, the damaged history kept
# on purpose, and `.git-restoring-<when>`, a half-made rebuild. Each is a git
# store and is protected as .git is: by name, in a real wiki or known root.
_GIT_STORE_RE = _Rx(r"\.git(?:-set-aside-[^/]*|-restoring-[^/]*)?\Z", re.I)


def _git_store_part(p, vv):
    """'folder' when p is the wiki vv's .git or a set-aside or restoring
    folder beside it, 'inside' when p is under one of them, else None."""
    if not p.startswith(vv + "/"):
        return None
    rel = p[len(vv) + 1:]
    first, _, more = rel.partition("/")
    if not _GIT_STORE_RE.match(first):
        return None
    return "inside" if more else "folder"


def _git_store_folder(t):
    """The wiki's .git, or a set-aside or restoring folder beside it, named
    as a whole (a real wiki or a known root), else None."""
    try:
        vault = STATE.get("vault")
        if not (vault and vault != NO_VAULT and _is_real_wiki(vault)):
            vault = None
        r = resolve(t)
        if r is None:
            return None
        roots = [v for v in (vault, known_root_of(r)) if v]
        ps = {_fold(os.path.normpath(r)), _fold(_real(r))}
        for v in roots:
            for vv in {_fold(os.path.normpath(v)).rstrip("/"), _fold(_real(v)).rstrip("/")}:
                if any(_git_store_part(p, vv) == "folder" for p in ps):
                    return t
    except Exception:
        return None
    return None


def rule_git_store_move(b, rest):
    """(0.18.3 round 4) mv of the wiki's .git, or of a set-aside or restoring
    folder, even within the wiki: git, and the restore, find each by its name
    and place, so a move hides the history it holds."""
    h = norm_head(b)
    if h not in ("mv", "gmv", "cp", "gcp", "rsync", "install", "ginstall", "ln", "gln"):
        return None
    args = [t for t in rest if not t.startswith("-")]
    target_opt = any(t in ("-t", "--target-directory") or t.startswith("--target-directory=")
                     for t in rest)
    sources = args if target_opt else args[:-1]
    if h in ("mv", "gmv"):
        for t in sources:
            if _git_store_folder(t):
                return ("mv moves %s, a store of the wiki's history, away from where git and "
                        "the restore look for it" % t)
    # a copy into one of them writes over the refs and objects it holds
    dests = [t.split("=", 1)[1] for t in rest if t.startswith("--target-directory=")]
    if target_opt:
        for k, t in enumerate(rest[:-1]):
            if t in ("-t", "--target-directory"):
                dests.append(rest[k + 1])
    elif len(args) >= 2:
        dests.append(args[-1])
    for t in dests:
        if _git_store_folder(t) or _git_or_history_file(t):
            return ("%s writes into %s, a store of the wiki's history" % (h, t))
    return None


def _is_real_wiki(folder):
    """A folder holding an instruction file and a wiki/ folder, or a known root."""
    try:
        if known_root_of(folder) is not None:
            return True
        return (any(os.path.isfile(os.path.join(folder, f)) for f in INSTRUCTION_FILES)
                and os.path.isdir(os.path.join(folder, "wiki")))
    except Exception:
        return True


def _unknown_path(t):
    return bool(_UNKNOWN_PATH_RE.search(t)) or resolve(t) is None


_DEST_PATTERN_RE = _Rx(r"[*?\[\]`]")
_DEST_UNKNOWN_RE = _Rx(r"[*?\[\]`$]")
_MKTEMP_VALUE_RE = _Rx(
    r"\$\(\s*(?:/usr/bin/)?mktemp(?:\s+-[A-Za-z]+)*"
    r"(?:\s+(?:/tmp/|/private/tmp/|\$TMPDIR/|\$\{TMPDIR\}/)?[\w.\-]*)?\s*\)")
_MKTEMP_ASSIGN_RE = _Rx(
    r"(?:^|(?<=[\s;&|(]))([A-Za-z_]\w*)=\"?(\$\(\s*(?:/usr/bin/)?mktemp"
    r"(?:\s+-[A-Za-z]+)*(?:\s+(?:/tmp/|/private/tmp/|\$TMPDIR/|\$\{TMPDIR\}/)?"
    r"[\w.\-]*)?\s*\))")


_DATE_ASSIGN_RE = _Rx(
    r"(?:^|(?<=[\s;&|(]))([A-Za-z_]\w*)=\"?(\$\(\s*(?:/bin/)?date(?:\s+[^()`$;|&<>]*)?\))")
_DATE_SUB_RE = _Rx(r"\$\(\s*(?:/bin/)?date(?:\s+[^()`$;|&<>]*)?\)")


def is_content_or_folder(prefix):
    """True when a path's literal beginning (`wiki/`, `raw/notes-`) lies in a
    content folder of a wiki."""
    folder = prefix.rsplit("/", 1)[0] if "/" in prefix else ""
    return bool(folder) and _wiki_material(folder)


def _dest_unplaced(dest):
    """(0.18.3 round 3) A destination the guard cannot place, where it may be
    a page: a pattern (`wiki/Inde?.md`, `.git/[H]EAD`), a variable it cannot
    read (`${PWD%/}/wiki/A.md`, `"$(printf …)"`) or `~+`, when the command
    runs in a wiki, or when what comes before the unknown part is in one or
    is one of the guard's own folders. A delete with such a target was
    already refused; a write over one now is too. A variable holding
    `$(mktemp)` is a temporary file and is placed."""
    if not dest:
        return False
    assigns = dict(STATE.get("assigns") or {})
    for k, v in list(assigns.items()):
        if _MKTEMP_VALUE_RE.fullmatch(v.strip("\"'")):
            assigns[k] = "/tmp/mktemp"
    placed = None if _DEST_PATTERN_RE.search(dest) else resolve(dest, assigns)
    if placed is None and not _DEST_PATTERN_RE.search(_DATE_SUB_RE.sub("", dest)):
        # (0.18.4) today's daily note: a name with the date in it, written out
        # or through a variable, is placed by its folder. In a content folder
        # it may be a page that is there already
        for k, v in list(assigns.items()):
            assigns[k] = _DATE_SUB_RE.sub("0000-00-00", v).strip("\"'")
        dated = _DATE_SUB_RE.sub("0000-00-00", dest)
        for _ in range(4):
            dated = _with_known(dated, assigns)
        dated = resolve(dated)
        if dated is not None and "0000-00-00" in dated and is_content_or_folder(dated):
            return True
    if placed is not None:
        # a variable set to a page earlier in the command is that page
        return "$" in dest and is_content_path(placed)
    if STATE.get("in_file") and not _DEST_PATTERN_RE.search(dest) and "$(" not in dest:
        return False   # a script file's own variables, read as files always were
    if not STATE.get("cwd") and not _DEST_UNKNOWN_RE.search(dest) and not dest.startswith("~"):
        # (0.18.3 round 5) no folder given: a plain relative name is left
        # unplaced for want of the folder, not because it is a pattern or a
        # value; the rules that read names (wiki/A.md is a page) judge it
        return False
    if _in_vault_context():
        return True
    m = _DEST_UNKNOWN_RE.search(dest)
    prefix = dest[:m.start()] if m else dest
    if "/" not in prefix:
        return False
    base = prefix.rsplit("/", 1)[0] or "/"
    r = resolve(base)
    if not r:
        return False
    vault = STATE.get("vault")
    return bool((vault and vault != NO_VAULT and in_root(r, vault)) or known_root_of(r)
                or is_protected(base))


DEST_UNPLACED_MSG = ("%s writes over %s, a destination the guard cannot place (a pattern or a "
                     "value only known when it runs), where it may be a page; name the file")


def _inplace_files(b, rest):
    """(hit, files): whether the command edits in place, and the files it
    is handed (None when it is handed them by another program)."""
    files, hit, i, n = [], None, 0, len(rest)
    if b in ("sed", "gsed"):
        script_given = any(t in ("-e", "-f", "--expression", "--file") or
                           t.startswith(("--expression=", "--file=")) or
                           (t.startswith("-") and not t.startswith("--") and
                            re.search(r"[ef]", t[1:]))
                           for t in rest)
        have_script = script_given
        while i < n:
            t = rest[i]
            if t == "--":
                files.extend(rest[i + 1:])
                break
            if t.startswith("--in-place"):
                hit = "sed -i"
            elif t in ("-e", "-f", "--expression", "--file"):
                i += 2
                continue
            elif t.startswith("-") and not t.startswith("--") and len(t) > 1:
                cl = t[1:]
                for k, ch in enumerate(cl):
                    if ch in "iI":
                        hit = "sed -i"
                        # BSD sed: -i takes the next word as its suffix
                        if (b == "sed" and k == len(cl) - 1 and i + 1 < n
                                and (rest[i + 1] == "" or rest[i + 1].startswith("."))):
                            i += 1
                        break
                    if ch in "ef":
                        break
            elif not t.startswith("-"):
                if not have_script:
                    have_script = True
                else:
                    files.append(t)
            i += 1
        return hit, files
    if b in ("perl", "ruby"):
        body_seen = False
        while i < n:
            t = rest[i]
            if t == "--":
                files.extend(rest[i + 1:])
                break
            if t.startswith("-") and not t.startswith("--") and len(t) > 1:
                cl, k, takes = t[1:], 0, False
                while k < len(cl):
                    ch = cl[k]
                    if ch == "i":
                        hit = b + " -i"
                        break   # the rest of the cluster is the suffix
                    if b == "perl" and ch in "0l":
                        k += 1
                        while k < len(cl) and cl[k] in "0123456789abcdefxABCDEF":
                            k += 1
                        continue
                    if ch in ("eE" if b == "perl" else "e"):
                        takes = k == len(cl) - 1
                        body_seen = True
                        break
                    if ch in ("MmIdDxCVF" if b == "perl" else "IrECFWxKT0"):
                        break
                    k += 1
                if takes and i + 1 < n:
                    if re.search(r"\$\^I\b|\$-i\b|\$INPLACE_EDIT", rest[i + 1]):
                        hit = b + " -i"
                    i += 2
                    continue
            elif not t.startswith("-"):
                if not body_seen:
                    body_seen = True   # the script file
                else:
                    files.append(t)
            i += 1
        return hit, files
    if b in AWKS:
        prog = None
        while i < n:
            t = rest[i]
            if (t in ("-i", "--include") and i + 1 < n and rest[i + 1].startswith("inplace")) \
                    or t in ("-iinplace", "--include=inplace"):
                hit = b + " -i inplace"
                i += 2 if t in ("-i", "--include") else 1
                continue
            if t in ("-f", "-v", "-F") and i + 1 < n:
                if t == "-f":
                    prog = ""
                i += 2
                continue
            if not t.startswith("-"):
                if prog is None:
                    prog = t
                    if re.search(r">\s*FILENAME\b", t):
                        hit = b + " print > FILENAME"
                else:
                    files.append(t)
            i += 1
        return hit, files
    if b in _VIMS or b in ("ed", "red"):
        hit = b
        while i < n:
            t = rest[i]
            if t in ("-c", "--cmd", "-S", "-u", "-U", "-w", "-W", "-T", "-i", "-t", "-q",
                     "-r", "--servername", "--remote") and i + 1 < n:
                i += 2
                continue
            if t == "-s" and b not in ("ex", "ed", "red") and i + 1 < n and not any(
                    re.fullmatch(r"-[sE]*[eE][sE]*", x) for x in rest):
                i += 2
                continue
            if not t.startswith(("-", "+")):
                files.append(t)
            i += 1
        return hit, files
    if b == "emacs" and any(t in ("--batch", "-batch", "--script", "-script") for t in rest):
        return "emacs --batch", [t for t in rest if not t.startswith("-") and not t.startswith("(")]
    if b == "sponge" and not any(_cluster_has(t, "a", "") for t in rest):
        return "sponge", [t for t in rest if not t.startswith("-")]
    return None, []


_EMACS_WRITE_RE = _Rx(
    r"\((?:delete-file|delete-directory|write-region|write-file|rename-file|copy-file|"
    r"make-symbolic-link|shell-command|call-process|process-file|start-process|"
    r"make-process|start-file-process|save-buffer|set-file-modes|f-delete|f-write)\b")


def rule_inplace(b, rest, toks=()):
    hit, files = _inplace_files(b, rest)
    if b == "emacs" and hit:
        for t in rest:
            if _EMACS_WRITE_RE.search(t):
                return "emacs --batch is given code that writes, moves or deletes files (`%s`)" % (
                    _short(t))
    if b in ("sed", "gsed") and not hit:
        # sed's own w command, and the s///w flag, write (and empty) the file
        # they name, in any spelling: `w file`, `wfile`, `s/a/b/gw file`
        for t in rest:
            body = t
            for pre in ("--expression=", "-e"):
                if body.startswith(pre) and body != pre:
                    body = body[len(pre):]
            for m in re.finditer(r"[wW]\s*([^\s;}]+)", body):
                p = m.group(1)
                if _page_target(p):
                    return "a sed program writes over %s" % p
    if not hit:
        return None
    for t in files:
        if b in _VIMS and t.startswith("+"):
            continue
        if _page_target(t):
            return INPLACE_MSG % (hit, t)
        if _git_or_history_file(t):
            return "%s edits %s in place, part of the wiki's history" % (hit, t)
        if (_unknown_path(t) and _in_vault_context()
                and not (STATE.get("in_file") and _FILE_VAR_PATH_RE.fullmatch(t))
                and not _loop_var_outside(t)):
            # (in a script file a path held in one of its variables,
            # sed -i '' … "$plist", is read as files always were)
            return (INPLACE_MSG % (hit, "`%s`" % t)
                    + " (a file named by a pattern, a variable or another program, in the wiki)")
        if b in _VIMS and re.search(r"\s", t):
            for p in _vim_words(t):
                if _page_target(p):
                    return INPLACE_MSG % (hit, p)
    for t in rest:
        if b in _VIMS and t.startswith("+") and len(t) > 1:
            for p in _vim_words(t[1:]):
                if _page_target(p):
                    return INPLACE_MSG % (hit, p)
    fed = any(norm_head(w) in ("xargs", "parallel", "find", "gfind", "fd") for w in toks)
    if (not files and fed and b not in _VIMS and b not in ("ed", "red", "emacs")
            and _in_vault_context()):
        return ("%s edits in place the files another program hands it, in the wiki; pages "
                "change through your file-editing tool" % hit)
    return None


# (0.18.3) vim, vi, nvim and ex run a shell command from `!cmd`, `r !cmd`,
# `w !cmd` and a filtered range (`%!cmd`), and run other code from :execute,
# :python and kin, :source, and functions such as system() and delete().
_VIM_RANGE_RE = _Rx(
    r"^(?:[%.$\d,;+\-]|'[a-z<>]|/(?:[^/\\]|\\.)*/|\?(?:[^?\\]|\\.)*\?|\s)*")
_VIM_CODE_RE = _Rx(
    r"^(?:exe(?:c(?:ute)?)?|py(?:thon)?3?|pyx|pythonx|py3?f(?:ile)?|pyxf(?:ile)?|py3?do|"
    r"pyxdo|lua(?:do|file)?|perl(?:do)?|rub(?:y|ydo|yfile)?|tcl(?:do|file)?|"
    r"mz(?:scheme|f(?:ile)?)?|so(?:urce)?|ru(?:ntime)?|sh(?:ell)?|te(?:rm(?:inal)?)?|"
    r"l?mak(?:e)?|l?gr(?:ep)?|l?grepa(?:dd)?|redi(?:r)?|[sl]?cs(?:cope)?|norm(?:al)?)\b!?")
_VIM_FUNC_RE = _Rx(
    r"\b(?:system|systemlist|delete|rename|writefile|job_start|jobstart|termopen|"
    r"term_start|libcall|libcallnr|execute|feedkeys|luaeval|py3eval|pyeval|pyxeval|"
    r"perleval|rubyeval|eval)\s*\(")
_VIM_SET_RE = _Rx(
    r"^(?:se(?:t)?|setl(?:ocal)?|setg(?:lobal)?|let)\b.*\b&?(?:mp|makeprg|gp|grepprg|sh|"
    r"shell|shcf|shellcmdflag|ep|equalprg|fp|formatprg|kp|keywordprg|sxq|shellxquote|"
    r"pex|patchexpr|dex|diffexpr|ccv|charconvert|fex|formatexpr|inex|includeexpr|"
    r"inde|indentexpr|fde|foldexpr)\s*[+^-]?=")


def _vim_norm(piece):
    s = piece.strip().lstrip(":").strip()
    s = re.sub(r"^sil(?:ent)?!?\s*", "", s)
    s = _VIM_RANGE_RE.sub("", s, count=1).lstrip(":").strip()
    return s


def _vim_pieces(body):
    parts = re.split(r"(?<!\\)\|", body)
    out, k = [], 0
    while k < len(parts):
        s = _vim_norm(parts[k])
        if (s.startswith("!") or re.match(r"(?:r(?:ead)?|w(?:rite)?)\s+!", s)
                or re.match(r"(?:g(?:lobal)?!?|v(?:global)?|norm(?:al)?!?)(?:\b|[^\w\s])", s)):
            out.append("|".join(parts[k:]))
            break
        out.append(parts[k])
        k += 1
    return out


def _vim_body_hit(body, depth, n=0):
    if n > 4:
        return "vim commands nest deeper than the guard reads"
    for piece in _vim_pieces(body):
        s = _vim_norm(piece)
        if not s or s.startswith('"'):
            continue
        m = re.match(r"(?:(?:r(?:ead)?|w(?:rite)?)\s+)?!(.*)$", s, re.S)
        if m:
            r = scan_command(m.group(1), depth + 1)
            if r:
                return "vim runs a shell command: %s" % r
            continue
        g = re.match(r"(?:g(?:lobal)?!?|v(?:global)?)\s*([^\w\s\\|\"])((?:\\.|(?!\1).)*)\1(.*)$",
                     s, re.S)
        if g:
            r = _vim_body_hit(g.group(3), depth, n + 1)
            if r:
                return r
            continue
        if _VIM_CODE_RE.match(s) or _VIM_FUNC_RE.search(s) or _VIM_SET_RE.match(s):
            return "vim runs code the guard does not read (`%s`)" % _short(s)
    return None


_VIM_OPEN_RE = _Rx(
    r"^(?:e(?:d(?:it?)?)?|ar(?:gs?)?|arga(?:dd)?|argd(?:elete)?|n(?:ext?)?|vi(?:s(?:ual)?)?|"
    r"sp(?:l(?:it?)?)?|vs(?:p(?:l(?:it?)?)?)?|new|vne(?:w)?|tabe(?:d(?:it?)?)?|tabnew|"
    r"r(?:e(?:ad?)?)?|sav(?:eas?)?|w(?:r(?:i(?:te?)?)?)?|up(?:d(?:a(?:te?)?)?)?|x(?:it?)?|wq|"
    r"wqa(?:ll)?|xa(?:ll)?|fin(?:d)?|bad(?:d)?|ba(?:lt)?|vimgrep|vim|so(?:urce)?|"
    r"cd|lcd|tcd|chd(?:ir)?|lch(?:dir)?)!?(?:\s+(.*))?$")
_VIM_EACH_RE = _Rx(r"^(?:argdo|bufdo|windo|tabdo|cdo|ldo|cfdo|lfdo)\b")


def _vim_open_hit(body):
    """(0.18.3 round 2) vim and ex told by a command to open, change folder
    to, or loop over files: a page, or a file named by a pattern or a
    variable inside the wiki, is refused as a file argument is."""
    for piece in re.split(r"(?<!\\)\|", body):
        s = _vim_norm(piece)
        if not s:
            continue
        if _VIM_EACH_RE.match(s):
            return "vim runs commands over a list of files (`%s`)" % _short(s)
        m = _VIM_OPEN_RE.match(s)
        if not m or not m.group(1):
            continue
        arg = m.group(1).strip()
        if re.match(r"(?:cd|lcd|tcd|chd|lch)", s):
            if _in_vault_context() or _page_target(arg) or _unknown_path(arg):
                return "vim changes folder (`%s`) before it edits" % _short(s)
            continue
        for p in _vim_words(arg):
            if _page_target(p):
                return INPLACE_MSG % ("vim", p)
            if (re.search(r"[*?\[\]{}$`%#~]|\*\*", p) or _unknown_path(p)) and _in_vault_context():
                return INPLACE_MSG % ("vim", "`%s`" % p) + " (a file named by a pattern or a variable, in the wiki)"
    return None


def rule_vim(b, rest, depth):
    if b not in _VIMS:
        return None
    for k, t in enumerate(rest):
        body = rest[k + 1] if t in ("-c", "--cmd") and k + 1 < len(rest) else (
            t[1:] if t.startswith("+") and len(t) > 1 else None)
        if body:
            r = _vim_open_hit(body)
            if r:
                return r
    bodies, files, i = [], [], 0
    exmode = b == "ex" or any(re.fullmatch(r"-[sE]*[eE][sE]*", t) for t in rest)
    while i < len(rest):
        t = rest[i]
        if t in ("-c", "--cmd") and i + 1 < len(rest):
            bodies.append(rest[i + 1])
            i += 2
            continue
        if t.startswith("+") and len(t) > 1:
            bodies.append(t[1:])
        elif t in ("-S", "-u", "-U") and i + 1 < len(rest):
            files.append(rest[i + 1])
            i += 2
            continue
        elif t.startswith("-S") and len(t) > 2:
            files.append(t[2:])
        elif t == "-s" and not exmode and i + 1 < len(rest):
            files.append(rest[i + 1])
            i += 2
            continue
        elif t in ("-w", "-W") and i + 1 < len(rest):
            if is_content_path(rest[i + 1]) or is_protected(rest[i + 1]):
                return "vim %s writes over %s" % (t, rest[i + 1])
            i += 2
            continue
        i += 1
    for body in bodies:
        r = _vim_body_hit(body, depth)
        if r:
            return r
    for f in files:
        if f.upper() in ("NONE", "NORC", "NOPLUGIN", "DEFAULTS"):
            continue
        text = _read_small(f)
        for line in (text or "").split("\n"):
            r = _vim_body_hit(line, depth)
            if r:
                return "vim script %s: %s" % (f, r)
    return None


_ED_ADDR_RE = _Rx(
    r"^(?:[\d.$,;%+\-^]|'[a-z]|/(?:[^/\\\n]|\\.)*/?|\?(?:[^?\\\n]|\\.)*\??|\s)*")


def _ed_hit(text, depth):
    """An ed script: `!cmd` (and e/r/w !cmd) runs a shell command; w and e
    on a page write or replace it."""
    for line in text.split("\n"):
        s = _ED_ADDR_RE.sub("", line.strip(), count=1)
        m = re.match(r"(?:[eErwW]\s*)?!(.*)$", s)
        if m:
            r = scan_command(m.group(1), depth + 1)
            if r:
                return "an ed line runs a shell command: %s" % r
            continue
        m = re.match(r"[eEwWf]\s+(\S.*)$", s)
        if m and is_content_path(m.group(1).strip()):
            return INPLACE_MSG % ("ed", m.group(1).strip())
    return None


# (0.18.3) make runs its recipes with the shell: a makefile named by -f, or
# read from stdin, is read for them as a script file is.
_MAKE_SHELL_RE = _Rx(
    r"^\s*(?:override\s+|export\s+)?(?:SHELL|\.SHELLFLAGS|MAKESHELL|\.RECIPEPREFIX)\s*[:+?!]?=")


def _make_inner(text, k):
    """Text inside the ( or { opened at text[k-1], up to its partner."""
    close = ")" if text[k - 1] == "(" else "}"
    depth, j = 1, k
    while j < len(text):
        if text[j] == text[k - 1]:
            depth += 1
        elif text[j] == close:
            depth -= 1
            if depth == 0:
                return text[k:j]
        j += 1
    return text[k:]


def _make_hit(text, depth):
    text = text.replace("\\\n", " ")
    if re.search(r"\$[({]eval\s", text):
        return "a makefile builds more makefile text when it runs ($(eval …))"
    for m in re.finditer(r"\$([({])shell\s", text):
        inner = _make_inner(text, m.start() + 2)[len("shell"):].strip()
        r = scan_command(inner.replace("$$", "$"), depth + 1)
        if r:
            return "a makefile's $(shell …) runs: %s" % r
    for line in text.split("\n"):
        if _MAKE_SHELL_RE.match(line):
            return "a makefile sets the shell make runs its recipes with"
        recipe = None
        if line.startswith("\t"):
            recipe = line[1:]
        elif (":" in line and ";" in line and not line.lstrip().startswith("#")
              and not re.match(r"\s*[\w.\-]+\s*[:+?!]?=", line)):
            head, _sep, tail = line.partition(";")
            if ":" in head:
                recipe = tail
        if recipe is None:
            continue
        r = scan_command(recipe.lstrip(" \t@+-").replace("$$", "$"), depth + 1)
        if r:
            return "a make recipe: %s" % r
    return None


def rule_make(b, rest, depth):
    if b not in ("make", "gmake"):
        return None
    i = 0
    while i < len(rest):
        t, f = rest[i], None
        if t in ("-f", "--file", "--makefile") and i + 1 < len(rest):
            f = rest[i + 1]
            i += 1
        elif t.startswith(("--file=", "--makefile=")):
            f = t.split("=", 1)[1]
        elif t.startswith("-f") and len(t) > 2:
            f = t[2:]
        elif t in ("--eval", "-E") and i + 1 < len(rest):
            r = _make_hit(rest[i + 1], depth)
            if r:
                return r
            i += 1
        elif t.startswith("--eval="):
            r = _make_hit(t.split("=", 1)[1], depth)
            if r:
                return r
        elif "=" in t and not t.startswith("-"):
            if _MAKE_SHELL_RE.match(t):
                return "make is told to run its recipes with another shell (%s)" % _short(t)
            r = _make_hit(t, depth) if re.search(r"\$[({](?:shell|eval)\s", t) else None
            if r:
                return r
        if f and f != "-" and not _dev_stdin(f):
            text = _read_small(f)
            r = _make_hit(text, depth) if text else None
            if r:
                return "makefile %s: %s" % (f, r)
        i += 1
    return None


# (0.18.3 round 2) Programs that run shell code handed to them in an
# argument: the code is read as shell when it is plain text, and refused
# when it is not.
def _carried(code, who, depth):
    if code is None:
        return None
    if re.search(r"\$\(|`", code):
        return ("%s is given shell code made when it runs (`%s`)%s" % (who, _short(code), INNER_FIRST))
    r = scan_command(code, depth + 1)
    return ("%s runs: %s" % (who, r)) if r else None


def _opt_values(rest, shorts, longs):
    """Values of options that carry a command: `-e CMD`, `--rsh=CMD`, `--rsh CMD`."""
    out, i = [], 0
    while i < len(rest):
        t = rest[i]
        if t in shorts or t in longs:
            if i + 1 < len(rest):
                out.append(rest[i + 1])
            i += 2
            continue
        for lg in longs:
            if t.startswith(lg + "="):
                out.append(t.split("=", 1)[1])
        i += 1
    return out


_TMUX_RUNS = {"new", "new-session", "new-window", "neww", "split-window", "splitw",
              "respawn-pane", "respawnp", "respawn-window", "respawnw", "run-shell", "run",
              "if-shell", "if", "display-popup", "popup", "pipe-pane", "pipep"}
_PWSH = {"pwsh", "powershell", "pwsh-preview"}
_LLDB_SHELL_RE = _Rx(r"\b(?:platform\s+shell|shell|script|command\s+script|"
                            r"process\s+launch|_regexp-shell)\b", re.I)


def rule_code_carriers(b, rest, seg, depth):
    if b in ("tcsh", "csh"):
        for k, t in enumerate(rest):
            if t.startswith("-") and "c" in t[1:] and k + 1 < len(rest):
                return _carried(rest[k + 1], b + " -c", depth)
        return None
    if b in _PWSH:
        if any(t.lower() in ("-c", "-command", "-encodedcommand", "-ec", "-e", "-file", "-f")
               for t in rest) or any(not t.startswith("-") for t in rest):
            return "PowerShell code is not read by the guard; run the plain commands instead"
        return None
    if b == "sqlite3":
        for k, t in enumerate(rest):
            s = t.strip()
            if re.match(r"\.(?:shell|system)\b", s):
                return _carried(s.split(None, 1)[1] if len(s.split(None, 1)) > 1 else "",
                                "sqlite3 " + s.split()[0], depth)
            if re.match(r"\.(?:output|once)\b", s) and "|" in s:
                return _carried(s.split("|", 1)[1], "sqlite3 .output |", depth)
            if re.search(r"(?m)^\s*\.(?:shell|system)\b", t):
                return "sqlite3 is given a .shell or .system line"
        return None
    if b == "expect":
        for k, t in enumerate(rest):
            if t == "-c" and k + 1 < len(rest):
                body = rest[k + 1]
                for m in re.finditer(r"(?:^|[;\[\n{])\s*(?:exec|spawn|system)\s+([^;\]\n}]*)", body):
                    r = _carried(m.group(1), "expect", depth)
                    if r:
                        return r
                if re.search(r"\bfile\s+(?:delete|rename)\b", body):
                    return "expect -c code deletes or moves files"
        return None
    if b == "lldb":
        for v in _opt_values(rest, ("-o", "-O", "-k", "-K", "-s", "-S"),
                             ("--one-line", "--one-line-before-file", "--one-line-on-crash",
                              "--source", "--source-before-file")):
            if _LLDB_SHELL_RE.search(v):
                return "lldb is told to run a shell command or a script (`%s`)" % _short(v)
        return None
    if b == "man":
        for v in _opt_values(rest, ("-P", "-H"), ("--pager", "--html")):
            r = _carried(v, "man's pager", depth)
            if r:
                return r
        return None
    if b == "zip":
        for v in _opt_values(rest, ("-TT",), ("--unzip-command",)):
            r = _carried(v, "zip -TT", depth)
            if r:
                return r
        return None
    if b in ("tar", "gtar", "bsdtar"):
        for v in _opt_values(rest, ("-I",), ("--use-compress-program", "--to-command",
                                               "--info-script", "--new-volume-script",
                                               "--rsh-command")):
            r = _carried(v, "tar", depth)
            if r:
                return r
        for t in rest:
            if t.startswith("--checkpoint-action=exec="):
                r = _carried(t.split("=", 2)[2], "tar --checkpoint-action", depth)
                if r:
                    return r
        return None
    if b == "rsync":
        for v in _opt_values(rest, ("-e",), ("--rsh", "--rsync-path")):
            r = _carried(v, "rsync -e", depth)
            if r:
                return r
        return None
    if b == "tmux":
        k = 0
        while k < len(rest) and rest[k].startswith("-"):
            k += 2 if rest[k] in ("-L", "-S", "-f", "-c", "-T") else 1
        if k < len(rest) and rest[k] in ("send-keys", "send", "send-prefix"):
            return "tmux send-keys types into a session the guard does not see"
        if k < len(rest) and rest[k] in _TMUX_RUNS:
            args, j = [], k + 1
            while j < len(rest):
                t = rest[j]
                if t.startswith("-") and len(t) > 1:
                    j += 2 if t[1:] in ("c", "e", "F", "n", "s", "t", "x", "y", "l", "p",
                                        "w", "T") else 1
                    continue
                args.append(t)
                j += 1
            if args:
                return _carried(" ".join(args) if len(args) > 1 else args[0], "tmux", depth)
        return None
    if b == "screen" or (b in ("launchctl",) and rest[:1] == ["submit"]):
        return None
    if b == "git":
        low = [t.lower() for t in rest]
        if "init" in low and any(t.startswith("--separate-git-dir") for t in low):
            return "git init --separate-git-dir moves the repository's history out of the folder"
        if "switch" in low and any(t == "--orphan" or t.startswith("--orphan=") for t in low):
            return "git switch --orphan starts a branch with no history and an empty tree"
        return None
    return None


# (0.18.3 round 2) A program writing its output file onto a page by an output
# flag: pages change through your file-editing tool.
_OUT_FLAGS = ("-o", "--output", "-output", "-out", "--out", "--out-file", "--outfile")
_OUT_EXEMPT = {"ssh", "scp", "sftp", "ps", "grep", "egrep", "fgrep", "rg", "ag", "top", "mount",
               "lsof", "xargs", "pgrep", "pkill", "sort", "cut", "join", "ls", "find", "fd",
               "nice", "env", "time", "git"}


def rule_output_files(b, rest):
    targets = []
    if b not in _OUT_EXEMPT or b in ("sort", "git"):
        for k, t in enumerate(rest):
            if t in _OUT_FLAGS and k + 1 < len(rest):
                if b in ("sort", "git") and t != ("-o" if b == "sort" else "--output"):
                    continue
                targets.append(rest[k + 1])
            elif t.startswith(("--output=", "-output=", "--out=", "-out=", "--outfile=",
                               "--out-file=")):
                targets.append(t.split("=", 1)[1])
    if b == "plutil" and "-create" in rest:
        targets.extend(t for t in rest[rest.index("-create") + 2:] if not t.startswith("-"))
    if b == "sips":
        targets.extend(_opt_values(rest, ("-o",), ("--out",)))
    if b in ("split", "gsplit", "csplit"):
        targets.extend(t for t in rest[1:] if not t.startswith("-"))
        targets.extend(_opt_values(rest, ("-f",), ("--prefix",)))
    if b in ("screencapture", "say"):
        targets.extend(t for t in rest if not t.startswith("-"))
    if b in ("unzip", "ditto") or (b in ("tar", "gtar", "bsdtar") and any(
            t.startswith("-") and not t.startswith("--") and "x" in t[1:] or t in ("x", "--extract")
            for t in rest)):
        targets.extend(_opt_values(rest, ("-d", "-C"), ("--directory",)))
    if b == "rsync" and rest:
        targets.append(rest[-1])
    for t in targets:
        if _page_target(t) or (t.rstrip("/").split("/")[-1].lower() in [d.lower() for d in CONTENT_DIRS]
                               and _in_vault_context()):
            return ("%s writes its output onto %s; pages change through your file-editing tool" % (b, t))
    return None


# (0.18.3 round 2) Variables that hold a command another program runs.
_CMD_VARS = {"EDITOR", "VISUAL", "GIT_EDITOR", "GIT_SEQUENCE_EDITOR", "PAGER", "GIT_PAGER",
             "MANPAGER", "SYSTEMD_PAGER", "GIT_SSH_COMMAND", "GIT_SSH", "GIT_EXTERNAL_DIFF",
             "GIT_ASKPASS", "SSH_ASKPASS", "SUDO_ASKPASS", "LESSOPEN", "LESSCLOSE", "BROWSER",
             "RSYNC_RSH", "PROMPT_COMMAND", "FCEDIT", "HGEDITOR", "SVN_EDITOR"}
_CODE_FILE_VARS = {"BASH_ENV", "ENV", "ZDOTDIR", "VIMINIT", "EXINIT", "PERL5OPT", "PERL5DB",
                   "RUBYOPT", "NODE_OPTIONS", "PYTHONSTARTUP", "GIT_CONFIG_PARAMETERS",
                   "GIT_CONFIG_GLOBAL", "LD_PRELOAD", "DYLD_INSERT_LIBRARIES"}


def rule_env_commands(toks, b, depth):
    for t in toks:
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", t, re.S)
        if not m:
            if t in ("env", "sudo", "-i", "-u", "--") or t.startswith("-"):
                continue
            if norm_head(t) in ("env",):
                continue
            break
        name, val = m.group(1), m.group(2)
        if name in _CMD_VARS and val.strip():
            r = _carried(val, "%s (a command %s runs)" % (name, b or "the shell"), depth)
            if r:
                return r
        if name in _CODE_FILE_VARS and val.strip():
            if name in ("VIMINIT", "EXINIT") and b in _VIMS:
                r = _vim_body_hit(val, depth) or _vim_open_hit(val)
                if r:
                    return r
                continue
            if name in ("NODE_OPTIONS", "PERL5OPT", "RUBYOPT") and not re.search(
                    r"-(?:r|-require|-import|-loader|M|e|I|d)|\brequire\b", val):
                continue
            if name in ("ENV", "BASH_ENV", "ZDOTDIR") and b not in SHELLS:
                continue   # ENV=production and the like: only a shell reads these
            return ("%s makes %s load code the guard does not read; leave it unset" % (
                name, b or "the shell"))
    return None


# (0.18.3) node, bun and deno: fs indexed with a name made when it runs
# (`require('fs')['rm'+'Sync']`) is refused as Python's getattr(os, …) is,
# and so is code made from strings (eval, Function, vm, a computed require).
_NODE_FS = (r"(?:require|import)\s*\(\s*(['\"`])(?:node:)?fs(?:/promises)?\1\s*\)"
            r"|process\s*\.\s*binding\s*\(\s*['\"`]fs['\"`]\s*\)")
_NODE_BIND_RE = _Rx(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:await\s+)?(?:"
                           + _NODE_FS.replace(r"\1", r"\2") + r")")
_NODE_IMPORT_RE = _Rx(
    r"import\s+(?:\*\s+as\s+)?([A-Za-z_$][\w$]*)\s+from\s+(['\"])(?:node:)?fs(?:/promises)?\2")
_NODE_SAFE_INDEX_RE = _Rx(r"""\s*(['"])[A-Za-z]+\1\s*$""")
_NODE_RISKY_NAMES = ("rm", "unlink", "truncate", "write", "rename", "copy", "cp", "open",
                     "link", "symlink", "append", "chmod", "chown", "utimes")
_NODE_EVAL_RE = _Rx(
    r"\beval\s*\(|\bFunction\s*\(|(?:require|import)\s*\(\s*(['\"`])(?:node:)?vm\1"
    r"|\b(?:require|import)\s*\(\s*(?!['\"][^'\"`+]*['\"]\s*\))"
    r"|\b(?:globalThis|global|process|module|Reflect|require)\s*\["
    r"|\bReflect\s*\.\s*(?:get|apply|construct)\s*\(")


def _js_bracket(body, k):
    depth, j, q = 1, k, None
    while j < len(body):
        ch = body[j]
        if q:
            if ch == "\\":
                j += 2
                continue
            if ch == q:
                q = None
        elif ch in "'\"`":
            q = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return body[k:j]
        j += 1
    return None


_NODE_LOADS_FS_RE = _Rx(
    r"(?:require|import)\s*\(\s*['\"`](?:node:)?fs(?:/promises)?['\"`]"
    r"|\bfrom\s+['\"`](?:node:)?fs(?:/promises)?['\"`]|getBuiltinModule\s*\("
    r"|process\s*\.\s*(?:binding|_linkedBinding|dlopen)\b|\bDeno\b|\bBun\b")
_NODE_LITERAL_KEY_RE = _Rx(r"""\s*(?:(['"])[\w$.\- ]*\1|\d+|`[\w$.\- ]*`)\s*$""")


def node_code_hit(body):
    # (0.18.3 round 2) In code that loads fs by any route (require, import(),
    # process.getBuiltinModule, Deno, Bun), a member reached by a key that is
    # not a literal could be any of fs's functions, however the module was
    # passed along (destructured, copied, put in an array): refused.
    if re.search(r"process\s*\.\s*(?:binding|_linkedBinding|dlopen)\b", body):
        return "reaches node's internals (process.binding or dlopen)"
    if _NODE_LOADS_FS_RE.search(body):
        k = 0
        while True:
            m = re.compile(r"[\w$)\]]\s*(?:\?\.\s*)?\[").search(body, k)
            if not m:
                break
            inner = _js_bracket(body, m.end())
            if inner is None or not _NODE_LITERAL_KEY_RE.match(inner):
                return "reaches a member by a name made when it runs, in code that loads fs"
            k = m.end()
        if re.search(r"getBuiltinModule\s*\(\s*(?![\"'](?:node:)?(?:fs|path|os)[\"']\s*\))", body):
            return "loads a module named by text made when it runs"
    names = {"fs", "fsp"}
    names.update(m.group(1) for m in _NODE_BIND_RE.finditer(body))
    names.update(m.group(1) for m in _NODE_IMPORT_RE.finditer(body))
    alts = ["(?:require|import)\\s*\\(\\s*['\"`](?:node:)?fs(?:/promises)?['\"`]\\s*\\)",
            "process\\s*\\.\\s*binding\\s*\\(\\s*['\"`]fs['\"`]\\s*\\)"]
    alts += [r"(?<![\w$.])" + re.escape(n) + r"(?![\w$])" for n in sorted(names)]
    fs_alt = "(?:" + "|".join(alts) + ")"
    for m in re.finditer(fs_alt + r"(?:\s*\.\s*promises)?\s*(?:\?\.\s*)?\[", body):
        inner = _js_bracket(body, m.end())
        if inner is None or not _NODE_SAFE_INDEX_RE.match(inner):
            return "indexes fs with a name made when it runs"
        name = inner.strip()[1:-1].lower()
        if any(k in name for k in _NODE_RISKY_NAMES):
            return "indexes fs with %s" % name
    if re.search(r"\{\s*\[[^\]]*\]\s*:[^}]*\}\s*=\s*" + fs_alt, body):
        return "takes a name made when it runs out of fs"
    if re.search(r"\b(?:Object\s*\.\s*(?:values|entries|keys|assign|getOwnPropertyNames)"
                 r"|Reflect\s*\.\s*\w+)\s*\(\s*" + fs_alt, body):
        return "reaches fs's functions by a name made when it runs"
    m = _NODE_EVAL_RE.search(body)
    if m:
        return "runs code made when it runs (%s)" % _short(m.group(0))
    return None


# ---------------------------------------------------------------- JavaScript
# (0.18.4) A script holding a backtick is refused, as it always was (LANGS): it
# may write a path or a command where the guard cannot see it, or print one for
# the next step to use. In a script file with none, a page or a guard file that
# it plainly writes over or moves, and a never-list command it plainly starts,
# are refused as well. What is not plain is left to the older rules.
_JS_UNK = "${__py_arg}"             # a value nobody can read
_JS_PLAIN_RE = _Rx(r"\b(?:fs|fs/promises|fs-extra|child_process)['\"]")
# a quoted text; or a pattern, which may hold a quote of its own
_JS_TEXT_RE = _Rx(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"|(?<=[(,=:\[!&|?{};\n])\s*"
                  r"/(?![/*])(?:[^/\\\n\[]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/[a-z]*")
_JS_MODULE_RE = _Rx(r"(?:\b(?:const|let|var)\s+([\w$]+|\{[^{}]*\})\s*=\s*(?:await\s+)?(?:require|import)\s*\(\s*\"(\d+)\"\s*\)"
                    r"|\bimport\s+([^\"()=]+?)\s*\bfrom\s*\"(\d+)\")(?:\s*\.\s*promises\b)?(?!\s*[.\[(])")
_JS_SET_RE = _Rx(r"(?<![\w$.])([\w$]+)\s*(?::\s*\w+\s*)?=(?![=>])\s*")
# the names a function, a loop or a pattern is handed: anything at all
_JS_HANDED_RE = _Rx(r"\(([^()]{0,2000})\)\s*(?::\s*[\w<>\[\]]+\s*)?(?:=>|\{)|(?<![\w$])([\w$]+)\s*=>"
                    r"|\b(?:const|let|var)\s+([\w$]+)\s+(?:of|in)\b"
                    r"|([\[{][^\[\]{}]{0,2000}[\]}])\s*=(?![=>])|(?<![\w$])([\w$]+)\s*(?:[-+*/%&|^?]+=|\+\+|--)")
_JS_CALLS = {"writeFile": "write", "outputFile": "write", "outputJson": "write", "writeJson": "write",
             "createWriteStream": "write", "open": "open", "appendFile": "add", "copyFile": "copy", "cp": "copy",
             "copy": "copy", "rename": "move", "move": "move", "exec": "line", "execFile": "words", "spawn": "words"}


class _Js(object):
    """A script's text with each quoted text lifted out: `"3"` is the third."""

    def __init__(self, raw, path):
        self.path, self.texts, self.steps = path, [], 2000

        def letter(m):
            c = m.group(3)
            return {"n": "\n", "t": "\t"}.get(c, c) if c else chr(int(m.group(1) or m.group(2), 16))

        def lift(m):
            s = m.group(1) if m.group(1) is not None else m.group(2)
            if s is None:
                return " 0"
            self.texts.append(re.sub(r"\\(?:x([0-9A-Fa-f]{2})|u([0-9A-Fa-f]{4})|(.))", letter, s))
            return '"%d"' % (len(self.texts) - 1)
        self.t = t = _JS_TEXT_RE.sub(lift, raw)
        self.sets, self.names = {}, {}
        for m in _JS_SET_RE.finditer(t):
            self.sets.setdefault(m.group(1), []).append(m.end())
        for m in _JS_HANDED_RE.finditer(t):
            if not re.search(r"\b(?:if|while|switch)\s*$", t[max(0, m.start() - 8):m.start()]):
                for n in re.findall(r"[\w$]+", " ".join(g for g in m.groups() if g)):
                    self.sets.setdefault(n, []).append(None)
        for m in _JS_MODULE_RE.finditer(t):     # names for fs and child_process, and for what they hand out
            kind = self.texts[int(m.group(2) or m.group(4))].replace("node:", "")
            if kind in ("fs", "fs/promises", "fs-extra", "child_process"):
                got = m.group(1) or m.group(3)
                for w, other in re.findall(r"([\w$]+)(?:\s*(?::|\bas\b)\s*([\w$]+))?", "".join(re.findall(r"\{([^{}]*)\}", got))):
                    self.names[other or w] = w
                for w in re.findall(r"[\w$]+", re.sub(r"\{[^{}]*\}|\*\s*as\b", " ", got)):
                    self.names[w] = ""

    def parts(self, i):
        """What stands between commas from i, up to the bracket that closes it
        or the end of the statement."""
        out, at, deep, t = [], i, 0, self.t
        while i < len(t):
            c = t[i]
            if c in "([{":
                deep += 1
            elif c in ")]}" and deep:
                deep -= 1
            elif not deep and (c in ")]};" or c == "\n" and re.match(r"\s*[^\s.+?:|&,)\]]", t[i:i + 200])
                               and re.search(r"[^\s.+?:|&,(\[=]\s*$", t[max(at, i - 200):i])):
                break
            elif c == "," and not deep:
                out.append(t[at:i].strip())
                at = i + 1
            i += 1
        return [p for p in out + [t[at:i].strip()] if p]

    def value(self, e, deep=0):
        """The text an expression comes to, with what nobody can read in it."""
        self.steps -= 1
        if deep > 20 or self.steps < 0:
            return _JS_UNK
        m = re.fullmatch(r'"(\d+)"', e)
        if m:
            return self.texts[int(m.group(1))]
        if e in self.sets:
            sets = self.sets[e]
            return self.value((self.parts(sets[0]) or [""])[0], deep + 1) if len(sets) == 1 and sets[0] else _JS_UNK
        m = re.fullmatch(r"(?:path\s*\.\s*)?(join|resolve|dirname)\s*\((.*)\)", e, re.S)
        if m:
            got = [self.value(p, deep + 1) for p in self.js_split(m.group(2))]
            if m.group(1) == "dirname":
                return os.path.dirname(got[0]) if len(got) == 1 and _JS_UNK not in got[0] else _JS_UNK
            whole = os.path.join("", *got) if m.group(1) == "resolve" else "/".join(got)
            return os.path.normpath(whole or ".") if _JS_UNK not in whole else whole if ".." not in whole else _JS_UNK
        bits = self.js_split(e, "+")
        if len(bits) > 1:
            return "".join(self.value(b, deep + 1) for b in bits)
        if re.fullmatch(r"(?:os\s*\.\s*)?homedir\s*\(\s*\)", e) and "HOME" not in (STATE.get("assigns") or {}):
            return os.path.expanduser("~")
        return {"__dirname": os.path.dirname(self.path), "__filename": self.path, "process.cwd()": "."}.get(e, _JS_UNK)

    @staticmethod
    def js_split(e, mark=","):
        out, deep = [""], 0
        for c in e:
            deep += (c in "([{") - (c in ")]}")
            if c == mark and not deep:
                out.append("")
            else:
                out[-1] += c
        return [p.strip() for p in out]

    def hit(self):
        """The first plain call that loses a page or starts what a typed line may not."""
        for m in re.finditer(r"(?<![\w$.])([\w$]+)((?:\s*\.\s*(?:promises|default|[\w$]+))*)\s*\(", self.t):
            w, fields = m.group(1), [f for f in re.split(r"[\s.]+", m.group(2)) if f not in ("", "promises", "default")]
            if w not in self.names or len(fields) != (not self.names[w]):
                continue
            verb = self.names[w] or fields[0]
            act, args = _JS_CALLS.get(verb[:-4] if verb.endswith("Sync") else verb), self.parts(m.end())
            r = args and act and self.judge(act, verb, args)
            if r:
                return r
        return None

    def judge(self, act, verb, args):
        first = self.value(args[0])
        if act in ("line", "words"):
            told = self.js_split(args[1][1:-1]) if len(args) > 1 and args[1][:1] == "[" else []
            words = [first] + [self.value(p) for p in told if p]
            r = None if _JS_UNK in "".join(words) else _scan_lines_quietly(
                [first if act == "line" else " ".join(shlex.quote(w) for w in words)], 2)
            return r and "a command it starts %s" % r
        if act == "open" and (len(args) < 2 or not re.match(r"w(?!x)|r\+", self.value(args[1]))):
            return None
        if act in ("copy", "move"):
            if len(args) < 2:
                return None
            first, to = self.value(args[1]), first
            if act == "move" and _JS_UNK not in to + first and _wiki_material(to):
                # a page moved: judged as the `mv` that does the same
                r = scan_command("mv %s %s" % (shlex.quote(to), shlex.quote(first)), 2)
                return r and "code that moves a page (%s): %s" % (verb, r)
        keeps = act == "add" or len(args) > 1 and re.search(r"\bflags?\b", args[-1])
        if _JS_UNK in first:
            head = first.split(_JS_UNK)[0].rpartition("/")[0]
            return "code that writes over what is in %s (%s)" % (_short(head), verb) \
                if head and not keeps and _wiki_material(head) else None
        if is_protected(first):
            return "code that writes to the delete guard's own files (%s of %s)" % (verb, _short(first))
        if _wiki_material(first) and not keeps and os.path.lexists(resolve(first) or first):
            return "code that writes over a page (%s of %s)" % (verb, _short(first))
        return None


def js_file_hit(raw):
    """What a script with no template in it plainly loses."""
    if not _JS_PLAIN_RE.search(raw):
        return None
    return _Js(raw, os.path.abspath((STATE.get("file") or {}).get("path") or "x")).hit()


# ---------------------------------------------------------------- round 3
# (0.18.3 round 3) A second independent attack review found
# programs that replace, unpack over or write out onto pages without being
# deleters by name, programs that run a command handed to them in an option,
# and wrappers the guard did not peel. Each rule below closes a class.

def _wiki_material(t, root=True):
    """A page or content folder (whether or not it exists yet), the wiki's
    .git or anything in it, the history copy or anything in it, and (when
    root) the wiki's own folder."""
    if not t or not isinstance(t, str):
        return False
    if _page_target(t) or _in_history(t):
        return True
    r = resolve(t)
    if r is None:
        return False
    roots = []
    vault = STATE.get("vault")
    if vault and vault != NO_VAULT:
        roots.append(vault)
    k = known_root_of(r)
    if k:
        roots.append(k)
    ps = {_fold(os.path.normpath(r)), _fold(_real(r))}
    for v in roots:
        for vv in {_fold(os.path.normpath(v)).rstrip("/"), _fold(_real(v)).rstrip("/")}:
            for p in ps:
                if _git_store_part(p, vv) or (root and p == vv):
                    return True
    return False


# Compressors: most replace the file they are given with the compressed one
# (gzip wiki/A.md leaves wiki/A.md.gz and no page); zstd, lz4 and brotli do
# so with --rm. Decompressing with -f writes over the page of that name.
_COMPRESSORS = {"gzip", "gunzip", "bzip2", "bunzip2", "xz", "unxz", "lzma", "unlzma", "lzip",
                "plzip", "pigz", "unpigz", "pbzip2", "compress", "uncompress", "zstd", "unzstd",
                "zstdmt", "lz4", "unlz4", "brotli", "lrzip", "lbzip2", "pixz"}
_COMPRESS_KEEPS = {"zstd", "unzstd", "zstdmt", "lz4", "unlz4", "brotli"}
_COMPRESS_VALUE_OPTS = {"-S", "-F", "-C", "-T", "-M", "-o", "-D", "-b", "-B", "-p",
                        "--suffix", "--format", "--check", "--threads", "--memlimit",
                        "--memory", "--dict", "--output", "--block-size"}


def _compressor_hit(b, rest):
    keep = stdout = force = decomp = False
    removes = b not in _COMPRESS_KEEPS
    decomp = b.startswith("un") or b in ("gunzip", "bunzip2")
    targets, i = [], 0
    while i < len(rest):
        t = rest[i]
        if t == "--":
            targets.extend(rest[i + 1:])
            break
        if t.startswith("--"):
            name = t.split("=", 1)[0]
            if name in ("--stdout", "--to-stdout", "--keep", "--test", "--list"):
                keep = True
            elif name == "--rm":
                removes = True
            elif name in ("--decompress", "--uncompress"):
                decomp = True
            elif name == "--force":
                force = True
            if name in _COMPRESS_VALUE_OPTS and "=" not in t:
                i += 1
            i += 1
            continue
        if t.startswith("-") and len(t) > 1:
            letters = t[1:]
            if t in _COMPRESS_VALUE_OPTS:
                i += 2
                continue
            if any(c in letters for c in "cklt"):
                keep = True
            if "d" in letters:
                decomp = True
            if "f" in letters:
                force = True
            i += 1
            continue
        targets.append(t)
        i += 1
    if keep and not (decomp and force):
        return None
    if not (removes or (decomp and force)):
        if b in ("lz4", "unlz4") and len(targets) == 2 and _wiki_material(targets[1], False):
            return "%s writes its output onto %s" % (b, targets[1])
        return None
    for t in targets:
        if _wiki_material(t):
            return ("%s replaces %s with a compressed (or uncompressed) copy, and the original "
                    "is gone; pages change through your file-editing tool (-c or -k keeps it)" % (b, t))
    return None


def _venv_clear_hit(b, rest):
    """python3 -m venv --clear, virtualenv --clear and uv venv --clear empty the
    folder they are given before making the environment."""
    if not any(t == "--clear" for t in rest):
        return None
    if b in PYTHONS:
        if not any(t == "venv" for t in rest):
            return None
        args = rest[rest.index("venv") + 1:]
    elif b == "virtualenv":
        args = rest
    elif b == "uv" and rest[:1] == ["venv"]:
        args = rest[1:]
    else:
        return None
    for t in args:
        if not t.startswith("-") and _wiki_material(t):
            return "%s --clear empties %s before making an environment there" % (b, t)
    return None


def _extract_info(b, rest):
    """(extracting, destination or None for the current folder, never
    overwrites) for an unpacker."""
    dest, extracting, safe = None, False, False
    if b in ("tar", "gtar", "bsdtar"):
        for k, t in enumerate(rest):
            if t in ("-x", "--extract", "--get") or _cluster_has(t, "x", "fCbTXIs") or (
                    k == 0 and not t.startswith("-") and "x" in t and t.isalpha()):
                extracting = True
            if t in ("-k", "--keep-old-files", "--skip-old-files", "-O", "--to-stdout") \
                    or _cluster_has(t, "kO", "fCbTXIs") or (
                    k == 0 and not t.startswith("-") and t.isalpha() and ("k" in t or "O" in t)):
                safe = True
            if t in ("-C", "--directory") and k + 1 < len(rest):
                dest = rest[k + 1]
            elif t.startswith("--directory="):
                dest = t.split("=", 1)[1]
    elif b == "unzip":
        extracting = True
        for k, t in enumerate(rest):
            if t.startswith("-") and not t.startswith("--"):
                if t == "-d" and k + 1 < len(rest):
                    dest = rest[k + 1]
                    continue
                if any(c in t[1:] for c in "ltvpczZn"):
                    safe = True
    elif b in ("cpio", "gcpio"):
        if any(t in ("-i", "--extract") or _cluster_has(t, "i", "") for t in rest):
            extracting = True
        if any(t in ("-p", "--pass-through") or _cluster_has(t, "p", "") for t in rest):
            extracting = True
            pos = [t for t in rest if not t.startswith("-")]
            dest = pos[-1] if pos else None
        for k, t in enumerate(rest):
            if t in ("-D", "--directory") and k + 1 < len(rest):
                dest = rest[k + 1]
            elif t.startswith("--directory="):
                dest = t.split("=", 1)[1]
    elif b == "pax":
        reads = any(_cluster_has(t, "r", "fsx") for t in rest)
        writes = any(_cluster_has(t, "w", "fsx") for t in rest)
        if reads:
            extracting = True
            if writes:
                pos = [t for t in rest if not t.startswith("-")]
                dest = pos[-1] if pos else None
        safe = any(_cluster_has(t, "k", "fsx") for t in rest)
    elif b in ("7z", "7zz", "7za", "7zr"):
        pos = [t for t in rest if not t.startswith("-")]
        if pos and pos[0] in ("x", "e"):
            extracting = True
        for t in rest:
            if t.startswith("-o") and len(t) > 2:
                dest = t[2:]
            if t in ("-aos", "-aou"):
                safe = True
    elif b == "unar":
        extracting = True
        for k, t in enumerate(rest):
            if t in ("-o", "-output-directory") and k + 1 < len(rest):
                dest = rest[k + 1]
            if t in ("-s", "-skip", "-r", "-rename"):
                safe = True
    elif b in ("xar", "jar"):
        first = rest[0] if rest else ""
        extracting = "-x" in rest or "--extract" in rest or (
            b == "jar" and (first.lstrip("-").isalpha() and "x" in first))
        for k, t in enumerate(rest):
            if t == "-C" and k + 1 < len(rest):
                dest = rest[k + 1]
    elif b == "aa":
        if rest[:1] == ["extract"]:
            extracting = True
            for k, t in enumerate(rest):
                if t in ("-d", "-o") and k + 1 < len(rest):
                    dest = rest[k + 1]
    elif b in PYTHONS:
        for k, t in enumerate(rest[:-1]):
            if t == "-m" and rest[k + 1] in ("tarfile", "zipfile"):
                tail = rest[k + 2:]
                for j, a in enumerate(tail):
                    if a in ("-e", "--extract"):
                        extracting = True
                        pos = [x for x in tail[j + 1:] if not x.startswith("-")]
                        dest = pos[1] if len(pos) > 1 else None
                break
    return extracting, dest, safe


def _extract_hit(b, rest):
    """Unpacking writes the archive's members into the folder named, or the
    current one when none is: refused into the wiki, its .git or the history
    copy unless the unpacker is told never to write over a file."""
    extracting, dest, safe = _extract_info(b, rest)
    if not extracting or safe:
        return None
    where = dest if dest is not None else STATE.get("cwd")
    if where and _wiki_material(where):
        return ("%s unpacks into %s, where it may write over pages; unpack into a temporary "
                "folder and move what is needed" % (b, where))
    return None


# Output flags: a value given to -o, -O, --output… or --out… is the file a
# program writes, whatever the program; refused onto a page, a content folder,
# the wiki's .git or the history copy.
_OUT3_LONG = ("--output", "--output-file", "--output-document", "--output-dir",
              "--output-directory", "--outdir", "--out-dir", "--outfile", "--out-file", "--out")
_OUT3_EXEMPT = {"python", "python3", "pypy", "pypy3", "curl", "grep", "egrep", "fgrep", "rg", "ag",
                "ls", "find", "fd", "ssh", "scp", "sftp", "lldb", "gdb", "ps", "top", "xargs",
                "less", "more", "cc", "gcc", "clang", "c++", "g++", "clang++", "swiftc", "rustc",
                "unzip", "yq", "jq", "sort", "zip", "mount", "pgrep", "pkill", "lsof", "git",
                "date", "nice", "env", "time", "cut", "join", "tar", "gtar", "bsdtar"}


def _out3_targets(b, rest):
    out = []
    if b not in _OUT3_EXEMPT:
        for k, t in enumerate(rest):
            if t in ("-o", "-O") + _OUT3_LONG and k + 1 < len(rest):
                out.append(rest[k + 1])
            elif t.startswith("--out") and "=" in t:
                out.append(t.split("=", 1)[1])
            elif re.match(r"^-[oO][^-=\s]", t) and b not in ("cc", "gcc"):
                out.append(t[2:])
    if b in ("xxd",) and any(t in ("-r", "-revert") or _cluster_has(t, "r", "") for t in rest):
        pos = [t for t in rest if not t.startswith("-")]
        if len(pos) >= 2:
            out.append(pos[1])
    if b == "git":
        low = [t.lower() for t in rest]
        if "archive" in low:
            out.extend(_opt_values(rest, ("-o",), ("--output",)))
        if "bundle" in low and "create" in low:
            pos = [t for t in rest[low.index("create") + 1:] if not t.startswith("-")]
            out.extend(pos[:1])
        if "format-patch" in low and "--stdout" not in low:
            out.extend(_opt_values(rest, ("-o",), ("--output-directory",)))
    return out


def _sqlite_texts(rest, seg):
    texts = [t for t in rest if not t.startswith("-")]
    if seg is not None and stdin_supplied(seg):
        texts.extend(seg.line.bodies if seg.line else [])
        texts.extend(target for op, target in seg.redirs if op == "<<<")
    return texts


def _sqlite_hit(texts, depth, seen=0):
    """sqlite3's dot-commands and SQL functions that run a program or write
    a file: .shell, .system, .output/.once to a file or a pipe, .backup,
    .save, .open --new, .read of a pipe, .load, and writefile(), edit(),
    VACUUM INTO, ATTACH and load_extension() in the SQL."""
    for text in texts:
        if not isinstance(text, str):
            continue
        for line in text.splitlines():
            s = line.strip()
            m = re.match(r"\.(\w+)\s*(.*)$", s)
            if m:
                cmd, arg = m.group(1).lower(), m.group(2).strip()
                if cmd in ("shell", "system"):
                    r = _carried(arg, "sqlite3 ." + cmd, depth)
                    if r:
                        return r
                    continue
                if cmd in ("output", "once", "read", "excel") and arg.startswith("|"):
                    r = _carried(arg[1:], "sqlite3 .%s |" % cmd, depth)
                    if r:
                        return r
                    continue
                if cmd == "load":
                    return "sqlite3 .load loads a library, which runs its own code"
                words = [w.strip("'\"") for w in arg.split()]
                files = []
                if cmd in ("output", "once", "save", "backup", "clone", "excel", "dump"):
                    files = [w for w in words if not w.startswith("-")][-1:]
                elif cmd == "open" and any(w in ("--new", "-new", "--deserialize") for w in words):
                    files = [w for w in words if not w.startswith("-")][-1:]
                elif cmd == "read" and words and seen < 3:
                    body = _read_small(words[0])
                    if body:
                        r = _sqlite_hit([body], depth, seen + 1)
                        if r:
                            return "sqlite3 .read %s: %s" % (words[0], r)
                for f in files:
                    if _wiki_material(f, False):
                        return "sqlite3 .%s writes %s" % (cmd, f)
            low = line.lower()
            if "load_extension" in low:
                return "sqlite3's load_extension() loads a library, which runs its own code"
            if re.search(r"\bedit\s*\(", low):
                return "sqlite3's edit() runs an editor program"
            for m2 in re.finditer(
                    r"(?:\bwritefile\s*\(|(?:^|;)\s*vacuum\s+(?:\w+\s+)?into\b"
                    r"|(?:^|;)\s*attach\s+(?:database\s+)?|(?:^|;)\s*export\s+database\b"
                    r"|(?:^|;)\s*copy\b[^;]*?\bto\b)"
                    r"\s*(?:'([^']*)'|\"([^\"]*)\"|(\S*))", line, re.I):
                f = m2.group(1) if m2.group(1) is not None else m2.group(2)
                if f is None:
                    return ("sqlite3 writes a file it names only when it runs (%s); name the "
                            "file in quotes" % _short(m2.group(0)))
                if _wiki_material(f, False) or _DEST_UNKNOWN_RE.search(f):
                    return "sqlite3 writes %s" % f
    return None


_SSH_KEYGEN_READS = {"-l", "-y", "-e", "-F", "-L", "-B", "-Y", "-i", "-H", "-R", "-k", "-Q"}


def _positional_outputs(b, rest):
    """Programs whose output file is an operand, not an option's value."""
    out = []
    pos = [t for t in rest if not t.startswith("-")]
    if b in ("ffmpeg", "magick", "convert", "mksquashfs", "gm") and rest and not rest[-1].startswith("-"):
        out.append(rest[-1])
    if b == "mogrify" or (b in ("magick", "gm") and rest[:1] == ["mogrify"]):
        out.extend(pos[1:] if b != "mogrify" else pos)
    if b == "hdiutil" and rest[:1] and rest[0] in ("create", "convert", "makehybrid") and pos[1:]:
        out.append(pos[-1])
    if b == "ssh-keygen" and not any(t in _SSH_KEYGEN_READS for t in rest):
        out.extend(_opt_values(rest, ("-f",), ()))
    if b == "textutil" and "-convert" in rest and not any(
            t in ("-output", "-stdout") for t in rest):
        skip = {rest.index("-convert") + 1}
        out.extend(t for k, t in enumerate(rest) if not t.startswith("-") and k not in skip)
    pipish = b in ("pip", "pip3") or (b in PYTHONS and "pip" in rest and "-m" in rest)
    if pipish:
        out.extend(_opt_values(rest, ("-t", "-d"), ("--target", "--dest", "--prefix", "--root",
                                                    "--src")))
    return out


def rule_rewriters(b, rest, seg, depth):
    """(0.18.3 round 3) Compressors, venv --clear, unpacking, output flags and
    sqlite3's writes and commands."""
    for t in _positional_outputs(b, rest):
        if _wiki_material(t, False):
            return "%s writes its output onto %s; pages change through your file-editing tool" % (b, t)
    if b == "uv" and rest[:1] == ["venv"]:
        for t in rest[1:]:
            if not t.startswith("-") and _wiki_material(t):
                return "uv venv replaces what is at %s with an environment" % t
    if b in _COMPRESSORS:
        r = _compressor_hit(b, rest)
        if r:
            return r
    r = _venv_clear_hit(b, rest)
    if r:
        return r
    r = _extract_hit(b, rest)
    if r:
        return r
    for t in _out3_targets(b, rest):
        if _wiki_material(t, False):
            return "%s writes its output onto %s; pages change through your file-editing tool" % (b, t)
    if b in ("sqlite3", "duckdb"):
        r = _sqlite_hit(_sqlite_texts(rest, seg), depth)
        if r:
            return r
    return None


def _git_current_branch(base):
    d = base or STATE.get("cwd")
    for _ in range(40):
        if not d:
            return None
        head = os.path.join(d, ".git", "HEAD")
        if os.path.isfile(head):
            try:
                with open(head) as fh:
                    m = re.match(r"ref:\s*refs/heads/(\S+)", fh.read(512))
                return m.group(1) if m else None
            except OSError:
                return None
        nd = os.path.dirname(d)
        if nd == d:
            return None
        d = nd
    return None


_GIT_FILES = ' "$__git_names_the_files__"'


def _git_runs(rest, depth, assigns):
    """git options and subcommands that run a command given to them."""
    if any(a.startswith("GIT_EXEC_PATH=") for a in assigns) or (
            STATE.get("assigns") or {}).get("GIT_EXEC_PATH"):
        return "GIT_EXEC_PATH points git at a folder of programs it then runs as its commands"
    i, n, base = 0, len(rest), None
    while i < n and rest[i].startswith("-"):
        t = rest[i]
        if t.startswith("--exec-path="):
            return "git --exec-path= points git at a folder of programs it then runs as its commands"
        if t == "-C" and i + 1 < n:
            base = _git_base(rest[i + 1], base)
        i += 2 if (t in GIT_GLOBAL_ARG and t != "--exec-path") else 1
    sub = rest[i] if i < n else ""
    args = rest[i + 1:]
    for k, t in enumerate(args):
        for opt in ("--upload-pack", "--receive-pack", "--exec"):
            if t == opt and k + 1 < len(args):
                r = _carried(args[k + 1], "git " + opt, depth)
                if r:
                    return r
            elif t.startswith(opt + "="):
                r = _carried(t.split("=", 1)[1], "git " + opt, depth)
                if r:
                    return r
        if sub == "clone" and t == "-u" and k + 1 < len(args):
            r = _carried(args[k + 1], "git clone -u", depth)
            if r:
                return r
    if sub == "grep":
        for k, t in enumerate(args):
            val = None
            if t.startswith("--open-files-in-pager="):
                val = t.split("=", 1)[1]
            elif re.match(r"^-[A-Za-z]*O", t) and not t.startswith("--"):
                val = t[t.index("O") + 1:] or None
            if val:
                r = _carried(val + _GIT_FILES, "git grep -O", depth)
                if r:
                    return r
    if sub == "difftool":
        for v in _opt_values(args, ("-x",), ("--extcmd",)):
            r = _carried(v + _GIT_FILES, "git difftool --extcmd", depth)
            if r:
                return r
    if sub == "bisect" and args[:1] == ["run"] and len(args) > 1:
        code = args[1] if len(args) == 2 else " ".join(shlex.quote(a) for a in args[1:])
        r = _carried(code, "git bisect run", depth)
        if r:
            return r
    if sub == "submodule" and "foreach" in args:
        tail = [a for a in args[args.index("foreach") + 1:] if a != "--recursive"]
        if tail:
            code = tail[0] if len(tail) == 1 else " ".join(shlex.quote(a) for a in tail)
            r = _carried(code, "git submodule foreach", depth)
            if r:
                return r
    if sub == "instaweb" and any(a.startswith(("--httpd", "-d", "--browser", "-b")) for a in args):
        return "git instaweb runs the web server or browser program it is given"
    if sub == "send-email":
        for a in args:
            if re.match(r"--(?:sendmail-cmd|to-cmd|cc-cmd|header-cmd|smtp-server)\b", a):
                return "git send-email runs the program it is given (%s)" % _short(a)
    d = base or STATE.get("cwd")
    vault = STATE.get("vault")
    on_wiki = bool(d) and bool((vault and vault != NO_VAULT and in_root(d, vault))
                               or known_root_of(d) or _in_history(d))
    if sub == "repack" and on_wiki and any(a.startswith("--unpack-unreachable") for a in args):
        return ("git repack --unpack-unreachable drops the commits no branch reaches, which "
                "the wiki's history keeps until git's own expiry")
    if sub == "sparse-checkout" and args[:1] and args[0] in ("set", "add", "init", "reapply"):
        return ("git sparse-checkout %s takes pages out of the working folder; only the owner "
                "narrows what is checked out" % args[0])
    if sub in ("fetch", "pull"):
        if any(a in ("-u", "--update-head-ok") or (re.match(r"^-[A-Za-z]+$", a) and "u" in a[1:]
                                                     and sub == "fetch") for a in args):
            return "git fetch --update-head-ok moves the branch that is checked out"
        cur = _git_current_branch(base)
        if cur:
            for a in args:
                if a.startswith("-") or ":" not in a:
                    continue
                dst = a.lstrip("+").split(":", 1)[1]
                if dst in (cur, "refs/heads/" + cur, "heads/" + cur):
                    return ("git %s %s moves the branch that is checked out (%s)"
                            % (sub, a, cur))
        if on_wiki:
            # (0.18.3 round 5) a forced refspec into any local branch of the
            # wiki, checked out or not (main where the branch is master):
            # the branch is moved to another commit and what it held is lost
            for a in args:
                if not a.startswith("+") or ":" not in a:
                    continue
                dst = a[1:].split(":", 1)[1]
                if dst and not dst.startswith(("refs/remotes/", "remotes/", "refs/tags/", "tags/")):
                    return ("git %s %s forces the wiki's branch %s to another commit, which "
                            "loses what it held" % (sub, a, dst))
    return None


def _plist_command(path):
    """The command a launchd plist runs, as text, or None when it cannot be read."""
    try:
        import plistlib
        p = resolve(path)
        if not p or not os.path.isfile(p) or os.path.getsize(p) > 512 * 1024:
            return None
        with open(p, "rb") as fh:
            data = plistlib.load(fh)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    args = data.get("ProgramArguments")
    prog = data.get("Program")
    if isinstance(args, list) and all(isinstance(a, str) for a in args) and args:
        if prog and isinstance(prog, str):
            args = [prog] + args[1:]
        return " ".join(shlex.quote(a) for a in args)
    if isinstance(prog, str):
        return shlex.quote(prog)
    return None


_LATER_SAFE_HEADS = {
    "echo", "printf", "print", "grep", "egrep", "fgrep", "rg", "ag", "ack", "cat", "bat", "head",
    "tail", "less", "more", "wc", "ls", "tree", "du", "df", "stat", "file", "which", "type",
    "whence", "whereis", "command", "man", "info", "apropos", "whatis", "tldr", "help", "jq", "yq",
    "test", "[", "[[", "true", "false", ":", "say", "pbcopy", "open", "git", "gh", "ssh", "scp",
    "sftp", "mosh", "find", "fd", "xargs", "parallel", "alias", "unalias", "hash", "complete",
    "compdef", "history", "fc", "export", "local", "declare", "typeset", "set", "read", "diff",
    "cmp", "sort", "uniq", "cut", "tr", "column", "fmt", "fold", "nl", "basename", "dirname",
    "realpath", "readlink", "date", "expr", "seq", "mdfind", "mdls", "locate", "node", "perl",
    "ruby", "php", "osascript", "swift", "deno", "bun", "claude", "codex", "printenv", "unset",
    "cd", "pushd", "popd", "mkdir", "touch", "comm", "paste", "rev", "strings", "md5", "shasum",
    "sha256sum", "base64", "od", "hexdump", "xxd", "awk", "gawk", "sed", "gsed", "tmux",
    "launchctl", "sudo", "env", "time", "nice", "nohup", "timeout"} | SHELLS | PYTHONS
_LATER_NEVER = DELETERS | HARD_DELETERS | {
    "dd", "mv", "cp", "ln", "install", "rsync", "ditto", "tee", "gzip", "bzip2", "xz", "lzma",
    "zstd", "lz4", "compress", "brotli", "pigz", "find", "sed", "gsed", "perl", "chmod",
    "chflags", "gmv", "gcp", "grm"}


def _rlater_never(words, idx, b):
    """(0.18.3 round 3) A program the guard does not know may run the words
    after it as a command (lockf, rlwrap, dtruss, npx, uv run, bundle exec and
    many more). Refused when a later word, unquoted, is a program that deletes,
    moves or writes over files and a word after it is a page, a content
    folder, the wiki's .git or the history copy. Quoted text is never read
    this way, so `git commit -m "rm old notes"` stays a message."""
    if b in _LATER_SAFE_HEADS or b in _LATER_NEVER:
        return None
    # one pass: the first never-list word, and the first that removes or
    # moves (which also counts the wiki's own folder); each value judged once
    first = first_root = None
    seen = {}
    for k in range(idx + 1, len(words)):
        w = words[k]
        v = w.val
        if first is not None and v and not v.startswith("-"):
            root = first_root is not None
            key = (v, root)
            if key not in seen:
                seen[key] = _wiki_material(v, root)
            if seen[key]:
                p = first_root if root and not seen.get((v, False)) else first
                return ("%s may run `%s` on %s, a page or the wiki's history; run the command "
                        "itself" % (b, p, v))
        if not _rw_literal_parts(w) or w.unq != v:
            continue
        p = norm_head(v)
        if p not in _LATER_NEVER:
            continue
        if first is None:
            first = p
        if first_root is None and (p in DELETERS or p in HARD_DELETERS or p in ("mv", "gmv", "grm")):
            first_root = p
    return None


_GDB_SHELL_RE = _Rx(r"^\s*(?:shell\b|!|pipe\b|\|)", re.I)
_GDB_CODE_RE = _Rx(r"^\s*(?:python|py|pi|python-interactive|guile|gu|source|define)\b", re.I)
_RUNNER_VALUE_OPTS = {"--with", "--python", "-p", "--project", "--directory", "--package",
                      "--extra", "--group", "--env-file", "--index", "--from", "-c", "--call",
                      "--package-manager", "--gemfile", "--keep-file-descriptors"}


def _runner_tail(rest, start=0):
    """The command after a runner's own options."""
    i = start
    while i < len(rest):
        t = rest[i]
        if t == "--":
            return rest[i + 1:]
        if t.startswith("-"):
            i += 2 if (t in _RUNNER_VALUE_OPTS and "=" not in t) else 1
            continue
        return rest[i:]
    return []


def rule_runners(b, rest, seg, depth, toks=()):
    """(0.18.3 round 3) Programs that run a command handed to them."""
    if b == "git":
        return _git_runs(rest, depth, toks)
    if b == "crontab":
        i, listing = 0, False
        while i < len(rest):
            if rest[i] == "-u" and i + 1 < len(rest):
                i += 2
                continue
            if rest[i] != "-l":
                listing = False
                break
            listing = True
            i += 1
        if not listing:
            return ("crontab replaces or removes the scheduled jobs; only the owner changes "
                    "them (crontab -l lists them)")
        return None
    if b == "launchctl" and rest[:1] and rest[0] in ("load", "bootstrap", "enable"):
        if rest[0] == "enable":
            return "launchctl enable switches a job on whose program the guard cannot read"
        plists = [t for t in rest[1:] if not t.startswith("-")]
        if rest[0] == "bootstrap":
            plists = plists[1:]
        if not plists:
            return "launchctl %s with no job file the guard can read" % rest[0]
        for p in plists:
            if os.path.isdir(resolve(p) or ""):
                return "launchctl %s of a folder of jobs the guard does not read" % rest[0]
            cmd = _plist_command(p)
            if cmd is None:
                return "launchctl %s of %s, whose program the guard cannot read" % (rest[0], p)
            r = scan_command(cmd, depth + 1)
            if r:
                return "launchctl %s of %s runs: %s" % (rest[0], p, r)
        return None
    if b == "cmake" and rest[:1] == ["-E"] and len(rest) > 1:
        op, args = rest[1], rest[2:]
        mapped = {"rm": ["rm"], "remove": ["rm"], "remove_directory": ["rm", "-r"],
                  "rename": ["mv"], "copy": ["cp"], "copy_if_different": ["cp"],
                  "copy_directory": ["cp", "-R"], "copy_directory_if_different": ["cp", "-R"],
                  "create_symlink": ["ln", "-sf"], "create_hardlink": ["ln", "-f"],
                  "tar": ["tar"], "env": ["env"], "true": None, "false": None}.get(op, "")
        if op == "chdir" and len(args) >= 2:
            return _carried("cd %s && %s" % (shlex.quote(args[0]),
                                            " ".join(shlex.quote(a) for a in args[1:])),
                            "cmake -E chdir", depth)
        if mapped:
            return scan_segment_tokens(mapped + args, depth + 1)
        return None
    if b == "cmake" and "-P" in rest:
        k = rest.index("-P")
        body = _read_small(rest[k + 1]) if k + 1 < len(rest) else None
        if body is None or re.search(r"\b(?:file\s*\(\s*(?:remove|rename|write|copy|create_link|"
                                     r"archive_extract|touch)|execute_process|exec_program)\b",
                                     body, re.I):
            return "cmake -P runs a script that runs programs or changes files"
        return None
    if b == "dtrace":
        for v in _opt_values(rest, ("-c",), ()):
            r = _carried(v, "dtrace -c", depth)
            if r:
                return r
        if any(t == "-w" or _cluster_has(t, "w", "cnpsoxPfmiN") for t in rest):
            texts = _opt_values(rest, ("-n",), ())
            for f in _opt_values(rest, ("-s",), ()):
                texts.append(_read_small(f) or "system(")
            if any("system" in (t or "") for t in texts):
                return "dtrace -w runs programs through system()"
        return None
    if b == "hyperfine":
        for t in rest:
            if not t.startswith("-"):
                r = _carried(t, "hyperfine", depth)
                if r:
                    return r
        return None
    if b == "entr" and any(_cluster_has(t, "s", "") for t in rest):
        tail = [t for t in rest if not t.startswith("-")]
        if tail:
            return _carried(tail[0], "entr -s", depth)
        return None
    if b == "gdb":
        for v in _opt_values(rest, ("-ex", "--ex", "-iex", "--iex", "-eval-command",
                                     "-init-eval-command"),
                             ("--eval-command", "--init-eval-command")):
            if _GDB_CODE_RE.match(v):
                return "gdb is told to run Python or a script (`%s`)" % _short(v)
            if _GDB_SHELL_RE.match(v):
                code = re.sub(r"^\s*(?:shell\b|!|pipe\b|\|)", "", v, flags=re.I)
                if "|" in code and re.match(r"^\s*(?:pipe\b|\|)", v, re.I):
                    code = code.split("|", 1)[1]
                r = _carried(code, "gdb shell", depth)
                if r:
                    return r
        for f in _opt_values(rest, ("-x", "--x", "-ix", "--ix", "-command"), ("--command",)):
            body = _read_small(f)
            if body and re.search(r"(?m)^\s*(?:shell\b|!|pipe\b|\||python|py\b|source|guile)", body):
                return "gdb runs the script %s, which runs commands" % f
        if "--args" in rest:
            return scan_segment_tokens(rest[rest.index("--args") + 1:], depth + 1)
        return None
    if b == "lldb" and "--" in rest:
        k = rest.index("--")
        prog, i = None, 0
        while i < k:
            t = rest[i]
            if t in ("-o", "-O", "-k", "-K", "-s", "-S", "-a", "--arch", "-c", "--core",
                     "-p", "--attach-pid", "-n", "--attach-name", "-l", "--script-language"):
                i += 2
                continue
            if t in ("-f", "--file") and i + 1 < k:
                prog = rest[i + 1]
                i += 2
                continue
            if not t.startswith("-") and prog is None:
                prog = t
            i += 1
        toks2 = ([prog] if prog else []) + rest[k + 1:]
        return scan_segment_tokens(toks2, depth + 1) if toks2 else None
    if b in ("docker", "podman", "nerdctl") and rest[:1] and rest[0] in ("run", "create"):
        vols = _opt_values(rest, ("-v",), ("--volume", "--mount"))
        for v in vols:
            low = v.lower()
            if "type=" in low or "source=" in low or "src=" in low:
                m = re.search(r"(?:source|src)=([^,]+)", v)
                host = m.group(1) if m else ""
                ro = bool(re.search(r"(?:^|,)(?:readonly|ro)(?:=true|=1)?(?:,|$)", low))
            else:
                parts = v.split(":")
                host = parts[0]
                ro = len(parts) > 2 and "ro" in parts[2].split(",")
            if not host or ro:
                continue
            hr = resolve(host)
            vault = STATE.get("vault")
            if (_wiki_material(host) or (hr and vault and vault != NO_VAULT and in_root(vault, hr))
                    or (hr and is_protected_or_ancestor(host))):
                return ("%s gives a container %s to write in, where the guard cannot see what it "
                        "does; mount it read-only (:ro)" % (b, host))
        return None
    if b in ("docker", "podman") and rest[:1] == ["cp"]:
        pos = [t for t in rest[1:] if not t.startswith("-")]
        if len(pos) == 2 and ":" not in pos[1].split("/", 1)[0] and _wiki_material(pos[1]):
            return "%s cp writes over %s" % (b, pos[1])
        return None
    if b in ("scp", "sftp"):
        for v in _opt_values(rest, ("-S",), ()):
            if norm_head(v) not in ("ssh",):
                return "%s -S runs %s in place of ssh" % (b, _short(v))
        for v in _opt_values(rest, ("-o",), ()):
            key, _s, val = v.partition("=")
            if key.strip().lower() in SSH_LOCAL_CMD_OPTS:
                r = _carried(val, "%s -o %s" % (b, key), depth)
                if r:
                    return r
        return None
    if b in ("npx", "bunx", "pnpx") or (b in ("pnpm", "yarn") and rest[:1] and rest[0] in (
            "dlx", "exec")) or (b in ("uv", "poetry", "pipenv", "conda", "mamba", "pixi")
                                and rest[:1] == ["run"]) or (b == "bundle" and rest[:1] == ["exec"]) \
            or (b == "npm" and rest[:1] and rest[0] in ("exec", "x")) or b == "uvx":
        start = 0 if b in ("npx", "bunx", "pnpx", "uvx") else 1
        tail = _runner_tail(rest, start)
        if not tail:
            return None
        if norm_head(tail[0]) in ("rimraf", "del-cli", "del", "trash", "trash-cli", "rm"):
            return scan_segment_tokens(["rm", "-rf"] + [t for t in tail[1:] if not t.startswith("-")],
                                       depth + 1)
        return scan_segment_tokens(tail, depth + 1)
    if b == "osacompile":
        # the script it compiles is read as osascript would read it: a
        # compiled script cannot be read when it is run later
        toks2, i = ["osascript"], 0
        while i < len(rest):
            t = rest[i]
            if t in ("-e", "-l") and i + 1 < len(rest):
                toks2 += [t, rest[i + 1]]
                i += 2
                continue
            if t in ("-o", "-c", "-r", "-t") and i + 1 < len(rest):
                i += 2
                continue
            if not t.startswith("-"):
                toks2.append(t)
            i += 1
        return scan_segment_tokens(toks2, depth + 1) if len(toks2) > 1 else None
    if b in _WATCH_CARRIERS:
        shorts, longs, positional = _WATCH_CARRIERS[b]
        codes = _opt_values(rest, shorts, longs)
        if positional:
            if "--" in rest:
                tail = rest[rest.index("--") + 1:]
                codes.append(" ".join(shlex.quote(t) for t in tail))
            else:
                codes.extend(t for t in rest if not t.startswith("-"))
        for code in codes:
            r = _carried(code, b, depth)
            if r:
                return r
        return None
    return None


# programs that run a command when files change or in parallel: the options
# that carry it, and whether their operands are commands
_WATCH_CARRIERS = {
    "nodemon": (("-x",), ("--exec",), False),
    "chokidar": (("-c",), ("--command",), False),
    "watchman-make": (("-r",), ("--run",), False),
    "watchexec": (("-s",), ("--shell",), True),
    "reflex": (("-s",), (), True),
    "concurrently": ((), (), True),
    "onchange": ((), (), True),
    "fswatch": ((), (), False),
}


_SYSTEM_BIN_RE = _Rx(r"^/(?:usr/(?:local/)?)?s?bin/[^/]+$|^/opt/homebrew/s?bin/[^/]+$")


def _write_then_run_extra(seg, b, rest, written, wdirs, trees):
    """Paths a segment writes beyond its redirections (round 3): -o/-O and
    --output values, tee's files, and copies' and moves' destinations."""
    out = []
    out.extend(_opt_values(rest, ("-o", "-O"), ("--output", "--output-document", "--outfile")))
    if b == "tee":
        out.extend(t for t in rest if not t.startswith("-"))
    if b in ("cp", "mv", "ln", "install", "ditto", "rsync", "gcp", "gmv", "gln", "ginstall"):
        plain = [x for x in rest if not x.startswith("-")]
        # a copy of an installed program (cp /bin/ls /tmp/myls) runs what it
        # always did; a never-list program copied is caught in written_then_run
        system = all(_SYSTEM_BIN_RE.match(resolve(s) or "") for s in plain[:-1])
        if len(plain) >= 2 and not system:
            dest = plain[-1]
            out.append(dest)
            for s in plain[:-1]:
                out.append(os.path.join(dest, os.path.basename(s.rstrip("/"))))
    if b == "mkdir":
        for t in rest:
            if not t.startswith("-"):
                r = resolve(t)
                if r:
                    wdirs.add(_fold(_real(r)))
    try:
        extracting, edest, _safe_x = _extract_info(b, rest)
    except Exception:
        extracting, edest = False, None
    if extracting:
        r = resolve(edest) if edest is not None else STATE.get("cwd")
        if r:
            trees.add(_fold(_real(r)))
    for dest in out:
        r = resolve(dest)
        if r:
            written.add(_fold(_real(r)))
            wdirs.add(_fold(_real(os.path.dirname(r))))


# ---------------------------------------------------------------- drivers
# (0.18.3 round 2) the rules that fail closed: an error inside one refuses
_CLOSED_RULES = ("rule_inplace", "rule_vim", "rule_make", "rule_code_carriers", "rule_output_files",
                 "rule_env_commands", "rule_interp_e", "rule_other_interp", "rule_eval", "rule_shell",
                 "rule_source", "rule_history_copy", "rule_perms", "rule_sed_exec",
                 "rule_rewriters", "rule_runners", "rule_unseen_args", "rule_git_store_move",
                 "rule_zsh_builtins", "rule_move_copy")


def scan_segment_tokens(toks, depth, seg=None, assigns=None, allow_root=False):
    if seg is None:
        seg = Seg()
        seg.toks = list(toks)
    if assigns is None:
        assigns = {}
    r = _scan_segment_rules(seg, depth, assigns, allow_root)
    if r or STATE.get("glob_pass"):
        return r
    # (0.18.4) a pattern in the wiki's own folder name, read again as the paths
    # it stands for (see _glob_vault_roots)
    new = _closed(_vault_glob_seg, seg)
    if new is None or isinstance(new, str):
        return new
    STATE["glob_pass"] = True
    try:
        return _scan_segment_rules(new, depth, assigns, allow_root)
    finally:
        STATE["glob_pass"] = False


def _scan_segment_rules(seg, depth, assigns, allow_root):
    r = _closed(rule_redirects, seg)
    if r:
        return r
    saved_fed = STATE.get("fed")
    STATE["fed_files"] = [t for op, t in seg.redirs if op == "<"]
    if any(norm_head(t) in ("xargs", "parallel", "gparallel") for t in seg.toks):
        STATE["fed"] = True   # a script run here is handed words nobody can see
    try:
        return _scan_segment_words(seg, depth, assigns, allow_root)
    finally:
        STATE["fed"] = saved_fed


def _scan_segment_words(seg, depth, assigns, allow_root):
    if not seg.toks:
        return None
    writes = []
    try:
        b, head, rest = peel(seg.toks, assigns, 0, writes)
    except Exception:
        b, head, rest = norm_head(seg.toks[0]), seg.toks[0], seg.toks[1:]
    r = _closed(rule_wrapper_writes, writes)
    if r:
        return r
    # (stage 3) Before the empty-head stop, so a bare `CLAUDECODE=` is read too.
    r = _safe(rule_owners_act, seg.toks, b or "", rest, assigns, head, seg)
    if r:
        return r
    if not b:
        return None
    closed = set(id(globals().get(nm)) for nm in _CLOSED_RULES)
    for fn, a in (
            (rule_protect_self, (b, rest)),
            (rule_inplace, (b, rest, seg.toks)),
            (rule_vim, (b, rest, depth)),
            (rule_make, (b, rest, depth)),
            (rule_code_carriers, (b, rest, seg, depth)),
            (rule_output_files, (b, rest)),
            (rule_rewriters, (b, rest, seg, depth)),
            (rule_runners, (b, rest, seg, depth, seg.toks)),
            (rule_unseen_args, (b, rest)),
            (rule_git_store_move, (b, rest)),
            (rule_zsh_builtins, (b, rest, seg, depth)),
            (rule_env_commands, (seg.toks, b, depth)),
            (rule_history_copy, (b, rest, seg.toks)),
            (rule_perms, (b, rest)),
            (rule_sed_exec, (b, rest)),
            (rule_ssh, (b, rest, depth, seg)),
            (rule_eval, (b, rest, depth)),
            (rule_shell, (b, rest, seg, depth)),
            (rule_source, (b, rest, depth)),
            (rule_python, (b, rest, seg, depth, assigns)),
            (rule_interp_e, (b, rest, seg, depth)),
            (rule_awk, (b, rest, seg, depth)),
            (rule_other_interp, (b, rest, seg, depth)),
            (rule_deleters, (b, head, rest, assigns, allow_root)),
            (rule_find, (b, rest, depth, assigns)),
            (rule_move_copy, (b, rest)),
            (rule_tee, (b, rest)),
            (rule_git, (b, rest, depth, assigns)),
            (rule_apply_patch, (b, rest, seg)),
            (rule_patch, (b, rest)),
            (rule_text_writers, (b, rest)),
            (rule_open, (b, rest)),
            (rule_direct_script, (b, head, rest, depth)),
    ):
        r = (_closed if id(fn) in closed else _safe)(fn, *a)
        if r:
            return r
    return None


def scan_command(command, depth=0, lifted=False):
    """Reason string if the command string contains a destructive step."""
    if not command or not isinstance(command, str):
        return None
    if depth > 0 or lifted:
        # (0.18.3 round 4) a cd inside a $( ), a heredoc's command or a shell's
        # -c code is not in force for the command around it
        keep = {k: (list(STATE[k]) if isinstance(STATE.get(k), list) else STATE.get(k))
                for k in ("cwd", "oldcwd", "alt_cwds", "dirstack", "cwd_scopes") if k in STATE}
        try:
            return _scan_command(command, depth, lifted)
        finally:
            # (0.18.3 round 5) a key that was not there is taken away again:
            # put back as None, it broke every cd read after a script file
            for k in ("cwd", "oldcwd", "alt_cwds", "dirstack", "cwd_scopes"):
                if k in keep:
                    STATE[k] = keep[k]
                else:
                    STATE.pop(k, None)
    return _scan_command(command, depth, lifted)


def _scan_command(command, depth=0, lifted=False):
    if depth > MAX_DEPTH:
        # (v0.9.2) As with the file cap: past the nesting limit the guard has
        # stopped reading, and saying nothing was found would be a claim about
        # text it never looked at.
        return ("this command nests shells deeper than the guard follows (%d); "
                "run the inner command on its own" % MAX_DEPTH)
    # (0.18.3 round 2) text the old reader lifts out of $( ) is not read again
    # by the new layer, which has read every $( ) of the command with its own
    # lexer already (the old lift can cut a $( ) at the wrong bracket)
    r = None if lifted else _closed(raw_check, command, depth)
    if r:
        return r
    r = _closed(zsh_text_check, command)
    if r:
        return r
    plain = _safe(_zsh_plain, command)
    if plain:
        r = scan_command(plain, depth + 1)
        if r:
            return r
    try:
        lines = parse(command)
    except Exception:
        seg = Seg()
        seg.toks = fallback_tokens(command)
        if any(norm_head(t) in CHDIR_HEADS for t in seg.toks):
            STATE["chdir"] = True
        return scan_segment_tokens(seg.toks, depth, seg)
    assigns = _safe(assignments, lines) or {}
    STATE.setdefault("assigns", {}).update(assigns)
    for m in _MKTEMP_ASSIGN_RE.finditer(command):
        if assigns.get(m.group(1), "").strip('"') == "$":   # the parse lifts the $( )
            STATE["assigns"][m.group(1)] = m.group(2)
    for m in _DATE_ASSIGN_RE.finditer(command):
        if assigns.get(m.group(1), "").strip('"') == "$":
            STATE["assigns"][m.group(1)] = m.group(2)
    for m in _ARRAY_SET_RE.finditer(command):
        STATE.setdefault("arrays", set()).add(m.group(1) or m.group(2) or m.group(3))
    if depth == 0 and len(command) < 20000:
        loops = STATE.setdefault("loopvals", {})
        for m in _FOR_LIST_RE.finditer(command):
            if m.group(1) in loops:
                loops[m.group(1)] = None   # set by two loops: not read this way
            else:
                loops[m.group(1)] = m.group(2).split()
    if _safe(changes_folder, lines, assigns):
        STATE["chdir"] = True  # stays set: an apply_patch step may be nested
    r = _closed(written_then_run, lines, assigns)
    if r:
        return r
    start_cwd, restored = STATE.get("cwd"), False
    for line in lines:
        if line.alone and not restored:
            # the lines read again one by one start from where the command did
            STATE["cwd"], restored = start_cwd, True
            STATE["cwd_scopes"] = []
        for inner in line.live:
            r = scan_command(inner, depth + 1)
            if r:
                return "a heredoc the shell expands runs a command: %s" % r
        for seg in line.segs:
            r = _scan_seg_all_cwds(seg, depth, assigns)
            if r:
                return r
            # (0.18.3 round 5) closed: a cd the guard failed to follow would
            # leave every path after it read in the wrong folder
            r = _closed(apply_chdir, seg, assigns)
            if r:
                return r
            r = _closed(_record_links, seg, assigns)
            if r:
                return r
        for inner in (_safe(substitutions, line.text) or []):
            r = scan_command(inner, depth + 1, lifted=True)
            if r:
                return "command substitution: %s" % r
    return None


def _segment_head(seg, assigns):
    try:
        return peel(seg.toks, assigns)
    except Exception:
        if not seg.toks:
            return "", "", []
        return norm_head(seg.toks[0]), seg.toks[0], seg.toks[1:]


def apply_chdir(seg, assigns):
    """(v0.9.2) Follow a `cd` so the paths after it are resolved where they
    will actually be read.

    Until now every path in a command was resolved against the folder the hook
    was started in, whatever the command did first. That let `cd /tmp && mv
    <vault>/wiki .` move the wiki out, `.` having been read as the vault, and it
    refused `cd /tmp && rm -rf mydir`, which touches nothing of anyone's. A cd
    whose target cannot be resolved leaves the cwd alone and the existing
    conservative flag set, which is the safe way to be uncertain.
    """
    # (0.18.3 round 4) A cd is followed only where it is sure to be in force for
    # what comes next: at the level the command runs at (not in a function
    # body, an if, a loop or a { } group), not after && or || or before | or &,
    # and in a ( ) or $( ) only until it closes. Anywhere else the folder it
    # names is kept as a second folder, and the commands after it are read in
    # both. pushd and popd keep the folder stack; zsh's `cd OLD NEW` and the
    # stack's +N and -N are read as second folders.
    b, _head, rest = _segment_head(seg, assigns)
    if b not in CHDIR_HEADS:
        return
    cur = STATE["cwd"]
    stack = _state_list("dirstack")
    scopes = _state_list("cwd_scopes")
    level = scopes[-1][0] if scopes else 0
    prev, nxt, nest = getattr(seg, "prev", None), getattr(seg, "nxt", None), getattr(seg, "nest", 0)
    opens = bool(prev) and prev.endswith("(") and nest > level
    certain = ((opens or (nest == level and prev in (None, ";")))
               and (nxt is None or nxt in (";", "&&") or nxt.startswith(")")))
    args = [x for x in rest if not x.startswith(("-", "+")) or x == "-"]
    if any(re.fullmatch(r"[+-]\d+", x) for x in rest) or (b == "pushd" and not args):
        for d in stack + [STATE.get("oldcwd")]:
            _add_alt_cwd(d)
        return
    if b == "popd":
        if not stack:
            return
        if certain:
            _move_cwd(stack.pop(), opens, nest, cur)
        else:
            _add_alt_cwd(stack[-1])
        return
    if b == "cd" and len(args) >= 2:
        # zsh: the first OLD in the folder's path becomes NEW
        if args[0] in cur:
            r = resolve(cur.replace(args[0], args[1], 1))
            _add_alt_cwd(r if r and os.path.isdir(r) else None)
        _add_alt_cwd(resolve(args[1]))
        return
    target = args[0] if args else (os.path.expanduser("~") if b == "cd" else None)
    if not target:
        return
    if target == "-":
        # (0.18.3 round 2) `cd -` goes back to the folder before the last cd
        if STATE.get("oldcwd"):
            if certain:
                _move_cwd(STATE["oldcwd"], opens, nest, cur)
            else:
                _add_alt_cwd(STATE["oldcwd"])
        return
    resolved = resolve(target)
    # (v5.1) on a remote Mac the folder cannot be checked here: a resolvable
    # cd is followed, so `cd <remote vault> && mv wiki/x ~/` is read in the vault
    if resolved and (os.path.isdir(resolved) or (STATE.get("remote") and target != "-")):
        if not certain:
            _add_alt_cwd(resolved)
            return
        if b == "pushd":
            stack.append(cur)
        alts = _state_list("alt_cwds")
        moved = []
        for a in alts:
            STATE["cwd"] = a
            r = resolve(target)
            moved.append(r if r and os.path.isdir(r) else a)
        STATE["cwd"] = cur
        alts[:] = []
        _move_cwd(resolved, opens, nest, cur)
        for a in moved:
            _add_alt_cwd(a)


def _state_list(key):
    """(0.18.3 round 5) STATE[key] as a list, made when missing or None."""
    v = STATE.get(key)
    if not isinstance(v, list):
        v = STATE[key] = []
    return v


def _add_alt_cwd(d):
    """(0.18.3 round 4) A folder the command may be in from here on."""
    if not d:
        return
    alts = _state_list("alt_cwds")
    if d != STATE.get("cwd") and d not in alts and len(alts) < 8:
        alts.append(d)


def _move_cwd(new, opens, nest, cur):
    if opens:
        _state_list("cwd_scopes").append((nest, cur, STATE.get("oldcwd")))
    STATE["oldcwd"], STATE["cwd"] = cur, new


def _leave_cwd_scopes(seg):
    """Back to the folder a ( ) or $( ) was entered from, once it closes."""
    scopes = STATE.get("cwd_scopes")
    nest = getattr(seg, "nest", 0)
    while scopes and nest < scopes[-1][0]:
        _lvl, cwd, old = scopes.pop()
        STATE["cwd"], STATE["oldcwd"] = cwd, old


_LN_VALUE_OPTS = {"-t", "--target-directory", "-S", "--suffix"}


# (0.18.3 round 4) A word that stands for a list the guard cannot see: the
# positional parameters ("$@", "$*", $1), an array (${a[@]}, or $a where the
# command sets a=( … )), or any word naming git's subcommand by a value.
_UNSEEN_RE = _Rx(r"\$(?:[@*]|\{[@*]\}|[0-9]|\{[0-9]+\}|\{#?[A-Za-z_]\w*\[[@*]\]\}"
                        r"|\{[@*]:[^}]*\})")
_ARRAY_SET_RE = _Rx(r"(?:^|(?<=[\s;&|(]))([A-Za-z_]\w*)\+?=\(|"
                           r"(?:declare|typeset|local|set)\s+-[aAN]*[aA]\s+([A-Za-z_]\w*)|"
                           r"read\s+(?:-\w+\s+)*-a\s+([A-Za-z_]\w*)")
_UNSEEN_MOVERS = {"mv", "gmv", "cp", "gcp", "ln", "gln", "install", "ginstall", "ditto",
                  "rsync", "rm", "grm", "rmdir", "unlink", "srm", "shred", "trash",
                  "truncate", "chmod", "chflags", "dd", "tee"}
_GIT_SEEN_OK = {"log", "show", "diff", "status", "blame", "grep", "ls-files", "ls-tree",
                "rev-parse", "describe", "shortlog", "cat-file", "rev-list", "add",
                "whatchanged", "help", "version"}


def _unseen_word(t):
    if _UNSEEN_RE.search(t):
        return True
    m = re.fullmatch(r"\$\{?([A-Za-z_]\w*)\}?", t)
    return bool(m and m.group(1) in (STATE.get("arrays") or ()))


def rule_unseen_args(b, rest):
    """(0.18.3 round 4) `set -- wiki /tmp/gone; mv "$@"`, `f() { git "$@"; }; f
    clean -fdx`, `a=(reset --hard HEAD~3); git $a`: the words the program is
    handed are not in the command. A program that moves, copies over, deletes
    or rewrites files, handed such a list, is refused, as rm already is for a
    target it cannot place; so is git when the subcommand itself is such a
    word, or when a subcommand that can delete or rewrite is handed a list."""
    k = _git_adds_paths(rest) if b == "git" else None
    if k is not None:
        rest = rest[:k]
    if b in _UNSEEN_MOVERS:
        for t in rest:
            if _unseen_word(t):
                return ("%s is handed %s, a list of words the command does not show, so the "
                        "guard cannot see what it moves, copies over or deletes" % (b, t))
        return None
    if b != "git":
        return None
    i, n = 0, len(rest)
    while i < n:
        t = rest[i]
        if t in GIT_GLOBAL_ARG:
            i += 2
            continue
        if t.startswith("-"):
            i += 1
            continue
        break
    if i >= n:
        return None
    sub = rest[i]
    if sub == PY_ARG:
        # (0.18.3 round 5) a Python script's own git(*args) helper, as the
        # hub's tools have: read as script files were before this rule
        return None
    if "$" in sub or "`" in sub or _unseen_word(sub):
        return ("git's subcommand is %s, a value the command does not show, so the guard "
                "cannot see what git does" % sub)
    if sub not in _GIT_SEEN_OK:
        for t in rest[i + 1:]:
            if _unseen_word(t):
                return ("git %s is handed %s, a list of words the command does not show, so "
                        "the guard cannot see what it does" % (sub, t))
    return None


def _record_links(seg, assigns):
    """(0.18.3 round 4) The names of links an `ln` in this command makes. The
    link does not exist while the guard reads, so a path through it (the
    link's name followed by `/`) cannot be placed: it may be any folder."""
    b, _head, rest = _segment_head(seg, assigns)
    if b not in ("ln", "gln"):
        return
    args, tdir, i = [], None, 0
    while i < len(rest):
        t = rest[i]
        if t in _LN_VALUE_OPTS:
            if t in ("-t", "--target-directory") and i + 1 < len(rest):
                tdir = rest[i + 1]
            i += 2
            continue
        if t.startswith("--target-directory="):
            tdir = t.split("=", 1)[1]
        elif not t.startswith("-") or t == "-":
            args.append(t)
        i += 1
    names = []
    if tdir:
        names += [tdir.rstrip("/") + "/" + os.path.basename(a.rstrip("/")) for a in args]
    elif len(args) == 1:
        names.append(os.path.basename(args[0].rstrip("/")))
    elif len(args) >= 2:
        dest = args[-1]
        if len(args) == 2:
            names.append(dest.rstrip("/") or dest)
        r = resolve(dest)
        if dest.endswith("/") or (r and os.path.isdir(r)) or len(args) > 2:
            names += [dest.rstrip("/") + "/" + os.path.basename(a.rstrip("/")) for a in args[:-1]]
    links = STATE.setdefault("made_links", [])
    for nm in names:
        if not nm:
            continue
        forms = {nm}
        r = resolve(nm)
        if r:
            forms.add(r)
            forms.add(_real(os.path.dirname(r)).rstrip("/") + "/" + os.path.basename(r))
        for f in forms:
            if f not in links and len(links) < 64:
                links.append(f)


_LINK_BOUNDARY = " \t'\"=:(,;[{<>|&"


def _through_made_link(seg):
    """A word naming a path through a link made earlier in this command."""
    links = STATE.get("made_links")
    if not links:
        return None
    words = list(seg.toks) + [t for _op, t in seg.redirs]
    for w in words:
        if not w:
            continue
        for f in links:
            k = w.find(f + "/")
            while k >= 0:
                if k == 0 or w[k - 1] in _LINK_BOUNDARY:
                    return ("%s goes through %s, a link this command makes, so the guard cannot "
                            "place it" % (_short(w), f))
                k = w.find(f + "/", k + 1)
        if "/" in w and not w.startswith("-"):
            r = resolve(w)
            if r:
                for f in links:
                    if f.startswith("/") and (r + "/").startswith(f + "/") and r != f:
                        return ("%s goes through %s, a link this command makes, so the guard "
                                "cannot place it" % (_short(w), f))
    return None


def _scan_seg_all_cwds(seg, depth, assigns):
    """scan_segment_tokens in the followed folder and in every second folder."""
    _leave_cwd_scopes(seg)
    r = _through_made_link(seg)
    if r:
        return r
    r = scan_segment_tokens(seg.toks, depth, seg, assigns)
    if r:
        return r
    alts = STATE.get("alt_cwds") or []
    if not alts:
        return None
    cwd, old = STATE["cwd"], STATE.get("oldcwd")
    try:
        for a in list(alts):
            STATE["cwd"] = a
            r = scan_segment_tokens(seg.toks, depth, seg, assigns)
            if r:
                return r + " (read in %s, where an earlier cd may leave it)" % a
    finally:
        STATE["cwd"], STATE["oldcwd"] = cwd, old
    return None


def written_then_run(lines, assigns):
    """(v0.9.2) A file written and then run inside the same command.

    `echo 'rm -rf wiki' > /tmp/z.sh && bash /tmp/z.sh` defeated the file scanner
    completely: the scan reads /tmp/z.sh as it stands now, which is not what is
    about to be in it. Splitting the two across two commands leaves both
    readable, and is the only thing this asks for.
    """
    # (0.18.3 round 3) Compared without regard to letter case (a Mac's disk
    # ignores it), relative paths read in the folder each `cd` leaves, and
    # written also covers -o and --output values, tee, and the destinations of
    # cp, mv, ln, install, ditto and rsync. A PATH that puts a folder written
    # here, or a temporary folder, ahead of the rest is refused too.
    saved_cwd = STATE.get("cwd")
    try:
        return _written_then_run(lines, assigns)
    finally:
        STATE["cwd"] = saved_cwd


_LOAD_PATH_VARS = ("PATH", "PYTHONPATH", "NODE_PATH", "PERL5LIB", "PERLLIB", "RUBYLIB",
                   "DYLD_LIBRARY_PATH", "DYLD_FRAMEWORK_PATH", "DYLD_FALLBACK_LIBRARY_PATH",
                   "LD_LIBRARY_PATH", "GEM_PATH", "GEM_HOME", "PYTHONHOME", "PYTHONUSERBASE")


def _path_prepends(t, assigns):
    """The folders a PATH-like assignment puts ahead of the usual ones (for
    PATH, those before $PATH; for a library path, all of them)."""
    m = re.match(r"^(%s)=(.*)$" % "|".join(_LOAD_PATH_VARS), t, re.S)
    if not m:
        return []
    out = []
    for part in m.group(2).strip("'\"").split(":"):
        if re.fullmatch(r"\$\{?%s\}?" % m.group(1), part):
            if m.group(1) == "PATH":
                break
            continue
        if part:
            out.append(part)
    return out


def _find_runs_found(rest):
    """find's start folders when it runs a found file (-exec sh {}, -exec {})."""
    starts = []
    for t in rest:
        if t.startswith("-") or t in ("(", "!", "__LP__"):
            break
        starts.append(t)
    for k, t in enumerate(rest):
        if t in ("-exec", "-execdir", "-ok", "-okdir") and k + 1 < len(rest):
            prog = rest[k + 1]
            if prog == "{}" or norm_head(prog) in SHELLS | PYTHONS | {
                    "node", "perl", "ruby", "osascript", "source", "."}:
                return starts or ["."]
    return []


def _written_then_run(lines, assigns):
    written, wdirs, trees = set(), set(), set()
    tmps = [_fold(_real(r)) for r in tmp_roots()] + [_fold(_real(r)) for r in throwaway_roots()]
    all_segs = [seg for line in lines for seg in line.segs]
    for si, seg in enumerate(all_segs):
        if seg.toks or seg.redirs:
            b, head, rest = _segment_head(seg, assigns)
            for t in seg.toks:
                for d in _path_prepends(t, assigns):
                    r = resolve(d, assigns)
                    fr = _fold(_real(r)) if r else None
                    later = si + 1 < len(all_segs) or bool(
                        head and b not in ("export", "declare", "typeset", "local"))
                    if later and fr and (fr in wdirs or fr in written or any(
                            fr == x or fr.startswith(x + "/") for x in tmps)):
                        return ("%s puts %s ahead of the usual folders, where a program or "
                                "library written there can stand in for what a later command "
                                "runs; leave it out" % (t.split("=", 1)[0], d))
                if t not in ("export", "declare", "typeset", "local") and not ASSIGN_RE.match(t):
                    break
            candidates = []
            if head:
                candidates.append(head)
            if b in SHELLS or b in PYTHONS or b in AWKS or b in OTHER_INTERP \
                    or b in ("node", "perl", "ruby", "php", "osascript", "source", "."):
                candidates.extend(x for x in rest if not x.startswith("-"))
                candidates.extend(target for op, target in seg.redirs if op == "<")
            for c in candidates:
                r = resolve(c)
                fc = _fold(_real(r)) if r else None
                if fc and (fc in written or any(fc.startswith(t + "/") for t in trees)):
                    return ("`%s` is written and then run by the same command, so it "
                            "cannot be read before it runs. Write it, then run it in a "
                            "second command" % c)
            if b in ("find", "gfind"):
                for s in _find_runs_found(rest):
                    r = resolve(s)
                    fs = _fold(_real(r)) if r else None
                    if fs and (fs in wdirs or fs in trees or any(
                            w.startswith(fs + "/") for w in written | trees)):
                        return ("find runs files under %s that the same command writes, so they "
                                "cannot be read before they run; run them in a second command" % s)
            if b in ("cd", "pushd") and STATE.get("cwd"):
                plain = [x for x in rest if not x.startswith("-")]
                r = resolve(plain[0]) if plain else os.path.expanduser("~")
                STATE["cwd"] = r if r else STATE["cwd"]
            for op, target in seg.redirs:
                if op in TRUNC_OPS or op in (">>", "&>>"):
                    r = resolve(target)
                    if r:
                        written.add(_fold(_real(r)))
                        wdirs.add(_fold(_real(os.path.dirname(r))))
            _write_then_run_extra(seg, b, rest, written, wdirs, trees)
            # (0.18.3 round 2) a program made in the same command: compiled
            # with -o, or a never-list program copied or linked under a new name
            made = []
            if b in ("cc", "gcc", "clang", "c++", "g++", "clang++", "swiftc", "ld", "go",
                     "rustc", "tcc", "zig", "xcrun"):
                made.extend(_opt_values(rest, ("-o",), ("--output",)))
            if b in ("cp", "ln", "install", "ditto", "rsync", "gcp", "gln"):
                plain = [x for x in rest if not x.startswith("-")]
                if len(plain) >= 2 and norm_head(plain[0]) in (DELETERS | {
                        "shred", "srm", "trash", "truncate", "dd", "mv", "sh", "bash", "zsh",
                        "ksh", "dash", "git", "find", "perl", "python3", "python", "ruby",
                        "node", "osascript"}):
                    dest = plain[-1]
                    made.append(dest)
                    made.append(os.path.join(dest, os.path.basename(plain[0])))
            for dest in made:
                r = resolve(dest)
                if r:
                    written.add(_fold(_real(r)))
    return None


# ---------------------------------------------------------------- patches
PATCH_FILE_MARKS = (("*** add file:", "add"), ("*** delete file:", "delete"),
                    ("*** update file:", "update"))
PATCH_MOVE_MARK = "*** move to:"
PATCH_END_MARK = "*** end patch"


def patch_ops(text):
    """[(op, path)] in order, read as Codex's own patch reader reads them
    (streaming_parser.rs). Outside an Update hunk the reader trims a line
    before looking for a header, so an indented header counts. Inside one it
    trims the right-hand side only: a header counts at column 0, and an
    indented line is the page's own text (content is prefixed '+', '-' or a
    space). Letter case and a missing space after the colon are forgiven
    here, which errs towards refusing. One pass, no regular expression."""
    ops, in_update = [], False
    for raw in text.split("\n"):
        line = raw.rstrip() if in_update else raw.strip()
        if not line.startswith("***"):
            continue
        low = line.lower()
        for mark, op in PATCH_FILE_MARKS:
            if low.startswith(mark):
                ops.append((op, line[len(mark):].strip()))
                in_update = op == "update"
                break
        else:
            if low.startswith(PATCH_MOVE_MARK):
                ops.append(("move", line[len(PATCH_MOVE_MARK):].strip()))
            elif low.startswith(PATCH_END_MARK):
                in_update = False
    return ops


def loose_patch_line(text):
    """True if any line, however indented, asks for a delete or a move."""
    for raw in text.split("\n"):
        low = raw.strip().lower()
        if low.startswith("*** delete file:") or low.startswith(PATCH_MOVE_MARK):
            return True
    return False


def patch_path(path):
    """The absolute path a patch line names, taken literally as the patch tool
    takes it: no ~, no $VAR. None when it cannot be placed (no cwd, NUL)."""
    if not path or "\x00" in path:
        return None
    if not os.path.isabs(path):
        if not STATE["cwd"]:
            return None
        path = os.path.join(STATE["cwd"], path)
    return path


def patch_throwaway(path):
    """True iff the literal path lies outside the vault, under a throwaway root."""
    p = patch_path(path)
    if p is None:
        return False
    real = _guard_realpath(p)
    if STATE["vault"] and inside(real, STATE["vault"]):
        return False
    return any(real.startswith(root + os.sep) for root in throwaway_roots())


def patch_key(target):
    """One name per file on a filesystem that ignores case and accent form."""
    return unicodedata.normalize("NFC", _guard_realpath(target)).casefold()


def scan_patch(text):
    """Reason string if an apply_patch body deletes a file, moves one out of
    the vault or over another, or adds a file where one already exists,
    on disk or earlier in the same patch."""
    vault = STATE["vault"] if STATE["cwd"] else None
    moving, claimed = None, set()
    for op, path in patch_ops(text):
        if op == "update":
            moving = path
            continue
        if op == "delete":
            moving = None
            if _safe(patch_throwaway, path):
                continue
            return "deletes a file (apply_patch, Delete File: %s)" % path
        if op == "add":
            moving = None
            target = patch_path(path)
            if target is None:
                # Cannot be placed: judge the instruction files by name.
                if os.path.basename(path) in CONTENT_FILES:
                    return ("writes over an existing file (apply_patch, "
                            "Add File: %s)" % path)
                continue
            if os.path.lexists(target):
                return ("writes over an existing file (apply_patch, "
                        "Add File: %s)" % path)
            key = patch_key(target)
            if key in claimed:
                return ("writes twice to the same new file in one patch "
                        "(apply_patch, Add File: %s)" % path)
            claimed.add(key)
            continue
        # Move to: the destination of the Update File named just above.
        src = patch_path(moving) if moving else None
        dest = patch_path(path)
        source_name, moving = moving, None
        # (v5.1) the known vaults, whatever the cwd
        src_k = known_root_of(src) if src else None
        if src_k and (dest is None or not in_root(dest, src_k)):
            return ("moves vault material out of the vault "
                    "(apply_patch, Move to: %s)" % path)
        if vault:
            if src is None or inside(src, vault):
                if dest is None or not inside(dest, vault):
                    sink = _safe(forbidden_destination, path)
                    if sink:
                        return "apply_patch move %s" % sink
                    return ("moves vault material out of the vault "
                            "(apply_patch, Move to: %s)" % path)
        else:
            sink = _safe(forbidden_destination, path)
            if sink:
                return "apply_patch move %s" % sink
            if source_name is None or is_content_path(source_name):
                # No cwd, so nothing can be placed: a content page may move
                # only to another content location, judged by name.
                text_dest = os.path.normpath(path)
                if (os.path.isabs(text_dest) or text_dest.startswith("..")
                        or not any(text_dest.startswith(d + "/") for d in CONTENT_DIRS)):
                    return ("moves vault material out of the vault "
                            "(apply_patch, Move to: %s)" % path)
        if dest is not None:
            if os.path.lexists(dest):
                return ("moves over an existing file (apply_patch, "
                        "Move to: %s)" % path)
            key = patch_key(dest)
            if key in claimed:
                return ("moves onto a file written earlier in the same patch "
                        "(apply_patch, Move to: %s)" % path)
            claimed.add(key)
    return None


def scan_patch_guarded(text):
    """scan_patch, except that a failure while reading refuses a patch that
    holds a delete or move line rather than letting it through."""
    try:
        return scan_patch(text)
    except Exception:
        if loose_patch_line(text):
            return ("holds a delete or move line in a patch the guard could "
                    "not finish reading (apply_patch)")
        # (0.18.4) a patch the guard could not finish is not known to be safe
        return CLOSED_MSG % "an error in reading the patch"


BLOCK_MSG = (
    "Blocked by the vault safety gate (bash-guard.py): %s. "
    "This is on the never-list (delete, overwrite, move out of the vault, "
    "force-push, history rewrite). Do not look for another spelling of the "
    "same action. Keep moves and copies inside the vault (raw/processed/, "
    "archive/, outputs/), append rather than overwrite, and write new files "
    "with your file-writing tool; deleting is allowed only for throwaway files under "
    "/tmp, $TMPDIR or the caches, named by a resolvable path. If something "
    "else genuinely needs deleting, restoring or rewriting, tell the owner "
    "exactly what and why and let them do it themselves in Finder or "
    "Terminal; git holds the undo path. "
    # (0.18.4) one sentence the assistant can hand on as it stands
    "A sentence for the owner: \"The safety guard stopped this step before it "
    "ran, so the step changed nothing. If it still needs doing, I will tell you "
    "what it is and exactly how you can do it.\"\n"
)

# (0.18.3 round 3) A command the guard could not read is not known to be on the
# never-list, so its refusal ends in its own words: write it plainly or split
# it, and only if it does delete, overwrite or move material out of the wiki is
# it a never-list action not to be tried another way.
UNREAD_MSG = (
    "Blocked by the vault safety gate (bash-guard.py): %s. "
    "The guard could not read this command, so it was not run. Write it with "
    "every program and path spelled out, or split it into smaller commands. If "
    "what it does is delete, overwrite or move material out of the wiki, it is on "
    "the never-list and should not be tried another way. "
    "A sentence for the owner: \"The safety guard could not read this step, so "
    "it did not run and changed nothing. I will try to write it more plainly, and "
    "ask you if I cannot.\"\n"
)
CANNOT_READ_MARKS = (
    "the guard could not finish reading this command (",
    "is made when the command runs, so the guard cannot know what it runs",
    "the guard cannot read this command the way the shell will",
    "more than the %d the guard reads in time" % MAX_COMMAND_CHARS,
    "a link this command makes, so the guard cannot place it",
    "a list of words the command does not show",
    "a value the command does not show, so the guard cannot see what git does",
    "takes longer to check than the guard is given",
)

# (v5.4) An error inside one of the older rules leaves a command half read. Most
# commands then pass, so a bug in one rule cannot lock an owner out of the wiki;
# one holding any of these words is refused instead. (0.18.4) An error in the
# framework around the rules refuses every command: see _main.
DANGER_RE = _Rx(
    r"(?<![\w-])(?:rm|rmdir|unlink|rmtree|shred|osascript)(?![\w-])"
    r"|\bgit\b[^|;&\n]*\bpush\b[^|;&\n]*(?:--force|\s-[A-Za-z]*f|\s\+)"
    r"|\bgit\b[^|;&\n]*\breset\b[^|;&\n]*--hard"
    r"|\|\s*(?:sudo\s+)?(?:/\S*/)?(?:ba|z|da|k)?sh\b", re.I)
ERROR_MSG = (
    "the guard hit an internal error while checking this command, and the "
    "command holds '%s', so it is refused rather than let through unread")
ASK_MSG = (
    "The vault safety gate (bash-guard.py) asks first: %s. Git history is how "
    "the wiki is put back, and this changes it. Allow it only if you meant to.")


def _under_codex(data):
    """(v5.4) True when ChatGPT (Codex) sent the call: its own field, its own
    tool, or this guard running from ChatGPT's hooks folder."""
    if "turn_id" in data or data.get("tool_name") == "apply_patch":
        return True
    try:
        home = os.path.dirname(os.path.dirname(_guard_realpath(__file__)))
    except Exception:
        return False
    if os.path.basename(home) == ".codex":
        return True
    return bool(CODEX_HOME_DIR) and home == _guard_realpath(CODEX_HOME_DIR)


def _main():
    global _T0
    _T0 = time.monotonic()
    try:
        data = json.load(sys.stdin)
        tool = data.get("tool_name")
        if tool not in ("Bash", "apply_patch"):
            sys.exit(0)
        command = (data.get("tool_input") or {}).get("command", "")
        if not command or not isinstance(command, str):
            sys.exit(0)
        cwd = data.get("cwd")
        if isinstance(cwd, str) and cwd and os.path.isdir(cwd):
            STATE["cwd"] = os.path.abspath(cwd)
        STATE["codex"] = bool(_safe(_under_codex, data))
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)  # fail open only on a malformed payload
    _start_watchdog()
    STATE["typed"] = command
    try:
        if STATE["cwd"]:
            STATE["vault"] = find_vault(STATE["cwd"])
        if tool == "apply_patch":
            reason = scan_patch_guarded(command)
        elif len(command) > MAX_COMMAND_CHARS:
            reason = ("this command is %d characters long, more than the %d the guard reads in "
                      "time; split it, or put a long text in a file first"
                      % (len(command), MAX_COMMAND_CHARS))
        else:
            reason = scan_command(command)
            # rule_apply_patch reads a patch fed to an apply_patch step. This
            # second look covers a step it could not see (behind a wrapper the
            # guard does not peel): the operation lines are read the same.
            if not reason and "*** Begin Patch" in command:
                reason = scan_patch_guarded(command)
    except _OutOfTime:
        reason = TIME_MSG
    except RecursionError:
        reason = CLOSED_MSG % "it nests deeper than the guard follows"
    except Exception as e:
        # (0.18.4) An error in the framework used to let the command through
        # unless it held an obvious danger word. The payload has been read by
        # this point, so refusing cannot freeze the hook, and the error is
        # named, so a bug shows itself instead of opening a door.
        reason = CLOSED_MSG % ("%s in the guard's framework" % type(e).__name__)
    _stop_watchdog()
    if not reason and STATE.get("errors"):
        m = DANGER_RE.search(command)
        if m:
            reason = ERROR_MSG % " ".join(m.group(0).split())
    if reason:
        unread = any(m in reason for m in CANNOT_READ_MARKS)
        sys.stderr.write((UNREAD_MSG if unread else BLOCK_MSG) % reason)
        sys.exit(2)
    if STATE.get("ask"):
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": ASK_MSG % "; ".join(dict.fromkeys(STATE["ask"]))}}) + "\n")
    sys.exit(0)


def main():
    try:
        _main()
    except _OutOfTime:
        _stop_watchdog()
        sys.stderr.write(UNREAD_MSG % TIME_MSG)
        sys.exit(2)


if __name__ == "__main__":
    main()
