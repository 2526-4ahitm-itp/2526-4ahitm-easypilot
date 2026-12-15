"""Ton im Freiflug (freefly/sound.py): Synthese, Ereignisse, Mixer-Fallback – ohne Audiogerät.

Run from simulator/:  python -m unittest autopilot.tests.test_freefly_sound
Die Mixer-Teile mit echtem pygame laufen auf dem stummen SDL-Treiber (dummy) und werden ohne pygame übersprungen (CI).
"""
import os
import time
import types
import unittest

import numpy as np

from autopilot.freefly import sound as S

try:
    import pygame
except ImportError:
    pygame = None

SR = 44100


def peak_freq(x, sr=SR, lo=60, hi=5000):
    w = np.hanning(len(x))
    sp = np.abs(np.fft.rfft(x * w))
    f = np.fft.rfftfreq(len(x), 1 / sr)
    m = (f > lo) & (f < hi)
    return f[m][np.argmax(sp[m])]


class Synthesis(unittest.TestCase):
    def test_motor_stream_is_continuous_under_throttle_punches(self):
        m = S.MotorSynth(SR)
        n = int(SR * S.CHUNK_S)
        out, levels = [], [0.06, 1.0, 0.1, 1.0, 0.3, 0.0, 0.9]
        for lv in levels * 3:                                  # Gas springt von Block zu Block
            out.append(m.render(n, [lv] * 4, 0.8)[:, 0])
        x = np.concatenate(out)
        self.assertTrue(np.all(np.isfinite(x)))
        self.assertLess(np.abs(x).max(), 1.0)
        d = np.abs(np.diff(x))
        seams = d[n - 1::n][:-1]                               # Sprung genau an den Blockgrenzen
        self.assertLess(seams.max(), 4 * np.quantile(d, 0.999) + 1e-6, "Knacksen an einer Blockgrenze")

    def test_pitch_follows_rpm(self):
        m = S.MotorSynth(SR)
        n = 8192
        m.render(n, [0.1] * 4, 0.8)
        lo = peak_freq(m.render(n, [0.1] * 4, 0.8)[:, 0], hi=1200)
        m.render(n, [0.9] * 4, 0.8)
        hi = peak_freq(m.render(n, [0.9] * 4, 0.8)[:, 0], hi=2500)
        f_lo, f_hi = S.level_freq(0.1), S.level_freq(0.9)
        self.assertLess(abs(lo / f_lo - round(lo / f_lo)), 0.08, (lo, f_lo))   # Grund- oder Oberton der Drehzahl
        self.assertLess(abs(hi / f_hi - round(hi / f_hi)), 0.08, (hi, f_hi))
        self.assertGreater(hi, 2 * lo)

    def test_volume_follows_gain_and_silence(self):
        m = S.MotorSynth(SR)
        n = 4096
        self.assertEqual(np.abs(m.render(n, [0.5] * 4, 0.0)).max(), 0.0)
        m.render(n, [0.5] * 4, 0.2)
        quiet = np.sqrt(np.mean(m.render(n, [0.5] * 4, 0.2) ** 2))
        m.render(n, [0.5] * 4, 0.8)
        loud = np.sqrt(np.mean(m.render(n, [0.5] * 4, 0.8) ** 2))
        self.assertAlmostEqual(loud / quiet, 4.0, delta=0.4)
        first = m.render(n, [0.5] * 4, 0.0)                    # Ausblenden gleitet, springt nicht
        self.assertLess(np.abs(first[:20]).max(), np.abs(first).max() + 1e-9)
        self.assertLess(np.abs(first[-20:]).max(), 0.01)

    def test_wind_loop_is_seamless(self):
        w = S.wind_loop(SR)
        d = np.abs(np.diff(w[:, 0]))
        wrap = abs(w[0, 0] - w[-1, 0])
        self.assertLess(wrap, 4 * np.quantile(d, 0.999))

    def test_effects_complete_and_click_free(self):
        fx = S.effects(SR)
        for name in ("gate", "lap", "best", "finish", "count", "go", "crash", "boom", "boom_big", "ring", "pickup",
                     "drop", "broken", "combo", "click", "ghost_ahead", "ghost_behind", "trick1", "trick5"):
            self.assertIn(name, fx)
        for name, x in fx.items():
            self.assertTrue(np.all(np.isfinite(x)), name)
            self.assertLessEqual(np.abs(x).max(), 0.91, name)
            self.assertLess(abs(x[0]), 0.05, f"{name}: Anfang")
            self.assertLess(abs(x[-1]), 0.01, f"{name}: Ende")
            self.assertIn(name, S.FX_GAIN)
        self.assertGreater(len(fx["boom_big"]), len(fx["boom"]))
        self.assertGreater(peak_freq(fx["trick5"][:4096]), peak_freq(fx["trick1"][:4096]))


