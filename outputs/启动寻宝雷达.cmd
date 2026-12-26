@echo off
setlocal
cd /d "%~dp0"
set "launcher=%~dp0..\.venv\Scripts\pythonw.exe"
if not exist "%launcher%" set "launcher=%LocalAppData%\Programs\Python\Python314\pythonw.exe"
if not exist "%launcher%" set "launcher=pythonw.exe"
if "%~1"=="" (
    start "" "%launcher%" -B -X utf8 "%~dp0radar.pyw"
    exit /b
)
set "arg1=%~1"
if "%arg1:~0,2%"=="--" (
    start "" "%launcher%" -B -X utf8 "%~dp0radar.pyw" %*
) else (
    start "" "%launcher%" -B -X utf8 "%~dp0radar.pyw" --import-library "%~f1"
)
