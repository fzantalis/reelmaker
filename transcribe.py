"""Local speech-to-text with word timings (faster-whisper)."""
import json, os
from . import config, media


def vocab_prompt():
    if not os.path.exists(config.VOCAB):
        return None
    words = [l.strip() for l in open(config.VOCAB, encoding="utf-8-sig") if l.strip() and not l.startswith("#")]
    return ", ".join(words) or None


def transcribe(src, out_json, language="el", model="large-v3", device="cpu"):
    from faster_whisper import WhisperModel
    m = WhisperModel(model, device=device, compute_type="float16" if device == "cuda" else "int8")
    segs, info = m.transcribe(media.audio(src), language=language, word_timestamps=True, beam_size=5,
                              initial_prompt=vocab_prompt())
    words = [{"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 3)}
             for s in segs for w in s.words if w.word.strip()]
    json.dump({"duration": info.duration, "language": language, "words": words},
              open(out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    return words
