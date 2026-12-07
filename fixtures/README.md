# Fixtures: not live data

Everything in this folder is **fixture data**, written by hand so that the
home page's noticeboard and the strip of the server's figures can be
previewed before the club's Front desk and Observatory serve the real feeds.
No figure here was measured, and no visitor did any of these things.

- `noticeboard.json` follows the Front desk's planned feed,
  `backbar.noticeboard/1` (docs/FEEDS.md).
- `monitor-summary.json` follows Monitor's public summary,
  `backbar.monitor.api/1`, with figures copied in shape from Monitor's own
  test snapshot.

Each file says `"fixture": true` at its top level. Three things keep a
fixture from ever being shown as live:

1. Hugo never publishes this folder: it is not under `static/` or `content/`,
   and `make check` fails if any built file contains a fixture.
2. The site's production settings (`hugo.toml`, `[params.club.feeds]`) point
   only at the real feeds.
3. `assets/js/club.js` refuses any feed marked as a fixture unless the page
   is a preview on this computer (localhost), and there shows it under a
   notice that it is fixture data.

`make preview` builds the site with `--environment preview`
(`config/preview/hugo.toml`), copies these files beside the build, moves
their times to now, and serves it at http://localhost:1414/. See
`scripts/preview.py` for the stale, unavailable and empty states.
