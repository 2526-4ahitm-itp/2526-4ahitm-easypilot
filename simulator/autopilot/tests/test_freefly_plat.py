"""Mac/Windows-Weiche des Freiflugs (freefly/plat.py, freefly/pad.py) – läuft ohne pygame und auf jedem System.

Run from simulator/:  python -m unittest autopilot.tests.test_freefly_plat
sys.platform wird umgestellt, damit Mac- und Windows-Zweig auf beiden Rechnern (und in CI unter Linux) geprüft werden.
"""
import inspect
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from autopilot.freefly import pad, plat

try:
    import pygame  # noqa: F401
except ImportError:
    pygame = None


def on(platform):
    return mock.patch.object(sys, "platform", platform)


class DataDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"APPDATA": self.tmp.name})
        self.env.start()
        os.environ.pop("FREEFLY_DATA", None)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_mac_bleibt_im_repo(self):
        with on("darwin"):
            self.assertEqual(plat.data_dir(), plat.PKG)
            self.assertEqual(plat.settings_file(), plat.PKG / "freefly.local.json")
            self.assertEqual(plat.ghost_dir(), plat.PKG / "models" / "freefly_ghosts")
            from autopilot import pilot
            self.assertEqual(plat.controller_file(), pilot.CONFIG)     # Studio/Liftoff nutzen dieselbe Datei

    def test_windows_appdata(self):
        with on("win32"):
            d = plat.data_dir()
            self.assertEqual(d, Path(self.tmp.name) / "EasyPilotFreiflug")
            self.assertTrue(d.is_dir())
            self.assertEqual(plat.settings_file().parent, d)
            self.assertEqual(plat.ghost_dir(), d / "ghosts")
            self.assertEqual(plat.controller_file(), d / "controller.local.json")
            self.assertEqual(plat.log_file(), d / "freiflug.log")

    def test_freefly_data_ueberall(self):
        target = Path(self.tmp.name) / "anders"
        with mock.patch.dict(os.environ, {"FREEFLY_DATA": str(target)}):
            for p in ("darwin", "win32", "linux"):
                with on(p):
                    self.assertEqual(plat.data_dir(), target)
                    self.assertEqual(plat.ghost_dir(), target / "ghosts")


class EnvTest(unittest.TestCase):
    def test_mac_cocoa(self):
        with on("darwin"), mock.patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy"}):
            plat.setup_env()
            self.assertEqual(os.environ["SDL_VIDEODRIVER"], "cocoa")

    def test_windows_dpi_und_kein_dummy(self):
        with on("win32"), mock.patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy"}), \
                mock.patch.object(plat, "_log_to_file") as log:
            os.environ.pop("SDL_WINDOWS_DPI_AWARENESS", None)
            plat.setup_env()
            self.assertNotIn("SDL_VIDEODRIVER", os.environ)          # dummy kann kein OpenGL
            self.assertEqual(os.environ["SDL_WINDOWS_DPI_AWARENESS"], "permonitorv2")
            log.assert_called_once()


