// Included in the existing head script. Start as soon as the markup is
// parsed, before deferred search and feed scripts can delay the listeners.
;(function () {
  "use strict";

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
    function save(picked) {
      var values = picked.map(function (item) { return item.value; });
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
    group.addEventListener("change", function () { save(paint()); });
    group.addEventListener("reset", function () {
      // The visitor can leave before the next frame. Save the reset now.
      save(items.filter(function (item) { return item.defaultChecked; }));
      requestAnimationFrame(paint);
    });
    restore();
  }

  document.addEventListener("readystatechange", function () {
    if (document.readyState !== "interactive") return;
    var kit = document.querySelector(".sb-pack");
    if (kit) rememberTicks(kit, "southbay-kit-1");
    var days = document.querySelector(".sb-race-days");
    if (days) rememberTicks(days, "southbay-days-" + days.querySelector("input").value);
  });
})();
