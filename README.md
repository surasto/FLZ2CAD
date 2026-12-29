# FLZ2CAD

Kommandozeilen-Skripte, die aus einer `.flz` von FLZ_Vortex CAD-Dateien erzeugen.
Benötigt nur Python 3 (ab 3.10), keine weiteren Pakete.

## Projektordner

Zu jeder `.flz` entsteht ein Unterordner mit einer Kopie der Datei und allem, was daraus erzeugt wird:

```
projekte/Stella1/Stella1.flz
projekte/Stella1/grundriss.svg
projekte/Stella1/profile_svg/…
```

`projekte/` ist nicht im Git (`.gitignore`), weil sich alles aus der `.flz` neu erzeugen lässt.

## profile_svg.py – alle Profile und der Grundriss als SVG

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
Umriss, eine Linie je Profilstelle und die Kennungen aus `profile.csv`. Umriss, Profilstellen und Beschriftung sind
eigene Gruppen. Senkrechte Segmente (Winglets mit 90° V-Form) erscheinen von oben nur als gestrichelte Linie.

Nicht berücksichtigt: Einstellwinkel der ganzen Fläche und Klappenausschläge.

## Aufbau

- `flz2cad/flz.py`: liest die `.flz`, liefert alle Profilstellen mit Lage (Formatbeschreibung im Kopf der Datei)
- `flz2cad/projekt.py`: Projektordner und Dateinamen
- `flz2cad/svg.py`: gemeinsames Gerüst der SVG-Dateien
- `flz2cad/grundriss.py`: zeichnet den Grundriss
- `profile_svg.py`: Skript für Profile und Grundriss
