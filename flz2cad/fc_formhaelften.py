"""Arbeitsskript, läuft in FreeCAD (nicht direkt aufrufen, siehe formhaelften_freecad.py).

Baut je Flügel und Winglet zwei Negativ-Formhälften. Sie entstehen nicht durch Abziehen des Urmodells aus einem Block,
sondern werden aus den Flächen des Urmodells zusammengesetzt; der Abdruck ist also genau dieselbe Fläche.

V-Form: Knickt der Flügel, wird er an der Knickstelle in ebene Felder getrennt. Jedes Feld liegt flach in seiner eigenen
Form; die V-Form steckt nur als Schräge in den Stirnflächen. Am Knick bekommen beide Seiten die halbe Änderung.

Trennung: vorn an der Nasenkante, hinten in der Mitte der Hinterkante; jede Schale bekommt also deren halbe Dicke. Von dort
läuft die Trennfläche waagerecht zum Blockrand und folgt dabei der Verwindung. Entformt wird in z-Richtung; Winglets werden dafür flach gelegt.

Enden: Die freie Spitze ist geschlossen, davor liegt der Rand. An der Wurzel und am Übergang Flügel/Winglet endet der
Block genau am Schnitt, die Form ist dort offen.

Mit Wurzelüberstand läuft das Wurzelprofil gerade über die Flügelmitte hinaus (nach -y). Dort liegt kein Laminat, sondern
ein Einsatz, der den Überstand genau ausfüllt.

Vorder- und Hinterkante des Blocks folgen Nasen- und Endleiste im Abstand des Rands, damit gepfeilte Flügel keinen
unnötig großen Block brauchen. Die Formen weiterer Felder und des Winglets liegen nach außen versetzt daneben.

Die Harzrinne (wahlweise) läuft in der Unterschale rund um den Abdruck und nimmt überschüssiges Harz auf. An der Wurzel und
am Übergang Flügel/Winglet ist sie offen. Der Querschnitt ist halbrund, die Tiefe also die halbe Breite, senkrecht ab der Trennfläche gemessen.

Formteilung (wahlweise): Beide Schalen werden quer zur Spannweite in Abschnitte geteilt, die Fugen der Oberschale um eine
halbe Länge versetzt. In den Schnittflächen sitzen vorn und hinten Löcher für Stifte. Passbohrungen weichen den Fugen aus.

Passbohrungen gehen senkrecht durch beide Schalen, in der Mitte des vorderen und hinteren Rands.
"""
import math
import os
import sys
from itertools import groupby

import FreeCAD
import Part
from FreeCAD import Vector

sys.path.insert(0, os.environ["FLZ2CAD_ORDNER"])
from flz2cad.fc_flaechen import SEITENPUNKTE, flaeche, koerper_anlegen, lies_flaechen
from flz2cad.fc_gemeinsam import lies_auftrag, schreibe_ergebnis, schreibe_sichtbarkeit
from flz2cad.flz import lies_profilstellen
from flz2cad.formrand import Linie, ausweichen, kleinste_platte, parallele, teilstellen
from flz2cad.verlauf import Abschnitt

BLOCKABSTAND = 50.0     # mm zwischen den Blöcken benachbarter Felder und des Winglets
KNOTENABSTAND = 10.0    # mm; so fein folgen Blockrand und Harzrinne der Nasen- und Endleiste
MINDESTABSCHNITT = 40.0 # mm; kürzere Reste teilt sich der letzte Abschnitt mit seinem Nachbarn
STIFTTIEFE = 10.5       # mm je Abschnitt, für 20 mm lange Stifte in den Fugen
STIFTSTEG = 2.0         # mm Material rund um ein Stiftloch
MINDESTBODEN = 10.0     # mm Material über und unter dem Abdruck, wenn die Blockdicke nicht vorgegeben ist


