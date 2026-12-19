# Haushaltsbuch – Umsetzung

Ein Vorschlag, wie aus dem Entwurf Code wird. Er gilt erst, wenn G-01 entschieden ist ([fachkonzept-abgleich.md](fachkonzept-abgleich.md)). Für jeden Schritt gelten die Arbeitsregeln aus `CLAUDE.md`: ein Thema je Pull Request, Tests vor dem Code, Annahmen ausdrücklich nennen.

## Ausgangslage im Code

Stand `a8b6a22` von `main`:

- 63 verschiedene `kern-…`-Klassen stehen direkt im JSX, verteilt auf 45 Dateien unter `frontend/src/` (Tests nicht gezählt). Dazu kommen die vier Arten der Meldung, die `Meldung.tsx` aus `kern-alert--` und der Art zusammensetzt.
- Eine Komponente `Feld` gibt es dreimal, jeweils lokal: in `formulare.tsx`, `Schreiben.tsx` und `Liquiditaet.tsx`. `Meldung` liegt im Kern.
- `frontend/src/kern/stil.css` ergänzt KERN-UX um 24 eigene Klassen `fm-…` und setzt die Wurzelschrift auf 75 %.
- Die Tests prüfen die Barrierefreiheit mit axe-core; `frontend/scripts/bildschirmfotos.mjs` prüft die Darstellung im echten Browser gegen den Testbetrieb.

Zwei Dinge machen einen schrittweisen Wechsel Seite für Seite untauglich:

- Beide Stylesheets rechnen in rem. KERN-UX braucht heute 75 % Wurzelschrift, das Haushaltsbuch 100 %. Beides zugleich geht nicht.
- Drei Klassennamen gibt es in beiden mit verschiedener Bedeutung: `fm-formular`, `fm-inhalt`, `fm-zeile`.

Deshalb: erst die Klassen hinter Komponenten bringen, dann an einer Stelle umschalten. `main` zeigt zu jeder Zeit genau eine Oberfläche.

## Schritte

### Schritt 0: Entscheidungen festhalten

Der Maintainer entscheidet G-01 bis G-11. Ein Pull Request hält die Entscheidungen fest:

- Fachkonzept: eine neue Entscheidung mit der nächsten freien Nummer, die E-03 ablöst, und was zu G-02 bis G-11 entschieden ist.
- `CLAUDE.md`, Tabelle „Stack“: das Ziel, mit dem Zusatz, dass KERN-UX bis Schritt 3 unverändert im Einsatz bleibt.
- Der Satz „KERN-UX (EUPL-1.2) nur unverändert“ unter Lizenzen bleibt bis Schritt 3 stehen. `frontend/scripts/lizenzpruefung.mjs` und `backend/tests/test_lizenzen.py` lesen die Lizenzliste aus `CLAUDE.md`.
- `ACCESSIBILITY.md` und `README.md` ziehen in Schritt 3 nach, der Absatz „Umsetzung“ in Kap. 10 in Schritt 4. Bis dahin beschreiben sie das Programm, wie es ist.

Diesen Pull Request schreibt eine KI nur auf ausdrücklichen Auftrag und nur mit den Entscheidungen, die der Auftrag nennt.

Abnahme: Fachkonzept und `CLAUDE.md` widersprechen dem Vorhaben nicht mehr und beschreiben den heutigen Stand weiter richtig. Am Programm ändert sich nichts; alle Prüfungen sind grün.

### Schritt 1: Bauteile kapseln

Ziel: `kern-…`-Klassen stehen nur noch in `frontend/src/kern/oberflaeche/`. Das Aussehen ändert sich nicht.

- Komponenten im Kern anlegen, noch mit KERN-Klassen: Knopf, Feld (mit Eingabe, Auswahl, Kästchen, Radioknopf), Gruppe, Meldung, Etikett, Tabelle, Angaben (Beschreibungsliste), Aufklapper, Dialog, Verweis, Überschriften, Stapel.
- Alle Seiten auf diese Komponenten umstellen. Die drei lokalen `Feld` entfallen.
- Die Komponenten enthalten keine Fachlogik; Module hängen vom Kern ab, nie umgekehrt.
- Mehrere Pull Requests sind in Ordnung, etwa je Bereich: Kern-Seiten, Verbindlichkeiten, Liquidität.

