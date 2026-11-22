# EasyPilot Freiflug in Roblox – Plan (Theorie)

Nur ein Plan, noch kein Code. Gebaut wird auf einem anderen Rechner. Vorbild ist der Freiflug
(`simulator/autopilot/freefly/`): gleiche Steuerung, gleiche Raten, gleiche Kalibrierung.

## Geht das?

Ja, mit einer großen Einschränkung: **Roblox liest keine beliebigen Joysticks.** Es kennt nur Tastatur, Maus,
Touch und Gamepads im Xbox-Format. Die DJI FPV RC 3 meldet sich als normaler Joystick und geht in Roblox deshalb
sehr wahrscheinlich nicht. Xbox-/PlayStation-Controller, Tastatur und Handy gehen gut.

## Werkzeuge

- **Roblox Studio**: Welt bauen, testen, veröffentlichen.
- **VS Code + Rojo** (über `rokit`): Code liegt als normale Dateien in Git, Rojo synchronisiert ihn in Studio.
- Sprache: **Luau** (Lua mit Typen, `--!strict`).

Ordner-Vorschlag:

```
roblox/
  default.project.json      Rojo: src/shared -> ReplicatedStorage, src/client -> StarterPlayerScripts,
                            src/server -> ServerScriptService
  src/shared/Rates.luau      Betaflight-Raten (Stick -> Grad/s)
  src/shared/DronePhysics.luau
  src/shared/Calibration.luau
  src/client/Input.luau      Tastatur / Gamepad / Touch -> vier Werte
  src/client/TouchSticks.luau
  src/client/FpvCamera.luau
  src/client/Main.client.luau
  src/server/Profile.server.luau   DataStore: Einstellungen, Kalibrierung, Bestzeiten
```

## Aufbau

### 1. Eingabe -> vier Werte

Egal welches Gerät, am Ende immer: **Gas 0..1, Gieren / Nicken / Rollen -1..1** (wie `pad.read()` im Freiflug).

| Gerät | Belegung |
|-------|----------|
| Tastatur | wie Freiflug: W/S Gas (langsam hoch/runter zählen), A/D Gieren, Pfeile Nicken/Rollen |
| Gamepad | Mode 2: linker Stick Gieren + Gas, rechter Stick Nicken/Rollen. Linker Stick federt zurück -> Gas auf R2 oder „Mitte = Schweben“ |
| Handy | zwei virtuelle Sticks auf dem Bildschirm, optional Höhenhilfe für Anfänger |

Lesen mit `UserInputService` (`GetGamepadState`, `InputChanged` für `Thumbstick1/2`, `ButtonR2`) und
`ContextActionService` für Tasten; Touch über `InputBegan/Changed/Ended` mit `UserInputType.Touch`.

### 2. Kalibrierung (wie im Freiflug)

So funktioniert sie im Freiflug (`pilot.calibrate`, im Spiel `calib.py`):

1. **Ruhe messen**: Sticks los, Gas unten -> Mitte jeder Achse.
2. **Endlagen messen**: für Gas (nur oben), Gieren, Nicken, Rollen je beide Anschläge. Die noch freie Achse, die
   sich am stärksten bewegt hat, gehört zu dieser Funktion (weniger als 0,3 Ausschlag = nicht gefunden).
3. **Speichern**: Achse, Minimum, Maximum, Mitte; Gas als 0..1, die anderen -1..1 mit kleiner Totzone.

Im Spiel mit Grafik: Fernsteuerung mit zwei Stick-Feldern, ein pulsierender Punkt zeigt, wohin der Stick soll.
Sobald sich eine freie Achse deutlich bewegt hat und die Sticks ruhig stehen, misst das Spiel eine Sekunde
(Balken), dann kommt der nächste Schritt. Am Ende Live-Test, Enter speichert.

Für Roblox reicht für Gamepads meist: Totzone einstellen, Achsen umdrehen, Gas-Modus wählen. Der Ablauf oben
lässt sich trotzdem 1:1 übernehmen (Achsen-Namen statt Nummern: `LX, LY, RX, RY, L2, R2`).

### 3. Physik selbst rechnen

Nicht die Roblox-Physik nehmen, sondern die Drohne auf dem Client selbst bewegen:

- Sticks geben **Drehraten** vor (Acro), Betaflight-Formel wie im Freiflug:
  `rate = 200 * rcRate * stick`, mit Super-Rate `rate *= 1 / (1 - |stick| * superRate)`;
  Freiflug-Werte `rc_rate 0.87, expo 0, super_rate 0.71`.
- Gas schiebt entlang der **Hochachse** der Drohne (leicht progressiv, Schub/Gewicht etwa 6:1), dazu Schwerkraft
  und Luftwiderstand (linear + quadratisch).
- **Feste Schrittweite** (z. B. 240 pro Sekunde, mehrere Schritte pro Frame in `RunService.RenderStepped`),
  dann `CFrame` der Drohne setzen.
- Intern in **Metern** rechnen, erst beim Anzeigen in Studs umrechnen (1 Stud ≈ 0,28 m).
- Erst scharf, wenn das Gas einmal ganz unten war (wie im Freiflug).

Werte am besten aus `physics.py` / `drone.json` übernehmen, dann fühlt es sich gleich an.

### 4. Kollision

Pro Physik-Schritt `workspace:Blockcast` (oder `Raycast`) von alter zu neuer Position, mit `RaycastParams`, die
die eigene Drohne ausschließen. Treffer = Absturz -> Countdown -> Neustart.

### 5. FPV-Kamera

`Camera.CameraType = Scriptable`, jeden Frame an die Drohne setzen, um den Uptilt nach oben gekippt;
Sichtfeld über `FieldOfView` (Roblox misst vertikal, Freiflug 135° horizontal umrechnen).

### 6. Speichern über den Server

`DataStoreService` pro Spieler: Einstellungen, Kalibrierung, Bestzeiten, Geist (gepackt). Hängt am Roblox-Konto,
nicht am PC – das Problem „auf dem anderen PC ist alles weg“ gibt es dort nicht. Client schickt per
`RemoteEvent`, Server prüft (Rundenzeit plausibel?) und speichert.

### 7. Mehrspieler (später)

Erst nur lokal fliegen. Dann schickt jeder Client seine Lage ca. 15x pro Sekunde an den Server, die anderen
zeigen sie geglättet (interpoliert) an – wie der Geist im Freiflug.

## Reihenfolge

1. Flache Welt, eine Drohne, nur Tastatur: Physik + FPV-Kamera. Ziel: fliegt sich gut. (Dauert am längsten.)
2. Gamepad und Handy-Sticks.
3. Tore, Rundenzeit, Bestzeit im DataStore.
4. Menü: Raten, Uptilt, Sichtfeld, Kalibrierung mit Grafik.
5. Geist der Bestzeit, Geist-Wiedergabe, später Mehrspieler.
