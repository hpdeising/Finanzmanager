# Haushaltsbuch – Abgleich mit Fachkonzept und Arbeitsregeln

Der Entwurf entstand außerhalb des Repositorys. Diese Datei hält fest, wo er Fachkonzept (`docs/fachkonzept.md`, v0.1), `CLAUDE.md` und den heutigen Code berührt. Geprüft gegen den Stand `a8b6a22` von `main`.

Regel für alle Punkte: Solange der Maintainer nicht entschieden hat, gilt die Spalte „Vorgabe ohne Entscheidung“. Eine KI entscheidet keinen dieser Punkte selbst (`CLAUDE.md`: anhalten und nachfragen).

## Offene Entscheidungen

| Nr. | Frage | Vorgabe ohne Entscheidung |
|---|---|---|
| G-01 | Löst das Haushaltsbuch KERN-UX ab? | Nein. Nichts aus diesem Ordner wird umgesetzt |
| G-02 | Wurzelschrift 100 % statt 75 %? | Bleibt 75 %; dann passt der Entwurf nicht (siehe unten) |
| G-03 | Bekommen Widgets des Dashboards ein Bild, und kommen Satz zur Lage und Fristbanner dazu? | Widgets bleiben Tabellen im neuen Aussehen; kein Satz zur Lage, kein Fristbanner |
| G-04 | Gibt es einen Verlauf der Restschuld über die Zeit? | Nein. Verlaufskarte und Funkenlinie entfallen |
| G-05 | Gibt es den Ratenregler? | Nein. Er entfällt |
| G-06 | Wie zeigt die Ampel „Grün“, und welches Wort trägt das Etikett? | Wörter bleiben „Rot“, „Gelb“, „Grün“; Grün ohne Farbe |
| G-07 | Seitenleiste statt Kopfzeile; was geschieht in schmalen Fenstern? | Seitenleiste; unter 48em steht sie als Block über dem Inhalt |
| G-08 | Werden lange Formulare zu Schrittfolgen? | Nein. Formulare behalten Felder und Reihenfolge |
| G-09 | Gibt es einen Fortschritt über alle Akten (Ring)? | Nein. Fortschritt nur je Akte, als Balken |
| G-10 | Neue Abhängigkeiten für Schrift und Symbole? | Keine neue Abhängigkeit ohne Begründung im Pull Request |
| G-11 | Wie breit wird der Inhalt höchstens? | Wie heute: rund 1600 px |

## G-01: KERN-UX ablösen

Das Haushaltsbuch verwendet kein KERN-UX. Das widerspricht heute:

- Fachkonzept, E-03: „Frontend: React, TypeScript, KERN-UX“.
- `CLAUDE.md`, Tabelle „Stack (verbindlich)“: Frontend mit KERN-UX; Abschnitt Lizenzen: „KERN-UX (EUPL-1.2) nur unverändert“.
- `ACCESSIBILITY.md`: „Bedienelemente aus dem Designsystem KERN-UX“.
- `README.md`: „Barrierearme Oberfläche auf Basis von KERN-UX“.

Fällt die Entscheidung für das Haushaltsbuch, ändert der Maintainer diese vier Stellen oder gibt die Änderung ausdrücklich in Auftrag. Welche Stelle in welchem Schritt nachzieht, steht in [umsetzung.md](umsetzung.md): Solange KERN-UX im Code steckt, bleibt der Satz zu EUPL-1.2 stehen. Im Code hängen an KERN-UX: `frontend/package.json`, `frontend/scripts/kern.mjs`, `frontend/index.html`, `frontend/src/kern/stil.css`, `frontend/lizenzen/fira-sans/`, `frontend/scripts/lizenzen.mjs`, `frontend/scripts/lizenzpruefung.mjs` mit Test, `frontend/src/kern/Lizenzen.test.tsx`, `frontend/scripts/bildschirmfotos.mjs`, `backend/tests/test_lizenzen.py`, `.gitignore`.

Was mit KERN-UX wegfällt, muss das Projekt selbst leisten: geprüfte Bedienelemente, Tastaturbedienung, Kontraste. Die Werte dazu stehen in [gestaltung.md](gestaltung.md).

## G-02: Wurzelschrift

`frontend/src/kern/stil.css` setzt `html { font-size: 75% }`; `stil.test.ts` hält das fest. Der Entwurf rechnet mit 100 %: Text 16 px, Bedienelemente 44 px hoch. Bei 75 % wären es 12 px und 33 px. Vorschlag: 100 %, Test angepasst.

## G-03: Bilder im Dashboard

Fachkonzept Kap. 10 sagt zur Architektur: „Jedes Diagramm hat eine gleichwertige Tabellenansicht“. Der Absatz „Umsetzung (nachgezogen aus M5)“ sagt: „Die Oberfläche zeigt jedes Widget als Tabelle, Farben stehen immer auch als Text da.“ Bilder sind also vorgesehen, aber nicht umgesetzt. Kommen sie, wird der Absatz „Umsetzung“ nachgezogen.

