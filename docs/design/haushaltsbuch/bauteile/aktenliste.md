# Aktenliste

Akten als Liste statt als Tabelle: Monogramm, Name mit Aktenzeichen und Status, Restschuld und Zustand. In der Vorschau zusätzlich der Verlauf als Funkenlinie.

Vorschau: [../vorschau/aktenliste.html](../vorschau/aktenliste.html).

## Aufbau

```html
<ul class="fm-liste">
  <li class="fm-zeile">
    <span class="fm-monogramm" aria-hidden="true">BI</span>
    <span class="fm-zeile__name">
      <a class="fm-link" href="#/akten/1">Beispiel Inkasso GmbH</a>
      <span class="fm-klein fm-leise">GK-0001 · Tituliert</span>
    </span>
    <svg class="fm-funke" viewBox="0 0 80 24" aria-hidden="true"><polyline class="fm-d-funke" points="…"/></svg>
    <span class="fm-zeile__betrag">
      <span class="fm-zahl">1.474,86 €</span>
      <span class="fm-etikett fm-etikett--dringend"><!-- Symbol clock -->noch 3 Tage</span>
    </span>
  </li>
</ul>
```

## Regeln

- Das Monogramm sind die Anfangsbuchstaben der ersten zwei Wörter des Gläubigernamens. Alle Monogramme haben dieselbe Farbe; sie unterscheiden durch Buchstaben und sind `aria-hidden`.
- Status und Merkmale heißen wie in `texte.ts`: „Tituliert“, „Ratenplan aktiv“, „Ausgeglichen“.
- Die Restschuld steht rechtsbündig in Tabellenziffern, darunter das Etikett.
- Aktenzeichen werden nicht getrennt (`fm-ungetrennt` aus `stil.css` bleibt).
- Reihenfolge, Filter und was eine Akte in der Liste zeigt, bestimmt das Programm wie heute. Der Entwurf ändert daran nichts.
- Für viele Akten oder zum Vergleichen von Spalten bleibt die Tabelle (`fm-tabelle`). Die Liste ist eine zweite Ansicht, kein Ersatz.

## Funkenlinie

- 80 × 24 px, eine Linie in `--fm-reihe-1`, ohne Achsen und ohne Zeiger; sie zeigt nur die Richtung. Unter 36em Breite entfällt sie.
- Sie braucht die Restschuld früherer Monate. Die gibt es heute nicht (G-04). Ohne Entscheidung hat die Zeile drei Spalten und keine Funkenlinie; die Spaltenangabe in `.fm-zeile` wird dann angepasst.

## Etikett in der Zeile

- Zeigt die nächste Frist der Akte nach der Ampel (G-06) oder den Zustand „Ausgeglichen“.
- Welche Frist die nächste ist und welche Farbe sie hat, liefert das Backend.

## Barrierefreiheit

- `ul` mit `li`; der Name ist der Link zur Akte.
- Die Funkenlinie ist `aria-hidden`: Sie trägt nichts, was nicht auch als Zahl dasteht.
