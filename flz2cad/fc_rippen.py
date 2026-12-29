"""Arbeitsskript, läuft in FreeCAD (nicht direkt aufrufen, siehe rippen_freecad.py).

Baut je Rippe zwei Objekte: das Profil als ebene Fläche und eine Extrusion daraus. Die Dicke steht in der Tabelle
„Parameter“ und lässt sich dort in FreeCAD nachträglich für alle Rippen ändern.
"""
import json
import os
import zipfile
from xml.sax.saxutils import quoteattr

import FreeCAD
import Part
from FreeCAD import Vector


def schreibe_sichtbarkeit(datei: str, objekte: list) -> None:
    """Ergänzt GuiDocument.xml. Ohne Oberfläche speichert FreeCAD diese Datei nicht und blendet beim Öffnen dann alle
    Objekte aus. Eine .FCStd ist eine Zip-Datei; hier genügt je Objekt die Angabe, ob es sichtbar ist."""
    zeilen = ['<?xml version="1.0" encoding="utf-8"?>', '<Document SchemaVersion="1">',
              f'<ViewProviderData Count="{len(objekte)}">']
    for o in objekte:
        zeilen.append(f'<ViewProvider name={quoteattr(o.Name)} expanded="0"><Properties Count="1" TransientCount="0">'
                      '<Property name="Visibility" type="App::PropertyBool">'
                      f'<Bool value="{"true" if o.Visibility else "false"}"/></Property></Properties></ViewProvider>')
    zeilen += ["</ViewProviderData>", "</Document>"]
    with zipfile.ZipFile(datei, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr("GuiDocument.xml", "\n".join(zeilen))


with open(os.environ["FLZ2CAD_AUFTRAG"], encoding="utf-8") as f:
    auftrag = json.load(f)

dok = FreeCAD.newDocument("Rippen")
tabelle = dok.addObject("Spreadsheet::Sheet", "Parameter")
tabelle.set("A1", "Rippendicke")
tabelle.set("B1", f"={auftrag['dicke']} mm")
tabelle.setAlias("B1", "rippendicke")
dok.recompute()

gruppen, rippen = {}, []
for r in auftrag["rippen"]:
    punkte = [Vector(*p) for p in r["punkte"]]
    kurve = Part.BSplineCurve()
    kurve.interpolate(punkte)                       # ein Spline über die Nase hinweg, damit sie rund bleibt
    kanten = [kurve.toShape()]
    if punkte[0].distanceToPoint(punkte[-1]) > 1e-4:
        kanten.append(Part.makeLine(punkte[-1], punkte[0]))     # offene Hinterkante schließen

    profil = dok.addObject("Part::Feature", "Profil_" + r["kennung"])
    profil.Shape = Part.Face(Part.Wire(kanten))
    profil.Visibility = False

    rippe = dok.addObject("Part::Extrusion", "Rippe_" + r["kennung"])
    rippe.Label = r["name"]
    rippe.Base = profil
    rippe.DirMode = "Custom"
    rippe.Dir = Vector(*r["richtung"])
    rippe.Solid = True
    rippe.Symmetric = r["lage"] == "mitte"
    rippe.Reversed = r["lage"] == "innen"
    rippe.setExpression("LengthFwd", "Parameter.rippendicke")

    if r["flaeche"] not in gruppen:
        gruppen[r["flaeche"]] = dok.addObject("App::DocumentObjectGroup", "Rippen_" + r["flaeche"])
    gruppen[r["flaeche"]].addObjects([profil, rippe])
    rippen.append(rippe)

dok.recompute()
fehlerhaft = [r.Label for r in rippen if r.Shape.isNull() or not r.Shape.isValid() or len(r.Shape.Solids) != 1]
dok.saveAs(auftrag["ziel"])
schreibe_sichtbarkeit(auftrag["ziel"], dok.Objects)

with open(os.environ["FLZ2CAD_ERGEBNIS"], "w", encoding="utf-8") as f:
    json.dump({"rippen": len(rippen), "fehlerhaft": fehlerhaft}, f)
