@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist keys.bat (
  echo keys.bat saknas - kör start.bat först.
  pause
  exit /b 1
)
call keys.bat
echo === Autopilot: agenterna gör och postar en video var 4:e timme (max 3 per dag) ===
echo Videorna postas privat tills TikTok har granskat appen. Stäng fönstret för att stoppa.
py factory.py --loop --every 240
pause
