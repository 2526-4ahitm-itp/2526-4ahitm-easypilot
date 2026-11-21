"""Ton im Freiflug (pygame.mixer): Motor, Fahrtwind, Effekte – alles synthetisch (numpy), keine Dateien.

Motor: ein Strom (MotorSynth), den ein kleiner Thread in 30-ms-Blöcken über Channel.queue lückenlos nachschiebt.
Phase, Tonhöhe und Lautstärke gleiten stetig über die Blockgrenzen (kein Knacksen, auch bei Gasstößen).
Tonhöhe folgt der Motordrehzahl aus der Physik (motor_levels: Klassisch, Liftoff-nah, Realistisch mit den vier
echten Rotoren), Lautstärke Drehzahl und Gas. Vier leicht verstimmte Motoren schweben gegeneinander,
dazu Propellerflattern (Amplitudenmodulation) und Luftrauschen aus nahtlosen Rausch-Loops (FFT, periodisch).
Fahrtwind: nahtloser Rausch-Loop, Lautstärke nach Geschwindigkeit.
Effekte: Tor, Runde, Bestzeit, Countdown, LOS, Absturz, Explosion, Ring, Paket (holen/absetzen/kaputt),
Trick, Kombo, Menü-Klick, Geist-Abstand. Ereignisse erkennt update() am Spielzustand (Flight, Spielmodus,
Neustart-Ablauf), __main__ braucht nur wenige Aufrufe.

Ohne Audiogerät oder wenn mixer.init scheitert: Sound.ok = False, alles wird still übergangen.
Testläufe (--bench, unsichtbares Fenster) laufen mit SDL_AUDIODRIVER=dummy (pre_init(quiet=True)):
gleiche Rechenarbeit, aber nie Ton auf dem Lautsprecher. FREEFLY_TON=0 schaltet den Ton ganz ab,
FREEFLY_TON=1 erzwingt echten Ton auch im Testlauf.
Menü „Ton …“: An/Aus (Taste N), Lautstärke Gesamt / Motor / Effekte, Fahrtwind, Geist-Pieps.
"""
import math
import os
import threading
import time

import numpy as np

try:
    import pygame
except ImportError:                      # CI ohne pygame: Synthese bleibt testbar
    pygame = None

SR = 44100              # Hz, Wunsch-Abtastrate (pre_init); gerechnet wird mit der echten des Mixers
BUFFER = 512            # Samples Mixer-Puffer (11,6 ms)
CHUNK_S = 0.03          # s Block des Motor-Stroms (einer spielt, einer wartet: ~30-60 ms Vorlauf)
CHUNK_MAX = 0.06        # s: nach Aussetzern (Sim hing) werden die Blöcke bis hierhin länger
F_LO, F_HI = 55.0, 520.0     # Hz Drehfrequenz Leerlauf .. Vollgas (5"-Motor: ~30 000 rpm = 500 Hz)
IDLE = 0.06             # Mindest-Drehzahl scharf (Betaflight Motor-Idle)
MOTOR_CH, WIND_CH = 0, 1
N_CHANNELS = 24

# ------------------------------------------------------------------ Einstellungen / Menü
DEFAULTS = {"snd_on": True, "snd_master": 0.5, "snd_motor": 0.6, "snd_fx": 0.7, "snd_wind": True, "snd_ghost": True}
VOL_KEYS = ("snd_master", "snd_motor", "snd_fx")
MENU = [{"label": "Ton (N)", "kind": "toggle", "key": "snd_on"},
        {"label": "Lautstärke Gesamt", "kind": "value", "key": "snd_master"},
        {"label": "Lautstärke Motor", "kind": "value", "key": "snd_motor"},
        {"label": "Lautstärke Effekte", "kind": "value", "key": "snd_fx"},
        {"label": "Fahrtwind", "kind": "toggle", "key": "snd_wind"},
        {"label": "Geist-Pieps an den Toren", "kind": "toggle", "key": "snd_ghost"},
        {"label": "Zurück", "kind": "action", "key": "back"}]


def ensure(s):
    """Neue Einstellungen vorbelegen: Ton an, mittlere Lautstärke."""
    for k, v in DEFAULTS.items():
        if k in VOL_KEYS:
            try:
                s[k] = round(max(0.0, min(1.0, float(s.get(k, v)))), 1)
            except (TypeError, ValueError):
                s[k] = v
        elif not isinstance(s.get(k), bool):
            s[k] = v


