@echo off
rem EasyPilot Freiflug bauen und installieren (Startmenue, Desktop, C:\Spiele\EasyPilotFreiflug). Per Doppelklick
rem starten - nicht aus der Claude-App: die leitet %APPDATA% (auch das Startmenue) in ihre eigene Kopie um.
rem Nach "git pull" einfach nochmal doppelklicken. Freiflug vorher beenden.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
pause
