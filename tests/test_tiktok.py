"""Tester för tiktok.py och TikTok-panelen i appen. TikToks API simuleras, inget riktigt konto behövs.

Kör: python -m unittest discover -s tests
"""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import tiktok  # noqa: E402

USER = {"display_name": "bobber", "follower_count": 1234, "following_count": 5,
        "likes_count": 9876, "video_count": 3}
VIDEOS = [
    {"id": "1", "title": "AI-verktyg för plugget", "create_time": 1765000000, "view_count": 12000,
     "like_count": 900, "comment_count": 40, "share_count": 60},
    {"id": "2", "video_description": "POV: tenta imorgon", "create_time": 1764000000,
     "view_count": 800, "like_count": 20, "comment_count": 1, "share_count": 0},
    {"id": "3", "title": "", "create_time": 1763000000, "view_count": 0,
     "like_count": 0, "comment_count": 0, "share_count": 0},
]


def fake_response(status, body):
    r = mock.Mock(status_code=status)
    r.json.return_value = body
    return r


class TempFiles(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        p = mock.patch.multiple(tiktok, TOKEN_FILE=os.path.join(self.dir, "t.json"),
                                STATE_FILE=os.path.join(self.dir, "s"))
        p.start()
        self.addCleanup(p.stop)


class TestLogin(TempFiles):
    def test_login_url_and_state(self):
        url = tiktok.login_url("KEY", "https://example.com/cb")
        q = parse_qs(urlparse(url).query)
        self.assertEqual(q["client_key"], ["KEY"])
        self.assertEqual(q["scope"], [tiktok.SCOPES])
        self.assertEqual(q["redirect_uri"], ["https://example.com/cb"])
        # Samma state vid omritning, så att en klickad länk inte blir ogiltig.
        self.assertEqual(url, tiktok.login_url("KEY", "https://example.com/cb"))
        self.assertFalse(tiktok.check_state("fel"))
        self.assertTrue(tiktok.check_state(q["state"][0]))
        self.assertFalse(tiktok.check_state(q["state"][0]))  # bara en gång

    def test_code_from_pasted(self):
        self.assertEqual(tiktok.code_from_pasted("https://x.se/cb?code=abc%2A1&state=s1&scopes=a"),
                         ("abc*1", "s1"))
        self.assertEqual(tiktok.code_from_pasted("  rawcode "), ("rawcode", None))

    def test_exchange_saves_token(self):
        body = {"access_token": "AT", "refresh_token": "RT", "expires_in": 86400,
                "refresh_expires_in": 31536000, "open_id": "o"}
        with mock.patch.object(tiktok.requests, "post", return_value=fake_response(200, body)) as post:
            tiktok.exchange_code("K", "S", "https://x/cb", "CODE")
        sent = post.call_args.kwargs["data"]
        self.assertEqual(sent["grant_type"], "authorization_code")
        self.assertEqual(sent["code"], "CODE")
        self.assertEqual(tiktok.load_token()["access_token"], "AT")

    def test_exchange_error(self):
        body = {"error": "invalid_grant", "error_description": "Authorization code is expired."}
        with mock.patch.object(tiktok.requests, "post", return_value=fake_response(400, body)):
            with self.assertRaisesRegex(tiktok.TikTokError, "expired"):
                tiktok.exchange_code("K", "S", "https://x/cb", "OLD")
        self.assertIsNone(tiktok.load_token())

    def test_valid_token_refreshes_and_expires(self):
        now = time.time()
        tiktok.save_token({"access_token": "OLD", "refresh_token": "RT",
                           "expires_at": now - 10, "refresh_expires_at": now + 1000})
        new = {"access_token": "NEW", "refresh_token": "RT2", "expires_in": 86400,
               "refresh_expires_in": 31536000}
        with mock.patch.object(tiktok.requests, "post", return_value=fake_response(200, new)) as post:
            self.assertEqual(tiktok.valid_token("K", "S")["access_token"], "NEW")
        self.assertEqual(post.call_args.kwargs["data"]["grant_type"], "refresh_token")
        # Fräsch token: inget nytt anrop.
        with mock.patch.object(tiktok.requests, "post") as post:
            tiktok.valid_token("K", "S")
            post.assert_not_called()
        # Allt utgånget: utloggad.
        tiktok.save_token({"access_token": "X", "expires_at": now - 10, "refresh_expires_at": now - 5})
        self.assertIsNone(tiktok.valid_token("K", "S"))
        self.assertIsNone(tiktok.load_token())


class TestStats(unittest.TestCase):
    def test_get_user_and_videos(self):
        ok = {"error": {"code": "ok", "message": ""}}
        with mock.patch.object(tiktok.requests, "get",
                               return_value=fake_response(200, {"data": {"user": USER}, **ok})) as get:
            self.assertEqual(tiktok.get_user("AT"), USER)
        self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer AT")
        with mock.patch.object(tiktok.requests, "post",
                               return_value=fake_response(200, {"data": {"videos": VIDEOS}, **ok})) as post:
            self.assertEqual(tiktok.get_videos("AT", limit=50), VIDEOS)
        self.assertEqual(post.call_args.kwargs["json"], {"max_count": 20})

    def test_api_error(self):
        body = {"error": {"code": "access_token_invalid", "message": "The access token is invalid."}}
        with mock.patch.object(tiktok.requests, "get", return_value=fake_response(401, body)):
            with self.assertRaisesRegex(tiktok.TikTokError, "access_token_invalid"):
                tiktok.get_user("BAD")

    def test_summary(self):
        s = tiktok.summary_for_agents(USER, VIDEOS)
        self.assertIn("1234 följare", s)
        self.assertIn('"AI-verktyg för plugget": 12000 visningar', s)
        self.assertIn("engagemang 8.3%", s)   # (900+40+60)/12000
        self.assertIn('"(utan text)"', s)      # tom titel, 0 visningar kraschar inte
        self.assertIn('Bäst (visningar): "AI-verktyg för plugget"', s)
        self.assertIn("Inga videor", tiktok.summary_for_agents(USER, []))


class TestAppPanel(TempFiles):
    """Kör hela Streamlit-appen headless. DeepSeek anropas inte (ingen chatt skickas)."""

    def run_app(self, env, query=None, chat=None):
        from streamlit.testing.v1 import AppTest
        with mock.patch.dict(os.environ, env, clear=False):
            at = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=30)
            for k, v in (query or {}).items():
                at.query_params[k] = v
            at.run()
            if chat:
                at.chat_input[0].set_value(chat).run()
        return at

    def test_not_configured(self):
        env = {k: "" for k in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REDIRECT_URI")}
        at = self.run_app(env)
        self.assertFalse(at.exception)
        self.assertIn("Inte kopplat ännu", " ".join(m.value for m in at.markdown))

    CFG = {"TIKTOK_CLIENT_KEY": "K", "TIKTOK_CLIENT_SECRET": "S",
           "TIKTOK_REDIRECT_URI": "https://example.com/cb"}

    def test_redirect_logs_in_and_shows_stats(self):
        state = tiktok._pending_state()
        token = {"access_token": "AT", "refresh_token": "RT", "expires_in": 86400,
                 "refresh_expires_in": 31536000}
        with mock.patch.object(tiktok.requests, "post", return_value=fake_response(200, token)), \
             mock.patch.object(tiktok, "get_user", return_value=USER), \
             mock.patch.object(tiktok, "get_videos", return_value=VIDEOS):
            at = self.run_app(self.CFG, {"code": "CODE", "state": state})
        self.assertFalse(at.exception)
        self.assertFalse(at.error)
        self.assertEqual([m.value for m in at.metric if m.label == "Följare"], ["1 234"])
        self.assertEqual(len(at.dataframe[0].value), 3)
        self.assertTrue(at.toggle[0].value)

    def test_redirect_with_wrong_state_is_rejected(self):
        tiktok._pending_state()
        with mock.patch.object(tiktok.requests, "post") as post:
            at = self.run_app(self.CFG, {"code": "CODE", "state": "attacker"})
            post.assert_not_called()
        self.assertIn("kunde inte verifieras", at.error[0].value)

    def test_stats_reach_the_agents(self):
        tiktok.save_token({"access_token": "AT", "refresh_token": "RT",
                           "expires_at": time.time() + 3600, "refresh_expires_at": time.time() + 9999})
        sent = []

        def fake_create(**kw):
            sent.append(kw)
            return mock.Mock(content=[mock.Mock(type="text", text="ok")])

        with mock.patch.object(tiktok, "get_user", return_value=USER), \
             mock.patch.object(tiktok, "get_videos", return_value=VIDEOS), \
             mock.patch("anthropic.resources.messages.Messages.create",
                        side_effect=lambda *a, **kw: fake_create(**kw)):
            at = self.run_app(self.CFG, chat="Ny video?")
        self.assertFalse(at.exception)
        trend, deep, boll = (m["messages"][-1]["content"] for m in sent)
        self.assertNotIn("TikTok-statistik", trend)  # Trendspanaren behöver den inte
        self.assertIn("12000 visningar", deep)
        self.assertIn("12000 visningar", boll)


if __name__ == "__main__":
    unittest.main()