class Settings(unittest.TestCase):
    def test_defaults_on_medium(self):
        s = {}
        S.ensure(s)
        self.assertTrue(s["snd_on"])
        for k in S.VOL_KEYS:
            self.assertTrue(0.4 <= s[k] <= 0.7, k)
        s2 = {"snd_master": 3, "snd_on": "kaputt"}
        S.ensure(s2)
        self.assertEqual(s2["snd_master"], 1.0)
        self.assertTrue(s2["snd_on"])

    def test_change_and_menu(self):
        s = {}
        S.ensure(s)
        self.assertTrue(S.change(s, "snd_master", 1))
        self.assertEqual(s["snd_master"], 0.6)
        for _ in range(20):
            S.change(s, "snd_fx", -1)
        self.assertEqual(s["snd_fx"], 0.0)
        self.assertTrue(S.change(s, "snd_on", 1))
        self.assertFalse(s["snd_on"])
        self.assertFalse(S.change(s, "tilt", 1))
        v = S.menu_values(s)
        self.assertEqual(v["snd_master"], "60 %")
        self.assertEqual(v["snd_on"], "aus")
        self.assertEqual(S.menu_values(s, ok=False)["snd_on"], "kein Audiogerät")
        keys = {it["key"] for it in S.MENU}
        self.assertTrue({"snd_on", "snd_master", "snd_motor", "snd_fx", "back"} <= keys)


class MotorLevel(unittest.TestCase):
    def test_all_three_physics(self):
        from autopilot.freefly.game import DRAG
        from autopilot.freefly.physics import make_drone
        from autopilot.sim import SimDrone, SimParams
        from autopilot.sysid import load_model
        rates, thrust = load_model()
        p = SimParams(hover_throttle=thrust.hover_throttle, thrust_exponent=thrust.exponent, drag=DRAG,
                      inflow=thrust.inflow, airmode=thrust.airmode)
        drones = {"classic": SimDrone(pos=(0, 50, 0), params=p, rates=rates),
                  "liftoff": make_drone("liftoff", (0, 50, 0), rates, thrust, DRAG),
                  "real": make_drone("real", (0, 50, 0), rates, thrust, DRAG, wind="aus")}
        for kind, d in drones.items():
            res = []
            for thr in (0.1, 0.5, 1.0):
                for _ in range(400):
                    d.step(thr, 0, 0, 0, 0.002)
                lv = S.motor_levels(d)
                self.assertEqual(len(lv), 4)
                res.append(sum(lv) / 4)
            self.assertLess(res[0], res[1], kind)
            self.assertLess(res[1], res[2], kind)
            self.assertGreater(res[2], 0.85, kind)

    def test_real_physics_hears_single_rotors(self):
        d = types.SimpleNamespace(w=[100.0, 200.0, 300.0, 400.0], w_bench=400.0)
        self.assertEqual(S.motor_levels(d), [0.25, 0.5, 0.75, 1.0])


class FakeMixer:
    """Mixer ohne Gerät: init scheitert wie bei fehlender Soundkarte."""

    def get_init(self):
        return None

    def init(self, *a, **k):
        raise RuntimeError("No available audio device")


