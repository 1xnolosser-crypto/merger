from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
PUBLISHER = ROOT / "scripts" / "publish_social.py"
SPEC = importlib.util.spec_from_file_location("vyrox_publish_social", PUBLISHER)
assert SPEC and SPEC.loader
publisher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publisher)


class FacebookReadOnlyValidationTests(unittest.TestCase):
    def test_valid_page_token_uses_read_only_get_and_never_posts(self) -> None:
        response = SimpleNamespace(
            ok=True,
            status_code=200,
            json=lambda: {"id": "1574613545729181", "name": "VYROX"},
        )
        requests = SimpleNamespace(
            get=Mock(return_value=response),
            post=Mock(side_effect=AssertionError("Validation must never POST")),
        )
        keyring = SimpleNamespace(
            get_password=Mock(return_value="test-page-token")
        )
        with patch.dict(sys.modules, {"requests": requests}), patch.object(
            publisher, "load_keyring", return_value=keyring
        ):
            publisher.validate_facebook_token("1574613545729181")

        requests.get.assert_called_once()
        requests.post.assert_not_called()
        self.assertIn("/1574613545729181", requests.get.call_args.args[0])

    def test_invalid_page_token_fails_without_any_post(self) -> None:
        response = SimpleNamespace(
            ok=False,
            status_code=401,
            json=lambda: {
                "error": {"code": 190, "message": "Invalid OAuth access token"}
            },
        )
        requests = SimpleNamespace(
            get=Mock(return_value=response),
            post=Mock(side_effect=AssertionError("Validation must never POST")),
        )
        keyring = SimpleNamespace(
            get_password=Mock(return_value="test-invalid-token")
        )
        with patch.dict(sys.modules, {"requests": requests}), patch.object(
            publisher, "load_keyring", return_value=keyring
        ):
            with self.assertRaises(publisher.PublishError):
                publisher.validate_facebook_token("1574613545729181")

        requests.get.assert_called_once()
        requests.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
