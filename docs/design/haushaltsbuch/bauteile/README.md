# Haushaltsbuch – Bauteile

Je Bauteil eine Richtlinie. Die Klassen stehen in [../stil/bauteile.css](../stil/bauteile.css), das Aussehen zeigen die Seiten unter [../vorschau/](../vorschau/).

| Bauteil | Wofür | Umsetzbar |
|---|---|---|
| [Seitenleiste](seitenleiste.md) | Navigation am linken Rand | Schritt 3 |
| [Knopf](knopf.md) | Handlungen in drei Gewichten | Schritt 3 |
| [Formularfelder](formularfelder.md) | Eingabe, Auswahl, Datum, Kästchen | Schritt 3 |
| [Meldung](meldung.md) | Hinweis, Erledigt, Achtung, Fehler; Fristbanner | Schritt 3; Fristbanner nach G-03 |
| [Etikett, Karte, Tabelle](grundbauteile.md) | Kleine Bauteile ohne eigene Vorschau | Schritt 3 |
| [Leerzustand](leerzustand.md) | Leere Liste mit Illustration | Schritt 5 |
| [Aktenliste](aktenliste.md) | Akten als Liste | Schritt 4; Funkenlinie nach G-04 |
| [Tilgungsstand](tilgungsstand.md) | Ring und Zusammensetzung | Schritt 4; Ring nach G-09 |
| [Zeitstrahl](zeitstrahl.md) | Fristen in zeitlicher Folge | Schritt 4, siehe G-03 |
| [Schrittfolge](schrittfolge.md) | Geführte Erfassung | nach G-08 |
| [Verlaufskarte](verlaufskarte.md) | Kennzahl mit Verlauf | nach G-04 |
| [Ratenregler](ratenregler.md) | Regler mit Ergebnis | nach G-05 |
| [Übersicht](uebersicht.md) | Die Seite als Ganzes | Schritt 3 und 4 |

Die Schritte stehen in [../umsetzung.md](../umsetzung.md), die Entscheidungen G-01 bis G-11 in [../fachkonzept-abgleich.md](../fachkonzept-abgleich.md).

## Für alle Bauteile

- Das äußerste Element der Anwendung trägt `fm-grundflaeche`: Grund, Textfarbe, Schrift, Fokusring.
- Farben und Maße nur über Variablen aus `tokens.css`.
- Symbole als Inline-SVG mit `class="fm-symbol"`, `stroke="currentColor"` und `aria-hidden="true"`, immer neben einem Wort.
- Zahlen in Spalten und Kennzahlen mit `fm-zahl`.
- Texte in den Beispielen sind Platzhalter. Maßgeblich sind das Fachkonzept und die Texte im Code.
