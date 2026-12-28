/* South Bay Sailing Club: the noticeboard and the strip of the server's
   figures on the home page.

   Each section is drawn by the server in the state a reader without
   JavaScript sees. This script fetches the section's feed and shows it, or
   says honestly why it cannot: loading, out of date, or unavailable. The
   rules it keeps:

   - Missing is never zero. A count or a figure without a value is shown as
     "Not counted" or "Not measured", never as 0.
   - Stale is never current. A feed older than its limit is shown with its
     age and the edge strip that means "outside normal".
   - Nothing a visitor typed reaches the page. An event is shown only when
     its name is in the fixed vocabulary below, its tag is three capital
     letters or digits and its resource is one of the club's own words; every
     sentence is the site's own, and is written with textContent.
   - Feeds marked as fixtures are refused on every host.

   Every visible string is listed in STRINGS.md for the owner's approval. */
(function () {
  "use strict";

  var ZONE = "Australia/Melbourne";
  var TIMEOUT_MS = 8000;

  // The noticeboard's fixed vocabulary, approved by the owner on 7 December
  // 2026 (backbar-dev/examples, docs/living-demo-roadmap.md, section 5): each
  // visitor event has a line that names the resource and a resource-free
  // fallback, used when the event carries no key or a key not in this list.
  var RESOURCES = {
    "dinghy": "a dinghy",
    "keelboat": "the keelboat",
    "clubroom": "the clubroom",
    "training_room": "the training room",
    "rescue_boat": "a rescue boat",
    "boat_shed": "the boat shed",
    "ramp": "the launching ramp",
    "buoyancy_aid": "a buoyancy aid",
    "radio": "a marine radio",
    "sail": "a training sail"
  };
  var EVENTS = {
    "booking.made": function (tag, res) {
      return res ? "Visitor " + tag + " booked " + res + "." : "Visitor " + tag + " made a booking.";
    },
    "booking.cancelled": function (tag, res) {
      return res ? "Visitor " + tag + " cancelled a booking for " + res + "." : "Visitor " + tag + " cancelled a booking.";
    },
    "request.submitted": function (tag, res) {
      return res ? "Visitor " + tag + " reported a problem with " + res + "." : "Visitor " + tag + " reported a problem.";
    },
    "request.resolved": function (tag, res) {
      return res ? "Visitor " + tag + " resolved a problem with " + res + "." : "Visitor " + tag + " resolved a maintenance request.";
    },
    "loan.made": function (tag, res) {
      return res ? "Visitor " + tag + " borrowed " + res + "." : "Visitor " + tag + " borrowed some equipment.";
    },
    "access.refused": function (tag) { return "Visitor " + tag + " tested a permission, and the club refused it."; },
    "visit.started": function () { return "A new visitor arrived at the club."; },
    "backup.verified": function () { return "Backbar verified the latest backup."; },
    "update.applied": function () { return "Backbar applied an update."; },
    "update.held": function () { return "Backbar held back an update that failed its checks."; }
  };
  var NAMES_RESOURCE = { "booking.made": 1, "booking.cancelled": 1, "request.submitted": 1, "request.resolved": 1, "loan.made": 1 };
  var TAGGED = { "booking.made": 1, "booking.cancelled": 1, "request.submitted": 1, "request.resolved": 1, "loan.made": 1, "access.refused": 1 };
  var COUNTS = {
    "visitors_this_week": { label: "Visitors this week", scope: "current" },
    "bookings_today": { label: "Bookings made today", scope: "current" },
    "visits_all_time": { label: "Visits since the club opened", scope: "lifetime" }
  };
  var MAX_EVENTS = 8;
  // A feed cannot stretch its own lifetime beyond these, and a time more
  // than two minutes ahead of the reader's clock is not believed.
  var MAX_STALE_NOTICEBOARD = 3600;
  var MAX_STALE_MONITOR = 600;
  var FUTURE_SLACK_MS = 120000;

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function icon(name) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "i");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    var use = document.createElementNS(ns, "use");
    use.setAttribute("href", "/icons/club-icons.svg" + "#i-" + name);
    svg.appendChild(use);
    return svg;
  }

  function parseTime(s) {
    if (typeof s !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\.\d+)?Z$/.test(s)) return null;
    var t = Date.parse(s);
    if (isNaN(t) || t > Date.now() + FUTURE_SLACK_MS) return null;
    return t;
  }

  function staleLimit(v, fallback, cap) {
    return typeof v === "number" && isFinite(v) && v > 0 ? Math.min(v, cap) : fallback;
  }

  function clock(t) {
    try {
      return new Intl.DateTimeFormat("en-AU", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: ZONE })
        .format(new Date(t)).replace(/\s+/g, " ").toLowerCase();
    } catch (e) {
      return new Date(t).toISOString().slice(11, 16) + " UTC";
    }
  }

  function minutesAgo(t) {
    var m = Math.max(0, Math.round((Date.now() - t) / 60000));
    if (m < 1) return "less than a minute ago";
    if (m === 1) return "1 minute ago";
    if (m < 120) return m + " minutes ago";
    var h = Math.round(m / 60);
    return h + " hours ago";
  }

  function number(n, digits) {
    return n.toLocaleString("en-AU", { maximumFractionDigits: digits || 0 });
  }

  // The state line under a section's heading: a symbol, a sentence, and a
  // data-state the style sheet reads to draw the edge strip.
  function setState(section, state, sentence, sym) {
    var box = section.querySelector(".sb-state");
    box.textContent = "";
    var p = el("p", "sb-state-text");
    p.setAttribute("data-state", state);
    if (sym) p.appendChild(icon(sym));
    p.appendChild(el("span", "", sentence));
    box.appendChild(p);
    section.setAttribute("data-state", state);
  }

  function fetchJSON(url) {
    var ctl = "AbortController" in window ? new AbortController() : null;
    var timer = ctl ? setTimeout(function () { ctl.abort(); }, TIMEOUT_MS) : null;
    return fetch(url, { credentials: "omit", cache: "no-cache", redirect: "error", signal: ctl ? ctl.signal : undefined })
      .then(function (r) {
        if (timer) clearTimeout(timer);
        if (!r.ok) throw new Error("status " + r.status);
        return r.json();
      });
  }

  // Any value of "fixture" other than false or null marks a fixture.
  function isFixture(data) {
    return !!data && typeof data === "object" && Object.prototype.hasOwnProperty.call(data, "fixture") &&
      data.fixture !== false && data.fixture !== null;
  }

  // ---- The noticeboard ---------------------------------------------------

  function eventSentence(ev) {
    if (!ev || typeof ev !== "object") return null;
    var name = ev.event;
    if (typeof name !== "string" || !Object.prototype.hasOwnProperty.call(EVENTS, name)) return null;
    var tag = null;
    if (TAGGED[name]) {
      if (typeof ev.tag !== "string" || !/^[0-9A-F]{3}$/.test(ev.tag)) return null;
      tag = ev.tag;
    }
    var res = null;
    if (NAMES_RESOURCE[name] && typeof ev.resource === "string" && Object.prototype.hasOwnProperty.call(RESOURCES, ev.resource)) {
      res = RESOURCES[ev.resource];
    }
    return EVENTS[name](tag, res);
  }

  function drawNoticeboard(section, data) {
    var gen = parseTime(data && data.generated_at);
    if (!data || data.schema !== "backbar.noticeboard/1" || gen === null) {
      return unavailable(section, "noticeboard");
    }
    var limit = staleLimit(data.stale_after_seconds, 300, MAX_STALE_NOTICEBOARD);
    var stale = Date.now() - gen > limit * 1000;

    var counts = section.querySelector(".sb-counts");
    counts.textContent = "";
    (Array.isArray(data.counts) ? data.counts : []).forEach(function (c) {
      if (!c || !Object.prototype.hasOwnProperty.call(COUNTS, c.name)) return;
      var count = COUNTS[c.name];
      var div = el("div");
      div.appendChild(el("dt", "", count.label));
      var at = parseTime(c.sampled_at);
      var dd = el("dd");
      if (c.scope === count.scope && Number.isSafeInteger(c.value) && c.value >= 0 && at !== null) {
        dd.appendChild(el("span", "sb-value", c.value === 0 ? "0" : number(c.value)));
        dd.appendChild(el("span", "sb-small", count.scope === "lifetime"
          ? "Counted since the club opened, at " + clock(at) + "."
          : "Counted at " + clock(at) + "."));
      } else {
        dd.appendChild(el("span", "sb-value sb-missing", "Not counted"));
      }
      div.appendChild(dd);
      counts.appendChild(div);
    });
    counts.hidden = counts.children.length === 0;

    var list = section.querySelector(".sb-events");
    list.textContent = "";
    var shown = 0;
    (Array.isArray(data.events) ? data.events : []).forEach(function (ev) {
      if (shown >= MAX_EVENTS) return;
      var at = parseTime(ev && ev.at);
      var text = eventSentence(ev);
      if (text === null || at === null) return;
      var li = el("li");
      var time = el("time", "sb-date", clock(at));
      time.setAttribute("datetime", new Date(at).toISOString());
      li.appendChild(time);
      li.appendChild(el("span", "", text));
      list.appendChild(li);
      shown++;
    });
    list.hidden = shown === 0;

    if (stale) {
      setState(section, "stale", "The noticeboard was last updated at " + clock(gen) + ", " + minutesAgo(gen) + ", so it may be out of date.", "clock");
    } else if (shown === 0) {
      setState(section, "empty", "Nobody has done anything at the club recently. New visits will be listed here.", "circle-minus");
    } else {
      setState(section, "current", "The noticeboard was updated at " + clock(gen) + ".", "circle-check");
    }
  }

  // ---- The server's figures (Monitor's summary) --------------------------

  // A figure is shown only when it was measured and is possible: a number,
  // never negative.
  function measured(f) {
    return f && f.status === "measured" && typeof f.value === "number" && isFinite(f.value) && f.value >= 0 ? f.value : null;
  }

  function figure(list, label, value, note) {
    var div = el("div");
    div.appendChild(el("dt", "", label));
    var dd = el("dd");
    if (value === null) {
      dd.appendChild(el("span", "sb-value sb-missing", "Not measured"));
    } else {
      dd.appendChild(el("span", "sb-value", value));
      if (note) dd.appendChild(el("span", "sb-small", note));
    }
    div.appendChild(dd);
    list.appendChild(div);
  }

  function windowLength(seconds) {
    if (!Number.isSafeInteger(seconds) || seconds <= 0) return null;
    var unit = "second";
    if (seconds % 3600 === 0) {
      seconds /= 3600;
      unit = "hour";
    } else if (seconds % 60 === 0) {
      seconds /= 60;
      unit = "minute";
    }
    return number(seconds) + " " + unit + (seconds === 1 ? "" : "s");
  }

  function windowEnd(t) {
    var date = new Date(t);
    var options = { year: "numeric", month: "long", day: "numeric", hour: "numeric",
      minute: "2-digit", hour12: true, timeZone: ZONE, timeZoneName: "short" };
    if (date.getUTCSeconds()) options.second = "2-digit";
    return new Intl.DateTimeFormat("en-AU", options).format(date).replace(/\s+/g, " ");
  }

  function requestRate(list, metric) {
    var label = "Average requests per second";
    var rate = measured(metric);
    if (rate === null || metric.unit !== "requests per second") {
      figure(list, label, null);
      return;
    }

    var length = windowLength(metric.window_seconds);
    var end = parseTime(metric.measured_at);
    var note;
    if (length && end !== null) {
      note = "Average over " + length + " ending " + windowEnd(end) + ".";
    } else if (length) {
      note = "Average over " + length + ". Monitor did not report when the window ended.";
    } else if (end !== null) {
      note = "The measurement window ended " + windowEnd(end) + ". Monitor did not report its length.";
    } else {
      note = "Monitor did not report the measurement window.";
    }

    // Preserve measured zero and keep a small positive rate distinct from it.
    var value = rate > 0 && rate < 0.0001 ? "Less than 0.0001" : number(rate || 0, rate < 1 ? 4 : 1);
    figure(list, label, value, note);
  }

  function drawMonitor(section, ans) {
    if (!ans || ans.schema !== "backbar.monitor.api/1" || !ans.snapshot || !ans.snapshot.freshness) {
      return unavailable(section, "monitor");
    }
    var fr = ans.snapshot.freshness;
    var d = ans.data;
    if (fr.state === "unavailable" || !d) return unavailable(section, "monitor");
    var gen = parseTime(d.generated_at || fr.generated_at);
    if (gen === null) return unavailable(section, "monitor");
    var limit = staleLimit(fr.stale_after_seconds, 90, MAX_STALE_MONITOR);
    var stale = fr.state === "stale" || Date.now() - gen > limit * 1000;

    var list = section.querySelector(".sb-figures");
    list.textContent = "";
    var total = measured(d.memory_total_mib), avail = measured(d.memory_available_mib);
    figure(list, "Memory in use", total !== null && avail !== null && avail <= total
      ? number(total - avail) + " MiB of " + number(total) + " MiB" : null);
    var cpu = measured(d.cpu_busy_share), cores = measured(d.cpu_cores);
    if (cpu !== null && cpu > 1) cpu = null;
    figure(list, "Processor in use", cpu !== null ? number(cpu * 100) + "%" : null,
      cpu !== null && cores !== null ? "Across " + number(cores) + (cores === 1 ? " core." : " cores.") : "");
    var disk = Array.isArray(d.disks) && d.disks.length ? d.disks[0] : null;
    var used = disk && measured(disk.used_gib), size = disk && measured(disk.total_gib);
    figure(list, "Disk in use", used !== null && used !== undefined && size !== null && size !== undefined && used <= size
      ? number(used, 1) + " GiB of " + number(size, 1) + " GiB" : null);
    var apps = measured(d.apps_running);
    figure(list, "Apps running", apps !== null ? number(apps) : null);
    requestRate(list, d.request_rate);
    list.hidden = false;

    if (stale) {
      setState(section, "stale", "Monitor recorded this snapshot at " + clock(gen) + ", " + minutesAgo(gen) + ", so these figures may be out of date.", "clock");
    } else {
      setState(section, "current", "Monitor recorded this snapshot at " + clock(gen) + ".", "circle-check");
    }
  }

  function unavailable(section, kind) {
    var list = section.querySelector(kind === "monitor" ? ".sb-figures" : ".sb-events");
    list.hidden = true;
    list.textContent = "";
    var counts = section.querySelector(".sb-counts");
    if (counts) { counts.hidden = true; counts.textContent = ""; }
    setState(section, "unavailable", kind === "monitor"
      ? "Monitor's figures cannot be read at the moment, so none are shown."
      : "The noticeboard cannot be read at the moment, so nothing is shown.", "circle-alert");
  }

  function load(section) {
    var src = section.getAttribute("data-src");
    var kind = section.getAttribute("data-club-feed");
    if (!src) return;
    setState(section, "loading", kind === "monitor" ? "Loading the server's figures." : "Loading the noticeboard.", "hourglass");
    fetchJSON(src).then(function (data) {
      if (isFixture(data)) return unavailable(section, kind);
      if (kind === "monitor") drawMonitor(section, data); else drawNoticeboard(section, data);
    }).catch(function () { unavailable(section, kind); });
  }

  // Remember only the ticked items in this tab while a member visits another app.
  function rememberTicks(group, key) {
    var items = Array.from(group.querySelectorAll('input[type="checkbox"]'));
    var output = group.querySelector("output");
    var print = group.querySelector(".hb-print");
    function paint() {
      var picked = items.filter(function (item) { return item.checked; });
      if (output) output.textContent = picked.length + " of " + items.length + " packed";
      else print.disabled = !picked.length;
      return picked;
    }
    function save() {
      var values = paint().map(function (item) { return item.value; });
      try { sessionStorage.setItem(key, JSON.stringify(values)); }
      catch (_) { /* Both lists also work without storage. */ }
    }
    function restore() {
      try {
        var saved = JSON.parse(sessionStorage.getItem(key));
        if (Array.isArray(saved)) items.forEach(function (item) { item.checked = saved.includes(item.value); });
      } catch (_) {}
      paint();
    }
    // Back may restore an older copy of the page after a later visit.
    window.addEventListener("pageshow", restore);
    group.addEventListener("change", save);
    group.addEventListener("reset", function () { requestAnimationFrame(save); });
    print.hidden = false;
    restore();
  }

  function start() {
    var kit = document.querySelector(".sb-pack");
    if (kit) rememberTicks(kit, "southbay-kit-1");
    var days = document.querySelector(".sb-race-days");
    if (days) rememberTicks(days, "southbay-days-" + days.querySelector("input").value);
    var home = document.querySelector(".sb-home");
    var header = document.querySelector(".hb-header");
    if (home && header && "ResizeObserver" in window) {
      var setHeaderHeight = function () {
        home.style.setProperty("--sb-header-height", header.offsetHeight + "px");
      };
      setHeaderHeight();
      new ResizeObserver(setHeaderHeight).observe(header);
    }
    Array.prototype.forEach.call(document.querySelectorAll("[data-club-feed]"), load);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
