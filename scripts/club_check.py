#!/usr/bin/env python3
"""The club's own checks on a production build, run by make check.

  scripts/club_check.py BUILD_DIR

1. No fixture is published: no file under fixtures/, and no built file that
   carries a fixture's marker.
2. The production feeds are the real ones: https addresses, never a fixture.
3. When restricted, the handbook stays out of every public index: no handbook page
   other than its landing page is named in the sitemap, a feed, the search
   index or any public page's links, and no handbook page's own sentences
   appear in any public file. Block's leak check covers this too; this
   check names the club's own promise directly.
4. The public regatta page and Racing feed link to the visitor handout,
   published from the notice's schedule and the approved handout text.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
import tomllib
from datetime import date, time
from pathlib import Path
from urllib.parse import urljoin
from xml.etree import ElementTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESTRICTED = "handbook"


def fail(msg, problems):
    problems.append(msg)


def links_to(html, base_url, destination):
    hrefs = re.findall(r'<a\b[^>]*\shref="([^"]+)"', html)
    return any(urljoin(base_url, href) == destination for href in hrefs)


def check_regatta_links(out, regatta, handout, problems):
    feed = out / regatta.parent / "index.xml"
    try:
        channel = ElementTree.parse(feed).find("channel")
    except (OSError, ElementTree.ParseError):
        fail(f"{regatta.parent}/index.xml is missing or invalid RSS", problems)
        return
    self_link = channel.find("{http://www.w3.org/2005/Atom}link[@rel='self']") if channel is not None else None
    if self_link is None or not (feed_url := self_link.get("href")):
        fail(f"{regatta.parent}/index.xml has no RSS self link", problems)
        return

    page_url = urljoin(feed_url, f"{regatta.name}/")
    handout_url = urljoin(page_url, handout)
    page = out / regatta / "index.html"
    if not page.is_file() or not links_to(page.read_text(encoding="utf-8"), page_url, handout_url):
        fail(f"{regatta}/index.html does not link to {handout}", problems)

    item = next((item for item in channel.findall("item") if item.findtext("link") == page_url), None)
    if item is None or not links_to(item.findtext("description", ""), feed_url, handout_url):
        fail(f"{regatta.parent}/index.xml: the regatta item does not link to {handout} from the feed URL", problems)


def check_restricted_handbook(out, problems):
    page_paths = set()
    for idx in glob.glob(os.path.join(ROOT, "content", RESTRICTED, "*", "index.md")):
        page_paths.add(f"/{RESTRICTED}/{os.path.basename(os.path.dirname(idx))}/")
    sentences = set()
    for idx in glob.glob(os.path.join(ROOT, "content", RESTRICTED, "**", "*.md"), recursive=True):
        with open(idx, encoding="utf-8") as f:
            body = f.read().split("---", 2)[-1]
        for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", body)):
            s = re.sub(r"[*_`#>|]", "", s).strip()
            if len(s.split()) >= 9:
                sentences.add(s)
    for path in glob.glob(os.path.join(out, "**", "*"), recursive=True):
        rel = os.path.relpath(path, out)
        if not os.path.isfile(path) or rel.startswith(RESTRICTED + os.sep):
            continue
        if not rel.endswith((".html", ".xml", ".json", ".js", ".txt", ".webmanifest")):
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text))
        for p in page_paths:
            if p in text:
                fail(f"{rel} names the members-only page {p}", problems)
        for s in sentences:
            if s in plain:
                fail(f"{rel} repeats a sentence from the members' handbook: {s[:60]}...", problems)
                break


def main(argv):
    out = argv[0]
    problems: list[str] = []

    # 1. No fixture is published.
    if os.path.exists(os.path.join(out, "fixtures")):
        fail("the build has a fixtures/ folder; fixtures must never be published", problems)
    markers = ['"fixture": true', '"fixture":true']
    for path in glob.glob(os.path.join(out, "**", "*"), recursive=True):
        if os.path.isfile(path) and path.endswith((".json", ".html", ".xml", ".js", ".txt")):
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            if any(m in text for m in markers):
                fail(f"{os.path.relpath(path, out)} carries a fixture's marker", problems)

    # 2. The production feeds.
    # Inspect the base config, config overlays, and Hugo's environment.
    sources = [os.path.join(ROOT, "hugo.toml")]
    sources += glob.glob(os.path.join(ROOT, "config", "**", "*.toml"), recursive=True)
    for path in sources:
        with open(path, "rb") as f:
            conf = tomllib.load(f)
        feeds = conf.get("params", {}).get("club", {}).get("feeds", {})
        for name, url in feeds.items():
            if url and (not url.startswith("https://") or "fixture" in url):
                fail(f"{os.path.relpath(path, ROOT)}: params.club.feeds.{name} must be an https address of a real feed, not {url!r}", problems)
    for key, url in os.environ.items():
        if key.upper().startswith("HUGO_PARAMS_CLUB_FEEDS") and url and (not url.startswith("https://") or "fixture" in url):
            fail(f"the environment's {key} must be an https address of a real feed, not {url!r}", problems)
    # And what the build actually wrote into the home page.
    home = os.path.join(out, "index.html")
    if os.path.exists(home):
        with open(home, encoding="utf-8") as f:
            html = f.read()
            for src in re.findall(r'data-src="([^"]*)"', html):
                if not src.startswith("https://") or "fixture" in src:
                    fail(f"index.html reads a feed from {src!r}, which is not an https address of a real feed", problems)

        # Check the rendered drawer against the independent home-page action.
        # Both disappear when Requests is unavailable.
        _, _, rest = html.partition('id="hb-menu"')
        drawer, _, body = rest.partition('</dialog>')
        room = r'<a\b[^>]*\shref="([^"]+\?hire=morning#clubroom)"'
        if not drawer or re.findall(room, drawer) != re.findall(room, body):
            fail("Check the clubroom shortcut in the home page search drawer.", problems)

    # 3. Block generates section access from site.yaml before each build.
    settings = json.loads((Path(ROOT) / "data/site.json").read_text())
    handbook, = (s for s in settings["sections"] if s["path"] == RESTRICTED)
    if handbook["access"] != "public":
        check_restricted_handbook(out, problems)
    elif not (Path(out) / RESTRICTED / "index.html").is_file():
        fail("The public handbook landing page is missing.", problems)

    # 4. The regatta handout has working links and matches its source.
    regatta = Path("racing/regatta-2027")
    handout = "visitor-handout.txt"
    check_regatta_links(Path(out), regatta, handout, problems)
    source = Path(ROOT) / "assets" / "club" / handout
    schedule = source.with_name("race-days.json")
    published = Path(out) / regatta / handout
    if not published.is_file():
        fail(f"{regatta}/{handout} is missing from the build", problems)
    else:
        lines = []
        for day in json.loads(schedule.read_text(encoding="utf-8")):
            start_date = date.fromisoformat(day["date"])
            first_start = time.fromisoformat(day["firstStart"])
            label = f"{start_date:%A} {start_date.day} {start_date:%B %Y}"
            clock = first_start.strftime("%I.%M %p").lstrip("0").replace(".00", "").lower()
            lines.append(f"{label:27}First start at {clock}")
        starts = "\n".join(lines).encode()
        expected = source.read_bytes().replace(b"@race-days@", starts)
        if published.read_bytes() != expected:
            fail(f"{regatta}/{handout} differs from the notice schedule or handout text", problems)

    for p in problems:
        print(f"club check: {p}", file=sys.stderr)
    if not problems:
        print("Club check: no fixture is published, the feeds are real, the handbook matches site.yaml, and the regatta handout matches the notice schedule and handout text.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
