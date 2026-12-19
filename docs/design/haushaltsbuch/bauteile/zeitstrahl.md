# Zeitstrahl

Termine in zeitlicher Folge an einem senkrechten Faden: Datum, Knoten mit Symbol, Name, Etikett.

Vorschau: [../vorschau/zeitstrahl.html](../vorschau/zeitstrahl.html).

## Wo er passt und wo nicht

- Der Faden sagt: Das Obere kommt vor dem Unteren. Er passt nur, wo die Folge rein zeitlich ist, etwa für die Fristen einer einzelnen Akte.
- Das Widget „Fristen“ im Dashboard ordnet nach Kap. 10: Notfristen oben, sonst nach Fristende, höchstens zehn. Dort steht eine Liste ohne Faden (G-03). Die Vorschau zeigt den Zeitstrahl mit der Überschrift „Fristen“ nur als Beispiel für die Form.

## Aufbau

```html
<ol class="fm-zeitstrahl">
  <li class="fm-zeitstrahl__punkt fm-zeitstrahl__punkt--frist">
    <span class="fm-zeitstrahl__tag">02.01.2027</span>
    <span class="fm-zeitstrahl__spur">
      <span class="fm-zeitstrahl__knoten"><!-- Symbol calendar-clock --></span>
      <span class="fm-zeitstrahl__faden"></span>
    </span>
    <div class="fm-zeitstrahl__inhalt">
      <div class="fm-neben">
        <h3 class="fm-titel-3">Widerspruch gegen Mahnbescheid</h3>
        <span class="fm-etikett fm-etikett--frist"><!-- Symbol calendar-clock -->noch 14 Tage</span>
      </div>
      <p class="fm-klein fm-leise">Muster Versand GmbH · Prozessuale Frist</p>
    </div>
  </li>
</ol>
```

## Stufen

| Klasse am Punkt | Ampel | Symbol |
|---|---|---|
| `fm-zeitstrahl__punkt--dringend` | rot | `clock` |
| `fm-zeitstrahl__punkt--frist` | gelb | `calendar-clock` |
| ohne Zusatz | grün | `flag` |
| `fm-zeitstrahl__punkt--erledigt` | – | `circle-check` |

Die Stufe kommt aus dem Backend (Ampel, Kap. 10), nicht aus einer Regel in der Oberfläche. Zum Wort der Stufe: G-06.

## Regeln

- Fristen heißen wie im Fristenkatalog, die Art wie dort („Notfrist“, „Prozessuale Frist“, „Information“).
- Die Restzeit steht als Wort da, mit dem Wortlaut aus `restTage` in `Ampel.tsx`: „heute“, „noch 1 Tag“, „noch 14 Tage“.
- Die Datumsspalte ist rechtsbündig mit Tabellenziffern, damit die Tage untereinander stehen.
- Der Zeitstrahl rät zu nichts und nennt keine Rechtsfolge.

## Barrierefreiheit

- `ol`, weil die Reihenfolge etwas bedeutet.
- Jeder Knoten trägt ein Symbol, jedes Etikett ein Wort. Farbe allein sagt nichts.
