# Entwurf M9b – Verhandlungsakte und Übernahme

**Stand:** 13.12.2026. **Status:** Entwurf zur Entscheidung mit Henry. Nichts davon ist umgesetzt. Nach der Entscheidung geht der Text ins Fachkonzept (Abschnitt 14), und diese Datei wird gelöscht.

**Ziel der Etappe** (Entscheidung vom 13.12.2026, Kap. 13 M9b):

- Das Rechenwerk wird zusätzlich eine Verhandlungsakte.
- Bestände aus anderen Programmen lassen sich vollständig übernehmen. Übernommen wird erst, wenn alle Daten eines Bestands einen Platz haben; der Import verwirft nichts stillschweigend.
- Die Historie ist vollständig: Ursprungsbeträge, Zinsregeln, jede Zahlung, Titel und Zustellungen. Auch erledigte Akten werden vollständig erfasst; einen verkürzten Weg „erledigt ohne Rechenweg“ gibt es nicht.
- Kap. 1.2 bleibt: keine Liquiditätsrechnung und keine automatische Einschätzung der Durchsetzbarkeit im Modul Verbindlichkeiten.

**Grenzen des Entwurfs:**

- Rechtsnormen ergänzt der Entwurf nicht. Wo Recht berührt ist, steht ein offener Prüfpunkt (Abschnitt 14.2).
- Alle Beispiele sind erfunden (CLAUDE.md).
- Es kommen nur etablierte Verfahren zum Einsatz. Die Verschlüsselung nutzt, was Kap. 11.1 schon festlegt (AES-256-GCM aus `cryptography`).
- Eine neue Abhängigkeit braucht der Entwurf nicht: Das JSON-Schema prüft das Programm mit eigenen Pydantic-Modellen, und das Paket liest `zipfile` aus der Standardbibliothek. Wer das Schema in einem anderen Werkzeug prüfen will, braucht dort einen Validator; das Projekt selbst nicht.
- **Langtext** heißt hier: mehrzeiliger Text, verschlüsselt mit dem Haushaltsschlüssel (Abschnitt 11).

## 0 Kurzfassung der Empfehlungen

| Nr. | Thema | Empfehlung |
|---|---|---|
| 1 | Schriftverkehr | Ereignistyp `schriftverkehr` ohne Wirkung auf die Rechnung, Text verschlüsselt, Chronik nach Richtung filterbar |
| 2 | Rechtsgrund, Notiz, Einschätzung, Ruhen, Bestreiten | Felder an Akte und Gläubiger; Merkmal `ruhend` aus Ereignissen; `forderung_bestritten` bekommt Umfang und Betrag |
| 3 | Wiedervorlagen | Eigene Tabelle, erledigen statt löschen, im Dashboard getrennt von Fristen; die Tabelle `aufgabe` entfällt |
| 4 | Einträge am Gläubiger | Schriftverkehr und Wiedervorlagen hängen an einer Akte oder an einem Gläubiger, nie an „irgendeiner“ Akte; sie gehören dem, der sie anlegt |
| 5 | Vergleich und Erlass | Vier Ereignisse, zwei Merkmale; der Erlass wirkt in der Berechnung und wird mit der Festschreibung gebucht, gegen ein Ertragskonto je Haushalt |
| 6 | Titel | Tabelle `titel` mit Nachweis „liegt vor“ oder „behauptet“, mehrere je Akte; Zustellung und Rechtskraft bleiben Ereignisse |
| 7 | Öffentlich-rechtliche Forderungen | Kennzeichen an der Akte, keine berechnete Verjährung und keine Rechtsbehelfsfrist, dafür ein Hinweis |
| 8 | Vertreter | Eigene Tabelle, der Vertreter einer Akte ergibt sich aus Ereignissen `vertreterwechsel`, mehrere Aktenzeichen je Akte |
| 9 | Stand von Schriftstücken | Bezeichnung, Datum, versendet am, gegenstandslos an der Zuordnung Akte–Dokument; der Inhalt bleibt unveränderlich |
| 10 | Liquiditätsstände | Neues Modul `liquiditaet`, das nur Daten speichert |
| 11 | Verschlüsselung | Alle Langtexte und der Rechtsgrund verschlüsselt; Suche nur im Speicher; Schlüsselwechsel nach M9a erfasst sie |
| 12 | Übernahme | ZIP mit `paket.json` und Dokumenten, streng geprüft, Probelauf, je Akte eine Transaktion, Herkunftsschlüssel, Gegenprobe der Restschuld; Aufruf über ein Skript im Terminal |

## 1 Schriftverkehr und Notizen

**Ereignistyp `schriftverkehr`:**

| Feld | Inhalt |
|---|---|
| Datum | Tag des Schriftstücks, des Anrufs oder der Notiz |
| Uhrzeit | optional, `HH:MM`, in der Zeitzone der Installation |
| Richtung | `eingehend`, `ausgehend`, `intern` |
| Art | optional, eine Zeile bis 300 Zeichen, etwa „Brief“, „E-Mail“, „Telefonat“ |
| Text | Langtext bis 10.000 Zeichen, verschlüsselt |

**Wirkung:** keine. Der Eintrag zählt nicht für Berechnung, Fristen, Verjährung, Status, Merkmale und Anrechnung. Er ist kein `anerkenntnis` und keine `letzte_verfahrenshandlung`. Wer so etwas meint, erfasst das passende Ereignis zusätzlich; die Oberfläche bietet das beim Erfassen an, entscheidet es aber nicht.

**Belege:** über `ereignis_beleg`, wie bei jedem Ereignis (E-43).

**Chronik an der Akte:** alle Ereignisse und Einträge nach Datum und Uhrzeit, filterbar nach Richtung. „Alle“ zeigt auch die Ereignisse ohne Richtung, etwa Zahlungen. Ein Filter nach Art ist möglich, solange die Art im Klartext steht (Abschnitt 11).

**Ändern und Löschen:** Ein Schriftverkehr lässt sich ändern und löschen, anders als eine Zahlung (Kap. 4.5); beides steht im Audit-Log (M9a, E-55), ohne den Text.

**Abgrenzung zum Feld Art:** Die Art ist einzeilig und dient dem Filter; alles Inhaltliche steht im Text. Ob die Art verschlüsselt sein soll, ist Entscheidung 11.

## 2 Rechtsgrund, Notiz, Einschätzung, Ruhen, Bestreiten

**An der Akte:**

| Feld | Inhalt | Verschlüsselt |
|---|---|---|
| Rechtsgrund | bis 1.000 Zeichen, etwa „Kaufvertrag über ein Fahrrad vom …“ | ja |
| Notiz | Langtext bis 20.000 Zeichen | ja |
| Einschätzung | Langtext bis 20.000 Zeichen; die Oberfläche nennt sie „Ihre Einschätzung“ und wertet sie nicht aus | ja |

Die Einschätzung ist ausdrücklich die des Nutzers. Das Programm liest sie nicht, bewertet sie nicht und leitet nichts aus ihr ab (Kap. 1.2).

**Am Gläubiger:**

- Notiz (Langtext, verschlüsselt).
- Art: `originaerglaeubiger`, `inkasso`, `erwerber`, `rechtsanwalt`, `sonstige`.
- Freier Kontakt (Telefon, E-Mail, Ansprechpartner; Abschnitt 8).

**Ruhen:**

- Neue Ereignisse `akte_ruht` und `akte_wieder_aufgenommen` setzen und beenden das berechnete Merkmal `ruhend`; maßgeblich ist das letzte der beiden, wie bei `ratenplan_aktiv` (Kap. 6, E-38).
- Fristen und Verjährung laufen weiter; die Oberfläche sagt das beim Erfassen.
- `ruhend` blendet die Akte im Dashboard nicht aus, setzt sie aber in Listen ans Ende. Warnungen zu Fristen bleiben.

