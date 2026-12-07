"""Job lifecycle: prep (source -> transcript -> plan -> cut) and render."""
import json, os, re, shutil
from . import config, media, transcribe, edit, layout, render


def job_dir(name):
    d = os.path.join(config.JOBS, name)
    os.makedirs(d, exist_ok=True)
    return d


def _save(job, name, obj):
    json.dump(obj, open(os.path.join(job, name), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def load(job, name):
    return json.load(open(os.path.join(job, name), encoding="utf-8"))


def prep(source, name=None, start=None, end=None, language="el", model="large-v3", log=print):
    is_url = re.match(r"https?://", source) is not None
    name = name or re.sub(r"[^\w-]+", "_", os.path.splitext(os.path.basename(source.split("?")[0]))[0])[:40]
    job = job_dir(name)
    src = os.path.join(job, "source.mp4")
    if not os.path.exists(src):
        s, e = media.ts(start), media.ts(end)
        if is_url:
            log("downloading ...")
            media.download(source, src, s, e)
        elif s is not None or e is not None:
            args = (["-ss", str(s)] if s else []) + (["-to", str(e)] if e else [])
            media.run([config.FFMPEG, "-v", "error", "-y", *args, "-i", source, "-c:v", "libx264", "-crf", "16",
                       "-c:a", "aac", "-b:a", "192k", src])
        else:
            shutil.copy(source, src)
    words_p = os.path.join(job, "words.json")
    if not os.path.exists(words_p):
        log("transcribing (%s) ..." % model)
        transcribe.transcribe(src, words_p, language, model)
    log("planning cuts and captions ...")
    plan = edit.build_plan(src, load(job, "words.json")["words"])
    _save(job, "plan.json", plan)
    log("cutting ...")
    render.cut(job, plan)
    log("analysing layout ...")
    _save(job, "layout.json", layout.analyze(os.path.join(job, "cut.mp4")))
    orig = media.probe(src)["duration"]
    log("ready: %s  (%.1fs -> %.1fs, %d captions, %d flagged words)" % (
        job, orig, sum(b - a for a, b in plan["segments"]), len(plan["chunks"]),
        sum(w["unk"] or w["p"] < config.LOW_CONF for c in plan["chunks"] for w in c["words"])))
    return job


def render_all(job, formats=("9x16",), mode="auto", log=print, style=None):
    plan, an = load(job, "plan.json"), load(job, "layout.json")
    outs = []
    for f in formats:
        log("rendering %s (%s) ..." % (f, mode))
        outs.append(render.render(job, plan, an, f, mode, style=style))
        log("  -> " + outs[-1])
    return outs
