#!/usr/bin/env python3
"""Schreibt jedes Profil einer .flz als maßstäbliche SVG-Datei (1:1 in mm) in den Projektordner.

Tragflächen gelten als symmetrisch: Ausgegeben wird eine Hälfte, von der Wurzel (00) zur Spitze.
Dazu kommen der Grundriss dieser Hälfte und, falls vorhanden, die Seitenansicht des
Winglets; für schräge Winglets auch die Abwicklung in wahrer Länge.

Beispiel:  ./profile_svg.py ~/Flugzeuge/Stella.FLZ
Ergebnis:  projekte/Stella/profile_svg/F0_03_ht23_T108.0_X123.4_Y1050.0.svg
           projekte/Stella/profile_svg/profile.csv
           projekte/Stella/grundriss.svg
           projekte/Stella/winglet.svg
           projekte/Stella/winglet_abwicklung.svg
"""
import argparse
import csv
import math
import sys
from pathlib import Path

from flz2cad.flz import Profilstelle, lies_profilstellen
from flz2cad.grundriss import abwicklung_svg, grundriss_svg, winglet_svg
from flz2cad.projekt import ProjektFehler, dateiname, oeffne_projekt
from flz2cad.raum import mit_hinterkante
from flz2cad.svg import linienzug, mm, svg_dokument

RAND = 5.0              # freier Rand um das Profil in mm
LISTE = "profile.csv"   # Übersicht aller Profile; dient auch dazu, eigene alte Dateien wiederzuerkennen


def positive_zahl(text: str) -> float:
    wert = float(text.replace(",", "."))
    if not 0 < wert < 1000:
        raise argparse.ArgumentTypeError("muss größer als 0 sein")
    return wert


def svg_name(st: Profilstelle) -> str:
    profil = st.profil[:-4] if st.profil.lower().endswith(".dat") else st.profil
    return f"{st.kennung}_{dateiname(profil)}_T{mm(st.tiefe)}_X{mm(st.x)}_Y{mm(st.y)}.svg"


def umriss_mm(st: Profilstelle, verwindung: bool, hinterkante: float) -> list[tuple[float, float]]:
    """Profilpunkte in mm mit der Nase bei (0, 0) und y nach unten, wie es SVG verlangt."""
    winkel = math.radians(st.verwindung) if verwindung else 0.0
    c, s, t = math.cos(winkel), math.sin(winkel), st.tiefe * 1000
    punkte = []
    for x, y in mit_hinterkante(st, hinterkante):
        # Positive Verwindung = Nase hoch: Um die Nase gedreht, wandert die Hinterkante nach unten.
        p = (round(t * (x * c + y * s), 4) + 0.0, round(t * (x * s - y * c), 4) + 0.0)
        if not punkte or p != punkte[-1]:
            punkte.append(p)
    if len(punkte) > 1 and punkte[0] == punkte[-1]:     # „Z“ schließt den Umriss ohnehin
        punkte.pop()
    return punkte


def svg_text(st: Profilstelle, verwindung: bool, hinterkante: float) -> str:
    punkte = umriss_mm(st, verwindung, hinterkante)
    lage = "eingerechnet" if verwindung else "nicht eingerechnet, Profilsehne waagerecht"
    beschreibung = (f"Fläche {st.flaeche} ({st.flaeche_name}), Stelle {st.kennung}; Tiefe {mm(st.tiefe)} mm; "
                    f"Nase bei x {mm(st.x)}, y {mm(st.y)}, z {mm(st.z)} mm; "
                    f"Verwindung {st.verwindung:g}° ({lage}); V-Form {st.v_form:g}°"
                    + (f"; Hinterkante mindestens {hinterkante:g} mm" if hinterkante else ""))
    pfad = f'  <path id="{st.kennung}" d="{linienzug(punkte, True)}" fill="none" stroke="#000000" stroke-width="0.1"/>'
    return svg_dokument(punkte, RAND, st.profil, beschreibung, pfad)


def alte_dateien_loeschen(ordner: Path) -> None:
    """Entfernt die SVGs des letzten Laufs. Nur Dateien aus unserer Liste, fremde bleiben liegen."""
    liste = ordner / LISTE
    if liste.exists():
        with liste.open(encoding="utf-8", newline="") as f:
            for zeile in csv.DictReader(f, delimiter=";"):
                name = Path(zeile.get("datei") or "").name
                if name.endswith(".svg"):
                    (ordner / name).unlink(missing_ok=True)


def schreibe_oder_entferne(pfad: Path, text: str | None) -> Path | None:
    """Schreibt die Datei; ohne Inhalt entfernt es die eines früheren Laufs und liefert None."""
    if text is None:
        pfad.unlink(missing_ok=True)
        return None
    pfad.write_text(text, encoding="utf-8")
    return pfad


def main() -> int:
    parser = argparse.ArgumentParser(description="Schreibt Profile, Grundriss und Winglet-Ansicht einer .flz als SVG (1:1 in mm).")
    parser.add_argument("flz", type=Path, help=".flz-Datei von FLZ_Vortex")
    parser.add_argument("--projekt", metavar="NAME", help="Name des Projektordners (Standard: Name der .flz)")
    parser.add_argument("--aktualisieren", action="store_true",
                        help="geänderte .flz ins vorhandene Projekt übernehmen")
    parser.add_argument("--verwindung", action="store_true",
                        help="Profile um ihren Verwindungswinkel gedreht ausgeben (Drehpunkt Nase)")
    parser.add_argument("--hinterkante", type=positive_zahl, default=0.0, metavar="MM",
                        help="Mindestdicke der Hinterkante (Standard: Profil unverändert)")
    arg = parser.parse_args()

    try:
        projekt, flz = oeffne_projekt(arg.flz, arg.projekt, arg.aktualisieren)
    except ProjektFehler as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1

    stellen = lies_profilstellen(flz)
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
        (ordner / name).write_text(svg_text(st, arg.verwindung, arg.hinterkante), encoding="utf-8")
        zeilen.append([name, st.kennung, st.profil, mm(st.tiefe), mm(st.x), mm(st.y), mm(st.z),
                       f"{st.verwindung:g}", f"{st.v_form:g}"])
    with (ordner / LISTE).open("w", encoding="utf-8", newline="") as f:
        schreiber = csv.writer(f, delimiter=";")
        schreiber.writerow(["datei", "stelle", "profil", "tiefe_mm", "x_mm", "y_mm", "z_mm",
                            "verwindung_grad", "v_form_grad"])
        schreiber.writerows(zeilen)

    grundriss = projekt / "grundriss.svg"
    grundriss.write_text(grundriss_svg(stellen, projekt.name), encoding="utf-8")

    winglet = schreibe_oder_entferne(projekt / "winglet.svg", winglet_svg(stellen, projekt.name))
    abwicklung = schreibe_oder_entferne(projekt / "winglet_abwicklung.svg", abwicklung_svg(stellen, projekt.name))

    print(f"{len(zeilen)} Profile geschrieben nach {ordner}")
    print(f"Grundriss geschrieben: {grundriss}")
    print(f"Winglet geschrieben: {winglet}" if winglet else "Kein Winglet (keine V-Form über 45°)")
    if abwicklung:
        print(f"Abwicklung geschrieben: {abwicklung}")
    elif winglet:
        print("Keine Abwicklung nötig: Das Winglet steht senkrecht, winglet.svg zeigt die wahre Länge.")
    if ausgelassen:
        print("Warnung: ohne brauchbare Profildaten, ausgelassen: " + ", ".join(ausgelassen), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
