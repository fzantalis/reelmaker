"""reelmaker: talking-head / video-call clips -> captioned social reels, no LLM.

  python -m reelmaker web    [--port 8765]          # web UI: upload/URL -> prep -> edit -> render
  python -m reelmaker review [name] [--port 8765]   # open web UI (optionally directly on a job)
  python -m reelmaker prep   <file-or-url> [--start 9:50 --end 10:53] [--name teaser]
  python -m reelmaker render <name> [--formats 9x16,4x5,1x1] [--mode auto|stack|blur|crop]
  python -m reelmaker make   <file-or-url> [...prep args] [--formats ...] [--mode ...]   # prep + render, no review
"""
import argparse, os
from . import pipeline


def main():
    ap = argparse.ArgumentParser(prog="reelmaker", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    for c in ("prep", "make"):
        p = sub.add_parser(c)
        p.add_argument("source")
        p.add_argument("--name")
        p.add_argument("--start")
        p.add_argument("--end")
        p.add_argument("--lang", default="el")
        p.add_argument("--model", default="large-v3")
    for c in ("render", "make"):
        p = sub.choices[c] if c in sub.choices else sub.add_parser(c)
        if c == "render":
            p.add_argument("name")
        p.add_argument("--formats", default="9x16")
        p.add_argument("--mode", default="auto", choices=["auto", "stack", "blur", "crop"])
    p = sub.add_parser("review")
    p.add_argument("name", nargs="?")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    p = sub.add_parser("web")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    if not a.cmd or a.cmd == "web":
        from . import review
        review.serve(None, getattr(a, "port", 8765), open_browser=not getattr(a, "no_browser", False))
    elif a.cmd in ("prep", "make"):
        job = pipeline.prep(a.source, a.name, a.start, a.end, a.lang, a.model)
        if a.cmd == "make":
            pipeline.render_all(job, a.formats.split(","), a.mode)
        else:
            print("next: python -m reelmaker review %s" % os.path.basename(job))
    elif a.cmd == "render":
        pipeline.render_all(pipeline.job_dir(a.name), a.formats.split(","), a.mode)
    elif a.cmd == "review":
        from . import review
        job = pipeline.job_dir(a.name) if a.name else None
        review.serve(job, a.port, open_browser=not a.no_browser)


if __name__ == "__main__":
    main()
