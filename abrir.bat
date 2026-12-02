@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto :deps

echo Primeira execucao: preparando o ambiente (leva 1-2 minutos)...
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY (
    echo.
    echo Python nao encontrado. Instale pelo python.org marcando "Add python.exe to PATH",
    echo ou pelo comando:  winget install Python.Python.3.12
    echo.
    pause
    exit /b 1
)
%PY% -m venv .venv || goto :erro
".venv\Scripts\python.exe" -m pip install --upgrade pip -q --disable-pip-version-check

:deps
echo Verificando bibliotecas (so demora na primeira vez)...
".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-motor.txt -q --disable-pip-version-check || goto :erro
start "" ".venv\Scripts\pythonw.exe" "%~dp0meubaixadoryt.py"
exit /b 0

:erro
echo.
echo Nao consegui instalar as bibliotecas. Veja as mensagens acima.
pause
exit /b 1
