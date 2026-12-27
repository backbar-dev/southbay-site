"""Independent review tests for PR #1 (the club's website), written from the
design rather than from the implementation.

  HUGO=/path/to/hugo python3 -m unittest testdata/review/test_review.py -v

Four groups:

  Leaks      a signed-in copy of the handbook stays out of every public
             output file of a production build: indexes, RSS, sitemap, search, generated
             JSON/JS, manifests, aliases and other alternate routes.
  Canaries   hostile handbook pages (tags, aliases, nested sections, extra
             output formats, front matter that overrides the cascade) are
             added to a copy of the site; each must stay out of the public
             output, or make check must refuse the build.
  Fixtures   fixture data is never shown as live: not in the production
             build, not on the production host name, not through a config
             override, and not through a loosely marked feed.
  Feeds      hostile, stale, unavailable and incomplete feeds in a real
             browser (Playwright + Chromium). Every request is answered from
             the build or from the test; nothing is fetched from a network.

The browser tests need Playwright with Chromium and skip without it.

Tests marked expectedFailure record the review's findings (F1-F4 in the PR
comment). Each starts to report an unexpected success, which fails the run,
once the code is fixed; remove its marker then.
"""
from __future__ import annotations

import datetime as dt
import glob
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HUGO = os.environ.get("HUGO", "hugo")
FIXTURES = os.path.join(ROOT, "testdata", "club", "fixtures")
PROD_HOST = "southbay.backbar.run"
MONITOR_URL = "https://monitor.backbar.run/api/monitor/v1/summary"
TEXT_EXT = (".html", ".xml", ".json", ".js", ".txt", ".webmanifest", ".css", ".md", ".map", ".svg")

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def hugo_build(src, dest, extra_env=None):
    env = dict(os.environ)
    env.update(extra_env or {})
    r = subprocess.run([HUGO, "--quiet", "--environment", "production", "--destination", dest,
                        "--cleanDestinationDir"], cwd=src, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f"hugo failed: {r.stdout}{r.stderr}")


def public_files(out):
    """Every built file a reader can fetch without signing in."""
    for path in glob.glob(os.path.join(out, "**", "*"), recursive=True):
        rel = os.path.relpath(path, out).replace(os.sep, "/")
        if os.path.isfile(path) and not (rel == "handbook" or rel.startswith("handbook/")):
            yield rel, path


def read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def plain(text):
    text = re.sub(r"<script\b.*?</script>", " ", text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = text.replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text)


def handbook_source(root):
    """Inner page paths, titles and body text of the handbook in content/."""
    pages, titles, bodies = set(), set(), []
    for md in glob.glob(os.path.join(root, "content", "handbook", "**", "*.md"), recursive=True):
        text = read(md)
        fm, body = "", text
        if text.startswith("---"):
            _, fm, body = text.split("---", 2)
        m = re.search(r'^title:\s*"?(.*?)"?\s*$', fm, re.M)
        rel = os.path.relpath(md, os.path.join(root, "content")).replace(os.sep, "/")
        if os.path.basename(md) == "_index.md" and rel == "handbook/_index.md":
            # The landing page may be named and described on public pages, so
            # its short introduction is not counted as protected prose.
            continue
        if m:
            titles.add(m.group(1).replace("’", "'"))
        d = os.path.dirname(rel) if os.path.basename(md) in ("index.md", "_index.md") else rel[:-3]
        pages.add("/" + d.strip("/") + "/")
        bodies.append(body)
    return pages, titles, bodies


def windows(bodies, n=8):
    """Every run of n consecutive words from the handbook's prose."""
    out = set()
    for b in bodies:
        b = re.sub(r"[*_`#>|\[\]()]", " ", b).replace("’", "'")
        words = re.sub(r"\s+", " ", b).strip().split(" ")
        for i in range(len(words) - n + 1):
            w = " ".join(words[i:i + n])
            if len(w) > 30 and not re.search(r"https?:|{{|<", w):
                out.add(w)
    return out


# ---------------------------------------------------------------------------
#  Leaks: a club that restricts its handbook to signed-in members
# ---------------------------------------------------------------------------

