@echo off
setlocal
if exist "%~dp0..\.venv\Scripts\python.exe" goto local
where py.exe >nul 2>&1
if errorlevel 1 goto python
py -3 -I "%~dp0install.py"
goto done
:python
python -I "%~dp0install.py"
goto done
:local
"%~dp0..\.venv\Scripts\python.exe" -I "%~dp0install.py"
:done
set "code=%errorlevel%"
if not "%code%"=="0" (
    echo Setup failed. Check Python 3.11 or newer and the instructions in README.md.
    pause
)
exit /b %code%
