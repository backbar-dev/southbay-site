#!/usr/bin/env python3
"""Preview the club's site with fixture feeds, on this computer only.

Builds the site with --environment preview into a temporary folder, copies
fixtures/*.json beside it under /fixtures/ with their times moved to now (or
into the past, for the stale state), and serves it on localhost only.

  scripts/preview.py [--state current|stale|unavailable|empty] [--port 1414]

  current      the fixtures, timed now
  stale        the fixtures, timed 40 minutes ago
  unavailable  no fixtures, so each feed fails to load
  empty        the noticeboard with no events, and the server's figures

The served pages show a notice that the figures are fixture data. Nothing
this script writes is inside the repository.
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?Z$")


def shift(obj, delta):
    """Move every UTC timestamp in obj by delta."""
    if isinstance(obj, dict):
        return {k: shift(v, delta) for k, v in obj.items()}
    if isinstance(obj, list):
        return [shift(v, delta) for v in obj]
    if isinstance(obj, str) and STAMP.match(obj):
        t = dt.datetime.fromisoformat(obj.replace("Z", "+00:00")) + delta
        return t.strftime("%Y-%m-%dT%H:%M:%SZ")
    return obj


def latest(obj):
    found = []
    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and STAMP.match(o):
            found.append(dt.datetime.fromisoformat(o.replace("Z", "+00:00")))
    walk(obj)
    return max(found)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", choices=("current", "stale", "unavailable", "empty"), default="current")
    ap.add_argument("--port", type=int, default=1414)
    ap.add_argument("--hugo", default=os.environ.get("HUGO", "hugo"))
    ap.add_argument("--build-only", metavar="DIR", help="build into DIR and stop, without serving")
    a = ap.parse_args()

    out = a.build_only or tempfile.mkdtemp(prefix="southbay-preview-")
    subprocess.run([a.hugo, "--quiet", "--environment", "preview", "--destination", out, "--cleanDestinationDir"],
                   cwd=ROOT, check=True)
    fx = os.path.join(out, "fixtures")
    os.makedirs(fx, exist_ok=True)
    if a.state != "unavailable":
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
        for name in ("noticeboard.json", "monitor-summary.json"):
            with open(os.path.join(ROOT, "fixtures", name), encoding="utf-8") as f:
                d = json.load(f)
            target = now - (dt.timedelta(minutes=40) if a.state == "stale" else dt.timedelta(seconds=5))
            d = shift(d, target - latest(d))
            if a.state == "empty" and name == "noticeboard.json":
                d["events"] = []
            with open(os.path.join(fx, name), "w", encoding="utf-8") as f:
                json.dump(d, f, indent=1)
    if a.build_only:
        print(out)
        return 0
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=out)
    print(f"Previewing with {a.state} fixtures at http://localhost:{a.port}/ (Ctrl-C to stop).")
    try:
        http.server.ThreadingHTTPServer(("localhost", a.port), handler).serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        shutil.rmtree(out, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
