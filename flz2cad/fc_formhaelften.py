"""Arbeitsskript, läuft in FreeCAD (nicht direkt aufrufen, siehe formhaelften_freecad.py).

Baut je Flügel und Winglet zwei Negativ-Formhälften. Sie entstehen nicht durch Abziehen des Urmodells aus einem Block,
sondern werden aus den Flächen des Urmodells zusammengesetzt; der Abdruck ist also genau dieselbe Fläche.

Trennung: vorn an der Nasenkante, hinten an der unteren Ecke der Hinterkante. Von dort läuft die Trennfläche waagerecht
zum Blockrand und folgt dabei Verwindung und V-Form. Entformt wird in z-Richtung; Winglets werden dafür flach gelegt.

Enden: Die freie Spitze ist geschlossen, davor liegt der Rand. An der Wurzel und am Übergang Flügel/Winglet endet der
Block genau am Schnitt, die Form ist dort offen.

Mit Wurzelüberstand läuft das Wurzelprofil gerade über die Flügelmitte hinaus (nach -y), dort wird das Laminat später
besäumt. Dazu gibt es einen Einsatz, der den Überstand ausfüllt, rundum um die Laminatdicke kleiner.

Passbohrungen gehen senkrecht durch beide Schalen, in der Mitte des vorderen und hinteren Rands.
"""
import math
import os
import sys

import FreeCAD
import Part
from FreeCAD import Vector

sys.path.insert(0, os.environ["FLZ2CAD_ORDNER"])
from flz2cad.fc_flaechen import SEITENPUNKTE, flaeche, koerper_anlegen, lies_flaechen, zu_koerpern
from flz2cad.fc_gemeinsam import lies_auftrag, schreibe_ergebnis, schreibe_sichtbarkeit
from flz2cad.flz import lies_profilstellen
from flz2cad.kern import kernprofil
from flz2cad.verlauf import Abschnitt

EINSATZKANTE = 0.1      # mm; hier endet der Einsatz hinten, wie der Kern in der Voreinstellung
MINDESTBODEN = 10.0     # mm Material über und unter dem Abdruck, wenn die Blockdicke nicht vorgegeben ist


def flach_gelegt(teile: list) -> list:
    """Dreht ein Winglet um die x-Achse, bis seine mittlere V-Form waagerecht liegt."""
    a, b = teile[0].punkte[0][SEITENPUNKTE], teile[-1].punkte[-1][SEITENPUNKTE]
    winkel = math.atan2(b[2] - a[2], b[1] - a[1])
    c, s = math.cos(winkel), math.sin(winkel)

    def drehe(p, um):
        y, z = p[1] - um[1], p[2] - um[2]
        return (p[0], y * c + z * s, -y * s + z * c)

    return [Abschnitt(t.winglet, t.kennungen, t.s, [[drehe(p, a) for p in q] for q in t.punkte],
                      t.richtungen and [[drehe(r, (0, 0, 0)) for r in q] for q in t.richtungen], t.eng) for t in teile]


def streifen(kurve, achse: str, wert: float):
    """Fläche von einer Kurve waagerecht bis zum Blockrand (achse = wert), dazu ihre Randkante."""
    pole = kurve.getPoles()
    rand = [Vector(p) for p in pole]
    for p in rand:
        setattr(p, achse, wert)
    # Quer in Millimetern parametriert wie längs; mit 0 bis 1 misslingen FreeCAD Schnitte mit breiten Streifen
    breite = max((p - q).Length for p, q in zip(rand, pole))
    f = Part.BSplineSurface()
    f.buildFromPolesMultsKnots([rand, pole], [2, 2], kurve.getMultiplicities(), [0, breite], kurve.getKnots(),
                               False, False, 1, kurve.Degree)
    return f.toShape(), f.uIso(0).toShape()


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


