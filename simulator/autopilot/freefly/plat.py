"""Plattform-Weiche für den Freiflug: alles, was am Mac anders ist als unter Windows, an einer Stelle.

Mac (Hauptrechner, Verhalten unverändert):
  Einstellungen  autopilot/freefly.local.json, Geister models/freefly_ghosts, Controller autopilot/controller.local.json
  Video-Treiber  SDL "cocoa", zweiter Sim per pgrep erkannt, Neustart (F) per os.execv
Windows (Simons Spiele-PC, Quellcode oder .exe):
  Daten          %APPDATA%\\EasyPilotFreiflug\\ (Einstellungen, Bestzeiten, Geister, Controller-Kalibrierung, Log)
  Video-Treiber  SDL-Standard (windows), DPI-bewusst (Vollbild in echter Auflösung)
  zweiter Sim    über die Prozessliste (PowerShell/CIM), Neustart (F) startet einen neuen Prozess
FREEFLY_DATA=<Ordner> legt die Daten überall woanders hin (Tests, zweiter Spielstand).

Kein pygame-Import auf Modulebene: die Unit-Tests laufen in CI ohne pygame.
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent          # simulator/autopilot (in der .exe: _internal/autopilot)
APP = "EasyPilotFreiflug"


def is_mac():
    return sys.platform == "darwin"


def is_windows():
    return sys.platform == "win32"


ICON = PKG / "freefly" / "icon.png"                  # Drohne aus dem EasyPilot-Logo (windows/freiflug.ico für die .exe)


def window_icon(pygame):
    """Windows: Fenster-Icon setzen und eigene Taskleisten-Gruppe, damit nicht das Python-Icon erscheint."""
    if not is_windows():
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("EasyPilot.Freiflug")
    except (AttributeError, OSError):
        pass
    try:
        pygame.display.set_icon(pygame.image.load(str(ICON)))
    except Exception:                                  # Icon fehlt: Spiel startet trotzdem
        pass


def frozen():
    """Läuft als .exe (PyInstaller)?"""
    return bool(getattr(sys, "frozen", False))


# ----------------------------------------------------------------------------- Ordner und Dateien
def data_dir():
    """Wo Einstellungen, Bestzeiten, Geister und die Controller-Kalibrierung liegen."""
    env = os.environ.get("FREEFLY_DATA")
    if env:
        d = Path(env)
    elif is_windows():
        d = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")) / APP
    else:
        return PKG                                     # Mac/Linux: wie bisher im Repo (nichts anlegen)
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def settings_file():
    return data_dir() / "freefly.local.json"


def ghost_dir():
    """Geister der Bestzeit (modes.py). Mac: models/freefly_ghosts wie bisher."""
    if os.environ.get("FREEFLY_DATA") or is_windows():
        return data_dir() / "ghosts"
    return PKG / "models" / "freefly_ghosts"


def controller_file():
    """Kalibrierung der Fernsteuerung. Mac: dieselbe Datei wie Studio/Liftoff (pilot.CONFIG)."""
    return data_dir() / "controller.local.json"


def log_file():
    return data_dir() / "freiflug.log"


# ----------------------------------------------------------------------------- Umgebung vor pygame
def setup_env():
    """Vor dem ersten pygame-Import aufrufen."""
    if is_mac():
        os.environ["SDL_VIDEODRIVER"] = "cocoa"       # pilot.py stellt sonst "dummy" ein
    elif is_windows():
        # Vollbild in echter Auflösung statt hochskaliert (Windows-Skalierung 125 %/150 %)
        os.environ.setdefault("SDL_WINDOWS_DPI_AWARENESS", "permonitorv2")
        if os.environ.get("SDL_VIDEODRIVER") == "dummy":   # dummy kann kein OpenGL
            del os.environ["SDL_VIDEODRIVER"]
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    if is_windows():
        _log_to_file()                                 # .exe ohne Konsole / pythonw (Freiflug.bat)


def _log_to_file():
    """.exe ohne Konsole / pythonw: print() landet sonst im Nichts; so steht es in %APPDATA%\\EasyPilotFreiflug\\freiflug.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        f = open(log_file(), "w", encoding="utf-8", buffering=1)
    except OSError:
        f = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = f
    if sys.stderr is None:
        sys.stderr = f


