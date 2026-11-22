@echo off
rem Spielstand-ZIP von einem anderen PC uebernehmen (fertige .exe): ZIP auf diese Datei ziehen. Freiflug vorher beenden.
cd /d "%~dp0"
Freiflug-Konsole.exe spielstand laden %*
pause
