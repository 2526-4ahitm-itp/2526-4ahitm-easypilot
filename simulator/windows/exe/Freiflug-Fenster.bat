@echo off
rem EasyPilot Freiflug im Fenster (1600x900) statt Vollbild. Im Spiel wechselt F jederzeit.
cd /d "%~dp0"
start "" EasyPilotFreiflug.exe --window --size 1600x900