def fake_flight(**kw):
    d = types.SimpleNamespace(motor=0.3, vel=(0.0, 0.0, 0.0), pos=(0, 1, 0))
    f = types.SimpleNamespace(drone=d, armed=True, crashed_at=None, frozen=False, next_gate=0, last_lap=None,
                              mode="race", game=None, crash_vel=(0.0, -8.0, 0.0))
    f.__dict__.update(kw)
    return f


class Fallback(unittest.TestCase):
    def test_no_device_runs_silently(self):
        s = S.Sound({}, mixer=FakeMixer(), threaded=False)
        self.assertFalse(s.ok)
        self.assertIn("audio device", s.reason)
        fl = fake_flight()
        for i in range(5):                                     # nichts darf werfen
            fl.next_gate = i
            s.update(fl, None, None, False, (0.5, 0, 0, 0))
        s.play("gate")
        s.click()
        s.boom(True)
        self.assertFalse(s.toggle())
        s.close()
        self.assertGreater(s.counts.get("gate", 0), 0)       # Ereignisse werden trotzdem erkannt

    def test_without_pygame_and_env_off(self):
        s = S.Sound({}, mixer=None, threaded=False)
        if S.pygame is None:
            self.assertFalse(s.ok)
        old = os.environ.get("FREEFLY_TON")
        os.environ["FREEFLY_TON"] = "0"
        try:
            s = S.Sound({}, threaded=False)
            self.assertFalse(s.ok)
            self.assertEqual(s.reason, "FREEFLY_TON=0")
        finally:
            if old is None:
                os.environ.pop("FREEFLY_TON", None)
            else:
                os.environ["FREEFLY_TON"] = old

    def test_quiet_pre_init_uses_dummy_driver(self):
        old = os.environ.get("SDL_AUDIODRIVER"), os.environ.get("FREEFLY_TON")
        os.environ.pop("FREEFLY_TON", None)
        try:
            os.environ.pop("SDL_AUDIODRIVER", None)
            S.pre_init(quiet=True)
            self.assertEqual(os.environ.get("SDL_AUDIODRIVER"), "dummy")
            os.environ.pop("SDL_AUDIODRIVER", None)
            S.pre_init(quiet=False)
            self.assertIsNone(os.environ.get("SDL_AUDIODRIVER"))
        finally:
            for k, v in zip(("SDL_AUDIODRIVER", "FREEFLY_TON"), old):
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


