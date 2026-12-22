from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("vyrox_publish_social_safety", ROOT / "scripts" / "publish_social.py")
assert SPEC and SPEC.loader
publisher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publisher)


class PublicationSafetyTests(unittest.TestCase):
    def test_corrupt_state_fails_closed_and_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "publication-state.json"
            original = "{ not valid json"
            path.write_text(original, encoding="utf-8")
            with self.assertRaises(publisher.PublishError):
                publisher.read_state(path)
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_wrong_state_shape_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "publication-state.json"
            path.write_text('{"platforms": []}', encoding="utf-8")
            with self.assertRaises(publisher.PublishError):
                publisher.read_state(path)

    def test_invalid_platform_record_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "publication-state.json"
            path.write_text('{"platforms": {"youtube": "scheduled"}}', encoding="utf-8")
            with self.assertRaises(publisher.PublishError):
                publisher.read_state(path)

    def test_youtube_only_check_does_not_require_facebook_token_or_page_id(self) -> None:
        with patch.object(publisher, "YOUTUBE_CLIENT", Mock(is_file=Mock(return_value=True))), patch.object(
            publisher, "YOUTUBE_TOKEN", Mock(is_file=Mock(return_value=True))
        ), patch.object(publisher, "facebook_token", side_effect=AssertionError("Facebook must not be checked")):
            publisher.check_credentials("not-a-facebook-page", ["youtube"])

    def test_facebook_check_still_requires_a_valid_page_id_and_token(self) -> None:
        with patch.object(publisher, "facebook_token", return_value="fake-token"):
            with self.assertRaises(publisher.PublishError):
                publisher.check_credentials("not-a-page", ["facebook"])


if __name__ == "__main__":
    unittest.main()
