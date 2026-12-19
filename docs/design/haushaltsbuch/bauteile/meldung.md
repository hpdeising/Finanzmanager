# Meldung

Rückmeldung in vier Arten, jede mit Symbol und Wort: Hinweis, Erledigt, Achtung, Fehler. Dazu das Fristbanner über die volle Breite.

Vorschau: [../vorschau/meldung.html](../vorschau/meldung.html). Löst `kern-alert` in `frontend/src/kern/Meldung.tsx` ab.

## Aufbau

```html
<div class="fm-meldung fm-meldung--erledigt" role="status">
  <!-- Symbol circle-check -->
  <div class="fm-stapel fm-stapel--eng">
    <p class="fm-meldung__titel">Erledigt</p>
    <p>…</p>
  </div>
</div>
```

## Arten

Die vier Arten und ihre Titel gibt es heute schon in `Meldung.tsx`:

| Art im Code | Titel | Klasse | Symbol | Rolle |
|---|---|---|---|---|
| `info` | Hinweis | `fm-meldung` | `info` | `status` |
| `success` | Erledigt | `fm-meldung fm-meldung--erledigt` | `circle-check` | `status` |
| `warning` | Achtung | `fm-meldung fm-meldung--frist` | `triangle-alert` | `status` |
| `danger` | Fehler | `fm-meldung fm-meldung--fehler` | `circle-alert` | `alert` |

Die Klasse heißt `--frist`, weil Bernstein die Farbe der Fristen und Warnungen ist; sie gilt für jede Meldung der Art „Achtung“.

## Regeln

- Farbe, Symbol und Wort sagen dasselbe; keines steht allein.
- Rand 2 px in der Farbe der Art, Fläche in der zarten Stufe, Text in `--fm-text`.
- Höchstens `--fm-lesebreite` breit.
- Der Wortlaut kommt aus dem Code und dem Fachkonzept.

## Fristbanner

```html
<div class="fm-meldung fm-meldung--frist fm-meldung--banner" role="status">
  <!-- Symbol clock -->
  <div class="fm-stapel fm-stapel--eng">
    <p class="fm-meldung__titel">Noch 3 Tage: Einspruch gegen Vollstreckungsbescheid</p>
    <p>Notfrist, endet am 22.12.2026 · Beispiel Inkasso GmbH, GK-0001</p>
  </div>
  <a class="fm-knopf fm-knopf--haupt" href="#/akten/1">Zur Akte<!-- Symbol arrow-right --></a>
</div>
```

- Das Banner gibt es im Fachkonzept nicht; es braucht die Entscheidung G-03 und wäre ein Widget des Moduls Verbindlichkeiten, nicht Teil des Dashboard-Rahmens.
- Es stünde einmal, oben auf der Übersicht, und nennt die Frist, die im Widget „Fristen“ an erster Stelle steht: Name wie im Fristenkatalog, Ende, Gläubiger, Aktenzeichen, ein Knopf zur Akte.
- Die Farbe folgt der Ampel dieser Frist: rot `fm-meldung--fehler`, gelb `fm-meldung--frist`, grün ohne Zusatz (G-06).
- Es rät zu nichts.

## Barrierefreiheit

- `role="alert"` nur bei Fehlern, sonst `role="status"`.
- Das Symbol ist `aria-hidden`; die Art steht als Wort im Titel.
