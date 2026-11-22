"""Spielstand sichern und auf einem anderen Rechner zusammenführen (Bestzeiten, Geister, Copium, Einstellungen).

  python -m autopilot.freefly.savegame sichern [datei.zip]    ZIP mit allem aus plat.data_dir()
  python -m autopilot.freefly.savegame laden datei.zip         ZIP in den eigenen Spielstand übernehmen
  Freiflug-Konsole.exe spielstand sichern|laden ...            dasselbe aus der .exe (windows/freiflug_start.py)

Laden ersetzt nichts blind, es nimmt je Eintrag das Bessere:
  best_laps (je Strecke)  kürzere Zeit          best_modes   modes.better (Ringe: Zeit, Paket/Freestyle: Punkte)
  mode_runs               größere Zahl          Geist        kürzere Runde ("lap")
  Copium                  je Abschnitt die kürzere Zeit, Bestrunde samt Abschnitten wie beim Geist
  übrige Einstellungen und Controller-Kalibrierung nur, wenn es hier noch keine gibt.
Vorher legt Laden eine Sicherung des alten Stands an (<Datenordner>/sicherungen/). Läuft gerade ein Sim, bricht es ab,
weil der beim Beenden seine Einstellungen schreibt und das Zusammengeführte überschreiben würde.
"""
import json
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath

from . import plat

SETTINGS = "freefly.local.json"
CONTROLLER = "controller.local.json"
GHOSTS = "ghosts"
INFO = "spielstand.json"
FORMAT = 1
PROGRESS_KEYS = ("best_laps", "best_modes", "mode_runs")


def default_target(now=None):
    """Freiflug-Spielstand-<Datum>.zip in Dokumente (sonst im Benutzerordner)."""
    folder = Path.home() / "Documents"
    if not folder.is_dir():
        folder = Path.home()
    return folder / time.strftime("Freiflug-Spielstand-%Y-%m-%d_%H%M.zip", time.localtime(now))


def _members(src):
    """(Name im ZIP, Datei) für alles, was zum Spielstand gehört."""
    out = []
    for name in (SETTINGS, CONTROLLER):
        if (src / name).is_file():
            out.append((name, src / name))
    g = src / GHOSTS
    if g.is_dir():
        out += [(f"{GHOSTS}/{p.name}", p) for p in sorted(g.glob("*.json")) if p.is_file()]
    return out


def export(target=None, src=None):
    """Spielstand als ZIP schreiben -> (Pfad, Anzahl Dateien)."""
    src = Path(src or plat.data_dir())
    target = Path(target) if target else default_target()
    members = _members(src)
    if not members:
        raise SystemExit(f"Kein Spielstand in {src} – noch nie geflogen?")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(INFO, json.dumps({"format": FORMAT, "date": time.strftime("%Y-%m-%d %H:%M"),
                                     "system": sys.platform}))
        for name, path in members:
            z.write(path, name)
    tmp.replace(target)
    return target, len(members)


def _safe_name(name):
    """Nur bekannte, flache Namen aus dem ZIP (kein ../, keine Unterordner außer ghosts/)."""
    p = PurePosixPath(name)
    if name in (SETTINGS, CONTROLLER, INFO):
        return True
    return (len(p.parts) == 2 and p.parts[0] == GHOSTS and p.suffix == ".json"
            and p.name not in (".json",) and "\\" not in name and ":" not in name)


