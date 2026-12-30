@echo off
setlocal
title FabBoard - ecran mural (ecran de secours local)
chcp 65001 >nul

REM ============================================================
REM  FabBoard - ecran mural (ecran de secours local)
REM  Ouvre l'application en plein ecran (mode kiosque) et affiche une
REM  page de secours locale si le serveur FabLab Suite ne repond pas.
REM  Retour automatique dans l'application des que le serveur repond.
REM  Le poste est relance automatiquement s'il tombe.
REM
REM  Adresse du serveur : modifiez la ligne URL_SERVEUR ci-dessous,
REM  ou passez l'adresse en argument de ce fichier .bat.
REM ============================================================
set "APP=fabboard"
set "URL_SERVEUR=http://servlefchr:5580/"
set "PORT_SECOURS=5589"
set "INTERVALLE=5"
if not "%~1"=="" set "URL_SERVEUR=%~1"

cd /d "%~dp0.."
if not exist "scripts\poste_secours.py" (
    echo [ERREUR] scripts\poste_secours.py introuvable.
    echo Placez ce fichier dans le depot FabLab Suite, dossier FabBoard.
    timeout /t 10 /nobreak >nul
    exit /b 1
)

set "PYTHON_CMD="
where py >nul 2>&1
if not errorlevel 1 set "PYTHON_CMD=py -3"
if defined PYTHON_CMD goto :python_ok
where python >nul 2>&1
if not errorlevel 1 set "PYTHON_CMD=python"
:python_ok
if not defined PYTHON_CMD (
    echo [ERREUR] Python 3 introuvable. Installez Python 3 puis relancez ce fichier.
    timeout /t 10 /nobreak >nul
    exit /b 1
)

REM Boucle de relance : si le poste ou le navigateur tombe, on relance.
:boucle
%PYTHON_CMD% "scripts\poste_secours.py" --app %APP% --url "%URL_SERVEUR%" --port %PORT_SECOURS% --intervalle %INTERVALLE% --kiosque
echo.
echo Le poste de secours s'est arrete. Relance dans 3 secondes...
timeout /t 3 /nobreak >nul
goto boucle
