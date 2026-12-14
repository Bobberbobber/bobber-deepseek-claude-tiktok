"""Tester för videofabriken. DeepSeek och TikTok simuleras, ffmpeg körs på riktigt.

Kör: python -m unittest discover -s tests
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import imageio_ffmpeg  # noqa: E402

import factory  # noqa: E402
import tiktok  # noqa: E402

GOOD = {"caption": "Pluggar du fel?", "hashtags": ["#plugg", "student"],
        "scenes": [{"text": "Pluggar du fel?", "seconds": 2.5}, {"text": "Testa detta i stället", "seconds": 3},
                   {"text": "Be AI:n förhöra dig", "seconds": 3}, {"text": "Vad testar du?", "seconds": 2}]}


def resp(status, body):
    r = mock.Mock(status_code=status)
    r.json.return_value = body
    return r


class TestPlan(unittest.TestCase):
    def test_parse_fenced_json_and_clean(self):
        text = "Här kommer den:\n```json\n" + json.dumps(GOOD) + "\n```\nKlart!"
        plan = factory.parse_plan(text)
        self.assertEqual(plan["hashtags"], ["#plugg", "#student"])
        self.assertEqual(len(plan["scenes"]), 4)
        self.assertEqual(factory.post_text(plan), "Pluggar du fel? #plugg #student")

    def test_clamps_and_limits(self):
        wild = {"caption": "x" * 400, "scenes": [{"text": f"scen {i}", "seconds": 99 if i == 0 else "?"}
                                                 for i in range(30)]}
        plan = factory.parse_plan(json.dumps(wild))
        self.assertEqual(len(plan["scenes"]), 12)
        self.assertEqual(plan["scenes"][0]["seconds"], 6.0)
        self.assertEqual(plan["scenes"][1]["seconds"], 2.5)
        self.assertLessEqual(len(plan["caption"]), 150)

    def test_rejects_bad_plans(self):
        for bad in ("ingen json här", '{"scenes": [{"text": "bara en"}]}', "{trasig"):
            with self.assertRaises(factory.PlanError):
                factory.parse_plan(bad)


class TestRender(unittest.TestCase):
    def test_renders_valid_vertical_mp4(self):
        out = os.path.join(tempfile.mkdtemp(), "v.mp4")
        total = factory.render_video(factory.parse_plan(json.dumps(GOOD)), out, seed=1)
        self.assertEqual(total, 10.5)
        info = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", out],
                              capture_output=True, text=True).stderr
        self.assertIn("1080x1920", info)
        self.assertIn("h264", info)
        self.assertIn("Audio: aac", info)
        m = re.search(r"Duration: 00:00:(\d+\.\d+)", info)
        self.assertAlmostEqual(float(m.group(1)), 10.5, delta=0.3)


class TestPosting(unittest.TestCase):
    def setUp(self):
        self.mp4 = os.path.join(tempfile.mkdtemp(), "v.mp4")
        with open(self.mp4, "wb") as f:
            f.write(b"x" * 1000)

    def test_post_video_flow(self):
        ok = {"error": {"code": "ok"}, "data": {"publish_id": "P1", "upload_url": "https://up.example/u"}}
        with mock.patch.object(tiktok.requests, "post", return_value=resp(200, ok)) as post, \
             mock.patch.object(tiktok.requests, "put", return_value=mock.Mock(status_code=201)) as put:
            pid = tiktok.post_video("AT", self.mp4, "hej #test")
        self.assertEqual(pid, "P1")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["post_info"]["privacy_level"], "SELF_ONLY")  # privat som standard
        self.assertEqual(body["post_info"]["title"], "hej #test")
        self.assertEqual(body["source_info"], {"source": "FILE_UPLOAD", "video_size": 1000,
                                               "chunk_size": 1000, "total_chunk_count": 1})
        self.assertEqual(put.call_args.args[0], "https://up.example/u")
        self.assertEqual(put.call_args.kwargs["headers"]["Content-Range"], "bytes 0-999/1000")
        self.assertEqual(len(put.call_args.kwargs["data"]), 1000)

    def test_post_errors(self):
        bad = {"error": {"code": "unaudited_client_can_only_post_to_private_accounts", "message": "nej"}}
        with mock.patch.object(tiktok.requests, "post", return_value=resp(403, bad)):
            with self.assertRaisesRegex(tiktok.TikTokError, "unaudited"):
                tiktok.post_video("AT", self.mp4, "x", privacy="PUBLIC_TO_EVERYONE")
        ok = {"error": {"code": "ok"}, "data": {"publish_id": "P", "upload_url": "https://u"}}
        with mock.patch.object(tiktok.requests, "post", return_value=resp(200, ok)), \
             mock.patch.object(tiktok.requests, "put", return_value=mock.Mock(status_code=500)):
            with self.assertRaisesRegex(tiktok.TikTokError, "Uppladdningen"):
                tiktok.post_video("AT", self.mp4, "x")

    def test_wait_published(self):
        seq = iter(["PROCESSING_UPLOAD", "PUBLISH_COMPLETE"])
        with mock.patch.object(tiktok, "publish_status", side_effect=lambda *_: (next(seq), None)), \
             mock.patch.object(tiktok.time, "sleep"):
            self.assertEqual(tiktok.wait_published("AT", "P"), ("PUBLISH_COMPLETE", None))


class TestRunOnce(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        p = mock.patch.multiple(factory, VIDEO_DIR=os.path.join(d, "videos"), LOG_FILE=os.path.join(d, "log.json"))
        p.start()
        self.addCleanup(p.stop)
        replies = iter(["trend", "idé", "kritik", json.dumps(GOOD)])
        c = mock.patch.object(factory, "call", side_effect=lambda *a, **k: next(replies))
        c.start()
        self.addCleanup(c.stop)
        t = mock.patch.object(tiktok, "config", return_value=None)
        t.start()
        self.addCleanup(t.stop)

    def test_dry_run_renders_and_logs(self):
        r = factory.run_once("test", post=False, log=lambda m: None)
        self.assertEqual(r["status"], "rendered")
        self.assertTrue(os.path.getsize(r["path"]) > 1000)
        self.assertEqual(factory.load_log()[0]["caption"], "Pluggar du fel? #plugg #student")

    def test_not_logged_in_is_not_posted(self):
        r = factory.run_once("test", post=True, log=lambda m: None)
        self.assertEqual(r["status"], "not_posted")
        self.assertIn("inte inloggad", r["message"].lower())

    def test_posts_and_counts_daily_cap(self):
        cfg = mock.patch.object(tiktok, "config", return_value=("K", "S", "https://x"))
        tok = mock.patch.object(tiktok, "valid_token", return_value={"access_token": "AT", "scope": "video.publish"})
        usr = mock.patch.multiple(tiktok, get_user=mock.Mock(return_value={}), get_videos=mock.Mock(return_value=[]),
                                  post_video=mock.Mock(return_value="P9"),
                                  wait_published=mock.Mock(return_value=("PUBLISH_COMPLETE", None)))
        with cfg, tok, usr:
            r = factory.run_once("test", post=True, daily_cap=1, log=lambda m: None)
            self.assertEqual(r["status"], "posted")
            self.assertEqual(factory.posted_today(), 1)
            again = factory.run_once("test", post=True, daily_cap=1, log=lambda m: None)
        self.assertEqual(again["status"], "cap")  # stoppar innan några tokens eller videor används

    def test_missing_publish_scope(self):
        with mock.patch.object(tiktok, "config", return_value=("K", "S", "https://x")), \
             mock.patch.object(tiktok, "valid_token", return_value={"access_token": "AT", "scope": "user.info.basic"}), \
             mock.patch.multiple(tiktok, get_user=mock.Mock(return_value={}), get_videos=mock.Mock(return_value=[])):
            r = factory.run_once("test", post=True, log=lambda m: None)
        self.assertEqual(r["status"], "not_posted")
        self.assertIn("video.publish", r["message"])


if __name__ == "__main__":
    unittest.main()
