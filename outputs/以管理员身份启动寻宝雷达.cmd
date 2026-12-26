@echo off
setlocal
net session >nul 2>&1
if %errorlevel% neq 0 (
    set "target=%~dp0启动寻宝雷达.cmd"
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath $env:target -Verb RunAs"
    ) else (
        set "passargs=%*"
        powershell -NoProfile -Command "Start-Process -FilePath $env:target -ArgumentList $env:passargs -Verb RunAs"
    )
    exit /b
)
call "%~dp0启动寻宝雷达.cmd" %*
