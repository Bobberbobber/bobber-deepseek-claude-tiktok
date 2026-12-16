"""Videofabriken: agenterna kommer på en idé, en textvideo renderas och postas på TikTok.

Kör utan Streamlit:
    python factory.py --once --dry-run            # gör en video, posta inget
    python factory.py --once                      # gör en video och posta
    python factory.py --loop --every 240          # en video var 4:e timme tills du stoppar (Ctrl+C)

Posta kräver TIKTOK_POST=1 (och att Content Posting API + scope video.publish är tillagt i
TikTok-appen, och att du loggat in på nytt). Så länge TikTok-appen inte är granskad blir alla
postningar privata (SELF_ONLY).
"""
import argparse
import json
import os
import random
import subprocess
import tempfile
import textwrap
import time
from datetime import date, datetime

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

import office
import tiktok
from agents import BOLL_SYSTEM, DEEP_SYSTEM, TREND_SYSTEM, call

W, H, FPS = 1080, 1920, 30
VIDEO_DIR = os.getenv("FACTORY_VIDEO_DIR", "videos")
LOG_FILE = os.getenv("FACTORY_LOG_FILE", ".factory_log.json")
DEFAULT_NICHE = os.getenv("FACTORY_NICHE", "AI, teknik och vardagsliv")
DAILY_CAP = int(os.getenv("FACTORY_DAILY_CAP", "3"))

PLAN_SYSTEM = """Du är videoproducenten i ett TikTok-team. Du får en idé, kritik av idén och kontots
statistik, och gör en färdig textvideo på svenska (text på skärmen, ingen röst).

Svara med BARA JSON, ingen annan text, exakt i det här formatet:
{"caption": "kort bildtext, max 120 tecken, utan hashtags",
 "hashtags": ["#tagg1", "#tagg2", "#tagg3"],
 "scenes": [{"text": "en rad text", "seconds": 2.5}]}

Regler:
- 5 till 9 scener, totalt 10–25 sekunder.
- Scen 1 är hooken: max 8 ord, ska stoppa scrollandet. Sista scenen är poängen eller en fråga till tittaren.
- Max 12 ord per scen, korta meningar, inga emojis.
- Ta hänsyn till kritiken och undvik det som floppat enligt statistiken.
- Skriv inget som inte är sant och inga påhittade siffror eller källor."""


# ---------- Plan ----------

class PlanError(Exception):
    pass


def parse_plan(text):
    """Plocka ut och städa planen ur modellens svar (tål ```json-block och extra text)."""
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        raise PlanError("Inget JSON i svaret")
    try:
        raw = json.loads(text[a:b + 1])
    except ValueError as e:
        raise PlanError(f"Ogiltig JSON: {e}")

    scenes = []
    for sc in (raw.get("scenes") or [])[:12]:
        t = " ".join(str(sc.get("text", "")).split())
        if not t:
            continue
        try:
            sec = float(sc.get("seconds", 2.5))
        except (TypeError, ValueError):
            sec = 2.5
        scenes.append({"text": t[:140], "seconds": min(max(sec, 1.5), 6.0)})
    if len(scenes) < 3:
        raise PlanError("För få scener")

    tags = [("#" + str(t).lstrip("#").replace(" ", "")) for t in (raw.get("hashtags") or [])[:5] if str(t).strip("# ")]
    caption = " ".join(str(raw.get("caption", "")).split())[:150]
    return {"caption": caption, "hashtags": tags, "scenes": scenes}


def post_text(plan):
    return (plan["caption"] + " " + " ".join(plan["hashtags"])).strip()


