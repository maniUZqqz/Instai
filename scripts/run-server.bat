@echo off
REM Restart loop for the InstAI server window opened by START.bat.
REM Runs python -m instai.serve and starts it again 5 seconds after it stops.
cd /d "%~dp0.."
set "IVER=?"
if exist VERSION set /p IVER=<VERSION
title InstAI server v%IVER%
set "PYTHONIOENCODING=utf-8"
:loop
".venv\Scripts\python.exe" -m instai.serve
echo.
echo  The server stopped; restarting in 5 seconds ... (close this window to quit)
timeout /t 5 >nul
goto loop
