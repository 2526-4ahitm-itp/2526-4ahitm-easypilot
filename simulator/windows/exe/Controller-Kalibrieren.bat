@echo off
rem Fernsteuerung (DJI FPV RC 3) oder Gamepad einmal kalibrieren (fertige .exe).
rem Speichert %APPDATA%\EasyPilotFreiflug\controller.local.json
cd /d "%~dp0"
Freiflug-Konsole.exe controller liste
echo.
Freiflug-Konsole.exe controller kalibrieren
pause