def make_plan(niche, stats, recent_captions, log=print):
    log("Trendspanaren letar format...")
    office.log_event("Trendspanaren", f"Letar format för: {niche}", "working")
    trend = call(TREND_SYSTEM, f"Användarens meddelande till teamet: Nästa video för ett konto om {niche}. "
                               "Ge trendunderlag (inga hooks eller manus).")
    office.log_event("Trendspanaren", "Trendunderlag klart", "done", trend)
    log("Deepy kommer på en idé...")
    office.log_event("Deepy", "Kommer på en videoidé", "working")
    extra = f"\n\nKontots riktiga TikTok-statistik:\n{stats}" if stats else ""
    old = ("\n\nTidigare videor (upprepa inte):\n- " + "\n- ".join(recent_captions[-10:])) if recent_captions else ""
    deep = call(DEEP_SYSTEM, f"Kontot handlar om {niche}. Föreslå EN konkret idé till en textvideo på 10–25 sekunder "
                             f"(hook, vad som visas, poäng).\n\nTrendspanarens input:\n{trend}{extra}{old}")
    office.log_event("Deepy", "Idé klar", "done", deep)
    log("Bollplank pressar idén...")
    office.log_event("Bollplank", "Granskar Deepys idé", "working")
    boll = call(BOLL_SYSTEM, f"Bedöm detta förslag:\n\n{deep}{extra}")
    office.log_event("Bollplank", "Kritik klar", "done", boll)
    log("Producenten skriver videon...")
    office.log_event("Producenten", "Skriver videons scener", "working")
    prompt = (f"Idé från Deepy:\n{deep}\n\nBollplanks kritik:\n{boll}{extra}{old}\n\n"
              "Gör den färdiga textvideon som JSON.")
    last = None
    for _ in range(2):  # en andra chans om JSON:en blir fel
        reply = call(PLAN_SYSTEM, prompt)
        try:
            plan = parse_plan(reply)
            office.log_event("Producenten", f"Plan klar: {plan['caption']}", "done", reply)
            return plan, {"trend": trend, "deep": deep, "boll": boll}
        except PlanError as e:
            last = e
            prompt += f"\n\nFörra svaret gick inte att läsa ({e}). Svara med BARA giltig JSON."
    raise last


# ---------- Rendering ----------

PALETTES = [((15, 23, 42), (30, 64, 175)), ((24, 24, 27), (126, 34, 206)), ((12, 25, 20), (5, 120, 90)),
            ((30, 16, 20), (190, 40, 70)), ((10, 10, 10), (60, 60, 70))]

FONT_CANDIDATES = [
    "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
]


def load_font(size):
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # äldre Pillow
        return ImageFont.load_default()


def gradient(top, bottom):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3)))
    return img


def draw_scene(text, palette, hook=False):
    img = gradient(*palette)
    d = ImageDraw.Draw(img)
    size = 120 if hook else 92
    margin = 90
    while True:  # krymp texten tills den får plats
        font = load_font(size)
        chars = max(8, int((W - 2 * margin) / (size * 0.56)))
        lines = textwrap.wrap(text, width=chars) or [text]
        heights = [d.textbbox((0, 0), ln, font=font)[3] for ln in lines]
        total = sum(heights) + int(size * 0.35) * (len(lines) - 1)
        widest = max(d.textbbox((0, 0), ln, font=font)[2] for ln in lines)
        if (total < H * 0.6 and widest <= W - 2 * margin) or size <= 40:
            break
        size -= 6
    y = (H - total) // 2
    for ln, h in zip(lines, heights):
        w = d.textbbox((0, 0), ln, font=font)[2]
        x = (W - w) // 2
        d.text((x + 4, y + 4), ln, font=font, fill=(0, 0, 0))   # skugga
        d.text((x, y), ln, font=font, fill=(255, 255, 255))
        y += h + int(size * 0.35)
    return img


def render_video(plan, out_path, seed=None):
    """Rendera planen till en 1080x1920 mp4 (H.264 + tyst ljudspår). Returnerar längd i sekunder."""
    rnd = random.Random(seed)
    palette = rnd.choice(PALETTES)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        lines = []
        names = []
        for i, sc in enumerate(plan["scenes"]):
            p = os.path.join(tmp, f"s{i:02d}.png")
            draw_scene(sc["text"], palette, hook=(i == 0)).save(p)
            names.append(p)
            lines += [f"file '{p.replace(os.sep, '/')}'", f"duration {sc['seconds']}"]
        lines.append(f"file '{names[-1].replace(os.sep, '/')}'")  # concat kräver sista filen igen
        listing = os.path.join(tmp, "list.txt")
        with open(listing, "w") as f:
            f.write("\n".join(lines))
        total = sum(sc["seconds"] for sc in plan["scenes"])
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
               "-f", "concat", "-safe", "0", "-i", listing,
               "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
               "-vf", f"fps={FPS},format=yuv420p", "-t", f"{total}",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
               "-c:a", "aac", "-b:a", "96k", "-shortest", "-movflags", "+faststart", out_path]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg misslyckades: {r.stderr[-500:]}")
    return total


