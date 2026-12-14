import html
import os

import streamlit as st
from anthropic import Anthropic

st.set_page_config(
    page_title="Deepy + Bollplank + Trendspanaren",
    page_icon="🧠",
    layout="centered",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
    .stApp { background-color: #121212; color: #e5e5e5; }
    header {visibility: hidden;}
    footer {visibility: hidden;}
    .block-container { max-width: 850px; padding-top: 2rem; padding-bottom: 6rem; }
    .user-msg {
        background-color: #1e1e1e; border-radius: 18px;
        padding: 12px 16px; margin: 8px 0 8px auto;
        max-width: 75%; width: fit-content;
        color: #e5e5e5; border: 1px solid #2a2a2a;
    }
    .agent-label {
        font-weight: 600; font-size: 0.85rem;
        color: #8ab4f8; margin: 16px 0 4px 0; display: block;
    }
    .bollplank-label { color: #f28b82; }
    .trend-label { color: #81c995; }
    .stChatInput { background-color: #1e1e1e; border-radius: 24px; border: 1px solid #2a2a2a; }
    .stChatInput textarea { background-color: #1e1e1e !important; color: #e5e5e5 !important; }
    ::-webkit-scrollbar { width: 8px; }
    ::-webkit-scrollbar-track { background: #121212; }
    ::-webkit-scrollbar-thumb { background: #2a2a2a; border-radius: 4px; }
</style>
""", unsafe_allow_html=True)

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


# Hur många tidigare rundor agenterna minns. Fler = bättre minne men dyrare anrop.
MAX_ROUNDS = int(os.getenv("MAX_ROUNDS", "10"))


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


def past_rounds():
    """Tidigare rundor som (fråga, trend, deepy, bollplank), senaste MAX_ROUNDS."""
    msgs = st.session_state.messages
    rounds = []
    for i in range(len(msgs) - 1):
        if msgs[i]["role"] == "user" and msgs[i + 1]["role"] == "assistant":
            a = msgs[i + 1]
            rounds.append((msgs[i]["content"], a["trend"], a["deep"], a["boll"]))
    return rounds[-MAX_ROUNDS:]


def trend_messages(rounds, prompt):
    m = []
    for p, trend, _, _ in rounds:
        m += [{"role": "user", "content": f"Användarens meddelande till teamet: {p}"},
              {"role": "assistant", "content": trend}]
    m.append({"role": "user", "content": f"Användarens meddelande till teamet: {prompt}\n\n"
              "Ge trendunderlag för ämnet (inga hooks eller manus). "
              "Upprepa inte trender du redan föreslagit om de inte är extra relevanta."})
    return m


def deep_user_turn(prompt, trend, prev_boll):
    text = f"Användaren frågar: {prompt}\n\nTrendspanarens input:\n{trend}"
    if prev_boll:
        text += f"\n\nBollplanks kritik av ditt förra förslag:\n{prev_boll}"
    return text


def deep_messages(rounds, prompt, trend):
    m = []
    prev_boll = None
    for p, t, deep, boll in rounds:
        m += [{"role": "user", "content": deep_user_turn(p, t, prev_boll)},
              {"role": "assistant", "content": deep}]
        prev_boll = boll
    m.append({"role": "user", "content": deep_user_turn(prompt, trend, prev_boll)})
    return m


def boll_messages(rounds, deep):
    m = []
    for _, _, d, boll in rounds:
        m += [{"role": "user", "content": f"Bedöm detta förslag:\n\n{d}"},
              {"role": "assistant", "content": boll}]
    m.append({"role": "user", "content": f"Bedöm detta förslag:\n\n{deep}\n\n"
              "(Om det är en ny version av ett tidigare förslag: säg kort vad som blev bättre eller sämre.)"})
    return m


def show_agent(label, css_class, text):
    st.markdown(f'<span class="agent-label {css_class}">{label}</span>', unsafe_allow_html=True)
    st.markdown(text)  # vanlig markdown så att listor och fetstil syns


def show_user(text):
    st.markdown(f'<div class="user-msg">{html.escape(text)}</div>', unsafe_allow_html=True)


def show_answer(msg):
    show_agent("Deepy", "", msg["deep"])
    show_agent("Trendspanaren", "trend-label", msg["trend"])
    show_agent("Bollplank", "bollplank-label", msg["boll"])


st.markdown("## 🧠 Deepy + Bollplank + Trendspanaren")
st.caption("AI-teamet som driver ditt TikTok-konto")

if "messages" not in st.session_state:
    st.session_state.messages = []

if st.session_state.messages and st.button("🧹 Ny chatt (agenterna glömmer allt)"):
    st.session_state.messages = []
    st.rerun()

for msg in st.session_state.messages:
    if msg["role"] == "user":
        show_user(msg["content"])
    else:
        show_answer(msg)

if prompt := st.chat_input("Skriv till Deepy..."):
    show_user(prompt)
    rounds = past_rounds()  # hämtas innan den nya frågan läggs till
    st.session_state.messages.append({"role": "user", "content": prompt})

    try:
        with st.spinner("Trendspanaren kollar läget..."):
            trend = call(TREND_SYSTEM, trend_messages(rounds, prompt))

        with st.spinner("Deepy tänker..."):
            deep = call(DEEP_SYSTEM, deep_messages(rounds, prompt, trend))

        with st.spinner("Bollplank pressar förslaget..."):
            boll = call(BOLL_SYSTEM, boll_messages(rounds, deep))
    except Exception as e:
        st.error(f"Något gick fel mot DeepSeek: {e}")
        st.stop()

    answer = {"role": "assistant", "deep": deep, "trend": trend, "boll": boll}
    show_answer(answer)
    st.session_state.messages.append(answer)