def menu_values(s, ok=True):
    onoff = lambda k: "an" if s.get(k) else "aus"
    return {"snd_on": (onoff("snd_on") if ok else "kein Audiogerät"),
            **{k: f"{round(s[k] * 100)} %" for k in VOL_KEYS},
            "snd_wind": onoff("snd_wind"), "snd_ghost": onoff("snd_ghost")}


def change(s, key, direction):
    """True, wenn der Schalter zu diesem Modul gehört."""
    if key in VOL_KEYS:
        s[key] = round(max(0.0, min(1.0, s.get(key, 0.5) + 0.1 * (direction or 1))), 1)
    elif key in ("snd_on", "snd_wind", "snd_ghost"):
        s[key] = not s.get(key)
    else:
        return False
    return True


# ------------------------------------------------------------------ Drehzahl aus der Physik
def motor_level(d):
    """Motordrehzahl 0..1 (≈ Anteil Vollgas-Drehzahl) für sim.SimDrone, physics.LiftoffDrone, physics_real.RealDrone."""
    w, wb = getattr(d, "w", None), getattr(d, "w_bench", None)
    if w and wb:                                     # Realistisch: echte Rotordrehzahlen
        return max(0.0, min(1.2, sum(w) / (len(w) * wb)))
    m = getattr(d, "motor", None)
    if m is not None and not hasattr(d, "w"):        # Liftoff-nah: Drehzahl-Zustand 0..1
        return max(0.0, min(1.0, float(m)))
    sticks = getattr(d, "sticks", (0.0,))            # Klassisch (sim.py): Gas; der Schub fällt im Steigflug (Inflow),
    return max(0.0, min(1.0, sticks[0]))             # die Drehzahl eines entlasteten Motors aber nicht


def motor_levels(d):
    """Vier Drehzahlen 0..1: bei „Realistisch“ die echten Rotoren (Rollen/Nicken hört man), sonst viermal motor_level."""
    w, wb = getattr(d, "w", None), getattr(d, "w_bench", None)
    if w and wb and len(w) == 4:
        return [max(0.0, min(1.2, x / wb)) for x in w]
    return [motor_level(d)] * 4


def level_freq(level):
    """Drehfrequenz in Hz zur Drehzahl 0..1."""
    return F_LO + (F_HI - F_LO) * max(0.0, min(1.2, level))


# ------------------------------------------------------------------ Synthese (reines numpy)
def _shaped_noise(n, sr, shape, rng, channels=2):
    """Periodisches Rauschen (Länge n, nahtlos loopbar): weißes Spektrum mal shape(f), zurück per irfft."""
    f = np.fft.rfftfreq(n, 1.0 / sr)
    g = shape(f)
    out = []
    for _ in range(channels):
        spec = (rng.standard_normal(len(f)) + 1j * rng.standard_normal(len(f))) * g
        spec[0] = 0.0
        x = np.fft.irfft(spec, n)
        out.append(x / (np.sqrt(np.mean(x * x)) + 1e-12))
    return np.stack(out, axis=1)


def _wavetable(level, size=4096):
    """Eine Periode Motorton: Grundton + Obertöne (3-Blatt: 3. und 6. stark), hohe Drehzahl = dumpfere Obertöne."""
    harm = np.array([0.30, 0.22, 1.0, 0.28, 0.16, 0.42, 0.10, 0.07, 0.12])
    harm = harm * np.exp(-np.arange(1, 10) * (0.05 + 0.10 * level))
    ph = np.arange(size) / size * 2 * np.pi
    rng = np.random.default_rng(4)
    x = sum(a * np.sin(h * ph + rng.uniform(0, 2 * np.pi)) for h, a in enumerate(harm, 1))
    return x / (np.sqrt(np.mean(x * x)) + 1e-12)


