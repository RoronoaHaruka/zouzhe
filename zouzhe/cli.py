"""zouzhe demo | build | serve | check"""
import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .build import ManifestError, build
from .check import report, run
from .server import lan_ip, new_key, serve

HERE = Path(__file__).resolve().parent
DEMO = HERE / "demo"


def _serve_args(p):
    p.add_argument("--lan", action="store_true", help="listen on your local network so a phone on the same Wi-Fi can open it")
    p.add_argument("--host", help="explicit bind address (default 127.0.0.1, or 0.0.0.0 with --lan)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--state", help="where notes, pasted images and receipts live (default: <court>/.zouzhe-state)")
    p.add_argument("--key", help="access key to require (default: a random key kept in <state>/key, reused on restart)")
    p.add_argument("--no-key", action="store_true", help="do not require a key (only for 127.0.0.1 or behind your own auth)")
    p.add_argument("--public-url", help="base URL readers use (for links inside delivered payloads)")


def _run_server(root, a, first_page=None):
    host = a.host or ("0.0.0.0" if a.lan else "127.0.0.1")
    key = None if a.no_key else (a.key or _saved_key(root, a.state))
    try:
        httpd = serve(root, state=a.state, host=host, port=a.port, key=key, public_url=a.public_url)
    except OSError as ex:
        print(f"FAIL  cannot listen on {host}:{a.port} ({ex.strerror or ex}). Is another court running? Try --port {a.port + 1}.", file=sys.stderr)
        return 2
    port = httpd.server_address[1]
    path = f"{first_page}/index.html" if first_page else ""
    q = f"?k={key}" if key else ""
    print("")
    print("  奏折 · the court is open")
    print(f"  this machine : http://localhost:{port}/{path}{q}")
    if host == "0.0.0.0":
        ip = lan_ip()
        if ip:
            print(f"  your phone   : http://{ip}:{port}/{path}{q}")
            import ipaddress
            if not ipaddress.ip_address(ip).is_private:
                print(f"  WARNING      : {ip} is a public address. Anyone with this link can open the court;")
                print("                 only the key protects it. Prefer your own HTTPS + login in front (see README, Security).")
    else:
        print("  your phone   : add --lan, then open the printed link on the same Wi-Fi")
    print(f"  all pages    : http://localhost:{port}/{q}")
    print(f"  notes kept in: {httpd.court.state}")
    print("  Ctrl-C to close the court. Notes are saved as they are written; nothing is sent until 朕知道了.")
    print("", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def _saved_key(root, state):
    """Reuse the court's key across restarts so links already sent keep working."""
    root = Path(root).resolve()
    base = Path(state).resolve() if state else (root.parent if (root / "meta.json").is_file() else root) / ".zouzhe-state"
    base.mkdir(parents=True, exist_ok=True)
    f = base / "key"
    if f.is_file() and f.read_text().strip():
        return f.read_text().strip()
    k = new_key()
    f.write_text(k + "\n")
    f.chmod(0o600)
    return k


def _sender(a):
    kinds = [k for k in ("reply_inbox", "reply_webhook", "reply_cmd") if getattr(a, k)]
    if not a.sender and not kinds:
        return None
    if not a.sender or len(kinds) != 1:
        raise ManifestError(["--from needs exactly one of --reply-inbox / --reply-webhook / --reply-cmd (and vice versa)"])
    reply = {"reply_inbox": {"inbox": a.reply_inbox},
             "reply_webhook": {"webhook": a.reply_webhook,
                               "headers": dict(h.split(":", 1) for h in a.reply_header) if a.reply_header else {}},
             "reply_cmd": {"command": a.reply_cmd}}[kinds[0]]
    if "headers" in reply:
        reply["headers"] = {k.strip(): v.strip() for k, v in reply["headers"].items()}
    return {"agent": a.sender, "reply": reply}


def selftest():
    """Two agents, one court, a scripted reviewer. Every step prints PASS/FAIL."""
    import tempfile
    import threading
    import urllib.request
    steps = []

    def step(name, ok, why=""):
        steps.append(ok)
        print(f"  {'PASS' if ok else 'FAIL'}  {name}{(': ' + why) if why else ''}")
        return ok

    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        court, ia, ib = t / "court", t / "inbox-a", t / "inbox-b"
        m = json.loads((DEMO / "zouzhe.json").read_text(encoding="utf-8"))
        for slug, agent, box in (("page-a", "agent-a", ia), ("page-b", "agent-b", ib)):
            m["slug"] = slug
            (t / f"{slug}.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
            build(DEMO, court / slug, manifest=t / f"{slug}.json", sender={"agent": agent, "reply": {"inbox": str(box)}})
        step("build two pages from two agents", all((court / s / "index.html").is_file() for s in ("page-a", "page-b")))
        res = run(court / "page-a", browser=False)
        step("health check", all(ok is not False for _, ok, _ in res))
        httpd = serve(court, port=0, key="selftest", quiet=True)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}/"

        def call(method, path, body=None, ctype="application/json", key=True):
            data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
            r = urllib.request.Request(base + path, data=data, method=method,
                                       headers={"Content-Type": ctype, **({"Cookie": "zz=selftest"} if key else {})})
            try:
                with urllib.request.urlopen(r) as resp:
                    return resp.status, resp.read()
            except urllib.error.HTTPError as ex:
                return ex.code, ex.read()
        try:
            step("page refuses visitors without the key", call("GET", "page-a/index.html", key=False)[0] == 403)
            step("page opens with the key", call("GET", "page-a/index.html")[0] == 200)
            code, body = call("POST", "page-a/api/paste", (DEMO / "start-round.png").read_bytes(), "image/png")
            url = json.loads(body).get("url", "")
            step("paste an image into a note", code == 200 and url.startswith("api/paste/"))
            call("PUT", "page-a/api/notes/home", {"verdict": "ok", "note": "selftest note", "images": [url]})
            n = json.loads(call("GET", "page-a/api/notes")[1])["notes"]
            step("note saved and restored", n["sections"]["home"]["note"] == "selftest note" and n["sections"]["home"]["images"] == [url])
            step("nothing delivered before submit", not ia.exists() and not ib.exists())
            code, _ = call("POST", "page-a/api/submit", {"final_note": "approved"})
            got = sorted(ia.glob("*.json")) if ia.exists() else []
            p = json.loads(got[0].read_text(encoding="utf-8")) if got else {}
            step("submit delivers once to the sender", code == 200 and len(got) == 1 and p.get("to") == "agent-a",
                 str(got[0]) if got else "no file")
            step("the other agent received nothing", not ib.exists())
            step("payload carries note and image", p.get("sections", [{}])[0].get("note") == "selftest note"
                 and Path(p["sections"][0]["images"][0]["file"]).is_file())
        finally:
            httpd.shutdown()
            httpd.server_close()
    ok = all(steps)
    print("  result: " + ("all pass. Zouzhe works on this machine." if ok else "FAIL"))
    return 0 if ok else 1


def _fail(ex):
    print("FAIL  manifest / media:", file=sys.stderr)
    for p in ex.problems:
        print("  - " + p, file=sys.stderr)
    return 2


def main(argv=None):
    ap = argparse.ArgumentParser(prog="zouzhe", description="奏折 Zouzhe: mobile-first human-in-the-loop review pages with one-shot async approval.")
    ap.add_argument("--version", action="version", version=f"zouzhe {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("demo", help="build the demo memorial and open the court (one command)")
    d.add_argument("--court", default="zouzhe-court", help="folder that holds the pages (default ./zouzhe-court)")
    d.add_argument("--inbox", default="zouzhe-inbox/demo-agent", help="where the demo agent receives your notes")
    d.add_argument("--lang", choices=["zh", "en"], default="zh")
    _serve_args(d)

    b = sub.add_parser("build", help="media folder + zouzhe.json -> one review page")
    b.add_argument("media", help="folder with images, recordings and zouzhe.json")
    g = b.add_mutually_exclusive_group(required=True)
    g.add_argument("--court", help="put the page in this court folder as <court>/<slug>/")
    g.add_argument("--out", help="exact output folder for the page")
    b.add_argument("--manifest", help="manifest path (default: <media>/zouzhe.json)")
    b.add_argument("--from", dest="sender", metavar="AGENT", help="who is presenting this page (your agent's name)")
    b.add_argument("--reply-inbox", metavar="DIR", help="deliver the notes as a JSON file into this folder")
    b.add_argument("--reply-webhook", metavar="URL", help="deliver the notes by POSTing JSON to this URL")
    b.add_argument("--reply-header", action="append", default=[], metavar="'Name: value'", help="header for --reply-webhook")
    b.add_argument("--reply-cmd", metavar="CMD", help="deliver the notes on stdin of this command")
    b.add_argument("--lang", choices=["zh", "en"], help="override the manifest's UI language")
    b.add_argument("--force", action="store_true", help="replace a page previously built by zouzhe")
    b.add_argument("--no-check", action="store_true", help="skip the health check")
    b.add_argument("--browser", action="store_true", help="also run the headless phone-width check (needs playwright)")

    s = sub.add_parser("serve", help="open the court: serve every page in a folder, deliver each to its own sender")
    s.add_argument("court", help="court folder (or a single page folder)")
    _serve_args(s)

    w = sub.add_parser("wait", help="block until the notes for a page arrive in an inbox, then print them")
    w.add_argument("inbox", help="the folder given to --reply-inbox")
    w.add_argument("--slug", help="only this page (default: any page)")
    w.add_argument("--timeout", type=float, default=0, help="seconds to wait (0 = forever); exit 3 on timeout")
    w.add_argument("--all", action="store_true", help="also return notes that were already in the inbox")

    sub.add_parser("selftest", help="prove the whole loop works here, with no human: build, note, paste, submit, receive")

    c = sub.add_parser("check", help="health-check a built page (read-only)")
    c.add_argument("page")
    c.add_argument("--no-browser", action="store_true", help="skip the headless phone-width check")

    a = ap.parse_args(argv)
    if a.cmd == "demo":
        court = Path(a.court).resolve()
        manifest = DEMO / ("zouzhe.en.json" if a.lang == "en" else "zouzhe.json")
        slug = "tea-timer-demo-en" if a.lang == "en" else "tea-timer-demo"
        try:
            out = build(DEMO, court / slug, manifest=manifest, force=True,
                        sender={"agent": "demo-agent", "reply": {"inbox": str(Path(a.inbox).resolve())}})
        except ManifestError as ex:
            return _fail(ex)
        print(f"built the demo memorial: {out}")
        print(f"when you press 朕知道了, the notes land in: {Path(a.inbox).resolve()}")
        res = run(out, browser=False)
        if report(res, sys.stdout):
            return 1
        return _run_server(court, a, first_page=slug)

    if a.cmd == "build":
        try:
            sender = _sender(a)
            out_dir = Path(a.out) if a.out else None
            if out_dir is None:
                from .build import load_manifest
                m = load_manifest(Path(a.manifest) if a.manifest else Path(a.media) / "zouzhe.json")
                out_dir = Path(a.court) / str(m.get("slug") or "_")
            out = build(a.media, out_dir, manifest=a.manifest, force=a.force, lang=a.lang, sender=sender)
        except ManifestError as ex:
            return _fail(ex)
        except RuntimeError as ex:
            print(f"FAIL  {ex}", file=sys.stderr)
            return 2
        meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
        print(f"built {out}/index.html")
        if meta.get("from"):
            r = meta["from"]["reply"]
            where = r.get("path") or r.get("url") or " ".join(r.get("argv", []))
            print(f"from {meta['from']['agent']} · notes go back by {r['kind']}: {where}")
        else:
            print("WARNING  no --from: this page can be reviewed but 朕知道了 will deliver to no one")
        if not a.no_check:
            print("check:")
            if report(run(out, browser=a.browser), sys.stdout):
                return 1
        print(f"next: python3 -m zouzhe serve {out.parent if a.court else out} --lan")
        return 0

    if a.cmd == "serve":
        root = Path(a.court)
        if not root.is_dir():
            print(f"FAIL  {root} is not a folder", file=sys.stderr)
            return 2
        return _run_server(root, a)

    if a.cmd == "wait":
        import time
        box = Path(a.inbox)
        pat = f"{a.slug}--*.json" if a.slug else "*--*.json"
        seen = set() if a.all else {p.name for p in box.glob(pat)} if box.is_dir() else set()
        end = time.time() + a.timeout if a.timeout else None
        while end is None or time.time() < end:
            new = sorted((p for p in box.glob(pat) if p.name not in seen), key=lambda p: p.stat().st_mtime) if box.is_dir() else []
            if new:
                time.sleep(0.5)   # a resubmission may land right behind; return the newest
                new = sorted((p for p in box.glob(pat) if p.name not in seen), key=lambda p: p.stat().st_mtime)
                print(new[-1].read_text(encoding="utf-8"))
                return 0
            time.sleep(1)
        print("timeout: no notes yet", file=sys.stderr)
        return 3

    if a.cmd == "selftest":
        return selftest()

    if a.cmd == "check":
        print(f"check {a.page}:")
        return report(run(a.page, browser=not a.no_browser), sys.stdout)
    return 2


if __name__ == "__main__":
    sys.exit(main())
