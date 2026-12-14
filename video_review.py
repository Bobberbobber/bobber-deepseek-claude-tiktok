"""Låt Gemini titta på OCH lyssna på en video och ge feedback. Gemini kan höra ljud, vilket DeepSeek inte kan.

    python video_review.py PILOT.mp4
    python video_review.py PILOT.mp4 --prompt "Fokusera på rösterna och musiken"

Kräver en Gemini API-nyckel i miljövariabeln GEMINI_API_KEY (gratis nyckel på aistudio.google.com).
Videon laddas upp till Google för analys och raderas därifrån när analysen är klar.
"""
import argparse
import mimetypes
import os
import sys
import time

import requests

BASE = "https://generativelanguage.googleapis.com"
# Aliaset pekar alltid på en aktuell flash-modell, så skriptet slutar inte fungera när modeller byts ut.
DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")

DEFAULT_PROMPT = """Du är en rak och erfaren TikTok-redaktör. Titta på och lyssna på den här videon och ge feedback på svenska.

Svara med dessa rubriker, kort och konkret:
1. **Vad händer** – kort sammanfattning av handlingen och vad som sägs (citera replikerna).
2. **Första sekunderna** – stoppar de scrollandet? Vad skulle du ändra?
3. **Ljud** – röster (tydlighet, skådespeleri, komisk timing), musik, ljudeffekter, ljudbalans. Nämn tidpunkter.
4. **Tempo och klippning** – var tappar den fart? Vad kan klippas bort?
5. **Skämtet/poängen** – landar det? Vad skulle göra det starkare?
6. **Betyg 1–5** på scroll-stopp, förståelighet och delningspotential.
7. **Tre konkreta ändringar** i prioritetsordning.

Var inte en ja-sägare."""


class GeminiError(Exception):
    pass


def _headers(key, extra=None):
    h = {"x-goog-api-key": key}
    h.update(extra or {})
    return h


def _check(r, what):
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", "")
        except ValueError:
            msg = r.text[:200]
        raise GeminiError(f"{what}: HTTP {r.status_code} {msg}".strip())
    return r


def upload(key, path):
    """Ladda upp filen till Geminis File API. Returnerar (filnamn, uri, mime)."""
    size = os.path.getsize(path)
    mime = mimetypes.guess_type(path)[0] or "video/mp4"
    start = _check(requests.post(
        f"{BASE}/upload/v1beta/files", timeout=60,
        headers=_headers(key, {"X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
                               "X-Goog-Upload-Header-Content-Length": str(size),
                               "X-Goog-Upload-Header-Content-Type": mime,
                               "Content-Type": "application/json"}),
        json={"file": {"display_name": os.path.basename(path)}}), "Starta uppladdning")
    url = start.headers.get("X-Goog-Upload-URL")
    if not url:
        raise GeminiError("Google gav ingen uppladdningsadress")
    with open(path, "rb") as f:
        done = _check(requests.post(
            url, data=f.read(), timeout=300,
            headers=_headers(key, {"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize",
                                   "Content-Length": str(size)})), "Ladda upp video")
    info = done.json()["file"]
    return info["name"], info["uri"], info.get("mimeType", mime)


def wait_active(key, name, timeout=300, interval=3):
    """Vänta tills Google har bearbetat videon."""
    end = time.time() + timeout
    while True:
        info = _check(requests.get(f"{BASE}/v1beta/{name}", headers=_headers(key), timeout=30),
                      "Kolla bearbetning").json()
        state = info.get("state", "ACTIVE")
        if state == "ACTIVE":
            return info
        if state == "FAILED" or time.time() > end:
            raise GeminiError(f"Videon kunde inte bearbetas (status {state})")
        time.sleep(interval)


def pick_model(key):
    """Hitta en aktuell flash-modell om standardmodellen inte finns längre."""
    r = _check(requests.get(f"{BASE}/v1beta/models", params={"pageSize": 200}, headers=_headers(key),
                            timeout=30), "Lista modeller").json()
    names = [m["name"].split("/")[-1] for m in r.get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])
             and "flash" in m["name"] and not any(x in m["name"] for x in ("lite", "image", "tts", "live", "thinking"))]
    if not names:
        raise GeminiError("Hittade ingen lämplig Gemini-modell")
    return sorted(names)[-1]


def generate(key, uri, mime, prompt, model):
    body = {"contents": [{"parts": [{"file_data": {"mime_type": mime, "file_uri": uri}}, {"text": prompt}]}]}
    r = requests.post(f"{BASE}/v1beta/models/{model}:generateContent", json=body, timeout=300,
                      headers=_headers(key, {"Content-Type": "application/json"}))
    if r.status_code == 404 or (r.status_code == 400 and "only supports" in r.text):
        return None  # modellen finns inte längre eller stöder inte det här API:et
    data = _check(r, "Analysera video").json()
    parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        reason = (data.get("promptFeedback") or {}).get("blockReason") or "tomt svar"
        raise GeminiError(f"Gemini svarade inte ({reason})")
    return text


def review(path, prompt=DEFAULT_PROMPT, key=None, model=DEFAULT_MODEL, cleanup=True):
    key = key or os.getenv("GEMINI_API_KEY")
    if not key:
        raise GeminiError("Ingen nyckel: sätt GEMINI_API_KEY")
    if not os.path.exists(path):
        raise GeminiError(f"Hittar inte filen: {path}")
    name, uri, mime = upload(key, path)
    try:
        info = wait_active(key, name)
        text = generate(key, info.get("uri", uri), mime, prompt, model)
        if text is None:  # modellen finns inte längre: välj en aktuell
            text = generate(key, info.get("uri", uri), mime, prompt, pick_model(key))
        return text
    finally:
        if cleanup:  # videon ska inte ligga kvar hos Google
            try:
                requests.delete(f"{BASE}/v1beta/{name}", headers=_headers(key), timeout=30)
            except requests.RequestException:
                pass


def main():
    ap = argparse.ArgumentParser(description="Låt Gemini ge feedback på en video (bild och ljud)")
    ap.add_argument("video")
    ap.add_argument("--prompt", help="egen fråga i stället för standardfeedbacken")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    a = ap.parse_args()
    try:
        print(review(a.video, a.prompt or DEFAULT_PROMPT, model=a.model))
    except GeminiError as e:
        sys.exit(f"Fel: {e}")


if __name__ == "__main__":
    main()
