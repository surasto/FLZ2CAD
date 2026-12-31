"""Flächen des Urmodells, gemeinsam für fc_urmodell.py und fc_formhaelften.py. Läuft in FreeCAD."""
import math

import Part
from FreeCAD import Vector

from flz2cad.raum import mit_hinterkante
from flz2cad.verlauf import abschnitte

SEITENPUNKTE = 60       # Punkte je Profilseite, an Nase und Hinterkante dichter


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


def flaeche(abschnitt, us: list, bereich: slice = slice(None)) -> Part.BSplineSurface:
    """B-Spline-Fläche eines Abschnitts: u läuft um das Profil, v zur Spitze. bereich: nur diese Profilpunkte."""
    def pole(punkte):
        """Kontrollpunkte des Splines durch die Punkte; bei gleichen Parametern us sind die Knoten immer gleich."""
        k = Part.BSplineCurve()
        k.interpolate(Points=[Vector(*p) for p in punkte[bereich]], Parameters=us[bereich])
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


def lies_flaechen(stellen: list, hinterkante: float, verlauf: str):
    """Liefert je Tragfläche Nummer, Kurvenparameter um das Profil und die Abschnitte von der Wurzel zur Spitze."""
    for nr in sorted({st.flaeche for st in stellen}):
        fl = [st for st in stellen if st.flaeche == nr]
        profile = [gleiche_stuetzstellen(mit_hinterkante(st, hinterkante)) for st in fl]
        # Gemeinsame Kurvenparameter: mittlere Bogenlänge um das Profil
        us = [0.0]
        for j in range(1, len(profile[0])):
            us.append(us[-1] + sum(math.dist(p[j], p[j - 1]) for p in profile) / len(profile))
        yield nr, us, abschnitte(fl, profile, verlauf)


def zu_koerpern(alle: list) -> list:
    """Fasst aufeinanderfolgende Abschnitte gleicher Art (Flügel oder Winglet) zusammen."""
    bloecke = []
    for t in alle:
        if not bloecke or bloecke[-1][-1].winglet != t.winglet:
            bloecke.append([])
        bloecke[-1].append(t)
    return bloecke


def netzvolumen(form) -> float:
    """Volumen in cm³ aus einem feinen Dreiecksnetz. Shape.Volume liegt bei diesen Flächen um mehrere Prozent daneben."""
    punkte, dreiecke = form.tessellate(0.02)
    return abs(sum(punkte[a].dot(punkte[b].cross(punkte[c])) for a, b, c in dreiecke)) / 6000


def koerper_anlegen(dok, form, name: str, label: str) -> dict:
    """Körper (Body) mit fester Grundform, damit man in Part Design darauf weiterarbeiten kann. Liefert den Bericht."""
    grundform = dok.addObject("Part::Feature", f"Grundform_{name}")
    grundform.Shape = form
    grundform.Visibility = False
    body = dok.addObject("PartDesign::Body", name)
    body.Label = label
    body.BaseFeature = grundform
    body.Origin.Visibility = False
    dok.recompute()
    fertig = body.Shape
    gut = not fertig.isNull() and fertig.isValid() and len(fertig.Solids) == 1 and fertig.Shells[0].isClosed()
    return {"name": body.Label, "gut": gut, "volumen": netzvolumen(form)}
