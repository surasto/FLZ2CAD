"""Grundriss (Draufsicht) der rechten Flügelhälfte als SVG, 1:1 in mm.

Lage im Bild: Wurzel links, Spitze rechts, Nasenleiste oben. Bild-x ist also y aus FLZ_Vortex, Bild-y ist x.
Senkrechte Segmente (Winglets mit 90° V-Form) haben von oben gesehen keine Fläche. Sie gehören deshalb nicht zum
Umriss, sondern erscheinen als eine Linie über die Länge, die sie von oben gesehen einnehmen.
"""
from itertools import groupby

from flz2cad.flz import Profilstelle
from flz2cad.svg import linienzug, svg_dokument

RAND = 10.0             # mm
SCHRIFT = 6.0           # Schriftgröße der Beschriftung in mm
SENKRECHT = 0.01        # Segmente, die in der Draufsicht schmaler sind (mm), gelten als senkrecht


def _kanten(st: Profilstelle) -> tuple[float, float, float]:
    """(y, x der Nase, x der Hinterkante) in mm. Die Verwindung verkürzt die Tiefe kaum und bleibt unbeachtet."""
    return st.y * 1000, st.x * 1000, (st.x + st.tiefe) * 1000


def _flaeche(stellen: list[Profilstelle]) -> tuple[str, list]:
    """Zeichnet eine Tragfläche; liefert (SVG-Gruppe, alle Punkte für den Bildausschnitt)."""
    paare = list(zip(stellen, stellen[1:]))
    flach = [(a, b) for a, b in paare if abs(b.y - a.y) * 1000 > SENKRECHT]
    steil = [(a, b) for a, b in paare if abs(b.y - a.y) * 1000 <= SENKRECHT]
    # Stellen des Umrisses, jede einmal, von der Wurzel zur Spitze
    im_umriss = list({st.k: st for paar in flach for st in paar}.values())

    teile, punkte = [], []
    if im_umriss:
        kanten = [_kanten(st) for st in im_umriss]
        umriss = [(y, vorn) for y, vorn, _ in kanten] + [(y, hinten) for y, _, hinten in reversed(kanten)]
        punkte += umriss
        teile.append(f'    <path id="F{stellen[0].flaeche}_umriss" d="{linienzug(umriss, True)}" stroke-width="0.3"/>')
        # Wurzel und Spitze sind schon Teil des Umrisses, dazwischen je Profilstelle eine Linie
        rippen = [f'      <path id="{st.kennung}" d="{linienzug([(y, vorn), (y, hinten)], False)}"/>'
                  for st, (y, vorn, hinten) in list(zip(im_umriss, kanten))[1:-1]]
        teile.append(f'    <g id="F{stellen[0].flaeche}_profilstellen" stroke-width="0.1">\n'
                     + "\n".join(rippen) + "\n    </g>")

    for nr, (y, gruppe) in enumerate(groupby(steil, key=lambda p: round(p[1].y * 1000, 2)), start=1):
        kanten = [_kanten(st) for paar in gruppe for st in paar]
        linie = [(y, min(k[1] for k in kanten)), (y, max(k[2] for k in kanten))]
        punkte += linie
        teile.append(f'    <path id="F{stellen[0].flaeche}_senkrecht{nr}" d="{linienzug(linie, False)}" '
                     'stroke-width="0.3" stroke-dasharray="4 2"/>')

    # Kennungen senkrecht über der Nasenleiste, rechts neben der Profilstelle; dort stören bei Pfeilung weder
    # Umriss noch Winglet-Linie. Würden sich zwei eng benachbarte überdecken, rückt die äußere weiter nach oben.
    texte, vorher = [], None
    for st in im_umriss:
        y, vorn, _ = _kanten(st)
        laenge = len(st.kennung) * SCHRIFT * 0.65
        unten = vorn - 3
        if vorher and y - vorher[0] < SCHRIFT and unten - laenge < vorher[1]:
            unten = min(unten, vorher[1] - laenge - 3)
        vorher = (y, unten)
        punkte += [(y, unten), (y + SCHRIFT, unten - laenge)]
        texte.append(f'      <text transform="translate({y + SCHRIFT * 0.85:.4f} {unten:.4f}) rotate(-90)">'
                     f'{st.kennung}</text>')
    teile.append(f'    <g id="F{stellen[0].flaeche}_beschriftung" font-family="sans-serif" font-size="{SCHRIFT}" '
                 'fill="#000000" stroke="none">\n' + "\n".join(texte) + "\n    </g>")
    return (f'  <g id="F{stellen[0].flaeche}" fill="none" stroke="#000000">\n' + "\n".join(teile) + "\n  </g>"), punkte


def grundriss_svg(stellen: list[Profilstelle], titel: str) -> str:
    """SVG-Text mit allen Tragflächen der Datei in ihrer Lage zueinander."""
    gruppen, punkte = [], []
    for _, gruppe in groupby(stellen, key=lambda st: st.flaeche):
        text, neu = _flaeche(list(gruppe))
        gruppen.append(text)
        punkte += neu
    beschreibung = ("Draufsicht der rechten Flügelhälfte, 1:1 in mm; Nasenleiste oben, Wurzel links. "
                    "Kennungen wie in profile.csv. Gestrichelt: senkrechte Segmente (Winglet).")
    return svg_dokument(punkte or [(0.0, 0.0)], RAND, titel, beschreibung, "\n".join(gruppen))