**Bestreiten:** Das Ereignis `forderung_bestritten` gibt es schon; es setzt das Merkmal `bestritten` (Kap. 6). Neu sind:

- Umfang: `ganz` oder `teilweise`.
- Betrag: optional, nur bei `teilweise`, als Text.

Beides ist Angabe, keine Rechengröße: Das Bestreiten ändert die Restschuld nicht.

## 3 Wiedervorlagen

**Zweck:** Termine ohne Norm, die der Nutzer selbst einträgt.

**Kategorien:** `wiedervorlage`, `frist_gegenseite` (eine Frist, die der Nutzer der Gegenseite gesetzt hat), `eigene_frist`, `rechtsbehelf_ausserhalb_katalog` (aus Verfahren, die der Katalog in Kap. 5.4 nicht kennt), `kontrolle`.

**Tabelle `wiedervorlage`:**

| Feld | Inhalt |
|---|---|
| Bezug | Akte oder Gläubiger (Abschnitt 4) |
| Eigentümer | Benutzer, der sie anlegt (M9a) |
| Betreff | eine Zeile bis 300 Zeichen |
| Kategorie | wie oben |
| fällig am | Tag |
| erledigt am | Tag, leer solange offen |
| Notiz | Langtext, verschlüsselt |

- **Erledigen statt Löschen:** Erledigt wird mit einem Tag. Löschen gibt es nur für einen falsch angelegten Eintrag. Beides steht im Audit-Log. Verschieben ändert „fällig am“.
- **Abgrenzung zu Fristen:** Fristen nach Kap. 5.4 werden berechnet und nie gespeichert; das bleibt. Eine Wiedervorlage ist ein eingetragener Termin, keine berechnete Frist. Die Oberfläche nennt sie nie „Frist“ ohne den Zusatz „eingetragen“, zeigt keine Norm und keine Warnstufen nach Kap. 5.4. Sie warnt einheitlich 7 Tage vorher und am Tag selbst.
- **Dashboard:** ein eigenes Widget „Wiedervorlagen“, getrennt vom Widget „Fristen“. Überfällige Wiedervorlagen stehen oben.
- **Tabelle `aufgabe` (Kap. 4.5):** Sie ist nicht umgesetzt; die Nachwirkungs-Aufgaben werden berechnet (Kap. 6, E-38) und bleiben es. Was `aufgabe` darüber hinaus tragen sollte, ein vom Nutzer gesetzter Termin, deckt die Wiedervorlage ab. **Empfehlung:** `aufgabe` aus Kap. 4.5 streichen.

## 4 Einträge am Gläubiger

Schriftverkehr und Wiedervorlagen dürfen am Gläubiger hängen; die Akte ist dann leer. Eine Zuordnung an „irgendeine“ Akte des Gläubigers gibt es nicht.

**Ereignismodell:**

- Variante A: `ereignis` bekommt neben der Akte einen optionalen Gläubiger. Genau eines von beiden ist gesetzt; ohne Akte ist nur `schriftverkehr` erlaubt (Prüfung in der Datenbank). Alle Rechnungen lesen weiter nur Ereignisse ihrer Akte. Belege laufen über `ereignis_beleg`. Dafür muss ein Dokument auch zu einem Gläubiger gehören dürfen statt zu einer Akte; E-43 wird entsprechend erweitert, mit einer Tabelle `glaeubiger_dokument` neben `akte_dokument`. Der zusammengesetzte Fremdschlüssel von `ereignis_beleg` (Ereignis und Akte) weicht einem Trigger, der prüft, dass Ereignis und Dokument zur selben Akte oder zum selben Gläubiger gehören.
- Variante B: Einträge am Gläubiger stehen in einer eigenen Tabelle mit eigener Belegtabelle. Das Modell der Ereignisse bleibt unberührt, aber es gibt zwei Arten Schriftverkehr mit doppeltem Code.
- **Empfehlung: A.** Ein Begriff „Schriftverkehr“, eine Chronik, eine Belegtabelle.

**Rechte (M9a, E-53, E-54):**

- Ein Eintrag an einer Akte folgt den Rechten der Akte.
- Ein Eintrag am Gläubiger gehört dem, der ihn anlegt. In `haushalt_getrennt` sieht nur er ihn. Sonst sähe ein anderer Benutzer, der denselben Gläubiger hat, Schriftverkehr, der nicht seiner ist. In `haushalt_gemeinsam` sehen ihn alle.
- Freigaben für Einträge am Gläubiger gibt es in M9b nicht.

**Anzeige:**

- Die Seite des Gläubigers zeigt seine Einträge und, als Liste mit Verweis, die Einträge seiner sichtbaren Akten.
- Die Chronik einer Akte zeigt die Einträge am Gläubiger nicht, bietet aber einen Verweis darauf.

## 5 Vergleich und Erlass

Gemeint ist der außergerichtliche Vergleich. Ein gerichtlicher Vergleich oder eine vollstreckbare Urkunde ist ein Titel und bleibt `errichtung_titel` (Kap. 6).

**Ereignisse:**

| Ereignis | Angaben |
|---|---|
| `vergleich_angeboten` | von wem (`glaeubiger`, `schuldner`), Betrag, gültig bis (optional) |
| `vergleich_vereinbart` | Betrag, zahlbar bis, Rate (optional) |
| `vergleich_gescheitert` | – |
| `erlass` | Umfang `rest` oder `betrag`; bei `betrag` der Betrag |

**Merkmale (Kap. 6), berechnet:**

- `vergleich_offen`: gesetzt durch `vergleich_angeboten`. Es endet mit `vergleich_vereinbart` oder `vergleich_gescheitert` oder nach dem Tag „gültig bis“.
- `vergleich_vereinbart`: gesetzt durch `vergleich_vereinbart`. Es endet mit `vergleich_gescheitert` oder mit einem `erlass`, der die Restschuld auf 0,00 € bringt.
- Erreichen die Zahlungen seit der Vereinbarung den Vergleichsbetrag, zeigt das System einen Hinweis: „Vergleichsbetrag erreicht. Den Erlass des Rests erfassen?“ Den Erlass erfasst es nicht selbst, denn ob und wann der Rest erlassen ist, steht in der Vereinbarung, nicht im Programm.
- Eine Rate im Vergleich erscheint im Widget „Raten“ wie die Rate eines Ratenplans. Das Merkmal `ratenplan_aktiv` setzt sie nicht.

**Wirkung des Erlasses:**

- Ein Erlass mindert die Restschuld ohne Zahlung.
- Erreicht die Restschuld durch einen Erlass 0,00 €, ist das ein Ausgleich mit Nachwirkung nach Kap. 6; Ausgleichstag ist der Tag des Erlasses. Kap. 6 sagt bisher „erreicht durch Zahlungen“ und wird um „oder einen Erlass“ ergänzt.
- Wird der Erlass storniert oder gelöscht, gilt wieder der Status aus den Ereignissen (E-37).
- `erlass` mit Umfang `rest` mindert alle offenen Bestandteile am Tag des Erlasses auf null; ab dem Folgetag laufen keine Zinsen mehr.

**Buchung, Varianten:**