def flach_gelegt(teile: list, am_ort: bool) -> list:
    """Dreht ein Feld um die x-Achse, bis seine V-Form waagerecht liegt; beim Winglet zählt die mittlere V-Form.

    am_ort: Die Nase am Anfang des Felds bleibt, wo sie am Flügel ist; sonst liegt sie danach bei y = z = 0.
    """
    a, b = teile[0].punkte[0][SEITENPUNKTE], teile[-1].punkte[-1][SEITENPUNKTE]
    winkel = math.atan2(b[2] - a[2], b[1] - a[1]) if teile[0].winglet else math.radians(teile[0].v_form)
    c, s = math.cos(winkel), math.sin(winkel)
    ziel = a[1:] if am_ort else (0.0, 0.0)

    def drehe(p, um):
        y, z = p[1] - um[1], p[2] - um[2]
        return (p[0], y * c + z * s, -y * s + z * c)

    return [Abschnitt(t.winglet, t.kennungen, t.s, [[(x, y + ziel[0], z + ziel[1]) for x, y, z in (drehe(p, a) for p in q)] for q in t.punkte],
                      t.richtungen and [[drehe(r, (0, 0, 0)) for r in q] for q in t.richtungen], t.feld, t.v_form, t.eng) for t in teile]


def fein(kurve):
    """Dieselbe Kurve mit so vielen Polen, dass eine daraus versetzte Kurve auch Knicken und Bögen genau folgt."""
    k = kurve.copy()
    if k.Degree < 3:
        k.increaseDegree(3)
    u0, u1 = k.FirstParameter, k.LastParameter
    n = math.ceil(k.length() / KNOTENABSTAND)
    vorhanden = k.getKnots()
    for i in range(1, n):
        u = u0 + (u1 - u0) * i / n
        if min(abs(u - w) for w in vorhanden) > 0.2 * (u1 - u0) / n:
            k.insertKnot(u, 1, 0.0)
    return k


def streifen(kurve, versetze):
    """Fläche von einer Kurve bis zu einer zweiten, deren Pole versetze(Pol) liefert, dazu die zweite als Kante."""
    pole = kurve.getPoles()
    rand = [versetze(p) for p in pole]
    # Quer in Millimetern parametriert wie längs; mit 0 bis 1 misslingen FreeCAD Schnitte mit breiten Streifen
    breite = max((p - q).Length for p, q in zip(rand, pole))
    f = Part.BSplineSurface()
    f.buildFromPolesMultsKnots([rand, pole], [2, 2], kurve.getMultiplicities(), [0, breite], kurve.getKnots(),
                               False, False, 1, kurve.Degree)
    return f.toShape(), f.uIso(0).toShape()


def gerade(a, b):
    """Strecke als B-Spline."""
    k = Part.BSplineCurve()
    k.buildFromPolesMultsKnots([a, b], [2, 2], [0, (b - a).Length], False, 1)
    return k


def rinnenstueck(innen, aussen, r: float):
    """Stück der Harzrinne als Volumenkörper: unten halbrund, oben mit geraden Wänden 1 mm über die Trennfläche hinaus.

    innen, aussen: die beiden Ränder der Rinne, gleich aufgebaute Kurven; die Knoten zählen vom inneren. r: Radius, also Tiefe.
    """
    w = math.sqrt(0.5)
    # Querschnitt: Lage zwischen den Rändern (0 bis 1), Höhe, Gewicht. Zwei Viertelkreise zwischen zwei geraden Wänden
    quer = [(0, 1, 1), (0, 0.5, 1), (0, 0, 1), (0, -r, w), (0.5, -r, 1), (1, -r, w), (1, 0, 1), (1, 0.5, 1), (1, 1, 1)]
    bogen = 2 * w * r       # so gehen Wand und Bogen ohne Sprung in der Ableitung ineinander über
    f = Part.BSplineSurface()
    f.buildFromPolesMultsKnots(
        [[p + (q - p) * s + Vector(0, 0, h) for p, q in zip(innen.getPoles(), aussen.getPoles())] for s, h, _ in quer],
        [3, 2, 2, 2, 3], innen.getMultiplicities(), [0, 1, 1 + bogen, 1 + 2 * bogen, 2 + 2 * bogen], innen.getKnots(),
        False, False, 2, innen.Degree, [[g] * innen.NbPoles for _, _, g in quer])
    deckel = Part.BSplineSurface()
    hoch = Vector(0, 0, 1)
    deckel.buildFromPolesMultsKnots([[p + hoch for p in k.getPoles()] for k in (innen, aussen)], [2, 2],
                                    innen.getMultiplicities(), [0, 2 * r], innen.getKnots(), False, False, 1, innen.Degree)
    stirn = [eben([f.vIso(v).toShape(), deckel.vIso(v).toShape()]) for v in (innen.FirstParameter, innen.LastParameter)]
    return fest([f.toShape(), deckel.toShape(), *stirn])


