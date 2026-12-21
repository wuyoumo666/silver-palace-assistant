@echo off
cd /d "%~dp0"
start "" "%LocalAppData%\Programs\Python\Python314\pythonw.exe" -B "%~dp0radar.pyw"