def einsatz(punkte: list, us: list, laminat: float, laenge: float):
    """Klotz mit dem um die Laminatdicke verkleinerten Wurzelprofil, von der Flügelmitte bis zum Ende des Überstands.

    punkte: dichte Punkte rund um das Wurzelprofil. None = das Profil ist zu dünn.
    """
    null = min(punkte, key=lambda p: p.x)
    ex = ((punkte[0] + punkte[-1]) * 0.5 - null).normalize()
    ey = ex.cross(Vector(0, 1, 0)).normalize()
    if ey.z < 0:
        ey = -ey
    eben2 = [((p - null).dot(ex), (p - null).dot(ey)) for p in punkte]
    normalen = []
    for i in range(len(eben2)):
        (x1, y1), (x2, y2) = eben2[max(i - 1, 0)], eben2[min(i + 1, len(eben2) - 1)]
        d = math.hypot(x2 - x1, y2 - y1)
        normalen.append(((y2 - y1) / d, -(x2 - x1) / d))        # nach außen: rechts vom Umlaufsinn
    profil = kernprofil(eben2, normalen, [laminat] * len(eben2), laminat, EINSATZKANTE, SEITENPUNKTE)
    if profil is None:
        return None
    kanten = []
    for bereich in (slice(0, SEITENPUNKTE + 1), slice(SEITENPUNKTE, None)):
        k = Part.BSplineCurve()
        k.interpolate(Points=[null + ex * x + ey * y for x, y in profil[bereich]], Parameters=us[bereich])
        kanten.append(k.toShape())
    schluss = Part.makeLine(null + ex * profil[-1][0] + ey * profil[-1][1], null + ex * profil[0][0] + ey * profil[0][1])
    return Part.Face(Part.Wire([*kanten, schluss])).extrude(Vector(0, -laenge, 0))


def bohrpunkte(x_vorn: float, x_hinten: float, y_anfang: float, y_ende: float, rand: float, abstand: float) -> list:
    """Mittelpunkte (x, y) der Passbohrungen: in Randmitte, gleichmäßig verteilt, höchstens abstand auseinander."""
    y0, y1 = y_anfang + rand / 2, y_ende - rand / 2
    anzahl = max(1, math.ceil((y1 - y0) / abstand - 1e-9))
    return [(x, y0 + (y1 - y0) * i / anzahl) for x in (x_vorn + rand / 2, x_hinten - rand / 2) for i in range(anzahl + 1)]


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
            for j, vorn in ((SEITENPUNKTE, True), (-1, False)):
                kante, t = punkte[j], f.getDN(us[j], v, 0, 1)
                laenge = math.hypot(t.x, t.y)
                quer = (-t.y / laenge, t.x / laenge) if vorn else (t.y / laenge, -t.x / laenge)    # vom Flügel weg
                weit = max((p.x - kante.x) * quer[0] + (p.y - kante.y) * quer[1] for p in punkte)
                schlimmster = max(schlimmster, (weit, kante.y))
    return schlimmster


