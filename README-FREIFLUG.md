# EasyPilot Freiflug – spielen (Windows und Mac)

Eigener FPV-Drohnen-Simulator: Rennen durch Tore, Checkpoint-Rennen mit Copium-Timer, Bomben, Ringe,
Paket, Freestyle, mehrere Autopiloten. Code: `simulator/autopilot/freefly/`.

## Schnellstart Windows

Voraussetzung: Git und Python 3.12 (falls nicht da: `winget install Git.Git` und
`winget install Python.Python.3.12`, danach ein neues PowerShell-Fenster öffnen).

```powershell
git clone https://github.com/2526-4ahitm-itp/2526-4ahitm-easypilot.git
cd 2526-4ahitm-easypilot\simulator
powershell -ExecutionPolicy Bypass -File windows\setup.ps1
```

Danach im Explorer **`simulator\windows\Freiflug.bat`** doppelklicken (Vollbild, Taste F = Fenster).
Fernsteuerung einmal mit **`simulator\windows\Controller-Kalibrieren.bat`** einrichten.
Details zu allen Wegen stehen in den Abschnitten unten.

## 1. Spielen mit der fertigen .exe (Windows, am einfachsten)

1. Im Repo unter **Actions → „Freiflug Windows-EXE“** den neuesten grünen Lauf öffnen
   (im Schul-Repo wird er von Hand mit *Run workflow* gestartet) und das
   Artifact **EasyPilotFreiflug-windows** herunterladen
   (bei Versionen mit Tag `v…` liegt das ZIP auch unter **Releases**).
