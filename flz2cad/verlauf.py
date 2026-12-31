"""Verlauf der Flügelhälfte von der Wurzel zur Spitze: Stützpunkte und Richtungen für die Flächen des Urmodells.

Zwei Arten:
- „trapez“: gerade Segmente wie in FLZ_Vortex, mit Knick an jeder Profilstelle.
- „spline“: glatter Verlauf durch alle Profilstellen. Verwendet wird PCHIP (Fritsch-Carlson), ein kubischer Spline ohne
  Überschwingen: Zwischen zwei Stellen bleibt jeder Wert zwischen denen der beiden Stellen. Ein gewöhnlicher
  kubischer Spline macht bei ungleichen Abständen Beulen (SB13: bis 8° zu viel Verwindung).

Geglättet werden Lage der Nase, Tiefe, Verwindung und Profilform, jeweils über dem Weg s entlang der Fläche.

Schnitte an den Stellen: Knickt die V-Form, liegt der Schnitt auf der Winkelhalbierenden, wie bei einer Gehrung, und
ist um 1/cos(halber Knick) höher. So behalten beide Nachbarsegmente ihre richtige Profildicke. Die Wurzel liegt immer
in der Symmetrieebene.

Biegt sich die Fläche enger, als das Profil dick ist (Übergang zum Winglet), würde sich die Innenseite der Rundung in
sich zurückfalten. Solche Segmente bleiben auch beim Spline gerade, mit Gehrung an beiden Enden.
"""
import math
from dataclasses import dataclass

from flz2cad.flz import Profilstelle

KNICK = 45.0            # Ändert sich die V-Form an einer Stelle stärker (Grad), bleibt dort auch beim Spline ein Knick
MINDESTFORTSCHRITT = 0.05   # so weit (mm je mm Weg) muss jeder Flächenpunkt nach außen wandern, sonst droht eine Falte
WINGLET_V_FORM = 45.0   # steilere Segmente gehören zum Körper „Winglet“, wie in winglet.svg


@dataclass
class Abschnitt:
    """Fläche zwischen zwei oder mehr Schnitten, in sich glatt."""
    winglet: bool
    kennungen: list     # Kennung der Profilstelle je Schnitt
    s: list             # Weg je Schnitt in mm
    punkte: list        # je Schnitt die Profilpunkte im Raum in mm
    richtungen: list | None     # je Schnitt die Ableitung der Punkte nach s; None = gerade Verbindung
    eng: bool = False   # Spline, aber wegen zu enger Biegung gerade gelassen


def pchip(s: list[float], werte: list[float]) -> list[float]:
    """Steigungen an den Stützstellen (Fritsch-Carlson, wie scipy.interpolate.PchipInterpolator)."""
    h = [b - a for a, b in zip(s, s[1:])]
    d = [(b - a) / w for a, b, w in zip(werte, werte[1:], h)]
    if len(d) == 1:
        return [d[0], d[0]]

    def rand(h0, h1, d0, d1):
        m = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if m * d0 <= 0:
            return 0.0
        return 3 * d0 if d0 * d1 <= 0 and abs(m) > 3 * abs(d0) else m

    m = [rand(h[0], h[1], d[0], d[1])]
    for i in range(1, len(d)):
        if d[i - 1] * d[i] <= 0:
            m.append(0.0)                               # Hoch- oder Tiefpunkt liegt genau auf der Stelle
        else:
            a, b = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m.append((a + b) / (a / d[i - 1] + b / d[i]))
    return m + [rand(h[-1], h[-2], d[-1], d[-2])]


def _schnitt(werte: list[float], einstellwinkel: float, drehpunkt: tuple) -> list[tuple]:
    """Punkte eines Schnitts aus [x, y, z, Tiefe, Verwindung, Schnittwinkel, Höhenfaktor, Profil-x und -y …] in mm und Grad."""
    x0, y0, z0, tiefe, verwindung, winkel, faktor = werte[:7]
    c, s = math.cos(math.radians(verwindung)), math.sin(math.radians(verwindung))
    cv, sv = math.cos(math.radians(winkel)), math.sin(math.radians(winkel))
    ce, se = math.cos(math.radians(einstellwinkel)), math.sin(math.radians(einstellwinkel))
    punkte = []
    for x, y in zip(werte[7::2], werte[8::2]):
        laengs, hoch = tiefe * (x * c + y * s), tiefe * (-x * s + y * c) * faktor
        px, py, pz = x0 + laengs, y0 - hoch * sv, z0 + hoch * cv
        dx, dz = px - drehpunkt[0], pz - drehpunkt[2]
        punkte.append((drehpunkt[0] + dx * ce + dz * se, py, drehpunkt[2] - dx * se + dz * ce))
    return punkte


def _minus(a, b):
    return [p - q for p, q in zip(a, b)]


def _mal(a, b):
    return sum(p * q for p, q in zip(a, b))


