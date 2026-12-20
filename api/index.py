"""Vercel Python function: JSON API for the portfolio copy and its admin panel.

Routes (all under /api, rewritten here by vercel.json):
  GET    content                 public content for the home page
  GET    session                 {"authenticated": bool}
  POST   login  {password}       sets the session cookie
  POST   logout
  POST   upload                  image body (Content-Type image/*) -> {url}
  POST   apps | notes            create
  PUT    apps/<id> | notes/<id>  update
  DELETE apps/<id> | notes/<id>  delete
  PUT    background {imageUrl}
  PUT    colors {background, text, accent}

Production needs these environment variables (set in Vercel):
  ADMIN_PASSWORD          admin password (required)
  SESSION_SECRET          long random string used to sign login cookies (required)
  SUPABASE_URL            Supabase project URL, e.g. https://xyz.supabase.co
  SUPABASE_SERVICE_KEY    Supabase service_role key (server-only, never expose it)
  BLOB_READ_WRITE_TOKEN   Vercel Blob token (for uploaded images)

Local development (backend/dev_server.py) uses the same code with a JSON file
and a local uploads folder instead, and defaults for the password and secret.
"""

import copy
import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ON_VERCEL = bool(os.environ.get("VERCEL"))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD") or (None if ON_VERCEL else "helloadmin")
SESSION_SECRET = os.environ.get("SESSION_SECRET") or (None if ON_VERCEL else "dev-only-secret")
SUPABASE_URL = (os.environ.get("SUPABASE_URL") or "").rstrip("/") or None
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY")
BLOB_TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN")

ROOT = Path(__file__).resolve().parent.parent
LOCAL_DATA = ROOT / "backend" / "data" / "content.json"
LOCAL_UPLOADS = ROOT / "backend" / "uploads"

CONTENT_ROW_ID = "content"
CONTENT_TABLE = "cv_content"
MAX_JSON = 64 * 1024
MAX_UPLOAD = 4 * 1024 * 1024  # Vercel function request bodies are limited to 4.5 MB
SESSION_TTL = 12 * 3600
IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}

DEFAULT_LOCKSCREEN = {"wallpaperUrl": None}

DEFAULT_CLOCK = {"showClock": True, "showDate": True, "hour24": True, "dateStyle": "long"}
DEFAULT_DOCK = {"items": None}  # None = the page's original dock
DEFAULT_GENERAL = {
    "siteName": "aleksandrov.cv",
    "siteTitle": "Artem Aleksandrov — iOS Developer & Indie Maker",
    "siteDescription": "Portfolio of Artem Aleksandrov, iOS developer and indie maker shipping SwiftUI apps: Fridgea, Fogged, Lights Out, PilotTestZone, WhyBee, Growly, Cinema Seats.",
    "siteTag": None,  # comma-separated keywords; empty = no keywords tag
    "googleTag": None,  # G-XXXX (GA4) or GTM-XXXX; empty = no Google tag
    "siteUrl": "https://aleksandrov.cv/",
    "ogImage": "https://aleksandrov.cv/og/home.jpg",
    "author": "Artem Aleksandrov",
    "twitterHandle": None,
    "indexable": True,
}
DEFAULT_HOME_WIDGETS = {
    "live": {
        "show": True,
        "appName": "Fogged",
        "version": "1.11.0",
        "status": "Live on the App Store",
        "stage": 3,
        "ago": "22h",
        "icon": "./_astro/icon.BpYLWYV1_ZgLria.webp",
    },
    "notes": {"show": True},
}

