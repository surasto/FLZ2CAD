"""Gemeinsames Gerüst der SVG-Dateien: maßstäblich, eine Einheit im Pfad ist genau ein Millimeter."""
from xml.sax.saxutils import escape


def mm(meter: float) -> str:
    """Meter → mm mit einer Nachkommastelle, ohne „-0.0“."""
    return f"{round(meter * 1000, 1) + 0.0:.1f}"


def linienzug(punkte: list[tuple[float, float]], geschlossen: bool) -> str:
    """Pfadangabe (Attribut d) durch die Punkte; „+ 0.0“ macht aus -0.0 eine 0.0."""
    return "M " + " L ".join(f"{round(x, 4) + 0.0:.4f},{round(y, 4) + 0.0:.4f}" for x, y in punkte) + (" Z" if geschlossen else "")


def svg_dokument(punkte: list[tuple[float, float]], rand: float, titel: str, beschreibung: str, inhalt: str) -> str:
    """Vollständige SVG-Datei; punkte (in mm) legen mit dem Rand den Bildausschnitt fest."""
    xs, ys = [p[0] for p in punkte], [p[1] for p in punkte]
    links, oben = min(xs) - rand, min(ys) - rand
    breite, hoehe = max(xs) + rand - links, max(ys) + rand - oben
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{breite:.4f}mm" height="{hoehe:.4f}mm" \
viewBox="{links:.4f} {oben:.4f} {breite:.4f} {hoehe:.4f}">
  <title>{escape(titel)}</title>
  <desc>{escape(beschreibung)}</desc>
{inhalt}
</svg>
"""
