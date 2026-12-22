from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PUBLISHER = ROOT / "scripts" / "publish_social.py"
SPEC = importlib.util.spec_from_file_location("vyrox_publish_social_youtube_tests", PUBLISHER)
assert SPEC and SPEC.loader
publisher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publisher)


class YouTubeOnlyPublishingTests(unittest.TestCase):
    def test_youtube_credential_check_does_not_read_facebook_token(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            client = Path(directory) / "client.json"
            token = Path(directory) / "token.json"
            client.write_text("{}", encoding="utf-8")
            token.write_text("{}", encoding="utf-8")
            with patch.object(publisher, "YOUTUBE_CLIENT", client), patch.object(
                publisher, "YOUTUBE_TOKEN", token
            ), patch.object(
                publisher, "facebook_token",
                side_effect=AssertionError("YouTube-only check must not inspect Facebook"),
            ):
                publisher.check_credentials("unused-page-id", "youtube")

    def test_corrupt_publication_state_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "publication-state.json"
            state.write_text("{broken", encoding="utf-8")
            with self.assertRaises(publisher.PublishError):
                publisher.read_state(state)

    def _prepare_publish_case(self, directory: str, state_data: dict) -> tuple[Path, Path, Path]:
        root = Path(directory)
        package = root / "metricool-publish-package.json"
        video = root / "video.mp4"
        video.write_bytes(b"test-only-not-a-real-video")
        package.write_text(json.dumps({"localVideoPath": str(video)}), encoding="utf-8")
        publisher.state_path(package).write_text(json.dumps(state_data), encoding="utf-8")
        return package, video, publisher.state_path(package)

    def test_ambiguous_previous_attempt_is_not_uploaded_again(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            package, _, _ = self._prepare_publish_case(
                directory,
                {"schemaVersion": 1, "platforms": {
                    "youtube": {"uploadAttemptStarted": True, "scheduled": False}
                }},
            )
            argv = [
                "publish_social.py", "publish", "--package", str(package),
                "--platforms", "youtube",
                "--publish-at", "2027-01-01T10:00:00+02:00",
            ]
            with patch.object(sys, "argv", argv), patch.object(
                publisher, "parse_publish_at",
                return_value=datetime.now(timezone.utc) + timedelta(hours=1),
            ), patch.object(
                publisher, "load_package",
                return_value={"localVideoPath": str(package.parent / "video.mp4")},
            ), patch.object(
                publisher, "publish_youtube",
                side_effect=AssertionError("Duplicate upload must be blocked"),
            ) as upload, patch.object(
                publisher, "reconcile_youtube_upload",
                side_effect=AssertionError("No video ID is available"),
            ):
                result = publisher.main()
            self.assertEqual(result, 2)
            upload.assert_not_called()

    def test_saved_video_id_is_reconciled_without_new_upload(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            package, _, state_file = self._prepare_publish_case(
                directory,
                {"schemaVersion": 1, "platforms": {
                    "youtube": {
                        "uploadAttemptStarted": True,
                        "uploaded": True,
                        "uploadId": "existing-video-id",
                        "scheduled": False,
                    }
                }},
            )
            argv = [
                "publish_social.py", "publish", "--package", str(package),
                "--platforms", "youtube",
                "--publish-at", "2027-01-01T10:00:00+02:00",
            ]
            with patch.object(sys, "argv", argv), patch.object(
                publisher, "parse_publish_at",
                return_value=datetime.now(timezone.utc) + timedelta(hours=1),
            ), patch.object(
                publisher, "load_package",
                return_value={"localVideoPath": str(package.parent / "video.mp4")},
            ), patch.object(
                publisher, "reconcile_youtube_upload",
                return_value="https://www.youtube.com/shorts/existing-video-id",
            ) as reconcile, patch.object(
                publisher, "publish_youtube",
                side_effect=AssertionError("Saved video ID must be reconciled, not uploaded"),
            ) as upload:
                result = publisher.main()
            self.assertEqual(result, 0)
            reconcile.assert_called_once()
            upload.assert_not_called()
            saved = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "scheduled")
            self.assertTrue(saved["platforms"]["youtube"]["scheduled"])
            self.assertEqual(saved["requestedPlatforms"], ["youtube"])


if __name__ == "__main__":
    unittest.main()
