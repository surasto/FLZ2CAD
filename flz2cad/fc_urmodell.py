"""Arbeitsskript, läuft in FreeCAD (nicht direkt aufrufen, siehe urmodell_freecad.py).

Baut das Urmodell oder den Kern mit Untermaß: je Tragfläche einen Volumenkörper für den Flügel und, falls vorhanden, einen für das Winglet.

Die Flächen entstehen nicht mit makeLoft, sondern direkt als B-Spline-Flächen. So ist genau festgelegt, wie sie zwischen
den Profilen verlaufen. In Profilrichtung ist es ein Spline um das ganze Profil, geteilt an der Nase (dort verläuft
später die Formtrennung). In Spannweitenrichtung ist es eine Gerade (Trapez) oder ein kubischer Spline.
"""
import math
import os
import sys

import FreeCAD
import Part
from FreeCAD import Vector

sys.path.insert(0, os.environ["FLZ2CAD_ORDNER"])
from flz2cad.fc_flaechen import (SEITENPUNKTE, flaeche, gleiche_stuetzstellen, koerper_anlegen, lies_flaechen,
                                 zu_koerpern)
from flz2cad.fc_gemeinsam import lies_auftrag, schreibe_ergebnis, schreibe_sichtbarkeit
from flz2cad.flz import lies_profilstellen
from flz2cad.kern import kernprofil
from flz2cad.verlauf import Abschnitt

KERNSCHRITT = 10.0      # größter Abstand der Schnitte (mm), an denen das Untermaß des Kerns gerechnet wird


def koerper(teile: list, us: list) -> Part.Shape:
    """Volumenkörper aus aufeinanderfolgenden Abschnitten."""
    nase = us[SEITENPUNKTE]
    seiten = []
    flaechen = [flaeche(t, us) for t in teile]
    for f in flaechen:
        _, _, v0, v1 = f.bounds()
        seiten += [f.toShape(us[0], nase, v0, v1), f.toShape(nase, us[-1], v0, v1),
                   Part.makeRuledSurface(f.uIso(us[0]).toShape(), f.uIso(us[-1]).toShape())]     # Hinterkante
    for f, v in ((flaechen[0], flaechen[0].bounds()[2]), (flaechen[-1], flaechen[-1].bounds()[3])):
        k = f.vIso(v)
        a, b = k.value(k.FirstParameter), k.value(k.LastParameter)
        seiten.append(Part.Face(Part.Wire([k.toShape(us[0], nase), k.toShape(nase, us[-1]), Part.makeLine(b, a)])))
    huelle = Part.makeShell(seiten)
    huelle.sewShape()
    fest = Part.makeSolid(huelle)
    if fest.Volume < 0:
        fest.reverse()
    return fest


def steigungen(s: list, werte: list) -> list:
    """Ableitung aus je drei Nachbarwerten (Parabel). Für die dichten Kernschnitte genauer als PCHIP, das an jedem
    Hoch- und Tiefpunkt abflacht; ein Überschwingen ist bei so kleinen Abständen kein Thema."""
    h = [b - a for a, b in zip(s, s[1:])]
    d = [(b - a) / w for a, b, w in zip(werte, werte[1:], h)]
    innen = [(d[i - 1] * h[i] + d[i] * h[i - 1]) / (h[i - 1] + h[i]) for i in range(1, len(d))]
    return [2 * d[0] - innen[0], *innen, 2 * d[-1] - innen[-1]]