def _kreuz(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _faltet(p0: list, p1: list, m0: list, m1: list, h: float) -> bool:
    """Läuft die Fläche zwischen zwei Schnitten (Punkte p, Richtungen m, Weg h) irgendwo rückwärts?"""
    nase, viertel = len(p0) // 2, len(p0) // 4
    for i in range(21):
        t = i / 20
        # Hermite-Spline und seine Ableitung nach dem Weg
        f = (2 * t**3 - 3 * t**2 + 1, 3 * t**2 - 2 * t**3, h * (t**3 - 2 * t**2 + t), h * (t**3 - t**2))
        g = (6 * (t * t - t) / h, 6 * (t - t * t) / h, 3 * t * t - 4 * t + 1, 3 * t * t - 2 * t)
        punkte, ableitung = ([[_mal(w, k) for k in zip(*q)] for q in zip(p0, p1, m0, m1)] for w in (f, g))
        # Normale der Schnittebene, nach außen gerichtet
        normale = _kreuz(_minus(punkte[viertel], punkte[-1 - viertel]), _minus(punkte[0], punkte[nase]))
        laenge = math.sqrt(_mal(normale, normale))
        if min(_mal(a, normale) for a in ableitung) < MINDESTFORTSCHRITT * laenge:
            return True
    return False


def abschnitte(stellen: list[Profilstelle], profile: list[list[tuple[float, float]]], art: str) -> list[Abschnitt]:
    """Zerlegt eine Fläche in glatte Abschnitte; Segmente, die sich beim Spline falten würden, bleiben gerade."""
    eng = set()
    while True:
        ergebnis, falten = _abschnitte(stellen, profile, art, eng)
        if falten <= eng:
            return ergebnis
        eng |= falten


def _abschnitte(stellen: list[Profilstelle], profile: list[list[tuple[float, float]]], art: str,
                eng: set) -> tuple[list[Abschnitt], set]:
    """Abschnitte und die Nummern der Segmente, die sich falten. eng: Segmente, die gerade bleiben sollen.

    profile: je Stelle die Profilpunkte (Tiefe 1) von der Hinterkante oben über die Nase zur Hinterkante unten. Punkt j
    muss in allen Profilen dieselbe Stelle meinen, denn die Fläche verbindet gleiche Nummern.
    """
    v = [st.v_form for st in stellen[1:]]               # V-Form je Segment
    n = len(stellen)
    knick = [False] + [abs(v[i] - v[i - 1]) > KNICK for i in range(1, n - 1)] + [False]
    for i in eng:
        knick[i], knick[i + 1] = i > 0, i + 1 < n - 1

    # Schnittwinkel und Höhenfaktor (Gehrung) je Stelle
    winkel, faktor = [0.0], [1 / math.cos(math.radians(v[0]))]
    for i in range(1, n - 1):
        winkel.append((v[i - 1] + v[i]) / 2)
        faktor.append(1 / math.cos(math.radians((v[i] - v[i - 1]) / 2)))
    winkel.append(v[-1])
    faktor.append(1.0)

    grund = [[st.x * 1000, st.y * 1000, st.z * 1000, st.tiefe * 1000, st.verwindung] for st in stellen]
    weg = [st.s * 1000 for st in stellen]
    drehpunkt, einstellwinkel = tuple(grund[0][:3]), stellen[0].einstellwinkel

    # Zusammenhängend glatte Bereiche: beim Trapez jedes Segment, beim Spline alles zwischen zwei Knicken
    grenzen = list(range(n)) if art == "trapez" else [0] + [i for i in range(n) if knick[i]] + [n - 1]
    ergebnis, falten = [], set()
    for a, b in zip(grenzen, grenzen[1:]):
        nr = range(a, b + 1)
        s = [weg[i] for i in nr]
        steigung = None
        if art == "spline":
            lage = [pchip(s, [grund[i][k] for i in nr]) for k in range(5)]
            # Im glatten Verlauf steht der Schnitt senkrecht auf der gekrümmten Nasenlinie, eine Gehrung entfällt
            for j, i in enumerate(nr):
                if i not in (a, b) or (i == n - 1):
                    winkel[i], faktor[i] = math.degrees(math.atan2(lage[2][j], lage[1][j])), 1.0
        werte = [grund[i] + [winkel[i], faktor[i]] + [w for p in profile[i] for w in p] for i in nr]
        schnitte = [_schnitt(w, einstellwinkel, drehpunkt) for w in werte]
        if art == "spline":
            steigung = [pchip(s, [w[k] for w in werte]) for k in range(len(werte[0]))]
        richtungen = None
        if steigung:
            # Ableitung der Raumpunkte nach s: Alle Werte ein kleines Stück entlang ihrer Steigung verschieben
            richtungen, eps = [], 1e-3
            for j, w in enumerate(werte):
                vor, zurueck = (_schnitt([x + r * eps * m[j] for x, m in zip(w, steigung)], einstellwinkel,
                                         drehpunkt) for r in (1, -1))
                richtungen.append([tuple((p - q) / (2 * eps) for p, q in zip(p1, p2)) for p1, p2 in zip(vor, zurueck)])
            falten |= {a + j for j in range(b - a) if _faltet(schnitte[j], schnitte[j + 1], richtungen[j],
                                                              richtungen[j + 1], s[j + 1] - s[j])}

        # An der Grenze Flügel/Winglet teilen; die Richtungen bleiben, der Übergang bleibt also glatt
        art_winglet = [abs(v[i]) > WINGLET_V_FORM for i in range(a, b)]
        start = 0
        for j in range(1, len(art_winglet) + 1):
            if j == len(art_winglet) or art_winglet[j] != art_winglet[start]:
                teil = slice(start, j + 1)
                ergebnis.append(Abschnitt(art_winglet[start], [stellen[i].kennung for i in nr][teil], s[teil],
                                          schnitte[teil], richtungen[teil] if richtungen else None, a in eng))
                start = j
    return ergebnis, falten
