@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
"%~dp0runtime\python.exe" "%~dp0ourverse.py" %*
exit /b %errorlevel%
