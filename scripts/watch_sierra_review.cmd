@echo off
setlocal
cd /d "%~dp0.."
if not defined SIERRA_DATA set "SIERRA_DATA=D:\SierraChart2994\Data"
echo Watching "%SIERRA_DATA%" every 30 seconds. Press Ctrl+C to exit.
".venv\Scripts\python.exe" -m scripts.sierra_review --data "%SIERRA_DATA%" --watch
if errorlevel 1 pause
