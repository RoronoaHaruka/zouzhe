"""Regenerate the synthetic demo media in zouzhe/demo/ (needs Pillow and ffmpeg).

Everything here is drawn from scratch: a made-up "Tea Timer" app, two button
variants, a flow diagram and a 3-second tap recording. Layouts are symmetric:
equal side margins, grouped elements on one centre line.

    python3 examples/make_examples.py
"""
import math
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "zouzhe" / "demo"
W, H = 780, 1600
FONTS = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
]
FONTS_BOLD = ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"] + FONTS


def font(size, bold=False):
    for f in (FONTS_BOLD if bold else FONTS):
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default(size)


def ctext(d, cx, y, text, f, fill):
    b = d.textbbox((0, 0), text, font=f)
    d.text((cx - (b[2] - b[0]) / 2 - b[0], y), text, font=f, fill=fill)


# Light rose palette only (no dark variants): page #fdf8f9, rose #c9557a, grey-rose #a9929b, ink #43343b.
BG, INK, MUTE, ROSE, LINE, WHITE = (253, 248, 249), (67, 52, 59), (169, 146, 155), (201, 85, 122), (240, 226, 231), (255, 255, 255)
PRESETS = [("Green", "80°C", "2:00"), ("Oolong", "95°C", "3:00"), ("Black", "100°C", "4:00")]


def screen(preset=1, progress=0.0, label=None, pressed=False, button="pill", scale=1.0):
    name, temp, default = PRESETS[preset]
    label = label or default
    w, h = int(W * scale), int(H * scale)
    s = scale
    im = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(im)
    cx = w / 2
    ctext(d, cx, 120 * s, "Tea Timer", font(int(44 * s), True), INK)
    ctext(d, cx, 186 * s, f"{name} · {temp}", font(int(26 * s)), MUTE)
    r, cy, lw = 230 * s, 640 * s, int(22 * s)
    box = [cx - r, cy - r, cx + r, cy + r]
    d.ellipse(box, outline=LINE, width=lw)
    if progress > 0:
        d.arc(box, -90, -90 + 360 * progress, fill=ROSE, width=lw)
    ctext(d, cx, cy - 66 * s, label, font(int(110 * s), True), INK)
    ctext(d, cx, cy + 74 * s, "steep", font(int(26 * s)), MUTE)
    # three presets, centred as a group
    pw, gap, py = 170 * s, 24 * s, 1010 * s
    x0 = cx - (3 * pw + 2 * gap) / 2
    for i, (pname, _, _) in enumerate(PRESETS):
        x = x0 + i * (pw + gap)
        on = i == preset
        d.rounded_rectangle([x, py, x + pw, py + 70 * s], radius=int(35 * s),
                            fill=ROSE if on else WHITE, outline=ROSE if on else LINE, width=max(1, int(3 * s)))
        ctext(d, x + pw / 2, py + 16 * s, pname, font(int(26 * s)), WHITE if on else INK)
    bw, bh, by = 420 * s, 116 * s, 1240 * s
    fill = tuple(int(c * 0.86) for c in ROSE) if pressed else ROSE
    if button == "round":
        rr = 92 * s
        d.ellipse([cx - rr, by - 30 * s, cx + rr, by - 30 * s + 2 * rr], fill=fill)
        ctext(d, cx, by + 40 * s, "Start", font(int(36 * s), True), WHITE)
    else:
        d.rounded_rectangle([cx - bw / 2, by, cx + bw / 2, by + bh], radius=int(bh / 2), fill=fill)
        ctext(d, cx, by + 32 * s, "Pause" if progress > 0 else "Start", font(int(38 * s), True), WHITE)
    return im


def flow():
    w, h = 1600, 560
    im = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(im)
    steps = [("Agents", "do the work"), ("奏折 Zouzhe", "one review page"), ("You", "notes · 朱批"),
             ("朕知道了", "submit once"), ("Callback", "webhook / file")]
    n, bw, bh, cy = len(steps), 230, 170, h / 2
    gap = (w - 2 * 80 - n * bw) / (n - 1)
    for i, (a, b) in enumerate(steps):
        x = 80 + i * (bw + gap)
        hot = i == 3
        d.rounded_rectangle([x, cy - bh / 2, x + bw, cy + bh / 2], radius=34,
                            fill=ROSE if hot else WHITE, outline=ROSE if hot else LINE, width=3)
        ctext(d, x + bw / 2, cy - 44, a, font(34, True), WHITE if hot else INK)
        ctext(d, x + bw / 2, cy + 10, b, font(24), WHITE if hot else MUTE)
        if i < n - 1:
            ax0, ax1 = x + bw + 16, x + bw + gap - 16
            d.line([ax0, cy, ax1, cy], fill=MUTE, width=4)
            d.polygon([(ax1, cy), (ax1 - 16, cy - 10), (ax1 - 16, cy + 10)], fill=MUTE)
    ctext(d, w / 2, 60, "notes are stored, not sent — until the whole page is approved", font(28), MUTE)
    ctext(d, w / 2, h - 96, "Roronoa & Haruka · From Raincove ♡", font(22), MUTE)
    return im


def recording(path):
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is required to render the demo recording")
    fps, secs, s = 30, 3, 0.5
    w, h = int(W * s), int(H * s)
    p = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "26",
                          "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(path)], stdin=subprocess.PIPE)
    for k in range(fps * secs):
        t = k / fps
        pressed = 0.6 <= t < 0.85
        prog = 0.0 if t < 0.85 else min(1.0, (t - 0.85) / 2.1) * 0.25
        left = 180 - int(prog * 4 * 45)
        im = screen(1, progress=prog, label=f"{left // 60}:{left % 60:02d}", pressed=pressed, scale=s)
        if 0.45 <= t < 1.1:  # touch indicator on the button centre
            d = ImageDraw.Draw(im)
            a = 1 - abs(t - 0.75) / 0.35
            r = 26 + 10 * math.sin(min(1, max(0, a)) * math.pi / 2)
            cx, cy = w / 2, (1240 + 58) * s
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=INK, width=3)
        p.stdin.write(im.tobytes())
    p.stdin.close()
    if p.wait():
        sys.exit("ffmpeg failed")


def main():
    OUT.mkdir(exist_ok=True)
    screen(1).save(OUT / "home-oolong.png", optimize=True)
    screen(0).save(OUT / "home-green.png", optimize=True)
    screen(1, button="pill").save(OUT / "start-pill.png", optimize=True)
    screen(1, button="round").save(OUT / "start-round.png", optimize=True)
    flow().save(OUT / "flow.png", optimize=True)
    recording(OUT / "tap-start.mp4")
    print("wrote", ", ".join(sorted(p.name for p in OUT.iterdir() if p.suffix in (".png", ".mp4"))))


if __name__ == "__main__":
    main()
