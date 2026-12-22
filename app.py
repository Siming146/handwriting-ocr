"""Loopback-only OCR UI. Never serve arbitrary paths or save submitted images."""
import argparse
import json
import re
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ocr import InputError, MAX_BYTES, recognize
from samples import sample
from math_assets import KATEX
from math_ocr import recognize_math
from math_samples import EXAMPLES, example
from mixed_ocr import recognize_mixed
from probe_context import note_example, NOTE_EXAMPLES
from build_tablet import DATA, TABLET, SCRIPTS
from review_ink import review

STATIC = Path(__file__).resolve().parent / "web"
ASSETS = {"/": ("pen.html", "text/html"), "/pen.css": ("pen.css", "text/css"),
          "/image": ("math.html", "text/html"), "/math.css": ("math.css", "text/css"),
          "/math.js": ("math.js", "text/javascript"),
          "/text": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}
ASSETS.update({"/"+name: (name, "text/javascript") for name in SCRIPTS if name != DATA.name})


class Handler(BaseHTTPRequestHandler):
    def send_data(self, status, content_type, data):
        self.send_response(status)
        if content_type == "application/octet-stream":
            self.send_header("Content-Disposition", 'attachment; filename="modu-ink.html"')
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' blob: data:; "
                         "style-src 'self' 'unsafe-inline'; object-src 'none'; "
                         "frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def reply(self, status, obj):
        self.send_data(status, "application/json; charset=utf-8",
                       json.dumps(obj, ensure_ascii=False).encode())

    def local_request(self):
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        return (host in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
                and (not origin or origin == f"http://{host}"))

    def do_GET(self):
        if not self.local_request():
            return self.reply(403, {"error": "仅允许本机访问。"})
        path = urlsplit(self.path).path
        if path in ("/tablet", "/ink-data.js"):
            resource = TABLET if path == "/tablet" else DATA
            if not resource.is_file():
                return self.reply(503, {"error": "请运行 build_tablet.py 生成离线版。"})
            mime = "application/octet-stream" if resource == TABLET else "text/javascript; charset=utf-8"
            return self.send_data(200, mime, resource.read_bytes())
        if path in ASSETS:
            name, mime = ASSETS[path]
            return self.send_data(200, mime + "; charset=utf-8", (STATIC / name).read_bytes())
        if re.fullmatch(r"/katex/(?:katex\.min\.(?:js|css)|fonts/KaTeX_[\w-]+\.woff2)", path):
            asset = KATEX / path.removeprefix("/katex/")
            if asset.is_file():
                mime = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2"}
                return self.send_data(200, mime[asset.suffix], asset.read_bytes())
        if path.startswith("/ink/") and path[5:] in (EXAMPLES.keys() | NOTE_EXAMPLES.keys()):
            try:
                get_sample = note_example if path[5:] in NOTE_EXAMPLES else example
                return self.send_data(200, "image/png", get_sample(path[5:]))
            except (KeyError, OSError, ValueError):
                return self.reply(503, {"error": "请运行 math_assets.py 准备样例。"})
        if path in ("/sample.jpg", "/sample.png"):
            page = path == "/sample.png"
            try:
                data = sample(None if page else 4)
            except (ValueError, OSError):
                data = None
            if data:
                return self.send_data(200, "image/png" if page else "image/jpeg", data)
            return self.send_data(204, "text/plain", b"")
        if path == "/health":
            return self.reply(200, {"app": "handwriting-ocr", "status": "ok", "primary": "ink",
                                    "tablet": TABLET.exists() and DATA.exists()})
        self.reply(404, {"error": "没有此资源。"})

    def do_POST(self):
        url = urlsplit(self.path)
        if not self.local_request():
            return self.reply(403, {"error": "仅允许本机访问。"})
        if url.path not in ("/ocr", "/math", "/mixed", "/review-ink"):
            return self.reply(404, {"error": "没有此接口。"})
        if url.path == "/review-ink":
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "请选择单行笔迹坐标。"})
        elif self.headers.get_content_type() not in ("image/png", "image/jpeg", "image/webp"):
            return self.reply(415, {"error": "请选择 JPG、PNG 或 WebP 图片。"})
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length) > 9 or not 0 < int(length) <= MAX_BYTES:
            return self.reply(413, {"error": "请选择 15 MB 以内的图片。"})
        params = parse_qs(url.query)
        try:
            raw = self.rfile.read(int(length))
            if url.path == "/review-ink":
                result = review(raw)
            elif url.path == "/mixed":
                result = recognize_mixed(raw)
            elif url.path == "/math":
                result = recognize_math(raw, params.get("mode", ["formula"])[0])
            else:
                result = recognize(raw, params.get("mode", ["page"])[0], params.get("size", ["small"])[0])
        except InputError as exc:
            return self.reply(400, {"error": str(exc)})
        except Exception as exc:
            print(f"OCR error: {type(exc).__name__}", flush=True)
            if url.path in ("/mixed", "/math"):
                return self.reply(500, {"error": "识别失败。请检查输入图片及 math_assets.py 的安装结果。"})
            return self.reply(500, {"error": "识别失败。请试用快速模型，或检查模型是否已下载。"})
        self.reply(200, result)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description="启动本机手写识别服务")
    args.add_argument("--port", type=int, default=8765)
    args.add_argument("--open", action="store_true")
    options = args.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", options.port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Handwriting OCR  {url}  (Ctrl+C to exit)", flush=True)
        if options.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