Abnahme:

- `grep -rE "kern-[a-z]" frontend/src --include=*.tsx` findet nur noch Dateien unter `kern/oberflaeche/` (Tests ausgenommen, die den Paketnamen `@kern-ux/native` nennen).
- Alle vorhandenen Tests sind unverändert grün. Kein Test wird gelockert.
- Die Bildschirmfotos aus der CI zeigen keinen Unterschied.

### Schritt 2: Grundlage legen

- Schrift als Abhängigkeit mit genauer Fassung: `@fontsource-variable/atkinson-hyperlegible-next` 5.3.1 (OFL-1.1). Lizenztext nach `frontend/lizenzen/atkinson-hyperlegible-next/OFL.txt` mit `HERKUNFT.md`, nach dem Muster von `frontend/lizenzen/fira-sans/`. Eingebunden wird `wght.css` (Zeichenbereiche `latin` und `latin-ext`, Gewichte 200 bis 800 in einer Datei je Bereich). Die Kursive (`wght-italic.css`) braucht der Entwurf nicht.
- Symbole nach der Entscheidung zu G-10.
- `stil/tokens.css` und `stil/bauteile.css` aus diesem Ordner nach `frontend/src/kern/oberflaeche/` verschieben. Sie sind von da an dort maßgeblich; der Ordner `docs/design/haushaltsbuch/stil/` entfällt im selben Pull Request, und die Vorschauen verweisen auf den neuen Ort.
- Seite „Lizenzen“ und `THIRD-PARTY-LICENSES` nennen Schrift und Symbole (`frontend/scripts/lizenzen.mjs`).
- Tests, nach dem Muster von `stil.test.ts`:
  - Die beiden dunklen Blöcke in `tokens.css` sind gleich.
  - Jede Variable `--fm-…`, die `bauteile.css` verwendet, ist in `tokens.css` definiert.
  - Jede benannte Farbe hält die Kontraste aus [gestaltung.md](gestaltung.md); die Paare und Sollwerte stehen dort in der Tabelle.

Abnahme: Die Dateien liegen im Frontend, die Tests sind grün, die Lizenzprüfung besteht. Geladen wird das neue Stylesheet noch nicht; die Oberfläche sieht aus wie vorher.

### Schritt 3: Umschalten

Ein Pull Request, ein Thema: Die Komponenten aus Schritt 1 geben die Klassen des Haushaltsbuchs aus.

- Zuordnung der Klassen: Tabelle unten. Was dort als Lücke steht, wird hier gebaut, mit Vorschau und Richtlinie in diesem Ordner.
- `Rahmen.tsx` bekommt die Seitenleiste ([bauteile/seitenleiste.md](bauteile/seitenleiste.md)). Einträge, Bedingungen (angemeldet, eingeschränkt) und Texte bleiben. Der Link „Quellcode dieser Version“ bleibt auf jeder Seite.
- `stil.css` wird durch `tokens.css` und `bauteile.css` ersetzt. Jede Regel aus `stil.css` wird einzeln übernommen, auf Variablen umgestellt oder im Pull Request begründet gestrichen. Keine fällt stillschweigend weg.
- Wurzelschrift nach G-02, `stil.test.ts` angepasst.
- KERN-UX entfernen: `package.json`, `scripts/kern.mjs`, `index.html`, `lizenzen/fira-sans/`, der Sonderfall EUPL-1.2 in `scripts/lizenzpruefung.mjs` mit Test, `Lizenzen.test.tsx`, `.gitignore`, `backend/tests/test_lizenzen.py`, soweit sie KERN-UX nennen.
- `CLAUDE.md`: KERN-UX aus der Tabelle „Stack“ und den Satz zu EUPL-1.2 aus den Lizenzen nehmen; die Liste der erlaubten Lizenzen bleibt sonst, wie sie ist. `ACCESSIBILITY.md` und `README.md` nennen das neue Designsystem.
- `scripts/bildschirmfotos.mjs` an das neue Aussehen anpassen; die Prüfungen darin bleiben, sie werden nicht gestrichen.
- Dashboard: Widgets bleiben Tabellen, in Karten (`fm-karte`) und mit `fm-tabelle`. Bilder kommen erst in Schritt 4.
- Formulare behalten Felder, Reihenfolge und Texte (G-08).

