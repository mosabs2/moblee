#!/usr/bin/env python3
"""Tests for the phone key (0.18.3): a thing built for the owner's phone
answers on the phone route only with its own key.

    python3 tools/test-reach.py

Also run as one group of tools/test-build.py. Everything runs in a throwaway
folder under the system's temp directory, with HOME pointed at a folder of its
own, so the owner's real phone route is never read.

What it proves. On the phone route, every request (the page, the plain files,
/api/data, /api/save, /api/reach, the ping, the heartbeat and the goodbye)
without the key, or with a wrong one, gets a plain 403 with no reason, whatever
Host header it claims, and nothing is written. /?k=<key> sets the thing's
cookie (HttpOnly, SameSite=Strict, Path=/) and sends the browser on to the same
address without the key; the cookie, or the X-Moblee-Key header, then lets
everything through as on the Mac, the ordinary checks still in force. This
Mac's own address is unchanged. The key file is made at mode 0600 when first
needed, read back and kept, set back to 0600, never written over, refused when
it is a link, and never served on either address however it is spelt (a long
s, which the Mac's disk reads as an s, included). The key never reaches
anything the assistant could read: /api/reach gives the address and the phone
page's address without it, the server's output and log file leave it out when
they are not the owner's own Terminal, and only /phone, on this Mac's own
address alone, shows the whole link with a Copy button; the phone route
refuses /phone even with the key.

The phone route is tested twice: in-process, with the server's own phone
listener class bound to the loopback (which listener a request arrives on is
all that decides it), and then for real, the server started as the owner
starts it with the route on this Mac's own network address, when it has one.
When it has none, that half is skipped with a note.

This file holds nothing that deletes, moves or replaces a file, so the delete
guard can read it and let it run.
"""
from __future__ import annotations

import http.client
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
PARTS = PKG / "skills" / "build" / "parts"
PY = sys.executable

PASSED, FAILED = 0, []


def _check(cond: bool, what: str) -> None:
    global PASSED
    if cond:
        PASSED += 1
    else:
        FAILED.append(what)
        print("  FAIL:", what)


check = _check   # test-build.py hands in its own, so its count includes these


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_scaffold(vault: Path, *extra: str) -> str:
    scaffold = load(PARTS / "scaffold.py", "scaffold_for_reach")
    old = sys.argv
    sys.argv = ["scaffold.py", "--vault", str(vault)] + list(extra)
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            scaffold.main()
    finally:
        sys.argv = old
    return buf.getvalue()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_ping(port: int, seconds: float) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=0.5)
            return True
        except Exception:
            time.sleep(0.25)
    return False


def raw_request(port: int, method: str, path: str, headers: dict | None = None, body: bytes | None = None,
                address: str = "127.0.0.1"):
    """One request exactly as given (Host included), redirects not followed."""
    conn = http.client.HTTPConnection(address, port, timeout=5)
    try:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        hdrs = dict(headers or {})
        if body is not None:
            hdrs.setdefault("Content-Length", str(len(body)))
        for k, v in hdrs.items():
            conn.putheader(k, v)
        conn.endheaders(body)
        r = conn.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        conn.close()


