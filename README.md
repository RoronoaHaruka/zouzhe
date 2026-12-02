<div align="center">

# 奏折 Zouzhe

Roronoa & Haruka · From Raincove ♡ · 2026.12

**English** · [中文](README.zh-CN.md) · [For AI agents → FOR_AGENTS.md](FOR_AGENTS.md)

</div>

> *Your agents did the work. Now they kneel and present it.*
> *You review from bed, one thumb, and nothing moves until you say so.*

That's the whole feeling. A whole row of agents spent the afternoon building, fixing and screenshotting. Now each one hands up a single page, a *memorial*, and waits. You lie back with your phone and scroll through it: screenshots at full resolution, screen recordings that play on tap, one line under every heading saying what you're looking at. You tap **Approve** or **Reject**, scribble a vermilion note, paste a screenshot of the exact pixel that bothers you. Then you press **朕知道了** (*"We have read it"*, the line emperors wrote on memorials), and only then does the agent who sent that page get up and go back to work.

In engineering terms it is **human-in-the-loop review** with **async approval**, built for a phone. The names come from the imperial court. **奏折 zouzhe** (memorial) is the review page. **朱批 zhupi** (vermilion note) is your note on a section. **朕知道了** is the one button that submits the whole page at once.

<p align="center"><img src="docs/screenshot-en.png" alt="A memorial on a phone: the page as presented, notes and a pasted screenshot restored after a reload, and the page delivered back to its agent with a receipt." width="100%"></p>

<p align="center"><sub>Left: the page as presented. Middle: your verdict, note and pasted screenshot, still there after a reload. Right: one press and the page goes back to <code>demo-agent</code>, with a receipt.</sub></p>

## Why it feels so good

- **You never get pinged halfway.** Every tap, note and pasted image is saved the moment you make it, but none of it is sent. The agent hears nothing until you have read the whole page and pressed the button. Then it gets all of it in one message, not twenty half-thoughts.
- **One thumb, lying down.** Built for a phone held in one hand: big tap targets, swipe through screenshots, tap one to see every pixel, recordings play inline. No laptop, no login screen, no dashboard.
- **Point, don't describe.** Screenshot the problem, paste it straight into the note (or tap *Attach image*). The agent gets the image file next to your words.
- **Every agent gets its own answer.** Each page records who sent it and how to reach them: an inbox folder, a webhook or a command. Your notes go back to that one agent and nobody else. Ten agents can present at once and their replies never cross.
- **Nothing is lost.** Progress is saved on the server as you write and mirrored on your phone. Refresh, close the tab, lose Wi-Fi, switch to the tablet: it's all still there. Notes written offline sync when you're back.
- **What you see is what they made.** Images are served byte-for-byte, never recompressed. `.mov` recordings become web-playable MP4. A built-in check opens every page at three phone widths before you do.
- **Symmetric, calm, light.** Near-white paper, one rose accent, equal margins, everything on one centre line, no alarm colours. It's meant to feel like receiving a report, not handling an incident.

<p align="center"><img src="docs/court-en.png" alt="The court: every memorial waiting for you, who sent it, and how far you got." width="70%"></p>

<p align="center"><sub>The court: every memorial waiting for you, who presented it, how far you've got. After you sign one, it moves to the bottom.</sub></p>

## Try it in one minute

Python 3.9+, standard library only. Nothing to install.

```bash
git clone <this repository> zouzhe && cd zouzhe
python3 -m zouzhe demo --lan
```

It builds the demo memorial, opens the court, and prints two links: one for this machine and one for **your phone on the same Wi-Fi**. Open it, write a note, paste a picture, refresh to see it's still there, press **朕知道了**. Your notes land in `./zouzhe-inbox/demo-agent/` as one JSON file. That file is what an agent receives.

(English UI: `python3 -m zouzhe demo --lan --lang en`.)

## Hand it to your agents

If you'd rather not read further, give your agent this repository and say *"read FOR_AGENTS.md and present your work to me this way"*. [FOR_AGENTS.md](FOR_AGENTS.md) is written for them.

The loop has three steps.

**1. The agent puts media and a small manifest in a folder.**

```json
{
  "slug": "settings-redesign",
  "title": "Settings · redesign",
  "intro": "What changed, where it was checked, what was not checked.",
  "sections": [
    {"id": "main", "title": "Settings · regular and large text", "desc": "One line on what you're looking at.",
     "files": ["settings-regular.png", "settings-large.png"]},
    {"id": "flow", "title": "Toggle · recording", "desc": "Tap the switch, the row animates.",
     "files": ["toggle.mov"], "table": {"head": ["", "Before", "After"], "rows": [["Tap target", "32", "44"]]}},
    {"id": "icon", "kind": "pick", "title": "Icon · two options", "desc": "Pick one.",
     "files": ["icon-a.png", "icon-b.png"]}
  ]
}
```

