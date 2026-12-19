# Schrittfolge

Geführte Erfassung in wenigen Schritten: oben die Schritte mit Nummer und Namen, darunter eine Frage je Schritt.

Vorschau: [../vorschau/schrittfolge.html](../vorschau/schrittfolge.html). Braucht je Formular die Entscheidung G-08; die Umstellung auf das Haushaltsbuch führt keine Schrittfolge ein.

## Aufbau

```html
<section class="fm-karte" aria-labelledby="sch-titel">
  <ol class="fm-schritte">
    <li class="fm-schritt fm-schritt--fertig">
      <span class="fm-schritt__nummer"><!-- Symbol check --></span>
      <span>Gläubiger<span class="fm-nur-vorlesen"> (erledigt)</span></span>
    </li>
    <li class="fm-schritt" aria-current="step"><span class="fm-schritt__nummer">2</span><span>Forderung</span></li>
    <li class="fm-schritt"><span class="fm-schritt__nummer">3</span><span>Zinsen</span></li>
  </ol>
  <h2 class="fm-titel-2" id="sch-titel">Wie hoch ist die Forderung?</h2>
  <div class="fm-feld">…</div>
  <div class="fm-neben fm-neben--auseinander">
    <button type="button" class="fm-knopf fm-knopf--leise">Zurück</button>
    <button type="button" class="fm-knopf fm-knopf--haupt">Weiter<!-- Symbol arrow-right --></button>
  </div>
</section>
```

## Wann

Für ein Formular mit vielen Feldern, das sich in drei bis fünf Fragen teilen lässt. Was mit wenigen Feldern auskommt, bleibt ein Formular.

## Regeln

- Der aktuelle Schritt trägt `aria-current="step"`, erledigte `fm-schritt--fertig` mit Haken und dem vorgelesenen Zusatz „(erledigt)“.
- Je Schritt eine Überschrift als `fm-titel-2` und die Felder dazu.
- „Zurück“ ist ein leiser Knopf links, „Weiter“ der Hauptknopf rechts.
- Der letzte Schritt zeigt alle Angaben, bevor etwas gespeichert wird. Gespeichert wird einmal, am Ende.
- Zurück verliert nichts.
- Eine Schrittfolge ändert keine Felder, keine Pflichtangaben und keinen Text des Formulars, das sie ablöst. Die Namen der Schritte und die Überschriften sind neue Texte; ihren Wortlaut entscheidet der Maintainer.
- Die Schritte und Texte in der Vorschau sind erfunden.

## Barrierefreiheit

- Die Schritte sind eine `ol`. Sie sind keine Knöpfe; gewechselt wird mit „Zurück“ und „Weiter“.
- Beim Wechsel geht der Fokus auf die Überschrift des neuen Schritts.
- Fehler stehen am Feld; „Weiter“ bleibt bedienbar und führt zum ersten Fehler.
