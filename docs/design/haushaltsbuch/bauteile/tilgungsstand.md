# Tilgungsstand

Wie viel gezahlt ist und woraus der Rest besteht: ein Fortschrittsring und ein gestapelter Balken mit Legende.

Vorschau: [../vorschau/tilgungsstand.html](../vorschau/tilgungsstand.html).

Die Karte hat zwei Teile mit verschiedener Reife:

- **Zusammensetzung** (Balken mit Legende): entspricht dem Widget „Restschuld“ aus Kap. 10 (Summe, aufgeteilt in Hauptforderung, Zinsen, Kosten). Umsetzbar nach G-03.
- **Ring** („23 % geschafft“): in der Vorschau über alle Akten. Diese Zahl gibt es im Fachkonzept nicht (G-09). Ohne Entscheidung steht der Ring nur dort, wo es um eine Akte geht.

## Aufbau

```html
<div class="fm-ring" role="img" aria-label="23 Prozent gezahlt">
  <svg viewBox="0 0 128 128">
    <circle class="fm-ring__bahn" cx="64" cy="64" r="54" stroke-width="12"/>
    <circle class="fm-ring__stand" cx="64" cy="64" r="54" stroke-width="12" stroke-dasharray="78.0 339.3"/>
  </svg>
  <div class="fm-ring__mitte"><span class="fm-kennzahl-klein">23 %</span><span class="fm-klein fm-leise">geschafft</span></div>
</div>

<div class="fm-anteile" role="img" aria-label="Zusammensetzung der Restschuld: …">
  <span class="fm-anteile__teil fm-farbe-1" style="flex:1234.56"></span>
  <span class="fm-anteile__teil fm-farbe-2" style="flex:87.10"></span>
  <span class="fm-anteile__teil fm-farbe-3" style="flex:153.20"></span>
</div>
<dl class="fm-legende">
  <dt><span class="fm-legende__farbe fm-farbe-1"></span><span>Hauptforderung</span></dt><dd>1.234,56 €</dd>
  …
</dl>
```

## Regeln für den Ring

- Füllung `--fm-geschafft` auf `--fm-bahn`, Strich 12 von 128, runde Enden. In der Mitte die Zahl (`fm-kennzahl-klein`) und ein Wort.
- Der Umfang bei Radius 54 ist 339,3; die Länge der Füllung ist Anteil × Umfang (`stroke-dasharray`).
- Der Anteil kommt aus dem Backend, wie in Kap. 10 definiert: Anteil des Gezahlten an Gezahltem und Restschuld, in ganzen Prozent abgeschnitten.
- Daneben steht der Satz mit den Beträgen.

## Regeln für die Zusammensetzung

- Der Balken ist 16 px hoch, die Teile trennt eine 2 px breite Fuge; kein Rand um die Teile.
- Farben folgen dem Teil, nie seiner Größe: Hauptforderung `--fm-reihe-1`, Zinsen `--fm-reihe-2`, Kosten `--fm-reihe-3`. Feste Reihenfolge.
- Die Legende nennt jeden Teil mit Farbfeld, Namen und Betrag in `--fm-text`.
- Der Zeiger auf einem Teil zeigt Namen und Betrag. Er ist Zugabe: Alles steht auch in der Legende.
- Mehr als drei Teile gibt es nicht.
- Unter dem Balken steht die Tabelle des Widgets (`fm-als-tabelle`).

## Daten

- Die Breite eines Teils ist ein Verhältnis für die Darstellung (`flex`), kein Geldbetrag. Am saubersten liefert das Backend das Verhältnis mit; ob die Oberfläche es aus den Beträgen bilden darf, entscheidet der Maintainer. Angezeigt wird immer die Zeichenkette aus der API.
- Anteile in Prozent zeigt die Oberfläche nur, wenn das Backend sie liefert. Die Prozentangaben im Zeiger der Vorschau sind erfunden.
- Ist ein Teil 0,00 €, entfällt sein Segment; in der Legende bleibt er stehen.

## Barrierefreiheit

- Ring und Balken tragen `role="img"` mit einem `aria-label`, das die Zahlen nennt.
- Die Legende ist eine `dl`; sie ist die Textfassung des Balkens.
