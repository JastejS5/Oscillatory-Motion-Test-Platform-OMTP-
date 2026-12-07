@echo off
REM S6: home, wall step 0 to +35 mm, wall step 0 to -35 mm, back to centre.
REM Preflight checks the firmware wall limits only (no --params), as requested 2026-12-06.
cd /d "%~dp0"
py -3.14 omtp_cli.py --port auto --tag session=S6 --tag "note=wall steps +35/-35 mm" "home relax=5; step 0 35 speed=1000 accel=15000 record=7; step 0 -35 speed=1000 accel=10000 record=7; goto 0"
echo.
echo Exit code: %ERRORLEVEL%
pause
