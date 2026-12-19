# Knopf

Knöpfe in drei Gewichten: Hauptknopf gefüllt, Nebenknopf mit Rahmen in der Aktionsfarbe, leiser Knopf mit grauem Rahmen; dazu der Textknopf ohne Rahmen.

Vorschau: [../vorschau/knopf.html](../vorschau/knopf.html).

## Aufbau

```html
<button type="button" class="fm-knopf fm-knopf--haupt"><!-- Symbol plus -->Akte anlegen</button>
<button type="button" class="fm-knopf fm-knopf--neben">Zahlung erfassen</button>
<button type="button" class="fm-knopf fm-knopf--leise">Abbrechen</button>
<button type="button" class="fm-knopf">Mehr anzeigen<!-- Symbol chevron-right --></button>
<button type="button" class="fm-knopf fm-knopf--leise fm-knopf--klein"><!-- Symbol pencil -->Bearbeiten</button>
```

Ein Link, der wie ein Knopf aussieht, trägt dieselben Klassen an `a`.

## Wann

| Klasse | Wofür |
|---|---|
| `fm-knopf--haupt` | Die eine Handlung, um die es in der Karte oder im Formular geht. Höchstens einer |
| `fm-knopf--neben` | Eine zweite, gleichrangige Handlung |
| `fm-knopf--leise` | Abbrechen, Zurück, Bearbeiten, Löschen |
| `fm-knopf` allein | „Mehr anzeigen“ und Ähnliches im Textfluss |
| `fm-knopf--klein` | Zusatz für Listen- und Tabellenzeilen, 32 px hoch |

## Regeln

- Die Beschriftung nennt die Handlung: „Zahlung erfassen“, nicht „OK“.
- Ein Symbol steht vor dem Wort, wenn es die Handlung zeigt (Plus), dahinter, wenn es weiterführt (Pfeil).
- Höhe `--fm-ziel` (44 px), klein `--fm-ziel-klein` (32 px).
- Löschen ist ein leiser Knopf mit Rückfrage, kein roter.
- Ein gesperrter Knopf (`disabled`) sagt in der Nähe, warum er gesperrt ist.

## Zustände

- Zeiger darüber: etwas dunkler (`filter: brightness(0.94)`).
- Fokus: Ring, 3 px in `--fm-fokus`, 2 px Abstand.
- Gesperrt: 45 % Deckkraft, Zeiger `not-allowed`.

## Barrierefreiheit

- `button` für Handlungen, `a` für Wege. `type="button"` oder `type="submit"` steht immer da.
- Ein Knopf ohne sichtbares Wort ist nicht vorgesehen.
