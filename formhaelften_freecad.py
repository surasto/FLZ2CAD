#!/usr/bin/env python3
"""Baut aus einer .flz die Negativ-Formhälften der rechten Flügelhälfte in FreeCAD.

Je Flügel und Winglet entstehen eine Unter- und eine Oberschale als getrennte Körper. Der Abdruck ist genau die Fläche des
Urmodells aus form_freecad.py bei gleichem --verlauf und gleicher --hinterkante.

Beispiel:  ./formhaelften_freecad.py ~/Flugzeuge/Accio.FLZ --verlauf spline --rand 30
Ergebnis:  projekte/Accio/formhaelften_spline.FCStd
"""
import argparse
import sys
from pathlib import Path

from flz2cad.flz import lies_profilstellen
from flz2cad.freecad import fuehre_aus
from flz2cad.projekt import ProjektFehler, oeffne_projekt

HINTERSCHNITT = 0.05    # mm, darüber wird gewarnt


def positive_zahl(text: str) -> float:
    wert = float(text.replace(",", "."))
    if not 0 < wert < 1000:
        raise argparse.ArgumentTypeError("muss größer als 0 sein")
    return wert


def main() -> int:
    parser = argparse.ArgumentParser(description="Baut aus einer .flz die Negativ-Formhälften in FreeCAD.")
    parser.add_argument("flz", type=Path, help=".flz-Datei von FLZ_Vortex")
    parser.add_argument("--verlauf", choices=("trapez", "spline"), default="trapez",
                        help="wie beim Urmodell: gerade Segmente oder glatt durch alle Profile (Standard: trapez)")
    parser.add_argument("--rand", type=positive_zahl, default=30.0, metavar="MM",
                        help="Rand vor der Nase, hinter der Hinterkante und vor der Spitze (Standard: 30)")
    parser.add_argument("--blockdicke", type=positive_zahl, default=0.0, metavar="MM",
                        help="Dicke des Rohblocks je Formhälfte (Standard: so dick, dass mindestens 10 mm Boden bleiben)")
    parser.add_argument("--hinterkante", type=positive_zahl, default=0.5, metavar="MM",
                        help="Mindestdicke der Hinterkante, wie beim Urmodell (Standard: 0,5)")
    parser.add_argument("--projekt", metavar="NAME", help="Name des Projektordners (Standard: Name der .flz)")
    parser.add_argument("--aktualisieren", action="store_true",
                        help="geänderte .flz ins vorhandene Projekt übernehmen")
    parser.add_argument("--ueberschreiben", action="store_true",
                        help="vorhandene Datei ersetzen (FreeCAD hebt die alte Fassung als .FCBak auf)")
    arg = parser.parse_args()

    try:
        projekt, flz = oeffne_projekt(arg.flz, arg.projekt, arg.aktualisieren)
        ziel = projekt / f"formhaelften_{arg.verlauf}.FCStd"
        if ziel.exists() and not arg.ueberschreiben:
            raise ProjektFehler(f"{ziel} gibt es schon und könnte von dir bearbeitet sein. "
                                "Mit --ueberschreiben ersetzen oder die Datei vorher umbenennen.")
        stellen = lies_profilstellen(flz)
        unbrauchbar = [st.kennung for st in stellen if len(st.punkte) < 5 or st.tiefe <= 0]
        if unbrauchbar or len(stellen) < 2:
            raise ProjektFehler("Keine brauchbaren Profildaten: " + (", ".join(unbrauchbar) or str(flz)))
        ergebnis = fuehre_aus(Path(__file__).resolve().parent / "flz2cad" / "fc_formhaelften.py",
                              {"flz": str(flz), "ziel": str(ziel), "verlauf": arg.verlauf, "rand": arg.rand,
                               "blockdicke": arg.blockdicke, "hinterkante": arg.hinterkante})
        if ergebnis["zu_duenn"]:
            raise ProjektFehler("Blockdicke zu klein, keine Datei geschrieben. " + ", ".join(
                f"{z['name']} braucht mehr als {z['noetig']:.1f} mm" for z in ergebnis["zu_duenn"]) + ".")
    except ProjektFehler as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1

    print(f"Formhälften ({arg.verlauf}): {ziel}")
    gut = True
    for f in ergebnis["formen"]:
        print(f"  {f['name']}: Rohblock je Hälfte {f['masse'][0]:.0f} × {f['masse'][1]:.0f} × {f['dicke']:g} mm, "
              f"dünnster Boden {f['boden']:.1f} mm")
        for h in f["haelften"]:
            gut &= h["gut"]
            print(f"    {h['name']}: {h['volumen']:.0f} cm³" + ("" if h["gut"] else "  FEHLERHAFT"))
        if f["hinterschnitt"] > HINTERSCHNITT:
            print(f"Warnung: {f['name']} hat bis zu {f['hinterschnitt']:.2f} mm Hinterschnitt an Nase oder Hinterkante.",
                  file=sys.stderr)
    return 0 if gut else 1


if __name__ == "__main__":
    sys.exit(main())