class SecondSimTest(unittest.TestCase):
    MAC = [(4540, "/Users/x/simulator/.venv/bin/python -m autopilot.freefly"),
           (5000, "/Users/x/simulator/.venv/bin/python -m autopilot.freefly --window --bench 6")]
    WIN = [(800, r"C:\sim\.venv-win\Scripts\pythonw.exe -m autopilot.freefly"),
           (900, r'"C:\Spiele\EasyPilotFreiflug\EasyPilotFreiflug.exe" '),
           (901, r'"C:\Spiele\EasyPilotFreiflug\Freiflug-Konsole.exe" --selftest')]

    def test_filter(self):
        self.assertTrue(plat.flying_sim_in(self.MAC, own_pid=5000))
        self.assertFalse(plat.flying_sim_in(self.MAC, own_pid=4540))          # nur Testläufe außer uns
        self.assertFalse(plat.flying_sim_in(self.MAC, own_pid=1, ignore={4540}))
        self.assertTrue(plat.flying_sim_in(self.WIN[:1], own_pid=1))
        self.assertTrue(plat.flying_sim_in(self.WIN[1:2], own_pid=1))         # die .exe zählt auch
        self.assertFalse(plat.flying_sim_in(self.WIN[2:], own_pid=1))         # Selbsttest nicht
        self.assertFalse(plat.flying_sim_in([(7, "python -m autopilot.freefly --remote 7777")], own_pid=1))
        self.assertFalse(plat.flying_sim_in([(7, "python -m autopilot.freefly.nn_learn")], own_pid=1))

    def test_process_lines_mac_pgrep(self):
        out = "4540 /x/python -m autopilot.freefly\nkaputt\n"
        with on("darwin"), mock.patch.object(subprocess, "run", return_value=types.SimpleNamespace(stdout=out)) as run:
            self.assertEqual(plat.process_lines(), [(4540, "/x/python -m autopilot.freefly")])
            self.assertEqual(run.call_args[0][0][0], "pgrep")

    def test_process_lines_windows_powershell(self):
        out = "800 C:\\sim\\python.exe -m autopilot.freefly\r\n900 \r\n"
        with on("win32"), mock.patch.object(subprocess, "run", return_value=types.SimpleNamespace(stdout=out)) as run:
            rows = plat.process_lines()
            self.assertEqual(rows[0], (800, "C:\\sim\\python.exe -m autopilot.freefly"))
            self.assertEqual(run.call_args[0][0][0], "powershell")

    def test_relaunch_parent_und_eltern_ignoriert(self):
        rows = [(111, "python -m autopilot.freefly"), (222, "python -m autopilot.freefly")]
        with mock.patch.object(plat, "process_lines", return_value=rows), \
                mock.patch.object(os, "getppid", return_value=222), \
                mock.patch.dict(os.environ, {"FREEFLY_RELAUNCH_FROM": "111"}):
            self.assertFalse(plat.user_sim_running())
            self.assertNotIn("FREEFLY_RELAUNCH_FROM", os.environ)         # gilt nur einmal
        with mock.patch.object(plat, "process_lines", side_effect=OSError("kein pgrep")):
            self.assertFalse(plat.user_sim_running())


class RelaunchTest(unittest.TestCase):
    def test_command(self):
        with mock.patch.object(sys, "frozen", False, create=True):
            self.assertEqual(plat.sim_command(["--window"])[1:], ["-m", "autopilot.freefly", "--window"])
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(plat.sim_command(["--window"]), [sys.executable, "--window"])

    def test_mac_execv(self):
        with on("darwin"), mock.patch.object(os, "execv") as ex, mock.patch.object(subprocess, "Popen") as po, \
                mock.patch.object(os, "_exit") as qu:
            plat.relaunch(["--window"])
            ex.assert_called_once()
            po.assert_not_called()                                      # nie zusätzlich einen neuen Sim starten
            qu.assert_not_called()
            self.assertEqual(ex.call_args[0][1][-1], "--window")

    def test_windows_neuer_prozess(self):
        with on("win32"), mock.patch.object(subprocess, "Popen") as po, mock.patch.object(os, "_exit") as ex, \
                mock.patch.object(os, "execv") as execv:
            plat.relaunch(["--window", "--size", "1600x900"])
            execv.assert_not_called()
            self.assertEqual(po.call_args[0][0][-3:], ["--window", "--size", "1600x900"])
            self.assertEqual(po.call_args[1]["env"]["FREEFLY_RELAUNCH_FROM"], str(os.getpid()))
            ex.assert_called_once_with(0)


