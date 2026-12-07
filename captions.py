"""Animated word-highlight captions as an .ass file (rendered by FFmpeg/libass)."""
from . import config
from .edit import caption_text


def _ass_color(hex6):
    hex6 = hex6.lstrip("#").strip()
    r, g, b = hex6[0:2], hex6[2:4], hex6[4:6]
    return "&H00%s%s%s" % (b, g, r)


def _t(sec):
    sec = max(0.0, sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return "%d:%02d:%05.2f" % (h, m, s)


def write_ass(chunks, path, W, H, y, style=None):
    st = {**config.STYLE, **(style or {})}
    k = W / 1080
    size = round(st["size"] * k)
    hi, fill = _ass_color(st["highlight"]), _ass_color(st["fill"])
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: %d" % W, "PlayResY: %d" % H, "WrapStyle: 2",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        "Style: CC,%s,%d,%s,%s,&H00000000,&H90000000,0,0,0,0,100,100,1,0,1,%d,%d,5,20,20,20,1"
        % (st["font"], size, fill, fill, round(st["outline"] * k), round(st["shadow"] * k)),
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for c in chunks:
        words = [caption_text(w["w"], st["uppercase"]) for w in c["words"]]
        n_chars = len(" ".join(words))
        fs = size if n_chars * 0.6 * size <= 0.9 * W else int(0.9 * W / (n_chars * 0.6))
        for i, w in enumerate(c["words"]):
            s = c["s"] if i == 0 else w["s"]
            e = c["e"] if i == len(c["words"]) - 1 else c["words"][i + 1]["s"]
            if e - s < 0.01:
                continue
            txt = " ".join(("{\\c%s}%s{\\c%s}" % (hi, x, fill)) if j == i else x for j, x in enumerate(words))
            tag = "\\an5\\pos(%d,%d)\\fs%d" % (W // 2, y, fs)
            if i == 0:  # pop-in
                tag += "\\fscx78\\fscy78\\t(0,100,\\fscx106\\fscy106)\\t(100,200,\\fscx100\\fscy100)"
            lines.append("Dialogue: 0,%s,%s,CC,,0,0,0,,{%s}%s" % (_t(s), _t(e), tag, txt))
    open(path, "w", encoding="utf-8-sig").write("\n".join(lines) + "\n")
