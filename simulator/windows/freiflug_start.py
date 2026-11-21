"""Einstieg der .exe (PyInstaller, windows/freiflug.spec) – aus dem Quellcode: python -m autopilot.freefly.

  EasyPilotFreiflug.exe                 Vollbild (F = Fenster), kein Konsolenfenster, Log in %APPDATA%\\EasyPilotFreiflug
  Freiflug-Konsole.exe [Optionen]       dasselbe mit Konsole, z. B. --window, --bench 10, --selftest
  Freiflug-Konsole.exe controller liste|kalibrieren|test   Fernsteuerung (autopilot/freefly/pad.py)
"""
import multiprocessing
import sys


def main():
    multiprocessing.freeze_support()
    args = sys.argv[1:]
    if args and args[0] in ("controller", "kalibrieren"):
        from autopilot.freefly import pad
        return pad.main(args[1:] if args[0] == "controller" else ["kalibrieren"])
    from autopilot.freefly.__main__ import main as sim
    return sim()


if __name__ == "__main__":
    main()
