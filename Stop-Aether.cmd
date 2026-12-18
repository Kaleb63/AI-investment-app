@echo off
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0Stop-App.ps1"
set "stopExitCode=%errorlevel%"
if not "%stopExitCode%"=="0" (
    echo.
    echo Aether could not stop cleanly. Press any key to close this window.
    pause >nul
)
exit /b %stopExitCode%
