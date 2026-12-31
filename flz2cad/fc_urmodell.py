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
from flz2cad.fc_flaechen import (SEITENPUNKTE, flaeche, koerper_anlegen, lies_flaechen, zu_koerpern)
from flz2cad.fc_gemeinsam import lies_auftrag, schreibe_ergebnis, schreibe_sichtbarkeit
from flz2cad.flz import lies_profilstellen
from flz2cad.kern import kernprofil
from flz2cad.verlauf import Abschnitt, pchip

MAX_ABSTAND = 2.0       # Vielfaches des Laminats: Grenze für den Abstand im Schnitt, wo die Haut ihn sehr flach schneidet
KERNSCHRITT = 10.0      # größter Abstand der Schnitte (mm), an denen das Untermaß des Kerns gerechnet wird


def koerper(teile: list, us: list, spitze_nase: bool) -> Part.Shape:
    """Volumenkörper aus aufeinanderfolgenden Abschnitten.

    spitze_nase: Ober- und Unterseite als getrennte Splines. Beim Kern ist die Nase oft eine echte Spitze, an der ein
    durchgehender Spline Schlaufen macht.
    """
    nase = us[SEITENPUNKTE]
    if spitze_nase:
        bereiche = (slice(0, SEITENPUNKTE + 1), slice(SEITENPUNKTE, None))
        flaechen = [tuple(flaeche(t, us, b) for b in bereiche) for t in teile]
    else:
        flaechen = [(f, f) for f in (flaeche(t, us) for t in teile)]
    seiten = []
    for oben, unten in flaechen:
        _, _, v0, v1 = oben.bounds()
        seiten += [oben.toShape(us[0], nase, v0, v1), unten.toShape(nase, us[-1], v0, v1),
                   Part.makeRuledSurface(oben.uIso(us[0]).toShape(), unten.uIso(us[-1]).toShape())]    # Hinterkante
    for (oben, unten), i in ((flaechen[0], 2), (flaechen[-1], 3)):
        o, u = oben.vIso(oben.bounds()[i]), unten.vIso(unten.bounds()[i])
        seiten.append(Part.Face(Part.Wire([o.toShape(us[0], nase), u.toShape(nase, us[-1]),
                                           Part.makeLine(u.value(us[-1]), o.value(us[0]))])))
    huelle = Part.makeShell(seiten)
    huelle.sewShape()
    fest = Part.makeSolid(huelle)
    if fest.Volume < 0:
        fest.reverse()
    return fest


