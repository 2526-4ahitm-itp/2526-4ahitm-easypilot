"""Fernsteuerung/Gamepad unter Windows (und Linux): pygame/SDL-Joystick, Kalibrierung, Vorgaben.

Am Mac bleibt alles wie bisher (pilot.Controller mit autopilot/controller.local.json, RC 3 über hid_mac).
Unter Windows meldet sich die DJI FPV RC 3 per USB als Game-Controller; SDL liest sie direkt.

Welche Achse was ist:
  1. kalibriert (Datei passt zum angesteckten Gerät) -> genau diese Zuordnung
     Kalibrieren:  python -m autopilot.freefly.pad kalibrieren   (bzw. windows/Controller-Kalibrieren.bat)
  2. SDL kennt das Gerät als Gamepad (Xbox, PlayStation …) -> Mode 2: linker Stick Gas (Mitte = halbes Gas) /
     Gieren, rechter Stick Nicken / Rollen
  3. sonst (Fernsteuerung im Joystick-Modus, RC 3) -> Vorgabe X Rollen, Y Nicken, Z Gas, Rx Gieren
     und ein Hinweis im OSD, dass kalibriert werden sollte.

  python -m autopilot.freefly.pad liste         angeschlossene Geräte
  python -m autopilot.freefly.pad kalibrieren   einmal pro Fernsteuerung, speichert plat.controller_file()
  python -m autopilot.freefly.pad test          Live-Werte (wie der Sim sie liest)

Kein pygame-Import auf Modulebene (Tests ohne pygame).
"""
import json
import sys

from . import plat

DJI_VENDOR = "a32c"           # 0x2CA3 little endian, Stelle 8..12 der SDL-GUID


def _bi(axis, invert=False, deadband=0.03):
    lo, hi = (1.0, -1.0) if invert else (-1.0, 1.0)
    return {"axis": axis, "min": lo, "max": hi, "center": 0.0, "deadband": deadband}


def _uni(axis, invert=False):
    lo, hi = (1.0, -1.0) if invert else (-1.0, 1.0)
    return {"axis": axis, "min": lo, "max": hi, "center": 0.0, "unipolar": True}


def gamepad_config(name):
    """Mode 2 auf den SDL-Gamepad-Achsen (0 LX, 1 LY, 2 RX, 3 RY; oben = negativ)."""
    return {"name": name, "kind": "gamepad",
            "axes": {"throttle": _uni(1, invert=True), "yaw": _bi(0, deadband=0.08),
                     "pitch": _bi(3, invert=True, deadband=0.08), "roll": _bi(2, deadband=0.08)},
            "buttons": {}}


def joystick_config(name, n_axes):
    """Fernsteuerung im USB-Joystick-Modus: X Rollen, Y Nicken, Z Gas, Rx Gieren (EdgeTX/DJI-Standard)."""
    if n_axes < 4:
        return None
    return {"name": name, "kind": "guess",
            "axes": {"throttle": _uni(2), "yaw": _bi(3), "pitch": _bi(1), "roll": _bi(0)},
            "buttons": {}}


def is_dji(name, guid=""):
    return "dji" in name.lower() or guid[8:12].lower() == DJI_VENDOR


def load_calibration(path=None):
    try:
        cfg = json.loads((path or plat.controller_file()).read_text(encoding="utf-8"))
        return cfg if isinstance(cfg.get("axes"), dict) and cfg.get("name") else None
    except (OSError, ValueError, AttributeError):
        return None


def choose(devices, calibration):
    """devices: [(index, name, guid, n_axes, gamepad?)] -> (index, config, kalibriert?) oder None.

    Kalibriertes Gerät zuerst, dann eine Fernsteuerung (DJI), dann ein Gamepad, dann der erste Joystick."""
    if not devices:
        return None
    if calibration:
        for d in devices:
            if d[1] == calibration["name"]:
                return d[0], calibration, True
    order = sorted(devices, key=lambda d: (not is_dji(d[1], d[2]), not d[4]))
    for idx, name, guid, n_axes, gamepad in order:
        if gamepad and not is_dji(name, guid):
            return idx, gamepad_config(name), False
        cfg = joystick_config(name, n_axes)
        if cfg:
            return idx, cfg, False
    return None


