<div align="center">

# 奏折 Zouzhe

Roronoa & Haruka · From Raincove ♡ · 2026.12

[English](README.md) · **中文** · [写给 AI 的说明 → FOR_AGENTS.md](FOR_AGENTS.md)

</div>

> 「陛下，折子递上来了。」

就是这种感觉：日理万机，权力在手。你躺着刷手机，一页折子递上来，原图原大，录屏点开就播，每一节标题底下一句话说清是什么。你点「准」或「驳」，随手写两句朱批，把看不顺眼的地方截个图直接粘进去。最后按下「朕知道了」，底下一整排 agent 才动。

工程上，这是一套给手机用的 **human-in-the-loop review**（人在回路的批阅）和 **async approval**（异步审批）。名字取自朝堂：**奏折**＝批阅页，**朱批**＝写在每一节上的批注，**朕知道了**＝整页交卷的那一颗按钮。

<p align="center"><img src="docs/screenshot-zh.png" alt="手机上的一本折子：递上来的样子；朱批和贴图刷新后照样都在；按下朕知道了，整页回投给递折的 agent，附回执。" width="100%"></p>

<p align="center"><sub>左：折子递上来的样子。中：准驳、朱批、贴的截图，刷新后原样还在。右：按一下，整页回给 <code>demo-agent</code>，附回执。</sub></p>

## 为什么爽

- **批到一半不会有人来烦你。** 每一下点按、每一句朱批、每一张贴图都随写随存，但一个字都不往外推。整页看完、按下「朕知道了」，agent 一次拿到全部，不会先收到二十条半截意见。
- **一只手，躺着批。** 按手机单手设计：按钮大，截图横着滑，点开看原图每一个像素，录屏就地播放。不用开电脑，不用登录，没有后台。
- **指给它看，不用描述。** 截个图粘进朱批框（或点「贴图」），agent 收到的是你的话和那张图。
- **谁递的折子回给谁。** 每本折子都记着递折的是谁、怎么找到它：收件文件夹、webhook，或一条命令。朱批只回给它一个。十个 agent 同时递折，各收各的，互不串。
- **一个字都不会丢。** 批阅进度随写随存在服务器上，手机本地还存一份。刷新、关页、断网、换平板再开，全都还在；断网时写的，联网后自动补存。
- **看到的就是它做的。** 图片原样送到，一个字节都不重压；`.mov` 录屏转成网页能播的 MP4。每本折子出炉前，自带的体检会先按三种手机宽度打开一遍。
- **对称、安静、浅色。** 近白的底，一抹玫瑰色，左右边距相等，所有东西压在同一条中线上，没有红黄警报色。像在看呈上来的报告，不像在处理事故。

<p align="center"><img src="docs/court-zh.png" alt="朝堂：所有待批的折子、谁递的、批到哪了。" width="70%"></p>

<p align="center"><sub>朝堂：待批的折子、谁递的、批到第几节。批完的自动沉到下面。</sub></p>

## 一分钟试一下

只要 Python 3.9+，只用标准库，什么都不用装。

```bash
git clone <本仓库地址> zouzhe && cd zouzhe
python3 -m zouzhe demo --lan
```

它会排好演示折子、开朝，打印两条链接：一条给本机，一条给**同一 Wi-Fi 下的手机**。用手机打开，写一句朱批，贴一张图，刷新看看还在，然后按「朕知道了」。朱批会作为一个 JSON 文件落进 `./zouzhe-inbox/demo-agent/`，agent 收到的就是这个文件。

（英文界面：`python3 -m zouzhe demo --lan --lang en`。）

## 交给你的 agent

懒得往下看的话，把这个仓库丢给你的 agent，说一句「读 FOR_AGENTS.md，以后照这个给我递折子」。[FOR_AGENTS.md](FOR_AGENTS.md) 是写给它看的。

整个流程三步。

**一、agent 把图、录屏和一份小清单放进一个文件夹。**

```json
{
  "slug": "settings-redesign",
  "title": "设置页 · 改版",
  "intro": "改了什么、在哪验的、没验什么。",
  "sections": [
    {"id": "main", "title": "设置页 · 标准与大字", "desc": "一句话说这节看什么。",
     "files": ["settings-regular.png", "settings-large.png"]},
    {"id": "flow", "title": "开关 · 录屏", "desc": "点开关，这一行有过渡动画。",
     "files": ["toggle.mov"], "table": {"head": ["", "改前", "改后"], "rows": [["点按区", "32", "44"]]}},
    {"id": "icon", "kind": "pick", "title": "图标 · 两版", "desc": "请挑一个。",
     "files": ["icon-a.png", "icon-b.png"]}
  ]
}
```

**二、排页，署上自己的名字和回信方式。**

```bash
python3 -m zouzhe build ./shots --court ./zouzhe-court \
  --from settings-agent --reply-inbox ./zouzhe-inbox/settings-agent
```

