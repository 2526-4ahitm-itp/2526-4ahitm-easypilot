"""Geist-Wiedergabe: die Bestzeit-Runde aus der Sicht des Geists (FPV-Kamera auf seiner Aufzeichnung).

Taste V oder Menü „Geist-Wiedergabe“ im Rennen / Checkpoint-Rennen. Die Drohne ist eingefroren (Flight.frozen,
keine Physik, keine Tore, kein Absturz); jeden Frame setzt frame() Lage und Position aus modes.ghost_pose.
Esc pausiert (Menüzeit zählt nicht), V / R / Neustart beendet. Am Ende der Runde kurz stehen, dann von vorn.
"""
from .modes import GhostRace, fmt_s, ghost_pose

HOLD_END = 1.5          # s Stillstand nach dem Ziel, dann wieder von vorn
BANNER = 2.0            # s Hinweis am Anfang jeder Wiedergabe


def available(flight):
    """Geist der Bestzeit (dict) für die Wiedergabe oder None."""
    g = getattr(flight, "game", None)
    return g.best if isinstance(g, GhostRace) and g.best is not None else None


class GhostReplay:
    def __init__(self, flight, ghost):
        self.ghost = ghost
        self.lap = float(ghost["lap"])
        self.t = 0.0
        self.game = flight.game
        self._show = self.game.show
        self.game.show = False                  # den Geist nicht nochmal vor die eigene Kamera zeichnen
        self._prev = None
        self._now = None
        self.frame(flight, None)

    def frame(self, flight, now):
        """Zeit weiter (now: perf_counter; Lücken > 0,1 s wie Menü-Pausen zählen nicht), Drohne auf die Geist-Lage."""
        dt = 0.0 if now is None or self._now is None or now - self._now > 0.1 else now - self._now
        self._now = now
        self.t += max(0.0, dt)
        if self.t > self.lap + HOLD_END:
            self.t, self._prev = 0.0, None
        pos, q = ghost_pose(self.ghost, min(self.t, self.lap))
        d = flight.drone
        if self._prev is not None and dt > 0:
            d.vel = tuple((a - b) / dt for a, b in zip(pos, self._prev))     # Tacho im OSD
        else:
            d.vel = (0.0, 0.0, 0.0)
        self._prev = pos
        d.pos, d.quat = tuple(pos), tuple(q)
        flight.frozen = True                    # Neustart-Ablauf (restart.py) taut sonst auf
        flight.armed = True                     # sonst überdeckt „Gas ganz runter“ die Anzeige (eingefroren: kein Flug)
        t = min(self.t, self.lap)               # OSD: Rundenuhr und Tor-Zähler laufen mit dem Geist
        flight.lap_start, flight.flight_time = 0.0, t
        n = len(getattr(flight.world, "gates", ()) or ()) or 1
        flight.next_gate = (1 + sum(1 for s in self.ghost.get("splits") or () if s <= t)) % n
        if self.t < BANNER:                      # danach nur die Rundenuhr oben: das Banner verdeckt die Sicht
            flight.say(f"GEIST-WIEDERGABE  Bestzeit {fmt_s(self.lap)}", "V oder R = selbst fliegen, Esc = Pause", 0.3)

    def stop(self, flight):
        self.game.show = self._show
        flight.frozen = False
