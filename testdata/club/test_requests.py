"""Check ordinary Handbook links without starting or contacting Requests."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
HUGO = os.environ.get("HUGO", "hugo")
ORIGIN = "https://requests.example.invalid:8443"
PAGES = {"handbook/index.html", "handbook/booking-club-boats/index.html",
         "handbook/incidents/index.html", "handbook/rescue-boats/index.html"}


class RequestsLinks(unittest.TestCase):
    def build(self, out, origin="", public=False):
        env = dict(os.environ, HUGO_PARAMS_CLUB_REQUESTSORIGIN=origin)
        cmd = ([sys.executable, "scripts/public_demo.py", str(out)] if public else
               [HUGO, "--environment", "production", "--destination", str(out)])
        return subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)

    def test_only_signed_in_handbook_offers_the_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            result = self.build(out, ORIGIN)
            self.assertEqual(result.returncode, 0, result.stderr)
            found = set()
            for path in out.rglob("*"):
                if path.is_file() and ORIGIN.encode() in path.read_bytes():
                    found.add(path.relative_to(out).as_posix())
                    page = path.read_text()
                    self.assertIn('data-access="signed_in"', page)
                    self.assertEqual(page.count(ORIGIN), 1)
                    self.assertIn(f'href="{ORIGIN}/requests/new" rel="noreferrer"', page)
            self.assertEqual(found, PAGES)

    def test_default_and_public_export_have_no_form_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, origin in (("default", ""), ("public", ORIGIN)):
                out = Path(tmp) / name
                result = self.build(out, origin, public=name == "public")
                self.assertEqual(result.returncode, 0, result.stderr)
                for path in out.rglob("*"):
                    if path.is_file():
                        body = path.read_bytes()
                        self.assertNotIn(ORIGIN.encode(), body, path)
                        self.assertNotIn(b"/requests/new", body, path)

    def test_config_is_an_https_origin_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            for origin in ("http://requests.example.invalid", ORIGIN + "/admin", ORIGIN + "?x=1",
                           "https://requests..invalid", "https://requests.example.invalid:65536"):
                with self.subTest(origin=origin):
                    result = self.build(Path(tmp) / "site", origin)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("requestsOrigin", result.stderr + result.stdout)
