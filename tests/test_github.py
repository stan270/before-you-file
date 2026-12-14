import io
import os
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from before_you_file.github import GitHub, Missing, NoRedirect, Unavailable
from .fixtures import BASE, Fake, run


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.client = GitHub()
        self.client.opener = MagicMock()
        self.response = self.client.opener.open.return_value.__enter__.return_value
        self.response.status = 200

    def test_get_only_and_no_redirect(self):
        self.response.read.return_value = b'{"items":[]}'
        with patch.dict(os.environ, GITHUB_TOKEN="example-test-value"):
            self.assertEqual(self.client.get("/search/issues", q="a & b"), {"items": []})
        request = self.client.opener.open.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.full_url, "https://api.github.com/search/issues?q=a+%26+b")
        self.assertEqual(request.get_header("Authorization"), "Bearer example-test-value")
        self.assertIsNone(request.data)
        self.assertIsNone(NoRedirect().redirect_request(request))
        self.assertNotIn("example-test-value", str(vars(self.client)))

    def test_failing_http_status_and_no_retries(self):
        for status in (301, 401, 403, 404, 422, 429, 500):
            with self.subTest(status=status):
                self.client.opener.open.reset_mock()
                self.client.opener.open.side_effect = HTTPError("url", status, "secret", {}, io.BytesIO())
                with self.assertRaises(Missing if status == 404 else Unavailable) as ctx:
                    self.client.get(BASE)
                self.assertNotIn("secret", str(ctx.exception))
                if status in (403, 429):
                    self.assertIn("rate limit", str(ctx.exception))
                self.client.opener.open.assert_called_once()

    def test_invalid_or_partial_responses(self):
        for data in (b"not-json", b"[]" + b" " * 4_000_000):
            self.response.read.return_value = data
            with self.assertRaises(Unavailable):
                self.client.get(BASE)
        self.response.status = 206
        self.response.read.return_value = b"[]"
        with self.assertRaises(Unavailable):
            self.client.get(BASE)
        self.client.opener.open.side_effect = URLError("secret")
        with self.assertRaisesRegex(Unavailable, "Network") as ctx:
            self.client.get(BASE)
        self.assertNotIn("secret", str(ctx.exception))

    def test_token_redaction_and_failed_stage_receipt(self):
        token = "example-test-value"
        with patch.dict(os.environ, GITHUB_TOKEN=token):
            for human in (True, False):
                fake = Fake(fail={BASE: Unavailable("Rate limit")})
                code, data = run(client=fake, human=human, flags=["--title", "Palette swatch " + token])
                self.assertEqual(code, 14)
                self.assertEqual(len(fake.calls), 1)
                self.assertNotIn(token, str(data))
                self.assertIn("Rate limit", str(data))
                self.assertIn("search", str(data))
