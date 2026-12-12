# South Bay Sailing Club

This site is built from
[vps-static-site-template](https://github.com/uppertoe/vps-static-site-template)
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
- `scripts/club_check.py` runs in `make check`. The browser tests in
  `testdata/club/test_feeds.py` and `testdata/review/test_review.py` use
  temporary builds and intercept fixture responses in Playwright.
- `STRINGS.md` lists every visible string, for the owner's approval. The
  site is not deployed until the owner approves it.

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


## Requests in the members’ handbook

Links are off by default. For a private build with a working Requests installation
and a gateway protecting the Handbook, set `HUGO_PARAMS_CLUB_REQUESTSORIGIN` to
the installation’s HTTPS origin on its `requests.` subdomain. Omit the trailing
slash and path. Check that members can sign in there before enabling the links.

The Handbook links directly to `/requests/new`. Requests controls access and
handles submission. The link carries no member or incident details. The public
demo export excludes the Handbook even when the variable is set.

Run `python3 -m unittest testdata.club.test_requests` to check the rendered links.

## Read-only public demonstration

Use the pinned extended Hugo and run `make check` first. Run
`python3 scripts/public_demo.py /path/to/new-output` to render only the public
sections, the home page and the visit information. Use `--clock` with an
ISO 8601 timestamp to reproduce the service worker. Only use output from a
successful run. The ordinary site build includes the signed-in handbook and
requires the server's access rules.

The demonstration leaves the Front desk closed and links directly to Monitor.
It does not load either feed. The normal build retains the configured feeds.
