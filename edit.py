"""Decide what to keep: pause removal, false-start removal, caption chunks. Pure rules, no LLM."""
import json, os, re, unicodedata
import numpy as np
from . import config, media

PUNCT = r"[.,;!?·:…\"«»()]+"


def norm(w):
    w = unicodedata.normalize("NFD", re.sub(PUNCT, "", w.lower()))
    return "".join(c for c in w if unicodedata.category(c) != "Mn")


def load_corrections():
    if os.path.exists(config.CORRECTIONS):
        return json.load(open(config.CORRECTIONS, encoding="utf-8-sig"))
    return {}


_SPELL = {}


def _speller():
    if "d" not in _SPELL:
        _SPELL["d"] = None
        if os.path.exists(config.DICT + ".dic"):
            from spylls.hunspell import Dictionary
            _SPELL["d"] = Dictionary.from_files(config.DICT)
        _SPELL["known"] = set()
        for p in (config.KNOWN, config.VOCAB):
            if os.path.exists(p):
                _SPELL["known"] |= {l.strip().lower() for l in open(p, encoding="utf-8-sig")
                                    if l.strip() and not l.startswith("#")}
    return _SPELL["d"]


def known(word):
    """True unless word is Greek and missing from the Greek dictionary and the personal word list."""
    core = re.sub(PUNCT, "", word).strip()
    d = _speller()
    if d is None or not re.search(r"[Ͱ-Ͽἀ-῿]", core):
        return True
    return core.lower() in _SPELL["known"] or d.lookup(core) or d.lookup(core.lower())


def suggest(word, n=3):
    core = re.sub(PUNCT, "", word).strip()
    d = _speller()
    if d is None:
        return []
    out = []
    for s in d.suggest(core.lower()):
        out.append(s)
        if len(out) >= n:
            break
    return out


def add_known(word):
    core = re.sub(PUNCT, "", word).strip().lower()
    with open(config.KNOWN, "a", encoding="utf-8") as f:
        f.write(core + "\n")
    _speller()
    _SPELL["known"].add(core)


def flag_words(words):
    cache = {}
    for w in words:
        w.pop("unk", None), w.pop("sug", None)
        if not known(w["w"]):
            if w["w"] not in cache:
                cache[w["w"]] = suggest(w["w"])
            w["unk"], w["sug"] = True, cache[w["w"]]


def apply_corrections(words):
    fixes = load_corrections()
    for w in words:
        m = re.match(r"^(.*?)(%s)?$" % PUNCT, w["w"])
        core, tail = m.group(1), m.group(2) or ""
        if core in fixes:
            w["orig"] = w["w"]
            w["w"] = fixes[core] + tail
    return words


def silences(src):
    a = media.audio(src)
    hop = 320  # 20 ms at 16 kHz
    n = len(a) // hop
    db = 20 * np.log10(np.sqrt((a[:n * hop].reshape(n, hop) ** 2).mean(1)) + 1e-9)
    out, s = [], None
    for i, q in enumerate(list(db < config.SILENCE_DB) + [False]):
        if q and s is None:
            s = i
        if not q and s is not None:
            if (i - s) * 0.02 >= config.MIN_PAUSE:
                out.append((s * 0.02, i * 0.02))
            s = None
    return out


def false_starts(words):
    """'και κάποιοι agents ... και κάποιοι agents ήταν' -> cut the first attempt."""
    cuts, drop = [], set()
    nw = [norm(w["w"]) for w in words]
    i = 0
    while i < len(words):
        hit = None
        for n in (4, 3, 2):
            if i + n > len(words):
                continue
            if n == 2 and max(len(x) for x in nw[i:i + 2]) < 4:
                continue
            for j in range(i + n, min(i + n + 4, len(words) - n + 1)):
                if nw[i:i + n] == nw[j:j + n] and words[j]["s"] - words[i]["s"] < 6:
                    hit = j
                    break
            if hit:
                break
        if hit:
            cuts.append((words[i]["s"] - 0.05, words[hit]["s"] - 0.05))
            drop.update(range(i, hit))
            i = hit
        else:
            i += 1
    return cuts, drop


def leading_fragment(words):
    """Clip starts mid-sentence ('ιστορία. Έχουμε ...'): drop words up to the first sentence end."""
    if not words or not words[0]["w"][:1].islower():
        return 0
    for i, w in enumerate(words[:6]):
        if re.search(r"[.!?;]$", w["w"]) and i + 1 < len(words) and words[i + 1]["w"][:1].isupper():
            return i + 1
    return 0


