"""Respawn-Anlauf im Checkpoint-Rennen (freefly/modes.py, GhostRace) ohne Fenster.

Wie in Trackmania: Beim Respawn wird die letzte Sekunde Flug vor dem Durchflug durch das letzte Tor aus der echten
Aufzeichnung des Laufs abgespielt (keine Steuerung), am Tor übernimmt die Physik genau den Durchflug-Zustand und
das Gas wird ohne Absacken übernommen.
Run from simulator/:  python -m unittest autopilot.tests.test_freefly_anlauf -v
"""
import math
import types
import unittest

from autopilot.freefly import modes
from autopilot.freefly.physics_real import ap_thrust
from autopilot.sysid import load_model
from autopilot.tests.test_freefly_checkpoint import DT, HOVER, TmpGhosts, approach, flight, fly, pass_gate

GATE = 2


def hover(physik):
    return ap_thrust(load_model()[1], physik).hover_throttle


def through(f, gi=GATE, back=14.0, speed=12.0, after=0.5):
    """Durch Tor gi fliegen (Höhe auf Tormitte gehalten, Gieren wackelt, damit sich jeder Schritt unterscheidet) und
    danach `after` s mit festem Gas (= Gas beim Durchflug) weiter. Eigenes Protokoll jedes Schritts:
    (flight_time, pos, quat, vel, sticks)."""
    h = hover(f.physics)
    y_t = f.world.gates[gi].center[1]
    approach(f, gi, speed, back)
    log, k, crossed, thr = [], 0, None, h
    while k < 3000:
        d = f.drone
        if crossed is None:
            thr = max(0.0, min(1.0, h + 0.08 * (y_t - d.pos[1]) - 0.05 * d.vel[1]))
        st = (thr, 0.25 * math.sin(k * 0.013), 0.0, 0.0)
        if k % 25 == 0:
            f.world.focus(d.pos)
        f.step(st, DT)
        assert f.crashed_at is None, f.crash_reason
        d = f.drone
        log.append((f.flight_time, d.pos, d.quat, d.vel, st))
        k += 1
        if crossed is None and f.next_gate != gi:
            crossed = len(log) - 1
        if crossed is not None and (len(log) - 1 - crossed) * DT >= after - 1e-9:
            break
    assert crossed is not None, "Tor nicht durchflogen"
    return log, crossed


def finish_runup(f, sticks=(1.0, 1.0, -1.0, 1.0)):
    n = 0
    while f.game.runup is not None:
        f.step(sticks, DT)
        n += 1
        assert n < 5000
    return n


