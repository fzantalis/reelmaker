"""Local web UI: upload videos or paste URLs, prep/transcribe, edit captions/cuts, and render."""
import json, os, re, shutil, threading, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import unquote, urlparse, parse_qs
from . import config, edit, pipeline, render

STATE = {
    "initial_job": None,
    "busy": False,
    "task": "",
    "job": None,
    "log": [],
    "error": None,
    "outputs": [],
}
PUNCT = r"[.,;!?·:…]+$"
UPLOADS_DIR = os.path.join(config.JOBS, "_uploads")


def _safe_name(name):
    s = re.sub(r"[^\w-]+", "_", (name or "").strip()).strip("_")[:50]
    if not s or s.startswith("_"):
        return None
    return s


def _unique_name(base):
    s = _safe_name(base) or "clip"
    cand, n = s, 2
    while os.path.exists(os.path.join(config.JOBS, cand)):
        cand = "%s_%d" % (s, n)
        n += 1
    return cand


def _job_path(name):
    s = _safe_name(name)
    if not s:
        return None
    p = os.path.join(config.JOBS, s)
    return p if os.path.isdir(p) else None


def _job_outputs(job):
    out_dir = os.path.join(job, "out")
    if not os.path.isdir(out_dir):
        return []
    files = [f for f in os.listdir(out_dir) if f.lower().endswith(".mp4")]
    files.sort(key=lambda f: os.path.getmtime(os.path.join(out_dir, f)), reverse=True)
    return files


def _list_jobs():
    if not os.path.isdir(config.JOBS):
        return []
    items = []
    for name in os.listdir(config.JOBS):
        if name.startswith("_") or name.startswith("."):
            continue
        p = os.path.join(config.JOBS, name)
        if not os.path.isdir(p):
            continue
        plan_p = os.path.join(p, "plan.json")
        cut_p = os.path.join(p, "cut.mp4")
        ready = os.path.exists(plan_p) and os.path.exists(cut_p)
        chunks = 0
        flagged = 0
        duration = None
        if ready:
            try:
                plan = pipeline.load(p, "plan.json")
                chunks = len(plan.get("chunks", []))
                flagged = sum(
                    1 for c in plan.get("chunks", []) for w in c.get("words", [])
                    if w.get("unk") or w.get("p", 1.0) < config.LOW_CONF
                )
                segs = plan.get("segments", [])
                duration = round(sum(b - a for a, b in segs), 1) if segs else None
            except Exception:
                ready = False
        items.append({
            "name": name,
            "ready": ready,
            "chunks": chunks,
            "flagged": flagged,
            "duration": duration,
            "outputs": _job_outputs(p),
            "mtime": os.path.getmtime(p),
        })
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items


