"""HTTP API + viewer for Knowledge Globe (DESIGN_v0.1.md §4).

Read-only, with one exception Owner approved on 2026-11-19 (FOUNDATION §7, Ask box v1): POST /api/ask keeps a
question the app could not answer, on this machine only (see `_keep_question`)."""
import gzip
import hashlib
import json
import mimetypes
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import geography, graph, language

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The Earth's pictures are big and live outside git, in a server data folder
# shared by the dev and prod trees (scripts/build_earth.py writes it).
EARTH_DIR = os.path.join(
    os.environ.get("KG_EARTH_DIR") or os.path.join(os.path.dirname(REPO_DIR), "earth-data"), "derived")
# File names carry their version (day-4096.v1.jpg), so a browser keeps them for good.
FOREVER = "public, max-age=31536000, immutable"
# Ask box v1 (Owner, 2026-11-19): questions the app could not answer are kept on the LAN only, in a folder outside
# git beside the Earth's pictures. One line per question: the day, the words typed, the language, and what the
# matcher made of them. Never an address, a device or a time of day.
ASK_DIR = os.environ.get("KG_ASK_DIR") or os.path.join(os.path.dirname(REPO_DIR), "ask-data")
ASK_FILE = "questions.jsonl"
ASK_MAX_CHARS = 200          # one question
ASK_MAX_BODY = 2048          # one request
ASK_MAX_FILE = 2 * 1024 * 1024   # the whole list: past this nothing more is kept until Larry has read it
_ask_lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    server_version = "KnowledgeGlobe/0.1"

    def do_GET(self):
        path = self.path.split("?", 1)[0].rstrip("/") or "/"

        if path == "/":
            return self._send_viewer("explore.html")
        if path.startswith("/static/"):
            return self._send_static(path[len("/static/"):])
        if path.startswith("/earth/"):
            name = path[len("/earth/"):]
            # The lists change (clouds.json every hour, ice.json every day); the pictures they name never do.
            lists = ("manifest.json", "clouds/clouds.json", "lights/lights.json", "paleo/paleo.json", "ice/ice.json")
            cache = "no-cache" if name in lists else FOREVER
            return self._send_file(EARTH_DIR, name, cache)
        if path == "/explore":
            return self._send_viewer("explore.html")
        if path == "/api/graph":
            return self._send_graph()
        if path.startswith("/api/lang/") and path.endswith(".json"):
            # The words in another language (Owner, 2026-11-17); English needs none.
            try:
                return self._send_json(200, language.build(path[len("/api/lang/"):-len(".json")]))
            except language.LanguageError:
                return self._send_json(404, {"error": "unknown language"})

        self._send_json(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?", 1)[0].rstrip("/")
        if path != "/api/ask":
            return self._send_json(404, {"error": "not found"})
        # Only this site's own page may send: a JSON body cannot be posted from another site's form, and a
        # browser names the page's site in Origin.
        origin = self.headers.get("Origin")
        if origin and origin.split("://", 1)[-1] != self.headers.get("Host", ""):
            return self._send_json(403, {"error": "not from this site"})
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            return self._send_json(415, {"error": "json only"})
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._send_json(411, {"error": "length needed"})
        if not 0 < length <= ASK_MAX_BODY:
            return self._send_json(413, {"error": "too long"})
        try:
            asked = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._send_json(400, {"error": "not json"})
        line = _question_line(asked)
        if line is None:
            return self._send_json(400, {"error": "no question"})
        return self._send_json(200, {"kept": _keep_question(line)})

    def _send_viewer(self, name="index.html"):
        # The page itself changes with every build: a phone must ask again, never keep an old viewer.
        self._send_body(os.path.join(STATIC_DIR, name), "text/html; charset=utf-8", "no-cache")

    def _send_static(self, relative_path):
        """Serve versioned frontend assets without exposing arbitrary files."""
        return self._send_file(STATIC_DIR, relative_path, "public, max-age=86400")

    def _send_file(self, root, relative_path, cache):
        """Serve one file from under `root`, never anything outside it."""
        target = os.path.realpath(os.path.join(root, relative_path))
        static_root = os.path.realpath(root) + os.sep
        if not target.startswith(static_root) or not os.path.isfile(target):
            return self._send_json(404, {"error": "not found"})
        content_type = mimetypes.guess_type(target)[0] or "application/octet-stream"
        self._send_body(target, content_type, cache)

    def _send_body(self, target, content_type, cache):
        """One file, gzipped when it is text and the browser takes gzip (speed budget R5, 2026-11-25: the
        viewer and three.js went over a phone's line unpacked, 1.2 MB before the graph was even asked for)."""
        body, packed = _file_bytes(target, content_type)
        gz = packed is not None and "gzip" in self.headers.get("Accept-Encoding", "")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        if gz:
            self.send_header("Content-Encoding", "gzip")
        if packed is not None:
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(packed if gz else body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(packed if gz else body)

    def _send_graph(self):
        """The graph, built once per change of its inputs, sent gzipped, and not sent at all when the browser
        already holds it (the logo's fresh start was slow on a phone: 4.5 MB every time, Owner 2026-11-16)."""
        body, packed, tag = _graph_bytes()
        if tag in self.headers.get("If-None-Match", ""):
            self.send_response(304)
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return
        gz = "gzip" in self.headers.get("Accept-Encoding", "")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(packed if gz else body)))
        self.send_header("ETag", tag)
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(packed if gz else body)

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        # Every answer: the browser must not guess a different type than the one sent (audit R11).
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} - {fmt % args}")


