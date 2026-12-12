# Vendored files

Every third-party file the site serves or builds with is copied into this
repository, so the site never loads anything from another server and every
build uses the same files. Renovate cannot update these; update each by hand
as described below, then run `make check`.

| What | Version | Where | Source | Licence |
|---|---|---|---|---|
| Hextra (theme) | v0.13.0 | `themes/hextra/` | https://github.com/imfing/hextra/releases/tag/v0.13.0 (source tarball SHA-256 `b1ea7893a46f70b922d5c6a5c4daf164d6d1a7d0be162ea8de7e3fc996d91446`) | MIT, `themes/hextra/LICENSE` |
| FlexSearch (search) | 0.8.143 | `assets/js/flexsearch.bundle.min.js` | npm `flexsearch@0.8.143`, `dist/flexsearch.bundle.min.js` (SHA-256 `433e941a8a573ebb9931fc16fc75266ab6b93f569ac2fb4f3dc66882e0416f4c`) | Apache-2.0, `assets/js/flexsearch.LICENSE` |
| Decap CMS (content editor) | 3.14.1 | `static/admin/decap-cms.js` | npm `decap-cms@3.14.1`, `dist/decap-cms.js` (SHA-256 `cb3946aa8a5f6750aec9b537719123715c4e1cabe45dc6d50a47c2ce24f01f77`) | MIT, `static/admin/decap-cms.LICENSE`; bundled packages in `static/admin/decap-cms.js.LICENSE.txt` |

The editor's helper scripts in `static/admin/` (`hextra-shortcodes.js`,
`preview.js`, `preview-template.js`, `preview.css`, `admin.css`) were written
for the department's handbook site and are not third-party code.

## Tools that CI downloads

`scripts/install-tools.sh` downloads these and checks each against the
checksum recorded in the script.

| Tool | Version | Pinned in |
|---|---|---|
| Hugo, extended edition | the version in `.hugo-version` | `.hugo-version` and `scripts/install-tools.sh` |
| gitleaks | 8.30.1 | `scripts/install-tools.sh` |

Hugo's version must match the Hugo that the server's orchestrator runs,
which is the first line of `deploy/hugo-manifest.txt` in
[hugo-orchestrate](https://github.com/uppertoe/hugo-orchestrate). The
template's weekly self-test fails when the two differ.

## Updating a file

- **Hextra:** download the release's source tarball, replace
  `themes/hextra/` with its `assets`, `data`, `i18n`, `layouts`, `static`,
  `hugo.toml`, `theme.toml`, `go.mod` and `LICENSE`, then compare each file
  under `layouts/` with the theme's new copy of it. Then run
  `testdata/run-cases.sh`. If `ok-protected-with-emergency` fails, the new
  theme loads a root file missing from `SHARED_FILES` in `scripts/site.py`;
  add its exact address there and send the server owner the new site block
  from `make snippet`.
- **FlexSearch or Decap:** download the package from the npm registry,
  check its integrity hash against the registry's, copy the file named
  above, and record the new version and SHA-256 here. For Decap, copy
  `dist/decap-cms.js.LICENSE.txt` too.
- **Hugo:** change `.hugo-version` and the checksum in
  `scripts/install-tools.sh` together, once the orchestrator runs the new
  version.

## Brand packs

`_vendor/github.com/uppertoe/vps-site-brands/` is the vps-site-brands
repository at the version in `go.mod`, copied by `make brands`. It holds
the kit's brand packs, the status colours and the self-hosted fonts, which
that repository's own VENDOR.md lists. When `site.yaml` names an
organisation's own pack, `_vendor/` also holds that pack's module, at the
version in `go.mod`. Never edit either here: change the pack's repository,
tag a release, and let Renovate update `go.mod`, then run `make brands`.

South Bay uses the approved Sailcloth revision in `assets/club/sailcloth/`.
The shared brand partial selects it when the site selects Sailcloth.
The manifest, generated stylesheet and marks come from [Label at
8a559e8](https://github.com/uppertoe/vps-site-brands/tree/8a559e80c6bc75086d9e254504d2efb6cfb2b786/brands/sailcloth).
The original community illustration, `community.svg`, comes from the same
revision's showcase. The home page uses `community-daylight.svg`, South Bay's
recolour of the sky, water, sail and neutral cloth. It preserves the original
composition, skin tones, timber and yellow signal details.
The MIT licence accompanies those assets. The pinned module already
contains the matching Source Sans 3 and Atkinson Hyperlegible Next fonts
and their licences.
