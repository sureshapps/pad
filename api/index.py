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
        raise ConfigError(f"Supabase returned {exc.code}")
    except (urllib.error.URLError, OSError):
        raise ConfigError("Could not reach Supabase")


def load_content():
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


def app_from_payload(payload, existing_id=None):
    name = clean_text(payload.get("name"), "name", 60)
    return {
        "id": existing_id or slugify(name),
        "name": name,
        "href": clean_url(payload.get("href"), "link"),
        "icon": clean_url(payload.get("icon"), "icon"),
    }


def note_from_payload(payload, existing_id=None):
    return {
        "id": existing_id or uuid.uuid4().hex[:8],
        "title": clean_text(payload.get("title"), "title", 120),
        "body": clean_text(payload.get("body"), "body", 600),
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
            items[index] = item
            save_content(data)
            return self.send_json(200, item)

        return self.send_error_json(404, "Unknown endpoint")