def rinnenwerkzeug(raender: list, trennlinie, spitze_y: float, start: float, abstand: float, breite: float) -> list:
    """Körper, die zusammen den Verlauf der Harzrinne ausfüllen, zum Abziehen von der Unterschale.

    raender: vorn und hinten je (Kurven entlang der Leiste von der Wurzel zur Spitze, ihre Linie x(y), Seite -1/+1).
    trennlinie: Kurve an der freien Spitze, sonst None; spitze_y: äußerstes y des Flügels dort.
    start: Strecke, um die die Rinne an der Wurzel gerade nach -y weiterläuft (Überstand).
    """
    ueber = breite / 2 + 1                                      # so weit über ein offenes Blockende hinaus
    y1, y2 = spitze_y + abstand, spitze_y + abstand + breite    # Ränder der Rinne vor der Spitze
    stueck = lambda innen, aussen: rinnenstueck(innen, aussen, breite / 2)
    werkzeuge = []
    for kurven, leiste, seite in raender:
        weiten = [Linie([(y, parallele(leiste, d, seite, y)) for y in leiste.y]) for d in (abstand, abstand + breite)]
        versatz = lambda p, w: Vector(p.x + w(p.y) - leiste(p.y), p.y, p.z)
        for k in kurven:
            k = fein(k)
            paar = []
            for w in weiten:
                paar.append(k.copy())
                for i, p in enumerate(k.getPoles(), 1):
                    paar[-1].setPole(i, versatz(p, w))
            werkzeuge.append(stueck(*paar))
        # Gerade weiter: an der Wurzel über das Blockende hinaus, an der Spitze ebenso oder bis zur Ecke, dort auf Gehrung
        p = kurven[0].value(kurven[0].FirstParameter)
        a, b = (versatz(p, w) for w in weiten)
        weg = Vector(0, -start - ueber, 0)
        werkzeuge.append(stueck(gerade(a, a + weg), gerade(b, b + weg)))
        p = kurven[-1].value(kurven[-1].LastParameter)
        a, b = (versatz(p, w) for w in weiten)
        if not trennlinie:
            weg = Vector(0, ueber, 0)
            werkzeuge.append(stueck(gerade(a, a + weg), gerade(b, b + weg)))
            continue
        a2, b2 = Vector(a.x, y1, p.z), Vector(b.x, y2, p.z)
        werkzeuge.append(stueck(gerade(a, a2), gerade(b, b2)))
        werkzeuge.append(stueck(gerade(a2, Vector(p.x, y1, p.z)), gerade(b2, Vector(p.x, y2, p.z))))
    if trennlinie:
        paar = []
        for y in (y1, y2):
            paar.append(trennlinie.copy())
            for i, p in enumerate(trennlinie.getPoles(), 1):
                paar[-1].setPole(i, Vector(p.x, y, p.z))
        werkzeuge.append(stueck(*paar))
    return werkzeuge


def seitenwand(kanten: list, enden: list, steigung: tuple, z: float) -> tuple[list, list, list]:
    """Senkrechte Wand von den Kanten am Blockrand bis zur Außenseite in der Höhe z.

    enden: je Ende (Wurzel, Spitze) der Eckpunkt und die Richtung der Stirnwand nach oben. An einer schrägen Stirnwand
    wird die Wand entweder schräg abgeschnitten oder durch ein Dreieck in Richtung steigung (x je y) verlängert.
    Liefert die Wandflächen sowie je Ende die Kanten zur Stirnwand und den Eckpunkt auf der Außenseite.
    """
    flaechen = [streifen(q.Curve.toBSpline(q.FirstParameter, q.LastParameter), lambda p: Vector(p.x, p.y, z))[0]
                for q in kanten]
    grenzen, ecken = [], []
    for (ecke, richtung), nach_aussen, x_je_y in zip(enden, (-1, 1), steigung):
        lot = Vector(ecke.x, ecke.y, z)
        y = richtung.y * (z - ecke.z)
        if abs(y) < 1e-6:
            grenzen.append(linie(ecke, lot))
            ecken.append(lot)
        elif y * nach_aussen > 0:
            spitze = lot + Vector(max(-1.0, min(1.0, x_je_y)) * y, y, 0)        # höchstens 45°, sonst ragt eine Ecke weit vor
            flaechen.append(eben(linie(ecke, lot, spitze, ecke)))
            grenzen.append(linie(ecke, spitze))
            ecken.append(spitze)
        else:
            normale = Vector(0, 1, -richtung.y).normalize() * nach_aussen       # aus dem Block heraus
            scheibe = Part.makePlane(20000, 20000, Vector(0, 0, 0))
            scheibe.translate(Vector(-10000, -10000, 0))
            scheibe.Placement = FreeCAD.Placement(ecke, FreeCAD.Rotation(Vector(0, 0, 1), normale)) * scheibe.Placement
            weg = scheibe.extrude(normale * 1000)
            flaechen = [f for q in flaechen for f in q.cut(weg).Faces]
            schnitt = [q for f in flaechen for q in f.Edges
                       if all(abs((p - ecke).dot(normale)) < 1e-5 for p in q.discretize(5))]
            grenzen.append(schnitt)
            ecken.append(next(v.Point for q in schnitt for v in q.Vertexes if abs(v.Point.z - z) < 1e-6))
    return flaechen, grenzen, ecken