class MotorSynth:
    """Motorton als Strom (reines numpy): render(n, Drehzahlen, Lautstärke) liefert den nächsten Block.
    Phase, Tonhöhe und Lautstärke laufen über Blockgrenzen stetig weiter (lineares Gleiten im Block) ->
    kein Knacksen, egal wie schnell sich Gas ändert. Vier Motoren leicht verstimmt (Schwebung),
    Propellerflattern als Amplitudenmodulation, Luftrauschen aus zwei nahtlosen Rausch-Loops."""

    DETUNE = (0.0, 0.007, -0.006, 0.013)
    PAN = (0.30, 0.70, 0.42, 0.58)

    def __init__(self, sr=SR, seed=2):
        self.sr = sr
        self.tables = [_wavetable(l) for l in (0.0, 0.5, 1.0)]
        self.size = len(self.tables[0])
        self.phase = np.zeros(4)                       # Perioden (0..1) je Motor
        self.fl_phase = 0.0
        self.f = np.full(4, F_LO)                      # Hz, Stand am Ende des letzten Blocks
        self.gain = 0.0
        self.level = 0.0
        rng = np.random.default_rng(seed)
        n = int(sr * 2.0)                              # 2 s Rauschen, periodisch (FFT) -> nahtlos
        self.n_lo = _shaped_noise(n, sr, lambda f: (f > 30) / (1 + (f / 700.0) ** 2), rng)
        self.n_hi = _shaped_noise(n, sr, lambda f: np.exp(-((f - 2600) / 1700.0) ** 2), rng)
        self.n_pos = 0

    air = 1.0          # Luftrauschen im Motor (0..1); bei Fahrtwind „aus“ fast weg – klingt sonst wie Wind

    def render(self, n, levels, gain):
        """n Samples (n x 2, float). levels: 4 Drehzahlen 0..1, gain: Ziel-Lautstärke 0..1."""
        sr = self.sr
        f1 = np.array([level_freq(l) for l in levels]) * (1.0 + np.array(self.DETUNE))
        ramp = (np.arange(1, n + 1) / n)
        lvl1 = float(np.mean(levels))
        out = np.zeros((n, 2))
        g = self.gain + (gain - self.gain) * ramp                     # Lautstärke gleitet
        lv = self.level + (lvl1 - self.level) * ramp
        if self.gain < 1e-5 and gain < 1e-5:                         # still: nur Phasen weiterdrehen
            self.phase = (self.phase + (self.f + f1) / 2 * n / sr) % 1.0
            self.f, self.level = f1, lvl1
            self.n_pos = (self.n_pos + n) % len(self.n_lo)
            return out
        mixw = np.clip(lv * 2.0, 0.0, 2.0)                           # Klangfarbe: Tabelle 0..2 überblenden
        i0 = np.minimum(mixw.astype(int), 1)
        fr = mixw - i0
        for m in range(4):
            f = self.f[m] + (f1[m] - self.f[m]) * ramp                # Tonhöhe gleitet
            ph = self.phase[m] + np.cumsum(f) / sr
            self.phase[m] = ph[-1] % 1.0
            idx = ((ph % 1.0) * self.size).astype(int) % self.size
            t0, t1, t2 = (t[idx] for t in self.tables)
            x = np.where(i0 == 0, t0 * (1 - fr) + t1 * fr, t1 * (1 - fr) + t2 * fr)
            out[:, 0] += x * (1 - self.PAN[m])
            out[:, 1] += x * self.PAN[m]
        flut = 9.0 + 14.0 * lv                                        # Propellerflattern 9..23 Hz
        fph = self.fl_phase + np.cumsum(flut) / sr
        self.fl_phase = fph[-1] % 1.0
        am = 1.0 + 0.12 * np.sin(2 * np.pi * fph) + 0.05 * np.sin(2 * np.pi * 1.5 * fph + 1.0)
        out *= (0.25 * am)[:, None]
        k = (self.n_pos + np.arange(n)) % len(self.n_lo)
        self.n_pos = (self.n_pos + n) % len(self.n_lo)
        out += self.air * (0.10 + 0.12 * lv)[:, None] * self.n_lo[k] + (0.03 + 0.22 * lv)[:, None] * self.n_hi[k] * am[:, None]
        self.f, self.gain, self.level = f1, gain, lvl1
        return np.tanh(out * (0.8 * g)[:, None])       # weich begrenzt: bei 100 % kein Übersteuern


