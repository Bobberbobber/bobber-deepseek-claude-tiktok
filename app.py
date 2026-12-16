import html
import os

import streamlit as st

import office
import tiktok
from agents import BOLL_SYSTEM, DEEP_SYSTEM, MODEL, TREND_SYSTEM, call  # noqa: F401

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

# Hur många tidigare rundor agenterna minns. Fler = bättre minne men dyrare anrop.
MAX_ROUNDS = int(os.getenv("MAX_ROUNDS", "10"))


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


def stats_block(stats, instruction):
    if not stats:
        return ""
    return f"\n\nKontots riktiga TikTok-statistik:\n{stats}\n({instruction})"


def deep_messages(rounds, prompt, trend, stats=None):
    m = []
    prev_boll = None
    for p, t, deep, boll in rounds:
        m += [{"role": "user", "content": deep_user_turn(p, t, prev_boll)},
              {"role": "assistant", "content": deep}]
        prev_boll = boll
    current = deep_user_turn(prompt, trend, prev_boll) + stats_block(
        stats, "Utgå från vad som faktiskt har funkat på kontot. Bygg vidare på det som fått "
               "mest visningar och engagemang, och undvik det som floppat.")
    m.append({"role": "user", "content": current})
    return m


def boll_messages(rounds, deep, stats=None):
    m = []
    for _, _, d, boll in rounds:
        m += [{"role": "user", "content": f"Bedöm detta förslag:\n\n{d}"},
              {"role": "assistant", "content": boll}]
    m.append({"role": "user", "content": f"Bedöm detta förslag:\n\n{deep}\n\n"
              "(Om det är en ny version av ett tidigare förslag: säg kort vad som blev bättre eller sämre.)"
              + stats_block(stats, "Jämför förslaget med kontots egna siffror när det går, "
                                   "t.ex. 'liknar videon X som fick Y visningar'.")})
    return m


def tiktok_panel():
    """Panel för TikTok-inloggning och statistik. Returnerar text till agenterna, eller None."""
    cfg = tiktok.config()
    token = None
    error = None

    if cfg:
        key, secret, redirect = cfg
        # TikTok skickar tillbaka användaren hit med ?code=...&state=... efter inloggning.
        qp = st.query_params
        if "code" in qp:
            code, state = qp.get("code"), qp.get("state")
            st.query_params.clear()
            if tiktok.check_state(state):
                try:
                    tiktok.exchange_code(key, secret, redirect, code)
                    st.session_state.pop("tiktok_stats", None)
                except Exception as e:
                    error = f"Inloggningen misslyckades: {e}"
            else:
                error = "Inloggningen kunde inte verifieras (fel state). Försök igen."
        try:
            token = tiktok.valid_token(key, secret)
        except Exception as e:
            error = f"Kunde inte förnya inloggningen: {e}"

    label = "📊 TikTok-statistik" + (" · ansluten" if token else "")
    with st.expander(label, expanded=bool(error)):
        if error:
            st.error(error)

        if not cfg:
            st.markdown(
                "Inte kopplat ännu. Skapa en app på **developers.tiktok.com** med Login Kit och "
                "scopes `user.info.basic`, `user.info.stats`, `video.list`, och sätt sedan:\n\n"
                "`TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REDIRECT_URI`\n\n"
                "Se README.md för steg-för-steg."
            )
            return None

        if not token:
            st.link_button("Logga in med TikTok", tiktok.login_url(key, redirect))
            pasted = st.text_input("Kom du till en sida som inte laddade? Klistra in hela adressen "
                                   "från webbläsaren här:")
            if pasted:
                code, state = tiktok.code_from_pasted(pasted)
                if state is not None and not tiktok.check_state(state):
                    st.error("Adressen hör inte till den senaste inloggningen. Logga in igen.")
                elif code:
                    try:
                        tiktok.exchange_code(key, secret, redirect, code)
                        st.rerun()
                    except Exception as e:
                        st.error(f"Inloggningen misslyckades: {e}")
            return None

        col1, col2, col3 = st.columns([1, 1, 2])
        if col1.button("🔄 Uppdatera"):
            st.session_state.pop("tiktok_stats", None)
        if col2.button("Logga ut"):
            tiktok.logout()
            st.session_state.pop("tiktok_stats", None)
            st.rerun()
        use = col3.toggle("Låt agenterna se statistiken", value=True)

        if "tiktok_stats" not in st.session_state:
            try:
                with st.spinner("Hämtar statistik från TikTok..."):
                    user = tiktok.get_user(token["access_token"])
                    videos = tiktok.get_videos(token["access_token"])
                st.session_state.tiktok_stats = (user, videos)
            except Exception as e:
                st.error(f"Kunde inte hämta statistik: {e}")
                return None
        user, videos = st.session_state.tiktok_stats

        a, b, c = st.columns(3)
        a.metric("Följare", f"{user.get('follower_count', 0):,}".replace(",", " "))
        b.metric("Likes totalt", f"{user.get('likes_count', 0):,}".replace(",", " "))
        c.metric("Videor", user.get("video_count", 0))
        if videos:
            st.dataframe(
                [{"Video": tiktok.video_title(v), "Visningar": v.get("view_count", 0),
                  "Likes": v.get("like_count", 0), "Kommentarer": v.get("comment_count", 0),
                  "Delningar": v.get("share_count", 0),
                  "Engagemang %": round(tiktok.engagement(v), 1)} for v in videos],
                hide_index=True, width="stretch",
            )
        return tiktok.summary_for_agents(user, videos) if use else None


