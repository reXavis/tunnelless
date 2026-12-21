@echo off
rem Web GUI at http://localhost:8080 (needs a user: tunnelless user add <name>). Remote access: docs\deployment.md.
cd /d "%~dp0.."
call .venv\Scripts\activate.bat
start "" http://localhost:8080
tunnelless gui --runs runs