class SdlLibTest(unittest.TestCase):
    def test_windows_dll(self):
        with tempfile.TemporaryDirectory() as d, on("win32"):
            self.assertIsNone(plat.sdl_library(d))
            Path(d, "SDL2.dll").write_bytes(b"")
            self.assertEqual(plat.sdl_library(d), os.path.join(d, "SDL2.dll"))

    def test_mac_dylibs(self):
        with tempfile.TemporaryDirectory() as d, on("darwin"):
            os.mkdir(os.path.join(d, ".dylibs"))
            Path(d, ".dylibs", "libSDL2-2.0.0.dylib").write_bytes(b"")
            self.assertTrue(plat.sdl_library(d).endswith("libSDL2-2.0.0.dylib"))


class ProcessTest(unittest.TestCase):
    def test_pid_alive(self):
        self.assertTrue(plat.pid_alive(os.getpid()))
        self.assertFalse(plat.pid_alive(2 ** 22 + 12345))

    def test_windows_nicht_os_kill(self):
        """Unter Windows beendet os.kill(pid, 0) den Prozess – pid_alive darf es dort nie aufrufen."""
        fake = types.SimpleNamespace(OpenProcess=lambda *a: 0, CloseHandle=lambda h: None)
        with on("win32"), mock.patch.object(os, "kill") as kill, \
                mock.patch("ctypes.windll", types.SimpleNamespace(kernel32=fake), create=True):
            self.assertFalse(plat.pid_alive(1234))
            kill.assert_not_called()

    def test_kein_os_kill_mehr_im_freiflug(self):
        root = Path(plat.__file__).parent
        for f in ("nn_show.py", "nn_learn.py"):
            code = [line.split("#")[0] for line in (root / f).read_text(encoding="utf-8").splitlines()]
            self.assertFalse([c for c in code if "os.kill(" in c], f)


class FeatureTest(unittest.TestCase):
    def tearDown(self):
        plat._FEATURE.clear()

    def test_ohne_torch_und_opencv(self):
        plat._FEATURE.update({"torch": False, "cv2": False})
        self.assertIsNone(plat.ap_mode_missing("line"))
        self.assertIn("opencv", plat.ap_mode_missing("camera"))
        for m in ("nn", "nn_learn", "nn_replay"):
            self.assertIn("torch", plat.ap_mode_missing(m))

    def test_mit_torch_braucht_modell(self):
        plat._FEATURE.update({"torch": True, "cv2": True})
        from autopilot.freefly import nn
        with tempfile.TemporaryDirectory() as d, mock.patch.object(nn, "MODEL_DIR", Path(d)):
            self.assertEqual(plat.ap_mode_missing("nn"), "kein Netz-Modell")
            Path(d, "best.pt").write_bytes(b"")
            self.assertIsNone(plat.ap_mode_missing("nn"))
        self.assertIsNone(plat.ap_mode_missing("camera"))

    @unittest.skipIf(pygame is None, "pygame fehlt (CI)")
    def test_menue_ueberspringt_fehlende_modi(self):
        from autopilot.freefly import __main__ as M
        plat._FEATURE.update({"torch": False, "cv2": False})
        s = {"ap_mode": "line", "auto": False}
        for _ in range(4):
            M.change(s, "ap_mode", 1)
            self.assertEqual(s["ap_mode"], "line")                     # nur noch Rennlinie wählbar
        s["ap_mode"] = "nn"
        self.assertTrue(M.fit_ap_mode(s))
        self.assertEqual(s["ap_mode"], "line")
        self.assertIn("ohne KI", M.ap_mode_value(s))
        plat._FEATURE.update({"cv2": True})
        M.change(s, "ap_mode", 1)
        self.assertEqual(s["ap_mode"], "camera")


