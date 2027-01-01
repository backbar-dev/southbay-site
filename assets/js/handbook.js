// The Handbook layout's script: moving around a page, search as you type,
// the task drawer, and saving pages for offline use. It loads from the site
// itself, deferred, and sets no inline style or script, so it runs under a
// strict Content Security Policy. Every animation stops when the reader
// asks for reduced motion.
(function () {
  'use strict';

  var root = document.documentElement;
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  var RECENT_KEY = 'hb-recent';
  var FORGOT_KEY = 'hb-forgot-at';
  var RECENT_MAX = 8;

  function $(sel, el) { return (el || document).querySelector(sel); }
  function $$(sel, el) { return Array.prototype.slice.call((el || document).querySelectorAll(sel)); }

  // Toast --------------------------------------------------------------------
  var toastTimer;
  function toast(text) {
    var t = $('.hb-toast');
    if (!t) return;
    t.textContent = text;
    t.classList.add('hb-show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove('hb-show'); }, 1800);
  }

  function copy(text) {
    var done = function () { toast('Link copied'); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () {});
    }
  }

  // Header, progress and back to top ------------------------------------------
  var header = $('.hb-header');
  if (root.dataset.section && header && typeof ResizeObserver !== 'undefined') {
    var measureHeader = function () {
      root.style.setProperty('--sb-section-header-height', Math.ceil(header.getBoundingClientRect().height) + 'px');
    };
    measureHeader();
    new ResizeObserver(measureHeader).observe(header);
  }
  var progress = $('.hb-progress');
  var bar = progress && $('span', progress);
  var top = $('.hb-top');
  var ticking = false;

  function onScroll() {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(function () {
      ticking = false;
      var y = window.scrollY;
      var screen = window.innerHeight;
      var height = document.documentElement.scrollHeight;
      root.classList.toggle('hb-compact', y > 40);
      if (top) top.hidden = y < screen * 2;
      // The progress bar shows only on pages longer than about three screens.
      if (progress) {
        var long = root.dataset.kind === 'page' && height > screen * 3;
        progress.hidden = !long;
        if (long && bar) bar.style.transform = 'scaleX(' + Math.min(1, y / (height - screen)) + ')';
      }
    });
  }
  window.addEventListener('scroll', onScroll, { passive: true });
  if (top) {
    top.addEventListener('click', function () {
      window.scrollTo({ top: 0, behavior: reduced.matches ? 'auto' : 'smooth' });
      var skip = $('#content');
      if (skip) { skip.setAttribute('tabindex', '-1'); skip.focus({ preventScroll: true }); }
    });
  }

  // The theme puts a heading's id on an anchor inside it.
  // idOf and headingOf move between the heading and the anchor.
  function idOf(h) { var a = h.id ? h : h.querySelector('[id]'); return a ? a.id : ''; }
  function headingOf(id) {
    var el = id && document.getElementById(id);
    return el ? (el.closest('h1, h2, h3, h4') || el) : null;
  }

  // Landing highlight on the heading a link points to --------------------------
  function land() {
    if (!location.hash) return;
    var id;
    try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { return; }
    var el = headingOf(id);
    if (!el || !/^H[2-4]$/.test(el.tagName)) return;
    el.classList.add('hb-landed');
    setTimeout(function () { el.classList.remove('hb-landed'); }, 1100);
  }
  window.addEventListener('hashchange', land);

  // Copy a link to a heading or the page ----------------------------------------
  var days = $('.sb-race-days');
  $$('.hb-main .content h2, .hb-main .content h3').forEach(function (h) {
    if (h.closest('.hb-facts')) return;
    var id = idOf(h);
    if (!id) return;
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'hb-anchor';
    b.textContent = days ? 'Copy link' : '#';
    b.setAttribute('aria-label', days ? 'Copy link to ' + h.textContent.trim() : 'Copy a link to this section');
    b.addEventListener('click', function () {
      var url = location.origin + location.pathname + '#' + id;
      history.replaceState(null, '', '#' + id);
      copy(url);
    });
    h.appendChild(b);
  });
  var copyPage = $('.hb-copy-page');
  if (copyPage) copyPage.addEventListener('click', function () { copy(location.origin + location.pathname); });
  var print = $('.hb-print');
  if (print) {
    print.addEventListener('click', function () { window.print(); });
    print.hidden = false;
  }

  // The dialog keeps keyboard focus inside and returns it to the opener.
  var menu = $('#hb-menu');
  var menuButton = $('.hb-menu-button');
  function openMenu() {
    if (!menu || menu.open) return;
    menu.showModal();
    menuButton.setAttribute('aria-expanded', 'true');
    menu.scrollTop = 0;
    markSaved();
  }
  if (menu && menuButton) {
    menuButton.addEventListener('click', openMenu);
    menu.addEventListener('close', function () {
      if (!menu.open) menuButton.setAttribute('aria-expanded', 'false');
    });
    menu.addEventListener('click', function (e) {
      // Also close on ordinary links within this page, before the browser
      // scrolls to a fragment. Modified clicks leave this tab alone.
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      if (e.target.closest('a, .hb-menu-close') ||
          (e.target === menu && e.clientX < menu.getBoundingClientRect().left)) menu.close();
    });
    document.addEventListener('keydown', function (e) {
      if (e.isComposing || e.defaultPrevented) return;
      if (e.key === 'Escape' && menu.open) {
        e.preventDefault();
        menu.close();
      }
      if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      e.preventDefault();
      openMenu();
    });
  }

  // Match configured tasks first. An index hit can point at a whole section
  // containing several unrelated actions, or be unavailable offline.
  $$('.hb-search').forEach(function (box) {
    var input = $('.hb-search-input', box);
    var list = $('.hb-results', box);
    var shortcuts = $$('.sb-shortcuts a', menu);
    var pages = shortcuts.filter(function (link) { return link.hasAttribute('data-page'); });
    var seq = 0;
    var active = -1;

    function clear() {
      seq++;
      active = -1;
      list.hidden = true;
      list.replaceChildren();
      input.setAttribute('aria-expanded', 'false');
      input.removeAttribute('aria-activedescendant');
    }
    function select(i) {
      var items = $$('li[role="option"]', list);
      items.forEach(function (li, n) { li.setAttribute('aria-selected', n === i ? 'true' : 'false'); });
      active = i;
      if (items[i]) {
        input.setAttribute('aria-activedescendant', items[i].id);
        items[i].scrollIntoView({ block: 'nearest' });
      }
    }
    function pageLink(group) {
      var match = group.matches[0] || {};
      var link = document.createElement('a');
      link.href = match.route || group.route;
      var title = document.createElement('span');
      title.textContent = group.title;
      link.appendChild(title);
      if (match.title && match.title !== group.title) {
        var detail = document.createElement('small');
        detail.textContent = match.title;
        link.appendChild(detail);
      }
      return link;
    }
    function show(links, empty) {
      if (!links.length) {
        var none = document.createElement('li');
        none.setAttribute('role', 'status');
        none.textContent = empty;
        list.appendChild(none);
      }
      links.forEach(function (link, i) {
        var li = document.createElement('li');
        li.setAttribute('role', 'option');
        li.id = input.id + '-opt-' + i;
        link.hidden = false;
        li.appendChild(link);
        list.appendChild(li);
      });
      list.hidden = false;
      input.setAttribute('aria-expanded', 'true');
    }
    input.addEventListener('input', function () {
      clear();
      var q = input.value.trim();
      if (!q) return;
      var words = q.toLowerCase().split(/\s+/);
      var empty = 'No task or page matches. Try a shorter word.';
      function containsWords(text) {
        text = text.toLowerCase();
        return words.every(function (word) { return text.includes(word); });
      }
      var matches = shortcuts.filter(function (link) {
        return containsWords(link.textContent + ' ' + (link.dataset.terms || ''));
      });
      // “Book a sail” describes a task. Give the verb priority over
      // the partial match in the app name “Bookings”.
      if (words.includes('book')) {
        var task = matches.find(function (link) {
          return (link.dataset.terms || '').split(' ').includes('book');
        });
        if (task) matches = [task].concat(matches.filter(function (link) { return link !== task; }));
      }
      if (!matches.length && pages.length) {
        matches = pages.filter(function (link) { return containsWords(link.dataset.page); });
      }
      if (matches.length || pages.length) {
        show(matches.map(function (link) { return link.cloneNode(true); }), empty);
        return;
      }
      var mine = seq;
      var unavailable = 'Page search needs a connection.';
      if (!window.hextraSearch) { show([], unavailable); return; }
      window.hextraSearch.search(q).then(function (groups) {
        if (mine === seq) show(groups.slice(0, 8).map(pageLink), empty);
      }, function () { if (mine === seq) show([], unavailable); });
    });
    input.addEventListener('keydown', function (e) {
      if (e.isComposing) return;
      var links = $$('li a', list);
      if (!links.length) return;
      if (e.key === 'ArrowDown') { e.preventDefault(); select((active + 1) % links.length); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); select(active < 0 ? links.length - 1 : (active - 1 + links.length) % links.length); }
      else if (e.key === 'Enter') {
        e.preventDefault();
        links[Math.max(0, active)].click();
      }
    });
    menu.addEventListener('close', function () {
      if (menu.open) return;
      input.value = '';
      clear();
    });
  });

  // Recently viewed -------------------------------------------------------------
  // Kept on this device only, and only for a person who has signed in: the
  // service worker marks a page that the server answered for a person with
  // data-reader="person". A page opened through the organisation's network or an
  // access card is never recorded, and opening one clears the list, because
  // the device is then being used by someone else.
  function readRecent() {
    try {
      var entries = JSON.parse(localStorage.getItem(RECENT_KEY));
      if (!Array.isArray(entries)) return [];
      return entries.filter(function (r) {
        // Only paths this site records. Browsers also treat a backslash as a slash.
        return r && typeof r.title === 'string' && typeof r.path === 'string' &&
          r.path.startsWith('/') && !r.path.startsWith('//') && !/[\\\x00-\x20]/.test(r.path);
      }).slice(0, RECENT_MAX);
    } catch (e) { return []; }
  }
  function clearRecent() {
    try { localStorage.removeItem(RECENT_KEY); } catch (e) {}
  }
  function forgetSaved() {
    clearRecent();
    if (navigator.serviceWorker && navigator.serviceWorker.controller) {
      navigator.serviceWorker.controller.postMessage({ type: 'forget-gated' });
    }
  }
  var reader = root.dataset.reader;
  // The gateway writes vps_signed_out=<unix seconds> when a session ends.
  // A gateway that prefixes its cookies sets the mark under TLS as
  // __Secure-vps_signed_out, and for a time under both names.
  // The cookie lasts 30 days, so act once per ending: forget what was saved
  // before that time, remember that it was done, and carry on as usual.
  // Another site on the domain could plant an older copy of the cookie
  // beside the gateway's, so the latest of every copy, under either name,
  // counts.
  var endedAt = 0, ended, endedRe = /(?:^|;\s*)(?:__Secure-)?vps_signed_out=(\d+)/g;
  while ((ended = endedRe.exec(document.cookie))) {
    endedAt = Math.max(endedAt, parseInt(ended[1], 10) || 0);
  }
  var forgotAt = 0;
  try { forgotAt = parseInt(localStorage.getItem(FORGOT_KEY) || '0', 10) || 0; } catch (e) {}
  if (endedAt > forgotAt) {
    forgetSaved();
    try { localStorage.setItem(FORGOT_KEY, String(endedAt)); } catch (e) {}
  } else if (reader === 'network' || reader === 'card') {
    clearRecent();
  } else if (reader === 'person' && root.dataset.recent === 'true' && root.dataset.kind === 'page') {
    var list = readRecent().filter(function (r) { return r.path !== location.pathname; });
    var h1 = $('.hb-page-head h1');
    list.unshift({ path: location.pathname, title: h1 ? h1.textContent.trim() : document.title, section: root.dataset.section || '' });
    try { localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, RECENT_MAX))); } catch (e) {}
  }
  if (root.dataset.recent === 'true') {
    var colours = new Map();
    $$('.hb-side-sections .hb-section').forEach(function (li) {
      var colour = li.className.match(/hb-c[a-z0-9]+/);
      if (colour) colours.set(li.dataset.section, colour[0]);
    });
    var recent = readRecent();
    $$('.hb-recent').forEach(function (box) {
      var ul = $('ul', box);
      recent.forEach(function (r) {
        var li = document.createElement('li');
        var a = document.createElement('a');
        a.href = r.path;
        a.className = colours.get(r.section) || 'hb-caccent';
        a.textContent = r.title;
        li.appendChild(a);
        ul.appendChild(li);
      });
      box.hidden = !ul.children.length;
    });
  } else {
    clearRecent();
  }

  // Offline ----------------------------------------------------------------------
  var banner = $('.hb-offline');
  function showOffline() { if (banner) banner.hidden = navigator.onLine; markSaved(); }
  window.addEventListener('online', showOffline);
  window.addEventListener('offline', showOffline);

  // While offline, mark each listed page as saved on this device or as
  // needing a connection.
  function markSaved() {
    if (navigator.onLine || !window.caches) { $$('.hb-saved').forEach(function (s) { s.hidden = true; }); return; }
    $$('.hb-saved').forEach(function (s) {
      var a = s.parentElement.querySelector('a');
      if (!a) return;
      caches.match(a.href, { ignoreSearch: true }).then(function (hit) {
        s.textContent = hit ? 'Saved' : 'Needs a connection';
        s.hidden = false;
      });
    });
  }

  // A page shown from this device's saved copy carries data-saved-at.
  var savedAt = Number(root.dataset.savedAt);
  var note = $('.hb-saved-note');
  if (savedAt && note) {
    var when = new Date(savedAt).toLocaleDateString('en-AU', { day: 'numeric', month: 'long', year: 'numeric' });
    note.textContent = 'Saved for offline use on ' + when + '.';
    note.hidden = false;
  }

  if ('serviceWorker' in navigator) {
    if (root.dataset.siteOffline === 'true') {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {});
    } else {
      // The site no longer saves pages: remove the worker and its copies.
      navigator.serviceWorker.getRegistrations().then(function (regs) { regs.forEach(function (r) { r.unregister(); }); });
      if (window.caches) caches.keys().then(function (keys) { keys.forEach(function (k) { if (k.indexOf('hb-') === 0) caches.delete(k); }); });
    }
  }

  showOffline();
  onScroll();
  land();
})();
