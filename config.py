import glob, os, shutil

ROOT = os.path.dirname(os.path.abspath(__file__))
JOBS = os.environ.get("REELMAKER_JOBS") or os.path.join(os.path.dirname(ROOT), "jobs")
CORRECTIONS = os.path.join(ROOT, "corrections.json")
VOCAB = os.path.join(ROOT, "vocab.txt")
YUNET = os.path.join(ROOT, "models", "face_detection_yunet.onnx")  # optional face detector
DICT = os.path.join(ROOT, "models", "el_GR")                       # optional Hunspell .dic/.aff
KNOWN = os.path.join(ROOT, "known_words.txt")                      # personal words the dictionary lacks


def _find(tool):
    p = shutil.which(tool)
    if p:
        return p
    hits = glob.glob(os.path.expandvars(
        rf"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\*\bin\{tool}.exe"))
    if hits:
        return hits[0]
    raise SystemExit("%s not found: install FFmpeg (winget install Gyan.FFmpeg)" % tool)


FFMPEG = os.environ.get("REELMAKER_FFMPEG") or _find("ffmpeg")
FFPROBE = os.environ.get("REELMAKER_FFPROBE") or _find("ffprobe")

FPS = 30
FORMATS = {"9x16": (1080, 1920), "4x5": (1080, 1350), "1x1": (1080, 1080), "16x9": (1920, 1080)}

# editing
SILENCE_DB = -34.0      # below this = pause
MIN_PAUSE = 0.28        # pauses longer than this are shortened
KEEP_PAD = 0.09         # silence kept each side of a cut
MAX_WORD_GAP = 0.7      # untranscribed stretches longer than this are cut (crosstalk, fillers)
FILLERS = {"εε", "εεε", "ε", "μμ", "μμμ", "χμ", "eh", "uh", "um", "hmm"}
LOW_CONF = 0.4          # words under this probability are flagged in review (besides dictionary misses)

# caption style
STYLE = {
    "font": "Segoe UI Black",
    "size": 84,                 # at 1080 px width
    "fill": "FFFFFF",
    "highlight": "FFD60A",
    "outline": 6,
    "shadow": 3,
    "uppercase": True,
    "max_chars": 18,
    "max_words": 3,
}
BG_COLOR = (0x12, 0x0D, 0x0D)   # BGR dark background for layouts
