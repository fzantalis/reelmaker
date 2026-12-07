<p align="center">
  <img src="assets/logo.jpg" alt="reelmaker" width="680">
</p>

Turns talking-head and video-call clips into captioned social reels. Runs locally with no LLM: `faster-whisper` for word-level transcription, rule-based jump cutting, OpenCV for call-tile layout and face centring, and FFmpeg/libass for rendering.

## Quick start

Requires Python 3.10+ and FFmpeg (`winget install Gyan.FFmpeg` on Windows, `brew install ffmpeg` on macOS, or `apt install ffmpeg` on Linux).

**Windows**
```powershell
git clone https://github.com/fzantalis/reelmaker.git
cd reelmaker
.\start.bat
```

**macOS / Linux**
```bash
git clone https://github.com/fzantalis/reelmaker.git
cd reelmaker
chmod +x start.sh
./start.sh
```

Both launchers create `.venv`, install `requirements.txt` on first run, and open the web interface at `http://127.0.0.1:8765/`.

## What it does

1. **Import**: upload a local video, paste a local path, or drop in a YouTube URL (with optional start/end timestamps).
2. **Transcribe**: `faster-whisper` (`large-v3`, `medium`, or `small`) with per-word timings. Terms in `vocab.txt` prime the spelling.
3. **Auto-fix**: applies `corrections.json` for recurring misheard words (e.g. `"μήνος": "σμήνος"`).
4. **Cut**:
   - shortens pauses below -34 dB to ~0.2 s;
   - removes stretches with no transcribed speech (crosstalk, fillers);
   - drops repeated false starts and leading sentence fragments.
5. **Review & style in the browser**:
   - watch the jump-cut video with synced caption lines;
   - edit words inline, filter to flagged/low-confidence words, add terms to `known_words.txt`, or tick lines to cut;
   - pick text color, highlight color, caption size, and uppercase toggle with a live preview;
   - render to `9:16`, `4:5`, `1:1`, or `16:9` and download directly from the page.
6. **Layout modes**:
   - `stack`: detects video-call tiles (including dark ones via grid inference), centres each speaker, and packs tiles with rounded corners;
   - `blur`: original frame centred over a blurred, darkened copy;
   - `crop`: crops to the target aspect ratio around the speaker;
   - `auto`: uses `stack` when tiles are detected, otherwise `crop` for vertical formats and `blur` for the rest.

## CLI usage

Run from the parent directory of `reelmaker/`:

```bash
# open the web UI
python -m reelmaker web

# prep a YouTube section, then open it in the browser
python -m reelmaker prep "https://www.youtube.com/watch?v=..." --start 9:50 --end 10:53 --name teaser
python -m reelmaker review teaser

# fully automatic render across multiple formats
python -m reelmaker make clip.mp4 --name myclip --formats 9x16,4x5,1x1 --mode auto

# re-render an existing job with a different layout
python -m reelmaker render teaser --formats 9x16 --mode blur
```

Jobs are stored in `../jobs/<name>/` (override with `REELMAKER_JOBS`):

| File | Description |
|---|---|
| `source.mp4` | input clip |
| `words.json` | cached transcript |
| `plan.json` | segments, words, and caption chunks |
| `cut.mp4` | jump-cut preview |
| `out/*.mp4` | rendered outputs |

## Tuning

- `config.py` — silence threshold, pause padding, default caption font/colors/size, output formats.
- `corrections.json` — misheard word to replacement map (grows from the UI when "remember these fixes" is ticked).
- `vocab.txt` — names and domain terms passed as Whisper's initial prompt.
- `known_words.txt` — valid words missing from the bundled Greek Hunspell dictionary (`models/el_GR.dic`).
- `models/face_detection_yunet.onnx` — OpenCV YuNet face detector for framing (falls back to motion if removed).

## Limits

- Grammar-level transcription errors aren't caught automatically; fix them in the review UI.
- `crop` framing is static per clip (no dynamic pan/follow).
- `stack` keeps all detected call tiles visible rather than switching to the active speaker.
