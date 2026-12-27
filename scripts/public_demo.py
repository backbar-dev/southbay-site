"""Render only the approved public content into a new export directory."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
SECTIONS = ("about", "joining", "news", "racing", "handbook")


def export(destination, clock):
    os.chdir(ROOT)
    site = yaml.safe_load(Path("site.yaml").read_text())
    public = {s["path"] for s in site["sections"] if s["access"] == "public"}
    if site["access"] != "public" or public != set(SECTIONS):
        raise SystemExit("Review the public demo section list before exporting.")
    if destination.exists():
        raise SystemExit("Choose a new directory for the public demo.")
    subprocess.run([sys.executable, "scripts/site.py", "validate"], check=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as work:
        content = Path(work) / "content"
        content.mkdir()
        for name in (*SECTIONS, "_index.md", "visit.md"):
            src = Path("content") / name
            if src.is_dir():
                shutil.copytree(src, content / name)
            else:
                shutil.copyfile(src, content / name)
        config = Path(work) / "demo.toml"
        config.write_text("[params.club]\npublicDemo = true\n")
        subprocess.run([os.environ.get("HUGO", "hugo"), "--quiet", "--environment",
                        "production", "--contentDir", content.relative_to(ROOT),
                        "--config", f"hugo.toml,{config}", "--destination", destination,
                        *(["--clock", clock] if clock else [])], check=True)
    if not (destination / "index.html").is_file():
        raise SystemExit("Missing public home page.")
    for page in ("handbook", "handbook/booking-club-boats"):
        if not (destination / page / "index.html").is_file():
            raise SystemExit(f"Missing club page: {page}")
    blocked = ('data-src=', 'data-access="signed_in"', 'data-access="protected"',
               'data-access="emergency"', 'https://register.example.invalid/',
               'https://bookings.example.invalid/', 'https://requests.example.invalid/')
    for path in destination.rglob("*"):
        if path.is_symlink():
            raise SystemExit(f"Unexpected public export path: {path}")
        if path.suffix == ".html":
            text = path.read_text()
            if any(x in text for x in blocked):
                raise SystemExit(f"Unexpected link, feed or access label in {path}")
    subprocess.run([sys.executable, "scripts/site.py", "leaks", destination], check=True)
    subprocess.run([sys.executable, "scripts/club_check.py", destination], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--clock")
    args = parser.parse_args()
    export(args.destination.resolve(), args.clock)
