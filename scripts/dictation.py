#!/usr/bin/env python3
"""dictation.py - what Moblee can read, without changing anything, about the
optional dictation extra: Handy, a free and open-source (MIT) speech-to-text
app for the Mac that types into any text field, with its speech model on the
owner's own Mac (0.17.0).

The checklist (scripts/moblee-setup.py, the "dictation" item) and the
check-up (scripts/moblee-doctor.py) both load this file, so the two never
read Handy differently. Nothing here installs, opens, runs or writes anything.
The one command it may run is `pgrep`, to ask whether Handy is running.

Where each fact comes from (Handy 0.10.0, read 7 November 2026):

  - The app is com.pais.handy, its program is Contents/MacOS/handy, and its
    settings are kept in ~/Library/Application Support/com.pais.handy/
    settings_store.json under the key "settings" (src-tauri/tauri.conf.json
    and src-tauri/src/settings.rs, SETTINGS_STORE_PATH).
  - The key that starts dictation is settings.bindings.transcribe.current_binding.
    On a Mac it starts as "option+space" (settings.rs, get_default_settings).
    Keys are written in lower case and joined by "+", with left and right
    forms such as "option_left".
  - The speech model chosen is settings.selected_model; empty until the
    owner picks one (settings.rs; onboarding_completed follows it).
  - Its releases are signed with a Developer ID and notarised. The team is
    UWFLB4GC25 (codesign -dv and spctl on a copy installed from the project's
    own release). The checklist, the check-up and the app check every copy
    against it as a requirement codesign must prove (MAKER_REQUIREMENT), and
    with Gatekeeper.

Which other apps start on the same keys, and the source for each:

  - ChatGPT's app for the Mac opens its chat bar with Option and Space unless
    the owner changed it (OpenAI help, "Work with apps on macOS").
  - superwhisper starts and stops recording with Option and Space unless the
    owner changed it (superwhisper docs, "Essential settings").

What cannot be read, and is said plainly instead of guessed:

  - The keys of other dictation apps (Aqua Voice, MacWhisper, Spokenly,
    VoiceInk, Wispr Flow): each keeps them in its own private form. Moblee
    says such an app is on the Mac and that it cannot tell which keys it uses.
  - The Mac's own Dictation, when the owner has given it keys of their own.
    Its ready-made choices (the Globe key, Control twice, Command twice) never
    use Option and Space, so they cannot clash with Handy's first keys.
  - Whether Microphone and Accessibility are allowed: macOS keeps that where
    only the owner's own settings can see it. Handy itself says when one is
    missing.

Standard library only; Python 3.9.
"""
from __future__ import annotations

import json
import plistlib
import subprocess
from pathlib import Path

BUNDLE_ID = "com.pais.handy"
TEAM_ID = "UWFLB4GC25"
# (0.18.0 review) What a copy must prove to codesign to count as the maker's:
# signed through Apple, by a certificate issued to that team. Checked with
# `codesign --verify --strict -R=<this>`, never read from `codesign -dv`'s
# lines, which a copy signed by anyone can fill with its own words.
MAKER_REQUIREMENT = 'anchor apple generic and certificate leaf[subject.OU] = "' + TEAM_ID + '"'
APP_NAME = "Handy.app"
PROGRAM = "Contents/MacOS/handy"
FIRST_KEYS = "option+space"

# Apps that start on Handy's first keys unless the owner changed them.
SAME_KEYS = [
    # (name the owner knows, app bundle name, the keys it starts with)
    ("ChatGPT's app", "ChatGPT.app", "option+space"),
    ("superwhisper", "superwhisper.app", "option+space"),
]
# Other dictation apps, whose keys Moblee cannot read. In alphabetical order,
# so the list favours none of them.
OTHER_DICTATION = [
    ("Aqua Voice", "Aqua Voice.app"),
    ("MacWhisper", "MacWhisper.app"),
    ("Spokenly", "Spokenly.app"),
    ("VoiceInk", "VoiceInk.app"),
    ("Wispr Flow", "Wispr Flow.app"),
]

# The plain sentence the offer carries about what the check can and cannot see.
LIMITS = ("Moblee checks Handy's keys against ChatGPT's app and superwhisper, which start on the "
          "same keys. It cannot read the keys of other dictation apps, or of the Mac's own "
          "Dictation if you gave it keys of your own, so try it once after setting it up.")


def app_roots(home: Path) -> list:
    return [Path("/Applications"), Path(home) / "Applications"]


def find_app(name: str, roots: list) -> Path | None:
    for root in roots:
        p = Path(root) / name
        if p.is_dir():
            return p
    return None


def handy_app(home: Path, roots: list | None = None) -> Path | None:
    return find_app(APP_NAME, roots if roots is not None else app_roots(home))


def settings_file(home: Path) -> Path:
    return Path(home) / "Library" / "Application Support" / BUNDLE_ID / "settings_store.json"


def read_settings(home: Path):
    """Handy's settings: a dict; {} when Handy has never been opened here (no
    file yet); None when the file is there and cannot be read."""
    path = settings_file(home)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    s = data.get("settings") if isinstance(data, dict) else None
    return s if isinstance(s, dict) else None


