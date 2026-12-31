#!/usr/bin/env python3
"""Baut aus einer .flz die Negativ-Formhälften der rechten Flügelhälfte in FreeCAD.

Je Flügel und Winglet entstehen eine Unter- und eine Oberschale als getrennte Körper. Der Abdruck ist genau die Fläche des
Urmodells aus urmodell_freecad.py bei gleichem --verlauf und gleicher --hinterkante.

Mit --wurzelueberstand läuft die Form über die Flügelmitte hinaus, --einsatz baut dazu den Klotz für Steckungsrohr und
Stifte.

Beispiel:  ./formhaelften_freecad.py ~/Flugzeuge/Accio.FLZ --verlauf spline --wurzelueberstand 20 --einsatz
Ergebnis:  projekte/Accio/formhaelften_spline.FCStd
"""
import argparse
import math
import sys
from pathlib import Path

from flz2cad.flz import lies_profilstellen
from flz2cad.freecad import fuehre_aus
from flz2cad.projekt import ProjektFehler, oeffne_projekt
from flz2cad.verlauf import GLEICHE_V_FORM

HINTERSCHNITT = 0.05    # mm, darüber wird gewarnt
MINDESTTEILUNG = 100.0  # mm
STEG = 3.0              # mm Material, das zwischen Bohrung und Blockkante oder Abdruck mindestens bleiben muss


def positive_zahl(text: str) -> float:
    wert = float(text.replace(",", "."))
    if not 0 < wert < 1000:
        raise argparse.ArgumentTypeError("muss größer als 0 sein")
    return wert


