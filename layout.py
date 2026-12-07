"""Reframing: find call-layout tiles and where people are, then plan how to fill a target aspect ratio."""
import math, os
import cv2
import numpy as np
from . import config, media

try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except AttributeError:
    pass


def detect_tiles(gray_frames):
    """Rectangles (x, y, w, h) of video-call tiles separated by dark gaps; [] if the frame is one picture."""
    H, W = gray_frames[0].shape
    lit = np.median(np.stack(gray_frames), axis=0) > 12
    lit = cv2.morphologyEx(lit.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(lit, connectivity=4)
    tiles = []
    for x, y, w, h, area in stats[1:]:
        if w * h < 0.04 * W * H or not (1.2 < w / h < 2.2) or area < 0.6 * w * h:
            continue
        tiles.append((int(x), int(y), int(w), int(h)))
    if not tiles or (len(tiles) == 1 and tiles[0][2] * tiles[0][3] > 0.8 * W * H):
        return []
    tiles += _infer_dark_tiles(tiles, gray_frames, lit)
    return sorted(tiles, key=lambda r: (round(r[1] / 50), r[0]))


def _infer_dark_tiles(tiles, gray_frames, lit):
    """Call layouts use equal tiles; a tile with a black wall is invisible to thresholds, so test the
    grid positions next to the found rows for picture content or motion."""
    H, W = lit.shape
    tw = int(np.median([t[2] for t in tiles]))
    th = int(np.median([t[3] for t in tiles]))
    xs = sorted(t[0] for t in tiles)
    gap = min([b - a - tw for a, b in zip(xs, xs[1:]) if b - a - tw > 0] or [12])
    left, right = min(t[0] for t in tiles), max(t[0] + t[2] for t in tiles)
    motion = np.zeros((H, W), np.float32)
    for a, b in zip(gray_frames, gray_frames[1:]):
        motion += cv2.absdiff(a, b) > 12
    content = lit.astype(bool) | (motion >= 2)
    found = []
    top, bottom = min(t[1] for t in tiles), max(t[1] + t[3] for t in tiles)
    rows = []
    y = bottom + gap
    while y + th <= H:
        rows.append(y); y += th + gap
    y = top - gap - th
    while y >= 0:
        rows.append(y); y -= th + gap
    for y in rows:
        cands = [x for x in {int((left + right) / 2 - tw / 2)} | set(xs) if 0 <= x and x + tw <= W]
        for score, x in sorted(((content[y:y + th, x:x + tw].mean(), x) for x in cands), reverse=True):
            if score < 0.15:
                break
            if any(abs(x - f[0]) < tw and abs(y - f[1]) < th for f in found + tiles):
                continue
            found.append((x, y, tw, th))
    return found


def _faces(frames_bgr, rect):
    if not os.path.exists(config.YUNET):
        return []
    x, y, w, h = rect
    det = cv2.FaceDetectorYN.create(config.YUNET, "", (w, h), 0.7)
    pts = []
    for f in frames_bgr:
        _, faces = det.detect(np.ascontiguousarray(f[y:y + h, x:x + w]))
        if faces is not None and len(faces):
            fx, fy, fw, fh = max(faces, key=lambda r: r[2] * r[3])[:4]
            pts.append((x + fx + fw / 2, y + fy + fh / 2))
    return pts


def focus_point(frames_gray, frames_bgr, rect):
    """Where the person is inside rect: face detector if available, else centroid of motion."""
    pts = _faces(frames_bgr, rect)
    if pts:
        return tuple(float(v) for v in np.median(np.array(pts), axis=0))
    x, y, w, h = rect
    acc = np.zeros((h, w), np.float32)
    for a, b in zip(frames_gray, frames_gray[1:]):
        acc += cv2.absdiff(a[y:y + h, x:x + w], b[y:y + h, x:x + w]).astype(np.float32)
    acc = cv2.GaussianBlur(acc, (0, 0), 15)
    acc[acc < acc.max() * 0.3] = 0
    if acc.sum() < 1e-3:
        return (x + w / 2, y + h * 0.45)
    ys, xs = np.indices(acc.shape)
    return (x + (xs * acc).sum() / acc.sum(), y + min((ys * acc).sum() / acc.sum(), h * 0.6))


def crop_rect(rect, focus, aspect, inset=6):
    """Largest crop of rect with the given aspect (w/h), centred on focus, clamped inside rect."""
    x, y, w, h = rect
    x, y, w, h = x + inset, y + inset, w - 2 * inset, h - 2 * inset
    if w / h > aspect:
        cw, ch = h * aspect, h
    else:
        cw, ch = w, w / aspect
    cx = min(max(focus[0] - cw / 2, x), x + w - cw)
    cy = min(max(focus[1] - ch * 0.42, y), y + h - ch)
    ev = lambda v: int(v) // 2 * 2
    return ev(cx), ev(cy), ev(cw), ev(ch)


def grid(n, W, H, tile_aspect, gap):
    """Choose rows x cols for n tiles in W x H that keeps the most picture; returns slot rects."""
    best = None
    for rows in range(1, n + 1):
        cols = math.ceil(n / rows)
        sw, sh = (W - gap * (cols + 1)) / cols, (H - gap * (rows + 1)) / rows
        a = sw / sh
        kept = min(a, tile_aspect) / max(a, tile_aspect)  # fraction of the tile that survives the crop
        score = sw * sh * kept ** 2
        if best is None or score > best[0]:
            best = (score, rows, cols, sw, sh)
    _, rows, cols, sw, sh = best
    slots = []
    for i in range(n):
        r, c = divmod(i, cols)
        in_row = min(cols, n - r * cols)
        x0 = (W - (in_row * sw + (in_row - 1) * gap)) / 2
        ev = lambda v: int(round(v)) // 2 * 2
        slots.append((ev(x0 + c * (sw + gap)), ev(gap + r * (sh + gap)), ev(sw), ev(sh)))
    return slots, rows


def analyze(src):
    g = media.frames(src, 8, gray=True)
    bgr = media.frames(src, 4, gray=False)
    tiles = detect_tiles(g)
    info = media.probe(src)
    full = (0, 0, info["w"], info["h"])
    return {"w": info["w"], "h": info["h"], "tiles": tiles,
            "tile_focus": [focus_point(g, bgr, t) for t in tiles],
            "focus": focus_point(g, bgr, full)}


def plan_layout(an, W, H, mode):
    """Returns a layout dict for render.py and the caption y position."""
    if mode == "auto":
        mode = "stack" if len(an["tiles"]) >= 2 else ("crop" if H / W > 1 else "blur")
    if mode == "stack" and len(an["tiles"]) >= 2:
        gap = round(18 * W / 1080)
        t0 = an["tiles"][0]
        slots, rows = grid(len(an["tiles"]), W, H, t0[2] / t0[3], gap)
        items = [{"src": crop_rect(t, f, s[2] / s[3]), "dst": s}
                 for t, f, s in zip(an["tiles"], an["tile_focus"], slots)]
        if rows >= 2:  # caption on the seam above the last row
            y = slots[-1][1] - gap // 2
        else:
            y = int(H * 0.82)
        return {"mode": "stack", "items": items, "radius": round(34 * W / 1080)}, y
    if mode == "crop":
        full = (0, 0, an["w"], an["h"])
        return {"mode": "crop", "src": crop_rect(full, an["focus"], W / H, inset=0)}, int(H * 0.72)
    fg_h = int(W * an["h"] / an["w"])
    fg_y = (H - fg_h) // 2
    return {"mode": "blur", "fg": (0, fg_y, W, fg_h)}, min(H - int(H * 0.1), fg_y + fg_h + int(H * 0.08))