def _learn(old, new):
    o, n = re.sub(PUNCT, "", old), re.sub(PUNCT, "", new)
    if o == n or not n or " " in n or " " in o or edit.known(o):
        return  # only misspellings are learned; a real word changed for grammar is not
    fixes = edit.load_corrections()
    fixes[o] = n
    json.dump(fixes, open(config.CORRECTIONS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def save(job, changes, learn=False):
    plan = pipeline.load(job, "plan.json")
    words = plan["words"]
    for c in changes:
        w = words[c["i"]]
        if c.get("del"):
            w["del"] = True
        if c["w"] != w["w"]:
            if learn:
                _learn(w["w"], c["w"])
            w["w"] = c["w"]
    plan = edit.build_plan(plan["source"], words, reviewed=True)
    pipeline._save(job, "plan.json", plan)
    render.cut(job, plan)
    return plan


def _log(msg):
    STATE["log"].append(str(msg))


def _bg(task, job_name, fn, *a):
    def run():
        STATE["busy"] = True
        STATE["task"] = task
        STATE["job"] = job_name
        STATE["error"] = None
        try:
            fn(*a)
        except Exception as e:
            STATE["error"] = str(e)
            _log("ERROR: %s" % e)
        finally:
            STATE["busy"] = False
    threading.Thread(target=run, daemon=True).start()


def _run_prep(source, name, start, end, lang, model):
    job = pipeline.prep(
        source,
        name=name,
        start=start or None,
        end=end or None,
        language=None if not lang or lang == "auto" else lang,
        model=model or "large-v3",
        log=_log,
    )
    STATE["job"] = os.path.basename(job)
    STATE["outputs"] = _job_outputs(job)


def _run_save(job, changes, learn):
    save(job, changes, learn)
    _log("saved")


def _clean_style(raw):
    if not isinstance(raw, dict):
        return None
    out = {}
    for k in ("fill", "highlight"):
        v = str(raw.get(k, "")).lstrip("#").strip()
        if re.fullmatch(r"[0-9a-fA-F]{6}", v):
            out[k] = v.upper()
    if "size" in raw:
        try:
            out["size"] = max(48, min(140, int(raw["size"])))
        except (TypeError, ValueError):
            pass
    if "uppercase" in raw:
        out["uppercase"] = bool(raw["uppercase"])
    return out or None


def _run_render(job, formats, mode, style=None):
    outs = pipeline.render_all(job, formats, mode, log=_log, style=style)
    STATE["outputs"] = [os.path.basename(o) for o in outs]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, ctype, download_name=None):
        size = os.path.getsize(path)
        rng = self.headers.get("Range")
        a, b = 0, size - 1
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                a = int(m.group(1) or 0)
                b = int(m.group(2)) if m.group(2) else size - 1
                b = min(b, size - 1)
        length = max(0, b - a + 1)
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if rng:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, size))
        if download_name:
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % download_name)
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(a)
            rem = length
            while rem > 0:
                chunk = f.read(min(65536, rem))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break
                rem -= len(chunk)

    def _json_body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        parsed = urlparse(self.path)
        p = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        if p == "/":
            return self._file(os.path.join(config.ROOT, "review.html"), "text/html; charset=utf-8")

        if p == "/api/jobs":
            return self._send(200, {
                "jobs": _list_jobs(),
                "initial_job": STATE["initial_job"],
                "formats": list(config.FORMATS),
            })

        if p == "/api/status":
            return self._send(200, {
                "busy": STATE["busy"],
                "task": STATE["task"],
                "job": STATE["job"],
                "log": STATE["log"][-30:],
                "error": STATE["error"],
                "outputs": STATE["outputs"],
            })

        m = re.match(r"^/api/job/([^/]+)/plan$", p)
        if m:
            job = _job_path(m.group(1))
            if not job or not os.path.exists(os.path.join(job, "plan.json")):
                return self._send(404, {"error": "job not found"})
            plan = pipeline.load(job, "plan.json")
            return self._send(200, {
                "job": os.path.basename(job),
                "chunks": plan["chunks"],
                "low": config.LOW_CONF,
                "formats": list(config.FORMATS),
                "outputs": _job_outputs(job),
                "style": {
                    "fill": config.STYLE["fill"],
                    "highlight": config.STYLE["highlight"],
                    "size": config.STYLE["size"],
                    "uppercase": config.STYLE["uppercase"],
                },
            })

        m = re.match(r"^/media/([^/]+)/cut\.mp4$", p)
        if m:
            job = _job_path(m.group(1))
            f = os.path.join(job, "cut.mp4") if job else ""
            if f and os.path.exists(f):
                return self._file(f, "video/mp4")
            return self._send(404, {"error": "cut.mp4 not found"})

        m = re.match(r"^/out/([^/]+)/([^/]+)$", p)
        if m:
            job = _job_path(m.group(1))
            fname = os.path.basename(m.group(2))
            f = os.path.join(job, "out", fname) if job else ""
            if f and os.path.exists(f):
                dl = fname if qs.get("download") == ["1"] else None
                return self._file(f, "video/mp4", download_name=dl)
            return self._send(404, {"error": "output not found"})

        self._send(404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        p = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        if p == "/api/upload":
            length = int(self.headers.get("Content-Length", 0))
            if length <= 0:
                return self._send(400, {"error": "empty upload"})
            raw_name = (qs.get("filename") or ["upload.mp4"])[0]
            base, ext = os.path.splitext(os.path.basename(raw_name))
            ext = re.sub(r"[^\w.]", "", ext) or ".mp4"
            safe_base = _safe_name(base) or "upload"
            os.makedirs(UPLOADS_DIR, exist_ok=True)
            dest = os.path.join(UPLOADS_DIR, "%s%s" % (safe_base, ext))
            idx = 2
            while os.path.exists(dest):
                dest = os.path.join(UPLOADS_DIR, "%s_%d%s" % (safe_base, idx, ext))
                idx += 1
            rem = length
            with open(dest, "wb") as f:
                while rem > 0:
                    chunk = self.rfile.read(min(1024 * 1024, rem))
                    if not chunk:
                        break
                    f.write(chunk)
                    rem -= len(chunk)
            return self._send(200, {"path": dest, "filename": os.path.basename(dest)})

        body = self._json_body()

        if p == "/api/known":
            edit.add_known(body["w"])
            return self._send(200, {"ok": True})

        if STATE["busy"]:
            return self._send(409, {"error": "busy"})

        if p == "/api/prep":
            source = (body.get("source") or "").strip().strip('"')
            if not source:
                return self._send(400, {"error": "source is required"})
            is_url = re.match(r"https?://", source) is not None
            if not is_url and not os.path.exists(source):
                return self._send(400, {"error": "file not found: " + source})
            raw_name = (body.get("name") or "").strip()
            if raw_name:
                name = _safe_name(raw_name)
                if not name:
                    return self._send(400, {"error": "invalid job name"})
            else:
                stem = os.path.splitext(os.path.basename(source.split("?")[0]))[0]
                name = _unique_name(stem)
            STATE["log"] = ["starting job: %s" % name]
            STATE["outputs"] = []
            _bg("prep", name, _run_prep, source, name, body.get("start"), body.get("end"),
                body.get("lang", "el"), body.get("model", "large-v3"))
            return self._send(200, {"ok": True, "job": name})

        m = re.match(r"^/api/job/([^/]+)/save$", p)
        if m:
            job = _job_path(m.group(1))
            if not job:
                return self._send(404, {"error": "job not found"})
            STATE["log"] = ["saving and re-cutting ..."]
            _bg("save", os.path.basename(job), _run_save, job, body["changes"], body.get("learn", False))
            return self._send(200, {"ok": True})

        m = re.match(r"^/api/job/([^/]+)/render$", p)
        if m:
            job = _job_path(m.group(1))
            if not job:
                return self._send(404, {"error": "job not found"})
            formats = body.get("formats") or ["9x16"]
            mode = body.get("mode", "auto")
            style = _clean_style(body.get("style"))
            STATE["log"], STATE["outputs"] = [], []
            _bg("render", os.path.basename(job), _run_render, job, formats, mode, style)
            return self._send(200, {"ok": True})

        self._send(404, {"error": "not found"})

    def do_DELETE(self):
        p = unquote(urlparse(self.path).path)
        if STATE["busy"]:
            return self._send(409, {"error": "busy"})
        m = re.match(r"^/api/job/([^/]+)$", p)
        if m:
            job = _job_path(m.group(1))
            if not job:
                return self._send(404, {"error": "job not found"})
            shutil.rmtree(job)
            if STATE["job"] == m.group(1):
                STATE["job"] = None
            return self._send(200, {"ok": True})
        self._send(404, {"error": "not found"})


def serve(job=None, port=8765, open_browser=True):
    os.makedirs(config.JOBS, exist_ok=True)
    STATE["initial_job"] = os.path.basename(job) if job else None
    STATE["job"] = STATE["initial_job"]
    url = "http://127.0.0.1:%d/" % port
    print("reelmaker web UI: %s  (Ctrl+C to stop)" % url, flush=True)
    if open_browser:
        webbrowser.open(url)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