def hotkey(settings) -> str:
    """The keys that start dictation, as Handy writes them."""
    try:
        keys = settings["bindings"]["transcribe"]["current_binding"]
    except (KeyError, TypeError):
        return FIRST_KEYS
    return keys.strip().lower() if isinstance(keys, str) and keys.strip() else FIRST_KEYS


def model_chosen(settings) -> bool | None:
    """True once a speech model is chosen; None when the settings cannot be read."""
    if settings is None:
        return None
    m = settings.get("selected_model")
    return isinstance(m, str) and bool(m.strip())


_KEY_WORDS = {
    "option": "Option", "alt": "Option", "command": "Command", "cmd": "Command", "super": "Command",
    "meta": "Command", "control": "Control", "ctrl": "Control", "shift": "Shift", "space": "Space",
    "fn": "Fn", "escape": "Escape", "esc": "Escape", "return": "Return", "enter": "Return", "tab": "Tab",
}
_SAME = {"alt": "option", "cmd": "command", "super": "command", "meta": "command", "ctrl": "control",
         "esc": "escape", "enter": "return"}


def _one(token: str) -> tuple:
    """(the key, which side or ''): 'option_left' -> ('option', 'left')."""
    t = token.strip().lower()
    side = ""
    for s in ("left", "right"):
        if t.endswith("_" + s):
            t, side = t[: -len(s) - 1], s
    return _SAME.get(t, t), side


def same_keys(a: str, b: str) -> bool:
    """Whether two key combinations are pressed the same way. A key with no
    side named matches either side: 'option+space' and 'option_left+space'
    are the same press for an app that does not mind which Option it is."""
    ka = [_one(t) for t in a.split("+") if t.strip()]
    kb = [_one(t) for t in b.split("+") if t.strip()]
    if not ka or sorted(k for k, _ in ka) != sorted(k for k, _ in kb):
        return False
    sides_a = {k: s for k, s in ka}
    sides_b = {k: s for k, s in kb}
    return all(not sides_a[k] or not sides_b[k] or sides_a[k] == sides_b[k] for k in sides_a)


def say_keys(keys: str) -> str:
    """'option+space' -> 'Option and Space'; 'option_left+command_left' ->
    'left Option and left Command'."""
    words = []
    for t in keys.split("+"):
        if not t.strip():
            continue
        k, side = _one(t)
        w = _KEY_WORDS.get(k, k.upper() if len(k) == 1 else k.capitalize())
        words.append(f"{side} {w}" if side else w)
    if not words:
        return "its keys"
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def clashes(keys: str, roots: list) -> tuple:
    """(warnings, notes). A warning names an app on this Mac that starts on
    the same keys unless the owner changed them. A note names a dictation app
    on this Mac whose keys cannot be read."""
    warnings, notes = [], []
    said = say_keys(keys)
    for name, bundle, theirs in SAME_KEYS:
        if find_app(bundle, roots) and same_keys(keys, theirs):
            warnings.append(f"{name} also starts on {said} unless you changed it there. Only one app can "
                            f"have those keys: change them in Handy's settings or in {name}.")
    for name, bundle in OTHER_DICTATION:
        if find_app(bundle, roots):
            notes.append(f"{name} is also on this Mac. Moblee cannot read which keys it listens for; "
                         f"if pressing {said} starts {name} too, change the keys in one of them.")
    return warnings, notes


def mac_dictation_on(home: Path) -> bool | None:
    """Whether the Mac's own Dictation is switched on, read from its
    preferences file; None when that cannot be read."""
    p = Path(home) / "Library" / "Preferences" / "com.apple.assistant.support.plist"
    if not p.exists():
        return False
    try:
        with p.open("rb") as fh:
            data = plistlib.load(fh)
    except Exception:
        return None
    return bool(data.get("Dictation Enabled")) if isinstance(data, dict) else None


def running(app: Path | None, pgrep: str = "/usr/bin/pgrep") -> bool | None:
    """Whether Handy's own program, at this copy's path, is running; None when
    that cannot be asked."""
    if app is None:
        return False
    try:
        r = subprocess.run([pgrep, "-f", str(Path(app) / PROGRAM)], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode == 0:
        return True
    return False if r.returncode == 1 else None


def reading(home: Path, roots: list | None = None, pgrep: str = "/usr/bin/pgrep") -> dict:
    """Everything the checklist and the check-up say about dictation, read in
    one go: where Handy is, whether it runs, whether a model is chosen, its
    keys and what else on the Mac may want them."""
    roots = roots if roots is not None else app_roots(home)
    app = handy_app(home, roots)
    s = read_settings(home)
    keys = hotkey(s or {})
    warnings, notes = clashes(keys, roots)
    return {"app": app, "running": running(app, pgrep) if app else False,
            "settings_seen": s is not None and s != {}, "settings_unreadable": s is None,
            "model": model_chosen(s), "keys": keys, "said_keys": say_keys(keys),
            "warnings": warnings, "notes": notes, "mac_dictation": mac_dictation_on(home)}