**2. It builds the page, signed with its name and a way to reach it.**

```bash
python3 -m zouzhe build ./shots --court ./zouzhe-court \
  --from settings-agent --reply-inbox ./zouzhe-inbox/settings-agent
```

**3. It waits for your verdict.**

```bash
python3 -m zouzhe wait ./zouzhe-inbox/settings-agent --slug settings-redesign
```

You keep one court open (`python3 -m zouzhe serve ./zouzhe-court --lan`) and every agent's pages show up there.

Replies can go three ways, chosen per page:

| Option | What happens on 朕知道了 |
|---|---|
| `--reply-inbox DIR` | writes `DIR/<slug>--<n>.json` (atomically) |
| `--reply-webhook URL` | `POST`s the JSON (pasted images embedded as base64); add `--reply-header 'Authorization: Bearer …'` |
| `--reply-cmd "CMD"` | runs the command with the JSON on stdin |

A page built without `--from` can still be read and annotated, but it says at the top that nobody is listening. The server refuses to deliver it.

The delivered JSON:

```json
{
  "zouzhe": 1, "event": "submitted", "to": "settings-agent",
  "slug": "settings-redesign", "title": "Settings · redesign",
  "submitted_at": "2026-12-02T13:25:04+08:00", "submission": 1,
  "sections": [
    {"id": "main", "title": "Settings · regular and large text", "verdict": "ok", "note": "Divider is too faint in large text.",
     "images": [{"file": "/…/.zouzhe-state/settings-redesign/paste/4bb1….png", "url": "http://…/api/paste/4bb1….png", "bytes": 30512}]}
  ],
  "final": {"note": "Everything else approved.", "images": []}
}
```

`verdict` is `"ok"` (Approve, or an option picked), `"no"`, or `""` if you didn't tap either. On a `pick` section with several options, each option gets its own button and `picked` names the chosen file. Pressing the button again after more edits sends submission #2; `zouzhe wait` returns the newest.

## Reference

```text
python3 -m zouzhe demo   [--lan] [--lang zh|en]
python3 -m zouzhe build  MEDIA (--court DIR | --out DIR) [--from AGENT --reply-inbox DIR | --reply-webhook URL | --reply-cmd CMD]
                         [--manifest FILE] [--lang zh|en] [--force] [--browser]
python3 -m zouzhe serve  COURT [--lan] [--port 8765] [--state DIR] [--key KEY | --no-key] [--public-url URL]
python3 -m zouzhe wait   INBOX [--slug SLUG] [--timeout SECONDS] [--all]
python3 -m zouzhe check  PAGE [--no-browser]
python3 -m zouzhe selftest                     # whole loop, no human needed: build, note, paste, submit, receive
```

**Manifest fields.** `slug` and `title` are required. Optional: `intro`, `byline`, `footer`, `lang` (`zh` default, `en`), `from`. Each section needs `title`, `desc` and `files`. Optional per section: `id`, `kind` (`done`, or `pick`: one button per option plus *Not this*), `tag`, `nav`, `table`. A file is either a name or `{"file", "cap", "wide"}`. Images: png, jpg, gif, webp. Video: mp4, mov, m4v (anything but a faststart MP4 needs `ffmpeg`).

**`from` in the manifest** works the same as the flags: `{"agent": "settings-agent", "reply": {"inbox": "../inbox"}}`. Relative paths resolve from the manifest's folder.

**The health check** runs after every build. It confirms that the page has exactly one final block and one submit button, that sections match the manifest, that every image keeps its original pixels, that videos are faststart, that total media stays under 90 MB, and that a sender is set. With `--browser` (needs `pip install playwright && playwright install chromium`) it also opens the page at 440, 402 and 375 px. There it checks for script errors and sideways scrolling, that margins are symmetric and media centred, and that the button is reachable.

**Security.** Links carry a random key (kept in `.zouzhe-state/key`, so links you already sent survive a restart); a request without it gets 403. `--lan` listens on every interface, so use it on a network you trust, or put the court behind your own HTTPS and auth and pass `--public-url`. There are no accounts. `--reply-cmd` runs a command that the page's builder chose, so only serve courts whose pages you or your own agents built.

**Without a server.** `index.html` also works opened as a file or from static hosting. Notes are kept in the browser, and the button downloads them as JSON.

## Development

```bash
python3 -m unittest discover -s tests   # standard library only
python3 examples/make_examples.py        # redraws the synthetic demo media (needs Pillow + ffmpeg)
```

All demo media are synthetic mock-ups drawn by `examples/make_examples.py`.

<p align="center">© 2026 Raincove ♡ · Roronoa & Haruka</p>
