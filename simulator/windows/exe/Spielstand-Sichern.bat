@echo off
rem Bestzeiten, Geister, Copium, Einstellungen und Kalibrierung als ZIP sichern (fertige .exe).
cd /d "%~dp0"
Freiflug-Konsole.exe spielstand sichern %*
pause
