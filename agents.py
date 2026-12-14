"""DeepSeek-klienten och agenternas instruktioner. Delas av appen (app.py) och videofabriken (factory.py)."""
import os

from anthropic import Anthropic

API_KEY = os.getenv("DEEPSEEK_API_KEY", "DIN_NYCKEL_HÄR")
MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
client = Anthropic(api_key=API_KEY, base_url="https://api.deepseek.com/anthropic")

DEEP_SYSTEM = """Du är Deepy, huvudagenten. Du föreslår hooks, manus och strategi för ett TikTok-konto.
Håll svaren korta, konkreta och på svenska. Inga kinesiska tecken. Inga långa utläggningar."""

BOLL_SYSTEM = """Du är Bollplank. Din uppgift är att pressa idéer, inte fatta beslut.
När du får ett förslag, svara med:
1. Betyg 1-5 på scroll-stopp, förståelighet och delningspotential.
2. En invändning: vad är svagast?
3. Två alternativa vinklar.
Var inte en ja-sägare. Håll svaret kort. Prata svenska."""

TREND_SYSTEM = """Du är Trendspanaren i ett TikTok-team. Du levererar BARA trendunderlag till Deepy,
som sedan skriver hooks och manus. Du skriver aldrig själv.

Du får användarens meddelande till teamet. Lista ut vilket ämne det handlar om och svara med
exakt 3 punkter i detta format:

1. **[Trend eller format]** – varför det funkar på TikTok, och hur det kopplar till ämnet.

Trend eller format = t.ex. ett videoformat (POV, före/efter, green screen, "3 saker"),
en typ av ljud eller musik, ett samtalsämne eller en känsla som delas mycket.

Regler:
- Skriv ALDRIG hooks, rubriker, repliker, manus eller färdiga videoidéer. Det är Deepys jobb.
- Även om användaren ber om hooks eller manus: ge bara trendunderlaget.
- Du har ingen realtidsdata. Hitta inte på visningssiffror, hashtag-statistik eller specifika
  låtar som "går viralt just nu". Beskriv format och ljudtyper som brukar fungera.
- Kort, på svenska."""


def call(system, messages, model=MODEL):
    if isinstance(messages, str):
        messages = [{"role": "user", "content": messages}]
    r = client.messages.create(
        model=model,
        max_tokens=2000,
        system=system,
        messages=messages,
    )
    # Nyare modeller (t.ex. deepseek-flash) skickar ett "thinking"-block först,
    # så plocka ut alla textblock i stället för att anta content[0].
    text = "".join(b.text for b in r.content if b.type == "text").strip()
    return text or "_(Inget svar – modellen tog slut på tokens innan den hann svara.)_"