def formhaelften(teile: list, us: list, freie_spitze: bool, rand: float, dicke: float, bohrung: float,
                 bohrabstand: float, ueberstand: float) -> dict:
    nase, ende = us[SEITENPUNKTE], us[-1]
    flaechen = [flaeche(t, us) for t in teile]
    # Dichte Messpunkte: je Schnitt die Punkte rund um das Profil
    netz = []
    for f in flaechen:
        _, _, v0, v1 = f.bounds()
        n = max(12, int((v1 - v0) / 5))
        netz += [[f.value(u, v0 + (v1 - v0) * i / n) for u in us] for i in range(n + 1)]
    x_vorn = min(p[SEITENPUNKTE].x for p in netz) - rand
    x_hinten = max(max(p[0].x, p[-1].x) for p in netz) + rand

    # Abdruck und Trennfläche; vorn und hinten sammeln die Kanten am Blockrand
    oben, unten, trennung, vorn, hinten = [], [], [], [], []
    for f in flaechen:
        _, _, v0, v1 = f.bounds()
        oben += [f.toShape(us[0], nase, v0, v1),
                 Part.makeRuledSurface(f.uIso(us[0]).toShape(), f.uIso(ende).toShape())]     # Hinterkante
        unten.append(f.toShape(nase, ende, v0, v1))
        for u, x, sammler in ((nase, x_vorn, vorn), (ende, x_hinten, hinten)):
            seite, kante = streifen(f.uIso(u), "x", x)
            trennung.append(seite)
            sammler.append(kante)
    trennpunkte = [p[SEITENPUNKTE] for p in netz] + [p[-1] for p in netz]

    # Enden: je Ende die Eckpunkte am Blockrand, die Richtung der Blockkanten nach oben und die Kanten der Stirnwand
    enden = []
    for f, v, frei in ((flaechen[0], flaechen[0].bounds()[2], False), (flaechen[-1], flaechen[-1].bounds()[3], freie_spitze)):
        k = f.vIso(v)
        n, h = k.value(nase), k.value(ende)
        profil_oben, profil_unten = k.toShape(us[0], nase), k.toShape(nase, ende)
        schluss = Part.makeLine(k.value(us[0]), h)
        a, b = Vector(x_vorn, n.y, n.z), Vector(x_hinten, h.y, h.z)
        if v == flaechen[0].bounds()[2] and ueberstand:
            # Wurzelprofil, Hinterkante und Trennfläche gerade nach -y verlängern
            weg = Vector(0, -ueberstand, 0)
            oben += [profil_oben.extrude(weg), schluss.extrude(weg)]
            unten.append(profil_unten.extrude(weg))
            trennung += [Part.makeLine(a, n).extrude(weg), Part.makeLine(h, b).extrude(weg)]
            vorn += linie(a, a + weg)
            hinten += linie(b, b + weg)
            profil_oben, profil_unten, schluss = (q.translated(weg) for q in (profil_oben, profil_unten, schluss))
            a, b, n, h = a + weg, b + weg, n + weg, h + weg
        if not frei:
            quer = (k.value(us[0]) - k.value(nase)).cross(k.value(us[SEITENPUNKTE // 2]) - k.value(nase)).cross(Vector(1, 0, 0)).normalize()
            enden.append((a, b, quer * (1 / quer.z), linie(a, n) + [profil_oben, schluss] + linie(h, b),
                          linie(a, n) + [profil_unten] + linie(h, b)))
            continue
        # Geschlossene Spitze: Die Trennlinie läuft innerhalb des Profils von der Nase zur unteren Ecke der Hinterkante
        mitte = []
        for i in range(SEITENPUNKTE + 1):
            po, pu = k.value(us[SEITENPUNKTE - i]), k.value(us[SEITENPUNKTE + i])
            mitte.append(pu + (po - pu) * (0.5 * (1 - (i / SEITENPUNKTE) ** 8)))
        trennlinie = Part.BSplineCurve()
        trennlinie.interpolate(Points=mitte, Parameters=[u - nase for u in us[SEITENPUNKTE:]])
        oben.append(eben([profil_oben, schluss, trennlinie.toShape()]))
        unten.append(eben([profil_unten, trennlinie.toShape()]))
        y = max(p.y for p in netz[-1]) + rand
        seite, kante = streifen(trennlinie, "y", y)
        n2, h2, a2, b2 = Vector(n.x, y, n.z), Vector(h.x, y, h.z), Vector(x_vorn, y, n.z), Vector(x_hinten, y, h.z)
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
    if not dicke:
        dicke = 5 * math.ceil((noetig + MINDESTBODEN) / 5)
    boden = dicke - noetig
    ergebnis = {"dicke": dicke, "boden": boden, "noetig": noetig}
    if boden <= 0:
        return ergebnis

    formen, alle_ecken = {}, []
    for name, abdruck, z, nr in (("Unterschale", unten, hoechster - dicke, 4), ("Oberschale", oben, tiefster + dicke, 3)):
        (a, b, *_), (c, d, *_) = enden
        ecken = [p + e[2] * (z - p.z) for e in enden for p in e[:2]]            # a, b, c, d auf der Außenseite
        a1, b1, c1, d1 = ecken
        alle_ecken.append([a, b, c, d, *ecken])
        waende = [eben(vorn + linie(a, a1, c1, c)), eben(hinten + linie(b, b1, d1, d)), eben(linie(a1, b1, d1, c1, a1)),
                  eben(enden[0][nr] + linie(b, b1, a1, a)), eben(enden[1][nr] + linie(d, d1, c1, c))]
        formen[name] = fest(abdruck + trennung + waende)

    bohrungen = []
    if bohrung:
        # Schräge Stirnwände: Es zählt die Strecke, auf der beide Blöcke in ganzer Höhe vorhanden sind
        bohrungen = bohrpunkte(x_vorn, x_hinten, max(p.y for q in alle_ecken for p in (q[0], q[1], q[4], q[5])),
                               min(p.y for q in alle_ecken for p in (q[2], q[3], q[6], q[7])), rand, bohrabstand)
        unterkante, hoehe = hoechster - dicke - 1, 2 * dicke + 2
        stifte = [Part.makeCylinder(bohrung / 2, hoehe, Vector(x, y, unterkante)) for x, y in bohrungen]
        for name, form in formen.items():
            gebohrt = form.cut(stifte)
            formen[name] = gebohrt.Solids[0] if len(gebohrt.Solids) == 1 else gebohrt

    hinterschnitt = groesster_hinterschnitt(flaechen, us)
    masse = (x_hinten - x_vorn, max(e.y for e in ecken) - min(e.y for e in ecken))
    return ergebnis | {"formen": formen, "hinterschnitt": hinterschnitt, "masse": masse, "bohrungen": bohrungen}


auftrag = lies_auftrag()
dok = FreeCAD.newDocument("Formhaelften")
bericht, zu_duenn, ohne_einsatz = [], [], []
for nr, us, alle in lies_flaechen(lies_profilstellen(auftrag["flz"]), auftrag["hinterkante"], auftrag["verlauf"]):
    bloecke = zu_koerpern(alle)
    for teile in bloecke:
        art = "Winglet" if teile[0].winglet else "Fluegel"
        name = f"{art.replace('ue', 'ü')} F{nr}"
        e = formhaelften(flach_gelegt(teile) if teile[0].winglet else teile, us, teile is bloecke[-1], auftrag["rand"],
                         auftrag["blockdicke"], auftrag["passbohrung"], auftrag["bohrabstand"],
                         0.0 if teile[0].winglet else auftrag["wurzelueberstand"])
        formen = e.pop("formen", None)
        if formen is None:
            zu_duenn.append({"name": name, "noetig": e["noetig"]})
            continue
        haelften = [koerper_anlegen(dok, form, f"{haelfte}_{art}_F{nr}", f"{haelfte} {name}")
                    for haelfte, form in formen.items()]
        if auftrag["einsatz"] and not teile[0].winglet:
            f = flaeche(teile[0], us)
            dicht = [u + (w - u) * i / 4 for u, w in zip(us, us[1:]) for i in range(4)] + [us[-1]]
            form = einsatz([f.value(u, f.bounds()[2]) for u in dicht], us, auftrag["einsatz"], auftrag["wurzelueberstand"])
            if form is None:
                ohne_einsatz.append(name)
            else:
                haelften.append(koerper_anlegen(dok, form, f"Einsatz_{art}_F{nr}", f"Einsatz {name}"))
        bericht.append(e | {"name": name, "haelften": haelften})
if bericht and not zu_duenn and not ohne_einsatz:
    dok.saveAs(auftrag["ziel"])
    schreibe_sichtbarkeit(auftrag["ziel"], dok.Objects)
schreibe_ergebnis({"formen": bericht, "zu_duenn": zu_duenn, "ohne_einsatz": ohne_einsatz})