# Text worth packing; pictures and models are packed already (JPEG, PNG, GLB's own compression) or barely shrink.
PACKED_TYPES = ("text/", "application/javascript", "application/json", "image/svg+xml")
_file_cache = {}
_file_lock = threading.Lock()


def _file_bytes(path, content_type):
    """(plain body, gzipped body or None), packed once per change of the file."""
    info = os.stat(path)
    key = (info.st_size, info.st_mtime_ns)
    with _file_lock:
        hit = _file_cache.get(path)
        if hit and hit[0] == key:
            return hit[1]
    with open(path, "rb") as fh:
        body = fh.read()
    if not content_type.startswith(PACKED_TYPES) or len(body) <= 1024:
        return body, None   # (pictures are not kept in memory)
    value = (body, gzip.compress(body, 6))
    with _file_lock:
        if len(_file_cache) > 512:
            _file_cache.clear()
        _file_cache[path] = (key, value)
    return value


_graph_cache = {"key": None, "value": None}
_graph_lock = threading.Lock()


def _graph_inputs():
    """Name, size and change time of every file the graph is built from: the data folder and the Earth's lists."""
    seen = []
    for top, _dirs, files in os.walk(os.path.join(REPO_DIR, "data")):
        for name in files:
            seen.append(os.path.join(top, name))
    if os.path.isdir(EARTH_DIR):
        seen += [entry.path for entry in os.scandir(EARTH_DIR) if entry.is_file()]
    stamps = []
    for name in sorted(seen):
        try:
            info = os.stat(name)
        except OSError:
            continue
        stamps.append((name, info.st_size, info.st_mtime_ns))
    return tuple(stamps)


def _graph_bytes():
    """(plain body, gzipped body, ETag), rebuilt only when an input file changes."""
    key = _graph_inputs()
    with _graph_lock:
        if _graph_cache["key"] != key:
            body = json.dumps(graph.build(geography.load(EARTH_DIR))).encode("utf-8")
            tag = '"' + hashlib.sha256(body).hexdigest()[:20] + '"'
            _graph_cache.update(key=key, value=(body, gzip.compress(body, 6), tag))
        return _graph_cache["value"]


def _question_line(asked):
    """The one line kept for a question, or None when there is none. Only these five fields, each cut to size:
    whatever else a page sends is dropped."""
    if not isinstance(asked, dict) or not isinstance(asked.get("q"), str):
        return None
    words = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", asked["q"]).split())[:ASK_MAX_CHARS]
    if len(words) < 2:
        return None

    def short(key, pattern):
        value = asked.get(key)
        return value if isinstance(value, str) and re.fullmatch(pattern, value) else None

    return {
        "day": time.strftime("%Y-%m-%d"),
        "q": words,
        "lang": short("lang", r"[a-z]{2}"),
        "thing": short("thing", r"[a-z0-9-]{1,80}"),
        "ask": short("ask", r"[a-z.-]{1,30}"),
    }


def _keep_question(line):
    """Add the question to the list on this machine; False when the list is full or cannot be written."""
    target = os.path.join(ASK_DIR, ASK_FILE)
    with _ask_lock:
        try:
            os.makedirs(ASK_DIR, mode=0o700, exist_ok=True)
            if os.path.exists(target) and os.path.getsize(target) >= ASK_MAX_FILE:
                return False
            with open(target, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
            os.chmod(target, 0o600)
        except OSError as error:
            print(f"ask: question not kept ({error.__class__.__name__})")
            return False
    return True


def serve(port):
    # Binds all interfaces by design: the viewer is used from other machines on
    # the LAN. Kept off the public internet at the network edge, not here.
    host = os.environ.get("HOST", "0.0.0.0")  # nosec B104
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"Knowledge Globe listening on http://{host}:{port}")
    httpd.serve_forever()
