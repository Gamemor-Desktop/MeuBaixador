@echo off
setlocal
cd /d "%~dp0"
echo Instalando dependencias e o PyInstaller...
python -m pip install -r requirements.txt pyinstaller --quiet --disable-pip-version-check
if errorlevel 1 (
    echo Falha ao instalar as dependencias.
    pause
    exit /b 1
)
echo Gerando o executavel (leva alguns minutos)...
python -m PyInstaller --noconfirm --onefile --noconsole --name MeuBaixadorYT --icon assets\icone.ico --add-data "assets;assets" --collect-all tkinterdnd2 --collect-all customtkinter --exclude-module yt_dlp --exclude-module imageio_ffmpeg --exclude-module deno meubaixadoryt.py
if errorlevel 1 (
    echo Falha ao gerar o executavel.
    pause
    exit /b 1
)
if not exist "dist\MeuBaixadorYT.exe" (
    echo O PyInstaller terminou, mas o dist\MeuBaixadorYT.exe nao apareceu.
    pause
    exit /b 1
)
echo.
echo Pronto: dist\MeuBaixadorYT.exe
echo Na primeira vez que abrir, ele baixa o motor (yt-dlp, Deno e ffmpeg) para a pasta "motor".
pause