class Leaks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(cls.tmp.name, "site")
        protected_club(src)
        # Keep the multi-page leak exercise independent of the number of
        # tasks in the public demo. The private text must actually render.
        for number in range(4):
            directory = os.path.join(src, "content", "handbook", f"review-{number}")
            os.makedirs(directory)
            with open(os.path.join(directory, "index.md"), "w", encoding="utf-8") as f:
                f.write(f'---\ntitle: "Private review sheet {number}"\n---\n\n')
                for entry in range(10):
                    f.write(f'The crew of boat {number} logged test entry {entry} in the confidential workshop ledger.\n\n')
        cls.out = os.path.join(cls.tmp.name, "out")
        hugo_build(src, cls.out)
        cls.pages, cls.titles, cls.bodies = handbook_source(src)
        cls.files = dict(public_files(cls.out))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_handbook_has_inner_pages_to_protect(self):
        self.assertGreaterEqual(len(self.pages), 5, self.pages)
        for number in range(4):
            page = read(os.path.join(self.out, "handbook", f"review-{number}", "index.html"))
            self.assertIn(f"The crew of boat {number} logged test entry 9", page)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "handbook", "index.html")))

    def test_no_public_file_names_an_inner_handbook_page(self):
        bad = []
        for rel, path in self.files.items():
            if not rel.endswith(TEXT_EXT):
                continue
            text = read(path)
            for p in self.pages:
                if p in text or p.rstrip("/") + '"' in text or p.rstrip("/") + ".md" in text:
                    bad.append((rel, p))
        self.assertEqual(bad, [])

    def test_no_public_file_repeats_handbook_prose(self):
        wins = windows(self.bodies)
        self.assertGreater(len(wins), 100)
        bad = []
        for rel, path in self.files.items():
            if not rel.endswith(TEXT_EXT):
                continue
            text = read(path)
            p = plain(text) + " " + re.sub(r"\\u0027|\\u2019", "'", text)
            for w in wins:
                if w in p:
                    bad.append((rel, w))
                    break
        self.assertEqual(bad, [])

    def test_no_public_file_names_an_inner_handbook_title(self):
        bad = []
        for rel, path in self.files.items():
            if not rel.endswith(TEXT_EXT):
                continue
            p = plain(read(path))
            for t in self.titles:
                # Short generic titles are matched as whole headings or link text only.
                if len(t.split()) >= 3 and t in p:
                    bad.append((rel, t))
        self.assertEqual(bad, [])

    def test_sitemaps_list_only_public_pages(self):
        maps = [r for r in self.files if "sitemap" in r]
        self.assertTrue(maps)
        for rel in maps:
            self.assertNotIn("/handbook", read(self.files[rel]), rel)

    def test_public_rss_feeds_carry_no_handbook_item(self):
        feeds = [r for r in self.files if r.endswith(".xml") and "sitemap" not in r]
        for rel in feeds:
            text = read(self.files[rel])
            self.assertNotIn("/handbook/", re.sub(r"/handbook/(?=[\"'<&\s])", "", text), rel)
            for t in self.titles:
                self.assertNotIn(f"<title>{t}</title>", text, rel)
        self.assertNotIn("index.xml", self.files, "a site-wide RSS feed lists every section")

    def test_search_index_holds_no_handbook_entry(self):
        idx = [r for r in self.files if "search" in r and r.endswith(".json")]
        self.assertTrue(idx, "expected a search index")
        for rel in idx:
            data = json.loads(read(self.files[rel]))
            keys = data.keys() if isinstance(data, dict) else [json.dumps(x) for x in data]
            for k in keys:
                self.assertFalse(str(k).startswith("/handbook"), (rel, k))
            self.assertNotIn("/handbook/", read(self.files[rel]), rel)

    def test_generated_files_name_only_the_section(self):
        for rel in ("sw.js", "robots.txt", "site.webmanifest", "manifest.json"):
            if rel in self.files:
                text = read(self.files[rel])
                for p in self.pages:
                    self.assertNotIn(p, text, rel)
        # robots.txt must not list the handbook's inner paths either (a list of
        # disallowed paths is an index of its own).
        if "robots.txt" in self.files:
            self.assertNotRegex(read(self.files["robots.txt"]), r"/handbook/\S")

    def test_no_alternate_routes(self):
        for rel in self.files:
            self.assertFalse(re.match(r"(tags|categories|series|authors)/", rel), rel)
            self.assertFalse(rel.endswith(".md"), rel)
            if re.search(r"(^|/)page/\d+/", rel):
                self.assertNotIn("/handbook/", read(self.files[rel]), rel)
        # An alias page outside /handbook/ that redirects into it is a public
        # route to a protected page.
        for rel, path in self.files.items():
            if rel.endswith(".html"):
                text = read(path)
                if 'http-equiv="refresh"' in text or "http-equiv=refresh" in text:
                    self.assertNotIn("/handbook", text, rel)

    def test_public_pages_link_only_to_the_handbook_landing_page(self):
        bad = []
        for rel, path in self.files.items():
            if not rel.endswith(".html"):
                continue
            for url in re.findall(r'(?:href|src|action|content)="([^"]*)"', read(path)):
                u = urlsplit(html.unescape(url))
                if u.netloc not in ("", PROD_HOST):
                    continue
                if u.path.startswith("/handbook") and u.path not in ("/handbook/", "/handbook"):
                    if u.path.startswith("/handbook/") or u.path.startswith("/handbook."):
                        bad.append((rel, url))
        # The theme's own style sheet is named handbook.min.*.css and lives
        # under /css/, so it is not caught by the /handbook prefix.
        self.assertEqual(bad, [])


# ---------------------------------------------------------------------------
#  Canaries: hostile handbook pages added to a copy of the site
# ---------------------------------------------------------------------------

CANARY = "ZQXCANARYWORD"

