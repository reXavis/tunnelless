@echo off
rem Permanent worker of the compute PC. Run from the repo root (or create a scheduled
rem task "At log on" that launches this .bat).
cd /d "%~dp0.."
call .venv\Scripts\activate.bat
:loop
tunnelless worker --runs runs
echo Worker stopped (%date% %time%). Restarting in 10 s. Ctrl+C to exit.
timeout /t 10
goto loop
