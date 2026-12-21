@echo off
rem Abre RIANO SHIELD en este equipo: servidor del escudo (8020) + web (3020) + navegador.
cd /d "%~dp0"
start "Escudo (API)" /min cmd /c ".venv\Scripts\python -m uvicorn --app-dir backend shield.api:app --port 8020"
start "Escudo (web)" /min cmd /c "npm --prefix web run dev"
timeout /t 8 /nobreak >nul
start "" http://localhost:3020
