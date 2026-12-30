@echo off
setlocal
set "VENV=%~dp0.venv"
if not exist "%VENV%\pyvenv.cfg" goto missing
if not exist "%VENV%\Scripts\python.exe" goto missing

"%VENV%\Scripts\python.exe" -I -m anchorlab %*
set "code=%errorlevel%"
if not "%code%"=="0" (
    echo Check the message above. To repair the environment, run setup\setup.bat.
    if "%~1"=="" pause
)
exit /b %code%

:missing
echo AnchorLab is not installed. Run setup\setup.bat first.
if "%~1"=="" pause
exit /b 1
