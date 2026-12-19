# Übersicht

Die Übersicht als ganze Seite: Seitenleiste, Titel, darunter Karten im Raster.

Vorschau: [../vorschau/uebersicht.html](../vorschau/uebersicht.html), am besten bei 1280 px Breite.

Die Vorschau zeigt, wie Karten zusammenstehen. Sie ist kein Abbild des Dashboards: Welche Widgets es gibt, in welcher Reihenfolge und mit welchem Inhalt, steht im Fachkonzept, Kap. 10, und kommt zur Laufzeit aus dem Register der Widgets (`/api/dashboard`).

## Was in der Vorschau steht und was davon gilt

| Teil der Vorschau | Stand |
|---|---|
| Seitenleiste, Titel, Raster aus Karten | Schritt 3 |
| Satz zur Lage unter dem Titel | neu, G-03 |
| Fristbanner | neu, G-03 |
| Karte „Restschuld“ mit Verlauf | neu, G-04 |
| Karte „Stand der Tilgung“: Ring | neu, G-09 |
| Karte „Stand der Tilgung“: Zusammensetzung | Widget „Restschuld“, G-03 |
| Karte mit Regler | neu, G-05 |
| Karte „Akten“ | Liste nach [aktenliste.md](aktenliste.md); ein Widget „Akten“ gibt es in Kap. 10 nicht |

Die Widgets Fristen, Raten, Zinszuwachs, Status, Nachwirkung, Sicherung, Wiedervorlagen und Liquidität fehlen in der Vorschau. Sie bleiben. Wie sie aussehen können, steht in [../fachkonzept-abgleich.md](../fachkonzept-abgleich.md) unter G-03.

## Aufbau

```html
<div class="fm-grundflaeche">
  <div class="fm-app">
    <nav class="fm-leiste" aria-label="Hauptnavigation">…</nav>
    <main class="fm-inhalt fm-stapel fm-stapel--weit" id="inhalt">
      <div class="fm-stapel fm-stapel--eng">
        <h1 class="fm-titel-1">Übersicht</h1>
      </div>
      <div class="fm-kacheln">
        <section class="fm-karte fm-breit" aria-labelledby="…">…</section>
        <section class="fm-karte" aria-labelledby="…">…</section>
      </div>
    </main>
  </div>
</div>
```

## Regeln

- Jedes Widget ist eine Karte (`fm-karte`) mit seinem Titel als `fm-titel-2`.
- Das Raster ist `fm-kacheln`: Spalten ab 19rem, Lücke `--fm-abstand-5`. Ein Widget mit breiter Tabelle trägt `fm-breit`.
- Die Reihenfolge kommt aus dem Register. Der Dashboard-Rahmen im Kern kennt kein Modul und stellt kein Widget eines Moduls nach vorn.
- Was man tun muss, steht über dem, was man wissen will. Das ist eine Frage der Reihenfolge im Register, nicht des Rahmens.
- Der Inhaltsbereich ist höchstens `--fm-inhalt` breit (G-11).
- Ein Widget, das nicht lädt, zeigt eine Meldung der Art Fehler in seiner Karte. Die anderen bleiben stehen.
