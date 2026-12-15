"""Fernsteuerung im Spiel kalibrieren (Menü „Fernsteuerung kalibrieren“, Windows): mit Grafik statt Konsole.

Gleiche Rechnung wie pilot.calibrate (Konsole, Controller-Kalibrieren.bat):
  1. Ruhe: Sticks los, Gas unten -> Mitte jeder Achse
  2. je Funktion zwei Endlagen (Gas nur oben) -> die noch freie Achse, die sich am stärksten bewegt hat
  3. Datei wie pilot.calibrate: {"name", "axes": {throttle|yaw|pitch|roll: {axis, min, max, center[, unipolar]}}}
Neu: ohne Enter. Die Grafik zeigt, wohin die Sticks sollen; sobald sie sich von der letzten Lage deutlich
wegbewegt haben und ruhig stehen, misst das Spiel eine Sekunde (Balken). Danach Live-Test mit den neuen Werten.

Session ist reine Logik (Tests ohne Fenster), draw() zeichnet mit ui.Hud.
"""
import json
import math

STEPS = [  # id, Anweisung, Ziel links (Gieren, Gas), Ziel rechts (Rollen, Nicken); oben/rechts = +1
    ("rest", "Alle Sticks loslassen, Gas ganz UNTEN", (0, -1), (0, 0)),
    ("throttle_hi", "Gas ganz nach OBEN", (0, 1), (0, 0)),
    ("yaw_lo", "Gas runter, Gieren ganz nach LINKS", (-1, -1), (0, 0)),
    ("yaw_hi", "Gieren ganz nach RECHTS", (1, -1), (0, 0)),
    ("pitch_lo", "Nicken ganz ZURÜCK (rechter Stick runter)", (0, -1), (0, -1)),
    ("pitch_hi", "Nicken ganz NACH VORNE (rechter Stick hoch)", (0, -1), (0, 1)),
    ("roll_lo", "Rollen ganz nach LINKS", (0, -1), (-1, 0)),
    ("roll_hi", "Rollen ganz nach RECHTS", (0, -1), (1, 0)),
]
FUNCS = ("throttle", "yaw", "pitch", "roll")

REST_WAIT = 1.5      # s: so lange erst lesen lassen, bevor die Ruhe gemessen wird
STABLE_S = 0.5       # s ruhig ...
STABLE_RANGE = 0.04  # ... = keine Achse schwankt mehr als das
MOVE = 0.5           # so weit muss sich eine freie Achse gegenüber dem letzten Schritt bewegen
MEASURE_S = 1.0      # s messen
MIN_DIFF = 0.3       # wie pilot.calibrate: weniger Ausschlag = Achse nicht gefunden


def axis_value(spec, v):
    """Wie pilot.Controller._axis: Rohwert -> Gas 0..1 bzw. -1..1 um die Mitte."""
    lo, mid, hi = spec["min"], spec["center"], spec["max"]
    if spec.get("unipolar"):
        return min(1.0, max(0.0, (v - lo) / (hi - lo) if hi != lo else 0.0))
    if v >= mid:
        r = (v - mid) / (hi - mid) if hi != mid else 0.0
    else:
        r = (v - mid) / (mid - lo) if mid != lo else 0.0
    r = r if abs(r) > spec.get("deadband", 0.02) else 0.0
    return min(1.0, max(-1.0, r))


