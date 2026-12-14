# Deepy + Bollplank + Trendspanaren

Ett AI-team för ditt TikTok-konto som körs via DeepSeek:

- **Trendspanaren** ger trendunderlag (format, ljudtyper, känslor). Den skriver inga hooks.
- **Deepy** skriver hooks, manus och strategi.
- **Bollplank** betygsätter och pressar Deepys förslag.

Agenterna minns chatten, och när du kopplar ditt TikTok-konto ser Deepy och Bollplank kontots riktiga statistik.

## Kom igång

```bash
pip install -r requirements.txt
DEEPSEEK_API_KEY=din-nyckel streamlit run app.py
```

Appen öppnas på http://localhost:8501.

## Koppla TikTok-statistik

Det här gör kopplingen: den läser följare, likes och de senaste 20 videorna med visningar, likes, kommentarer och delningar. Appen läser bara och publicerar ingenting.

1. **Skapa ett TikTok-konto för experimentet** om du inte vill använda ditt vanliga.
2. Gå till **developers.tiktok.com**, logga in och välj **Manage apps → Connect an app**.
3. Lägg till produkten **Login Kit** och välj scopes:
   `user.info.basic`, `user.info.stats`, `video.list`
4. Under Login Kit, lägg in en **Redirect URI**. Det är adressen TikTok skickar dig till efter inloggningen.
   - Om appen körs på en publik https-adress anger du den adressen (t.ex. `https://min-app.streamlit.app/`). Då loggas du in automatiskt.
   - Om TikTok inte godkänner `localhost` kan du ange en https-adress som du äger. Efter inloggningen hamnar du där, sidan behöver inte fungera. Kopiera hela adressen från webbläsaren och klistra in den i appens TikTok-panel.
5. För att testa utan TikToks granskning: använd appens **Sandbox** och lägg till ditt TikTok-konto som testanvändare (target user).
6. Kopiera **Client key** och **Client secret** och starta appen:

```bash
TIKTOK_CLIENT_KEY=... TIKTOK_CLIENT_SECRET=... TIKTOK_REDIRECT_URI=https://... \
DEEPSEEK_API_KEY=... streamlit run app.py
```

7. Öppna **📊 TikTok-statistik** högst upp i appen och klicka på **Logga in med TikTok**.

Inloggningen sparas i `.tiktok_token.json` och förnyas automatiskt. Filen står i `.gitignore` och hamnar aldrig på GitHub. Med **Logga ut** raderar du den.

Med reglaget **Låt agenterna se statistiken** stänger du av statistiken för agenterna utan att logga ut.

## Inställningar

| Variabel | Vad | Standard |
|---|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek API-nyckel | – |
| `DEEPSEEK_MODEL` | Modell | `deepseek-chat` |
| `MAX_ROUNDS` | Hur många rundor agenterna minns | `10` |
| `TIKTOK_CLIENT_KEY` / `TIKTOK_CLIENT_SECRET` | Från TikTok-appen | – |
| `TIKTOK_REDIRECT_URI` | Måste vara exakt samma som i TikTok-appen | – |

## Tester

```bash
python -m unittest discover -s tests
```

TikToks API simuleras i testerna, så du behöver inget konto för att köra dem.
