@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONPATH=%~dp0scripts"

if not defined OPENREEL_MCP_BEARER_TOKEN (
    for /f "delims=" %%T in ('"%~dp003_voice_clone\venv\Scripts\python.exe" -c "import secrets; print(secrets.token_urlsafe(24))"') do set "OPENREEL_MCP_BEARER_TOKEN=%%T"
)

echo ========================================================
echo   OpenReel AI Director - MCP HTTP Server (Local Only)
echo ========================================================
echo Endpoint : http://127.0.0.1:8765/mcp
echo Health   : http://127.0.0.1:8765/health
echo Bearer   : %OPENREEL_MCP_BEARER_TOKEN%
echo.
echo Standalone MCP for trusted local clients only. For ChatGPT use
echo the ChatGPT button at http://127.0.0.1:8000 instead.
echo This standalone server does not use dashboard approvals.
echo ========================================================

"%~dp003_voice_clone\venv\Scripts\python.exe" -m scripts.mcp_server --http --host 127.0.0.1 --port 8765 %*
