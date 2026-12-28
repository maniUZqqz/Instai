@echo off
rem ================================================================
rem  InstAI worker for the SECOND computer (PC B). Double-click it.
rem  First run: it prepares Python and the packages, then asks ONCE for
rem  the address of the main PC (shown in InstAI > Production lab > Workers)
rem  and the pairing code. After that it just waits for GPU work and runs it
rem  on THIS computer's GPU (ComfyUI / voice models must be set up here).
rem  Console text is English on purpose (the Windows console garbles Persian).
rem ================================================================
cd /d "%~dp0"
set "IVER=?"
if exist VERSION set /p IVER=<VERSION
title InstAI worker (PC B) v%IVER%
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "INSTAI_WORKER_MODE=1"
if not defined INSTAI_DATA_DIR set "INSTAI_DATA_DIR=%~dp0data-worker"

set "PY="
if not exist ".venv\Scripts\python.exe" goto find_python
".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
if not errorlevel 1 goto have_venv
ren ".venv" ".venv-broken-%RANDOM%"
:find_python
for %%V in (3.12 3.13 3.11 3.10) do if not defined PY py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
if not defined PY python -c "import sys; sys.exit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>nul && set "PY=python"
if not defined PY if exist "tools\python312\python.exe" set "PY=tools\python312\python.exe"
if defined PY goto have_python
echo  [..] Python 3.10-3.13 was not found. Installing Python 3.12 for this user only ...
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\install-python.ps1"
if exist "tools\python312\python.exe" set "PY=tools\python312\python.exe"
if not defined PY goto fail
:have_python
echo  [..] Creating the virtual environment (.venv) ...
%PY% -m venv .venv
if errorlevel 1 goto fail
:have_venv

rem ---- update from GitHub (main) first; never blocks start-up; exit code 10 = this file was replaced, start again from the top ----
:update
if "%INSTAI_NO_UPDATE%"=="1" goto after_update
".venv\Scripts\python.exe" scripts\self_update.py --worker & if errorlevel 10 (goto) 2>nul & set "INSTAI_NO_UPDATE=1" & call "%~dp0START-WORKER.bat" & exit /b
:after_update
set "IVER=?"
if exist VERSION set /p IVER=<VERSION
title InstAI worker (PC B) v%IVER%

".venv\Scripts\python.exe" scripts\bootstrap.py --worker
if errorlevel 2 goto fail

echo.
echo  [OK] Starting the worker v%IVER%. Keep this window open (close it to stop the worker).
:loop
".venv\Scripts\python.exe" -m instai.remote.agent
rem exit code 11 = another worker of this folder is already running; 10 = it was asked to close because an update is waiting (the NMarketing node does that)
if errorlevel 12 goto again
if errorlevel 11 exit /b 0
if errorlevel 10 set "INSTAI_NO_UPDATE=" & goto update
:again
echo.
echo  The worker stopped; restarting in 10 seconds ... (close this window to quit)
rem a hidden window has no keyboard: "timeout" refuses to wait there, "ping" does the waiting
timeout /t 10 >nul 2>nul || ping -n 11 127.0.0.1 >nul
goto loop

:fail
echo.
echo  [!!] Could not prepare this computer. Check the internet connection and run START-WORKER.bat again.
if not "%INSTAI_NO_PAUSE%"=="1" pause
exit /b 1