class Events(unittest.TestCase):
    def sound(self):
        return S.Sound({}, mixer=FakeMixer(), threaded=False)    # Ereignisse ohne Gerät prüfen

    def test_gate_lap_best_crash(self):
        s, fl = self.sound(), fake_flight()
        s.update(fl)
        fl.next_gate = 1
        s.update(fl)
        self.assertEqual(s.counts, {"gate": 1})
        fl.next_gate, fl.last_lap = 2, 21.5
        s.update(fl)
        self.assertEqual(s.counts.get("lap"), 1)
        s.settings["best_lap"] = 20.0
        fl.next_gate, fl.last_lap = 3, 20.0
        s.update(fl)
        self.assertEqual(s.counts.get("best"), 1)
        fl.crashed_at = time.perf_counter()
        s.update(fl)
        self.assertEqual(s.counts.get("crash"), 1)
        s.update(fl)
        self.assertEqual(s.counts.get("crash"), 1)              # nur einmal
        fl.drone = types.SimpleNamespace(motor=0.0, vel=(0, 0, 0))   # Neustart: neue Drohne, Tor 0
        fl.crashed_at, fl.next_gate = None, 0
        s.update(fl)
        self.assertEqual(s.counts.get("gate"), 1)

    def test_bomb_mode_no_crash_thump(self):
        s, fl = self.sound(), fake_flight(mode="bomb")
        s.update(fl)
        fl.crashed_at = time.perf_counter()
        s.update(fl)
        self.assertNotIn("crash", s.counts)

    def test_countdown_and_go(self):
        from autopilot.freefly.restart import RestartSeq
        s, fl = self.sound(), fake_flight()
        seq = RestartSeq()
        t0 = 100.0
        seq.begin(t0, "crash", "ABSTURZ", "", None, (1, 1, 1, 1), lambda: None)
        t = t0
        while t < t0 + seq.t_end + 0.5:
            seq.update(t, fl)
            s.update(fl, seq, t)
            t += 0.005
        self.assertEqual(s.counts.get("count"), 3)
        self.assertEqual(s.counts.get("go"), 1)

    def test_game_modes(self):
        s, fl = self.sound(), fake_flight()
        rings = types.SimpleNamespace(got=[False, False])
        fl.game = rings
        s.update(fl)
        rings.got[0] = True
        s.update(fl)
        self.assertEqual(s.counts.get("ring"), 1)
        pkg = types.SimpleNamespace(carry=False, delivered=0, broken=0)
        fl.game = pkg
        s.update(fl)
        pkg.carry = True
        s.update(fl)
        pkg.carry, pkg.delivered = False, 1
        s.update(fl)
        pkg.carry = True
        s.update(fl)
        pkg.carry, pkg.broken = False, 1
        s.update(fl)
        self.assertEqual((s.counts.get("pickup"), s.counts.get("drop"), s.counts.get("broken")), (2, 1, 1))
        fs = types.SimpleNamespace(log=[], score=0, combo_n=0)
        fl.game = fs
        s.update(fl)
        for i in range(3):
            fs.log.append({"name": "ROLLE"})
            fs.combo_n += 1
            s.update(fl)
        fs.score, fs.combo_n = 1350, 0                          # Kombo gutgeschrieben
        s.update(fl)
        self.assertEqual(s.counts.get("trick1"), 1)
        self.assertEqual(s.counts.get("trick3"), 1)
        self.assertEqual(s.counts.get("combo"), 1)

    def test_ghost_delta_optional(self):
        s, fl = self.sound(), fake_flight()
        g = types.SimpleNamespace(delta=None)
        fl.game = g
        s.update(fl)
        g.delta = (-0.3, 2, 1.0)
        s.update(fl)
        g.delta = (0.5, 3, 2.0)
        s.update(fl)
        g.delta = (0.5, 0, 3.0)                                  # Ziel: Runde klingt schon
        s.update(fl)
        self.assertEqual((s.counts.get("ghost_ahead"), s.counts.get("ghost_behind")), (1, 1))
        s.settings["snd_ghost"] = False
        g.delta = (-0.1, 4, 4.0)
        s.update(fl)
        self.assertEqual(s.counts.get("ghost_ahead"), 1)


@unittest.skipIf(pygame is None, "pygame fehlt")
class DummyDevice(unittest.TestCase):
    """Echter pygame-Mixer auf dem stummen Treiber: nie Ton auf dem Lautsprecher."""

    @classmethod
    def setUpClass(cls):
        cls.old = os.environ.get("SDL_AUDIODRIVER")
        os.environ["SDL_AUDIODRIVER"] = "dummy"
        pygame.mixer.quit()

    @classmethod
    def tearDownClass(cls):
        pygame.mixer.quit()
        if cls.old is None:
            os.environ.pop("SDL_AUDIODRIVER", None)
        else:
            os.environ["SDL_AUDIODRIVER"] = cls.old

    def test_stream_effects_toggle(self):
        s = S.Sound({}, threaded=False)
        self.assertTrue(s.ok, s.reason)
        fl = fake_flight()
        fl.drone.vel = (25.0, 0.0, 0.0)
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < 0.4:
            s.update(fl, None, None, False, (0.6, 0, 0, 0))
            s.feed()
            time.sleep(0.004)
        self.assertTrue(s.motor_ch.get_busy())
        self.assertGreater(s.motor_target[1], 0.0)
        self.assertGreater(s.wind_vol, 0.0)
        self.assertEqual(s.underruns, 0)
        s.play("boom_big")
        s.update(fl, None, None, True)                           # Menü: Motor aus
        self.assertEqual(s.motor_target[1], 0.0)
        self.assertFalse(s.toggle())
        self.assertEqual(S.Sound.gain(s, "fx"), 0.0)
        s.close()
        self.assertTrue(s.ok)


if __name__ == "__main__":
    unittest.main()
