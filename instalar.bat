@echo off
chcp 65001 >nul
title GH3Live Audio Converter AI - Instalacion
cd /d "%~dp0"
echo ================================================
echo   GH3Live Audio Converter AI - Instalacion
echo ================================================
echo.

set PY=
where py >nul 2>nul && (
  py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
  if not defined PY py -3.13 -c "import sys" >nul 2>nul && set "PY=py -3.13"
  if not defined PY py -3.11 -c "import sys" >nul 2>nul && set "PY=py -3.11"
)
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo [ERROR] No se encontro Python.
  echo Instala Python 3.12 desde https://www.python.org/downloads/
  echo  ^(marca la casilla "Add python.exe to PATH" al instalar^) y vuelve a ejecutar este archivo.
  pause
  exit /b 1
)
echo Usando: %PY%
%PY% --version

if not exist ".venv\Scripts\python.exe" (
  echo Creando entorno virtual .venv ...
  %PY% -m venv .venv || (echo [ERROR] No se pudo crear el entorno virtual & pause & exit /b 1)
)
echo Instalando dependencias (puede tardar unos minutos la primera vez)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo [ERROR] Fallo la instalacion de dependencias & pause & exit /b 1)

echo.
echo Comprobando que todo funciona (autoprueba)...
".venv\Scripts\python.exe" -m gh3live --selftest
if errorlevel 1 (
  echo [AVISO] La autoprueba no salio bien. Revisa los mensajes de arriba.
) else (
  echo.
  echo ===  Instalacion completa. Abre la app con  ejecutar.bat  ===
)
echo.
echo (Opcional) Para separar instrumentos con IA ejecuta:
echo   .venv\Scripts\python.exe -m pip install -r requirements-ai.txt
pause
