#!/usr/bin/env python3
"""Baut aus einer .flz ein FreeCAD-Modell mit einer Rippe je Profilstelle, in ihrer Lage im Flügel.

Jede Rippe ist ein eigener Part-Design-Körper und lässt sich in FreeCAD weiterbearbeiten.

Verwindung, V-Form und Einstellwinkel sind eingerechnet. Zwischenrippen entstehen hier nicht: Wer mehr Rippen will,
legt in FLZ_Vortex weitere Segmente an.

Beispiel:  ./rippen_freecad.py ~/Flugzeuge/Stella.FLZ --dicke 3
Ergebnis:  projekte/Stella/rippen.FCStd
"""
import argparse
import sys
from itertools import groupby
from pathlib import Path

from flz2cad.flz import lies_profilstellen
from flz2cad.freecad import fuehre_aus
from flz2cad.projekt import ProjektFehler, oeffne_projekt
from flz2cad.raum import mit_hinterkante, rippenebene


def positive_zahl(text: str) -> float:
    wert = float(text.replace(",", "."))
    if not 0 < wert < 1000:
        raise argparse.ArgumentTypeError("muss größer als 0 sein")
    return wert


def rippen_einer_flaeche(stellen: list, hinterkante: float) -> list[dict]:
    """Rippen in mm. Die Rippe liegt mittig auf ihrer Profilstelle; an Wurzel und Spitze liegt sie innerhalb des
    Flügels („aussen“ = von der Stelle aus nach außen), damit die Spannweite stimmt."""
    rippen = []
    for st in stellen:
        punkte = []                                     # in der Rippenebene: x auf der Sehne, y nach oben
        for p in ((x * st.tiefe * 1000, y * st.tiefe * 1000) for x, y in mit_hinterkante(st, hinterkante)):
            if not punkte or max(abs(a - b) for a, b in zip(p, punkte[-1])) > 1e-6:     # keine Doppelpunkte
                punkte.append(p)
        profil = st.profil[:-4] if st.profil.lower().endswith(".dat") else st.profil
        rippen.append({"kennung": st.kennung, "name": f"{st.kennung} {profil}", "flaeche": f"F{st.flaeche}",
                       "punkte": punkte, "ebene": rippenebene(st, stellen[0]),
                       "lage": "aussen" if st is stellen[0] else "innen" if st is stellen[-1] else "mitte"})
    return rippen


def main() -> int:
    parser = argparse.ArgumentParser(description="Baut aus einer .flz ein FreeCAD-Modell mit einer Rippe je Profil.")
    parser.add_argument("flz", type=Path, help=".flz-Datei von FLZ_Vortex")
    parser.add_argument("--dicke", type=positive_zahl, default=2.0, metavar="MM", help="Rippendicke (Standard: 2)")
    parser.add_argument("--hinterkante", type=positive_zahl, default=0.0, metavar="MM",
                        help="Mindestdicke der Hinterkante (Standard: Profil unverändert)")
    parser.add_argument("--projekt", metavar="NAME", help="Name des Projektordners (Standard: Name der .flz)")
    parser.add_argument("--aktualisieren", action="store_true",
                        help="geänderte .flz ins vorhandene Projekt übernehmen")
    parser.add_argument("--ueberschreiben", action="store_true",
                        help="vorhandene rippen.FCStd ersetzen (FreeCAD hebt die alte Fassung als .FCBak auf)")
    arg = parser.parse_args()

    try:
        projekt, flz = oeffne_projekt(arg.flz, arg.projekt, arg.aktualisieren)
        ziel = projekt / "rippen.FCStd"
        if ziel.exists() and not arg.ueberschreiben:
            raise ProjektFehler(f"{ziel} gibt es schon und könnte von dir bearbeitet sein. "
                                "Mit --ueberschreiben ersetzen oder die Datei vorher umbenennen.")
        stellen = lies_profilstellen(flz)
        unbrauchbar = [st.kennung for st in stellen if len(st.punkte) < 3 or st.tiefe <= 0]
        if unbrauchbar or not stellen:
            raise ProjektFehler("Keine brauchbaren Profildaten: " + (", ".join(unbrauchbar) or str(flz)))

        rippen = []
        for _, gruppe in groupby(stellen, key=lambda st: st.flaeche):
            gruppe = list(gruppe)
            rippen += rippen_einer_flaeche(gruppe, arg.hinterkante)
            for a, b in zip(gruppe, gruppe[1:]):
                # Mittige Rippen ragen je zur Hälfte in das Segment, die an Wurzel und Spitze ganz
                platz = arg.dicke * sum(1.0 if st in (gruppe[0], gruppe[-1]) else 0.5 for st in (a, b))
                if (b.s - a.s) * 1000 < platz - 1e-6:
                    print(f"Warnung: {a.kennung} und {b.kennung} liegen nur {(b.s - a.s) * 1000:.1f} mm auseinander, "
                          "die Rippen überschneiden sich.", file=sys.stderr)

        ergebnis = fuehre_aus(Path(__file__).resolve().parent / "flz2cad" / "fc_rippen.py",
                              {"ziel": str(ziel), "dicke": arg.dicke, "rippen": rippen})
    except ProjektFehler as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1

    print(f"{ergebnis['rippen']} Rippen, {arg.dicke:g} mm dick: {ziel}")
    if ergebnis["fehlerhaft"]:
        print("Warnung: fehlerhafte Körper: " + ", ".join(ergebnis["fehlerhaft"]), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
