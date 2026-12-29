"""Liest eine .flz von FLZ_Vortex und liefert alle Profilstellen mit ihrer Lage im Raum.

Aufbau der Datei (Längen in Metern, Winkel in Grad):
- Jede Fläche [FLAECHEn] hat ein Wurzelprofil in der Mitte und Segmente [SEGMENTn]. Die Werte eines Segments
  (Tiefe, Verwindung, Profil) gelten an seiner äußeren Kante.
- Die Segmente stehen von der linken Spitze über die Mitte zur rechten Spitze. Negative SEGMENTBREITE = linke Hälfte.
- Alle Tragflächen gelten als symmetrisch. Gelesen werden nur die Wurzel und die rechte Hälfte.
- PFEILWINKEL ist der Winkel der Nasenleiste, gemessen entlang der Segmentbreite (nicht der projizierten Breite).
- KLAPPENTIEFE LINKS,RECHTS ist die Rudertiefe in % der Profiltiefe an der linken und rechten Segmentkante; auf der
  rechten Flügelhälfte ist links also innen. Segmente derselben KLAPPENGRUPPE bewegen sich gemeinsam.
- VERWINDUNGSWINKEL ist ein absoluter Winkel je Stelle, Drehpunkt ist die Nasenleiste.

Koordinaten: x nach hinten, y nach rechts, z nach oben; Nullpunkt wie in FLZ_Vortex (Nasenleiste der
Flügelmitte plus POSITION X,Y,Z der Fläche). Der EINSTELLWINKEL der ganzen Fläche ist in x, y, z nicht
eingerechnet; er dreht die Fläche um die Nasenleiste der Flügelmitte.
"""
import math
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Profilstelle:
    flaeche: int            # Nummer der Fläche wie in der Datei
    flaeche_name: str
    k: int                  # Nummer der Stelle, von der Wurzel (0) zur Spitze gezählt
    profil: str             # Name aus der Datei; "strak" = von FLZ_Vortex berechnetes Zwischenprofil
    punkte: list            # [(x, y), …] mit Tiefe 1: Hinterkante → Oberseite → Nase → Unterseite → Hinterkante
    x: float                # Lage der Nase in m
    y: float
    z: float
    s: float                # Weg von der Wurzel entlang der Fläche in m (wahre Länge, ohne Projektion)
    tiefe: float            # Profiltiefe in m
    verwindung: float       # Grad, positiv = Nase hoch
    einstellwinkel: float   # Grad, gilt für die ganze Fläche; positiv = Nase hoch
    v_form: float           # V-Form-Winkel des Segments innerhalb dieser Stelle in Grad (Wurzel: 0)
    ruder: tuple | None     # Ruder im Segment innerhalb dieser Stelle: (Klappengruppe, Tiefe innen, Tiefe außen),
                            # Tiefen als Anteil der Profiltiefe; None = kein Ruder

    @property
    def kennung(self) -> str:
        """Eindeutiger Kurzname, z. B. „F0_03“ = Fläche 0, dritte Stelle nach der Wurzel."""
        return f"F{self.flaeche}_{self.k:02d}"


def lies_text(pfad: Path) -> str:
    """Neuere Fassungen von FLZ_Vortex speichern UTF-8 mit BOM, ältere ISO-8859-1."""
    roh = Path(pfad).read_bytes()
    try:
        return roh.decode("utf-8-sig")
    except UnicodeDecodeError:
        return roh.decode("latin-1")


def _zahl(text: str) -> float:
    return float(text.split()[0])


def _ruder(werte: dict) -> tuple | None:
    """Ruder eines Segments der rechten Hälfte. Gruppe 0 oder Tiefe nahe 0 (FLZ schreibt 0.000001) = kein Ruder."""
    gruppe = int(_zahl(werte.get("KLAPPENGRUPPE", "0")))
    innen, aussen = (float(v) / 100 for v in werte.get("KLAPPENTIEFE LINKS,RECHTS", "0 0").split())
    return (gruppe, innen, aussen) if gruppe > 0 and max(innen, aussen) > 0.001 else None


def _flaechen(text: str) -> list[dict]:
    """Zerlegt die Datei in Flächen: {"nr", "werte", "profil", "segmente": [{"werte", "profil"}, …]}."""
    flaechen, flaeche, block, profil = [], None, None, None
    for zeile in text.splitlines():
        zeile = zeile.strip()
        if m := re.fullmatch(r"\[FLAECHE(\d+)\]", zeile):
            flaeche = block = {"nr": int(m.group(1)), "werte": {}, "profil": None, "segmente": []}
            flaechen.append(flaeche)
        elif zeile == "[FLAECHE ENDE]":
            flaeche = block = None
        elif flaeche is None:
            continue                                    # Kopf, Einstellungen usw.
        elif re.fullmatch(r"\[SEGMENT\d+\]", zeile):
            block = {"werte": {}, "profil": None}
            flaeche["segmente"].append(block)
        elif zeile == "[SEGMENT ENDE]":
            block = flaeche
        elif zeile == "[PROFIL]":
            profil = block["profil"] = {"name": "", "punkte": []}
        elif zeile == "[PROFIL ENDE]":
            profil = None
        elif "=" in zeile:
            schluessel, wert = zeile.split("=", 1)
            if profil is None:
                block["werte"][schluessel] = wert
            elif schluessel == "PROFILDATEINAME":
                profil["name"] = wert.strip()
            elif re.fullmatch(r"PK\d+", schluessel):
                x, y = wert.split()[:2]
                profil["punkte"].append((float(x), float(y)))
    return flaechen


def lies_profilstellen(pfad: Path) -> list[Profilstelle]:
    """Alle Profilstellen aller Flächen; je Fläche von der Wurzel zur Spitze."""
    ergebnis = []
    for fl in _flaechen(lies_text(pfad)):
        werte = fl["werte"]
        name = werte.get("BEZEICHNUNG", "").strip()
        x0, y0, z0 = (float(v) for v in werte.get("POSITION X,Y,Z", "0 0 0").split())

        def stelle(k, block, x, y, z, s, v_form):
            profil = block["profil"] or {"name": "", "punkte": []}
            return Profilstelle(fl["nr"], name, k, profil["name"], profil["punkte"], x0 + x, y0 + y, z0 + z, s,
                                _zahl(block["werte"]["PROFILTIEFE"]),
                                _zahl(block["werte"].get("VERWINDUNGSWINKEL", "0")),
                                _zahl(werte.get("EINSTELLWINKEL", "0")), v_form,
                                _ruder(block["werte"]) if k else None)

        # Von der Mitte nach außen: die Lage der Nase Segment für Segment weiterzählen.
        x = y = z = s = 0.0
        ergebnis.append(stelle(0, fl, x, y, z, s, 0.0))
        rechts = [seg for seg in fl["segmente"] if _zahl(seg["werte"]["SEGMENTBREITE"]) >= 0]
        for k, seg in enumerate(rechts, start=1):
            breite = _zahl(seg["werte"]["SEGMENTBREITE"])
            v_form = _zahl(seg["werte"].get("V-FORM_WINKEL", "0"))
            x += breite * math.tan(math.radians(_zahl(seg["werte"].get("PFEILWINKEL", "0"))))
            y += breite * math.cos(math.radians(v_form))
            z += breite * math.sin(math.radians(v_form))
            s += breite
            ergebnis.append(stelle(k, seg, x, y, z, s, v_form))
    return ergebnis
