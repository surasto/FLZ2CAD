"""Arbeitsskript, läuft in FreeCAD (nicht direkt aufrufen, siehe rippen_freecad.py).

Jede Rippe ist ein eigener Part-Design-Körper aus einer Skizze (Profil) und einer Aufpolsterung (Rippendicke). Der
Körper selbst steht an der richtigen Stelle im Flügel; sein Ursprung ist die Profilnase, seine XY-Ebene die Rippe.
Eigene Skizzen für Bohrungen oder Holme legt man deshalb einfach auf die XY-Ebene des Körpers. Die Dicke steht in der
Tabelle „Parameter“ und lässt sich dort nachträglich für alle Rippen ändern.
"""
import os
import sys

import FreeCAD
import Part
import Sketcher
from FreeCAD import Vector

sys.path.insert(0, os.environ["FLZ2CAD_ORDNER"])
from flz2cad.fc_gemeinsam import lies_auftrag, schreibe_ergebnis, schreibe_sichtbarkeit

auftrag = lies_auftrag()

dok = FreeCAD.newDocument("Rippen")
tabelle = dok.addObject("Spreadsheet::Sheet", "Parameter")
tabelle.set("A1", "Rippendicke")
tabelle.set("B1", f"={auftrag['dicke']} mm")
tabelle.setAlias("B1", "rippendicke")
dok.recompute()

gruppen, koerper = {}, []
for r in auftrag["rippen"]:
    e = r["ebene"]
    # Dritter Vektor null: FreeCAD ergänzt ihn als x × y; er zeigt nach innen zur Wurzel
    lage = FreeCAD.Placement(Vector(*e["ursprung"]), FreeCAD.Rotation(Vector(*e["x"]), Vector(*e["y"]), Vector(), "XYZ"))
    body = dok.addObject("PartDesign::Body", "Rippe_" + r["kennung"])
    body.Label = r["name"]
    body.Placement = lage

    skizze = body.newObject("Sketcher::SketchObject", "Profil_" + r["kennung"])
    xy_ebene = next(o for o in body.Origin.OriginFeatures if o.Role == "XY_Plane")
    skizze.AttachmentSupport = [(xy_ebene, "")]
    skizze.MapMode = "FlatFace"
    punkte = [Vector(x, y, 0) for x, y in r["punkte"]]
    kurve = Part.BSplineCurve()
    kurve.interpolate(punkte)                       # ein Spline über die Nase hinweg, damit sie rund bleibt
    skizze.addGeometry(kurve)
    if punkte[0].distanceToPoint(punkte[-1]) > 1e-4:
        skizze.addGeometry(Part.LineSegment(punkte[-1], punkte[0]))     # offene Hinterkante schließen
    for nr in range(skizze.GeometryCount):
        skizze.addConstraint(Sketcher.Constraint("Block", nr))          # gegen versehentliches Verziehen
    skizze.Visibility = False

    polster = body.newObject("PartDesign::Pad", "Dicke_" + r["kennung"])
    polster.Profile = skizze
    polster.setExpression("Length", "Parameter.rippendicke")
    polster.SideType = "Symmetric" if r["lage"] == "mitte" else "One side"
    polster.Reversed = r["lage"] == "aussen"        # die Skizzennormale zeigt nach innen
    body.Tip = polster
    body.Origin.Visibility = False

    if r["flaeche"] not in gruppen:
        gruppen[r["flaeche"]] = dok.addObject("App::DocumentObjectGroup", "Rippen_" + r["flaeche"])
    gruppen[r["flaeche"]].addObject(body)
    koerper.append(body)

dok.recompute()
fehlerhaft = [r.Label for r in koerper if r.Shape.isNull() or not r.Shape.isValid() or len(r.Shape.Solids) != 1]
dok.saveAs(auftrag["ziel"])
schreibe_sichtbarkeit(auftrag["ziel"], dok.Objects)
schreibe_ergebnis({"rippen": len(koerper), "fehlerhaft": fehlerhaft})
