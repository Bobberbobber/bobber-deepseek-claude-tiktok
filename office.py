"""Kontoret: en gemensam aktivitetslogg så att du kan se vad agenterna gör och har gjort.

Agenterna (och fabriken) skriver händelser hit med log_event(); app.py visar dem i fliken Kontoret.
"""
import json
import os
from datetime import datetime, timedelta

LOG_FILE = os.getenv("OFFICE_LOG_FILE", ".office_log.json")
MAX_EVENTS = 300

AGENTS = {
    "Trendspanaren": {"emoji": "🔭", "role": "Format och trendunderlag"},
    "Deepy": {"emoji": "💡", "role": "Idéer, hooks och manus"},
    "Bollplank": {"emoji": "🏓", "role": "Kritik och betyg"},
    "Producenten": {"emoji": "🎬", "role": "Gör JSON-planen och renderar videon"},
    "Postaren": {"emoji": "📮", "role": "Laddar upp till TikTok"},
}
ACTIVE_SECONDS = 90  # en agent räknas som "jobbar" så här länge efter senaste händelsen om den inte är klar


def load_events():
    try:
        with open(LOG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def log_event(agent, text, state="done", detail=""):
    """state: 'working' (pågår), 'done' (klart) eller 'error'. Får aldrig stoppa själva jobbet."""
    try:
        events = load_events()
        events.append({"ts": datetime.now().isoformat(timespec="seconds"), "agent": agent,
                       "state": state, "text": text, "detail": detail[:2000]})
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            json.dump(events[-MAX_EVENTS:], f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def agent_states(events=None, now=None):
    """Senaste läget per agent: {namn: {state, text, ts, detail}}. Gamla 'working' blir 'idle'."""
    events = load_events() if events is None else events
    now = now or datetime.now()
    out = {name: {"state": "idle", "text": "Ingen aktivitet än", "ts": "", "detail": ""} for name in AGENTS}
    for e in events:
        if e.get("agent") in out:
            out[e["agent"]] = {k: e.get(k, "") for k in ("state", "text", "ts", "detail")}
    for s in out.values():
        if s["state"] == "working" and s["ts"]:
            if now - datetime.fromisoformat(s["ts"]) > timedelta(seconds=ACTIVE_SECONDS):
                s["state"] = "idle"
    return out
