# FLZ2CAD

Kommandozeilen-Skripte, die aus einer `.flz` von FLZ_Vortex CAD-Dateien erzeugen.
Benötigt nur Python 3 (ab 3.10), keine weiteren Pakete. `rippen_freecad.py` braucht zusätzlich FreeCAD (getestet mit
1.1.1): gesucht wird in der Umgebungsvariable `FREECAD`, im `PATH` und als AppImage in `~/Applications`.

## Projektordner

Zu jeder `.flz` entsteht ein Unterordner mit einer Kopie der Datei und allem, was daraus erzeugt wird:

```
projekte/Stella1/Stella1.flz
projekte/Stella1/grundriss.svg
projekte/Stella1/winglet.svg
projekte/Stella1/winglet_abwicklung.svg    (nur bei schrägem Winglet)
projekte/Stella1/profile_svg/…
projekte/Stella1/rippen.FCStd
```

`projekte/` ist nicht im Git (`.gitignore`), weil sich alles aus der `.flz` neu erzeugen lässt.

## profile_svg.py – Profile, Grundriss und Winglet als SVG

```bash
./profile_svg.py /pfad/zu/Stella1.FLZ
```

| Option | Wirkung |
|---|---|
| `--projekt NAME` | anderer Name für den Projektordner |
| `--aktualisieren` | geänderte `.flz` ins vorhandene Projekt übernehmen |
| `--verwindung` | Profile um ihren Verwindungswinkel gedreht (Drehpunkt Nase) |

Tragflächen gelten als symmetrisch: Ausgegeben werden das Wurzelprofil und die Profile einer (der rechten) Hälfte.

Dateiname: `F0_04_Naca0010_T180.0_X419.8_Y1000.0.svg`

- `F0`: Fläche 0; `04`: Stelle, von der Wurzel (`00`) zur Spitze gezählt
- Profilname, Sonderzeichen durch `-` ersetzt; `strak` = von FLZ_Vortex berechnetes Zwischenprofil
- `T`: Profiltiefe, `X`/`Y`: Lage der Profilnase, alles in mm. x zeigt nach hinten, y nach rechts, Nullpunkt wie in FLZ_Vortex

Die SVGs sind maßstäblich (1:1 in mm), die Nase liegt bei (0, 0), der Umriss ist ein geschlossener Linienzug durch
die Punkte aus der `.flz`. Dazu entsteht `profile.csv` mit allen Stellen samt z-Lage, Verwindung und V-Form.
Ein neuer Lauf ersetzt die SVGs des vorigen.

`grundriss.svg` zeigt die Draufsicht derselben Flügelhälfte, ebenfalls 1:1 in mm: Nasenleiste oben, Wurzel links,
Umriss, eine Linie je Profilstelle und die Kennungen aus `profile.csv`. Ruder sind grau hinterlegt, mit
strichpunktierter Drehachse und der Klappengruppe aus FLZ_Vortex (z. B. `K12`); benachbarte Segmente derselben Gruppe
sind ein Ruder. Umriss, Profilstellen, Ruder und Beschriftung sind eigene Gruppen. Senkrechte Segmente (Winglets mit 90° V-Form) erscheinen von oben nur als gestrichelte Linie.

`winglet.svg` zeigt alle Segmente mit mehr als 45° V-Form von der Seite, mit denselben Elementen: von innen gesehen,
Nase links, waagerecht x, senkrecht z. Es ist eine Projektion; schräg stehende Winglets erscheinen also etwas verkürzt.
Ohne solche Segmente entsteht die Datei nicht.

`winglet_abwicklung.svg` zeigt dasselbe in wahrer Länge: Jedes Segment ist in die Bildebene geklappt, die Höhe zählt
entlang der Fläche ab dem Wingletfuß. Die Datei entsteht nur, wenn ein Segment des Winglets schräg steht.

Nicht berücksichtigt: Einstellwinkel der ganzen Fläche und Klappenausschläge.

## rippen_freecad.py – Rippen als FreeCAD-Modell

```bash
./rippen_freecad.py /pfad/zu/Stella1.FLZ --dicke 3
```

| Option | Wirkung |
|---|---|
| `--dicke MM` | Rippendicke (Standard: 2) |
| `--hinterkante MM` | Mindestdicke der Hinterkante, keilförmig ab der Nase aufgedickt (Standard: unverändert) |
| `--ueberschreiben` | vorhandene `rippen.FCStd` ersetzen; FreeCAD hebt die alte Fassung als `.FCBak` auf |
| `--projekt NAME`, `--aktualisieren` | wie bei `profile_svg.py` |

- Jede Rippe ist ein eigener Part-Design-Körper aus Skizze (Profil) und Aufpolsterung (Dicke). Zum Weiterbearbeiten den
  Körper mit Doppelklick aktivieren und neue Skizzen auf seine XY-Ebene legen: Der Ursprung ist die Profilnase, x läuft auf
  der Sehne nach hinten, y zur Oberseite. Durchbrüche mit „Tasche“, Typ „Durch alles“, symmetrisch.
- Je Profilstelle entsteht eine Rippe in ihrer Lage im Flügel (rechte Hälfte). Mehr Rippen legt man in FLZ_Vortex über
  zusätzliche Segmente an.
- Verwindung (Drehpunkt Nase), V-Form und Einstellwinkel sind eingerechnet. Rippen stehen quer zu dem Segment, das von
  innen ankommt; am senkrechten Winglet liegen sie waagerecht.
- Die Rippe liegt mittig auf ihrer Profilstelle, an Wurzel und Spitze ganz innerhalb des Flügels.
- Der Umriss ist ein Spline durch die Punkte aus der `.flz`. Bei wenigen Punkten rundet er Ecken im Profil etwas ab.
- Die Dicke lässt sich in FreeCAD in der Tabelle „Parameter“ für alle Rippen nachträglich ändern.

## Aufbau

- `flz2cad/flz.py`: liest die `.flz`, liefert alle Profilstellen mit Lage (Formatbeschreibung im Kopf der Datei)
- `flz2cad/projekt.py`: Projektordner und Dateinamen
- `flz2cad/svg.py`: gemeinsames Gerüst der SVG-Dateien
- `flz2cad/grundriss.py`: zeichnet Grundriss und Winglet-Ansicht
- `profile_svg.py`: Skript für Profile, Grundriss und Winglet
- `flz2cad/raum.py`: rechnet Profile in ihre Lage im Raum um (Verwindung, V-Form, Einstellwinkel)
- `flz2cad/freecad.py`: findet und startet FreeCAD ohne Oberfläche
- `flz2cad/fc_rippen.py`: Arbeitsskript, das in FreeCAD läuft
- `rippen_freecad.py`: Skript für das Rippenmodell