Abnahme:

- Im Frontend gibt es kein `kern-` und kein `@kern-ux` mehr.
- `npm run typecheck`, `npm test` (mit den axe-Prüfungen) und `npm run build` sind grün; ebenso `ruff check`, `ruff format --check`, `pyright`, `pytest`.
- Jede Seite ist mit der Tastatur bedienbar, der Fokusring überall sichtbar, hell und dunkel.
- Bei 320 px Breite und bei 200 % Zoom gibt es keinen waagerechten Rollbalken außer in Tabellen.
- Kein Text der Oberfläche hat sich geändert, außer wo eine Entscheidung es verlangt.
- `ACCESSIBILITY.md` nennt den Stand und bekannte Einschränkungen.

### Schritt 4: Übersicht mit Bildern

Nur nach der Entscheidung zu G-03, je Widget ein Pull Request ist in Ordnung.

- Darstellung je Widget: Tabelle in [fachkonzept-abgleich.md](fachkonzept-abgleich.md), G-03.
- Diagramm-Bauteile liegen im Kern und sind allgemein: Sie bekommen Zahlen, Namen und Farben, keine Akten. Was ein Wert bedeutet, weiß das Modul.
- Jedes Bild hat darunter dieselben Zahlen als Tabelle (`fm-als-tabelle`).
- Die Oberfläche zeichnet, was das Backend liefert. Sie rechnet keine Summen aus Beträgen, die das Backend nicht schon liefert, und rundet nicht.
- Der Absatz „Umsetzung“ in Kap. 10 des Fachkonzepts zieht nach: Er sagt heute, jedes Widget sei eine Tabelle.

Abnahme: Inhalt, Reihenfolge und Regeln jedes Widgets stimmen mit Kap. 10 überein; die Tabellenansicht zeigt dieselben Werte wie das Bild; die axe-Prüfungen sind grün.

### Schritt 5: Leerzustände

Wo heute ein Satz steht („Noch keine Akte. Lege unten die erste an.“), kann ein Leerzustand mit Illustration stehen ([bauteile/leerzustand.md](bauteile/leerzustand.md)). Die vorhandenen Texte bleiben.

### Danach, je nach Entscheidung

- G-04 Verlauf der Restschuld: erst Fachkonzept und Backend, dann [bauteile/verlaufskarte.md](bauteile/verlaufskarte.md).
- G-05 Ratenregler: erst Fachkonzept und Backend, dann [bauteile/ratenregler.md](bauteile/ratenregler.md).
- G-08 Schrittfolge: je Formular ein Pull Request, [bauteile/schrittfolge.md](bauteile/schrittfolge.md).
- G-09 Fortschritt über alle Akten: erst Fachkonzept und Backend, dann der Ring aus [bauteile/tilgungsstand.md](bauteile/tilgungsstand.md).

## Zuordnung: KERN-Klassen zum Haushaltsbuch

