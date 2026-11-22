# PyInstaller-Spec für EasyPilot Freiflug (Windows, onedir).
#   cd simulator && pyinstaller --noconfirm windows/freiflug.spec
# Ergebnis: dist/EasyPilotFreiflug/
#   EasyPilotFreiflug.exe   Spiel (Vollbild, kein Konsolenfenster; Log in %APPDATA%\EasyPilotFreiflug\freiflug.log)
#   Freiflug-Konsole.exe    dasselbe mit Konsole: --window, --bench 10, --selftest, "controller kalibrieren"
#   _internal/              Python, pygame/SDL, moderngl, numpy, opencv, autopilot/drone.json
# onedir statt onefile: startet schneller (kein Entpacken bei jedem Start) und Virenscanner meckern seltener.
# Shader stecken als Text im Code (gfx.py, look.py …), Strecken in tracks.py: es gibt keine weiteren Dateien.
import os

from PyInstaller.utils.hooks import collect_submodules

SIM = os.path.dirname(SPECPATH)                       # simulator/
block_cipher = None

# Nicht mitnehmen: KI/Training, Liftoff-Werkzeuge, Grafik-Plots (der Sim prüft torch/cv2 und graut sonst aus)
excludes = ["torch", "torchvision", "ultralytics", "matplotlib", "UnityPy", "mss", "tkinter", "IPython",
            "pandas", "scipy", "PyQt5", "PySide6", "autopilot.freefly.train_nn",
            "autopilot.freefly.nn_learn", "autopilot.freefly.fit_physics", "autopilot.studio",
            "autopilot.studio_sim", "autopilot.train_detector"]

hidden = (collect_submodules("autopilot.freefly", filter=lambda n: n not in excludes)   # lazy importiert (auto, pad …)
          + collect_submodules("glcontext")           # moderngl lädt das Windows-Backend (wgl) erst zur Laufzeit
          + ["autopilot.pilot", "autopilot.race", "autopilot.racer", "autopilot.planner", "autopilot.avoid",
             "autopilot.envdb", "autopilot.gatedb", "autopilot.visionfly", "autopilot.detector", "autopilot.camera",
             "pygame._sdl2.controller", "pygame._sdl2.video"])

a = Analysis(
    [os.path.join(SPECPATH, "freiflug_start.py")],
    pathex=[SIM],
    binaries=[],
    datas=[(os.path.join(SIM, "autopilot", "drone.json"), "autopilot"),
           (os.path.join(SIM, "autopilot", "freefly", "icon.png"), os.path.join("autopilot", "freefly"))],
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

common = dict(debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
              disable_windowed_traceback=False, argv_emulation=False, target_arch=None,
              codesign_identity=None, entitlements_file=None,
              icon=os.path.join(SPECPATH, "freiflug.ico"))       # Drohne aus dem EasyPilot-Logo
game = EXE(pyz, a.scripts, [], exclude_binaries=True, name="EasyPilotFreiflug", console=False, **common)
konsole = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Freiflug-Konsole", console=True, **common)

coll = COLLECT(game, konsole, a.binaries, a.zipfiles, a.datas,
               strip=False, upx=False, upx_exclude=[], name="EasyPilotFreiflug")
