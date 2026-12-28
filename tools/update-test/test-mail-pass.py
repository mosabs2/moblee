#!/usr/bin/env python3
"""The Mail Pass page's newer wording, given to a page an owner already has
(scripts/add-reference-pages.py --refresh-mail-pass, 0.18.4).

    python3 tools/update-test/test-mail-pass.py

run.sh's mail_pass case tries the same thing through a whole update. This one
is quick, starts no other program, and works on pages in a folder of its own in
the temporary folder, which is left there and named at the end.
"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("pages", PACK / "scripts" / "add-reference-pages.py")
pages = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pages)
ROOT = Path(tempfile.mkdtemp(prefix="moblee-mail-pass-"))
shipped = (PACK / "vault-template" / pages.MAIL_PASS).read_text(encoding="utf-8").split("\n")
passed, failed = 0, []


def check(what, ok, note=""):
    global passed
    if ok:
        passed += 1
        print(f"  ok    {what}")
    else:
        failed.append(what)
        print(f"  FAIL  {what}  [{str(note)[:300]}]")


def with_lines(lines, get):
    """The page with each of the three passages, old or new, as get() gives it."""
    out = list(lines)
    for n, (old, first, until) in enumerate(pages.MAIL_PASS_OLD):
        if old in out:
            i, j = out.index(old), out.index(old) + 1
        else:
            i = next(k for k, l in enumerate(out) if l.startswith(first))
            j = i + 1 if until is None else next(k for k, l in enumerate(out) if l.startswith(until))
        out[i:j] = get(n, old, first)
    return "\n".join(out)


OLD = with_lines(shipped, lambda n, old, first: [old])
NEWER = with_lines(shipped, lambda n, old, first: [first + "newer words"] + (["- **One more.** Added."] if n == 2 else []))
(ROOT / "pack" / "vault-template" / pages.PAGE_DIR).mkdir(parents=True)
(ROOT / "pack" / "vault-template" / pages.MAIL_PASS).write_text(NEWER, encoding="utf-8")
pages.PACKAGE_ROOT = ROOT / "pack"
ANSWER = "\n- My own answer, with an accent: café. \n\n\nno line ending after this"
count = 0


def go(data, check_only=False, bits=0o600):
    """(what it said, the page afterwards, the page's file)"""
    global count
    count += 1
    page = ROOT / f"wiki-{count}" / pages.MAIL_PASS
    page.parent.mkdir(parents=True)
    page.write_bytes(data)
    page.chmod(bits)
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        pages.refresh_mail_pass(ROOT / f"wiki-{count}", check_only)
    return said.getvalue(), page.read_bytes(), page


check("the page this pack ships has each of the three passages, in old words or new", OLD != NEWER)
said, got, page = go((OLD + ANSWER).encode())
check("wording that is still Moblee's own is brought up to date, and nothing else is changed",
      got == (NEWER + ANSWER).encode() and said.startswith("refreshed"), said)
check("the page keeps its permissions, and nothing is left beside it",
      page.stat().st_mode & 0o777 == 0o600 and len(list(page.parent.iterdir())) == 1)
again, got2, _ = go(got)
check("a second run changes nothing", got2 == got and not again.startswith("refreshed"), again)
said, got, _ = go((OLD + ANSWER).encode(), check_only=True)
check("--check says so and changes nothing", got == (OLD + ANSWER).encode() and said.startswith("would refresh"), said)

for n, (old, first, _until) in enumerate(pages.MAIL_PASS_OLD):
    mine = OLD.replace(old, old + " And mine.")
    want = with_lines(shipped, lambda k, o, f: [o + " And mine."] if k == n
                      else [f + "newer words"] + (["- **One more.** Added."] if k == 2 else []))
    said, got, _ = go(mine.encode())
    check(f"a line the owner has edited is left alone, and the others are not held up ({first.strip()})",
          got == want.encode(), said)
edited = OLD
for old, _first, _until in pages.MAIL_PASS_OLD:
    edited = edited.replace(old, old + " And mine.")
said, got, _ = go(edited.encode())
check("with all of them edited the page is not written", got == edited.encode() and not said.startswith("refreshed"), said)
twice = OLD + "\n" + pages.MAIL_PASS_OLD[0][0] + "\n"
said, got, _ = go(twice.encode())
check("a line standing on the page twice is left alone", got.count(pages.MAIL_PASS_OLD[0][0].encode()) == 2, said)
said, got, _ = go((OLD + ANSWER).replace("\n", "\r\n").encode())
check("a page with Windows line endings keeps them", got == (NEWER + ANSWER).replace("\n", "\r\n").encode(), said)
said, got, _ = go(b"\xff\xfe not text")
check("a page that cannot be read as text is left as it is", got == b"\xff\xfe not text" and not said.startswith("refreshed"), said)

real = ROOT / "kept elsewhere.md"
real.write_text(OLD, encoding="utf-8")
link = ROOT / "wiki-linked" / pages.MAIL_PASS
link.parent.mkdir(parents=True)
os.symlink(real, link)
with contextlib.redirect_stdout(io.StringIO()):
    pages.refresh_mail_pass(ROOT / "wiki-linked", False)
check("a page kept elsewhere behind a link stays a link", link.is_symlink() and real.read_text(encoding="utf-8") == NEWER)

print(f"\n{passed} passed, {len(failed)} failed. Practice folder, left in place: {ROOT}")
sys.exit(1 if failed else 0)
