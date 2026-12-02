"""Standard-library media probes: image size, MP4 atom layout, optional ffprobe/ffmpeg."""
import shutil
import struct
import subprocess

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
VIDEO_EXT = (".mp4", ".mov", ".m4v")


def image_size(path):
    """Return (width, height) for PNG/JPEG/GIF/WebP, or raise ValueError."""
    with open(path, "rb") as f:
        head = f.read(32)
        if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
            return struct.unpack(">II", head[16:24])
        if head[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", head[6:10])
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            kind = head[12:16]
            if kind == b"VP8X":
                w = int.from_bytes(head[24:27], "little") + 1
                h = int.from_bytes(head[27:30], "little") + 1
                return w, h
            if kind == b"VP8L":
                b = head[21:25]
                bits = int.from_bytes(b, "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if kind == b"VP8 ":
                f.seek(26)
                w, h = struct.unpack("<HH", f.read(4))
                return w & 0x3FFF, h & 0x3FFF
            raise ValueError("unsupported WebP variant")
        if head[:2] == b"\xff\xd8":
            f.seek(2)
            while True:
                b = f.read(1)
                while b and b != b"\xff":
                    b = f.read(1)
                while b == b"\xff":
                    b = f.read(1)
                if not b:
                    raise ValueError("JPEG without frame header")
                marker = b[0]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    continue
                seg = f.read(2)
                if len(seg) < 2:
                    raise ValueError("truncated JPEG")
                n = struct.unpack(">H", seg)[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    data = f.read(5)
                    h, w = struct.unpack(">HH", data[1:5])
                    return w, h
                f.seek(n - 2, 1)
    raise ValueError("not a PNG/JPEG/GIF/WebP image")


def top_atoms(path):
    """List top-level ISO-BMFF atom types in file order."""
    out = []
    with open(path, "rb") as f:
        while True:
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            size, kind = struct.unpack(">I4s", hdr)
            if size == 1:
                size = struct.unpack(">Q", f.read(8))[0]
                body = size - 16
            elif size == 0:
                out.append(kind.decode("latin-1"))
                break
            else:
                body = size - 8
            if body < 0:
                raise ValueError("bad atom size")
            out.append(kind.decode("latin-1"))
            f.seek(body, 1)
    return out


def is_faststart(path):
    atoms = top_atoms(path)
    if "moov" not in atoms or "mdat" not in atoms:
        return False
    return atoms.index("moov") < atoms.index("mdat")


def have(tool):
    return shutil.which(tool) is not None


def video_info(path):
    """(width, height, seconds) via ffprobe, or None when ffprobe is unavailable."""
    if not have("ffprobe"):
        return None
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration", "-of", "default=nw=1", path],
        capture_output=True, text=True)
    if r.returncode:
        raise ValueError(r.stderr.strip() or "ffprobe failed")
    kv = dict(line.split("=", 1) for line in r.stdout.split() if "=" in line)
    try:
        return int(kv["width"]), int(kv["height"]), float(kv.get("duration") or 0)
    except (KeyError, ValueError):
        raise ValueError("ffprobe could not read the video stream")


def to_faststart_mp4(src, dst, reencode):
    """Write a faststart MP4. reencode=False remuxes without touching frames."""
    if not have("ffmpeg"):
        raise RuntimeError("ffmpeg is required for this video (install ffmpeg or provide a faststart .mp4)")
    codec = ["-c:v", "libx264", "-preset", "faster", "-crf", "20", "-pix_fmt", "yuv420p", "-an"] if reencode else ["-c", "copy"]
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", src, *codec,
                        "-movflags", "+faststart", dst], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"ffmpeg failed: {r.stderr.strip()[:300]}")