class Session:
    def __init__(self, name, n_axes, now, kind=None):
        self.name, self.n, self.kind = name, n_axes, kind
        self.start(now)

    def start(self, now):
        self.i = 0
        self.phase = "wait"                  # wait | measure | test | error
        self.t_step = now
        self.hist = []                       # (t, axes) der letzten STABLE_S
        self.samples = []
        self.measured = {}
        self.used = {}                       # Funktion -> Achse (fertig zugeordnet)
        self.config = None
        self.error = None
        self.progress = 0.0

    @property
    def step(self):
        return STEPS[min(self.i, len(STEPS) - 1)]

    def _stable(self, now):
        if not self.hist or now - self.hist[0][0] < STABLE_S * 0.9:
            return False
        cols = list(zip(*(a for _, a in self.hist)))
        return all(max(c) - min(c) <= STABLE_RANGE for c in cols)

    def _moved(self, axes):
        """Hat sich eine noch freie Achse gegenüber der letzten Messung deutlich bewegt?"""
        if self.i == 0:
            return True
        prev = self.measured[STEPS[self.i - 1][0]]
        free = set(range(self.n)) - set(self.used.values())
        return any(abs(axes[k] - prev[k]) >= MOVE for k in free)

    def feed(self, axes, now, force=False):
        """Jeden Frame mit den Roh-Achsen aufrufen. force (Enter): sofort messen."""
        axes = list(axes)[:self.n] + [0.0] * max(0, self.n - len(axes))
        self.hist = [(t, a) for t, a in self.hist if now - t <= STABLE_S] + [(now, axes)]
        if self.phase == "wait":
            ready = self._stable(now) and self._moved(axes)
            if self.i == 0:
                ready = ready and now - self.t_step >= REST_WAIT
            self.progress = 0.0
            if ready or force:
                self.phase, self.samples, self.t_measure = "measure", [], now
        if self.phase == "measure":
            self.samples.append(axes)
            first = self.samples[0]
            if not force and any(abs(a - b) > 0.15 for a, b in zip(axes, first)):
                self.phase = "wait"                    # wieder bewegt: nochmal ruhig halten
                return
            self.progress = min(1.0, (now - self.t_measure) / MEASURE_S)
            if self.progress >= 1.0 or (force and len(self.samples) >= 1 and now - self.t_measure >= MEASURE_S):
                self._done_step()

    def _done_step(self):
        sid = self.step[0]
        self.measured[sid] = [sum(c) / len(c) for c in zip(*self.samples)]
        if sid.endswith("_hi"):
            fn = sid[:-3]
            lo = self.measured["rest"] if fn == "throttle" else self.measured[fn + "_lo"]
            hi = self.measured[sid]
            free = [k for k in range(self.n) if k not in self.used.values()]
            ax = max(free, key=lambda k: abs(hi[k] - lo[k])) if free else None
            if ax is None or abs(hi[ax] - lo[ax]) < MIN_DIFF:
                self.phase = "error"
                self.error = f"{LABEL[fn]}: keine Achse hat sich deutlich bewegt"
                return
            self.used[fn] = ax
        self.i += 1
        self.samples, self.progress = [], 0.0
        if self.i >= len(STEPS):
            self._finish()
        else:
            self.phase, self.t_step = "wait", self.hist[-1][0] if self.hist else 0.0

    def _finish(self):
        rest = self.measured["rest"]
        axes = {}
        for fn in FUNCS:
            ax = self.used[fn]
            lo = rest if fn == "throttle" else self.measured[fn + "_lo"]
            hi = self.measured[fn + "_hi"]
            spec = {"axis": ax, "min": lo[ax], "max": hi[ax], "center": rest[ax]}
            if fn == "throttle":
                spec["unipolar"] = True
            axes[fn] = spec
        self.config = {"name": self.name, "axes": axes, "buttons": {}}
        if self.kind:
            self.config["kind"] = self.kind            # Gamepad: pad.open_pad liest dann dieselben Achsen
        self.phase = "test"

    def read(self, axes):
        """Test-Phase: (Gas, Gieren, Nicken, Rollen) mit der neuen Kalibrierung."""
        a = self.config["axes"]
        return tuple(axis_value(a[fn], axes[a[fn]["axis"]] if a[fn]["axis"] < len(axes) else 0.0) for fn in FUNCS)

    def save(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(self.config, indent=1), encoding="utf-8")
        tmp.replace(path)


LABEL = {"throttle": "Gas", "yaw": "Gieren", "pitch": "Nicken", "roll": "Rollen"}


# ------------------------------------------------------------------------------------------------ Grafik

