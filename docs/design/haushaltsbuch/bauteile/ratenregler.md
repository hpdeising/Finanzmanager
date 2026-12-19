# Ratenregler

Ein Regler für die Monatsrate, der sofort zeigt, was sich ändert.

Vorschau: [../vorschau/ratenregler.html](../vorschau/ratenregler.html).

**Nicht umsetzen ohne Entscheidung G-05.** Das Fachkonzept kennt den Regler nicht. Das Skript der Vorschau rechnet im Browser, mit Gleitkommazahlen und ohne Zinsen und Kosten; es dient nur der Anschauung und wird nicht übernommen. Soll es den Regler geben, rechnet das Backend nach dem Fachkonzept.

## Aufbau

```html
<section class="fm-karte" aria-labelledby="r-titel">
  <h2 class="fm-titel-2" id="r-titel">…</h2>
  <div class="fm-feld">
    <label class="fm-feld__name" for="r-rate">Monatliche Rate</label>
    <input class="fm-regler" id="r-rate" type="range" min="30" max="300" step="10" value="90">
    <div class="fm-neben fm-neben--auseinander fm-klein fm-leise"><span>30 €</span><span>300 €</span></div>
  </div>
  <div class="fm-stapel fm-stapel--eng" aria-live="polite">
    <p class="fm-kennzahl-klein">90 € im Monat</p>
    <p>…</p>
    <p class="fm-klein fm-leise">…</p>
  </div>
</section>
```

## Regeln für die Form

- Der Regler ist ein natives `<input type="range">` mit sichtbarer Beschriftung; er geht mit den Pfeiltasten.
- Das Ergebnis steht als Satz da, die Rate in `fm-kennzahl-klein`. Der Bereich ist `aria-live="polite"`.
- Darunter steht immer, was das Ergebnis nicht berücksichtigt.
- Der Regler ändert nichts an den Daten.
- Kein Lob für hohe Raten, keine Warnung bei niedrigen. Der Regler urteilt nicht.

## Was vor einer Umsetzung zu klären ist

- Was gerechnet wird und nach welcher Regel: Zinsen, Kosten, Anrechnung, Satzwechsel.
- Was der Regler zeigt, wenn die Rate den Zinszuwachs nicht deckt (Kap. 5.3). Ein Ende gibt es dann nicht.
- Ob der Regler einen Hinweis braucht. Das Fachkonzept hält bei V-02 fest, dass Angebot und Raten die Forderung anerkennen und die Verjährung neu beginnen lassen.
- Wortlaut aller Texte.