def eben(kanten: list):
    return Part.Face(Part.Wire(Part.__sortEdges__(kanten)))


def linie(*punkte) -> list:
    return [Part.makeLine(a, b) for a, b in zip(punkte, punkte[1:])]


def fest(seiten: list):
    huelle = Part.makeShell(seiten)
    huelle.sewShape()
    k = Part.makeSolid(huelle)
    if k.Volume < 0:
        k.reverse()
    return k


def abziehen(form, werkzeuge: list):
    ergebnis = form.cut(werkzeuge)
    return ergebnis.Solids[0] if len(ergebnis.Solids) == 1 else ergebnis


def einsatz(f, us: list, laenge: float):
    """Klotz mit genau dem Wurzelprofil der Fläche f, von der Flügelmitte bis zum Ende des Überstands."""
    k = f.vIso(f.bounds()[2])
    nase, ende = us[SEITENPUNKTE], us[-1]
    schluss = Part.makeLine(k.value(ende), k.value(us[0]))
    return eben([k.toShape(us[0], nase), k.toShape(nase, ende), schluss]).extrude(Vector(0, -laenge, 0))


def bohrpunkte(vorn: Linie, hinten: Linie, y_anfang: float, y_ende: float, rand: float, abstand: float,
               fugen: list, sperre: float) -> list:
    """Mittelpunkte der Passbohrungen, je eine Reihe vorn und hinten: in Randmitte, höchstens abstand auseinander.

    Bohrungen, die einer Fuge näher als sperre kämen, rücken zur Seite.
    """
    y0, y1 = y_anfang + rand / 2, y_ende - rand / 2
    reihen = []
    for kante, nach_innen in ((vorn, 1), (hinten, -1)):
        n = max(2, math.ceil((y1 - y0) / 2))
        weg = [(parallele(kante, rand / 2, nach_innen, y), y) for y in (y0 + (y1 - y0) * i / n for i in range(n + 1))]
        laenge = [0.0]
        for a, b in zip(weg, weg[1:]):
            laenge.append(laenge[-1] + math.dist(a, b))
        # Gleichmäßig entlang der Kante verteilen
        anzahl = max(1, math.ceil(laenge[-1] / abstand - 1e-9))
        wo_y = Linie([(s, q[1]) for s, q in zip(laenge, weg)])
        reihen.append([(parallele(kante, rand / 2, nach_innen, y), y)
                       for y in (ausweichen(wo_y(laenge[-1] * i / anzahl), fugen, sperre, y0, y1)
                                 for i in range(anzahl + 1))])
    return reihen


def teile_schale(form, schnitte: list, stifte: list) -> list:
    """Schneidet eine Schale an den Stellen y in schnitte; stifte: (Fuge, Löcher als Zylinder quer durch die Fuge)."""
    if not schnitte:
        return [form]
    weit = 20000
    grenzen = [-weit, *schnitte, weit]
    abschnitte = []
    for i, (y0, y1) in enumerate(zip(grenzen, grenzen[1:])):
        stueck = form.common(Part.makeBox(2 * weit, y1 - y0, 2 * weit, Vector(-weit, y0, -weit)))
        loecher = [z for fuge, zylinder in stifte if fuge in (y0, y1) for z in zylinder]
        if len(stueck.Solids) == 1:
            stueck = stueck.Solids[0]
        abschnitte.append(abziehen(stueck, loecher) if loecher else stueck)
    return abschnitte