DEFAULT_STORE_PAGE = {
    "name": "Fogged",
    "subtitle": "Travel Photo Map",
    "getUrl": "https://apps.apple.com/app/apple-store/id6799502565?pt=57180800&ct=pf-get&mt=8",
    "websiteUrl": "https://fogged.app/?utm_source=portfolio&utm_medium=referral&utm_campaign=fogged&utm_content=store-head",
    "facts": [
        {"label": "6 Ratings", "value": "5.0", "sub": ""},
        {"label": "Released", "value": "2026", "sub": "Oct 1"},
        {"label": "Releases", "value": "17", "sub": "every 5 days"},
        {"label": "Downloads", "value": "717", "sub": "all time"},
        {"label": "Countries", "value": "43", "sub": "with downloads"},
        {"label": "Peak Rank", "value": "#15", "sub": "Travel · PL"},
        {"label": "Updated", "value": "11h", "sub": "ago · v1.11.0"},
        {"label": "Built", "value": "Solo", "sub": ""},
        {"label": "Language", "value": "EN", "sub": "+ 5 More"},
    ],
    "description": [
        "Your camera roll already knows where you've been. Fogged draws it.",
        "A world map covered in fog that clears wherever you've taken a photo. Made for travellers who want to see years of trips at a glance, without check-ins, country lists or typing.",
        "• Trips built automatically from your photos, by date and place",
        "• Exploration score, countries, cities and travel stats",
        "• Share cards of your map and journeys for Stories and posts",
        "Private by design: no account, no server. Your photos never leave your iPhone.",
    ],
    "whatsNewMeta": "Version 1.11.0 · Dec 19, 2026",
    "whatsNew": [
        "A whole new Year in Review: six stories about your year, from the flags you collected and a passport page of stamps to a departures board of your flights, how far you went from home and the records you set. Each one takes its colors from the flags you visited. Watch them, then save one as a photo or a video, or all of them as one video to share. Every trip gets its own story too.",
        "A new card to share: New continent. The continent drawn in dots, the country that opened it and its number.",
        "Plus: a trip's reveal video starts faster, and smaller fixes and improvements.",
    ],
}

DEFAULT_CONTENT = json.loads(r'''{
  "apps": [
    {
      "id": "your-app",
      "name": "Your App",
      "href": "./your-app",
      "icon": "./_astro/icon.sUQlLoa0_ZkKuSr.webp"
    },
    {
      "id": "fridgea",
      "name": "Fridgea",
      "href": "./fridgea",
      "icon": "./_astro/icon.lt6Rrl_u_18Hbna.webp"
    },
    {
      "id": "fogged",
      "name": "Fogged",
      "href": "./fogged",
      "icon": "./_astro/icon.BpYLWYV1_ZgLria.webp"
    },
    {
      "id": "lights-out",
      "name": "Lights Out",
      "href": "./lights-out",
      "icon": "./_astro/icon.Dg1Yxrq7_Z1o6FOT.webp"
    },
    {
      "id": "pilottestzone",
      "name": "PilotTestZone",
      "href": "./pilottestzone",
      "icon": "./_astro/icon.DHkeUMab_rbUl.webp"
    },
    {
      "id": "whybee",
      "name": "WhyBee",
      "href": "./whybee",
      "icon": "./_astro/icon.BMeLWCyS_Z2oyYC2.webp"
    },
    {
      "id": "growly",
      "name": "Growly",
      "href": "./growly",
      "icon": "./_astro/icon.QsrCyeyv_ZioWgg.webp"
    },
    {
      "id": "cinema-seats",
      "name": "Cinema Seats",
      "href": "./cinema-seats",
      "icon": "./_astro/icon.BQ_SWgs__1xG4wX.webp"
    }
  ],
  "notes": [
    {
      "id": "intro",
      "title": "Hi, I'm Artem 👋",
      "body": "iOS developer & indie maker. I build apps where the UX has to feel right — from cockpit-grade aviation tools to AI-powered creator software and party games."
    }
  ],
  "background": {
    "imageUrl": null
  },
  "colors": {
    "background": null,
    "text": null,
    "accent": null
  }
}''')