def wind_loop(sr=SR, seconds=2.0, seed=7):
    """Nahtloser Fahrtwind: tiefes, böiges Rauschen (2 s, Böen ganzzahlig je Loop)."""
    n = int(round(sr * seconds))
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    x = _shaped_noise(n, sr, lambda f: (f > 25) / (1 + (f / 350.0) ** 1.6) + 0.15 / (1 + ((f - 900) / 500) ** 2), rng)
    gust = 1.0 + 0.25 * np.sin(2 * np.pi * 1.0 * t) + 0.15 * np.sin(2 * np.pi * 2.5 * t + 2.0)
    x *= gust[:, None]
    return x * (0.25 / (np.sqrt(np.mean(x * x)) + 1e-12))


def _env(n, sr, attack=0.003, decay=0.2, hold=0.0):
    t = np.arange(n) / sr
    e = np.minimum(1.0, t / max(attack, 1e-4)) * np.exp(-np.maximum(0.0, t - attack - hold) / decay)
    tail = min(n, int(0.004 * sr))                      # letzte 4 ms auf 0: kein Knacksen am Ende
    if tail:
        e[-tail:] *= np.linspace(1.0, 0.0, tail)
    return e


def tone(freqs, seconds, sr=SR, decay=0.2, attack=0.003, amps=None, glide=1.0, square=0.0):
    """Ton aus Teiltönen mit Hüllkurve; glide: Endfrequenz/Startfrequenz (Gleiten)."""
    n = int(sr * seconds)
    t = np.arange(n) / sr
    k = np.log(glide) / seconds if glide != 1.0 else 0.0
    x = np.zeros(n)
    for f, a in zip(freqs, amps or [1.0] * len(freqs)):
        ph = 2 * np.pi * f * (np.expm1(k * t) / k if k else t)
        x += a * (np.sin(ph) + square * np.sin(3 * ph) / 3)
    return x * _env(n, sr, attack, decay)


def noise_burst(seconds, sr=SR, cutoff=1200.0, decay=0.15, attack=0.002, seed=3, sweep=None):
    n = int(sr * seconds)
    rng = np.random.default_rng(seed)
    if sweep is None:
        x = _shaped_noise(n, sr, lambda f: 1 / (1 + (f / cutoff) ** 2), rng, channels=1)[:, 0]
    else:                                               # Bandpass, der von sweep[0] nach sweep[1] wandert (Whoosh)
        x = np.zeros(n)
        parts = 8
        seg = n // parts
        for i in range(parts):
            fc = sweep[0] * (sweep[1] / sweep[0]) ** (i / (parts - 1))
            y = _shaped_noise(n, sr, lambda f, fc=fc: np.exp(-((f - fc) / (0.5 * fc)) ** 2), rng, channels=1)[:, 0]
            w = np.clip(1 - np.abs(np.arange(n) - (i + 0.5) * seg) / seg, 0, 1)
            x += y * w
    return x * 0.5 * _env(n, sr, attack, decay)


def seq(*parts, gap=0.0, sr=SR):
    """Töne hintereinander (Arpeggio)."""
    g = np.zeros(int(sr * gap))
    out = []
    for p in parts:
        out += [p, g]
    return np.concatenate(out)


def mix(*parts):
    n = max(len(p) for p in parts)
    out = np.zeros(n)
    for p in parts:
        out[:len(p)] += p
    return out