Vorschlag, wie die Widgets aus Kap. 10 aussehen könnten. Inhalt, Reihenfolge und Regeln bleiben, wie sie in Kap. 10 stehen:

| Widget | Darstellung | Bauteil |
|---|---|---|
| Restschuld | Summe als Kennzahl, darunter gestapelter Balken aus Hauptforderung, Zinsen, Kosten mit Legende, darunter die Tabelle | [tilgungsstand.md](bauteile/tilgungsstand.md), unterer Teil |
| Fristen | Liste in der Reihenfolge aus Kap. 10 (Notfristen oben), je Frist Datum, Name, Etikett | [aktenliste.md](bauteile/aktenliste.md), [zeitstrahl.md](bauteile/zeitstrahl.md) |
| Raten | Je Akte ein Balken mit dem Fortschritt als Zahl; Warnung „Rate deckt Zinszuwachs nicht“ als Etikett | `fm-balken`, `fm-etikett--frist` |
| Zinszuwachs | Summe als Kennzahl, darunter die Tabelle je Akte | `fm-kennzahl-klein`, `fm-tabelle` |
| Status | Tabelle: Status und Zahl der Akten | `fm-tabelle` |
| Nachwirkung | Liste der Aufgaben mit Datum | `fm-liste` |
| Sicherung (Kern) | Zeitpunkt als Text; die Warnung als Meldung | [meldung.md](bauteile/meldung.md) |
| Wiedervorlagen | Liste, überfällige oben, Stand als Etikett | `fm-liste`, `fm-etikett` |
| Liquidität | Die drei Werte mit Namen, ohne Auswertung | Lücke `fm-angaben` ([umsetzung.md](umsetzung.md)) |

Zwei Dinge in der Vorschau „Übersicht“ gibt es in Kap. 10 nicht:

- **Satz zur Lage** („Du führst 3 Akten. Die nächste Frist endet in 3 Tagen.“) und **Fristbanner**. Beide wiederholen Daten der Widgets Status und Fristen an anderer Stelle.
- Das Dashboard gehört dem Kern und kennt kein Modul. Satz und Banner wären deshalb Widgets des Moduls Verbindlichkeiten mit einer Platzangabe „oben“, nicht Teil des Dashboard-Rahmens. Sonst verletzen sie die Modulgrenze.

Der Zeitstrahl mit durchgehendem Faden ordnet nach Zeit. Kap. 10 stellt Notfristen nach oben, auch wenn eine andere Frist früher endet. Im Widget „Fristen“ steht deshalb eine Liste ohne Faden. Der Zeitstrahl passt dort, wo die Folge rein zeitlich ist, etwa für die Fristen einer einzelnen Akte.

## G-04: Verlauf der Restschuld

Verlaufskarte und Funkenlinie in der Aktenliste brauchen die Restschuld zu früheren Stichtagen. Kap. 10 kennt kein solches Widget, und unter `/api/verbindlichkeiten/dashboard` gibt es keine Abfrage dafür. Das ist eine neue Funktion mit eigenen Fragen: Welche Stichtage, was gilt für Akten ohne Berechnung, was für festgeschriebene Zeiträume. Sie braucht einen Eintrag im Fachkonzept, eine Abfrage im Backend und Tests, bevor die Oberfläche sie zeigt. Die Oberfläche rechnet den Verlauf nicht selbst.

## G-05: Ratenregler

Der Regler in der Vorschau rechnet im Browser und lässt Zinsen und Kosten weg. Das Fachkonzept kennt ihn nicht. Zwei Gründe sprechen dagegen, ihn so zu bauen:

- Die Oberfläche rechnet keine Beträge und keine Fristen; das tut das Backend nach dem Fachkonzept.
- Kap. 5.3 warnt: Ist die Rate kleiner als der Zinszuwachs, sinkt die Hauptforderung nie. Ein Überschlag ohne Zinsen zeigt gerade dann ein Ende, das es nicht gibt.

Soll es ihn geben, gehört die Rechnung ins Backend und ins Fachkonzept. Das Aussehen (Regler, Ergebnis als Satz, Hinweis auf die Grenzen) kann bleiben.

## G-06: Ampel

Heute liefert das Backend je Frist `rot`, `gelb` oder `gruen`; `Ampel.tsx` zeigt dazu die Wörter „Rot“, „Gelb“, „Grün“. Kap. 10 legt fest, ab welcher Warnstufe gelb und rot gilt, und verlangt: „Farben stehen immer auch als Text da.“

Das Haushaltsbuch hat kein Grün. Zuordnung:

| Ampel | Etikett | Symbol |
|---|---|---|
| rot | `fm-etikett fm-etikett--dringend` (Koralle) | `clock` |
| gelb | `fm-etikett fm-etikett--frist` (Bernstein) | `calendar-clock` |
| grün | `fm-etikett` ohne Zusatz (grau) | `flag` |

Zu entscheiden:

- Bleiben die Wörter „Rot“, „Gelb“, „Grün“? Dann steht „Grün“ auf einem grauen Etikett. Oder nennt das Etikett die Stufe ohne Farbwort? Das wäre eine Änderung entschiedener Texte.
- Oder bekommt die Palette doch ein Grün für diese eine Stelle? Dann ist es gegen Koralle für Rot-Grün-Schwäche zu prüfen.

Die Vorschauen zeigen im Etikett nur die Restzeit („noch 3 Tage“). Das genügt Kap. 10 nicht: Bei der Umsetzung steht die Stufe der Ampel als sichtbares Wort dabei.

Die Regel „Koralle für Notfristen, die in drei Tagen oder weniger enden“ aus einer früheren Fassung des Entwurfs gilt nicht. Welche Farbe eine Frist hat, bestimmt allein die Ampel aus dem Backend.

## G-07: Seitenleiste

Heute: Kopfzeile mit Navigation, Fuß mit Version, Lizenz, Link zum Quellcode und zu den Lizenzen (`Rahmen.tsx`). Entwurf: Leiste am linken Rand, 240 px breit; die Angaben des Fußes stehen unten in der Leiste. Die Einträge bleiben die heutigen: Übersicht, Akten, Import, Liquidität, dazu Haushalt, Zugang und Abmelden.

Für schmale Fenster gibt es keinen Entwurf. Vorgabe: Unter 48em Breite wird `fm-app` einspaltig, die Leiste steht als Block über dem Inhalt, ihre Einträge brechen in Zeilen um. Das ist die einfachste Lösung, die bei 320 px Breite und 200 % Zoom bedienbar bleibt; eine eigene Vorschau dafür fehlt und entsteht bei der Umsetzung.

## G-08: Schrittfolge

Der Entwurf schlägt vor, lange Formulare in Schritte zu teilen (neue Akte, Import). Das ändert Abläufe, nicht nur das Aussehen. Vorgabe: Die Umstellung auf das Haushaltsbuch lässt jedes Formular, wie es ist. Eine Schrittfolge ist je Formular ein eigener Pull Request nach eigener Entscheidung; Felder, Pflichtangaben und Texte ändert sie nicht.

## G-09: Fortschritt über alle Akten

Kap. 10 definiert den Fortschritt je Akte: Anteil des Gezahlten an Gezahltem und Restschuld, in ganzen Prozent abgeschnitten. Der Ring „23 % geschafft“ in der Vorschau fasst alle Akten zusammen; diese Zahl gibt es im Fachkonzept nicht. Vorgabe: Der Ring steht nur dort, wo es um eine Akte geht. Auf der Übersicht zeigt das Widget „Raten“ je Akte einen Balken.

## G-10: Abhängigkeiten

`CLAUDE.md`: neue Bibliotheken nur mit Begründung im Pull Request, Lizenz auf der Liste.

| Paket | Fassung | Lizenz | Wofür | Ohne das Paket |
|---|---|---|---|---|
| `@fontsource-variable/atkinson-hyperlegible-next` | 5.3.1 | OFL-1.1 | Die Schrift, selbst ausgeliefert | Systemschrift; die Unterscheidbarkeit der Zeichen entfällt |
| `lucide-react` | 1.94.0 | ISC | Symbole als Komponenten | Die 28 Symbole als eigene Datei mit Lizenzvermerk |

Fassungen und Lizenzen sind am 19.12.2026 in der npm-Registry nachgesehen. Die Vorschauen verwenden die Zeichnungen aus `lucide-static` 1.94.0. Eine Diagrammbibliothek und eine Bibliothek für Dialog oder Menü sind nicht vorgesehen: Diagramme sind SVG von Hand, Dialog und Aufklapper die Elemente des Browsers.

## G-11: Breite des Inhalts

Heute ist der Inhalt höchstens rund 1600 px breit (`.kern-container.fm-breite` in `stil.css`: 133.5rem bei 12 px). Die Akte stellt ab 1200 px zwei Spalten nebeneinander, die Übersicht bis zu vier Kacheln. Der Entwurf setzt `--fm-inhalt` auf 72rem (1152 px), neben einer Leiste von 240 px. Für Seiten aus Karten ist das ruhiger, für breite Tabellen zu schmal.

Vorgabe: Die heutige Breite bleibt. `--fm-inhalt` wird bei der Umsetzung 100rem (1600 px bei 16 px Wurzelschrift); die Vorschauen zeigen 72rem.

## Was der Entwurf nicht berührt

- Rechenregeln, Fristen, Status, Buchungen, Stammdaten: keine Änderung.
- Texte der Oberfläche, Pflichthinweise (etwa zur Verjährung, Kap. 5.5) und Wortlaute aus M9b: bleiben, wie sie entschieden sind.
- Der Link zum Quellcode der laufenden Version (AGPL-3.0 § 13) bleibt auf jeder Seite.
- Die Widget-Architektur: Module melden ihre Widgets beim Kern an; der Kern kennt kein Modul.
