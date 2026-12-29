"""Zeichnet die rechte Flügelhälfte als SVG, 1:1 in mm: Grundriss (Draufsicht), Seitenansicht und
Abwicklung der Winglets.

Alle Ansichten entstehen gleich. Jede Profilstelle ist eine Linie von der Nase zur Hinterkante; unterschiedlich ist nur,
über welcher Querkoordinate sie steht:

- Grundriss: über y. Im Bild ist die Wurzel links und die Nasenleiste oben (Bild-x = y, Bild-y = x).
- Winglet: über z. Im Bild ist die Nase links und oben ist oben (Bild-x = x, Bild-y = -z), also von innen gesehen.
- Abwicklung: wie Winglet, aber über der wahren Länge entlang der Fläche statt über z.

Die ersten beiden sind Projektionen: Ein um 80° geneigtes Winglet erscheint in der Seitenansicht um 1,5 % niedriger.

Senkrechte Segmente (Winglets mit 90° V-Form) haben von oben gesehen keine Fläche. Im Grundriss gehören sie deshalb
nicht zum Umriss, sondern erscheinen als eine Linie über die Länge, die sie von oben gesehen einnehmen.
"""
from dataclasses import dataclass
from itertools import groupby
from typing import Callable

from flz2cad.flz import Profilstelle
from flz2cad.svg import linienzug, svg_dokument

RAND = 10.0             # mm
SCHRIFT = 6.0           # Schriftgröße der Beschriftung in mm
SENKRECHT = 0.01        # Segmente, die in der Draufsicht schmaler sind (mm), gelten als senkrecht
STUFE = 0.1             # kleinere Sprünge der Drehachse (mm) sind Rundung der Prozentangabe in der .flz
WINGLET_V_FORM = 45.0   # Segmente mit steilerer V-Form (Grad) gehören zum Winglet


@dataclass
class Ansicht:
    quer: Callable      # Profilstelle → Querkoordinate in mm (y, z oder wahre Länge)
    bild: Callable      # (Querkoordinate, x) in mm → Bildpunkt
    drehung: int        # Drehung der Kennungen: Sie laufen von der Nase weg nach vorn


DRAUFSICHT = Ansicht(lambda st: st.y * 1000, lambda q, x: (q, x), -90)
SEITENANSICHT = Ansicht(lambda st: st.z * 1000, lambda q, x: (x, -q), 0)


def _kanten(st: Profilstelle, a: Ansicht) -> tuple[float, float, float]:
    """(Querkoordinate, x der Nase, x der Hinterkante) in mm. Die Verwindung verkürzt die Tiefe kaum und bleibt
    unbeachtet."""
    return a.quer(st), st.x * 1000, (st.x + st.tiefe) * 1000


def _ruder(paare: list, a: Ansicht) -> list[dict]:
    """Fasst benachbarte Segmente derselben Klappengruppe zu Rudern zusammen: {"gruppe", "achse", "hinten"}.

    achse und hinten (Hinterkante) sind Punktfolgen (Querkoordinate, x) von innen nach außen.
    """
    ruder = []
    for innen, aussen in paare:
        if aussen.ruder is None:
            continue
        gruppe, *tiefen = aussen.ruder
        achse, hinten = [], []
        for st, tiefe in zip((innen, aussen), tiefen):
            q, _, x_hinten = _kanten(st, a)
            achse.append((q, x_hinten - tiefe * st.tiefe * 1000))
            hinten.append((q, x_hinten))
        if ruder and ruder[-1]["gruppe"] == gruppe and ruder[-1]["hinten"][-1] == hinten[0]:
            # Fortsetzung: gemeinsamen Punkt nur einmal; echte Stufen in der Tiefe bleiben stehen
            ruder[-1]["achse"] += achse[1:] if abs(ruder[-1]["achse"][-1][1] - achse[0][1]) < STUFE else achse
            ruder[-1]["hinten"] += hinten[1:]
        else:
            ruder.append({"gruppe": gruppe, "achse": achse, "hinten": hinten})
    return ruder


def _ruder_svg(kennung: str, r: dict, a: Ansicht) -> str:
    """Ruder als graue Fläche, seitliche Schnitte als Linien, Drehachse strichpunktiert, dazu die Klappengruppe."""
    achse, hinten = ([a.bild(*p) for p in r[teil]] for teil in ("achse", "hinten"))
    schnitte = " ".join(linienzug([vorn, ende], False) for vorn, ende in ((achse[0], hinten[0]), (achse[-1], hinten[-1])))

    # Beschriftung in der Mitte des breitesten Abschnitts
    def laengster(punkte):
        return max(zip(punkte, punkte[1:]), key=lambda p: abs(p[1][0] - p[0][0]))
    ecken = [a.bild(*p) for teil in ("achse", "hinten") for p in laengster(r[teil])]
    x, y = (sum(p[i] for p in ecken) / 4 for i in (0, 1))
    return (f'    <g id="{kennung}">\n'
            f'      <path id="{kennung}_flaeche" d="{linienzug(achse + hinten[::-1], True)}" '
            'fill="#dddddd" stroke="none"/>\n'
            f'      <path id="{kennung}_schnitte" d="{schnitte}" stroke-width="0.3"/>\n'
            f'      <path id="{kennung}_drehachse" d="{linienzug(achse, False)}" stroke-width="0.3" '
            'stroke-dasharray="8 2 1 2"/>\n'
            f'      <text x="{x:.4f}" y="{y + SCHRIFT * 0.35:.4f}" text-anchor="middle" font-family="sans-serif" '
            f'font-size="{SCHRIFT}" fill="#000000" stroke="none">K{r["gruppe"]}</text>\n    </g>')