class Art:
    """Texturen für die Fernsteuerung (einmal pro Fenster)."""

    def __init__(self, renderer):
        import pygame
        from .ui import _shape

        def ring(s, n):
            pygame.draw.circle(s, (255, 255, 255, 255), (n / 2, n / 2), n * 0.45, width=max(3, n // 18))

        def disc(s, n):
            pygame.draw.circle(s, (255, 255, 255, 255), (n / 2, n / 2), n * 0.47)

        def body(s, n):
            pygame.draw.rect(s, (255, 255, 255, 255), (0, n * 0.2, n, n * 0.6), border_radius=int(n * 0.12))

        def gimbal(s, n):
            pygame.draw.rect(s, (255, 255, 255, 255), (2, 2, n - 4, n - 4), width=max(3, n // 40),
                             border_radius=n // 6)
            w = max(2, n // 90)
            pygame.draw.line(s, (255, 255, 255, 110), (n / 2, n * 0.1), (n / 2, n * 0.9), w)
            pygame.draw.line(s, (255, 255, 255, 110), (n * 0.1, n / 2), (n * 0.9, n / 2), w)

        self.ring = renderer.texture(_shape(96, ring))
        self.disc = renderer.texture(_shape(96, disc))
        self.body = renderer.texture(_shape(512, body))
        self.gimbal = renderer.texture(_shape(256, gimbal))


MAGENTA = (1.0, 0.25, 0.9, 1.0)
GREEN = (0.4, 1.0, 0.6, 1.0)


def _segment(hud, x0, y0, x1, y1, width, tint):
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1:
        return
    hud.r.sprite(hud.shapes.white, (x0 + x1) / 2, (y0 + y1) / 2, length, width,
                 angle=math.atan2(dy, dx), tint=tint)


def draw(hud, art, session, axes, now, has_pad=True):
    r, T = hud.r, hud.text
    W, H = r.size
    s = hud.scale()
    r.begin_2d()
    hud.rect(W / 2, H / 2, W, H, (0.02, 0.03, 0.06, 0.82))
    T.draw("Fernsteuerung kalibrieren", W / 2, H * 0.1, int(46 * s))
    if not has_pad or session is None:
        T.draw("Keine Fernsteuerung gefunden", W / 2, H * 0.45, int(36 * s), tint=(1, 0.6, 0.5, 1))
        T.draw("USB-Datenkabel einstecken, Fernsteuerung einschalten    Esc = zurück", W / 2, H * 0.52, int(22 * s),
               bold=False)
        return

    # Fernsteuerung: Körper, zwei Kreuze
    bw = min(W * 0.62, 1100 * s)
    cx, cy = W / 2, H * 0.47
    r.sprite(art.body, cx, cy, bw, bw, tint=(0.13, 0.15, 0.2, 0.95))
    g = bw * 0.3
    left, right = (cx - bw * 0.25, cy), (cx + bw * 0.25, cy)
    for gx, gy in (left, right):
        r.sprite(art.gimbal, gx, gy, g, g, tint=(1, 1, 1, 0.55))
    T.draw("Gas / Gieren", left[0], cy + g * 0.62, int(18 * s), bold=False, tint=(1, 1, 1, 0.7))
    T.draw("Nicken / Rollen", right[0], cy + g * 0.62, int(18 * s), bold=False, tint=(1, 1, 1, 0.7))

    def pos(center, x, y):
        return center[0] + x * g * 0.4, center[1] - y * g * 0.4

    if session.phase == "test":
        thr, yaw, pitch, roll = session.read(axes)
        for center, (x, y) in ((left, (yaw, thr * 2 - 1)), (right, (roll, pitch))):
            px, py = pos(center, x, y)
            _segment(hud, center[0], center[1], px, py, 4 * s, (1, 1, 1, 0.5))
            r.sprite(art.disc, px, py, 30 * s, 30 * s, tint=GREEN)
        T.draw("Test: Sticks bewegen – der grüne Punkt muss mitgehen", W / 2, H * 0.2, int(32 * s))
        bars = (("Gas", thr, True), ("Gieren", yaw, False), ("Nicken", pitch, False), ("Rollen", roll, False))
        bx, by = W / 2 - 330 * s, H * 0.78
        for k, (name, v, uni) in enumerate(bars):
            x = bx + k * 220 * s
            hud.rect(x, by, 180 * s, 14 * s, (1, 1, 1, 0.15))
            if uni:
                hud.rect(x - 90 * s + 90 * s * v, by, 180 * s * v, 14 * s, GREEN)
            else:
                hud.rect(x + 45 * s * v, by, 90 * s * abs(v), 14 * s, GREEN)
            T.draw(f"{name} {v:+.2f}" if not uni else f"{name} {v:.2f}", x, by + 30 * s, int(18 * s), bold=False)
        T.draw("Enter = speichern    R = nochmal kalibrieren    Esc = abbrechen", W / 2, H * 0.9, int(22 * s),
               tint=(1, 1, 1, 0.85), bold=False)
        return

    sid, text, tl, tr = session.step
    k = min(session.i + 1, len(STEPS))
    T.draw(f"Schritt {k} / {len(STEPS)}", W / 2, H * 0.17, int(22 * s), bold=False, tint=(1, 1, 1, 0.7))
    T.draw(text, W / 2, H * 0.23, int(36 * s), tint=(1, 0.85, 0.3, 1) if session.phase != "error" else (1, 0.5, 0.4, 1))
    pulse = 0.5 + 0.5 * math.sin(now * 6.0)
    for center, (x, y) in ((left, tl), (right, tr)):
        px, py = pos(center, x, y)
        if (x, y) != (0, 0):                      # Pfeil von der Mitte zur Zielposition
            _segment(hud, center[0], center[1], px, py, 6 * s, (1.0, 0.25, 0.9, 0.55))
        size = (44 + 14 * pulse) * s
        r.sprite(art.ring, px, py, size, size, tint=MAGENTA)
        r.sprite(art.disc, px, py, 22 * s, 22 * s, tint=MAGENTA)

    # Fortschritt / Zustand
    pw = 520 * s
    py_ = H * 0.74
    hud.rect(W / 2, py_, pw, 16 * s, (1, 1, 1, 0.15))
    if session.phase == "measure":
        hud.rect(W / 2 - pw / 2 + pw * session.progress / 2, py_, pw * session.progress, 16 * s, GREEN)
        T.draw("Messe … so halten", W / 2, py_ + 34 * s, int(22 * s), tint=GREEN)
    elif session.phase == "error":
        T.draw(session.error, W / 2, py_ + 34 * s, int(22 * s), tint=(1, 0.5, 0.4, 1))
        T.draw("R = nochmal von vorn    Esc = abbrechen", W / 2, py_ + 66 * s, int(20 * s), bold=False)
    else:
        hint = "Sticks in die gezeigte Position und ruhig halten" if session.i else "kurz warten …"
        T.draw(hint, W / 2, py_ + 34 * s, int(22 * s), bold=False, tint=(1, 1, 1, 0.8))

    # Roh-Achsen: zeigt, dass sich etwas bewegt (zugeordnete Achsen mit Namen)
    names = {ax: LABEL[fn] for fn, ax in session.used.items()}
    n = len(axes)
    if n:
        aw = min(130 * s, (W * 0.8) / n)
        ax0 = W / 2 - aw * (n - 1) / 2
        ay = H * 0.86
        for i, v in enumerate(axes):
            x = ax0 + i * aw
            hud.rect(x, ay, aw * 0.8, 8 * s, (1, 1, 1, 0.15))
            hud.rect(x + aw * 0.4 * max(-1.0, min(1.0, v)), ay, 6 * s, 18 * s,
                     GREEN if i in names else (1, 1, 1, 0.9))
            T.draw(names.get(i, f"Achse {i}"), x, ay + 24 * s, int(15 * s), bold=False, tint=(1, 1, 1, 0.7))
    T.draw("Enter = jetzt messen    R = von vorn    Esc = abbrechen", W / 2, H * 0.95, int(18 * s),
           tint=(1, 1, 1, 0.6), bold=False)
