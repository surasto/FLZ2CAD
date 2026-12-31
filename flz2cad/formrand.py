"""Umriss und Teilung der Formblöcke von oben: Kanten im gleichmäßigen Abstand zu Nasen- und Endleiste, ohne FreeCAD."""
import math
from bisect import bisect_right


class Linie:
    """Linie x(y) aus Punkten (y, x), dazwischen gerade. Jenseits der Enden läuft sie in ihrer dortigen Richtung weiter.

    auslauf: Strecke in y, aus der die Richtung am Ende bestimmt wird. 0 = am Ende geht es genau in y-Richtung weiter.
    """

    def __init__(self, punkte: list, auslauf: float = 0.0):
        self.y, self.x = [], []
        for y, x in sorted(punkte):
            if not self.y or y - self.y[-1] > 1e-6:
                self.y.append(y)
                self.x.append(x)
        self.steigung = (0.0, 0.0)
        if auslauf:
            y0, y1 = self.y[0], self.y[-1]
            d = min(auslauf, y1 - y0)
            self.steigung = ((self(y0 + d) - self.x[0]) / d, (self.x[-1] - self(y1 - d)) / d)

    def __call__(self, y: float) -> float:
        if y <= self.y[0]:
            return self.x[0] + (y - self.y[0]) * self.steigung[0]
        if y >= self.y[-1]:
            return self.x[-1] + (y - self.y[-1]) * self.steigung[1]
        i = bisect_right(self.y, y)
        t = (y - self.y[i - 1]) / (self.y[i] - self.y[i - 1])
        return self.x[i - 1] + (self.x[i] - self.x[i - 1]) * t


def parallele(linie: Linie, abstand: float, seite: int, y: float) -> float:
    """x der Parallelen an der Stelle y; seite = -1 nach vorn, +1 nach hinten.

    Gedacht als Kreis mit dem Radius abstand, der auf der Linie entlangrollt. So bleibt der Abstand auch an Knicken und
    engen Bögen überall mindestens eingehalten, und die Parallele kann sich nicht überschlagen.
    """
    stellen = [y + abstand * math.sin(math.radians(w)) for w in range(-90, 91, 2)]
    i, j = bisect_right(linie.y, y - abstand), bisect_right(linie.y, y + abstand)
    stellen += linie.y[i:j]
    return seite * max(seite * linie(s) + math.sqrt(max(0.0, abstand ** 2 - (s - y) ** 2)) for s in stellen)


def teilstellen(anfang: float, ende: float, laenge: float, erste: float, kleinster: float) -> list:
    """y der Schnitte, die einen Block in Abschnitte von laenge teilen; der erste Abschnitt ist erste lang.

    Bliebe am Ende ein Rest unter kleinster übrig, teilen sich die letzten beiden Abschnitte ihre Strecke gleichmäßig.
    """
    if ende - anfang <= laenge + 1e-6:
        return []
    schnitte = [anfang + erste]
    while ende - schnitte[-1] > laenge + 1e-6:
        schnitte.append(schnitte[-1] + laenge)
    if ende - schnitte[-1] < kleinster:
        schnitte[-1] = ((schnitte[-2] if len(schnitte) > 1 else anfang) + ende) / 2
    return schnitte


def ausweichen(y: float, sperren: list, breite: float, anfang: float, ende: float) -> float:
    """Nächstes y zwischen anfang und ende, das von allen Sperrstellen mindestens breite entfernt ist."""
    frei = [w for w in [y, anfang, ende] + [s + v * breite for s in sperren for v in (-1, 1)]
            if anfang <= w <= ende and all(abs(w - s) >= breite - 1e-6 for s in sperren)]
    return min(frei, key=lambda w: abs(w - y)) if frei else y


def kleinste_platte(punkte: list) -> tuple[float, float, float]:
    """Kleinstes Rechteck um die Punkte (x, y): Länge, Breite und Winkel der langen Seite zur y-Achse in Grad."""
    bester = None
    for zehntel in range(0, 900):
        w = math.radians(zehntel / 10)
        c, s = math.cos(w), math.sin(w)
        quer = [x * c - y * s for x, y in punkte]
        laengs = [x * s + y * c for x, y in punkte]
        a, b = max(laengs) - min(laengs), max(quer) - min(quer)
        if bester is None or a * b < bester[0] - 1e-6:
            bester = (a * b, a, b, zehntel / 10) if a >= b else (a * b, b, a, zehntel / 10 - 90)
    return bester[1:]
