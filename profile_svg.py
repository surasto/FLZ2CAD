#!/usr/bin/env python3
"""Schreibt jedes Profil einer .flz als maßstäbliche SVG-Datei (1:1 in mm) in den Projektordner.

Beispiel:  ./profile_svg.py ~/Flugzeuge/Stella.FLZ
Ergebnis:  projekte/Stella/profile_svg/F0_R03_ht23_T108.0_X123.4_Y1050.0.svg
"""
import argparse
import csv
import math
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from flz2cad.flz import Profilstelle, lies_profilstellen
from flz2cad.projekt import ProjektFehler, dateiname, oeffne_projekt

RAND = 5.0              # freier Rand um das Profil in mm
LISTE = "profile.csv"   # Übersicht aller Profile; dient auch dazu, eigene alte Dateien wiederzuerkennen


def mm(meter: float) -> str:
    """Meter → mm mit einer Nachkommastelle, ohne „-0.0“."""
    return f"{round(meter * 1000, 1) + 0.0:.1f}"


def svg_name(st: Profilstelle) -> str:
    profil = st.profil[:-4] if st.profil.lower().endswith(".dat") else st.profil
    return f"{st.kennung}_{dateiname(profil)}_T{mm(st.tiefe)}_X{mm(st.x)}_Y{mm(st.y)}.svg"


def umriss_mm(st: Profilstelle, verwindung: bool) -> list[tuple[float, float]]:
    """Profilpunkte in mm mit der Nase bei (0, 0) und y nach unten, wie es SVG verlangt."""
    winkel = math.radians(st.verwindung) if verwindung else 0.0
    c, s, t = math.cos(winkel), math.sin(winkel), st.tiefe * 1000
    punkte = []
    for x, y in st.punkte:
        # Positive Verwindung = Nase hoch: Um die Nase gedreht, wandert die Hinterkante nach unten.
        p = (round(t * (x * c + y * s), 4) + 0.0, round(t * (x * s - y * c), 4) + 0.0)
        if not punkte or p != punkte[-1]:
            punkte.append(p)
    if len(punkte) > 1 and punkte[0] == punkte[-1]:     # „Z“ schließt den Umriss ohnehin
        punkte.pop()
    return punkte


def svg_text(st: Profilstelle, verwindung: bool) -> str:
    punkte = umriss_mm(st, verwindung)
    xs, ys = [p[0] for p in punkte], [p[1] for p in punkte]
    links, oben = min(xs) - RAND, min(ys) - RAND
    breite, hoehe = max(xs) + RAND - links, max(ys) + RAND - oben
    pfad = "M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in punkte) + " Z"
    lage = "eingerechnet" if verwindung else "nicht eingerechnet, Profilsehne waagerecht"
    beschreibung = (f"Fläche {st.flaeche} ({st.flaeche_name}), Stelle {st.kennung}; Tiefe {mm(st.tiefe)} mm; "
                    f"Nase bei x {mm(st.x)}, y {mm(st.y)}, z {mm(st.z)} mm; "
                    f"Verwindung {st.verwindung:g}° ({lage}); V-Form {st.v_form:g}°")
    # viewBox in mm und width/height in mm: Eine Einheit im Pfad ist genau ein Millimeter.
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{breite:.4f}mm" height="{hoehe:.4f}mm" \
viewBox="{links:.4f} {oben:.4f} {breite:.4f} {hoehe:.4f}">
  <title>{escape(st.profil)}</title>
  <desc>{escape(beschreibung)}</desc>
  <path id="{st.kennung}" d="{pfad}" fill="none" stroke="#000000" stroke-width="0.1"/>
</svg>
"""


def alte_dateien_loeschen(ordner: Path) -> None:
    """Entfernt die SVGs des letzten Laufs. Nur Dateien aus unserer Liste, fremde bleiben liegen."""
    liste = ordner / LISTE
    if liste.exists():
        with liste.open(encoding="utf-8", newline="") as f:
            for zeile in csv.DictReader(f, delimiter=";"):
                name = Path(zeile.get("datei") or "").name
                if name.endswith(".svg"):
                    (ordner / name).unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Schreibt alle Profile einer .flz als SVG (1:1 in mm).")
    parser.add_argument("flz", type=Path, help=".flz-Datei von FLZ_Vortex")
    parser.add_argument("--projekt", metavar="NAME", help="Name des Projektordners (Standard: Name der .flz)")
    parser.add_argument("--aktualisieren", action="store_true",
                        help="geänderte .flz ins vorhandene Projekt übernehmen")
    parser.add_argument("--seite", choices=("alle", "links", "rechts"), default="alle",
                        help="nur eine Flügelhälfte ausgeben, jeweils mit Wurzelprofil (Standard: alle)")
    parser.add_argument("--verwindung", action="store_true",
                        help="Profile um ihren Verwindungswinkel gedreht ausgeben (Drehpunkt Nase)")
    arg = parser.parse_args()

    try:
        projekt, flz = oeffne_projekt(arg.flz, arg.projekt, arg.aktualisieren)
    except ProjektFehler as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1

    stellen = lies_profilstellen(flz)
    if arg.seite != "alle":
        stellen = [s for s in stellen if s.seite in ("M", arg.seite[0].upper())]
    if not stellen:
        print(f"Fehler: Keine Profile in {flz} gefunden.", file=sys.stderr)
        return 1

    ordner = projekt / "profile_svg"
    ordner.mkdir(exist_ok=True)
    alte_dateien_loeschen(ordner)
    ausgelassen, zeilen = [], []
    for st in stellen:
        if len(st.punkte) < 3 or st.tiefe <= 0:
            ausgelassen.append(st.kennung)
            continue
        name = svg_name(st)
        (ordner / name).write_text(svg_text(st, arg.verwindung), encoding="utf-8")
        zeilen.append([name, st.kennung, st.profil, mm(st.tiefe), mm(st.x), mm(st.y), mm(st.z),
                       f"{st.verwindung:g}", f"{st.v_form:g}"])
    with (ordner / LISTE).open("w", encoding="utf-8", newline="") as f:
        schreiber = csv.writer(f, delimiter=";")
        schreiber.writerow(["datei", "stelle", "profil", "tiefe_mm", "x_mm", "y_mm", "z_mm",
                            "verwindung_grad", "v_form_grad"])
        schreiber.writerows(zeilen)

    print(f"{len(zeilen)} Profile geschrieben nach {ordner}")
    if ausgelassen:
        print("Warnung: ohne brauchbare Profildaten, ausgelassen: " + ", ".join(ausgelassen), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