CANARY_PAGES = {
    # Ordinary pages that inherit the cascade: these must never leak.
    "inherit": {
        "content/handbook/canary-tags/index.md": f'---\ntitle: "{CANARY} tags page"\ndescription: "{CANARY} description"\ntags: ["{CANARY}tag"]\ncategories: ["{CANARY}cat"]\nsummary: "{CANARY} summary"\n---\n\n{CANARY} body sentence for the tags page, which is long enough to be a sentence.\n',
        "content/handbook/canary-nested/_index.md": f'---\ntitle: "{CANARY} nested section"\n---\n\n{CANARY} nested section text.\n',
        "content/handbook/canary-nested/deep/index.md": f'---\ntitle: "{CANARY} deep page"\nweight: 1\n---\n\n{CANARY} deep page text.\n',
        "content/handbook/canary-leaf.md": f'---\ntitle: "{CANARY} leaf file"\n---\n\n{CANARY} leaf file text.\n',
        "content/handbook/canary-bundle/index.md": f'---\ntitle: "{CANARY} bundle"\n---\n\n{CANARY} bundle text.\n',
        "content/handbook/canary-bundle/notes.txt": f"{CANARY} bundle resource\n",
    },
    # Front matter an author might add that reaches outside /handbook/: each
    # must either stay out of the output or make check must refuse the build.
    "alias": {
        "content/handbook/canary-alias/index.md": f'---\ntitle: "{CANARY} alias page"\naliases: ["/canary-old-path/"]\n---\n\n{CANARY} alias text.\n',
    },
    "override": {
        "content/handbook/canary-override/index.md": f'---\ntitle: "{CANARY} override page"\nbuild:\n  list: always\nsitemap:\n  disable: false\nparams:\n  excludeSearch: false\n---\n\n{CANARY} override text.\n',
    },
    "outputs": {
        "content/handbook/canary-outputs/index.md": f'---\ntitle: "{CANARY} outputs page"\noutputs: ["html", "rss", "json"]\n---\n\n{CANARY} outputs text.\n',
    },
    "url": {
        "content/handbook/canary-url/index.md": f'---\ntitle: "{CANARY} url page"\nurl: "/canary-public-url/"\n---\n\n{CANARY} url text.\n',
    },
    "public-link": {
        "content/racing/canary-link/index.md": '---\ntitle: "A news post"\ndate: 2026-12-01\n---\n\nRead [the gear checklist](/handbook/booking-club-boats/) before sailing.\n',
    },
}


def copy_site(dest):
    """A copy of the site with its own Git history (the site reads Git dates)."""
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", "_block", "public", "resources", "__pycache__", ".check-out"))
    # make check verifies the theme checkout as well as the site files.
    theme = os.path.join(ROOT, "_block")
    revision = subprocess.check_output(["git", "-C", theme, "rev-parse", "HEAD"], text=True).strip()
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", "--no-checkout", theme, "_block"],
                   cwd=dest, check=True)
    subprocess.run(["git", "-C", "_block", "checkout", "-q", "--detach", revision], cwd=dest, check=True)
    git = ["git", "-c", "user.name=review", "-c", "user.email=review@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q"], cwd=dest, check=True)
    subprocess.run(git + ["add", "-A"], cwd=dest, check=True)
    subprocess.run(git + ["commit", "-q", "-m", "copy"], cwd=dest, check=True)


def leaked(out):
    hits = []
    for rel, path in public_files(out):
        if CANARY in read(path) or CANARY.lower() in rel.lower() or "canary" in rel:
            hits.append(rel)
    return hits


