@echo off
rem EasyPilot Freiflug starten (Doppelklick). Vollbild; im Spiel F = Fenster, Esc = Menue.
rem Zusaetzliche Optionen werden durchgereicht, z. B.:  Freiflug.bat --window   oder   Freiflug.bat --keyboard
cd /d "%~dp0.."
if not exist ".venv-win\Scripts\pythonw.exe" (
  echo Noch nicht eingerichtet. Bitte zuerst windows\setup.ps1 ausfuehren:
  echo   Rechtsklick auf setup.ps1 - "Mit PowerShell ausfuehren"
  pause
  exit /b 1
)
rem pythonw: kein Konsolenfenster hinter dem Spiel. Fehler stehen in %APPDATA%\EasyPilotFreiflug\freiflug.log
start "" ".venv-win\Scripts\pythonw.exe" -m autopilot.freefly %*
