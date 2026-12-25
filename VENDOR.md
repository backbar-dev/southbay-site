# Vendored files

The pinned Block submodule supplies Hextra and the brand helper used by
`scripts/site.py`. Setup and CI run `make block`. A fresh clone with
`--recurse-submodules` also includes Block. Run `make block` before
running `scripts/site.py` commands directly in a checkout without the
submodule. The build and the browser use local files. Keep the exact
Git revision on the server and leave remote submodule tracking off.

| What | Version | Where | Source | Licence |
|---|---|---|---|---|
| Hextra (theme) | v0.13.0 | `_block/themes/hextra/` | https://github.com/imfing/hextra/releases/tag/v0.13.0 (source tarball SHA-256 `b1ea7893a46f70b922d5c6a5c4daf164d6d1a7d0be162ea8de7e3fc996d91446`) | MIT, `_block/themes/hextra/LICENSE` |
| Block brand helper | Pinned Block gitlink | `_block/scripts/block_brand.py` | [Block](https://github.com/backbar-dev/block) (SHA-256 `e4dff6a5c51d0e72fb4435d76654d1e082e963ae01196884e580e2eb55a30b5b`) | MIT, `_block/LICENSE` |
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
| Hugo | the version in `.hugo-version` | `.hugo-version` and `scripts/install-tools.sh` |
| gitleaks | 8.30.1 | `scripts/install-tools.sh` |

South Bay builds its pages with the Hugo version in `.hugo-version`.
The demo server serves a copy of the finished pages. Updating Hugo here
leaves that copy in place. If you build a copy on a server with
[hugo-orchestrate](https://github.com/uppertoe/hugo-orchestrate), check that
its `deploy/hugo-manifest.txt` includes this version before updating.

## Updating a file

- **Hextra:** update the theme in Block and run its template tests.
  Check out the reviewed Block revision under `_block`, stage the gitlink
  and check this site's layout overrides. Run `make check` before committing.
  Keep the version, checksum and licence above in sync.
- **FlexSearch or Decap:** download the package from the npm registry,
  check its integrity hash against the registry's, copy the file named
  above, and record the new version and SHA-256 here. For Decap, copy
  `dist/decap-cms.js.LICENSE.txt` too.
- Update `.hugo-version`, the Hugo pin in `mise.toml` and the checksum for the
  standard Linux amd64 archive in `scripts/install-tools.sh` together. Run
  `make check` and compare the pages with the previous build.

## Brand packs

`_vendor/github.com/backbar-dev/label/` is the vps-site-brands
repository at the version in `go.mod`, copied by `make brands`. It holds
the kit's brand packs, the status colours and the self-hosted fonts, which
that repository's own VENDOR.md lists. When `site.yaml` names an
organisation's own pack, `_vendor/` also holds that pack's module, at the
version in `go.mod`. Never edit either here: change the pack's repository,
tag a release, and let Renovate update `go.mod`, then run `make brands`.

The vendored Label module supplies Sailcloth, including its fonts and marks.
The daylight illustration in `assets/club/sailcloth/community-daylight.svg` is the club’s recolour of the community illustration
that comes
from Label’s showcase at `8a559e80c6bc75086d9e254504d2efb6cfb2b786`.
Its MIT licence accompanies the artwork.
