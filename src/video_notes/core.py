from __future__ import annotations

import hashlib
import html
import json
import re
import subprocess
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse


ALLOWED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "vimeo.com",
    "www.vimeo.com",
    "player.vimeo.com",
    "loom.com",
    "www.loom.com",
}


class VideoNotesError(RuntimeError):
    pass


@dataclass
class QueueItem:
    id: str
    url: str
    status: str
    added_at: str
    title: str | None = None
    provider: str | None = None
    duration: float | None = None
    error: str | None = None


def validate_url(value: str) -> str:
    parsed = urlparse(value.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        raise VideoNotesError("Only HTTPS video URLs are accepted")
    if parsed.username or parsed.password or parsed.port:
        raise VideoNotesError("Credentials and custom ports are not allowed in URLs")
    if host not in ALLOWED_HOSTS:
        raise VideoNotesError("Only YouTube, Vimeo, and Loom URLs are supported")
    if not parsed.path or parsed.path == "/":
        raise VideoNotesError("The URL does not identify a video")
    return value.strip()


def item_id(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]


def extraction_url(url: str) -> str:
    """Use Vimeo's embeddable endpoint when its normal web page requires login."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    match = re.fullmatch(r"/(\d+)/?", parsed.path)
    if host in {"vimeo.com", "www.vimeo.com"} and match:
        return f"https://player.vimeo.com/video/{match.group(1)}"
    return url


def slugify(value: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:80] or fallback


def run_checked(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            args,
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
            timeout=60 * 60,
        )
    except FileNotFoundError as exc:
        raise VideoNotesError(f"Required command is not installed: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise VideoNotesError(f"Command timed out: {args[0]}") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "command failed").strip().splitlines()[-1]
        raise VideoNotesError(f"{args[0]} failed: {detail}") from exc


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.state = self.root / ".video-notes"
        self.queue_path = self.state / "queue.json"
        self.work = self.state / "work"
        self.videos = self.state / "videos"
        self.notes = self.root / "notes"

    def init(self) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        self.work.mkdir(parents=True, exist_ok=True)
        self.videos.mkdir(parents=True, exist_ok=True)
        self.notes.mkdir(parents=True, exist_ok=True)
        if not self.queue_path.exists():
            self._write([])

    def load(self) -> list[QueueItem]:
        self.init()
        try:
            raw = json.loads(self.queue_path.read_text(encoding="utf-8"))
            return [QueueItem(**item) for item in raw]
        except (json.JSONDecodeError, TypeError, KeyError) as exc:
            raise VideoNotesError(f"Invalid queue file: {self.queue_path}") from exc

    def _write(self, items: list[QueueItem]) -> None:
        temp = self.queue_path.with_suffix(".json.tmp")
        temp.write_text(json.dumps([asdict(x) for x in items], indent=2) + "\n", encoding="utf-8")
        temp.replace(self.queue_path)

    def add(self, url: str) -> QueueItem:
        url = validate_url(url)
        items = self.load()
        existing = next((item for item in items if item.url == url), None)
        if existing:
            return existing
        item = QueueItem(
            id=item_id(url),
            url=url,
            status="queued",
            added_at=datetime.now(UTC).isoformat(),
        )
        items.append(item)
        self._write(items)
        return item

    def update(self, changed: QueueItem) -> None:
        items = self.load()
        self._write([changed if item.id == changed.id else item for item in items])


def metadata(url: str) -> dict:
    result = run_checked([
        "yt-dlp", "--no-playlist", "--dump-single-json", "--skip-download",
        extraction_url(url),
    ])
    data = json.loads(result.stdout)
    return {
        "title": str(data.get("title") or "Untitled video"),
        "provider": str(data.get("extractor_key") or data.get("extractor") or "unknown"),
        "duration": float(data["duration"]) if data.get("duration") is not None else None,
        "webpage_url": str(data.get("webpage_url") or url),
    }


def download_audio(url: str, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / "audio.%(ext)s"
    run_checked([
        "yt-dlp", "--no-playlist", "--extract-audio", "--audio-format", "mp3",
        "--output", str(output), extraction_url(url),
    ])
    matches = list(directory.glob("audio.*"))
    if not matches:
        raise VideoNotesError("yt-dlp completed without producing audio")
    return matches[0]


def download_video(item: QueueItem, directory: Path) -> Path:
    """Download one source as an iPad-friendly MP4 when providers offer it."""
    url = extraction_url(validate_url(item.url))
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    safe_id = slugify(item.id, "video")
    stem = f"{slugify(item.title or safe_id, safe_id)}-{safe_id}"
    output = directory / f"{stem}.%(ext)s"
    result = run_checked([
        "yt-dlp",
        "--no-playlist",
        "--no-overwrites",
        "--format",
        (
            "bestvideo[height<=1080][vcodec^=avc1]+bestaudio[acodec^=mp4a]/"
            "best[height<=1080][ext=mp4]/"
            "bestvideo[height<=1080]+bestaudio/best[height<=1080]"
        ),
        "--merge-output-format",
        "mp4",
        "--remux-video",
        "mp4",
        "--print",
        "after_move:filepath",
        "--output",
        str(output),
        url,
    ])
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        raise VideoNotesError("yt-dlp completed without reporting a video path")
    downloaded = Path(lines[-1]).resolve()
    if not downloaded.is_relative_to(directory):
        raise VideoNotesError("yt-dlp reported a video outside the local video directory")
    if not downloaded.is_file():
        raise VideoNotesError("yt-dlp completed without producing a video file")
    return downloaded


def download_captions(url: str, directory: Path) -> Path | None:
    """Prefer provider captions; return None when the source has none."""
    directory.mkdir(parents=True, exist_ok=True)
    try:
        run_checked([
            "yt-dlp", "--no-playlist", "--skip-download", "--write-subs",
            "--write-auto-subs", "--sub-langs", "en.*", "--sub-format", "vtt",
            "--output", str(directory / "captions.%(ext)s"), extraction_url(url),
        ])
    except VideoNotesError:
        # Subtitle availability is inconsistent; audio transcription remains a
        # legitimate fallback. The later audio command will surface real access
        # or extractor failures.
        return None
    matches = sorted(directory.glob("captions*.vtt"))
    return matches[0] if matches else None


def vtt_to_text(source: Path, destination: Path) -> Path:
    """Create a local plain-text transcript from a WebVTT caption file."""
    lines: list[str] = []
    previous: str | None = None
    skipping_block = False
    for raw in source.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line:
            skipping_block = False
            continue
        if line == "WEBVTT" or line.isdigit() or "-->" in line:
            continue
        if line.startswith(("NOTE", "STYLE", "REGION")):
            skipping_block = True
            continue
        if skipping_block:
            continue
        line = html.unescape(re.sub(r"<[^>]+>", "", line)).strip()
        if line and line != previous:
            lines.append(line)
            previous = line
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return destination


def transcribe(audio: Path, model: Path, output: Path) -> Path:
    if not model.is_file():
        raise VideoNotesError(f"Whisper model not found: {model}")
    output.parent.mkdir(parents=True, exist_ok=True)
    run_checked([
        "whisper-cli", "--model", str(model.resolve()), "--language", "auto",
        "--output-txt", "--output-vtt", "--output-json-full",
        "--output-file", str(output), str(audio.resolve()),
    ])
    transcript = output.with_suffix(".txt")
    if not transcript.exists():
        raise VideoNotesError("whisper-cli completed without producing a transcript")
    return transcript


def timestamp_url(url: str, seconds: int) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if "youtu" in host:
        query = parse_qs(parsed.query, keep_blank_values=True)
        query["t"] = [f"{max(0, seconds)}s"]
        return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))
    fragment = f"t={max(0, seconds)}s"
    return urlunparse(parsed._replace(fragment=fragment))


def render_note(item: QueueItem, has_local_transcript: bool = False) -> str:
    title = item.title or "Untitled video"
    duration = "unknown" if item.duration is None else f"{int(item.duration // 60)}:{int(item.duration % 60):02d}"
    transcript_status = "available locally" if has_local_transcript else "not generated"
    return f"""# {title}

- Source: {item.url}
- Provider: {item.provider or 'unknown'}
- Duration: {duration}
- Processing status: `{item.status}`
- Personal review: `not-started`

## Summary

_Add an original summary here._

## Key concepts

- _Add a key concept._

## Tasks

- [ ] _Add a task._

## Questions

- _Add a question._

## Bookmarks

- [00:00]({timestamp_url(item.url, 0)}) — Start

## Personal notes

_Use this section while reviewing the source yourself._

## Transcript status

Working transcript: **{transcript_status}**. Transcripts stay in the ignored
`.video-notes/` working directory and are not copied into this public-safe note.
"""


def process_item(workspace: Workspace, item: QueueItem, model: Path | None) -> Path:
    item.status = "processing"
    item.error = None
    workspace.update(item)
    try:
        info = metadata(item.url)
        item.title = info["title"]
        item.provider = info["provider"]
        item.duration = info["duration"]
        job = workspace.work / item.id
        transcript_path = download_captions(item.url, job)
        if transcript_path is not None:
            transcript_path = vtt_to_text(transcript_path, job / "transcript.txt")
        if transcript_path is None and model:
            audio = download_audio(item.url, job)
            transcript_path = transcribe(audio, model, job / "transcript")
        item.status = "processed"
        note_path = workspace.notes / f"{slugify(item.title, item.id)}-{item.id}.md"
        note_path.write_text(render_note(item, transcript_path is not None), encoding="utf-8")
        workspace.update(item)
        return note_path
    except Exception as exc:
        item.status = "failed"
        item.error = str(exc)
        workspace.update(item)
        raise
