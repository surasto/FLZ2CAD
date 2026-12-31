"""Arbeitsskript, läuft in FreeCAD (nicht direkt aufrufen, siehe form_freecad.py).

Baut das Urmodell: je Tragfläche einen Volumenkörper für den Flügel und, falls vorhanden, einen für das Winglet.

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
from flz2cad.fc_gemeinsam import lies_auftrag, schreibe_ergebnis, schreibe_sichtbarkeit
from flz2cad.flz import lies_profilstellen
from flz2cad.raum import mit_hinterkante
from flz2cad.verlauf import abschnitte

SEITENPUNKTE = 60       # Punkte je Profilseite, an Nase und Hinterkante dichter


def gleiche_stuetzstellen(punkte: list) -> tuple[list, list]:
    """Profil auf gemeinsame x-Werte bringen, damit Punkt j in allen Profilen dieselbe Stelle meint.

    Zwischen den Originalpunkten gilt der Spline, nicht der Linienzug; sonst würde die Nase eckig.
    """
    sauber = [p for i, p in enumerate(punkte) if i == 0 or math.dist(p, punkte[i - 1]) > 1e-9]
    kurve = Part.BSplineCurve()
    kurve.interpolate([Vector(x, y, 0) for x, y in sauber])
    u0, u1 = kurve.FirstParameter, kurve.LastParameter

    def x_wert(u):
        return kurve.value(u).x

    # Vorderster Punkt: grob suchen, dann durch Intervallteilung verfeinern
    raster = [u0 + (u1 - u0) * i / 2000 for i in range(2001)]
    i = min(range(1, 2000), key=lambda k: x_wert(raster[k]))
    a, b = raster[i - 1], raster[i + 1]
    for _ in range(60):
        c, d = a + (b - a) / 3, b - (b - a) / 3
        a, b = (a, d) if x_wert(c) < x_wert(d) else (c, b)
    nase = (a + b) / 2

    def y_bei(x, hinten):
        """y auf der Seite zwischen Nase und Hinterkante (Parameter hinten)."""
        a, b = nase, hinten
        for _ in range(60):
            m = (a + b) / 2
            a, b = (m, b) if x_wert(m) < x else (a, m)
        return kurve.value((a + b) / 2).y

    x_nase = x_wert(nase)
    xs = [(1 - math.cos(math.pi * i / SEITENPUNKTE)) / 2 for i in range(SEITENPUNKTE + 1)]
    lage = [x_nase + x * (1 - x_nase) for x in xs]
    oben = [y_bei(x, u0) for x in lage[1:-1]]
    unten = [y_bei(x, u1) for x in lage[1:-1]]
    return (xs[::-1] + xs[1:],
            [sauber[0][1], *oben[::-1], kurve.value(nase).y, *unten, sauber[-1][1]])


def flaeche(abschnitt, us: list) -> Part.BSplineSurface:
    """B-Spline-Fläche eines Abschnitts: u läuft um das Profil, v zur Spitze."""
    def pole(punkte):
        """Kontrollpunkte des Splines durch die Punkte; bei gleichen Parametern us sind die Knoten immer gleich."""
        k = Part.BSplineCurve()
        k.interpolate(Points=[Vector(*p) for p in punkte], Parameters=us)
        return k

    s, schnitte, richtungen = abschnitt.s, abschnitt.punkte, abschnitt.richtungen
    if richtungen is None:
        reihen, grad = [pole(p) for p in schnitte], 1
        vielfach = [2] + [1] * (len(s) - 2) + [2]
    else:
        # Kubischer Spline in Bézier-Form: zwischen zwei Schnitten je ein Kontrollpunkt entlang der Richtungen
        reihen, grad = [pole(schnitte[0])], 3
        for i in range(len(s) - 1):
            h = (s[i + 1] - s[i]) / 3
            reihen.append(pole([[p + h * r for p, r in zip(*q)] for q in zip(schnitte[i], richtungen[i])]))
            reihen.append(pole([[p - h * r for p, r in zip(*q)] for q in zip(schnitte[i + 1], richtungen[i + 1])]))
            if i == len(s) - 2:
                reihen.append(pole(schnitte[-1]))
        vielfach = [4] + [2] * (len(s) - 2) + [4]       # doppelte Knoten: Steigung stetig
    k = reihen[0]
    f = Part.BSplineSurface()
    f.buildFromPolesMultsKnots([list(spalte) for spalte in zip(*(r.getPoles() for r in reihen))],
                               k.getMultiplicities(), vielfach, k.getKnots(), s, False, False, k.Degree, grad)
    return f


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


def netzvolumen(form) -> float:
    """Volumen in cm³ aus einem feinen Dreiecksnetz. Shape.Volume liegt bei diesen Flächen um mehrere Prozent daneben."""
    punkte, dreiecke = form.tessellate(0.02)
    return abs(sum(punkte[a].dot(punkte[b].cross(punkte[c])) for a, b, c in dreiecke)) / 6000


auftrag = lies_auftrag()
stellen = lies_profilstellen(auftrag["flz"])
dok = FreeCAD.newDocument("Urmodell")
bericht = []
for nr in sorted({st.flaeche for st in stellen}):
    fl = [st for st in stellen if st.flaeche == nr]
    profile = []
    for st in fl:
        xs, ys = gleiche_stuetzstellen(mit_hinterkante(st, auftrag["hinterkante"]))
        profile.append(ys)
    # Gemeinsame Kurvenparameter: mittlere Bogenlänge um das Profil
    us = [0.0]
    for j in range(1, len(xs)):
        us.append(us[-1] + sum(math.dist((xs[j], y[j]), (xs[j - 1], y[j - 1])) for y in profile) / len(profile))

    alle = abschnitte(fl, xs, profile, auftrag["verlauf"])
    bloecke = []                                        # aufeinanderfolgende Abschnitte gleicher Art
    for t in alle:
        if not bloecke or bloecke[-1][-1].winglet != t.winglet:
            bloecke.append([])
        bloecke[-1].append(t)
    for teile in bloecke:
        art = "Winglet" if teile[0].winglet else "Fluegel"
        form = koerper(teile, us)
        # Körper (Body) mit fester Grundform, damit man in Part Design darauf weiterarbeiten kann
        grundform = dok.addObject("Part::Feature", f"Grundform_{art}_F{nr}")
        grundform.Shape = form
        grundform.Visibility = False
        body = dok.addObject("PartDesign::Body", f"{art}_F{nr}")
        body.Label = f"{art.replace('ue', 'ü')} F{nr} {teile[0].kennungen[0][-2:]}–{teile[-1].kennungen[-1][-2:]}"
        body.BaseFeature = grundform
        body.Origin.Visibility = False
        dok.recompute()
        fertig = body.Shape
        gut = not fertig.isNull() and fertig.isValid() and len(fertig.Solids) == 1 and fertig.Shells[0].isClosed()
        bericht.append({"name": body.Label, "gut": gut, "volumen": netzvolumen(form)})
dok.saveAs(auftrag["ziel"])
schreibe_sichtbarkeit(auftrag["ziel"], dok.Objects)
schreibe_ergebnis({"koerper": bericht})
