"""Read-only health check for a built review page. Every item is PASS or FAIL."""
import json
import threading
from html.parser import HTMLParser
from pathlib import Path

from . import media
from .strings import STRINGS

MAX_BYTES = 90 * 1024 * 1024
PHONES = [(440, 956), (402, 874), (375, 667)]


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.generator = ""
        self.sections, self.srcs = [], []
        self.final_blocks = self.final_h2 = self.send_btns = 0
        self._h2 = None
        self._btn = None
        self._sec = None
        self._final = False
        self._texts = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("name") == "generator":
            self.generator = a.get("content") or ""
        if tag in ("img", "video") and a.get("src"):
            self.srcs.append((tag, a["src"], a.get("width"), a.get("height")))
        if tag == "section" and a.get("data-id"):
            self._sec = [a["data-id"], None]
            self.sections.append(self._sec)
        if tag == "div" and a.get("id") == "final":
            self.final_blocks += 1
            self._final = True
        if tag == "h2":
            self._h2 = ""
        if tag == "button" and a.get("id") == "dbtn":
            self._btn = ""

    def handle_endtag(self, tag):
        if tag == "h2" and self._h2 is not None:
            t = self._h2.strip()
            if self._final:
                self._texts.append(t)
            elif self._sec is not None and self._sec[1] is None:
                self._sec[1] = t
            self._h2 = None
        if tag == "button" and self._btn is not None:
            self._texts.append(self._btn.strip())
            self.send_btns += 1
            self._btn = None
        if tag == "section":
            self._sec = None

    def handle_data(self, d):
        if self._h2 is not None:
            self._h2 += d
        if self._btn is not None:
            self._btn += d


def static_checks(d):
    d = Path(d)
    res = []

    def add(name, ok, why):
        res.append((name, bool(ok), why))

    idx = d / "index.html"
    if not idx.is_file():
        add("page", False, "index.html missing")
        return res
    p = Page()
    p.feed(idx.read_text(encoding="utf-8"))
    add("generator", p.generator.startswith("zouzhe"), f"generator={p.generator or '(none)'}")
    try:
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        add("meta", False, f"meta.json unreadable: {ex}")
        return res
    s = STRINGS.get(meta.get("lang", "zh"), STRINGS["zh"])
    ok = p.final_blocks == 1 and p.send_btns == 1 and s["final_title"] in p._texts and s["submit"] in p._texts
    add("final block", ok, f"#final={p.final_blocks}, submit button={p.send_btns} (each must be 1, labelled {s['final_title']!r} / {s['submit']!r})")
    want = [(x["id"], x["title"]) for x in meta.get("sections", [])]
    got = [tuple(x) for x in p.sections]
    add("sections", want == got and want, f"{len(got)} sections match meta.json" if want == got else f"page {got} != meta {want}")
    rec = meta.get("media", {})
    missing, bad, total = [], [], 0
    for tag, src, w, h in p.srcs:
        f = d / src
        if not src.startswith("media/") or not f.is_file():
            missing.append(src)
            continue
        total += f.stat().st_size
        name = src[len("media/"):]
        r = rec.get(name, {})
        try:
            if tag == "img":
                size = media.image_size(f)
                if [r.get("w"), r.get("h")] != list(size) or (w and [int(w), int(h)] != list(size)):
                    bad.append(f"{name}: page {w}x{h}, file {size[0]}x{size[1]}, recorded {r.get('w')}x{r.get('h')}")
            else:
                if not media.is_faststart(f):
                    bad.append(f"{name}: moov after mdat (not faststart)")
                info = media.video_info(str(f))
                if info and info[2] <= 0:
                    bad.append(f"{name}: zero duration")
        except (ValueError, OSError) as ex:
            bad.append(f"{name}: {ex}")
    add("media files", not missing, f"{len(p.srcs)} referenced, all present" if not missing else "missing: " + ", ".join(missing))
    add("original size", not bad, "images keep their original pixels; videos are faststart MP4" if not bad else "; ".join(bad))
    add("total size", total <= MAX_BYTES, f"{total / 1048576:.1f} MB (limit {MAX_BYTES // 1048576} MB)")
    frm = meta.get("from")
    if frm:
        add("sender", True, f"from {frm['agent']}, notes go back by {frm['reply']['kind']}")
    else:
        res.append(("sender", None, "no sender: reviewable, but 朕知道了 delivers to no one (build with --from)"))
    return res