def kernabschnitte(teile: list, us: list, laminat: float, mindestdicke: float) -> tuple[list, set]:
    """Abschnitte des Kerns zu denen des Urmodells und die Kennungen von Stellen, an denen kein Kern übrig bleibt.

    Gerechnet wird nicht nur an den Profilstellen, sondern etwa jeden Zentimeter: Zwischen den Stellen krümmt und
    verwindet sich die Haut, der Spalt würde dort sonst zu eng.
    """
    # Parameter dicht um das Profil, je Stützabschnitt vier
    dicht = [a + (b - a) * i / 4 for a, b in zip(us, us[1:]) for i in range(4)] + [us[-1]]
    flaechen = [flaeche(t, us) for t in teile]

    def kernschnitt(orte: list) -> list | None:
        """Kernpunkte im Raum. orte: [(Fläche, v)], an einem Knick beide angrenzenden Flächen."""
        f, v = orte[0]
        # Ebene des Schnitts: x von der Nase zur Hinterkante, y von der Unter- zur Oberseite
        null = f.value(us[SEITENPUNKTE], v)
        ex = ((f.value(us[0], v) + f.value(us[-1], v)) * 0.5 - null).normalize()
        ey = f.value(us[SEITENPUNKTE // 2], v) - f.value(us[-1 - SEITENPUNKTE // 2], v)
        ey = (ey - ex * ey.dot(ex)).normalize()
        punkte = [((p - null).dot(ex), (p - null).dot(ey)) for p in (f.value(u, v) for u in dicht)]
        normalen, abstaende = [], [0.0] * len(dicht)
        for g, w in orte:
            anteile = [(n.dot(ex), n.dot(ey)) for n in (g.normal(u, w) for u in dicht)]    # in der Schnittebene
            # Knick: Die Fläche, die mehr Abstand verlangt, bestimmt
            abstaende = [max(a, laminat / math.hypot(*n)) for a, n in zip(abstaende, anteile)]
            normalen = normalen or [(x / math.hypot(x, y), y / math.hypot(x, y)) for x, y in anteile]
        # Nach außen zeigt, was rechts vom Umlaufsinn liegt
        (x1, y1), (x2, y2), (nx, ny) = punkte[40], punkte[41], normalen[40]
        if nx * (y2 - y1) - ny * (x2 - x1) < 0:
            normalen = [(-a, -b) for a, b in normalen]
        kern = kernprofil(punkte, normalen, abstaende, laminat, mindestdicke)
        return kern and [tuple(null + ex * x + ey * y) for x, y in gleiche_stuetzstellen(kern)]

    ergebnis, zu_duenn, gemerkt = [], set(), {}
    for t in teile:
        weg, schnitte = [], []
        for i, (a, b) in enumerate(zip(t.s, t.s[1:])):
            anzahl = max(6, math.ceil((b - a) / KERNSCHRITT))
            for k in range(anzahl + (i == len(t.s) - 2)):
                v = a + (b - a) * k / anzahl
                if v not in gemerkt:                    # gemeinsame Schnitte zweier Abschnitte nur einmal
                    gemerkt[v] = kernschnitt([(g, v) for g, u in zip(flaechen, teile) if u.s[0] <= v <= u.s[-1]])
                if gemerkt[v] is None:
                    zu_duenn.add(t.kennungen[i + round(k / anzahl)])
                weg.append(v)
                schnitte.append(gemerkt[v])
        richtungen = None
        if t.richtungen and None not in schnitte:
            # Glatt durch die dichten Schnitte: jede Koordinate jedes Punkts für sich
            spalten = [[steigungen(weg, [s[j][k] for s in schnitte]) for k in range(3)] for j in range(len(us))]
            richtungen = [[tuple(m[i] for m in sp) for sp in spalten] for i in range(len(weg))]
        ergebnis.append(Abschnitt(t.winglet, t.kennungen, weg, schnitte, richtungen))
    return ergebnis, zu_duenn


def spitze_kuerzen(form, schnitt: list, davor: list, laminat: float):
    """Kürzt den Kern an der freien Spitze um die Laminatdicke, denn auch die Stirnseite wird belegt."""
    p = [Vector(*q) for q in schnitt]
    n = (p[0] - p[SEITENPUNKTE]).cross(p[SEITENPUNKTE // 2] - p[SEITENPUNKTE]).normalize()
    if n.dot(p[0] - Vector(*davor[0])) < 0:
        n = -n
    gross = 4 * max(form.BoundBox.DiagonalLength, 100.0)
    block = Part.makeBox(gross, gross, gross, Vector(-gross / 2, -gross / 2, 0))
    block.Placement = FreeCAD.Placement(p[0] - n * laminat, FreeCAD.Rotation(Vector(0, 0, 1), n))
    return form.cut(block)


auftrag = lies_auftrag()
stellen = lies_profilstellen(auftrag["flz"])
laminat = auftrag["laminat"]                            # 0 = Urmodell mit vollen Maßen
dok = FreeCAD.newDocument("Kern" if laminat else "Urmodell")
bericht, ausgelassen, gerade = [], [], []
for nr, us, alle in lies_flaechen(stellen, auftrag["hinterkante"], auftrag["verlauf"]):
    gerade += [t.kennungen for t in alle if t.eng]
    zu_duenn = set()
    if laminat:
        alle, zu_duenn = kernabschnitte(alle, us, laminat, auftrag["mindestdicke"])
    bloecke = zu_koerpern(alle)
    for teile in bloecke:
        art = "Winglet" if teile[0].winglet else "Fluegel"
        betroffen = sorted(zu_duenn & {k for t in teile for k in t.kennungen})
        if betroffen:
            ausgelassen.append({"name": f"{art.replace('ue', 'ü')} F{nr}", "stellen": betroffen})
            continue
        form = koerper(teile, us)
        if laminat and teile is bloecke[-1]:
            form = spitze_kuerzen(form, teile[-1].punkte[-1], teile[-1].punkte[-2], laminat)
            form = form.Solids[0] if len(form.Solids) == 1 else form
        name = f"{art.replace('ue', 'ü')} F{nr} {teile[0].kennungen[0][-2:]}–{teile[-1].kennungen[-1][-2:]}"
        bericht.append(koerper_anlegen(dok, form, f"{art}_F{nr}", ("Kern " if laminat else "") + name))
if bericht:
    dok.saveAs(auftrag["ziel"])
    schreibe_sichtbarkeit(auftrag["ziel"], dok.Objects)
schreibe_ergebnis({"koerper": bericht, "ausgelassen": ausgelassen, "gerade": gerade})