def make_check(src):
    env = dict(os.environ, HUGO=HUGO)
    r = subprocess.run(["make", "check", f"HUGO={HUGO}", f"CHECK_DIR={src}/.check-out"], cwd=src,
                       env=env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def protected_club(src):
    """Exercise the signed-in branch even when the published club is public."""
    import yaml
    copy_site(src)
    config = os.path.join(src, "site.yaml")
    with open(config, encoding="utf-8") as f:
        site = yaml.safe_load(f)
    handbook, = (section for section in site["sections"] if section["path"] == "handbook")
    handbook.update(access="signed_in", reason="Only signed-in club members may read the handbook.")
    with open(config, "w", encoding="utf-8") as f:
        yaml.safe_dump(site, f, sort_keys=False)
    subprocess.run([sys.executable, "scripts/site.py", "access"], cwd=src, check=True)


class Canaries(unittest.TestCase):
    def build_with(self, files):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        src = os.path.join(tmp, "site")
        protected_club(src)
        for rel, body in files.items():
            p = os.path.join(src, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(body)
        git = ["git", "-c", "user.name=review", "-c", "user.email=review@example.invalid", "-c", "commit.gpgsign=false"]
        subprocess.run(git + ["add", "-A"], cwd=src, check=True)
        subprocess.run(git + ["commit", "-q", "-m", "canary"], cwd=src, check=True)
        out = os.path.join(tmp, "out")
        hugo_build(src, out)
        return src, out

    def test_inherited_pages_never_leak(self):
        src, out = self.build_with(CANARY_PAGES["inherit"])
        self.assertEqual(leaked(out), [])
        self.assertTrue(os.path.isfile(os.path.join(out, "handbook", "canary-nested", "deep", "index.html")))
        code, log = make_check(src)
        # make check may refuse the tags themselves; any other refusal is unexpected.
        if code != 0:
            self.assertIn("carries tags", log, log)

    def _leak_or_refused(self, case):
        src, out = self.build_with(CANARY_PAGES[case])
        hits = leaked(out)
        if hits:
            code, log = make_check(src)
            self.assertNotEqual(code, 0, f"{case}: public files {hits} carry the canary, and make check passed")

    def test_alias_is_kept_out_or_refused(self):
        self._leak_or_refused("alias")

    def test_cascade_override_is_kept_out_or_refused(self):
        self._leak_or_refused("override")

    def test_extra_output_formats_are_kept_out_or_refused(self):
        self._leak_or_refused("outputs")

    def test_url_outside_handbook_is_kept_out_or_refused(self):
        self._leak_or_refused("url")

    def test_public_link_into_handbook_is_refused(self):
        src, out = self.build_with(CANARY_PAGES["public-link"])
        code, log = make_check(src)
        self.assertNotEqual(code, 0, "a public post links to /handbook/booking-club-boats/, and make check passed")
        self.assertIn("handbook/booking-club-boats", log)


# ---------------------------------------------------------------------------
#  Fixtures: never shown as live
# ---------------------------------------------------------------------------

class FixtureBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        hugo_build(ROOT, cls.tmp.name)
        cls.out = cls.tmp.name

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_fixtures_are_labelled_in_the_repository(self):
        for f in glob.glob(os.path.join(FIXTURES, "*.json")):
            d = json.loads(read(f))
            self.assertIs(d.get("fixture"), True, f)
            self.assertIn("ixture", d.get("note", ""), f)
        self.assertIn("not live", read(os.path.join(FIXTURES, "README.md")).lower())

    def test_production_build_publishes_no_fixture(self):
        self.assertFalse(os.path.exists(os.path.join(self.out, "fixtures")))
        for rel, path in public_files(self.out):
            if rel.endswith(TEXT_EXT):
                text = read(path)
                self.assertNotIn("/fixtures/", text, rel)
                self.assertNotRegex(text, r'"fixture"\s*:\s*true', rel)

    def test_production_home_holds_no_figure(self):
        home = read(os.path.join(self.out, "index.html"))
        self.assertRegex(home, r'<dl class="sb-figures" hidden>\s*</dl>')
        self.assertRegex(home, r'<ol class="sb-events" hidden>\s*</ol>')
        self.assertRegex(home, r'<dl class="sb-counts" hidden>\s*</dl>')
        for src in re.findall(r'data-src="([^"]*)"', home):
            self.assertTrue(src.startswith("https://"), src)
            self.assertNotIn("fixture", src)
        # No static claim of currency in the HTML a reader without JavaScript sees.
        self.assertNotIn('data-state="current"', home)
        self.assertNotIn("circle-check", home)

    def test_config_override_to_a_fixture_is_refused(self):
        """A fixture address set through Hugo's environment variables (another
        config path) must make check fail, not only one set in hugo.toml."""
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        out = os.path.join(tmp, "out")
        extra = {"HUGO_PARAMS_CLUB_FEEDS_NOTICEBOARD": "/fixtures/noticeboard.json",
                 "HUGO_PARAMS_CLUB_FEEDS_MONITOR": "/fixtures/monitor-summary.json"}
        hugo_build(ROOT, out, extra_env=extra)
        home = read(os.path.join(out, "index.html"))
        self.assertIn('data-src="/fixtures/', home, "precondition: the override reached the page")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "club_check.py"), out],
                           cwd=ROOT, capture_output=True, text=True, env=dict(os.environ, **extra))
        self.assertNotEqual(r.returncode, 0, "club_check passed a production build whose feeds point at fixtures")

    def test_config_directory_override_to_a_fixture_is_refused(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        src = os.path.join(tmp, "site")
        copy_site(src)
        os.makedirs(os.path.join(src, "config", "production"), exist_ok=True)
        with open(os.path.join(src, "config", "production", "hugo.toml"), "w") as f:
            f.write('[params.club.feeds]\n  monitor = "/fixtures/monitor-summary.json"\n')
        code, log = make_check(src)
        self.assertNotEqual(code, 0, "make check passed with config/production pointing the strip at a fixture")


# ---------------------------------------------------------------------------
#  Feeds in a browser
# ---------------------------------------------------------------------------

def iso(minutes=0, seconds=0):
    t = dt.datetime.now(dt.timezone.utc).replace(microsecond=0) - dt.timedelta(minutes=minutes, seconds=seconds)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def board(**kw):
    d = {"schema": "backbar.noticeboard/1", "generated_at": iso(), "stale_after_seconds": 300,
         "counts": [], "events": []}
    d.update(kw)
    return d


def summary(state="fresh", minutes=0, **data):
    d = {"generated_at": iso(minutes),
         "memory_total_mib": {"value": 2000, "status": "measured"},
         "memory_available_mib": {"value": 1500, "status": "measured"},
         "cpu_cores": {"value": 2, "status": "measured"},
         "cpu_busy_share": {"value": 0.25, "status": "measured"},
         "apps_running": {"value": 5, "status": "measured"},
         "request_rate": {"value": 1.5, "status": "measured"},
         "disks": [{"used_gib": {"value": 10, "status": "measured"}, "total_gib": {"value": 40, "status": "measured"}}]}
    d.update(data)
    return {"schema": "backbar.monitor.api/1", "served_at": iso(),
            "snapshot": {"id": "t", "freshness": {"state": state, "generated_at": d["generated_at"],
                                                  "stale_after_seconds": 90}},
            "data": d}


SENTENCE = re.compile(
    r"^\d{1,2}:\d{2} [ap]m ?("
    r"Visitor [0-9A-F]{3} ((booked|cancelled a booking for|reported a problem with|resolved a problem with|borrowed) "
    r"(a dinghy|the keelboat|the clubroom|the training room|a rescue boat|the boat shed|the launching ramp"
    r"|a buoyancy aid|a marine radio|a training sail)"
    r"|made a booking|cancelled a booking|reported a problem|resolved a maintenance request|borrowed some equipment"
    r"|tested a permission, and the club refused it)\."
    r"|A new visitor arrived at the club\.|Backbar verified the latest backup\.|Backbar applied an update\."
    r"|Backbar held back an update that failed its checks\.)$")

HOSTILE = "<img src=x onerror=window.__pwned=1>Visitor typed this"


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class Feeds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.preview = os.path.join(cls.tmp.name, "preview")
        cls.prod = os.path.join(cls.tmp.name, "prod")
        hugo_build(ROOT, cls.preview, extra_env={
            "HUGO_PARAMS_CLUB_FEEDS_NOTICEBOARD": "/fixtures/noticeboard.json",
            "HUGO_PARAMS_CLUB_FEEDS_MONITOR": "/fixtures/monitor-summary.json",
        })
        hugo_build(ROOT, cls.prod)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        with open(os.path.join(FIXTURES, "monitor-summary.json")) as f:
            cls.fixture_summary = json.load(f)
        with open(os.path.join(FIXTURES, "noticeboard.json")) as f:
            cls.fixture_board = json.load(f)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.tmp.cleanup()

    def open(self, host, noticeboard=None, monitor=None, build="preview", scheme="http",
             js=True, status=200, hang=False, path="/"):
        ctx = self.browser.new_context(java_script_enabled=js, service_workers="block")
        page = ctx.new_page()
        self.addCleanup(ctx.close)
        root = self.preview if build == "preview" else self.prod
        self.requests = []
        self.offsite = []

        def answer(route, body):
            if hang:
                return  # never answered: the page must time out on its own
            if body is None:
                return route.fulfill(status=404, body="")
            return route.fulfill(status=status, content_type="application/json",
                                 body=body if isinstance(body, str) else json.dumps(body))

        def handle(route):
            url = route.request.url
            u = urlsplit(url)
            self.requests.append(url)
            if url.startswith(MONITOR_URL) or u.path == "/fixtures/monitor-summary.json":
                return answer(route, monitor)
            if u.path == "/fixtures/noticeboard.json":
                return answer(route, noticeboard)
            if u.hostname != host.strip("[]"):
                self.offsite.append(url)
                return route.abort()
            f = os.path.join(root, u.path.lstrip("/"))
            if os.path.isdir(f):
                f = os.path.join(f, "index.html")
            if not os.path.isfile(f):
                return route.fulfill(status=404, body="")
            with open(f, "rb") as fh:
                return route.fulfill(status=200, body=fh.read(),
                                     content_type=mimetypes.guess_type(f)[0] or "application/octet-stream")

        page.route("**/*", handle)
        page.goto(f"{scheme}://{host}{path}", wait_until="load")
        if hang:
            page.wait_for_timeout(9500)
        elif js:
            # Wait until every section that fetches a feed has drawn its answer,
            # rather than for a fixed time, so a slow fetch cannot race the test.
            page.wait_for_function("""() => [...document.querySelectorAll('[data-club-feed][data-src]')]
                .every(s => { const st = s.getAttribute('data-state'); return st && st !== 'loading'; })""",
                timeout=10000)
            page.wait_for_timeout(50)
        return page

    def board_text(self, page):
        return page.locator(".sb-board").inner_text()

    def strip_text(self, page):
        return page.locator(".sb-strip").inner_text()

    def events(self, page):
        return [re.sub(r"\s+", " ", t).strip() for t in page.locator(".sb-events li").all_inner_texts()]

    def state(self, page, sel):
        return page.locator(sel).get_attribute("data-state")

    # -- fixtures on hosts -------------------------------------------------

    def test_fixture_refused_on_the_production_host_with_the_production_build(self):
        fx = dict(self.fixture_summary)
        fx["snapshot"] = dict(fx["snapshot"], freshness=dict(fx["snapshot"]["freshness"], generated_at=iso()))
        fx["data"] = dict(fx["data"], generated_at=iso())
        page = self.open(PROD_HOST, None, fx, build="production", scheme="https")
        self.assertEqual(self.state(page, ".sb-strip"), "unavailable")
        self.assertNotIn("MiB", self.strip_text(page))
        # The production noticeboard has no feed yet: no request may go to a fixture.
        self.assertFalse([r for r in self.requests if "fixture" in r], self.requests)
        self.assertIn("not running yet", self.board_text(page))

    def test_fixture_refused_on_lookalike_local_hosts(self):
        nb = dict(self.fixture_board, generated_at=iso())
        for host in ("localhost.backbar.run", "127.0.0.1.nip.io", "southbay.localhost.example.invalid"):
            page = self.open(host, nb, dict(self.fixture_summary))
            self.assertEqual(self.state(page, ".sb-board"), "unavailable", host)
            self.assertEqual(self.state(page, ".sb-strip"), "unavailable", host)

    def test_fixture_is_refused_on_loopback(self):
        nb = dict(self.fixture_board, generated_at=iso())
        fx = dict(summary(), fixture=True)
        for host in ("localhost", "127.0.0.1", "[::1]"):
            with self.subTest(host=host):
                page = self.open(host, nb, fx)
                self.assertEqual(self.state(page, ".sb-board"), "unavailable")
                self.assertEqual(self.state(page, ".sb-strip"), "unavailable")
                self.assertEqual(page.locator(".sb-events li, .sb-counts > *, .sb-figures > *").count(), 0)

    def test_loosely_marked_fixture_is_refused_off_localhost(self):
        """Advisory: a feed marked "fixture": "true" or 1 is still a fixture."""
        for mark in ("true", 1, "yes"):
            fx = summary()
            fx["fixture"] = mark
            page = self.open("southbay.test", board(), fx)
            self.assertEqual(self.state(page, ".sb-strip"), "unavailable", f"fixture={mark!r} was shown")

    # -- hostile noticeboards ------------------------------------------------

    def assert_clean(self, page):
        body = page.content()
        self.assertNotIn("Visitor typed this", body)
        self.assertNotIn("onerror", body)
        self.assertIsNone(page.evaluate("window.__pwned"))
        for t in self.events(page):
            self.assertRegex(t, SENTENCE)
        self.assertEqual(page.locator(".sb-board img, .sb-board script, .sb-board iframe, .sb-board a").count(), 0)

    def test_html_in_every_field_never_reaches_the_page(self):
        evs = []
        for k in ("event", "tag", "resource", "at", "text", "name", "title", "html"):
            for name in ("booking.made", "visit.started"):
                ev = {"event": name, "tag": "7F2", "at": iso(), "resource": "dinghy"}
                ev[k] = HOSTILE
                evs.append(ev)
        nb = board(events=evs, counts=[{"name": HOSTILE, "value": 3, "sampled_at": iso()},
                                       {"name": "bookings_today", "value": HOSTILE, "sampled_at": iso()},
                                       {"name": "visitors_this_week", "value": 4, "sampled_at": iso(), "scope": HOSTILE}],
                   generated_at=iso(), stale_after_seconds=HOSTILE, schema="backbar.noticeboard/1", note=HOSTILE)
        page = self.open("southbay.test", nb, summary())
        self.assert_clean(page)
        self.assertGreater(len(self.events(page)), 0)

    def test_unknown_events_and_prototype_keys_are_dropped(self):
        names = ["booking", "booking.made ", " booking.made", "BOOKING.MADE", "__proto__", "constructor",
                 "toString", "hasOwnProperty", "valueOf", "booking.made​", "bооking.made",  # Cyrillic o
                 "free.text", "", None, 7, ["booking.made"], {"x": 1}]
        evs = [{"event": n, "tag": "7F2", "at": iso(), "resource": "dinghy"} for n in names]
        evs += [{"event": "booking.made", "tag": "7F2", "at": iso(), "resource": r}
                for r in ("__proto__", "constructor", "toString", "Dinghy", "dinghy ", "<b>dinghy</b>")]
        page = self.open("southbay.test", board(events=evs), summary())
        self.assert_clean(page)
        shown = self.events(page)
        self.assertEqual(len(shown), 6, shown)
        for t in shown:
            self.assertTrue(t.endswith("Visitor 7F2 made a booking."), t)

    def test_prototype_keys_in_counts_and_top_level(self):
        raw = ('{"schema":"backbar.noticeboard/1","generated_at":"%s","__proto__":{"fixture":false,"polluted":1},'
               '"constructor":{"prototype":{"polluted":1}},'
               '"counts":[{"name":"__proto__","value":9,"sampled_at":"%s"},{"name":"constructor","value":9,"sampled_at":"%s"},'
               '{"name":"toString","value":9,"sampled_at":"%s"}],'
               '"events":[{"event":"visit.started","at":"%s","__proto__":{"event":"booking.made"}}]}') % ((iso(),) * 5)
        page = self.open("southbay.test", raw, summary())
        self.assert_clean(page)
        self.assertEqual(page.locator(".sb-counts > div").count(), 0)
        self.assertIsNone(page.evaluate("({}).polluted"))
        self.assertEqual(self.events(page), [self.events(page)[0]])
        self.assertTrue(self.events(page)[0].endswith("A new visitor arrived at the club."))

    def test_malformed_and_lookalike_tags_are_dropped(self):
        tags = ["7f2", "7F", "7F23", "7F2\n", "\n7F2", " 7F2", "７F2", "7Ｆ2", "B1４", "В14",
                "G12", "7F2​", "", None, 123, ["7F2"], {"0": "7"}, "X" * 100000]
        evs = [{"event": "access.refused", "tag": t, "at": iso()} for t in tags]
        evs.append({"event": "access.refused", "at": iso()})  # missing tag
        page = self.open("southbay.test", board(events=evs), summary())
        self.assert_clean(page)
        self.assertEqual(self.events(page), [])
        self.assertNotIn("XXXXXXXX", page.content())

    def test_bad_times_are_dropped(self):
        times = ["yesterday", "2026-12-07", "2026-12-07T09:44:00", "2026-12-07T09:44:00+11:00",
                 "2026-13-40T99:99:00Z", "", None, 0, 1765100000000, "<b>2026-12-07T09:44:00Z</b>"]
        evs = [{"event": "visit.started", "at": t} for t in times] + [{"event": "visit.started"}]
        page = self.open("southbay.test", board(events=evs), summary())
        self.assert_clean(page)
        self.assertEqual(self.events(page), [])
        self.assertEqual(self.state(page, ".sb-board"), "empty")

    def test_at_most_eight_events(self):
        evs = [{"event": "visit.started", "at": iso(i)} for i in range(50)]
        page = self.open("southbay.test", board(events=evs), summary())
        self.assertEqual(len(self.events(page)), 8)

    def test_counts_never_show_a_missing_or_bad_value_as_a_number(self):
        raw = json.dumps(board()).replace('"counts": []', (
            '"counts": ['
            '{"name":"visitors_this_week","value":-5,"sampled_at":"%s"},'
            '{"name":"bookings_today","value":"24","sampled_at":"%s"},'
            '{"name":"visits_all_time","value":1e999,"sampled_at":"%s"},'
            '{"name":"visitors_this_week","value":null,"sampled_at":"%s"},'
            '{"name":"bookings_today","value":12},'
            '{"name":"visits_all_time","value":true,"sampled_at":"%s"},'
            '{"name":"visitors_this_week","value":[3],"sampled_at":"%s"},'
            '{"name":"bookings_today","value":{"n":3},"sampled_at":"%s"},'
            '{"name":"visits_all_time","sampled_at":"%s"}]') % ((iso(),) * 8))
        page = self.open("southbay.test", raw, summary())
        values = page.locator(".sb-counts dd .sb-value").all_inner_texts()
        self.assertEqual(len(values), 9, values)
        self.assertEqual(set(values), {"Not counted"}, values)
        self.assertNotIn("0", values)

    def test_counts_and_events_not_arrays(self):
        for counts, events in (({"name": "bookings_today"}, {"event": "visit.started"}), ("x", "y"), (None, None), (5, 5)):
            page = self.open("southbay.test", board(counts=counts, events=events), summary())
            self.assert_clean(page)
            self.assertIn(self.state(page, ".sb-board"), ("empty", "unavailable"))

    def test_wrong_schema_or_body_is_unavailable(self):
        for body in ("", "not json", "<html>oops</html>", "[]", "null", "42",
                     json.dumps(board(schema="backbar.noticeboard/2")),
                     json.dumps(board(generated_at=None)), json.dumps(board(generated_at="now"))):
            page = self.open("southbay.test", body, summary())
            self.assertEqual(self.state(page, ".sb-board"), "unavailable", body[:40])
            self.assertEqual(self.events(page), [])

    def test_error_status_is_unavailable_even_with_a_valid_body(self):
        page = self.open("southbay.test", board(events=[{"event": "visit.started", "at": iso()}]), summary(), status=500)
        self.assertEqual(self.state(page, ".sb-board"), "unavailable")
        self.assertEqual(self.state(page, ".sb-strip"), "unavailable")
        self.assertEqual(self.events(page), [])

    def test_a_feed_that_never_answers_becomes_unavailable(self):
        page = self.open("southbay.test", board(), summary(), hang=True)
        self.assertEqual(self.state(page, ".sb-board"), "unavailable")
        self.assertEqual(self.state(page, ".sb-strip"), "unavailable")

    def test_stale_noticeboard_says_so(self):
        evs = [{"event": "visit.started", "at": iso(60)}]
        page = self.open("southbay.test", board(generated_at=iso(60), events=evs), summary())
        self.assertEqual(self.state(page, ".sb-board"), "stale")
        st = page.locator(".sb-board .sb-state").inner_text()
        self.assertIn("out of date", st)
        self.assertNotIn("circle-check", page.locator(".sb-board .sb-state").inner_html())

    def test_stale_limit_cannot_be_stretched_by_the_feed(self):
        """A feed that sets an absurd stale_after_seconds must not make a day-old board current."""
        page = self.open("southbay.test", board(generated_at=iso(60 * 24), stale_after_seconds=10 ** 9,
                                                 events=[{"event": "visit.started", "at": iso(60 * 24)}]), summary())
        self.assertNotEqual(self.state(page, ".sb-board"), "current")

    def test_future_dated_feed_is_not_shown_as_current(self):
        """A generated_at well in the future can never go stale by the reader's
        clock, so it should not be presented as current."""
        future = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        page = self.open("southbay.test", board(generated_at=future, events=[{"event": "visit.started", "at": future}]),
                         summary(minutes=-60 * 48))
        self.assertNotEqual(self.state(page, ".sb-board"), "current", "future-dated noticeboard shown as current")
        self.assertNotEqual(self.state(page, ".sb-strip"), "current", "future-dated figures shown as current")

    def test_fix_boundaries(self):
        """Confirmation of F1, F2 and F4 at their edges: a time just inside the
        clock slack is believed, a future event is dropped from a current
        board, Monitor cannot stretch its own limit, "fixture": false is
        live data, and a disk fuller than its size is not measured."""
        soon = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
        later = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        nb = board(generated_at=soon, events=[{"event": "visit.started", "at": later},
                                              {"event": "backup.verified", "at": iso()}])
        ans = summary(minutes=30)
        ans["snapshot"]["freshness"]["stale_after_seconds"] = 10 ** 9
        page = self.open("southbay.test", nb, ans)
        self.assertEqual(self.state(page, ".sb-board"), "current")
        self.assertEqual(len(self.events(page)), 1, self.events(page))
        self.assertTrue(self.events(page)[0].endswith("Backbar verified the latest backup."))
        self.assertEqual(self.state(page, ".sb-strip"), "stale")
        ok = dict(summary(disks=[{"used_gib": {"value": 50, "status": "measured"},
                                  "total_gib": {"value": 40, "status": "measured"}}]), fixture=False)
        page = self.open("southbay.test", board(), ok)
        self.assertEqual(self.state(page, ".sb-strip"), "current")
        self.assertNotIn("GiB", self.strip_text(page))
        self.assertIsNone(page.locator(".sb-strip").get_attribute("data-fixture"))

    # -- the server strip ---------------------------------------------------

    def test_strip_current(self):
        page = self.open("southbay.test", board(), summary())
        self.assertEqual(self.state(page, ".sb-strip"), "current")
        t = self.strip_text(page)
        self.assertIn("500 MiB of 2,000 MiB", t)
        self.assertIn("25%", t)

    def test_strip_stale_by_flag_and_by_clock(self):
        for ans in (summary(state="stale"), summary(minutes=10)):
            page = self.open("southbay.test", board(), ans)
            self.assertEqual(self.state(page, ".sb-strip"), "stale")
            self.assertIn("out of date", page.locator(".sb-strip .sb-state").inner_text())

    def test_strip_unavailable(self):
        for ans in (None, summary(state="unavailable"), dict(summary(), data=None), {"schema": "backbar.monitor.api/1"},
                    dict(summary(), schema="other"), "garbage"):
            page = self.open("southbay.test", board(), ans)
            self.assertEqual(self.state(page, ".sb-strip"), "unavailable", str(ans)[:60])
            self.assertNotIn("MiB", self.strip_text(page))

    def test_missing_figures_are_not_measured_never_zero(self):
        ans = summary(memory_available_mib={"value": None, "status": "measured"},
                      cpu_busy_share={"value": 0.3, "status": "not measured"},
                      apps_running={"status": "measured"},
                      request_rate={"value": "12", "status": "measured"},
                      disks=[])
        page = self.open("southbay.test", board(), ans)
        vals = page.locator(".sb-figures dd .sb-value").all_inner_texts()
        self.assertEqual(vals, ["Not measured"] * 5, vals)

    def test_impossible_figures_are_not_shown(self):
        """Negative or out-of-range figures are not measurements a reader should see."""
        ans = summary(memory_available_mib={"value": 5000, "status": "measured"},
                      cpu_busy_share={"value": -0.5, "status": "measured"},
                      apps_running={"value": -3, "status": "measured"},
                      request_rate={"value": -1, "status": "measured"})
        page = self.open("southbay.test", board(), ans)
        t = self.strip_text(page)
        self.assertNotRegex(t, r"-\d", t)

    def test_no_javascript_makes_no_current_claim(self):
        page = self.open(PROD_HOST, None, summary(), build="production", scheme="https", js=False)
        st = page.locator(".sb-strip .sb-state").inner_text()
        self.assertIn("have not been loaded", st)
        self.assertNotIn("measured the server at", st)
        self.assertEqual(page.locator(".sb-figures dd").count(), 0)
        self.assertIn("not running yet", page.locator(".sb-board .sb-state").inner_text())
        self.assertEqual(self.requests.count(MONITOR_URL), 0)

    # -- design rules -------------------------------------------------------

    def test_no_content_from_other_sites(self):
        for path in ("/", "/racing/regatta-2027/", "/handbook/booking-club-boats/", "/handbook/"):
            page = self.open(PROD_HOST, None, summary(), build="production", scheme="https", path=path)
            self.assertEqual(self.offsite, [], path)

    def test_text_wordmark_and_no_pills(self):
        page = self.open(PROD_HOST, None, summary(), build="production", scheme="https")
        self.assertEqual(page.locator("header img, nav img, .hb-header img").count(), 0)
        pills = page.evaluate("""() => [...document.querySelectorAll('body *')].filter(e => {
            const r = e.getBoundingClientRect(); if (r.width < 24 || r.height < 12) return false;
            if (getComputedStyle(e).visibility === 'hidden' || e.offsetParent === null) return false;
            const rad = parseFloat(getComputedStyle(e).borderTopLeftRadius) || 0;
            return r.width > r.height * 1.5 && rad >= r.height / 2 - 1;
        }).map(e => e.tagName + '.' + e.className + ' ' + (e.innerText||'').slice(0,30))""")
        self.assertEqual(pills, [])


if __name__ == "__main__":
    unittest.main()