def kernabschnitte(teile: list, us: list, laminat: float, mindestdicke: float) -> list:
    """Je Körper (Flügel, Winglet) die Abschnitte des Kerns und um wie viele mm er an beiden Enden kürzer ist.

    Wo das Laminat beider Seiten den Flügel ausfüllt, meist an der Spitze, bleibt kein Kern übrig. Er endet dann
    davor. Bleibt gar nichts übrig, ist die Liste der Abschnitte leer.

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
            abstaende = [max(a, laminat / max(math.hypot(*n), 1 / MAX_ABSTAND)) for a, n in zip(abstaende, anteile)]
            normalen = normalen or [(x / math.hypot(x, y), y / math.hypot(x, y)) for x, y in anteile]
        # Nach außen zeigt, was rechts vom Umlaufsinn liegt
        (x1, y1), (x2, y2), (nx, ny) = punkte[40], punkte[41], normalen[40]
        if nx * (y2 - y1) - ny * (x2 - x1) < 0:
            normalen = [(-a, -b) for a, b in normalen]
        kern = kernprofil(punkte, normalen, abstaende, laminat, mindestdicke, SEITENPUNKTE)
        return kern and [tuple(null + ex * x + ey * y) for x, y in kern]

    gemerkt = {}

    def schnitt_bei(v: float) -> list | None:
        if v not in gemerkt:                            # gemeinsame Schnitte zweier Abschnitte nur einmal rechnen
            gemerkt[v] = kernschnitt([(g, v) for g, u in zip(flaechen, teile) if u.s[0] <= v <= u.s[-1]])
        return gemerkt[v]

    def grenze(gut: float, schlecht: float) -> float:
        """Weg, bis zu dem noch ein Kern übrig bleibt, auf 0,05 mm genau."""
        while abs(schlecht - gut) > 0.05:
            mitte = (gut + schlecht) / 2
            gut, schlecht = (mitte, schlecht) if schnitt_bei(mitte) else (gut, mitte)
        return gut

    ergebnis = []
    for gruppe in zu_koerpern(teile):
        wege = []                                       # je Abschnitt die Stellen, an denen gerechnet wird
        for t in gruppe:
            weg = [t.s[0]]
            for a, b in zip(t.s, t.s[1:]):
                anzahl = max(6, math.ceil((b - a) / KERNSCHRITT))
                weg += [a + (b - a) * k / anzahl for k in range(1, anzahl)] + [b]
            wege.append(weg)

        # Längstes zusammenhängendes Stück mit Kern
        alle_v = sorted({v for weg in wege for v in weg})
        stuecke = [[]]
        for v in alle_v:
            if schnitt_bei(v):
                stuecke[-1].append(v)
            elif stuecke[-1]:
                stuecke.append([])
        stueck = max(stuecke, key=lambda q: q[-1] - q[0] if q else -1)
        if len(stueck) < 2:
            ergebnis.append(([], 0.0, 0.0))
            continue
        von, bis = stueck[0], stueck[-1]
        dicht_v = []
        if von > alle_v[0]:
            von = grenze(von, alle_v[alle_v.index(von) - 1])
            dicht_v += [von + KERNSCHRITT / 2 ** k for k in range(7)]
        if bis < alle_v[-1]:
            bis = grenze(bis, alle_v[alle_v.index(bis) + 1])
            dicht_v += [bis - KERNSCHRITT / 2 ** k for k in range(7)]   # dort wird der Kern schnell schmaler

        kern = []
        for t, weg in zip(gruppe, wege):
            a, b = max(von, t.s[0]), min(bis, t.s[-1])
            if b - a < 0.05:
                continue
            punkte = sorted({v for v in weg + dicht_v if a < v < b})
            weg = [a] + [v for v in punkte if v - a > 0.05 and b - v > 0.05] + [b]
            schnitte = [schnitt_bei(v) for v in weg]
            richtungen = None
            if t.richtungen and len(weg) > 2:
                # Glatt durch die dichten Schnitte: jede Koordinate jedes Punkts für sich
                spalten = [[pchip(weg, [s[j][k] for s in schnitte]) for k in range(3)] for j in range(len(us))]
                richtungen = [[tuple(m[i] for m in sp) for sp in spalten] for i in range(len(weg))]
            kern.append(Abschnitt(t.winglet, t.kennungen, weg, schnitte, richtungen))
        ergebnis.append((kern, von - alle_v[0], alle_v[-1] - bis))
    return ergebnis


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
bericht, ausgelassen, gekuerzt, gerade = [], [], [], []
for nr, us, alle in lies_flaechen(stellen, auftrag["hinterkante"], auftrag["verlauf"]):
    gerade += [t.kennungen for t in alle if t.eng]
    bloecke = zu_koerpern(alle)
    if laminat:
        kerne = kernabschnitte(alle, us, laminat, auftrag["mindestdicke"])
    else:
        kerne = [(teile, 0.0, 0.0) for teile in bloecke]
    for original, (teile, anfang, ende) in zip(bloecke, kerne):
        art = "Winglet" if original[0].winglet else "Fluegel"
        kurz = f"{art.replace('ue', 'ü')} F{nr}"
        if not teile:
            ausgelassen.append(kurz)
            continue
        if anfang or ende:
            gekuerzt.append({"name": kurz, "anfang": anfang, "ende": ende})
        form = koerper(teile, us, bool(laminat))
        if laminat and original is bloecke[-1]:
            form = spitze_kuerzen(form, original[-1].punkte[-1], original[-1].punkte[-2], laminat)
            form = form.Solids[0] if len(form.Solids) == 1 else form
        name = f"{kurz} {original[0].kennungen[0][-2:]}–{original[-1].kennungen[-1][-2:]}"
        bericht.append(koerper_anlegen(dok, form, f"{art}_F{nr}", ("Kern " if laminat else "") + name))
if bericht:
    dok.saveAs(auftrag["ziel"])
    schreibe_sichtbarkeit(auftrag["ziel"], dok.Objects)
schreibe_ergebnis({"koerper": bericht, "ausgelassen": ausgelassen, "gekuerzt": gekuerzt, "gerade": gerade})
