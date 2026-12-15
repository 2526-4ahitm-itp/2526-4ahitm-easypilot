# CLAUDE.md – EasyPilot Freiflug auf Simons Windows-PC

Anweisungen für eine Claude-Code-Instanz, die auf Windows den Freiflug-Sim einrichtet, startet oder Fehler sucht.
Spieler-Doku: `README-FREIFLUG.md` im Repo-Wurzelverzeichnis. Code: `simulator/autopilot/freefly/`.

## Regeln

- **Repo:** Schul-Repo `https://github.com/2526-4ahitm-itp/2526-4ahitm-easypilot` (Remote `origin`), Änderungen
  per Branch + Pull Request. Simons privates Repo `SimonnEder/easypilot-freiflug` (Remote `privat`) ist der alte Stand.
- **Der Mac ist der Haupt-Entwicklungsrechner.** Auf Windows nur einrichten, spielen, Fehler finden. Fixes
  möglichst klein halten, nicht committen/pushen ohne Simons ausdrückliches Ja; Windows-spezifisches gehört nach
  `autopilot/freefly/plat.py` (Pfade, Prozesse, Neustart) bzw. `autopilot/freefly/pad.py` (Controller).
  Mac-Verhalten darf sich nicht ändern.
- **Spiel zum Spielen nie aus der Claude-Desktop-App starten:** die App ist ein MSIX-Paket, alles was sie startet
  schreibt `%APPDATA%` nach `%LOCALAPPDATA%\Packages\Claude_…\LocalCache\Roaming\` um. Ein so gestarteter Sim
  speichert Einstellungen/Bestzeiten dort, und der über Startmenü/Desktop gestartete findet sie nicht. Simon startet
  selbst (Verknüpfung, `Freiflug.bat`); Testläufe mit `--bench` sind egal (speichern nichts).
- Simons laufenden Sim nie beenden. Testläufe immer mit `--bench N` (dann unsichtbar, wenn sein Sim läuft,
  und ohne Speichern von Einstellungen). Keine Prozesse per Name killen (`taskkill /IM python.exe` trifft alles).
- Nicht am Liftoff-Autopiloten (`autopilot/*.py` außerhalb von `freefly/`) weiterbauen.
- Tests müssen grün bleiben: `python -m unittest discover -s autopilot/tests -t .` (aus `simulator/`).

## Setup Schritt für Schritt

1. **Git:** `winget install Git.Git` (falls fehlt). Klonen bzw. aktualisieren:
   ```powershell
   git clone https://github.com/2526-4ahitm-itp/2526-4ahitm-easypilot.git $HOME\easypilot   # erstes Mal
   cd $HOME\easypilot; git pull                                                              # danach
   ```
   Anmeldung über Git Credential Manager (Browser) oder `gh auth login`.
2. **Python 3.12 oder 3.11:** `winget install Python.Python.3.12` (3.13 geht auch). Prüfen: `py -3.12 --version`.
3. **Einrichten:** `cd simulator; powershell -ExecutionPolicy Bypass -File windows\setup.ps1 -NoPause`
   → `.venv-win`, Pakete aus `requirements-freiflug.txt` (numpy, pygame 2.6.1, moderngl, opencv-headless; kein torch),
   Selbsttest, Controller-Liste.
4. **Starten:** `windows\Freiflug.bat` (Vollbild, pythonw ohne Konsole) oder zum Prüfen
   `.venv-win\Scripts\python.exe -m autopilot.freefly --window --bench 10 --autopilot --line --shot test.png`.
   Ohne Fenster: `.venv-win\Scripts\python.exe -m autopilot.freefly --selftest`.
5. **Controller prüfen:** `.venv-win\Scripts\python.exe -m autopilot.freefly.pad liste` und `... pad test`;
   kalibrieren mit `windows\Controller-Kalibrieren.bat` oder im Spiel (Menü „Fernsteuerung kalibrieren …“,
   `autopilot/freefly/calib.py`, Bild: `FREEFLY_CALIB=1 … --bench 4 --shot x.png`) – Sticks bewegen muss Simon selbst.

## Wo liegt was (Windows)

| Was | Ort |
|-----|-----|
| Einstellungen, Bestzeiten | `%APPDATA%\EasyPilotFreiflug\freefly.local.json` |
| Geister, Copium | `%APPDATA%\EasyPilotFreiflug\ghosts\` |
| Controller-Kalibrierung | `%APPDATA%\EasyPilotFreiflug\controller.local.json` |
| Log (exe / Freiflug.bat) | `%APPDATA%\EasyPilotFreiflug\freiflug.log` |
| anderer Ort (Tests) | Umgebungsvariable `FREEFLY_DATA=<Ordner>` |
| Spielstand mitnehmen | `windows\Spielstand-Sichern.bat` / `Spielstand-Laden.bat` (`autopilot/freefly/savegame.py`; Laden nimmt das Bessere, sichert vorher nach `sicherungen\`, verweigert bei laufendem Sim) |

## .exe

- Gebaut von GitHub Actions (`.github/workflows/windows-exe.yml`) bei Push auf `main` des privaten Repos (im Schul-Repo nur von Hand),
  bei Tags `v*` (dann auch Release-ZIP) und von Hand (Actions → Run workflow).
- Lokal bauen: `cd simulator; .venv-win\Scripts\pip install pyinstaller; .venv-win\Scripts\pyinstaller --noconfirm windows\freiflug.spec`
  → `simulator\dist\EasyPilotFreiflug\` mit `EasyPilotFreiflug.exe` (ohne Konsole) und `Freiflug-Konsole.exe`.
- Installieren mit Icon und Verknüpfungen: `windows\Installieren.bat` → `install.ps1` (baut, kopiert nach
  `C:\Spiele\EasyPilotFreiflug`, Startmenü-Ordner + Desktop). Simon doppelklickt das selbst: aus der Claude-App
  landet der Startmenü-Ordner (liegt in `%APPDATA%`) nur in der Paket-Kopie. Icon: `windows\freiflug.ico` (exe) und `autopilot/freefly/icon.png` (Fenster, `plat.window_icon`).
- Prüfen: `Freiflug-Konsole.exe --selftest`, `Freiflug-Konsole.exe --window --bench 8`, `Freiflug-Konsole.exe controller liste`.

## Typische Fehler

- **„OpenGL 3.3 ist nicht verfügbar“ / `Couldn't find matching GLX/WGL pixel format`:** Grafiktreiber vom
  Hersteller installieren (nicht nur Windows Update). Über RDP gibt es nur OpenGL 1.1 → am PC selbst testen.
  Notlösung zum Testen ohne GPU: Mesa (`pal1000/mesa-dist-win`, `x64\*.dll` neben `python.exe` bzw. die .exe,
  `GALLIUM_DRIVER=llvmpipe`) – langsam, nur für Tests.
- **Kantenglättung nicht unterstützt:** der Sim versucht es automatisch ohne (Meldung „versuche ohne“).
- **Joystick nicht erkannt:** USB-Datenkabel, RC 3 vorher einschalten, `joy.cpl` zeigt das Gerät?
  `pad liste` zeigt Name/GUID; DJI = GUID mit `a32c` an Stelle 8–12. Achsen falsch → kalibrieren.
  Steam kann Controller abfangen (Steam Input) → Steam schließen oder für das Spiel deaktivieren.
- **Kein Ton:** Standard-Ausgabegerät prüfen; `SDL_AUDIODRIVER` darf nicht `dummy` sein (das setzt nur `--bench`).
  Mit `FREEFLY_TON=0` startet der Sim ganz ohne Ton.
- **Vollbild unscharf / falsche Größe:** plat.py setzt `SDL_WINDOWS_DPI_AWARENESS=permonitorv2`; sonst F drücken
  (Fenster 1600×900).
- **Neustart mit F öffnet unsichtbares Fenster:** darf nicht passieren (`FREEFLY_RELAUNCH_FROM`, plat.py); sonst melden.
- **SmartScreen blockiert die .exe:** „Weitere Informationen → Trotzdem ausführen“.
