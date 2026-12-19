# Verlaufskarte

Eine Kennzahl mit ihrem Verlauf: die Zahl groß, darunter als Linie über die Zeit, darunter dieselben Zahlen als Tabelle.

Vorschau: [../vorschau/verlaufskarte.html](../vorschau/verlaufskarte.html).

**Nicht umsetzen ohne Entscheidung G-04.** Die Restschuld zu früheren Stichtagen gibt es weder im Fachkonzept noch in der API. Die Zahlen der Vorschau sind erfunden.

## Aufbau

```html
<section class="fm-karte" aria-labelledby="v-titel">
  <div class="fm-neben fm-neben--auseinander">
    <div class="fm-stapel fm-stapel--eng">
      <h2 class="fm-titel-2" id="v-titel">Restschuld</h2>
      <p class="fm-kennzahl">1.474,86 €</p>
      <p class="fm-klein fm-leise">über alle Akten, Stand heute</p>
    </div>
  </div>
  <div class="fm-diagramm">
    <svg viewBox="0 0 640 224" role="img" aria-label="…">
      <line class="fm-d-raster" …/><text class="fm-d-achse" …>1.400</text>
      <polygon class="fm-d-waesche" points="…"/>
      <polyline class="fm-d-linie" points="…"/>
      <line class="fm-d-lot" …/><circle class="fm-d-punkt" r="5" …/>
      <text class="fm-d-wert" …>1.474,86 €</text>
    </svg>
    <div class="fm-blase" hidden></div>
  </div>
  <details class="fm-als-tabelle"><summary>Als Tabelle</summary><table class="fm-tabelle">…</table></details>
</section>
```

## Regeln für das Diagramm

- Eine Reihe, eine Farbe: Linie 2 px in `--fm-reihe-1`, darunter dieselbe Farbe mit 10 % Deckkraft, Endpunkt mit Ring in `--fm-flaeche`.
- Zeichenfläche 640 × 224; Platz links 56 für die Achse, unten 32 für die Monate.
- Beschriftet ist nur der letzte Wert. Alle anderen zeigt der Zeiger: senkrechtes Lot, Punkt und Blase mit Monat und Betrag.
- Raster als Haarlinie in `--fm-raster`, Achsentext in `fm-achse` und `--fm-text-leise`. Text trägt nie die Farbe der Reihe.
- Die Achse darf oberhalb von null beginnen; sie zeigt runde Werte.
- Unter dem Diagramm steht „Als Tabelle“ mit denselben Zahlen.
- Das `aria-label` des Bildes beschreibt den Verlauf in einem Satz.

## Nicht

- Keine zweite Achse, keine zweite Kennzahl in derselben Karte.
- Die Linie wird nicht rot, wenn die Schuld steigt.
- Keine Glättung: Die Linie verbindet die Werte gerade.
- Kein Wert, den das Backend nicht geliefert hat. Die Oberfläche rechnet keinen Verlauf zurück.

## Barrierefreiheit

- Der Zeiger folgt Maus und Finger. Mit der Tastatur ist die Tabelle der Weg zu jedem Wert.
- Die Blase ist `pointer-events: none` und verdeckt keinen Knopf.
