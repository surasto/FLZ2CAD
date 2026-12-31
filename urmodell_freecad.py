#!/usr/bin/env python3
"""Baut aus einer .flz das Urmodell der rechten Flügelhälfte als Volumenkörper in FreeCAD.

Der Verlauf zwischen den Profilen folgt entweder den Trapezen aus FLZ_Vortex oder einem glatten Spline durch alle
Profile. Verwindung, V-Form und Einstellwinkel sind eingerechnet. Flügel und Winglet sind getrennte Körper.

Mit --kern entsteht statt des Urmodells ein Kern (Solid Core), der rundum um die Laminatdicke kleiner ist und nach dem
Fräsen in die belegte Form passt.

Beispiel:  ./urmodell_freecad.py ~/Flugzeuge/Stella.FLZ --verlauf spline
Ergebnis:  projekte/Stella/urmodell_spline.FCStd

Beispiel:  ./urmodell_freecad.py ~/Flugzeuge/Stella.FLZ --verlauf spline --kern --laminat 0.5
Ergebnis:  projekte/Stella/kern_spline.FCStd
"""
import argparse
import sys
from pathlib import Path

from flz2cad.flz import lies_profilstellen
from flz2cad.freecad import fuehre_aus
from flz2cad.projekt import ProjektFehler, oeffne_projekt


def positive_zahl(text: str) -> float:
    wert = float(text.replace(",", "."))
    if not 0 < wert < 1000:
        raise argparse.ArgumentTypeError("muss größer als 0 sein")
    return wert


def main() -> int:
    parser = argparse.ArgumentParser(description="Baut aus einer .flz das Urmodell als Volumenkörper in FreeCAD.")
    parser.add_argument("flz", type=Path, help=".flz-Datei von FLZ_Vortex")
    parser.add_argument("--verlauf", choices=("trapez", "spline"), default="trapez",
                        help="gerade Segmente wie in FLZ_Vortex oder glatt durch alle Profile (Standard: trapez)")
    parser.add_argument("--hinterkante", type=positive_zahl, default=0.5, metavar="MM",
                        help="Mindestdicke der Hinterkante (Standard: 0,5)")
    parser.add_argument("--kern", action="store_true",
                        help="statt des Urmodells einen Kern mit Untermaß bauen, dazu --laminat angeben")
    parser.add_argument("--laminat", type=positive_zahl, default=0.0, metavar="MM",
                        help="Dicke des Laminats auf jeder Seite; um dieses Maß wird der Kern rundum kleiner")
    parser.add_argument("--kern-mindestdicke", type=positive_zahl, default=0.1, metavar="MM",
                        help="der Kern endet hinten, wo er dünner würde (Standard: 0,1)")
    parser.add_argument("--projekt", metavar="NAME", help="Name des Projektordners (Standard: Name der .flz)")
    parser.add_argument("--aktualisieren", action="store_true",
                        help="geänderte .flz ins vorhandene Projekt übernehmen")
    parser.add_argument("--ueberschreiben", action="store_true",
                        help="vorhandene Datei ersetzen (FreeCAD hebt die alte Fassung als .FCBak auf)")
    arg = parser.parse_args()

    try:
        if arg.kern and not arg.laminat:
            raise ProjektFehler("--kern braucht die Laminatdicke je Seite, zum Beispiel --laminat 0.5.")
        if arg.laminat and not arg.kern:
            raise ProjektFehler("--laminat wirkt nur zusammen mit --kern.")
        projekt, flz = oeffne_projekt(arg.flz, arg.projekt, arg.aktualisieren)
        ziel = projekt / f"{'kern' if arg.kern else 'urmodell'}_{arg.verlauf}.FCStd"
        if ziel.exists() and not arg.ueberschreiben:
            raise ProjektFehler(f"{ziel} gibt es schon und könnte von dir bearbeitet sein. "
                                "Mit --ueberschreiben ersetzen oder die Datei vorher umbenennen.")
        stellen = lies_profilstellen(flz)
        unbrauchbar = [st.kennung for st in stellen if len(st.punkte) < 5 or st.tiefe <= 0]
        if unbrauchbar or len(stellen) < 2:
            raise ProjektFehler("Keine brauchbaren Profildaten: " + (", ".join(unbrauchbar) or str(flz)))
        ergebnis = fuehre_aus(Path(__file__).resolve().parent / "flz2cad" / "fc_urmodell.py",
                              {"flz": str(flz), "ziel": str(ziel), "verlauf": arg.verlauf,
                               "hinterkante": arg.hinterkante, "laminat": arg.laminat,
                               "mindestdicke": arg.kern_mindestdicke})
        for kennungen in ergebnis["gerade"]:
            print(f"Hinweis: {kennungen[0]} bis {kennungen[-1]} bleibt gerade; die Fläche biegt sich dort enger, als das "
                  "Profil dick ist.", file=sys.stderr)
        for k in ergebnis["gekuerzt"]:
            for wo, mm in (("beginnt", k["anfang"]), ("endet", k["ende"])):
                if mm >= 0.5:
                    print(f"Hinweis: Kern {k['name']} {wo} {mm:.0f} mm {'nach dem inneren' if wo == 'beginnt' else 'vor dem äußeren'}"
                          f" Ende; dort füllen 2 × {arg.laminat:g} mm Laminat das Profil aus.", file=sys.stderr)
        for name in ergebnis["ausgelassen"]:
            print(f"Warnung: {name} ausgelassen, überall zu dünn für einen Kern bei {arg.laminat:g} mm Laminat je Seite.",
                  file=sys.stderr)
        if not ergebnis["koerper"]:
            raise ProjektFehler("Es bleibt kein Körper übrig, keine Datei geschrieben.")
    except ProjektFehler as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1

    was = f"Kern für {arg.laminat:g} mm Laminat" if arg.kern else "Urmodell"
    print(f"{was} ({arg.verlauf}): {ziel}")
    for k in ergebnis["koerper"]:
        print(f"  {k['name']}: {k['volumen']:.0f} cm³" + ("" if k["gut"] else "  FEHLERHAFT"))
    return 0 if all(k["gut"] for k in ergebnis["koerper"]) else 1


if __name__ == "__main__":
    sys.exit(main())
