"""Manifest + media folder -> one self-contained review page directory."""
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from . import __version__, media
from .page import GENERATOR, render
from .strings import STRINGS

SLUG_RE = re.compile(r"[a-z0-9][a-z0-9._-]{1,80}")
ID_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,40}")


class ManifestError(Exception):
    def __init__(self, problems):
        super().__init__("\n".join(problems))
        self.problems = problems


def caption_from_name(name):
    stem = os.path.splitext(name)[0]
    return " · ".join(p.replace("_", " ") for p in stem.split("-") if p) or stem


def _sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_manifest(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise ManifestError([f"manifest not found: {path}"])
    except json.JSONDecodeError as ex:
        raise ManifestError([f"manifest is not valid JSON: {ex}"])


def plan(src_dir, m, lang=None):
    """Validate the manifest against the media folder. Returns (spec, jobs) or raises ManifestError."""
    err = []
    src_dir = Path(src_dir)
    slug = m.get("slug") or ""
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        err.append(f"slug must match {SLUG_RE.pattern}: {slug!r}")
    if not m.get("title"):
        err.append("title is required")
    lang = lang or m.get("lang", "zh")
    if lang not in STRINGS:
        err.append(f"lang must be one of {', '.join(sorted(STRINGS))}")
    secs = m.get("sections") or []
    if not isinstance(secs, list) or not secs:
        err.append("sections must be a non-empty list")
        secs = []
    spec = {k: m.get(k, "") for k in ("slug", "title", "intro", "footer", "byline")}
    spec["lang"] = lang
    spec["sections"] = []
    jobs, names, ids = [], set(), set()
    for i, s in enumerate(secs, 1):
        if not isinstance(s, dict):
            err.append(f"section {i}: must be an object")
            continue
        sid = s.get("id") or f"s{i}"
        if not ID_RE.fullmatch(str(sid)) or sid.startswith("__"):
            err.append(f"section {i}: id {sid!r} must match {ID_RE.pattern}")
        if sid in ids:
            err.append(f"section {i}: duplicate id {sid!r}")
        ids.add(sid)
        for k in ("title", "desc"):
            if not s.get(k):
                err.append(f"section {i}: {k} is required (every section gets a one-line explanation)")
        kind = s.get("kind", "done")
        if kind not in ("done", "pick"):
            err.append(f"section {i}: kind must be done or pick")
        t = s.get("table")
        if t is not None and not (isinstance(t, dict) and isinstance(t.get("rows", []), list)
                                  and all(isinstance(r, list) for r in t.get("rows", []))):
            err.append(f"section {i}: table must be {{\"head\": [...], \"rows\": [[...], ...]}}")
        out = {"id": sid, "kind": kind, "title": s.get("title", ""), "desc": s.get("desc", ""), "media": []}
        for k in ("tag", "nav", "table"):
            if s.get(k):
                out[k] = s[k]
        files = s.get("files") or []
        if not files:
            err.append(f"section {i}: files is empty")
        for f in files:
            f = {"file": f} if isinstance(f, str) else f
            fn = f.get("file", "") if isinstance(f, dict) else ""
            if not fn or "/" in fn or "\\" in fn or fn.startswith("."):
                err.append(f"section {i}: list plain file names from the media folder: {fn!r}")
                continue
            p = src_dir / fn
            if p.is_symlink() or not p.is_file():
                err.append(f"section {i}: file not found (or not a regular file): {fn}")
                continue
            low = fn.lower()
            cap = f.get("cap") or caption_from_name(fn)
            if low.endswith(media.IMAGE_EXT):
                try:
                    w, h = media.image_size(p)
                except (ValueError, OSError) as ex:
                    err.append(f"{fn}: cannot read image ({ex})")
                    continue
                final, how, kindm = fn, "copy", "image"
            elif low.endswith(media.VIDEO_EXT):
                final = os.path.splitext(fn)[0] + ".mp4"
                kindm, w, h = "video", None, None
                if low.endswith(".mp4"):
                    try:
                        how = "copy" if media.is_faststart(p) else "remux"
                    except (ValueError, OSError) as ex:
                        err.append(f"{fn}: cannot parse MP4 ({ex})")
                        continue
                else:
                    how = "transcode"
                if how != "copy" and not media.have("ffmpeg"):
                    err.append(f"{fn}: needs ffmpeg ({'move moov atom to the front' if how == 'remux' else 'convert to MP4'})")
                    continue
            else:
                err.append(f"{fn}: unsupported extension (images: {', '.join(media.IMAGE_EXT)}; video: {', '.join(media.VIDEO_EXT)})")
                continue
            if final in names:
                err.append(f"output name collision: {final}")
                continue
            names.add(final)
            out["media"].append({"name": final, "cap": cap, "kind": kindm, "wide": bool(f.get("wide")), "w": w, "h": h})
            jobs.append((p, final, how))
        spec["sections"].append(out)
    if err:
        raise ManifestError(err)
    return spec, jobs


AGENT_RE = re.compile(r"[^\x00-\x1f<>]{1,80}")


def normalize_sender(fr, base_dir):
    """manifest/CLI "from" -> {"agent": str, "reply": {"kind": inbox|webhook|command, ...}} or None.

    Accepted reply forms: {"inbox": "dir"}, {"webhook": "https://...", "headers": {...}}, {"command": "cmd args" | [argv]}.
    Relative inbox paths resolve against base_dir. Returns (sender, problems)."""
    import shlex
    if not fr:
        return None, []
    if not isinstance(fr, dict):
        return None, ['"from" must be an object: {"agent": "...", "reply": {...}}']
    err = []
    agent = fr.get("agent")
    if not isinstance(agent, str) or not AGENT_RE.fullmatch(agent):
        err.append('"from.agent" must be a short name (the agent that sent this page)')
    r = fr.get("reply") or {}
    reply = None
    if not isinstance(r, dict) or sum(k in r for k in ("inbox", "webhook", "command")) != 1:
        err.append('"from.reply" needs exactly one of: inbox (folder), webhook (URL), command')
    elif "inbox" in r:
        reply = {"kind": "inbox", "path": str((Path(base_dir) / os.path.expanduser(str(r["inbox"]))).resolve())}
    elif "webhook" in r:
        url = str(r["webhook"])
        if not re.match(r"https?://", url):
            err.append('"from.reply.webhook" must be an http(s) URL')
        hdr = r.get("headers") or {}
        if not isinstance(hdr, dict):
            err.append('"from.reply.headers" must be an object')
            hdr = {}
        reply = {"kind": "webhook", "url": url, "headers": {str(k): str(v) for k, v in hdr.items()}}
    else:
        argv = r["command"] if isinstance(r["command"], list) else shlex.split(str(r["command"]))
        if not argv or not all(isinstance(x, str) for x in argv):
            err.append('"from.reply.command" must be a command line or an argv list')
        reply = {"kind": "command", "argv": argv}
    if err:
        return None, err
    return {"agent": agent, "reply": reply}, []


def _owned(out_dir):
    try:
        meta = json.loads((Path(out_dir) / "meta.json").read_text(encoding="utf-8"))
        return str(meta.get("generator", "")).startswith("zouzhe")
    except (OSError, ValueError):
        return False


def build(src_dir, out_dir, manifest=None, force=False, lang=None, api="api/", sender=None):
    """Build the page. sender (CLI) overrides the manifest's "from". Returns the output directory path."""
    src_dir, out_dir = Path(src_dir).resolve(), Path(out_dir).resolve()
    if not src_dir.is_dir():
        raise ManifestError([f"media folder not found: {src_dir}"])
    mpath = Path(manifest).resolve() if manifest else src_dir / "zouzhe.json"
    m = load_manifest(mpath)
    if sender is not None:
        frm, probs = normalize_sender(sender, Path.cwd())
    else:
        frm, probs = normalize_sender(m.get("from"), mpath.parent)
    try:
        spec, jobs = plan(src_dir, m, lang)
    except ManifestError as ex:
        raise ManifestError(probs + ex.problems)
    if probs:
        raise ManifestError(probs)
    spec["from"] = frm
    if out_dir.exists():
        if not force:
            raise ManifestError([f"{out_dir} exists; pick another --out or pass --force"])
        if not _owned(out_dir):
            raise ManifestError([f"{out_dir} exists and was not made by zouzhe; refusing to replace it"])
    if out_dir == src_dir or src_dir in out_dir.parents:
        raise ManifestError(["--out must be outside the media folder"])
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".zouzhe-", dir=out_dir.parent))
    try:
        (tmp / "media").mkdir()
        record = {}
        for p, final, how in jobs:
            dst = tmp / "media" / final
            if how == "copy":
                shutil.copyfile(p, dst)
            else:
                media.to_faststart_mp4(str(p), str(dst), reencode=(how == "transcode"))
            record[final] = {"src": p.name, "bytes": dst.stat().st_size, "sha256": _sha256(dst), "how": how}
        for sec in spec["sections"]:
            for mm in sec["media"]:
                r = record[mm["name"]]
                if mm["kind"] == "video":
                    info = media.video_info(str(tmp / "media" / mm["name"]))
                    if info:
                        mm["w"], mm["h"] = info[0], info[1]
                        r["seconds"] = round(info[2], 2)
                r["w"], r["h"] = mm["w"], mm["h"]
        (tmp / "index.html").write_text(render(spec, api=api), encoding="utf-8")
        meta = {"generator": GENERATOR, "version": __version__, "slug": spec["slug"], "title": spec["title"],
                "lang": spec["lang"], "from": frm, "sections": [{"id": s["id"], "title": s["title"], "kind": s["kind"], "media": [m["name"] for m in s["media"]]}
                             for s in spec["sections"]],
                "media": record, "made_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        (tmp / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        if out_dir.exists():
            old = out_dir.with_name(out_dir.name + ".old-" + str(os.getpid()))
            out_dir.rename(old)
            tmp.rename(out_dir)
            shutil.rmtree(old)
        else:
            tmp.rename(out_dir)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return out_dir
