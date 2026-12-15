@echo off
rem Wie Freiflug.bat, aber mit Konsole (Fehlermeldungen sichtbar). Beispiel: Freiflug-Konsole.bat --window
cd /d "%~dp0.."
".venv-win\Scripts\python.exe" -m autopilot.freefly %*
echo.
echo Sim beendet (Fehler stehen oben).
pause
