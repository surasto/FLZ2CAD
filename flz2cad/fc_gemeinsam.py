"""Gemeinsames der Arbeitsskripte, die in FreeCAD laufen."""
import json
import os
import zipfile
from xml.sax.saxutils import quoteattr

ANZEIGE_ABWEICHUNG = 0.05   # mm; so weit dürfen die gezeichneten Dreiecke von der Fläche abweichen
ANZEIGE_WINKEL = 10.0       # Grad; größter Knick zwischen zwei gezeichneten Strecken


def lies_auftrag() -> dict:
    with open(os.environ["FLZ2CAD_AUFTRAG"], encoding="utf-8") as f:
        return json.load(f)


def schreibe_ergebnis(ergebnis: dict) -> None:
    with open(os.environ["FLZ2CAD_ERGEBNIS"], "w", encoding="utf-8") as f:
        json.dump(ergebnis, f)


def schreibe_sichtbarkeit(datei: str, objekte: list) -> None:
    """Ergänzt GuiDocument.xml. Ohne Oberfläche speichert FreeCAD diese Datei nicht und blendet beim Öffnen dann alle
    Objekte aus. Eine .FCStd ist eine Zip-Datei; hier genügt je Objekt die Angabe, ob es sichtbar ist.

    Körper bekommen dazu eine feine Darstellung. FreeCADs Vorgabe wird mit der Größe des Körpers gröber; ein Profil erschiene
    damit als Vieleck mit wenigen Ecken, obwohl die Fläche glatt ist.
    """
    zeilen = ['<?xml version="1.0" encoding="utf-8"?>', '<Document SchemaVersion="1">',
              f'<ViewProviderData Count="{len(objekte)}">']
    for o in objekte:
        werte = [("Visibility", "App::PropertyBool", f'<Bool value="{"true" if o.Visibility else "false"}"/>')]
        form = getattr(o, "Shape", None)
        if form is not None and not form.isNull() and form.Faces:
            k = form.BoundBox
            # FreeCAD rechnet: Abweichung in mm = (Länge + Breite + Höhe) / 300 × Deviation; kleinster Wert 0,01
            fein = max(0.01, ANZEIGE_ABWEICHUNG * 300 / (k.XLength + k.YLength + k.ZLength))
            werte += [("Deviation", "App::PropertyFloatConstraint", f'<Float value="{min(fein, 0.5):.4f}"/>'),
                      ("AngularDeflection", "App::PropertyAngle", f'<Float value="{ANZEIGE_WINKEL}"/>')]
        zeilen.append(f'<ViewProvider name={quoteattr(o.Name)} expanded="0"><Properties Count="{len(werte)}" TransientCount="0">'
                      + "".join(f'<Property name="{name}" type="{typ}">{wert}</Property>' for name, typ, wert in werte)
                      + "</Properties></ViewProvider>")
    zeilen += ["</ViewProviderData>", "</Document>"]
    with zipfile.ZipFile(datei, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr("GuiDocument.xml", "\n".join(zeilen))