- **Variante A – bei Erfassung gegen ein Ertragskonto.** Je Haushalt kommt ein Konto „Erlass“ dazu (Ertrag, `verbindlichkeiten.erlass`). Der Erlass wird bei Erfassung auf das Zahlungskonto der Akte gebucht, Soll Zahlungen, Haben Erlass, und geht wie eine Zahlung in die Anrechnung.
  - Vorteile: Im Hauptbuch sofort sichtbar. Die Anrechnung kennt den Fall schon.
  - Nachteile: Ein Erlass ist keine Zahlung. Mit Umfang `rest` ist der Betrag bei Erfassung erst durch die Berechnung bekannt und ändert sich, wenn spätere Ereignisse die Berechnung ändern; die gebuchte Zahl wäre dann falsch und müsste storniert und neu gebucht werden.
- **Variante B – in der Berechnung, gebucht mit der Festschreibung.** Der Erlass ist ein Schritt der Berechnung (Kap. 5.2): am Tag des Erlasses nach Zinsen und Anrechnung der Zahlungen bis dahin. Gebucht wird er wie Zinsen und Anrechnung erst mit einer Festschreibung, als Art `verbindlichkeiten.erlass`, Soll die Bestandteile, Haben das Ertragskonto „Erlass“ je Haushalt. Ändert sich die Berechnung für einen festgeschriebenen Zeitraum, gleicht die nächste Festschreibung mit einer Korrekturbuchung aus (E-25), wie bei Zinsen und Anrechnung.
  - Vorteile: dasselbe Muster wie Zinsen und Anrechnung (E-21). Keine falsche Zahl im Hauptbuch. Funktioniert auch für `rest`.
  - Nachteile: Bis zur Festschreibung steht der Erlass nur in der Berechnung, nicht im Hauptbuch; das gilt heute schon für Zinsen und Anrechnung.
- **Empfehlung: B.**

**Verteilung eines Teilerlasses** (Umfang `betrag`):

- Variante 1: nach der Anrechnungsregel der Akte (Kap. 5.3), wie eine Zahlung am selben Tag.
- Variante 2: auf Bestandteile, die der Nutzer beim Erfassen nennt, etwa „nur Zinsen“.
- Variante 3: Variante 1 als Vorgabe, Variante 2 auf Wunsch.
- **Empfehlung: 3.** Welche Verteilung rechtlich zutrifft, wenn der Gläubiger nichts bestimmt, ist ein offener Prüfpunkt (Abschnitt 14.2); bis zur Klärung gilt die Anrechnungsregel der Akte als Vorgabe.

**Golden-Fall (nur beschrieben):** Eine Hauptforderung mit Zinsregel, eine Teilzahlung, danach `vergleich_vereinbart` über einen Betrag unter der Restschuld. Eine zweite Zahlung erreicht den Vergleichsbetrag, dann folgt `erlass` mit Umfang `rest`.

- Erwartet werden: der Rechenweg bis zum Erlass, die Anrechnung beider Zahlungen, der erlassene Betrag je Bestandteil, Restschuld 0,00 €, Ausgleichstag gleich Tag des Erlasses, und keine Zinsen ab dem Folgetag.
- Die Buchungen einer Festschreibung nach dem Erlass gehören ebenfalls zu den Erwartungen.
- Die Erwartungswerte berechnet eine KI außerhalb dieser Sitzung auf zwei unabhängigen Wegen (CLAUDE.md, Golden Files, `konstruiert/`).

## 6 Titel

**Tabelle `titel`** (ersetzt die Skizze in Kap. 4.5):

| Feld | Inhalt |
|---|---|
| Akte | mehrere Titel je Akte |
| Art | `vollstreckungsbescheid`, `urteil`, `versaeumnisurteil`, `kostenfestsetzungsbeschluss`, `vergleich_gerichtlich`, `vollstreckbare_urkunde`, `verwaltungsakt`, `sonstiger`, `unbekannt` |
| Stelle | Gericht oder Behörde, eine Zeile |
| Land | Kürzel nach ISO 3166-2:DE, optional |
| Aktenzeichen | eine Zeile |
| erlassen am | Tag, optional |
| Nachweis | `liegt_vor` oder `behauptet` |

- Zustellung und Rechtskraft bleiben Ereignisse (`zustellung_*`, `rechtskraft`). Sie bekommen optional einen Verweis auf den Titel, auf den sie sich beziehen. Aus Kap. 4.5 entfallen „zugestellt am“ und „rechtskräftig am“ an `titel`.
- Die Titelart an `akte` (Kap. 4.5, nicht umgesetzt) entfällt; es zählen die Titel der Akte.
- **Nachweis „behauptet“:** Der Gläubiger nennt einen Titel, eine Kopie liegt nicht vor. Die Oberfläche zeigt das deutlich und schlägt V-01 vor (Auskunft, Kap. 9). Die Berechnung behandelt einen behaupteten Titel nicht anders als einen vorliegenden. Ob sie das sollte, entscheidet Henry (Entscheidung 6).
- Die Art `verwaltungsakt` führt zu Abschnitt 7.

## 7 Öffentlich-rechtliche Forderungen

- An der Akte gibt es das Kennzeichen „öffentlich-rechtlich“. Es wird erfasst und angezeigt, mehr nicht.
- **Keine berechnete Verjährung und keine berechnete Rechtsbehelfsfrist.** Stattdessen ein Hinweis an der Akte, als Vorschlag: „Für öffentlich-rechtliche Forderungen berechnet der Finanzmanager weder Verjährung noch Rechtsbehelfsfristen. Fristen tragen Sie als Wiedervorlage ein.“
- Zinsen, Anrechnung und Restschuld rechnet das Programm wie bei jeder Akte. Ob das passt, gehört zum offenen Prüfpunkt.
- Normen ergänzt der Entwurf nicht. Was für solche Forderungen gilt, ist offen (Abschnitt 14.2).

## 8 Vertreter

**Tabelle `vertreter`:** Haushalt, Art (`inkasso`, `rechtsanwalt`, `sonstige`), Name, Anschrift (Zeilen, PLZ, Ort), Kontakt (Telefon, E-Mail, Ansprechpartner), Notiz (Langtext, verschlüsselt).

**Vertreter je Akte statt je Gläubiger:**

- Variante A: eine Spalte „Vertreter“ an der Akte, die der Nutzer überschreibt. Einfach, aber die Geschichte geht verloren.
- Variante B: Ereignis `vertreterwechsel` mit dem neuen Vertreter (oder „keiner“, dann schreibt der Gläubiger selbst). Der Vertreter einer Akte zu einem Tag ergibt sich aus dem letzten solchen Ereignis bis zu diesem Tag.
- **Empfehlung: B**, passend zu „berechnet aus Ereignissen“ (E-38). Der erste Vertreter einer Akte ist ein `vertreterwechsel` am Tag der Beauftragung, wenn bekannt, sonst am Tag der Eröffnung.

**Aktenzeichen:**

- Neue Tabelle `akte_aktenzeichen`: Akte, Stelle (`glaeubiger`, `vertreter` mit Verweis, `gericht`, `gerichtsvollzieher`, `behoerde`, `sonstige`), Aktenzeichen. Eine Akte hat beliebig viele.
- Das bisherige `akte.aktenzeichen_glaeubiger` wird zur ersten Zeile mit Stelle `glaeubiger`.
- Das Aktenzeichen an einem Titel bleibt am Titel.

**Gläubiger:** Die Felder `vertreter` und `kontakt` am Gläubiger, bisher freier Text, werden ersetzt durch Ansprechpartner, Telefon und E-Mail. Bestehende Einträge im Feld `vertreter` übernimmt die Migration in die Notiz am Gläubiger, damit nichts verloren geht.