class PadTest(unittest.TestCase):
    def axis(self, cfg, stick, raw):
        """Gleiche Rechnung wie pilot.Controller._axis."""
        from autopilot.pilot import Controller
        c = Controller.__new__(Controller)
        values = {cfg["axes"][stick]["axis"]: raw}
        c.joy = types.SimpleNamespace(get_axis=lambda i: values.get(i, 0.0))
        return c._axis(cfg["axes"][stick])

    def test_gamepad_mode2(self):
        cfg = pad.gamepad_config("Xbox Controller")
        self.assertAlmostEqual(self.axis(cfg, "throttle", 0.0), 0.5)      # Stick in der Mitte = halbes Gas
        self.assertAlmostEqual(self.axis(cfg, "throttle", -1.0), 1.0)     # oben (SDL negativ) = Vollgas
        self.assertAlmostEqual(self.axis(cfg, "throttle", 1.0), 0.0)
        self.assertAlmostEqual(self.axis(cfg, "pitch", -1.0), 1.0)        # rechter Stick nach vorne = Nicken vor
        self.assertAlmostEqual(self.axis(cfg, "roll", 1.0), 1.0)
        self.assertAlmostEqual(self.axis(cfg, "yaw", -0.05), 0.0)         # Totzone

    def test_fernsteuerung_vorgabe(self):
        cfg = pad.joystick_config("DJI FPV RC 3", 6)
        self.assertAlmostEqual(self.axis(cfg, "throttle", -1.0), 0.0)
        self.assertAlmostEqual(self.axis(cfg, "throttle", 1.0), 1.0)
        self.assertIsNone(pad.joystick_config("Lenkrad", 2))

    def test_choose(self):
        rc3 = (1, "DJI FPV Remote Controller 3", "03000000a32c00002110000000000000", 6, False)
        xbox = (0, "Xbox Controller", "030000005e0400000b12000000000000", 6, True)
        self.assertIsNone(pad.choose([], None))
        idx, cfg, cal = pad.choose([xbox, rc3], None)                    # Fernsteuerung vor Gamepad
        self.assertEqual((idx, cfg["kind"], cal), (1, "guess", False))
        idx, cfg, cal = pad.choose([xbox], None)
        self.assertEqual((idx, cfg["kind"], cal), (0, "gamepad", False))
        mine = {"name": "Xbox Controller", "axes": {"throttle": {"axis": 5}}}
        self.assertEqual(pad.choose([rc3, xbox], mine), (0, mine, True))  # kalibriertes Gerät gewinnt
        self.assertTrue(pad.is_dji("Gamepad", rc3[2]))

    def test_kalibrierung_laden(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "c.json")
            self.assertIsNone(pad.load_calibration(p))
            p.write_text('{"name": "X", "axes": {}}', encoding="utf-8")
            self.assertEqual(pad.load_calibration(p)["name"], "X")
            p.write_text("kaputt", encoding="utf-8")
            self.assertIsNone(pad.load_calibration(p))

    def test_calibrate_schreibt_wohin_gesagt(self):
        from autopilot import pilot
        self.assertEqual(inspect.signature(pilot.calibrate).parameters["config"].default, pilot.CONFIG)


class WindowsFilesTest(unittest.TestCase):
    """Startdateien und Build-Rezept liegen da, wo README und Workflow sie erwarten."""
    SIM = Path(__file__).resolve().parents[2]

    def test_dateien(self):
        for f in ("requirements-freiflug.txt", "windows/setup.ps1", "windows/Freiflug.bat",
                  "windows/Controller-Kalibrieren.bat", "windows/freiflug.spec", "windows/freiflug_start.py"):
            self.assertTrue((self.SIM / f).exists(), f)
        req = [l.strip().lower() for l in (self.SIM / "requirements-freiflug.txt").read_text(encoding="utf-8").splitlines()]
        pkgs = [l for l in req if l and not l.startswith("#")]
        self.assertFalse([l for l in pkgs if l.startswith(("torch", "ultralytics", "unitypy"))])   # schlank

    def test_spec_kompiliert(self):
        compile((self.SIM / "windows/freiflug.spec").read_text(encoding="utf-8"), "freiflug.spec", "exec")


if __name__ == "__main__":
    unittest.main()
