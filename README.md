# South Bay Sailing Club

South Bay is a fictional club in Backbar's demonstration. This repository uses
[Block](https://github.com/backbar-dev/block) and configures
`https://southbay.backbar.run/` in `site.yaml`.

The home page and Front desk lead to sailing plans in Bookings, equipment in
Register, and enquiries in Requests. The dinghy checklist and regatta print
schedule also work independently. Set each app URL in `[params.club]` in
`hugo.toml` once its journey is available. An empty URL hides that app's links
and shortcuts. The demo uses fictional details, and the content editor is
disabled.

## Build variants

- The normal Hugo build follows the access settings generated from
  `site.yaml`. The current configuration is public. For a restricted section,
  Hugo excludes its pages from public search, feeds and the sitemap. The server
  enforces access to the pages themselves. The normal home page includes the
  noticeboard and Monitor panels. [Feed contracts](docs/FEEDS.md)
- `python3 scripts/public_demo.py /path/to/new-output` builds the home page
  and the allowlisted public sections into a new directory. The export checks
  the allowlist against `site.yaml`, refuses a restricted handbook, and omits
  both feed panels. Use the pinned Hugo and pass an ISO 8601 timestamp with
  `--clock` for a reproducible service-worker timestamp.

## Local development

Set up the local tools with mise.

```sh
mise install
mise run setup
mise exec -- make check
```

Setup fetches the pinned Block theme and installs the local dependencies.
Run `make block` after changing the Block pin. Use `make doctor` to check
the installed tools against the pins.

| Command | What it does |
|---|---|
| `make serve` | Previews the normal Hugo build at http://localhost:1313. |
| `make check` | Validates the site, builds it, and runs the leak and club checks. |
| `make access` | Regenerates the access settings from `site.yaml`. |
| `make snippet` | Prints the routing changes for the server owner. |

The Playwright tests in `testdata/club/test_feeds.py` and
`testdata/review/test_review.py` build temporary copies and intercept feed
requests. Fixture files belong under `testdata/club/fixtures/`, outside the
published site. The feed client rejects responses marked as fixtures.

## Editing and access

[AGENTS.md](AGENTS.md) covers confidentiality and access. Keep secrets,
private addresses and patient information out of the repository. Use
fictional details in the public demo. For an access change, edit
`site.yaml`, run `make access` and `make check`, and give the server owner
the output of `make snippet`. Keep confidential material out of newly
restricted sections until the server owner has applied the routing change.
[Deployment instructions](docs/DEPLOYING.md)

[Content guide](docs/CONTENT.md) · [Copy guide](docs/COPY.md) · [Site wording](STRINGS.md)