**Schreiben (Kap. 9):** Der Empfängervorschlag ist der Vertreter der Akte am Tag des Schreibens, sonst der Gläubiger. Der Vorschlag bleibt änderbar, ein freier Empfänger bleibt möglich. Das Aktenzeichen im Schreiben ist das des Empfängers, wenn es eines gibt.

## 9 Stand von Schriftstücken

An der Zuordnung Akte–Dokument (`akte_dokument`, Modul) kommen dazu:

| Feld | Inhalt |
|---|---|
| Bezeichnung | Langtext bis 2.000 Zeichen, verschlüsselt |
| Datum des Schreibens | Tag, optional |
| versendet am | Tag, optional |
| gegenstandslos | ja/nein, etwa für einen überholten Entwurf |

- Die Datei und ihr Inhalt bleiben unveränderlich (E-43). Die Felder oben sind Angaben über das Dokument; sie lassen sich ändern und stehen im Audit-Log.
- Rechte der Laufzeitrolle: Sie darf an `akte_dokument` nur diese vier Felder ändern, sonst nichts; die Datenbank setzt das mit Spaltenrechten durch, wie bei `buchung` und `posting` (E-19). Das Feld `entwurf` (Migration 0011, Kap. 9) bleibt, wie es ist; „gegenstandslos“ ist etwas anderes: ein Entwurf kann versendet werden, ein gegenstandsloses Schriftstück ist erledigt.
- **Andere Formate:** DOCX, Markdown und Ähnliches werden vor dem Import in PDF umgewandelt, außerhalb des Programms. E-43 bleibt: PDF, JPEG und PNG bis 20 MiB. Eine Umwandlung im Programm über Gotenberg wäre möglich, gehört aber nicht zu M9b.

## 10 Liquiditätsstände (nur Daten)

**Neues Modul `liquiditaet`** (`backend/app/module/liquiditaet/`), weder Verbindlichkeiten noch Kern.

**Tabelle `liquiditaetsstand`:**

| Feld | Inhalt |
|---|---|
| Haushalt, Eigentümer | Eigentümer ist der Benutzer, der den Stand anlegt (M9a) |
| Stichtag | Tag |
| pfändbares Einkommen | Betrag je Monat, Wert des Nutzers, optional |
| verfügbare Einmalsumme | Betrag, optional |
| Quote eines Insolvenzplans | Prozent als Text, Wert des Nutzers, optional |
| Notiz | Langtext, verschlüsselt |

- **Keine Berechnung:** keine Pfändungstabelle und keine Auswertung. Die Werte sind die des Nutzers. Die Rechnung kommt später als Ausbau dieses Moduls. Kap. 1.2 bleibt unberührt: Insolvenzverfahren bleiben Nicht-Ziel; die Quote ist nur eine Zahl des Nutzers.
- **Modulgrenzen (CLAUDE.md):** Das Modul importiert nichts aus `verbindlichkeiten` und umgekehrt. Es meldet beim Kern an: seine Tabelle für das Audit-Log, seine verschlüsselten Spalten (Abschnitt 11), ein Dashboard-Widget „Liquidität“ (jüngster Stand) und seinen Abschnitt der Übernahme (Abschnitt 12). import-linter bekommt eine Regel, dass sich die Module nicht gegenseitig importieren.
- **Rechte:** In `haushalt_getrennt` sieht jeder nur seine Stände, in `haushalt_gemeinsam` alle.

## 11 Verschlüsselung

**Was verschlüsselt wird** (AES-256-GCM mit dem Haushaltsschlüssel, wie Dokumente und der gemerkte Absender, Kap. 11.1):

- Text des Schriftverkehrs
- Rechtsgrund, Notiz und Einschätzung an der Akte
- Notiz am Gläubiger und am Vertreter
- Notiz der Wiedervorlage
- Bezeichnung eines Dokuments
- Notiz des Liquiditätsstands

**Wie:**

- Je Spalte stehen Nonce, Geheimtext und Tag, dazu die Schlüsselversion.
- Die Zusatzdaten nennen Tabelle, Spalte, Zeile und Schlüsselversion. In eine andere Zeile oder Spalte kopiert, lässt sich der Text nicht öffnen.
- Lässt er sich nicht öffnen, zeigt die Oberfläche „nicht lesbar“, statt die Seite abzubrechen.

**Klartext bleiben:**

- Namen von Gläubiger und Vertreter, weil Listen und Sortierung sie brauchen.
- Betreff einer Wiedervorlage und Art des Schriftverkehrs, weil Dashboard und Filter sie brauchen.

Ob diese zwei auch verschlüsselt werden, ist Entscheidung 11. Der Preis wäre: das Dashboard entschlüsselt sie in jeder Anfrage, und der Filter nach Art läuft im Speicher.

**Folgen:**

- **Suche:** Die Datenbank kann in verschlüsselten Texten nicht suchen. Eine Suche entschlüsselt in der Anfrage die Texte der sichtbaren Akten und filtert im Speicher; ein Suchindex entsteht nicht, weil er den Klartext wieder speicherte. Bei den Mengen eines Haushalts reicht das. Die Suchbegriffe stehen nie in einer URL, damit sie nicht in Zugriffsprotokollen landen: Gesucht wird per POST.
- **Sicherung:** Der Dump enthält nur Geheimtext. Das Format bleibt gleich.
- **Wiederherstellung:** Die Stichprobe des Prüflaufs (Kap. 11.1) entschlüsselt zusätzlich bis zu 5 verschlüsselte Texte.
- **M9a, Schlüsselwechsel (E-52):** Er muss alle diese Spalten neu verschlüsseln. Damit der Kern das kann, ohne die Module zu kennen, meldet jedes Modul seine verschlüsselten Spalten beim Kern an. Der Schlüsselwechsel geht diese Liste durch. Das gilt rückwirkend auch für `absender`.
- **Protokolle:** Texte stehen nie in Protokollen, Fehlermeldungen oder Antworten auf Fehler. Das Audit-Log nennt nur den Namen des Felds.
- **Übernahme:** Die Texte kommen im Klartext im Paket und werden beim Schreiben verschlüsselt (Abschnitt 12). Das Paket selbst speichert das Programm nicht.

## 12 Übernahme aus anderen Programmen

### 12.1 Grundsätze