# ---------- Logg och gränser ----------

def load_log():
    try:
        with open(LOG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def save_log(entries):
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=1)


def posted_today(entries=None):
    today = date.today().isoformat()
    return sum(1 for e in (entries if entries is not None else load_log())
               if e.get("posted") and e.get("ts", "").startswith(today))


# ---------- Kör fabriken ----------

def run_once(niche=DEFAULT_NICHE, post=True, privacy=tiktok.PRIVACY_PRIVATE, daily_cap=DAILY_CAP,
             log=print, use_stats=True):
    """En hel runda: idé → video → (posta). Returnerar en dict med resultatet."""
    entries = load_log()
    if post and posted_today(entries) >= daily_cap:
        return {"status": "cap", "message": f"Dagens gräns på {daily_cap} videor är nådd."}

    cfg = tiktok.config()
    token = None
    stats = None
    if cfg:
        try:
            token = tiktok.valid_token(cfg[0], cfg[1])
        except Exception as e:
            log(f"Kunde inte förnya TikTok-inloggningen: {e}")
    if token and use_stats:
        try:
            stats = tiktok.summary_for_agents(tiktok.get_user(token["access_token"]),
                                              tiktok.get_videos(token["access_token"]))
        except Exception as e:
            log(f"Hoppar över statistiken: {e}")

    plan, thinking = make_plan(niche, stats, [e.get("caption", "") for e in entries], log)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(VIDEO_DIR, f"video-{stamp}.mp4")
    log("Renderar videon...")
    office.log_event("Producenten", "Renderar videon", "working")
    seconds = render_video(plan, path, seed=stamp)
    office.log_event("Producenten", f"Video klar ({seconds:.0f} s)", "done", path)

    entry = {"ts": datetime.now().isoformat(timespec="seconds"), "caption": post_text(plan), "file": path,
             "seconds": seconds, "posted": False, "privacy": privacy, "scenes": [s["text"] for s in plan["scenes"]]}
    result = {"status": "rendered", "plan": plan, "path": path, "thinking": thinking, "entry": entry}

    if post:
        if not token:
            result.update(status="not_posted", message="Inte inloggad på TikTok, så videon postades inte.")
        elif "video.publish" not in (token.get("scope") or ""):
            result.update(status="not_posted", message=(
                "Inloggningen saknar posta-behörigheten (video.publish). Lägg till Content Posting API i "
                "TikTok-appen, starta med TIKTOK_POST=1 och logga in på nytt."))
        else:
            log("Postar på TikTok...")
            office.log_event("Postaren", "Laddar upp till TikTok", "working")
            try:
                pid = tiktok.post_video(token["access_token"], path, post_text(plan), privacy=privacy)
                status, reason = tiktok.wait_published(token["access_token"], pid)
                entry.update(publish_id=pid, tiktok_status=status, fail_reason=reason,
                             posted=(status == "PUBLISH_COMPLETE"))
                office.log_event("Postaren", "Postad" if entry["posted"] else f"Misslyckades: {reason or status}",
                                 "done" if entry["posted"] else "error", pid)
                result.update(status="posted" if entry["posted"] else "post_failed", publish_id=pid,
                              tiktok_status=status, message=reason or status)
            except Exception as e:
                entry["error"] = str(e)
                office.log_event("Postaren", f"Fel: {e}", "error")
                result.update(status="post_failed", message=str(e))

    save_log(entries + [entry])
    return result


