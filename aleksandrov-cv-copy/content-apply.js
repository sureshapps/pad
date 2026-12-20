// Applies the content saved in the backend (apps, notes, background, colors)
// to the home screen. If the backend is not running, the page keeps its original content.
(function () {
  fetch("/api/content", { cache: "no-store" })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (c) { if (c) apply(c); })
    .catch(function () {});

  function apply(c) {
    applyApps(c.apps || []);
    applyPopups(c.apps || []);
    applyNotes(c.notes || []);
    applyBackground(c.background || {});
    applyColors(c.colors || {});
    applyLockscreen(c.lockscreen || {});
    applyClock(c.clock || {});
    applyDock(c.dock || {});
    applyHomeWidgets(c.homeWidgets || {});
    applyStorePage(c.storePage || {});
    applyGeneral(c.general || {});
  }

  // Page title, search description, share tags and the Google tag.
  function applyGeneral(g) {
    if (g.siteTitle) document.title = g.siteTitle;
    var meta = function (attr, key, value) {
      if (!value) return;
      var el = document.head.querySelector("meta[" + attr + '="' + key + '"]');
      if (!el) {
        el = document.createElement("meta");
        el.setAttribute(attr, key);
        document.head.appendChild(el);
      }
      el.setAttribute("content", value);
    };
    meta("name", "description", g.siteDescription);
    meta("name", "keywords", g.siteTag);
    meta("name", "author", g.author);
    meta("name", "robots", g.indexable === false ? "noindex, nofollow" : "index, follow, max-image-preview:large");
    meta("property", "og:title", g.siteTitle);
    meta("property", "og:description", g.siteDescription);
    meta("property", "og:site_name", g.siteName);
    meta("property", "og:url", g.siteUrl);
    meta("property", "og:image", g.ogImage);
    meta("name", "twitter:title", g.siteTitle);
    meta("name", "twitter:description", g.siteDescription);
    meta("name", "twitter:image", g.ogImage);
    meta("name", "twitter:site", g.twitterHandle);
    if (g.siteUrl) {
      var canonical = document.head.querySelector('link[rel="canonical"]');
      if (canonical) canonical.setAttribute("href", g.siteUrl);
    }
    applyGoogleTag(g.googleTag);
  }

  // GA4 (G-…) loads gtag.js; Tag Manager (GTM-…) loads its container script. Added once per ID.
  function applyGoogleTag(id) {
    if (!id || document.querySelector('script[data-google-tag="' + id + '"]')) return;
    window.dataLayer = window.dataLayer || [];
    var s = document.createElement("script");
    s.async = true;
    s.setAttribute("data-google-tag", id);
    if (id.indexOf("GTM-") === 0) {
      window.dataLayer.push({ "gtm.start": new Date().getTime(), event: "gtm.js" });
      s.src = "https://www.googletagmanager.com/gtm.js?id=" + encodeURIComponent(id);
    } else {
      window.gtag = window.gtag || function () { window.dataLayer.push(arguments); };
      window.gtag("js", new Date());
      window.gtag("config", id);
      s.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(id);
    }
    document.head.appendChild(s);
  }

  // The Fogged App Store page (opens from the Fogged tile or card).
  function applyStorePage(sp) {
    // The app pages live in <template> elements; the device copies them in when opened.
    var tpl = document.getElementById("tpl-fogged");
    var root = tpl && tpl.content ? tpl.content : document;
    var article = root.querySelector('article.store[aria-labelledby="title-fogged"]');
    if (!article || !sp.name) return;
    var setText = function (el, text) { if (el && text) el.textContent = text; };
    setText(article.querySelector("h1"), sp.name);
    setText(article.querySelector(".store__subtitle"), sp.subtitle);
    var get = article.querySelector(".btn-get");
    if (get && sp.getUrl) get.setAttribute("href", sp.getUrl);
    var web = article.querySelector(".btn-ghost");
    if (web && sp.websiteUrl) web.setAttribute("href", sp.websiteUrl);

    var tiles = article.querySelectorAll(".tiles .tile-fact");
    (sp.facts || []).forEach(function (f, i) {
      var t = tiles[i];
      if (!t) return;
      setText(t.querySelector(".tile-fact__label"), f.label);
      setText(t.querySelector(".tile-fact__value"), f.value);
      var sub = t.querySelector(".tile-fact__sub");
      if (sub && sub.classList.contains("stars")) {
        var n = Math.max(0, Math.min(5, Math.round(parseFloat(f.value) || 0)));
        sub.textContent = "★".repeat(n) + "☆".repeat(5 - n);
        sub.style.setProperty("--r", String(n));
        sub.setAttribute("aria-label", f.value + " out of 5");
      } else if (sub) {
        if (f.sub) sub.textContent = f.sub; else sub.parentNode.removeChild(sub);
      } else if (f.sub) {
        var added = document.createElement("span");
        added.className = "tile-fact__sub";
        added.textContent = f.sub;
        t.appendChild(added);
      }
    });

    var desc = article.querySelector(".store__desc");
    if (desc && sp.description && sp.description.length) {
      desc.innerHTML = "";
      sp.description.forEach(function (line) {
        var p = document.createElement("p");
        if (line.indexOf("• ") === 0) p.className = "store__feat";
        p.textContent = line;
        desc.appendChild(p);
      });
    }

    setText(article.querySelector(".store__meta"), sp.whatsNewMeta);
    var clamp = article.querySelector(".clamp");
    if (clamp && sp.whatsNew && sp.whatsNew.length) {
      clamp.innerHTML = "";
      sp.whatsNew.forEach(function (line) {
        var p = document.createElement("p");
        p.textContent = line;
        clamp.appendChild(p);
      });
    }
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

  // App pop-up cards (opened by tapping a tile): text, cover and the Open link from the admin.
  function applyPopups(apps) {
    apps.forEach(function (app) {
      var p = app.popup;
      var clip = document.querySelector('.clip[data-clip="' + app.id + '"]');
      if (!p || !clip) return;
      var set = function (sel, text) {
        var el = clip.querySelector(sel);
        if (el && text) el.textContent = text;
      };
      set("h1", app.name);
      set(".clip__sub", p.subtitle);
      set(".clip__desc", p.description);
      set(".clip__foot span", p.footText);
      if (p.cover) {
        var img = clip.querySelector(".clip__cover img");
        if (img) { img.removeAttribute("srcset"); img.src = p.cover; }
      }
      var btn = clip.querySelector(".btn-get");
      if (btn && p.url) {
        btn.setAttribute("href", p.url);
        if (p.inApp === false) {
          btn.setAttribute("target", "_blank");
          btn.removeAttribute("data-inapp");
        } else {
          btn.removeAttribute("target");
          btn.setAttribute("data-inapp", "1");
        }
      }
    });
    // Open buttons marked for the in-house browser show the page inside the device.
    document.addEventListener("click", function (e) {
      var btn = e.target.closest && e.target.closest('.btn-get[data-inapp="1"]');
      if (!btn) return;
      e.preventDefault();
      var clip = btn.closest(".clip");
      var title = clip && clip.querySelector("h1") ? clip.querySelector("h1").textContent : "";
      var close = clip && clip.querySelector("[data-close]");
      if (close) close.click();
      openInBrowser(btn.href, title, clip ? clip.parentElement : document.body);
    }, true);
  }

  // The in-house browser: a page sheet inside the device with a close button and an "Open" fallback.
  var browser = null;
  function openInBrowser(url, title, host) {
    if (!browser) {
      var style = document.createElement("style");
      style.textContent =
        ".ihb{position:absolute;inset:0;z-index:20;display:flex;flex-direction:column;background:#fff;color:#111;font:14px/1.3 -apple-system,system-ui,sans-serif}" +
        ".ihb[hidden]{display:none}" +
        ".ihb__bar{display:flex;align-items:center;gap:10px;padding:calc(var(--sb-h,24px) + 8px) 12px 8px;background:#f2f2f7;border-bottom:1px solid #d1d1d6}" +
        ".ihb__close{border:0;background:none;font-size:20px;line-height:1;padding:4px 6px;cursor:pointer;color:#0a84ff}" +
        ".ihb__title{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:600}" +
        ".ihb__ext{color:#0a84ff;text-decoration:none;font-size:13px;white-space:nowrap}" +
        ".ihb__frame{flex:1;width:100%;border:0;background:#fff}" +
        ".ihb__note{margin:0;padding:8px 12px;font-size:12px;color:#666;background:#f9f9f9}";
      document.head.appendChild(style);
      browser = document.createElement("div");
      browser.className = "ihb";
      browser.hidden = true;
      browser.innerHTML =
        '<div class="ihb__bar"><button class="ihb__close" type="button" aria-label="Close browser">&#10005;</button>' +
        '<span class="ihb__title"></span><a class="ihb__ext" target="_blank" rel="noopener">Open &#8599;</a></div>' +
        '<iframe class="ihb__frame" title="In-house browser" referrerpolicy="strict-origin-when-cross-origin"></iframe>' +
        '<p class="ihb__note">If the page stays blank, the site does not allow showing inside another page. Tap Open &#8599;.</p>';
      browser.querySelector(".ihb__close").onclick = function () {
        browser.hidden = true;
        browser.querySelector("iframe").src = "about:blank";
      };
    }
    browser.querySelector(".ihb__title").textContent = title;
    browser.querySelector(".ihb__ext").href = url;
    browser.querySelector("iframe").src = url;
    if (browser.parentElement !== host) host.appendChild(browser);
    browser.hidden = false;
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
    var live = h.live || {};
    var tile = document.querySelector(".widget--live");
    if (tile && h.live) tile.style.display = live.show === false ? "none" : "";
    var notes = document.querySelector(".widget--notes");
    if (notes && h.notes) notes.style.display = h.notes.show === false ? "none" : "";
    applyLiveCard(document.querySelector(".widget--live .la"), live);
  }

  // Wallpaper only: the lock screen no longer has its own card.
  function applyLockscreen(ls) {
    var photo = document.querySelector(".wp:not(.wp--home):not(.wp--subject) img");
    if (ls.wallpaperUrl && photo) {
      // The photo sits in a <picture>; its AVIF/WebP sources would override src, so drop them.
      var pic = photo.closest("picture");
      if (pic) Array.prototype.forEach.call(pic.querySelectorAll("source"), function (src) { src.parentNode.removeChild(src); });
      photo.setAttribute("src", ls.wallpaperUrl);
      photo.removeAttribute("srcset");
    }
  }

  // The Fogged status card on the home screen.
  function applyLiveCard(card, w) {
    if (!card) return;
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
