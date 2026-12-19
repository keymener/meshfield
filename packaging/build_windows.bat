@echo off
setlocal EnableExtensions
REM Construit dist\MeshField\MeshField.exe (one-folder PyInstaller).
REM Pas d'installeur Inno Setup dans ce depot — l'exe suffit.

cd /d "%~dp0.." || exit /b 1
set "ROOT=%CD%"

if not exist "%ROOT%\.venv\Scripts\python.exe" (
  echo Environnement absent. Depuis la racine du depot :
  echo   python -m venv .venv
  echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
  exit /b 1
)

set "PY=%ROOT%\.venv\Scripts\python.exe"
"%PY%" -m pip install -q "pyinstaller>=6.0"
if errorlevel 1 exit /b 1

if exist "%ROOT%\dist\MeshField" rmdir /s /q "%ROOT%\dist\MeshField"
if exist "%ROOT%\packaging\work" rmdir /s /q "%ROOT%\packaging\work"

"%PY%" -m PyInstaller --noconfirm --clean ^
  --distpath "%ROOT%\dist" ^
  --workpath "%ROOT%\packaging\work" ^
  "%ROOT%\packaging\meshfield.spec"
if errorlevel 1 exit /b 1

echo.
echo OK — lance :
echo   %ROOT%\dist\MeshField\MeshField.exe
exit /b 0
