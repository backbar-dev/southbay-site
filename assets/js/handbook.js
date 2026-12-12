// The Handbook layout's script: moving around a page, search as you type,
// the phone menu, and saving pages for offline use. It loads from the site
// itself, deferred, and sets no inline style or script, so it runs under a
// strict Content Security Policy. Every animation stops when the reader
// asks for reduced motion.
(function () {
  'use strict';

  var root = document.documentElement;
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  var phone = window.matchMedia('(max-width: 900px)');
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
    // Keep the floating button clear of links when the footer enters view.
    var footer = $('.hb-footer');
    if (footer && typeof IntersectionObserver !== 'undefined') {
      new IntersectionObserver(function (entries) {
        top.classList.toggle('sb-floating', !entries[entries.length - 1].isIntersecting);
      }).observe(footer);
    }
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
    var el = headingOf(decodeURIComponent(location.hash.slice(1)));
    if (!el || !/^H[2-4]$/.test(el.tagName)) return;
    el.classList.add('hb-landed');
    setTimeout(function () { el.classList.remove('hb-landed'); }, 1100);
  }
  window.addEventListener('hashchange', land);

  // Copy a link to a heading or the page ----------------------------------------
  $$('.hb-main .content h2, .hb-main .content h3').forEach(function (h) {
    if (h.closest('.hb-facts')) return;
    var id = idOf(h);
    if (!id) return;
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'hb-anchor';
    b.textContent = '#';
    b.setAttribute('aria-label', 'Copy a link to this section');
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
  if (print) print.addEventListener('click', function () { window.print(); });

  // Phone menu ------------------------------------------------------------------
  var menu = $('#hb-menu');
  var menuButton = $('.hb-menu-button');
  var backdrop = $('.hb-backdrop');
  function openMenu(focusSearch, activeLink) {
    if (!menu) return;
    menu.hidden = false;
    backdrop.hidden = false;
    menuButton.setAttribute('aria-expanded', 'true');
    var target = activeLink || (focusSearch ? $('.hb-search-input', menu) : $('.hb-menu-close', menu));
    if (target) target.focus();
    markSaved();
  }
  function closeMenu() {
    if (!menu || menu.hidden) return;
    menuButton.setAttribute('aria-expanded', 'false');
    var finish = function () { menu.hidden = true; backdrop.hidden = true; menu.classList.remove('hb-closing'); };
    if (reduced.matches) { finish(); } else { menu.classList.add('hb-closing'); setTimeout(finish, 180); }
    menuButton.focus();
  }
  if (menuButton) menuButton.addEventListener('click', function () { openMenu(false); });
  if (backdrop) backdrop.addEventListener('click', closeMenu);
  var closeButton = $('.hb-menu-close');
  if (closeButton) closeButton.addEventListener('click', closeMenu);

  // Reuse the native menu's links once the drawer controls are wired.
  var basicMenu = $('.hb-basic-menu');
  if (basicMenu && menu && menuButton) {
    var wasOpen = basicMenu.open;
    var hadFocus = basicMenu.contains(document.activeElement);
    var activeLink = menu.contains(document.activeElement) ? document.activeElement : null;
    menu.hidden = true;
    menu.classList.add('hb-menu');
    basicMenu.replaceWith(menu);
    root.classList.add('hb-interactive');
    if (phone.matches && wasOpen && hadFocus) openMenu(false, activeLink);
    else if (phone.matches && hadFocus) menuButton.focus();
  }

  // Search as you type ------------------------------------------------------------
  var sections = {};
  $$('.hb-side-sections .hb-section, #hb-menu .hb-section').forEach(function (li) {
    var chip = $('.hb-chip', li);
    sections[li.dataset.section] = { cls: (li.className.match(/hb-c[a-z0-9]+/) || ['hb-caccent'])[0], chip: chip ? chip.outerHTML : '' };
  });

  function escapeHTML(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  $$('.hb-search').forEach(function (box) {
    var input = $('.hb-search-input', box);
    var list = $('.hb-results', box);
    var kbd = $('.hb-kbd', box);
    var active = -1;
    var seq = 0;
    if (kbd) kbd.addEventListener('click', function () { input.focus(); });

    var message = document.createElement('p');
    message.setAttribute('role', 'status');
    message.className = 'hb-visually-hidden';
    box.appendChild(message);

    function close() {
      seq++;
      list.hidden = true;
      list.replaceChildren();
      input.setAttribute('aria-expanded', 'false');
      input.removeAttribute('aria-activedescendant');
      active = -1;
      message.textContent = '';
      message.className = 'hb-visually-hidden';
    }
    function report(text) {
      message.className = 'hb-results';
      message.textContent = text;
    }
    function select(i) {
      var items = $$('li[role="option"]', list);
      items.forEach(function (li, n) { li.setAttribute('aria-selected', n === i ? 'true' : 'false'); });
      active = i;
      if (items[i]) { input.setAttribute('aria-activedescendant', items[i].id); items[i].scrollIntoView({ block: 'nearest' }); }
    }
    function render(q, groups) {
      if (!groups.length) {
        report('No page matches “' + q + '”. Try a shorter word.');
        return;
      }
      groups.slice(0, 8).forEach(function (g, i) {
        var route = g.route || (g.matches[0] && g.matches[0].route) || '';
        var first = route.split('/').filter(Boolean)[0] || '';
        var sec = sections[first] || { cls: 'hb-caccent', chip: '' };
        var match = g.matches[0] || {};
        var li = document.createElement('li');
        li.setAttribute('role', 'option');
        li.id = input.id + '-opt-' + i;
        li.className = sec.cls;
        li.innerHTML = '<a href="' + escapeHTML(match.route || route) + '"><span class="hb-result-title">' + escapeHTML(g.title) + '</span>' +
          (match.content ? '<span class="hb-result-text">' + escapeHTML(match.content.slice(0, 140)) + '</span>' : '') + sec.chip + '</a>';
        list.appendChild(li);
      });
      list.hidden = false;
      input.setAttribute('aria-expanded', 'true');
      active = -1;
    }
    // The search bundle or index can be unavailable even when the menu works.
    // A failed index load can be retried on the next query.
    input.addEventListener('input', function () {
      close();
      var q = input.value.trim();
      if (!q) return;
      var mine = seq;
      function unavailable() {
        if (mine === seq) report('Search is unavailable. Use the section links or reload the page.');
      }
      if (!window.hextraSearch) { unavailable(); return; }
      window.hextraSearch.search(q).then(function (groups) {
        if (mine === seq) render(q, groups);
      }, unavailable);
    });
    input.addEventListener('keydown', function (e) {
      var n = $$('li[role="option"]', list).length;
      if (e.key === 'Escape') { close(); input.blur(); }
      else if (e.key === 'ArrowDown' && n) { e.preventDefault(); select((active + 1) % n); }
      else if (e.key === 'ArrowUp' && n) { e.preventDefault(); select(active < 0 ? n - 1 : (active - 1 + n) % n); }
      else if (e.key === 'Enter' && active >= 0) {
        e.preventDefault();
        var a = $('#' + input.id + '-opt-' + active + ' a', list);
        if (a) location.href = a.href;
      }
    });
    list.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      e.preventDefault();
      input.focus();
      close();
    });
    box.addEventListener('focusout', function (e) {
      if (box.contains(e.relatedTarget)) return;
      setTimeout(function () { if (!box.contains(document.activeElement)) close(); }, 150);
    });
  });

  // The / key focuses the search box; Escape closes the phone menu.
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { closeMenu(); return; }
    if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
    var t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    e.preventDefault();
    if (phone.matches) { openMenu(true); return; }
    var input = $('.hb-header-search .hb-search-input') || $('.hb-search-input');
    if (input) input.focus();
  });

  // Recently viewed -------------------------------------------------------------
  // Kept on this device only, and only for a person who has signed in: the
  // service worker marks a page that the server answered for a person with
  // data-reader="person". A page opened through the organisation's network or an
  // access card is never recorded, and opening one clears the list, because
  // the device is then being used by someone else.
  function readRecent() {
    try { return JSON.parse(localStorage.getItem(RECENT_KEY)) || []; } catch (e) { return []; }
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
    var recent = readRecent();
    $$('.hb-recent').forEach(function (box) {
      var ul = $('ul', box);
      recent.forEach(function (r) {
        if (typeof r.path !== 'string' || r.path.charAt(0) !== '/' || r.path.charAt(1) === '/') return;
        var sec = sections[r.section] || { cls: 'hb-caccent' };
        var li = document.createElement('li');
        var a = document.createElement('a');
        a.href = r.path;
        a.className = sec.cls;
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
