#!/usr/bin/env python3
"""The Mail Pass page as Moblee 0.18.3 shipped it, made from the page this pack
ships by putting the older lines back.

    mail-pass-0183.py <the page this pack ships> <where to write> [<words> <the owner's instead>]
"""
import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "pages", Path(__file__).resolve().parents[3] / "scripts" / "add-reference-pages.py")
pages = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pages)
lines = Path(sys.argv[1]).read_text(encoding="utf-8").split("\n")
for old, first, until in pages.MAIL_PASS_OLD:
    if old in lines:
        continue
    i = next(n for n, l in enumerate(lines) if l.startswith(first))
    j = i + 1 if until is None else next(n for n, l in enumerate(lines) if l.startswith(until))
    lines[i:j] = [old]
text = "\n".join(lines)
if len(sys.argv) > 4:
    assert sys.argv[3] in text
    text = text.replace(sys.argv[3], sys.argv[4])
page = Path(sys.argv[2])
page.parent.mkdir(parents=True, exist_ok=True)
page.write_text(text, encoding="utf-8")
