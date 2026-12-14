"""Koppling till TikToks Display API: inloggning, kontostatistik och videostatistik.

Kräver en app på developers.tiktok.com med Login Kit och scopes
user.info.basic, user.info.stats och video.list.
"""
import json
import os
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlparse

import requests

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
USER_URL = "https://open.tiktokapis.com/v2/user/info/"
VIDEO_URL = "https://open.tiktokapis.com/v2/video/list/"

SCOPES = "user.info.basic,user.info.stats,video.list"
USER_FIELDS = "open_id,display_name,follower_count,following_count,likes_count,video_count"
VIDEO_FIELDS = ("id,title,video_description,create_time,duration,share_url,"
                "view_count,like_count,comment_count,share_count")

# Inloggningen sparas lokalt så att du slipper logga in varje gång appen startas.
# Filerna står i .gitignore och hamnar aldrig på GitHub.
TOKEN_FILE = os.getenv("TIKTOK_TOKEN_FILE", ".tiktok_token.json")
STATE_FILE = os.getenv("TIKTOK_STATE_FILE", ".tiktok_state")


class TikTokError(Exception):
    pass


def config():
    """(client_key, client_secret, redirect_uri) från miljövariabler, eller None."""
    key = os.getenv("TIKTOK_CLIENT_KEY")
    secret = os.getenv("TIKTOK_CLIENT_SECRET")
    redirect = os.getenv("TIKTOK_REDIRECT_URI")
    if key and secret and redirect:
        return key, secret, redirect
    return None


# ---------- Inloggning ----------

def _pending_state():
    """Återanvänd väntande state så att länken inte ändras vid varje omritning av sidan."""
    try:
        with open(STATE_FILE) as f:
            state = f.read().strip()
        if state:
            return state
    except OSError:
        pass
    state = secrets.token_urlsafe(16)
    with open(STATE_FILE, "w") as f:
        f.write(state)
    return state


def login_url(client_key, redirect_uri):
    state = _pending_state()
    params = {
        "client_key": client_key,
        "scope": SCOPES,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def check_state(state):
    """True om state stämmer med den vi skapade (skydd mot falska inloggningar)."""
    try:
        with open(STATE_FILE) as f:
            ok = secrets.compare_digest(f.read().strip(), state or "")
    except OSError:
        return False
    if ok:
        os.remove(STATE_FILE)
    return ok


def code_from_pasted(text):
    """Plocka ut (code, state) ur en inklistrad URL, eller ta texten som en ren kod."""
    text = (text or "").strip()
    if "code=" in text:
        q = parse_qs(urlparse(text).query) or parse_qs(text.split("?", 1)[-1])
        return q.get("code", [""])[0], q.get("state", [None])[0]
    return text, None


def _token_request(data):
    r = requests.post(TOKEN_URL, data=data, timeout=20,
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    body = r.json()
    if "access_token" not in body:
        raise TikTokError(body.get("error_description") or body.get("error") or f"HTTP {r.status_code}")
    body["expires_at"] = time.time() + int(body.get("expires_in", 0))
    body["refresh_expires_at"] = time.time() + int(body.get("refresh_expires_in", 0))
    save_token(body)
    return body


def exchange_code(client_key, client_secret, redirect_uri, code):
    return _token_request({
        "client_key": client_key,
        "client_secret": client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    })


def refresh(client_key, client_secret, token):
    return _token_request({
        "client_key": client_key,
        "client_secret": client_secret,
        "grant_type": "refresh_token",
        "refresh_token": token["refresh_token"],
    })


def save_token(token):
    with open(TOKEN_FILE, "w") as f:
        json.dump(token, f)
    try:
        os.chmod(TOKEN_FILE, 0o600)
    except OSError:
        pass


def load_token():
    try:
        with open(TOKEN_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def logout():
    for path in (TOKEN_FILE, STATE_FILE):
        try:
            os.remove(path)
        except OSError:
            pass


def valid_token(client_key, client_secret):
    """En giltig token, förnyad vid behov. None om du behöver logga in igen."""
    token = load_token()
    if not token:
        return None
    if time.time() < token.get("expires_at", 0) - 60:
        return token
    if time.time() < token.get("refresh_expires_at", 0):
        return refresh(client_key, client_secret, token)
    logout()
    return None


# ---------- Statistik ----------

def _check(r):
    try:
        body = r.json()
    except ValueError:
        raise TikTokError(f"HTTP {r.status_code}")
    err = body.get("error") or {}
    if err.get("code") not in (None, "", "ok"):
        raise TikTokError(f"{err.get('code')}: {err.get('message')}")
    if r.status_code >= 400:
        raise TikTokError(f"HTTP {r.status_code}")
    return body.get("data") or {}


def get_user(access_token):
    r = requests.get(USER_URL, params={"fields": USER_FIELDS}, timeout=20,
                     headers={"Authorization": f"Bearer {access_token}"})
    return _check(r).get("user", {})


def get_videos(access_token, limit=20):
    """De senaste videorna (max 20, TikToks gräns per anrop)."""
    r = requests.post(VIDEO_URL, params={"fields": VIDEO_FIELDS}, timeout=20,
                      json={"max_count": min(limit, 20)},
                      headers={"Authorization": f"Bearer {access_token}",
                               "Content-Type": "application/json"})
    return _check(r).get("videos", [])


def engagement(v):
    """(likes + kommentarer + delningar) / visningar, i procent."""
    views = v.get("view_count") or 0
    if not views:
        return 0.0
    return 100 * ((v.get("like_count") or 0) + (v.get("comment_count") or 0)
                  + (v.get("share_count") or 0)) / views


def video_title(v):
    t = (v.get("title") or v.get("video_description") or "").strip().replace("\n", " ")
    return (t[:80] + "…") if len(t) > 80 else (t or "(utan text)")


def summary_for_agents(user, videos, max_videos=10):
    """Kort textsammanfattning som agenterna får läsa."""
    lines = [
        f"Konto: {user.get('display_name', '?')} · {user.get('follower_count', 0)} följare · "
        f"{user.get('likes_count', 0)} likes totalt · {user.get('video_count', 0)} videor",
    ]
    if not videos:
        lines.append("Inga videor ännu.")
        return "\n".join(lines)

    vids = videos[:max_videos]
    avg_views = sum(v.get("view_count") or 0 for v in vids) / len(vids)
    lines.append(f"Senaste {len(vids)} videorna (snitt {avg_views:.0f} visningar):")
    for v in vids:
        date = time.strftime("%Y-%m-%d", time.localtime(v.get("create_time") or 0))
        lines.append(
            f"- {date} \"{video_title(v)}\": {v.get('view_count', 0)} visningar, "
            f"{v.get('like_count', 0)} likes, {v.get('comment_count', 0)} kommentarer, "
            f"{v.get('share_count', 0)} delningar, engagemang {engagement(v):.1f}%"
        )
    best = max(vids, key=lambda v: v.get("view_count") or 0)
    lines.append(f"Bäst (visningar): \"{video_title(best)}\".")
    return "\n".join(lines)