def readiness():
    """Vad som återstår innan postningen kan fungera: [(klart, text)]."""
    cfg = tiktok.config()
    token = None
    if cfg:
        try:
            token = tiktok.valid_token(cfg[0], cfg[1])
        except Exception:
            token = None
    return [
        (bool(cfg), "TikTok-nycklarna (TIKTOK_CLIENT_KEY och TIKTOK_CLIENT_SECRET) är inställda"),
        (os.getenv("TIKTOK_POST") == "1", "Appen startades med TIKTOK_POST=1"),
        (bool(token), "Inloggad på TikTok"),
        (bool(token and "video.publish" in (token.get("scope") or "")),
         "Inloggningen har video.publish (lägg till Content Posting API i TikTok-appen och logga in igen)"),
    ]


def post_file(path, caption, privacy=tiktok.PRIVACY_PRIVATE, log=print):
    """Posta en redan färdig videofil (t.ex. en egen redigerad video). Returnerar (status, meddelande)."""
    if not os.path.isfile(path):
        return "error", f"Hittar inte filen {path}"
    missing = [t for ok, t in readiness() if not ok]
    if missing:
        return "not_posted", "Inte redo: " + "; ".join(missing)
    cfg = tiktok.config()
    token = tiktok.valid_token(cfg[0], cfg[1])
    office.log_event("Postaren", f"Laddar upp {os.path.basename(path)}", "working")
    log("Postar på TikTok...")
    try:
        pid = tiktok.post_video(token["access_token"], path, caption, privacy=privacy)
        status, reason = tiktok.wait_published(token["access_token"], pid)
    except Exception as e:
        office.log_event("Postaren", f"Fel: {e}", "error")
        return "post_failed", str(e)
    ok = status == "PUBLISH_COMPLETE"
    office.log_event("Postaren", "Postad" if ok else f"Misslyckades: {reason or status}",
                     "done" if ok else "error", pid)
    entries = load_log()
    entries.append({"ts": datetime.now().isoformat(timespec="seconds"), "caption": caption, "file": path,
                    "posted": ok, "privacy": privacy, "publish_id": pid, "tiktok_status": status})
    save_log(entries)
    return ("posted" if ok else "post_failed"), (reason or status)


def main():
    ap = argparse.ArgumentParser(description="Videofabriken")
    ap.add_argument("--check", action="store_true", help="visa vad som saknas innan postning fungerar")
    ap.add_argument("--post-file", help="posta en färdig videofil i stället för att göra en ny")
    ap.add_argument("--caption", default="", help="bildtext (med hashtags) för --post-file")
    ap.add_argument("--once", action="store_true", help="gör en video och avsluta")
    ap.add_argument("--loop", action="store_true", help="kör om och om igen")
    ap.add_argument("--every", type=int, default=240, help="minuter mellan videor i --loop (standard 240)")
    ap.add_argument("--dry-run", action="store_true", help="rendera men posta inte")
    ap.add_argument("--niche", default=DEFAULT_NICHE)
    ap.add_argument("--privacy", default=tiktok.PRIVACY_PRIVATE,
                    help="SELF_ONLY (privat, standard) eller PUBLIC_TO_EVERYONE (kräver granskad TikTok-app)")
    ap.add_argument("--daily-cap", type=int, default=DAILY_CAP, help="max postade videor per dag")
    a = ap.parse_args()
    if a.check:
        for ok, text in readiness():
            print(("[x] " if ok else "[ ] ") + text)
        return
    if a.post_file:
        status, msg = post_file(a.post_file, a.caption, a.privacy)
        print(f"{status}: {msg}")
        return
    if not (a.once or a.loop):
        ap.error("välj --once, --loop, --check eller --post-file")

    while True:
        try:
            r = run_once(a.niche, post=not a.dry_run, privacy=a.privacy, daily_cap=a.daily_cap)
            print(f"[{datetime.now():%H:%M}] {r['status']}: {r.get('message') or r.get('path', '')}")
        except Exception as e:  # ett fel ska inte stoppa hela loopen
            print(f"[{datetime.now():%H:%M}] fel: {e}")
        if not a.loop:
            break
        time.sleep(a.every * 60)


if __name__ == "__main__":
    main()
