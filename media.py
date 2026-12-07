"""FFmpeg/yt-dlp helpers: probing, audio decode, frame grabs, section download."""
import json, os, subprocess, sys
import numpy as np
from . import config


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError("command failed: %s\n%s" % (cmd[0], r.stderr[-2000:]))
    return r.stdout


def probe(path):
    d = json.loads(run([config.FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", path]))
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    return {"w": int(v["width"]), "h": int(v["height"]), "duration": float(d["format"]["duration"])}


def audio(path, sr=16000):
    raw = subprocess.run([config.FFMPEG, "-v", "error", "-i", path, "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.float32)


def frames(path, n=8, gray=True):
    info = probe(path)
    out = []
    for k in range(n):
        t = info["duration"] * (k + 0.5) / n
        raw = subprocess.run([config.FFMPEG, "-v", "error", "-ss", "%.2f" % t, "-i", path, "-frames:v", "1",
                              "-f", "rawvideo", "-pix_fmt", "gray" if gray else "bgr24", "-"], capture_output=True).stdout
        shape = (info["h"], info["w"]) if gray else (info["h"], info["w"], 3)
        if len(raw) == np.prod(shape):
            out.append(np.frombuffer(raw, np.uint8).reshape(shape))
    return out


def ts(s):
    """'9:50' / '1:02:03' / '590' -> seconds"""
    if s is None:
        return None
    sec = 0.0
    for part in str(s).split(":"):
        sec = sec * 60 + float(part)
    return sec


def download(url, dest, start=None, end=None):
    cmd = [sys.executable, "-m", "yt_dlp", "--ffmpeg-location", os.path.dirname(config.FFMPEG),
           "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]", "--merge-output-format", "mp4",
           "-o", dest, "--force-overwrites"]
    if start is not None or end is not None:
        cmd += ["--download-sections", "*%s-%s" % (start or 0, end or "inf"), "--force-keyframes-at-cuts"]
    run(cmd + [url])
    return dest