def endmitte(punkte: list):
    """Mitte der Hinterkante eines Profilschnitts; dort liegt die Trennung."""
    return (punkte[0] + punkte[-1]) * 0.5


def endmittenkurve(f, us: list):
    """Kurve entlang der Mitte der Hinterkante. Beide Ränder haben dieselben Knoten, es genügt also, die Pole zu mitteln."""
    k, unten = f.uIso(us[0]), f.uIso(us[-1])
    for i, (p, q) in enumerate(zip(k.getPoles(), unten.getPoles()), 1):
        k.setPole(i, (p + q) * 0.5)
    return k


def groesster_hinterschnitt(flaechen: list, us: list) -> tuple[float, float]:
    """So weit (mm) ragt der Flügel von oben gesehen über die Trennkante an Nase oder Hinterkante hinaus, und bei
    welchem y. Gemessen quer zur Kante; bei steiler V-Form und schräger Nase ist das mehr als im Profilschnitt."""
    schlimmster = (0.0, 0.0)
    for f in flaechen:
        _, _, v0, v1 = f.bounds()
        n = max(12, int(v1 - v0))
        for i in range(n):
            v = v0 + (v1 - v0) * (i + 0.5) / n
            punkte = [f.value(u, v) for u in us]
            ableitung = endmitte([f.getDN(us[0], v, 0, 1), f.getDN(us[-1], v, 0, 1)])
            for kante, t, vorn in ((punkte[SEITENPUNKTE], f.getDN(us[SEITENPUNKTE], v, 0, 1), True),
                                   (endmitte(punkte), ableitung, False)):
                laenge = math.hypot(t.x, t.y)
                quer = (-t.y / laenge, t.x / laenge) if vorn else (t.y / laenge, -t.x / laenge)    # vom Flügel weg
                weit = max((p.x - kante.x) * quer[0] + (p.y - kante.y) * quer[1] for p in punkte)
                schlimmster = max(schlimmster, (weit, kante.y))
    return schlimmster


