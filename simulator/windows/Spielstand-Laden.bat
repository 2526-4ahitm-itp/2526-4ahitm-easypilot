@echo off
rem Spielstand-ZIP von einem anderen PC uebernehmen: ZIP auf diese Datei ziehen (ohne ZIP: neueste in Dokumente).
rem Es gilt jeweils das Bessere (Bestzeit, Geist, Copium); der alte Stand wird vorher gesichert. Freiflug vorher beenden.
cd /d "%~dp0.."
".venv-win\Scripts\python.exe" -m autopilot.freefly.savegame laden %*
pause