2. ZIP entpacken, z. B. nach `C:\Spiele\EasyPilotFreiflug\`.
3. **`EasyPilotFreiflug.exe`** doppelklicken → Vollbild. `Freiflug-Fenster.bat` startet im Fenster.
   Windows-SmartScreen („Der Computer wurde geschützt“): *Weitere Informationen → Trotzdem ausführen*
   (das Programm ist nicht signiert).
4. Fernsteuerung einmal kalibrieren: **`Controller-Kalibrieren.bat`** (siehe Abschnitt 4).

Einstellungen, Bestzeiten, Geister und die Kalibrierung liegen in `%APPDATA%\EasyPilotFreiflug\`
und bleiben beim Austausch der .exe erhalten. Auf einen anderen PC mitnehmen: **`Spielstand-Sichern.bat`**
schreibt `Dokumente\Freiflug-Spielstand-<Datum>.zip`; dort die ZIP auf **`Spielstand-Laden.bat`** ziehen (Freiflug
vorher beenden). Beim Laden gilt jeweils das Bessere (Bestzeit, Geist, Copium-Abschnitt), der alte Stand landet
vorher in `sicherungen\`. Aus dem Quellcode: `simulator\windows\Spielstand-*.bat` bzw. `python -m autopilot.freefly.savegame`. Fehler stehen in `%APPDATA%\EasyPilotFreiflug\freiflug.log`;
`Freiflug-Konsole.exe` zeigt sie direkt an.

## 2. Spielen aus dem Quellcode (Windows)

Einmal:

```powershell
git clone https://github.com/2526-4ahitm-itp/2526-4ahitm-easypilot.git
cd 2526-4ahitm-easypilot\simulator
powershell -ExecutionPolicy Bypass -File windows\setup.ps1
```

`setup.ps1` sucht Python 3.12/3.11 (sonst Hinweis: `winget install Python.Python.3.12`), legt
`simulator\.venv-win` an, installiert `requirements-freiflug.txt` (ohne torch) und macht einen Selbsttest.

Starten: **`simulator\windows\Freiflug.bat`** doppelklicken (Vollbild, F = Fenster).
Mit Konsole/Fehlermeldungen: `Freiflug-Konsole.bat --window`.
Aktualisieren: `git pull`, danach bei geänderten Paketen `setup.ps1` nochmal.

Als richtiges Programm mit Icon (Startmenü „EasyPilot Freiflug“, Desktop-Verknüpfung, eigene .exe in
`C:\Spiele\EasyPilotFreiflug`): **`simulator\windows\Installieren.bat`** doppelklicken. Nach `git pull`
einfach nochmal. An die Taskleiste: Spiel starten, Rechtsklick aufs Icon → „An Taskleiste anheften“.

Am Mac wie bisher: `simulator/mac/Sim-Fliegen.command` bzw. `python -m autopilot.freefly` aus `simulator/`.

## 3. Steuerung

| Taste | Wirkung |
|-------|---------|
| W / S | Gas mehr / weniger |
| A / D | Gieren links / rechts |
| Pfeile ↑ ↓ | Nicken vor / zurück |
| Pfeile ← → | Rollen links / rechts |
| Esc | Menü (dort Pfeile + Enter oder Maus) |
| Alt+Tab / Fenster verlassen | Pause (Menü geht auf) |
| R / Leertaste / Knopf an der Fernsteuerung | Neustart |
| C / Backspace | Checkpoint-Rennen: zurück ans letzte Tor |
| F | Vollbild ↔ Fenster |
| M | Spielmodus weiter (Rennen, Checkpoint, Bomben, Ringe, Paket, Freestyle) |
| B | Bomben-Modus |
| G | Geist der Bestzeit an/aus |
| V | Geist-Wiedergabe: Bestzeit-Runde aus Sicht des Geists (nochmal V oder R = selbst fliegen) |
| P | Autopilot an/aus |
| T | Steuerung: Automatisch / Fernsteuerung / Tastatur |
| H | Anzeige (OSD) |
| O | Lageanzeige |
| L | Kamera-Look (Sauber / Digital / Analog) |
| N | Ton an/aus |
| K | KI-Einblendungen |
| Z | Zerstörung zurücksetzen |

Nach Start und Absturz ist die Drohne erst scharf, wenn das Gas ganz unten war.

Autopilot-Modi „Neuronales Netz“ und „KI-Showcase“ brauchen torch und das Netz-Modell (nur am Mac).
In der .exe und in der schlanken Installation werden sie im Menü übersprungen („· ohne KI“).
Optional unter Windows: `setup.ps1 -KI` installiert torch, dann `simulator\autopilot\models\freefly_nn\best.pt`
vom Mac kopieren.

## 4. Controller unter Windows (DJI FPV RC 3 und Gamepads)

- **DJI FPV RC 3:** einschalten, per USB-C-Datenkabel anstecken. Windows erkennt sie als Game-Controller
  (Systemsteuerung → „USB-Gamecontroller einrichten“ / `joy.cpl` zeigt sie an). Der Sim liest sie über SDL,
  ohne Zusatztreiber.
- **Kalibrieren im Spiel (einfachste Variante):** Esc → „Fernsteuerung kalibrieren …“. Die Grafik zeigt, wohin
  die Sticks sollen; ruhig halten, dann misst das Spiel automatisch (Balken). Am Ende Live-Test, Enter speichert,
  R = nochmal, Esc = abbrechen.
- **Kalibrieren in der Konsole (einmal pro Gerät):** `Controller-Kalibrieren.bat` (exe-Ordner) bzw.
  `simulator\windows\Controller-Kalibrieren.bat`. Den Anweisungen folgen: Sticks loslassen, Gas ganz unten,
  dann Gas oben, Gieren links/rechts, Nicken zurück/vor, Rollen links/rechts. Danach laufen die Werte live
  mit (Gas unten 0.00, oben 1.00, rechts/vor positiv); Strg+C beendet.
  Gespeichert in `%APPDATA%\EasyPilotFreiflug\controller.local.json`.
- **Ohne Kalibrierung:** Xbox-/PlayStation-Gamepads gehen sofort (Mode 2: linker Stick Gas/Gieren,
  Stick-Mitte = halbes Gas; rechter Stick Nicken/Rollen). Bei Fernsteuerungen rät der Sim die Achsen
  (X Rollen, Y Nicken, Z Gas, Rx Gieren) und zeigt „nicht kalibriert“ an.
- Fernsteuerung darf auch später angesteckt werden; Taste T schaltet zwischen Fernsteuerung und Tastatur.
- Geräte anzeigen: `Freiflug-Konsole.exe controller liste` bzw. `python -m autopilot.freefly.pad liste`.

## 5. Probleme

| Meldung / Problem | Lösung |
|-------------------|--------|
| „OpenGL 3.3 ist nicht verfügbar“ | Grafiktreiber direkt von NVIDIA/AMD/Intel installieren. Über Remotedesktop oder in einer VM geht OpenGL meist nicht. |
| Fenster bleibt schwarz / stürzt beim Start ab | `Freiflug-Konsole.exe --window` starten und die Meldung lesen; Log in `%APPDATA%\EasyPilotFreiflug\freiflug.log`. |
| Fernsteuerung wird nicht erkannt | Datenkabel (kein reines Ladekabel), RC einschalten, anderen USB-Port probieren; `controller liste` prüfen; im Spiel T drücken. |
| Achsen vertauscht / falsche Richtung | `Controller-Kalibrieren.bat` |
| Kein Ton | Standard-Ausgabegerät in Windows prüfen; Taste N; Menü „Ton …“. Ohne Audiogerät läuft der Sim stumm weiter. |
| Ruckeln | Menü „Kamera & Grafik …“ → Grafik „Schnell“, Sichtweite kleiner. |