def formhaelften(teile: list, us: list, freie_spitze: bool, rand: float, dicke: float, bohrung: float,
                 bohrabstand: float, ueberstand: float, rinne: list | None,
                 teilung: float) -> dict:
    nase, ende = us[SEITENPUNKTE], us[-1]
    flaechen = [flaeche(t, us) for t in teile]
    # Dichte Messpunkte: je Schnitt die Punkte rund um das Profil
    netz = []
    for f in flaechen:
        _, _, v0, v1 = f.bounds()
        n = max(12, int((v1 - v0) / 5))
        netz += [[f.value(u, v0 + (v1 - v0) * i / n) for u in us] for i in range(n + 1)]
    # Blockkanten von oben gesehen: parallel zu Nasen- und Endleiste
    nasenlinie = Linie([(p[SEITENPUNKTE].y, p[SEITENPUNKTE].x) for p in netz], rand)
    endmitten = [endmitte(p) for p in netz]
    endkante = Linie([(p.y, p.x) for p in endmitten])
    endlinie = Linie([(p[-1].y, max(p[0].x, p[-1].x)) for p in netz], rand)
    kante_vorn = Linie([(y, parallele(nasenlinie, rand, -1, y)) for y in nasenlinie.y], rand)
    kante_hinten = Linie([(y, parallele(endlinie, rand, 1, y)) for y in endlinie.y], rand)

    # Abdruck und Trennfläche; vorn und hinten sammeln die Kanten am Blockrand
    oben, unten, trennung, vorn, hinten = [], [], [], [], []
    for f in flaechen:
        _, _, v0, v1 = f.bounds()
        mitte = endmittenkurve(f, us)
        # Jede Schale bekommt ihre Seite des Profils und die halbe Hinterkante
        oben += [f.toShape(us[0], nase, v0, v1), Part.makeRuledSurface(f.uIso(us[0]).toShape(), mitte.toShape())]
        unten += [f.toShape(nase, ende, v0, v1), Part.makeRuledSurface(mitte.toShape(), f.uIso(ende).toShape())]
        for leitkurve, x, leiste, sammler in ((f.uIso(nase), kante_vorn, nasenlinie, vorn),
                                              (mitte, kante_hinten, endkante, hinten)):
            seite, kante = streifen(fein(leitkurve), lambda p: Vector(p.x + x(p.y) - leiste(p.y), p.y, p.z))
            trennung.append(seite)
            sammler.append(kante)
    trennpunkte = [p[SEITENPUNKTE] for p in netz] + endmitten

    # Enden: je Ende die Eckpunkte am Blockrand, die Richtung der Blockkanten nach oben und die Kanten der Stirnwand
    enden, trennlinie, spitze_y = [], None, 0.0
    for f, v, frei in ((flaechen[0], flaechen[0].bounds()[2], False), (flaechen[-1], flaechen[-1].bounds()[3], freie_spitze)):
        k = f.vIso(v)
        n, h = k.value(nase), endmitte([k.value(us[0]), k.value(ende)])
        profil_oben, profil_unten = k.toShape(us[0], nase), k.toShape(nase, ende)
        schluss_oben, schluss_unten = Part.makeLine(k.value(us[0]), h), Part.makeLine(h, k.value(ende))
        a, b = Vector(kante_vorn(n.y), n.y, n.z), Vector(kante_hinten(h.y), h.y, h.z)
        if v == flaechen[0].bounds()[2] and ueberstand:
            # Wurzelprofil, Hinterkante und Trennfläche gerade nach -y verlängern
            weg = Vector(0, -ueberstand, 0)
            oben += [profil_oben.extrude(weg), schluss_oben.extrude(weg)]
            unten += [profil_unten.extrude(weg), schluss_unten.extrude(weg)]
            trennung += [Part.makeLine(a, n).extrude(weg), Part.makeLine(h, b).extrude(weg)]
            vorn += linie(a, a + weg)
            hinten += linie(b, b + weg)
            profil_oben, profil_unten, schluss_oben, schluss_unten = (
                q.translated(weg) for q in (profil_oben, profil_unten, schluss_oben, schluss_unten))
            a, b, n, h = a + weg, b + weg, n + weg, h + weg
        if not frei:
            quer = (k.value(us[0]) - k.value(nase)).cross(k.value(us[SEITENPUNKTE // 2]) - k.value(nase)).cross(Vector(1, 0, 0)).normalize()
            enden.append((a, b, quer * (1 / quer.z), linie(a, n) + [profil_oben, schluss_oben] + linie(h, b),
                          linie(a, n) + [profil_unten, schluss_unten] + linie(h, b)))
            continue
        # Geschlossene Spitze: Die Trennlinie läuft mitten durch das Profil von der Nase zur Hinterkante
        mitte = [(k.value(us[SEITENPUNKTE - i]) + k.value(us[SEITENPUNKTE + i])) * 0.5 for i in range(SEITENPUNKTE + 1)]
        trennlinie = Part.BSplineCurve()
        # In Millimetern parametriert, sonst misslingen FreeCAD Schnitte mit dem Streifen davor (siehe streifen)
        je_mm = (h - n).Length / (ende - nase)
        trennlinie.interpolate(Points=mitte, Parameters=[(u - nase) * je_mm for u in us[SEITENPUNKTE:]])
        oben.append(eben([profil_oben, schluss_oben, trennlinie.toShape()]))
        unten.append(eben([profil_unten, schluss_unten, trennlinie.toShape()]))
        spitze_y = max(p.y for p in netz[-1])
        y = spitze_y + rand
        seite, kante = streifen(trennlinie, lambda p: Vector(p.x, y, p.z))
        n2, h2, a2, b2 = Vector(n.x, y, n.z), Vector(h.x, y, h.z), Vector(a.x, y, n.z), Vector(b.x, y, h.z)
        trennung += [seite, eben(linie(n, a, a2, n2, n)), eben(linie(h, b, b2, h2, h))]
        vorn += linie(a, a2)
        hinten += linie(b, b2)
        trennpunkte += mitte
        stirn = linie(a2, n2) + [kante] + linie(h2, b2)
        enden.append((a2, b2, Vector(0, 0, 1), stirn, stirn))

    # Blockdicke: vom äußersten Punkt der Trennfläche bis zur Außenseite
    tiefster, hoechster = min(p.z for p in trennpunkte), max(p.z for p in trennpunkte)
    abdruck_unten = min(p.z for q in netz for p in q[SEITENPUNKTE:])
    abdruck_oben = max(p.z for q in netz for p in q[:SEITENPUNKTE + 1])
    noetig = max(hoechster - abdruck_unten, abdruck_oben - tiefster)
    if rinne:
        noetig = max(noetig, hoechster - tiefster + rinne[1] / 2)
    if not dicke:
        dicke = 5 * math.ceil((noetig + MINDESTBODEN) / 5)
    boden = dicke - noetig
    ergebnis = {"dicke": dicke, "boden": boden, "noetig": noetig}
    if boden <= 0:
        return ergebnis

    formen, alle_ecken = {}, []
    for name, abdruck, z, nr in (("Unterschale", unten, hoechster - dicke, 4), ("Oberschale", oben, tiefster + dicke, 3)):
        (a, b, *_), (c, d, *_) = enden
        waende, aussen, stirn, ecken = [], [], [list(e[nr]) for e in enden], []
        for kanten, k, s in ((vorn, kante_vorn, 0), (hinten, kante_hinten, 1)):
            seite, seitenkanten, eckpunkte = seitenwand(kanten, [(e[s], e[2]) for e in enden], k.steigung, z)
            waende += seite
            aussen += [q for f in seite for q in f.Edges if all(abs(v.Point.z - z) < 1e-6 for v in q.Vertexes)]
            for sammler, q in zip(stirn, seitenkanten):
                sammler += q
            ecken.append(eckpunkte)
        (a1, c1), (b1, d1) = ecken
        alle_ecken.append([a, b, c, d, a1, b1, c1, d1])
        waende.append(eben(aussen + linie(a1, b1) + linie(c1, d1)))
        waende += [eben(stirn[0] + linie(b1, a1)), eben(stirn[1] + linie(d1, c1))]
        formen[name] = fest(abdruck + trennung + waende)

    if rinne:
        leisten = [(leitkurven, l, s) for leitkurven, l, s in
                   (([f.uIso(nase) for f in flaechen], nasenlinie, -1), ([endmittenkurve(f, us) for f in flaechen], endkante, 1))]
        formen["Unterschale"] = abziehen(formen["Unterschale"],
                                         rinnenwerkzeug(leisten, trennlinie, spitze_y, ueberstand, *rinne))

    # Fugen: gezählt ab dem Blockende an der Wurzel, in der Oberschale um einen halben Abschnitt versetzt
    fugen = {}
    for name, form, erste in zip(formen, formen.values(), (teilung, teilung / 2)):
        ys = [v.Point.y for v in form.Vertexes]
        fugen[name] = teilstellen(min(ys), max(ys), teilung, erste, MINDESTABSCHNITT) if teilung else []

    bohrungen = []
    if bohrung:
        # Schräge Stirnwände: Es zählt die Strecke, auf der beide Blöcke in ganzer Höhe vorhanden sind
        block_vorn, block_hinten = (Linie([(p.y, p.x) for k in kanten for p in k.discretize(100)], rand)
                                    for kanten in (vorn, hinten))
        bohrungen = bohrpunkte(block_vorn, block_hinten, max(p.y for q in alle_ecken for p in (q[0], q[1], q[4], q[5])),
                               min(p.y for q in alle_ecken for p in (q[2], q[3], q[6], q[7])), rand, bohrabstand,
                               [y for f in fugen.values() for y in f], STIFTTIEFE + bohrung + STIFTSTEG)
        unterkante, hoehe = hoechster - dicke - 1, 2 * dicke + 2
        stifte = [Part.makeCylinder(bohrung / 2, hoehe, Vector(x, y, unterkante)) for reihe in bohrungen for x, y in reihe]
        for name, form in formen.items():
            formen[name] = abziehen(form, stifte)

    ohne_stift = 0
    for name, z in (("Unterschale", hoechster - dicke), ("Oberschale", tiefster + dicke)):
        stifte = []
        for y in fugen[name] if bohrung else []:
            zylinder = []
            for block, leiste, hoehe, nach_innen in (
                    (block_vorn, nasenlinie, Linie([(p[SEITENPUNKTE].y, p[SEITENPUNKTE].z) for p in netz]), 1),
                    (block_hinten, endkante, Linie([(p.y, p.z) for p in endmitten]), -1)):
                x = parallele(block, rand / 2, nach_innen, y)
                ende_y = (y - STIFTTIEFE, y, y + STIFTTIEFE)
                # Platz bis zur Blockkante, zum Abdruck und zwischen Trennfläche (samt Rinne) und Außenseite
                seitlich = min(min(abs(x - block(w)), abs(x - leiste(w))) for w in ende_y)
                trennung_z = [hoehe(w) for w in ende_y]
                innen = min(trennung_z) if z < min(trennung_z) else max(trennung_z)
                if rinne and name == "Unterschale":
                    innen -= rinne[1] / 2
                if min(seitlich, abs(innen - z) / 2) < bohrung / 2 + STIFTSTEG:
                    ohne_stift += 1
                    continue
                zylinder.append(Part.makeCylinder(bohrung / 2, 2 * STIFTTIEFE, Vector(x, y - STIFTTIEFE, (innen + z) / 2),
                                                  Vector(0, 1, 0)))
            stifte.append((y, zylinder))
        formen[name] = teile_schale(formen[name], fugen[name], stifte)

    hinterschnitt = groesster_hinterschnitt(flaechen, us)
    umriss = [e for q in alle_ecken for e in q] + [p for k in vorn + hinten for p in k.discretize(20)]
    masse = kleinste_platte([(p.x, p.y) for p in umriss])
    return ergebnis | {"formen": formen, "hinterschnitt": hinterschnitt, "masse": masse, "bohrungen": bohrungen,
                       "schraegen": [math.degrees(math.atan(e[2].y)) for e in enden],
                       "ohne_stift": ohne_stift}


auftrag = lies_auftrag()
dok = FreeCAD.newDocument("Formhaelften")
bericht, zu_duenn = [], []
for nr, us, alle in lies_flaechen(lies_profilstellen(auftrag["flz"]), auftrag["hinterkante"], auftrag["verlauf"]):
    bloecke = [list(g) for _, g in groupby(alle, key=lambda t: t.feld)]
    flach = [flach_gelegt(teile, teile is bloecke[0]) for teile in bloecke]
    zahl = sum(not teile[0].winglet for teile in bloecke)
    y_aussen = 0.0
    for i, teile in enumerate(flach):
        art = "Winglet" if teile[0].winglet else "Fluegel"
        name = f"{art.replace('ue', 'ü')} F{nr}"
        kennung = f"{art}_F{nr}"
        if zahl > 1 and not teile[0].winglet:
            name, kennung = f"{name} Feld {teile[0].feld + 1}", f"{kennung}_Feld{teile[0].feld + 1}"
        e = formhaelften(teile, us, i == len(flach) - 1, auftrag["rand"],
                         auftrag["blockdicke"], auftrag["passbohrung"], auftrag["bohrabstand"],
                         auftrag["wurzelueberstand"] if i == 0 else 0.0, auftrag["harzrinne"],
                         auftrag["formteilung"])
        formen = e.pop("formen", None)
        if formen is None:
            zu_duenn.append({"name": name, "noetig": e["noetig"]})
            continue
        ys = [p.y for abschnitte in formen.values() for form in abschnitte for p in (q.Point for q in form.Vertexes)]
        if i:
            weg = Vector(0, y_aussen + BLOCKABSTAND - min(ys), 0)
            matrix = FreeCAD.Matrix()
            matrix.move(weg)
            formen = {haelfte: [form.transformed(matrix, copy=True) for form in abschnitte]
                      for haelfte, abschnitte in formen.items()}
            ys = [y + weg.y for y in ys]
            e["bohrungen"] = [[(x, y + weg.y) for x, y in reihe] for reihe in e["bohrungen"]]
            e["versatz"] = weg.y
        y_aussen = max(y_aussen, *ys)
        haelften = []
        for haelfte, abschnitte in formen.items():
            for k, form in enumerate(abschnitte, 1):
                kurz, lang = (f"_{k}", f" Teil {k}") if len(abschnitte) > 1 else ("", "")
                y = [q.Point.y for q in form.Vertexes]
                haelften.append(koerper_anlegen(dok, form, f"{haelfte}_{kennung}{kurz}", f"{haelfte} {name}{lang}")
                                | {"laenge": max(y) - min(y) if lang else 0.0})
        if auftrag["einsatz"] and i == 0:
            form = einsatz(flaeche(teile[0], us), us, auftrag["wurzelueberstand"])
            haelften.append(koerper_anlegen(dok, form, f"Einsatz_{kennung}", f"Einsatz {name}"))
        bericht.append(e | {"name": name, "winglet": teile[0].winglet, "v_form": teile[0].v_form, "haelften": haelften})
if bericht and not zu_duenn:
    dok.saveAs(auftrag["ziel"])
    schreibe_sichtbarkeit(auftrag["ziel"], dok.Objects)
schreibe_ergebnis({"formen": bericht, "zu_duenn": zu_duenn})