def _kennungen(stellen: list[Profilstelle], a: Ansicht) -> tuple[list[str], list]:
    """Kennungen vor der Nasenleiste, außen neben der Profilstelle; dort stören bei Pfeilung weder Umriss noch
    Winglet-Linie. Würden sich zwei eng benachbarte überdecken, rückt die äußere weiter nach vorn."""
    texte, punkte, vorher = [], [], None
    for st in stellen:
        q, vorn, _ = _kanten(st, a)
        laenge = len(st.kennung) * SCHRIFT * 0.65
        ende = vorn - 3
        if vorher and abs(q - vorher[0]) < SCHRIFT and ende - laenge < vorher[1]:
            ende = min(ende, vorher[1] - laenge - 3)
        vorher = (q, ende)
        punkte += [a.bild(q, ende), a.bild(q + SCHRIFT, ende - laenge)]
        if a.drehung:                                   # Text läuft vom Ende an der Nase nach oben
            x, y = a.bild(q + SCHRIFT * 0.85, ende)
            texte.append(f'      <text transform="translate({x:.4f} {y:.4f}) rotate({a.drehung})">{st.kennung}</text>')
        else:                                           # Text endet kurz vor der Nase
            x, y = a.bild(q + SCHRIFT * 0.15, ende)
            texte.append(f'      <text x="{x:.4f}" y="{y:.4f}" text-anchor="end">{st.kennung}</text>')
    return texte, punkte


def _zeichne(paare: list, name: str, a: Ansicht) -> tuple[list[str], list]:
    """Ruder, Umriss, Profilstellen und Kennungen der Segmente (Paare aus innerer und äußerer Stelle)."""
    if not paare:
        return [], []
    stellen = [paare[0][0]] + [aussen for _, aussen in paare]       # von innen nach außen
    kanten = [_kanten(st, a) for st in stellen]
    umriss = [a.bild(q, vorn) for q, vorn, _ in kanten] + [a.bild(q, hinten) for q, _, hinten in reversed(kanten)]

    # Ruder zuerst, damit die Linien darüber liegen
    teile = [_ruder_svg(f"{name}_ruder{nr}", r, a) for nr, r in enumerate(_ruder(paare, a), start=1)]
    teile.append(f'    <path id="{name}_umriss" d="{linienzug(umriss, True)}" stroke-width="0.3"/>')
    # Erste und letzte Stelle sind schon Teil des Umrisses, dazwischen je Profilstelle eine Linie
    rippen = [f'      <path id="{st.kennung}" d="{linienzug([a.bild(q, vorn), a.bild(q, hinten)], False)}"/>'
              for st, (q, vorn, hinten) in list(zip(stellen, kanten))[1:-1]]
    teile.append(f'    <g id="{name}_profilstellen" stroke-width="0.1">\n' + "\n".join(rippen) + "\n    </g>")
    texte, punkte = _kennungen(stellen, a)
    teile.append(f'    <g id="{name}_beschriftung" font-family="sans-serif" font-size="{SCHRIFT}" '
                 'fill="#000000" stroke="none">\n' + "\n".join(texte) + "\n    </g>")
    return teile, umriss + punkte


def _senkrechte(paare: list, name: str) -> tuple[list[str], list]:
    """Senkrechte Segmente in der Draufsicht: je Lage y eine gestrichelte Linie."""
    teile, punkte = [], []
    for nr, (q, gruppe) in enumerate(groupby(paare, key=lambda p: round(p[1].y * 1000, 2)), start=1):
        kanten = [_kanten(st, DRAUFSICHT) for paar in gruppe for st in paar]
        linie = [(q, min(k[1] for k in kanten)), (q, max(k[2] for k in kanten))]
        punkte += linie
        teile.append(f'    <path id="{name}_senkrecht{nr}" d="{linienzug(linie, False)}" '
                     'stroke-width="0.3" stroke-dasharray="4 2"/>')
    return teile, punkte


