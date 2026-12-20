"""Local development server: the static site plus the same API as Vercel.

Run:  python backend/dev_server.py --port 8080
Uses backend/data/content.json and backend/uploads instead of Vercel KV and Blob.
Admin password is "helloadmin" unless ADMIN_PASSWORD is set.
"""

import argparse
import importlib.util
import mimetypes
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "aleksandrov-cv-copy"
UPLOADS = ROOT / "backend" / "uploads"

spec = importlib.util.spec_from_file_location("api_index", ROOT / "api" / "index.py")
api_index = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api_index)


class DevHandler(api_index.handler):
    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path.startswith("/api/"):
            return api_index.handler.do_GET(self)
        if path.startswith("/uploads/"):
            return self.send_file(UPLOADS / path[len("/uploads/"):])
        target = SITE / path.lstrip("/")
        if target.is_dir():
            target = target / "index.html"
        return self.send_file(target)

    def send_file(self, path):
        if not path.is_file() or ".." in path.parts:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(str(path))[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), DevHandler)
    print(f"Dev server: http://127.0.0.1:{args.port}  (admin: /admin)", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
