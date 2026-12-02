"""The court (朝堂): serve every review page in one folder, keep notes as they are written,
and deliver each page once, only to the agent that sent it.

  court/
    tea-timer-demo/        a page built by `zouzhe build` (index.html, meta.json, media/)
    another-page/
    .zouzhe-state/<slug>/  notes.json, pasted images, receipts (never served)

Before submit: every click, note and pasted image is saved on the server, nothing is sent.
On submit (朕知道了): the whole page is delivered to that page's sender (meta.json "from").
A page without a sender is never delivered; the page says so.
"""
import base64
import hashlib
import html
import json
import os
import re
import secrets
import subprocess
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

MAX_PASTE = 10 * 1024 * 1024
MAX_JSON = 1024 * 1024
MAX_IMAGES = 6
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9._-]{1,80}")
MAGIC = {b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"GIF8": ".gif", b"RIFF": ".webp"}
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
         ".webp": "image/webp", ".mp4": "video/mp4", ".html": "text/html; charset=utf-8"}


def now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def sniff(data):
    for sig, ext in MAGIC.items():
        if data.startswith(sig):
            return None if ext == ".webp" and data[8:12] != b"WEBP" else ext
    return None


# ---------------------------------------------------------------- delivery

def deliver(reply, payload, cwd, timeout=20):
    """Send one payload to one sender. Returns (ok, detail). reply is meta.json["from"]["reply"]."""
    kind = reply.get("kind")
    body = json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8")
    try:
        if kind == "inbox":
            d = Path(reply["path"])
            d.mkdir(parents=True, exist_ok=True)
            name = f'{payload["slug"]}--{payload["submission"]}.json'
            tmp = d / ("." + name + ".tmp")
            tmp.write_bytes(body)
            os.replace(tmp, d / name)
            return True, str(d / name)
        if kind == "webhook":
            req = urllib.request.Request(reply["url"], data=body, method="POST",
                                         headers={"Content-Type": "application/json", **reply.get("headers", {})})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return 200 <= r.status < 300, f"HTTP {r.status}"
        if kind == "command":
            r = subprocess.run(reply["argv"], input=body, cwd=cwd, capture_output=True, timeout=timeout)
            return r.returncode == 0, f"exit {r.returncode}"
    except urllib.error.HTTPError as ex:
        return False, f"HTTP {ex.code}"
    except (urllib.error.URLError, OSError, subprocess.TimeoutExpired, KeyError) as ex:
        return False, ex.__class__.__name__
    return False, f"unknown reply kind {kind!r}"


# ---------------------------------------------------------------- one page

