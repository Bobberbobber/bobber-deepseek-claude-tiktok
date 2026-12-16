@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist keys.bat (
  echo keys.bat saknas - kör start.bat först.
  pause
  exit /b 1
)
call keys.bat
if not defined TIKTOK_REDIRECT_URI set "TIKTOK_REDIRECT_URI=https://github.com/Bobberbobber/bobber-deepseek-claude-tiktok"
py factory.py --check
pause
