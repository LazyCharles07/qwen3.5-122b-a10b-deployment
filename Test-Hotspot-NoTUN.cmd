@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0ops\check-network.ps1" -Label hotspot-no-tun
echo.
echo Test finished. The report path is printed above.
pause
