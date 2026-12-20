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