# ----------------------------------------------------------------------------- mit pygame
def _pygame():
    from ..pilot import _pygame as pg
    return pg()


def _is_gamepad(pg, i):
    try:
        from pygame._sdl2 import controller
        controller.init()
        return bool(controller.is_controller(i))
    except Exception:
        return False


def devices():
    """[(index, name, guid, Achsen, Gamepad?)] ohne virtuelle Pads (vJoy)."""
    from ..pilot import _is_virtual
    pg = _pygame()
    pg.event.pump()
    out = []
    for i in range(pg.joystick.get_count()):
        j = pg.joystick.Joystick(i)
        if _is_virtual(j):
            continue
        guid = j.get_guid() if hasattr(j, "get_guid") else ""
        out.append((i, j.get_name(), guid, j.get_numaxes(), _is_gamepad(pg, i)))
    return out


class GamepadAxes:
    """SDL-Gamecontroller wie ein pygame-Joystick (Achsen -1..1 in SDL-Reihenfolge, Knöpfe)."""

    def __init__(self, index):
        from pygame._sdl2 import controller
        self.c = controller.Controller(index)
        self.j = self.c.as_joystick()

    def get_name(self):
        return self.c.name

    def get_numaxes(self):
        return 6

    def get_axis(self, i):
        return max(-1.0, self.c.get_axis(i) / 32767.0)

    def get_numbuttons(self):
        return 15

    def get_button(self, i):
        return self.c.get_button(i)

    def get_instance_id(self):
        return self.j.get_instance_id()


def open_pad():
    """-> Controller-artiges Objekt (read(), buttons(), name, joy, hint) oder None."""
    from ..pilot import Controller
    found = choose(devices(), load_calibration())
    if found is None:
        raise RuntimeError("kein Controller angeschlossen")
    idx, cfg, calibrated = found
    pg = _pygame()
    if cfg.get("kind") == "gamepad":
        joy = GamepadAxes(idx)
    else:
        joy = pg.joystick.Joystick(idx)
        joy.init()
    c = Controller.__new__(Controller)        # gleiche Achsen-Rechnung wie pilot.Controller, ohne Datei
    c.cfg, c.joy, c.pump, c.name = cfg, joy, pg.event.pump, cfg["name"]
    if is_dji(cfg["name"], joy.get_guid() if hasattr(joy, "get_guid") else ""):
        c.name = "DJI FPV RC 3" if "3" in cfg["name"] else cfg["name"]
    c.hint = None if calibrated or cfg.get("kind") == "gamepad" else \
        "nicht kalibriert: Achsen geraten – Controller-Kalibrieren starten"
    return c


# ----------------------------------------------------------------------------- Kommandozeile
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "liste"
    from .. import pilot
    path = plat.controller_file()
    if cmd in ("liste", "list"):
        ds = devices()
        for i, name, guid, n, gp in ds:
            print(f"{i}: {name}  ({n} Achsen{', Gamepad' if gp else ''}, GUID {guid})")
        if not ds:
            print("kein Controller gefunden (USB-Kabel mit Daten, Fernsteuerung einschalten)")
        cal = load_calibration()
        print(f"Kalibrierung: {path}" + (f" für „{cal['name']}“" if cal else " (keine)"))
    elif cmd in ("kalibrieren", "calibrate"):
        pilot.calibrate(config=path)
        print("\nTest: Sticks bewegen. Gas unten = 0.00, oben = 1.00, rechts / nach vorne = positiv. Ende: Strg+C")
        main(["test"])
    elif cmd == "test":
        import time
        c = open_pad()
        print(c.name + (f"  ({c.hint})" if c.hint else ""))
        try:
            while True:
                t, y, p, r = c.read()
                print(f"\rGas {t:4.2f}  Gieren {y:+5.2f}  Nicken {p:+5.2f}  Rollen {r:+5.2f}   ", end="", flush=True)
                time.sleep(0.05)
        except KeyboardInterrupt:
            print()
    else:
        sys.exit("python -m autopilot.freefly.pad [liste|kalibrieren|test]")


if __name__ == "__main__":
    main()
