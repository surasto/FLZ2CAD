"""Profile im Raum: rechnet die Punkte einer Profilstelle in mm in die Lage um, die sie am Flugzeug haben.

Koordinaten wie in FLZ_Vortex: x nach hinten, y nach rechts, z nach oben. Reihenfolge der Drehungen:
1. Verwindung um die Nase des Profils (positiv = Nase hoch),
2. V-Form: Das Profil steht quer zu dem Segment, das von innen an dieser Stelle ankommt; am senkrechten Winglet
   liegt es also waagerecht. Die Wurzel steht immer senkrecht in der Symmetrieebene.
3. Einstellwinkel der ganzen Fläche um die Nase der Flügelmitte.
"""
import math

from flz2cad.flz import Profilstelle

Punkt = tuple[float, float, float]


def mit_hinterkante(st: Profilstelle, mindestdicke: float) -> list[tuple[float, float]]:
    """Profilpunkte (Tiefe 1) mit einer Hinterkante von mindestens mindestdicke mm.

    Ist das Profil hinten dünner, wird die Oberseite um den vordersten Punkt nach oben gedreht, bis sie hinten die halbe
    Dicke über der Sehne endet, und die Unterseite entsprechend nach unten. Sonst bleibt es unverändert.
    """
    punkte = st.punkte
    halb = mindestdicke / 2 / (st.tiefe * 1000)
    if mindestdicke <= 0 or punkte[0][1] - punkte[-1][1] >= 2 * halb:
        return list(punkte)
    nase = min(range(len(punkte)), key=lambda i: punkte[i][0])
    x0, y0 = punkte[nase]

    def gedreht(seite, ende, ziel):
        """Dreht die Punkte einer Seite um die Nase, bis der Endpunkt auf der Höhe ziel liegt."""
        x, y = ende[0] - x0, ende[1] - y0
        winkel = math.asin(max(-1.0, min(1.0, (ziel - y0) / math.hypot(x, y)))) - math.atan2(y, x)
        c, s = math.cos(winkel), math.sin(winkel)
        return [(x0 + (px - x0) * c - (py - y0) * s, y0 + (px - x0) * s + (py - y0) * c) for px, py in seite]

    return [*gedreht(punkte[:nase], punkte[0], halb), punkte[nase], *gedreht(punkte[nase + 1:], punkte[-1], -halb)]


def _drehe_um_y(p: Punkt, winkel: float, um: Punkt) -> Punkt:
    """Dreht um die Querachse durch „um“; positiv = Nase hoch, hinten liegende Punkte wandern nach unten."""
    c, s = math.cos(math.radians(winkel)), math.sin(math.radians(winkel))
    x, z = p[0] - um[0], p[2] - um[2]
    return um[0] + x * c + z * s, p[1], um[2] - x * s + z * c


def profil_im_raum(st: Profilstelle, wurzel: Profilstelle, punkte: list[tuple[float, float]]) -> list[Punkt]:
    """Punkte (Tiefe 1) der Stelle in mm am Flugzeug; wurzel ist die Stelle 0 derselben Fläche."""
    t = st.tiefe * 1000
    c, s = math.cos(math.radians(st.verwindung)), math.sin(math.radians(st.verwindung))
    cv, sv = math.cos(math.radians(st.v_form)), math.sin(math.radians(st.v_form))
    drehpunkt = (wurzel.x * 1000, wurzel.y * 1000, wurzel.z * 1000)
    ergebnis = []
    for x, y in punkte:
        laengs, hoch = t * (x * c + y * s), t * (-x * s + y * c)            # Verwindung um die Nase
        p = (st.x * 1000 + laengs, st.y * 1000 - hoch * sv, st.z * 1000 + hoch * cv)     # V-Form
        ergebnis.append(_drehe_um_y(p, st.einstellwinkel, drehpunkt))
    return ergebnis


def rippenebene(st: Profilstelle, wurzel: Profilstelle) -> dict:
    """Koordinatensystem der Stelle: Ursprung an der Nase, x auf der Sehne nach hinten, y zur Oberseite.

    Die dritte Achse (x × y) steht senkrecht auf dem Profil und zeigt nach innen, zur Wurzel hin.
    """
    nase, hinten, oben = profil_im_raum(st, wurzel, [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)])
    t = st.tiefe * 1000
    return {"ursprung": nase, "x": [(a - b) / t for a, b in zip(hinten, nase)],
            "y": [(a - b) / t for a, b in zip(oben, nase)]}