| Heute | Haushaltsbuch | Anmerkung |
|---|---|---|
| `kern-container` mit `fm-breite` | `fm-inhalt` | Breite nach G-11 |
| `kern-stack` | `fm-stapel` | |
| `kern-heading-large` (h1) | `fm-titel-1` | einmal je Seite |
| `kern-heading-medium` (h2) | `fm-titel-2` | |
| `kern-heading-small` (h3) | `fm-titel-3` | |
| `kern-title` an `caption` | `fm-titel-3` | |
| `kern-title`, `kern-title--large` im Dialog | `fm-titel-2` | |
| `kern-hgroup`, `kern-subline` | `fm-stapel fm-stapel--eng`, Unterzeile `fm-klein fm-leise` | |
| `kern-body` | keine Klasse | Fließtext erbt von `fm-grundflaeche` |
| `kern-body--small` | `fm-klein` | |
| `kern-link` | `fm-link` | |
| `kern-link--small` | `fm-link fm-klein` | |
| `kern-btn kern-btn--primary` | `fm-knopf fm-knopf--haupt` | höchstens einer je Karte oder Formular |
| `kern-btn kern-btn--secondary` | `fm-knopf fm-knopf--neben` | Abbrechen, Zurück, Bearbeiten, Löschen: `fm-knopf--leise` |
| `kern-btn kern-btn--tertiary` | `fm-knopf` | |
| `kern-btn--small` | `fm-knopf--klein` | nur in Listen- und Tabellenzeilen |
| `kern-label` im Knopf oder Etikett | entfällt | der Text steht direkt im Element |
| `kern-form-input` | `fm-feld` | |
| `kern-label` am Feld | `fm-feld__name` | |
| `kern-label__optional` | `fm-feld__zusatz` | |
| `kern-hint` | `fm-feld__hilfe` | mit `aria-describedby` |
| `kern-form-input__input` | `fm-eingabe` | Beträge zusätzlich `fm-eingabe--zahl` |
| `kern-form-input__select-wrapper` | entfällt | |
| `kern-form-input__select` | `fm-auswahl` | |
| `kern-form-check`, `kern-form-check__checkbox`, `kern-form-check__radio` | `fm-haken` | gilt für Kästchen und Radioknopf |
| `kern-fieldset`, `kern-fieldset__body`, `kern-fieldset__body--horizontal` | Lücke: `fm-gruppe` | |
| `kern-table-responsive` | Lücke: `fm-tabelle-rahmen` | |
| `kern-table`, `kern-table__header`, `kern-table__body`, `kern-table__cell` | `fm-tabelle` an `table` | Zellen brauchen keine Klasse |
| `kern-table__header--numeric`, `kern-table__cell--numeric` | `fm-rechts` | |
| `kern-table__header--action`, `kern-table__cell--action` | `fm-rechts` | |
| `kern-table--small` | entfällt | |
| `kern-badge` | `fm-etikett` | |
| `kern-badge--info` | `fm-etikett` ohne Zusatz | |
| `kern-badge--warning` | `fm-etikett--frist` | |
| `kern-badge--danger` | `fm-etikett--dringend` | |
| `kern-badge--success` | `fm-etikett--erledigt` | in der Ampel: G-06 |
| `kern-alert`, `kern-alert--info` | `fm-meldung` | mit Symbol `info` |
| `kern-alert--success` | `fm-meldung fm-meldung--erledigt` | Symbol `circle-check` |
| `kern-alert--warning` | `fm-meldung fm-meldung--frist` | Symbol `triangle-alert` |
| `kern-alert--danger` | `fm-meldung fm-meldung--fehler` | Symbol `circle-alert`, `role="alert"` |
| `kern-alert__header` mit `kern-title` | `fm-meldung__titel` | |
| `kern-alert__body` | entfällt | |
| `kern-description-list`, `kern-description-list-item`, `…__key`, `…__value` | Lücke: `fm-angaben` | |
| `kern-list` | Lücke: `fm-aufzaehlung` | |
| `kern-details`, `kern-details__header`, `kern-details__body`, `kern-details-group` | Lücke: `fm-aufklapper` | |
| `kern-dialog`, `kern-dialog__header`, `kern-dialog__body`, `kern-dialog__footer` | Lücke: `fm-dialog` | |
| `kern-sr-only` | `fm-nur-vorlesen` | |

## Lücken

Diese Bauteile braucht der heutige Code, der Entwurf hat sie nicht. Sie entstehen in Schritt 3 aus den vorhandenen Variablen, ohne neuen Farb- oder Maßwert. Jede bekommt eine Vorschau unter `vorschau/` und eine Richtlinie unter `bauteile/`.

