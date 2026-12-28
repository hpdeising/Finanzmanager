# Haushaltsbuch – Gestaltung

Alle Werte stehen in [tokens.css](../../../frontend/src/kern/haushaltsbuch/tokens.css). Diese Datei erklärt sie. Weicht eine Tabelle hier von `tokens.css` ab, gilt `tokens.css`.

Die Datei stammt aus dem Branch `design/haushaltsbuch`. Seit dem 21.12.2026 steht sie mit den Farben der Oberfläche auf `main`; Verweise auf andere Dateien des Entwurfs zeigen in diesen Branch. Die Tabellen zu Skalen, benannten Farben und Kontrasten prüft `haushaltsbuch.test.ts` gegen `tokens.css`.

## Thema: hell und dunkel

- Ohne Angabe folgt die Oberfläche der Einstellung des Systems (`prefers-color-scheme`).
- `data-theme="light"` oder `data-theme="dark"` am `html`-Element legt das Thema fest.
- Das dunkle Thema ist kein umgedrehtes helles: Jede benannte Farbe hat eine eigene Stufe, gegen den dunklen Grund geprüft.
- Ein Schalter in der Oberfläche gehört nicht zum Entwurf. Kommt er später, merkt er sich die Wahl im Browser, nicht am Benutzer.

## Farbe

### Regeln

