@echo off
rem Bestzeiten, Geister, Copium, Einstellungen und Kalibrierung als ZIP sichern (Dokumente\Freiflug-Spielstand-....zip).
rem Auf den anderen PC mitnehmen (USB-Stick, Mail, Cloud) und dort Spielstand-Laden.bat nutzen.
cd /d "%~dp0.."
".venv-win\Scripts\python.exe" -m autopilot.freefly.savegame sichern %*
pause
