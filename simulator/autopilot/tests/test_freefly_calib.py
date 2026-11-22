"""Kalibrierung im Spiel (freefly/calib.py) ohne Fenster: simulierte Fernsteuerung durch alle Schritte.

Run from simulator/:  python -m unittest autopilot.tests.test_freefly_calib
"""
import json
import tempfile
import unittest
from pathlib import Path

from autopilot.freefly import calib

# Simulierte RC 3 wie bei Simon: Achse 0 Rollen, 1 Nicken (Mitte -0,23, vorne = +), 2 Gas (-0,74 .. 0,99), 3 Gieren
REST = [0.0, -0.23, -0.74, 0.0, -1.0]
POSE = {"rest": {}, "throttle_hi": {2: 0.99}, "yaw_lo": {3: -1.0}, "yaw_hi": {3: 1.0},
        "pitch_lo": {1: -1.0}, "pitch_hi": {1: 1.0}, "roll_lo": {0: -1.0}, "roll_hi": {0: 1.0}}


def axes_for(step_id):
    a = list(REST)
    for k, v in POSE[step_id].items():
        a[k] = v
    return a


def run(session, t=0.0, wiggle=False, hold=3.0):
    """Jeden Schritt so lange halten, bis die Session weiterschaltet (60 Bilder/s)."""
    for _ in range(len(calib.STEPS)):
        if session.phase in ("test", "error"):
            break
        sid = session.step[0]
        end = t + hold
        while t < end and session.step[0] == sid and session.phase not in ("test", "error"):
            a = axes_for(sid)
            if wiggle:
                a = [v + (0.3 if int(t * 10) % 2 else -0.3) for v in a]
            session.feed(a, t)
            t += 1 / 60
    return t


class CalibTest(unittest.TestCase):
    def test_ganzer_ablauf(self):
        s = calib.Session("HID Interface", len(REST), 0.0)
        run(s)
        self.assertEqual(s.phase, "test")
        ax = s.config["axes"]
        self.assertEqual({fn: ax[fn]["axis"] for fn in calib.FUNCS}, {"throttle": 2, "yaw": 3, "pitch": 1, "roll": 0})
        self.assertTrue(ax["throttle"]["unipolar"])
        self.assertAlmostEqual(ax["pitch"]["center"], -0.23, places=3)
        # Test-Phase: Ruhe = Gas 0, alles mittig; Vollausschläge = ±1
        self.assertEqual(s.read(REST), (0.0, 0.0, 0.0, 0.0))
        thr, yaw, pitch, roll = s.read([1.0, 1.0, 0.99, -1.0, -1.0])
        self.assertAlmostEqual(thr, 1.0, places=2)
        self.assertEqual((yaw, pitch, roll), (-1.0, 1.0, 1.0))

    def test_misst_nicht_ohne_ruhe(self):
        s = calib.Session("x", len(REST), 0.0)
        run(s, wiggle=True)
        self.assertEqual(s.i, 0)                 # Sticks zittern: Ruhe wird nie gemessen

    def test_naechster_schritt_wartet_auf_bewegung(self):
        s = calib.Session("x", len(REST), 0.0)
        t = 0.0
        while s.i == 0:
            s.feed(REST, t)
            t += 1 / 60
        for _ in range(300):                     # 5 s weiter in Ruhe: „Gas oben“ darf nicht gemessen werden
            s.feed(REST, t)
            t += 1 / 60
        self.assertEqual(s.i, 1)
        self.assertEqual(s.phase, "wait")

    def test_keine_achse_bewegt(self):
        s = calib.Session("x", len(REST), 0.0)
        t = 0.0
        while s.i == 0:
            s.feed(REST, t)
            t += 1 / 60
        s.feed(REST, t, force=True)              # Enter ohne Gas oben
        while s.phase == "measure":
            t += 1 / 60
            s.feed(REST, t)
        self.assertEqual(s.phase, "error")

    def test_speichern_wie_pilot_calibrate(self):
        s = calib.Session("HID Interface", len(REST), 0.0, kind=None)
        run(s)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "controller.local.json"
            s.save(p)
            cfg = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(cfg["name"], "HID Interface")
        self.assertEqual(set(cfg["axes"]), set(calib.FUNCS))
        self.assertNotIn("kind", cfg)


if __name__ == "__main__":
    unittest.main()
