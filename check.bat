@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist keys.bat (
  echo keys.bat saknas - kör start.bat först.
  pause
  exit /b 1
)
call keys.bat
py factory.py --check
pause