def lan_address() -> str | None:
    """An address of this Mac's own on its network, for a listener that is
    really not the loopback; None when the Mac has none just now."""
    for iface in ("en0", "en1"):
        try:
            r = subprocess.run(["ipconfig", "getifaddr", iface], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            continue
        a = r.stdout.strip()
        if r.returncode == 0 and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", a) and not a.startswith("127."):
            return a
    return None


def reach_cases(say: str, rport: int, rhost: str, app: Path, key: str, cookie_name: str,
                address: str = "127.0.0.1") -> None:
    """The phone route's answers, the same whether the listener is the real
    one on the Mac's network address or the same class on the loopback."""
    H = {"Host": rhost}
    save_hdr = {**H, "X-Requested-By": "moblee-app", "Content-Type": "application/json"}
    (app / "data").mkdir(exist_ok=True)
    (app / "data" / "secret.json").write_text('{"kept": "private"}\n')
    before = (app / "data" / "secret.json").read_text()
    for path in ("/", "/index.html", "/api/data/secret", "/api/reach", "/api/ping", "/moblee-app.js", "/phone"):
        s, h, body = raw_request(rport, "GET", path, H, address=address)
        check(s == 403 and body == b"Not allowed.\n" and "set-cookie" not in h,
              f"{say}: GET {path} without the key is a plain 403")
    s, _, body = raw_request(rport, "HEAD", "/", H, address=address)
    check(s == 403 and body == b"", f"{say}: HEAD / without the key is refused")
    for path in ("/api/save/secret", "/api/heartbeat", "/api/leaving"):
        s, _, body = raw_request(rport, "POST", path, save_hdr, b'{"kept": "changed"}', address=address)
        check(s == 403 and body == b"Not allowed.\n", f"{say}: POST {path} without the key is a plain 403")
    check((app / "data" / "secret.json").read_text() == before, f"{say}: and the data file is unchanged")
    # this Mac's own Host header gets nothing on the phone route
    for spoof in (f"127.0.0.1:{rport}", "localhost", "127.0.0.1"):
        s, _, _ = raw_request(rport, "GET", "/api/data/secret", {"Host": spoof}, address=address)
        check(s == 403, f"{say}: a Host of {spoof} on the phone route without the key is refused")
    # wrong keys, in each place a key can be
    wrong = key[:-1] + ("A" if key[-1] != "A" else "B")
    for label, hdrs, path in (("?k=", H, f"/?k={wrong}"), ("an empty ?k=", H, "/?k="),
                              ("the cookie", {**H, "Cookie": f"{cookie_name}={wrong}"}, "/api/data/secret"),
                              ("the header", {**H, "X-Moblee-Key": wrong}, "/api/data/secret"),
                              ("a short header", {**H, "X-Moblee-Key": key[:8]}, "/api/data/secret"),
                              ("another thing's cookie", {**H, "Cookie": f"moblee_key_other={key}"},
                               "/api/data/secret")):
        s, h, body = raw_request(rport, "GET", path, hdrs, address=address)
        check(s == 403 and body == b"Not allowed.\n" and "set-cookie" not in h,
              f"{say}: a wrong key in {label} is a plain 403")
    # the first visit with the key: a cookie, and on to the same page without it
    s, h, _ = raw_request(rport, "GET", f"/?k={key}", H, address=address)
    cookie = h.get("set-cookie", "")
    check(s == 303 and h.get("location") == "/",
          f"{say}: /?k=<key> sends the browser on to / ({s} {h.get('location')})")
    check(cookie.startswith(f"{cookie_name}={key};") and "HttpOnly" in cookie and "SameSite=Strict" in cookie
          and "Path=/" in cookie, f"{say}: and sets the key as an HttpOnly, SameSite=Strict cookie for the whole thing")
    s, h, _ = raw_request(rport, "GET", f"/index.html?x=1&k={key}&y=2", H, address=address)
    check(s == 303 and h.get("location") == "/index.html?x=1&y=2",
          f"{say}: the rest of the address is kept, the key dropped")
    for sly in (f"//evil.example/?k={key}", f"/\\evil.example/?k={key}", f"///evil.example?k={key}"):
        s, h, _ = raw_request(rport, "GET", sly, H, address=address)
        loc = h.get("location", "")
        check(s == 303 and loc.startswith("/") and not loc.startswith("//") and "\\" not in loc and "://" not in loc,
              f"{say}: the redirect for {sly[:18]}... stays on this thing ({loc})")
    s, h, _ = raw_request(rport, "HEAD", f"/?k={key}", H, address=address)
    check(s == 303, f"{say}: HEAD with ?k= is sent on too")
    # with the cookie: everything works as on the Mac
    C = {**H, "Cookie": f"theme=dark; {cookie_name}={key}"}
    s, _, body = raw_request(rport, "GET", "/", C, address=address)
    check(s == 200 and b"<" in body, f"{say}: with the cookie the page is served")
    s, _, body = raw_request(rport, "GET", "/api/data/secret", C, address=address)
    check(s == 200 and json.loads(body) == {"kept": "private"}, f"{say}: with the cookie the data reads")
    s, _, _ = raw_request(rport, "GET", "/api/data/secret", {**H, "Cookie": f'odd="x; {cookie_name}={key}'},
                          address=address)
    check(s == 200, f"{say}: another page's odd cookie does not lock the owner out")
    s, _, _ = raw_request(rport, "POST", "/api/save/secret", {**save_hdr, "Cookie": f"{cookie_name}={key}"},
                          b'{"kept": "from the phone"}', address=address)
    check(s == 200 and json.loads((app / "data" / "secret.json").read_text()) == {"kept": "from the phone"},
          f"{say}: with the cookie a save writes")
    s, _, body = raw_request(rport, "POST", "/api/save/secret",
                             {**H, "Cookie": f"{cookie_name}={key}", "Content-Type": "application/json"},
                             b"{}", address=address)
    check(s == 403 and b"X-Requested-By" in body, f"{say}: with the key, a save still needs the page's header")
    s, _, _ = raw_request(rport, "GET", "/api/data/secret", {**H, "X-Moblee-Key": key}, address=address)
    check(s == 200, f"{say}: the key in the X-Moblee-Key header works as well")
    s, _, body = raw_request(rport, "GET", "/api/reach", C, address=address)
    url = json.loads(body).get("url") if s == 200 else None
    check(s == 200 and key.encode() not in body and url == f"http://{rhost}/",
          f"{say}: /api/reach, even to a holder of the key, carries no key ({url})")
    for hdrs in (C, {**H, "X-Moblee-Key": key}):
        s, _, body = raw_request(rport, "GET", "/phone", hdrs, address=address)
        check(s == 403 and body == b"Not allowed.\n" and key.encode() not in body,
              f"{say}: /phone is refused on the phone route even with the key")
    s, _, _ = raw_request(rport, "POST", "/api/heartbeat", {**save_hdr, "Cookie": f"{cookie_name}={key}"}, b"{}",
                          address=address)
    check(s == 200, f"{say}: with the cookie the heartbeat is taken")
    s, _, _ = raw_request(rport, "GET", "/api/data/secret",
                          {"Host": "evil.example", "Cookie": f"{cookie_name}={key}"}, address=address)
    check(s == 403, f"{say}: with the key, a foreign Host is still refused")
    # the key file is never served, however it is spelt, key or no key
    for path in ("/state/reach-key", "/State/reach-key", "/STATE/reach-key", "/%73tate/reach-key",
                 "/%C5%BFtate/reach-key", "/data/../state/reach-key", "/state%2Freach-key", "/state/./reach-key"):
        s, _, body = raw_request(rport, "GET", path, C, address=address)
        check(s in (403, 404) and key.encode() not in body, f"{say}: {path} is not served, even with the key")


def run(check_fn, root: Path, vault: Path) -> None:
    global check
    check = check_fn
    print("phone key")
    run_scaffold(vault, "--name", "pocket", "--title", "Pocket Thing", "--reach")
    app = vault / "apps" / "pocket"
    readme = (app / "README.md").read_text()
    check("phone link" in readme and "a long key at the end" in readme and "give me the phone link for Pocket Thing" in readme
          and "phone page" in readme and "127.0.0.1" not in readme,
          "the README says the phone link carries a key and the assistant gives the phone page's address")
    check("If your phone shows \"Not allowed.\", ask the assistant for the phone link again." in readme
          and "Your old bookmark stops working until you open the new link once on the phone." in readme
          and "kept on this Mac in Moblee's own folder, never in your wiki, never in its history, never sent in an alert"
          in readme, "and gives the way out of \"Not allowed.\", the old-bookmark sentence and where the key is kept")

    # A pretend home for the whole of this group, so the owner's own key
    # folder and phone route are never read or written.
    home = root / "reach-key-home"
    (home / ".config" / "moblee").mkdir(parents=True, exist_ok=True)
    real_home = os.environ.get("HOME")
    os.environ["HOME"] = str(home)
    # a key an early build left in state/: it is not taken over
    old_key = "o" * 32
    (app / "state").mkdir(exist_ok=True)
    (app / "state" / "reach-key").write_text(old_key + "\n")
    try:
        _run_with_home(app, root, home)
        _older_servers(vault, home)
    finally:
        if real_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = real_home


def _older_servers(vault: Path, home: Path) -> None:
    """A thing built for the phone before the key: the check-up shows F78 and
    the Reach item names it, once a route is chosen; never by name in what
    can be sent, and never for a thing that has the key."""
    old = vault / "apps" / "old-phone"
    (old / "state").mkdir(parents=True, exist_ok=True)
    (old / "app.json").write_text(json.dumps({"name": "old-phone", "title": "Old Phone", "reach": True,
                                              "port": 7480, "page": "wiki/Projects/Old Phone.md"}) + "\n")
    (old / "README.md").write_text("# Old Phone\n")
    (old / "server.py").write_text("# the server from before the phone key\n")
    plain = vault / "apps" / "plain"
    (plain / "state").mkdir(parents=True, exist_ok=True)
    (plain / "app.json").write_text(json.dumps({"name": "plain", "title": "Plain", "reach": False, "port": 7481}) + "\n")
    (plain / "server.py").write_text("# no phone\n")
    doctor = load(PKG / "scripts" / "moblee-doctor.py", "moblee_doctor_reach")
    doctor.CONFIG = home / ".config" / "moblee"
    reach_json = doctor.CONFIG / "reach.json"

    def f78():
        f = doctor.Findings()
        doctor.check_apps(f, vault)
        return [r for r in f.rows if r.get("guide") == "F78"]

    reach_json.write_text(json.dumps({"route": "tailscale", "address": "192.0.2.8"}) + "\n")
    rows = f78()
    check(len(rows) == 1 and "Old Phone" in rows[0]["text"] and "give my phone things their key" in rows[0]["text"]
          and "Old Phone" not in rows[0]["sendable"],
          f"the check-up shows F78 for a thing built for the phone before the key, and only for it {rows}")
    setup = load(PKG / "scripts" / "moblee-setup.py", "moblee_setup_reach")
    check(setup.keyless_phone_things(vault) == ["Old Phone"],
          "the Reach item finds the same thing, by its title, when a route is recorded")
    no_route = home / "no-route-config"
    no_route.mkdir(exist_ok=True)
    doctor.CONFIG = no_route
    check(f78() == [], "with no phone route chosen, no F78: the old server answers this Mac only")
    doctor.CONFIG = home / ".config" / "moblee"
    (old / "server.py").write_text((vault / "apps" / "pocket" / "server.py").read_text())
    check(f78() == [] and setup.keyless_phone_things(vault) == [],
          "once its server has the key, neither the check-up nor the Reach item names it")


def _run_with_home(app: Path, root: Path, home: Path) -> None:
    old_key = "o" * 32
    srv = load(app / "server.py", "pocket_server")
    keys = home / "Library" / "Application Support" / "Moblee" / "reach-keys"
    key_file = srv.REACH_KEY_FILE
    check(key_file.parent == keys and key_file.name.endswith("-pocket") and re.search(r"-[0-9a-f]{10}-pocket$", key_file.name),
          f"the key's place is Moblee's own folder outside the wiki, named for the wiki and the thing ({key_file.name})")
    check(not key_file.exists(), "no key is made until the phone route is answered")
    cookie_name = srv.KEY_COOKIE
    check(cookie_name == "moblee_key_pocket", "the cookie is named for the thing, so two things never share one")
    key = srv.reach_key()
    check(bool(key) and len(key) >= 32 and key_file.is_file(), "the key is made the first time it is needed")
    check((key_file.stat().st_mode & 0o777) == 0o600 and (keys.stat().st_mode & 0o777) == 0o700,
          "the key file is 0600 and its folder 0700: this Mac account's only")
    check(key != old_key and (app / "state" / "reach-key").read_text() == old_key + "\n",
          "a key an early build left in state/ is not taken over, and is left exactly as it was")
    check(not any(p.name.startswith("reach-key") and p.read_text().strip() == key
                  for p in (app / "state").iterdir() if p.is_file()),
          "and the new key is nowhere in the thing's folder")
    check(srv.reach_key() == key, "the second time, the same key is read back")
    os.chmod(key_file, 0o644)
    check(srv.reach_key() == key and (key_file.stat().st_mode & 0o777) == 0o600,
          "a key file left readable by others is set back to 0600")
    key_file.write_text("short\n")
    check(srv.reach_key() is None and key_file.read_text() == "short\n",
          "a key file that does not read as a key turns the route off and is never written over")
    key_file.write_text(key + "\n")
    check(srv.reach_key() == key, "and the kept key is read again")
    # a link where the key should be: the same function, pointed at a link
    link = app / "state" / "reach-key-link"
    target = app / "data" / "through-the-link"
    os.symlink(target, link)
    kept_path = srv.REACH_KEY_FILE
    srv.REACH_KEY_FILE = link
    try:
        check(srv.reach_key() is None and not target.exists(),
              "a link in the key's place turns the route off and writes nothing through it")
    finally:
        srv.REACH_KEY_FILE = kept_path

    # In-process: the server's own classes, the phone listener bound to the
    # loopback. The phone route's address is a documentation one this Mac
    # does not have; only the Host header names it.
    srv.Handler.key = key
    lo = srv.ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
    ph = srv.ReachServer(("127.0.0.1", 0), srv.Handler)
    lport, rport = lo.server_address[1], ph.server_address[1]
    rhost = f"203.0.113.5:{rport}"
    srv.Handler.allowed_hosts = {f"127.0.0.1:{lport}", f"localhost:{lport}", "127.0.0.1", "localhost", rhost}
    srv.Handler.allowed_origins = {f"http://127.0.0.1:{lport}", f"http://localhost:{lport}", f"http://{rhost}"}
    srv._reach_live = "203.0.113.5"
    for s_ in (lo, ph):
        threading.Thread(target=s_.serve_forever, daemon=True).start()
    try:
        reach_cases("phone route", rport, rhost, app, key, cookie_name)
        L = {"Host": f"127.0.0.1:{lport}"}
        s, _, _ = raw_request(lport, "GET", "/", L)
        check(s == 200, "on this Mac, the page needs no key")
        s, _, _ = raw_request(lport, "GET", "/api/data/secret", L)
        check(s == 200, "on this Mac, the data reads with no key")
        s, _, _ = raw_request(lport, "POST", "/api/save/secret",
                              {**L, "X-Requested-By": "moblee-app", "Content-Type": "application/json"}, b'{"n": 1}')
        check(s == 200, "on this Mac, a save with the page's header works with no key")
        s, _, _ = raw_request(lport, "POST", "/api/save/secret", {**L, "Content-Type": "application/json"}, b"{}")
        check(s == 403, "on this Mac, a save without the page's header is still refused")
        s, _, _ = raw_request(lport, "GET", "/", {"Host": "evil.example"})
        check(s == 403, "on this Mac, a foreign Host is still refused")
        s, h, _ = raw_request(lport, "GET", "/?k=anything", L)
        check(s == 200 and "set-cookie" not in h, "on this Mac, ?k= is ignored: no redirect, no cookie")
        s, _, body = raw_request(lport, "GET", "/api/reach", L)
        answer = json.loads(body) if s == 200 else {}
        check(s == 200 and key.encode() not in body and answer.get("url") == f"http://203.0.113.5:{lport}/"
              and answer.get("phone_page") == f"http://127.0.0.1:{lport}/phone",
              f"on this Mac, /api/reach gives the address and the phone page, and no key {answer}")
        s, h, body = raw_request(lport, "GET", "/phone", L)
        page = body.decode("utf-8", "replace")
        check(s == 200 and f"http://203.0.113.5:{lport}/?k={key}" in page and ">Copy<" in page
              and "Open this on your phone." in page and "Paste and Go" in page and "Handoff" in page
              and "AirDrop" in page and ">Share<" in page,
              "on this Mac, /phone shows the whole phone link, Copy, and the steps (Handoff, AirDrop, typing)")
        check(h.get("x-frame-options") == "DENY" and "frame-ancestors 'none'" in h.get("content-security-policy", "")
              and h.get("cache-control") == "no-store" and "http" not in re.sub(r"http://203\.0\.113\.5:\d+/\?k=\S+\"", "", page),
              "and it cannot be framed, is not kept, and loads nothing from anywhere")
        s, _, body = raw_request(lport, "GET", "/phone", {"Host": "evil.example"})
        check(s == 403 and key.encode() not in body, "on this Mac, /phone under a foreign Host is refused")
        s, _, body = raw_request(lport, "GET", "/phone", {**L, "Origin": "http://evil.example"})
        check(s == 403 and key.encode() not in body, "on this Mac, /phone asked from another website is refused")
        for path in ("/state/reach-key", "/%C5%BFtate/reach-key", "/%C5%BFtate/server-log.txt", "/STATE/reach-key"):
            s, _, body = raw_request(lport, "GET", path, L)
            check(s in (403, 404) and key.encode() not in body, f"on this Mac, {path} is not served")
        srv.Handler.key = None
        s, _, body = raw_request(lport, "GET", "/api/reach", L)
        check(json.loads(body)["url"] is None, "with no key in hand, no phone address is offered")
        s, _, body = raw_request(lport, "GET", "/phone", L)
        check(s == 200 and b"Your phone cannot reach this yet" in body and b"has been chosen" in body
              and key.encode() not in body, "with no route chosen, /phone says so in plain words")
        reach_json = home / ".config" / "moblee" / "reach.json"
        reach_json.write_text(json.dumps({"route": "tailscale", "address": "192.0.2.8"}) + "\n")
        s, _, body = raw_request(lport, "GET", "/phone", L)
        check(s == 200 and b"Your phone cannot reach this yet. Check Tailscale is on, on this Mac and on your phone, "
              b"or ask your assistant." in body, "on Tailscale, /phone says to check Tailscale on both")
        reach_json.write_text(json.dumps({"route": "named", "address": "192.0.2.9"}) + "\n")
        s, _, body = raw_request(lport, "GET", "/phone", L)
        check(s == 200 and b"Your phone cannot reach this yet. Check this Mac is connected" in body,
              "on a network of the owner's own, /phone says to check this Mac is on it")
        s, _, _ = raw_request(rport, "GET", "/", {"Host": rhost, "X-Moblee-Key": key})
        check(s == 403, "and with no key in hand, the phone route lets nothing through")
    finally:
        srv.Handler.key = None
        srv._reach_live = None
        for s_ in (lo, ph):
            s_.shutdown()
            s_.server_close()

    # The real thing: the server started as the owner starts it, with the
    # phone route on this Mac's own network address, asked over that address.
    lan = lan_address()
    if not lan:
        print("  (skipped: this Mac has no network address just now, so the phone route was tested on the loopback only)")
        return
    (home / ".config" / "moblee" / "reach.json").write_text(json.dumps({"route": "named", "address": lan}) + "\n")
    log_file = app / "state" / "server-log.txt"
    before = log_file.read_text() if log_file.exists() else ""
    port = free_port()
    env = dict(os.environ, HOME=str(home))
    p = subprocess.Popen([PY, str(app / "server.py"), "--port", str(port), "--stay"], cwd=str(app), env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = ""
    try:
        check(wait_ping(port, 8), "with a route on this Mac's network address, the server comes up")
        up = False
        for _ in range(20):
            try:
                with socket.create_connection((lan, port), timeout=0.5):
                    up = True
                    break
            except OSError:
                time.sleep(0.25)
        check(up, "and answers on the network address too")
        reach_cases("network address", port, f"{lan}:{port}", app, key, cookie_name, address=lan)
        s, _, _ = raw_request(port, "GET", "/api/data/secret", {"Host": f"127.0.0.1:{port}"})
        check(s == 200, "the loopback of the same running server needs no key")
        s, _, body = raw_request(port, "GET", "/api/reach", {"Host": f"127.0.0.1:{port}"})
        check(key.encode() not in body and json.loads(body)["url"] == f"http://{lan}:{port}/"
              and json.loads(body)["phone_page"] == f"http://127.0.0.1:{port}/phone",
              "its /api/reach on this Mac gives the address and the phone page, no key")
        s, _, body = raw_request(port, "GET", "/phone", {"Host": f"127.0.0.1:{port}"})
        check(s == 200 and f"http://{lan}:{port}/?k={key}".encode() in body,
              "its /phone on this Mac shows the phone link with the key")
    finally:
        p.terminate()
        try:
            out, _ = p.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            out, _ = p.communicate()
    check(key not in out and f"http://127.0.0.1:{port}/phone" in out,
          "the server's output names the phone page and never the key")
    after = log_file.read_text()[len(before):]
    check("from your phone" in after and key not in after, "the log file names the phone address and never the key")
    check("an older phone key in state/ opens nothing" in after and old_key not in after,
          "the log says once that the early build's key opens nothing, without saying it")

    # Started in a terminal (as an assistant's terminal of its own can be),
    # the key is still never printed.
    import pty
    import select
    leader, follower = pty.openpty()
    port = free_port()
    p = subprocess.Popen([PY, str(app / "server.py"), "--port", str(port), "--stay"], cwd=str(app), env=env,
                         stdout=follower, stderr=follower, stdin=subprocess.DEVNULL)
    os.close(follower)
    seen = b""
    try:
        end = time.time() + 10
        while time.time() < end and b"/phone" not in seen:
            ready, _, _ = select.select([leader], [], [], 0.5)
            if ready:
                try:
                    seen += os.read(leader, 4096)
                except OSError:
                    break
    finally:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
        os.close(leader)
    check(b"/phone" in seen and key.encode() not in seen,
          "started in a terminal, the server still names only the phone page and never prints the key")


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="moblee-reach-test-"))
    vault = root / "wiki"
    shutil.copytree(PKG / "vault-template", vault)
    try:
        run(_check, root, vault)
    finally:
        print(f"(the throwaway folder is {root}; the system clears it in time)")
    print(f"\n{PASSED} passed, {len(FAILED)} failed")
    for f in FAILED:
        print("  -", f)
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
