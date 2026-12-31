"""Gemeinsames der Arbeitsskripte, die in FreeCAD laufen."""
import json
import os
import zipfile
from xml.sax.saxutils import quoteattr


def lies_auftrag() -> dict:
    with open(os.environ["FLZ2CAD_AUFTRAG"], encoding="utf-8") as f:
        return json.load(f)


def schreibe_ergebnis(ergebnis: dict) -> None:
    with open(os.environ["FLZ2CAD_ERGEBNIS"], "w", encoding="utf-8") as f:
        json.dump(ergebnis, f)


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
