"""Local-only JS API verification server."""
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

from dotenv import dotenv_values
import httpx

HERE = Path(__file__).resolve().parent
ENV = dotenv_values(HERE.parents[1] / ".env")
RAW = HERE.parent / "results/raw"
KEY = ENV.get("AMAP_JS_API_KEY")
CODE = ENV.get("AMAP_JS_SECURITY_CODE")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send_body(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/":
            script = "https://webapi.amap.com/maps?" + urlencode({"v": "2.0", "key": KEY})
            page = (HERE / "index.html").read_text().replace("AMAP_SCRIPT", html.escape(script))
            self.send_body(200, page.encode(), "text/html; charset=utf-8")
        elif url.path == "/points":
            points = json.loads(max(RAW.glob("configured-*/points.json")).read_text())
            data = [{k: row.get(k) for k in ("name", "address", "location")}
                    for row in points if row.get("city") == "北京市"]
            self.send_body(200, json.dumps(data).encode(), "application/json")
        elif url.path.startswith("/_AMapService/"):
            path = url.path.removeprefix("/_AMapService/")
            if not path.startswith(("v3/", "v4/", "v5/")):
                self.send_error(404)
                return
            params = dict(parse_qsl(url.query))
            params["jscode"] = CODE
            try:
                result = httpx.get("https://restapi.amap.com/" + path, params=params,
                                   timeout=10, follow_redirects=False)
            except httpx.HTTPError:
                self.send_error(502)
                return
            body = result.content.replace(CODE.encode(), b"[REDACTED]")
            self.send_body(result.status_code, body, result.headers.get(
                "Content-Type", "application/octet-stream"))
        else:
            self.send_error(404)


if __name__ == "__main__":
    if not KEY or not CODE or not list(RAW.glob("configured-*/points.json")):
        raise SystemExit("Missing JS credentials or verified POI evidence")
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
