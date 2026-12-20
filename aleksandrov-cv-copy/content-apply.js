// Applies the content saved in the backend (apps, notes, background, colors)
// to the home screen. If the backend is not running, the page keeps its original content.
(function () {
  fetch("/api/content", { cache: "no-store" })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (c) { if (c) apply(c); })
    .catch(function () {});

  function apply(c) {
    applyApps(c.apps || []);
    applyNotes(c.notes || []);
    applyBackground(c.background || {});
    applyColors(c.colors || {});
    applyLockscreen(c.lockscreen || {});
    applyClock(c.clock || {});
    applyDock(c.dock || {});
    applyHomeWidgets(c.homeWidgets || {});
  }

  // Clock & date: keep the lock screen and status bar in the chosen format.
  function applyClock(c) {
    var hide = function (sel, hidden) {
      document.querySelectorAll(sel).forEach(function (el) { el.style.display = hidden ? "none" : ""; });
    };
    hide(".lock__clock, .sb__time", c.showClock === false);
    hide(".lock__date", c.showDate === false);
    hide(".sb__date", c.showDate === false);

    var lockDate = { long: { weekday: "long", day: "numeric", month: "long" },
                     short: { weekday: "short", day: "numeric", month: "short" },
                     numeric: { day: "2-digit", month: "2-digit", year: "numeric" } };
    var barDate = { weekday: "short", day: "numeric", month: "short" };

    function tick() {
      var now = new Date();
      var time = now.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: c.hour24 === false });
      var dateText = now.toLocaleDateString("en-GB", lockDate[c.dateStyle] || lockDate.long);
      var barText = now.toLocaleDateString("en-GB", barDate);
      document.querySelectorAll(".lock__clock, .sb__time").forEach(function (el) { el.textContent = time; });
      document.querySelectorAll(".lock__date").forEach(function (el) { el.textContent = dateText; });
      document.querySelectorAll(".sb__date").forEach(function (el) { el.textContent = barText; });
    }
    tick();
    setInterval(tick, 1000);
  }

  // Dock: replace the icons when the admin saved a list (null keeps the original dock).
  function applyDock(d) {
    if (!d.items) return;
    var nav = document.querySelector("nav.dock");
    if (!nav) return;
    nav.innerHTML = "";
    d.items.forEach(function (item) {
      var a = document.createElement("a");
      a.className = "dock__btn";
      a.setAttribute("href", item.url);
      a.setAttribute("aria-label", item.name);
      if (item.url.indexOf("mailto:") !== 0) { a.setAttribute("target", "_blank"); a.setAttribute("rel", "noopener"); }
      var img = document.createElement("img");
      img.setAttribute("src", item.icon);
      img.setAttribute("alt", "");
      img.style.cssText = "width:100%;height:100%;border-radius:inherit;object-fit:cover;display:block";
      a.appendChild(img);
      nav.appendChild(a);
    });
  }

  // Home widgets: show or hide each card, and set the numbers.
  function applyHomeWidgets(h) {
    var show = function (sel, visible) {
      document.querySelectorAll(sel).forEach(function (el) { el.style.display = visible ? "" : "none"; });
    };
    if (h.live) show(".widget--live", h.live.show);
    if (h.notes) show(".widget--notes", h.notes.show);
    if (h.rings) {
      show(".widget--rings", h.rings.show);
      var keys = { Ship: "ship", Code: "code", Grow: "grow" };
      document.querySelectorAll(".widget--rings li").forEach(function (li) {
        var key = keys[(li.children[0] && li.children[0].textContent || "").trim()];
        if (!key || !h.rings[key]) return;
        var b = li.children[1] && li.children[1].querySelector("b");
        if (!b) return;
        b.textContent = String(h.rings[key].value);
        if (b.nextSibling && b.nextSibling.nodeType === 3) b.nextSibling.nodeValue = "/" + h.rings[key].goal;
      });
    }
    if (h.screenTime) {
      show(".widget--st", h.screenTime.show);
      var total = document.querySelector(".widget--st .st__main");
      if (total && h.screenTime.total) total.textContent = h.screenTime.total;
    }
  }

  // Lock screen: the photo layer (not the home wallpaper or the head overlay) and the app card.
  function applyLockscreen(ls) {
    var photo = document.querySelector(".wp:not(.wp--home):not(.wp--subject) img");
    if (ls.wallpaperUrl && photo) {
      photo.setAttribute("src", ls.wallpaperUrl);
      photo.removeAttribute("srcset");
    }
    var w = ls.widget;
    var card = document.querySelector(".la--lock");
    if (!w || !card) return;
    card.style.display = w.enabled ? "" : "none";

    var icon = card.querySelector(".la__icon");
    if (icon && w.icon) icon.setAttribute("src", w.icon);

    var title = card.querySelector(".la__title");
    if (title) {
      var version = title.querySelector("span");
      removeTextNodes(title);
      title.insertBefore(document.createTextNode((w.appName || "") + " "), version);
      if (version) version.textContent = w.version ? "· Version " + w.version : "";
    }

    var state = card.querySelector(".la__state");
    if (state) {
      removeTextNodes(state);
      state.appendChild(document.createTextNode(w.status || ""));
    }

    var ago = card.querySelector(".la__ago");
    if (ago && w.ago) ago.textContent = w.ago;

    var steps = card.querySelector(".la__steps");
    if (steps) {
      var stage = Math.max(0, Math.min(3, Number(w.stage) || 0));
      steps.style.setProperty("--step", String(stage));
      steps.style.setProperty("--steps", "3");
      Array.prototype.forEach.call(steps.querySelectorAll("li"), function (li, i) {
        li.classList.toggle("done", i <= stage);
      });
    }
  }

  function removeTextNodes(el) {
    Array.prototype.slice.call(el.childNodes).forEach(function (n) {
      if (n.nodeType === 3) el.removeChild(n);
    });
  }

  // Apps: the home-screen tiles are rebuilt from the first original tile as a template.
  function applyApps(apps) {
    var tiles = Array.prototype.slice.call(document.querySelectorAll("a.tile.icon[data-open]"));
    if (!tiles.length) return;
    var parent = tiles[0].parentNode;
    var template = tiles[0].cloneNode(true);
    var marker = document.createComment("apps");
    parent.insertBefore(marker, tiles[0]);
    tiles.forEach(function (t) { parent.removeChild(t); });

    apps.forEach(function (app, i) {
      var el = template.cloneNode(true);
      el.className = "tile icon icon--" + app.id;
      el.setAttribute("href", app.href);
      el.setAttribute("data-open", app.id);
      el.style.setProperty("--i", String(i));
      var box = el.querySelector(".icon__img");
      if (box) box.setAttribute("data-match", "icon-" + app.id);
      var img = el.querySelector("img");
      if (img) { img.setAttribute("src", app.icon); img.setAttribute("alt", ""); }
      var label = el.querySelector(".icon__label");
      if (label) label.textContent = app.name;
      parent.insertBefore(el, marker);
    });
    parent.removeChild(marker);
  }

  // Notes: the first note fills the Notes card (title + text).
  function applyNotes(notes) {
    var note = notes[0];
    var about = document.querySelector('a[data-open="about"]');
    if (!note || !about) return;
    var title = about.querySelector('[data-match="about-title"]');
    if (!title) return;
    title.textContent = note.title;
    if (title.nextElementSibling) title.nextElementSibling.textContent = note.body;
  }

  // Background: replaces the wallpaper image of the home screen.
  function applyBackground(bg) {
    if (!bg.imageUrl) return;
    var img = document.querySelector("[data-state] img");
    if (img) { img.setAttribute("src", bg.imageUrl); img.removeAttribute("srcset"); }
  }

  // Colors: page background, main text and link accent.
  function applyColors(c) {
    var css = "";
    if (c.background) css += "html,body{background:" + c.background + " !important}";
    if (c.text) css += "body,h1,h2,h3,p,li{color:" + c.text + "}";
    if (c.accent) css += "a:not([data-open]){color:" + c.accent + "}::selection{background:" + c.accent + "}";
    if (!css) return;
    var style = document.createElement("style");
    style.id = "cms-colors";
    style.textContent = css;
    document.head.appendChild(style);
  }
})();
