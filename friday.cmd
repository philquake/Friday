@echo off
rem Starts Friday without a console window when run through friday.vbs. Run start.cmd once first to install.
cd /d "%~dp0"
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not exist logs mkdir logs
"%PY%" main.py --ui > logs\launch.log 2>&1
