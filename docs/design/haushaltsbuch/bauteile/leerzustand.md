# Leerzustand

Eine leere Liste als Karte mit Illustration: was hier stehen wird, und der Knopf, der es anlegt.

Vorschau: [../vorschau/leerzustand.html](../vorschau/leerzustand.html).

## Aufbau

```html
<section class="fm-karte fm-leer" aria-labelledby="l-titel">
  <svg class="fm-leer__bild" viewBox="0 0 160 128" role="img" aria-label="Leerer Aktenstapel">…</svg>
  <h2 class="fm-titel-2" id="l-titel">Noch keine Akte</h2>
  <p>…</p>
  <button type="button" class="fm-knopf fm-knopf--haupt"><!-- Symbol plus -->Erste Akte anlegen</button>
</section>
```

## Illustrationen

Drei Zeichnungen unter [../illustrationen/](../illustrationen/), 160 × 128, eigens für den Finanzmanager gezeichnet:

| Datei | Wofür | Alternativtext |
|---|---|---|
| `leere-akten.svg` | Noch keine Akte, keine Zahlung, kein Eintrag | Leerer Aktenstapel |
| `import.svg` | Noch nichts importiert | Blatt, das in einen Ordner fällt |
| `alles-erledigt.svg` | Alle Akten ausgeglichen oder keine Frist offen | Vollständiger Fortschrittsring mit Haken |

- Die Dateien tragen feste Farbwerte aus den Skalen des hellen Themas. In der Oberfläche steht dieselbe Zeichnung als Inline-SVG; die Farbwerte werden dort durch die Variablen der Skalen ersetzt (`#2877d3` wird `var(--fm-blau-500)`, die Zuordnung steht in [../gestaltung.md](../gestaltung.md) unter „Skalen“).
- Illustrationen sind die einzige Stelle, die Skalen statt benannter Farben verwendet. Sie sehen in beiden Themen gleich aus.
- Neue Illustrationen bleiben in diesem Stil: wenige flache Formen mit runden Ecken, höchstens drei Farbtöne und ein Akzent, keine Gesichter.

## Regeln

- Eine Überschrift, die den Zustand nennt; ein, zwei Sätze, die den Begriff erklären; genau ein Hauptknopf.
- Die Illustration ist 160 px breit und trägt einen Alternativtext.
- Kein Leerzustand, wenn das Laden fehlgeschlagen ist. Das ist eine Meldung der Art Fehler.
- Nur in Leerzuständen und im letzten Schritt einer Schrittfolge. Nie als Schmuck neben Zahlen.
- Die Texte, die es für leere Listen schon gibt (etwa „Noch keine Akte. Lege unten die erste an.“), bleiben. Der Satz in der Vorschau ist ein Beispiel.
