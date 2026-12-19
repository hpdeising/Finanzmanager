# Etikett, Karte, Tabelle und Hilfsklassen

Kleine Bauteile ohne eigene Vorschau. Sie kommen in fast jeder anderen Vorschau vor.

## Etikett

Ein kurzes Wort mit Symbol in einer Pille. Löst `kern-badge` ab.

```html
<span class="fm-etikett fm-etikett--frist"><!-- Symbol calendar-clock -->noch 14 Tage</span>
```

| Klasse | Farbe | Wofür |
|---|---|---|
| `fm-etikett` | grau | Neutrale Angabe, Stand ohne Dringlichkeit |
| `fm-etikett--frist` | Bernstein | Frist, Warnung; gelbe Stufe der Ampel |
| `fm-etikett--dringend` | Koralle | Rote Stufe der Ampel, Fehlerzustand |
| `fm-etikett--erledigt` | Blau | Erledigt, ausgeglichen |

- Das Wort trägt die Bedeutung; die Farbe unterstützt sie nur.
- Zur Ampel und zum Wort „Grün“: [../fachkonzept-abgleich.md](../fachkonzept-abgleich.md), G-06.
- Ein Etikett bricht nicht um. Wo es umbrechen muss (heute `fm-badge-umbruch` im Widget „Raten“), hebt eine Zusatzklasse das auf.

## Karte

```html
<section class="fm-karte" aria-labelledby="k-titel">
  <h2 class="fm-titel-2" id="k-titel">Restschuld</h2>
  …
</section>
```

- Eine Frage je Karte: eine Überschrift, höchstens eine Kennzahl (`fm-kennzahl`), höchstens ein Hauptknopf.
- Fläche `--fm-flaeche`, Haarlinie `--fm-linie`, Radius `--fm-radius-gross`, Schatten `--fm-schatten-1`, Innenabstand `--fm-abstand-5`.
- Karten stehen in `fm-kacheln`; eine breite Karte trägt zusätzlich `fm-breit` und nimmt zwei Spalten.
- Karten werden nicht geschachtelt.

## Tabelle

```html
<table class="fm-tabelle">
  <caption class="fm-nur-vorlesen">Restschuld je Akte</caption>
  <thead><tr><th scope="col">Akte</th><th scope="col" class="fm-rechts">Restschuld</th></tr></thead>
  <tbody><tr><th scope="row">GK-0001</th><td class="fm-rechts">1.474,86 €</td></tr></tbody>
</table>
```

- Zahlen rechtsbündig (`fm-rechts`), Tabellenziffern hat die ganze Tabelle.
- Kopfzellen mit `scope`, eine `caption` je Tabelle; sie darf sichtbar sein (`fm-titel-3`) oder nur vorgelesen werden.
- Breite Tabellen stehen in einem Rahmen, der waagerecht rollt (Lücke `fm-tabelle-rahmen` in [../umsetzung.md](../umsetzung.md)).

## Als Tabelle

Unter jedem Diagramm:

```html
<details class="fm-als-tabelle">
  <summary>Als Tabelle</summary>
  <table class="fm-tabelle">…</table>
</details>
```

Die Tabelle zeigt dieselben Werte wie das Bild, nicht gerundet und nicht gekürzt.

## Fortschrittsbalken

```html
<span class="fm-balken" role="img" aria-label="23 Prozent gezahlt"><span class="fm-balken__stand" style="width:23%"></span></span>
```

- Füllung `--fm-geschafft` auf `--fm-bahn`, 10 px hoch.
- Die Zahl steht daneben als Text. Sie kommt aus dem Backend (Kap. 10: in ganzen Prozent abgeschnitten).
- `bauteile.css` enthält dazu die Klasse `fm-balken__stand`; die Breite setzt die Komponente.

## Hilfsklassen

| Klasse | Wirkung |
|---|---|
| `fm-stapel`, `fm-stapel--eng`, `fm-stapel--weit` | Untereinander mit `--fm-abstand-4`, `-1`, `-6` |
| `fm-neben`, `fm-neben--auseinander` | Nebeneinander, umbrechend; auseinander an beide Ränder |
| `fm-kacheln`, `fm-breit` | Raster der Karten, Spalten ab 19rem |
| `fm-text-block` | Höchstens `--fm-lesebreite` breit |
| `fm-zahl` | Tabellenziffern |
| `fm-leise` | `--fm-text-leise` |
| `fm-link` | Link in `--fm-aktion`, unterstrichen |
| `fm-nur-vorlesen` | Unsichtbar, für Screenreader |
| `fm-symbol`, `fm-symbol--gross` | 20 px, 24 px |
| `fm-monogramm` | Kreis mit zwei Buchstaben |