class Page:
    def __init__(self, page_dir, state_dir):
        self.dir = Path(page_dir)
        self.meta = json.loads((self.dir / "meta.json").read_text(encoding="utf-8"))
        self.slug = self.meta["slug"]
        self.state = Path(state_dir)
        (self.state / "paste").mkdir(parents=True, exist_ok=True)
        (self.state / "receipts").mkdir(exist_ok=True)
        self.file = self.state / "notes.json"
        self.lock = threading.Lock()
        self.ids = [s["id"] for s in self.meta["sections"]]

    @property
    def sender(self):
        f = self.meta.get("from") or {}
        return f if f.get("agent") and f.get("reply") else None

    def public_info(self):
        s = self.sender
        return {"slug": self.slug, "title": self.meta["title"],
                "from": (s or {}).get("agent") or (self.meta.get("from") or {}).get("agent") or "",
                "reply": s["reply"]["kind"] if s else None, "sections": len(self.ids)}

    def read(self):
        try:
            n = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            n = {}
        n.setdefault("sections", {})
        n.setdefault("final", {})
        n.setdefault("receipts", [])
        return n

    def write(self, n):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(n, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.file)

    def clean(self, sid, entry):
        out = {}
        sec = next((x for x in self.meta["sections"] if x["id"] == sid), {})
        allowed = {"", "ok", "no"} | {"pick:" + n for n in sec.get("media", [])}
        if entry.get("verdict") in allowed:
            out["verdict"] = entry["verdict"]
        if isinstance(entry.get("note"), str):
            out["note"] = entry["note"][:20000]
        imgs = entry.get("images") or []
        out["images"] = [u for u in imgs if isinstance(u, str) and re.fullmatch(r"api/paste/[0-9a-f]{20}\.(png|jpg|gif|webp)", u)][:MAX_IMAGES]
        out["at"] = now()
        return out

    def put(self, sid, entry):
        if sid != "__final" and sid not in self.ids:
            raise KeyError(sid)
        with self.lock:
            n = self.read()
            if sid == "__final":
                n["final"] = self.clean(sid, entry)
            else:
                n["sections"][sid] = self.clean(sid, entry)
            n["edited_at"] = now()
            self.write(n)
            return n

    def paste(self, data):
        ext = sniff(data)
        if not ext:
            raise ValueError("not a PNG/JPEG/GIF/WebP image")
        name = hashlib.sha256(data).hexdigest()[:20] + ext
        p = self.state / "paste" / name
        if not p.exists():
            p.write_bytes(data)
        return "api/paste/" + name

    def paste_path(self, name):
        if not re.fullmatch(r"[0-9a-f]{20}\.(png|jpg|gif|webp)", name):
            return None
        p = self.state / "paste" / name
        return p if p.is_file() else None

    def payload(self, n, number, page_url, embed):
        def imgs(urls):
            out = []
            for u in urls or []:
                p = self.paste_path(u.rsplit("/", 1)[-1])
                if p:
                    d = {"file": str(p), "url": page_url.rsplit("/", 1)[0] + "/" + u, "bytes": p.stat().st_size}
                    if embed:
                        d["data_base64"] = base64.b64encode(p.read_bytes()).decode()
                    out.append(d)
            return out
        secs = []
        for s in self.meta["sections"]:
            e = n["sections"].get(s["id"], {})
            v = e.get("verdict", "")
            secs.append({"id": s["id"], "title": s["title"], "verdict": "ok" if v.startswith("pick:") else v,
                         "picked": v[5:] if v.startswith("pick:") else "",
                         "note": e.get("note", ""), "images": imgs(e.get("images"))})
        return {"zouzhe": 1, "event": "submitted", "to": self.sender["agent"], "slug": self.slug,
                "title": self.meta["title"], "page_url": page_url, "submitted_at": now(), "submission": number,
                "sections": secs, "final": {"note": n["final"].get("note", ""), "images": imgs(n["final"].get("images"))}}

    def submit(self, final_note, page_url, cwd):
        """Returns (notes, error or None)."""
        if not self.sender:
            return self.read(), "no sender"
        with self.lock:
            n = self.read()
            if isinstance(final_note, str):
                n["final"]["note"] = final_note[:20000]
                n["final"]["at"] = now()
            number = len(n["receipts"]) + 1
            reply = self.sender["reply"]
            p = self.payload(n, number, page_url, embed=reply["kind"] == "webhook")
            ok, detail = deliver(reply, p, cwd)
            if not ok:
                self.write(n)
                return n, f"delivery failed ({reply['kind']}: {detail})"
            (self.state / "receipts" / f"{number}.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
            n["receipts"].append({"n": number, "at": p["submitted_at"], "to": p["to"], "via": reply["kind"]})
            n["submitted_at"] = p["submitted_at"]
            self.write(n)
            return n, None


# ---------------------------------------------------------------- the court

class Court:
    def __init__(self, root, state=None):
        root = Path(root).resolve()
        if (root / "meta.json").is_file():          # a single page folder
            self.pages_root, self.only = root.parent, root.name
        else:
            self.pages_root, self.only = root, None
        self.state = Path(state).resolve() if state else self.pages_root / ".zouzhe-state"
        self.state.mkdir(parents=True, exist_ok=True)
        self.cache = {}
        self.lock = threading.Lock()

    def page(self, slug):
        if not SLUG_RE.fullmatch(slug) or (self.only and slug != self.only):
            return None
        d = self.pages_root / slug
        if not (d / "meta.json").is_file() or not (d / "index.html").is_file():
            return None
        with self.lock:
            p = self.cache.get(slug)
            mt = (d / "meta.json").stat().st_mtime
            if not p or p[0] != mt:
                p = (mt, Page(d, self.state / slug))
                self.cache[slug] = p
            return p[1]

    def pages(self):
        names = [self.only] if self.only else sorted(x.name for x in self.pages_root.iterdir() if x.is_dir())
        return [p for p in (self.page(n) for n in names) if p]


def court_index(court, key_q):
    rows = []
    listed = [(p, p.read()) for p in court.pages()]
    listed.sort(key=lambda x: x[0].meta.get("made_at", ""), reverse=True)
    listed.sort(key=lambda x: bool(x[1].get("submitted_at")))   # waiting first, newest first
    en = bool(listed) and all(p.meta.get("lang") == "en" for p, _ in listed)
    L = ({"title": "Memorials", "sub": "{n} waiting · tap to review", "sent": "Sent", "nosender": "No sender",
          "wait": "Waiting", "none": "No pages yet.", "lang": "en"} if en else
         {"title": "奏折", "sub": "待批 {n} 本 · 点开批阅", "sent": "已呈", "nosender": "无来路",
          "wait": "待批", "none": "还没有折子。", "lang": "zh"})
    for p, n in listed:
        info = p.public_info()
        done = sum(1 for s in p.ids if (n["sections"].get(s) or {}).get("verdict") or (n["sections"].get(s) or {}).get("note"))
        if n.get("submitted_at"):
            state = f'{L["sent"]} · {n["submitted_at"][11:16]}'
        elif not info["reply"]:
            state = L["nosender"]
        else:
            state = f"{L['wait']} · {done}/{info['sections']}"
        rows.append(f'<a class="m{" done" if n.get("submitted_at") else ""}" href="{quote(p.slug)}/index.html{key_q}">'
                    f'<b>{html.escape(info["title"])}</b><span>{html.escape(info["from"] or "—")}</span><i>{state}</i></a>')
    body = "".join(rows) or f'<p class="none">{L["none"]}</p>'
    return f"""<!doctype html><html lang="{L['lang']}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>{L['title']}</title><style>
:root{{color-scheme:light}}
body{{margin:0;background:#fdf8f9;color:#43343b;font-family:-apple-system,"PingFang SC","Noto Sans CJK SC",sans-serif;text-align:center}}
h1{{font-size:24px;margin:0;padding:calc(env(safe-area-inset-top) + 40px) 22px 6px;font-weight:600;letter-spacing:.2em}}p.sub{{color:#a9929b;font-size:12.5px;margin:0 0 18px}}
main{{max-width:620px;margin:0 auto;padding:0 14px 40px}}a.m{{display:block;margin:0 0 12px;padding:16px;border-radius:20px;background:#ffffff;border:1px solid #f0e2e7;color:inherit;text-decoration:none}}
a.m b{{display:block;font-size:16px;font-weight:600;margin-bottom:4px}}a.m span{{display:block;color:#a9929b;font-size:12.5px}}a.m i{{display:inline-block;margin-top:8px;font-style:normal;font-size:12px;color:#c9557a}}a.m.done i{{color:#a9929b}}.none{{color:#a9929b}}
footer{{color:#a9929b;font-size:11.5px;padding:0 0 calc(env(safe-area-inset-bottom) + 30px)}}</style></head><body><h1>{L['title']}</h1><p class="sub">{L['sub'].format(n=sum(1 for _, n in listed if not n.get("submitted_at")))}</p><main>{body}</main><footer>Roronoa &amp; Haruka · From Raincove ♡</footer></body></html>"""


def make_handler(court, key, quiet=False, public_url=None):
    class H(BaseHTTPRequestHandler):
        server_version = "zouzhe"

        def log_message(self, fmt, *args):
            if not quiet:
                super().log_message(fmt, *args)

        # -- plumbing
        def send(self, code, data, ctype, extra=()):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def json(self, code, obj):
            self.send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def body(self, limit):
            n = int(self.headers.get("Content-Length") or 0)
            if n > limit:
                raise ValueError("too large")
            return self.rfile.read(n)

        def authed(self):
            """Key from ?k= (then remembered in a cookie) or from the cookie."""
            if not key:
                return True, []
            q = parse_qs(urlsplit(self.path).query).get("k", [""])[0]
            c = SimpleCookie(self.headers.get("Cookie") or "")
            if q and secrets.compare_digest(q, key):
                return True, [("Set-Cookie", f"zz={key}; Path=/; Max-Age=31536000; SameSite=Lax; HttpOnly")]
            if "zz" in c and secrets.compare_digest(c["zz"].value, key):
                return True, []
            return False, []

        def route(self):
            ok, cookie = self.authed()
            if not ok:
                self.send(403, "这页要带钥匙打开：用服务启动时打印的完整链接。\nOpen the full link printed when the server started (it carries the key).\n".encode(), "text/plain; charset=utf-8")
                return None
            parts = [unquote(x) for x in urlsplit(self.path).path.split("/") if x]
            return parts, cookie

        def page_url(self, page):
            base = public_url or f"http://{self.headers.get('Host') or 'localhost'}/"
            return base.rstrip("/") + f"/{page.slug}/index.html"

        # -- methods
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            r = self.route()
            if r is None:
                return
            parts, cookie = r
            if not parts:
                if court.only:
                    return self.send(302, b"", "text/plain", [("Location", f"/{court.only}/index.html"), *cookie])
                return self.send(200, court_index(court, "").encode("utf-8"), TYPES[".html"], cookie)
            page = court.page(parts[0])
            if not page:
                return self.json(404, {"error": "no such page"})
            rest = parts[1:]
            if rest in ([], ["index.html"]):
                if not rest:
                    return self.send(302, b"", "text/plain", [("Location", f"/{page.slug}/index.html"), *cookie])
                return self.send(200, (page.dir / "index.html").read_bytes(), TYPES[".html"], cookie)
            if len(rest) == 2 and rest[0] == "media" and not rest[1].startswith("."):
                f = page.dir / "media" / rest[1]
                if f.is_file() and rest[1] in page.meta.get("media", {}):
                    return self.send(200, f.read_bytes(), TYPES.get(f.suffix.lower(), "application/octet-stream"), cookie)
                return self.json(404, {"error": "not found"})
            if rest == ["api", "notes"]:
                return self.json(200, {"zouzhe": 1, "page": page.public_info(), "notes": page.read()})
            if len(rest) == 3 and rest[:2] == ["api", "paste"]:
                f = page.paste_path(rest[2])
                if f:
                    return self.send(200, f.read_bytes(), TYPES[f.suffix], cookie)
            if len(rest) == 3 and rest[:2] == ["api", "receipt"] and rest[2].isdigit():
                f = page.state / "receipts" / f"{int(rest[2])}.json"
                if f.is_file():
                    data = json.loads(f.read_text(encoding="utf-8"))
                    for s in data["sections"] + [data["final"]]:
                        for i in s["images"]:
                            i.pop("data_base64", None)
                    return self.json(200, data)
            return self.json(404, {"error": "not found"})

        def do_PUT(self):
            r = self.route()
            if r is None:
                return
            parts, _ = r
            page = court.page(parts[0]) if parts else None
            if not page or len(parts) != 4 or parts[1:3] != ["api", "notes"]:
                return self.json(404, {"error": "not found"})
            try:
                entry = json.loads(self.body(MAX_JSON) or b"{}")
                if not isinstance(entry, dict):
                    raise ValueError
                return self.json(200, {"zouzhe": 1, "page": page.public_info(), "notes": page.put(parts[3], entry)})
            except KeyError:
                return self.json(404, {"error": "unknown section"})
            except ValueError:
                return self.json(400, {"error": "bad request"})

        def do_POST(self):
            r = self.route()
            if r is None:
                return
            parts, _ = r
            page = court.page(parts[0]) if parts else None
            if not page or len(parts) != 3 or parts[1] != "api":
                return self.json(404, {"error": "not found"})
            try:
                if parts[2] == "paste":
                    return self.json(200, {"url": page.paste(self.body(MAX_PASTE))})
                if parts[2] == "submit":
                    b = json.loads(self.body(MAX_JSON) or b"{}")
                    n, err = page.submit(b.get("final_note") if isinstance(b, dict) else None,
                                         self.page_url(page), str(court.pages_root))
                    if err == "no sender":
                        return self.json(409, {"error": err, "page": page.public_info(), "notes": n})
                    if err:
                        self.log_message("%s: %s", page.slug, err)
                        return self.json(502, {"error": err, "page": page.public_info(), "notes": n})
                    return self.json(200, {"zouzhe": 1, "page": page.public_info(), "notes": n})
            except ValueError as ex:
                return self.json(400, {"error": str(ex) or "bad request"})
            return self.json(404, {"error": "not found"})

    return H


def serve(root, state=None, host="127.0.0.1", port=8765, key=None, quiet=False, public_url=None):
    """Return a ready-to-run server; call .serve_forever(). key=None disables the access key."""
    court = Court(root, state)
    httpd = ThreadingHTTPServer((host, port), make_handler(court, key, quiet, public_url))
    httpd.court = court
    httpd.key = key
    return httpd


def new_key():
    return secrets.token_urlsafe(12)


def lan_ip():
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))   # TEST-NET address: no packet is sent for UDP connect
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
