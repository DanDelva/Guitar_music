@echo off
chcp 65001 >nul
rem Genera el ejecutable de Windows en dist\GH3Live Audio Converter AI\
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecuta instalar.bat
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean scripts\gh3live.spec || (echo [ERROR] PyInstaller fallo & pause & exit /b 1)
echo.
echo Probando el ejecutable...
start /wait "" "dist\GH3Live Audio Converter AI\GH3Live Audio Converter AI.exe" --selftest
type "%APPDATA%\GH3LiveConverter\selftest.log"
echo.
echo Listo: dist\GH3Live Audio Converter AI\GH3Live Audio Converter AI.exe
echo Puedes copiar toda esa carpeta a otra PC con Windows (no necesita Python).
pause
