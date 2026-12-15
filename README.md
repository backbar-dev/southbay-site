# South Bay Sailing Club

Read the [Backbar engineering handbook](https://github.com/backbar-dev/engineering) for the shared workflow. With [Induction](https://github.com/backbar-dev/cli) installed, run `backbar guide site` and `backbar guide engineering`.

This site is built from
[Block](https://github.com/backbar-dev/block)
and served by the department's server. `site.yaml` records its address and
who may read each part of it.

South Bay Sailing Club is the fictional club in Backbar's living
demonstration, at https://southbay.backbar.run/. The club, its members and its
records are invented, and every address is at `example.invalid`. The site is
public, apart from the members' handbook (`content/handbook/`), which only a
member who has signed in may read. There is no content editor: the
demonstration shows the site's real edit history instead.

- `layouts/home.html`, `assets/css/club.css` and `assets/js/club.js` make the
  club's home page: the season, the noticeboard, the fleet, the news and the
  strip of the server's figures. `docs/FEEDS.md` describes the two feeds.
- `fixtures/` holds fixture feeds for a local preview only. Its README says
  how they are kept from ever being shown as live. Run `make preview` to see
  the home page with them, at http://localhost:1414/.
- `scripts/club_check.py` runs in `make check`, and
  `testdata/club/test_feeds.py` tests the noticeboard and the strip in a
  browser (it needs Playwright).
- `STRINGS.md` lists every visible string, for the owner's approval. The
  site is not deployed until the owner approves it.

## Local tools

With mise installed, run these commands in the checkout.

```sh
mise install
mise run setup
mise exec -- make check
```

Setup installs PyYAML in the local virtual environment and checks the
tool versions. Run `mise exec -- make doctor` to repeat the checks offline.
If you manage the tools yourself, run `make doctor` to compare your
versions with the project pins. The report goes to `doctor.json`.

## Editing

Open this repository with your assistant, which follows `AGENTS.md`, and
run `make check` before every commit.

`docs/CONTENT.md` explains how pages, sections and images work, and
`docs/COPY.md` describes the site's writing style.

## Everyday commands

| Command | What it does |
|---|---|
| `make serve` | Shows the site at http://localhost:1313 and rebuilds it as you edit. |
| `make check` | Runs everything CI runs. |
| `make access` | Rewrites the settings that follow from `site.yaml`. |
| `make snippet` | Prints what the server owner adds to the server. |

## Changing who may read a section

Change `site.yaml`, run `make access` and `make check`, then send the output
of `make snippet` to the server owner. `docs/DEPLOYING.md` explains why a
section that has become protected should hold nothing confidential until
the server owner has applied the change. AGENTS.md explains when a section
should be emergency, open to break-glass cards.

## Read-only public demonstration

Use the pinned extended Hugo and run `make check` first. Run
`python3 scripts/public_demo.py /path/to/new-output` to render only the public
sections, the home page and the visit information. Use `--clock` with an
ISO 8601 timestamp to reproduce the service worker. Only use output from a
successful run. The ordinary site build includes the signed-in handbook and
requires the server's access rules.

The demonstration leaves the Front desk closed and links directly to Monitor.
It does not load either feed. The normal build retains the configured feeds.
