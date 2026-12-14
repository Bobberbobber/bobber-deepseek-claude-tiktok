"""Tester för video_review.py. Googles API simuleras.

Kör: python -m unittest discover -s tests
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import video_review as vr  # noqa: E402


def resp(status=200, body=None, headers=None):
    r = mock.Mock(status_code=status, headers=headers or {}, text="")
    r.json.return_value = body or {}
    return r


class TestReview(unittest.TestCase):
    def setUp(self):
        self.mp4 = os.path.join(tempfile.mkdtemp(), "pilot.mp4")
        with open(self.mp4, "wb") as f:
            f.write(b"x" * 500)

    def run_review(self, gen_responses, **kw):
        posts = [resp(200, headers={"X-Goog-Upload-URL": "https://up/u"}),
                 resp(200, {"file": {"name": "files/abc", "uri": "https://g/files/abc", "mimeType": "video/mp4"}})]
        posts += gen_responses
        with mock.patch.object(vr.requests, "post", side_effect=posts) as post, \
             mock.patch.object(vr.requests, "get") as get, \
             mock.patch.object(vr.requests, "delete") as delete:
            get.side_effect = kw.pop("get_side", [resp(200, {"state": "ACTIVE", "uri": "https://g/files/abc"})])
            out = vr.review(self.mp4, key="K", **kw)
        return out, post, get, delete

    def test_full_flow(self):
        ok = resp(200, {"candidates": [{"content": {"parts": [{"text": "Bra röster. "}, {"text": "Svag start."}]}}]})
        out, post, _, delete = self.run_review([ok], model="gemini-x")
        self.assertEqual(out, "Bra röster. Svag start.")
        start = post.call_args_list[0]
        self.assertEqual(start.kwargs["headers"]["x-goog-api-key"], "K")
        self.assertEqual(start.kwargs["headers"]["X-Goog-Upload-Header-Content-Length"], "500")
        gen = post.call_args_list[2]
        self.assertTrue(gen.args[0].endswith("/models/gemini-x:generateContent"))
        part = gen.kwargs["json"]["contents"][0]["parts"][0]["file_data"]
        self.assertEqual(part, {"mime_type": "video/mp4", "file_uri": "https://g/files/abc"})
        delete.assert_called_once()  # videon raderas hos Google

    def test_waits_for_processing(self):
        ok = resp(200, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})
        get_side = [resp(200, {"state": "PROCESSING"}), resp(200, {"state": "ACTIVE", "uri": "https://g/f"})]
        with mock.patch.object(vr.time, "sleep"):
            out, *_ = self.run_review([ok], get_side=get_side)
        self.assertEqual(out, "ok")

    def test_falls_back_when_model_is_gone(self):
        gone = resp(404, {"error": {"message": "not found"}})
        ok = resp(200, {"candidates": [{"content": {"parts": [{"text": "med ny modell"}]}}]})
        models = resp(200, {"models": [
            {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3-flash-lite", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3-pro", "supportedGenerationMethods": ["generateContent"]}]})
        get_side = [resp(200, {"state": "ACTIVE", "uri": "https://g/f"}), models]
        out, post, *_ = self.run_review([gone, ok], get_side=get_side)
        self.assertEqual(out, "med ny modell")
        self.assertIn("/models/gemini-3-flash:generateContent", post.call_args_list[3].args[0])

    def test_falls_back_when_model_needs_another_api(self):
        old = resp(400, {"error": {"message": "This model only supports Interactions API."}})
        old.text = "This model only supports Interactions API."
        ok = resp(200, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})
        models = resp(200, {"models": [{"name": "models/gemini-flash-latest",
                                        "supportedGenerationMethods": ["generateContent"]}]})
        out, post, *_ = self.run_review([old, ok], get_side=[resp(200, {"state": "ACTIVE", "uri": "u"}), models])
        self.assertEqual(out, "ok")
        self.assertIn("/models/gemini-flash-latest:generateContent", post.call_args_list[3].args[0])

    def test_errors(self):
        with self.assertRaisesRegex(vr.GeminiError, "Ingen nyckel"):
            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
                vr.review(self.mp4)
        with self.assertRaisesRegex(vr.GeminiError, "Hittar inte"):
            vr.review("/finns/inte.mp4", key="K")
        bad = resp(400, {"error": {"message": "API key not valid"}})
        with mock.patch.object(vr.requests, "post", return_value=bad):
            with self.assertRaisesRegex(vr.GeminiError, "API key not valid"):
                vr.review(self.mp4, key="K")
        blocked = resp(200, {"promptFeedback": {"blockReason": "SAFETY"}})
        with self.assertRaisesRegex(vr.GeminiError, "SAFETY"):
            self.run_review([blocked])


if __name__ == "__main__":
    unittest.main()