def null_oder_positiv(text: str) -> float:
    return 0.0 if float(text.replace(",", ".")) == 0 else positive_zahl(text)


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
    parser.add_argument("--passbohrung", type=null_oder_positiv, default=5.1, metavar="MM",
                        help="Durchmesser der Passbohrungen (Standard: 5,1 für Regalbodenträger; 0 = keine)")
    parser.add_argument("--bohrabstand", type=positive_zahl, default=200.0, metavar="MM",
                        help="größter Abstand der Passbohrungen (Standard: 200)")
    parser.add_argument("--wurzelueberstand", type=null_oder_positiv, default=0.0, metavar="MM",
                        help="Form gerade über die Flügelmitte hinaus verlängern (Standard: 0)")
    parser.add_argument("--einsatz", action="store_true",
                        help="Einsatz für den Überstand als eigenen Körper mit erzeugen, er füllt ihn genau aus")
    parser.add_argument("--harzrinne", action="store_true",
                        help="halbrunde Rinne für überschüssiges Harz rund um den Abdruck in die Unterschale schneiden")
    parser.add_argument("--rinnenabstand", type=positive_zahl, metavar="MM",
                        help="Abstand der Harzrinne vom Abdruck (Standard: 5)")
    parser.add_argument("--rinnenbreite", type=positive_zahl, metavar="MM",
                        help="Breite der halbrunden Harzrinne; sie ist halb so tief (Standard: 4)")
    parser.add_argument("--formteilung", type=positive_zahl, default=0.0, metavar="MM",
                        help="Schalen in Flügellängsrichtung in Abschnitte dieser Länge teilen, z. B. für den 3D-Druck")
    parser.add_argument("--projekt", metavar="NAME", help="Name des Projektordners (Standard: Name der .flz)")
    parser.add_argument("--aktualisieren", action="store_true",
                        help="geänderte .flz ins vorhandene Projekt übernehmen")
    parser.add_argument("--ueberschreiben", action="store_true",
                        help="vorhandene Datei ersetzen (FreeCAD hebt die alte Fassung als .FCBak auf)")
    arg = parser.parse_args()

    try:
        if arg.passbohrung and arg.rand < arg.passbohrung + 2 * STEG:
            raise ProjektFehler(f"Für {arg.passbohrung:g} mm Passbohrungen muss der Rand mindestens "
                                f"{arg.passbohrung + 2 * STEG:g} mm breit sein (--rand).")
        if arg.einsatz and not arg.wurzelueberstand:
            raise ProjektFehler("--einsatz braucht einen Überstand, den er ausfüllt (--wurzelueberstand).")
        rinne = None
        masse = [arg.rinnenabstand, arg.rinnenbreite]
        if arg.harzrinne:
            rinne = [wert or standard for wert, standard in zip(masse, (5.0, 4.0))]
            # Außen muss Material bleiben: bis zur Passbohrung in Randmitte, ohne Bohrung bis zur Blockkante
            platz = (arg.rand - arg.passbohrung) / 2 if arg.passbohrung else arg.rand
            if rinne[0] + rinne[1] + STEG > platz:
                raise ProjektFehler(f"Harzrinne passt nicht in den Rand: Abstand und Breite dürfen zusammen höchstens "
                                    f"{platz - STEG:.1f} mm sein, oder der Rand muss breiter werden (--rand).")
        elif any(masse):
            raise ProjektFehler("Maße der Harzrinne wirken nur zusammen mit --harzrinne.")
        if arg.formteilung and arg.formteilung < MINDESTTEILUNG:
            raise ProjektFehler(f"--formteilung muss mindestens {MINDESTTEILUNG:g} mm sein, sonst bleibt zwischen den Fugen "
                                "kein Platz für die Passbohrungen.")
        projekt, flz = oeffne_projekt(arg.flz, arg.projekt, arg.aktualisieren)
        ziel = projekt / f"formhaelften_{arg.verlauf}.FCStd"
        if ziel.exists() and not arg.ueberschreiben:
            raise ProjektFehler(f"{ziel} gibt es schon und könnte von dir bearbeitet sein. "
                                "Mit --ueberschreiben ersetzen oder die Datei vorher umbenennen.")
        stellen = lies_profilstellen(flz)
        unbrauchbar = [st.kennung for st in stellen if len(st.punkte) < 5 or st.tiefe <= 0]
        if unbrauchbar or len(stellen) < 2:
            raise ProjektFehler("Keine brauchbaren Profildaten: " + (", ".join(unbrauchbar) or str(flz)))
        if arg.wurzelueberstand and any(st.k == 1 and abs(st.v_form) >= GLEICHE_V_FORM for st in stellen):
            raise ProjektFehler("--wurzelueberstand geht nicht zusammen mit einer V-Form an der Wurzel: Die Stirnfläche ist "
                                "dort abgeschrägt, der gerade Überstand ergäbe einen Hinterschnitt.")
        ergebnis = fuehre_aus(Path(__file__).resolve().parent / "flz2cad" / "fc_formhaelften.py",
                              {"flz": str(flz), "ziel": str(ziel), "verlauf": arg.verlauf, "rand": arg.rand,
                               "blockdicke": arg.blockdicke, "hinterkante": arg.hinterkante,
                               "passbohrung": arg.passbohrung, "bohrabstand": arg.bohrabstand,
                               "wurzelueberstand": arg.wurzelueberstand, "einsatz": arg.einsatz,
                               "harzrinne": rinne, "formteilung": arg.formteilung})
        if ergebnis["zu_duenn"]:
            raise ProjektFehler("Blockdicke zu klein, keine Datei geschrieben. " + ", ".join(
                f"{z['name']} braucht mehr als {z['noetig']:.1f} mm" for z in ergebnis["zu_duenn"]) + ".")
    except ProjektFehler as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1

    if arg.wurzelueberstand and not arg.einsatz:
        print("Hinweis: Überstand ohne Einsatz. Für den Einsatz zusätzlich --einsatz angeben.",
              file=sys.stderr)
    print(f"Formhälften ({arg.verlauf}): {ziel}")
    gut = True
    for f in ergebnis["formen"]:
        print(f"  {f['name']}: kleinste Platte je Hälfte {f['masse'][0]:.0f} × {f['masse'][1]:.0f} × {f['dicke']:g} mm"
              + (f", Form darin um {abs(f['masse'][2]):.0f}° gedreht" if abs(f["masse"][2]) >= 0.5 else "")
              + f", dünnster Boden {f['boden']:.1f} mm")
        if not f["winglet"] and ("Feld" in f["name"] or abs(f["v_form"]) >= GLEICHE_V_FORM):
            print(f"    V-Form {f['v_form']:g}°, Schräge der Stirnfläche innen {abs(f['schraegen'][0]):.2f}°, "
                  f"außen {abs(f['schraegen'][1]):.2f}°")
        if f["bohrungen"]:
            abstaende = [max(map(math.dist, reihe, reihe[1:])) for reihe in f["bohrungen"]]
            print(f"    {sum(map(len, f['bohrungen']))} Passbohrungen, Durchmesser {arg.passbohrung:g} mm, Abstand höchstens "
                  f"{max(abstaende):.0f} mm")
        for h in f["haelften"]:
            gut &= h["gut"]
            print(f"    {h['name']}: {h['volumen']:.0f} cm³"
                  + (f", {h['laenge']:.0f} mm lang" if h.get("laenge") else "") + ("" if h["gut"] else "  FEHLERHAFT"))
        if f["ohne_stift"]:
            print(f"Hinweis: {f['name']} hat an {f['ohne_stift']} Stellen in den Fugen keinen Platz für ein Stiftloch.",
                  file=sys.stderr)
        if f["hinterschnitt"][0] > HINTERSCHNITT:
            print(f"Warnung: {f['name']} hat bis zu {f['hinterschnitt'][0]:.2f} mm Hinterschnitt, am stärksten bei "
                  f"y = {f['hinterschnitt'][1]:.0f} mm. Dort lässt sich die Form nicht senkrecht abheben.", file=sys.stderr)
    return 0 if gut else 1


if __name__ == "__main__":
    sys.exit(main())