def factory_panel():
    """Videofabriken: skapa (och posta) en textvideo med agenterna."""
    import factory

    cfg = tiktok.config()
    token = None
    if cfg:
        try:
            token = tiktok.valid_token(cfg[0], cfg[1])
        except Exception:
            token = None
    can_post = bool(token and "video.publish" in (token.get("scope") or ""))

    with st.expander("🏭 Videofabrik"):
        niche = st.text_input("Vad handlar kontot om?", value=factory.DEFAULT_NICHE)
        col1, col2 = st.columns(2)
        post = col1.toggle("Posta på TikTok", value=can_post, disabled=not can_post)
        privacy = col2.selectbox(
            "Synlighet", [tiktok.PRIVACY_PRIVATE, "PUBLIC_TO_EVERYONE"], disabled=not can_post,
            help="TikTok tillåter bara privata inlägg tills appen är granskad.")
        if not can_post:
            st.caption("Posta är avstängt: " + (
                "logga in på TikTok först." if not token else
                "inloggningen saknar posta-behörigheten (video.publish). Se README, avsnittet Videofabrik."))
        st.caption(f"Postade idag: {factory.posted_today()} av max {factory.DAILY_CAP}.")

        if st.button("🎬 Skapa en video nu"):
            status_box = st.empty()
            try:
                result = factory.run_once(niche, post=post, privacy=privacy,
                                          log=lambda m: status_box.info(m))
            except Exception as e:
                status_box.empty()
                st.error(f"Fabriken stannade: {e}")
            else:
                status_box.empty()
                if result["status"] == "cap":
                    st.warning(result["message"])
                else:
                    st.video(result["path"])
                    st.markdown(f"**{result['entry']['caption']}**")
                    msg = {"posted": "✅ Postad på TikTok.", "rendered": "Videon är klar (inte postad).",
                           "not_posted": "⚠️ Inte postad: " + result.get("message", ""),
                           "post_failed": "❌ Postningen misslyckades: " + result.get("message", "")}
                    st.info(msg.get(result["status"], result["status"]))
                    with st.expander("Så tänkte agenterna"):
                        for name, key in (("Trendspanaren", "trend"), ("Deepy", "deep"), ("Bollplank", "boll")):
                            st.markdown(f"**{name}**\n\n{result['thinking'][key]}")

        history = factory.load_log()[-5:][::-1]
        if history:
            st.markdown("**Senaste videorna**")
            for e in history:
                mark = "✅" if e.get("posted") else "🎞️"
                st.caption(f"{mark} {e['ts'][:16].replace('T', ' ')} · {e['caption']}")