class RunupTest(TmpGhosts, unittest.TestCase):
    physik = "liftoff"

    def setUp(self):
        super().setUp()
        self.f, self.s = flight("checkpoint", physik=self.physik)
        self.g = self.f.game

    def test_records_last_second_before_gate(self):
        log, ci = through(self.f)
        st = self.g.cp_state
        pre = st["pre"]
        self.assertEqual(st["gate"], GATE)
        self.assertAlmostEqual(pre[-1][0] - pre[0][0], modes.CP_RUNUP, delta=DT * 1.01)   # 1 s bei 500 Hz
        self.assertEqual(len(pre), round(modes.CP_RUNUP / DT) + 1)
        self.assertEqual(pre[-1][1], st["drone"]["pos"])                     # letzter Eintrag = Durchflug
        for x, l in zip(pre, log[ci - len(pre) + 1:ci + 1]):                 # = echte Flugbahn, Schritt für Schritt
            self.assertEqual((x[1], x[2], x[3], x[5]), (l[1], l[2], l[3], l[4]))
        self.assertLessEqual(len(self.g._ring), modes.CP_RING / DT + 2)      # Ringpuffer bleibt klein

    def test_runup_plays_recording_without_control(self):
        log, ci = through(self.f)
        g, f = self.g, self.f
        pre = g.cp_state["pre"]
        t0 = f.flight_time
        self.assertEqual(g.checkpoint(f, keep_speed=True, runup=True), "runup")
        self.assertEqual(f.drone.pos, pre[0][1])                             # beginnt 1 s vor dem Tor
        self.assertEqual(f.next_gate, GATE + 1)
        self.assertIsNotNone(g.runup)
        lo, hi = log[ci - len(pre) + 1:ci + 1], (1.0, 1.0, -1.0, 1.0)        # Spieler drückt alles voll
        for k in range(1, len(pre)):
            f.step(hi, DT)
            d = f.drone
            self.assertEqual(d.pos, lo[k][1])                                # echte Aufzeichnung in Echtzeit
            self.assertEqual(d.quat, lo[k][2])
            self.assertEqual(d.sticks, lo[k][4])                             # Sticks des Spielers zählen nicht
            self.assertIsNone(f.crashed_at)
            self.assertEqual(f.next_gate, GATE + 1)
        self.assertIsNone(g.runup)                                           # nach genau 1 s: Übergabe
        self.assertAlmostEqual(f.flight_time - t0, pre[-1][0] - pre[0][0], places=6)   # Uhr läuft weiter (~1 s)
        self.assertEqual(g.handovers, 1)
        self.assertTrue(g.summary()["cp"])

    def test_handover_equals_crossing_and_continues_seamlessly(self):
        log, ci = through(self.f, after=0.6)
        g, f = self.g, self.f
        st = g.cp_state
        snap = st["drone"]
        g.checkpoint(f, keep_speed=True, extra=modes.CP_CRASH_WAIT)
        finish_runup(f)
        d = f.drone
        for k in ("pos", "quat", "vel", "omega", "sticks"):
            self.assertEqual(getattr(d, k), snap[k], k)                      # Übergabe = Durchflug-Zustand
        for k in ("w", "iterm", "soc", "motor"):
            if k in snap:
                self.assertEqual(getattr(d, k), snap[k], k)                  # Motoren, Regler, Akku
        # wie beim ersten Mal weiterfliegen: dieselbe Bahn wie damals (nahtlos, deterministisch)
        for l in log[ci + 1:ci + 1 + 200]:
            f.step(l[4], DT)
            self.assertIsNone(f.crashed_at, f.crash_reason)
            for a, b in zip(f.drone.pos, l[1]):
                self.assertAlmostEqual(a, b, places=9)
        self.assertIsNone(g.gas_hold)                                        # Gas passte: sofort übernommen

    def test_gas_takeover_without_sag(self):
        through(self.f)
        g, f = self.g, self.f
        rec = g.cp_state["drone"]["sticks"][0]
        self.assertAlmostEqual(modes.handover_throttle(g), rec)              # Tastatur-Gas wird darauf gesetzt
        g.checkpoint(f, keep_speed=True)
        finish_runup(f, (0.0, 0.0, 0.0, 0.0))                                # RC: Gas-Stick unten
        vy0 = f.drone.vel[1]
        snap = g.cp_state["drone"]
        thr = []
        for _ in range(int(0.3 / DT)):
            f.step((0.0, 0.0, 0.0, 0.0), DT)
            thr.append(f.drone.sticks[0])
        self.assertTrue(all(abs(t - rec) < 1e-12 for t in thr))              # erst das aufgezeichnete Gas halten
        sag_hold = vy0 - f.drone.vel[1]
        # Vergleich ohne Übernahme: Gas sofort auf 0 -> sackt deutlich ab
        f2, _ = flight("checkpoint", physik=self.physik)
        f2.drone.__dict__.update(__import__("copy").deepcopy(snap))
        f2.game = None
        for _ in range(int(0.3 / DT)):
            f2.step((0.0, 0.0, 0.0, 0.0), DT)
        sag_raw = vy0 - f2.drone.vel[1]
        self.assertGreater(sag_raw, 1.0)
        self.assertLess(sag_hold, 0.35 * sag_raw)
        # Stick bleibt unten: nach CP_CATCH_MAX in CP_BLEND sanft auf das Spieler-Gas
        prev = thr[-1]
        steps = int((modes.CP_CATCH_MAX + modes.CP_BLEND) / DT) + 5
        for _ in range(steps):
            f.step((0.0, 0.0, 0.0, 0.0), DT)
            t = f.drone.sticks[0]
            self.assertLessEqual(abs(t - prev), rec * 2.0 * DT / modes.CP_BLEND)   # keine Sprünge
            prev = t
        self.assertIsNone(g.gas_hold)
        self.assertEqual(f.drone.sticks[0], 0.0)

    def test_gas_catch_when_stick_reaches_recorded(self):
        through(self.f)
        g, f = self.g, self.f
        g.checkpoint(f, keep_speed=True)
        finish_runup(f)
        rec = g.gas_hold["rec"]
        for _ in range(int(0.1 / DT)):                                       # Stick zu tief: Gas bleibt
            f.step((rec - 0.2, 0, 0, 0), DT)
        self.assertIsNone(g.gas_hold["caught"])
        self.assertEqual(f.drone.sticks[0], rec)
        f.step((rec + 0.04, 0, 0, 0), DT)                                    # Stick fängt das Gas
        self.assertIsNotNone(g.gas_hold["caught"])
        for _ in range(int(modes.CP_BLEND / DT) + 2):
            f.step((rec + 0.04, 0, 0, 0), DT)
        self.assertIsNone(g.gas_hold)
        self.assertAlmostEqual(f.drone.sticks[0], rec + 0.04)

    def test_short_recording_plays_what_is_there(self):
        f, g = self.f, self.g
        log, ci = through(f, gi=1, back=3.0, after=0.2)                       # erstes Tor nach ~0,25 s Flug
        pre = g.cp_state["pre"]
        dur = pre[-1][0] - pre[0][0]
        self.assertLess(dur, 0.5)
        self.assertGreater(dur, 0.1)
        self.assertEqual(pre[0][1], log[0][1])                               # ab dem Start des Laufs
        self.assertEqual(g.checkpoint(f), "runup")
        self.assertEqual(finish_runup(f), round(dur / DT))
        self.assertEqual(f.drone.pos, g.cp_state["drone"]["pos"])
        g.cp_state["pre"] = pre[-1:]                                         # (fast) keine Aufzeichnung: sofort
        self.assertEqual(g.checkpoint(f), "speed")
        self.assertIsNone(g.runup)

    def test_standstill_has_no_runup(self):
        through(self.f)
        self.assertEqual(self.g.checkpoint(self.f, keep_speed=False), "still")
        self.assertIsNone(self.g.runup)
        self.assertEqual(self.f.drone.vel, (0.0, 0.0, 0.0))

    def test_respawn_during_runup_restarts_it(self):
        through(self.f)
        g, f = self.g, self.f
        pre = g.cp_state["pre"]
        g.checkpoint(f)
        for _ in range(200):
            f.step((0.5, 0, 0, 0), DT)
        self.assertEqual(g.runup["i"], 200)
        self.assertEqual(g.checkpoint(f), "runup")
        self.assertEqual((g.runup["i"], g.runup["t"]), (0, 0.0))
        self.assertEqual(f.drone.pos, pre[0][1])
        self.assertEqual(g.respawns, 2)

    def test_crash_loop_protection_with_runup(self):
        through(self.f)
        g, f = self.g, self.f
        f.crash("Hindernis getroffen")
        hows = []
        for k in range(3):
            hows.append(g.checkpoint(f, keep_speed=True, extra=modes.CP_CRASH_WAIT))
            if g.runup is not None:
                finish_runup(f)
            f.flight_time += 0.3                                             # kurz nach der Übergabe wieder Absturz
            f.crash("Hindernis getroffen")
        self.assertEqual(hows, ["runup", "runup", "still"])

    def test_segment_after_runup_does_not_count(self):
        through(self.f)
        g, f = self.g, self.f
        g.checkpoint(f)
        finish_runup(f)
        pass_gate(f, GATE + 1, f.flight_time + 2.0)
        self.assertEqual(g.split["kind"], "respawn")
        self.assertIsNone(g.cop["splits"][GATE + 1])

    def test_ring_stays_continuous_after_handover(self):
        through(self.f)
        g, f = self.g, self.f
        g.checkpoint(f)
        finish_runup(f)
        fly(f, (HOVER, 0.0, 0.0, 0.0), 0.4)
        ts = [x[0] for x in g._ring]
        gaps = [b - a for a, b in zip(ts, ts[1:])]
        self.assertAlmostEqual(max(gaps), DT, places=9)                      # keine Lücke an der Übergabe
        self.assertGreater(ts[-1] - ts[0], 1.0)

    def test_race_mode_records_nothing(self):
        f, s = flight("race", physik=self.physik)
        through(f)
        self.assertEqual(len(f.game._ring), 0)                               # Rennen/Autopilot: nichts kostet
        self.assertIsNone(f.game.cp_state)
        self.assertIsNone(f.game.runup)


class RunupRealTest(RunupTest):
    physik = "real"


class RunupSoundTest(unittest.TestCase):
    def test_gate_sound_on_handover(self):
        from autopilot.freefly import sound as S
        from autopilot.tests.test_freefly_sound import FakeMixer, fake_flight
        snd = S.Sound({}, mixer=FakeMixer(), threaded=False)
        g = types.SimpleNamespace(respawns=0, new_best_split=0, handovers=0)
        fl = fake_flight(game=g)
        snd.update(fl)
        g.handovers = 1
        snd.update(fl)
        self.assertEqual(snd.counts.get("gate"), 1)


if __name__ == "__main__":
    unittest.main()