def read_zip(path):
    """{Name: JSON-Inhalt} aus einem Spielstand-ZIP; Fremdes und Kaputtes wird übersprungen."""
    out = {}
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not _safe_name(name):
                continue
            try:
                out[name] = json.loads(z.read(name).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                pass
    if INFO not in out and SETTINGS not in out and not any(n.startswith(GHOSTS + "/") for n in out):
        raise SystemExit(f"{path} ist kein Freiflug-Spielstand.")
    return out


# ------------------------------------------------------------------------------------------------ Zusammenführen

def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def merge_settings(mine, theirs):
    """Einstellungen zusammenführen -> (neue Einstellungen, Liste der Änderungen)."""
    from .modes import better
    if mine is None:
        return dict(theirs), ["Einstellungen übernommen (hier gab es noch keine)"]
    s, notes = dict(mine), []
    laps = dict(s.get("best_laps") or {}) if isinstance(s.get("best_laps"), dict) else {}
    for track, t in (theirs.get("best_laps") or {}).items():
        t = _num(t)
        if t is not None and (_num(laps.get(track)) is None or t < laps[track]):
            notes.append(f"Bestzeit {track}: {t:.3f} s" + (f" (vorher {laps[track]:.3f} s)" if _num(laps.get(track)) else ""))
            laps[track] = t
    s["best_laps"] = laps
    bests = dict(s.get("best_modes") or {})
    for key, r in (theirs.get("best_modes") or {}).items():
        try:
            if isinstance(r, dict) and better(key, r, bests.get(key)):
                bests[key] = r
                notes.append(f"Bestwert {key} übernommen")
        except (KeyError, TypeError):
            pass
    s["best_modes"] = bests
    runs = dict(s.get("mode_runs") or {})
    for key, n in (theirs.get("mode_runs") or {}).items():
        if isinstance(n, int) and n > int(runs.get(key, 0) or 0):
            runs[key] = n
    s["mode_runs"] = runs
    return s, notes


def _faster(a, b):
    """Ist Runde a (Zahl oder None) besser als b?"""
    return _num(a) is not None and (_num(b) is None or a < b)


def merge_ghost(mine, theirs):
    """Der Geist mit der kürzeren Runde gewinnt."""
    if not isinstance(theirs, dict) or not theirs.get("samples"):
        return mine
    if not isinstance(mine, dict) or _faster(theirs.get("lap"), mine.get("lap")):
        return theirs
    return mine


def merge_copium(mine, theirs):
    """Je Abschnitt die bessere Zeit, Bestrunde samt Abschnitten wie beim Geist.
    Andere Toranzahl (Strecke geändert): der ganze Stand mit der besseren Runde gilt."""
    if not isinstance(theirs, dict):
        return mine
    if not isinstance(mine, dict):
        return theirs
    a, b = mine.get("splits") or [], theirs.get("splits") or []
    if len(a) != len(b):
        return theirs if _faster(theirs.get("lap"), mine.get("lap")) else mine
    out = dict(mine)
    out["splits"] = [y if _faster(y, x) else x for x, y in zip(a, b)]
    if _faster(theirs.get("lap"), mine.get("lap")):
        out["lap"], out["lap_splits"] = theirs["lap"], theirs.get("lap_splits")
    if out["splits"] == a and out.get("lap") == mine.get("lap"):
        return mine                            # nichts besser: Datei bleibt unverändert
    out["date"] = time.strftime("%Y-%m-%d %H:%M")
    return out


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path, data, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")) if compact else json.dumps(data, indent=1),
                   encoding="utf-8")
    tmp.replace(path)


def load(path, dst=None, check_running=True):
    """Spielstand-ZIP in den Datenordner übernehmen -> Liste der Änderungen."""
    dst = Path(dst or plat.data_dir())
    if check_running and plat.user_sim_running():
        raise SystemExit("Der Freiflug läuft gerade – erst beenden (Esc → Beenden), dann nochmal laden.")
    data = read_zip(path)
    if _members(dst):                          # alter Stand bleibt als ZIP erhalten
        backup, _ = export(dst / "sicherungen" / time.strftime("vor-laden-%Y-%m-%d_%H%M%S.zip"), dst)
    else:
        backup = None
    notes = []
    if SETTINGS in data and isinstance(data[SETTINGS], dict):
        merged, n = merge_settings(_read(dst / SETTINGS), data[SETTINGS])
        _write(dst / SETTINGS, merged)
        notes += n
    if CONTROLLER in data and not (dst / CONTROLLER).is_file():
        _write(dst / CONTROLLER, data[CONTROLLER])
        notes.append("Controller-Kalibrierung übernommen")
    for name, theirs in sorted(data.items()):
        if not name.startswith(GHOSTS + "/"):
            continue
        p = dst / GHOSTS / PurePosixPath(name).name
        mine = _read(p)
        merged = (merge_copium if p.name.endswith(".copium.json") else merge_ghost)(mine, theirs)
        if merged is not mine and merged is not None:
            _write(p, merged, compact=True)
            notes.append(f"{'Copium' if p.name.endswith('.copium.json') else 'Geist'} {p.name.split('.')[0]} übernommen")
    if backup:
        notes.append(f"Alter Stand gesichert: {backup}")
    return notes


# ------------------------------------------------------------------------------------------------ Aufruf

def _newest_export():
    found = sorted(default_target().parent.glob("Freiflug-Spielstand-*.zip"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else ""
    if cmd in ("sichern", "export"):
        target, n = export(argv[1] if len(argv) > 1 else None)
        print(f"Spielstand gesichert ({n} Dateien): {target}")
        print("Auf dem anderen PC: Spielstand-Laden.bat (ZIP draufziehen) oder ... savegame laden <datei>")
        return 0
    if cmd in ("laden", "import"):
        path = Path(argv[1]) if len(argv) > 1 else _newest_export()
        if path is None or not path.is_file():
            print("Keine Spielstand-ZIP gefunden. Aufruf: savegame laden <Freiflug-Spielstand-….zip>")
            return 1
        print(f"Lade {path} …")
        notes = load(path)
        print("\n".join(f"  {n}" for n in notes) or "  Nichts Neues – der Stand hier war schon gleich gut oder besser.")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