def office_panel():
    """Kontoret: vad gör varje agent just nu, fabrikens kö och senaste händelserna."""
    import factory

    events = office.load_events()
    states = office.agent_states(events)
    icon = {"working": "🟢 Jobbar", "done": "✅ Klar", "error": "🔴 Fel", "idle": "💤 Ledig"}
    cols = st.columns(len(states))
    for col, (name, s) in zip(cols, states.items()):
        meta = office.AGENTS[name]
        with col:
            st.markdown(f"### {meta['emoji']}")
            st.markdown(f"**{name}**")
            st.caption(meta["role"])
            st.markdown(icon[s["state"]])
            st.caption(s["text"] + (f" · {s['ts'][11:16]}" if s["ts"] else ""))
    if st.button("🔄 Uppdatera kontoret"):
        st.rerun()

    ready = factory.readiness()
    if not all(ok for ok, _ in ready):
        with st.expander("⚠️ Postningen är inte redo än", expanded=True):
            for ok, text in ready:
                st.markdown(("✅ " if ok else "⬜ ") + text)
    log = factory.load_log()
    c1, c2, c3 = st.columns(3)
    c1.metric("Videor gjorda", len(log))
    c2.metric("Postade", sum(1 for e in log if e.get("posted")))
    c3.metric("Postade idag", f"{factory.posted_today(log)} / {factory.DAILY_CAP}")

    st.markdown("**Senaste händelser**")
    for e in events[-15:][::-1]:
        mark = {"working": "🟢", "done": "✅", "error": "🔴"}.get(e["state"], "•")
        with st.expander(f"{mark} {e['ts'][5:16].replace('T', ' ')} · {e['agent']} · {e['text']}"):
            st.markdown(e.get("detail") or "_Ingen detalj._")
    if not events:
        st.caption("Inget har hänt än. Skriv i chatten eller skapa en video i Videofabriken.")

    if log:
        st.markdown("**Senaste videorna**")
        for e in log[-5:][::-1]:
            st.caption(f"{'✅' if e.get('posted') else '🎞️'} {e['ts'][:16].replace('T', ' ')} · {e['caption']}")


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

tab_office, tab_chat = st.tabs(["🏢 Kontoret", "💬 Chatt och fabrik"])
with tab_office:
    office_panel()
with tab_chat:
    stats = tiktok_panel()
    factory_panel()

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
        office.log_event("Trendspanaren", f"Chatt: {prompt[:60]}", "working")
        with st.spinner("Trendspanaren kollar läget..."):
            trend = call(TREND_SYSTEM, trend_messages(rounds, prompt))
        office.log_event("Trendspanaren", "Svarat i chatten", "done", trend)

        office.log_event("Deepy", f"Chatt: {prompt[:60]}", "working")
        with st.spinner("Deepy tänker..."):
            deep = call(DEEP_SYSTEM, deep_messages(rounds, prompt, trend, stats))
        office.log_event("Deepy", "Svarat i chatten", "done", deep)

        office.log_event("Bollplank", "Granskar Deepys svar", "working")
        with st.spinner("Bollplank pressar förslaget..."):
            boll = call(BOLL_SYSTEM, boll_messages(rounds, deep, stats))
        office.log_event("Bollplank", "Svarat i chatten", "done", boll)
    except Exception as e:
        office.log_event("Deepy", f"Fel mot DeepSeek: {e}", "error")
        st.error(f"Något gick fel mot DeepSeek: {e}")
        st.stop()

    answer = {"role": "assistant", "deep": deep, "trend": trend, "boll": boll}
    show_answer(answer)
    st.session_state.messages.append(answer)
