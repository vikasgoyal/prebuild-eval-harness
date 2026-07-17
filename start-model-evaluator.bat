@echo off
setlocal

cd /d "%~dp0"

if "%AZURE_OPENAI_ENDPOINT%"=="" if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
        if /i "%%A"=="AZURE_OPENAI_ENDPOINT" set "AZURE_OPENAI_ENDPOINT=%%B"
    )
)

if "%AZURE_OPENAI_ENDPOINT%"=="" (
    echo AZURE_OPENAI_ENDPOINT is not set.
    echo Set it to your Azure AI Foundry OpenAI v1 endpoint before starting the app.
    exit /b 1
)

for /f %%P in ('powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique"') do (
    echo Stopping existing app process %%P...
    taskkill /PID %%P /F >nul 2>&1
)

echo Starting Model Evaluation Lab at http://127.0.0.1:8000
".venv\Scripts\python.exe" "prebuild-eval-harness.py"