import json
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from video_notes.core import (
    QueueItem,
    VideoNotesError,
    Workspace,
    download_video,
    extraction_url,
    render_note,
    timestamp_url,
    validate_url,
    vtt_to_text,
)


class CoreTests(unittest.TestCase):
    def test_valid_urls(self):
        for url in (
            "https://www.youtube.com/watch?v=abc123",
            "https://youtu.be/abc123",
            "https://vimeo.com/123456",
            "https://player.vimeo.com/video/123456",
            "https://www.loom.com/share/6405c1c52dfb4ef69875141ceb7ec862",
        ):
            with self.subTest(url=url):
                self.assertEqual(validate_url(url), url)

    def test_rejects_unsafe_or_unsupported_urls(self):
        for url in (
            "http://youtube.com/watch?v=x",
            "https://example.com/video",
            "https://user:secret@vimeo.com/1",
            "https://youtube.com:444/watch?v=x",
            "https://youtube.com/",
        ):
            with self.subTest(url=url), self.assertRaises(VideoNotesError):
                validate_url(url)

    def test_queue_is_durable_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Workspace(Path(directory))
            first = workspace.add("https://youtu.be/abc123")
            second = workspace.add("https://youtu.be/abc123")
            self.assertEqual(first.id, second.id)
            self.assertEqual(len(workspace.load()), 1)
            self.assertEqual(json.loads(workspace.queue_path.read_text())[0]["status"], "queued")

    def test_timestamp_links(self):
        self.assertTrue(timestamp_url("https://youtu.be/abc", 62).endswith("?t=62s"))
        self.assertTrue(timestamp_url("https://vimeo.com/123", 62).endswith("#t=62s"))

    def test_vimeo_pages_use_player_endpoint_for_extraction(self):
        self.assertEqual(
            extraction_url("https://vimeo.com/948455016"),
            "https://player.vimeo.com/video/948455016",
        )
        self.assertEqual(
            extraction_url("https://www.youtube.com/watch?v=abc"),
            "https://www.youtube.com/watch?v=abc",
        )

    def test_note_separates_processing_and_personal_review(self):
        item = QueueItem("abc", "https://youtu.be/x", "processed", "now", "Lesson", "Youtube", 62)
        note = render_note(item, True)
        self.assertIn("Processing status: `processed`", note)
        self.assertIn("Personal review: `not-started`", note)
        self.assertIn("https://youtu.be/x?t=0s", note)
        self.assertIn("available locally", note)

    def test_vtt_to_text_removes_cue_metadata_and_duplicate_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "captions.vtt"
            destination = root / "transcript.txt"
            source.write_text(
                "WEBVTT\n\n1\n00:00:01.000 --> 00:00:02.000\n"
                "<c>Hello &amp; welcome</c>\n\n2\n00:00:02.000 --> 00:00:03.000\n"
                "<c>Hello &amp; welcome</c>\nNext thought\n",
                encoding="utf-8",
            )
            self.assertEqual(vtt_to_text(source, destination), destination)
            self.assertEqual(destination.read_text(), "Hello & welcome\nNext thought\n")

    def test_download_video_uses_compatible_mp4_format_and_local_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            videos = root / "videos"
            expected = videos / "lesson-one.mp4"

            def run(args, cwd=None):
                expected.parent.mkdir(parents=True, exist_ok=True)
                expected.write_bytes(b"video")
                return CompletedProcess(args, 0, stdout=f"{expected}\n", stderr="")

            item = QueueItem("one", "https://youtu.be/abc", "processed", "now", "Lesson")
            with patch("video_notes.core.run_checked", side_effect=run) as checked:
                self.assertEqual(download_video(item, videos), expected.resolve())

            args = checked.call_args.args[0]
            self.assertIn("--no-playlist", args)
            self.assertIn("--no-overwrites", args)
            self.assertIn("--merge-output-format", args)
            self.assertIn("--remux-video", args)
            self.assertIn("height<=1080", args[args.index("--format") + 1])
            self.assertIn("vcodec^=avc1", args[args.index("--format") + 1])


if __name__ == "__main__":
    unittest.main()
