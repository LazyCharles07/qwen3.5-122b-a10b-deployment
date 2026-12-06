@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0ops\check-network.ps1" -Label current-network
echo.
echo Test finished. The report path is printed above.
pause