def build_plan(src, words, reviewed=False):
    """words: source-time words; reviewed=True means they come from the review page (already corrected,
    may carry del=True). Returns the plan (segments in source time, chunks in output time)."""
    words = [dict(w, w=w["w"].strip()) for w in words]
    extra = []
    if not reviewed:
        words = apply_corrections(words)
        for w in words[:leading_fragment(words)]:
            w["del"] = True
    i = 0
    while i < len(words):  # deleted runs become cuts up to the next kept word
        if words[i].get("del"):
            j = i
            while j < len(words) and words[j].get("del"):
                j += 1
            a = words[i]["s"] - 0.03
            b = words[j]["s"] - 0.08 if j < len(words) else words[j - 1]["e"] + 0.5
            extra.append((a, max(a, b)))
            i = j
        else:
            i += 1
    all_words = words
    words = [w for w in words if not w.get("del")]
    flag_words([w for w in words if w["w"]])
    fs_cuts, drop = false_starts(words)
    words = [w for i, w in enumerate(words) if i not in drop and norm(w["w"]) not in config.FILLERS]
    extra_cuts = extra
    dur = media.probe(src)["duration"]
    start = max(0.0, words[0]["s"] - 0.12)
    end = min(dur, words[-1]["e"] + 0.30)

    cuts = []
    for a, b in silences(src):
        a, b = max(a, start), min(b, end)
        if b - a >= config.MIN_PAUSE:
            cuts.append((a + config.KEEP_PAD, b - config.KEEP_PAD))
    for w0, w1 in zip(words, words[1:]):  # untranscribed stretches: crosstalk, "εεε", false starts whisper merged
        if w1["s"] - w0["e"] > config.MAX_WORD_GAP:
            cuts.append((w0["e"] + 0.1, w1["s"] - 0.1))
    cuts = sorted(cuts + fs_cuts + list(extra_cuts))

    fr = lambda t: round(t * config.FPS) / config.FPS
    keep, t = [], start
    for a, b in cuts:
        if a > t:
            keep.append((t, a))
        t = max(t, b)
    keep.append((t, end))
    keep = [(fr(a), fr(b)) for a, b in keep if fr(b) - fr(a) >= 2 / config.FPS]
    for k, w in enumerate(all_words):
        w["i"] = k
    return {"source": os.path.abspath(src), "segments": keep, "words": all_words,
            "chunks": chunk(remap_words([w for w in words if w["w"]], keep))}


def remap(x, keep):
    o = 0.0
    for a, b in keep:
        if x < a:
            return o
        if x <= b:
            return o + (x - a)
        o += b - a
    return o


def remap_words(words, keep):
    return [{"w": w["w"], "s": round(remap(w["s"], keep), 3), "e": round(remap(w["e"], keep), 3),
             "p": w.get("p", 1.0), "orig": w.get("orig"), "i": w["i"],
             "unk": w.get("unk", False), "sug": w.get("sug", [])} for w in words]


def chunk(ws):
    st = config.STYLE
    chunks, cur = [], []
    for i, w in enumerate(ws):
        cur.append(w)
        text = " ".join(x["w"] for x in cur)
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        if (nxt is None or len(cur) >= st["max_words"] or len(text) >= st["max_chars"] - 4
                or re.search(r"[.,;!?·:]$", w["w"]) or nxt["s"] - w["e"] > 0.35
                or len(text) + 1 + len(nxt["w"]) > st["max_chars"]):
            chunks.append(cur)
            cur = []
    out = []
    for i, c in enumerate(chunks):
        e = c[-1]["e"] + 0.15
        if i + 1 < len(chunks):
            nxt = chunks[i + 1][0]["s"]
            e = nxt if nxt - c[-1]["e"] < 0.4 else min(e, nxt)
        out.append({"s": c[0]["s"], "e": round(e, 3), "words": c})
    return out


def caption_text(word, uppercase=True):
    t = re.sub(r"[.,;·:]+$", "", word)
    if not uppercase:
        return t
    t = unicodedata.normalize("NFD", t.upper()).replace("́", "")  # no tonos in Greek all-caps
    return unicodedata.normalize("NFC", t)
