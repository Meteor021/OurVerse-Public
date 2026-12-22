@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
cd /d "%~dp0"
"%~dp0runtime\python.exe" -X utf8 "%~dp0ourverse.py" serve --open
if errorlevel 1 (
 echo.
 echo OurVerse could not start. Please keep this window open to view the error.
 pause
 exit /b 1
)
exit /b 0
