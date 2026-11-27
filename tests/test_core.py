import json
import tempfile
import unittest
from pathlib import Path

from video_notes.core import (
    QueueItem,
    VideoNotesError,
    Workspace,
    extraction_url,
    render_note,
    timestamp_url,
    validate_url,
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


if __name__ == "__main__":
    unittest.main()