def browser_checks(d):
    """Open the page at three phone sizes with headless Chromium (needs `pip install playwright`)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return [("phone widths", None, "skipped: playwright not installed")]
    from .server import serve
    import tempfile
    tmp = tempfile.TemporaryDirectory()
    httpd = serve(d, state=tmp.name, port=0, key=None, quiet=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/{Path(d).resolve().name}/index.html"
    probs = []
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
            for w, h in PHONES:
                ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True)
                pg = ctx.new_page()
                errs = []
                pg.on("pageerror", lambda ex: errs.append(str(ex)[:120]))
                pg.on("console", lambda m: m.type == "error" and errs.append(m.text[:120]))
                pg.goto(url, wait_until="networkidle")
                r = pg.evaluate("""() => {
                  const de = document.documentElement, vw = de.clientWidth, out = {};
                  out.overflow = de.scrollWidth - vw;
                  out.asym = [...document.querySelectorAll('section,.final')].map(el => {
                    const b = el.getBoundingClientRect(); return Math.round(Math.abs(b.left - (vw - b.right)));
                  }).reduce((a, b) => Math.max(a, b), 0);
                  out.rowoff = [...document.querySelectorAll('.row')].map(r => {
                    const f = r.querySelector('figure').getBoundingClientRect(), b = r.getBoundingClientRect();
                    return Math.round(Math.abs((f.left + f.right) / 2 - (b.left + b.right) / 2));
                  }).reduce((a, b) => Math.max(a, b), 0);
                  const h1 = document.querySelector('h1').getBoundingClientRect();
                  out.h1off = Math.round(Math.abs((h1.left + h1.right) / 2 - vw / 2));
                  return out; }""")
                btn = pg.locator("#dbtn")
                for _ in range(3):
                    btn.scroll_into_view_if_needed()
                    pg.wait_for_timeout(150)
                box = btn.bounding_box()
                vis = box and 0 <= box["y"] and box["y"] + box["height"] <= h
                top = pg.evaluate("""() => { const b = document.getElementById('dbtn').getBoundingClientRect();
                  return document.elementFromPoint((b.left + b.right) / 2, (b.top + b.bottom) / 2) === document.getElementById('dbtn'); }""")
                if errs:
                    probs.append(f"{w}: script errors {errs[:2]}")
                if r["overflow"] > 0:
                    probs.append(f"{w}: horizontal overflow {r['overflow']}px")
                if r["asym"] > 1 or r["h1off"] > 1 or r["rowoff"] > 1:
                    probs.append(f"{w}: not symmetric (card margin diff {r['asym']}px, title offset {r['h1off']}px, first figure offset {r['rowoff']}px)")
                if not (vis and top):
                    probs.append(f"{w}: submit button not reachable")
                ctx.close()
            b.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        tmp.cleanup()
    sizes = ", ".join(str(w) for w, _ in PHONES)
    return [("phone widths", not probs, f"{sizes}: no script errors, no sideways scroll, symmetric margins and centred media, submit reachable" if not probs else "; ".join(probs))]


def run(d, browser=True):
    res = static_checks(d)
    if browser:
        res += browser_checks(d)
    return res


def report(res, out):
    fails = [n for n, ok, _ in res if ok is False]
    for n, ok, why in res:
        mark = "PASS" if ok else ("NOTE" if ok is None else "FAIL")
        print(f"  {mark}  {n}: {why}", file=out)
    print("  result: " + ("all pass" if not fails else "FAIL → " + ", ".join(fails)), file=out)
    return 1 if fails else 0
