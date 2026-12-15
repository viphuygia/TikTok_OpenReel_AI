@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONPATH=%~dp0scripts"
"%~dp003_voice_clone\venv\Scripts\python.exe" -m scripts.mcp_server --stdio %*
