@echo off
setlocal enabledelayedexpansion

REM ==========================================
REM AI Test Platform - Windows One-Click Start
REM ==========================================
REM NOTE: This file is pure ASCII on purpose.
REM Chinese chars in .bat cause encoding corruption
REM (GBK vs UTF-8) and break cmd parsing. Keep it English.

title AI Test Platform Server

set "PROJECT_ROOT=%~dp0"
cd /d "%PROJECT_ROOT%"

echo ==========================================
echo   AI Test Platform - One Click Start
echo ==========================================
echo.

REM 1. Find available Python (with pip)
echo [1/5] Checking Python...
set "PYTHON_CMD="

REM Prefer python on PATH
python --version >nul 2>&1
if not errorlevel 1 (
    python -m pip --version >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_CMD=python"
    )
)

REM Fallback: common install locations
if not defined PYTHON_CMD (
    for %%P in (
        "C:\Users\%USERNAME%\AppData\Local\Programs\Python\Python312\python.exe"
        "C:\Users\%USERNAME%\AppData\Local\Programs\Python\Python311\python.exe"
        "C:\Users\%USERNAME%\AppData\Local\Programs\Python\Python310\python.exe"
        "C:\Python312\python.exe"
        "C:\Python311\python.exe"
        "C:\Python310\python.exe"
    ) do (
        if not defined PYTHON_CMD (
            if exist %%P (
                %%P -m pip --version >nul 2>&1
                if not errorlevel 1 (
                    set "PYTHON_CMD=%%P"
                )
            )
        )
    )
)

if not defined PYTHON_CMD (
    echo [ERROR] Python with pip not found.
    echo.
    echo Please install Python 3.10+:
    echo   https://www.python.org/downloads/
    echo Remember to check "Add Python to PATH" during install.
    echo.
    pause
    exit /b 1
)

for /f "tokens=*" %%i in ('!PYTHON_CMD! --version 2^>^&1') do set "PY_VER=%%i"
echo   Found: !PYTHON_CMD!
echo   !PY_VER!
echo.

REM 2. Check dependencies
echo [2/5] Checking dependencies...
!PYTHON_CMD! -c "import fastapi,uvicorn,langchain,langgraph,sqlmodel" >nul 2>&1
if errorlevel 1 (
    echo   First run, installing dependencies...
    echo   Using Tsinghua mirror, may take a few minutes...
    echo.
    !PYTHON_CMD! -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo.
        echo [ERROR] Failed to install dependencies. Run manually:
        echo   !PYTHON_CMD! -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
        echo.
        pause
        exit /b 1
    )
    echo   Dependencies installed.
) else (
    echo   Dependencies OK.
)
echo.

REM 3. Check .env
echo [3/5] Checking .env config...
if not exist ".env" (
    if exist ".env.example" (
        echo   First run, copying .env.example to .env ...
        copy ".env.example" ".env" >nul
        echo   .env created.
        echo.
        echo   ==========================================
        echo   NOTE: Edit .env to set your LLM API Key
        echo   ==========================================
        echo   Without an API Key the app runs in Mock mode.
        echo   Supported LLM: DeepSeek / Qwen / GLM / Kimi
        echo.
        set /p EDIT_ENV="Edit .env now to set API Key? (Y/N): "
        if /i "!EDIT_ENV!"=="Y" (
            notepad ".env"
        ) else (
            echo   Using Mock mode.
        )
    ) else (
        echo [WARN] .env.example not found, using default config.
    )
) else (
    echo   .env exists.
)
echo.

REM 4. Check and free port 8000 if occupied
echo [4/5] Checking port 8000...
set "PORT_BUSY="
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do (
    set "PORT_BUSY=%%a"
    echo   Port 8000 is used by PID %%a, killing it...
    taskkill /PID %%a /F >nul 2>&1
)
if defined PORT_BUSY (
    echo   Port 8000 released.
    timeout /t 1 /nobreak >nul
) else (
    echo   Port 8000 is free.
)
echo.

REM 5. Start server
echo [5/5] Starting server...
echo.
echo ==========================================
echo   Server starting...
echo   Home:    http://localhost:8000
echo   API Doc: http://localhost:8000/docs
echo   Health:  http://localhost:8000/health
echo ==========================================
echo.
echo Press Ctrl+C to stop the server
echo.

REM Open browser after 3 seconds
start "" /min cmd /c "timeout /t 3 /nobreak >nul && start http://localhost:8000"

!PYTHON_CMD! run.py

echo.
echo [INFO] Server stopped. Screenshot this window if you see errors.
pause

endlocal
