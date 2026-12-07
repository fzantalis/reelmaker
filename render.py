"""FFmpeg rendering: jump-cut the source, then lay it out per format and burn in captions."""
import os
import cv2
import numpy as np
from . import config, media, layout, captions


def _graph(job, name, text):
    p = os.path.join(job, name)
    open(p, "w", encoding="utf-8").write(text)
    return p


def cut(job, plan):
    segs = plan["segments"]
    parts, labels = [], []
    for i, (a, b) in enumerate(segs):
        d = b - a
        parts.append("[0:v]trim=start=%.3f:end=%.3f,setpts=PTS-STARTPTS,fps=%d[v%d]" % (a, b, config.FPS, i))
        parts.append("[0:a]atrim=start=%.3f:end=%.3f,asetpts=PTS-STARTPTS,afade=t=in:d=0.02,"
                     "afade=t=out:st=%.3f:d=0.02[a%d]" % (a, b, max(0, d - 0.02), i))
        labels.append("[v%d][a%d]" % (i, i))
    parts.append("%sconcat=n=%d:v=1:a=1[v][a]" % ("".join(labels), len(segs)))
    g = _graph(job, "cut.fg", ";\n".join(parts))
    out = os.path.join(job, "cut.mp4")
    media.run([config.FFMPEG, "-v", "error", "-y", "-i", plan["source"], "-/filter_complex", g,
               "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "fast", "-crf", "16",
               "-c:a", "aac", "-b:a", "192k", out])
    return out


def _background(job, W, H):
    p = os.path.join(job, "bg_%dx%d.png" % (W, H))
    top, bot = np.array([0x2A, 0x1B, 0x1B], np.float32), np.array([0x0C, 0x08, 0x08], np.float32)
    k = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    cv2.imwrite(p, np.broadcast_to(top * (1 - k) + bot * k, (H, W, 3)).astype(np.uint8))
    return p


def _mask(job, w, h, r):
    p = os.path.join(job, "mask_%dx%d.png" % (w, h))
    m = np.zeros((h, w), np.uint8)
    cv2.rectangle(m, (r, 0), (w - r - 1, h - 1), 255, -1)
    cv2.rectangle(m, (0, r), (w - 1, h - r - 1), 255, -1)
    for cx, cy in ((r, r), (w - r - 1, r), (r, h - r - 1), (w - r - 1, h - r - 1)):
        cv2.circle(m, (cx, cy), r, 255, -1, cv2.LINE_AA)
    cv2.imwrite(p, m)
    return p


def render(job, plan, an, fmt, mode="auto", suffix="", style=None):
    W, H = config.FORMATS[fmt]
    lay, cap_y = layout.plan_layout(an, W, H, mode)
    ass = "cc_%s_%s.ass" % (fmt, lay["mode"])
    captions.write_ass(plan["chunks"], os.path.join(job, ass), W, H, cap_y, style=style)
    inputs = ["-i", os.path.join(job, "cut.mp4")]
    if lay["mode"] == "stack":
        inputs += ["-loop", "1", "-i", _background(job, W, H)]
        items = lay["items"]
        g = ["[0:v]split=%d%s" % (len(items), "".join("[s%d]" % i for i in range(len(items)))),
             "[1:v]format=yuv420p[b0]"]
        for i, it in enumerate(items):
            cx, cy, cw, ch = it["src"]
            dx, dy, dw, dh = it["dst"]
            inputs += ["-loop", "1", "-i", _mask(job, dw, dh, lay["radius"])]
            g.append("[s%d]crop=%d:%d:%d:%d,scale=%d:%d,format=yuva420p[t%d]" % (i, cw, ch, cx, cy, dw, dh, i))
            g.append("[%d:v]format=gray[m%d]" % (2 + i, i))
            g.append("[t%d][m%d]alphamerge[r%d]" % (i, i, i))
            g.append("[b%d][r%d]overlay=%d:%d:shortest=1[b%d]" % (i, i, dx, dy, i + 1))
        g.append("[b%d]subtitles=%s,format=yuv420p[v]" % (len(items), ass))
    elif lay["mode"] == "crop":
        cx, cy, cw, ch = lay["src"]
        g = ["[0:v]crop=%d:%d:%d:%d,scale=%d:%d,setsar=1,subtitles=%s,format=yuv420p[v]" % (cw, ch, cx, cy, W, H, ass)]
    else:
        _, fy, fw, fh = lay["fg"]
        g = ["[0:v]split[a][b]",
             "[a]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,gblur=sigma=40,eq=brightness=-0.12[bg]"
             % (W, H, W, H),
             "[b]scale=%d:%d[fg]" % (fw, fh // 2 * 2),
             "[bg][fg]overlay=0:%d,setsar=1,subtitles=%s,format=yuv420p[v]" % (fy, ass)]
    graph = _graph(job, "render_%s.fg" % fmt, ";\n".join(g))
    os.makedirs(os.path.join(job, "out"), exist_ok=True)
    out = os.path.join(job, "out", "%s_%s_%s%s.mp4" % (os.path.basename(job), fmt, lay["mode"], suffix))
    media.run([config.FFMPEG, "-v", "error", "-y", *inputs, "-/filter_complex", graph, "-map", "[v]", "-map", "0:a",
               "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-maxrate", "12M", "-bufsize", "24M",
               "-r", str(config.FPS), "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest", out],
              cwd=job)
    return out
