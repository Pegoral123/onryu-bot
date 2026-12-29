@echo off
rem Dois cliques. A primeira vez instala e monta o servidor; as outras ligam o bot.
title Onryu Brasil
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1

if exist ".venv\Scripts\python.exe" goto instalar

set "PY="
for %%V in (3.13 3.12 3.14 3.11) do if not defined PY py -%%V -c "pass" >nul 2>&1 && set "PY=py -%%V"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1 && set "PY=python"
if not defined PY goto sem_python
echo Preparando. A primeira vez leva um minuto.
%PY% -m venv .venv
if errorlevel 1 goto falhou

:instalar
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto falhou
".venv\Scripts\python.exe" comecar.py
goto fim

:sem_python
echo Falta o Python 3.11 ou mais novo. Baixa em https://www.python.org/downloads/
echo Na primeira tela, marca "Add python.exe to PATH". Depois abre este arquivo de novo.
goto fim

:falhou
echo Deu erro ao instalar. Confere a internet, apaga a pasta .venv e abre este arquivo de novo.

:fim
echo.
pause