**三、等你朱批。**

```bash
python3 -m zouzhe wait ./zouzhe-inbox/settings-agent --slug settings-redesign
```

你这边开着一个朝堂（`python3 -m zouzhe serve ./zouzhe-court --lan`），所有 agent 的折子都递到这里。

回信方式每本折子自己选：

| 选项 | 按下「朕知道了」时 |
|---|---|
| `--reply-inbox 目录` | 往目录里写 `<slug>--<第几次>.json`（原子写入） |
| `--reply-webhook URL` | `POST` 这份 JSON（贴图以 base64 带上）；可加 `--reply-header 'Authorization: Bearer …'` |
| `--reply-cmd "命令"` | 运行这条命令，JSON 从标准输入给它 |

没写 `--from` 的折子照样能看、能批，但页头会明说「没写递折者」，服务端也拒绝投递。

投回去的 JSON 长这样：

```json
{
  "zouzhe": 1, "event": "submitted", "to": "settings-agent",
  "slug": "settings-redesign", "title": "设置页 · 改版",
  "submitted_at": "2026-12-02T13:25:04+08:00", "submission": 1,
  "sections": [
    {"id": "main", "title": "设置页 · 标准与大字", "verdict": "ok", "note": "大字下分隔线太淡。",
     "images": [{"file": "/…/.zouzhe-state/settings-redesign/paste/4bb1….png", "url": "http://…/api/paste/4bb1….png", "bytes": 30512}]}
  ],
  "final": {"note": "其余都准。", "images": []}
}
```

`verdict`：`"ok"` 是「准」或选中了某一项，`"no"` 是「驳」/「不要」，`""` 是没点。挑选类小节有几个选项就有几颗按钮，`picked` 写明选中的是哪个文件。交卷后再改、再按一次，就是第 2 次投递；`zouzhe wait` 返回最新的一份。

## 参考

```text
python3 -m zouzhe demo   [--lan] [--lang zh|en]
python3 -m zouzhe build  素材目录 (--court 朝堂目录 | --out 页目录) [--from 名字 --reply-inbox 目录 | --reply-webhook URL | --reply-cmd 命令]
                         [--manifest 清单] [--lang zh|en] [--force] [--browser]
python3 -m zouzhe serve  朝堂目录 [--lan] [--port 8765] [--state 目录] [--key 钥匙 | --no-key] [--public-url URL]
python3 -m zouzhe wait   收件目录 [--slug SLUG] [--timeout 秒] [--all]
python3 -m zouzhe check  页目录 [--no-browser]
python3 -m zouzhe selftest                     # 不需要人：排页、批注、贴图、交卷、收件，整条链路自证
```

**清单字段。** 必填 `slug`、`title`。可选：`intro`、`byline`、`footer`、`lang`（默认 `zh`，可 `en`）、`from`。每节必填 `title`、`desc`、`files`，可选 `id`、`kind`（`done`，或 `pick`：每个选项一颗按钮外加「不要」）、`tag`、`nav`、`table`。文件写名字，或写 `{"file", "cap", "wide"}`。图片支持 png、jpg、gif、webp；录屏支持 mp4、mov、m4v（不是 faststart 的 MP4 需要 `ffmpeg`）。

**清单里的 `from`** 跟命令行参数一个意思：`{"agent": "settings-agent", "reply": {"inbox": "../inbox"}}`。相对路径按清单所在目录算。

**体检**每次排页后自动跑，查这几样：页底朱批块和「朕知道了」按钮各恰好一个；各节与清单对得上；图片保持原像素；录屏是 faststart；媒体合计不超过 90 MB；写了递折者。加 `--browser`（需要 `pip install playwright && playwright install chromium`）还会按 440、402、375 三种宽度真开一遍，查脚本报错、横向滚动、左右边距对称、媒体居中，以及按钮能滚到。

**安全。** 链接带一把随机钥匙（存在 `.zouzhe-state/key`，重启后沿用，已经发出去的链接不会失效），没带钥匙的请求一律 403。`--lan` 会监听所有网卡，只在信得过的网络里用；否则把朝堂放到你自己的 HTTPS 和登录后面，并传 `--public-url`。这里没有账号体系。`--reply-cmd` 执行的是排页者写下的命令，所以朝堂里只放你自己或你的 agent 排的折子。

**没有服务器时。** `index.html` 直接双击打开或放到静态托管上也能用：朱批存在浏览器里，按「朕知道了」会把整页朱批下载成 JSON。

## 开发

```bash
python3 -m unittest discover -s tests   # 只用标准库
python3 examples/make_examples.py        # 重画演示素材（需要 Pillow 和 ffmpeg）
```

演示素材全部是 `examples/make_examples.py` 画出来的合成示意图。

<p align="center">© 2026 Raincove ♡ · Roronoa & Haruka</p>
