# Seitenleiste

Die Hauptnavigation als Leiste am linken Rand: Wortmarke, die Bereiche mit Symbol und Wort, unten Haushalt, Zugang, Abmelden und die Angaben, die heute im Fuß stehen.

Vorschau: [../vorschau/seitenleiste.html](../vorschau/seitenleiste.html). Löst Kopf und Fuß aus `Rahmen.tsx` ab (G-07).

## Aufbau

```html
<div class="fm-grundflaeche">
  <div class="fm-app">
    <nav class="fm-leiste" aria-label="Hauptnavigation">
      <a class="fm-leiste__marke" href="#/">
        <span class="fm-leiste__zeichen"><!-- Symbol wallet --></span>Finanzmanager
      </a>
      <ul class="fm-leiste__liste">
        <li><a class="fm-leiste__eintrag" href="#/" aria-current="page"><!-- Symbol --><span>Übersicht</span></a></li>
        <li><a class="fm-leiste__eintrag" href="#/akten"><!-- Symbol --><span>Akten</span></a></li>
      </ul>
      <div class="fm-leiste__fuss">
        <a class="fm-leiste__eintrag" href="#/haushalt"><!-- Symbol --><span>Haushalt</span></a>
        <button type="button" class="fm-leiste__eintrag fm-leiste__knopf"><!-- Symbol --><span>Abmelden</span></button>
        <p class="fm-klein fm-leise fm-leiste__angaben">…</p>
      </div>
    </nav>
    <main class="fm-inhalt" id="inhalt">…</main>
  </div>
</div>
```

## Einträge

Wie heute in `Rahmen.tsx`, mit denselben Bedingungen:

| Eintrag | Ziel | Symbol | Sichtbar |
|---|---|---|---|
| Übersicht | `#/` | `house` | angemeldet, nicht eingeschränkt |
| Akten | `#/akten` | `folder-open` | angemeldet, nicht eingeschränkt |
| Import | `#/importe` | `upload` | angemeldet, nicht eingeschränkt |
| Liquidität | `#/liquiditaet` | `piggy-bank` | angemeldet, nicht eingeschränkt |
| Haushalt | `#/haushalt` | `settings` | angemeldet, nicht eingeschränkt |
| Zugang | `#/zugang` | `user` | angemeldet, nicht eingeschränkt |
| Abmelden | Knopf | `log-out` | angemeldet |

Unten stehen „Angemeldet als …“, die Version, die Lizenz und die Links „Quellcode dieser Version“ und „Lizenzen“, mit dem Wortlaut aus `Rahmen.tsx`.

## Regeln

- Jeder Eintrag ist `--fm-ziel` hoch (44 px) und trägt Symbol und Wort, nie nur das Symbol.
- Der aktuelle Eintrag trägt `aria-current="page"`; er bekommt `--fm-aktion-flaeche` und `--fm-aktion`.
- Eine Zahl am Eintrag (`fm-etikett fm-leiste__zahl`) ist möglich, etwa die Zahl der Akten. Sie kommt aus dem Backend und braucht einen Namen für Screenreader.
- Abmelden ist ein `button`, kein Link.
- Wer nicht angemeldet ist, sieht nur die Wortmarke und die Angaben unten.
- Der Link zum Quellcode der laufenden Version bleibt in jeder Lage sichtbar (AGPL-3.0 § 13).
- Höchstens sechs Bereiche in der Liste. Ein neues Modul bekommt einen Eintrag; wird es mehr, braucht die Leiste Gruppen.

## Barrierefreiheit

- `nav` mit `aria-label="Hauptnavigation"`, der Inhalt in `main`.
- Vor der Leiste steht ein Sprunglink zum Inhalt, sichtbar bei Fokus. Den gibt es heute nicht; mit einer Leiste vor dem Inhalt wird er nötig (WCAG 2.4.1). Der Wortlaut ist ein neuer Text, den der Maintainer entscheidet; Vorschlag: „Zum Inhalt“. Klasse: Lücke `fm-sprunglink` in [../umsetzung.md](../umsetzung.md).
- Reihenfolge im Quelltext: Leiste, dann Inhalt.

## Offen

- Schmale Fenster: Vorgabe in [../fachkonzept-abgleich.md](../fachkonzept-abgleich.md), G-07. Eine Vorschau dafür fehlt.
- Die Vorschau zeigt „Version 0.1.0“ als Beispiel; die Version kommt aus `/api/info`.
