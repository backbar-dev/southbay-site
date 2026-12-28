{{- /* The service worker, served at /sw.js. It keeps a copy of the pages a
  device opens, so that they still open without a connection, following
  site.yaml's offline settings through data/site.json. It handles requests
  to this site only.

  A page that needs sign-in is saved only when the server says who it
  answered, in the X-Reader header: a person who signed in, or the organisation's
  network. It is never saved for an Emergency access card, and never when
  the header is missing. A saved copy of such a page is shown when the
  device is offline, or when the server asks the reader to sign in, for
  offline_days after it was saved. */ -}}
{{- $d := hugo.Data.site -}}
{{- $sections := dict -}}
{{- range $d.sections }}{{ $sections = merge $sections (dict .path (dict "access" .access "offline" .offline)) }}{{ end -}}
'use strict';
const BUILD = {{ now.Unix }};
const SITE = {{ dict "access" $d.access "offline" $d.offline "days" $d.offline_days "sections" $sections | jsonify | safeJS }};
{{ if site.Params.club.publicDemo -}}
// Retire the old articles once. Keep saved tasks across routine rebuilds.
const PAGES = 'hb-pages-club-tasks';
const ASSETS = 'hb-assets-club-tasks';
// South Bay publishes the checklist style and illustrations beside the pages.
const CLUB_ART = /^\/(?:handbook|racing)\/.+\.(?:css|webp)$/;
{{ if and hugo.IsProduction site.Params.search.enable -}}
{{- $index := resources.Get "json/search-data.json" | resources.ExecuteAsTemplate (printf "%s.search-data.json" .Language.Lang) . | minify | fingerprint -}}
const CLUB_INDEX = {{ $index.RelPermalink | jsonify | safeJS }};
{{ end -}}
{{ else -}}
const PAGES = 'hb-pages';
const ASSETS = 'hb-assets';
{{ end -}}
const DAY = 24 * 60 * 60 * 1000;
// Files every page loads, saved so that a saved page still shows properly.
const ASSET_RE = /^\/(?:css|js|brands|images)\/|^\/[a-z]{2}\.search\.min\.|^\/favicon|^\/apple-touch-icon/;

function sectionOf(path) {
  const first = path.split('/').filter(Boolean)[0] || '';
  return SITE.sections[first] || null;
}
function accessOf(path) {
  const s = sectionOf(path);
  return s ? s.access : SITE.access;
}
function savable(path) {
  const s = sectionOf(path);
  return SITE.offline && (!s || s.offline !== false);
}

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    {{ if site.Params.club.publicDemo -}}
    await Promise.all([caches.delete('hb-pages'), caches.delete('hb-assets')]);
    if (SITE.offline) await pruneClubAssets().catch(() => {});
    {{ end -}}
    if (!SITE.offline) {
      await caches.delete(PAGES);
      await caches.delete(ASSETS);
    }
    await self.clients.claim();
  })());
});

// Mark a page for the Handbook script: data-reader says who the server
// answered, data-saved-at when a saved copy was made.
async function marked(response, attrs) {
  const text = await response.text();
  const extra = Object.entries(attrs).map(([k, v]) => ` data-${k}="${String(v).replace(/[^a-z0-9]/gi, '')}"`).join('');
  const headers = new Headers(response.headers);
  headers.delete('Content-Length');
  return new Response(text.replace(/<html\b/i, '<html' + extra), { status: response.status, statusText: response.statusText, headers });
}

async function forgetGated() {
  const cache = await caches.open(PAGES);
  for (const req of await cache.keys()) {
    if (accessOf(new URL(req.url).pathname) !== 'public') await cache.delete(req);
  }
}

async function savedCopy(request, gated) {
  const cache = await caches.open(PAGES);
  const hit = await cache.match(request, { ignoreSearch: true });
  if (!hit) return null;
  const at = Number(hit.headers.get('X-Saved-At')) || 0;
  if (gated && Date.now() - at > SITE.days * DAY) {
    await cache.delete(request, { ignoreSearch: true });
    return null;
  }
  return marked(hit, { 'saved-at': at });
}

async function save(request, response, reader) {
  const headers = new Headers(response.headers);
  headers.set('X-Saved-At', String(Date.now()));
  if (reader) headers.set('X-Reader', reader);
  const body = await response.clone().arrayBuffer();
  const cache = await caches.open(PAGES);
  await cache.put(request.url.split('#')[0].split('?')[0], new Response(body, { status: 200, headers }));
}

