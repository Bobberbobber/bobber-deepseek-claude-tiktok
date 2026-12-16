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
4. Under Login Kit, fliken **Web**, lägg in en **Redirect URI**. TikTok godkänner inte `localhost`, så använd repots GitHub-adress:
   `https://github.com/Bobberbobber/bobber-deepseek-claude-tiktok`
   Efter inloggningen hamnar du där. Kopiera hela adressen (med `?code=...`) från webbläsaren och klistra in den i appens TikTok-panel.
5. För att testa utan TikToks granskning: använd appens **Sandbox** och lägg till ditt TikTok-konto som testanvändare (target user).
6. Kopiera **Client key** och **Client secret** och starta appen:

```bash
TIKTOK_CLIENT_KEY=... TIKTOK_CLIENT_SECRET=... \
TIKTOK_REDIRECT_URI=https://github.com/Bobberbobber/bobber-deepseek-claude-tiktok \
DEEPSEEK_API_KEY=... streamlit run app.py
```

På Windows (PowerShell):

```powershell
$env:TIKTOK_CLIENT_KEY="..."; $env:TIKTOK_CLIENT_SECRET="..."; $env:TIKTOK_REDIRECT_URI="https://github.com/Bobberbobber/bobber-deepseek-claude-tiktok"; $env:DEEPSEEK_API_KEY="..."; streamlit run app.py
```

7. Öppna **📊 TikTok-statistik** högst upp i appen, klicka på **Logga in med TikTok** och godkänn. Klistra sedan in adressen du hamnar på (GitHub-sidan med `?code=...`) i rutan i panelen.

Inloggningen sparas i `.tiktok_token.json` och förnyas automatiskt. Filen står i `.gitignore` och hamnar aldrig på GitHub. Med **Logga ut** raderar du den.

Med reglaget **Låt agenterna se statistiken** stänger du av statistiken för agenterna utan att logga ut.

## Videofabrik

Agenterna kommer på en idé (Trendspanaren → Deepy → Bollplank), en producent gör den till en textvideo
(1080×1920, 10–25 sekunder) och videon kan postas på TikTok automatiskt.

**Skapa en video (utan att posta):**

```bash
python factory.py --once --dry-run --niche "AI-verktyg för studenter"
```

Videon hamnar i mappen `videos/`. Alla postningar loggas i `.factory_log.json`, och agenterna får
se tidigare bildtexter så att de inte upprepar sig. Du kan också klicka **🎬 Skapa en video nu** i
appens panel **🏭 Videofabrik**.

**Posta automatiskt**

1. I TikTok-portalen: öppna appen (sandbox), **Add products → Content Posting API**, och lägg till
   scope `video.publish`. Under Content Posting API, slå på **Direct Post**.
2. Starta appen/fabriken med `TIKTOK_POST=1` (PowerShell: `$env:TIKTOK_POST="1"`) och **logga in
   på TikTok igen**, eftersom den gamla inloggningen saknar den nya behörigheten.
3. Kör en runda som postar, eller kör hela tiden:

```bash
python factory.py --once
python factory.py --loop --every 240
```

`--loop` gör en video var 4:e timme tills du trycker Ctrl+C. `--daily-cap` (standard 3) sätter ett tak
för hur många som postas per dag.

**Viktigt**
- Så länge TikTok-appen inte är granskad kan den bara posta **privata** videor (`SELF_ONLY`, bara du
  ser dem). För publika inlägg måste appen godkännas av TikTok (Audit). TikToks krav vid granskningen
  gäller bland annat hur användaren godkänner varje inlägg, så helt obevakad publik postning är inte
  säkert att få godkänd.
- Videorna märks som AI-genererade (`is_aigc`).
- Massproducerat innehåll av låg kvalitet kan nedprioriteras eller begränsa kontot. Håll dagstaket lågt
  och titta på varje video.

## Låt Gemini lyssna på en video

DeepSeek kan inte höra ljud, men Gemini kan både se och lyssna. Skriptet skickar en video till Gemini
och ber om feedback på röster, musik, klippning, tempo och skämt.

```bash
python video_review.py min-video.mp4
```

Kräver en gratis nyckel från aistudio.google.com (Get API key) i `GEMINI_API_KEY`
(PowerShell: `$env:GEMINI_API_KEY="..."`). Videon laddas upp till Google och raderas därifrån direkt efter analysen.

## Inställningar

| Variabel | Vad | Standard |
|---|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek API-nyckel | – |
| `DEEPSEEK_MODEL` | Modell | `deepseek-chat` |
| `MAX_ROUNDS` | Hur många rundor agenterna minns | `10` |
| `TIKTOK_CLIENT_KEY` / `TIKTOK_CLIENT_SECRET` | Från TikTok-appen | – |
| `TIKTOK_REDIRECT_URI` | Måste vara exakt samma som i TikTok-appen | – |
| `TIKTOK_POST` | `1` = be om behörighet att posta videor | av |
| `GEMINI_API_KEY` | Nyckel till Gemini (för `video_review.py`) | – |
| `FACTORY_NICHE` | Vad kontot handlar om | AI, teknik och vardagsliv |
| `FACTORY_DAILY_CAP` | Max postade videor per dag | `3` |

## Tester

```bash
python -m unittest discover -s tests
```

TikToks API simuleras i testerna, så du behöver inget konto för att köra dem.

## Gör postningen redo (steg för steg)

1. I TikTok Developer Portal, sandbox-appen: **Add products → Content Posting API**. Lägg till scope `video.publish`.
2. Starta appen med `TIKTOK_POST=1` (PowerShell: `$env:TIKTOK_POST="1"`), logga in på TikTok igen och godkänn.
3. Kolla läget: `py factory.py --check` (eller fliken Kontoret, som visar vad som saknas).
4. Posta en färdig video: `py factory.py --post-file video.mp4 --caption "Text #hashtag"`
5. Låt fabriken göra egna videor: `py factory.py --once`, sedan `py factory.py --loop --every 240`.

Tills TikTok granskat appen är alla poster privata (`SELF_ONLY`). Slå på "AI-genererat" gör vi redan i API-anropet.

## Enklaste sättet att starta (Windows)

Dubbelklicka på `start.bat`. Första gången frågar den efter nycklarna och sparar dem i `keys.bat`
(den lämnar aldrig datorn, den är med i .gitignore). Därefter räcker det att dubbelklicka.
Vill du byta en nyckel: ta bort `keys.bat` och starta om.
