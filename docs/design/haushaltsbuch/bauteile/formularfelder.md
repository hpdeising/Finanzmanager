# Formularfelder

Felder mit sichtbarer Beschriftung, vollem Rahmen und 44 px Höhe: Eingabe, Auswahl, Datum, Kästchen und Radioknopf.

Vorschau: [../vorschau/formularfelder.html](../vorschau/formularfelder.html). Die Felder dort sind Beispiele für die Formen, kein Formular des Programms.

## Aufbau

```html
<form class="fm-stapel">
  <div class="fm-formular">
    <div class="fm-feld">
      <label class="fm-feld__name" for="z-betrag">Betrag in Euro</label>
      <input class="fm-eingabe fm-eingabe--zahl" id="z-betrag" inputmode="decimal">
    </div>
    <div class="fm-feld">
      <label class="fm-feld__name" for="x-art">Art <span class="fm-feld__zusatz">(optional)</span></label>
      <select class="fm-auswahl" id="x-art" aria-describedby="x-art-hilfe">…</select>
      <span class="fm-feld__hilfe" id="x-art-hilfe">…</span>
    </div>
  </div>
  <label class="fm-haken"><input type="checkbox"><span>Absender merken</span></label>
  <div class="fm-neben">
    <button type="submit" class="fm-knopf fm-knopf--haupt">Zahlung erfassen</button>
    <button type="button" class="fm-knopf fm-knopf--leise">Abbrechen</button>
  </div>
</form>
```

## Zustände

**Fehler am Feld:**

```html
<input class="fm-eingabe fm-eingabe--zahl" id="z-betrag" aria-invalid="true" aria-describedby="z-betrag-fehler">
<span class="fm-feld__fehler" id="z-betrag-fehler"><!-- Symbol circle-alert -->Ungültig, etwa 1.234,56</span>
```

- Rahmen in `--fm-fehler`, 2 px stark; darunter Symbol und Text.
- Der Fehler steht am Feld und nennt ein gültiges Beispiel. Eine Meldung über dem Formular kommt nur dazu, wenn der Fehler zu keinem Feld gehört.

**Fokus:** Ring in `--fm-fokus`.

## Regeln

- Jedes Feld hat ein sichtbares `label`. Kein Platzhalter als Ersatz.
- Einheit und Format stehen in der Beschriftung: „Betrag in Euro“.
- Freiwillige Felder tragen `<span class="fm-feld__zusatz">(optional)</span>`.
- Mehrere Felder stehen in `fm-formular`: Spalten ab 14rem, Lücken `--fm-abstand-4` und `--fm-abstand-5`.
- Beträge sind rechtsbündig mit Tabellenziffern (`fm-eingabe--zahl`).
- Die Knöpfe stehen unter den Feldern, Hauptknopf zuerst.
- Die Umstellung ändert kein Formular: Felder, Reihenfolge, Pflichtangaben und Texte bleiben (G-08).

## Barrierefreiheit

- Hilfe und Fehler sind über `aria-describedby` mit dem Feld verknüpft.
- Kästchen, Radioknopf, Auswahl und Datum sind die nativen Elemente; `fm-haken` gibt Kästchen und Radioknopf 20 px Größe in einer 44 px hohen Zeile.
- Mehrere zusammengehörige Kästchen oder Radioknöpfe stehen in `fieldset` mit `legend` (Lücke `fm-gruppe` in [../umsetzung.md](../umsetzung.md)).

## Daten

- Beträge gibt der Nutzer als Text ein; geprüft und gerechnet wird im Backend. Die Oberfläche wandelt keinen Betrag in eine Gleitkommazahl.
