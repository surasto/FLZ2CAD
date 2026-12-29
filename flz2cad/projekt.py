"""Projektordner: Zu jeder .flz gehört ein Unterordner mit einer Kopie der .flz und allen erzeugten Dateien.

    projekte/<Name>/<Name>.flz        Kopie der Ausgangsdatei
    projekte/<Name>/profile_svg/      Ausgabe von profile_svg.py
"""
import re
import shutil
from pathlib import Path

PROJEKTE = Path(__file__).resolve().parent.parent / "projekte"


class ProjektFehler(Exception):
    """Fehler, den der Nutzer beheben kann; die Skripte zeigen nur den Text."""


def dateiname(text: str) -> str:
    """Macht aus einem beliebigen Text einen unproblematischen Teil eines Dateinamens."""
    text = re.sub(r"[^\w.+-]+", "-", text.strip())
    return re.sub(r"-{2,}", "-", text).strip("-.") or "ohne-Namen"


def oeffne_projekt(flz: Path, name: str | None = None, aktualisieren: bool = False) -> tuple[Path, Path]:
    """Legt den Projektordner bei Bedarf an und liefert (Projektordner, .flz im Projektordner).

    Liegt im Projekt schon eine andere Fassung der .flz, wird sie nur mit aktualisieren=True ersetzt.
    """
    flz = Path(flz).expanduser().resolve()
    if not flz.is_file():
        raise ProjektFehler(f"Datei nicht gefunden: {flz}")
    if flz.suffix.lower() != ".flz":
        raise ProjektFehler(f"Keine .flz-Datei: {flz}")
    if name is None and flz.parent.parent == PROJEKTE:      # Datei liegt schon in einem Projekt
        return flz.parent, flz

    projektname = dateiname(name or flz.stem)
    ordner = PROJEKTE / projektname
    kopie = ordner / f"{projektname}.flz"
    if kopie != flz:
        if kopie.exists() and kopie.read_bytes() != flz.read_bytes() and not aktualisieren:
            raise ProjektFehler(f"Im Projekt „{projektname}“ liegt schon eine andere Fassung der .flz. "
                                "Mit --aktualisieren ersetzen oder mit --projekt NAME ein neues Projekt anlegen.")
        ordner.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(flz, kopie)
    return ordner, kopie
