#!/usr/bin/env python3
"""Static checks for the portfolio: local links and anchors resolve, JSON-LD parses.

Run from the repository root:  python tools/check_site.py
Exits with status 1 when a problem is found, so it can gate CI.
"""

from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
SKIP_SCHEMES = ("http:", "https:", "mailto:", "tel:", "javascript:", "data:", "sms:", "//")
LINK_ATTRS = {"a": "href", "link": "href", "script": "src", "img": "src", "source": "src", "iframe": "src"}


class PageScanner(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self.ids: set[str] = set()
        self.jsonld: list[str] = []
        self._in_jsonld = False
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "a" and a.get("name"):
            self.ids.add(a["name"])
        attr = LINK_ATTRS.get(tag)
        if attr and a.get(attr):
            self.links.append((tag, a[attr].strip()))
        if tag == "script" and a.get("type") == "application/ld+json":
            self._in_jsonld, self._buf = True, []

    def handle_endtag(self, tag):
        if tag == "script" and self._in_jsonld:
            self.jsonld.append("".join(self._buf))
            self._in_jsonld = False

    def handle_data(self, data):
        if self._in_jsonld:
            self._buf.append(data)


def main() -> int:
    pages = sorted(p for p in ROOT.rglob("*.html") if ".git" not in p.parts and "cv" not in p.parts[-2:-1])
    scans = {}
    for page in pages:
        scanner = PageScanner()
        scanner.feed(page.read_text(encoding="utf-8"))
        scans[page] = scanner

    problems: list[str] = []
    for page, sc in scans.items():
        rel = page.relative_to(ROOT)
        for raw in sc.jsonld:
            try:
                json.loads(raw)
            except json.JSONDecodeError as exc:
                problems.append(f"{rel}: invalid JSON-LD ({exc})")
        for tag, link in sc.links:
            if link.startswith(SKIP_SCHEMES) or link == "#" or link.startswith("{{"):
                continue
            parsed = urlparse(link)
            path = unquote(parsed.path)
            if not path:  # same-page anchor
                if parsed.fragment and parsed.fragment not in sc.ids and parsed.fragment != "top":
                    problems.append(f"{rel}: missing anchor #{parsed.fragment}")
                continue
            target = (ROOT / path.lstrip("/")) if path.startswith("/") else (page.parent / path)
            target = target.resolve()
            if not target.exists():
                problems.append(f"{rel}: <{tag}> points to missing file '{link}'")
            elif parsed.fragment and target.suffix == ".html" and target in scans:
                if parsed.fragment not in scans[target].ids:
                    problems.append(f"{rel}: '{link}' - no id '{parsed.fragment}' in {target.name}")
        text = page.read_text(encoding="utf-8")
        for bad in (r"_2\.html", r"github\.com/islam-8/#"):
            if re.search(bad, text):
                problems.append(f"{rel}: contains stale reference matching /{bad}/")

    for p in problems:
        print("PROBLEM:", p)
    print(f"checked {len(pages)} pages, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
