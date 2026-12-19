# Haushaltsbuch – Symbole

28 Strichsymbole aus Lucide (ISC-Lizenz; einige Zeichnungen stammen aus Feather und stehen unter MIT), 24 × 24, Strichstärke 2, runde Enden. 22 davon stecken als Inline-SVG in den Vorschauen, mit den Zeichnungen aus `lucide-static` 1.94.0; der Lizenztext liegt unter [lizenzen/lucide/](lizenzen/lucide/). Die übrigen sechs (`chart-line`, `file-text`, `landmark`, `search`, `sliders-horizontal`, `x`) sind vorgesehen, aber in keiner Vorschau gezeichnet.

`arrow-right`, `calendar-clock`, `chart-line`, `check`, `chevron-right`, `circle-alert`, `circle-check`, `clock`, `file-text`, `flag`, `folder-open`, `house`, `info`, `landmark`, `log-out`, `pencil`, `piggy-bank`, `plus`, `search`, `settings`, `sliders-horizontal`, `trash-2`, `trending-down`, `triangle-alert`, `upload`, `user`, `wallet`, `x`

## Einbinden

```html
<svg class="fm-symbol" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
     stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">…</svg>
```

- `stroke="currentColor"`: Das Symbol nimmt die Farbe des Textes daneben.
- Größe `--fm-symbol` (20 px), in Meldungen `fm-symbol--gross` (24 px), im Etikett 16 px.
- Woher die Zeichnungen im Programm kommen, entscheidet G-10 in [fachkonzept-abgleich.md](fachkonzept-abgleich.md).

## Feste Bedeutungen

Ein Symbol mit fester Bedeutung wird für nichts anderes verwendet.

| Symbol | Bedeutung |
|---|---|
| `info` | Meldung „Hinweis“ |
| `circle-check` | Meldung „Erledigt“, Etikett „erledigt“ |
| `triangle-alert` | Meldung „Achtung“ |
| `circle-alert` | Meldung „Fehler“, Fehler am Feld |
| `clock` | Rote Stufe der Ampel |
| `calendar-clock` | Gelbe Stufe der Ampel |
| `flag` | Grüne Stufe der Ampel, spätes Datum |
| `check` | Erledigter Schritt |
| `wallet` | Wortmarke |

## Navigation

| Symbol | Eintrag |
|---|---|
| `house` | Übersicht |
| `folder-open` | Akten |
| `upload` | Import |
| `piggy-bank` | Liquidität |
| `settings` | Haushalt |
| `user` | Zugang |
| `log-out` | Abmelden |

## Handlungen und Übriges

| Symbol | Wofür |
|---|---|
| `plus` | Anlegen |
| `pencil` | Bearbeiten |
| `trash-2` | Löschen |
| `x` | Schließen |
| `search` | Suchen |
| `arrow-right` | Weiter, zur Akte |
| `chevron-right` | Mehr anzeigen |
| `sliders-horizontal` | Filter, Einstellungen einer Ansicht |
| `file-text` | Dokument, Schreiben |
| `landmark` | Gericht, Behörde |
| `chart-line` | Verlauf |
| `trending-down` | Gesunken |

## Regeln

- Ein Symbol steht nie allein: Daneben steht das Wort.
- Neben einem Wort ist es `aria-hidden="true"`.
- Ein weiteres Symbol kommt aus Lucide, nicht aus einem anderen Satz, und wird hier eingetragen.
