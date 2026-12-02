"""Render one review page (奏折) from a validated spec."""
import html
import json
from pathlib import Path

from . import __version__
from .strings import strings

ASSETS = Path(__file__).with_name("assets")
GENERATOR = f"zouzhe {__version__}"
DEFAULT_FOOTER = "Roronoa & Haruka · From Raincove ♡"
PIN = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
       'stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/>'
       '<circle cx="9" cy="10" r="1.6"/><path d="M4 17l4.8-4.6 3.6 3.3 2.8-2.6L20 17.6"/></svg>')
e = html.escape


def _table(t):
    if not t:
        return ""
    head = "".join(f"<th>{e(str(c))}</th>" for c in t.get("head", []))
    rows = "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in t.get("rows", []))
    return f'<div class="tbl"><table>{"<tr>" + head + "</tr>" if head else ""}{rows}</table></div>'


def _note_box(s, placeholder, ta_id=""):
    tid = f' id="{ta_id}"' if ta_id else ""
    return (f'<div class="box"><textarea{tid} placeholder="{e(placeholder)}"></textarea></div>'
            '<div class="strip"></div>'
            f'<div class="tools"><button type="button" class="pin" title="{e(s["paste_hint"])}">{PIN}<span>{e(s["paste_hint"])}</span></button></div>')


def render(spec, api="api/"):
    """spec: slug, title, intro, lang, footer, byline, sections[{id,kind,title,desc,tag,nav,table,media[{name,cap,kind,wide,w,h}]}]"""
    s = strings(spec.get("lang", "zh"))
    css = (ASSETS / "page.css").read_text(encoding="utf-8")
    js = (ASSETS / "page.js").read_text(encoding="utf-8")
    frm = spec.get("from")
    cfg = {"slug": spec["slug"], "title": spec["title"], "api": api, "strings": s,
           "agent": frm["agent"] if frm else "", "sections": len(spec["sections"])}
    cfg_json = json.dumps(cfg, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    out = [
        f'<!doctype html><html lang="{s["html_lang"]}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f'<meta name="generator" content="{e(GENERATOR)}"><title>{e(spec["title"])}</title>'
        f"<style>\n{css}</style></head><body>",
        f'<header><h1>{e(spec["title"])}</h1>',
    ]
    if spec.get("intro"):
        out.append(f'<p>{e(spec["intro"])}</p>')
    if spec.get("byline"):
        out.append(f'<p class="by">{e(spec["byline"])}</p>')
    frm = spec.get("from")
    who = s["from"].format(agent=frm["agent"]) if frm else s["from_none"]
    out.append(f'<p class="meta"><span>{e(who)}</span><span class="dot">·</span><span id="prog"></span></p>')
    if not frm:
        out.append(f'<p class="warn" id="nosender">{e(s["no_sender"])}</p>')
    out.append("</header><nav>")
    for sec in spec["sections"]:
        label = sec.get("nav") or sec["title"].split(" · ")[0]
        out.append(f'<a href="#{e(sec["id"])}" data-id="{e(sec["id"])}" class="{sec["kind"]}">{e(label)}</a>')
    out.append("</nav><main>")
    for sec in spec["sections"]:
        k = sec["kind"]
        tag = sec.get("tag") or s[f"tag_{k}"]
        out.append(f'<section id="{e(sec["id"])}" class="{k}" data-id="{e(sec["id"])}">'
                   f'<span class="tag">{e(tag)}</span><h2>{e(sec["title"])}</h2><p>{e(sec["desc"])}</p>'
                   + _table(sec.get("table"))
                   + ('<div class="row solo-wide">' if len(sec["media"]) == 1 and sec["media"][0].get("wide") else '<div class="row">'))
        for m in sec["media"]:
            cls = ' class="wide"' if m.get("wide") else ""
            src = "media/" + m["name"]
            size = f' width="{m["w"]}" height="{m["h"]}"' if m.get("w") else ""
            if m["kind"] == "image":
                out.append(f'<figure{cls}><img loading="lazy" src="{e(src)}"{size} alt="{e(m["cap"])}">'
                           f'<figcaption>{e(m["cap"])}</figcaption></figure>')
            else:
                out.append(f'<figure{cls}><video src="{e(src)}"{size} controls playsinline muted preload="metadata"></video>'
                           f'<figcaption>{e(m["cap"])}</figcaption></figure>')
        if k == "pick" and len(sec["media"]) > 1:   # one button per option, so the choice is explicit
            picks = "".join(f'<button type="button" class="btn ok" data-v="pick:{e(m["name"])}">{e(m["cap"])}</button>'
                            for m in sec["media"])
        else:
            picks = f'<button type="button" class="btn ok" data-v="ok">{e(s["ok_" + k])}</button>'
        out.append(f'</div><div class="act">{picks}'
                   f'<button type="button" class="btn no" data-v="no">{e(s["no_" + k])}</button></div>'
                   + _note_box(s, s["note_placeholder"]) + '<div class="saved"></div></section>')
    out.append(f'<div class="final" id="final"><h2>{e(s["final_title"])}</h2><p>{e(s["final_desc"])}</p>'
               + _note_box(s, s["final_placeholder"], "dnote")
               + f'<button type="button" class="send" id="dbtn">{e(s["submit"])}</button>'
               '<div class="saved" id="dsaved"></div><div class="saved" id="receipt"></div></div></main>')
    out.append(f'<div id="lb" role="dialog" aria-label="{e(s["close"])}"><img alt=""></div>'
               f'<footer>{e(spec.get("footer") or DEFAULT_FOOTER)}</footer>')
    out.append(f'<script type="application/json" id="zz-config">{cfg_json}</script>')
    out.append(f"<script>\n{js}</script></body></html>\n")
    return "\n".join(out)