- Der Grund ist ein kühles, helles Grau (`--fm-grund`), Karten und Seitenleiste liegen als `--fm-flaeche` darauf. Im dunklen Thema ist der Grund ein kühles Fastschwarz, die Karte eine Stufe heller. Braun kommt nicht vor (Wunsch vom 21.12.2026); die neutralen Farben haben nie mehr Rot als Blau.
- **Blau** ist die Hausfarbe: `--fm-aktion` für alles Bedienbare, `--fm-geschafft` für den gefüllten Teil von Balken und Ring.
- **Bernstein** gehört den Fristen und Warnungen (`--fm-frist`), **Koralle** den Fehlern und der roten Stufe der Ampel (`--fm-fehler`). Im dunklen Thema ist Bernstein nie Fläche, nur Rand, Symbol und Wort; die Fläche der Meldung „Achtung“ ist dort grau. Hinweise (`--fm-hinweis`) sind grau, weil sie nichts verlangen.
- Erfolg ist Blau, nicht Grün. So bleibt er von Koralle auch bei Rot-Grün-Schwäche unterscheidbar. Was das für die Ampel heißt, steht in [fachkonzept-abgleich.md](https://github.com/hpdeising/Finanzmanager/blob/design/haushaltsbuch/docs/design/haushaltsbuch/fachkonzept-abgleich.md) unter G-06.
- Jede dieser Farben tritt mit Symbol und Wort auf. Farbe allein trägt nie eine Bedeutung.
- Der Fokusring (`--fm-fokus`) hat die Textfarbe, nicht Blau, damit er sich vom Hauptknopf abhebt.
- In Diagrammen gibt es drei Reihenfarben in fester Folge: `--fm-reihe-1`, `--fm-reihe-2`, `--fm-reihe-3`. Sie folgen dem Gegenstand, nie seiner Größe, und färben nie Text. Gewinn und Verlust stehen als Text in `--fm-erledigt` und `--fm-fehler`, immer mit Vorzeichen.
- Bauteile verwenden nur die benannten Farben. Die Skalen sind der Vorrat, aus dem die benannten Farben schöpfen.

### Skalen

| Skala | Stufen |
|---|---|
| `fm-grau-…` | 0 `#ffffff`, 50 `#f8f9fb`, 100 `#f1f3f6`, 200 `#e3e6eb`, 400 `#9aa2ae`, 500 `#6b7380`, 600 `#4b5260`, 800 `#2c323c`, 850 `#252a33`, 900 `#191d24`, 950 `#0f1217` |
| `fm-blau-…` | 50 `#ecf4fe`, 100 `#d7e8ff`, 200 `#b3d2fb`, 300 `#89b7f2`, 400 `#5a97e5`, 500 `#2877d3`, 600 `#005bb3`, 700 `#00468d`, 800 `#002f63`, 850 `#0b2a52`, 900 `#001e44` |
| `fm-bernstein-…` | 50 `#fff4e0`, 100 `#ffe1bd`, 300 `#f9b966`, 400 `#e9a034`, 500 `#d78c00`, 600 `#ab6f01`, 700 `#8a5300`, 900 `#3c2607` |
| `fm-koralle-…` | 50 `#feeeeb`, 100 `#fedbd6`, 300 `#f39d92`, 500 `#e04d41`, 600 `#c02c26`, 700 `#99231d`, 900 `#4a130f`, 950 `#3b1f24` |
| `fm-beere-…` | 100 `#fbdae8`, 300 `#eba6c6`, 400 `#d771a4`, 500 `#c74c8e`, 700 `#7e2757` |

### Benannte Farben

| Variable | Hell | Dunkel | Wofür |
|---|---|---|---|
| `--fm-grund` | `grau-100` #f1f3f6 | `grau-950` #0f1217 | Seitengrund: kühles helles Grau, im dunklen Thema ein kühles Fastschwarz. |
| `--fm-flaeche` | `grau-0` #ffffff | `grau-900` #191d24 | Karten, Seitenleiste, Felder: alles, was auf dem Grund liegt. |
| `--fm-flaeche-versenkt` | `grau-50` #f8f9fb | `grau-850` #252a33 | Vertiefte Stellen in einer Karte: Monogramm, Tabellenkopf, Zeile unter dem Zeiger. |
| `--fm-text` | `grau-900` #191d24 | `grau-50` #f8f9fb | Text, Kennzahlen, Achsen- und Legendentext. |
| `--fm-text-leise` | `grau-600` #4b5260 | `grau-400` #9aa2ae | Nebenangaben, Bezug der Kennzahl, Achsenbeschriftung. |
| `--fm-linie` | `grau-200` #e3e6eb | `grau-800` #2c323c | Haarlinie um Karten und zwischen Zeilen. Schmuck, keine Bedeutung. |
| `--fm-linie-stark` | `grau-500` #6b7380 | `grau-500` #6b7380 | Rahmen von Feldern, Kästchen und dem leisen Knopf; im Diagramm die Null und eine gestrichelte Vergleichslinie wie der Einstand (E-83). |
| `--fm-aktion` | `blau-700` #00468d | `blau-300` #89b7f2 | Alles Bedienbare: Füllung des Hauptknopfs, Links, Symbol und Wort des gewählten Eintrags. |
| `--fm-auf-aktion` | `grau-0` #ffffff | `grau-950` #0f1217 | Beschriftung und Symbol auf `--fm-aktion`. |
| `--fm-aktion-flaeche` | `blau-50` #ecf4fe | `blau-850` #0b2a52 | Zarte blaue Fläche: gewählter Eintrag der Seitenleiste, aktiver Schritt, Monogramm. |
| `--fm-fokus` | `grau-900` #191d24 | `grau-50` #f8f9fb | Fokusring, 3 px, mit 2 px Abstand. |
| `--fm-geschafft` | `blau-500` #2877d3 | `blau-400` #5a97e5 | Der gefüllte Teil von Balken und Ring. Nie als Textfarbe. |
| `--fm-bahn` | `grau-200` #e3e6eb | `grau-800` #2c323c | Der offene Teil von Balken und Ring. |
| `--fm-erledigt` | `blau-600` #005bb3 | `blau-300` #89b7f2 | Symbol und Rand der Meldung „Erledigt“ und des Etiketts für Erledigtes. |
| `--fm-erledigt-flaeche` | `blau-50` #ecf4fe | `blau-850` #0b2a52 | Fläche der Meldung „Erledigt“; Text darauf in `--fm-text`. |
| `--fm-frist` | `bernstein-700` #8a5300 | `bernstein-300` #f9b966 | Symbol, Rand und Knoten für Fristen und Warnungen; gelbe Stufe der Ampel. |
| `--fm-frist-flaeche` | `bernstein-50` #fff4e0 | `grau-850` #252a33 | Fläche der Meldung „Achtung“ und des Etiketts dazu; Text darauf in `--fm-text`. |
| `--fm-fehler` | `koralle-600` #c02c26 | `koralle-300` #f39d92 | Symbol und Rand von Fehlern; rote Stufe der Ampel. |
| `--fm-fehler-flaeche` | `koralle-50` #feeeeb | `koralle-950` #3b1f24 | Fläche der Fehlermeldung; Text darauf in `--fm-text`. |
| `--fm-hinweis` | `grau-600` #4b5260 | `grau-400` #9aa2ae | Symbol und Rand der Meldung „Hinweis“: bewusst grau, weil ein Hinweis nichts verlangt. |
| `--fm-hinweis-flaeche` | `grau-50` #f8f9fb | `grau-850` #252a33 | Fläche der Meldung „Hinweis“; Text darauf in `fm-text`. |
| `--fm-reihe-1` | `blau-500` #2877d3 | `blau-400` #5a97e5 | Erste Datenreihe in Diagrammen, etwa die Hauptforderung in der Zusammensetzung. |
| `--fm-reihe-1-vorjahr` | `blau-200` #b3d2fb | `blau-800` #002f63 | Füllung der Säule für das Jahr davor. Ihr Rand steht in `--fm-reihe-1`, damit sie sich von der Fläche abhebt. |
| `--fm-reihe-2` | `bernstein-600` #ab6f01 | `bernstein-400` #e9a034 | Zweite Datenreihe: Zinsen. |
| `--fm-reihe-3` | `beere-500` #c74c8e | `beere-400` #d771a4 | Dritte Datenreihe: Kosten. |
| `--fm-offen-teil` | `grau-500` #6b7380 | `grau-500` #6b7380 | Schraffur der Nebenforderung, die noch nicht aufgeteilt ist, im Balken der Zusammensetzung. |
| `--fm-raster` | `grau-200` #e3e6eb | `grau-800` #2c323c | Rasterlinien und Achsen im Diagramm, als Haarlinie. |

### Kontraste

Gerechnet nach WCAG 2.1 (relative Leuchtdichte), auf eine Stelle abgeschnitten. Soll ist 4,5:1 für Text und 3:1 für Ränder, Symbole, Füllungen und den Fokusring.

| Vorne | Hinten | Rolle | Soll | Hell | Dunkel |
|---|---|---|---|---|---|
| `fm-text` | `fm-grund` | Text | 4,5:1 | 15,2:1 | 17,8:1 |
| `fm-text` | `fm-flaeche` | Text | 4,5:1 | 16,9:1 | 16,0:1 |
| `fm-text` | `fm-flaeche-versenkt` | Text | 4,5:1 | 16,0:1 | 13,6:1 |
| `fm-text-leise` | `fm-grund` | Text | 4,5:1 | 7,0:1 | 7,2:1 |
| `fm-text-leise` | `fm-flaeche` | Text | 4,5:1 | 7,8:1 | 6,5:1 |
| `fm-text-leise` | `fm-flaeche-versenkt` | Text | 4,5:1 | 7,4:1 | 5,5:1 |
| `fm-aktion` | `fm-flaeche` | Text | 4,5:1 | 9,2:1 | 8,1:1 |
| `fm-aktion` | `fm-grund` | Text | 4,5:1 | 8,3:1 | 9,0:1 |
| `fm-aktion` | `fm-aktion-flaeche` | Text | 4,5:1 | 8,3:1 | 6,8:1 |
| `fm-auf-aktion` | `fm-aktion` | Text | 4,5:1 | 9,2:1 | 9,0:1 |
| `fm-text` | `fm-aktion-flaeche` | Text | 4,5:1 | 15,2:1 | 13,5:1 |
| `fm-text` | `fm-erledigt-flaeche` | Text | 4,5:1 | 15,2:1 | 13,5:1 |
| `fm-text` | `fm-frist-flaeche` | Text | 4,5:1 | 15,5:1 | 13,6:1 |
| `fm-text` | `fm-fehler-flaeche` | Text | 4,5:1 | 15,0:1 | 14,1:1 |
| `fm-text` | `fm-hinweis-flaeche` | Text | 4,5:1 | 16,0:1 | 13,6:1 |
| `fm-erledigt` | `fm-flaeche` | Text | 4,5:1 | 6,6:1 | 8,1:1 |
| `fm-fehler` | `fm-flaeche` | Text | 4,5:1 | 5,7:1 | 8,0:1 |
| `fm-linie-stark` | `fm-flaeche` | Rand | 3,0:1 | 4,7:1 | 3,5:1 |
| `fm-linie-stark` | `fm-grund` | Rand | 3,0:1 | 4,3:1 | 3,9:1 |
| `fm-fokus` | `fm-flaeche` | Fokusring | 3,0:1 | 16,9:1 | 16,0:1 |
| `fm-fokus` | `fm-grund` | Fokusring | 3,0:1 | 15,2:1 | 17,8:1 |
| `fm-geschafft` | `fm-bahn` | Füllung | 3,0:1 | 3,5:1 | 4,2:1 |
| `fm-geschafft` | `fm-flaeche` | Füllung | 3,0:1 | 4,4:1 | 5,6:1 |
| `fm-erledigt` | `fm-erledigt-flaeche` | Symbol, Rand | 3,0:1 | 6,0:1 | 6,8:1 |
| `fm-frist` | `fm-frist-flaeche` | Symbol, Rand | 3,0:1 | 5,8:1 | 8,3:1 |
| `fm-frist` | `fm-flaeche` | Symbol, Rand | 3,0:1 | 6,3:1 | 9,7:1 |
| `fm-fehler` | `fm-fehler-flaeche` | Symbol, Rand | 3,0:1 | 5,1:1 | 7,1:1 |
| `fm-hinweis` | `fm-hinweis-flaeche` | Symbol, Rand | 3,0:1 | 7,4:1 | 5,5:1 |
| `fm-reihe-1` | `fm-flaeche` | Datenfarbe | 3,0:1 | 4,4:1 | 5,6:1 |
| `fm-reihe-2` | `fm-flaeche` | Datenfarbe | 3,0:1 | 4,1:1 | 7,6:1 |
| `fm-reihe-3` | `fm-flaeche` | Datenfarbe | 3,0:1 | 4,3:1 | 5,4:1 |
| `fm-offen-teil` | `fm-flaeche` | Datenfarbe | 3,0:1 | 4,7:1 | 3,5:1 |

### Reihenfarben

Die drei Reihenfarben sind gegen die Fläche und gegeneinander geprüft, auch für Farbfehlsichtigkeit, jedes Paar mit jedem:

| Thema | Farben | Fläche | Kleinster Abstand bei Rot-Grün-Schwäche | Kleinster Abstand bei normalem Sehen |
|---|---|---|---|---|
| Hell | #2877d3, #ab6f01, #c74c8e | #ffffff | ΔE 11,1 | ΔE 19,8 |
| Dunkel | #5a97e5, #d78c00, #d771a4 | #1c1914 | ΔE 10,1 | ΔE 19,1 |

Die Zeile „Dunkel“ gilt für die Farben vor dem 21.12.2026. Seitdem ist die zweite Reihe im dunklen Thema #e9a034 und die Fläche #191d24; die Abstände dafür sind noch nicht neu berechnet. Die Kontraste nach WCAG oben sind es.

Bei Blau-Gelb-Schwäche liegen Blau und Beere näher beieinander (ΔE 6,7 hell, 3,9 dunkel). Deshalb steht neben jeder Reihenfarbe ihr Name: in der Legende, im Zeiger und in der Tabelle.

Eine vierte Reihenfarbe gibt es nicht. Mehr als drei Teile werden zu „Übrige“ oder zu einer Tabelle.

## Schrift

- Eine Familie: Atkinson Hyperlegible Next, variabel, Gewichte 200 bis 800. Sie ist gebaut, damit sich Zeichen nicht verwechseln lassen: Die Null trägt einen Schrägstrich, I, l und 1 sehen verschieden aus. Für Beträge und Aktenzeichen ist das der Punkt.
- `--fm-schrift` nennt zuerst den Namen aus dem Paket `@fontsource-variable/atkinson-hyperlegible-next` („Atkinson Hyperlegible Next Variable“), dann den Namen einer installierten Schrift, dann die Systemschrift.
- Gewichte: 400 für Text, 600 für Beschriftungen und Knöpfe, 700 für Titel und Kennzahlen.
- Zahlen in Spalten, Kennzahlen und Diagrammen stehen in Tabellenziffern (`fm-zahl`, `font-variant-numeric: tabular-nums`). Die Schrift hat sie; ohne die Angabe sind die Ziffern proportional.
- Die Maße rechnen mit einer Wurzelschrift von 100 % (16 px bei der Vorgabe des Browsers). Die heutige Oberfläche setzt 75 %; siehe G-02.

| Klasse | Größe | Zeilenhöhe | Gewicht | Wofür |
|---|---|---|---|---|
| `fm-kennzahl` | 2.75rem | 3rem | 700 | Die eine Zahl einer Karte, höchstens eine je Karte. 44 px. Ziffern tabellarisch. |
| `fm-kennzahl-klein` | 1.75rem | 2.25rem | 700 | Kennzahl in schmalen Karten, Zahl im Fortschrittsring, Ergebnis des Ratenreglers. 28 px. |
| `fm-titel-1` | 1.875rem | 2.25rem | 700 | Seitentitel (h1), genau einer je Seite. 30 px. |
| `fm-titel-2` | 1.25rem | 1.75rem | 700 | Titel einer Karte oder eines Abschnitts (h2). 20 px. |
| `fm-titel-3` | 1rem | 1.5rem | 700 | Titel in einer Karte, Meldungstitel, Schrittname (h3). 16 px. |
| `fm-lage` | 1.125rem | 1.75rem | 400 | Der Satz zur Lage unter dem Seitentitel. 18 px. |
| `fm-fliesstext` | 1rem | 1.5rem | 400 | Fließtext, Tabellenzellen, Feldinhalt. 16 px. |
| `fm-klein` | 0.875rem | 1.25rem | 400 | Nebenangaben, Hilfetext, Legende. 14 px. |
| `fm-achse` | 0.75rem | 1rem | 400 | Achsen- und Rasterbeschriftung in Diagrammen; sonst nirgends. 12 px. |
| `fm-knopftext` | 1rem | 1.5rem | 600 | Beschriftung von Knöpfen und Einträgen der Seitenleiste. 16 px. |
| `fm-beschriftung` | 0.875rem | 1.25rem | 600 | Beschriftung von Feldern, Etiketten, Spaltenköpfen. 14 px. |

Die Klassen stehen in `bauteile.css` im Abschnitt „Schriftstile“.

- `fm-kennzahl` höchstens einmal je Karte, `fm-titel-1` genau einmal je Seite, `fm-lage` für den Satz darunter. `fm-achse` nur im Diagramm.
- Fließtext wird höchstens `--fm-lesebreite` breit.

## Maße

| Variable | Wert | Wofür |
|---|---|---|
| `--fm-abstand-1` | 0.25rem | Zwischen Symbol und Wort im Etikett; zwischen Titel und Unterzeile. 4 px. |
| `--fm-abstand-2` | 0.5rem | Zwischen Symbol und Wort im Knopf, zwischen Beschriftung und Feld. 8 px. |
| `--fm-abstand-3` | 0.75rem | Innen in Etikett und Listenzeile; zwischen Einträgen der Legende. 12 px. |
| `--fm-abstand-4` | 1rem | Grundabstand zwischen den Teilen einer Karte; innen im Knopf seitlich. 16 px. |
| `--fm-abstand-5` | 1.5rem | Innenabstand der Karte; Lücke zwischen Karten. 24 px. |
| `--fm-abstand-6` | 2rem | Zwischen Abschnitten einer Seite; Innenabstand des Inhaltsbereichs. 32 px. |
| `--fm-abstand-7` | 3rem | Über dem Seitentitel auf breiten Fenstern. 48 px. |
| `--fm-abstand-8` | 4rem | Innenabstand eines Leerzustands oben und unten. 64 px. |
| `--fm-radius-klein` | 0.375rem | Kontrollkästchen, Balkenenden im Diagramm. 6 px. |
| `--fm-radius` | 0.625rem | Knöpfe, Felder, Meldungen, Einträge der Seitenleiste. 10 px. |
| `--fm-radius-gross` | 1rem | Karten und Dialoge. 16 px. |
| `--fm-radius-rund` | 999px | Etiketten, Fortschrittsbalken, Monogramme, Regler: alles, was eine Pille oder ein Kreis ist. |
| `--fm-strich` | 1px | Haarlinien, Rahmen von Karten und Feldern, Raster im Diagramm. |
| `--fm-strich-daten` | 2px | Linien im Diagramm; Fuge zwischen Segmenten; Rand der Meldung. |
| `--fm-strich-fokus` | 3px | Fokusring. |
| `--fm-ziel` | 2.75rem | Höhe von Knöpfen, Feldern und Einträgen der Seitenleiste: 44 px, bequem für Finger und Maus. |
| `--fm-ziel-klein` | 2rem | Kleine Knöpfe in Tabellenzeilen: 32 px, nie kleiner. |
| `--fm-symbol` | 1.25rem | Symbolgröße neben Text. 20 px. |
| `--fm-symbol-gross` | 1.5rem | Symbol in Meldung und Leerzustand. 24 px. |
| `--fm-leiste` | 15rem | Breite der Seitenleiste. 240 px. |
| `--fm-inhalt` | 72rem | Größte Breite des Inhaltsbereichs. 1152 px. |
| `--fm-lesebreite` | 65ch | Größte Breite von Fließtext. |
| `--fm-schatten-1` | je Thema, siehe `tokens.css` | Karten: ein Hauch Tiefe über dem Grund. |
| `--fm-schatten-2` | je Thema, siehe `tokens.css` | Schwebendes: Menü, Dialog, Hinweisblase im Diagramm. |

## Form, Abstand, Tiefe

- Karten haben `--fm-radius-gross`, Knöpfe, Felder und Meldungen `--fm-radius`. Etiketten, Balken und Monogramme sind Pillen oder Kreise (`--fm-radius-rund`).
- Karten tragen `--fm-schatten-1` und eine Haarlinie in `--fm-linie`. `--fm-schatten-2` bekommt nur Schwebendes: Zeiger im Diagramm, Dialog, Menü.
- In der Karte `--fm-abstand-4`, um die Karte `--fm-abstand-5`, zwischen Abschnitten `--fm-abstand-6`.
- Alles Bedienbare ist `--fm-ziel` hoch (44 px), in Listenzeilen mindestens `--fm-ziel-klein` (32 px). WCAG 2.2 verlangt 24 px.

## Diagramme

- Erst die Form wählen, dann die Farbe: Eine Zahl bleibt eine Kennzahl, ein Anteil wird ein Ring oder ein gestapelter Balken, eine Folge ein Zeitstrahl, ein Verlauf eine Linie.
- Linien sind 2 px stark, Flächen darunter haben 10 % Deckkraft, Punkte einen Ring in der Flächenfarbe, Segmente eine 2 px breite Fuge. Raster und Achsen sind Haarlinien in `--fm-raster`.
- Beschriftet wird sparsam: der letzte Wert, nicht jeder. Den Rest zeigen Zeiger und Tabelle.
- Ab zwei Reihen gibt es eine Legende mit Farbfeld, Namen und Wert.
- Zu jedem Diagramm gibt es dieselben Zahlen als Tabelle (Fachkonzept Kap. 10). Zeiger und Blasen sind Zugabe, nie der einzige Weg zum Wert.
- Keine zweite Achse, kein Farbverlauf, keine Tortengrafik mit mehr als drei Teilen.
- Diagramme werden als SVG von Hand gebaut. Eine Diagrammbibliothek ist nicht vorgesehen.
- Die Oberfläche zeichnet, was das Backend liefert. Sie rechnet keine Beträge, rundet nicht und schätzt nicht (`CLAUDE.md`, Geld).

## Sprache und Ton

- Du-Form, Deutsch, kurze Aussagesätze. Keine Ausrufezeichen, keine Emojis.
- Für jeden Wortlaut gelten das Fachkonzept und die Texte im Code. Der Entwurf ändert keinen entschiedenen Text und keinen Pflichthinweis.
- Fristen heißen wie im Fristenkatalog. Die Oberfläche nennt Frist und Ende und rät zu nichts.
- Beträge „1.234,56 €“, Datum „22.12.2026“, fehlender Wert „–“. Aktenzeichen bleiben ungetrennt.
- Knöpfe nennen die Handlung: „Zahlung erfassen“, nicht „OK“.

## Bedienung und Barrierefreiheit

Maßstab bleibt `ACCESSIBILITY.md`: WCAG 2.1 AA, wo möglich 2.2 AA. KERN-UX nimmt das hier nicht mehr ab; jedes Bauteil ist selbst zu prüfen.

- Der Fokus ist überall ein 3 px starker Ring in `--fm-fokus` mit 2 px Abstand. Er wird nie entfernt. Maßgeblich ist sein Kontrast zum Grund um das Bauteil; gegen die Füllung des Hauptknopfs hat er nur rund 1,9:1, deshalb der Abstand.
- Bedeutung steht nie nur in Farbe: Etikett, Meldung, Knoten und Balken tragen Wort oder Zahl.
- Jedes Feld hat ein sichtbares `<label>`. Hilfe und Fehler sind über `aria-describedby` mit dem Feld verknüpft.
- Regler, Kästchen, Auswahl, Dialog und Aufklapper sind die nativen Elemente des Browsers (`<input type="range">`, `<input type="checkbox">`, `<select>`, `<dialog>`, `<details>`).
- Die aktuelle Seite trägt `aria-current="page"`, der aktuelle Schritt `aria-current="step"`.
- Symbole neben einem Wort sind `aria-hidden="true"`. Ein Knopf ohne sichtbares Wort ist nicht vorgesehen.
- Ziel: Die Oberfläche bleibt bei 200 % Zoom und bei 320 px Breite bedienbar. Für schmale Fenster ist die Seitenleiste noch nicht ausgearbeitet (G-07); bis dahin ist das Ziel nicht erreicht.
- Bewegung: Der Entwurf hat keine Animation. Kommt eine dazu, achtet sie `prefers-reduced-motion`.
- Der Link zum Quellcode der laufenden Version bleibt auf jeder Seite erreichbar (AGPL-3.0 § 13).

## Marke, Symbole, Illustrationen

- Ein Logo gibt es nicht. Die Marke ist das Wort „Finanzmanager“ in Gewicht 700, davor das Symbol `wallet` auf einem blauen Quadrat.
- Symbole: [symbole.md](https://github.com/hpdeising/Finanzmanager/blob/design/haushaltsbuch/docs/design/haushaltsbuch/symbole.md).
- Illustrationen stehen nur in Leerzuständen: [bauteile/leerzustand.md](https://github.com/hpdeising/Finanzmanager/blob/design/haushaltsbuch/docs/design/haushaltsbuch/bauteile/leerzustand.md).
