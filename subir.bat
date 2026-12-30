@echo off
rem Dois cliques. Sobe o bot pra Discloud, pra ele ficar ligado sem este PC.
title Onryu Brasil - Discloud
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1

if not exist ".venv\Scripts\python.exe" goto sem_venv
".venv\Scripts\python.exe" subir.py
goto fim

:sem_venv
echo Abre o onryu.bat primeiro. Ele instala o que precisa e cria o bot.

:fim
echo.
pause