# ----------------------------------------------------------------------------- Läuft schon ein Sim?
def process_lines():
    """[(pid, Befehlszeile)] aller laufenden Freiflug-Prozesse (grob vorgefiltert)."""
    if is_windows():
        ps = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%' or Name like 'EasyPilot%' "
              "or Name like 'Freiflug%'\" | ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }")
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=8, creationflags=flags).stdout
    else:
        out = subprocess.run(["pgrep", "-fl", "autopilot.freefly"], capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if pid.isdigit():
            rows.append((int(pid), cmd))
    return rows


def flying_sim_in(rows, own_pid, ignore=()):
    """Ist unter den Prozessen ein Sim zum Fliegen (kein Test, kein Studio, nicht wir selbst)?"""
    for pid, cmd in rows:
        low = cmd.lower()
        exe = low.split(" ", 1)[0]          # mehrzeilige Argumente (z. B. claude -p "...") sind keine Sims
        if not ("python" in exe or "easypilotfreiflug" in exe or "freiflug-konsole" in exe):
            continue
        if pid == own_pid or pid in ignore or "--bench" in cmd or "--remote" in cmd or "--selftest" in cmd \
                or "freefly." in cmd or "claude" in cmd or "zsh" in cmd:
            continue
        if "-m autopilot.freefly" in cmd or "easypilotfreiflug" in low or "freiflug-konsole" in low:
            return True
    return False


def user_sim_running():
    """Läuft gerade ein Sim zum Fliegen (ohne --bench)? Dann darf ein Testlauf nicht sichtbar aufgehen."""
    ignore = {os.getppid()}             # Windows: die venv-python.exe startet den echten Python als Kind
    parent = os.environ.pop("FREEFLY_RELAUNCH_FROM", "")      # Neustart mit F: der alte Prozess endet gerade
    if parent.isdigit():
        ignore.add(int(parent))
    try:
        return flying_sim_in(process_lines(), os.getpid(), ignore)
    except (OSError, subprocess.SubprocessError, ValueError):
        return False


# ----------------------------------------------------------------------------- Neustart (Taste F)
def sim_command(argv):
    """Befehl, der den Sim mit diesen Argumenten neu startet (.exe oder python -m)."""
    if frozen():
        return [sys.executable, *argv]
    return [sys.executable, "-m", "autopilot.freefly", *argv]


def relaunch(argv):
    """Sim mit anderen Argumenten neu starten. Mac: os.execv wie bisher; Windows: neuer Prozess, dieser endet."""
    cmd = sim_command(argv)
    if not is_windows():
        os.execv(cmd[0], cmd)                          # kehrt nicht zurück
        return
    env = dict(os.environ, FREEFLY_RELAUNCH_FROM=str(os.getpid()))
    cwd = None if frozen() else str(PKG.parent)
    subprocess.Popen(cmd, env=env, cwd=cwd, close_fds=True)
    sys.stdout and sys.stdout.flush()
    os._exit(0)


# ----------------------------------------------------------------------------- Bild sofort zeigen
def sdl_library(pygame_dir):
    """Pfad der SDL2-Bibliothek, die pygame mitbringt (oder None)."""
    import glob
    if is_windows():
        p = os.path.join(pygame_dir, "SDL2.dll")
        return p if os.path.exists(p) else None
    libs = glob.glob(os.path.join(pygame_dir, ".dylibs", "libSDL2*.dylib")) if is_mac() else \
        glob.glob(os.path.join(os.path.dirname(pygame_dir), "pygame.libs", "libSDL2*.so*"))
    return libs[0] if libs else None


def swap_interval(n):
    """Nicht auf den Bildschirm-Takt warten: Bild sofort zeigen (weniger Latenz)."""
    try:
        import ctypes
        import pygame
        lib = sdl_library(os.path.dirname(pygame.__file__))
        if lib:
            ctypes.CDLL(lib).SDL_GL_SetSwapInterval(n)
    except Exception:
        pass


# ----------------------------------------------------------------------------- Optionale Pakete
_FEATURE = {}


def has_module(name):
    if name not in _FEATURE:
        try:
            _FEATURE[name] = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            _FEATURE[name] = False
    return _FEATURE[name]


def ap_mode_missing(mode):
    """Was einem Autopilot-Modus fehlt (Text fürs Menü) oder None, wenn er fliegen kann."""
    if mode == "camera" and not has_module("cv2"):
        return "opencv fehlt"
    if mode in ("nn", "nn_learn", "nn_replay"):
        if not has_module("torch"):
            return "KI-Paket (torch) fehlt"
        from .nn import MODEL_DIR                     # nn.py lädt torch erst beim Fliegen
        if not (MODEL_DIR / "best.pt").exists():
            return "kein Netz-Modell"
    return None


GL_HELP = ("OpenGL 3.3 ist nicht verfügbar. Grafiktreiber aktualisieren (NVIDIA/AMD/Intel-Seite, nicht nur "
           "Windows Update); über Remotedesktop oder in einer VM geht es meist nicht.")


# ----------------------------------------------------------------------------- Prozess lebt noch?
def pid_alive(pid):
    """Wie os.kill(pid, 0) am Mac. Unter Windows würde os.kill den Prozess beenden, darum OpenProcess."""
    if not is_windows():
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_ulong()
        return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


def no_window_flags():
    """creationflags für Hintergrund-Prozesse: unter Windows kein Konsolenfenster."""
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if is_windows() else 0
