#!/usr/bin/env python3
"""server.py - serves __APP_TITLE__ on this Mac only.

Made by Moblee's build skill. Needs nothing but the Python that comes with the
Mac. Start it from the app's folder:

    python3 server.py            start, and print the address
    python3 server.py --open     start, and open the page in the browser
    python3 server.py --port N   use a particular port
    python3 server.py --stay     do not stop when the tab closes (for testing)

What it does, and what it must stay:

  * It binds to 127.0.0.1, the Mac itself, and nothing on the network can
    reach it. Every request must also carry a Host header naming this address
    and, if it carries an Origin, one that is this page, so another website
    open in the same browser cannot use the page as a go-between.
  * It serves the files in this folder (index.html, moblee-app.js, anything
    the page needs) and the plain files in data/ through /api/data/<name>.
  * /api/save/<name> writes data/<name>.json when the page asks, after
    keeping the previous copy in state/previous/. It never deletes anything.
  * It shuts itself down when the owner closes the tab (the page says goodbye
    as it goes, and the heartbeat stops), or after half an hour with nobody
    looking. Closing the tab is the only "stop" the owner ever does.
  * Started a second time while running, it opens the running page instead
    of starting another copy.
  * (0.18.3) When it was built for the owner's phone and the owner chose a
    route, it also answers on that one address, and there every request must
    carry this thing's key: the phone link ends in ?k=<key>, the first visit
    leaves the key with the phone's browser, and anything without it is
    refused. The key is made the first time it is needed and kept on this
    Mac in Moblee's own folder, outside the wiki (~/Library/Application
    Support/Moblee/reach-keys/), readable by this Mac account only. The owner
    finds the link at /phone, a page this Mac's own address alone shows.

Change what the page shows in index.html and what the data holds in data/.
Leave the binding, the Host and Origin checks, the phone key and the shutdown
alone: they are what keeps the thing private to this Mac and its owner.
"""
from __future__ import annotations

import argparse
import datetime
import hmac
import html
import json
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import unicodedata
import urllib.request
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

APP_NAME = "__APP_NAME__"
APP_TITLE = "__APP_TITLE__"
HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
STATE = HERE / "state"
PREVIOUS = STATE / "previous"

def _key_file_name() -> str:
    """(0.18.3) The key's name in Moblee's own folder: the wiki's folder name,
    made safe, a short fingerprint of its full path (as the history copy names
    its folder, so two wikis never share a key), and this thing's name."""
    import hashlib
    wiki = os.path.realpath(str(HERE.parent.parent))
    slug = re.sub(r"[^A-Za-z0-9]+", "-", Path(wiki).name).strip("-").lower()[:40] or "wiki"
    thing = re.sub(r"[^A-Za-z0-9_-]", "_", APP_NAME)
    return f"{slug}-{hashlib.sha256(wiki.encode('utf-8')).hexdigest()[:10]}-{thing}"


# Outside the wiki, so neither its history, Obsidian Sync nor a kit can carry
# it anywhere. Worked out from HOME when the server starts.
REACH_KEYS = Path.home() / "Library" / "Application Support" / "Moblee" / "reach-keys"
REACH_KEY_FILE = REACH_KEYS / _key_file_name()
OLD_KEY_FILE = STATE / "reach-key"   # where a build of 0.18.3 before release kept it
# Cookies are kept per address, not per port, so two things on the same phone
# route would share one cookie of the same name; each thing has its own name.
KEY_COOKIE = "moblee_key_" + re.sub(r"[^A-Za-z0-9_-]", "_", APP_NAME)
KEY_HEADER = "X-Moblee-Key"
KEY_SHAPE = re.compile(r"[A-Za-z0-9_-]{32,128}")
REFUSED = b"Not allowed.\n"

