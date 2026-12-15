"""Checkpoint-Rennen und Copium-Timer des Freiflug-Sims (freefly/modes.py) ohne Fenster.

Abschnittszeiten (beste Splits, Copium = Summe, Farben, Speichern, Respawn-Abschnitte zählen nicht), Respawn am
letzten Tor mit echter Physik (Position, Ausrichtung, Tempo / Stillstand), Absturz -> automatischer Respawn,
Knopf-Belegung der Fernsteuerung und die Ton-Hooks.
Run from simulator/:  python -m unittest autopilot.tests.test_freefly_checkpoint -v
"""
import json
import math
import os
import tempfile
import time
import types
import unittest

from autopilot.freefly import modes
from autopilot.freefly import world as W
from autopilot.freefly.game import Flight
from autopilot.geometry import axis_angle, qrot
from autopilot.sysid import load_model

try:
    import pygame
except ImportError:
    pygame = None

DT = 0.002
WORLDS = {}


def world(key="dorfrunde"):
    if key not in WORLDS:
        WORLDS[key] = W.World(track=key)
    return WORLDS[key]


class TmpGhosts:
    """Geister/Copium in einen leeren Ordner (nie in Simons echte Bestwerte)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self._old = os.environ.get("FREEFLY_GHOST_DIR")
        os.environ["FREEFLY_GHOST_DIR"] = self.dir

    def tearDown(self):
        if self._old is None:
            os.environ.pop("FREEFLY_GHOST_DIR", None)
        else:
            os.environ["FREEFLY_GHOST_DIR"] = self._old
        self._tmp.cleanup()


def flight(mode="checkpoint", physik="liftoff", key="dorfrunde", settings=None):
    rates, thrust = load_model()
    Flight.physics = physik
    f = Flight(world(key), rates, thrust)
    f.mode = "race"
    f.armed = True
    s = {"mode": mode, "physik": physik, "ghost": True, "ghost_save": True, "auto": False}
    s.update(settings or {})
    modes.attach(f, s, full=True)
    return f, s


def pass_gate(f, gate_index, t):
    """Torpassage vorspielen: Uhr auf t, nächstes Tor weiter (wie Flight._gate), Spiel einen Schritt."""
    n = len(f.world.gates)
    f.flight_time = t
    if gate_index == 0:
        if f.lap_start is not None:
            f.last_lap = t - f.lap_start
        f.lap_start = t
    f.next_gate = (gate_index + 1) % n
    f.game.step(f, f.drone.pos, 0.0)


def fly(f, sticks, seconds, until=None):
    for k in range(int(round(seconds / DT))):
        if k % 25 == 0:
            f.world.focus(f.drone.pos)
        f.step(sticks, DT)
        if f.crashed_at is not None or (until and until()):
            break


def approach(f, gi, speed=12.0, back=5.0):
    """Drohne waagrecht vor Tor gi setzen, mit Tempo durch die Tormitte."""
    g = f.world.gates[gi]
    fwd = (math.sin(g.yaw), 0.0, math.cos(g.yaw))
    c = g.center
    d = f.drone
    d.pos = (c[0] - fwd[0] * back, c[1], c[2] - fwd[2] * back)
    d.vel = tuple(v * speed for v in fwd)
    d.quat = tuple(axis_angle((0.0, 1.0, 0.0), g.yaw))
    f.next_gate = gi
    f.game._next = gi
    return fwd


HOVER = 0.281          # Schwebegas Liftoff-nah (physics.REF_HOVER)


# ---------------------------------------------------------------------------------------------- Copium

class CopiumTest(TmpGhosts, unittest.TestCase):
    def test_splits_best_sum_and_colors(self):
        f, s = flight("race")
        g = f.game
        n = len(f.world.gates)
        self.assertEqual(g.n, n)
        self.assertIsNone(g.copium())
        seg = [2.0 + 0.1 * i for i in range(n)]            # Abschnitt bis Tor i (Index 0 = letztes Tor -> Ziel)
        t = 1.0
        pass_gate(f, 0, t)                                 # Start: noch kein Abschnitt
        self.assertIsNone(g.split)
        for i in list(range(1, n)) + [0]:
            t += seg[i]
            pass_gate(f, i, t)
            self.assertEqual(g.split["kind"], "first")
            self.assertAlmostEqual(g.split["t"], seg[i], places=6)
        self.assertAlmostEqual(g.copium(), sum(seg), places=6)
        self.assertAlmostEqual(g.best_lap(), sum(seg), places=6)          # erste ganze Runde = Bestzeit
        # zweite Runde: Tor 1 schneller (lila), Tor 2 langsamer als die Bestzeit-Runde (rot), Tor 3 gleich (grün)
        t += seg[1] - 0.3
        pass_gate(f, 1, t)
        self.assertEqual(g.split["kind"], "best")
        self.assertEqual(g.split["color"], modes.PURPLE)
        self.assertAlmostEqual(g.split["delta"], -0.3, places=6)
        self.assertEqual(g.new_best_split, 1)
        t += seg[2] + 0.5
        pass_gate(f, 2, t)
        self.assertEqual((g.split["kind"], g.split["color"]), ("slow", modes.RED))
        self.assertAlmostEqual(g.split["delta"], 0.5, places=6)
        for i in list(range(3, n)) + [0]:                 # Rest der Runde wie in der ersten (langsamer als Bestzeit)
            t += seg[i] + 0.05
            pass_gate(f, i, t)
        self.assertAlmostEqual(g.best_lap(), sum(seg), places=6)          # Runde 2 war langsamer
        t += seg[1] - 0.1                                  # Tor 1: schneller als in der Bestzeit-Runde, nicht bester
        pass_gate(f, 1, t)
        self.assertEqual((g.split["kind"], g.split["color"]), ("pb", modes.GREEN))
        self.assertAlmostEqual(g.split["delta"], 0.2, places=6)
        self.assertAlmostEqual(g.copium(), sum(seg) - 0.3, places=6)      # Copium < Bestzeit
        # gespeichert neben den Geistern, neuer Flug lädt die Abschnitte
        path = os.path.join(self.dir, "dorfrunde-liftoff.copium.json")
        self.assertTrue(os.path.exists(path))
        self.assertAlmostEqual(json.load(open(path))["splits"][1], seg[1] - 0.3, places=3)
        f2, _ = flight("race")
        self.assertAlmostEqual(f2.game.copium(), sum(seg) - 0.3, places=3)
        f3, _ = flight("race", physik="classic")                          # je Physik eigene Abschnitte
        self.assertIsNone(f3.game.copium())
        self.assertEqual(f3.game.cop["splits"], [None] * n)

    def test_crashed_run_counts_clean_segments(self):
        f, s = flight("race")
        g = f.game
        pass_gate(f, 0, 0.5)
        pass_gate(f, 1, 3.0)
        pass_gate(f, 2, 5.0)
        f.crash("Hindernis getroffen")                     # Absturz: Lauf vorbei, Abschnitte bleiben
        f.respawn()
        modes.attach(f, s)
        self.assertAlmostEqual(g.cop["splits"][1], 2.5)
        self.assertAlmostEqual(g.cop["splits"][2], 2.0)
        self.assertIsNone(g.split)
        pass_gate(f, 1, 4.0)                               # nach dem Neustart: Tor 1 ohne Starttor davor zählt nicht
        self.assertAlmostEqual(g.cop["splits"][1], 2.5)
        self.assertIsNone(g.copium())                      # es fehlen noch Abschnitte

    def test_skipped_gate_and_autopilot_do_not_count(self):
        f, s = flight("race", settings={"auto": True})
        pass_gate(f, 0, 0.0)
        pass_gate(f, 1, 2.0)
        self.assertEqual(f.game.cop["splits"], [None] * f.game.n)       # Autopilot zählt nicht
        f, s = flight("race")
        g = f.game
        pass_gate(f, 0, 0.0)
        g._g_gate = 5                                      # Tor-Folge stimmt nicht (Sprung): kein Abschnitt
        pass_gate(f, 1, 2.0)
        self.assertIsNone(g.cop["splits"][1])

    def test_reset_copium(self):
        f, s = flight("race")
        pass_gate(f, 0, 0.0)
        pass_gate(f, 1, 2.0)
        path = os.path.join(self.dir, "dorfrunde-liftoff.copium.json")
        self.assertTrue(os.path.exists(path))
        self.assertIn("Copium", modes.copium_text(f, s))
        modes.reset_copium(f, s)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(f.game.cop["splits"], [None] * f.game.n)
        self.assertIn("noch keine", modes.copium_text(f, s))

    def test_bench_runs_do_not_save(self):
        f, s = flight("race", settings={"ghost_save": False})
        pass_gate(f, 0, 0.0)
        pass_gate(f, 1, 2.0)
        self.assertAlmostEqual(f.game.cop["splits"][1], 2.0)
        self.assertFalse(os.listdir(self.dir))

    def test_wrong_gate_count_ignores_old_file(self):
        p = os.path.join(self.dir, "dorfrunde-liftoff.copium.json")
        with open(p, "w") as fh:
            json.dump({"splits": [1.0, 2.0, 3.0], "lap": 6.0}, fh)
        f, _ = flight("race")
        self.assertEqual(f.game.cop["splits"], [None] * f.game.n)

    def test_segments_helper_for_studio(self):
        self.assertEqual(modes.segments([1.0, 3.5, 6.0], 12, start_gate=0), [(1, 2.5), (2, 2.5)])
        self.assertEqual(modes.segments([1.0, 3.0], 3, start_gate=2), [(0, 2.0)])
        self.assertEqual(modes.copium_time([1.0, 2.0]), 3.0)
        self.assertIsNone(modes.copium_time([1.0, None]))


# ---------------------------------------------------------------------------------------------- Checkpoints

class CheckpointTest(TmpGhosts, unittest.TestCase):
    def through_gate(self, f, gi, speed=12.0):
        fwd = approach(f, gi, speed)
        fly(f, (HOVER, 0.0, 0.0, 0.0), 1.5, until=lambda: f.next_gate != gi)
        self.assertIsNone(f.crashed_at, f.crash_reason)
        self.assertEqual(f.next_gate, (gi + 1) % len(f.world.gates))
        return fwd

    def test_respawn_keeps_speed_and_direction(self):
        f, s = flight("checkpoint")
        g = f.game
        self.assertTrue(g.cp)
        self.assertFalse(g.checkpoint(f))                  # noch kein Tor: nichts zu tun
        fwd = self.through_gate(f, 2)
        st = g.cp_state
        self.assertEqual(st["gate"], 2)
        v_pass, p_pass, q_pass = st["drone"]["vel"], st["drone"]["pos"], st["drone"]["quat"]
        fly(f, (0.6, 0.3, 0.4, -0.2), 0.6)                 # weiterfliegen, irgendwas anderes machen
        t_before = f.flight_time
        self.assertTrue(g.checkpoint(f, keep_speed=True, extra=0.6, runup=False))   # „sofort mit Tempo“
        d = f.drone
        gate = f.world.gates[2]
        self.assertEqual(f.next_gate, 3)
        self.assertEqual(g.respawns, 1)
        self.assertAlmostEqual(f.flight_time, t_before + 0.6, places=6)     # Uhr läuft weiter
        for a, b in zip(d.vel, v_pass):
            self.assertAlmostEqual(a, b, places=6)                           # Tempo wie beim Durchflug
        for a, b in zip(d.quat, q_pass):
            self.assertAlmostEqual(a, b, places=6)                           # Lage wie beim Durchflug
        back = math.dist(d.pos, p_pass)
        self.assertAlmostEqual(back, modes.CP_BACK, places=6)               # kurz vor dem Tor
        lx, ly, lz = gate.local(d.pos)
        self.assertLess(lz, -1.0)                                            # vor der Torebene
        self.assertLess(abs(lx), W.GATE_W / 2)
        nose = qrot(d.quat, (0.0, 0.0, 1.0))
        self.assertGreater(nose[0] * fwd[0] + nose[2] * fwd[2], 0.95)       # Nase in Flugrichtung
        # weiterfliegen: wieder durch Tor 2 (zählt nicht doppelt), Abschnitt 2->3 zählt nicht für Copium
        fly(f, (HOVER, 0.0, 0.0, 0.0), 0.4)
        self.assertIsNone(f.crashed_at, f.crash_reason)
        self.assertEqual(f.next_gate, 3)
        self.assertFalse(g._clean)
        pass_gate(f, 3, f.flight_time + 2.0)
        self.assertIsNone(g.cop["splits"][3])
        self.assertEqual(g.split["kind"], "respawn")

    def test_respawn_standstill(self):
        f, s = flight("checkpoint")
        g = f.game
        fwd = self.through_gate(f, 4)
        fly(f, (0.5, 0.0, 0.0, 0.0), 0.3)
        self.assertTrue(g.checkpoint(f, keep_speed=False))
        d = f.drone
        gate = f.world.gates[4]
        self.assertEqual(d.vel, (0.0, 0.0, 0.0))
        self.assertEqual(d.omega, (0.0, 0.0, 0.0))
        c = gate.center
        self.assertAlmostEqual(math.dist(d.pos, (c[0] - fwd[0] * modes.CP_STILL_BACK, c[1],
                                                 c[2] - fwd[2] * modes.CP_STILL_BACK)), 0.0, places=6)
        nose = qrot(d.quat, (0.0, 0.0, 1.0))
        up = qrot(d.quat, (0.0, 1.0, 0.0))
        self.assertGreater(nose[0] * fwd[0] + nose[2] * fwd[2], 0.999)      # waagrecht, Blick durchs Tor
        self.assertGreater(up[1], 0.999)
        fly(f, (HOVER, 0.0, 0.0, 0.0), 0.5)
        self.assertIsNone(f.crashed_at, f.crash_reason)                      # schwebt vor dem Tor
        self.assertEqual(f.next_gate, 5)

    def test_crash_auto_respawn(self):
        f, s = flight("checkpoint")
        g = f.game
        self.through_gate(f, 2)
        self.assertIsNone(modes.cp_crash_due(f, s, time.perf_counter()))    # nicht abgestürzt
        d = f.drone
        d.vel = (0.0, -15.0, 0.0)                                            # mit 15 m/s in den Boden
        fly(f, (0.0, 0.0, 0.0, 0.0), 3.0)
        self.assertIsNotNone(f.crashed_at)
        t_crash = f.flight_time
        now = f.crashed_at
        self.assertFalse(modes.cp_crash_due(f, s, now + 0.1))               # erst den Absturz sehen
        self.assertTrue(modes.cp_crash_due(f, s, now + modes.CP_CRASH_WAIT + 0.01))
        self.assertIsNone(modes.cp_crash_due(f, s, now + 1.0, seq_active=True))
        self.assertIsNone(modes.cp_crash_due(f, {**s, "mode": "race"}, now + 1.0))   # Rennen: normaler Neustart
        g.checkpoint(f, keep_speed=True, extra=modes.CP_CRASH_WAIT)
        self.assertIsNone(f.crashed_at)
        self.assertTrue(f.armed)
        self.assertEqual(f.next_gate, 3)
        self.assertAlmostEqual(f.flight_time, t_crash + modes.CP_CRASH_WAIT, places=6)
        self.assertIsNotNone(f.lap_start is None or f.lap_start)
        fly(f, (HOVER, 0.0, 0.0, 0.0), 0.3)
        self.assertIsNone(f.crashed_at, f.crash_reason)                      # fliegt wieder
        self.assertEqual(g.summary()["respawns"], 1)
        self.assertEqual(g.summary()["mode"], "checkpoint")

    def test_crash_loop_falls_back_to_standstill(self):
        f, s = flight("checkpoint")
        g = f.game
        self.through_gate(f, 2)
        hows = []
        for k in range(4):                                 # dreimal gleich nach dem Respawn wieder abgestürzt
            f.flight_time += 0.3
            f.crash("Hindernis getroffen")
            hows.append(g.checkpoint(f, keep_speed=True, extra=modes.CP_CRASH_WAIT, runup=False))
        self.assertEqual(hows[:2], ["speed", "speed"])
        self.assertEqual(hows[2:], ["still", "still"])
        self.assertEqual(f.drone.vel, (0.0, 0.0, 0.0))
        self.assertEqual(g.checkpoint(f, keep_speed=True, runup=False), "speed")   # Knopf (kein Absturz): mit Tempo
        self.through_gate(f, 5)                            # neues Tor: Zähler von vorn
        f.flight_time += 0.3
        f.crash("x")
        self.assertEqual(g.checkpoint(f, keep_speed=True, extra=0.6, runup=False), "speed")

    def test_no_checkpoint_before_first_gate(self):
        f, s = flight("checkpoint")
        f.drone.vel = (0.0, -15.0, 0.0)
        fly(f, (0.0, 0.0, 0.0, 0.0), 3.0)
        self.assertIsNotNone(f.crashed_at)
        self.assertIsNone(modes.cp_crash_due(f, s, f.crashed_at + 5.0))     # -> normaler Neustart am Start

    def test_full_restart_clears_respawns(self):
        f, s = flight("checkpoint")
        self.through_gate(f, 2)
        f.game.checkpoint(f)
        self.assertEqual(f.game.respawns, 1)
        f.respawn()
        modes.attach(f, s, full=True)                      # R: von vorn
        self.assertEqual(f.game.respawns, 0)
        self.assertIsNone(f.game.cp_state)

    def test_race_and_checkpoint_share_game(self):
        f, s = flight("race")
        g = f.game
        self.assertFalse(g.cp)
        self.through_gate(f, 2)
        self.assertIsNone(g.cp_state)                      # im normalen Rennen kein Checkpoint-Speicher
        s["mode"] = "checkpoint"
        f.respawn()
        modes.attach(f, s)
        self.assertIs(f.game, g)
        self.assertTrue(g.cp)
        self.assertEqual(modes.mode_key("cp"), "checkpoint")
        self.assertIn("checkpoint", modes.MODE_ORDER)

    def test_respawn_with_real_physics(self):
        f, s = flight("checkpoint", physik="real")
        g = f.game
        self.through_gate(f, 2, speed=10.0)
        soc = f.drone.soc
        fly(f, (0.7, 0.0, 0.5, 0.0), 0.5)
        self.assertTrue(g.checkpoint(f, keep_speed=True, runup=False))
        self.assertAlmostEqual(f.drone.soc, g.cp_state["drone"]["soc"])
        self.assertGreaterEqual(soc, f.drone.soc - 1e-9)
        thr = f.drone.sticks                               # wie beim Durchflug weiter: wieder sauber durchs Tor
        fly(f, thr, 0.3)
        self.assertIsNone(f.crashed_at, f.crash_reason)
        self.assertEqual(f.next_gate, 3)

    def test_cp_menu(self):
        s = {}
        self.assertEqual(modes.cp_how(s), "runup")                           # Standard: Anlauf
        self.assertIn("Anlauf", modes.cp_menu_values(s)["cp_speed"])
        modes.cp_change(s, "cp_speed", 1)
        self.assertEqual((modes.cp_how(s), modes.cp_menu_values(s)["cp_speed"]), ("speed", "sofort mit Tempo vom Tor"))
        modes.cp_change(s, "cp_speed", 1)
        self.assertFalse(s["cp_speed"])
        self.assertEqual(modes.cp_how(s), "still")
        modes.cp_change(s, "cp_speed", 1)
        self.assertEqual(modes.cp_how(s), "runup")
        self.assertEqual(modes.cp_how({"cp_speed": True}), "runup")          # alte Einstellung (nur cp_speed): Anlauf
        self.assertEqual(modes.cp_how({"cp_speed": False}), "still")
        modes.cp_change(s, "cp_speed", -1)
        self.assertFalse(s["cp_speed"])
        self.assertIn("jeder", modes.cp_menu_values(s)["cp_button"])
        modes.cp_change(s, "cp_button", 1)
        self.assertEqual(s["cp_button"], 0)
        self.assertEqual(modes.cp_menu_values(s)["cp_button"], "Knopf 1")
        modes.cp_change(s, "cp_button", -1)
        modes.cp_change(s, "cp_button", -1)
        self.assertEqual(s["cp_button"], modes.CP_BUTTONS - 1)
        self.assertFalse(modes.cp_change(s, "tilt", 1))


# ---------------------------------------------------------------------------------------------- Studio

class StudioTest(unittest.TestCase):
    def test_checkpoint_run_and_copium_board(self):
        from autopilot.studio_sim import SimStudio
        with tempfile.TemporaryDirectory() as tmp:
            st = SimStudio(tmp, port=1)                    # Port 1: kein Sim, nichts wird verbunden
            st.client.hello = {"gates": [[0, 0]] * 12}
            st.submit({"action": "sim_settings", "mode": "checkpoint", "laps": 1})
            self.assertEqual(st.settings["mode"], "checkpoint")
            self.assertFalse(st.submit({"action": "sim_bot"})["ok"])          # nur Menschen
            self.assertTrue(st.board().path.name.startswith("cp-dorfrunde-1lap"))
            st.run = {"t0": None, "base": 0.0, "last_t": 0.0, "splits": [], "path": [], "finished": False, "end": None,
                      "bomb": False, "hits": 0, "misses": 0, "sim_m": 0, "target": None, "total": 13, "key": "line-0.6",
                      "start_gate": 0, "game": None, "result": None, "cp": True, "respawns": 0, "dirty": []}
            ev = st._event
            ev({"ev": "go", "t": 0.0})
            t = 1.0
            for i in range(13):
                if i == 5:                                     # Absturz zwischen Tor 5 und 6: Lauf geht weiter
                    ev({"ev": "crash", "reason": "Hindernis getroffen", "t": t})
                    ev({"ev": "checkpoint", "n": 1, "t": t + 0.6})
                    t += 1.5
                t += 2.0
                ev({"ev": "gate", "i": i % 12, "t": t})
            r = st.run
            self.assertEqual(r["end"], "im Ziel")
            self.assertEqual(r["respawns"], 1)
            res = st._finish("human", "Simon", r["end"])
            self.assertEqual(res["respawns"], 1)
            self.assertAlmostEqual(res["time"], 1.0 + 13 * 2.0 + 1.5)
            cop = st.board().summary()["copium"]
            self.assertEqual(cop["missing"], 1)                # Abschnitt mit Respawn (bis Tor 6) zählt nicht
            self.assertIsNone(cop["splits"][5])
            self.assertAlmostEqual(cop["splits"][1], 2.0)
            self.assertEqual(st.board().summary()["ranking"][0]["respawns"], 1)
            # normales Rennen: abgebrochener Lauf liefert trotzdem Abschnitte
            st.submit({"action": "sim_settings", "mode": "race"})
            st.run = {**{k: v for k, v in r.items() if k != "time"}, "cp": False, "end": None, "splits": [], "t0": None,
                      "base": 0.0, "dirty": [], "respawns": 0}
            ev({"ev": "go", "t": 0.0})
            ev({"ev": "gate", "i": 0, "t": 1.0})
            ev({"ev": "gate", "i": 1, "t": 2.5})
            ev({"ev": "crash", "reason": "x", "t": 3.0})
            self.assertTrue(st.run["end"].startswith("Absturz"))
            res = st._finish("human", "Gast", st.run["end"])
            self.assertIsNone(res["time"])
            self.assertAlmostEqual(st.board().summary()["copium"]["splits"][1], 1.5)


# ---------------------------------------------------------------------------------------------- Knöpfe, Ton

@unittest.skipIf(pygame is None, "braucht pygame (controls.py)")
class ButtonsTest(unittest.TestCase):
    def test_restart_and_checkpoint(self):
        from autopilot.freefly.controls import CP_HOLD, Buttons
        b = Buttons(held=(7,))                             # Schalter steht schon: zählt nicht
        self.assertEqual(b.update({7}, 0.0)[0], [])
        self.assertEqual(b.update({7, 2}, 0.1)[0], ["restart"])            # Rennen: jeder Knopf = Neustart
        b.update(set(), 0.2)
        acts, new = b.update({3}, 1.0, checkpoint=True)
        self.assertEqual((acts, new), (["checkpoint"], {3}))               # Checkpoint-Rennen: sofort zurück
        self.assertEqual(b.update({3}, 1.0 + CP_HOLD / 2, checkpoint=True)[0], [])
        self.assertEqual(b.update({3}, 1.0 + CP_HOLD + 0.01, checkpoint=True)[0], ["restart"])   # lang = von vorn
        self.assertEqual(b.update({3}, 3.0, checkpoint=True)[0], [])       # nur einmal
        b.update(set(), 3.1, checkpoint=True)
        self.assertEqual(b.update({1}, 4.0, checkpoint=True, cp_button=5)[0], ["restart"])   # anderer Knopf
        b.update(set(), 4.1, checkpoint=True, cp_button=5)
        self.assertEqual(b.update({5}, 5.0, checkpoint=True, cp_button=5)[0], ["checkpoint"])


class SoundHookTest(unittest.TestCase):
    def test_respawn_and_best_split_sounds(self):
        from autopilot.freefly import sound as S
        from autopilot.tests.test_freefly_sound import FakeMixer, fake_flight
        snd = S.Sound({}, mixer=FakeMixer(), threaded=False)
        g = types.SimpleNamespace(respawns=0, new_best_split=0)
        fl = fake_flight(game=g)
        snd.update(fl)
        g.respawns = 1
        snd.update(fl)
        self.assertEqual(snd.counts.get("respawn"), 1)
        g.new_best_split = 1
        snd.update(fl)
        self.assertEqual(snd.counts.get("split_best"), 1)
        snd.update(fl)
        self.assertEqual(snd.counts.get("respawn"), 1)
        fx = S.effects(22050)
        self.assertIn("respawn", fx)
        self.assertIn("split_best", fx)
        for k in ("respawn", "split_best"):
            self.assertLess(abs(fx[k][0]), 0.05)            # leiser Anfang und Ende (kein Knacksen)
            self.assertLess(abs(fx[k][-1]), 0.05)


if __name__ == "__main__":
    unittest.main()