- **Streng:** Unbekannte Felder, unbekannte Werte und Werte ohne Ziel führen zum Abbruch mit Bericht, nie zum Weglassen.
- **Probelauf:** Er schreibt nichts, rechnet alles und berichtet. Jede Akte läuft in einer Transaktion, die am Ende zurückgerollt wird; Dokumente werden nur gelesen und geprüft.
- **Echter Lauf:** je Akte eine Transaktion. Scheitert eine Akte, bleiben die übrigen; der Bericht nennt, welche.
- **Herkunftsschlüssel:** je Gläubiger, Vertreter und Akte, je Haushalt eindeutig (Tabelle `herkunft`: Haushalt, Art, Schlüssel, Ziel). Ein zweiter Lauf legt nichts doppelt an. Eine Akte mit bekanntem Schlüssel überspringt er und meldet sie als „schon übernommen“. Geändert wird eine übernommene Akte nur noch in der Oberfläche; ein zweiter Lauf ändert nichts.
- **Gegenprobe:** Jede Akte kann einen Vergleichswert mitbringen, die Restschuld zu einem Stichtag. Weicht die berechnete Restschuld ab, wird die Akte nicht übernommen, und der Bericht nennt die Differenz. Übernommen wird sie trotzdem nur, wenn das Paket die Abweichung ausdrücklich bestätigt, mit Begründung. Die Begründung wird verschlüsselt als Notiz der Akte abgelegt.
- **Vollständig:** Jede Akte bringt ihre ganze Historie mit, auch eine erledigte. Ein Ereignis `ausgleich` oder `akte_geschlossen` ohne die Zahlungen, die zum Ausgleich führen, scheitert an der Gegenprobe oder am Statusmodell; einen Weg „erledigt ohne Rechenweg“ gibt es nicht.
- **Bericht und Protokolle:** keine Namen, keine Aktenzeichen, keine Beträge mit Personenbezug. Der Bericht nennt Akten über ihren Herkunftsschlüssel und Stellen im Paket als JSON-Pointer (`/akten/3/zahlungen/2`). Herkunftsschlüssel müssen deshalb undurchsichtig sein (Muster `^[A-Za-z0-9_-]{1,64}$`); die Anleitung sagt, dass sie keine Namen enthalten sollen. Differenzen der Gegenprobe zeigt der Bericht nur in der Ausgabe des Werkzeugs, nie im Protokoll. Protokolle enthalten nur Zahlen: gelesen, übernommen, übersprungen, gescheitert.
- **Rechte (M9a):** Eigentümer der übernommenen Akten, Gläubiger und Einträge ist der Benutzer, der übernimmt. Jede Änderung steht im Audit-Log, als Aktion `uebernommen`.
- **Modulgrenzen:** Der Kern liest das Paket, prüft den Rahmen, führt Transaktionen und Bericht und reicht jeden Abschnitt an das Modul, das ihn angemeldet hat (`verbindlichkeiten`, `liquiditaet`). Fachlogik bleibt im Modul. Ein Abschnitt, für den kein Modul angemeldet ist, führt zum Abbruch.
- **Tag der Eröffnung:** Er entscheidet, ob Kosten neue Kosten oder Teil der Altlast sind (Kap. 4.3). Bei einer Übernahme wäre das sonst immer der Tag der Übernahme. Das Paket kann ihn je Akte mitgeben (`eroeffnet_am`), Vorgabe ist der Tag der Übernahme (Entscheidung 14).
- **Festschreibungen** übernimmt das Paket nicht. Festgeschrieben wird nach der Übernahme in der Oberfläche.

### 12.2 Aufruf

- Variante A: Hochladen in der Oberfläche. Nachteil: die Grenze von 20 MiB je Anfrage (nginx, E-43) und lange Anfragen.
- Variante B: Skript im Terminal, `uebernehmen.sh paket.zip [--probelauf]` (unter Windows `uebernehmen.ps1`), im Dienst `werkzeug` wie `sichern.sh`. Es fragt nach Anmeldename und Passwort; damit öffnet es den Haushaltsschlüssel, wie die Anmeldung. Es läuft mit der Laufzeitrolle und setzt den Benutzer für das Audit-Log.
- **Empfehlung: B.** Wer einen Altbestand übernimmt, hat das Paket ohnehin auf dem Rechner der Installation.

### 12.3 Paket

Ein ZIP-Archiv:

- `paket.json` (UTF-8, nach dem Schema unten)
- `dokumente/<Name>` mit den Dateien, auf die `paket.json` verweist

Das Programm prüft:

- Je Dokument SHA-256, Art am Inhalt und Größe (E-43).
- Keine Pfade außerhalb von `dokumente/`, keine Verweise ohne Datei und keine Dateien ohne Verweis.
- Höchstens 10.000 Einträge im Archiv und ein Verhältnis von entpackter zu gepackter Größe von höchstens 100, gegen präparierte Archive.

Beträge stehen als Text in Euro mit Punkt als Dezimaltrennzeichen und höchstens zwei Nachkommastellen (`"1250.00"`), Zinssätze als Text in Prozent (`"5.00"`), Daten als `JJJJ-MM-TT`.

### 12.4 JSON-Schema

