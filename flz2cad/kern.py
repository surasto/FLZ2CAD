"""Profil eines Kerns (Solid Core), der rundum um die Laminatdicke kleiner ist als der Flügel.

Der Abstand gilt senkrecht zur Flügeloberfläche. Läuft diese schräg zum Schnitt, etwa an einer gepfeilten Nasenleiste,
muss der Abstand innerhalb des Schnitts größer sein. Deshalb hat jeder Punkt seinen eigenen Abstand.

Läuft nur in FreeCAD, dessen Python numpy mitbringt.
"""
import math

import numpy as np

MINDESTTIEFE = 5.0      # mm; schmalere Kernreste gelten als nicht mehr vorhanden
MINDESTHOEHE = 0.3      # mm; ebenso Reste, die auch an ihrer dicksten Stelle dünner sind


def _bei(xs_ys: list[tuple[float, float]], x: float) -> float:
    """y-Wert eines nach x aufsteigenden Linienzugs."""
    for (x1, y1), (x2, y2) in zip(xs_ys, xs_ys[1:]):
        if x1 <= x <= x2:
            return y1 if x2 == x1 else y1 + (y2 - y1) * (x - x1) / (x2 - x1)
    return xs_ys[0][1] if x < xs_ys[0][0] else xs_ys[-1][1]


def kernprofil(punkte: list, normalen: list, abstaende: list, laminat: float, mindestdicke: float,
               seitenpunkte: int) -> list | None:
    """Verkleinert ein Profil; alle Maße in mm in der Schnittebene.

    punkte: dicht liegend, von der Hinterkante oben über die Nase zur Hinterkante unten; normalen zeigen nach außen.
    Der Kern endet hinten dort, wo er dünner als mindestdicke würde. None = es bleibt kein Kern übrig.
    Ergebnis wie beim Urmodell: je Seite seitenpunkte Abschnitte mit gleichen Anteilen der Tiefe, an den Enden dichter.
    """
    haut, a = np.array(punkte), np.array(abstaende)
    verschoben = haut - a[:, None] * np.array(normalen)
    # Wo die Nase enger ist als das Laminat oder sich oben und unten treffen, käme ein Punkt einer anderen Stelle der
    # Haut zu nahe; solche Punkte fallen weg.
    entfernung = np.linalg.norm(verschoben[:, None, :] - haut[None, :, :], axis=2)
    innen = [tuple(map(float, p)) for p in verschoben[(entfernung >= a * 0.999 - 1e-4).all(axis=1)]]
    if len(innen) < 10:
        return None
    nase = min(range(len(innen)), key=lambda i: innen[i][0])
    oben, unten = sorted(innen[:nase + 1]), sorted(innen[nase:])
    if len(oben) < 4 or len(unten) < 4:
        return None

    # Von hinten nach vorn suchen, bis der Kern dick genug ist; vor einer dicken Hinterkante bleibt ebenfalls Abstand
    ende = min(oben[-1][0], unten[-1][0], max(p[0] for p in punkte) - 2 * laminat)
    anfang, schritte = innen[nase][0], 2000
    for i in range(schritte):
        x = ende - (ende - anfang) * i / schritte
        if _bei(oben, x) - _bei(unten, x) >= mindestdicke:
            break
    else:
        return None
    if x - anfang < MINDESTTIEFE:
        return None
    # Die Nase kann hier eine echte Spitze sein, deshalb gerade zwischen den dichten Punkten und kein Spline
    lage = [anfang + (x - anfang) * (1 - math.cos(math.pi * i / seitenpunkte)) / 2 for i in range(seitenpunkte + 1)]
    if max(_bei(oben, q) - _bei(unten, q) for q in lage) < MINDESTHOEHE:
        return None
    # Hinter der spitzen Nase beide Seiten minimal getrennt halten, sonst kreuzen sich ihre Splines
    seite_unten = [(q, _bei(unten, q)) for q in lage]
    seite_oben = [(q, max(_bei(oben, q), y + min(0.005 * i, 0.02))) for i, (q, y) in enumerate(seite_unten)]
    return seite_oben[::-1] + seite_unten[1:]
