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
echo De dung voi ChatGPT Web/Plus, hay tro OpenAI Secure MCP Tunnel
echo toi http://127.0.0.1:8765 va nhap Bearer Token o tren.
echo Dong cua so nay hoac nhan Ctrl+C khi khong dung nua.
echo ========================================================

"%~dp003_voice_clone\venv\Scripts\python.exe" -m scripts.mcp_server --http --host 127.0.0.1 --port 8765 %*
