"""Arbeitsskript, läuft in FreeCAD (nicht direkt aufrufen, siehe formhaelften_freecad.py).

Baut je Flügel und Winglet zwei Negativ-Formhälften. Sie entstehen nicht durch Abziehen des Urmodells aus einem Block,
sondern werden aus den Flächen des Urmodells zusammengesetzt; der Abdruck ist also genau dieselbe Fläche.

Trennung: vorn an der Nasenkante, hinten an der unteren Ecke der Hinterkante. Von dort läuft die Trennfläche waagerecht
zum Blockrand und folgt dabei Verwindung und V-Form. Entformt wird in z-Richtung; Winglets werden dafür flach gelegt.

Enden: Die freie Spitze ist geschlossen, davor liegt der Rand. An der Wurzel und am Übergang Flügel/Winglet endet der
Block genau am Schnitt, die Form ist dort offen.

Mit Wurzelüberstand läuft das Wurzelprofil gerade über die Flügelmitte hinaus (nach -y), dort wird das Laminat später
besäumt. Dazu gibt es einen Einsatz, der den Überstand ausfüllt, rundum um die Laminatdicke kleiner.

Vorder- und Hinterkante des Blocks folgen Nasen- und Endleiste im Abstand des Rands, damit gepfeilte Flügel keinen
unnötig großen Block brauchen. Die Winglet-Form liegt neben der Flügelform, außerhalb der Spitze.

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
from flz2cad.formrand import Linie, kleinste_platte, parallele
from flz2cad.kern import kernprofil
from flz2cad.verlauf import Abschnitt

EINSATZKANTE = 0.1      # mm; hier endet der Einsatz hinten, wie der Kern in der Voreinstellung
ABSTAND_WINGLET = 50.0  # mm zwischen den Blöcken von Flügel und Winglet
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


def bohrpunkte(vorn: Linie, hinten: Linie, y_anfang: float, y_ende: float, rand: float, abstand: float) -> list:
    """Mittelpunkte der Passbohrungen, je eine Reihe vorn und hinten: in Randmitte, höchstens abstand auseinander."""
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
                       for y in (wo_y(laenge[-1] * i / anzahl) for i in range(anzahl + 1))])
    return reihen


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
    # Blockkanten von oben gesehen: parallel zu Nasen- und Endleiste
    nasenlinie = Linie([(p[SEITENPUNKTE].y, p[SEITENPUNKTE].x) for p in netz], rand)
    endlinie = Linie([(p[-1].y, max(p[0].x, p[-1].x)) for p in netz], rand)
    kante_vorn = Linie([(y, parallele(nasenlinie, rand, -1, y)) for y in nasenlinie.y], rand)
    kante_hinten = Linie([(y, parallele(endlinie, rand, 1, y)) for y in endlinie.y], rand)

    # Abdruck und Trennfläche; vorn und hinten sammeln die Kanten am Blockrand
    oben, unten, trennung, vorn, hinten = [], [], [], [], []
    for f in flaechen:
        _, _, v0, v1 = f.bounds()
        oben += [f.toShape(us[0], nase, v0, v1),
                 Part.makeRuledSurface(f.uIso(us[0]).toShape(), f.uIso(ende).toShape())]     # Hinterkante
        unten.append(f.toShape(nase, ende, v0, v1))
        for u, x, sammler in ((nase, kante_vorn, vorn), (ende, kante_hinten, hinten)):
            seite, kante = streifen(f.uIso(u), lambda p: Vector(x(p.y), p.y, p.z))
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
        a, b = Vector(kante_vorn(n.y), n.y, n.z), Vector(kante_hinten(h.y), h.y, h.z)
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

    bohrungen = []
    if bohrung:
        # Schräge Stirnwände: Es zählt die Strecke, auf der beide Blöcke in ganzer Höhe vorhanden sind
        block_vorn, block_hinten = (Linie([(p.y, p.x) for k in kanten for p in k.discretize(100)], rand)
                                    for kanten in (vorn, hinten))
        bohrungen = bohrpunkte(block_vorn, block_hinten, max(p.y for q in alle_ecken for p in (q[0], q[1], q[4], q[5])),
                               min(p.y for q in alle_ecken for p in (q[2], q[3], q[6], q[7])), rand, bohrabstand)
        unterkante, hoehe = hoechster - dicke - 1, 2 * dicke + 2
        stifte = [Part.makeCylinder(bohrung / 2, hoehe, Vector(x, y, unterkante)) for reihe in bohrungen for x, y in reihe]
        for name, form in formen.items():
            gebohrt = form.cut(stifte)
            formen[name] = gebohrt.Solids[0] if len(gebohrt.Solids) == 1 else gebohrt

    hinterschnitt = groesster_hinterschnitt(flaechen, us)
    umriss = [e for q in alle_ecken for e in q] + [p for k in vorn + hinten for p in k.discretize(20)]
    masse = kleinste_platte([(p.x, p.y) for p in umriss])
    return ergebnis | {"formen": formen, "hinterschnitt": hinterschnitt, "masse": masse, "bohrungen": bohrungen}


auftrag = lies_auftrag()
dok = FreeCAD.newDocument("Formhaelften")
bericht, zu_duenn, ohne_einsatz = [], [], []
for nr, us, alle in lies_flaechen(lies_profilstellen(auftrag["flz"]), auftrag["hinterkante"], auftrag["verlauf"]):
    bloecke = zu_koerpern(alle)
    y_aussen = 0.0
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
        ys = [p.y for form in formen.values() for p in (q.Point for q in form.Vertexes)]
        if teile[0].winglet:
            weg = Vector(0, y_aussen + ABSTAND_WINGLET - min(ys), 0)
            matrix = FreeCAD.Matrix()
            matrix.move(weg)
            formen = {haelfte: form.transformed(matrix, copy=True) for haelfte, form in formen.items()}
            e["bohrungen"] = [[(x, y + weg.y) for x, y in reihe] for reihe in e["bohrungen"]]
            e["versatz"] = weg.y
        y_aussen = max(y_aussen, *(q.Point.y for form in formen.values() for q in form.Vertexes))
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