def _segmente(stellen: list[Profilstelle]) -> list[tuple[str, list]]:
    """Je Tragfläche ihr Name (F0 …) und die Segmente als Paare (innere Stelle, äußere Stelle)."""
    flaechen = [list(gruppe) for _, gruppe in groupby(stellen, key=lambda st: st.flaeche)]
    return [(f"F{fl[0].flaeche}", list(zip(fl, fl[1:]))) for fl in flaechen]


def _gruppe(name: str, teile: list[str]) -> str:
    return f'  <g id="{name}" fill="none" stroke="#000000">\n' + "\n".join(teile) + "\n  </g>"


def grundriss_svg(stellen: list[Profilstelle], titel: str) -> str:
    """Draufsicht aller Tragflächen der Datei in ihrer Lage zueinander."""
    gruppen, punkte = [], []
    for name, paare in _segmente(stellen):
        def senkrecht(paar):
            return abs(paar[1].y - paar[0].y) * 1000 <= SENKRECHT
        teile, neu = _zeichne([p for p in paare if not senkrecht(p)], name, DRAUFSICHT)
        striche, enden = _senkrechte([p for p in paare if senkrecht(p)], name)
        gruppen.append(_gruppe(name, teile + striche))
        punkte += neu + enden
    beschreibung = ("Draufsicht der rechten Flügelhälfte, 1:1 in mm; Nasenleiste oben, Wurzel links. "
                    "Kennungen wie in profile.csv. Gestrichelt: senkrechte Segmente (Winglet). "
                    "Grau: Ruder mit Klappengruppe (K…), Drehachse strichpunktiert, ohne Ausschlag.")
    return svg_dokument(punkte or [(0.0, 0.0)], RAND, titel, beschreibung, "\n".join(gruppen))


def _winglets(stellen: list[Profilstelle]) -> list[tuple[str, list]]:
    """Name und Segmente jedes zusammenhängenden steilen Abschnitts; normalerweise genau einer am Flügelende."""
    winglets = []
    for name, paare in _segmente(stellen):
        abschnitte = [list(g) for steil, g in groupby(paare, key=lambda p: abs(p[1].v_form) > WINGLET_V_FORM) if steil]
        for nr, abschnitt in enumerate(abschnitte, start=1):
            winglets.append((f"{name}_winglet" + (str(nr) if len(abschnitte) > 1 else ""), abschnitt))
    return winglets


def winglet_svg(stellen: list[Profilstelle], titel: str) -> str | None:
    """Seitenansicht aller Segmente mit steiler V-Form oder None, wenn es keine gibt."""
    gruppen, punkte = [], []
    for name, abschnitt in _winglets(stellen):
        teile, neu = _zeichne(abschnitt, name, SEITENANSICHT)
        gruppen.append(_gruppe(name, teile))
        punkte += neu
    if not gruppen:
        return None
    beschreibung = ("Seitenansicht des rechten Winglets von innen, 1:1 in mm; Nase links, oben ist oben. "
                    "Kennungen wie in profile.csv. Grau: Ruder mit Klappengruppe (K…), Drehachse strichpunktiert, "
                    "ohne Ausschlag.")
    return svg_dokument(punkte, RAND, titel, beschreibung, "\n".join(gruppen))


def _abwicklung(fuss: Profilstelle, nach_oben: bool) -> Ansicht:
    """Wie die Seitenansicht, aber über der wahren Länge entlang der Fläche, gemessen ab dem Wingletfuß."""
    richtung = 1000 if nach_oben else -1000
    return Ansicht(lambda st: (st.s - fuss.s) * richtung, SEITENANSICHT.bild, SEITENANSICHT.drehung)


def abwicklung_svg(stellen: list[Profilstelle], titel: str) -> str | None:
    """Schräge Winglets in wahrer Länge oder None, wenn alle Winglets senkrecht stehen oder es keine gibt.

    Jedes Segment ist eben und wird um seine Fußlinie in die Bildebene geklappt. Bei senkrechten Winglets käme
    dasselbe Bild wie in der Seitenansicht heraus.
    """
    gruppen, punkte = [], []
    for name, abschnitt in _winglets(stellen):
        fuss, spitze = abschnitt[0][0], abschnitt[-1][1]
        if abs((spitze.s - fuss.s) - abs(spitze.z - fuss.z)) * 1000 <= SENKRECHT:
            continue
        name += "_abwicklung"
        teile, neu = _zeichne(abschnitt, name, _abwicklung(fuss, spitze.z >= fuss.z))
        gruppen.append(_gruppe(name, teile))
        punkte += neu
    if not gruppen:
        return None
    beschreibung = ("Abwicklung des rechten Winglets in wahrer Länge, 1:1 in mm; von innen gesehen, Nase links, "
                    "Wingletfuß bei Höhe 0. Kennungen wie in profile.csv. Grau: Ruder mit Klappengruppe (K…), "
                    "Drehachse strichpunktiert, ohne Ausschlag.")
    return svg_dokument(punkte, RAND, titel, beschreibung, "\n".join(gruppen))
