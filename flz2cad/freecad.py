"""Startet FreeCAD ohne Oberfläche und lässt es ein Arbeitsskript ausführen.

FreeCAD bringt sein eigenes Python mit. Deshalb rechnet alles, was kein FreeCAD braucht, im normalen Python; das
Arbeitsskript bekommt nur fertige Zahlen als JSON und schreibt sein Ergebnis wieder als JSON.
"""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from flz2cad.projekt import ProjektFehler

FRIST = 300     # Sekunden


def finde_freecad() -> list[str]:
    """Befehl für FreeCAD ohne Oberfläche: Umgebungsvariable FREECAD, sonst PATH, sonst AppImage in ~/Applications."""
    kandidat = os.environ.get("FREECAD")
    if not kandidat:
        for name in ("freecadcmd", "FreeCADCmd", "freecad.cmd"):
            if gefunden := shutil.which(name):
                return [gefunden]
        appimages = sorted((Path.home() / "Applications").glob("FreeCAD*.AppImage"))
        kandidat = str(appimages[-1]) if appimages else None
    if not kandidat or not Path(kandidat).is_file():
        raise ProjektFehler("FreeCAD nicht gefunden. Den Pfad zum AppImage oder zu freecadcmd bitte in der "
                            "Umgebungsvariable FREECAD angeben.")
    # Das AppImage enthält beide Programme; „freecadcmd“ wählt das ohne Oberfläche
    return [kandidat, "freecadcmd"] if kandidat.lower().endswith(".appimage") else [kandidat]


def fuehre_aus(skript: Path, auftrag: dict) -> dict:
    """Übergibt den Auftrag an das Arbeitsskript und liefert dessen Ergebnis."""
    with tempfile.TemporaryDirectory(prefix="flz2cad_") as ordner:
        eingabe, ausgabe = Path(ordner) / "auftrag.json", Path(ordner) / "ergebnis.json"
        eingabe.write_text(json.dumps(auftrag), encoding="utf-8")
        umgebung = os.environ | {"FLZ2CAD_AUFTRAG": str(eingabe), "FLZ2CAD_ERGEBNIS": str(ausgabe),
                                 "FLZ2CAD_ORDNER": str(Path(__file__).resolve().parent.parent)}
        try:
            lauf = subprocess.run([*finde_freecad(), str(skript)], env=umgebung, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                                  timeout=FRIST)
        except subprocess.TimeoutExpired:
            raise ProjektFehler(f"FreeCAD war nach {FRIST} s nicht fertig.") from None
        # Der Rückgabewert von freecadcmd sagt nichts über Fehler im Skript; entscheidend ist die Ergebnisdatei
        if not ausgabe.exists():
            raise ProjektFehler("FreeCAD hat kein Ergebnis geliefert. Ausgabe:\n" + lauf.stdout.strip())
        return json.loads(ausgabe.read_text(encoding="utf-8"))