def effects(sr=SR):
    """Alle Effekte als Mono-float-Arrays (Spitze ~0,9)."""
    T = lambda *a, **k: tone(*a, sr=sr, **k)
    N = lambda *a, **k: noise_burst(*a, sr=sr, **k)
    note = lambda f, s=0.11, d=0.08: T([f, 2 * f], s, decay=d, amps=[1, 0.25])
    fx = {
        "gate": T([1568, 2349, 3136], 0.32, decay=0.12, amps=[1, 0.45, 0.2]),
        "lap": seq(note(1047), note(1568, 0.28, 0.16), sr=sr),
        "best": seq(note(784, 0.09), note(988, 0.09), note(1175, 0.09), note(1568, 0.5, 0.25), sr=sr),
        "finish": seq(note(1175, 0.12), note(1568, 0.45, 0.25), sr=sr),
        "count": T([880], 0.14, decay=0.09, square=0.4),
        "go": T([1760, 880], 0.42, decay=0.2, amps=[1, 0.4], square=0.3),
        "crash": mix(T([75], 0.4, decay=0.12, glide=0.5), 1.6 * N(0.35, cutoff=900, decay=0.08, seed=11),
                     0.6 * N(0.12, cutoff=5000, decay=0.03, seed=12)),
        "boom": mix(1.4 * N(1.9, cutoff=350, decay=0.55, seed=21), 0.9 * T([48], 1.2, decay=0.45, glide=0.6),
                    1.2 * N(0.25, cutoff=4000, decay=0.05, seed=22)),
        "boom_big": mix(1.6 * N(2.6, cutoff=260, decay=0.8, seed=23), 1.0 * T([38], 1.6, decay=0.6, glide=0.55),
                        1.4 * N(0.3, cutoff=3500, decay=0.07, seed=24)),
        "ring": mix(T([1200], 0.22, decay=0.12, glide=1.5), 0.5 * T([2400], 0.35, decay=0.18, glide=1.5)),
        "pickup": seq(note(660, 0.08), note(990, 0.2, 0.12), sr=sr),
        "drop": mix(seq(note(990, 0.08), note(660, 0.22, 0.12), sr=sr), 0.8 * N(0.1, cutoff=400, decay=0.03, seed=31)),
        "broken": mix(1.4 * N(0.35, cutoff=2500, decay=0.09, seed=41), 0.8 * T([420], 0.45, decay=0.25, glide=0.35)),
        "combo": seq(note(1047, 0.07), note(1319, 0.07), note(1568, 0.07), note(2093, 0.35, 0.2), sr=sr),
        "click": T([2400], 0.03, decay=0.006, attack=0.0005),
        "ghost_ahead": T([1320], 0.09, decay=0.04),
        "ghost_behind": T([520], 0.12, decay=0.05),
        # Checkpoint-Rennen / Copium (modes.GhostRace): Zurückspulen, neuer bester Abschnitt (lila)
        "respawn": mix(0.8 * N(0.22, decay=0.08, sweep=(3000, 600), seed=61), 0.6 * T([440], 0.2, decay=0.1, glide=2.0)),
        "split_best": seq(note(1319, 0.06, 0.05), note(1976, 0.16, 0.1), sr=sr),
    }
    for i in range(1, 6):                               # Trick: Whoosh + Blip, je Kombo-Stufe höher
        f = 880 * 2 ** ((i - 1) * 3 / 12)
        fx[f"trick{i}"] = mix(0.7 * N(0.3, decay=0.12, sweep=(500, 2500), seed=50 + i), 0.7 * T([f, 1.5 * f], 0.18, decay=0.08))
    for k, x in fx.items():
        fx[k] = x * (0.9 / (np.max(np.abs(x)) + 1e-12))
    return fx


FX_GAIN = {"gate": 0.55, "lap": 0.7, "best": 0.8, "finish": 0.75, "count": 0.5, "go": 0.6, "crash": 0.85, "boom": 1.0,
           "boom_big": 1.0, "ring": 0.6, "pickup": 0.6, "drop": 0.6, "broken": 0.75, "combo": 0.7, "click": 0.25,
           "ghost_ahead": 0.3, "ghost_behind": 0.3, "respawn": 0.5, "split_best": 0.45,
           **{f"trick{i}": 0.55 for i in range(1, 6)}}


# ------------------------------------------------------------------ Mixer
def pre_init(quiet=False):
    """Vor pygame.init(): Mixer-Format festlegen; Testläufe (quiet) auf den stummen SDL-Treiber."""
    env = os.environ.get("FREEFLY_TON")
    if quiet and env != "1":
        os.environ["SDL_AUDIODRIVER"] = "dummy"
    if pygame is not None:
        try:
            pygame.mixer.pre_init(SR, -16, 2, BUFFER)
        except Exception:
            pass


def _to_sound(mixer, x):
    """float-Array (n,) oder (n,2) -> mixer.Sound im Format des Mixers."""
    freq, fmt, ch = mixer.get_init()
    if x.ndim == 1:
        x = np.repeat(x[:, None], 2, axis=1)
    x = x[:, :1] if ch == 1 else x if ch == 2 else np.repeat(x[:, :1], ch, axis=1)
    x = np.clip(x, -1.0, 1.0)
    if fmt == -16:
        a = (x * 32000).astype(np.int16)
    elif fmt == 32:
        a = x.astype(np.float32)
    elif fmt == 16:
        a = (x * 32000 + 32768).astype(np.uint16)
    else:
        raise ValueError(f"Mixer-Format {fmt} nicht unterstützt")
    return mixer.Sound(buffer=np.ascontiguousarray(a).tobytes())


