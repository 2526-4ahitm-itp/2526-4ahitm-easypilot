@echo off
rem Fernsteuerung (DJI FPV RC 3) oder Gamepad einmal kalibrieren. Speichert %APPDATA%\EasyPilotFreiflug\controller.local.json
cd /d "%~dp0.."
".venv-win\Scripts\python.exe" -m autopilot.freefly.pad liste
echo.
".venv-win\Scripts\python.exe" -m autopilot.freefly.pad kalibrieren
pause