URL_RE = re.compile(r"^(https?://[^\s\"'<>]+|\./[^\s\"'<>]*|/[^\s\"'<>]*)$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class ValidationError(Exception):
    pass


class ConfigError(Exception):
    pass


# ---------- storage (Supabase Postgres via its REST API) ----------
def supabase_request(method, path, body=None, prefer=None):
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{SUPABASE_URL}/rest/v1/{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            raw = exc.read().decode("utf-8", "replace")
            try:
                info = json.loads(raw)
                detail = str(info.get("message") or info.get("hint") or info.get("error") or raw)
            except ValueError:
                detail = raw
            detail = detail.strip()[:200]
        except Exception:
            pass
        raise ConfigError(f"Supabase returned {exc.code}" + (f": {detail}" if detail else ""))
    except (urllib.error.URLError, OSError):
        raise ConfigError("Could not reach Supabase")


def _load_raw():
    if SUPABASE_URL:
        if not SUPABASE_KEY:
            raise ConfigError("SUPABASE_SERVICE_KEY is not set")
        rows = supabase_request("GET", f"{CONTENT_TABLE}?id=eq.{CONTENT_ROW_ID}&select=data")
        if rows:
            return rows[0]["data"]
        return json.loads(json.dumps(DEFAULT_CONTENT))
    if ON_VERCEL:
        raise ConfigError("SUPABASE_URL is not set")
    if LOCAL_DATA.exists():
        return json.loads(LOCAL_DATA.read_text(encoding="utf-8"))
    return json.loads(json.dumps(DEFAULT_CONTENT))


def load_content():
    data = _load_raw()
    defaults = {
        "lockscreen": DEFAULT_LOCKSCREEN,
        "clock": DEFAULT_CLOCK,
        "dock": DEFAULT_DOCK,
        "homeWidgets": DEFAULT_HOME_WIDGETS,
        "storePage": DEFAULT_STORE_PAGE,
        "general": DEFAULT_GENERAL,
    }
    for key, value in defaults.items():
        if key not in data:
            data[key] = copy.deepcopy(value)
    # Drop settings that no longer exist (rings, screen time, lock-screen widget).
    data["lockscreen"] = {"wallpaperUrl": (data.get("lockscreen") or {}).get("wallpaperUrl")}
    stored = data.get("homeWidgets") or {}
    live = dict(DEFAULT_HOME_WIDGETS["live"])
    live.update({k: v for k, v in (stored.get("live") or {}).items() if k in live})
    data["homeWidgets"] = {"live": live, "notes": {"show": (stored.get("notes") or {}).get("show", True)}}
    data["general"] = {**DEFAULT_GENERAL, **(data.get("general") or {})}
    return data


def save_content(data):
    if SUPABASE_URL:
        if not SUPABASE_KEY:
            raise ConfigError("SUPABASE_SERVICE_KEY is not set")
        supabase_request(
            "POST",
            f"{CONTENT_TABLE}?on_conflict=id",
            body=[{"id": CONTENT_ROW_ID, "data": data}],
            prefer="resolution=merge-duplicates,return=minimal",
        )
        return
    if ON_VERCEL:
        raise ConfigError("SUPABASE_URL is not set")
    LOCAL_DATA.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def store_image(ctype, raw):
    name = uuid.uuid4().hex + IMAGE_TYPES[ctype]
    if BLOB_TOKEN:
        req = urllib.request.Request(
            f"https://blob.vercel-storage.com/cv/{name}",
            data=raw,
            method="PUT",
            headers={
                "authorization": f"Bearer {BLOB_TOKEN}",
                "x-api-version": "7",
                "x-content-type": ctype,
                "x-access": "public",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))["url"]
    if ON_VERCEL:
        raise ConfigError("BLOB_READ_WRITE_TOKEN is not set")
    LOCAL_UPLOADS.mkdir(parents=True, exist_ok=True)
    (LOCAL_UPLOADS / name).write_bytes(raw)
    return f"/uploads/{name}"


# ---------- auth (stateless signed cookie) ----------
def _sign(payload):
    return hmac.new(SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def make_token():
    payload = str(int(time.time()) + SESSION_TTL)
    return f"{payload}.{_sign(payload)}"


def token_valid(token):
    if not token or "." not in token or not SESSION_SECRET:
        return False
    payload, sig = token.split(".", 1)
    if not hmac.compare_digest(sig, _sign(payload)):
        return False
    try:
        return int(payload) > time.time()
    except ValueError:
        return False


def password_ok(candidate):
    if not ADMIN_PASSWORD:
        raise ConfigError("ADMIN_PASSWORD is not set")
    return hmac.compare_digest(candidate.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8"))


# ---------- validation ----------
def clean_text(value, field, max_len, required=True):
    if value is None or value == "":
        if required:
            raise ValidationError(f"{field} is required")
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text")
    value = value.strip()
    if required and not value:
        raise ValidationError(f"{field} is required")
    if len(value) > max_len:
        raise ValidationError(f"{field} is too long (max {max_len})")
    return value or None


def clean_url(value, field, required=True):
    text = clean_text(value, field, 500, required)
    if text is None:
        return None
    if not URL_RE.match(text):
        raise ValidationError(f"{field} must start with http(s)://, ./ or /")
    return text


def clean_color(value, field):
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not HEX_RE.match(value):
        raise ValidationError(f"{field} must be a hex color like #1a2b3c")
    return value.lower()


def slugify(name):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "item"
    return f"{base}-{uuid.uuid4().hex[:6]}"


def clean_popup(payload):
    """Optional text for the card that opens when a home-screen app is tapped."""
    if not isinstance(payload, dict):
        return None
    popup = {
        "subtitle": clean_text(payload.get("subtitle"), "subtitle", 120, False),
        "description": clean_text(payload.get("description"), "description", 600, False),
        "cover": clean_url(payload.get("cover"), "cover image", False),
        "footText": clean_text(payload.get("footText"), "footer text", 120, False),
        "url": clean_url(payload.get("url"), "open link", False),
        "inApp": payload.get("inApp") is not False,
    }
    if not any(popup[k] for k in ("subtitle", "description", "cover", "footText", "url")):
        return None
    return popup


def app_from_payload(payload, existing_id=None):
    name = clean_text(payload.get("name"), "name", 60)
    return {
        "id": existing_id or slugify(name),
        "name": name,
        "href": clean_url(payload.get("href"), "link"),
        "icon": clean_url(payload.get("icon"), "icon"),
        "popup": clean_popup(payload.get("popup")),
    }


def note_from_payload(payload, existing_id=None):
    return {
        "id": existing_id or uuid.uuid4().hex[:8],
        "title": clean_text(payload.get("title"), "title", 120),
        "body": clean_text(payload.get("body"), "body", 600),
    }


def clean_lockscreen(payload):
    return {"wallpaperUrl": clean_url(payload.get("wallpaperUrl"), "wallpaper", required=False)}


def clean_bool(value, field):
    if not isinstance(value, bool):
        raise ValidationError(f"{field} must be true or false")
    return value


def clean_clock(payload):
    style = payload.get("dateStyle")
    if style not in ("long", "short", "numeric"):
        raise ValidationError("dateStyle must be long, short or numeric")
    return {
        "showClock": clean_bool(payload.get("showClock"), "showClock"),
        "showDate": clean_bool(payload.get("showDate"), "showDate"),
        "hour24": clean_bool(payload.get("hour24"), "hour24"),
        "dateStyle": style,
    }


def clean_link(value, field):
    text = clean_text(value, field, 500)
    if text.startswith("mailto:") and re.match(r"^mailto:[^\s@<>]+@[^\s@<>]+$", text):
        return text
    return clean_url(text, field)


def clean_dock(payload):
    items = payload.get("items")
    if items is None:
        return {"items": None}
    if not isinstance(items, list) or len(items) > 8:
        raise ValidationError("dock needs a list of up to 8 items")
    cleaned = []
    for item in items:
        if not isinstance(item, dict):
            raise ValidationError("each dock item must be an object")
        cleaned.append({
            "id": uuid.uuid4().hex[:8],
            "name": clean_text(item.get("name"), "dock name", 30),
            "url": clean_link(item.get("url"), "dock link"),
            "icon": clean_url(item.get("icon"), "dock icon"),
        })
    return {"items": cleaned}


def clean_live_widget(widget):
    if not isinstance(widget, dict):
        raise ValidationError("live widget must be an object")
    stage = widget.get("stage", 3)
    if isinstance(stage, bool) or not isinstance(stage, int) or not 0 <= stage <= 3:
        raise ValidationError("stage must be 0, 1, 2 or 3")
    return {
        "show": clean_bool(widget.get("show"), "live widget"),
        "appName": clean_text(widget.get("appName"), "app name", 40),
        "version": clean_text(widget.get("version"), "version", 20, required=False) or "",
        "status": clean_text(widget.get("status"), "status", 60),
        "stage": stage,
        "ago": clean_text(widget.get("ago"), "time", 10),
        "icon": clean_url(widget.get("icon"), "widget icon"),
    }


def clean_home_widgets(payload):
    notes = payload.get("notes") or {}
    return {
        "live": clean_live_widget(payload.get("live")),
        "notes": {"show": clean_bool(notes.get("show"), "notes widget")},
    }


def clean_lines(value, field, max_items, max_len):
    if not isinstance(value, list) or not 1 <= len(value) <= max_items:
        raise ValidationError(f"{field} needs 1 to {max_items} lines")
    return [clean_text(item, field, max_len) for item in value]


def clean_store_page(payload):
    facts = payload.get("facts")
    if not isinstance(facts, list) or len(facts) != 9:
        raise ValidationError("facts needs exactly 9 rows")
    cleaned_facts = []
    for fact in facts:
        if not isinstance(fact, dict):
            raise ValidationError("each fact must be an object")
        cleaned_facts.append({
            "label": clean_text(fact.get("label"), "fact label", 30),
            "value": clean_text(fact.get("value"), "fact value", 20),
            "sub": clean_text(fact.get("sub"), "fact text", 40, required=False) or "",
        })
    return {
        "name": clean_text(payload.get("name"), "app name", 40),
        "subtitle": clean_text(payload.get("subtitle"), "subtitle", 60),
        "getUrl": clean_url(payload.get("getUrl"), "get link"),
        "websiteUrl": clean_url(payload.get("websiteUrl"), "website link"),
        "facts": cleaned_facts,
        "description": clean_lines(payload.get("description"), "description", 12, 400),
        "whatsNewMeta": clean_text(payload.get("whatsNewMeta"), "version line", 80),
        "whatsNew": clean_lines(payload.get("whatsNew"), "what's new", 10, 500),
    }


GOOGLE_TAG_RE = re.compile(r"^(G|GTM)-[A-Za-z0-9]{4,20}$")
TWITTER_RE = re.compile(r"^@[A-Za-z0-9_]{1,15}$")


def clean_general(payload):
    google = clean_text(payload.get("googleTag"), "Google tag", 40, required=False)
    if google and not GOOGLE_TAG_RE.match(google):
        raise ValidationError("Google tag must look like G-XXXXXXX or GTM-XXXXXXX")
    handle = clean_text(payload.get("twitterHandle"), "twitter handle", 20, required=False)
    if handle and not handle.startswith("@"):
        handle = "@" + handle
    if handle and not TWITTER_RE.match(handle):
        raise ValidationError("twitter handle may only use letters, numbers and _")
    return {
        "siteName": clean_text(payload.get("siteName"), "site name", 60),
        "siteTitle": clean_text(payload.get("siteTitle"), "page title", 120),
        "siteDescription": clean_text(payload.get("siteDescription"), "site description", 300),
        "siteTag": clean_text(payload.get("siteTag"), "site tag", 200, required=False),
        "googleTag": google,
        "siteUrl": clean_url(payload.get("siteUrl"), "site URL"),
        "ogImage": clean_url(payload.get("ogImage"), "share image"),
        "author": clean_text(payload.get("author"), "author", 80, required=False),
        "twitterHandle": handle,
        "indexable": clean_bool(payload.get("indexable"), "indexable"),
    }


def find_index(items, item_id):
    for i, item in enumerate(items):
        if item["id"] == item_id:
            return i
    return -1


# ---------- HTTP ----------
class handler(BaseHTTPRequestHandler):
    server_version = "CVApi/2.0"

    def log_message(self, fmt, *args):  # keep function logs quiet
        pass

    def send_json(self, status, obj, headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status, message):
        self.send_json(status, {"error": message})

    def read_body(self, limit):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > limit:
            raise ValidationError("Body is missing or too large")
        return self.rfile.read(length)

    def read_json(self):
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            raise ValidationError("Content-Type must be application/json")
        try:
            data = json.loads(self.read_body(MAX_JSON).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValidationError("Body is not valid JSON")
        if not isinstance(data, dict):
            raise ValidationError("Body must be a JSON object")
        return data

    def cookie_token(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == "session":
                return value
        return None

    def cookie(self, value, max_age):
        secure = "; Secure" if ON_VERCEL else ""
        return f"session={value}; HttpOnly; SameSite=Strict; Path=/; Max-Age={max_age}{secure}"

    def route_parts(self):
        parsed = urlparse(self.path)
        route = parse_qs(parsed.query).get("route", [None])[0] or parsed.path
        parts = [unquote(p) for p in route.split("/") if p]
        if parts[:1] == ["api"]:
            parts = parts[1:]
        return parts

    def dispatch(self, method):
        parts = self.route_parts()
        try:
            self.route_request(method, parts)
        except ValidationError as exc:
            self.send_error_json(400, str(exc))
        except ConfigError as exc:
            self.send_error_json(503, str(exc))
        except Exception:
            self.send_error_json(500, "Server error")

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def do_DELETE(self):
        self.dispatch("DELETE")

    def require_admin(self):
        if token_valid(self.cookie_token()):
            return True
        self.send_error_json(401, "Log in first")
        return False

    def route_request(self, method, parts):
        if parts == ["content"] and method == "GET":
            try:
                return self.send_json(200, load_content())
            except ConfigError as exc:
                # Storage is missing or failing: still show the original apps so the
                # page and admin are usable, and tell logged-in admins why.
                data = json.loads(json.dumps(DEFAULT_CONTENT))
                data["warning"] = str(exc) if token_valid(self.cookie_token()) else "Storage is unavailable."
                return self.send_json(200, data)

        if parts == ["session"] and method == "GET":
            return self.send_json(200, {"authenticated": token_valid(self.cookie_token())})

        if parts == ["login"] and method == "POST":
            payload = self.read_json()
            time.sleep(0.4)  # slow down password guessing
            candidate = payload.get("password")
            if not isinstance(candidate, str) or not password_ok(candidate):
                return self.send_error_json(401, "Wrong password")
            return self.send_json(200, {"ok": True}, {"Set-Cookie": self.cookie(make_token(), SESSION_TTL)})

        if parts == ["logout"] and method == "POST":
            return self.send_json(200, {"ok": True}, {"Set-Cookie": self.cookie("", 0)})

        if not self.require_admin():
            return

        if parts == ["upload"] and method == "POST":
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype not in IMAGE_TYPES:
                raise ValidationError("Upload a PNG, JPEG, WebP or GIF image")
            raw = self.read_body(MAX_UPLOAD)
            return self.send_json(201, {"url": store_image(ctype, raw)})

        if parts == ["background"] and method == "PUT":
            payload = self.read_json()
            data = load_content()
            data["background"] = {"imageUrl": clean_url(payload.get("imageUrl"), "image", required=False)}
            save_content(data)
            return self.send_json(200, data["background"])

        if parts == ["lockscreen"] and method == "PUT":
            payload = self.read_json()
            data = load_content()
            data["lockscreen"] = clean_lockscreen(payload)
            save_content(data)
            return self.send_json(200, data["lockscreen"])

        if parts == ["storepage"] and method == "PUT":
            payload = self.read_json()
            data = load_content()
            data["storePage"] = copy.deepcopy(DEFAULT_STORE_PAGE) if payload.get("reset") else clean_store_page(payload)
            save_content(data)
            return self.send_json(200, data["storePage"])

        if parts == ["settings"] and method == "PUT":
            payload = self.read_json()
            allowed = {"clock": clean_clock, "dock": clean_dock, "homeWidgets": clean_home_widgets}
            if not any(k in payload for k in allowed):
                raise ValidationError("Send clock, dock or homeWidgets")
            data = load_content()
            for key, clean in allowed.items():
                if key in payload:
                    data[key] = clean(payload[key] or {})
            save_content(data)
            return self.send_json(200, {k: data[k] for k in allowed})

        if parts == ["general"] and method == "PUT":
            payload = self.read_json()
            data = load_content()
            data["general"] = copy.deepcopy(DEFAULT_GENERAL) if payload.get("reset") else clean_general(payload)
            save_content(data)
            return self.send_json(200, data["general"])

        if parts == ["colors"] and method == "PUT":
            payload = self.read_json()
            data = load_content()
            data["colors"] = {
                "background": clean_color(payload.get("background"), "background"),
                "text": clean_color(payload.get("text"), "text"),
                "accent": clean_color(payload.get("accent"), "accent"),
            }
            save_content(data)
            return self.send_json(200, data["colors"])

        if len(parts) in (1, 2) and parts[0] in ("apps", "notes"):
            return self.handle_collection(method, parts)

        return self.send_error_json(404, "Unknown endpoint")

    def handle_collection(self, method, parts):
        kind = parts[0]
        is_app = kind == "apps"
        data = load_content()
        items = data[kind]

        if len(parts) == 1 and method == "POST":
            payload = self.read_json()
            item = app_from_payload(payload) if is_app else note_from_payload(payload)
            items.append(item)
            save_content(data)
            return self.send_json(201, item)

        if len(parts) == 2 and method in ("PUT", "DELETE"):
            index = find_index(items, parts[1])
            if index < 0:
                return self.send_error_json(404, "Item not found")
            if method == "DELETE":
                removed = items.pop(index)
                save_content(data)
                return self.send_json(200, {"deleted": removed["id"]})
            payload = self.read_json()
            existing_id = items[index]["id"]
            item = app_from_payload(payload, existing_id) if is_app else note_from_payload(payload, existing_id)
            if is_app and "popup" not in payload:
                item["popup"] = items[index].get("popup")
            items[index] = item
            save_content(data)
            return self.send_json(200, item)

        return self.send_error_json(404, "Unknown endpoint")