class Sound:
    """Ton für den Sim. ok = False: kein Gerät / Fehler -> alle Aufrufe tun nichts (Sim läuft weiter)."""

    def __init__(self, settings=None, mixer=None, threaded=True):
        self.settings = settings if settings is not None else dict(DEFAULTS)
        ensure(self.settings)
        self.ok = False
        self.reason = ""
        self.mixer = mixer if mixer is not None else (pygame.mixer if pygame is not None else None)
        self.fx, self.wind = {}, None
        self.synth = None
        self.motor_target = ([0.0] * 4, 0.0)            # (Drehzahlen, Lautstärke): main schreibt, Thread liest
        self.wind_vol = 0.0
        self.t_last = None
        self.memo = {}
        self.played = []                                # (Name, Zeit) zuletzt gespielte Effekte (Tests)
        self.counts = {}                                # Name -> Anzahl (Ausgabe am Ende von --bench)
        self.underruns = 0
        self._t_until = 0.0
        self._alive = False
        if os.environ.get("FREEFLY_TON") == "0":
            self.reason = "FREEFLY_TON=0"
            return
        if self.mixer is None:
            self.reason = "pygame fehlt"
            return
        try:
            if not self.mixer.get_init():
                self.mixer.init(SR, -16, 2, BUFFER)
            self.sr = self.mixer.get_init()[0]
            self.mixer.set_num_channels(N_CHANNELS)
            self.mixer.set_reserved(2)                  # 0 Motor (Strom), 1 Wind; Effekte nehmen die übrigen
            self.motor_ch, self.wind_ch = self.mixer.Channel(MOTOR_CH), self.mixer.Channel(WIND_CH)
            self.fx = {k: _to_sound(self.mixer, x) for k, x in effects(self.sr).items()}
            self.wind = _to_sound(self.mixer, wind_loop(self.sr))
            self.synth = MotorSynth(self.sr)
            self.chunk = int(self.sr * CHUNK_S)
            self.ok = True
        except Exception as e:                          # kein Audiogerät, Treiber, Format …
            self.ok, self.reason = False, f"{type(e).__name__}: {e}"
            return
        self._alive = True
        if threaded:
            self._thread = threading.Thread(target=self._feeder, name="freefly-ton", daemon=True)
            self._thread.start()

    def _fail(self, e):
        self.ok, self.reason = False, f"{type(e).__name__}: {e}"
        self._alive = False
        try:
            self.mixer.stop()
        except Exception:
            pass

    # -------------------------------------------------------------- Motor-Strom (Thread)
    def feed(self):
        """Nächsten Motor-Block einreihen, wenn nötig. True, wenn ein Block erzeugt wurde."""
        c = self.motor_ch
        busy = c.get_busy()
        if busy and c.get_queue() is not None:
            return False
        now = time.perf_counter()
        levels, gain = self.motor_target
        if not busy:
            if now < self._t_until - 0.004:             # Wechsel zum wartenden Block: kurz „frei“, kein Aussetzer
                return False
            if self.synth.gain > 0:                     # echter Aussetzer (Sim hing): weich von 0 einblenden
                self.underruns += 1                     # und ab jetzt längere Blöcke (mehr Vorlauf, bis 60 ms)
                self.chunk = min(int(self.sr * CHUNK_MAX), self.chunk + int(self.sr * 0.01))
            self.synth.gain = 0.0
            c.play(_to_sound(self.mixer, self.synth.render(self.chunk, levels, gain)))
            c.set_volume(1.0)
            self._t_until = now + self.chunk / self.sr
            return True
        c.queue(_to_sound(self.mixer, self.synth.render(self.chunk, levels, gain)))
        self._t_until = now + 2 * self.chunk / self.sr  # laufender Block (≤ 1) + neuer Block
        return True

    def _feeder(self):
        while self._alive:
            try:
                self.feed()
            except Exception as e:                      # z. B. pygame.quit() beim Fenster-Wechsel
                if self._alive:
                    self._fail(e)
                return
            time.sleep(self.chunk / self.sr / 4)

    def close(self):
        self._alive = False
        t = getattr(self, "_thread", None)               # erst den Motor-Thread enden lassen: sonst greift er nach
        if t is not None and t.is_alive() and t is not threading.current_thread():   # pygame.quit() noch auf
            t.join(0.5)                                   # den Mixer zu (Segfault beim Beenden / F)
        self.stop()

    # -------------------------------------------------------------- Lautstärke, Effekte
    def gain(self, kind):
        s = self.settings
        if not s.get("snd_on", True):
            return 0.0
        return s["snd_master"] * (s["snd_motor"] if kind == "motor" else s["snd_fx"])

    def toggle(self):
        """Taste N: stumm / Ton an. Der Motor blendet weich aus (Strom läuft still weiter)."""
        self.settings["snd_on"] = not self.settings.get("snd_on", True)
        if not self.settings["snd_on"] and self.ok:
            self.motor_target = ([0.0] * 4, 0.0)
            try:
                for i in range(2, N_CHANNELS):
                    self.mixer.Channel(i).fadeout(60)
            except Exception as e:
                self._fail(e)
        return self.settings["snd_on"]

    def play(self, name, vol=1.0):
        """Effekt abspielen (freier Kanal; sind alle belegt, wird der älteste Effekt ersetzt)."""
        self.played.append((name, time.perf_counter()))
        del self.played[:-50]
        self.counts[name] = self.counts.get(name, 0) + 1
        if not self.ok or name not in self.fx:
            return
        g = self.gain("fx") * FX_GAIN.get(name, 0.6) * vol
        if g <= 0.001:
            return
        try:
            c = self.mixer.find_channel(True)
            if c is not None:
                c.set_volume(min(1.0, g))
                c.play(self.fx[name])
                c.set_volume(min(1.0, g))
        except Exception as e:
            self._fail(e)

    def click(self):
        self.play("click")

    def boom(self, big=False):
        self.play("boom_big" if big else "boom")

    def stop(self):
        if self.ok:
            try:
                self.mixer.stop()
            except Exception:
                pass

    # -------------------------------------------------------------- jeden Frame
    def update(self, flight, seq=None, now=None, in_menu=False, sticks=(0.0, 0.0, 0.0, 0.0)):
        """Motor-Ziel und Wind setzen, Ereignisse (Tor, Runde, Absturz …) erkennen. Kostet ~20 µs."""
        now = time.perf_counter() if now is None else now
        dt = 0.016 if self.t_last is None else max(0.0, min(0.1, now - self.t_last))
        self.t_last = now
        self.events(flight, seq, now)
        if not self.ok:
            return
        try:
            d = flight.drone
            running = not in_menu and flight.armed and flight.crashed_at is None and not flight.frozen
            g = self.gain("motor") if running else 0.0
            levels = [max(IDLE, l) for l in motor_levels(d)] if running else self.motor_target[0]
            thr = max(0.0, min(1.0, sticks[0])) if sticks else 0.0
            lvl = sum(levels) / 4
            self.motor_target = (levels, g * (0.25 + 0.75 * min(1.0, lvl) ** 1.1) * (0.85 + 0.3 * thr))
            speed = math.sqrt(sum(v * v for v in d.vel))
            want = 0.0
            if self.synth is not None:
                self.synth.air = 1.0 if self.settings.get("snd_wind") else 0.15
            if running and self.settings.get("snd_wind"):
                want = self.gain("fx") * 0.9 * max(0.0, min(1.0, (speed - 4.0) / 32.0)) ** 1.4
            v = self.wind_vol + (want - self.wind_vol) * (1.0 - math.exp(-dt / 0.12))
            c = self.wind_ch
            if v > 0.003 and not c.get_busy():
                c.set_volume(0.0)
                c.play(self.wind, loops=-1)
                c.set_volume(0.0)
            if c.get_busy():
                if v <= 0.003 and want == 0.0:
                    c.fadeout(40)
                    v = 0.0
                elif abs(v - self.wind_vol) > 2e-3:
                    c.set_volume(min(1.0, v))
                else:
                    v = self.wind_vol
            self.wind_vol = v
        except Exception as e:
            self._fail(e)

    # -------------------------------------------------------------- Ereignisse aus dem Spielzustand
    def events(self, flight, seq, now):
        m, last = self.memo, dict(self.memo)
        d = flight.drone
        m["drone"] = id(d)
        same = last.get("drone") == id(d)
        # Tore und Runden (nur Rennen)
        m["gate"], m["lap"] = flight.next_gate, flight.last_lap
        m["best"] = self.settings.get("best_lap")
        if same and flight.mode == "race" and m["gate"] != last.get("gate"):
            if m["lap"] is not None and m["lap"] != last.get("lap"):
                rec = m["best"] is not None and m["best"] == m["lap"] and m["best"] != last.get("best")
                self.play("best" if rec else "lap")
            else:
                self.play("gate")
        # Absturz (Bomben-Modus: Explosion kommt über boom())
        m["crash"] = flight.crashed_at
        if m["crash"] is not None and last.get("crash") is None and "crash" in last:
            if flight.mode != "bomb":
                v = getattr(flight, "crash_vel", (0.0, 0.0, 0.0))
                sp = math.sqrt(sum(x * x for x in v))
                self.play("crash", 0.55 + 0.45 * min(1.0, sp / 15.0))
        # Countdown 3-2-1 und LOS (restart.RestartSeq)
        if seq is not None:
            from .restart import COUNT, FADE_IN
            n = None
            if getattr(seq, "active", False) and getattr(seq, "restarted", False):
                tc = now - seq.t0 - seq.t_switch - FADE_IN
                if tc >= 0:
                    n = 3 - int(tc / (COUNT / 3))
                    n = n if n >= 1 else None
            m["count"] = n
            if n is not None and n != last.get("count"):
                self.play("count")
            m["go"] = seq.done_at
            if m["go"] is not None and m["go"] != last.get("go"):
                self.play("go")
        # Spielmodi (modes.py): nur Zähler vergleichen, keine Hooks nötig
        g = getattr(flight, "game", None)
        m["game"] = id(g) if g is not None else None
        sg = m["game"] is not None and m["game"] == last.get("game")
        if g is None:
            return
        if hasattr(g, "got"):                                            # Ringe
            m["rings"] = sum(g.got)
            if sg and m["rings"] > last.get("rings", 0):
                self.play("ring")
        if hasattr(g, "carry"):                                          # Paket
            m["carry"], m["deliv"], m["broken"] = g.carry, g.delivered, g.broken
            if sg:
                if m["broken"] > last.get("broken", 0):
                    self.play("broken")
                elif m["deliv"] > last.get("deliv", 0):
                    self.play("drop")
                elif m["carry"] and not last.get("carry"):
                    self.play("pickup")
        if hasattr(g, "combo_n"):                                        # Freestyle
            m["tricks"], m["score"], m["combo_n"] = len(g.log), g.score, g.combo_n
            if sg:
                if m["tricks"] > last.get("tricks", 0):
                    self.play(f"trick{max(1, min(5, g.combo_n))}")
                if m["score"] > last.get("score", 0) and last.get("combo_n", 0) > 1:
                    self.play("combo")
        if hasattr(g, "respawns"):                                       # Checkpoint-Respawn, neuer bester Abschnitt
            m["resp"], m["bsplit"] = g.respawns, g.new_best_split
            if sg and m["resp"] > last.get("resp", 0):
                self.play("respawn")
            if sg and m["bsplit"] > last.get("bsplit", 0):
                self.play("split_best")
        if hasattr(g, "handovers"):                                      # Anlauf am Tor angekommen: Tor-Ton
            m["hand"] = g.handovers
            if sg and m["hand"] > last.get("hand", 0):
                self.play("gate")
        if hasattr(g, "delta"):                                          # Geist: Abstand an jedem Tor
            m["delta"] = g.delta[2] if g.delta else None
            if sg and m["delta"] is not None and m["delta"] != last.get("delta") and self.settings.get("snd_ghost"):
                if g.delta[1] != 0:                                      # Ziel: Runde/Bestzeit klingt schon
                    self.play("ghost_ahead" if g.delta[0] < 0 else "ghost_behind")