# Ports browsers refuse to open (the Fetch standard's "bad ports"), so a page
# served on one of them shows an error with no explanation. 4190 is on the
# list, and it caught a real build once. The range below avoids them all.
BAD_PORTS = {
    1, 7, 9, 11, 13, 15, 17, 19, 20, 21, 22, 23, 25, 37, 42, 43, 53, 69, 77, 79,
    87, 95, 101, 102, 103, 104, 109, 110, 111, 113, 115, 117, 119, 123, 135, 137,
    139, 143, 161, 179, 389, 427, 465, 512, 513, 514, 515, 526, 530, 531, 532, 540,
    548, 554, 556, 563, 587, 601, 636, 989, 990, 993, 995, 1719, 1720, 1723, 2049,
    3659, 4045, 4190, 5060, 5061, 6000, 6566, 6665, 6666, 6667, 6668, 6669, 6697,
    10080,
}
PORT_RANGE = range(7400, 7500)

IDLE_TIMEOUT = float(os.environ.get("MOBLEE_APP_IDLE", "1800"))  # seconds with no heartbeat
LEAVE_GRACE = 6.0   # seconds after the page's goodbye before stopping (a reload re-beats sooner)
TICK = 2.0

_lock = threading.Lock()
_last_beat = time.monotonic()
_leaving_at: float | None = None
_stay = False
_reach_live: str | None = None   # the phone-route address this run is answering on, if any


def log(line: str) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(STATE / "server-log.txt", "a", encoding="utf-8") as fh:
        fh.write(f"{stamp} {line}\n")
    print(line, flush=True)


def heartbeat() -> None:
    global _last_beat, _leaving_at
    with _lock:
        _last_beat = time.monotonic()
        _leaving_at = None


def leaving() -> None:
    global _leaving_at
    with _lock:
        _leaving_at = time.monotonic()


def watchdog(server: ThreadingHTTPServer) -> None:
    while True:
        time.sleep(TICK)
        if _stay:
            continue
        now = time.monotonic()
        with _lock:
            idle = now - _last_beat
            gone = _leaving_at is not None and (now - _leaving_at) >= LEAVE_GRACE
        if gone or idle >= IDLE_TIMEOUT:
            log("stopping: " + ("the tab was closed" if gone else f"nobody looking for {int(idle)} seconds"))
            server.shutdown()
            return


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.2)
        return s.connect_ex(("127.0.0.1", port)) != 0


def already_ours(port: int) -> bool:
    """Is the thing on this port this very app, already running?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1) as r:
            return json.loads(r.read().decode()).get("app") == APP_NAME
    except Exception:
        return False


def choose_port(wanted: int | None) -> int:
    if wanted:
        if wanted in BAD_PORTS:
            sys.exit(f"Port {wanted} is one browsers refuse to open. Choose another.")
        return wanted
    cfg = HERE / "app.json"
    if cfg.exists():
        try:
            loaded = json.loads(cfg.read_text())
            p = int(loaded.get("port") or 0) if isinstance(loaded, dict) else 0
            if p and p not in BAD_PORTS:
                return p
        except (ValueError, OSError, TypeError):
            print("app.json could not be read for a port; choosing a free one.", flush=True)
    for p in PORT_RANGE:
        if p not in BAD_PORTS and port_free(p):
            return p
    sys.exit("No free port between 7400 and 7499.")


def safe_name(name: str) -> str | None:
    return name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name) else None


def reach_key() -> str | None:
    """(0.18.3) This thing's phone key, from Moblee's own folder outside the
    wiki, made the first time it is needed. The folder is this Mac account's
    only (0700) and the file is made new at 0600; one that is there already is
    read, kept and set back to 0600, never written over. A file that does not
    read as a key, or is a link, turns the phone route off rather than being
    replaced: to change the key, the assistant moves the file aside and the
    next start makes a new one. A key an early build left in state/ is not
    taken over: this file moves nothing, so a new key is made here and the
    old one opens nothing from then on."""
    try:
        REACH_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(REACH_KEY_FILE.parent, 0o700)
    except OSError:
        return None
    try:
        fd = os.open(REACH_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        fd = None
    except OSError:
        return None
    if fd is not None:
        key = secrets.token_urlsafe(24)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(key + "\n")
        return key
    try:
        if REACH_KEY_FILE.is_symlink() or not REACH_KEY_FILE.is_file():
            return None
        os.chmod(REACH_KEY_FILE, 0o600)
        key = REACH_KEY_FILE.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None
    return key if KEY_SHAPE.fullmatch(key) else None


def phone_link(addr: str, port: int, key: str) -> str:
    host = f"[{addr}]" if ":" in addr else addr
    return f"http://{host}:{port}/?k={key}"


class ReachServer(ThreadingHTTPServer):
    """(0.18.3) The listener on the owner's phone route. Which listener a
    request arrived on is known from the connection itself, never from what
    the request says about itself, so a device on that network cannot pass
    for this Mac by sending this Mac's Host header."""
    moblee_reach = True
    daemon_threads = True