| Klasse | Element | Vorgabe |
|---|---|---|
| `fm-gruppe` | `fieldset` | Kein Rahmen, kein Innenabstand. `legend` als `fm-titel-3`. Inhalt als `fm-stapel`, nebeneinander als `fm-neben` |
| `fm-angaben` | `dl` | Zwei Spalten, Begriff links in `fm-beschriftung` und `--fm-text-leise`, Wert rechts in `fm-fliesstext`. Zeilen trennt eine Haarlinie in `--fm-linie`, Abstand `--fm-abstand-2`. Unter 36em einspaltig |
| `fm-aufzaehlung` | `ul`, `ol` | Einzug `--fm-abstand-5`, Abstand zwischen Punkten `--fm-abstand-1`, höchstens `--fm-lesebreite` breit |
| `fm-aufklapper` | `details` | `summary` mindestens `--fm-ziel-klein` hoch, Gewicht 600, in `--fm-aktion`; Inhalt mit `--fm-abstand-3` Abstand nach oben. `fm-als-tabelle` ist die kleine Form davon |
| `fm-dialog` | `dialog` | Fläche `--fm-flaeche`, Haarlinie `--fm-linie`, Radius `--fm-radius-gross`, Schatten `--fm-schatten-2`, Innenabstand `--fm-abstand-5`, höchstens `--fm-lesebreite` breit. Titel `fm-titel-2`. Knöpfe unten in `fm-neben`, Hauptknopf zuerst. Geöffnet mit `showModal()`, damit Fokus und Escape der Browser regelt |
| `fm-sprunglink` | `a` vor der Leiste | Unsichtbar wie `fm-nur-vorlesen`, bei Fokus sichtbar oben links auf `--fm-flaeche` mit Fokusring. Ziel `#inhalt` |
| `fm-tabelle-rahmen` | `div` um `table` | `overflow-x: auto`. Den Schatten am Rand aus `stil.css` übernehmen, mit `--fm-flaeche` statt der KERN-Variable |

Aus `stil.css` (24 Klassen):

| Heute | Vorschlag |
|---|---|
| `fm-kopf`, `fm-navigation`, `fm-marke`, `fm-benutzer`, `fm-fuss` | gehen in der Seitenleiste auf |
| `fm-breite`, `fm-inhalt` (alt) | `fm-inhalt` (neu) |
| `fm-widgets` | `fm-kacheln` |
| `fm-aktionen` | `fm-neben` |
| `fm-formular` (alt), `fm-formular__absenden` | `fm-formular` (neu); prüfen, ob der Knopf im Raster bleibt oder darunter steht |
| `fm-zeile` (alt: zweite Zeile in einer Tabellenzelle) | umbenennen, etwa `fm-zweitzeile`; `fm-zeile` ist im Haushaltsbuch die Zeile der Aktenliste |
| `fm-fortschritt` mit `progress` | `fm-balken` mit der Zahl daneben |
| `fm-spalten`, `fm-spalten--gleich` | übernehmen, Abstände auf Variablen |
| `fm-feld-schmal`, `fm-feld-datei` | übernehmen |
| `fm-ungetrennt`, `fm-mehrzeilig`, `fm-lizenztext`, `fm-schluessel` | übernehmen |
| `fm-badge-umbruch` | übernehmen für `fm-etikett`; `white-space: nowrap` dort aufheben |
| `fm-sicherungswarnung`, `fm-zurueckgekehrt` | übernehmen, Abstände auf Variablen |

Die Mindestgrößen von 24 × 24 px aus `stil.css` (WCAG 2.2, 2.5.8) gelten weiter, auch für Links in Tabellen und in der Leiste.

## Was nicht geschieht

- Kein Farb- oder Maßwert außerhalb von `tokens.css`. Fehlt einer, kommt er dort dazu, mit Kontrast in [gestaltung.md](gestaltung.md).
- Keine Rechnung in der Oberfläche: keine Summen aus Geldbeträgen, keine Fristen, keine Prognosen. Beträge bleiben Zeichenketten aus der API und werden nur formatiert.
- Keine geänderten Texte, keine neuen Rechtsaussagen, keine Normen in Beispielen.
- Keine Funktion aus den Vorschauen, die das Fachkonzept nicht kennt (G-03, G-04, G-05, G-09), ohne Entscheidung.
- Keine Bibliothek für Diagramme, Komponenten oder CSS.
- Keine gelockerten Tests, keine entfernten Prüfungen in `bildschirmfotos.mjs`, keine Ausnahme im Lizenztest.
- Keine echten Daten in Vorschauen, Tests und Beispielen.
- Kein Entfernen des Links zum Quellcode (AGPL-3.0 § 13).
