"""Browser tests for the noticeboard and the server strip (assets/js/club.js).

Builds the site in the preview environment, serves it through Playwright's
request routing under any host name, and answers the two feeds with chosen
JSON, so each rule in club.js is tested in a real browser:

  python3 -m unittest testdata/club/test_feeds.py      (needs Playwright and Chromium)

Set HUGO to a Hugo binary at the version in .hugo-version.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import mimetypes
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def now(minutes=0):
    t = dt.datetime.now(dt.timezone.utc).replace(microsecond=0) - dt.timedelta(minutes=minutes)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def board(**kw):
    d = {"schema": "backbar.noticeboard/1", "generated_at": now(), "stale_after_seconds": 300,
         "counts": [], "events": []}
    d.update(kw)
    return d


def monitor(state="fresh", minutes=0, **data):
    d = {"generated_at": now(minutes), "memory_total_mib": {"value": 2000, "status": "measured"},
         "memory_available_mib": {"value": 1000, "status": "measured"}}
    d.update(data)
    return {"schema": "backbar.monitor.api/1", "served_at": now(),
            "snapshot": {"id": "t", "freshness": {"state": state, "generated_at": d["generated_at"], "stale_after_seconds": 90}},
            "data": d}


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class Feeds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        hugo = os.environ.get("HUGO", "hugo")
        subprocess.run([hugo, "--quiet", "--environment", "preview", "--destination", cls.tmp.name], cwd=ROOT, check=True)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.tmp.cleanup()

    def open(self, host, noticeboard=None, summary=None, status=200):
        page = self.browser.new_page()
        root = self.tmp.name

        def handle(route):
            url = route.request.url
            path = "/" + url.split("/", 3)[3].split("?")[0] if url.count("/") >= 3 else "/"
            if path == "/fixtures/noticeboard.json" or path == "/fixtures/monitor-summary.json":
                body = noticeboard if path.endswith("noticeboard.json") else summary
                if body is None:
                    return route.fulfill(status=404, body="")
                return route.fulfill(status=status, content_type="application/json",
                                     body=body if isinstance(body, str) else json.dumps(body))
            f = os.path.join(root, path.lstrip("/"))
            if os.path.isdir(f):
                f = os.path.join(f, "index.html")
            if not os.path.isfile(f):
                return route.fulfill(status=404, body="")
            with open(f, "rb") as fh:
                return route.fulfill(status=200, body=fh.read(),
                                     content_type=mimetypes.guess_type(f)[0] or "application/octet-stream")

        page.route("**/*", handle)
        page.goto(f"http://{host}/", wait_until="networkidle")
        page.wait_for_timeout(200)
        self.addCleanup(page.close)
        return page

    def text(self, page, sel):
        return page.locator(sel).inner_text()

    def test_fixture_is_refused_off_this_computer(self):
        nb = board(fixture=True, events=[{"event": "visit.started", "at": now()}])
        sm = dict(monitor(), fixture=True)
        page = self.open("southbay.backbar.run", nb, sm)
        self.assertIn("cannot be read", self.text(page, ".sb-board .sb-state"))
        self.assertNotIn("A new visitor", self.text(page, ".sb-board"))
        self.assertIn("cannot be read", self.text(page, ".sb-strip .sb-state"))
        self.assertNotIn("MiB", self.text(page, ".sb-strip"))

    def test_fixture_is_labelled_on_a_local_preview(self):
        nb = board(fixture=True, events=[{"event": "visit.started", "at": now()}])
        page = self.open("localhost", nb, dict(monitor(), fixture=True))
        self.assertIn("fixture data", self.text(page, ".sb-board"))
        self.assertIn("fixture figures", self.text(page, ".sb-strip"))

    def test_only_the_vocabulary_reaches_the_noticeboard(self):
        evil = "<img src=x onerror=alert(1)> Visitor wrote this"
        nb = board(events=[
            {"event": "booking.made", "tag": "7F2", "at": now(), "resource": evil},
            {"event": "booking.made", "tag": "7F2", "at": now(), "resource": "dinghy"},
            {"event": "free.text", "tag": "7F2", "at": now(), "text": evil},
            {"event": "request.submitted", "tag": "<b>", "at": now()},
            {"event": "request.submitted", "tag": "abc", "at": now()},
            {"event": "request.submitted", "tag": "ABC", "at": "yesterday"},
            {"event": evil, "at": now()},
            {"event": "access.refused", "tag": "B14", "at": now(), "text": evil},
        ])
        page = self.open("localhost", nb, monitor())
        shown = page.locator(".sb-events li").all_inner_texts()
        self.assertEqual(len(shown), 3, shown)
        body = page.content()
        self.assertNotIn("Visitor wrote this", body)
        self.assertNotIn("onerror", body)
        self.assertEqual(page.locator(".sb-events img").count(), 0)
        self.assertIn("Visitor 7F2 made a booking.", shown[0])
        self.assertIn("Visitor 7F2 booked a dinghy.", shown[1])

    def test_the_approved_vocabulary_names_the_resource_or_falls_back(self):
        nb = board(events=[
            {"event": "booking.made", "tag": "7F2", "at": now(), "resource": "training_room"},
            {"event": "booking.cancelled", "tag": "7F2", "at": now(), "resource": "keelboat"},
            {"event": "request.submitted", "tag": "7F2", "at": now(), "resource": "rescue_boat"},
            {"event": "request.resolved", "tag": "7F2", "at": now(), "resource": "ramp"},
            {"event": "loan.made", "tag": "7F2", "at": now(), "resource": "radio"},
            {"event": "booking.made", "tag": "7F2", "at": now(), "resource": "training-room"},
            {"event": "request.resolved", "tag": "7F2", "at": now()},
            {"event": "loan.made", "tag": "7F2", "at": now(), "resource": "a member's own boat"},
        ])
        page = self.open("localhost", nb, monitor())
        shown = [t.split(" ", 2)[2] if t[:1].isdigit() else t for t in page.locator(".sb-events li").all_inner_texts()]
        want = ["Visitor 7F2 booked the training room.",
                "Visitor 7F2 cancelled a booking for the keelboat.",
                "Visitor 7F2 reported a problem with a rescue boat.",
                "Visitor 7F2 resolved a problem with the launching ramp.",
                "Visitor 7F2 borrowed a marine radio.",
                "Visitor 7F2 made a booking.",
                "Visitor 7F2 resolved a maintenance request.",
                "Visitor 7F2 borrowed some equipment."]
        for line, expected in zip(page.locator(".sb-events li span").all_inner_texts(), want):
            self.assertEqual(line, expected)

    def test_a_missing_count_is_never_zero(self):
        nb = board(counts=[{"name": "visitors_this_week", "value": None, "scope": "current"},
                           {"name": "bookings_today", "value": 0, "scope": "current", "sampled_at": now()},
                           {"name": "made_up", "value": 9, "sampled_at": now()}],
                   events=[{"event": "visit.started", "at": now()}])
        page = self.open("localhost", nb, monitor())
        counts = self.text(page, ".sb-counts")
        self.assertIn("Not counted", counts)
        self.assertIn("Bookings made today", counts)
        self.assertNotIn("made_up", counts)

    def test_counts_require_the_approved_scope_for_each_label(self):
        keys = ("visitors_this_week", "bookings_today", "visits_all_time")
        labels = ["Visitors this week", "Bookings made today", "Visits since the club opened"]
        for scopes in ({}, dict(zip(keys, ("lifetime", "lifetime", "current")))):
            with self.subTest(scopes=scopes):
                rows = [{"name": key, "value": 24, "sampled_at": now()} for key in keys]
                for row in rows:
                    if row["name"] in scopes:
                        row["scope"] = scopes[row["name"]]
                page = self.open("localhost", board(counts=rows))
                self.assertEqual(page.locator(".sb-counts dt").all_inner_texts(), labels)
                self.assertEqual(page.locator(".sb-counts .sb-value").all_inner_texts(), ["Not counted"] * 3)
                self.assertEqual(page.locator(".sb-counts .sb-small").count(), 0)

    def test_counts_refuse_values_outside_the_nonnegative_safe_integers(self):
        for value in (0.4, -1, 2**53, "7", True):
            with self.subTest(value=value):
                nb = board(counts=[{"name": "visitors_this_week", "scope": "current",
                                    "value": value, "sampled_at": now()}])
                page = self.open("localhost", nb)
                self.assertEqual(self.text(page, ".sb-counts .sb-value"), "Not counted")
                self.assertEqual(page.locator(".sb-counts .sb-small").count(), 0)

    def test_measured_counts_keep_zero_and_their_period_labels(self):
        nb = board(counts=[{"name": "visitors_this_week", "scope": "current", "value": 0, "sampled_at": now()},
                           {"name": "bookings_today", "scope": "current", "value": 7, "sampled_at": now()},
                           {"name": "visits_all_time", "scope": "lifetime", "value": 2**53 - 1, "sampled_at": now()}])
        page = self.open("localhost", nb)
        self.assertEqual(page.locator(".sb-counts .sb-value").all_inner_texts(), ["0", "7", "9,007,199,254,740,991"])
        notes = page.locator(".sb-counts .sb-small").all_inner_texts()
        self.assertEqual(len(notes), 3)
        self.assertTrue(notes[0].startswith("Counted at "))
        self.assertTrue(notes[1].startswith("Counted at "))
        self.assertTrue(notes[2].startswith("Counted since the club opened, at "))

    def test_a_measured_negative_zero_displays_as_zero(self):
        nb = board(counts=[{"name": "bookings_today", "scope": "current",
                            "value": -0.0, "sampled_at": now()}])
        page = self.open("localhost", nb)
        self.assertEqual(self.text(page, ".sb-counts .sb-value"), "0")
        self.assertTrue(self.text(page, ".sb-counts .sb-small").startswith("Counted at "))

    def test_a_missing_figure_is_never_zero(self):
        page = self.open("localhost", board(), monitor(cpu_busy_share={"value": None, "status": "unavailable"},
                                                        request_rate={"value": 0, "status": "not measured"}))
        figs = self.text(page, ".sb-figures")
        self.assertIn("1,000 MiB of 2,000 MiB", figs)
        self.assertNotIn("0%", figs)
        self.assertGreaterEqual(figs.count("Not measured"), 3)

    def test_monitor_name_in_server_strip_and_footer(self):
        for state, payload in (("current", monitor()), ("stale", monitor(state="stale")),
                               ("unavailable", None)):
            with self.subTest(state=state):
                page = self.open("localhost", board(), payload)
                self.assertEqual(page.locator(".sb-strip").get_attribute("data-state"), state)
                self.assertIn("Monitor", self.text(page, ".sb-strip .sb-state"))
                self.assertIn("Monitor's cost page", self.text(page, ".sb-footer"))

    def test_stale_feeds_say_so(self):
        page = self.open("localhost", board(generated_at=now(30), events=[{"event": "visit.started", "at": now(30)}]),
                         monitor(minutes=30))
        self.assertEqual(page.locator(".sb-board").get_attribute("data-state"), "stale")
        self.assertIn("out of date", self.text(page, ".sb-board .sb-state"))
        self.assertEqual(page.locator(".sb-strip").get_attribute("data-state"), "stale")
        self.assertNotIn("circle-check", page.locator(".sb-strip .sb-state").inner_html())

    def test_monitor_stale_flag_is_respected_even_when_recent(self):
        page = self.open("localhost", board(), monitor(state="stale"))
        self.assertEqual(page.locator(".sb-strip").get_attribute("data-state"), "stale")

    def test_unavailable_feeds_say_so(self):
        page = self.open("localhost", None, None)
        self.assertEqual(page.locator(".sb-board").get_attribute("data-state"), "unavailable")
        self.assertEqual(page.locator(".sb-strip").get_attribute("data-state"), "unavailable")
        page = self.open("localhost", "not json", json.dumps({"schema": "other"}))
        self.assertEqual(page.locator(".sb-board").get_attribute("data-state"), "unavailable")
        self.assertEqual(page.locator(".sb-strip").get_attribute("data-state"), "unavailable")

    def test_monitor_without_a_snapshot_is_unavailable(self):
        ans = {"schema": "backbar.monitor.api/1", "served_at": now(),
               "snapshot": {"id": None, "freshness": {"state": "unavailable", "age_seconds": None, "stale_after_seconds": 0}},
               "data": None}
        page = self.open("localhost", board(), ans)
        self.assertEqual(page.locator(".sb-strip").get_attribute("data-state"), "unavailable")


if __name__ == "__main__":
    unittest.main()
