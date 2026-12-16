@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Deepy + Bollplank + Trendspanaren ===

if exist keys.bat goto haskeys
echo Första gången: klistra in dina nycklar. De sparas bara på den här datorn i keys.bat.
set /p DS=DeepSeek-nyckel: 
set /p CK=TikTok client key (börjar med sb): 
set /p CS=TikTok client secret: 
> keys.bat echo @echo off
>> keys.bat echo set "DEEPSEEK_API_KEY=%DS%"
>> keys.bat echo set "TIKTOK_CLIENT_KEY=%CK%"
>> keys.bat echo set "TIKTOK_CLIENT_SECRET=%CS%"
>> keys.bat echo set "TIKTOK_POST=1"
:haskeys
call keys.bat
if not defined TIKTOK_REDIRECT_URI set "TIKTOK_REDIRECT_URI=https://github.com/Bobberbobber/bobber-deepseek-claude-tiktok"

py -m pip install -q -r requirements.txt
echo.
echo Startar appen. Lämna det här fönstret öppet medan du använder den.
py -m streamlit run app.py
pause
