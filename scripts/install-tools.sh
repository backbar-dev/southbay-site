#!/usr/bin/env bash
# install-tools.sh: download the pinned Hugo and gitleaks for CI, check each
# against its published SHA-256, and put them in the given directory.
#
#   scripts/install-tools.sh <directory>
#
# Hugo's version is in .hugo-version and must match the Hugo the server's
# orchestrator runs (the first line of hugo-orchestrate's
# deploy/hugo-manifest.txt). To move to a new version, change .hugo-version
# and the checksum below together; VENDOR.md describes the steps.
set -euo pipefail

dest="${1:?usage: install-tools.sh <directory>}"
cd "$(dirname "$0")/.."
make block
hugo_version="$(tr -d '[:space:]' < .hugo-version)"

case "$hugo_version" in
  0.168.0) hugo_sha256=787f100057328824f38c6ad7c87ff10d6451ae0a7bc39cedaad0dd2bcde17e53 ;;
  *) echo "install-tools.sh: no checksum is recorded for Hugo $hugo_version; add it here" >&2; exit 1 ;;
esac
gitleaks_version=8.30.1
gitleaks_sha256=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb

mkdir -p "$dest"
fetch() { # fetch URL SHA256 FILE
  curl -fsSL --retry 3 -o "$3" "$1"
  echo "$2  $3" | sha256sum -c --quiet -
}

fetch "https://github.com/gohugoio/hugo/releases/download/v${hugo_version}/hugo_extended_${hugo_version}_linux-amd64.tar.gz" \
  "$hugo_sha256" "$dest/hugo.tar.gz"
tar -xzf "$dest/hugo.tar.gz" -C "$dest" hugo

fetch "https://github.com/gitleaks/gitleaks/releases/download/v${gitleaks_version}/gitleaks_${gitleaks_version}_linux_x64.tar.gz" \
  "$gitleaks_sha256" "$dest/gitleaks.tar.gz"
tar -xzf "$dest/gitleaks.tar.gz" -C "$dest" gitleaks

"$dest/hugo" version
"$dest/gitleaks" version
