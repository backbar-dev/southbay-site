# The home page's two feeds

The public export built by `scripts/public_demo.py` omits both feed URLs.
It links directly to Monitor and shows no server figures. The following
behaviour applies to builds configured to read a feed. Without JavaScript,
the page explains that the figures have not loaded and retains the link.

## The server's figures: Monitor's summary

`params.club.feeds.monitor` selects the public summary
`https://monitor.backbar.run/api/monitor/v1/summary` (`backbar.monitor.api/1`).
A browser reading it across origins needs permission from Monitor.
The existing `SITE_ORIGIN` is for the Backbar homepage. Keep that origin
in place. If the club site cannot read the summary, keep the direct link
and show that the figures are unavailable.

| Figure | From | When it has no value |
|---|---|---|
| Memory in use | `memory_total_mib` less `memory_available_mib` | Not measured |
| Processor in use | `cpu_busy_share`, with `cpu_cores` | Not measured |
| Disk in use | the first of `disks`, `used_gib` of `total_gib` | Not measured |
| Apps running | `apps_running` | Not measured |
| Average requests per second | `request_rate` in requests per second | Not measured |

A figure is shown only when its `status` is `measured` and it has a number.
The strip is out of date when Monitor's `snapshot.freshness.state` is `stale`,
or when the snapshot is older than `stale_after_seconds` by the reader's
clock, and it is unavailable when the state is `unavailable`, `data` is null,
or the request fails. An open page checks the deadline again when the
limit passes and when the page returns to view. It keeps the measured
figures with their dated warning. Reloading the page requests a new
summary.

The server strip's status time is the snapshot time. The request rate is an
average over its own `window_seconds`, ending at its own `measured_at`.
The site shows the known length and end time in Melbourne time, and says
when either is missing. It does not use the snapshot time as the window
end. Measured zero is shown as 0. Positive rates smaller than 0.0001 are
shown as “Less than 0.0001”. The site uses only `apps_running` for the app
count.

## The noticeboard: `backbar.noticeboard/1`

`params.club.feeds.noticeboard` is the Front desk's feed, which does not
exist yet; the setting stays empty until it does, and the noticeboard says
the front desk is not running. This is the shape the site reads, for the
Front desk's builder:

```json
{
  "schema": "backbar.noticeboard/1",
  "generated_at": "2026-12-07T09:45:00Z",
  "stale_after_seconds": 300,
  "counts": [
    {"name": "visitors_this_week", "value": 24, "scope": "current", "sampled_at": "2026-12-07T09:45:00Z"},
    {"name": "visits_all_time", "value": null, "scope": "lifetime", "reason": "…"}
  ],
  "events": [
    {"event": "booking.made", "tag": "7F2", "at": "2026-12-07T09:44:00Z", "resource": "dinghy"},
    {"event": "backup.verified", "at": "2026-12-07T09:30:00Z"}
  ]
}
```

- `counts[].name` is one of `visitors_this_week`, `bookings_today` and
  `visits_all_time`. The noticeboard ignores other names. The scope must be
  `current` for the first two counts and `lifetime` for `visits_all_time`.
  The value must be a whole number from 0 to 9,007,199,254,740,991, and
  `sampled_at` must give a valid sample time. When any of these checks
  fail, the noticeboard shows "Not counted". A measured zero with the
  correct scope and a valid sample time is shown as 0.
- `events[].event` is one of the fixed vocabulary the owner approved on
  7 December 2026 (backbar-dev/examples, docs/living-demo-roadmap.md,
  section 5): `booking.made`, `booking.cancelled`, `request.submitted`,
  `request.resolved`, `loan.made`, `access.refused`, `visit.started`,
  `backup.verified`, `update.applied` and `update.held`. Any other event is
  dropped.
- `tag` is three characters from `0-9A-F`, required for the six visitor
  events and ignored for the rest. An event with a missing or malformed tag
  is dropped.
- `resource` is used by the five events that can name one (bookings,
  requests and loans), and only when it is one of the approved keys:
  `dinghy`, `keelboat`, `clubroom`, `training_room`, `rescue_boat`,
  `boat_shed`, `ramp`, `buoyancy_aid`, `radio` and `sail`. Otherwise the
  event's resource-free line is shown.
- `at` is UTC, rounded to the minute. An event without a valid time is
  dropped. At most eight events are shown, in the order the feed gives.
- Every sentence on the noticeboard is the site's own (STRINGS.md). Nothing
  from the feed is shown except the tag, the time and the counts' numbers,
  and the script writes them as text.

## Fixtures

Fixture feeds live in `testdata/club/fixtures/`. The browser tests inject
matching responses into temporary builds through Playwright. The site refuses
feeds marked as fixtures on every host. The normal site
and public-only export are built without those test feed overrides.