Das Schema legt Aufbau und Felder fest. Welche Angaben ein Ereignis je Typ trägt, prüft das Programm wie bei der API (Kap. 4.5, `ereignis`), denn je Typ unterscheiden sie sich. Auch dort führt jede unbekannte Angabe zum Abbruch.

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "finanzmanager-uebernahme-1",
  "title": "Übernahmepaket des Finanzmanagers, Fassung 1",
  "type": "object",
  "additionalProperties": false,
  "required": ["format", "fassung", "glaeubiger", "akten"],
  "properties": {
    "format": { "const": "finanzmanager-uebernahme" },
    "fassung": { "const": 1 },
    "glaeubiger": { "type": "array", "items": { "$ref": "#/$defs/glaeubiger" } },
    "vertreter": { "type": "array", "items": { "$ref": "#/$defs/vertreter" } },
    "akten": { "type": "array", "items": { "$ref": "#/$defs/akte" } },
    "eintraege_am_glaeubiger": { "type": "array", "items": { "$ref": "#/$defs/eintrag_am_glaeubiger" } },
    "liquiditaet": { "type": "array", "items": { "$ref": "#/$defs/liquiditaetsstand" } }
  },
  "$defs": {
    "herkunft": { "type": "string", "pattern": "^[A-Za-z0-9_-]{1,64}$" },
    "betrag": { "type": "string", "pattern": "^[0-9]{1,15}(\\.[0-9]{1,2})?$" },
    "prozent": { "type": "string", "pattern": "^-?[0-9]{1,3}(\\.[0-9]{1,4})?$" },
    "datum": { "type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$" },
    "zeile": { "type": "string", "minLength": 1, "maxLength": 300, "pattern": "^[^\\u0000-\\u001f]*$" },
    "langtext": { "type": "string", "maxLength": 20000 },
    "anschrift": {
      "type": "object", "additionalProperties": false, "required": ["zeilen"],
      "properties": {
        "zeilen": { "type": "array", "items": { "$ref": "#/$defs/zeile" }, "maxItems": 4 },
        "plz": { "type": "string", "pattern": "^[0-9]{5}$" },
        "ort": { "$ref": "#/$defs/zeile" }
      }
    },
    "kontakt": {
      "type": "object", "additionalProperties": false,
      "properties": {
        "ansprechpartner": { "$ref": "#/$defs/zeile" },
        "telefon": { "$ref": "#/$defs/zeile" },
        "email": { "$ref": "#/$defs/zeile" }
      }
    },
    "beleg": { "type": "string", "description": "Schlüssel eines Dokuments der Akte" },
    "glaeubiger": {
      "type": "object", "additionalProperties": false, "required": ["herkunft", "name", "art"],
      "properties": {
        "herkunft": { "$ref": "#/$defs/herkunft" },
        "name": { "$ref": "#/$defs/zeile" },
        "art": { "enum": ["originaerglaeubiger", "inkasso", "erwerber", "rechtsanwalt", "sonstige"] },
        "anschrift": { "$ref": "#/$defs/anschrift" },
        "iban": { "type": "string", "pattern": "^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$" },
        "kontakt": { "$ref": "#/$defs/kontakt" },
        "notiz": { "$ref": "#/$defs/langtext" }
      }
    },
    "vertreter": {
      "type": "object", "additionalProperties": false, "required": ["herkunft", "name", "art"],
      "properties": {
        "herkunft": { "$ref": "#/$defs/herkunft" },
        "name": { "$ref": "#/$defs/zeile" },
        "art": { "enum": ["inkasso", "rechtsanwalt", "sonstige"] },
        "anschrift": { "$ref": "#/$defs/anschrift" },
        "kontakt": { "$ref": "#/$defs/kontakt" },
        "notiz": { "$ref": "#/$defs/langtext" }
      }
    },
    "akte": {
      "type": "object", "additionalProperties": false,
      "required": ["herkunft", "glaeubiger", "parameter", "bestandteile", "ereignisse", "zahlungen"],
      "properties": {
        "herkunft": { "$ref": "#/$defs/herkunft" },
        "glaeubiger": { "$ref": "#/$defs/herkunft" },
        "eroeffnet_am": { "$ref": "#/$defs/datum" },
        "verbraucherdarlehen": { "type": "boolean" },
        "oeffentlich_rechtlich": { "type": "boolean" },
        "parameter": {
          "type": "object", "additionalProperties": false,
          "required": ["anrechnung", "tageszaehlung", "zinsbeginn", "zahltag", "teilung"],
          "properties": {
            "anrechnung": { "enum": ["bgb_367", "bgb_497", "individuell"] },
            "reihenfolge": { "type": "array", "items": { "type": "string" } },
            "tageszaehlung": { "enum": ["act_365", "act_act", "act_360", "30_360"] },
            "zinsbeginn": { "enum": ["genannter_tag", "folgetag"] },
            "zahltag": { "enum": ["alter_betrag", "verminderter_betrag"] },
            "teilung": { "enum": ["kalender", "satzwechsel"] },
            "teilungstage": { "type": "array", "items": { "$ref": "#/$defs/datum" } }
          }
        },
        "rechtsgrund": { "type": "string", "maxLength": 1000 },
        "notiz": { "$ref": "#/$defs/langtext" },
        "einschaetzung": { "$ref": "#/$defs/langtext" },
        "aktenzeichen": {
          "type": "array",
          "items": {
            "type": "object", "additionalProperties": false, "required": ["stelle", "aktenzeichen"],
            "properties": {
              "stelle": { "enum": ["glaeubiger", "vertreter", "gericht", "gerichtsvollzieher", "behoerde", "sonstige"] },
              "vertreter": { "$ref": "#/$defs/herkunft" },
              "aktenzeichen": { "$ref": "#/$defs/zeile" }
            }
          }
        },
        "titel": {
          "type": "array",
          "items": {
            "type": "object", "additionalProperties": false, "required": ["schluessel", "art", "nachweis"],
            "properties": {
              "schluessel": { "type": "string" },
              "art": { "enum": ["vollstreckungsbescheid", "urteil", "versaeumnisurteil", "kostenfestsetzungsbeschluss",
                                "vergleich_gerichtlich", "vollstreckbare_urkunde", "verwaltungsakt", "sonstiger", "unbekannt"] },
              "stelle": { "$ref": "#/$defs/zeile" },
              "land": { "type": "string", "pattern": "^DE-[A-Z]{2}$" },
              "aktenzeichen": { "$ref": "#/$defs/zeile" },
              "erlassen_am": { "$ref": "#/$defs/datum" },
              "nachweis": { "enum": ["liegt_vor", "behauptet"] }
            }
          }
        },
        "bestandteile": {
          "type": "array", "minItems": 1,
          "items": {
            "type": "object", "additionalProperties": false, "required": ["kennung", "art", "betrag"],
            "properties": {
              "kennung": { "type": "string", "pattern": "^[a-z0-9_-]{1,64}$" },
              "art": { "enum": ["hauptforderung", "zinsen", "kosten_vorgerichtlich", "kosten_verfahren", "kosten_vollstreckung"] },
              "betrag": { "$ref": "#/$defs/betrag" },
              "entstanden_am": { "$ref": "#/$defs/datum" },
              "faellig_am": { "$ref": "#/$defs/datum" },
              "kenntnis_am": { "$ref": "#/$defs/datum" },
              "zinsregeln": {
                "type": "array",
                "items": {
                  "type": "object", "additionalProperties": false, "required": ["typ", "ab"],
                  "properties": {
                    "typ": { "enum": ["gesetzlich_288_1", "gesetzlich_288_2", "kostenfestsetzung", "basiszins_plus", "fest", "keine"] },
                    "aufschlag": { "$ref": "#/$defs/prozent" },
                    "satz": { "$ref": "#/$defs/prozent" },
                    "ab": { "$ref": "#/$defs/datum" },
                    "bis": { "$ref": "#/$defs/datum" },
                    "quelle": { "$ref": "#/$defs/zeile" }
                  }
                }
              }
            }
          }
        },
        "zahlungen": {
          "type": "array",
          "items": {
            "type": "object", "additionalProperties": false, "required": ["datum", "betrag"],
            "properties": {
              "datum": { "$ref": "#/$defs/datum" },
              "betrag": { "$ref": "#/$defs/betrag" },
              "zurueckgegeben": { "type": "boolean", "description": "Rücklastschrift (P-17)" },
              "belege": { "type": "array", "items": { "$ref": "#/$defs/beleg" } }
            }
          }
        },
        "ereignisse": {
          "type": "array",
          "items": {
            "type": "object", "additionalProperties": false, "required": ["typ", "datum"],
            "properties": {
              "typ": { "type": "string", "description": "Ereignistyp aus Kap. 4.5 oder aus diesem Entwurf; unbekannt führt zum Abbruch" },
              "datum": { "$ref": "#/$defs/datum" },
              "uhrzeit": { "type": "string", "pattern": "^[0-2][0-9]:[0-5][0-9]$" },
              "titel": { "type": "string", "description": "Schlüssel eines Titels der Akte, bei Zustellung und Rechtskraft" },
              "angaben": { "type": "object", "description": "je Typ wie in der API; unbekannte Angaben führen zum Abbruch" },
              "text": { "type": "string", "maxLength": 10000, "description": "nur bei schriftverkehr" },
              "belege": { "type": "array", "items": { "$ref": "#/$defs/beleg" } }
            }
          }
        },
        "wiedervorlagen": { "type": "array", "items": { "$ref": "#/$defs/wiedervorlage" } },
        "dokumente": {
          "type": "array",
          "items": {
            "type": "object", "additionalProperties": false, "required": ["schluessel", "datei", "sha256"],
            "properties": {
              "schluessel": { "type": "string" },
              "datei": { "type": "string", "pattern": "^dokumente/[^/]{1,255}$" },
              "sha256": { "type": "string", "pattern": "^[0-9a-f]{64}$" },
              "bezeichnung": { "type": "string", "maxLength": 2000 },
              "datum_des_schreibens": { "$ref": "#/$defs/datum" },
              "versendet_am": { "$ref": "#/$defs/datum" },
              "gegenstandslos": { "type": "boolean" }
            }
          }
        },
        "vergleichswert": {
          "type": "object", "additionalProperties": false, "required": ["stichtag", "restschuld"],
          "properties": {
            "stichtag": { "$ref": "#/$defs/datum" },
            "restschuld": { "$ref": "#/$defs/betrag" },
            "abweichung_bestaetigt": { "type": "boolean" },
            "begruendung": { "type": "string", "maxLength": 2000 }
          }
        }
      }
    },
    "wiedervorlage": {
      "type": "object", "additionalProperties": false, "required": ["betreff", "kategorie", "faellig_am"],
      "properties": {
        "betreff": { "$ref": "#/$defs/zeile" },
        "kategorie": { "enum": ["wiedervorlage", "frist_gegenseite", "eigene_frist", "rechtsbehelf_ausserhalb_katalog", "kontrolle"] },
        "faellig_am": { "$ref": "#/$defs/datum" },
        "erledigt_am": { "$ref": "#/$defs/datum" },
        "notiz": { "$ref": "#/$defs/langtext" }
      }
    },
    "eintrag_am_glaeubiger": {
      "type": "object", "additionalProperties": false, "required": ["glaeubiger"],
      "properties": {
        "glaeubiger": { "$ref": "#/$defs/herkunft" },
        "schriftverkehr": { "type": "array", "items": { "type": "object" }, "description": "wie Ereignis schriftverkehr, ohne Belege" },
        "wiedervorlagen": { "type": "array", "items": { "$ref": "#/$defs/wiedervorlage" } }
      }
    },
    "liquiditaetsstand": {
      "type": "object", "additionalProperties": false, "required": ["stichtag"],
      "properties": {
        "stichtag": { "$ref": "#/$defs/datum" },
        "pfaendbares_einkommen": { "$ref": "#/$defs/betrag" },
        "einmalsumme": { "$ref": "#/$defs/betrag" },
        "insolvenzplanquote": { "$ref": "#/$defs/prozent" },
        "notiz": { "$ref": "#/$defs/langtext" }
      }
    }
  }
}
```

Die Aufzählungen der Aktenparameter, Bestandteilarten und Zinsregeltypen oben sind die Werte, die die API heute annimmt (`domain/begriffe.py`); kommen dort Werte dazu, gelten sie auch hier. Die Umsetzung erzeugt das Schema aus denselben Pydantic-Modellen wie die API, damit es nicht auseinanderläuft. Das ist der erste PR der Etappe (Abschnitt 14.3).

### 12.5 Beispiel (erfunden)

```json
{
  "format": "finanzmanager-uebernahme",
  "fassung": 1,
  "glaeubiger": [
    { "herkunft": "G-001", "name": "Muster Versand GmbH", "art": "originaerglaeubiger",
      "anschrift": { "zeilen": ["Beispielweg 1"], "plz": "12345", "ort": "Musterstadt" } }
  ],
  "vertreter": [
    { "herkunft": "V-001", "name": "Muster Inkasso", "art": "inkasso",
      "kontakt": { "telefon": "0000 000000" } }
  ],
  "akten": [
    {
      "herkunft": "A-001",
      "glaeubiger": "G-001",
      "eroeffnet_am": "2021-03-01",
      "parameter": { "anrechnung": "bgb_367", "tageszaehlung": "act_365",
                     "zinsbeginn": "genannter_tag", "zahltag": "alter_betrag", "teilung": "kalender" },
      "rechtsgrund": "Bestellung vom 10.01.2021",
      "aktenzeichen": [ { "stelle": "vertreter", "vertreter": "V-001", "aktenzeichen": "AZ-0001" } ],
      "titel": [ { "schluessel": "T1", "art": "vollstreckungsbescheid", "stelle": "Amtsgericht Musterstadt",
                   "aktenzeichen": "00-0000000-0-0", "erlassen_am": "2021-06-01", "nachweis": "liegt_vor" } ],
      "bestandteile": [
        { "kennung": "hauptforderung", "art": "hauptforderung", "betrag": "500.00",
          "entstanden_am": "2021-01-10", "faellig_am": "2021-02-10",
          "zinsregeln": [ { "typ": "gesetzlich_288_1", "ab": "2021-02-11" } ] }
      ],
      "zahlungen": [ { "datum": "2022-04-01", "betrag": "200.00" } ],
      "ereignisse": [
        { "typ": "vertreterwechsel", "datum": "2021-03-01", "angaben": { "vertreter": "V-001" } },
        { "typ": "zustellung_vollstreckungsbescheid", "datum": "2021-06-05", "titel": "T1" },
        { "typ": "schriftverkehr", "datum": "2022-05-02", "uhrzeit": "10:15",
          "angaben": { "richtung": "ausgehend", "art": "Brief" }, "text": "Vergleich über 300,00 € angeboten." },
        { "typ": "vergleich_angeboten", "datum": "2022-05-02",
          "angaben": { "von": "schuldner", "betrag": "300.00", "gueltig_bis": "2022-05-31" } },
        { "typ": "vergleich_vereinbart", "datum": "2022-05-20",
          "angaben": { "betrag": "300.00", "zahlbar_bis": "2022-06-30" } }
      ],
      "vergleichswert": { "stichtag": "2022-05-31", "restschuld": "0.00" }
    }
  ]
}
```

Im Beispiel fehlen die zweite Zahlung und der Erlass; die Gegenprobe ließe diese Akte deshalb scheitern. So zeigt das Beispiel, was der Bericht dann sagt: „A-001: berechnete Restschuld weicht vom Vergleichswert ab; nicht übernommen.“ Den Betrag der Differenz zeigt nur die Ausgabe des Werkzeugs (12.1).

## 13 Ausblick, nicht Teil der Etappe

**Stand zum Stichtag:** Ein Weg für Nutzer ohne vollständige Historie, die eine Akte mit einer Restschuld zu einem Tag beginnen wollen.

- Er wäre ein eigener, deutlich gekennzeichneter Weg mit eigener Prüfung. Verjährung, Anrechnung und Nachwirkung ließen sich dann nur eingeschränkt berechnen.
- Er gehört nicht zu M9b. Die Etappe verlangt die vollständige Historie, und ein verkürzter Weg würde die Übernahme verwässern.

## 14 Folgen

### 14.1 Berührte Kapitel des Fachkonzepts

| Kapitel | Änderung |
|---|---|
| 1.2 | Klarstellung: Liquiditätsstände sind Daten ohne Rechnung; Insolvenz bleibt Nicht-Ziel |
| 1.3 | Modul `liquiditaet` |
| 2 | neue E-Einträge (unten) |
| 4.2 | Ertragskonto „Erlass“ je Haushalt |
| 4.3 | Buchungsart `verbindlichkeiten.erlass` |
| 4.5 | `titel` neu gefasst; `vertreter`, `akte_aktenzeichen`, `wiedervorlage`, `herkunft`, `glaeubiger_dokument`, `liquiditaetsstand` neu; Felder an `akte`, `glaeubiger`, `akte_dokument`; `ereignis` mit optionalem Gläubiger; `aufgabe` und die Titelart an `akte` entfallen; neue Ereignistypen |
| 5.2 | Erlass als Schritt der Berechnung |
| 5.4 | Abgrenzung der Wiedervorlagen; keine Fristen bei öffentlich-rechtlichen Forderungen |
| 5.5 | keine Verjährung bei öffentlich-rechtlichen Forderungen |
| 6 | Merkmale `ruhend`, `vergleich_offen`, `vergleich_vereinbart`; Ausgleich auch durch Erlass |
| 8 | Übernahme aus anderen Programmen, neben dem Import von Zahlungen |
| 9 | Empfängervorschlag Vertreter; Aktenzeichen des Empfängers |
| 10 | Widgets „Wiedervorlagen“ und „Liquidität“ |
| 11.1 | verschlüsselte Texte, Suche, Stichprobe der Wiederherstellung, Schlüsselwechsel über angemeldete Spalten |
| 11.2 | `uebernehmen.sh` und `uebernehmen.ps1` |
| 12 | Golden-Fall Teilzahlung und Resterlass; Tests der Übernahme |
| 13 | M9b |
| 14 | neue P-Einträge (unten) |

### 14.2 Neue Einträge (Vorschlag)

Die Nummern hängen davon ab, was bis dahin gemergt ist. Nach M9a (E-51 bis E-56, P-21 bis P-25) wären es:

- **E-57 Verhandlungsakte:** Schriftverkehr, Notizen, Einschätzung, Ruhen, Bestreiten mit Umfang, Wiedervorlagen, Einträge am Gläubiger (Abschnitte 1–4).
- **E-58 Vergleich und Erlass:** Ereignisse, Merkmale, Erlass in der Berechnung und Buchung mit der Festschreibung (Abschnitt 5).
- **E-59 Titel und Vertreter:** Abschnitte 6 und 8.
- **E-60 Stand von Schriftstücken:** Abschnitt 9.
- **E-61 Modul Liquidität:** Abschnitt 10.
- **E-62 Verschlüsselte Texte:** Abschnitt 11.
- **E-63 Übernahme:** Abschnitt 12.
- **P-26 Öffentlich-rechtliche Forderungen:** Was gilt für Verjährung, Rechtsbehelfsfristen, Zinsen und Anrechnung? Bis zur Klärung: nur Kennzeichen und Hinweis.
- **P-27 Teilerlass:** Wie ist ein Teilerlass zu verteilen, wenn der Gläubiger nichts bestimmt? Bis zur Klärung: nach der Anrechnungsregel der Akte, auf Wunsch anders.
- **P-28 Behaupteter Titel:** Soll ein Titel, der nur behauptet ist, in Berechnung, Fristen und Verjährung anders zählen als ein vorliegender? Bis zur Klärung: gleich, mit deutlichem Hinweis.

### 14.3 Reihenfolge der PRs

1. Fachkonzept: Entscheidungen zu diesem Entwurf übernehmen.
2. Übernahme, Teil 1: Schema aus den Pydantic-Modellen erzeugen, ohne Schreiben. Es steht früh fest, weil sich die Aufbereitung von Altbeständen danach richtet.
3. Kern: verschlüsselte Spalten anmelden; Schlüsselwechsel (M9a) und Prüflauf der Wiederherstellung gehen sie durch.
4. Titel und Vertreter: Migration, API, Oberfläche, Empfängervorschlag der Schreiben.
5. Schriftverkehr, Einträge am Gläubiger, `glaeubiger_dokument`, Chronik.
6. Rechtsgrund, Notiz, Einschätzung, Gläubiger-Art und Kontakt, Ruhen, Bestreiten mit Umfang.
7. Wiedervorlagen mit Dashboard-Widget; `aufgabe` aus dem Fachkonzept streichen.
8. Stand von Schriftstücken an `akte_dokument`.
9. Vergleich und Erlass: zuerst der Golden-Fall (außerhalb der Sitzung berechnet), dann Berechnung, Merkmale, Festschreibung.
10. Öffentlich-rechtliche Forderungen: Kennzeichen und Hinweis.
11. Modul `liquiditaet` mit Widget.
12. Übernahme, Teil 2: Probelauf, echter Lauf, Herkunft, Gegenprobe, Bericht, `uebernehmen.sh` und `uebernehmen.ps1`, CI-Job mit einem erfundenen Paket.

Jeder PR nach M9a, weil Eigentümer, Freigaben, Audit-Log und Schlüsselwechsel vorausgesetzt sind.

### 14.4 Entscheidungen für Henry

Jede mit der Empfehlung aus diesem Entwurf.

1. **Schriftverkehr ohne Wirkung:** Ein Eintrag zum Schriftverkehr ändert nichts an Rechnung, Fristen, Verjährung und Status; wer ein Anerkenntnis meint, erfasst es zusätzlich. *Empfehlung: ja.*
2. **Schriftverkehr ändern und löschen:** Anders als Zahlungen lassen sich Einträge zum Schriftverkehr ändern und löschen; das Protokoll der Änderungen hält es fest. *Empfehlung: ja.*
3. **Ruhen:** „Akte ruht“ hält Fristen und Verjährung nicht an und blendet die Akte nicht aus; sie rückt in Listen nach hinten. *Empfehlung: ja.*
4. **Wiedervorlagen:** Eigene Termine stehen in einer eigenen Liste, getrennt von den berechneten Fristen, mit einer Warnung 7 Tage vorher und am Tag selbst. Die geplante, nie gebaute Tabelle für Aufgaben entfällt. *Empfehlung: ja.*
5. **Einträge am Gläubiger:** Schriftverkehr ohne Akte steht im selben Verzeichnis wie Ereignisse; Dokumente dürfen dafür auch zu einem Gläubiger gehören statt zu einer Akte. Solche Einträge sieht in einem getrennten Haushalt nur, wer sie angelegt hat. *Empfehlung: ja.*
6. **Behaupteter Titel:** Ein Titel, den der Gläubiger nur nennt, zählt in der Rechnung wie ein vorliegender, die Oberfläche kennzeichnet ihn deutlich und schlägt die Anfrage nach einer Kopie vor. *Empfehlung: ja, bis zur Klärung des Prüfpunkts.*
7. **Erlass in der Buchhaltung:** Ein Erlass wirkt sofort in der Berechnung und wird erst bei der nächsten Festschreibung gebucht, gegen ein neues Ertragskonto „Erlass“ je Haushalt, wie Zinsen und Anrechnung heute. *Empfehlung: ja.*
8. **Verteilung eines Teilerlasses:** Ohne Angabe nach der Anrechnungsregel der Akte, auf Wunsch auf genannte Bestandteile. *Empfehlung: ja, bis zur Klärung des Prüfpunkts.*
9. **Vergleich erfüllt:** Ist der Vergleichsbetrag bezahlt, schlägt das Programm den Erlass des Rests vor, erfasst ihn aber nicht selbst. *Empfehlung: ja.*
10. **Vertreter:** Der Vertreter einer Akte ergibt sich aus Ereignissen „Vertreterwechsel“, damit die Geschichte erhalten bleibt; Schreiben gehen im Vorschlag an ihn. *Empfehlung: ja.*
11. **Was verschlüsselt wird:** Alle langen Texte und der Rechtsgrund werden verschlüsselt, ebenso die Bezeichnung eines Dokuments. Namen von Gläubigern und Vertretern, der Betreff einer Wiedervorlage und die Art eines Schriftverkehrs bleiben lesbar, damit Listen, Sortierung und Filter ohne Umweg funktionieren. *Empfehlung: ja, so.*
12. **Suche:** Gesucht wird in den Texten nur im Speicher während der Anfrage, ohne Suchindex. *Empfehlung: ja.*
13. **Übernahme über das Terminal:** Ein Skript `uebernehmen.sh` liest das Paket auf dem Rechner der Installation, mit Probelauf; kein Hochladen in der Oberfläche. *Empfehlung: ja.*
14. **Tag der Eröffnung bei der Übernahme:** Das Paket darf je Akte den Tag nennen, an dem sie im alten Programm begann, damit spätere Kosten richtig als neue Kosten gebucht werden; sonst gilt der Tag der Übernahme. *Empfehlung: ja.*
15. **Gegenprobe streng:** Weicht die berechnete Restschuld vom mitgegebenen Wert ab, wird die Akte nicht übernommen, außer das Paket bestätigt die Abweichung ausdrücklich mit Begründung. *Empfehlung: ja.*
16. **Zweiter Lauf:** Eine schon übernommene Akte überspringt ein zweiter Lauf und ändert sie nicht. *Empfehlung: ja.*
17. **Liquidität als eigenes Modul:** Datierte Stände ohne jede Rechnung, sichtbar nur für den, der sie angelegt hat, außer im gemeinsamen Haushalt. *Empfehlung: ja.*
18. **Andere Dateiformate:** Word- und Textdateien werden vor dem Import außerhalb des Programms in PDF umgewandelt; das Programm nimmt weiter nur PDF, JPEG und PNG an. *Empfehlung: ja.*
19. **Offene Prüfpunkte:** Öffentlich-rechtliche Forderungen, Verteilung eines Teilerlasses und behauptete Titel kommen als offene Punkte ins Fachkonzept; bis zur Klärung gilt jeweils die vorsichtigere Variante. *Empfehlung: ja.*
