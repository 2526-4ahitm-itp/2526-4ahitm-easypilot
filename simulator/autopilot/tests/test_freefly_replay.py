"""Geist-Wiedergabe (freefly/replay.py) ohne Fenster: Drohne folgt der Aufzeichnung, Uhr/Tor, Pause, Ende.

Run from simulator/:  python -m unittest autopilot.tests.test_freefly_replay
"""
import types
import unittest

from autopilot.freefly import replay


def ghost():
    # 2 s geradeaus entlang x (60 Hz), Tor-Zeiten bei 0,5 und 1,5 s
    n = 121
    samples = [[i / 60.0 * 10.0, 2.0, 0.0, 1.0, 0.0, 0.0, 0.0] for i in range(n)]
    import numpy as np
    return {"lap": 2.0, "hz": 60.0, "splits": [0.5, 1.5], "samples": np.asarray(samples, dtype="f8")}


def flight():
    f = types.SimpleNamespace(frozen=False, armed=False, lap_start=None, flight_time=0.0, next_gate=0, msg=None,
                              world=types.SimpleNamespace(gates=[0, 1, 2]),
                              drone=types.SimpleNamespace(pos=(0, 0, 0), quat=(1, 0, 0, 0), vel=(0, 0, 0)))
    f.game = types.SimpleNamespace(show=True)
    f.say = lambda text, sub=None, seconds=2.0: setattr(f, "msg", (text, sub))
    return f


class ReplayTest(unittest.TestCase):
    def test_folgt_dem_geist(self):
        f = flight()
        r = replay.GhostReplay(f, ghost())
        self.assertTrue(f.frozen)
        self.assertFalse(f.game.show)
        now = 100.0
        r.frame(f, now)
        for _ in range(60):                    # 1 s in 60 Bildern
            now += 1 / 60
            r.frame(f, now)
        self.assertAlmostEqual(f.drone.pos[0], 10.0, delta=0.3)
        self.assertAlmostEqual(f.drone.vel[0], 10.0, delta=0.5)
        self.assertAlmostEqual(f.flight_time, 1.0, delta=0.05)
        self.assertEqual(f.next_gate, 2)       # Tor 1 (0,5 s) durch, als Nächstes Tor 2

    def test_pause_zaehlt_nicht_und_schleife(self):
        f = flight()
        r = replay.GhostReplay(f, ghost())
        r.frame(f, 0.0)
        r.frame(f, 0.05)
        r.frame(f, 30.0)                       # 30 s im Menü
        self.assertAlmostEqual(r.t, 0.05, delta=1e-6)
        now = 30.0
        while now < 34.0:                      # Runde 2 s + 1,5 s Stillstand: dann von vorn
            now += 0.05
            r.frame(f, now)
        self.assertLess(r.t, 1.0)

    def test_stop_stellt_wieder_her(self):
        f = flight()
        r = replay.GhostReplay(f, ghost())
        r.stop(f)
        self.assertFalse(f.frozen)
        self.assertTrue(f.game.show)


if __name__ == "__main__":
    unittest.main()
