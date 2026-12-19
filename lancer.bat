@echo off
set ROOT=%~dp0
if not exist "%ROOT%.venv\Scripts\python.exe" (
  echo Environnement absent. Depuis ce dossier :
  echo   python -m venv .venv
  echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
  exit /b 1
)
"%ROOT%.venv\Scripts\python.exe" "%ROOT%lancer.py"
