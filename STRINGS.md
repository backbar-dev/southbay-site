# South Bay site wording

The templates and content files are the source for visible copy. Use
Australian English and name the action in link and button labels.

## Pages and tasks

| Page | Source | Main wording |
|---|---|---|
| Search South Bay | `layouts/_partials/club/shortcuts.html` | Find a task or page, Reserve a dinghy, My reservations, Race-day timetable, Clubroom enquiry for a morning event, Clubroom enquiry with set-up time, Follow the repair of trolley 3 |
| Home | `layouts/home.html` | South Bay Sailing Club, Visit the Front desk, Reserve a dinghy, Bookings · No boat held, Plan a sail, Find a trolley, Requests · Morning, Clubroom enquiry, Print race times |
| Front desk | `layouts/_shortcodes/club-desk.html` | Weekend sailing, Reserve a dinghy, My reservations, Plan a sail without reserving, Find gear or report damage, Ask the club or read replies, Pack for the day, Quick starts |
| Dinghy gear checklist | `layouts/_shortcodes/club-pack.html` | Dinghy kit, My reservations, Find in Register, Clear ticks, Print checklist, Ask about missing gear |
| Brannock Point Regatta 2027 | `content/racing/regatta-2027/index.md`, `layouts/single.html`, `layouts/_partials/club/print-days.html` | Race days to print, First start, Plan regatta practice, Ask about race day, Print or save as PDF, Both days (TXT), No race days selected |

The app links follow the configured URLs. When at least one app is linked,
the home page and Front desk use the same notice from
`layouts/_partials/club/visit-note.html` before the tasks. “Everyone can see
what you enter. Use fictional details only. The demo resets every 12 hours.”

The footer reads “A fictional sailing club running on Backbar.” The race
page and the text handout take the first starts from
`assets/club/race-days.json`. The rest of the handout is in
`assets/club/visitor-handout.txt`.

## Normal Hugo build

Block supplies section access labels from `site.yaml`. The current site and
handbook are public. In a configuration with a restricted handbook, keep its
copy and internal page links out of public pages, search, feeds and the
sitemap. Server routing enforces access.

The normal home page includes “Around the club” and “The club's server”.
`layouts/home.html` supplies the headings and text before the panels load.
`assets/js/club.js` supplies loading, current, stale, empty and unavailable
messages as applicable. It also supplies the Monitor labels “Memory in use”,
“Processor in use”, “Disk in use”, “Apps running” and “Average requests per
second”. The feed contract and fixture behaviour are documented in
[docs/FEEDS.md](docs/FEEDS.md).

The noticeboard never displays names or text entered by visitors. The client
uses fixed sentences and resource labels, and renders validated tags, times
and counts as text. It rejects feed responses marked as fixtures.

### Noticeboard vocabulary

The event vocabulary below was approved on 7 December 2026. In these
examples, `7F2` stands for a validated visitor tag.

| Event | Line with a resource | Resource-free fallback |
|---|---|---|
| `booking.made` | Visitor 7F2 booked {resource}. | Visitor 7F2 made a booking. |
| `booking.cancelled` | Visitor 7F2 cancelled a booking for {resource}. | Visitor 7F2 cancelled a booking. |
| `request.submitted` | Visitor 7F2 reported a problem with {resource}. | Visitor 7F2 reported a problem. |
| `request.resolved` | Visitor 7F2 resolved a problem with {resource}. | Visitor 7F2 resolved a maintenance request. |
| `loan.made` | Visitor 7F2 borrowed {resource}. | Visitor 7F2 borrowed some equipment. |
| `access.refused` | | Visitor 7F2 tested a permission, and the club refused it. |
| `visit.started` | | A new visitor arrived at the club. |
| `backup.verified` | | Backbar verified the latest backup. |
| `update.applied` | | Backbar applied an update. |
| `update.held` | | Backbar held back an update that failed its checks. |

The wording for each resource key and count is defined in
`assets/js/club.js`.

## Public demonstration export

`scripts/public_demo.py` uses the same task and resource wording, includes
the allowlisted public content, and omits the noticeboard and Monitor panels.
