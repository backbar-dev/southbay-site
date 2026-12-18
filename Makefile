# The site's everyday commands. Each needs Hugo (extended edition) at the
# version in .hugo-version, and Python 3 with PyYAML for the checks.

HUGO ?= hugo
PYTHON ?= python3
# A build for the checks, kept out of the repository. Hugo empties it first.
CHECK_DIR ?= $(or $(TMPDIR),/tmp)/site-check-$(notdir $(CURDIR))

.PHONY: block doctor serve build access check snippet brands hugo-version

## doctor: check local tools against the site pins.
doctor:
	@HUGO="$(HUGO)" PYTHON="$(PYTHON)" bash scripts/doctor.sh

## block: fetch the pinned theme during setup. Builds stay offline.
block:
	git submodule update --init --checkout -- _block

## serve: preview the site at http://localhost:1313, rebuilt as you edit.
serve: hugo-version
	$(HUGO) server --environment production --disableFastRender

## build: build the site into public/, as the server does.
build: hugo-version
	$(HUGO) --environment production --destination public --cleanDestinationDir

## access: rewrite the settings that follow from site.yaml.
access:
	$(PYTHON) scripts/site.py access

## check: everything CI checks. Run it before every commit.
check: hugo-version
	$(PYTHON) scripts/site.py validate
	$(HUGO) --quiet --environment production --destination "$(CHECK_DIR)" --cleanDestinationDir
	$(PYTHON) scripts/site.py leaks "$(CHECK_DIR)"
	$(PYTHON) scripts/club_check.py "$(CHECK_DIR)"


## snippet: print what the server owner adds to the server repo.
snippet:
	@$(PYTHON) scripts/site.py snippet

## brands: copy the brand pack's module, and Label, into _vendor/,
## after a change to site.yaml's brand or to go.mod. Needs Go and the
## network, and a private pack's repository needs Git's GitHub sign-in.
brands: access
	@mods="$$($(PYTHON) scripts/site.py brand-modules)" || exit 1; \
	$(HUGO) mod get $$mods && $(HUGO) mod tidy && $(HUGO) mod vendor || { \
	  echo "make brands could not fetch $$mods. If the pack's repository is private, run gh auth setup-git so that Git can read it with your GitHub sign-in, then run make brands again." >&2; exit 1; }

hugo-version:
	@test -e _block/.git && test -f _block/themes/hextra/hugo.toml && \
	  git diff --quiet --ignore-submodules=none -- _block || { \
	  echo "Check the Block checkout with git submodule status. Run make block to install the pinned revision." >&2; exit 1; }
	@want="$$(tr -d '[:space:]' < .hugo-version)"; \
	pin="$$(sed -nE 's/^hugo-extended *= *"([0-9.]+)" *$$/\1/p' mise.toml)"; \
	if [ "$$pin" != "$$want" ]; then echo "Set hugo-extended in mise.toml to the version in .hugo-version." >&2; exit 1; fi; \
	have="$$($(HUGO) version 2>/dev/null | sed -n 's/^hugo v\([0-9.]*\).*/\1/p')"; \
	hint="Run mise run setup and use mise exec -- make check. Alternatively, install the extended edition of Hugo $$want from https://github.com/gohugoio/hugo/releases/tag/v$$want (on a Mac, the hugo_extended_$${want}_darwin-universal download; Homebrew installs whichever version is newest), or run make with HUGO=/path/to/hugo."; \
	if [ -z "$$have" ]; then echo "Hugo is not installed. $$hint" >&2; exit 1; fi; \
	if ! $(HUGO) version | grep -q extended; then echo "Hugo $$have is installed without the extended edition, which the theme needs. $$hint" >&2; exit 1; fi; \
	older="$$(printf '%s\n%s\n' "$$have" "$$want" | awk -F. '{ printf "%05d%05d%05d %s\n", $$1, $$2, $$3, $$0 }' | sort | head -n1 | cut -d' ' -f2)"; \
	if [ "$$have" != "$$want" ] && [ "$$older" = "$$have" ]; then echo "Hugo $$have is older than $$want, which the server builds with, and an older Hugo fails on the theme with errors that look like template faults, so do not edit the layouts to fix them. $$hint" >&2; exit 1; fi; \
	if [ "$$have" != "$$want" ]; then echo "Hugo $$have is installed, but the server builds with $$want. The preview may differ from the live site." >&2; fi
