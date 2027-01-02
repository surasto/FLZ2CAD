# FLZ2CAD

Kommandozeilen-Skripte, die aus einer `.flz` von FLZ_Vortex CAD-Dateien erzeugen.

| Skript | erzeugt |
|---|---|
| `profile_svg.py` | Profile, Grundriss und Winglet-Ansichten als SVG |
| `rippen_freecad.py` | Rippen als bearbeitbare FreeCAD-Körper |
| `urmodell_freecad.py` | Urmodell der Flügelhälfte, mit `--kern` den Solid Core mit Untermaß |
| `formhaelften_freecad.py` | Negativ-Formhälften mit Passbohrungen |

Benötigt nur Python 3 (ab 3.10), keine weiteren Pakete. Die Skripte mit `_freecad` im Namen brauchen zusätzlich FreeCAD
(getestet mit 1.1.1): gesucht wird in der Umgebungsvariable `FREECAD`, im `PATH` und als AppImage in `~/Applications`.

## Projektordner

Zu jeder `.flz` entsteht ein Unterordner mit einer Kopie der Datei und allem, was daraus erzeugt wird:

```
projekte/Stella1/Stella1.flz
projekte/Stella1/grundriss.svg
projekte/Stella1/winglet.svg
projekte/Stella1/winglet_abwicklung.svg    (nur bei schrägem Winglet)
projekte/Stella1/profile_svg/…
projekte/Stella1/rippen.FCStd
projekte/Stella1/urmodell_trapez.FCStd, urmodell_spline.FCStd
projekte/Stella1/kern_trapez.FCStd, kern_spline.FCStd    (nur mit --kern)
projekte/Stella1/formhaelften_trapez.FCStd, formhaelften_spline.FCStd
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
| `--hinterkante MM` | Mindestdicke der Hinterkante, siehe unten (Standard: unverändert) |

Tragflächen gelten als symmetrisch: Ausgegeben werden das Wurzelprofil und die Profile einer (der rechten) Hälfte.

Dateiname: `F0_04_Naca0010_T180.0_X419.8_Y1000.0.svg`

- `F0`: Fläche 0; `04`: Stelle, von der Wurzel (`00`) zur Spitze gezählt
- Profilname, Sonderzeichen durch `-` ersetzt; `strak` = von FLZ_Vortex berechnetes Zwischenprofil
- `T`: Profiltiefe, `X`/`Y`: Lage der Profilnase, alles in mm. x zeigt nach hinten, y nach rechts, Nullpunkt wie in FLZ_Vortex

Die SVGs sind maßstäblich (1:1 in mm), die Nase liegt bei (0, 0), der Umriss ist ein geschlossener Linienzug durch
die Punkte aus der `.flz`. Dazu entsteht `profile.csv` mit allen Stellen samt z-Lage, Verwindung und V-Form.
Ein neuer Lauf ersetzt die SVGs des vorigen.

### Dicke der Hinterkante

Viele Profile laufen hinten auf null aus, das lässt sich nicht bauen. `--hinterkante 1` gibt ihnen 1 mm: Die Oberseite wird um
den vordersten Punkt der Nase nach oben gedreht, bis sie hinten 0,5 mm über der Profilsehne endet, die Unterseite ebenso nach
unten. Das Profil ändert sich dadurch nur minimal. Stellen, die hinten schon dicker sind, bleiben unverändert.

Die Option gibt es in allen vier Skripten mit derselben Wirkung. Ohne Angabe gelten beim Urmodell, beim Kern und bei den Formen
0,5 mm, bei SVGs und Rippen bleibt das Profil unverändert. Für ein Projekt also überall denselben Wert angeben.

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
| `--hinterkante MM` | Mindestdicke der Hinterkante, siehe [Dicke der Hinterkante](#dicke-der-hinterkante) (Standard: unverändert) |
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

## urmodell_freecad.py – Urmodell und Kern als FreeCAD-Volumenkörper

```bash
./urmodell_freecad.py /pfad/zu/Stella1.FLZ --verlauf spline
```

| Option | Wirkung |
|---|---|
| `--verlauf trapez` | gerade Segmente wie in FLZ_Vortex, mit Kanten an den Profilstellen (Standard) |
| `--verlauf spline` | glatter Verlauf durch alle Profilstellen |
| `--hinterkante MM` | Mindestdicke der Hinterkante, siehe [Dicke der Hinterkante](#dicke-der-hinterkante) (Standard: 0,5) |
| `--kern` | statt des Urmodells einen Kern (Solid Core) mit Untermaß bauen, zusammen mit `--laminat` |
| `--laminat MM` | Laminatdicke je Seite; um dieses Maß wird der Kern rundum kleiner |
| `--kern-mindestdicke MM` | der Kern endet hinten, wo er dünner würde (Standard: 0,1, läuft also fast auf null aus) |
| `--ueberschreiben`, `--projekt NAME`, `--aktualisieren` | wie bei `rippen_freecad.py` |

- Flügel und Winglet (Segmente über 45° V-Form) sind getrennte Körper, die lückenlos aneinander passen.
- Verwindung, V-Form und Einstellwinkel sind eingerechnet. Ruder sind nicht getrennt.
- An der Nase liegt eine durchgehende Kante: Dort treffen Ober- und Unterseite zusammen, und dort trennt
  `formhaelften_freecad.py` die Form.
- Der Spline (PCHIP, Fritsch-Carlson) glättet Nasenlinie, Tiefe, Verwindung und Profilform. Er geht durch alle Stellen und
  schwingt dazwischen nicht über. Bei langen Segmenten weicht er sichtbar vom Trapez ab; mehr Stellen in FLZ_Vortex
  halten ihn näher an der gewünschten Form.
- Ändert sich die V-Form an einer Stelle um mehr als 45° (Winglet direkt am Flügel), bleibt dort auch beim Spline ein Knick.
- Biegt sich die Fläche enger, als das Profil dick ist, bleibt das Segment auch beim Spline gerade, sonst würde sie sich
  falten (AresNEO kurz vor dem Winglet). Das Skript meldet solche Stellen.
- An V-Form-Knicken liegt der Schnitt auf Gehrung. In den Nachbarsegmenten weicht die Fläche dadurch um einige Zehntel
  Millimeter von den FLZ-Trapezen ab.
- Das Skript gibt das Volumen aus einem Dreiecksnetz an. Die Volumenanzeige von FreeCAD liegt bei diesen Flächen um
  einige Prozent daneben.

### Kern mit Untermaß (Solid Core)

```bash
./urmodell_freecad.py /pfad/zu/Stella1.FLZ --verlauf spline --kern --laminat 0.5
```

- `--verlauf` und `--hinterkante` müssen dieselben sein wie beim Urmodell der Form, sonst passt der Kern nicht hinein.
- Das Untermaß gilt senkrecht zur Oberfläche und wird etwa jeden Zentimeter neu gerechnet. Nahe scharfen Übergängen zum
  Winglet kann der Spalt örtlich deutlich kleiner ausfallen, im ungünstigsten Test um fast die Hälfte.
- Hinten läuft der Kern dünn aus und endet einige Millimeter vor der Hinterkante, wo das Laminat beider Seiten den
  Flügel allein ausfüllt. Bricht die dünne Kante beim Fräsen aus, hilft eine größere `--kern-mindestdicke`.
- An der freien Spitze ist der Kern um die Laminatdicke kürzer. An der Wurzel und am Übergang Flügel/Winglet nicht.
- Wo das Laminat beider Seiten den Flügel ausfüllt, meist an der Spitze, endet der Kern schon davor (genauer: wo er an
  seiner dicksten Stelle unter 0,3 mm oder schmaler als 5 mm würde). Das Skript meldet, wie weit vor dem Ende das ist. Nur
  wenn gar kein Kern übrig bleibt, wird der Körper ausgelassen.
- Ist das Laminat dicker als der Nasenradius, hat der Kern vorn eine scharfe Kante statt einer Rundung.

## formhaelften_freecad.py – Negativ-Formhälften in FreeCAD

```bash
./formhaelften_freecad.py /pfad/zu/Stella1.FLZ --verlauf spline --rand 30
```

| Option | Wirkung |
|---|---|
| `--verlauf`, `--hinterkante` | wie beim Urmodell; gleiche Werte ergeben genau dessen Fläche |
| `--rand MM` | Rand vor der Nase, hinter der Hinterkante und vor der Spitze (Standard: 30) |
| `--blockdicke MM` | Dicke des Rohblocks je Hälfte (Standard: so dick, dass mindestens 10 mm Boden bleiben) |
| `--passbohrung MM` | Durchmesser der Passbohrungen (Standard: 5,1 für übliche 5-mm-Regalbodenträger; 0 = keine) |
| `--bohrabstand MM` | größter Abstand der Passbohrungen längs (Standard: 200) |
| `--wurzelueberstand MM` | Form gerade über die Flügelmitte hinaus verlängern, Platz für den Einsatz (Standard: 0) |
| `--einsatz` | Einsatz als eigenen Körper mit erzeugen; er füllt den Überstand genau aus |
| `--harzrinne` | halbrunde Rinne für überschüssiges Harz rund um den Abdruck in die Unterschale schneiden |
| `--rinnenabstand MM` | Abstand der Harzrinne vom Abdruck (Standard: 5) |
| `--rinnenbreite MM` | Breite der Harzrinne; sie ist immer halb so tief (Standard: 4) |
| `--formteilung MM` | Schalen in Flügellängsrichtung in Abschnitte dieser Länge teilen, mindestens 100 (Standard: ungeteilt) |
| `--ueberschreiben`, `--projekt NAME`, `--aktualisieren` | wie bei `rippen_freecad.py` |

- Je Flügel und Winglet entstehen eine Unter- und eine Oberschale als getrennte Körper, in geschlossener Lage.
- Getrennt wird an der Nasenkante und in der Mitte der Hinterkante; bei 1 mm Dicke liegen also 0,5 mm in jeder Schale. Von
  dort läuft die Trennfläche waagerecht zum Rand; bei Verwindung ist sie deshalb nicht eben.
- Vorder- und Hinterkante des Blocks folgen Nasen- und Endleiste etwa im Abstand `--rand`, auch bei Pfeilung und
  Knicken. Das Skript nennt die kleinste rechteckige Platte je Hälfte und um wie viel Grad die Form darin gedreht liegt.
  In FreeCAD bleibt die Form in der Lage des Flügels; gedreht wird sie erst beim Aufspannen.
- Entformt wird senkrecht. Winglets sind dafür flach gelegt, ihre Form liegt 50 mm neben der des Flügels.
- Knickt der Flügel in der V-Form, entsteht je ebenem Feld eine eigene Form, siehe unten.
- Unmittelbar am Übergang zum Winglet kann die Form auf wenigen Millimetern einen Hinterschnitt haben (bei AresNEO und
  Stella1 um 1 mm). Das Skript warnt und nennt die Stelle, bei Winglets gemessen ab dem Wingletfuß.
- Die Spitze ist geschlossen. An der Wurzel und am Übergang Flügel/Winglet ist die Form offen und endet genau am Schnitt.
- Nur die rechte Hälfte; für die linke die Schalen in FreeCAD an der xz-Ebene spiegeln.
- Die Passbohrungen gehen senkrecht durch beide Schalen, in der Mitte des vorderen und hinteren Rands. Sie sind entlang der
  Kante gleichmäßig verteilt, die äußeren sitzen einen halben Rand von den Blockenden entfernt.
- Die Harzrinne läuft nur in der Unterschale, zwischen Abdruck und Passbohrungen und um die Spitze herum. An der Wurzel (auch
  durch den Überstand) und am Übergang Flügel/Winglet ist sie bis zum Blockende offen. Der Abstand ist waagerecht gemessen;
  die Tiefe zählt senkrecht ab der Trennfläche.

### V-Form

Die V-Form steht in der `.flz` je Segment und zählt absolut zur Waagerechten. Wo sie sich ändert, knickt der Flügel, und
dort wird die Form getrennt:

- Jedes Feld zwischen zwei Knicken liegt flach in seiner eigenen Form. Abdruck und Block bleiben eben, die V-Form steckt nur
  als Schräge in den Stirnflächen. Die Felder heißen „Feld 1“, „Feld 2“ … von der Wurzel an und liegen 50 mm auseinander.
- An der Wurzel ist die Stirnfläche um die volle V-Form geschrägt (die andere Flügelhälfte ist ja gespiegelt), an einem Knick
  auf beiden Seiten um die halbe Änderung, wie bei einer Gehrung. Beispiel: 2° an der Wurzel, danach 5° ergibt 2° an der
  Wurzel und 1,5° + 1,5° = 3° am Knick. So sind beide Profilschnitte gleich groß.
- `--wurzelueberstand` geht nur ohne V-Form an der Wurzel, sonst entstünde ein Hinterschnitt.
- Stücke unter 40 mm Länge bekommen kein eigenes Feld (Übergang zum Winglet), sondern bleiben beim Nachbarn.
- Urmodell und Kern bleiben ein Körper in Fluglage, mit Knick an denselben Stellen, auch bei `--verlauf spline`.

### Wurzelüberstand und Einsatz

```bash
./formhaelften_freecad.py /pfad/zu/Stella1.FLZ --verlauf spline --wurzelueberstand 20 --einsatz
```

- Im Überstand läuft das Wurzelprofil unverändert weiter, nach -y. Die Kante bei y = 0 ist die Flügelmitte.
- Der Einsatz füllt den Überstand genau aus, ohne Untermaß und ohne Spiel: Dort liegt kein Laminat, es stößt bei y = 0 an
  den Einsatz.
  In ihn kommen die Löcher für Steckungsrohr, Stifte und Kabel: Skizze auf eine ebene Stirnfläche, dann „Tasche“.
- Einsatz, Kern und Urmodell haben dasselbe Koordinatensystem (der Überstand setzt ja 0° V-Form an der Wurzel voraus). Ein Loch an gleicher Stelle x/z fluchtet also.
- Bei erneutem Erzeugen mit `--ueberschreiben` gehen eigene Bearbeitungen verloren (die alte Datei bleibt als `.FCBak`).

### Formteilung für den 3D-Druck

```bash
./formhaelften_freecad.py /pfad/zu/Stella1.FLZ --wurzelueberstand 20 --einsatz --harzrinne --formteilung 200
```

- Geschnitten wird quer zur Flügellängsrichtung, gezählt ab dem Blockende an der Wurzel. Jeder Abschnitt ist ein eigener
  Körper, nummeriert von der Wurzel zur Spitze. Steht er zum Drucken auf der Schnittfläche, ist er höchstens so hoch wie
  angegeben.
- Die Fugen der Oberschale sind um eine halbe Länge gegen die der Unterschale versetzt, ihr erster Abschnitt ist also nur
  halb so lang. Bliebe an der Spitze ein Rest unter 40 mm, teilen sich die letzten beiden Abschnitte ihre Strecke.
- In jeder Fuge sitzen vorn und hinten Löcher für Stifte, 10,5 mm tief je Seite (20 mm lange Stifte), mit dem Durchmesser
  der Passbohrungen. Mit `--passbohrung 0` entfallen sie.
- Passbohrungen, die zu nah an einer Fuge lägen, rücken etwas zur Seite; ihr Abstand kann dadurch etwas größer werden als
  `--bohrabstand`.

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
- `flz2cad/verlauf.py`: Verlauf zwischen den Profilen (Trapez oder Spline), Gehrung an V-Form-Knicken
- `flz2cad/kern.py`: verkleinert ein Profil um die Laminatdicke
- `flz2cad/fc_flaechen.py`: Flächen des Urmodells, gemeinsam für Urmodell, Kern und Formhälften
- `flz2cad/fc_urmodell.py`: Arbeitsskript für Urmodell und Kern, läuft in FreeCAD
- `flz2cad/fc_gemeinsam.py`: gemeinsame Teile der Arbeitsskripte
- `urmodell_freecad.py`: Skript für Urmodell und Kern
- `flz2cad/formrand.py`: Umriss der Formblöcke parallel zu Nasen- und Endleiste, Lage der Fugen
- `flz2cad/fc_formhaelften.py`: Arbeitsskript für die Formhälften, läuft in FreeCAD
- `formhaelften_freecad.py`: Skript für die Formhälften

## Lizenz

MIT, siehe [LICENSE](LICENSE).
