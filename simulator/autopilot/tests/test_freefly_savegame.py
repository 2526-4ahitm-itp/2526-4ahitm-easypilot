"""Spielstand sichern und zusammenführen (freefly/savegame.py) – nur Dateien, ohne pygame und Fenster.

Run from simulator/:  python -m unittest autopilot.tests.test_freefly_savegame
"""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from autopilot.freefly import savegame


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def get(path):
    return json.loads(path.read_text(encoding="utf-8"))


def ghost(lap):
    return {"track": "dorfrunde", "physik": "liftoff", "lap": lap, "hz": 60.0, "samples": [[0, 0, 0, 1, 0, 0, 0]] * 12}


class SavegameTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.a, self.b, self.zip = root / "pc-a", root / "pc-b", root / "stand.zip"

    def tearDown(self):
        self.tmp.cleanup()

    def roundtrip(self):
        savegame.export(self.zip, self.a)
        return savegame.load(self.zip, self.b, check_running=False)

    def test_leerer_pc_bekommt_alles(self):
        put(self.a / savegame.SETTINGS, {"tilt": 25, "best_laps": {"dorfrunde": 41.2}})
        put(self.a / savegame.CONTROLLER, {"name": "HID Interface"})
        put(self.a / "ghosts" / "dorfrunde-liftoff.json", ghost(41.2))
        self.roundtrip()
        self.assertEqual(get(self.b / savegame.SETTINGS)["tilt"], 25)
        self.assertEqual(get(self.b / savegame.CONTROLLER)["name"], "HID Interface")
        self.assertEqual(get(self.b / "ghosts" / "dorfrunde-liftoff.json")["lap"], 41.2)
        self.assertFalse((self.b / "sicherungen").exists())

    def test_es_gilt_jeweils_das_bessere(self):
        put(self.a / savegame.SETTINGS, {"tilt": 30, "best_laps": {"dorfrunde": 40.0, "turm": 60.0},
                                         "best_modes": {"ringe-a": {"time": 50.0}, "paket": {"points": 10}},
                                         "mode_runs": {"paket": 3}})
        put(self.b / savegame.SETTINGS, {"tilt": 20, "best_laps": {"dorfrunde": 42.0, "turm": 55.0},
                                         "best_modes": {"ringe-a": {"time": 45.0}, "paket": {"points": 5}},
                                         "mode_runs": {"paket": 7}})
        put(self.b / savegame.CONTROLLER, {"name": "hier"})
        put(self.a / savegame.CONTROLLER, {"name": "dort"})
        put(self.a / "ghosts" / "dorfrunde-liftoff.json", ghost(40.0))
        put(self.b / "ghosts" / "dorfrunde-liftoff.json", ghost(42.0))
        put(self.a / "ghosts" / "turm-liftoff.json", ghost(60.0))
        put(self.b / "ghosts" / "turm-liftoff.json", ghost(55.0))
        self.roundtrip()
        s = get(self.b / savegame.SETTINGS)
        self.assertEqual(s["tilt"], 20)                                   # eigene Einstellungen bleiben
        self.assertEqual(s["best_laps"], {"dorfrunde": 40.0, "turm": 55.0})
        self.assertEqual(s["best_modes"], {"ringe-a": {"time": 45.0}, "paket": {"points": 10}})
        self.assertEqual(s["mode_runs"], {"paket": 7})
        self.assertEqual(get(self.b / savegame.CONTROLLER)["name"], "hier")
        self.assertEqual(get(self.b / "ghosts" / "dorfrunde-liftoff.json")["lap"], 40.0)
        self.assertEqual(get(self.b / "ghosts" / "turm-liftoff.json")["lap"], 55.0)
        self.assertEqual(len(list((self.b / "sicherungen").glob("*.zip"))), 1)

    def test_copium_je_abschnitt(self):
        name = "dorfrunde-liftoff.copium.json"
        put(self.a / "ghosts" / name, {"splits": [1.0, None, 3.0], "lap": None, "lap_splits": None})
        put(self.b / "ghosts" / name, {"splits": [2.0, 2.0, None], "lap": 9.0, "lap_splits": [2, 3, 4]})
        self.roundtrip()
        c = get(self.b / "ghosts" / name)
        self.assertEqual(c["splits"], [1.0, 2.0, 3.0])
        self.assertEqual((c["lap"], c["lap_splits"]), (9.0, [2, 3, 4]))

    def test_copium_andere_toranzahl(self):
        name = "dorfrunde-liftoff.copium.json"
        put(self.a / "ghosts" / name, {"splits": [1.0, 1.0], "lap": 8.0})
        put(self.b / "ghosts" / name, {"splits": [2.0, 2.0, 2.0], "lap": 9.0})
        self.roundtrip()
        self.assertEqual(get(self.b / "ghosts" / name)["lap"], 8.0)

    def test_fremde_namen_im_zip_werden_ignoriert(self):
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr(savegame.INFO, "{}")
            z.writestr("../boese.json", "{}")
            z.writestr("ghosts/../../boese.json", "{}")
            z.writestr("ghosts/x.json", json.dumps(ghost(30.0)))
        savegame.load(self.zip, self.b, check_running=False)
        self.assertFalse((self.b.parent / "boese.json").exists())
        self.assertTrue((self.b / "ghosts" / "x.json").is_file())

    def test_kein_spielstand(self):
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("irgendwas.txt", "x")
        with self.assertRaises(SystemExit):
            savegame.load(self.zip, self.b, check_running=False)


if __name__ == "__main__":
    unittest.main()