// The page needs a connection and has not been saved on this device.
function notSaved() {
  return new Response(
    '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">' +
    '<title>Needs a connection</title><body><main><h1>Needs a connection</h1>' +
    '<p>This page has not been saved on this device, so it needs a connection.</p><p><a href="/">Home</a></p></main></body></html>',
    { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' } });
}

async function page(event) {
  const request = event.request;
  const path = new URL(request.url).pathname;
  const gated = accessOf(path) !== 'public';
  let response;
  try {
    response = await fetch(request);
  } catch (e) {
    return (await savedCopy(request, gated)) || notSaved();
  }
  // The gate answers a reader who is not signed in with a redirect to the
  // sign-in page; show the saved copy instead while it is recent enough.
  if (response.type === 'opaqueredirect' || (response.status >= 300 && response.status < 400)) {
    if (gated) {
      const copy = await savedCopy(request, true);
      if (copy) return copy;
    }
    return response;
  }
  if (!response.ok || !(response.headers.get('Content-Type') || '').includes('text/html')) return response;

  // Only the three values the gate sends count. Anything else, such as an
  // older gateway's unfilled placeholder, is treated as no header at all.
  const sent = gated ? (response.headers.get('X-Reader') || '') : '';
  const reader = /^(person|network|card)$/.test(sent) ? sent : '';
  if (reader === 'network' || reader === 'card') {
    // Someone other than a signed-in person is using this device: drop the
    // saved copies of pages that need sign-in.
    event.waitUntil(forgetGated());
  }
  if (savable(path) && (!gated || reader === 'person' || reader === 'network')) {
    event.waitUntil(save(request, response, reader));
  }
  return reader ? marked(response, { reader }) : response;
}

// A file with a content hash in its name never changes, so the saved copy
// is used first; any other file is fetched first and the saved copy is the
// fallback. A file the gate answered with the sign-in page is not saved.
const HASHED_RE = /\.[0-9a-f]{8,}\.[a-z0-9]+$|_hu_[0-9a-f]{12,16}/;
{{ if site.Params.club.publicDemo -}}
// Saved club pages can come from different builds. Their HTML names every
// versioned script, stylesheet and picture directly. Keep all those versions.
async function pruneClubAssets() {
  const assets = await caches.open(ASSETS);
  const keys = await assets.keys();
  const pages = await caches.open(PAGES);
  const copies = await pages.matchAll();
  const html = await Promise.all(copies.map(copy => copy.text()));
  for (const key of keys) {
    const path = new URL(key.url).pathname;
    if (HASHED_RE.test(path) && !html.some(page => page.includes(path))) {
      await assets.delete(key);
    }
  }
}
{{ end -}}
async function asset(event) {
  const cache = await caches.open(ASSETS);
  const hashed = HASHED_RE.test(new URL(event.request.url).pathname);
  if (hashed) {
    const hit = await cache.match(event.request);
    if (hit) return hit;
  }
  try {
    const response = await fetch(event.request);
    if (response.ok && response.type === 'basic' && !response.redirected) {
      event.waitUntil(cache.put(event.request, response.clone()));
    }
    return response;
  } catch (e) {
    const hit = await cache.match(event.request);
    if (hit) return hit;
    throw e;
  }
}

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/admin')) return;
  if (request.mode === 'navigate') {
    event.respondWith(page(event));
  {{ if site.Params.club.publicDemo -}}
  {{ if and hugo.IsProduction site.Params.search.enable -}}
  } else if (url.pathname !== CLUB_INDEX && /^\/en\.search-data\.min\.[a-f0-9]{64}\.json$/.test(url.pathname)) {
    // An already open tab can still ask for the old public task index.
    event.respondWith(fetch(CLUB_INDEX));
  {{ end -}}
  } else if (CLUB_ART.test(url.pathname) && savable(url.pathname) && accessOf(url.pathname) === 'public') {
    event.respondWith(asset(event));
  {{ end -}}
  } else if (SITE.offline && ASSET_RE.test(url.pathname)) {
    event.respondWith(asset(event));
  }
});

self.addEventListener('message', (event) => {
  if (event.origin && event.origin !== self.location.origin) return;
  if (event.data && event.data.type === 'forget-gated') event.waitUntil(forgetGated());
});
// Build {{ now.Format "2006-01-02T15:04:05Z07:00" }}; a new build replaces this worker.
