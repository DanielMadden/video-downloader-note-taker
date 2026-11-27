# Video Downloader & Note Taker

A local-first CLI that queues YouTube, Vimeo, and Loom sources, collects metadata,
transcribes audio with `whisper.cpp`, and creates timestamp-friendly Markdown
notes. It deliberately keeps downloaded media, transcripts, cookies, and local
queue state out of Git.

Use it only with material you own or are authorized to access. The tool does
not bypass DRM, paywalls, or access controls. Review platform terms and
copyright restrictions before downloading or publishing source material.

## Requirements

- Python 3.11+
- [`yt-dlp`](https://github.com/yt-dlp/yt-dlp)
- `ffmpeg`
- Optional: [`whisper.cpp`](https://github.com/ggml-org/whisper.cpp) and a
  compatible model file

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Install system commands separately. On macOS with Homebrew:

```bash
brew install yt-dlp ffmpeg whisper-cpp
```

## Use

Initialize a notes workspace and add sources:

```bash
video-notes --workspace ./my-video-notes init
video-notes --workspace ./my-video-notes add "https://www.youtube.com/watch?v=..."
video-notes --workspace ./my-video-notes add "https://vimeo.com/..."
video-notes --workspace ./my-video-notes add "https://www.loom.com/share/..."
video-notes --workspace ./my-video-notes list
```

Create note templates. The processor first tries to retrieve existing captions;
if none are available and no Whisper model is supplied, it still creates a
metadata-only note:

```bash
video-notes --workspace ./my-video-notes process
```

Download audio and transcribe locally:

```bash
video-notes --workspace ./my-video-notes process \
  --model /absolute/path/to/ggml-large-v3-turbo.bin
```

Download queued videos without rerunning transcription or note generation:

```bash
video-notes --workspace ./my-video-notes download
video-notes --workspace ./my-video-notes download --id QUEUE_ITEM_ID
video-notes --workspace ./my-video-notes download --id FIRST_ID --id SECOND_ID
```

Downloads go to ignored `.video-notes/videos/`. The downloader prefers H.264
video and AAC audio in an MP4 container, caps resolution at 1080p, continues
past individual failures, and reuses a single file when multiple queue entries
point to the same source URL. This is intended for authorized personal offline
viewing; it does not use browser cookies or bypass DRM or access controls.

Generated Markdown goes in `notes/`. Working media, transcripts, metadata, and
queue state stay under `.video-notes/`, which should remain local.

Batch processing continues after an individual source fails, prints a final
success/failure count, and exits nonzero if any item failed. Provider WebVTT
captions are also converted into a clean local `transcript.txt` for downstream
analysis without copying the complete transcript into public notes.

## Public-repository safety

- Never commit `.video-notes/`, downloaded media, captions, browser cookies, or
  environment files.
- Generated note templates separate machine processing from personal review.
- A processed source is not automatically watched, understood, or completed.
- Prefer original summaries and short timestamp bookmarks over republishing
  complete copyrighted transcripts.
- Authentication is intentionally outside this CLI. If `yt-dlp` needs an
  authorized session, invoke it manually and keep cookie files outside the
  repository.

## Development

```bash
python3 -m unittest discover -s tests
python3 -m compileall -q src tests
```

If `pytest` is available, `pytest` is also supported.
