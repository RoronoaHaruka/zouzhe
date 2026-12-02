import io
import json
import shutil
import struct
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zouzhe import media
from zouzhe.build import ManifestError, build
from zouzhe.check import report, static_checks
from zouzhe.server import serve

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "zouzhe" / "demo"


def png(w, h):
    import zlib
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def media_dir(self, manifest, files=None):
        d = self.tmp / "src"
        d.mkdir(exist_ok=True)
        for name, data in (files or {"a.png": png(30, 20)}).items():
            (d / name).write_bytes(data)
        (d / "zouzhe.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        return d


def one_section(**kw):
    m = {"slug": "t-1", "title": "T", "sections": [{"id": "a", "title": "A", "desc": "one line", "files": ["a.png"]}]}
    m.update(kw)
    return m


class MediaTests(Tmp):
    def test_image_sizes(self):
        p = self.tmp / "x.png"
        p.write_bytes(png(37, 11))
        self.assertEqual(media.image_size(p), (37, 11))
        self.assertEqual(media.image_size(DEMO / "home-oolong.png"), (780, 1600))

    def test_faststart(self):
        self.assertTrue(media.is_faststart(DEMO / "tap-start.mp4"))
        p = self.tmp / "slow.mp4"
        p.write_bytes(struct.pack(">I4s", 16, b"ftyp") + b"isom\0\0\0\0" + struct.pack(">I4s", 8, b"mdat") + struct.pack(">I4s", 8, b"moov"))
        self.assertFalse(media.is_faststart(p))


class BuildTests(Tmp):
    def test_demo_builds_and_checks(self):
        out = build(DEMO, self.tmp / "page")
        res = static_checks(out)
        self.assertTrue(all(ok is not False for _, ok, _ in res), res)
        html = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn("朕知道了", html)
        self.assertIn("<video", html)
        meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
        # original pixels and original bytes for images
        self.assertEqual(meta["media"]["home-oolong.png"]["w"], 780)
        self.assertEqual((out / "media" / "home-oolong.png").read_bytes(), (DEMO / "home-oolong.png").read_bytes())

    def test_english_ui(self):
        out = build(DEMO, self.tmp / "en", manifest=DEMO / "zouzhe.en.json")
        html = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="dbtn">Acknowledged<', html)
        self.assertTrue(">朕知道了<" not in html)
        self.assertTrue(all(ok is not False for _, ok, _ in static_checks(out)))

    def test_every_section_needs_a_description(self):
        m = one_section()
        del m["sections"][0]["desc"]
        with self.assertRaises(ManifestError) as cm:
            build(self.media_dir(m), self.tmp / "p")
        self.assertTrue(any("desc" in p for p in cm.exception.problems))

    def test_missing_file_and_bad_slug(self):
        m = one_section(slug="Bad Slug")
        m["sections"][0]["files"] = ["nope.png", "../a.png"]
        with self.assertRaises(ManifestError) as cm:
            build(self.media_dir(m), self.tmp / "p")
        text = "\n".join(cm.exception.problems)
        self.assertIn("slug", text)
        self.assertIn("nope.png", text)
        self.assertIn("../a.png", text)

    def test_refuses_to_overwrite(self):
        src = self.media_dir(one_section())
        out = build(src, self.tmp / "p")
        with self.assertRaises(ManifestError):
            build(src, out)
        build(src, out, force=True)  # our own page: allowed with --force
        foreign = self.tmp / "foreign"
        foreign.mkdir()
        (foreign / "keep.txt").write_text("mine")
        with self.assertRaises(ManifestError):
            build(src, foreign, force=True)
        self.assertEqual((foreign / "keep.txt").read_text(), "mine")

    def test_html_is_escaped(self):
        m = one_section(title="<script>alert(1)</script>")
        out = build(self.media_dir(m), self.tmp / "p")
        self.assertTrue("<script>alert(1)" not in (out / "index.html").read_text(encoding="utf-8"))

    def test_check_catches_removed_final_block(self):
        out = build(self.media_dir(one_section()), self.tmp / "p")
        idx = out / "index.html"
        html = idx.read_text(encoding="utf-8")
        start = html.index('<div class="final"')
        end = html.index("</main>")
        idx.write_text(html[:start] + html[end:], encoding="utf-8")
        res = dict((n, ok) for n, ok, _ in static_checks(out))
        self.assertFalse(res["final block"])
        self.assertEqual(report(static_checks(out), io.StringIO()), 1)


class Hook(BaseHTTPRequestHandler):
    got = []

    def do_POST(self):
        Hook.got.append((self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


def sender(agent, **reply):
    return {"agent": agent, "reply": reply}


class CourtTests(Tmp):
    def open_court(self, key=None):
        httpd = serve(self.tmp / "court", state=self.tmp / "state", port=0, key=key, quiet=True)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return f"http://127.0.0.1:{httpd.server_address[1]}/"

    def page(self, slug, frm):
        m = json.loads((DEMO / "zouzhe.json").read_text(encoding="utf-8"))
        m["slug"] = slug
        mf = self.tmp / f"{slug}.json"
        mf.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
        return build(DEMO, self.tmp / "court" / slug, manifest=mf, sender=frm)

    def req(self, base, method, path, body=None, ctype="application/json", cookie=None):
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        h = {"Content-Type": ctype}
        if cookie:
            h["Cookie"] = cookie
        r = urllib.request.Request(base + path, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as ex:
            return ex.code, ex.read()

    def test_notes_saved_as_written_and_delivered_once_to_the_sender(self):
        inbox = self.tmp / "inbox-a"
        self.page("p-a", sender("agent-a", inbox=str(inbox)))
        base = self.open_court()
        code, body = self.req(base, "GET", "p-a/api/notes")
        self.assertEqual(json.loads(body)["page"]["from"], "agent-a")
        url = json.loads(self.req(base, "POST", "p-a/api/paste", png(4, 4), "image/png")[1])["url"]
        self.assertEqual(self.req(base, "GET", "p-a/" + url)[0], 200)
        self.assertEqual(self.req(base, "PUT", "p-a/api/notes/home", {"verdict": "ok", "note": "brighter", "images": [url, "http://evil/x.png"]})[0], 200)
        self.assertEqual(self.req(base, "PUT", "p-a/api/notes/nope", {"note": "x"})[0], 404)
        self.assertEqual(self.req(base, "POST", "p-a/api/paste", b"not an image", "image/png")[0], 400)
        # progress survives a reload: a fresh GET returns what was written
        n = json.loads(self.req(base, "GET", "p-a/api/notes")[1])["notes"]
        self.assertEqual((n["sections"]["home"]["note"], n["sections"]["home"]["images"]), ("brighter", [url]))
        self.assertFalse(inbox.exists(), "nothing is delivered before submit")
        self.assertEqual(self.req(base, "POST", "p-a/api/submit", {"final_note": "all good"})[0], 200)
        files = sorted(inbox.iterdir())
        self.assertEqual([f.name for f in files], ["p-a--1.json"])
        p = json.loads(files[0].read_text(encoding="utf-8"))
        self.assertEqual(p["to"], "agent-a")
        home = next(s for s in p["sections"] if s["id"] == "home")
        self.assertEqual((home["verdict"], home["note"], len(home["images"])), ("ok", "brighter", 1))
        self.assertTrue(Path(home["images"][0]["file"]).is_file())
        self.assertEqual(p["final"]["note"], "all good")
        n = json.loads(self.req(base, "GET", "p-a/api/notes")[1])["notes"]
        self.assertEqual(n["receipts"][0]["to"], "agent-a")
        self.assertEqual(json.loads(self.req(base, "GET", "p-a/api/receipt/1")[1])["final"]["note"], "all good")
        self.req(base, "POST", "p-a/api/submit", {"final_note": "again"})
        self.assertEqual(len(list(inbox.iterdir())), 2)

    def test_two_agents_never_cross(self):
        ia, ib = self.tmp / "ia", self.tmp / "ib"
        self.page("p-a", sender("agent-a", inbox=str(ia)))
        self.page("p-b", sender("agent-b", inbox=str(ib)))
        base = self.open_court()
        self.req(base, "PUT", "p-a/api/notes/home", {"note": "for a"})
        self.req(base, "PUT", "p-b/api/notes/home", {"note": "for b"})
        self.assertEqual(self.req(base, "POST", "p-b/api/submit", {})[0], 200)
        self.assertFalse(ia.exists())
        p = json.loads(next(ib.iterdir()).read_text(encoding="utf-8"))
        self.assertEqual((p["to"], p["sections"][0]["note"]), ("agent-b", "for b"))
        self.assertEqual(self.req(base, "POST", "p-a/api/submit", {})[0], 200)
        p = json.loads(next(ia.iterdir()).read_text(encoding="utf-8"))
        self.assertEqual((p["to"], p["sections"][0]["note"]), ("agent-a", "for a"))
        self.assertEqual(len(list(ib.iterdir())), 1)
        index = self.req(base, "GET", "")[1].decode()
        self.assertIn("agent-a", index)
        self.assertIn("agent-b", index)

    def test_page_without_sender_is_never_delivered(self):
        self.page("p-x", None)
        base = self.open_court()
        html = self.req(base, "GET", "p-x/index.html")[1].decode()
        self.assertIn('id="nosender"', html)
        code, body = self.req(base, "POST", "p-x/api/submit", {"final_note": "kept"})
        self.assertEqual(code, 409)
        n = json.loads(self.req(base, "GET", "p-x/api/notes")[1])["notes"]
        self.assertEqual(n["receipts"], [])

    def test_webhook_and_command(self):
        Hook.got = []
        hook = ThreadingHTTPServer(("127.0.0.1", 0), Hook)
        threading.Thread(target=hook.serve_forever, daemon=True).start()
        self.addCleanup(hook.server_close)
        self.addCleanup(hook.shutdown)
        self.page("p-w", {"agent": "agent-w", "reply": {"webhook": f"http://127.0.0.1:{hook.server_address[1]}/in",
                                                         "headers": {"Authorization": "Bearer test"}}})
        out = self.tmp / "cmd-out.json"
        self.page("p-c", sender("agent-c", command=[sys.executable, "-c",
                                                    f"import sys; open({str(out)!r}, 'wb').write(sys.stdin.buffer.read())"]))
        base = self.open_court()
        url = json.loads(self.req(base, "POST", "p-w/api/paste", png(2, 2), "image/png")[1])["url"]
        self.req(base, "PUT", "p-w/api/notes/__final", {"note": "x", "images": [url]})
        self.assertEqual(Hook.got, [])
        self.assertEqual(self.req(base, "POST", "p-w/api/submit", {})[0], 200)
        auth, p = Hook.got[0]
        self.assertEqual((auth, p["to"]), ("Bearer test", "agent-w"))
        self.assertTrue(p["final"]["images"][0]["data_base64"])
        self.assertEqual(self.req(base, "POST", "p-c/api/submit", {"final_note": "via cmd"})[0], 200)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["final"]["note"], "via cmd")

    def test_failed_delivery_keeps_page_unsubmitted(self):
        self.page("p-f", sender("agent-f", webhook="http://127.0.0.1:9/unreachable"))
        base = self.open_court()
        code, _ = self.req(base, "POST", "p-f/api/submit", {"final_note": "keep me"})
        self.assertEqual(code, 502)
        n = json.loads(self.req(base, "GET", "p-f/api/notes")[1])["notes"]
        self.assertEqual((n["receipts"], n["final"]["note"]), ([], "keep me"))

    def test_key_and_no_traversal(self):
        self.page("p-k", sender("agent-k", inbox=str(self.tmp / "ik")))
        base = self.open_court(key="sekret")
        self.assertEqual(self.req(base, "GET", "p-k/index.html")[0], 403)
        self.assertEqual(self.req(base, "GET", "p-k/api/notes")[0], 403)
        self.assertEqual(self.req(base, "GET", "p-k/index.html?k=wrong")[0], 403)
        self.assertEqual(self.req(base, "GET", "p-k/index.html?k=sekret")[0], 200)
        ck = "zz=sekret"
        self.assertEqual(self.req(base, "GET", "p-k/api/notes", cookie=ck)[0], 200)
        for bad in ("p-k/meta.json", "p-k/api/paste/..%2fnotes.json", ".zouzhe-state/p-k/notes.json",
                    "p-k/media/..%2fmeta.json", "..%2f..%2fetc%2fpasswd"):
            self.assertEqual(self.req(base, "GET", bad, cookie=ck)[0], 404, bad)


class PickAndKeyTests(CourtTests):
    def test_pick_names_the_chosen_option(self):
        inbox = self.tmp / "ip"
        out = self.page("p-p", sender("agent-p", inbox=str(inbox)))
        html = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-v="pick:start-round.png"', html)
        base = self.open_court()
        self.req(base, "PUT", "p-p/api/notes/button", {"verdict": "pick:start-round.png"})
        self.req(base, "PUT", "p-p/api/notes/home", {"verdict": "pick:not-here.png", "note": "bogus pick dropped"})
        self.assertEqual(self.req(base, "POST", "p-p/api/submit", {})[0], 200)
        p = json.loads(next(inbox.iterdir()).read_text(encoding="utf-8"))
        secs = {x["id"]: x for x in p["sections"]}
        self.assertEqual((secs["button"]["verdict"], secs["button"]["picked"]), ("ok", "start-round.png"))
        self.assertEqual((secs["home"]["verdict"], secs["home"]["note"]), ("", "bogus pick dropped"))

    def test_key_survives_restart(self):
        from zouzhe.cli import _saved_key
        (self.tmp / "court").mkdir()
        k1 = _saved_key(self.tmp / "court", None)
        k2 = _saved_key(self.tmp / "court", None)
        self.assertEqual(k1, k2)
        self.assertEqual(oct((self.tmp / "court" / ".zouzhe-state" / "key").stat().st_mode & 0o777), "0o600")


class SenderTests(Tmp):
    def test_bad_sender_rejected(self):
        src = self.media_dir(one_section())
        for frm in ({"agent": "a"}, {"agent": "a", "reply": {"webhook": "ftp://x"}},
                    {"agent": "", "reply": {"inbox": "x"}}, {"agent": "a", "reply": {"inbox": "x", "webhook": "http://y"}}):
            with self.assertRaises(ManifestError, msg=frm):
                build(src, self.tmp / "p", sender=frm)


if __name__ == "__main__":
    unittest.main()
