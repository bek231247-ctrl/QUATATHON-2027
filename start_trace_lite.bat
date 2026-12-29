@echo off
setlocal EnableExtensions
chcp 65001 >nul

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PATH=%PATH%;C:\Program Files\nodejs;C:\Program Files\PyManager"

echo === TRACE Lite Launcher ===
echo Project folder: "%ROOT%"
echo.

rem --- Detect Python ---
set "PY_BIN="
set "PY_ARG="
if exist "%ROOT%\.venv\Scripts\python.exe" (
    set "PY_BIN=%ROOT%\.venv\Scripts\python.exe"
) else (
    where python >nul 2>&1
    if not errorlevel 1 (
        set "PY_BIN=python"
    ) else (
        where py >nul 2>&1
        if not errorlevel 1 (
            set "PY_BIN=py"
            set "PY_ARG=-3"
        )
    )
)
if not defined PY_BIN (
    echo [ERROR] Python 3.10+ not found. Please install Python and re-run this script.
    pause
    exit /b 1
)

rem --- Detect npm.cmd ---
where npm.cmd >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js / npm.cmd not found. Please install Node.js 22.18+ and re-run this script.
    pause
    exit /b 1
)

rem --- Ensure backend dependencies ---
if defined PY_ARG (
    "%PY_BIN%" %PY_ARG% -c "import fastapi, uvicorn" >nul 2>&1
) else (
    "%PY_BIN%" -c "import fastapi, uvicorn" >nul 2>&1
)
if errorlevel 1 (
    echo Installing backend dependencies...
    if defined PY_ARG (
        "%PY_BIN%" %PY_ARG% -m pip install -r "%ROOT%\backend\requirements.txt"
    ) else (
        "%PY_BIN%" -m pip install -r "%ROOT%\backend\requirements.txt"
    )
    if errorlevel 1 (
        echo [ERROR] Failed to install backend dependencies.
        pause
        exit /b 1
    )
)

rem --- Ensure frontend dependencies ---
if not exist "%ROOT%\frontend\node_modules\" (
    echo Installing frontend dependencies...
    pushd "%ROOT%\frontend"
    call npm.cmd install
    set "NPM_ERR=%ERRORLEVEL%"
    popd
    if not "%NPM_ERR%"=="0" (
        echo [ERROR] Failed to install frontend dependencies.
        pause
        exit /b 1
    )
)

rem --- Start Backend and Frontend ---
if defined PY_ARG (
    start "TRACE Lite - Backend (8000)" /D "%ROOT%" cmd /k ""%PY_BIN%" %PY_ARG% -m uvicorn backend.main:app --reload --port 8000"
) else (
    start "TRACE Lite - Backend (8000)" /D "%ROOT%" cmd /k ""%PY_BIN%" -m uvicorn backend.main:app --reload --port 8000"
)
start "TRACE Lite - Frontend (5173)" /D "%ROOT%\frontend" cmd /k "npm.cmd run dev"

echo Starting servers and opening http://localhost:5173/ ...
timeout /t 4 /nobreak >nul
start "" "http://localhost:5173/"
endlocal
exit /b 0
