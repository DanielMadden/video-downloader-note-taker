import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from video_notes.cli import main
from video_notes.core import QueueItem, VideoNotesError


class CliBatchTests(unittest.TestCase):
    def test_process_continues_after_failure_and_returns_nonzero(self):
        items = [
            QueueItem("bad", "https://youtu.be/bad", "queued", "now"),
            QueueItem("good", "https://youtu.be/good", "queued", "now"),
        ]

        def process(_workspace, item, _model):
            if item.id == "bad":
                raise VideoNotesError("unavailable")
            return Path("notes/good.md")

        stdout = io.StringIO()
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as directory, patch(
            "video_notes.cli.Workspace.load", return_value=items
        ), patch("video_notes.cli.process_item", side_effect=process), redirect_stdout(
            stdout
        ), redirect_stderr(stderr):
            result = main(["--workspace", directory, "process"])

        self.assertEqual(result, 2)
        self.assertIn("Created notes/good.md", stdout.getvalue())
        self.assertIn("Processed 1; failed 1", stdout.getvalue())
        self.assertIn("error [bad]: unavailable", stderr.getvalue())

    def test_single_item_success_returns_zero(self):
        item = QueueItem("one", "https://youtu.be/one", "queued", "now")
        stdout = io.StringIO()
        with tempfile.TemporaryDirectory() as directory, patch(
            "video_notes.cli.Workspace.load", return_value=[item]
        ), patch(
            "video_notes.cli.process_item", return_value=Path("notes/one.md")
        ), redirect_stdout(stdout):
            result = main(["--workspace", directory, "process", "--id", "one"])

        self.assertEqual(result, 0)
        self.assertIn("Processed 1; failed 0", stdout.getvalue())

    def test_download_deduplicates_shared_urls(self):
        items = [
            QueueItem("first", "https://vimeo.com/123", "processed", "now", "First"),
            QueueItem("second", "https://vimeo.com/123", "processed", "now", "Second"),
        ]
        stdout = io.StringIO()
        with tempfile.TemporaryDirectory() as directory, patch(
            "video_notes.cli.Workspace.load", return_value=items
        ), patch(
            "video_notes.cli.download_video", return_value=Path(".video-notes/videos/first.mp4")
        ) as download, redirect_stdout(stdout):
            result = main(["--workspace", directory, "download"])

        self.assertEqual(result, 0)
        self.assertEqual(download.call_count, 1)
        self.assertIn("Reused [second] from [first]", stdout.getvalue())
        self.assertIn("Downloaded 1; reused 1; failed 0", stdout.getvalue())

    def test_download_accepts_repeated_ids(self):
        items = [
            QueueItem("first", "https://vimeo.com/123", "processed", "now", "First"),
            QueueItem("second", "https://vimeo.com/456", "processed", "now", "Second"),
            QueueItem("third", "https://vimeo.com/789", "processed", "now", "Third"),
        ]
        with tempfile.TemporaryDirectory() as directory, patch(
            "video_notes.cli.Workspace.load", return_value=items
        ), patch(
            "video_notes.cli.download_video", return_value=Path(".video-notes/videos/video.mp4")
        ) as download, redirect_stdout(io.StringIO()):
            result = main([
                "--workspace", directory, "download",
                "--id", "first", "--id", "third",
            ])

        self.assertEqual(result, 0)
        self.assertEqual([call.args[0].id for call in download.call_args_list], ["first", "third"])


if __name__ == "__main__":
    unittest.main()
