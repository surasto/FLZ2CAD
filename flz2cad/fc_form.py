"""Arbeitsskript, läuft in FreeCAD (nicht direkt aufrufen, siehe form_freecad.py).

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
from flz2cad.fc_gemeinsam import lies_auftrag, schreibe_ergebnis, schreibe_sichtbarkeit
from flz2cad.flz import lies_profilstellen
from flz2cad.kern import kernprofil
from flz2cad.raum import mit_hinterkante
from flz2cad.verlauf import Abschnitt, abschnitte

SEITENPUNKTE = 60       # Punkte je Profilseite, an Nase und Hinterkante dichter
KERNSCHRITT = 10.0      # größter Abstand der Schnitte (mm), an denen das Untermaß des Kerns gerechnet wird


def gleiche_stuetzstellen(punkte: list) -> list:
    """Profil auf gleiche Anteile der Tiefe bringen, damit Punkt j in allen Profilen dieselbe Stelle meint.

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
    x_ende = (sauber[0][0] + sauber[-1][0]) / 2
    lage = [x_nase + x * (x_ende - x_nase) for x in xs]
    oben = [y_bei(x, u0) for x in lage[1:-1]]
    unten = [y_bei(x, u1) for x in lage[1:-1]]
    return list(zip(lage[::-1] + lage[1:],
                    [sauber[0][1], *oben[::-1], kurve.value(nase).y, *unten, sauber[-1][1]]))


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
for nr in sorted({st.flaeche for st in stellen}):
    fl = [st for st in stellen if st.flaeche == nr]
    profile = [gleiche_stuetzstellen(mit_hinterkante(st, auftrag["hinterkante"])) for st in fl]
    # Gemeinsame Kurvenparameter: mittlere Bogenlänge um das Profil
    us = [0.0]
    for j in range(1, len(profile[0])):
        us.append(us[-1] + sum(math.dist(p[j], p[j - 1]) for p in profile) / len(profile))

    alle = abschnitte(fl, profile, auftrag["verlauf"])
    gerade += [t.kennungen for t in alle if t.eng]
    zu_duenn = set()
    if laminat:
        alle, zu_duenn = kernabschnitte(alle, us, laminat, auftrag["mindestdicke"])
    bloecke = []                                        # aufeinanderfolgende Abschnitte gleicher Art
    for t in alle:
        if not bloecke or bloecke[-1][-1].winglet != t.winglet:
            bloecke.append([])
        bloecke[-1].append(t)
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
        # Körper (Body) mit fester Grundform, damit man in Part Design darauf weiterarbeiten kann
        grundform = dok.addObject("Part::Feature", f"Grundform_{art}_F{nr}")
        grundform.Shape = form
        grundform.Visibility = False
        body = dok.addObject("PartDesign::Body", f"{art}_F{nr}")
        body.Label = ("Kern " if laminat else "") + f"{art.replace('ue', 'ü')} F{nr} {teile[0].kennungen[0][-2:]}–{teile[-1].kennungen[-1][-2:]}"
        body.BaseFeature = grundform
        body.Origin.Visibility = False
        dok.recompute()
        fertig = body.Shape
        gut = not fertig.isNull() and fertig.isValid() and len(fertig.Solids) == 1 and fertig.Shells[0].isClosed()
        bericht.append({"name": body.Label, "gut": gut, "volumen": netzvolumen(form)})
if bericht:
    dok.saveAs(auftrag["ziel"])
    schreibe_sichtbarkeit(auftrag["ziel"], dok.Objects)
schreibe_ergebnis({"koerper": bericht, "ausgelassen": ausgelassen, "gerade": gerade})