class Handler(SimpleHTTPRequestHandler):
    allowed_hosts: set = set()
    allowed_origins: set = set()
    key: str | None = None   # the phone key, set only while the phone route is answering

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(HERE), **kw)

    def log_message(self, fmt, *args):  # quiet; the state log has what matters
        pass

    def _send(self, code: int, body, ctype: str = "application/json") -> None:
        data = body if isinstance(body, (bytes, bytearray)) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _loopback_ok(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if host not in self.allowed_hosts:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin.strip().lower() in self.allowed_origins

    # --- (0.18.3) the phone key, on the phone route only ----------------------

    def _on_reach(self) -> bool:
        return bool(getattr(self.server, "moblee_reach", False))

    def _key_matches(self, given) -> bool:
        key = Handler.key
        if not key or not isinstance(given, str) or not given:
            return False
        return hmac.compare_digest(given.encode("utf-8", "replace"), key.encode("utf-8"))

    def _key_carried(self) -> bool:
        """The key in this thing's cookie, or in the X-Moblee-Key header."""
        if self._key_matches(self.headers.get(KEY_HEADER)):
            return True
        # Read by hand: another page on the same address may have left a cookie
        # the standard parser gives up on, and that must not lock the owner out.
        for line in self.headers.get_all("Cookie") or []:
            for piece in line.split(";"):
                name, _, value = piece.strip().partition("=")
                if name.strip() == KEY_COOKIE and self._key_matches(value.strip().strip('"')):
                    return True
        return False

    def _refuse_plain(self) -> None:
        """The one answer anything without the key gets: no reason, no detail."""
        self.send_response(403)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(REFUSED)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(REFUSED)

    def _phone_page(self) -> None:
        """(0.18.3) /phone, on this Mac's own address only: the phone link
        with its key, a Copy button and one plain sentence. Everything is in
        the page itself; nothing is fetched from anywhere."""
        addr, key = _reach_live, Handler.key
        title = html.escape(APP_TITLE)
        if addr and key:
            link = html.escape(phone_link(addr, self.server.server_address[1], key))
            body = (f"<p>Open this on your phone.</p>\n"
                    f"<p><input id=\"link\" readonly value=\"{link}\" aria-label=\"Phone link\">\n"
                    f"<button id=\"copy\" type=\"button\">Copy</button>\n"
                    f"<button id=\"share\" type=\"button\" hidden>Share</button>\n"
                    f"<span id=\"said\" role=\"status\"></span></p>\n"
                    f"<ol>\n<li>On this Mac, press Copy.</li>\n"
                    f"<li>On your iPhone, open Safari, tap the address bar, then tap Paste and Go. This needs "
                    f"Handoff switched on on both, signed in to the same Apple account.</li>\n"
                    f"<li>If Paste is not offered, press Share here and choose AirDrop and your iPhone, "
                    f"or type the link into the phone.</li>\n"
                    f"<li>On the phone, add the page to your Home Screen or bookmarks.</li>\n</ol>\n"
                    f"<p class=\"quiet\">The link carries this thing's key. Keep it to yourself.</p>\n"
                    "<script>\n"
                    "const box = document.getElementById('link'), said = document.getElementById('said');\n"
                    "document.getElementById('copy').addEventListener('click', async () => {\n"
                    "  box.select();\n"
                    "  try { await navigator.clipboard.writeText(box.value); said.textContent = 'Copied.'; }\n"
                    "  catch (e) { said.textContent = document.execCommand('copy') ? 'Copied.' : 'Select the link and copy it.'; }\n"
                    "});\n"
                    "const share = document.getElementById('share');\n"
                    "if (navigator.share) {\n"
                    "  share.hidden = false;\n"
                    "  share.addEventListener('click', () => navigator.share({url: box.value}).catch(() => {}));\n"
                    "}\n"
                    "</script>\n")
        else:
            body = f"<p>{html.escape(not_reachable_words())}</p>\n"
        page = ("<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">\n"
                "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
                f"<title>{title}: the phone link</title>\n"
                "<style>body{font:17px/1.5 -apple-system,system-ui,sans-serif;max-width:40em;margin:3em auto;"
                "padding:0 1em;color:#222;background:#fff}@media(prefers-color-scheme:dark){body{color:#eee;"
                "background:#1e1e1e}}input{font:15px ui-monospace,Menlo,monospace;width:100%;box-sizing:border-box;"
                "padding:.5em;margin-bottom:.5em}button{font:inherit;padding:.3em 1.2em}.quiet{opacity:.7}</style>\n"
                f"</head><body>\n<h1>{title}: the phone link</h1>\n{body}</body></html>\n").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                                                    "script-src 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(page)

    def _reach_gate(self) -> bool:
        """May this request go on to the ordinary checks? Always on this Mac's
        own address. On the phone route, only with the key: the first visit to
        /?k=<key> leaves it with the phone's browser as a cookie and sends the
        browser on to the same page without it in the address."""
        if not self._on_reach():
            return True
        split = urlsplit(self.path)
        query = parse_qsl(split.query, keep_blank_values=True)
        offered = [v for k, v in query if k == "k"]
        if offered and self.command in ("GET", "HEAD"):
            if not self._key_matches(offered[-1]):
                self._refuse_plain()
                return False
            path = split.path
            if not path.startswith("/") or path.startswith("//") or "\\" in path:
                path = "/"
            rest = urlencode([(k, v) for k, v in query if k != "k"])
            self.send_response(303)
            self.send_header("Set-Cookie", f"{KEY_COOKIE}={Handler.key}; Path=/; Max-Age=31536000; "
                                           "HttpOnly; SameSite=Strict")
            self.send_header("Location", path + ("?" + rest if rest else ""))
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return False
        if self._key_carried():
            return True
        self._refuse_plain()
        return False

    def _file_ok(self) -> bool:
        """May the file this request names be served? Decided on the path as
        it will really be opened (unquoted, normalised), never on the raw
        request, so %2E, a capital S in State and the like cannot get round it:
        nothing under state/, no hidden file or folder, nothing outside this
        folder, and no folder listings. (0.18.3) The Mac's disk treats some
        other spellings of a name as the same folder (a long s, for one), so
        the first folder is also compared with state/ itself, by the disk."""
        real = Path(self.translate_path(self.path))
        try:
            rel = real.resolve().relative_to(HERE.resolve())
        except (ValueError, OSError):
            return False
        parts = rel.parts
        if any(p.startswith(".") for p in parts):
            return False
        if parts:
            if unicodedata.normalize("NFKC", parts[0]).casefold() == "state":
                return False
            top = HERE.resolve() / parts[0]
            try:
                if STATE.exists() and top.exists() and os.path.samefile(top, STATE):
                    return False
            except OSError:
                return False
        return not real.is_dir()

    def list_directory(self, path):
        self._send(403, {"error": "folders are not listed"})
        return None

    def _api_get(self, path: str) -> bool:
        if path == "/api/ping":
            self._send(200, {"app": APP_NAME, "title": APP_TITLE, "ok": True})
            return True
        if path == "/api/reach":
            # (0.18.3) The address only, never the key: this answer can be
            # read by the assistant, and what it reads goes into a chat. The
            # link with its key is on the /phone page, on this Mac.
            addr = _reach_live
            port = self.server.server_address[1]
            live = bool(addr and Handler.key)
            host = (f"[{addr}]" if ":" in addr else addr) if live else ""
            self._send(200, {"address": addr if live else None,
                             "url": f"http://{host}:{port}/" if live else None,
                             "phone_page": f"http://127.0.0.1:{port}/phone" if live else None,
                             "note": ("reachable from your phone while this Mac is awake, with its phone link only; "
                                      f"the owner opens http://127.0.0.1:{port}/phone on this Mac for it")
                                     if live else "on this Mac only"})
            return True
        if path.startswith("/api/data/"):
            name = safe_name(path[len("/api/data/"):])
            file = DATA / f"{name}.json" if name else None
            if file and file.exists():
                self._send(200, file.read_bytes())
            else:
                self._send(404, {"error": "no such data file", "name": name})
            return True
        return False

    def do_GET(self):
        if not self._reach_gate():
            return
        if not self._loopback_ok():
            self._send(403, {"error": "refused: not from this Mac's own page"})
            return
        path = self.path.split("?", 1)[0]
        if path == "/phone":
            # (0.18.3) The phone link, for the owner's eyes on this Mac only;
            # the phone route refuses it even with the key.
            if self._on_reach():
                self._refuse_plain()
            else:
                self._phone_page()
            return
        if self._api_get(path):
            return
        if path == "/":
            self.path = "/index.html"
        if not self._file_ok():
            self._send(403, {"error": "not served"})
            return
        super().do_GET()

    def do_HEAD(self):
        if not self._reach_gate():
            return
        if not self._loopback_ok():
            self._send(403, {"error": "refused: not from this Mac's own page"})
            return
        path = self.path.split("?", 1)[0]
        if path.startswith("/api/"):
            self._send(405, {"error": "use GET"})
            return
        if path == "/":
            self.path = "/index.html"
        if not self._file_ok():
            self._send(403, {"error": "not served"})
            return
        super().do_HEAD()

    def do_POST(self):
        if not self._reach_gate():
            return
        if not self._loopback_ok():
            self._send(403, {"error": "refused: not from this Mac's own page"})
            return
        path = self.path.split("?", 1)[0]
        if path == "/api/leaving":          # sent by the page as it closes; it cannot carry headers
            leaving()
            self._send(200, {"ok": True})
            return
        if self.headers.get("X-Requested-By") != "moblee-app":
            self._send(403, {"error": "missing X-Requested-By header"})
            return
        if path == "/api/heartbeat":
            heartbeat()
            self._send(200, {"ok": True})
            return
        if path.startswith("/api/save/"):
            name = safe_name(path[len("/api/save/"):])
            if not name:
                self._send(400, {"error": "bad name"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                self._send(400, {"error": "bad Content-Length"})
                return
            if length > 20 * 1024 * 1024:
                self._send(413, {"error": "too large"})
                return
            raw = self.rfile.read(length)
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except ValueError:
                self._send(400, {"error": "not JSON"})
                return
            self._send(200, save_data(name, parsed))
            return
        self._send(404, {"error": "no such action"})


def save_data(name: str, value) -> dict:
    """Write data/<name>.json, keeping the previous copy first.

    The previous copy goes to state/previous/<name>-<stamp>.json before the
    file is written, so a save can never lose what was there. Copies are kept,
    never thinned: this file must stay free of anything that deletes, moves or
    replaces, because the delete guard reads scripts before it lets them run,
    and the owner's wiki history holds the data anyway."""
    DATA.mkdir(parents=True, exist_ok=True)
    target = DATA / f"{name}.json"
    if target.exists():
        PREVIOUS.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        shutil.copy2(target, PREVIOUS / f"{name}-{stamp}.json")
    target.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"saved data/{name}.json")
    return {"ok": True, "file": f"data/{name}.json"}


def reach_address() -> str | None:
    """The address this thing also listens on for the owner's phone: only when
    app.json says reach, and only the address Moblee's Reach item recorded in
    ~/.config/moblee/reach.json. A plain IPv4 or IPv6 address or a hostname
    of ordinary characters; anything else is ignored."""
    try:
        m = json.loads((HERE / "app.json").read_text(encoding="utf-8"))
        if not (isinstance(m, dict) and m.get("reach") is True):
            return None
    except (OSError, ValueError):
        return None
    try:
        cfg = json.loads((Path(os.path.expanduser("~")) / ".config" / "moblee" / "reach.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    addr = str(cfg.get("address") or "").strip() if isinstance(cfg, dict) else ""
    if not addr or len(addr) > 253 or not all(c.isalnum() or c in ".-:" for c in addr):
        return None
    if addr in ("127.0.0.1", "localhost", "::1", "0.0.0.0", "::"):
        return None
    return addr


def not_reachable_words() -> str:
    """(0.18.3) What /phone says when the phone route is not answering, in
    plain words with something to do about it."""
    try:
        m = json.loads((HERE / "app.json").read_text(encoding="utf-8"))
        built_for_phone = isinstance(m, dict) and m.get("reach") is True
    except (OSError, ValueError):
        built_for_phone = False
    if not built_for_phone:
        return "This was not made to open on your phone. Ask your assistant if you would like it to."
    try:
        cfg = json.loads((Path(os.path.expanduser("~")) / ".config" / "moblee" / "reach.json").read_text(encoding="utf-8"))
        route = cfg.get("route") if isinstance(cfg, dict) else None
    except (OSError, ValueError):
        route = None
    if route == "tailscale":
        return ("Your phone cannot reach this yet. Check Tailscale is on, on this Mac and on your phone, "
                "or ask your assistant.")
    if route:
        return ("Your phone cannot reach this yet. Check this Mac is connected to the network your phone "
                "uses to reach it, or ask your assistant.")
    return ("Your phone cannot reach this yet: no way for your phone to reach this Mac has been chosen. "
            "Ask your assistant.")


def open_page(url: str) -> None:
    """Open the page in the browser, and say what to do if no browser would."""
    try:
        opened = webbrowser.open(url)
    except Exception:
        opened = False
    if not opened:
        log(f"No browser opened by itself. Open {url} in a browser.")


def main() -> int:
    global _stay, _reach_live
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int)
    ap.add_argument("--open", action="store_true", help="open the page in the browser")
    ap.add_argument("--stay", action="store_true", help="keep running when the tab closes")
    args = ap.parse_args()
    _stay = args.stay
    port = choose_port(args.port)
    url = f"http://127.0.0.1:{port}/"
    if not port_free(port):
        if already_ours(port):
            print(f"{APP_TITLE} is already running at {url}")
            if args.open:
                open_page(url)
            return 0
        sys.exit(f"Port {port} is in use by something else. Try --port with another number.")
    Handler.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost"}
    Handler.allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    threading.Thread(target=watchdog, args=(server,), daemon=True).start()
    log(f"{APP_TITLE} at {url}")
    # (0.12.0) The owner's phone route, when this thing was built with --reach
    # and the owner chose a route in Moblee's Reach item: the same page, also
    # answered on that one address, while this Mac is awake. Nothing else is
    # listened on, and the Host and Origin checks hold for that address too.
    # (0.18.3) And there, every request must carry this thing's key, because
    # anything else on that network can send any Host header it likes.
    reach = reach_address()
    if reach:
        try:
            second = ReachServer((reach, port), Handler)
        except OSError as exc:
            second = None
            log(f"not reachable from the phone just now ({exc}); this Mac may be off its private network")
        key = reach_key() if second is not None else None
        if second is not None and not key:
            second.server_close()
            log("not reachable from the phone: this thing's key in Moblee's own folder "
                "(~/Library/Application Support/Moblee/reach-keys/) cannot be read; ask your assistant to look at it")
        elif second is not None:
            if OLD_KEY_FILE.exists():
                log("an older phone key in state/ opens nothing any more: the key is now kept outside the "
                    "wiki, so the phone needs the new link once")
            Handler.key = key
            Handler.allowed_hosts.add(f"{reach}:{port}")
            Handler.allowed_origins.add(f"http://{reach}:{port}")
            threading.Thread(target=second.serve_forever, daemon=True).start()
            _reach_live = reach
            # The key is never printed, logged or said: whatever reads this
            # output (an assistant in a terminal of its own included) would
            # carry it into a chat. The link with its key is on the /phone
            # page, on this Mac only.
            log(f"{APP_TITLE} also at http://{reach}:{port}/ from your phone, while this Mac is awake; "
                f"its phone link is on http://127.0.0.1:{port}/phone, opened on this Mac")
    if args.open:
        open_page(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    log("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
