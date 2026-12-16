# Finanzmanager – Fachkonzept v0.1

**Modul in Release 1:** Verbindlichkeiten
**Stand:** 24.10.2026 · **Status:** Entwurf · **Projektlizenz:** AGPL-3.0-or-later
**Rechtsstand der Normzitate:** 11.10.2026. Offene Rechtsfragen stehen in Kapitel 14.

Dieses Dokument ist die fachliche Quelle der Wahrheit. Code, der davon abweicht, ist falsch – oder dieses Dokument wird vorher geändert. Die Software rechnet, erinnert und erzeugt Entwürfe. Sie leistet keine Rechtsberatung im Einzelfall.

---

## 1 Zweck und Abgrenzung

Der Finanzmanager ist eine selbst gehostete, modulare Webanwendung für die private Finanzverwaltung. Ein gemeinsamer Kern (Buchungen, Stammdaten, Dokumente, Import, Sicherheit, Dashboard) trägt Fachmodule, die nacheinander hinzukommen.

Release 1 enthält das Modul **Verbindlichkeiten**. Damit verwalten Privatpersonen eigene Verbindlichkeiten – insbesondere titulierte Altlasten – nachvollziehbar. Dazu gehören Restschuld, Zinsen, Anrechnung von Zahlungen, Fristen, Erledigung und Nachwirkung (Schuldnerverzeichnis, Auskunfteien).

### 1.1 Ziele Release 1

- Akten für Verbindlichkeiten aus Vollstreckungsbescheid, Urteil oder Versäumnisurteil, notarieller Urkunde oder Vergleich sowie nicht titulierten Forderungen
- Zinsberechnung, Anrechnung von Teilzahlungen, Abgleich mit der Forderungsaufstellung des Gläubigers
- Fristen mit Warnungen, abgeleitet aus erfassten Ereignissen
- Import von Zahlungen aus CSV und CAMT.053
- Generierte Schreiben als DOCX und PDF
- Dashboard ab Release 1, erweiterbar für spätere Module
- Einzel- oder Haushaltsbetrieb, Wahl bei der Installation
- Installer für Linux, macOS und Windows; Betrieb nur im Heimnetz
- Verhandlungsakte: Schriftverkehr, Notizen, Wiedervorlagen, Vergleich und Erlass, Titel und Vertreter (M9b, E-57 bis E-60)
- Übernahme vollständiger Bestände aus anderen Programmen über ein festes Importformat (M9b, E-63)
- Anbindung von Sprachmodellen über einen MCP-Server, nur lesend und mit Vorschlägen (M9c, E-64)

### 1.2 Nicht-Ziele Release 1

- Bankanbindung (FinTS, PSD2) und Zahlungsauslösung
- Gläubigersicht (eigene Forderungen gegen Dritte); Zuschnitt offen, siehe P-11.
- Depot, Sachwerte, Unterkonten
- Mandantenfähigkeit, Fernzugriff
- Insolvenzverfahren und Restschuldbefreiung
- Bewertung von Rechtslagen im Einzelfall
- Liquiditätsrechnung und automatische Einschätzung der Durchsetzbarkeit im Modul Verbindlichkeiten. Das Modul Liquidität speichert nur datierte Stände mit Werten des Nutzers, ohne Rechnung (E-61); die Einschätzung an der Akte ist die des Nutzers und wird nicht ausgewertet (E-57)

### 1.3 Module

| Modul | Inhalt | Stand |
|---|---|---|
| Kern | Buchungskern, Stammdaten, Dokumente, Import, Sicherheit, Benutzer, Dashboard-Rahmen | Release 1 |
| Verbindlichkeiten | Eigene Schulden und titulierte Altlasten (Schuldnersicht) | Release 1 |
| Liquidität | Datierte Liquiditätsstände mit Werten des Nutzers, ohne Rechnung (E-61) | Release 1 (M9b) |
| Forderungen | Eigene Forderungen gegen Dritte (Gläubigersicht) | geplant |
| Konten, Depot, Sachwerte | Weitere Bereiche der Gesamtvision | offen; Zuschnitt wird später entschieden |

Der Kern enthält keine Fachlogik eines Moduls. Module hängen vom Kern ab, nie umgekehrt, und greifen nicht direkt aufeinander zu.

---

## 2 Entscheidungsprotokoll

E-01 bis E-27 vom 11.10.2026; die Präzisierungen in E-25 und E-26 sowie E-28 vom 13.10.2026; E-29 vom 15.10.2026; E-30 bis E-34 vom 24.10.2026; die Ergänzung in E-24 vom 25.10.2026; E-35, E-36 sowie die Festlegungen in Kap. 5.2 Schritt 6, Kap. 5.3 und Kap. 5.4 vom 20.11.2026.

| Nr. | Thema | Entscheidung |
|---|---|---|
| E-01 | Lizenz | AGPL-3.0-or-later; Beiträge mit DCO-Sign-off |
| E-02 | Backend | Python, FastAPI |
| E-03 | Frontend | React, TypeScript, KERN-UX |
| E-04 | Datenbank | PostgreSQL; doppelte Buchführung als Fundament, anfangs schmal |
| E-05 | Betrieb | Docker Compose; Installer für Linux, macOS, Windows; nur Heimnetz |
| E-06 | Zahlungen | Import aus CSV und CAMT.053; keine Bankanbindung |
| E-07 | Nutzer | Wahl bei Installation: einzeln, Haushalt mit gemeinsamen Akten, Haushalt mit getrennten Akten |
| E-08 | Schutz | Verschlüsselte Backups, Systemverschlüsselung empfohlen und geprüft, Dokumente in der App verschlüsselt |
| E-09 | Perspektive | Schuldnersicht zuerst, Gläubigersicht später |
| E-10 | Hosting (später) | Eine Instanz pro Kunde |
| E-11 | Qualitätssicherung | Gegenprüfung durch eine zweite KI, Community-Review, Golden Files als Schiedsrichter |
| E-12 | Rechtsprüfung | Durch den Maintainer |
| E-13 | Dashboard | Ab Release 1, Widget-Architektur für spätere Module |
| E-14 | Zeitrahmen | Kein fester Zeitrahmen |
| E-15 | Name und Aufbau | Projektname „Finanzmanager“; modularer Aufbau aus Kern und Fachmodulen; erstes Modul „Verbindlichkeiten“ |
| E-16 | Lizenzen Dritter | PSF-2.0 zusätzlich erlaubt; die CI prüft Lizenzen bei jedem PR; Lizenzhinweise und SBOM entstehen automatisch je Release (Kap. 11.3) |
| E-17 | Kern und Module im Datenmodell | Kern-Tabellen verweisen nur auf Kern-Tabellen; Tabellen eines Moduls dürfen auf Kern-Tabellen verweisen, nie umgekehrt. Einzige Ausnahme ist `audit_log`: Es verweist allgemein über `entitaet_typ` und `entitaet_id`, ohne Fremdschlüssel, weil es jede Tabelle protokollieren muss. `konto` und `buchung` haben deshalb keine Spalte `akte_id`. Das Modul Verbindlichkeiten verknüpft Akten über eigene Tabellen (`akte_konto`, `akte_dokument`); die Buchungen einer Akte ergeben sich aus den Postings auf ihren Konten. Kontorollen und Buchungsarten folgen dem Schema `<modul>.<name>`, z. B. `verbindlichkeiten.hauptforderung`, `kern.externe_mittel`, `kern.storno`. Der Kern kennt nur `kern.externe_mittel` und `kern.storno`; die übrigen Rollen und Arten meldet das Modul an (Kap. 4.2, 4.4, 4.5) |
| E-18 | Storno-Wertstellung | Eine Stornobuchung hat dieselbe Wertstellung wie die Ursprungsbuchung; der Zeitpunkt der Korrektur steht in `erfasst_am`. Zinsen, Anrechnung und Fristen werden aus der Historie berechnet. Eine falsch erfasste Zahlung, die erst ab dem Korrekturtag storniert wäre, würde alle Abschnitte davor weiter verfälschen. Über `erfasst_am` bleibt nachvollziehbar, was zu welchem Zeitpunkt bekannt war. Ergänzt durch E-26: Liegt die Wertstellung der Ursprungsbuchung in einem festgeschriebenen Zeitraum, bekommt das Storno den Tag der Erfassung als Buchungsdatum; seine Wertstellung bleibt die der Ursprungsbuchung |
| E-19 | Datenbankrollen | Die Eigentümerrolle führt nur die Migrationen aus. Die Anwendung verbindet sich mit einer Laufzeitrolle, die auf `buchung` und `posting` nur lesen und einfügen darf. Die Rollen legt ein eigenes Bootstrap-Skript an, nicht die Migration (Kap. 11.1) |
| E-20 | Lizenzen nativer Bibliotheken | Die Lizenzliste in `CLAUDE.md` gilt auch für native Bibliotheken, die ein Paket mitbringt; zusätzlich erlaubt sind PostgreSQL, OLDAP-2.8 und Public Domain. Maßgeblich ist die Lizenz, die das Ursprungsprojekt für die Bibliothek erklärt; einzelne Dateien darin werden nicht gegen die Liste geprüft, ihre Lizenz- und Hinweistexte kommen vollständig in `THIRD-PARTY-LICENSES`. Für das Betriebssystem des Docker-Basis-Images gelten dessen eigene Lizenzhinweise (Kap. 11.3) |
| E-21 | Zinsen und Anrechnung berechnet statt gebucht | Zinsen und die Anrechnung von Zahlungen werden nicht laufend gebucht, sondern bei jeder Abfrage zum Stichtag neu berechnet, aus Titel, Zahlungen, Ereignissen, Aktenparametern und Stammdaten. Eine Zahlung wird ungeteilt auf das Zahlungskonto der Akte gebucht (Rolle `verbindlichkeiten.zahlungen`, passiv), die Gegenbuchung geht auf Externe Mittel. Gebucht werden Zinsen und Anrechnung nur bei einer Festschreibung (E-25). Ein rückwirkendes Storno (E-18) wirkt damit automatisch richtig, ohne dass Folgebuchungen storniert und neu gebucht werden; betrifft es einen festgeschriebenen Zeitraum, bucht die nächste Festschreibung die Differenz als Korrekturbuchung (E-25). Schließt P-12 (Folgebuchungen nach rückwirkendem Storno): Statt Folgebuchungen automatisch zu stornieren und neu zu buchen, wird berechnet und nur bei Bedarf festgeschrieben (Kap. 4.3, 5.2, 5.3) |
| E-22 | Tageszählung | Voreinstellung `act_365`: Zinstage taggenau, Tagesbasis immer 365 Tage, auch im Schaltjahr. Je Akte umstellbar auf `act_360` oder `30_360`. Schließt P-04 (Kap. 5.1). Ergänzt durch E-31 (`act_act`) und E-34 (Definition von `30_360`) |
| E-23 | Rundung | Voreinstellung `je_periode`: kaufmännisch auf Cent je Abschnitt (Kap. 5.2 Schritt 2). Je Akte umstellbar auf `am_ende`. Schließt P-05 (Kap. 5.1). Geändert durch E-33: `am_ende` und der Aktenparameter `rundung` entfallen; gerundet wird immer je Abschnitt |
| E-24 | Zinsbeginn | Voreinstellung `genannter_tag`: Der als Zinsbeginn genannte Tag („seit dem …“) ist der erste Zinstag. Je Akte umstellbar auf `folgetag`: Erster Zinstag ist der Tag danach. Der Parameter gilt für den ersten Zinstag jedes Zinslaufs, auch nach einer Pause ohne Verzinsung, nicht nur für den allerersten. Folgt eine verzinsliche Zinsregel ohne Lücke auf eine andere verzinsliche, schließt sie lückenlos an; dort wirkt der Parameter nicht. Schließt P-06 (Kap. 5.1, 5.2) |
| E-25 | Festschreibung | Festgeschrieben wird nur auf ausdrückliche Anforderung, je Akte und zu einem Stichtag. Der Stichtag liegt nach dem der vorigen Festschreibung und höchstens auf dem Vortag der Festschreibung, gemessen am Tag ihrer Erfassung in der Zeitzone der Installation. Die Festschreibung bucht die bis zum Stichtag berechneten Zinsen und die Anrechnung, soweit sie noch nicht gebucht sind. Ein festgeschriebener Zeitraum ist abgeschlossen: Die Buchungen, die eine Festschreibung erzeugt (Zinsen, Umbuchung der Anrechnung, Korrekturbuchung), werden nie storniert, auch nicht nach Bestätigung; ihr Storno wird auch nicht vorgeschlagen. Die Berechnung bleibt maßgeblich, gebuchte Beträge werden abgezogen. Ändert sich nachträglich die Berechnung für einen festgeschriebenen Zeitraum, fällt die Differenz in den offenen Zeitraum; die nächste Festschreibung bucht sie als Korrekturbuchung mit maschinenlesbarem Bezug auf den korrigierten Zeitraum. Selbst gesetzter Grundsatz in Anlehnung an die Grundsätze ordnungsmäßiger Buchführung, keine Rechtsregel (Kap. 5.2 Schritt 7) |
| E-26 | Buchungsdatum und Wertstellung | Jede Buchung hat zwei Daten. Das Buchungsdatum ordnet sie einem Zeitraum zu und bestimmt die Salden, die Wertstellung bestimmt, ab wann sie fachlich wirkt (Zinsen, Anrechnung, Fristen). Liegt die Wertstellung im offenen Zeitraum der Akte, sind beide gleich. Liegt sie in einem festgeschriebenen Zeitraum der Akte, wird die Buchung im offenen Zeitraum gebucht, mit dem Tag der Erfassung als Buchungsdatum. Das gilt für ein Storno wie für jede neue Buchung (Neubuchung einer Korrektur, nachträglich erfasste Zahlung oder Kosten), nicht aber für die Buchungen einer Festschreibung selbst (E-25). Ein Storno beseitigt einen Erfassungsfehler: Die Buchung war falsch, den gebuchten Vorgang, etwa die Zahlung, hat es nie gegeben. Für Zinsen, Anrechnung und Fristen gilt die stornierte Buchung deshalb ab ihrer ursprünglichen Wertstellung als nie geschehen. Eine Rücklastschrift ist kein Storno, sondern ein tatsächliches Ereignis. Ergänzt E-18 (Kap. 4.1, 4.4, 5.2 Schritt 7) |
| E-27 | Kontosperre | Die Datenbank setzt den Abschluss eines festgeschriebenen Zeitraums selbst durch. Der Kern führt je Konto ein Sperrdatum und kennt dabei weder Akte noch Festschreibung, nur Konto und Datum. Ein Trigger lehnt jedes Posting auf ein gesperrtes Konto ab, dessen Buchungsdatum am oder vor dem Sperrdatum liegt. Das Sperrdatum eines Kontos steigt nur; auch das prüft die Datenbank. Bei jeder Festschreibung setzt das Modul die Sperre für die Konten der Akte auf den Stichtag; gemeinsame Haushaltskonten (die Konten je Haushalt, Kap. 4.2) werden nicht gesperrt. Welches Buchungsdatum eine Buchung bekommt und dass Festschreibungsbuchungen nicht storniert werden, entscheidet das Modul. Zusätzlich prüft der Kern, dass das Buchungsdatum nicht vor der Wertstellung liegt (Kap. 4.4). Ergänzt durch E-28: Das Modul legt Festschreibungsbuchungen mit `stornierbar = false` an, der Storno-Trigger lehnt ihr Storno ab; der Kern prüft zusätzlich, dass das Buchungsdatum eines Stornos nicht vor dem der Ursprungsbuchung liegt. Ergänzt durch E-29: Das Sperrdatum liegt höchstens auf dem heutigen Tag |
| E-28 | Stornoschutz im Kern | Jede Buchung trägt das Merkmal `stornierbar`. Es wird beim Einfügen gesetzt und ist danach unveränderlich. Der Storno-Trigger lehnt das Storno einer Buchung mit `stornierbar = false` ab; der Kern kennt dabei keinen Grund, nur das Merkmal (E-17). Das Modul legt die Buchungen einer Festschreibung mit `stornierbar = false` an, damit setzt auch die Datenbank durch, dass sie nie storniert werden (E-25). Zusätzlich prüft der Kern, dass das Buchungsdatum eines Stornos nicht vor dem der Ursprungsbuchung liegt (E-26). Ergänzt E-27 (Kap. 4.4, 5.2 Schritt 7) |
| E-29 | Sperrdatum höchstens heute | Die Datenbank lehnt eine Kontosperre ab, deren Sperrdatum nach dem heutigen Tag liegt (`gesperrt_bis > current_date`); die Kern-API prüft das vorab. Ein Sperrdatum steigt nur, und keine Sperre wird gelöscht (E-27). Ein Tipp- oder Modulfehler (2062 statt 2026) machte die Konten sonst bis dahin unbebuchbar, reparieren ließe es sich nur durch einen Eingriff am Trigger vorbei. Heute ist `current_date`, der Tag in der Zeitzone der Datenbanksitzung; die Anwendung verbindet sich in UTC. Bewusst „höchstens heute“ und nicht „höchstens Vortag“: So verträgt sich die Regel mit dem Stichtag einer Festschreibung, der höchstens auf dem Vortag in der Zeitzone der Installation liegt (E-25), auch wenn die Sitzung in einer anderen Zeitzone läuft. Dieser Vortag liegt nie nach dem heutigen Tag der Sitzung, solange deren Zeitzone höchstens 24 Stunden hinter der der Installation liegt. Das gilt für jede Sitzung in UTC und bei einer Installation in Deutschland für jede Zeitzone der Erde (UTC−12 bis UTC+14). Ergänzt E-27 (Kap. 4.4) |
| E-30 | Zahltag | Neuer Aktenparameter `zahltag`. Voreinstellung `alter_betrag`: Am Tag einer Zahlung wird noch der Betrag vor der Zahlung verzinst, der verminderte Betrag ab dem Folgetag. Mit `verminderter_betrag` gilt der verminderte Betrag schon ab dem Zahltag. Entsprechend beginnt der nächste Abschnitt am Folgetag oder am Zahltag. Die Zahlung wird auf die gerundeten Zinsen der Abschnitte vor dieser Grenze angerechnet, bei `alter_betrag` also einschließlich des Zahltags. Gläubiger handhaben den Zahltag unterschiedlich. Schließt P-14 (Kap. 5.1, 5.2 Schritte 2 und 3) |
| E-31 | Tageszählung `act_act` | Zusätzliche Wahl für den Aktenparameter `tageszaehlung`: `act_act`, taggenau, Tagesbasis 366 für Tage in einem Schaltjahr, sonst 365. Damit kein Abschnitt zwei Tagesbasen hat, wird bei `act_act` zusätzlich an jedem 01.01. geteilt, unabhängig vom Aktenparameter `teilung` (E-32) und auch bei festen Sätzen. Voreinstellung bleibt `act_365`. Ergänzt E-22 (Kap. 5.1, 5.2 Schritt 2) |
| E-32 | Teilung der Abschnitte | Neuer Aktenparameter `teilung`. Voreinstellung `kalender`: Bei basiszinsabhängigen Zinsregeln wird wie bisher an jedem 01.01. und 01.07. geteilt. Mit `satzwechsel` wird dort nur geteilt, wenn sich der anzuwendende Satz tatsächlich ändert. Dazu kommen je Akte frei eintragbare Teilungstage, etwa die Buchungstage des Gläubigers laut seiner Aufstellung (Tabelle `akte_teilungstag`, Kap. 4.5). Ein Teilungstag ist der erste Tag eines neuen Abschnitts; außerhalb des Zinslaufs wirkt er nicht. Unverändert wird an jeder nicht stornierten Zahlung (E-30) und bei jedem Wechsel der Zinsregel geteilt; der Stichtag einer Festschreibung und eine stornierte Zahlung teilen weiterhin nicht. Zweck: Jede Aufstellung soll sich centgenau nachrechnen lassen, damit echte Abweichungen auffallen; wo geteilt wird, handhaben Gläubiger unterschiedlich (Kap. 5.1, 5.2 Schritt 2) |
| E-33 | Rundung je Abschnitt | Gerundet wird immer je Abschnitt kaufmännisch auf Cent, über die zentrale Funktion in `kern/geld`. `am_ende` und der Aktenparameter `rundung` entfallen. Eine Zahlung wird auf die gerundeten Zinsen der Abschnitte vor ihrer Abschnittsgrenze angerechnet (E-30). Schließt P-13, ändert E-23 (Kap. 5.1, 5.2 Schritt 2) |
| E-34 | Tageszählung `30_360` | Jeder Monat hat 30 Tage, der Teiler ist 360, und wie bei den taggenauen Arten zählt der erste Tag eines Abschnitts mit. Die Tage eines Abschnitts vom ersten bis zum letzten Tag sind 360·(J2−J1) + 30·(M2−M1) + (T2−T1). Dabei ist D1 der Vortag des ersten Tags und D2 der letzte Tag des Abschnitts; J, M und T sind Jahr, Monat und Tag von D1 bzw. D2. Für jeden Abschnitt, dessen Vortag kein verzinster Tag desselben Bestandteils ist, ist D1 der erste Tag selbst, und die Formel bekommt + 1: 360·(J2−J1) + 30·(M2−M1) + (T2−T1) + 1. Das gilt am ersten Zinstag (Kap. 5.2 Schritt 1; bei `zinsbeginn = folgetag` ist das der Tag nach dem genannten Tag, E-24) und nach jeder Pause ohne Verzinsung, also auch, wenn auf eine Zinsregel `keine` oder auf das Ende einer Zinsregel später eine verzinsliche folgt. Ein Regelwechsel ohne Lücke bleibt ein weiterer Abschnitt nach der allgemeinen Formel. So zählen keine unverzinsten Tage mit. In beiden Formeln zählt ein Tag 31 bei D1 und D2 als 30. Damit zählen der 30. und der 31. eines Monats zusammen als ein Tag, und endet ein Abschnitt am Februarende, zählt der Februar mit seinen tatsächlichen Tagen. Teilen ändert die Summe nicht: Innerhalb verzinster Tage ohne Pause ergeben der Abschnitt nach der Formel mit + 1 und alle folgenden nach der allgemeinen zusammen dieselben Tage wie ungeteilt. Ein Kalenderjahr hat 360 Tage. Beispiele in Kap. 5.1. Eigene Festlegung, keine Rechtsregel und keine Primärquelle: Eine verbindliche Quelle für die Zählung in Forderungsaufstellungen gibt es nicht. Weicht ein realer Fall ab, wird daraus ein neuer Prüfpunkt. Schließt P-15, ergänzt E-22 (Kap. 5.1) |
| E-35 | Reihenfolge innerhalb einer Gruppe | Bei der Anrechnung gilt innerhalb einer Gruppe: älteste Position zuerst. Kosten nach dem Tag ihrer Entstehung (`entstanden_am`); Bestandteile ohne diesen Tag kommen zuerst, in der Reihenfolge der Eingabe. Zinsen nach dem letzten Tag ihres Abschnitts, auch über Bestandteile hinweg: Zinsen eines früher endenden Abschnitts sind älter. Kein Aktenparameter. Schließt P-07 (Kap. 5.3) |
| E-36 | Schutz des Schuldners bei Unsicherheit | Wo eine Rechtslage oder ein Datum unsicher ist, rechnet das Programm zum Schutz des Schuldners: Fristen, die der Schuldner wahren muss, im Zweifel früher, Verjährung im Zweifel später. Der Grundsatz bestimmt die Voreinstellungen offener Prüfpunkte und den Umgang mit unsicheren Stammdaten, etwa Feiertagen, die nur in Teilen eines Landes gelten (Kap. 5.4, 5.5) |
| E-37 | Rückweg im Statusmodell | Steigt die Restschuld einer ausgeglichenen oder geschlossenen Akte wieder über 0,00 €, gleich aus welcher Ursache (Kap. 5.2 Schritt 7), gilt wieder der Status, den die Ereignisse ergeben. Schließt P-19 (Kap. 6) |
| E-38 | Status wird berechnet | Status, Merkmale und Nachwirkungs-Aufgaben werden aus Ereignissen und der Restschuld berechnet, nie gespeichert; die Spalte `akte.status` wird nie geschrieben. `geschlossen` setzt der Nutzer mit dem Ereignis `akte_geschlossen` (Kap. 6) |
| E-39 | Wertstellung importierter Zahlungen | Entscheidung vom 26.11.2026. Beim Import (Kap. 8) wird der Buchungstag des Kontoauszugs die Wertstellung der Buchung; je Import umstellbar auf die Valuta. Ist die Valuta gewählt und fehlt sie bei einer Belastung, bricht der Import ab; der Buchungstag ersetzt sie nicht. Begründung: (1) Der Buchungstag ist immer vorhanden; die Valuta fehlt oft in CSV-Dateien und ist in CAMT.053 optional. (2) Er ist der früheste belastbare Tag (E-36). (3) Abweichungen zur Aufstellung des Gläubigers zeigt der Abgleich. Schließt P-16 (Kap. 8) |
| E-40 | Datenbankversion | Entscheidung vom 08.12.2026. PostgreSQL ab Version 18 statt 16, im Testbetrieb, in der CI und im Test-Cluster. Ein neues Major der Datenbank liest das vorhandene Datenverzeichnis nicht; der nächste Wechsel kommt deshalb nur bewusst, mit Migrationspfad (`pg_upgrade` oder Dump und Restore, M8/M9). Automatische Updates neuer Hauptversionen der Docker-Images von PostgreSQL, Python und Node sind abgeschaltet. Anmeldung weiter über scram-sha-256. Ergänzt am 09.12.2026: Der Migrationspfad ist Dump und Restore im Format der Sicherung (Kap. 11.1), kein `pg_upgrade` (Kap. 11.2, „Wechsel der Hauptversion von PostgreSQL“) |
| E-41 | Ein Benutzer je Haushalt in M8 | Entscheidung vom 08.12.2026. In M8 legt die Einrichtung den Haushalt mit Betriebsart `einzel` und genau einen Benutzer an. Das Schema trägt mehrere Benutzer je Haushalt; mehrere Benutzer, die Betriebsarten `haushalt_gemeinsam` und `haushalt_getrennt`, Eigentümer und Freigaben einer Akte sowie das Audit-Log kommen mit einem eigenen Schritt vor M10. `buchung.erfasst_von` kommt schon mit M8 (Kap. 4.4, 11.1) |
| E-42 | Wiederherstellungsschlüssel und Passwort vergessen | Entscheidung vom 08.12.2026. Ein vergessenes Passwort setzen Anmeldename und Wiederherstellungsschlüssel neu: Der DEK wird nur neu umschlossen, alle Sitzungen enden, danach ist der Benutzer angemeldet. Die Sperre nach Fehlversuchen gilt auch für diesen Weg; ein Fehlschlag antwortet immer gleich. Einen neuen Wiederherstellungsschlüssel erzeugt der Benutzer nur angemeldet und mit seinem Passwort; der alte gilt sofort nicht mehr. Die Sicherung jedes neuen Schlüssels bestätigt der Benutzer wie bei der Einrichtung (Kap. 11.2, Ablauf Schritt 6), durch erneute Eingabe; bis dahin zeigt die Oberfläche nichts anderes. Auch ein Passwortwechsel beendet alle anderen Sitzungen. Benutzer, die vor dem Schlüsselmodell angelegt wurden (Migration 0006), bekommen DEK und Wiederherstellungsschlüssel bei der nächsten Anmeldung. Was das für ältere Sicherungen heißt, regelt Backup und Restore (Kap. 11.1, Backups) |
| E-43 | Dokumente an der Akte | Entscheidung vom 08.12.2026. Ein Dokument gehört zu genau einer Akte; optional ist es Beleg eines Ereignisses dieser Akte, etwa der Kontoauszug zu einer Zahlung. Ein Ereignis kann mehrere Belege haben, weil mehrseitige Briefe oft als mehrere Fotos kommen, eine Seite je Datei; ein Dokument kann mehrere Ereignisse belegen, dasselbe Ereignis aber nur einmal (Entscheidung vom 08.12.2026, Migration 0009). Weil ein Ereignis `zahlung` unveränderlich ist, steht die Zuordnung in einer eigenen Tabelle (`ereignis_beleg`, Kap. 4.5); Belege lassen sich hinzufügen und entfernen. An der Buchung gibt es keinen Beleg (Kap. 4.4). Erlaubt sind PDF, JPEG und PNG bis 20 MiB; die Art prüft der Server am Inhalt (Signatur am Dateianfang), nicht an Dateiname oder angegebenem Medientyp. Ein Dokument lässt sich endgültig löschen; in älteren Sicherungen bleibt es bis zu deren Ablauf enthalten, und das sagt die Oberfläche vor dem Löschen. Ein Dokument ändert sich nie; wer eine andere Fassung braucht, lädt sie neu hoch |
| E-44 | Sicherung und Wiederherstellung | Entscheidung vom 08.12.2026. Eine Sicherung ist eine Datei mit Datenbank und Dokumenten. Ihr Kopf trägt die Umschläge des DEK zum Zeitpunkt der Sicherung; sie öffnet sich nur mit dem damaligen Passwort oder dem damaligen Wiederherstellungsschlüssel. Nach jedem neuen Passwort, jedem Zurücksetzen mit dem Wiederherstellungsschlüssel und jedem neu bestätigten Wiederherstellungsschlüssel legt der Finanzmanager sofort eine neue Sicherung an (Entscheidung vom 08.12.2026, Variante C): Die Anwendung legt in derselben Transaktion einen Auftrag an, der Dienst `sicherung` erstellt die Sicherung mit der Eigentümerrolle. Die Laufzeitrolle darf Aufträge nur anlegen und lesen, bekommt sonst keine Rechte (E-19) und keinen Zugriff auf das Ziel. Die Oberfläche meldet zuerst „Der Finanzmanager legt jetzt eine neue Sicherung an.“, dann das Ergebnis; scheitert die Sicherung, rät sie zu `./sichern.sh`. Dabei steht immer der Hinweis „Ältere Sicherungen öffnen nur das damalige Passwort oder der damalige Wiederherstellungsschlüssel.“ Eine Wiederherstellung spielt die Sicherung zuerst in eine Prüfdatenbank ein und schaltet nur um, wenn der Prüflauf besteht: Invarianten des Buchungskerns, Abgleich Dokumente ↔ Dateien, Stichprobe entschlüsseln. Scheitert eine Prüfung, bleibt der laufende Bestand unverändert. Der vollständige Dump legt die Trigger erst nach den Daten an; `erfasst_am` und `erfasst_txid` bleiben erhalten (schließt T-03). Daneben sichert ein Befehl auf Abruf; M9 ergänzt nur die tägliche Sicherung und die Wahl des Ziels. Aufbewahrt werden 7 tägliche und 4 wöchentliche Sicherungen. Umsetzung: Kap. 11.1, Backups |
| E-45 | Löschkonzept | Entscheidung vom 08.12.2026. Eine Akte ohne Bestandteile und ohne Buchungen ist endgültig löschbar, mit ihren Ereignissen, ihren Wiedervorlagen, ihren Dokumenten samt Dateien in der Ablage, ihren leeren Konten und ihrem Gläubiger, sofern keine andere Akte ihn nutzt. Steht am Gläubiger Schriftverkehr, eine Wiedervorlage oder ein Dokument (E-57), bleibt er, auch wenn die löschende Person diese Einträge nicht sieht. Eine Akte mit Buchungen ist nicht löschbar, nur schließbar (Kap. 6); auch eine stornierte Buchung zählt, denn Ursprung und Storno bleiben im Ledger (Kap. 4.1). Die Datenbank erzwingt das: Ein Trigger hält ein Konto mit Postings oder Sperre an seiner Akte, und die Laufzeitrolle kann nur Konten ohne Postings und Sperre löschen (Migration 0012). Einen Wartungsbefehl am Trigger vorbei gibt es nicht. Ein Dokument ist endgültig löschbar (E-43). Ein Haushalt wird nur als Ganzes gelöscht, durch Zurücksetzen der Installation, nicht aus der Oberfläche; die README nennt den Weg. Die Oberfläche fragt vor jedem Löschen nach und nennt, was verschwindet; in älteren Sicherungen bleibt das Gelöschte bis zu deren Ablauf (E-44). Schließt P-10 (Kap. 4.5, 11.1) |
| E-46 | Akte als irrtümlich angelegt schließen | Entscheidung vom 08.12.2026. Eine Akte mit Buchungen, die es nie hätte geben sollen, schließt der Nutzer mit der Aktion „Als irrtümlich angelegt schließen“. Die Rückfrage nennt die Zahl der Buchungen, die storniert werden. In einer Transaktion werden alle noch nicht stornierten Buchungen der Akte storniert (Kap. 4.1, E-18), dann wird das Ereignis `akte_irrtuemlich` mit dem Tag der Aktion erfasst. Nicht möglich mit einer Festschreibung, deren Buchungen nie storniert werden (E-28), und ohne Buchungen; eine solche Akte wird gelöscht (E-45). Ab dem Ereignis ist die Akte `geschlossen`, ohne Merkmale, Nachwirkungs-Aufgaben, Fristen, Verjährung und Warnungen; berechnet wird nichts mehr (Kap. 6). Sie nimmt keine Ereignisse, Zahlungen und Bestandteile mehr an, auch keine Import-Zuordnung, und erscheint nicht in den Zuordnungsvorschlägen (Kap. 8). Das Ereignis `akte_irrtuemlich` ist nicht löschbar, auch kein früheres Ereignis der Akte. Die Datenbank erzwingt das mit Triggern (Migration 0013). Die Buchungen bleiben unverändert sichtbar; Dokumente bleiben les- und löschbar (E-45). Aktenliste und Dashboard blenden solche Akten aus; die Aktenliste zeigt sie mit dem Filter „auch irrtümlich angelegte“. Normal geschlossene Akten bleiben sichtbar wie bisher. Eine Akte, deren Buchungen alle storniert sind, schließt sich nicht von selbst |
| E-47 | Absender der Schreiben am Benutzer | Entscheidung vom 08.12.2026. Den Absender der Schreiben merkt sich das Programm auf Wunsch am Benutzer, verschlüsselt mit dessen DEK (AES-256-GCM, Kap. 11.1). „Absender merken“ ist ausgeschaltet, solange nichts gemerkt ist (Opt-in); ist ein Absender gemerkt, belegt er das Formular vor und das Kästchen ist an. Gemerkt oder gelöscht wird nach dem Erzeugen eines Schreibens, wie das Kästchen steht. Der Speicher im Browser entfällt; was ältere Versionen dort abgelegt haben, löscht die Oberfläche beim ersten Laden. Passwortwechsel und Zurücksetzen ändern den DEK nicht, der gemerkte Absender bleibt lesbar. Ersetzt die Entscheidung vom 08.12.2026, den Absender nur im Browser zu behalten (Kap. 9) |
| E-48 | psycopg im Docker-Image | Entscheidung vom 09.12.2026, schließt T-02. Das Backend-Image baut psycopg mit der C-Erweiterung (`psycopg[c]`, Extra `c` des Projekts) gegen `libpq5` aus Debians Hauptarchiv; das Binary-Wheel `psycopg-binary` mit seinen gebündelten nativen Bibliotheken kommt nicht ins Image. libpq und ihre Abhängigkeiten gehören damit zum Betriebssystem des Basis-Images (E-20, Kap. 11.3). Entwicklung und Tests nutzen weiter das Binary-Wheel (Gruppe `dev`). `pg_dump` und `pg_restore` bringen aus dem PostgreSQL-Image ihre eigene libpq 18 mit, getrennt von der libpq der Anwendung; ihre Hinweistexte stehen in `THIRD-PARTY-LICENSES`. Umsetzung: Kap. 11.3 |
| E-49 | Heimnetz-Betrieb über HTTPS | Entscheidung vom 10.12.2026, schließt T-01. Neben dem Betrieb nur an `127.0.0.1` (Vorgabe, unverändert) gibt es als Option des Installers für Linux und macOS den Betrieb im Heimnetz, nur über HTTPS; einen Windows-Installer dafür gibt es nicht. Ein eigener Dienst `https` (Caddy mit festem Digest, Apache-2.0) startet nur mit dem Compose-Profil `heimnetz`, veröffentlicht HTTPS an einem einstellbaren Port (Vorgabe 443) und leitet an die Oberfläche weiter; Port 80 bleibt zu, unverschlüsselt geht kein Inhalt hinaus. Die Oberfläche bleibt an `127.0.0.1`, Datenbank, Backend und Gotenberg bleiben intern. TLS 1.2 und 1.3, HTTP/1.1 und HTTP/2, HSTS ein Jahr ohne `includeSubDomains`; die übrigen Sicherheits-Header, die Upload-Grenze und die Zeitgrenzen setzt weiter die Oberfläche (nginx). Zertifikat: Vorgabe ist eine lokale Zertifizierungsstelle, die der Dienst selbst anlegt, im eigenen Volume `zertifizierungsstelle`, aus dem ihr privater Schlüssel nie herausgeht; das Zertifikat gilt für den Rechnernamen und auf Wunsch für eine feste IPv4-Adresse. Das Stammzertifikat legt der Installer als `finanzmanager-stammzertifikat.crt` in den Installationsordner und nennt seinen SHA-256. Alternative: eigene Zertifikatsdateien aus einem Ordner, die der Installer vor dem Start prüft (vorhanden, Schlüssel nur für den Benutzer lesbar und ohne Passwort, passt zum Zertifikat, nicht abgelaufen, nennt Name und Adresse). Im Heimnetz-Betrieb setzt der Installer `FINANZMANAGER_COOKIE_SECURE=1`. Ein erneuter Aufruf wechselt die Erreichbarkeit, ohne Daten anzufassen; `update.sh` behält sie. Nicht Teil: Let's Encrypt, eigene Domains, Freigabe ins Internet. Umsetzung: Kap. 11.1, 11.2 |
| E-50 | Einmalcode für die Einrichtung | Entscheidung vom 11.12.2026. Bis der Haushalt eingerichtet ist, könnte jeder, der die Oberfläche erreicht, ihn einrichten und hätte den Zugang. Deshalb verlangt die Einrichtung einen Einmalcode, in beiden Betriebsarten (nur dieser Rechner und Heimnetz, E-49): ein Weg statt zwei, und auch am eigenen Rechner können andere Benutzer oder Programme `127.0.0.1` erreichen. `install.sh` und `ausprobieren` erzeugen ihn, schreiben ihn in die `.env` und zeigen ihn nur im Terminal an; eine vorhandene `.env` ohne Code bekommt einen, ein vorhandener bleibt. Der Server liest ihn aus `FINANZMANAGER_EINMALCODE`, den Compose nur dem Backend gibt. Er gilt, bis die Einrichtung gelingt; danach lehnt der Server jede weitere ab, der Code verfällt damit. Er erscheint in keiner Antwort und in keinem Protokoll. Umsetzung: Kap. 11.1, 11.2 |
| E-51 | Haushaltsschlüssel für mehrere Benutzer | Entscheidung vom 13.12.2026, schließt T-04. Jeder Benutzer hat ein Schlüsselpaar (X25519). Sein privater Schlüssel ist mit Schlüsseln aus Passwort und Wiederherstellungsschlüssel umschlossen (Argon2id, AES-256-GCM), wie bis M9 der DEK. Den DEK bekommt jeder Benutzer als HPKE-Umschlag an seinen öffentlichen Schlüssel (RFC 9180, dieselbe Suite wie die Sicherung); so kann der Server den DEK allen Benutzern neu zustellen, ohne ihre Passwörter zu kennen. Ein weiterer Benutzer kommt nur über eine Einladung dazu: Ein angemeldeter Verwalter erzeugt einen Einladungscode im Format des Einmalcodes (E-50); der Server umschließt den DEK mit einem Schlüssel aus dem Code. Der Code gilt einmal und 24 Stunden; der Verwalter kann die Einladung zurückziehen. Mit dem Code legt die Person Anmeldename und Passwort fest, bekommt ihr Schlüsselpaar und einen eigenen Wiederherstellungsschlüssel, dessen Sicherung sie wie bei der Einrichtung bestätigt (E-42). Einladungen kommen nicht in die Sicherung. Ein Schlüssel beim Server, etwa aus der `.env`, ist verworfen. Umsetzung: Kap. 4.5, 11.1 |
| E-52 | Entfernen eines Benutzers und Schlüsselwechsel | Entscheidung vom 13.12.2026. Ein Verwalter entfernt einen Benutzer; das ist immer mit einem Schlüsselwechsel verbunden, ohne Wahl. Zuerst ist der Zugang gesperrt: Sitzungen, Umschläge, Gerätesperren und Fehlversuche des Benutzers sind gelöscht, die Zeile in `benutzer` bleibt als deaktiviert, weil `buchung.erfasst_von` und das Audit-Log auf sie verweisen. Dann entsteht ein neuer DEK mit der nächsten Schlüsselversion, zugestellt an alle verbleibenden Benutzer; dazu ein neues Schlüsselpaar der Sicherung. Dokumente und alle mit dem DEK verschlüsselten Datensätze werden neu verschlüsselt; der alte DEK bleibt mit dem neuen umschlossen, bis das geschehen ist. Danach entsteht sofort eine Sicherung. Ältere Sicherungen öffnet das alte Passwort der entfernten Person, bis sie ablaufen; sie werden nicht automatisch gelöscht, die Oberfläche weist vor dem Entfernen deutlich darauf hin. Umsetzung: Kap. 11.1 |
| E-53 | Betriebsarten und Verwalter | Entscheidung vom 13.12.2026, ergänzt E-41. Der Haushalt hat einen Haushaltsschlüssel (DEK), auch in `haushalt_getrennt`; die Trennung leistet die Oberfläche, nicht die Verschlüsselung, und die Oberfläche sagt deutlich, wer trotzdem alles sehen kann (P-21). Die Betriebsart wählt der Verwalter in der Oberfläche, wenn er die zweite Person einlädt, nicht im Installer. Wechseln lässt sie sich nur von `haushalt_gemeinsam` nach `haushalt_getrennt`; ist nur noch ein Benutzer aktiv, gilt wieder `einzel`. Rolle Verwalter: Die erste Person ist Verwalter; ein Verwalter lädt ein, entfernt, ernennt Verwalter, wechselt die Betriebsart. Mindestens ein Verwalter bleibt. Ein Verwalter sieht keine fremden Akten, hebt keine Sperre eines anderen auf und setzt kein fremdes Passwort zurück. Umsetzung: Kap. 11.1 |
| E-54 | Eigentümer und Freigaben einer Akte | Entscheidung vom 13.12.2026. Eigentümer einer Akte ist, wer sie anlegt; er wird in jeder Betriebsart gespeichert. Freigaben haben die Stufen „lesen“ und „bearbeiten“; freigeben, Freigaben entziehen, übertragen und löschen darf nur der Eigentümer. Die Akten einer entfernten Person bleiben bei ihr und sind für niemanden sichtbar, außer über bestehende Freigaben; ein Verwalter kann sie später ausdrücklich übertragen (P-23). Ergänzt durch die Entscheidung vom 14.12.2026: Importläufe und Gläubiger einer entfernten Person werden wie ihre Akten behandelt, in jeder Betriebsart. Einen Importlauf sieht, wem er gehört, andere nur außerhalb von `haushalt_getrennt` und nur, solange sein Benutzer aktiv ist; den Lauf einer entfernten Person sieht also niemand. Einen Gläubiger sieht, wer ihn angelegt hat, andere außerhalb von `haushalt_getrennt`, solange der Benutzer aktiv ist, der ihn angelegt hat; sonst nur, wer eine Akte mit ihm sieht. Die Übertragung durch einen Verwalter (P-23) bleibt auf Akten beschränkt. Umsetzung: Kap. 4.5, 11.1 |
| E-55 | Audit-Log | Entscheidung vom 13.12.2026. Das Audit-Log hält Zeitpunkt, Benutzer, Entität, Aktion und die Namen geänderter Felder fest, keine Werte; so bleibt nach dem Löschen einer Akte (E-45) nichts von ihrem Inhalt darin. Es entsteht per Trigger in der Datenbank, die Laufzeitrolle darf es nur lesen und anhängen. Anmeldungen und lesende Zugriffe stehen nicht darin (P-24). Umsetzung: Kap. 4.5, 11.1 |
| E-56 | Mehrere Benutzer in Sicherung, Wiederherstellung und Update | Entscheidung vom 13.12.2026. Der Kopf einer Sicherung trägt die Umschläge aller aktiven Benutzer; jeder öffnet mit seinem damaligen Passwort oder Wiederherstellungsschlüssel die ganze Sicherung (P-25). Bringt eine Wiederherstellung eine inzwischen entfernte Person zurück, nennt das Skript ihren Anmeldenamen und fragt vor dem Umschalten nach; danach fordert die Oberfläche den Verwalter auf, sie erneut zu entfernen oder ausdrücklich zu behalten. Entscheidung vom 15.12.2026: Der Verwalter kann eine zurückgekehrte Person stattdessen bewusst behalten; dann verschwindet der Hinweis, bis eine spätere Wiederherstellung sie nach einem erneuten Entfernen wieder zurückbringt. Nach dem Update auf M9a bekommt der bestehende Benutzer bei der ersten Anmeldung sein Schlüsselpaar und einen neuen Wiederherstellungsschlüssel, den er bestätigt; der alte öffnet danach nur noch ältere Sicherungen. Umsetzung: Kap. 11.1, 11.2 |
| E-57 | Verhandlungsakte | Entscheidung vom 13.12.2026. **Schriftverkehr** ist ein Ereignistyp `schriftverkehr` mit Richtung (`eingehend`, `ausgehend`, `intern`), optionaler Art (eine Zeile bis 300 Zeichen, etwa „Brief“ oder „Telefonat“), Text (bis 10.000 Zeichen) und optionaler Uhrzeit. Er wirkt auf nichts: nicht auf Berechnung, Fristen, Verjährung, Status, Merkmale und Anrechnung; er ist weder `anerkenntnis` noch `letzte_verfahrenshandlung`, wer das meint, erfasst es zusätzlich, und die Oberfläche bietet das an. Anders als eine Zahlung lässt er sich ändern und löschen; das Audit-Log hält es fest (E-55). Belege über `ereignis_beleg`. Die Chronik der Akte zeigt alle Ereignisse nach Datum und Uhrzeit, filterbar nach Richtung. Die Uhrzeit gilt ohne Zeitzone, so wie sie eingegeben wurde (Entscheidung vom 15.12.2026). Gesucht wird zuerst in der Chronik der Akte und auf der Seite des Gläubigers (Entscheidung vom 15.12.2026). **An der Akte** kommen Rechtsgrund (bis 1.000 Zeichen), Notiz und Einschätzung dazu (je bis 20.000 Zeichen); die Einschätzung ist ausdrücklich die des Nutzers, das Programm wertet sie nicht aus (Kap. 1.2). **Am Gläubiger** kommen Art (`originaerglaeubiger`, `inkasso`, `erwerber`, `rechtsanwalt`, `sonstige`), Notiz und freier Kontakt (Ansprechpartner, Telefon, E-Mail) dazu. **Ruhen:** `akte_ruht` und `akte_wieder_aufgenommen` setzen und beenden das berechnete Merkmal `ruhend` (E-38); Fristen und Verjährung laufen weiter, die Akte rückt in Listen ans Ende, Warnungen bleiben. **Bestreiten:** `forderung_bestritten` bekommt den Umfang (`ganz`, `teilweise`) und bei `teilweise` optional einen Betrag; beides ist Angabe, keine Rechengröße. **Wiedervorlagen** sind eingetragene Termine ohne Norm in einer eigenen Tabelle, mit Betreff, Kategorie (`wiedervorlage`, `frist_gegenseite`, `eigene_frist`, `rechtsbehelf_ausserhalb_katalog`, `kontrolle`), fällig am, erledigt am und Notiz. Sie werden erledigt statt gelöscht; löschen lässt sich nur ein falsch angelegter Eintrag. Sie warnen 7 Tage vorher und am Tag selbst und stehen im Dashboard getrennt von den berechneten Fristen; die Oberfläche nennt sie nie „Frist“ ohne den Zusatz „eingetragen“. Fristen nach Kap. 5.4 werden weiter berechnet und nie gespeichert. Die Tabelle `aufgabe` entfällt; Nachwirkungs-Aufgaben bleiben berechnet. **Einträge am Gläubiger:** Schriftverkehr und Wiedervorlagen hängen an einer Akte oder an einem Gläubiger, nie an „irgendeiner“ Akte. Ein Schriftverkehr am Gläubiger ist ein Ereignis ohne Akte; Dokumente dürfen dafür statt zu einer Akte zu einem Gläubiger gehören (ergänzt E-43). Ein Eintrag an einer Akte folgt deren Rechten (E-54); ein Eintrag am Gläubiger gehört dem, der ihn anlegt, und in `haushalt_getrennt` sieht nur er ihn. Umsetzung: Kap. 4.5, 6, 10, 11.1 |
| E-58 | Vergleich und Erlass | Entscheidung vom 13.12.2026. Gemeint ist der außergerichtliche Vergleich; ein gerichtlicher Vergleich oder eine vollstreckbare Urkunde ist ein Titel (`errichtung_titel`). Ereignisse: `vergleich_angeboten` (von `glaeubiger` oder `schuldner`, Betrag, optional gültig bis), `vergleich_vereinbart` (Betrag, zahlbar bis, optional Rate), `vergleich_gescheitert`, `erlass` (Umfang `rest` oder `betrag`, bei `betrag` der Betrag, optional die Bestandteile). Berechnete Merkmale `vergleich_offen` und `vergleich_vereinbart` (Kap. 6). Erreichen die Zahlungen seit der Vereinbarung den Vergleichsbetrag, schlägt das Programm den Erlass des Rests vor, erfasst ihn aber nicht selbst. Ein **Erlass** mindert die Restschuld ohne Zahlung: Er wirkt in der Berechnung am Tag des Erlasses wie eine Zahlung (Kap. 5.2), ist aber keine; er löst keinen Neubeginn der Verjährung aus und bewegt kein Geld. Ein Teilerlass wird ohne Angabe nach der Anrechnungsregel der Akte verteilt, auf Wunsch auf genannte Bestandteile (P-27). Erreicht die Restschuld durch einen Erlass 0,00 €, ist das ein Ausgleich mit Nachwirkung (Kap. 6); Ausgleichstag ist der Tag des Erlasses. Wird der Erlass gelöscht, gilt wieder der Status aus den Ereignissen (E-37). **Buchung:** Der Erlass wird wie Zinsen und Anrechnung erst mit der nächsten Festschreibung gebucht (E-21, E-25), als `verbindlichkeiten.erlass` mit Soll auf den Bestandteilen und Haben auf dem Ertragskonto „Erlass“ je Haushalt; ändert sich die Berechnung für einen festgeschriebenen Zeitraum, bucht die nächste Festschreibung die Differenz als Korrekturbuchung. Umsetzung: Kap. 4.2, 4.3, 5.2, 6, Golden-Fall GK-0002 (Kap. 12) |
| E-59 | Titel, Vertreter und öffentlich-rechtliche Forderungen | Entscheidung vom 13.12.2026. **Titel** stehen in einer eigenen Tabelle, mehrere je Akte, mit Art (auch `verwaltungsakt` und `unbekannt`), Stelle (Gericht oder Behörde), Land, Aktenzeichen, erlassen am und Nachweis (`liegt_vor`, `behauptet`). Zustellung und Rechtskraft bleiben Ereignisse und verweisen optional auf ihren Titel. **Behaupteter Titel** (Entscheidung 6, abgewandelt): Restschuld und Status rechnen mit ihm wie mit einem vorliegenden. Die Verjährung zeigt das Programm in beiden Varianten, mit und ohne den Titel, deutlich als ungeklärt markiert, und schlägt die Anfrage nach einer Kopie vor (V-01). So sieht der Nutzer, welche Frist gilt, wenn der Titel nicht existiert (E-36). Beide Varianten folgen den Regeln aus Kap. 5.5; eine neue Norm gibt es nicht (P-28). **Vertreter** (Inkasso, Rechtsanwalt, Sonstige) stehen in einer eigenen Tabelle mit Anschrift, Kontakt und Notiz. Der Vertreter einer Akte zu einem Tag ergibt sich aus dem letzten Ereignis `vertreterwechsel` bis zu diesem Tag (E-38); „kein Vertreter“ heißt, der Gläubiger schreibt selbst. Eine Akte hat beliebig viele Aktenzeichen, je mit der Stelle, die es vergibt. Schreiben schlagen den Vertreter der Akte am Tag des Schreibens als Empfänger vor, sonst den Gläubiger, mit dessen Aktenzeichen; der Vorschlag bleibt änderbar. **Öffentlich-rechtliche Forderungen** trägt ein Kennzeichen an der Akte. Für sie berechnet das Programm weder Verjährung noch Rechtsbehelfsfristen, sondern zeigt einen Hinweis; Zinsen, Anrechnung und Restschuld rechnet es wie bei jeder Akte (P-26). Umsetzung: Kap. 4.5, 5.4, 5.5, 9 |
| E-60 | Stand von Schriftstücken | Entscheidung vom 13.12.2026. An der Zuordnung eines Dokuments zur Akte stehen Bezeichnung (bis 2.000 Zeichen), Datum des Schreibens, versendet am und gegenstandslos (ja/nein). Datei und Inhalt bleiben unveränderlich (E-43); diese Angaben lassen sich ändern und stehen im Audit-Log. „Gegenstandslos“ ist etwas anderes als „Entwurf“ (Kap. 9): Ein Entwurf kann versendet werden, ein gegenstandsloses Schriftstück ist erledigt. Andere Formate (DOCX, Markdown) wandelt der Nutzer vor dem Hochladen außerhalb des Programms in PDF um; das Programm nimmt weiter nur PDF, JPEG und PNG an. Umsetzung: Kap. 4.5 |
| E-61 | Modul Liquidität | Entscheidung vom 13.12.2026. Ein eigenes Modul `liquiditaet`, weder Kern noch Verbindlichkeiten, speichert datierte Stände: pfändbares Einkommen je Monat, verfügbare Einmalsumme, Quote eines Insolvenzplans (Wert des Nutzers) und Notiz. Es rechnet nichts, kennt keine Pfändungstabelle und wertet nichts aus (Kap. 1.2). Ein Stand gehört dem, der ihn anlegt; in `haushalt_getrennt` sieht nur er ihn. Das Modul importiert kein anderes Modul und wird von keinem importiert; es meldet beim Kern seine Tabelle für das Audit-Log, seine verschlüsselten Spalten, ein Dashboard-Widget und seinen Abschnitt der Übernahme an. Umsetzung: Kap. 1.3, 4.5, 10 |
| E-62 | Verschlüsselte Texte | Entscheidung vom 13.12.2026. Mit dem Haushaltsschlüssel (DEK) verschlüsselt sind alle Langtexte (Text des Schriftverkehrs, Notiz und Einschätzung der Akte, Notizen an Gläubiger, Vertreter, Wiedervorlage und Liquiditätsstand), der Rechtsgrund und die Bezeichnung eines Dokuments. Lesbar bleiben Namen von Gläubigern und Vertretern, der Betreff einer Wiedervorlage und die Art eines Schriftverkehrs, damit Listen, Sortierung und Filter ohne Umweg funktionieren. Gesucht wird in den verschlüsselten Texten nur im Speicher während der Anfrage, ohne Suchindex, mit den Suchbegriffen im Rumpf einer POST-Anfrage, nie in der URL. Jedes Modul meldet seine verschlüsselten Spalten beim Kern an; der Schlüsselwechsel (E-52) und die Stichprobe der Wiederherstellung (E-44) gehen diese Liste durch. Texte stehen nie in Protokollen, Fehlermeldungen oder im Audit-Log. Umsetzung: Kap. 11.1 |
| E-63 | Übernahme aus anderen Programmen | Entscheidung vom 13.12.2026. Ein Übernahmepaket ist ein ZIP-Archiv mit `paket.json` nach dem Schema `docs/import/schema.json` und den Dokumenten. Übernommen wird nur, was einen Platz hat: Unbekannte Felder, unbekannte Werte und Werte ohne Ziel brechen mit einem Bericht ab, nichts wird stillschweigend verworfen. Jede Akte bringt ihre ganze Historie mit, auch eine erledigte; einen Weg „erledigt ohne Rechenweg“ gibt es nicht. Ein Probelauf schreibt nichts. Der echte Lauf schreibt je Akte in einer Transaktion. Herkunftsschlüssel je Gläubiger, Vertreter und Akte sind je Haushalt eindeutig; ein zweiter Lauf überspringt schon übernommene Akten und ändert sie nicht. Bringt eine Akte einen Vergleichswert mit, prüft das Programm die berechnete Restschuld dagegen; weicht sie ab, wird die Akte nicht übernommen, außer das Paket bestätigt die Abweichung ausdrücklich mit Begründung. Das Paket darf je Akte den Tag der Eröffnung im alten Programm nennen; sonst gilt der Tag der Übernahme. Festschreibungen übernimmt es nicht. Eigentümer ist der übernehmende Benutzer. Aufgerufen wird die Übernahme mit einem Skript im Terminal (`uebernehmen.sh`, unter Windows `uebernehmen.ps1`), nicht über die Oberfläche. Bericht und Protokolle nennen keine Namen, Aktenzeichen und Beträge mit Personenbezug; der Bericht nennt Akten über ihren Herkunftsschlüssel und Stellen im Paket als JSON-Pointer. Fachlogik bleibt in den Modulen: Der Kern liest das Paket und reicht jeden Abschnitt an das Modul, das ihn angemeldet hat. Umsetzung: Kap. 8, 11.2 |
| E-64 | Anbindung von Sprachmodellen | Entscheidung vom 13.12.2026 (Grundsätze für M9c). **Zuerst ein MCP-Server** des Finanzmanagers. Welches Modell ihn nutzt (ein Cloud-Modell, ein lokales Modell oder eine andere App), entscheidet allein die App des Nutzers; der Finanzmanager speichert in M9c keine Schlüssel von KI-Anbietern. Optionale Funktionen im Programm selbst, etwa das Lesen von Gläubigeraufstellungen aus PDFs mit wählbarem Anbieter einschließlich lokaler Modelle, sind eine spätere, eigene Entscheidung. **Rechte:** Das Modell darf lesen, die Berechnung abfragen und Schreiben entwerfen. Zahlungen, Ereignisse und andere Änderungen legt es nur als Vorschlag an, der erst durch Bestätigung in der Oberfläche wirksam wird; kein Werkzeug bucht, storniert oder löscht direkt. Die Vorschläge nutzen dieselben Strukturen wie das Übernahmeformat (E-63). **Zugang:** standardmäßig aus; je Benutzer ausdrücklich freizuschalten als eigener, widerruflicher Zugang mit eingeschränkten Rechten, mit eigenem Schlüsselumschlag. Er unterliegt Eigentümer und Freigaben (E-54), jeder Zugriff steht im Audit-Log (E-55). Beim Freischalten sagt die Oberfläche deutlich, dass bei einem Cloud-Modell Daten an dessen Anbieter gehen, und nennt lokale Modelle als Alternative. **Erreichbarkeit:** nur lokal (stdio oder `127.0.0.1`), später optional im Heimnetz über den Dienst `https` (E-49); nie aus dem Internet, und Dienste, die eine öffentliche Adresse brauchen, werden nicht unterstützt. **Inhalte Dritter** (Schriftverkehr, Dokumente, Notizen) kennzeichnen die Werkzeuge in ihren Antworten als nicht vertrauenswürdige Daten, zum Schutz gegen Prompt-Injection. Antworten eines Modells sind keine Rechtsberatung des Programms; die Abgrenzung hängt an P-09. **Bibliothek:** das offizielle MCP-SDK für Python; seine Lizenz wird vor der Aufnahme gegen die Liste in `CLAUDE.md` geprüft. **Folge für M9a:** Das Datenmodell aus Benutzern, Umschlägen und Audit-Log ist so angelegt, dass ein solcher Zugang als weitere, eingeschränkte Art von Zugang ohne Umbau dazukommen kann (Kap. 4.5). Umsetzung: Kap. 11.1, 13 |

---

## 3 Fachbegriffe

| Begriff | Bedeutung |
|---|---|
| Haushalt | Installationseinheit; enthält Benutzer, Akten und Konten |
| Akte | Eine Verbindlichkeit gegenüber einem Gläubiger aus einem Rechtsgrund. Mehrere Titel desselben Gläubigers ergeben mehrere Akten |
| Gläubiger | Inhaber der Forderung, mit einer Art (Originärgläubiger, Inkasso, Erwerber der Forderung, Rechtsanwalt, Sonstige). Ein Inkassounternehmen, das nur vertritt, wird als Vertreter erfasst, eine Abtretung als Ereignis |
| Vertreter | Wer für den Gläubiger schreibt, etwa Inkasso oder Rechtsanwalt; je Akte und Tag aus Ereignissen `vertreterwechsel` berechnet (E-59) |
| Titel | Vollstreckungsbescheid, Urteil, Versäumnisurteil, Kostenfestsetzungsbeschluss, gerichtlicher Vergleich, vollstreckbare Urkunde, Verwaltungsakt. Nachweis `liegt_vor` oder `behauptet` (E-59) |
| Schriftverkehr | Ereignis ohne Wirkung auf Rechnung, Fristen und Status: Brief, E-Mail, Telefonat oder Notiz, mit Richtung (E-57) |
| Wiedervorlage | Vom Nutzer eingetragener Termin ohne Norm; keine Frist im Sinne von Kap. 5.4 (E-57) |
| Vergleich | Außergerichtliche Einigung über einen geringeren Betrag; gerichtlicher Vergleich ist ein Titel (E-58) |
| Erlass | Verzicht des Gläubigers auf einen Betrag oder den Rest; mindert die Restschuld ohne Zahlung (E-58) |
| Übernahmepaket | ZIP-Archiv mit `paket.json` und Dokumenten, mit dem ein Bestand aus einem anderen Programm übernommen wird (E-63) |
| Herkunftsschlüssel | Undurchsichtiger Schlüssel aus dem Übernahmepaket, je Haushalt eindeutig; verhindert doppelte Übernahme (E-63) |
| Liquiditätsstand | Datierte Werte des Nutzers zu pfändbarem Einkommen, Einmalsumme und Insolvenzplanquote, ohne Rechnung (E-61) |
| Bestandteil | Teil der Forderung mit eigener Rechtslogik: Hauptforderung, Zinsen, vorgerichtliche Kosten, Verfahrenskosten, Vollstreckungskosten |
| Zinsregel | Berechnungsvorschrift für die Zinsen eines Bestandteils |
| Abschnitt | Teil eines Zinslaufs vom ersten Zinstag oder einer Teilung bis zur nächsten Teilung, zum Ende der Verzinsung oder zum Stichtag (Kap. 5.2 Schritt 2). Innerhalb eines Abschnitts bleiben Zinsbasis, Satz und Tagesbasis gleich; seine Zinsen werden auf Cent gerundet |
| Teilungstag | Frei eintragbarer Tag einer Akte, an dem ein neuer Abschnitt beginnt, etwa ein Buchungstag des Gläubigers laut seiner Aufstellung (E-32) |
| Ereignis | Datiertes, rechtlich relevantes Geschehen (Zustellung, Rechtskraft, Zahlung, Vollstreckungsantrag …). Fristen werden aus Ereignissen abgeleitet |
| Buchung | Unveränderlicher Geschäftsvorfall aus mindestens zwei Postings, deren Summe null ist; sie betreffen mindestens zwei verschiedene Konten |
| Buchungsdatum | Ordnet eine Buchung einem Zeitraum zu; nach ihm richten sich die Salden (Kap. 4.1) |
| Wertstellung | Tag, ab dem eine Buchung fachlich wirkt; nach ihr richten sich Zinsen, Anrechnung und Fristen (Kap. 4.1) |
| Stichtag | Datum, zu dem Salden und Zinsen berechnet werden |
| Restschuld | Summe der berechneten offenen Beträge der Bestandteile einer Akte zu einem Stichtag (Kap. 4.1) |
| Festschreibung | Abschluss einer Akte zu einem Stichtag, auf ausdrückliche Anforderung. Sie bucht die bis dahin berechneten, noch nicht gebuchten Zinsen und die Anrechnung sowie Korrekturbuchungen und sperrt die Konten der Akte bis zum Stichtag. Der Zeitraum bis einschließlich Stichtag ist danach abgeschlossen (Kap. 5.2 Schritt 7) |
| Korrekturbuchung | Buchung einer Festschreibung, die eine nachträgliche Differenz zwischen Berechnung und gebuchten Beträgen eines früheren festgeschriebenen Zeitraums ausgleicht; sie ist kein Storno und wird nie storniert (Kap. 5.2 Schritt 7) |

---

## 4 Datenmodell

### 4.1 Grundprinzipien

- Kein Saldo wird als Wahrheit gespeichert. Jeder Saldo ist die Summe der Postings eines Kontos mit Buchungsdatum bis einschließlich Stichtag. Saldo-Snapshots sind als Cache zulässig.
- Jede Buchung hat zwei Daten (E-26). Das **Buchungsdatum** ordnet sie einem Zeitraum zu und bestimmt die Salden. Die **Wertstellung** bestimmt, ab wann sie fachlich wirkt; nach ihr rechnen Zinsen, Anrechnung und Fristen. Liegt die Wertstellung im offenen Zeitraum der Akte, sind beide gleich. Liegt sie in einem festgeschriebenen Zeitraum der Akte (Kap. 5.2 Schritt 7), ist das Buchungsdatum der Tag der Erfassung: der Kalendertag von `erfasst_am` in der Zeitzone der Installation, nicht der UTC-Tag. Ausgenommen sind die Buchungen einer Festschreibung selbst; sie haben Buchungsdatum und Wertstellung an deren Stichtag. Das Buchungsdatum liegt nie vor der Wertstellung.
- Buchungen und Postings sind unveränderlich. Ein Erfassungsfehler wird durch Stornobuchung und Neubuchung korrigiert. Ein Storno beseitigt einen Erfassungsfehler: Die Buchung war falsch, den gebuchten Vorgang, etwa die Zahlung, hat es nie gegeben. Eine Rücklastschrift ist deshalb kein Storno, sondern ein tatsächliches Ereignis. Die Stornobuchung hat dieselbe Wertstellung wie die Ursprungsbuchung (E-18). Liegt diese Wertstellung im offenen Zeitraum, übernimmt das Storno das Buchungsdatum der Ursprungsbuchung, sonst ist es der Tag der Erfassung (E-26). Wann korrigiert wurde, steht in `erfasst_am`. Differenzen der Berechnung für festgeschriebene Zeiträume gleicht dagegen eine Korrekturbuchung aus (Kap. 5.2 Schritt 7); sie ist kein Storno.
- Zinsen und die Anrechnung von Zahlungen werden nicht aus Salden abgelesen, sondern bei jeder Abfrage berechnet (E-21). Gebucht werden sie nur bei einer Festschreibung (Kap. 5.2 Schritt 7). Die **Restschuld** einer Akte ist die Summe der berechneten offenen Beträge ihrer Bestandteile zum Stichtag; sie wird nie negativ. Ein Betrag, der sich nicht mehr anrechnen lässt, ergibt eine **Überzahlung**. Sie wird angezeigt; die Festschreibung bucht sie nicht auf Bestandteile um (Prüfpunkt P-20). Die Überzahlung ist ein Rechenergebnis, nicht der Saldo des Zahlungskontos: Dieser enthält bis zur nächsten Festschreibung auch alle noch nicht festgeschriebenen Zahlungen und kann nach einem Storno in einen festgeschriebenen Zeitraum bis zur nächsten Korrekturbuchung sogar das umgekehrte Vorzeichen haben.
- Vorzeichen: Soll positiv, Haben negativ. Die Summe der Postings jeder Buchung ist null; die Datenbank erzwingt das am Ende jeder Transaktion.
- Beträge: `NUMERIC(19,4)`. Währung je Konto; Release 1 kennt nur EUR.

### 4.2 Kontenrahmen

Die Kontoart ist eine der fünf Grundarten des Kerns: `aktiv`, `passiv`, `aufwand`, `ertrag`, `eigenkapital`. Wofür ein Konto dient, sagt seine Rolle. Rollen folgen dem Schema `<modul>.<name>` (E-17); Rollen des Kerns beginnen mit `kern.`.

Beim Anlegen einer Akte legt das Modul Verbindlichkeiten je Bestandteil ein Passivkonto und für die Akte ein Zahlungskonto an und verknüpft sie über seine Tabelle `akte_konto` mit der Akte (Kap. 4.5):

| Konto | Kontoart | Rolle |
|---|---|---|
| Hauptforderung | Passiv | `verbindlichkeiten.hauptforderung` |
| Zinsen (eines je Zinsregel) | Passiv | `verbindlichkeiten.zinsen` |
| Vorgerichtliche Kosten | Passiv | `verbindlichkeiten.kosten_vorgerichtlich` |
| Verfahrenskosten | Passiv | `verbindlichkeiten.kosten_verfahren` |
| Vollstreckungskosten | Passiv | `verbindlichkeiten.kosten_vollstreckung` |
| Zahlungen (eines je Akte) | Passiv | `verbindlichkeiten.zahlungen` |

Auf das Zahlungskonto gehen Zahlungen ungeteilt (E-21). Die Anrechnung auf die Bestandteile wird berechnet und erst mit einer Festschreibung vom Zahlungskonto auf die Bestandteile umgebucht (Kap. 5.2 Schritt 7). Bei jeder Festschreibung sperrt das Modul die Konten der Akte bis zum Stichtag (E-27).

Je Haushalt existieren:

| Konto | Kontoart | Rolle | Angelegt von |
|---|---|---|---|
| Eröffnung Altlasten | Eigenkapital | `verbindlichkeiten.eroeffnung` | Modul Verbindlichkeiten, bei der ersten Akte |
| Zinsaufwand | Aufwand | `verbindlichkeiten.zinsaufwand` | Modul Verbindlichkeiten, bei der ersten Akte |
| Kostenaufwand | Aufwand | `verbindlichkeiten.kostenaufwand` | Modul Verbindlichkeiten, bei der ersten Akte |
| Erlass | Ertrag | `verbindlichkeiten.erlass` | Modul Verbindlichkeiten, bei der ersten Festschreibung mit Erlass (M9b, E-58) |
| Externe Mittel | Eigenkapital | `kern.externe_mittel` | Kern |

Die Konten des Moduls existieren je Haushalt, gehören aber fachlich zum Modul. Von den Rollen kennt der Kern nur `kern.externe_mittel`. Die Konten je Haushalt sperrt eine Festschreibung nicht (E-27).

„Externe Mittel“ steht für Geld, das aus nicht erfassten Konten gezahlt wird. Sobald Bankkonten als Aktivkonten hinzukommen, bucht eine Zahlung gegen das jeweilige Bankkonto statt gegen „Externe Mittel“. Am übrigen Modell ändert sich nichts.

Vorbereitet, nicht implementiert: Bankkonto (Aktiv), Depot (Aktiv), Sachwert (Aktiv), Forderung gegen Dritte (Aktiv, Gläubigersicht). Ihre Rollen tragen das Präfix des Moduls, das sie einführt.

### 4.3 Buchungsarten

| Vorgang | Art | Soll | Haben |
|---|---|---|---|
| Erfassung einer Altlast | `verbindlichkeiten.entstehung` | Eröffnung Altlasten | Hauptforderung (und ggf. Kosten, aufgelaufene Zinsen) |
| Neue Kosten (z. B. Vollstreckung) | `verbindlichkeiten.kosten` | Kostenaufwand | Kosten (vorgerichtlich, Verfahren, Vollstreckung) |
| Zahlung | `verbindlichkeiten.zahlung` | Zahlungen | Externe Mittel bzw. später Bankkonto |
| Festschreibung der Zinsen bis Stichtag | `verbindlichkeiten.zinslauf` | Zinsaufwand | Zinsen |
| Festschreibung der Anrechnung bis Stichtag | `verbindlichkeiten.anrechnung` | Bestandteile laut Anrechnung (Kap. 5.3) | Zahlungen |
| Festschreibung eines Erlasses bis Stichtag (M9b, E-58) | `verbindlichkeiten.erlass` | Bestandteile laut Erlass (Kap. 5.2) | Erlass |
| Korrektur eines Erfassungsfehlers | `kern.storno` | Storno der Ursprungsbuchung | + Neubuchung |

- Zinsen und Anrechnung werden nicht laufend gebucht, sondern nur bei einer Festschreibung (E-21, Kap. 5.2 Schritt 7). Eine Korrekturbuchung für einen festgeschriebenen Zeitraum hat die Art der Buchung, die sie korrigiert (`verbindlichkeiten.zinslauf`, `verbindlichkeiten.anrechnung` oder `verbindlichkeiten.erlass`); Soll und Haben richten sich je Konto nach dem Vorzeichen der Differenz.
- Aufgelaufene Zinsen bei der Erfassung einer Altlast sind nur feste Beträge, die Titel oder Aufstellung ausweisen, und nur für Zeiträume, für die keine Zinsregel rechnet. Laufende Zinsen werden nie mit der Entstehung gebucht.
- Neue Kosten oder Altlast (Entscheidung vom 21.11.2026): Ein Kosten-Bestandteil, dessen `entstanden_am` nach dem Tag der Eröffnung der Akte liegt, ist neue Kosten (`verbindlichkeiten.kosten`, Soll Kostenaufwand). Kosten vom Tag der Eröffnung oder davor und Kosten ohne `entstanden_am` gehören zur Erfassung der Altlast (`verbindlichkeiten.entstehung`, Soll Eröffnung Altlasten); ohne `entstanden_am` ist die Wertstellung der Tag der Eröffnung. Tag der Eröffnung ist der Kalendertag, an dem die Akte angelegt wurde, in der Zeitzone der Installation; bei einer übernommenen Akte der Tag aus dem Übernahmepaket, sonst der Tag der Übernahme (E-63). Ab M9b steht er an der Akte (`eroeffnet_am`); die Datenbank setzt ihn als Vorgabe aus demselben Zeitpunkt wie `angelegt_am`, und bestehende Akten bekamen bei der Migration den Tag ihrer Anlage. Die Oberfläche zeigt ihn an, ändert ihn aber nicht. Hauptforderung und Zinsen bucht immer die Erfassung der Altlast.
- Verteilt der Schuldner eine Zahlung auf mehrere Akten, entsteht je Akte eine eigene Buchung auf deren Zahlungskonto.

Buchungsarten folgen dem Schema `<modul>.<name>` (E-17). Der Kern kennt nur `kern.storno`; die übrigen Arten meldet das Modul mit seiner Umsetzung beim Kern an. In M1 prüft die Datenbank nur das Format, keine Liste.

### 4.4 Buchungskern (Skizze, nicht ausführbar)

Die Tabellen gehören dem Kern und verweisen auf keine Tabelle eines Moduls (E-17).

```sql
CREATE TABLE haushalt (
  id           uuid PRIMARY KEY,
  betriebsart  text NOT NULL CHECK (betriebsart IN ('einzel','haushalt_gemeinsam','haushalt_getrennt'))
  -- bundesland (Kap. 4.5) folgt mit den Feiertagen (M4)
);

CREATE TABLE konto (
  id           uuid PRIMARY KEY,
  haushalt_id  uuid NOT NULL REFERENCES haushalt,
  kontoart     text NOT NULL CHECK (kontoart IN ('aktiv','passiv','aufwand','ertrag','eigenkapital')),
  rolle        text NOT NULL CHECK (rolle ~ '^[a-z_]+\.[a-z_]+$'),  -- <modul>.<name> (E-17)
  waehrung     char(3) NOT NULL DEFAULT 'EUR' CHECK (waehrung = 'EUR'),  -- Release 1: nur EUR
  bezeichnung  text NOT NULL
);

CREATE TABLE buchung (
  id           uuid PRIMARY KEY,
  haushalt_id  uuid NOT NULL REFERENCES haushalt,
  art          text NOT NULL CHECK (art ~ '^[a-z_]+\.[a-z_]+$'),  -- <modul>.<name>, Kap. 4.3
  wertstellung date NOT NULL,                       -- fachlich wirksam ab (E-26)
  buchungsdatum date NOT NULL,                      -- Zuordnung zum Zeitraum (E-26); setzt das Modul
  erfasst_am   timestamptz NOT NULL DEFAULT now(),  -- setzt ein Trigger, siehe unten
  erfasst_txid xid8 NOT NULL,                       -- setzt ein Trigger, siehe unten
  erfasst_von  uuid,                                -- setzt ein Trigger aus der Sitzung, siehe unten
  storno_von   uuid UNIQUE REFERENCES buchung,      -- höchstens ein Storno je Buchung
  stornierbar  boolean NOT NULL DEFAULT true,       -- E-28; beim Einfügen gesetzt, unveränderlich
  -- Kein Beleg an der Buchung; der Beleg einer Zahlung hängt am Ereignis zahlung
  --   (ereignis_beleg, E-43). Ein späteres Modul kann eine Spalte per Migration ergänzen.
  text         text,
  CHECK ((art = 'kern.storno') = (storno_von IS NOT NULL)),
  CHECK (storno_von <> id),
  CHECK (buchungsdatum >= wertstellung),            -- E-27
  FOREIGN KEY (erfasst_von, haushalt_id) REFERENCES benutzer (id, haushalt_id)
);

CREATE TABLE posting (
  id           uuid PRIMARY KEY,
  buchung_id   uuid NOT NULL REFERENCES buchung,
  konto_id     uuid NOT NULL REFERENCES konto,
  betrag       numeric(19,4) NOT NULL CHECK (betrag <> 0)
);

CREATE TABLE konto_sperre (                         -- E-27; nur anhängend
  konto_id     uuid NOT NULL REFERENCES konto,
  gesperrt_bis date NOT NULL,                       -- gesperrt bis einschließlich dieses Tags
  erfasst_am   timestamptz NOT NULL DEFAULT now(),  -- setzt ein Trigger, wie bei buchung
  PRIMARY KEY (konto_id, gesperrt_bis)
);
-- Sperrdatum eines Kontos ist das größte gesperrt_bis seiner Zeilen; ohne Zeile ist es nicht gesperrt.
-- Am Ende jeder Transaktion (DEFERRABLE INITIALLY DEFERRED CONSTRAINT TRIGGER) gilt je Buchung:
--   mindestens zwei Postings auf mindestens zwei verschiedenen Konten; SUM(betrag) = 0;
--   alle Konten gehören zum Haushalt der Buchung;
--   ein Storno besteht genau aus den negierten Postings der Ursprungsbuchung.
-- Sofort beim Einfügen (Trigger):
--   erfasst_am setzt ein Trigger auf now(), den Beginn der Transaktion, und erfasst_txid auf
--   pg_current_xact_id(), die Nummer der Transaktion; Werte vom Client werden überschrieben.
--   Postings entstehen nur in der Transaktion, in der auch ihre Buchung entsteht: Ein Posting
--   wird nur angenommen, wenn erfasst_txid seiner Buchung gleich pg_current_xact_id() und ihr
--   erfasst_am gleich now() ist. In derselben Transaktion gilt beides immer; erfasst_am und
--   now() sind beide der Beginn der Transaktion. Die Transaktionsnummer ist nötig, weil now()
--   nicht je Transaktion eindeutig ist: Mehrere Transaktionen einer Client-Nachricht können
--   denselben Zeitstempel haben. Die Nummer ist innerhalb eines Clusters eindeutig und gilt
--   auch in Savepoints, zusammen mit erfasst_am auch über eine Wiederherstellung hinweg: In
--   einem neuen Cluster kann sich die Nummer einer eingespielten Buchung wiederholen, ihr
--   erfasst_am liegt aber in der Vergangenheit (E-44).
--   erfasst_von setzt ein Trigger aus der Einstellung finanzmanager.benutzer der Transaktion;
--   die Anwendung setzt sie für jede angemeldete Anfrage (Kap. 11.1). Ein Wert vom Client wird
--   überschrieben. Ohne Einstellung bleibt die Spalte leer: bei Buchungen vor Migration 0006
--   und bei Buchungen ohne Anmeldung, etwa der Beispielakte des Testbetriebs. Der
--   Fremdschlüssel stellt sicher, dass der Benutzer zum Haushalt der Buchung gehört.
--   Storno: Die Ursprungsbuchung existiert, ist selbst kein Storno, gehört zum selben
--   Haushalt, hat dieselbe Wertstellung (E-18) und ist stornierbar (E-28). Das Buchungsdatum
--   des Stornos liegt nicht vor dem der Ursprungsbuchung (E-28).
--   Kontosperre (E-27): Ein Posting wird abgelehnt, wenn das Buchungsdatum seiner Buchung am
--   oder vor dem Sperrdatum seines Kontos liegt. Das gilt auch für ein Storno.
--   Eine neue Zeile in konto_sperre wird nur angenommen, wenn gesperrt_bis größer ist als
--   das bisherige Sperrdatum des Kontos; ihr erfasst_am setzt ein Trigger auf now().
--   gesperrt_bis liegt nicht nach current_date, dem heutigen Tag in der Zeitzone der Sitzung
--   (E-29).
-- Nebenläufigkeit (Kap. 5.2 Schritt 7): Ist eine Sperre committet, ändert sich die Menge der
--   Postings des Kontos mit Buchungsdatum bis zum Sperrdatum nicht mehr, auch nicht durch
--   Transaktionen, die schon vorher liefen. Ab dem Zeitpunkt, zu dem die sperrende
--   Transaktion das Konto hält (ausdrücklich vorab oder mit dem Einfügen der Sperre),
--   scheitert jede andere, die Postings auf das Konto einfügt; umgekehrt scheitert das
--   Halten, solange eine andere Transaktion auf dem Konto bucht; jeweils sofort und ohne zu
--   warten. Was vor dem Halten committet ist, gehört zum gesperrten Zeitraum. Hält eine
--   Festschreibung die Konten, bevor sie rechnet, rechnet sie deshalb auf genau den Postings,
--   die ihre Sperre einfriert.
-- Isolationsstufe: Postings und Sperren gibt es nur in READ COMMITTED; andere Stufen lehnt die
--   Datenbank ab, weil eine Transaktion in REPEATABLE READ oder SERIALIZABLE eine später
--   committete Sperre nicht sähe.
-- Buchungsdatum (E-26 bis E-28): Welches Buchungsdatum eine Buchung bekommt, entscheidet das
--   Modul; der Kern übernimmt es und prüft es gegen die Wertstellung (CHECK oben), gegen die
--   Kontosperre und beim Storno gegen das Buchungsdatum der Ursprungsbuchung. Die Sperre kennt
--   keine Akte und keine Festschreibung, nur Konto und Datum (E-17).
-- UPDATE, DELETE und TRUNCATE auf buchung, posting und konto_sperre sind per Trigger verboten.
-- An konto sind id, haushalt_id, kontoart, rolle und waehrung unveränderlich.
-- Die Trigger feuern immer, auch bei session_replication_role = replica.
-- Rechte (E-19; für konto_sperre diese Skizze): Die Laufzeitrolle darf auf buchung, posting
--   und konto_sperre nur lesen und einfügen; in M1 gilt das auch für haushalt und konto.
--   Seit Migration 0012 löscht sie ein Konto ohne Postings und Sperre, etwa mit einer Akte
--   ohne Buchungen (E-45); auf ein gebuchtes Konto verweisen posting oder konto_sperre.
-- Buchungsdatum, Kontosperre und stornierbar (E-26 bis E-29) kommen mit Migration 0002,
--   erfasst_von mit Migration 0006 (M8).
-- Beträge: NUMERIC(19,4) rundet eine fünfte und jede weitere Nachkommastelle still, und kein
--   Trigger sieht den ursprünglichen Wert. Deshalb lehnt die Anwendung solche Beträge vor dem
--   Speichern ab (kern/geld). Beträge ab 10^15 weist schon die Datenbank zurück (Überlauf); die
--   Anwendung prüft auch das vorher, um einen verständlichen Fehler zu liefern. Der Buchungskern
--   rundet nie; Module runden vorher über kern/geld.
```

### 4.5 Fachtabellen

Kern-Tabellen verweisen nur auf Kern-Tabellen; Tabellen eines Moduls dürfen auf Kern-Tabellen verweisen, nie umgekehrt. Einzige Ausnahme ist `audit_log`, ohne Fremdschlüssel (E-17).

**Kern-Tabellen**

| Tabelle | Wesentliche Felder |
|---|---|
| `haushalt` | Betriebsart (`einzel`, `haushalt_gemeinsam`, `haushalt_getrennt`), Bundesland (für Feiertage). Die Laufzeitrolle ändert ab Migration 0021 nur die Betriebsart (E-53) |
| `benutzer` | Haushalt, Anmeldename (je Haushalt ohne Unterschied der Groß- und Kleinschreibung eindeutig), Passwort-Hash (Argon2id), im Heimnetz gesperrt bis; ab M9a Verwalter (ja/nein), deaktiviert am (E-52, E-53) und behalten am, der Zeitpunkt, zu dem ein Verwalter die Person nach einer Wiederherstellung behalten hat (E-56, Migration 0024). Die Laufzeitrolle legt Benutzer an und ändert nur Passwort-Hash, Sperre im Heimnetz, Verwalter, deaktiviert am und behalten am; sie löscht keine. Ein Trigger hält mindestens einen aktiven Verwalter je Haushalt |
| `geraetesperre` | Benutzer, Gerät (HMAC-SHA256 der Adresse, IPv6 je /64, oder `lokal` für den Browser auf dem Rechner der Installation; nie die Adresse selbst), Fehlversuche in Folge, gesperrt bis. Je Benutzer und Gerät eine Zeile; abgelaufene Zeilen ohne Fehlversuche werden gelöscht. Die Laufzeitrolle legt Zeilen an, löscht sie und ändert nur Fehlversuche und Sperre. Nicht in der Sicherung enthalten (Kap. 11.1, Sperre) |
| `fehlversuch` | Benutzer, Zeitpunkt; ein Fehlversuch je Zeile, ohne Gerät, für die Grenze von 50 in 15 Minuten. Ältere Zeilen werden gelöscht. Die Laufzeitrolle legt Zeilen an und löscht sie; sie ändert keine. Nicht in der Sicherung enthalten (Kap. 11.1, Sperre) |
| `schluessel_umschlag` | Benutzer, Art (`passwort`, `wiederherstellung`), Inhalt (`dek`, `privat`), Salz, Parameter der Ableitung (Argon2id), Umschlag, umschlossen am, bestätigt am (nur beim Wiederherstellungsschlüssel). Je Benutzer und Art ein Umschlag. Bis M9 umschließt er den Dokumentschlüssel (DEK), ab M9a den privaten Schlüssel des Benutzers (E-51); der Inhalt sagt, welchen. Umschläge aus der Zeit vor M9a behalten `dek` bis zur ersten Anmeldung nach dem Update (E-56). Die Laufzeitrolle legt Umschläge an und ändert alles außer Benutzer und Art; sie löscht sie nur beim Entfernen eines Benutzers (E-52, Kap. 11.1) |
| `benutzerschluessel` | Benutzer (je Benutzer ein Schlüsselpaar), öffentlicher Schlüssel (X25519, 32 Byte), angelegt am (M9a, E-51). Der private Schlüssel steht nur umschlossen in `schluessel_umschlag`. Die Laufzeitrolle legt Zeilen an und löscht sie beim Entfernen eines Benutzers; sie ändert keine |
| `dek_umschlag` | Benutzer, Schlüsselversion, HPKE-Umschlag des DEK an den öffentlichen Schlüssel des Benutzers (gekapselter Schlüssel und Chiffrat; die Zusatzdaten, bei HPKE der Kontext `info`, nennen Haushalt, Benutzer und Schlüsselversion), angelegt am (M9a, E-51). Je Benutzer und Schlüsselversion ein Umschlag. Die Laufzeitrolle legt Umschläge an und löscht sie beim Entfernen eines Benutzers und nach einem Schlüsselwechsel |
| `schluesselwechsel` | Haushalt (höchstens ein laufender Wechsel), neue und alte Schlüsselversion, alter DEK umschlossen mit dem neuen, begonnen am, beendet am (M9a, E-52, Migration 0022). Solange ein Wechsel läuft, setzt ihn jede Anmeldung eines Benutzers fort. Die Laufzeitrolle legt die Zeile an und setzt das Ende; den umschlossenen alten DEK löscht sie danach |
| `einladung` | Haushalt, eingeladen von (Verwalter), Betriebsart (nur bei der Einladung der zweiten Person, solange der Haushalt `einzel` ist; die Annahme übernimmt sie, E-53), Salz, Parameter der Ableitung (Argon2id), DEK umschlossen mit einem Schlüssel aus dem Einladungscode (Zusatzdaten nennen Haushalt und Einladung), gültig bis, angelegt am (M9a, E-51, Migration 0021). Der Code selbst wird nicht gespeichert. Die Laufzeitrolle legt Einladungen an und löscht sie bei Annahme, Rückzug und Ablauf; sie ändert keine. Nicht in der Sicherung enthalten (Kap. 11.1, Backups) |
| `sicherungsschluessel` | Haushalt (je Haushalt ein Schlüsselpaar), öffentlicher Schlüssel (X25519, 32 Byte), privater Schlüssel umschlossen mit dem DEK, angelegt am. Die Laufzeitrolle legt das Paar bei der Anmeldung an und ersetzt es beim Schlüsselwechsel (E-52, Migration 0022); sie löscht es nicht (Kap. 11.1, Backups) |
| `sicherungsauftrag` | Haushalt, Anlass (`passwort_geaendert`, `passwort_zurueckgesetzt`, `wiederherstellungsschluessel_bestaetigt`; ab M9a auch `einladung_angenommen` und `schluesselwechsel_beendet`), Status (`offen`, `laeuft`, `fertig`, `fehlgeschlagen`), angelegt, begonnen und beendet am, Dateiname der Sicherung oder Fehlermeldung ohne Inhalte. Die Laufzeitrolle legt Aufträge an, nur mit Haushalt und Anlass, und liest sie; Status und Ergebnis setzt allein der Dienst `sicherung` mit der Eigentümerrolle. Ein Trigger meldet jeden neuen Auftrag mit `NOTIFY sicherungsauftrag` (Kap. 11.1, Backups; E-44) |
| `sicherungsstand` | Haushalt (je Haushalt eine Zeile), Zeitpunkt des letzten Versuchs, sein Ergebnis (`erfolg`, `ziel_ohne_markierung`, `fehlgeschlagen`), Zeitpunkt der letzten gelungenen Sicherung; keine Inhalte, Pfade oder Fehlertexte. Die Laufzeitrolle liest nur; schreiben darf allein die Eigentümerrolle (Dienst `sicherung` und `sichern.sh`, E-19). Nicht in der Sicherung enthalten (Kap. 11.1, Backups) |
| `sitzung` | SHA-256 des Sitzungstokens (nie das Token selbst), Benutzer, CSRF-Token, DEK umschlossen mit einem Schlüssel aus dem Sitzungstoken, Schlüsselversion dieses DEK (ab Migration 0022), angelegt am, zuletzt aktiv. Die Laufzeitrolle legt Sitzungen an, löscht sie und ändert nur „zuletzt aktiv“ und, beim Schlüsselwechsel, DEK und Schlüsselversion der Sitzung, die ihn beginnt (E-52, Migration 0022; Kap. 11.1) |
| `konto`, `buchung`, `posting` | siehe Kap. 4.4 |
| `konto_sperre` | Konto, gesperrt bis, erfasst am; nur anhängend (Kap. 4.4). Umsetzung der Kontosperre (E-27) |
| `dokument` | Haushalt, Art (`pdf`, `jpeg`, `png`), Dateiname (1 bis 255 Zeichen, ohne Steuerzeichen, Schrägstriche und Leerzeichen am Rand), SHA-256 des Klartexts, Größe (1 Byte bis 20 MiB), Schlüsselversion, angelegt am. Der Inhalt liegt verschlüsselt in der Ablage, nicht in der Datenbank (Kap. 11.1). Die Laufzeitrolle legt Dokumente an und löscht sie; ändern darf sie nur die Schlüsselversion beim Schlüsselwechsel (E-43, E-52) |
| `csv_profil` | Haushalt, Name (je Haushalt eindeutig), Spaltenzuordnung, Trennzeichen, Kodierung, Datumsformat, Dezimal- und Tausendertrennzeichen, übersprungene Kopfzeilen (Kap. 8) |
| `import_lauf` | Haushalt, Benutzer (ab M9a; Lauf und Zeilen sieht er selbst, andere nur außerhalb von `haushalt_getrennt` und nur, solange er aktiv ist; E-54, Entscheidung vom 14.12.2026), Format (`csv`, `camt053`), Name des CSV-Profils, Wertstellung aus Buchungstag oder Valuta (E-39), Zahl der gelesenen Umsätze, angelegt am, abgeschlossen am. Die Datei selbst wird nicht gespeichert (Kap. 8) |
| `import_zeile` | Lauf (Quelle), Position in der Datei, Datum (Wertstellung nach E-39), Buchungstag, Valuta, Betrag, Gegen-IBAN, Name des Gegenübers, Verwendungszweck, Schlüssel für Duplikate, Status (`offen`, `gebucht`). Nur Zahlungskandidaten; Duplikate werden markiert, nicht verhindert; eine gebuchte Zeile ist unveränderlich. Die Zuordnung zur Akte macht das Modul |
| `import_zeile_buchung` | Importzeile, Buchung: die erzeugten Buchungen einer Zeile (je Akte eine, Kap. 4.3); jede Buchung stammt aus höchstens einer Zeile; nur anhängend |
| `audit_log` | Haushalt, Benutzer, Art des Zugangs (`zugang`, bis M9c `anmeldung`, E-64; dazu `wiederherstellung` für den Eintrag einer Wiederherstellung), Zeitpunkt (UTC), Entität (`entitaet_typ`, `entitaet_id`, ohne Fremdschlüssel), Aktion (`anlegen`, `aendern`, `loeschen`; `wiederherstellen` nur mit dem Zugang `wiederherstellung` und umgekehrt, Migration 0023), Namen der geänderten Felder – ohne Werte; nur anhängend (E-55). Geschrieben wird es von Triggern auf den protokollierten Tabellen, nur den Eintrag einer Wiederherstellung schreibt das Wiederherstellen selbst (Kap. 11.1); den Benutzer setzt die Anwendung zu Beginn jeder Transaktion (`SET LOCAL`), ohne ihn lehnt der Trigger eine Änderung durch die Laufzeitrolle ab. Die Trigger sind zurückgestellt und lesen den Benutzer erst am Ende der Transaktion, damit die Einrichtung ihn zuerst anlegen kann. Die Laufzeitrolle liest und fügt ein; sie ändert und löscht nichts und schaltet keine Trigger ab (E-19). Welche Tabellen protokolliert werden, meldet jedes Modul an; bei Verknüpfungstabellen ist die Entität die Seite, zu der die Verknüpfung gehört (etwa die Akte bei `akte_freigabe`). Der Haushalt steht nur mit Änderungen darin, etwa der Betriebsart. Konten, Buchungen und Postings stehen nicht darin: Sie ändern sich nie, und wer eine Buchung wann erfasst hat, steht an ihr (`erfasst_von`, `erfasst_am`, Kap. 4.4) |

Platz für spätere Zugänge von Sprachmodellen (E-64): Ein solcher Zugang wird eine weitere, eingeschränkte Art von Zugang eines Benutzers mit eigenem Umschlag in `schluessel_umschlag` und eigenem Eintrag im Audit-Log. Die Tabellen aus M9a lassen dafür Platz, gebaut wird davon nichts vor M9c.

**Tabellen des Moduls Verbindlichkeiten**

| Tabelle | Wesentliche Felder |
|---|---|
| `glaeubiger` | Name, Anschrift, IBAN; ab M9a angelegt von (Benutzer); ab M9b Art (`originaerglaeubiger`, `inkasso`, `erwerber`, `rechtsanwalt`, `sonstige`), Ansprechpartner, Telefon, E-Mail und Notiz (verschlüsselt, E-62). Die Art ist optional (`NULL`: nicht angegeben, so auch bei bestehenden Gläubigern); Ansprechpartner, Telefon und E-Mail sind je eine Zeile bis 300 Zeichen ohne Steuerzeichen, lesbar; die Notiz hat bis 20.000 Zeichen, ihre Schlüsselversion steht daneben (Migration 0026). Die freien Felder Vertreter und Kontaktdaten aus der Zeit bis M9b lässt die Migration im Klartext stehen, weil sie den DEK nicht kennt. Beim nächsten Zugang mit dem DEK, also bei der Anmeldung, der Einrichtung, „Passwort vergessen“ und der Annahme einer Einladung, und außerdem beim Lesen oder Ändern dieses Gläubigers, schreibt die Anwendung sie in die Notiz und leert sie in derselben Transaktion (Entscheidung vom 15.12.2026). Steht schon eine Notiz da, kommt der alte Text nach einer Leerzeile darunter. Lässt sich die Notiz nicht öffnen oder würde sie zu lang, bleiben die Felder im Klartext; nichts geht verloren. Bis dahin tragen Sicherungen die Felder im Klartext mit. Eine spätere Migration entfernt die beiden Spalten. Ein Gläubiger ist sichtbar für den Benutzer, der ihn angelegt hat; für andere außerhalb von `haushalt_getrennt`, solange dieser Benutzer aktiv ist; sonst nur, wenn eine sichtbare Akte ihn nutzt (Kap. 11.1, Rechte; E-54, Entscheidung vom 14.12.2026) |
| `akte` | Eigentümer (Benutzer, ab M9a; E-54), Richtung (`verbindlichkeit`, `forderung`; bis zur Entscheidung über P-11), Gläubiger, Verbraucherdarlehen ja/nein, Anrechnungsregel, Tageszählung, Zinsbeginn, Zahltag, Teilung, Status (wird nie geschrieben, E-38); ab M9b öffentlich-rechtlich ja/nein (E-59; Migration 0029, Vorgabe nein; der Rückweg bricht ab, solange eine Akte das Kennzeichen trägt), Tag der Eröffnung (`eroeffnet_am`; Vorgabe: Tag der Anlage, E-63), Rechtsgrund, Notiz und Einschätzung (verschlüsselt, mit einer Schlüsselversion für alle drei; E-57, E-62). Das Aktenzeichen des Gläubigers wandert mit M9b nach `akte_aktenzeichen`; eine Titelart gibt es nicht, es zählen die Titel der Akte |
| `akte_aktenzeichen` | Akte, Stelle (`glaeubiger`, `vertreter` mit Verweis auf den Vertreter, `gericht`, `gerichtsvollzieher`, `behoerde`, `sonstige`), Aktenzeichen (eine Zeile bis 300 Zeichen ohne Steuerzeichen); beliebig viele je Akte (M9b, E-59). Eine Laufnummer hält die Reihenfolge der Erfassung. Den Vertreter nennt genau ein Aktenzeichen der Stelle `vertreter`; Akte und Vertreter gehören zum selben Haushalt. Ein Aktenzeichen wird erfasst oder gelöscht, nie geändert; mit der Akte verschwinden ihre Aktenzeichen. Migration 0027 überträgt `akte.aktenzeichen_glaeubiger`: Steuerzeichen werden zu einem Leerzeichen, der Rand fällt weg, ein leeres ergibt keine Zeile; ist eines länger als 300 Zeichen, bricht sie ab, statt zu kürzen |
| `vertreter` | Haushalt, Art (`inkasso`, `rechtsanwalt`, `sonstige`), Name, Anschrift, Ansprechpartner, Telefon, E-Mail, Notiz (verschlüsselt), angelegt von (M9b, E-59). Name und Kontaktangaben je eine Zeile bis 300 Zeichen ohne Steuerzeichen, lesbar; die Notiz hat bis 20.000 Zeichen, ihre Schlüsselversion steht daneben (Migration 0027). Sichtbar wie ein Gläubiger: für den Benutzer, der ihn angelegt hat; für andere außerhalb von `haushalt_getrennt`, solange dieser Benutzer aktiv ist; sonst nur, wenn eine sichtbare Akte ihn nennt, mit einem Aktenzeichen oder einem Ereignis `vertreterwechsel`. Ein Vertreter wird nicht gelöscht, auch nicht mit einer Akte |
| `wiedervorlage` | Haushalt, Akte oder Gläubiger (genau eines), Eigentümer, Betreff (eine Zeile bis 300 Zeichen), Kategorie, fällig am, erledigt am, Notiz (verschlüsselt), angelegt am (M9b, E-57). Die Laufzeitrolle legt an, ändert und löscht; das Audit-Log hält es fest. Umsetzung (Migration 0032): Akte, Gläubiger und Eigentümer gehören zum selben Haushalt (zusammengesetzte Fremdschlüssel); der Eigentümer ist, wer den Eintrag angelegt hat, auch an einer Akte. Mit der Akte verschwinden ihre Wiedervorlagen, ein Gläubiger mit Wiedervorlagen lässt sich nicht löschen. Ändern darf die Laufzeitrolle nur Betreff, Kategorie, fällig am, erledigt am, Notiz und Schlüsselversion. Der Rückweg von 0032 bricht ab, solange eine Wiedervorlage besteht |
| `herkunft` | Haushalt, Art (`glaeubiger`, `vertreter`, `akte`), Herkunftsschlüssel (`^[A-Za-z0-9_-]{1,64}$`), Ziel; je Haushalt, Art und Schlüssel eindeutig (M9b, E-63). Nur anhängend |
| `akte_freigabe` | Akte, Benutzer, Stufe (`lesen`, `bearbeiten`); je Akte und Benutzer höchstens eine Freigabe, nicht an den Eigentümer (M9a, E-54). Die Laufzeitrolle legt Freigaben an, ändert die Stufe und löscht sie |
| `akte_konto` | Akte, Konto. Die Buchungen einer Akte ergeben sich aus den Postings auf ihren Konten. Die Zuordnung eines Kontos mit Postings oder Sperre lässt sich nicht löschen (Trigger, E-45); so bleibt eine Akte mit Buchungen bestehen |
| `akte_dokument` | Akte, Dokument, Entwurf (ja/nein; ja bei einem abgelegten Schreiben, Kap. 9); ab M9b Bezeichnung (verschlüsselt), Datum des Schreibens, versendet am, gegenstandslos (E-60). Jedes Dokument gehört zu genau einer Akte oder genau einem Gläubiger (E-43, E-57). Wird das Dokument gelöscht, verschwindet die Zeile mit; die Laufzeitrolle legt Zeilen an und ändert nur die vier Angaben aus M9b. Umsetzung (Migration 0033): Die Angaben kommen als eigene Spalten dazu, mit der Schlüsselversion der Bezeichnung; bestehende Zeilen bekommen leere Angaben und „gegenstandslos“ nein. Leer ist `NULL`, auch eine Bezeichnung nur aus Leerraum. Die beiden Daten prüft das Programm nicht gegeneinander. Ändern darf die Laufzeitrolle nur die vier Angaben und die Schlüsselversion; das Audit-Log hält jede Änderung unter der Akte fest. Geändert werden sie mit der Stufe „bearbeiten“, auch an einer als irrtümlich angelegt geschlossenen Akte, deren Sperre (E-46) Dokumente nicht erfasst. Beim Hochladen gibt es noch keine Angaben; sie kommen danach dazu. Der Rückweg von 0033 bricht ab, solange eine Zeile Angaben trägt |
| `glaeubiger_dokument` | Gläubiger, Dokument, dieselben Angaben wie `akte_dokument` ab M9b; für Belege von Schriftverkehr am Gläubiger (M9b, E-57). Ein Dokument steht in `akte_dokument` oder in `glaeubiger_dokument`, nie in beiden. Umsetzung (Migration 0031): zusätzlich der Eigentümer, wer das Dokument abgelegt hat; sichtbar wie ein Eintrag am Gläubiger (Kap. 11.1). Gläubiger, Dokument und Eigentümer gehören zum selben Haushalt; das und „nie in beiden“ prüft ein Trigger. Die Angaben aus E-60 kommen mit dem Stand von Schriftstücken (Migration 0033, wie an `akte_dokument`); ändern darf sie, wer das Dokument sieht, das Audit-Log hält es unter dem Gläubiger fest. Wird das Dokument gelöscht, verschwindet die Zeile mit; die Laufzeitrolle legt Zeilen an, das Audit-Log hält es fest |
| `ereignis_beleg` | Ereignis, Akte, Dokument: die Belege eines Ereignisses, beliebig viele je Ereignis, dasselbe Dokument je Ereignis höchstens einmal (Primärschlüssel Ereignis und Dokument, Migration 0009); Ereignis und Dokument gehören zur selben Akte (zusammengesetzte Fremdschlüssel). Ab M9b gehören sie zur selben Akte oder zum selben Gläubiger; das prüft ein Trigger statt der zusammengesetzten Fremdschlüssel (E-57; Migration 0031, am Gläubiger ohne Akte). Mit dem Ereignis oder dem Dokument verschwindet auch die Zuordnung. Die Laufzeitrolle legt Zuordnungen an und löscht sie (E-43) |
| `absender` | Benutzer (höchstens ein Absender je Benutzer), Inhalt (Postanschrift, verschlüsselt mit dem DEK: Nonce, Geheimtext, Tag), Schlüsselversion, geändert am. Die Laufzeitrolle liest, legt an, ändert Inhalt, Schlüsselversion und Zeitpunkt und löscht; den Benutzer einer Zeile ändert sie nicht (Kap. 9, E-47) |
| `akte_teilungstag` | Akte, Tag; je Akte und Tag höchstens eine Zeile. Ein Teilungstag ist der erste Tag eines neuen Abschnitts (E-32, Kap. 5.2 Schritt 2). Er ist eine Rechenvorgabe der Akte, kein Ereignis; ändert er sich, ändert sich die Berechnung wie bei einem umgestellten Aktenparameter (Kap. 5.2 Schritt 7) |
| `titel` | Akte (mehrere Titel je Akte), Art (`vollstreckungsbescheid`, `urteil`, `versaeumnisurteil`, `kostenfestsetzungsbeschluss`, `vergleich_gerichtlich`, `vollstreckbare_urkunde`, `verwaltungsakt`, `sonstiger`, `unbekannt`), Stelle (Gericht oder Behörde, eine Zeile), Land (ISO 3166-2:DE, optional), Aktenzeichen, erlassen am (optional), Nachweis (`liegt_vor`, `behauptet`) (M9b, E-59). Zustellung und Rechtskraft sind Ereignisse, die optional auf den Titel verweisen. Umsetzung (Migration 0028): Stelle und Aktenzeichen sind Pflicht, je eine Zeile bis 300 Zeichen ohne Steuerzeichen; das Land ist ein Kürzel nach ISO 3166-2:DE ohne `DE-` wie beim Land des Gerichts, die Anwendung prüft es gegen die Länder der Stammdaten. Eine Laufnummer hält die Reihenfolge der Erfassung. Ein Titel ist eine Angabe des Nutzers: Alle Angaben lassen sich ändern, etwa wenn ein behaupteter Titel vorliegt. Gelöscht wird er nur, solange kein Ereignis auf ihn verweist. Mit der Akte verschwinden ihre Titel |
| `bestandteil` | Akte, Art, Konto, Ursprungsbetrag, entstanden am, fällig am, Kenntnis des Gläubigers am (leer: mit der Fälligkeit gegeben, Kap. 5.5), Laufnummer (Reihenfolge der Eingabe, E-35; vergibt die Datenbank, Migration 0004) |
| `zinsregel` | Bestandteil, Typ, Aufschlag in Prozentpunkten, fester Satz, ab, bis, Quelle (Titel/Vertrag) |
| `ereignis` | Akte, Typ, Datum, Details (JSON); ab M9b statt der Akte auch ein Gläubiger (genau eines von beiden, ohne Akte nur `schriftverkehr`, E-57), optional die Uhrzeit und der Titel, auf den sich eine Zustellung oder Rechtskraft bezieht (E-59); der Titel (`titel_id`, Migration 0028) gehört zur selben Akte und steht nur bei `zustellung_vollstreckungsbescheid`, `zustellung_urteil`, `zustellung_kostenfestsetzungsbeschluss`, `rechtskraft` und `errichtung_titel`; bei `schriftverkehr` Richtung und Art in den Details, der Text verschlüsselt in eigener Spalte (E-62); Migration 0030 legt `uhrzeit` (Stunden und Minuten, ohne Zeitzone, bei jedem Ereignis zulässig), `text` und `schluesselversion` an. Text und Schlüsselversion stehen genau bei `schriftverkehr`; ein Schriftverkehr hat ein Datum, eine Richtung und keine Buchung. Der Rückweg von 0030 bricht ab, solange ein Schriftverkehr oder eine Uhrzeit besteht; Migration 0031 macht die Akte optional und legt `glaeubiger_id` und `eigentuemer_id` an: Genau eines von Akte und Gläubiger ist gesetzt, der Eigentümer (wer den Eintrag angelegt hat, Kap. 11.1) genau bei einem Gläubiger und aus dessen Haushalt; Akte, Gläubiger und Eigentümer eines Ereignisses ändern sich nie (Trigger). Der Rückweg von 0031 bricht ab, solange ein Ereignis ohne Akte oder ein Dokument am Gläubiger besteht; der Beleg steht in `ereignis_beleg`; bei `zahlung` die zugehörige Buchung (Datum und Neubuchung: Prüfpunkt P-18) und die Angabe, ob sie per Rücklastschrift zurückgegeben wurde (P-17); bei `ratenplan_vereinbart` optional der Betrag der vereinbarten Rate (`rate`, als Text, höchstens vier Nachkommastellen wie `NUMERIC(19,4)`; Entscheidung vom 29.11.2026); bei `vertreterwechsel` der Vertreter ab diesem Tag oder `null` für „kein Vertreter“ (`vertreter`, Pflicht ist nur das Datum; E-59); bei `eintragungsanordnung` optional der Tag der Bekanntgabe (`bekanntgabe_am`, Kap. 5.4), das DR-Aktenzeichen des Gerichtsvollziehers (`dr_aktenzeichen`) und der Gerichtsvollzieher (`gerichtsvollzieher`), je eine Zeile Text bis 300 Zeichen; sie belegen V-04 vor (Kap. 9) und erscheinen nicht in Logs (Entscheidung vom 08.12.2026); bei `forderung_bestritten` der Umfang (`umfang`: `ganz`, `teilweise`) und nur bei `teilweise` optional der bestrittene Betrag (`bestritten_betrag`, als Text, positiv, höchstens vier Nachkommastellen); beides ist Angabe, keine Rechengröße (E-57). Ein neues `forderung_bestritten` nennt seinen Umfang; eines ohne Umfang aus der Zeit davor bleibt gültig. `akte_ruht` und `akte_wieder_aufgenommen` haben keine Details. Dafür braucht es keine Migration, die Datenbank prüft Typ und Details nur im Format |
| `festschreibung` | Akte, Stichtag, erfasst am; nur anhängend. Die Stichtage einer Akte steigen streng. Der Zeitraum einer Festschreibung reicht vom Tag nach dem vorigen Stichtag bis einschließlich ihres Stichtags; bei der ersten Festschreibung umfasst er alles bis einschließlich ihres Stichtags. Der offene Zeitraum einer Akte beginnt am Tag nach ihrem letzten Stichtag; ohne Festschreibung ist alles offen. Sie wird auch gespeichert, wenn nichts zu buchen ist (Kap. 5.2 Schritt 7) |
| `festschreibung_buchung` | Festschreibung, Buchung, korrigierter Zeitraum (Verweis auf die Festschreibung, deren Zeitraum die Buchung korrigiert; leer bei den Buchungen des eigenen Zeitraums); nur anhängend |

**Tabellen des Moduls Liquidität** (M9b, E-61)

| Tabelle | Wesentliche Felder |
|---|---|
| `liquiditaetsstand` | Haushalt, Eigentümer, Stichtag (je Eigentümer und Stichtag höchstens ein Stand), pfändbares Einkommen je Monat, verfügbare Einmalsumme (beide optional, `NUMERIC(19,4)`), Quote eines Insolvenzplans in Prozent (optional, Wert des Nutzers), Notiz (verschlüsselt, E-62), angelegt am |

In Meilenstein M1 entstehen davon nur `haushalt`, `konto`, `buchung` und `posting`.

In Meilenstein M5 kommen `glaeubiger`, `akte`, `akte_konto`, `akte_teilungstag`, `bestandteil`, `zinsregel` und `ereignis` dazu sowie das Bundesland in `haushalt`. Eine Zahlung ist keine eigene Tabelle: Sie ist eine Buchung `verbindlichkeiten.zahlung` (Kap. 4.3) und ein Ereignis `zahlung`, das auf sie verweist; ein solches Ereignis ändert und löscht die Datenbank nicht, eine falsch erfasste Zahlung wird storniert. `akte` hat noch keine Felder für Eigentümer und Freigaben (sie folgen mit `benutzer`) und keine Titelart; der Status hat keine Spalte, er wird berechnet (E-38).

In Meilenstein M6 kommen `csv_profil`, `import_lauf`, `import_zeile` und `import_zeile_buchung` dazu (Migration 0005).

In Meilenstein M8 kommen `benutzer` und `sitzung` dazu sowie die Spalte `buchung.erfasst_von` (Migration 0006). Der umschlossene Dokumentschlüssel folgt mit dem Schlüsselmodell (Kap. 11.1); Eigentümer und Freigaben einer Akte folgen mit dem Schritt zu mehreren Benutzern (E-41). Mit dem Schlüsselmodell kommen `schluessel_umschlag` und die Spalte `sitzung.dek` dazu (Migration 0007); die Migration beendet alle bestehenden Sitzungen, weil ihnen der DEK fehlt (E-42). Mit den Dokumenten kommen `dokument`, `akte_dokument` und `ereignis_beleg` dazu (Migration 0008, E-43); `ereignis` bekommt dafür eine Eindeutigkeit über Akte und ID. Mit Migration 0009 darf ein Ereignis mehrere Belege haben (E-43). Mit Migration 0011 bekommt `akte_dokument` die Spalte `entwurf` für abgelegte Schreiben (Kap. 9). Mit Migration 0012 darf die Laufzeitrolle eine Akte ohne Buchungen löschen, mit ihren Zuordnungen und leeren Konten (E-45). Migration 0013 sperrt eine als irrtümlich angelegt geschlossene Akte mit Triggern auf `ereignis`, `bestandteil` und `zinsregel` (E-46). Migration 0014 legt `sicherungsauftrag` an, die Aufträge an den Dienst `sicherung` (E-44). Migration 0015 legt `absender` an, den gemerkten Absender der Schreiben (E-47). In M9 legt Migration 0016 `sicherungsstand` an, den Stand der Sicherung je Haushalt (Kap. 11.1). Migration 0017 ersetzt Fehlversuche und Sperre an `benutzer` durch die Sperre je Gerät: `geraetesperre` und `fehlversuch` kommen dazu, `benutzer` behält nur die Sperre im Heimnetz (Kap. 11.1).

In Meilenstein M9a kommen `benutzerschluessel`, `dek_umschlag`, `schluesselwechsel`, `einladung` und `akte_freigabe` dazu, an `benutzer` die Spalten für Verwalter und Deaktivierung, an `akte` der Eigentümer, an `glaeubiger` und `import_lauf` der anlegende Benutzer sowie `audit_log` mit seinen Triggern (E-51 bis E-55). Eigentümer bestehender Akten, Gläubiger und Importe wird der einzige Benutzer; er wird Verwalter. Die Betriebsart bleibt `einzel`. Schlüsselpaar und neuer Wiederherstellungsschlüssel des bestehenden Benutzers entstehen bei seiner nächsten Anmeldung, weil die Migration kein Passwort kennt (E-56). Dafür bekommt `schluessel_umschlag` die Spalte `inhalt`; Migration 0020 setzt sie für bestehende Umschläge auf `dek`. Migration 0022 legt `schluesselwechsel` an, gibt `sitzung` die Schlüsselversion ihres DEK und der Laufzeitrolle die Rechte zum Entfernen eines Benutzers und zum Schlüsselwechsel (E-52). Migration 0023 erlaubt im Audit-Log den Eintrag einer Wiederherstellung (Zugang `wiederherstellung`, Aktion `wiederherstellen`, Kap. 11.1); die Rückkehr zu 0022 bricht ab, solange es einen solchen Eintrag gibt. Migration 0024 gibt `benutzer` die Spalte `behalten_am` und der Laufzeitrolle das Recht, nur diese Spalte zusätzlich zu ändern (E-56, Entscheidung vom 15.12.2026); die Rückkehr zu 0023 bricht ab, solange ein Verwalter jemanden behalten hat.

In Meilenstein M9b kommen `titel`, `vertreter`, `akte_aktenzeichen`, `wiedervorlage`, `herkunft`, `glaeubiger_dokument` und das Modul Liquidität mit `liquiditaetsstand` dazu, an `akte`, `glaeubiger`, `akte_dokument` und `ereignis` die Felder aus E-57 bis E-62 (E-57 bis E-63). `akte.aktenzeichen_glaeubiger` wird zur ersten Zeile in `akte_aktenzeichen` mit Stelle `glaeubiger` (Migration 0027); Migration 0028 legt `titel` und `ereignis.titel_id` an, ohne bestehende Ereignisse einem Titel zuzuordnen; eine neue Akte nimmt weiter ein Aktenzeichen des Gläubigers an, das ihre erste Zeile wird; die freien Felder Vertreter und Kontaktdaten am Gläubiger kommen beim nächsten Zugang mit dem DEK in seine Notiz, nicht in der Migration (Migration 0026, siehe `glaeubiger` oben). Migration 0031 legt `glaeubiger_dokument` und an `ereignis` Gläubiger und Eigentümer an (siehe oben). Migration 0032 legt `wiedervorlage` an (siehe oben). Migration 0033 legt an `akte_dokument` und `glaeubiger_dokument` die Angaben aus E-60 an (siehe oben). `aufgabe` entfällt.

Ereignistypen in Release 1: `zustellung_mahnbescheid`, `zustellung_vollstreckungsbescheid`, `zustellung_urteil`, `rechtskraft`, `errichtung_titel`, `eintragungsanordnung`, `zahlung`, `vollstreckungsantrag`, `vollstreckungshandlung`, `anerkenntnis`, `glaeubigerwechsel`, `anrechnung_abgelehnt`, `ausgleich`, `quittung_erhalten`, `titel_erhalten`, `loeschung_schuldnerverzeichnis`, `erledigt_gemeldet_auskunftei`, `verjaehrung_eingewandt`, `einspruch`, `mahnverfahren_ohne_titel_beendet`, `letzte_verfahrenshandlung`, `verzug_eingetreten`. Die letzten vier dienen der Verjährung (Kap. 5.5): `einspruch` gegen den Vollstreckungsbescheid verhindert die berechnete Rechtskraft; `mahnverfahren_ohne_titel_beendet` und `letzte_verfahrenshandlung` beenden die Hemmung durch das Mahnverfahren; `verzug_eingetreten` beginnt die Hemmung bei Verbraucherdarlehen. Für das Statusmodell (Kap. 6) kommen dazu: `zustellung_kostenfestsetzungsbeschluss`, `akte_geschlossen`, `ratenplan_vereinbart`, `ratenplan_beendet`, `vollstreckungsmassnahme_begonnen`, `vollstreckungsmassnahme_aufgehoben`, `forderung_bestritten`, `bestreiten_beendet`. Für den Kostenfestsetzungsbeschluss (Kap. 5.4, 5.5) kommen `sofortige_beschwerde` und `erinnerung` dazu (Entscheidung vom 21.11.2026). `akte_irrtuemlich` schließt eine Akte als irrtümlich angelegt (Kap. 6, E-46); es entsteht nur über die eigene Aktion, nicht über „Ereignis erfassen“. Mit M9b kommen dazu: `schriftverkehr`, `akte_ruht`, `akte_wieder_aufgenommen` (E-57), `vergleich_angeboten`, `vergleich_vereinbart`, `vergleich_gescheitert`, `erlass` (E-58) und `vertreterwechsel` (E-59); `forderung_bestritten` bekommt Umfang und Betrag (E-57).

### 4.6 Erweiterbarkeit

- Neue Module (Forderungen, Konten, Depot, Sachwerte) bringen eigene Rollen, Buchungsarten, Ereignistypen, Stammdaten, Vorlagen und Dashboard-Widgets mit und melden sie beim Kern an. Eine eigene Buchungslogik bringen sie nicht mit.
- Gläubigersicht: Ob sie ein eigenes Modul mit eigenen Tabellen wird oder Teil des Moduls Verbindlichkeiten, ist offen (Prüfpunkt P-11).
- Mandantenfähigkeit ist nicht vorgesehen; jede Instanz ist ein Haushalt. Spätere Mandanten wären eine Spalte über `haushalt`, kein Umbau.

---

## 5 Rechenregeln

### 5.1 Grundsätze

- Intern wird mit `Decimal` ohne Zwischenrundung gerechnet. Gerundet wird immer je Abschnitt (Kap. 5.2 Schritt 2) kaufmännisch auf Cent, über die zentrale Funktion in `kern/geld` (E-33).
- Tageszählung laut Aktenparameter `tageszaehlung`: `act_365` (Default; taggenau, Tagesbasis immer 365, auch im Schaltjahr), `act_act` (taggenau, Tagesbasis 366 für Tage in einem Schaltjahr, sonst 365; E-31), `act_360` oder `30_360` (Definition unten, E-34) (E-22). Bei den taggenauen Arten zählt jeder Kalendertag eines Abschnitts, der erste wie der letzte.
- Zinsbeginn laut Aktenparameter `zinsbeginn`: `genannter_tag` (Default; der als Zinsbeginn genannte Tag „seit dem …“ ist der erste Zinstag) oder `folgetag` (erster Zinstag ist der Tag danach) (E-24). Er gilt für den ersten Zinstag jedes Zinslaufs, auch nach einer Pause ohne Verzinsung (Kap. 5.2 Schritt 1).
- Zahltag laut Aktenparameter `zahltag`: `alter_betrag` (Default; am Tag einer Zahlung wird noch der Betrag vor der Zahlung verzinst, der verminderte ab dem Folgetag) oder `verminderter_betrag` (der verminderte Betrag gilt ab dem Zahltag) (E-30, Kap. 5.2 Schritte 2 und 3).
- Teilung laut Aktenparameter `teilung`: `kalender` (Default; bei basiszinsabhängigen Regeln an jedem 01.01. und 01.07.) oder `satzwechsel` (dort nur, wenn sich der anzuwendende Satz ändert), dazu die Teilungstage der Akte (E-32, Kap. 5.2 Schritt 2).
- Zinsen und Anrechnung werden bei jeder Abfrage neu berechnet (E-21). Eingaben sind Titel, Bestandteile und ihre Zinsregeln, die Buchungen der Akte mit ihrer Wertstellung (ohne stornierte Buchungen samt ihren Stornos und ohne die Buchungen, die eine Festschreibung erzeugt), dazu Ereignisse, Aktenparameter, die Teilungstage der Akte (Kap. 4.5) und Stammdaten.
- Die Berechnung ist deterministisch: gleiche Eingaben ergeben dasselbe Ergebnis. Eine Festschreibung ändert kein Rechenergebnis.

**Tageszählung `30_360`** (E-34): Jeder Monat hat 30 Tage, der Teiler ist 360, und der erste Tag eines Abschnitts zählt mit. Die Tage eines Abschnitts vom ersten bis zum letzten Tag sind

**Tage = 360·(J2−J1) + 30·(M2−M1) + (T2−T1)**

mit D1 = Vortag des ersten Tags und D2 = letzter Tag des Abschnitts; J, M und T sind Jahr, Monat und Tag von D1 bzw. D2. Für jeden Abschnitt, dessen Vortag kein verzinster Tag desselben Bestandteils ist, ist D1 der erste Tag selbst. Das ist der erste Abschnitt jedes Zinslaufs, also der Abschnitt mit dem ersten Zinstag und jeder Abschnitt nach einer Pause ohne Verzinsung, auch wenn auf eine Zinsregel `keine` oder auf das Ende einer Zinsregel später eine verzinsliche folgt (Kap. 5.2 Schritt 1; bei `zinsbeginn = folgetag` beginnt er jeweils am Tag nach dem genannten Tag, E-24):

**Tage = 360·(J2−J1) + 30·(M2−M1) + (T2−T1) + 1**

In beiden Formeln zählt ein Tag 31 bei D1 und D2 als 30. Ein Wechsel von einer verzinslichen Zinsregel ohne Lücke auf eine andere verzinsliche ist ein weiterer Abschnitt nach der allgemeinen Formel. Eine eigene Februarregel gibt es nicht: Endet ein Abschnitt am Februarende, zählt der Februar mit seinen tatsächlichen Tagen. Der 30. und der 31. eines Monats zählen zusammen als ein Tag.

In weiteren Abschnitten, deren Vortag also ein verzinster Tag desselben Bestandteils ist, wird ab dem Vortag D1 gezählt, ausschließlich. Beginnt ein weiterer Abschnitt am 31., bringt dieser Tag keinen eigenen Tag mit, weil der vorige Abschnitt den 30. schon gezählt hat. Beginnt er am 01.03., holt er die Februartage bis zum 30. nach, die im vorigen Abschnitt gefehlt haben. Vor dem ersten Zinstag und während einer Pause ohne Verzinsung fehlt nichts; deshalb gilt dort die zweite Formel, und es zählen keine unverzinsten Tage mit. Teilen ändert die Summe nicht: Innerhalb verzinster Tage ohne Pause ergeben der Abschnitt nach der zweiten Formel und alle folgenden nach der allgemeinen zusammen dieselben Tage wie ungeteilt. Ein Kalenderjahr hat 360 Tage; andere Zeiträume von zwölf Monaten können um bis zu zwei Tage davon abweichen, etwa wenn sie am Februarende enden oder an einem 31. beginnen. Diese Festlegung ist keine Rechtsregel und hat keine Primärquelle.

| Abschnitt | Vortag unverzinst (erster Zinstag oder nach einer Pause) | Vortag verzinst (weiterer Abschnitt) | Hinweis |
|---|---|---|---|
| 01.01.–30.01. | 30 | 30 | |
| 01.01.–31.01. | 30 | 30 | Der 31. zählt mit dem 30. als ein Tag |
| 30.01.–31.01. | 1 | 1 | |
| 31.01.–31.01. | 1 | 0 | Zinsbeginn am 31.: ein Tag. Als weiterer Abschnitt hat der vorige den 30. schon gezählt |
| 31.01.–28.02.2027 | 29 | 28 | Mit unverzinstem Vortag ein Tag für den 31.01. und 28 für den Februar; als weiterer nur der Februar |
| 01.02.–28.02.2027 | 28 | 28 | Endet am Februarende: tatsächliche Tage |
| 01.02.–29.02.2028 | 29 | 29 | Ebenso im Schaltjahr |
| 01.03.–01.03.2027 | 1 | 3 | Zinsbeginn am 01.03.: ein Tag. Als weiterer Abschnitt holt er die zwei Februartage bis zum 30. nach |
| 01.03.–31.03.2027 | 30 | 32 | Mit unverzinstem Vortag nur der März; als weiterer dazu die zwei Februartage bis zum 30. |
| 01.03.–31.03.2027 nach einer Pause bis 28.02.2027 | 30 | – | Verzinst ab 01.03. nach einer Pause ohne Verzinsung, etwa nach einer Zinsregel `keine`: Der Vortag ist unverzinst, also zweite Formel |
| 01.02.–31.03.2027 | 60 | 60 | Ungeteilt: Februar mit 30 Tagen; geteilt am 01.03.: 28 + 32 |
| 28.02.–31.03.2027 | 33 | 33 | |
| 31.03.–30.04.2027 | 31 | 30 | |
| 01.01.–31.12.2027 | 360 | 360 | Kalenderjahr |
| 01.03.2027–29.02.2028 | 359 | 361 | Mit unverzinstem Vortag elf Monate zu 30 Tagen und ein Februar mit 29 |
| 31.01.2027–30.01.2028 | 361 | 360 | Mit unverzinstem Vortag zählen der 31.01.2027 und der 30.01.2028 je als 30. ihres Monats |

### 5.2 Zinsen

| Typ | Satz | Norm |
|---|---|---|
| `gesetzlich_288_1` | Basiszinssatz + 5 Prozentpunkte | § 288 Abs. 1 S. 2 BGB |
| `gesetzlich_288_2` | Basiszinssatz + 9 Prozentpunkte (kein Verbraucher beteiligt; Gläubigersicht) | § 288 Abs. 2 BGB |
| `kostenfestsetzung` | Basiszinssatz + 5 Prozentpunkte ab Eingang des Festsetzungsantrags | § 104 Abs. 1 S. 2 ZPO |
| `basiszins_plus` | Basiszinssatz + x Prozentpunkte | laut Titel oder Vertrag |
| `fest` | fester Jahreszins | laut Titel oder Vertrag |
| `keine` | – | – |

Ablauf:

1. Ein Zinslauf umfasst die zusammenhängend verzinsten Tage eines verzinslichen Bestandteils. Der erste beginnt mit dem Zinsbeginn der ersten verzinslichen Zinsregel. Nach jeder Pause ohne Verzinsung beginnt ein neuer mit dem Zinsbeginn der nächsten verzinslichen Zinsregel, also auch, wenn auf eine Zinsregel `keine` oder auf das Ende einer Zinsregel (`bis`) später eine verzinsliche folgt. Genannter Tag des Zinsbeginns ist jeweils das `ab`-Datum dieser Zinsregel. Ob er selbst verzinst wird, bestimmt für jeden Zinslauf der Aktenparameter `zinsbeginn` (Kap. 5.1, E-24): Bei `genannter_tag` ist er der erste Tag des Zinslaufs, bei `folgetag` ist es der Tag danach. Ein Zinslauf endet mit dem Ende der Verzinsung, spätestens am Stichtag. Folgt eine verzinsliche Zinsregel ohne Lücke, also ohne unverzinsten Tag dazwischen, auf eine andere verzinsliche, schließt sie lückenlos an; der Zinslauf geht weiter, und `zinsbeginn` wirkt dort nicht.
2. Jeder Zinslauf wird in Abschnitte geteilt. Ein neuer Abschnitt beginnt:
   - bei basiszinsabhängigen Regeln an jedem 01.01. und 01.07. (§ 247 Abs. 1 BGB); bei `teilung = satzwechsel` nur, wenn sich der anzuwendende Satz dort ändert (E-32);
   - bei `tageszaehlung = act_act` zusätzlich an jedem 01.01., unabhängig von `teilung` und auch bei festen Sätzen (E-31);
   - an jedem Teilungstag der Akte (E-32);
   - an jeder nicht stornierten Zahlung: bei `zahltag = alter_betrag` am Tag nach ihrer Wertstellung, bei `verminderter_betrag` am Tag ihrer Wertstellung (E-30);
   - an jedem Erlass wie an einer Zahlung mit dem Tag des Erlasses als Wertstellung (E-58);
   - bei jedem Wechsel der Zinsregel.

   Der Stichtag einer Festschreibung und eine stornierte Zahlung teilen keinen Abschnitt. Ein Teilungstag außerhalb eines Zinslaufs wirkt nicht. Die Zinsen jedes Abschnitts werden kaufmännisch auf Cent gerundet (E-33).
3. Zinsbasis ist der offene Betrag des Bestandteils zu Beginn des Abschnitts, nach der berechneten Anrechnung (Kap. 5.3). Eine Zahlung vermindert die Basis ab dem Abschnitt, den sie beginnt (Schritt 2): bei `zahltag = alter_betrag` ab dem Folgetag, bei `verminderter_betrag` ab dem Zahltag (E-30). Sie wird auf die gerundeten Zinsen der Abschnitte vor dieser Grenze angerechnet, bei `alter_betrag` also einschließlich des Zahltags.
4. Zinsen eines Abschnitts = Basis × Jahressatz × Tage ÷ Tagesbasis (Tage und Tagesbasis nach Kap. 5.1).
5. Keine Zinsen auf Zinsen (§ 289 S. 1 BGB). Zinskonten sind nie verzinslich.
6. Der Satz ist Basiszinssatz plus Aufschlag, auch bei negativem Basiszinssatz. Beispiel: vom 01.07.2016 bis 31.12.2022 lag der Basiszinssatz bei −0,88 %, der Verzugszins nach § 288 Abs. 1 BGB also bei 4,12 %. Altlasten reichen oft in diesen Zeitraum. Ergibt Basiszinssatz plus Aufschlag einen negativen Wert, etwa bei `basiszins_plus` mit kleinem Aufschlag, ist der Jahressatz 0. Der Abschnitt steht trotzdem im Rechenweg: `basiszins` wie in den Stammdaten, `satz` 0, Zins 0,00 €.
7. Zinsen und Anrechnung werden bei jeder Abfrage zum Stichtag neu berechnet, nicht laufend gebucht (E-21). Gebucht wird nur bei einer Festschreibung (E-25):
   - **Anforderung:** Festgeschrieben wird nur auf ausdrückliche Anforderung, je Akte und zu einem Stichtag. Der Stichtag liegt nach dem der vorigen Festschreibung und höchstens auf dem Vortag der Festschreibung, gemessen am Tag ihrer Erfassung wie in Kap. 4.1 (Zeitzone der Installation); ein Abschluss zum 31.12. wird also frühestens am 01.01. angefordert.
   - **Zinsen und Anrechnung eines Zeitraums** sind die Berechnung zu seinem Stichtag abzüglich der Berechnung zum vorigen Stichtag. Für einen angebrochenen Abschnitt zählt der bis zum Stichtag berechnete und gerundete Betrag; die Rundungsdifferenz zum ganzen Abschnitt fällt in den nächsten Zeitraum und ist keine Korrektur.
   - **Halten:** Bevor sie rechnet, hält die Festschreibung die Konten der Akte (Kap. 4.4). Bis zum Commit bucht dann keine andere Transaktion auf ihnen; läuft gerade eine Buchung, scheitert die Festschreibung und wird wiederholt.
   - **Buchungen:** Die Festschreibung bucht mit Buchungsdatum und Wertstellung an ihrem Stichtag die Zinsen des Zeitraums (`verbindlichkeiten.zinslauf`), seine Anrechnung als Umbuchung vom Zahlungskonto auf die Bestandteile (`verbindlichkeiten.anrechnung`), ab M9b seinen Erlass (`verbindlichkeiten.erlass`, unten) und die Korrekturbuchungen für frühere Zeiträume. Die Regel für nachträgliche Buchungen (E-26) gilt für diese Buchungen nicht. Danach setzt das Modul in derselben Transaktion die Sperre der Konten der Akte auf den Stichtag (E-27). Legt das Modul später ein neues Konto für die Akte an, sperrt es dieses in derselben Transaktion bis zum letzten Stichtag der Akte. Die Festschreibung wird auch gespeichert, wenn nichts zu buchen ist; jede ihrer Buchungen steht in `festschreibung_buchung` (Kap. 4.5).
   - **Abschluss:** Ein festgeschriebener Zeitraum ist abgeschlossen. Die Buchungen, die eine Festschreibung erzeugt (Zinsen, Umbuchung der Anrechnung, Korrekturbuchung), werden nie storniert, auch nicht nach Bestätigung; ihr Storno wird auch nicht vorgeschlagen. Das Modul legt sie mit `stornierbar = false` an, sodass auch die Datenbank ihr Storno ablehnt (E-28). Zahlung, Kosten und Entstehung bleiben stornierbar.
   - **Nachträgliche Buchungen:** Eine Buchung, deren Wertstellung in einem festgeschriebenen Zeitraum liegt, wird im offenen Zeitraum gebucht, mit dem Tag der Erfassung als Buchungsdatum (E-26). Das gilt für ein Storno, für die Neubuchung einer Korrektur und für nachträglich erfasste Zahlungen oder Kosten. Für Zinsen, Anrechnung und Fristen zählt ihre Wertstellung; eine stornierte Buchung gilt ab ihrer ursprünglichen Wertstellung als nie geschehen.
   - **Korrekturbuchung:** Die Berechnung bleibt maßgeblich, gebuchte Beträge werden abgezogen. Als gebuchte Beträge zählen nur die Buchungen, die Festschreibungen erzeugt haben, je Konto und Zeitraum; eine Korrekturbuchung zählt zu dem Zeitraum, den sie korrigiert. Ändert sich die Berechnung für einen festgeschriebenen Zeitraum nachträglich, etwa durch ein Storno, eine nachträgliche Buchung, ein nachgetragenes Ereignis, eine geänderte Zinsregel, einen umgestellten Aktenparameter, geänderte Teilungstage oder korrigierte Stammdaten, fällt die Differenz in den offenen Zeitraum. Die nächste Festschreibung bucht sie als eigene Korrekturbuchung je betroffenem Zeitraum und Buchungsart (Kap. 4.3). Der Buchungstext nennt den Zeitraum; maschinenlesbar ist der Bezug über `festschreibung_buchung`, sodass sich auch eine zweite Korrektur desselben Zeitraums zuordnen lässt.
   - **Begründung:** Selbst gesetzter Grundsatz in Anlehnung an die Grundsätze ordnungsmäßiger Buchführung: Was festgeschrieben ist, bleibt stehen, Fehler werden im offenen Zeitraum berichtigt. Es ist keine Rechtsregel.

**Erlass (M9b, E-58):** Ein Ereignis `erlass` wirkt in der Berechnung wie eine Zahlung mit dem Tag des Erlasses als Wertstellung, nach den Zahlungen desselben Tags:

- **Teilung und Basis:** Er teilt den Abschnitt und vermindert die Zinsbasis wie eine Zahlung, nach dem Aktenparameter `zahltag` (Schritte 2 und 3, E-30).
- **Betrag:** Bei Umfang `betrag` der genannte Betrag; ist er größer als die Restschuld, wird nur die Restschuld erlassen, eine Überzahlung entsteht nicht. Bei Umfang `rest` die ganze Restschuld zu diesem Zeitpunkt, also nach den gerundeten Zinsen der Abschnitte vor der Grenze aus Schritt 3; danach ist jeder Bestandteil 0,00 €, und mangels Basis laufen keine Zinsen mehr.
- **Verteilung:** Ohne Angabe wie eine Zahlung nach der Anrechnungsregel der Akte (Kap. 5.3). Nennt der Nutzer Bestandteile, wird nur auf diese verteilt, in der Reihenfolge der Anrechnungsregel; was dort nicht offen ist, wird nicht erlassen (P-27).
- **Abgrenzung:** Ein Erlass ist keine Zahlung. Er kommt nicht auf das Zahlungskonto, zählt nicht für die Warnung „Rate deckt Zinszuwachs nicht“ und nicht als Abschlagszahlung (Kap. 5.5).
- **Buchung:** Die Festschreibung bucht den Erlass ihres Zeitraums als `verbindlichkeiten.erlass` (Kap. 4.3): Soll auf den Konten der Bestandteile laut Verteilung, bei Zinsen auf dem Zinskonto, Haben auf dem Ertragskonto „Erlass“ je Haushalt. Für Zeitraum, Korrekturbuchung und Abschluss gilt Schritt 7 wie für die Anrechnung.

### 5.3 Anrechnung von Zahlungen

| Regel | Reihenfolge | Norm |
|---|---|---|
| `bgb_367` (Default) | Kosten → Zinsen → Hauptforderung | § 367 Abs. 1 BGB |
| `bgb_497` | Kosten der Rechtsverfolgung → Hauptforderung → Zinsen | § 497 Abs. 3 BGB (Verbraucherdarlehen nach Verzug) |
| `individuell` | laut Vereinbarung mit dem Gläubiger | Vereinbarung als Beleg erforderlich |

- Die Anrechnung wird wie die Zinsen bei jeder Abfrage berechnet, aus den nicht stornierten Zahlungen auf dem Zahlungskonto mit ihrer Wertstellung. Gebucht wird sie erst mit einer Festschreibung, als Umbuchung vom Zahlungskonto auf die Bestandteile (E-21, Kap. 5.2 Schritt 7).
- Angerechnet wird nur auf Bestandteile, die spätestens am Tag der Wertstellung der Zahlung entstanden sind; ein Bestandteil ohne Tag der Entstehung gilt als von Anfang an vorhanden. Bestandteile, die erst nach dem Stichtag entstehen, zählen nicht zur Restschuld.
- Lässt sich ein Betrag nicht mehr anrechnen, weil die Restschuld null ist, wird er als Überzahlung angezeigt; die Festschreibung bucht ihn nicht auf Bestandteile um. Die Überzahlung ist ein Rechenergebnis, nicht der Saldo des Zahlungskontos (Kap. 4.1). Ob sie auf später entstehende Positionen angerechnet wird, klärt Prüfpunkt P-20.
- Innerhalb einer Gruppe gilt: älteste Position zuerst. Kosten nach dem Tag ihrer Entstehung, Bestandteile ohne diesen Tag zuerst in der Reihenfolge der Eingabe, also nach aufsteigender Laufnummer (Entscheidung vom 21.11.2026; die Kennung zählt nicht); Zinsen nach dem letzten Tag ihres Abschnitts, auch über Bestandteile hinweg (E-35).
- Als Kosten der Rechtsverfolgung im Sinne von § 497 Abs. 3 BGB gelten alle Kostenbestandteile, auch die vorgerichtlichen.
- **Mehrere Akten desselben Gläubigers:** Die Zahlung gilt für die Akte, die der Schuldner bei der Zahlung bestimmt, z. B. im Verwendungszweck (§ 366 Abs. 1 BGB). Fehlt eine Bestimmung, legt Release 1 die Zahlung zur manuellen Zuordnung vor. Die gesetzliche Reihenfolge des § 366 Abs. 2 BGB (fällig → geringere Sicherheit → lästiger → älter → verhältnismäßig) wird als Vorschlag angezeigt, nicht automatisch angewandt.
- **Abweichende Bestimmung des Schuldners:** Lehnt der Gläubiger sie ab (§ 367 Abs. 2 BGB), wird das Ereignis `anrechnung_abgelehnt` erfasst, und es gilt wieder die gesetzliche Reihenfolge.
- **Warnung:** Ist eine Rate kleiner als der Zinszuwachs seit der vorigen Rate, sinkt die Hauptforderung nie. Das Dashboard zeigt das bei jeder betroffenen Akte an.

**Abgleich mit der Forderungsaufstellung:** Der Nutzer erfasst die Positionen der Aufstellung: Stichtag, Hauptforderung, Zinsen je Zeitraum, Kosten je Position, verrechnete Zahlungen. Das System vergleicht positionsweise und nennt mögliche Ursachen für Abweichungen: Zinssatz, Tageszählung, Zinsbeginn, Zahltag, Teilung der Abschnitte, Anrechnungsreihenfolge, unbekannte Kosten, fehlende Zahlungen.

- **Form der Aufstellung:** wie die Erwartungswerte eines Golden Files (Kap. 12): Summen zum Stichtag (Hauptforderung, Zinsen, Kosten, Gesamtbetrag), Zinsen je Zeitraum in den Spalten von `<id>.rechenweg.csv`, verrechnete Zahlungen in den Spalten von `<id>.anrechnung.csv`, Kosten je Position mit dem erfassten Bestandteil, falls es ihn gibt. Was die Aufstellung nicht nennt, bleibt leer und wird nicht verglichen. Nennt sie Zeilen der Zinsen oder der Zahlungen, gelten diese als vollständig.
- **Vergleich:** Position für Position mit der Berechnung zum Stichtag der Aufstellung, Zeile n der Aufstellung mit Zeile n der Berechnung, jede Kostenposition mit dem Betrag ihres Bestandteils. Zahlen gelten als gleich, wenn ihr Wert gleich ist; der ungerundete Zins, wenn der exakte Wert mit den angegebenen Stellen beginnt.
- **Mögliche Ursachen** einer Abweichung:
  - Zinssatz: Basiszinssatz oder Satz der Zeile weichen ab.
  - Teilung der Abschnitte: Beginn, Ende oder Grund der Zeile weichen ab, oder die Zahl der Zeilen.
  - Tageszählung, Zinsbeginn, Zahltag, Teilung der Abschnitte, Anrechnungsreihenfolge: wenn die Berechnung mit genau einer anderen Wahl für `tageszaehlung`, `zinsbeginn`, `zahltag`, `teilung` oder die Reihenfolge der Gruppen an dieser Position den Wert der Aufstellung ergibt.
  - Unbekannte Kosten: eine Kostenposition ohne erfassten Bestandteil, dann auch für die Summen Kosten und Gesamtbetrag.
  - Fehlende Zahlungen: Die Aufstellung verrechnet andere Zahlungen (Wertstellung und Betrag) als die erfassten bis zum Stichtag, dann für alle Positionen außer den Kosten.

  Trifft keine Ursache zu, zeigt das Programm „keine Ursache gefunden“, etwa bei einem Rechenfehler der Aufstellung; eine eigene Ursache „Rechenfehler“ gibt es nicht.

### 5.4 Fristen

- Fristen werden aus Ereignissen abgeleitet und nie gespeichert. Ändert sich ein Ereignis, ändern sich die Fristen. Ein Ereignis `zahlung`, dessen Buchung storniert ist, gilt als nie geschehen (E-26).
- Berechnet wird nach §§ 187, 188 BGB. Bei prozessualen Fristen, auch bei Notfristen, gilt zusätzlich § 222 Abs. 2 ZPO: Endet die Frist an einem Samstag, Sonntag oder allgemeinen Feiertag, endet sie mit Ablauf des nächsten Werktags. Feiertage richten sich nach dem Land des Gerichts, bei dem die Handlung vorzunehmen ist; ist kein Gericht erfasst, nach dem Land des Haushalts.
- Es zählen nur landesweite gesetzliche Feiertage (`stammdaten/feiertage.yaml`, Kap. 7). Feiertage, die nur in Teilen eines Landes gelten, etwa das Augsburger Friedensfest, Mariä Himmelfahrt in Teilen Bayerns oder Fronleichnam in Teilen Sachsens und Thüringens, zählen nicht (E-36). Fällt ein Fristende auf einen solchen Tag, zeigt das Programm den Hinweis, dass die Frist am Gerichtsort einen Tag später enden kann.
- Jede Frist führt: Norm, auslösendes Ereignis, Fristende, Art (Notfrist, prozessual, materiell, Information), Warnstufen.

| Frist | Auslöser | Dauer | Norm | Art |
|---|---|---|---|---|
| Widerspruch gegen Mahnbescheid | Zustellung Mahnbescheid | 2 Wochen; danach möglich, solange kein Vollstreckungsbescheid verfügt ist | § 692 Abs. 1 Nr. 3, § 694 Abs. 1 ZPO | prozessual |
| Einspruch gegen Vollstreckungsbescheid | Zustellung | 2 Wochen | § 700 Abs. 1, § 339 Abs. 1 ZPO | Notfrist |
| Einspruch gegen Versäumnisurteil | Zustellung | 2 Wochen | § 339 Abs. 1 ZPO | Notfrist |
| Berufung | Zustellung Urteil | 1 Monat; nur bei Beschwer über 600 € oder Zulassung | §§ 511, 517 ZPO | Notfrist |
| Rechtsbehelf gegen Kostenfestsetzungsbeschluss (sofortige Beschwerde oder Erinnerung) | Zustellung Kostenfestsetzungsbeschluss | 2 Wochen | § 104 Abs. 3, § 569 Abs. 1 ZPO; § 11 Abs. 2 Satz 1 RPflG | Notfrist |
| Widerspruch gegen Eintragungsanordnung | Bekanntgabe | 2 Wochen | § 882d Abs. 1 ZPO | prozessual |
| Löschung im Schuldnerverzeichnis | Tag der Eintragungsanordnung | 3 Jahre, von Amts wegen | § 882e Abs. 1 ZPO | Information |
| Vorzeitige Löschung | Ausgleich und Nachweis | auf Antrag | § 882e Abs. 3 Nr. 1 ZPO | Aufgabe |
| Löschung erledigter Auskunftei-Einträge | Ausgleich | 36 Monate; 18 Monate bei Erfüllung der Bedingungen der 100-Tage-Regel | Verhaltensregeln der Auskunfteien (Code of Conduct) | Information |
| Verjährung | siehe 5.5 | | | Information |

Zur Tabelle: Bei der Eintragungsanordnung ist das Datum des Ereignisses der Tag der Anordnung; der Tag der Bekanntgabe wird gesondert erfasst, und fehlt er, warnt das System. Die Berufungsfrist erscheint immer, mit dem Hinweis auf eine Beschwer über 600 € oder die Zulassung. Die Löschfristen der Auskunfteien sind zurückgestellt, bis es eine belastbare Quelle gibt. Der Rechtsbehelf gegen den Kostenfestsetzungsbeschluss ist je nach Wert des Beschwerdegegenstands die sofortige Beschwerde oder die Erinnerung; beide haben dieselbe Frist, deshalb unterscheidet das System nicht nach der Wertgrenze des § 567 Abs. 2 ZPO (Entscheidung vom 21.11.2026). Die Warnstufen sind die einer Notfrist (E-36).

Warnstufen: Notfristen 7, 3 und 1 Tag vor Ablauf; prozessuale Fristen 7 und 3 Tage; Informationen, auch die Verjährung, 30 Tage. Fehlt bei einer Zustellung das Datum, warnt das System sofort, denn ohne Zustellungsdatum gibt es keine Frist.

**Wiedervorlagen (M9b, E-57)** sind keine Fristen in diesem Sinne: Der Nutzer trägt sie ein, sie haben keine Norm und keine Warnstufen nach dieser Tabelle, sondern warnen 7 Tage vorher und am Tag selbst. Fristen aus Verfahren, die dieser Katalog nicht kennt, trägt der Nutzer als Wiedervorlage der Kategorie `rechtsbehelf_ausserhalb_katalog` ein.

**Öffentlich-rechtliche Forderungen (M9b, E-59):** Für eine Akte mit diesem Kennzeichen berechnet das Programm keine Fristen dieser Tabelle. Es zeigt stattdessen den Hinweis (Vorschlag, Wortlaut entscheidet Henry): „Für öffentlich-rechtliche Forderungen berechnet der Finanzmanager weder Verjährung noch Rechtsbehelfsfristen. Trag Fristen als Wiedervorlage ein.“ (P-26) Umsetzung (M9b): P-26 ist wie P-01 und P-02 ein Parameter des Moduls ohne Schalter in der Oberfläche, Voreinstellung `nur_hinweis`; einstellbar ist auch `wie_jede_akte` (Fristen und Verjährung wie bei jeder Akte, ohne Hinweis). Das Kennzeichen wird beim Anlegen gesetzt und lässt sich danach ändern von jedem, der die Akte bearbeiten darf, auch an einer als irrtümlich angelegt geschlossenen Akte; jede Änderung steht im Audit. Die Akte liefert dann keine Fristen und keine Verjährung, sondern den Hinweis in einem eigenen Feld; er steht im Abschnitt Fristen und an Stelle des Pflichthinweises zur Verjährung, nicht noch einmal unter den Hinweisen. Die Übersicht zeigt für solche Akten keine Fristen. Der Status mit seinen Aufgaben (Kap. 6) bleibt wie bei jeder Akte.

### 5.5 Verjährung

| Fall | Frist | Beginn | Norm |
|---|---|---|---|
| Nicht titulierte Forderung | 3 Jahre | Schluss des Jahres der Entstehung und Kenntnis des Gläubigers | §§ 195, 199 Abs. 1 BGB |
| Rechtskräftig festgestellt (Urteil, Vollstreckungsbescheid) | 30 Jahre | Rechtskraft | § 197 Abs. 1 Nr. 3, § 201 BGB; § 700 Abs. 1 ZPO |
| Vollstreckbarer Vergleich, vollstreckbare Urkunde | 30 Jahre | Errichtung des Titels | § 197 Abs. 1 Nr. 4, § 201 BGB |
| Kostenfestsetzungsbeschluss | 30 Jahre | Rechtskraft | § 197 Abs. 1 Nr. 3, § 201 BGB |
| Kosten der Zwangsvollstreckung | 30 Jahre | Entstehung | § 197 Abs. 1 Nr. 6, § 201 BGB |
| Titulierte, künftig fällig werdende wiederkehrende Leistungen (laufende Zinsen nach Titulierung) | 3 Jahre | Schluss des Jahres der Fälligkeit | § 197 Abs. 2, §§ 195, 199 BGB |
| Verbraucherdarlehen: Zinsen nach Titulierung | 30 Jahre; § 197 Abs. 2 BGB gilt nicht | Rechtskraft bzw. Errichtung | § 497 Abs. 3 BGB |

**Hemmung und Neubeginn:**

- **Hemmung durch Mahnbescheid:** Die Zustellung des Mahnbescheids hemmt die Verjährung (§ 204 Abs. 1 Nr. 3 BGB). Die Hemmung endet sechs Monate nach rechtskräftiger Entscheidung oder anderweitiger Beendigung des Verfahrens (§ 204 Abs. 2 BGB).
- **Hemmung bei Verbraucherdarlehen:** Ab Eintritt des Verzugs bis zur Titulierung ist die Verjährung gehemmt, höchstens zehn Jahre ab Entstehung (§ 497 Abs. 3 BGB).
- **Neubeginn:**
  - durch Anerkenntnis, ausdrücklich auch durch Abschlagszahlung, Zinszahlung oder Sicherheitsleistung (§ 212 Abs. 1 Nr. 1 BGB);
  - durch Vornahme oder Beantragung einer Vollstreckungshandlung (§ 212 Abs. 1 Nr. 2 BGB).
- **Umsetzung Release 1:** Jede erfasste Zahlung, deren Buchung nicht storniert ist (E-26), jedes Anerkenntnis und jeder erfasste Antrag auf oder jede Vornahme einer Vollstreckungshandlung löst den Neubeginn für alle Bestandteile der Akte aus. Abweichungen klärt Prüfpunkt P-02; einstellbar ist auch „nur angerechnete Bestandteile“, Voreinstellung „alle“. Eine Zahlung, die per Rücklastschrift zurückgegeben wurde, zählt als Abschlagszahlung und löst den Neubeginn aus (P-17, einstellbar, Voreinstellung nach E-36).

**Umsetzung im Einzelnen (Entscheidungen vom 20.11.2026):**

- **Gegenstände:** Die Verjährung wird je Bestandteil berechnet, Zinsen gesondert: Zinsen bis zur Titulierung verjähren wie der Titel, laufende Zinsen nach der Titulierung je Kalenderjahr ihrer Entstehung mit Ende am 31.12. des dritten Folgejahres (§ 197 Abs. 2 BGB), bei Verbraucherdarlehen in 30 Jahren ab Titulierung (§ 497 Abs. 3 BGB). Zinsen einer nicht titulierten Forderung verjähren je Kalenderjahr nach §§ 195, 199 BGB.
- **Nicht titulierte Forderung:** Maßgeblich ist `fällig_am`. Die Kenntnis des Gläubigers gilt mit der Fälligkeit als gegeben; ist ein späterer Tag als `kenntnis_am` erfasst, gilt dieser. Fehlt die Fälligkeit, bleibt die Verjährung offen, und das System warnt.
- **Titel:** Ein erfasstes Ereignis `rechtskraft` hat Vorrang. Sonst wird die Rechtskraft des Vollstreckungsbescheids aus Zustellung und Einspruchsfrist berechnet (§ 700 Abs. 1, § 339 Abs. 1 ZPO): rechtskräftig am Tag nach dem Ende der Einspruchsfrist, berechnet wie in Kap. 5.4. Ist ein `einspruch` erfasst und keine Rechtskraft, bleibt die Verjährung offen, ebenso bei einem Urteil ohne erfasste Rechtskraft; das System warnt. Bei Vergleich und vollstreckbarer Urkunde zählt `errichtung_titel`. Ein Kostenfestsetzungsbeschluss zählt nur, wenn kein anderer Titel erfasst ist; seine Rechtskraft wird aus Zustellung und der Frist der sofortigen Beschwerde berechnet (zwei Wochen, Notfrist, § 104 Abs. 3, § 569 Abs. 1 ZPO), wenn weder `sofortige_beschwerde` noch `erinnerung` erfasst ist; ist eines davon erfasst und keine Rechtskraft, bleibt die Verjährung offen, und das System warnt (Entscheidungen vom 21.11.2026). Die Frist beginnt mit dem Tag nach dem Ereignis (§ 187 Abs. 1 BGB).
- **Hemmung durch Mahnbescheid:** Sie beginnt mit der Zustellung des Mahnbescheids und endet mit der Rechtskraft des Vollstreckungsbescheids. Endet das Mahnverfahren ohne Titel (`mahnverfahren_ohne_titel_beendet`) oder gerät es in Stillstand (`letzte_verfahrenshandlung`, § 204 Abs. 2 Satz 3 BGB), endet die Hemmung sechs Monate danach. Ohne eines dieser Ereignisse dauert die Hemmung an; die Verjährung zeigt dann kein Ende, sondern den Hinweis „gehemmt“.
- **Hemmung bei Verbraucherdarlehen:** ab dem Ereignis `verzug_eingetreten` bis zur Titulierung, höchstens zehn Jahre ab Entstehung des Bestandteils.
- **Hemmung und Neubeginn zusammen:** Gehemmte Tage zählen nicht (§ 209 BGB); das Ende verschiebt sich um sie. Ein Neubeginn wirkt nur, solange die Verjährung läuft, also nach ihrem Beginn und vor ihrem Ende, und verkürzt sie nie.
- **§ 193 BGB (P-01):** einstellbar, Voreinstellung: anwenden (E-36). Es zählen Wochenenden und Feiertage des Haushaltslandes, nach E-36 auch Feiertage, die nur in Teilen des Landes gelten. Liegt das Ende nach dem letzten Jahr von `feiertage.yaml`, meldet das Programm einen Fehler, statt zu rechnen (Kap. 7).
- **Art und Warnung:** Die Verjährung ist eine Information mit Warnung 30 Tage vorher (Kap. 5.4).
- **Behaupteter Titel (M9b, E-59):** Verweist ein Titel-Ereignis (Zustellung, Rechtskraft, Errichtung) auf einen Titel mit Nachweis `behauptet`, berechnet das Programm die Verjährung zweimal nach den Regeln dieses Kapitels: mit dem Titel und so, als gäbe es ihn und die auf ihn verweisenden Ereignisse nicht. Beide Ergebnisse stehen nebeneinander, deutlich als ungeklärt markiert, mit dem Vorschlag, eine Kopie des Titels anzufordern (V-01). Gewarnt wird nach dem früheren Ende (E-36). Ein Titel-Ereignis ohne Verweis auf einen Titel gilt als vorliegend. Restschuld und Status rechnen in jedem Fall mit dem Titel (P-28). Umsetzung (M9b): P-28 ist wie P-01 und P-02 ein Parameter des Moduls ohne Schalter in der Oberfläche, Voreinstellung `beide`; einstellbar sind auch `mit_titel` (der Titel zählt wie ein vorliegender) und `ohne_titel` (er und die auf ihn verweisenden Ereignisse entfallen), beide mit nur einer Variante. Es zählen nur Ereignisse bis zum Stichtag. Die zweite Variante steht in der Akte neben der ersten; ihre Warnungen tragen den Vorsatz „Ohne den behaupteten Titel:“. Die Akte verweist auf die Schreiben und rät, in V-01 ausdrücklich um eine Kopie des Titels zu bitten. Die Warnung vor einem Ratenangebot (V-02) prüft beide Varianten, sodass das frühere Ende zählt.
- **Öffentlich-rechtliche Forderungen (M9b, E-59):** keine Berechnung der Verjährung, nur der Hinweis aus Kap. 5.4 (P-26). Umsetzung (M9b): wie in Kap. 5.4 beschrieben; bei `wie_jede_akte` gilt dieses Kapitel unverändert.
- **Erlass (M9b, E-58):** Ein Erlass ist keine Zahlung und löst keinen Neubeginn aus.

**Pflichthinweis in der Oberfläche:** „Verjährung tritt nicht von selbst ein, sie muss als Einrede erhoben werden (§ 214 Abs. 1 BGB). Die Berechnung ist eine Näherung auf Grundlage der erfassten Ereignisse. Fehlt ein Ereignis, ist das Ergebnis falsch.“

---

## 6 Statusmodell

**Status (Lebenszyklus):** `offen` → `mahnverfahren` → `tituliert` → `nachwirkung` → `ausgeglichen` → `geschlossen`

Der Status wird aus Ereignissen und der Restschuld berechnet und nie gespeichert (E-38). Es zählen Ereignisse mit Datum bis zum Stichtag.

**Merkmale (unabhängig vom Status):** `ratenplan_aktiv`, `vollstreckung_aktiv`, `bestritten`, `schuldnerverzeichnis_eingetragen`, `verjaehrung_eingewandt`; ab M9b `ruhend`, `vergleich_offen`, `vergleich_vereinbart`

| Von | Nach | Auslöser |
|---|---|---|
| `offen` | `mahnverfahren` | Ereignis `zustellung_mahnbescheid` |
| `mahnverfahren` | `offen` | Ereignis `mahnverfahren_ohne_titel_beendet`, solange kein Titel-Ereignis vorliegt; ein neuer `zustellung_mahnbescheid` führt wieder ins `mahnverfahren` |
| `mahnverfahren` | `tituliert` | Ereignis `zustellung_vollstreckungsbescheid` |
| `offen` | `tituliert` | Titel-Ereignis: `zustellung_vollstreckungsbescheid`, `zustellung_urteil`, `errichtung_titel` (Vergleich, vollstreckbare Urkunde), `zustellung_kostenfestsetzungsbeschluss` |
| jeder außer `geschlossen` | `nachwirkung` bzw. `ausgeglichen` | Restschuld (Kap. 4.1) = 0,00 €, erreicht durch Zahlungen oder einen Erlass (E-58); die Nachwirkungs-Aufgaben entstehen. Solange eine Aufgabe offen ist, die keine Information ist, ist die Akte in der `nachwirkung`, sonst direkt `ausgeglichen`; Ausgleichstag ist die Wertstellung der letzten Zahlung, die auf einen Bestandteil angerechnet wurde, oder der Tag des letzten Erlasses, wenn er später liegt. Eine Überzahlung ist auch ein Ausgleich. Ohne Zahlung und ohne Erlass, etwa bei einer Akte ohne Bestandteile, ist eine Restschuld von 0,00 € kein Ausgleich |
| `nachwirkung` | `ausgeglichen` | alle Nachwirkungs-Aufgaben erledigt, die keine Information sind; die Akte ist bereit zum Schließen (Entscheidung vom 21.11.2026) |
| `ausgeglichen` | `geschlossen` | Ereignis `akte_geschlossen`, das der Nutzer erfasst; wirksam frühestens, wenn die Restschuld 0,00 € ist und alle Nachwirkungs-Aufgaben erledigt sind, die keine Information sind. Sonst bleibt der Status, und das System warnt. Informationen bleiben nach dem Schließen sichtbar |
| `nachwirkung`, `ausgeglichen`, `geschlossen` | Status aus den Ereignissen | Restschuld > 0,00 €, gleich aus welcher Ursache (E-37). Das System warnt, wenn ein `akte_geschlossen` erfasst ist |
| jeder | `geschlossen` | Ereignis `akte_irrtuemlich` aus der Aktion „Als irrtümlich angelegt schließen“; alle Buchungen der Akte sind dann storniert. Ab seinem Tag gibt es keine Merkmale, Nachwirkungs-Aufgaben, Fristen und Warnungen, und die Akte nimmt nichts mehr an (E-46). Der Weg zurück ist ausgeschlossen |

**Merkmale aus Ereignissen:**

| Merkmal | Gesetzt durch | Beendet durch |
|---|---|---|
| `ratenplan_aktiv` | `ratenplan_vereinbart` | `ratenplan_beendet`; maßgeblich ist das letzte der beiden |
| `vollstreckung_aktiv` | `vollstreckungsmassnahme_begonnen` | `vollstreckungsmassnahme_aufgehoben`; aktiv, solange mehr Maßnahmen begonnen als aufgehoben sind. Eine einzelne `vollstreckungshandlung` setzt das Merkmal nicht |
| `bestritten` | `forderung_bestritten` | `bestreiten_beendet`; maßgeblich ist das letzte der beiden. Umfang und Betrag des Bestreitens (E-57) zeigt die Oberfläche am Merkmal, mit dem Tag, seit dem es gilt; sie ändern die Restschuld nicht. Ein Bestreiten ohne Umfang zeigt nur diesen Tag |
| `ruhend` (M9b) | `akte_ruht` | `akte_wieder_aufgenommen`; maßgeblich ist das letzte der beiden. Fristen und Verjährung laufen weiter (E-57). Status, Aufgaben, Hinweise und Warnungen bleiben, wie sie ohne das Ruhen wären. Die Aktenliste und die Widgets des Dashboards, die Akten in der Reihenfolge der Aktenliste zeigen (Raten, Zinszuwachs je Akte, Nachwirkung), stellen ruhende Akten ans Ende; sonst bleibt die Reihenfolge. Widgets, die nach Datum ordnen, ordnen weiter so. Weil nur Ereignisse mit Datum zählen, brauchen beide Ereignisse ein Datum; bei `forderung_bestritten` verlangt es die Oberfläche, ältere Ereignisse ohne Datum bleiben gültig |
| `vergleich_offen` (M9b) | `vergleich_angeboten` | `vergleich_vereinbart`, `vergleich_gescheitert` oder Ablauf des Tags „gültig bis“; maßgeblich ist das letzte Ereignis (E-58) |
| `vergleich_vereinbart` (M9b) | `vergleich_vereinbart` | `vergleich_gescheitert` oder ein `erlass`, mit dem die Restschuld 0,00 € erreicht (E-58) |
| `schuldnerverzeichnis_eingetragen` | `eintragungsanordnung` | `loeschung_schuldnerverzeichnis` oder Ablauf von drei Jahren seit dem Tag der Eintragungsanordnung (§ 882e Abs. 1 ZPO) |
| `verjaehrung_eingewandt` | `verjaehrung_eingewandt` | – |

**Nachwirkungs-Aufgaben bei Ausgleich:**

1. Quittung anfordern (§ 368 BGB). Erledigt durch `quittung_erhalten`.
2. Titel herausverlangen (§ 371 BGB analog), nur bei einem Titel-Ereignis. Bei Zahlung an den Gerichtsvollzieher liefert dieser den Titel aus (§ 757 Abs. 1 ZPO). Erledigt durch `titel_erhalten`.
3. Falls am Ausgleichstag eingetragen: vorzeitige Löschung im Schuldnerverzeichnis beantragen (§ 882e Abs. 3 Nr. 1 ZPO). Erledigt durch `loeschung_schuldnerverzeichnis` oder die Löschung von Amts wegen (§ 882e Abs. 1 ZPO).
4. Erledigungsmeldung bei Auskunfteien prüfen, per Datenkopie nach Art. 15 DSGVO, frühestens vier Wochen nach Ausgleich. Erledigt durch `erledigt_gemeldet_auskunftei`.
5. Löschdatum der Auskunftei überwachen. Information ohne Datum, solange die Löschfristen der Auskunfteien zurückgestellt sind (Kap. 5.4); sie hindert das Schließen nicht.

Die Aufgaben werden wie der Status berechnet. Erledigt ist eine Aufgabe durch ihr Ereignis am Ausgleichstag oder danach. Nach einem erneuten Ausgleich entstehen die Aufgaben neu.

**Eskalation bei verweigerter Titelherausgabe:** Frist setzen. Vollstreckt der Gläubiger trotz Erfüllung weiter (eine laufende Vollstreckungsmaßnahme oder ein Vollstreckungsantrag, eine Vollstreckungshandlung oder eine begonnene Maßnahme nach dem Ausgleichstag), zeigt das System einen Hinweis auf die Vollstreckungsabwehrklage (§ 767 ZPO) und die einstweilige Einstellung (§ 769 ZPO) und empfiehlt anwaltliche Hilfe. Die Software formuliert diese Schritte nicht selbst.

---

## 7 Stammdaten

Stammdaten liegen versioniert im Repository unter `stammdaten/`. Jede Datei nennt Gültigkeit, Quelle und Prüfer. Die Anwendung lädt sie beim Start. Fehlt für einen Stichtag ein gültiger Eintrag, rechnet sie nicht, sondern meldet einen Fehler. Lieber keine Zahl als eine falsche.

```yaml
# stammdaten/basiszinssatz.yaml
quelle: Deutsche Bundesbank, Bekanntgabe nach § 247 Abs. 2 BGB
geprueft_von: "<Name>"
hinweis: Vollständige Reihe ab 2002-01-01 aus der Bundesbank-Zeitreihe ergänzen
eintraege:
  - gueltig_ab: 2025-07-01
    satz: "1.27"
  - gueltig_ab: 2026-01-01
    satz: "1.27"
  - gueltig_ab: 2026-07-01
    satz: "1.52"
```

```yaml
# stammdaten/pfaendungsfreigrenzen.yaml
quelle: Pfändungsfreigrenzenbekanntmachung 2026, BGBl. 2026 I Nr. 80
geprueft_von: "<Name>"
eintraege:
  - gueltig_ab: 2026-07-01
    gueltig_bis: 2027-06-30
    grundfreibetrag_monat: "1587.40"
    erhoehung_erste_person: "597.42"
    erhoehung_weitere_person: "332.83"   # 2. bis 5. unterhaltsberechtigte Person
    vollpfaendung_ab: "4866.30"
    p_konto_grundfreibetrag_monat: "1590.00"   # auf volle 10 € aufgerundet
```

Weitere Dateien in Release 1:
- `feiertage.yaml`: landesweite gesetzliche Feiertage aller 16 Länder für 2000 bis 2080, einmalig erzeugt mit python-holidays aus den Feiertagsgesetzen der Länder. Die Bibliothek ist keine Abhängigkeit des Programms, die Datei ist die Quelle. Feiertage, die nur in Teilen eines Landes gelten, stehen gesondert unter `regionale_feiertage` (Kap. 5.4)
- `vollstreckungsgerichte.yaml`: das zentrale Vollstreckungsgericht jedes der 16 Länder (§ 882h ZPO; Schleswig-Holstein: Amtsgericht Schleswig) mit Anschrift und Quelle je Eintrag, Empfänger von V-04 (Kap. 9). Die Oberfläche wählt das Gericht des Bundeslands des Haushalts vor, änderbar (Entscheidung vom 06.12.2026)
- `auskunfteien.yaml`: Auskunfteien mit Name, Anschrift für die Datenkopie und Quelle, Empfänger von V-05 (Kap. 9). Die Löschfristen bleiben zurückgestellt (Kap. 5.4) und stehen noch nicht in der Datei (Entscheidung vom 06.12.2026)

Die Pfändungsfreigrenzen dienen in Release 1 nur der Information auf dem Dashboard.

**CI-Prüfung:** Liegt der jüngste Basiszins-Eintrag mehr als sechs Monate zurück oder läuft die Pfändungstabelle in weniger als 30 Tagen aus, schlägt der Build fehl.

---

## 8 Import von Zahlungen

- **Formate:**
  - CSV mit Profilen je Bank (Trennzeichen, Datumsformat, Spaltenzuordnung konfigurierbar)
  - CAMT.053 (ISO 20022); Wertstellung ist der Buchungstag, umstellbar auf die Valuta (E-39)
- **Ablauf:**
  1. Datei hochladen.
  2. Belastungen werden als Zahlungskandidaten erkannt.
  3. Duplikate werden über einen Hash aus Datum, Betrag, Gegen-IBAN und Verwendungszweck erkannt.
  4. Das System macht einen Zuordnungsvorschlag.
  5. Der Nutzer bestätigt.
  6. Erst dann entstehen je Akte eine Buchung und ein Ereignis `zahlung`.
- **Zuordnungsregeln:** Gegen-IBAN des Gläubigers, Aktenzeichen im Verwendungszweck, Betrag entspricht der vereinbarten Rate. Ab M9b zählt jedes Aktenzeichen der Akte, gleich welcher Stelle (E-59).
- **Ohne Bestätigung wird nichts gebucht.**
- **Datenminimierung:** Nicht zugeordnete Zeilen werden nach dem Import verworfen. Die Importdatei wird nicht aufbewahrt.
- **Umsetzung M6, Leser (Kern):** Die Leser für CSV und CAMT.053 liefern je Zeile Buchungstag, Valuta (falls vorhanden), Betrag, Richtung, Gegen-IBAN, Namen des Gegenübers und Verwendungszweck. Zahlungskandidaten sind Belastungen, die keine Rückbuchung der Bank sind. CAMT.053 zählt nur gebuchte Einträge in Euro und teilt Sammelbuchungen in ihre Teile. Welches Datum die Wertstellung wird, ist eine Einstellung je Import mit der Voreinstellung Buchungstag (E-39); fehlt die gewählte Valuta, bricht der Import ab, statt zu schätzen. Jeder Import beginnt mit der Voreinstellung Buchungstag; die Oberfläche merkt sich die letzte Wahl nicht (Entscheidung vom 06.12.2026). Im Formular für ein CSV-Profil stehen Datumsformat (TT.MM.JJJJ, TT.MM.JJ, JJJJ-MM-TT), Dezimalzeichen (Komma, Punkt) und Tausenderzeichen (keins, Punkt, Komma, Leerzeichen; nicht gleich dem Dezimalzeichen) zur Auswahl, voreingestellt TT.MM.JJJJ, Komma und Punkt; als Leerzeichen gilt auch das geschützte Leerzeichen (Entscheidung vom 06.12.2026). Der Hash für Duplikate nutzt die Wertstellung, den Betrag mit Richtung, die Gegen-IBAN und den Verwendungszweck mit zusammengefassten Leerzeichen.
- **Umsetzung M6, Speicherung (Kern):** Jede hochgeladene Datei wird ein Importlauf; die Datei selbst liest der Server nur im Speicher. Gespeichert werden nur Zahlungskandidaten, Gutschriften und Rückbuchungen nie. Fehlt bei einem Kandidaten das gewählte Datum (E-39), wird nichts gespeichert. Eine offene Zeile ist ein Duplikat, wenn ihr Schlüssel im Haushalt schon gebucht ist oder eine frühere Zeile desselben Laufs denselben Schlüssel hat; das wird bei jeder Abfrage berechnet, nicht gespeichert. Duplikate werden nur markiert, nie verworfen; gebucht wird ein Duplikat nur, wenn der Nutzer es ausdrücklich bestätigt, denn zwei gleiche Raten am selben Tag an denselben Gläubiger sind möglich (Entscheidung vom 26.11.2026). Nach der Bestätigung bucht das Modul je Akte eine Zahlung und meldet die Buchungen dem Kern; der Kern prüft, dass sie im selben Haushalt liegen, die Wertstellung der Zeile tragen, weder Storno noch storniert sind und zusammen genau den Betrag der Zeile aus den externen Mitteln bewegen, und setzt die Zeile auf `gebucht`. Auch eine Zeile, deren frühere Buchung storniert ist, bleibt gebucht; ein erneuter Import derselben Zeile ist ein Duplikat, über das der Nutzer entscheidet. Der Abschluss des Laufs verwirft alle Zeilen ohne Buchung; danach nimmt der Lauf keine Buchung mehr an. Ein offener Lauf wird 7 Tage nach seiner Anlage automatisch abgeschlossen, mit derselben Wirkung; als Zeitpunkt des Abschlusses gilt die Anlage plus 7 Tage. Ein neuer Lauf schließt ältere offene Läufe nicht ab, weil zu zwei Konten zwei Dateien gehören. Die 7 Tage sind eine Produkteinstellung, keine Rechtsfrist und kein Stammdatum. Geprüft wird bei jedem Zugriff auf die Läufe eines Haushalts und vor jeder Buchung (Entscheidung vom 29.11.2026). CSV-Profile speichert der Kern je Haushalt.
- **Umsetzung M6, Zuordnung (Modul):** Für jede offene Zeile schlägt das Modul Verbindlichkeiten eine Akte vor. Das Aktenzeichen des Gläubigers wird im Verwendungszweck ohne Leerzeichen und ohne Unterschied von Groß- und Kleinschreibung gesucht, weil Banken den Zweck auf mehrere Felder aufteilen (Hinweis vom 26.11.2026); enthält ein gefundenes Aktenzeichen ein anderes gefundenes, zählt nur das längere. Vorgeschlagen wird in dieser Reihenfolge (Entscheidung vom 29.11.2026): (1) Bestimmt das Aktenzeichen genau eine Akte, diese, auch wenn die Gegen-IBAN zu einer anderen passt (§ 366 Abs. 1 BGB, Kap. 5.3). (2) Sonst die Akte, deren Gläubiger als einziger die Gegen-IBAN hat. (3) Sonst unter mehreren Akten mit der Gegen-IBAN die einzige, bei der die Rate passt: Maßgeblich ist die Rate des Ratenplans, der zur Wertstellung der Zeile läuft, also vereinbart und nicht durch `ratenplan_beendet` beendet ist; ihr Betrag muss dem der Zeile entsprechen. Die Rate zählt nur zusammen mit einem IBAN-Treffer, nie allein, sonst passte jede gleich hohe Abbuchung. (4) Sonst ist manuell zuzuordnen, ebenso wenn mehrere Aktenzeichen passen. Ein Vorschlag ist keine Tilgungsbestimmung; der Nutzer bestätigt ihn. Bei der Bestätigung teilt der Nutzer die Zeile auf eine oder mehrere Akten auf; die Teilbeträge ergeben den Betrag der Zeile. Je Akte entstehen eine Buchung `verbindlichkeiten.zahlung` und ein Ereignis `zahlung` mit der Wertstellung der Zeile; schlägt ein Schritt fehl, bleibt nichts gebucht. Eine als irrtümlich angelegt geschlossene Akte wird weder vorgeschlagen noch angenommen (E-46).
- **Umsetzung M6, Oberfläche:** Die Seite „Import“ lädt eine Datei hoch (Format, bei CSV das Profil, Wertstellung aus Buchungstag oder Valuta mit Voreinstellung Buchungstag), listet die bisherigen Importe und verwaltet die CSV-Profile. Die Seite eines Imports zeigt die übernommenen Belastungen mit möglichen Duplikaten und je offener Zeile den Vorschlag mit seinen Gründen. Der Nutzer wählt oder bestätigt die Akte, teilt bei Bedarf auf mehrere Akten auf und bucht; ein Duplikat erst nach einer ausdrücklichen Bestätigung. Abschließen kann er den Import jederzeit; die Seite nennt den automatischen Abschluss nach 7 Tagen. Der Kern zeigt Import und Zeilen; die Zuordnung steuert das Modul bei, ohne dass der Kern es kennt.

**Übernahme aus anderen Programmen (M9b, E-63):** Neben Kontoauszügen nimmt der Finanzmanager ganze Bestände aus anderen Programmen an.

- **Format:** ein ZIP-Archiv mit `paket.json` nach `docs/import/schema.json` (JSON Schema, Draft 2020-12, Fassung 1) und den Dokumenten unter `dokumente/`. Ein erfundenes Beispiel steht in `docs/import/beispiel.json`. Beträge stehen als Text in Euro mit Punkt und höchstens zwei Nachkommastellen, Zinssätze als Text in Prozent, Daten als `JJJJ-MM-TT`. Die Werte der Aktenparameter, Bestandteilarten, Zinsregeltypen und Ereignistypen sind die der API.
- **Inhalt:** Gläubiger, Vertreter, Akten mit Titeln, Aktenzeichen, Bestandteilen samt Zinsregeln, Zahlungen, Ereignissen (auch Vergleich, Erlass und Schriftverkehr), Wiedervorlagen und Dokumenten, Einträge am Gläubiger und Liquiditätsstände. Zahlungen stehen nur unter `zahlungen`, nicht als Ereignis.
- **Prüfung:** Unbekannte Felder, unbekannte Werte und Werte ohne Ziel brechen mit Bericht ab. Je Dokument prüft das Programm SHA-256, Art am Inhalt und Größe (E-43); Pfade außerhalb von `dokumente/`, Verweise ohne Datei und Dateien ohne Verweis brechen ab, ebenso mehr als 10.000 Einträge im Archiv oder ein Verhältnis von entpackter zu gepackter Größe über 100.
- **Ablauf:** Probelauf (Vorgabe) ohne Schreiben, mit Bericht; echter Lauf je Akte in einer Transaktion; scheitert eine Akte, bleiben die übrigen. Herkunftsschlüssel verhindern doppelte Übernahme (`herkunft`, Kap. 4.5); ein Liquiditätsstand mit demselben Eigentümer und Stichtag wird übersprungen.
- **Gegenprobe:** Bringt eine Akte einen Vergleichswert (Restschuld zu einem Stichtag) mit und weicht die Berechnung ab, wird sie nicht übernommen, außer mit `abweichung_bestaetigt` und Begründung; die Begründung wird verschlüsselt als Notiz der Akte abgelegt.
- **Bericht:** nennt Akten über ihren Herkunftsschlüssel und Stellen im Paket als JSON-Pointer, nie Namen, Aktenzeichen oder Beträge mit Personenbezug. Die Differenz der Gegenprobe zeigt nur die Ausgabe des Skripts; Protokolle enthalten nur Zahlen (gelesen, übernommen, übersprungen, gescheitert).
- **Kern und Module:** Der Kern liest Archiv und `paket.json`, prüft den Rahmen, führt Transaktionen und Bericht und reicht jeden Abschnitt an das Modul, das ihn angemeldet hat. Ein Abschnitt ohne Modul bricht ab.
- **Ausblick, nicht M9b:** Ein Weg „Stand zum Stichtag“ für Nutzer ohne vollständige Historie wäre ein eigener, deutlich gekennzeichneter Weg mit eigener Entscheidung.

---

## 9 Schreiben

Grundlage sind Word-Vorlagen unter `vorlagen/verbindlichkeiten/*.docx` mit Platzhaltern (docxtpl). PDFs erzeugt Gotenberg. Vorlagen lassen sich ohne Programmierkenntnisse in Word pflegen.

| Nr. | Schreiben | Empfänger | Grundlage |
|---|---|---|---|
| V-01 | Anforderung einer Forderungsaufstellung | Gläubiger, Inkasso | – |
| V-02 | Ratenzahlungsangebot mit Tilgungsbestimmung | Gläubiger | § 366 Abs. 1 BGB |
| V-03 | Anforderung von Quittung und Herausgabe des Titels | Gläubiger | §§ 368, 371 BGB analog |
| V-04 | Antrag auf vorzeitige Löschung aus dem Schuldnerverzeichnis | Zentrales Vollstreckungsgericht | § 882e Abs. 3 Nr. 1 ZPO |
| V-05 | Antrag auf Datenkopie | Auskunftei | Art. 15 DSGVO |
| V-06 | Erhebung der Einrede der Verjährung | Gläubiger | § 214 Abs. 1 BGB |

Jeder Entwurf trägt den Vermerk „Vor Versand prüfen“. V-06 wird nur nach ausdrücklicher Bestätigung erzeugt und enthält einen Hinweis auf Schuldnerberatung und anwaltliche Hilfe.

**Umsetzung im Kern (M7):** `kern/dokumente` füllt Vorlagen und wandelt sie in PDF um; welche Schreiben es gibt, bestimmt das Modul.

- **Füllen:** docxtpl mit Jinja in der unveränderlichen Sandbox, weil Vorlagen ohne Programmierkenntnisse gepflegt werden und keinen Python-Code erreichen dürfen. Werte werden für XML maskiert. Ein Platzhalter ohne Wert bricht ab; ein Schreiben mit leerer Stelle entsteht nicht.
- **PDF:** Gotenberg, nur die Umwandlung mit LibreOffice. Chromium, PDF-Werkzeuge, Webhooks und Downloads sind abgeschaltet. Der Dienst hängt an einem internen Netz ohne Weg nach außen; die Anfrage geht nie über einen Proxy. Die Adresse steht in `FINANZMANAGER_GOTENBERG_URL`.
- **Meldungen** nennen Namen von Platzhaltern und HTTP-Status, nie Inhalte (Kap. 11.1, Protokolle).

**Umsetzung im Modul (M7, Entscheidung vom 06.12.2026):** Das Modul meldet V-01 bis V-06 beim Vorlagenregister des Kerns an und legt fest, welche Felder ein Schreiben hat.

- **Vor Versand prüfen:** Jedes Schreiben beginnt mit einem Deckblatt „Hinweis für Sie – nicht mitsenden“ mit dem Vermerk „Vor Versand prüfen“ und einer Prüfliste. Das Schreiben selbst beginnt auf der nächsten Seite.
- **Absender** wird je Schreiben eingegeben. Auf Wunsch merkt ihn sich das Programm am Benutzer, verschlüsselt mit dessen DEK (E-47): „Absender merken“ ist ausgeschaltet, solange nichts gemerkt ist (Opt-in, Datenminimierung); ein gemerkter Absender belegt das Formular vor. Nach dem Erzeugen wird er gemerkt oder gelöscht, wie das Kästchen steht. Im Browser bleibt nichts; einen dort von älteren Versionen gemerkten Absender löscht die Oberfläche beim ersten Laden.
- **Empfänger:** Gläubiger aus der Akte, ab M9b der Vertreter der Akte am Tag des Schreibens, wenn es einen gibt, mit dem Aktenzeichen dieses Empfängers (E-59); der Gläubiger bleibt dann zur Auswahl. Das Aktenzeichen steht als „Ihr Zeichen“ im Schreiben, vorbelegt mit dem zuerst erfassten Aktenzeichen dieses Empfängers (Stelle `glaeubiger` oder `vertreter` mit diesem Vertreter), sonst leer; es bleibt änderbar; das zentrale Vollstreckungsgericht aus `vollstreckungsgerichte.yaml`, vorausgewählt nach dem Bundesland des Haushalts; Auskunfteien aus `auskunfteien.yaml`. Jeder Vorschlag ist änderbar, ein freier Empfänger ist immer möglich.
- **V-06:** Der Hinweis auf Schuldnerberatung und anwaltliche Hilfe steht im Wortlaut auf dem Deckblatt und in der Bestätigung vor dem Erzeugen. Ohne Bestätigung entsteht kein Schreiben. P-09 bleibt bis M10 offen.
- **V-04:** Ein Antrag je Eintragung, mit Nachweis der vollständigen Befriedigung (Quittung oder Kopie des zurückgegebenen Titels; das Original bewahrt der Nutzer auf und reicht es nach, wenn das Gericht es verlangt). Eine Ratenzahlungsvereinbarung oder die bloße Zustimmung des Gläubigers genügt nicht. Versand mit der Post; der Satz zu Bayern (Post oder Fax) steht für alle Länder auf dem Deckblatt. Datum der Eintragungsanordnung, DR-Aktenzeichen und Gerichtsvollzieher belegt V-04 aus der Eintragungsanordnung mit dem spätesten Datum vor, alle drei aus derselben; fehlt dort eine Angabe, bleibt das Feld leer. Im Schreiben sind beide Angaben Pflicht und je Schreiben änderbar; die Änderung wirkt nicht auf das Ereignis zurück (Entscheidung vom 08.12.2026). Das Geburtsdatum ist freiwillig.
- **V-02:** Ist nach der Berechnung zum heutigen Tag die Verjährung für einen Gegenstand der Akte schon eingetreten (der Tag liegt nach dem Ende ihrer Frist, Kap. 5.5), warnt die Oberfläche vor dem Erzeugen und verweist auf V-06. Erzeugen bleibt möglich; der Nutzer entscheidet (Vorgabe vom 08.12.2026).
- **Ausgabe:** PDF oder Word-Dokument zum Herunterladen; ist Gotenberg nicht eingerichtet, weist die Oberfläche auf das Word-Dokument hin und wählt es aus. Auf Wunsch legt das Programm das Schreiben bei den Dokumenten der Akte ab: per Kästchen beim Erzeugen, standardmäßig aus. Abgelegt wird nur das PDF, weil Dokumente PDF, JPEG oder PNG sind (E-43); beim Word-Dokument ist das Kästchen gesperrt. Das abgelegte Schreiben ist ein Dokument wie jedes andere (verschlüsselt, endgültig löschbar, als Beleg nutzbar) und trägt dauerhaft die Kennzeichnung „Entwurf“, weil es vor dem Versand geprüft und vielleicht geändert wird (Entscheidung vom 08.12.2026). Das Erzeugen legt kein Ereignis an, auch nicht mit Ablage; der Nutzer erfasst den Versand selbst, die Oberfläche darf es danach anbieten. Sie bietet es nach V-06 an: Ereignis `verjaehrung_eingewandt` mit dem Tag des Versands, erst auf Klick. Für die übrigen Schreiben gibt es kein Ereignis des Versands; Antworten wie `quittung_erhalten` erfasst der Nutzer in der Akte. Ab M9b kann der Nutzer ein abgelegtes Schreiben mit „versendet am“ versehen (E-60) und den Versand als `schriftverkehr` mit Richtung `ausgehend` erfassen; die Oberfläche bietet das an, erfasst es aber nicht selbst. Umsetzung: Erst nach dem Speichern eines neuen Tags des Versands bietet die Oberfläche das an, an der Akte mit einem Verweis auf die Chronik, am Gläubiger mit dem vorbelegten Formular für einen Schriftverkehr (Tag des Versands, Richtung `ausgehend`); gespeichert wird er erst mit dessen Knopf.
- **Wortlaut (Review vom 08.12.2026):** Deckblätter nennen keine Normen; Normen stehen nur im Schreiben und nur wie in der Tabelle oben. V-01 und V-06 enthalten den Satz „Dieses Schreiben ist kein Anerkenntnis der Forderung.“ ohne Norm. V-01 fragt bei Abtretung nach dem ursprünglichen Gläubiger und dem Datum der Abtretung. V-02 bittet, bei vereinbarungsgemäßer Zahlung von Vollstreckungsmaßnahmen abzusehen; sein Deckblatt weist darauf hin, dass Angebot und Raten die Forderung anerkennen und die Verjährung neu beginnen lassen. V-03 setzt eine Frist von zwei Wochen nach Erhalt und verlangt die vollstreckbare Ausfertigung des Titels. V-05 nennt keinen Gläubiger und keine Forderung, fragt nach Herkunft, Empfängern und Scorewerten; Geburtsdatum und frühere Anschrift sind freiwillig.
- **Lesefassung:** Neben jeder Vorlage liegt ihr Text als `.txt`, damit Änderungen im Pull Request lesbar sind. Ein Test hält beide gleich.

---

## 10 Dashboard (Release 1)

| Widget | Inhalt |
|---|---|
| Restschuld | Summe über alle Akten, aufgeteilt in Hauptforderung, Zinsen, Kosten |
| Fristen | Nächste Fristen mit Ampel; Notfristen stehen immer oben |
| Raten | Fortschritt je Akte, Warnung „Rate deckt Zinszuwachs nicht“ |
| Zinszuwachs | Zinszuwachs pro Monat über alle Akten |
| Status | Akten nach Status |
| Nachwirkung | Offene Aufgaben, Löschdaten |
| Sicherung (Kern, M9) | Zeitpunkt der letzten Sicherung; Warnung, wenn sie ausbleibt (Kap. 11.1) |
| Wiedervorlagen (M9b) | Offene Wiedervorlagen an Akten und Gläubigern, überfällige oben; getrennt von den Fristen (E-57) |
| Liquidität (Modul Liquidität, M9b) | Jüngster eigener Liquiditätsstand, ohne Auswertung (E-61) |

Architektur: Widgets sind registrierte Komponenten mit eigener API-Abfrage. Spätere Module melden eigene Widgets an, ohne dass das Dashboard geändert wird. Jedes Diagramm hat eine gleichwertige Tabellenansicht (Barrierefreiheit).

**Umsetzung (nachgezogen aus M5):** Der Kern führt ein Register der Widgets (Kennung `<modul>.<name>`, Titel, Pfad der Abfrage, Reihenfolge) und liefert es unter `/api/dashboard`; das Modul Verbindlichkeiten meldet seine sieben Widgets dort an und beantwortet ihre Abfragen unter `/api/verbindlichkeiten/dashboard`. Ausgewertet wird bei jeder Abfrage zum heutigen Tag; eine Akte ohne Berechnung (etwa ohne Stammdaten) fehlt in den Summen und wird gezählt. Eine als irrtümlich angelegt geschlossene Akte fehlt ganz (E-46). Die Oberfläche zeigt jedes Widget als Tabelle, Farben stehen immer auch als Text da. Festlegungen:

- **Fristen:** Fristen aus Kap. 5.4, die heute oder später enden, höchstens zehn; Notfristen oben, sonst nach Fristende. Ampel aus den Warnstufen: gelb ab der ersten, rot ab der zweiten Warnstufe und am letzten Tag; eine Frist mit nur einer Warnstufe (Information) bleibt bis zum letzten Tag gelb. Rot schon ab der zweiten Warnstufe schützt den Schuldner (E-36). Die Verjährung steht in der Akte, nicht in diesem Widget.
- **Raten:** Akten mit Zahlungen, laufendem Ratenplan oder vereinbartem Vergleich mit Rate (E-58). Fortschritt ist der Anteil des Gezahlten an Gezahltem und Restschuld, in ganzen Prozent abgeschnitten. Die Warnung „Rate deckt Zinszuwachs nicht“ (Kap. 5.3) vergleicht die letzte Zahlung mit den Zinsen der Abschnitte seit der vorigen Zahlung; ohne vorige Zahlung keine Warnung.
- **Zinszuwachs:** Zinsen, die beim heutigen Stand in 30 Tagen auflaufen: je Bestandteil Basis × Jahressatz × 30 / Tagesbasis aus dem Abschnitt, der den heutigen Tag enthält, ohne Zwischenrundung, je Akte auf Cent gerundet; künftige Zahlungen, Satzwechsel und Teilungen bleiben außer Betracht.
- **Nachwirkung:** offene Nachwirkungs-Aufgaben aller Akten (Kap. 6) und das Ende der Eintragung im Schuldnerverzeichnis von Amts wegen (§ 882e Abs. 1 ZPO), solange eine Akte eingetragen ist. Löschdaten der Auskunfteien sind zurückgestellt (Kap. 5.4) und erscheinen als Aufgabe ohne Datum.
- **Wiedervorlagen (M9b, E-57):** alle offenen Wiedervorlagen an sichtbaren Akten und an Gläubigern, deren Einträge die Person sieht (Kap. 11.1), nach fällig am, überfällige oben. Stand je Eintrag: überfällig nach dem Tag, heute fällig am Tag selbst, bald fällig in den 7 Tagen davor, sonst offen. Die Notiz steht nicht im Widget. Ohne Ampel aus Kap. 5.4 und ohne Verbindung zu den berechneten Fristen.

---

## 11 Sicherheit und Betrieb

### 11.1 Sicherheit

- **Netz:** Standardmäßig ist die Anwendung nur an `127.0.0.1` gebunden. Optional gibt es den Heimnetz-Betrieb mit HTTPS über den Dienst `https` und eine lokale Zertifizierungsstelle (E-49); dann ist nur dieser Dienst von anderen Geräten erreichbar. Ports werden nie ins Internet freigegeben. Docker öffnet einen veröffentlichten Port an der Firewall des Rechners vorbei; die Grenze zum Internet ist der Router.
- **Anmeldung:** Passwörter mit Argon2id, serverseitige Sitzungen, CSRF-Schutz, Sperre nach Fehlversuchen. Umsetzung in M8 (Entscheidung vom 08.12.2026, Werte als Produkteinstellungen, keine Rechtsregeln):
  - Passwort: 12 bis 1024 Zeichen, keine Regeln zur Zusammensetzung (NIST SP 800-63B). Hash mit Argon2id nach der zweiten Empfehlung aus RFC 9106 (64 MiB, drei Durchläufe, vier Lanes) über `argon2-cffi`. Ein Hash mit älteren Parametern wird bei der nächsten Anmeldung erneuert.
  - Anmeldename: 1 bis 100 Zeichen ohne Steuerzeichen, ohne Leerzeichen am Rand; bei der Anmeldung zählt die Groß- und Kleinschreibung nicht.
  - Sperre: Gezählt wird je Benutzer und Gerät; als Gerät gilt die Adresse des Aufrufers, IPv6 zusammengefasst je /64. Nach 5 Fehlversuchen in Folge von einem Gerät ist der Benutzer für dieses Gerät 15 Minuten gesperrt; andere Geräte betrifft das nicht. Kommen für einen Benutzer in 15 Minuten mehr als 50 Fehlversuche zusammen, sind alle Geräte im Heimnetz 15 Minuten gesperrt; der Browser auf dem Rechner der Installation bleibt ausgenommen. Die Adresse stammt nur aus der eigenen Kette: Im Heimnetz-Betrieb setzt der Dienst `https` sie und überschreibt Angaben des Clients; die Oberfläche übernimmt sie nur von der festen Adresse dieses Dienstes und gibt sie dem Backend in einem eigenen Header. Jede andere Angabe, auch `X-Forwarded-For` vom Client, gilt nicht. Gespeichert wird nur ein HMAC der Adresse; Protokolle nennen sie nicht. Während einer Sperre schlägt auch das richtige Passwort fehl und zählt nicht. Ein Fehlschlag antwortet immer gleich. Die Sperre gilt ebenso für „Passwort vergessen“ (E-42).
  - Sitzung: Ein zufälliges Token mit 256 Bit im Cookie `fm_sitzung` (HttpOnly, SameSite=Strict, Pfad `/api`, `Secure` hinter HTTPS über `FINANZMANAGER_COOKIE_SECURE`). Die Datenbank speichert nur seinen SHA-256. Die Sitzung endet nach 30 Minuten ohne Anfrage, spätestens 12 Stunden nach der Anmeldung, und mit der Abmeldung.
  - CSRF: Jede Sitzung hat ein eigenes Token; jede Anfrage, die etwas ändert, trägt es im Header `X-CSRF-Token`. Lesende Anfragen brauchen es nicht. Eine Prüfung des Origin-Headers entfällt, weil der Reverse Proxy des Testbetriebs den Host ohne Port weitergibt. Sitzung und CSRF hängen nicht an Host, Herkunft oder Adresse des Aufrufers.
  - Ohne Sitzung erreichbar sind nur Version, Lizenzen, der Stand der Sitzung, die Anmeldung, „Passwort vergessen“ (E-42) und die Einrichtung, solange es keinen Haushalt gibt. Die Einrichtung legt den ersten Benutzer an, als Verwalter, und meldet ihn an (E-41, E-53). Ab M9a ist ohne Sitzung auch die Annahme einer Einladung erreichbar.
  - Einmalcode der Einrichtung (E-50): Die Einrichtung verlangt den Code aus `FINANZMANAGER_EINMALCODE`. Er hat zwölf Zeichen aus 32 ohne 0, 1, I und O (60 Bit) in drei Gruppen zu vier; bei der Eingabe zählen Groß- und Kleinschreibung, Leerzeichen und Bindestriche nicht. Verglichen wird in konstanter Zeit. Ein falscher Code wird abgelehnt und verbraucht ihn nicht; eine Sperre nach Fehlversuchen gibt es nicht, weil Raten bei 60 Bit nicht lohnt. Fehlt der Code am Server oder hat er weniger als zwölf Zeichen, nimmt der Server keine Einrichtung an und verweist auf `install.sh`. Ist der Haushalt eingerichtet, lehnt der Server jede weitere Einrichtung ab, auch mit dem richtigen Code. Keine Antwort wiederholt eine abgelehnte Eingabe; Fehlermeldungen zur Form einer Anfrage nennen nur Feld und Grund.
  - Wer eine Buchung erfasst hat, hält `buchung.erfasst_von` fest (Kap. 4.4).
  - Einladung (M9a, E-51): Der Einladungscode hat das Format des Einmalcodes und wird wie dieser eingegeben und in konstanter Zeit geprüft. Ihn erzeugt der Server, wenn ein angemeldeter Verwalter einlädt; die Oberfläche zeigt ihn einmal. Er gilt einmal und 24 Stunden; der Verwalter kann die Einladung zurückziehen. Ein falscher Code antwortet immer gleich und verbraucht die Einladung nicht; eine Sperre nach Fehlversuchen gibt es nicht, wie beim Einmalcode. Der Code erscheint in keiner späteren Antwort und in keinem Protokoll. Der Einmalcode aus der `.env` bleibt allein für die Einrichtung. In der Oberfläche lädt der Verwalter auf der Seite „Haushalt“ ein; dort sieht jeder angemeldete Benutzer die Betriebsart und die aktiven Personen, der Verwalter außerdem die offenen Einladungen. Lädt er die zweite Person ein, wählt er dort die Betriebsart, mit beiden Antworten in Worten; bei `haushalt_getrennt` zeigt sie den Hinweis zur Grenze der Trennung (P-21). Angenommen wird über „Einladung annehmen“ auf der Seite der Anmeldung; danach zeigt die Oberfläche den Wiederherstellungsschlüssel wie nach der Einrichtung (E-42).
  - Mehrere Benutzer an einem Gerät sperren sich nicht gegenseitig; gezählt wird weiter je Benutzer und Gerät. Ein deaktivierter Benutzer antwortet bei der Anmeldung wie ein unbekannter Name.
- **Rechte (M9a, E-53, E-54):** Jede Akte hat einen Eigentümer und optionale Freigaben.
  - Betriebsarten: `einzel` mit einem Benutzer; `haushalt_gemeinsam`: alle Benutzer sehen und bearbeiten alle Akten; `haushalt_getrennt`: jeder sieht nur eigene und freigegebene Akten. Die Betriebsart wählt der Verwalter beim Einladen der zweiten Person; gewechselt wird nur von `haushalt_gemeinsam` nach `haushalt_getrennt` (P-22). Den Wechsel löst nur ein Verwalter aus; ein Wechsel aus `einzel` oder zurück nach `haushalt_gemeinsam` wird abgelehnt, und ist die Betriebsart schon gesetzt, ändert sich nichts. Freigaben lassen sich schon in `haushalt_gemeinsam` vergeben und wirken ab dem Wechsel; andere Freigaben entstehen beim Wechsel nicht. Das Audit-Log hält ihn fest (E-55). Ist nur noch ein Benutzer aktiv, gilt wieder `einzel`.
  - Verwalter: lädt ein, zieht Einladungen zurück, entfernt Benutzer, ernennt Verwalter, wechselt die Betriebsart. Mindestens einer bleibt. Er sieht keine fremden Akten; in `haushalt_getrennt` sieht er nur die Liste der Benutzer und die Einträge der Benutzerverwaltung im Audit-Log.
  - Stufen: „lesen“ erlaubt, Akte, Berechnung, Fristen, Verjährung, Ereignisse und Dokumente anzusehen, Dokumente herunterzuladen und Schreiben als Entwurf zu erzeugen, ohne sie abzulegen. „bearbeiten“ erlaubt zusätzlich, Ereignisse, Zahlungen, Bestandteile und Dokumente zu erfassen und zu entfernen, die Angaben zum Stand eines Dokuments zu ändern (E-60), Schreiben abzulegen und Zahlungen aus dem Import zuzuordnen. Nur der Eigentümer gibt frei, entzieht Freigaben, überträgt die Akte, löscht sie (E-45) und schließt sie als irrtümlich angelegt (E-46). Beim Übertragen wählt er seine eigene Stufe danach: keine, lesen oder bearbeiten.
  - Akten einer entfernten Person bleiben bei ihr und sind für niemanden sichtbar, außer über bestehende Freigaben; ein Verwalter kann sie ausdrücklich übertragen (P-23).
  - Importläufe und Gläubiger einer entfernten Person werden wie ihre Akten behandelt, in jeder Betriebsart (E-54, Entscheidung vom 14.12.2026). Einen Importlauf sieht, wer ihn angelegt hat, andere nur außerhalb von `haushalt_getrennt` und nur, solange er aktiv ist. Einen Gläubiger sieht, wer ihn angelegt hat, andere außerhalb von `haushalt_getrennt`, solange er aktiv ist; sonst nur, wer eine Akte mit ihm sieht. Ein unsichtbarer Lauf oder Gläubiger antwortet wie ein nicht vorhandener (404). Ändern darf einen Gläubiger, wer ihn angelegt hat, und außerhalb von `haushalt_getrennt` jeder, solange dieser Benutzer aktiv ist; wer ihn nur über eine Akte sieht, liest ihn nur (403 beim Ändern). Das ist eine Annahme bis zur Entscheidung (M9b). Die Übertragung durch einen Verwalter (P-23) gilt nur für Akten.
  - Vertreter (M9b, E-59) sind sichtbar und änderbar wie Gläubiger, mit derselben Annahme; zusätzlich macht ihn jede sichtbare Akte sichtbar, die ihn mit einem Aktenzeichen oder einem `vertreterwechsel` nennt. An eine Akte hängen kann ihn nur, wer ihn sieht. Aktenzeichen erfassen und löschen darf, wer die Akte bearbeiten darf, auch an einer als irrtümlich angelegt geschlossenen Akte (E-46 sperrt nur Ereignisse, Zahlungen und Bestandteile). Für Titel gilt dasselbe, dazu das Ändern ihrer Angaben.
  - Einträge am Gläubiger (M9b, E-57): Schriftverkehr und Dokumente am Gläubiger tragen als Eigentümer, wer sie angelegt hat. Er sieht sie immer; andere sehen sie nur außerhalb von `haushalt_getrennt`, nur, wenn sie den Gläubiger sehen, und nur, solange der Eigentümer nicht entfernt ist, wie bei Importläufen. Anlegen kann sie jeder, der den Gläubiger sieht, auch nur über eine Akte. Wer einen Eintrag sieht, darf ihn ändern und löschen und Belege anhängen oder entfernen, mit derselben Annahme wie bei Gläubigern. Ein gelöschter Eintrag nimmt seine Belege mit, nicht die Dokumente. Gelesen werden die Einträge über die Chronik des Gläubigers, eine POST-Anfrage ohne Zwischenspeicher; die Suche dort geht nur durch die Einträge am Gläubiger, nicht durch den Schriftverkehr seiner Akten. Für Wiedervorlagen am Gläubiger gelten Eigentümer, Sichtbarkeit, Anlegen, Ändern und Löschen ebenso, Belege haben sie nicht; gelesen werden sie mit ihrer Notiz über eine eigene Abfrage ohne Zwischenspeicher.
  - Wiedervorlagen an einer Akte (M9b, E-57) folgen deren Rechten: „lesen“ erlaubt, sie anzusehen, „bearbeiten“, sie anzulegen, zu ändern, zu erledigen und zu löschen. An einer als irrtümlich angelegt geschlossenen Akte sind sie wie Ereignisse gesperrt (E-46). Das ist eine Annahme bis zur Entscheidung (M9b).
  - In `haushalt_getrennt` außerdem: Zugeordnet wird nur an Akten mit „bearbeiten“. Das Dashboard zeigt nur sichtbare Akten; das Widget „Sicherung“ und der Hinweis bei ausbleibender Sicherung gelten für alle.
  - Jede Anfrage auf eine Akte, ein Dokument oder einen Beleg prüft die Stufe; eine fremde Akte antwortet wie eine nicht vorhandene (404). Reicht bei einer sichtbaren Akte die Stufe nicht, antwortet sie mit 403; Akten tragen in Liste und Ansicht die eigene Stufe, damit die Oberfläche nur anbietet, was erlaubt ist.
  - Grenze der Trennung (P-21): Die Datenbank ist nicht feldverschlüsselt. Die Trennung gilt in der Oberfläche, nicht gegen jemanden, der den Rechner verwaltet oder eine Sicherung öffnen kann. Die Oberfläche sagt das in `haushalt_getrennt`; Wortlaut entschieden am 15.12.2026: „Andere Personen sehen deine Akten in der Oberfläche nicht. Wer den Rechner verwaltet oder eine Sicherung öffnen kann, sieht alle Daten des Haushalts.“
  - Oberfläche: Die Akte bietet nur an, was die eigene Stufe erlaubt; wer nicht Eigentümer ist, liest dort seine Stufe. Der Eigentümer sieht an der Akte unter „Wer sieht diese Akte?“, wer sie in der Betriebsart des Haushalts sieht, in `haushalt_getrennt` mit dem Hinweis zur Grenze der Trennung. Dort gibt er frei, ändert und entzieht Freigaben und überträgt die Akte nach einer Rückfrage; seine eigene Stufe danach wählt er, Vorgabe ist „keine“. Auf der Seite „Haushalt“ entfernt ein Verwalter Personen nach einer Rückfrage, die die Folgen und den Hinweis zu älteren Sicherungen nennt (E-52), und stellt `haushalt_gemeinsam` auf `haushalt_getrennt` um; dafür bestätigt er ausdrücklich, dass es nicht zurückgeht. Dort überträgt er auch die Akten entfernter Personen nach einer Rückfrage; er sieht dabei nur Anmeldename und Anzahl, nicht die Akten. Texte für Benutzer, auch Meldungen der API, nennen keine Kürzel dieses Fachkonzepts (Vorgabe des Maintainers vom 14.12.2026).
- **Dokumente:** AES-256-GCM mit einem Haushaltsschlüssel (DEK).
  - Der DEK ist je Benutzer mit einem aus dessen Passwort abgeleiteten Schlüssel (Argon2id) umschlossen und zusätzlich mit dem Recovery-Key.
  - Ein Passwortwechsel umschließt nur neu (bis M9 den DEK, ab M9a den privaten Schlüssel des Benutzers).
  - Wer Passwort und Recovery-Key verliert, verliert die Dokumente. Mit mehreren Benutzern (M9a) gilt das für seinen Zugang; die Dokumente erreichen die anderen weiter.
  - Mehrere Benutzer (M9a, E-51): Jeder Benutzer hat ein Schlüsselpaar (X25519). Der private Schlüssel ist mit Passwort und eigenem Wiederherstellungsschlüssel umschlossen, wie im nächsten Punkt beschrieben. Den DEK hält jeder Benutzer als HPKE-Umschlag an seinen öffentlichen Schlüssel (RFC 9180, KEM X25519, KDF HKDF-SHA256, AEAD AES-256-GCM); die Zusatzdaten nennen Haushalt, Benutzer und Schlüsselversion. Bei der Anmeldung öffnet das Passwort den privaten Schlüssel und dieser den DEK. Bei einer Einladung umschließt der Server den DEK mit einem Schlüssel aus dem Einladungscode (Argon2id, eigenes Salz; Zusatzdaten nennen Haushalt und Einladung); bei der Annahme öffnet er ihn, stellt den DEK an den neuen Benutzer zu und löscht die Einladung. Es gibt einen DEK je Haushalt, auch in `haushalt_getrennt` (E-53).
  - Schlüsselwechsel (M9a, E-52): Beim Entfernen eines Benutzers entsteht ein neuer DEK mit der nächsten Schlüsselversion, zugestellt an jeden verbleibenden Benutzer als HPKE-Umschlag; Passwörter braucht der Server dafür nicht. Der alte DEK bleibt mit dem neuen umschlossen, bis alles neu verschlüsselt ist (`schluesselwechsel`). Neu verschlüsselt werden Dokumente (jedes erst vollständig unter einem Zwischennamen, dann umbenannt, wie beim Ablegen) und alle Datensätze mit dem DEK; der Lauf lässt sich fortsetzen, weil jedes Dokument und jeder Datensatz seine Schlüsselversion trägt. Weil der DEK nur in einer Anfrage eines angemeldeten Benutzers zur Verfügung steht, treibt die Oberfläche den Wechsel in Abschnitten an, mit Fortschrittsanzeige; bricht er ab, setzt ihn die nächste Anmeldung eines verbleibenden Benutzers fort. Die Anzeige steht über jeder Seite; antwortet ein Abschnitt mit einem Fehler, wartet sie auf einen neuen Versuch. Bei 503 sagt sie in eigenen Worten, dass die Dokumente nicht erreichbar sind und nichts geändert wurde, ohne Pfade. Ist der Wechsel fertig, meldet die Oberfläche die neue Sicherung wie nach einem neuen Passwort (E-44). Der Dienst `sicherung` bleibt ohne DEK. Dazu kommt ein neues Schlüsselpaar der Sicherung, weil die entfernte Person den alten privaten Schlüssel aus einer älteren Sicherung kennen kann. Ist alles neu verschlüsselt, legt die Anwendung einen Sicherungsauftrag an. Jede Sitzung trägt die Schlüsselversion ihres DEK; passt sie nicht zur aktuellen Version des Haushalts, etwa weil eine Anmeldung ihren Umschlag las, bevor das Entfernen festgeschrieben war, endet die Sitzung bei ihrer nächsten Anfrage mit 401, bevor etwas geschrieben wird. Eine laufende Anfrage sperrt die Zeile ihrer Sitzung; das Entfernen löscht die Sitzungen der anderen und wartet so, bis sie fertig ist. Das Entfernen prüft vor jeder Änderung, dass der DEK der Sitzung den privaten Schlüssel der Sicherung öffnet, also der aktuelle ist; sonst ändert es nichts (409). Sind Dokumente offen und fehlt die Ablage oder enthält sie keine einzige Dokumentdatei (etwa weil das Volume nicht eingebunden ist), bricht ein Abschnitt vor jeder Änderung mit 503 ab; die Meldung nennt keinen Pfad. Vor dem Entfernen zeigt die Oberfläche einen Hinweis; Wortlaut entschieden am 15.12.2026: „Ältere Sicherungen öffnet das bisherige Passwort dieser Person weiter, bis sie ablaufen. Wer an das Sicherungsziel kommt und dieses Passwort kennt, kann sie lesen. Vorher löschen lassen sie sich nur von Hand im Sicherungsziel.“
  - Umsetzung in M8 (E-42): Der DEK hat 256 Bit. Jeder Umschlag ist AES-256-GCM mit eigener Nonce (96 Bit); die Zusatzdaten nennen Art und Benutzer, sodass ein Umschlag weder für einen anderen Benutzer noch für die andere Art gilt. Den Schlüssel eines Umschlags leitet Argon2id aus Passwort oder Recovery-Key ab, mit den Parametern des Passwort-Hashes und eigenem Salz (128 Bit); Salz und Parameter stehen beim Umschlag. Ändern sich die Parameter, wird bei der nächsten Anmeldung neu umschlossen.
  - Recovery-Key (in der Oberfläche „Wiederherstellungsschlüssel“): 160 Bit Zufall, Base32 nach RFC 4648 in acht Gruppen zu vier Zeichen. Bei der Eingabe zählen Groß- und Kleinschreibung, Leerzeichen und Bindestriche nicht; 0, 1 und 8 gelten als O, I und B. Gespeichert wird nur der mit ihm umschlossene DEK, nie der Schlüssel selbst; angezeigt wird er nur einmal.
  - Während einer Sitzung steht der DEK in der Datenbank nur umschlossen mit einem Schlüssel, den HKDF-SHA256 aus dem Sitzungstoken ableitet; das Token kennt nur der Browser. Endet die Sitzung, ist auch dieser Umschlag weg.
  - Ablage der Dokumente (M8, E-43): je Dokument eine Datei, benannt nach seiner ID, in dem Verzeichnis aus `FINANZMANAGER_DOKUMENTE` (im Testbetrieb das Volume `dokumente`); Rechte nur für die Anwendung (Verzeichnis 700, Datei 600). Ohne dieses Verzeichnis lehnt die Anwendung Dokumente ab. Die Datei enthält Nonce (96 Bit), Geheimtext und Tag von AES-256-GCM mit dem DEK; die Zusatzdaten nennen ID und Schlüsselversion des Dokuments, sodass eine Datei nicht als ein anderes Dokument gilt. Geschrieben wird erst vollständig unter einem Zwischennamen, dann umbenannt. Beim Lesen prüft die Anwendung Tag, Größe und SHA-256; weicht etwas ab, gilt das Dokument als beschädigt. Beim Löschen verschwindet erst die Zeile, dann die Datei. Die Schlüsselversion ist bis M9 immer 1; ab M9a ändert sie der Schlüsselwechsel (E-52).
  - Kleine Datensätze in der Datenbank (M8, E-47), derzeit nur der gemerkte Absender der Schreiben: Nonce (96 Bit), Geheimtext und Tag von AES-256-GCM mit dem DEK in einer Spalte. Die Zusatzdaten nennen Art, Benutzer und Schlüsselversion; in eine andere Zeile kopiert, lässt sich der Inhalt nicht öffnen. Lässt er sich nicht öffnen, gilt er als nicht gespeichert.
- **Verschlüsselte Texte (M9b, E-62):** Langtexte, Rechtsgrund und Bezeichnung eines Dokuments stehen wie der gemerkte Absender als Nonce, Geheimtext und Tag von AES-256-GCM mit dem DEK in der Datenbank, mit der Schlüsselversion. Die Zusatzdaten nennen Tabelle, Spalte, Zeile und Schlüsselversion, sodass ein Text in einer anderen Zeile oder Spalte nicht aufgeht. Lässt er sich nicht öffnen, zeigt die Oberfläche „nicht lesbar“, statt die Seite abzubrechen. Jedes Modul meldet seine verschlüsselten Spalten beim Kern an; Schlüsselwechsel und Stichprobe der Wiederherstellung (bis zu 5 Texte zusätzlich) gehen diese Liste durch, auch für `absender`. Suche nur im Speicher während der Anfrage, Suchbegriffe im Rumpf einer POST-Anfrage. Umsetzung (M9b): Das Register liegt in `app/kern/texte`. Je Zeile gibt es eine Schlüsselversion für alle ihre Texte; wer einen Text der Zeile schreibt, schreibt alle Texte der Zeile mit der aktuellen Version neu. Der Schlüsselwechsel verschlüsselt die Texte in Abschnitten (bis zu 200 Zeilen je Tabelle) vor den Dokumenten; sein Stand nennt die offenen Zeilen, und er endet erst, wenn auch sie neu verschlüsselt sind. Ein Text, der sich mit dem alten DEK nicht öffnen lässt, bleibt, wie er ist, und bekommt die neue Version, wie ein beschädigtes Dokument. Den gemerkten Absender aus der Zeit vor E-62 tragen bestehende Zeilen und ältere Sicherungen mit Zusatzdaten ohne Spalte (`verbindlichkeiten/absender/<Benutzer>/<Version>`); dieses Format bleibt lesbar, auch in der Stichprobe, und kommt beim nächsten Merken oder Schlüsselwechsel ins neue Format. Die Wiederherstellung läuft im Dienst `werkzeug` ohne die Anwendung; damit die Stichprobe die Texte der Module kennt, nennt jedes Modul in `pyproject.toml` unter `finanzmanager.module` das Python-Modul mit seinen Anmeldungen, und der Kern lädt diese Einträge über die Paketmetadaten, ohne ein Modul zu importieren. Ein Test prüft, dass jedes Modul dort steht. Die Akte meldet Rechtsgrund, Notiz und Einschätzung an. Leer ist `NULL`, auch ein Text nur aus Leerraum; die Längen zählen Zeichen, nicht Byte. Gespeichert werden immer alle drei zusammen; ein unveränderter Text, der schon die aktuelle Schlüsselversion trägt, behält sein Chiffrat, sodass das Audit-Log nur die Felder nennt, die sich geändert haben. Ein Text, der sich nicht öffnen lässt, wird beim nächsten Speichern durch das ersetzt, was im Feld steht; die Oberfläche sagt das vorher. Gelesen werden die Texte über eine eigene Abfrage der Akte, nicht in der Aktenliste, und die Antwort landet in keinem Zwischenspeicher. Der Gläubiger meldet seine Notiz an; gelesen wird sie mit den übrigen Angaben über die Abfrage des einzelnen Gläubigers, nicht in der Liste der Gläubiger, ebenfalls ohne Zwischenspeicher. Eine Tabelle kann bei ihrer Anmeldung einen Nachtrag nennen: Altbestand, den eine Migration ohne DEK nicht verschlüsseln konnte, verschlüsselt der Kern dann bei jedem Zugang mit dem DEK in derselben Transaktion, für den Benutzer, der sich anmeldet; trägt der Zugang nicht die aktuelle Schlüsselversion, bleibt es für den nächsten. Bisher nutzt das nur der Gläubiger für seine freien Felder (Kap. 4.5). Das Ereignis meldet den Text des Schriftverkehrs an (Migration 0030). Gelesen wird er nur über die Chronik der Akte oder, am Gläubiger, über dessen Chronik (Migration 0031), je eine POST-Anfrage, deren Antwort in keinem Zwischenspeicher landet; die Tabelle der Ereignisse an der Akte nennt den Schriftverkehr ohne Text, damit sich Belege anhängen lassen. Die Suche entschlüsselt die Texte der Akte im Speicher; jedes Wort muss in Text oder Art stehen, ohne Rücksicht auf Groß- und Kleinschreibung. Andere Ereignisse haben keinen Text und passen zu keiner Suche. Ein unveränderter Text, der schon die aktuelle Schlüsselversion trägt, behält beim Ändern sein Chiffrat. Damit der Schlüsselwechsel auch die Texte einer als irrtümlich angelegt geschlossenen Akte neu verschlüsseln kann, lässt die Sperre dieser Akten (E-46) an einem Ereignis eine Änderung zu, die nur Text und Schlüsselversion betrifft; Erfassen, Ändern und Löschen bleiben gesperrt. Die Zuordnungen eines Dokuments (`akte_dokument`, `glaeubiger_dokument`) melden seine Bezeichnung an (Migration 0033). Weil ihr Primärschlüssel aus zwei Spalten besteht, nennt die Anmeldung statt seiner eine eindeutige Spalte, die die Zeile kennzeichnet, hier das Dokument; der Kern nimmt bei einer Anmeldung nur einen einspaltigen Primärschlüssel oder eine solche Spalte an. Gelesen wird die Bezeichnung mit der Liste der Dokumente der Akte oder des Gläubigers, deren Antwort in keinem Zwischenspeicher landet; ein unveränderter Text, der schon die aktuelle Schlüsselversion trägt, behält beim Ändern sein Chiffrat.
- **Datenbank:** Bis auf die verschlüsselten Texte (E-62) nicht feldverschlüsselt. Geschützt wird sie über Systemverschlüsselung (BitLocker, FileVault, LUKS). Der Installer prüft das und warnt, wenn sie fehlt.
- **Datenbankrollen (E-19):**
  - Die Eigentümerrolle besitzt die Tabellen und führt nur die Migrationen aus.
  - Die Anwendung verbindet sich mit der Laufzeitrolle. Sie darf auf `buchung`, `posting` und `konto_sperre` (Kap. 4.4) nur lesen und einfügen, also kein UPDATE, DELETE oder TRUNCATE, und kann keine Trigger abschalten. Ein Konto löscht sie nur ohne Postings und Sperre (E-45).
  - Die Rollen legt ein eigenes Bootstrap-Skript an, nicht die Migration, weil Rollen für den ganzen Datenbank-Cluster gelten. CI, Tests und Installer nutzen dasselbe Skript.
  - Die Tests laufen als Laufzeitrolle; ein Test weist nach, dass sie Trigger nicht abschalten kann.
  - Das schützt gegen eigenen Code, auch KI-generierten, der Buchungen ändern will. Gegen den Superuser der Datenbank schützt es nicht und soll es nicht.
- **Backups:** Täglich, bestehend aus Datenbank-Dump und Dokumenten, verschlüsselt. Das Ziel ist frei wählbar (externe Platte, NAS). Der Installer führt eine Wiederherstellungsprobe durch. Umsetzung in M8 (E-44):
  - Datei: ein tar-Archiv mit Kopf (`kopf.json`), Dump der Datenbank (`pg_dump`, Custom-Format) und den Dokumentdateien aus der Ablage, unverändert. Name `finanzmanager-<Zeitpunkt in UTC>.sicherung`, Rechte 600. Der Kopf ist Klartext ohne personenbezogene Daten: Format, Zeitpunkt, Stand der Migrationen, Haushalt, Zahl der Dokumente und die Schlüssel unten. Die Zeilen von `sitzung`, `sicherungsauftrag`, `sicherungsstand`, `geraetesperre`, `fehlversuch` und `einladung` werden nicht gesichert; `einladung` nicht, weil sonst ein einmal gesehener Code auch nach seinem Ablauf den Umschlag in einer älteren Sicherung öffnete (E-51).
  - Schlüssel: Jeder Haushalt hat ein Schlüsselpaar für HPKE nach RFC 9180 (X25519, HKDF-SHA256, AES-256-GCM), angelegt bei der Anmeldung (`sicherungsschluessel`, Kap. 4.5). Der öffentliche Schlüssel verschlüsselt den Dump; so entsteht eine Sicherung auch ohne Anmeldung, etwa die tägliche ab M9. Der private Schlüssel ist mit dem DEK umschlossen. Der Kopf trägt ihn und die Umschläge des DEK zum Zeitpunkt der Sicherung; der Dump ist an den SHA-256 des Kopfs gebunden. Die Dokumente sind schon mit dem DEK verschlüsselt.
  - Geöffnet wird eine Sicherung mit dem Passwort oder dem Wiederherstellungsschlüssel, die zum Zeitpunkt der Sicherung galten. Nach jedem neuen Passwort, jedem Zurücksetzen über „Passwort vergessen“ und jedem neu bestätigten Wiederherstellungsschlüssel, auch dem ersten nach der Einrichtung, entsteht deshalb sofort eine neue Sicherung.
  - Mehrere Benutzer (M9a, E-56): Der Kopf trägt für jeden aktiven Benutzer die Umschläge seines privaten Schlüssels und den HPKE-Umschlag des DEK, dazu wie bisher den privaten Schlüssel der Sicherung, umschlossen mit dem DEK. Geöffnet wird so: Passwort oder Wiederherstellungsschlüssel → privater Schlüssel des Benutzers → DEK → privater Schlüssel der Sicherung. Jeder Benutzer öffnet mit seinem damaligen Passwort oder Wiederherstellungsschlüssel die ganze Sicherung, auch die Akten der anderen (P-25). Das Format des Kopfs bekommt eine neue Nummer (Version 2); die Wiederherstellung öffnet beide Formate. In Version 2 nennt jeder Umschlag seinen Inhalt, so trägt eine Sicherung zwischen Update und erster Anmeldung noch die Umschläge des DEK. Eine sofortige Sicherung entsteht auch nach der Annahme einer Einladung und nach einem beendeten Schlüsselwechsel. Läuft während der Sicherung ein Schlüsselwechsel, trägt sie beide Schlüsselversionen.
  - Sicherungsdienst (Variante C): Die Anfrage, die Passwort oder Wiederherstellungsschlüssel ändert, legt in derselben Transaktion einen Auftrag an (`sicherungsauftrag`, Kap. 4.5); scheitert die Änderung, gibt es keinen Auftrag. Der Dienst `sicherung` läuft dauerhaft im selben Image wie das Backend, mit der Eigentümerrolle und Zugriff auf Ablage und Ziel. Er wartet mit `LISTEN` auf neue Aufträge, sieht spätestens nach einer Minute auch ohne Meldung nach, übernimmt alle offenen Aufträge auf einmal und erledigt sie mit einer Sicherung. Aufträge, die beim Start noch `laeuft` zeigen, meldet er als gescheitert. Die Oberfläche fragt den Stand des Auftrags ab und zeigt „Der Finanzmanager legt jetzt eine neue Sicherung an.“, dann den Namen der neuen Sicherung. Scheitert sie oder bleibt sie länger als zwei Minuten aus, rät sie zu `./sichern.sh` (unter Windows `sichern.ps1`). Bei allen drei Meldungen steht der Hinweis „Ältere Sicherungen öffnen nur das damalige Passwort oder der damalige Wiederherstellungsschlüssel.“ Die Laufzeitrolle bekommt keine weiteren Rechte (E-19) und keinen Zugriff auf das Ziel.
  - Tägliche Sicherung (M9): Derselbe Dienst sichert täglich zu einer einstellbaren Uhrzeit in der Zeitzone der Installation (`FINANZMANAGER_SICHERUNG_UHRZEIT`, Vorgabe 3:30 Uhr, außerhalb der Stunde, in der die Uhren umgestellt werden). Fällig ist sie, solange das Ziel seit dem letzten Termin keine Sicherung enthält, gleich aus welchem Anlass diese entstand; war der Rechner zum Termin aus, holt der Dienst sie beim Start nach. Scheitert sie, etwa weil das Ziel nicht erreichbar ist, folgt der nächste Versuch frühestens nach einer Stunde. Ein Termin in der Stunde, die bei der Umstellung auf Sommerzeit ausfällt, gilt eine Stunde später; einer in der doppelten Stunde im Herbst beim ersten Mal.
  - Ziel (M9): ein Verzeichnis, frei wählbar, etwa auf einer externen Platte oder einem NAS. Dienst `sicherung` und Sichern auf Abruf schreiben in dasselbe Ziel; im Testbetrieb ist es der Ordner aus `FINANZMANAGER_SICHERUNGSZIEL` (Vorgabe `./sicherungen`). `install.sh` legt ein fehlendes Ziel an, damit es dem Benutzer gehört; `ausprobieren` nur die Vorgabe `./sicherungen`. Ein anderes fehlendes Ziel lehnt `ausprobieren` ab, bevor es etwas ändert, mit der Meldung „Ziel fehlt: Ist die Platte oder das NAS eingehängt?“ (Entscheidung vom 10.12.2026).
  - Markierung des Ziels (M9): Haben `install.sh` oder `ausprobieren` das Ziel angelegt oder geprüft, legen sie darin die Datei `finanzmanager-sicherungsziel.txt` an, einen festen Hinweis ohne personenbezogene Daten; eine vorhandene bleibt. Ein vorhandenes Ziel ohne Markierung markieren beide erst nach der Prüfung auf einen nicht eingehängten Einhängepunkt (Linux: unter `/mnt`, `/media` und `/run/media`; macOS: unter `/Volumes`; gemeinsam in `installer/gemeinsam/sicherungsziel.sh`). Unter Windows prüft `ausprobieren.ps1` nur, ob Laufwerk und Ziel vorhanden sind. Bestehende Installationen bekommen sie beim nächsten Start eines der beiden Skripte. Der Dienst `sicherung` (täglich und auf Auftrag) und `sichern.sh`/`sichern.ps1` schreiben nur in ein Ziel mit Markierung und legen weder Ziel noch Markierung selbst an. Fehlt sie, ist die Platte oder das NAS nicht eingehängt, und das Ziel wäre ein leerer Ordner auf der Systemplatte, oder das Ziel ist falsch gewählt: keine Sicherung, sondern die Meldung „Ziel nicht eingehängt oder falsch gewählt“. Der Dienst läuft weiter; ein Auftrag scheitert, die tägliche Sicherung folgt wie nach anderen Fehlschlägen frühestens nach einer Stunde erneut. Ein Update bricht dann in Schritt 2 ab, bevor es etwas ändert.
  - Stand der Sicherung (M9): Nach jedem Versuch, täglich, auf Auftrag oder mit `sichern.sh`, hält der Finanzmanager Zeitpunkt und Ergebnis in `sicherungsstand` fest (eine Zeile je Haushalt; Ergebnis `erfolg`, `ziel_ohne_markierung` oder `fehlgeschlagen`; ohne Inhalte, Pfade und Fehlertexte). Es schreibt nur die Eigentümerrolle; die Laufzeitrolle darf die Tabelle nur lesen (E-19), und das Backend bekommt keinen Zugriff auf das Ziel. Das Dashboard zeigt im Widget „Sicherung“ des Kerns den Zeitpunkt der letzten Sicherung (Kap. 10). Es warnt, wenn der letzte Versuch gescheitert ist, mit dem Grund in Worten („Ziel nicht eingehängt oder falsch gewählt“ oder „Sicherung gescheitert“), wenn die letzte Sicherung älter als 36 Stunden ist oder wenn es noch keine gibt. Die Grenze von 36 Stunden ist fest und nicht einstellbar. Bei einer Warnung steht zusätzlich über allen Seiten ein Hinweis mit dem Grund, der Zeit der letzten Sicherung und dem Rat zu `./sichern.sh` (unter Windows `sichern.ps1`). Er lässt sich nicht schließen und verschwindet mit der nächsten erfolgreichen Sicherung; die Oberfläche fragt den Stand bei jedem Seitenwechsel und jede Minute neu ab. Ein Versuch, den das Beenden des Dienstes abbricht, zählt nicht. Bricht `sichern.sh` schon vor dem Start des Werkzeugs ab, weil im Ziel die Markierung fehlt, erreicht es die Datenbank nicht und vermerkt nichts; die Meldung steht dann im Terminal, und der nächste Versuch des Dienstes vermerkt den Grund. Wiederherstellen: Die Sicherung enthält `sicherungsstand` nicht. Nach bestandenem Prüflauf übernimmt die Prüfdatenbank den Stand des laufenden Bestands für denselben Haushalt, denn die Sicherungen im Ziel sind dieselben geblieben; ein alter Stand aus der Zeit der Sicherung kommt nicht zurück. Kennt der laufende Bestand keinen Stand für diesen Haushalt, etwa nach einer Neuinstallation, warnt die Oberfläche, dass es noch keine Sicherung gibt, bis die nächste gelingt. Die Wiederherstellungsprobe ändert den Stand nicht.
  - Testbetrieb und Installation: `ausprobieren` baut aus dem Quellcode. Steht `FINANZMANAGER_BACKEND_BILD` oder `FINANZMANAGER_FRONTEND_BILD` mit einem Wert in der Umgebung oder der `.env`, ist das eine Installation mit Images einer veröffentlichten Fassung; `ausprobieren` bricht dann ab, bevor es etwas ändert, und verweist auf `install.sh`.
  - Zusammenhang: Kopf, Liste der Dokumente und Dump stammen aus demselben Snapshot der Datenbank; solange die Sicherung läuft, entsteht und verschwindet kein Dokument.
  - Wiederherstellen: Die Sicherung wird zuerst in eine Prüfdatenbank eingespielt, als Eigentümerrolle in einer Transaktion, und auf den neuesten Stand migriert; eine Sicherung einer neueren Version lehnt das Programm ab. Der vollständige Dump legt Trigger und Fremdschlüssel erst nach den Daten an; keiner der Trigger auf `buchung`, `posting` und `konto_sperre` greift, `erfasst_am` und `erfasst_txid` bleiben erhalten. Danach folgt ein Prüflauf: Invarianten des Buchungskerns, Haushalt und Sicherungsschlüssel wie im Kopf, Abgleich Dokumente ↔ Dateien (zu jeder Zeile genau eine Datei passender Größe, keine Datei ohne Zeile), Stichprobe von bis zu 5 Dokumenten, die mit dem DEK entschlüsselt werden (Tag, Größe, SHA-256). Scheitert eine Prüfung, wird nicht umgeschaltet; der laufende Bestand bleibt unverändert. Sonst werden Datenbank und Dateien getauscht; alle Sitzungen enden.
  - Benutzer nach einer Wiederherstellung (M9a, E-56): Die Benutzer kommen im Stand der Sicherung zurück. Der Prüflauf vergleicht sie mit dem laufenden Bestand; kommen entfernte Benutzer zurück, nennt `wiederherstellen.sh` (unter Windows `wiederherstellen.ps1`) ihre Anmeldenamen und fragt vor dem Umschalten nach. Umgeschaltet wird nur auf die Antwort „ja“; ohne Terminal ist die Antwort die nächste Zeile der Standardeingabe nach dem Passwort, ohne Antwort bleibt der Finanzmanager unverändert. Die Namen stehen nur in dieser Rückfrage im Terminal, nie in einem Protokoll; die Probe (`--nur-pruefen`) nennt nur ihre Zahl. Danach zeigt die Oberfläche dem Verwalter einen Hinweis, sie erneut zu entfernen oder ausdrücklich zu behalten; das Entfernen löst wieder den Schlüsselwechsel aus. Wortlaut entschieden am 15.12.2026: Der Hinweis endet mit „Bitte entferne sie auf der Seite Haushalt erneut oder behalte sie dort ausdrücklich.“, „Haushalt“ als Link auf die Seite; auf der Seite „Haushalt“ steht beim Namen „ – nach einer Wiederherstellung zurück, bitte entfernen oder behalten“. Die Rückfrage in `wiederherstellen.sh` und `wiederherstellen.ps1` bleibt unverändert. Der Hinweis steht über allen Seiten, lässt sich nicht schließen und markiert die Personen auf der Seite „Haushalt“, bis sie erneut entfernt sind oder der Verwalter sie behält; andere Benutzer sehen ihn nicht. **Behalten** (Entscheidung vom 15.12.2026): Auf der Seite „Haushalt“ hat jede zurückgekehrte Person beim Verwalter den Knopf „Behalten“. Die Rückfrage lautet „<Anmeldename> behalten?“ mit dem Text „Die Person kann sich weiter mit ihrem Passwort aus der Zeit der Sicherung anmelden und sieht wieder, was sie vor dem Entfernen sehen durfte. Der Hinweis zur Wiederherstellung verschwindet.“ und den Knöpfen „Behalten“ und „Abbrechen“. Behalten darf nur ein Verwalter (sonst 403) und nur eine Person, die eine Wiederherstellung tatsächlich zurückgebracht hat (sonst 409). Es setzt an der Person `behalten_am`; das Audit-Log hält das über den Trigger fest, mit dem Feldnamen, ohne Wert (E-55). Als zurückgekehrt gilt eine aktive Person mit einem Eintrag `wiederherstellen`, der jünger ist als ihr `behalten_am`; ist `behalten_am` leer, genügt der Eintrag. Ein Schalter allein genügte nicht: Eine Wiederherstellung bringt `benutzer` im Stand der Sicherung zurück, mit dem Zeitpunkt, der damals galt, und schreibt danach ihren eigenen, jüngeren Eintrag. Bringt eine spätere Wiederherstellung die Person nach einem erneuten Entfernen wieder zurück, erscheint der Hinweis deshalb wieder. Ebenso, wenn eine Wiederherstellung den Stand von vor dem Behalten zurückbringt: Mit ihm kehrt auch die offene Entscheidung zurück. `--nur-schluessel` gilt für den Wiederherstellungsschlüssel jedes Benutzers der Sicherung; die Probe im Installer bleibt beim Benutzer, der den Haushalt eingerichtet hat. Der Prüflauf vergleicht außerdem die Umschläge aller aktiven Benutzer in der Prüfdatenbank mit denen im Kopf: dieselben Umschläge für Passwort und Wiederherstellungsschlüssel, für jeden einen Umschlag seines Passworts, dieselben Umschläge des DEK, und wer schon ein Schlüsselpaar hat, hat einen Umschlag des DEK der neuesten Schlüsselversion. Die Wiederherstellung trägt danach einen eigenen Eintrag ins Audit-Log ein: für den Haushalt und für jede zurückgekehrte Person, mit dem Benutzer, dessen Passwort oder Wiederherstellungsschlüssel die Sicherung geöffnet hat. Sie schreibt ihn vor dem Umschalten in die Prüfdatenbank, in derselben Transaktion, in der sie `sicherungsstand` aus dem laufenden Bestand übernimmt; nach dem Umschalten steht er im Bestand. Aus diesen Einträgen weiß die Oberfläche, wer zurückgekehrt ist.
  - Wiederherstellungsprobe (M9, `wiederherstellen.sh --nur-pruefen`): dieselben Schritte bis zum Prüflauf, danach werden Prüfdatenbank und ausgepackte Dateien auch bei bestandener Prüfung gelöscht. Sie schaltet nie um; Anwendung und Sitzungen laufen weiter. Ohne Datei prüft sie die jüngste Sicherung im Ziel. Mit `--nur-schluessel` (unter Windows `-NurSchluessel`) öffnet nur der Wiederherstellungsschlüssel die Sicherung, nicht das Passwort; so beweist die Wiederherstellungsprobe des Installers (Kap. 11.2, Schritt 7), dass der aufgeschriebene Schlüssel taugt. Öffnet das eingegebene Geheimnis die Sicherung nicht, endet das Skript mit Exit-Code 3, jeder andere Fehlschlag mit einem anderen; so unterscheidet der Installer einen falschen Schlüssel von einem Defekt der Sicherung.
  - Aufbewahrung: 7 tägliche und 4 wöchentliche Sicherungen. Behalten wird je Tag die jüngste Sicherung der 7 jüngsten Tage mit Sicherung und je Kalenderwoche (ISO 8601) die jüngste der 4 jüngsten Wochen mit Sicherung, in der Zeitzone der Installation. Ältere löscht die nächste Sicherung. Ausgenommen ist die Sicherung von vor dem Update (Kap. 11.2, „Ablauf eines Updates“): Das Update schreibt ihren Dateinamen in `finanzmanager-vor-update.txt` im Ziel der Sicherungen, und die Aufbewahrung behält sie, bis ein neueres Update eine neue solche Sicherung kennzeichnet; danach gilt für sie die Regel wie für jede andere. Die Datei nennt nur den Dateinamen. Ein Update, das das Update-Skript einer älteren Fassung ohne diese Kennzeichnung startet (v0.1.0a1), kennzeichnet das `install.sh` der neuen Fassung, bevor es die Container startet. Das gilt für den Dienst `sicherung` und für `sichern.sh` und `sichern.ps1`, die dieselbe Aufbewahrung im Backend-Image anwenden.
  - `pg_dump` und `pg_restore` haben mindestens die Hauptversion des Servers. Im Backend-Image kommen sie aus dem offiziellen PostgreSQL-Image.
- **Protokolle:** Keine personenbezogenen Inhalte, also keine Namen, IBANs oder Aktenzeichen. Pfad und Query einer Anfrage stehen in den Zugriffsprotokollen; sie tragen deshalb nur UUIDs, Stichtage, Schalter und feste Auswahlwerte, nie Namen, Aktenzeichen, IBANs, Beträge, Dateinamen oder Suchbegriffe. Den Namen eines hochgeladenen Dokuments trägt der Header `X-Dateiname`, kodiert nach RFC 8187.
- **Audit-Log (M9a, E-55):** Nur anhängend. Es hält fest, wer wann welche Entität mit welcher Aktion geändert hat, mit den Namen der geänderten Felder, ohne Werte. Es entsteht per Trigger (Kap. 4.5). Protokolliert werden Änderungen an Akten und allem, was zu ihnen gehört, an Gläubigern, Importen, Freigaben, Benutzern, Verwaltern, Betriebsart, Passwörtern und Wiederherstellungsschlüsseln (nur „geändert“), Einladungen und Schlüsselwechseln. Lesende Zugriffe und Anmeldungen nicht (P-24). Migrationen und Wiederherstellung laufen als Eigentümerrolle und erzeugen keine Einträge über die Trigger; die Wiederherstellung schreibt nur ihren eigenen Eintrag (siehe „Benutzer nach einer Wiederherstellung“). Sichtbar ist es in `haushalt_gemeinsam` für alle; in `haushalt_getrennt` sieht jeder die Einträge zu Entitäten, die er sehen darf, der Verwalter zusätzlich die Benutzerverwaltung. Es wird unbegrenzt aufbewahrt und ist in der Sicherung enthalten (P-24).
- **Sprachmodelle (M9c, E-64):** Ein MCP-Server, erreichbar nur lokal (stdio oder `127.0.0.1`), später optional im Heimnetz über den Dienst `https`, nie aus dem Internet. Zugang je Benutzer ausdrücklich freizuschalten und widerruflich, mit eigenem Schlüsselumschlag, unter Eigentümer und Freigaben; jeder Zugriff steht im Audit-Log. Lesen, Berechnung abfragen und Schreiben entwerfen; Änderungen nur als Vorschlag, der erst durch Bestätigung in der Oberfläche wirkt. Inhalte Dritter tragen in den Antworten die Kennzeichnung als nicht vertrauenswürdige Daten. Keine Schlüssel von KI-Anbietern im Finanzmanager.
- **AGPL § 13:** Die Fußzeile verlinkt auf den Quellcode der laufenden Version und auf die Lizenzhinweise der verwendeten Fremdkomponenten.

### 11.2 Installer

**Testbetrieb (vor M9, Entscheidung vom 07.12.2026):** `docker-compose.yml` startet PostgreSQL 18, Backend, Gotenberg (Kap. 9) und Oberfläche mit einem Befehl (`ausprobieren.sh`, unter Windows `ausprobieren.ps1`); die Skripte erzeugen beim ersten Start eine `.env` mit zufälligen Passwörtern und dem Einmalcode für die Einrichtung (E-50) und zeigen den Code am Ende im Terminal an. Ein einmaliger Dienst legt bei jedem Start Rollen und Datenbank an (wiederholbar) und migriert; nur er kennt das Passwort des Superusers, das Backend arbeitet mit der Laufzeitrolle (E-19). Erreichbar ist nur die Oberfläche, an `127.0.0.1`; sie leitet `/api` an das Backend im internen Netz weiter. Im Heimnetz-Betrieb (E-49) kommt der Dienst `https` dazu; `ausprobieren` läuft nur an `127.0.0.1` und bricht ab, wenn das Profil `heimnetz` eingetragen ist. Die Images werden lokal aus dem Quellcode gebaut und nicht veröffentlicht; Gotenberg kommt als fertiges Image mit festem Digest und erreicht nur das Backend. Mit M9 kamen `THIRD-PARTY-LICENSES` in den Images (Kap. 11.3) und die Installer unten dazu; der Testbetrieb bleibt der Weg, den Finanzmanager aus dem Quellcode auszuprobieren, und das Update (unten) stellt ihn auf eine veröffentlichte Fassung um. Mit Anmeldung (Kap. 11.1): Beim ersten Aufruf legt die Oberfläche mit dem Einmalcode zusammen mit dem Haushalt den ersten Benutzer an und zeigt den Recovery-Key; seine Sicherung bestätigt der Benutzer durch erneute Eingabe (E-42). Der Dienst `sicherung` sichert täglich und nach jeder Änderung an Passwort oder Wiederherstellungsschlüssel in das Ziel aus `FINANZMANAGER_SICHERUNGSZIEL` (Vorgabe `./sicherungen`); `ausprobieren.sh` legt die Vorgabe `./sicherungen` vor dem Start an, wenn sie fehlt, damit sie dem Benutzer gehört. Auf Abruf gesichert wird mit `sichern.sh` (unter Windows `sichern.ps1`), wiederhergestellt mit `wiederherstellen.sh` (`wiederherstellen.ps1`); das Skript hält Backend, Oberfläche und Sicherungsdienst dabei an. Beide Skripte laufen im Dienst `werkzeug`, der nur auf Abruf startet. Die CI prüft Sichern, Wiederherstellen, den Sicherungsdienst und das Nachholen der täglichen Sicherung in diesem Aufbau, mit einem gewählten Ziel außerhalb des Repositorys (E-44).

| System | Form | Voraussetzung |
|---|---|---|
| Linux | `installer/linux/install.sh` | Docker Engine mit Compose-Plugin; wird geprüft. Fehlt etwas oder darf der Benutzer Docker nicht verwenden, nennt der Installer die offizielle Anleitung und hört auf. Er richtet keine fremden Paketquellen ein und installiert nichts (Entscheidung vom 09.12.2026) |
| macOS | `installer/macos/install.sh` | Docker Desktop oder OrbStack; wird geprüft. Fehlt beides, bietet der Installer an, die Downloadseite zu öffnen, und hört auf; installiert wird nichts |
| Windows | `installer/windows/install.ps1` (PowerShell) | Docker Desktop mit WSL2 und Linux-Containern; wird nur geprüft, installiert wird nichts. Fehlen Virtualisierung, WSL2 oder Docker Desktop, nennt der Installer die fehlenden Schritte. Die Systemverschlüsselung prüft er über BitLocker (unter Windows Home: Geräteverschlüsselung). Ein Ziel der Sicherungen als UNC-Pfad (`\\Server\Freigabe`) lehnt er ab; ein Netzlaufwerk mit Buchstaben geht (Entscheidung vom 13.12.2026). Erreichbar nur an `127.0.0.1`; Heimnetz-Betrieb unter Windows ist offen (T-05) |

**Ablauf der Installation** (Linux und macOS gemeinsam in `installer/gemeinsam/installieren.sh`, Windows in `installer/windows/`; die Skripte geben die Schritte mit diesen Nummern aus):
1. Voraussetzungen prüfen (Tabelle oben).
2. Geheimnisse erzeugen: `.env` mit zufälligen Passwörtern und dem Einmalcode für die Einrichtung (E-50), nur für den Benutzer lesbar. Eine vorhandene `.env`, etwa aus dem Testbetrieb, bleibt samt Daten und bekommt nur einen Einmalcode, wenn ihr einer fehlt.
3. Sicherung festlegen: Ziel und Uhrzeit der täglichen Sicherung; der Installer legt ein fehlendes Ziel an oder prüft ein vorhandenes und markiert es (Kap. 11.1, „Ziel“ und „Markierung des Ziels“).
4. Erreichbarkeit festlegen: nur dieser Rechner (`127.0.0.1`, Vorgabe) oder Heimnetz über HTTPS (E-49, unten); unter Windows nur dieser Rechner.
5. Container starten: Liegt eine `bilder.env` bei, wie im Archiv einer veröffentlichten Fassung, kommen die Images über ihren Digest aus der GitHub Container Registry (`ghcr.io`); sonst, oder mit `--aus-quellcode`, baut der Installer sie aus dem Quellcode. Der Dienst `einrichtung` legt Rollen und Datenbank an und migriert.
6. Systemverschlüsselung prüfen: ob Datenbank und `.env` auf einem verschlüsselten Laufwerk liegen (Linux: LUKS; macOS: FileVault, auch für die Daten von Docker; Windows: BitLocker, auch für die Daten von Docker Desktop). Sonst warnt der Installer und macht weiter.
7. Wiederherstellungsprobe: Der Installer zeigt die Adresse und den Einmalcode an. Im Browser legt der Nutzer damit den Haushalt und den ersten Benutzer an; die Oberfläche zeigt den Recovery-Key, und der Nutzer muss dessen Sicherung durch erneute Eingabe bestätigen (E-42). Mit der Bestätigung entsteht die erste Sicherung (Kap. 11.1); der Installer wartet darauf, fragt nach dem aufgeschriebenen Recovery-Key, ohne ihn anzuzeigen, und prüft damit die erste Sicherung (`wiederherstellen.sh --nur-pruefen --nur-schluessel`, Kap. 11.1). Öffnet der Schlüssel sie nicht, endet der Installer mit Fehler. Ist der Haushalt schon eingerichtet, bietet er die Probe über die jüngste Sicherung an. Ohne Rückfragen (`--ohne-rueckfragen`, unter Windows `-OhneRueckfragen`) und nach Abbruch mit Strg+C entfällt die Probe; der Installer nennt dann den Befehl dafür.

Einen Schritt „Betriebsart wählen“ hat der Installer nicht, auch das Update nicht: Die Einrichtung legt den Haushalt mit Betriebsart `einzel` an und nimmt keine Betriebsart an, und die Betriebsart wählt der Verwalter in der Oberfläche, wenn er die zweite Person einlädt (E-53). Ziel, Uhrzeit und Erreichbarkeit ändert ein erneuter Aufruf des Installers.

**Heimnetz-Betrieb (E-49):** `install.sh` fragt nach dem Festlegen der Sicherung, ob der Finanzmanager nur auf diesem Rechner oder im Heimnetz über HTTPS erreichbar sein soll, im Heimnetz nach Rechnername, IP-Adresse, Port und Zertifikat; dieselben Angaben gehen als Aufrufparameter (`--netz lokal|heimnetz`, `--rechnername`, `--ip`, `--https-port`, `--zertifikat`). Die Wahl steht in der `.env` (`COMPOSE_PROFILES=heimnetz` und die Angaben). Nach dem Start holt der Installer das Stammzertifikat und prüft aus einem kurzlebigen Container mit dem Image des Backends im Netz des Dienstes `https` heraus, dass die Oberfläche über HTTPS mit gültiger Kette antwortet; dieselbe Prüfung gehört im Heimnetz-Betrieb zur Funktionsprüfung des Updates. Kann der Dienst `https` seinen Port nicht öffnen (belegt, oder ein Port unter 1024 ohne die nötigen Rechte), nennt der Installer Port und Ausweg; die `.env` nennt dann schon den Heimnetz-Betrieb, und ein erneuter Aufruf mit anderem Port oder zurück auf `127.0.0.1` geht ohne Handarbeit. Zurück auf `127.0.0.1` entfernt er den Dienst `https`, weil Compose ihn ohne das Profil nicht anhält; das Volume der Zertifizierungsstelle bleibt.

**Ablauf eines Updates** (`installer/linux/update.sh` und `installer/macos/update.sh`, gemeinsam in `installer/gemeinsam/aktualisieren.sh`; unter Windows `installer/windows/update.ps1`). Der Nutzer startet das Skript im Ordner der laufenden Installation mit dem Archiv der neuen Fassung; daneben liegt dessen Prüfsumme aus demselben Release. Die Skripte geben die Schritte mit diesen Nummern aus:
1. Archiv prüfen: Prüfsumme, `bilder.env` und Installer im Archiv. Fehlt etwas oder stimmt die Prüfsumme nicht, bricht das Update ab, ohne etwas zu ändern.
2. Sichern: Backend, Oberfläche und Sicherungsdienst anhalten und sichern. Die Sicherung wird als Sicherung von vor dem Update gekennzeichnet (`finanzmanager-vor-update.txt`) und bleibt bis zum nächsten Update (Kap. 11.1, Aufbewahrung). Fehlt im Ziel die Markierung oder scheitert die Sicherung, bricht das Update ab, ohne etwas zu ändern; der Finanzmanager läuft weiter.
3. Neue Fassung einspielen: die bisherigen Dateien zur Seite legen, die neuen einspielen. Die `.env` mit Passwörtern, Ziel, Uhrzeit und Erreichbarkeit bleibt.
4. Images laden und starten: Die neuen Images kommen über ihren Digest aus der GitHub Container Registry (Entscheidung vom 09.12.2026); der Dienst `einrichtung` migriert die Datenbank dabei.
5. Funktionsprüfung: Das Backend meldet die neue Fassung (`/api/info`), die Oberfläche antwortet; im Heimnetz-Betrieb auch über HTTPS (oben).

**Update auf M9a** (E-56): Die Migration legt die Tabellen für mehrere Benutzer an (Kap. 4.5); Schlüsselpaar und HPKE-Umschlag des DEK kann sie nicht anlegen, weil sie kein Passwort kennt. Bei der ersten Anmeldung nach dem Update entstehen sie, und der Benutzer bekommt einen neuen Wiederherstellungsschlüssel, den er bestätigt; bis dahin zeigt die Oberfläche nichts anderes (wie E-42), auch keine Navigation außer „Abmelden“. Danach entsteht sofort eine Sicherung im neuen Format. Der Hinweis zum neuen Schlüssel sagt, dass der alte nur noch ältere Sicherungen öffnet; dafür nennt die Antwort dieser einen Anmeldung die Umstellung (`schluessel_umgestellt`). Der Text des Releases nennt diesen Schritt. Die Rückkehr zur Vorversion spielt die Sicherung von vor dem Update mit der alten Fassung ein und bleibt davon unberührt. Die CI prüft diesen Weg im Job „Update vom letzten Release“: Update vom jüngsten Release mit `update.sh`, erste Anmeldung mit neuem Schlüssel, Bestätigung und Sicherung im neuen Format, danach eine zweite Person mit Einladung, deren Passwort die neue Sicherung öffnet, die von vor dem Update aber nicht; anschließend Rückweg und Update mit `update.ps1`. Die Installer für Linux, macOS und Windows prüfen die übrigen Jobs der CI; dass keiner nach der Betriebsart fragt, prüft ein Test über alle Skripte.

**Übernahme aus anderen Programmen** (M9b, E-63): `uebernehmen.sh <paket.zip> [--echt]` (unter Windows `uebernehmen.ps1`) läuft im Dienst `werkzeug` wie `sichern.sh`, ohne `--echt` als Probelauf. Es fragt nach Anmeldename und Passwort, öffnet damit den Haushaltsschlüssel wie die Anmeldung und arbeitet mit der Laufzeitrolle und diesem Benutzer für das Audit-Log.

**Rückkehr zur Vorversion** (Entscheidung vom 09.12.2026): Scheitert Schritt 3, 4 oder 5, kehrt das Skript selbst zurück: alte Dateien, alte Images und, wenn der Dienst `einrichtung` schon mit dem neuen Image lief, die Sicherung aus Schritt 2. Migrationen laufen nur vorwärts; eine Datenbank, die die neue Fassung migriert haben kann, kommt deshalb nur über diese Sicherung zurück. Das Zurückspielen fragt nach dem jetzigen Passwort oder dem Wiederherstellungsschlüssel. Ein unterbrochenes Update hinterlässt den Arbeitsordner `.aktualisierung` mit den Dateien der Vorversion; ein neues Update startet erst, wenn der Nutzer ihn geklärt und gelöscht hat.

**Umstieg aus dem Testbetrieb** (Entscheidung vom 09.12.2026): Auch eine Installation, die aus dem Quellcode gebaut ist (`ausprobieren` oder `--aus-quellcode`), aktualisiert das Update auf eine veröffentlichte Fassung; das Skript meldet dann „aus dem Quellcode gebaut → <Fassung>“. Danach läuft sie mit den Images aus `bilder.env`, und `ausprobieren` lehnt sie ab (Kap. 11.1, „Testbetrieb und Installation“).

**Wechsel der Hauptversion von PostgreSQL** (ergänzt E-40, Entscheidung vom 09.12.2026): über Dump und Restore im Format der Sicherung (Kap. 11.1), kein `pg_upgrade`. Gesichert wird mit dem bisherigen Server; der neue Server beginnt mit leerem Datenverzeichnis, und die Sicherung wird mit dem Prüflauf wie jede andere wiederhergestellt. Einen Ablauf dafür im Update-Skript gibt es bis zur ersten Fassung mit neuer Hauptversion nicht.

**Veröffentlichen per Knopf** (M9): Eine Fassung veröffentlichen die Maintainer, indem sie den Workflow „Veröffentlichen“ (`.github/workflows/veroeffentlichen.yml`) von Hand auf `main` starten. Die Fassung kommt aus `backend/pyproject.toml`.
- Probelauf (Vorgabe): Der Lauf baut Backend und Oberfläche, prüft `THIRD-PARTY-LICENSES` in den Images (Kap. 11.3) und startet sie im Testbetrieb: Migrationen, Oberfläche und `/api/info` mit dieser Fassung. Abgelegt wird nichts.
- Veröffentlichen (nur auf `main`): Vorher prüft der Lauf, dass es den Tag `v<Fassung>` noch nicht gibt und die CI auf genau diesem Commit grün ist; dann folgen dieselben Prüfungen wie im Probelauf. Erst danach setzt er den Tag auf den geprüften Commit, legt die Images in der GitHub Container Registry ab und legt das Release an: Archiv `finanzmanager-v<Fassung>.tar.gz`, seine Prüfsumme (`.sha256`) und `bilder.env`, die die Images mit ihrem Digest nennt. Den Text des Releases liefert `docs/versionen/v<Fassung>.md`. Fassungen mit `a`, `b` oder `rc` erscheinen als Vorabversion.
- Ein Tag `v<Fassung>`, von Hand auf einen Stand von `main` gesetzt, löst denselben Lauf aus.

SBOM und Signatur der Images folgen mit M10.

### 11.3 Lizenzhinweise Dritter

Die Lizenzen der Abhängigkeiten verlangen, dass ihre Lizenztexte und Copyright-Vermerke mitgeliefert werden, sobald ihr Code weitergegeben wird. Das Repository selbst gibt keinen fremden Code weiter; ausgelieferte Pakete schon.

- **Automatisch erzeugt, nie von Hand gepflegt:** Bei jedem Build entsteht eine Datei `THIRD-PARTY-LICENSES` mit den vollständigen Lizenztexten und den Inhalten von `NOTICE`-Dateien (Apache-2.0).
- **Docker-Images:** Das Backend-Image enthält `/app/THIRD-PARTY-LICENSES` mit allen Python-Paketen der Laufzeit, denselben wie auf der Seite „Lizenzen“, und den nativen Komponenten aus dem PostgreSQL-Image (`pg_dump`, `pg_restore` und ihre libpq, E-48). Die Datei entsteht beim Bau des Images; fehlt einem Paket der Lizenztext, bricht der Bau ab. Liefert ein Paket seinen Lizenztext nicht mit, liegt er mit Herkunftsnachweis unter `backend/lizenzen/<paket>/` (derzeit docxtpl, LGPL-2.1-only).
- **Frontend-Bundle:** enthält die Datei für alle npm-Abhängigkeiten, weil das Bündeln die Lizenzkommentare im Code entfernt.
- **Oberfläche:** eine Seite „Lizenzen“, verlinkt neben dem Quellcode-Link.
- **Native Bibliotheken (E-20):** Bringt ein Python-Paket native Bibliotheken mit (z. B. libpq und OpenSSL in `psycopg-binary`), gilt die Lizenzliste auch für sie, und sie gehören in `THIRD-PARTY-LICENSES`. Maßgeblich ist die Lizenz, die das Ursprungsprojekt für die Bibliothek erklärt; Lizenzen einzelner Dateien darin werden nicht gegen die Liste geprüft, ihre Lizenz- und Hinweistexte aber vollständig übernommen. Der Lizenztest liest nur Python-Metadaten; deshalb nennt der Pull Request ihre Lizenzen. Für das Betriebssystem des Docker-Basis-Images gelten dessen eigene Lizenzhinweise (Debian: `/usr/share/doc/*/copyright`). Sie werden mit dem Image ausgeliefert und nicht gegen die Liste geprüft.
- **Release:** Zu jedem Release gehört eine SBOM (CycloneDX oder SPDX).
- **Prüfung:** Erlaubte Lizenzen stehen in `CLAUDE.md`; die CI prüft sie bei jedem Pull Request.

---

## 12 Qualitätssicherung

- **Golden Files** (`tests/golden/<modul>/`, hier `tests/golden/verbindlichkeiten/`) in zwei Sorten mit getrennten Ordnern:
  - `real/`, Kennung `GR-nnnn`: je Fall eine anonymisierte reale Forderungsaufstellung. Die Erwartungswerte stammen aus der Aufstellung des Gläubigers. Wo die Aufstellung nachweislich falsch rechnet, gilt der vom Maintainer nachgerechnete Wert, und die Abweichung wird vermerkt (Abweichungen von der Aufstellung, unten).
  - `konstruiert/`, Kennung `GK-nnnn`: ausgedachte Daten, keine Daten aus realen Aufstellungen. Die Erwartungswerte berechnet eine KI außerhalb der Sitzung, die den Programmcode schreibt, auf zwei voneinander unabhängigen Wegen, etwa Tabellenkalkulation mit Formeln und exakte Dezimalrechnung. Beide müssen centgenau übereinstimmen, der ungerundete Zins im Rechenweg (`zins_ungerundet`) in allen angegebenen Stellen. Nie mit dem Programm. Konstruierte Fälle brauchen keine Prüfung und keine Freigabe durch den Maintainer.

  Jede YAML-Datei nennt ihre Sorte und die Quelle ihrer Erwartungswerte; ihre CSV-Dateien tragen dieselbe Kennung. Pflichtangaben jeder YAML-Datei sind `id` (die Kennung, zugleich der Dateiname), `sorte` und der Block `erwartungswerte` mit `quelle`. Bei realen Fällen enthält er dazu `stand`, `freigegeben_von` und `freigegeben_am`, bei konstruierten `berechnet_am` (Tag der Berechnung) und `verfahren`: genau zwei voneinander unabhängige Rechenwege, je mit `art` (kurze Bezeichnung, etwa `tabellenkalkulation` oder `dezimalrechnung`, beide verschieden) und optional `beleg`, der Datei oder Bezeichnung des Rechenwegs, etwa dem Namen der Rechentabelle. Beispiele unten. Erwartungswerte stammen nie aus dem Programm selbst. Erwartungswerte realer Fälle ändern ausschließlich Menschen. Eine KI überträgt nur freigegebene Werte, berechnet sie nie mit dem Programm und ändert sie nie ohne neue Freigabe. Erwartungswerte konstruierter Fälle ändern sich nur durch eine neue Berechnung auf beiden Wegen wie oben, mit Begründung im Pull Request. Ziel: 10 bis 20 Fälle vor Release 1, verteilt auf alle Titelarten und beide Anrechnungsregeln.
- **Rechenweg und Anrechnung** liegen als CSV-Dateien neben der YAML-Datei, benannt nach ihrer Kennung. Sie gehören zu den Erwartungswerten. Bei realen Fällen stammen auch ihre Werte aus der Aufstellung des Gläubigers, bis auf vermerkte Abweichungen (unten); was die Aufstellung nicht nennt, bleibt leer.
  - `<id>.rechenweg.csv`: je Bestandteil und Abschnitt eine Zeile. Pflicht bei konstruierten Fällen, freiwillig bei realen.
  - `<id>.anrechnung.csv`: je Zahlung eine Zeile je Bestandteil und Gruppe, auf die etwas angerechnet wird. Ein Betrag, der sich nicht mehr anrechnen lässt (Kap. 5.3), steht in einer Zeile mit `gruppe = ueberzahlung` und leerem `bestandteil`. Pflicht bei konstruierten Fällen mit Zahlungen, freiwillig bei realen.
  - Format beider Dateien: UTF-8 ohne BOM, Zeilenende LF, Komma als Trennzeichen, Dezimalpunkt, keine Tausendertrennzeichen, Datum als JJJJ-MM-TT, eine Kopfzeile, Anführungszeichen nur bei Bedarf und dann wie in RFC 4180. Beträge in Euro mit zwei Nachkommastellen, außer `zins_ungerundet`; Sätze in Prozent.
  - Reihenfolge der Zeilen: im Rechenweg je Bestandteil in der Reihenfolge der YAML-Datei, darin nach `von`; in der Anrechnung nach der Wertstellung der Zahlung, darin in der Reihenfolge, in der angerechnet wird.
  - Der Golden-Test vergleicht die Abschnitte und die Anrechnung des Programms Zeile für Zeile mit den CSV-Dateien; ein Fehlschlag nennt die erste abweichende Zeile. Zeilen werden gezählt wie im Editor; die Kopfzeile ist Zeile 1.
- **Abweichungen von der Aufstellung** (nur bei realen Fällen): Rechnet die Aufstellung nachweislich falsch, gilt der vom Maintainer nachgerechnete Wert. Die YAML-Datei vermerkt jede solche Abweichung im Block `abweichungen`, je Eintrag mit:
  - `ort`: eine Position des Abgleichs (Kap. 5.3), entweder `feld`, der Pfad eines Felds der YAML-Datei, oder `datei`, `zeile` und `spalte` eines Werts in einer CSV-Datei, die Zeile gezählt wie oben. Als `feld` gibt es `erwartung.<summe>` (`hauptforderung`, `zinsen`, `kosten`, `gesamt`) und `bestandteile.<n>.betrag` für die Kostenposition des Kostenbestandteils an Stelle n der YAML-Datei, gezählt ab 1;
  - `laut_aufstellung`: der Wert laut Aufstellung, verschieden vom erwarteten;
  - `erwartet`: der nachgerechnete Wert;
  - `grund`: warum die Aufstellung falsch rechnet.

  Beide Werte stehen als String in der Schreibweise des Orts. Am Ort selbst steht der erwartete Wert. Jeder Wert, der deshalb von der Aufstellung abweicht, bekommt einen eigenen Eintrag, auch ein Folgewert wie `erwartung.gesamt`. Jeder Ort steht nur einmal. Der Block gehört zu den Erwartungswerten; fehlt er, gibt es keine Abweichung. Der Golden-Test prüft das Programm gegen den erwarteten Wert und prüft, dass am Ort der Wert aus `erwartet` steht. Zusätzlich gleicht er die Aufstellung ab (Kap. 5.3): Sie besteht aus den Werten der Datei, an jedem Ort des Blocks mit dem Wert aus `laut_aufstellung`, und der Abgleich muss genau die Orte des Blocks mit genau diesen Werten melden; bei konstruierten Fällen keinen. Sonst müsste das Programm Rechenfehler von Gläubigern nachbilden, und Fälle aus der Issue-Vorlage „Rechenfehler“ wären unbrauchbar.
- **Property-Tests:**
  - Summe der Postings je Buchung = 0
  - Die Anrechnung verteilt exakt den Zahlbetrag, höchstens bis zur Restschuld; der Rest ist die berechnete Überzahlung
  - Zinskonten erzeugen keine Zinsen
  - Storno plus Neubuchung ergibt denselben Saldo wie die korrigierte Buchung: bei Wertstellung im offenen Zeitraum zu jedem Stichtag, bei Wertstellung in einem festgeschriebenen Zeitraum zu jedem Stichtag ab dem Tag der Erfassung. Zinsen, Anrechnung und Fristen ergeben zu jedem Stichtag dasselbe wie mit der korrigierten Buchung
  - Eine stornierte Zahlung ergibt dieselben Zinsen, dieselbe Anrechnung und dieselben Fristen einschließlich Verjährung wie ein Fall, in dem es die Zahlung nie gab
  - Eine Festschreibung ändert kein Rechenergebnis
  - Ein Erlass mit Umfang `rest` ergibt an seinem Tag eine Restschuld von 0,00 €, und die Summe aus Anrechnung und Erlass ist die Summe aller Bestandteile und Zinsen bis dahin (M9b)
  - Ein zweiter Lauf desselben Übernahmepakets legt nichts an und ändert nichts (M9b, E-63)
  - Nach dem Setzen einer Kontosperre ändert sich der Saldo des Kontos bis zum Sperrdatum nicht mehr
  - Teilt man einen Zinslauf an beliebigen Tagen in Abschnitte, ändert sich die Summe der Zinstage nicht, für jede Tageszählung (Kap. 5.1)
- **Ende zu Ende mit zwei Personen (M9a):** Der CI-Job „Ende zu Ende (zwei Personen)“ geht den Ablauf im Testbetrieb über die Schnittstelle an `127.0.0.1` und die Skripte im Hauptordner, mit erfundenen Daten:
  - Einrichtung mit dem Einmalcode, Akte mit Dokument;
  - Einladung der zweiten Person in `haushalt_getrennt`; ein falscher Code und ein vergebener Anmeldename scheitern, ohne die Einladung zu verbrauchen, und die Sicherung danach trägt die Umschläge beider (E-51, E-53, E-56);
  - Freigabe zum Lesen, zum Bearbeiten und Entziehen; ohne Freigabe ist eine fremde Akte wie nicht vorhanden (E-54);
  - Sicherung mit `sichern.sh`, die auch das Passwort der zweiten Person öffnet (P-25);
  - Entfernen mit Schlüsselwechsel bis zum Ende: Jedes Dokument liegt danach neu verschlüsselt in der Ablage, Sitzung und Anmeldung der Entfernten enden, ihre Akten gehen nur ausdrücklich an die Verwalterin, und die neue Sicherung öffnet ihr Passwort nicht mehr (E-52);
  - Wiederherstellung der Sicherung von vor dem Entfernen: Die Probe nennt nur die Zahl der Zurückkehrenden, „nein“ ändert nichts, „ja“ bringt die Person zurück, die Verwalterin sieht den Hinweis und entfernt sie erneut (E-56);
  - noch einmal dieselbe Wiederherstellung; diesmal behält die Verwalterin die Person (nur sie darf es, und nur einmal), die Person meldet sich weiter an, und das Audit-Log nennt das Feld ohne Wert. Eine Sicherung danach, erneutes Entfernen und deren Wiederherstellung bringen den Hinweis wieder; zum Schluss ist die Person wieder entfernt (E-56, Entscheidung vom 15.12.2026). Die Rückfrage zum Behalten fotografiert der Job „Oberfläche (Bildschirmfotos)“ nach einer echten Wiederherstellung;
  - zuletzt die Suche nach jedem Anmeldenamen, Passwort, Einmal- und Einladungscode, Wiederherstellungsschlüssel, Gläubiger, Aktenzeichen, jeder IBAN und jedem Dateinamen aus dem Ablauf in den Protokollen aller Dienste und im Audit-Log, ohne Rücksicht auf Groß- und Kleinschreibung. Ein Treffer lässt den Job scheitern (Kap. 11.1, Protokolle; E-55).
- **Statische Prüfung:** Ruff, Pyright im Strict-Modus, Verbot von `float` in Fachmodulen.
- **Review:** Jeder Pull Request wird von einer zweiten KI gegen dieses Dokument, `CLAUDE.md` und den Diff geprüft. Das Ergebnis erscheint als PR-Kommentar.
- **Community:** `SECURITY.md` mit Meldeweg für Sicherheitslücken; Issue-Vorlage für fachliche Fehler mit anonymisiertem Beispiel.

Beispiel für einen realen Fall (`real/GR-0001.yaml`):

```yaml
id: GR-0001
sorte: real                       # real | konstruiert
beschreibung: Vollstreckungsbescheid, Verbraucher, gesetzlicher Verzugszins, zwei Raten
erwartungswerte:
  quelle: aufstellung             # real: aufstellung; konstruiert: berechnung
  stand: 2026-09-30               # Stand der Aufstellung
  freigegeben_von: "<Name>"
  freigegeben_am: "<Datum>"
akte:
  titelart: vollstreckungsbescheid
  verbraucherdarlehen: false
  anrechnung: bgb_367
  tageszaehlung: act_365
  zinsbeginn: genannter_tag
  zahltag: alter_betrag
  teilung: kalender
  teilungstage: []
bestandteile:
  - art: hauptforderung
    betrag: "<aus Aufstellung>"
    zinsregel:
      typ: gesetzlich_288_1
      ab: "<aus Titel>"
  - art: kosten_verfahren
    betrag: "<aus Aufstellung>"
    zinsregel:
      typ: keine
zahlungen:
  - datum: "<aus Kontoauszug>"
    betrag: "<aus Kontoauszug>"
erwartung:
  stichtag: 2026-09-30
  hauptforderung: "<aus Aufstellung>"
  zinsen: "<aus Aufstellung>"
  kosten: "<aus Aufstellung>"
  gesamt: "<aus Aufstellung>"
toleranz: "0.00"
```

Rechnet die Aufstellung nachweislich falsch, vermerkt der reale Fall jede Abweichung, hier mit Platzhaltern:

```yaml
abweichungen:
  - ort:
      feld: erwartung.zinsen
    laut_aufstellung: "<aus Aufstellung>"
    erwartet: "<vom Maintainer nachgerechnet>"
    grund: "<warum die Aufstellung falsch rechnet>"
  - ort:
      datei: GR-0001.rechenweg.csv
      zeile: 3
      spalte: zins_gerundet
    laut_aufstellung: "<aus Aufstellung>"
    erwartet: "<vom Maintainer nachgerechnet>"
    grund: "<warum die Aufstellung falsch rechnet>"
```

Ein konstruierter Fall nennt statt Stand und Freigabe den Tag der Berechnung und die beiden Rechenwege, dazu seine CSV-Dateien:

```yaml
erwartungswerte:
  quelle: berechnung
  berechnet_am: "<Datum>"
  verfahren:                          # genau zwei, voneinander unabhängig, nie das Programm
    - art: tabellenkalkulation
      beleg: "<Datei oder Bezeichnung>"
    - art: dezimalrechnung
dateien:
  rechenweg: GK-0001.rechenweg.csv    # Pflicht bei konstruierten Fällen, freiwillig bei realen
  anrechnung: GK-0001.anrechnung.csv  # Pflicht bei konstruierten Fällen mit Zahlungen
```

Spalten von `<id>.rechenweg.csv`:

| Spalte | Inhalt |
|---|---|
| `bestandteil` | Art wie in der YAML-Datei; gibt es eine Art mehrfach, trägt das erste Vorkommen keine Nummer und jedes weitere eine laufende Nummer in der Reihenfolge der YAML-Datei (`kosten_vollstreckung_2`) |
| `von`, `bis` | erster und letzter Tag des Abschnitts, beide eingeschlossen |
| `grund` | warum der Abschnitt beginnt, nach Kap. 5.2 Schritte 1 und 2: `zinsbeginn` (erster Zinstag eines Zinslaufs, auch nach einer Pause ohne Verzinsung), `halbjahr` (01.01. oder 01.07. bei basiszinsabhängigen Regeln), `jahreswechsel` (01.01. bei `act_act`), `teilungstag`, `zahlung`, ab M9b `erlass` (E-58) oder `regelwechsel` (Wechsel von einer verzinslichen Zinsregel ohne Lücke auf eine andere verzinsliche). `grund = zinsbeginn` steht genau dann, wenn der Parameter `zinsbeginn` (E-24) und bei `30_360` die Formel mit + 1 (E-34) greifen; so zeigt schon die CSV, welche Zählweise gilt. `zinsbeginn` steht immer allein. Die übrigen Gründe teilen einen laufenden Zinslauf; treffen mehrere zu, stehen sie in der genannten Reihenfolge, mit `+` verbunden (`halbjahr+jahreswechsel`) |
| `tage`, `tagesbasis` | ganze Zahlen nach Kap. 5.1 |
| `basis` | Zinsbasis zu Beginn des Abschnitts |
| `basiszins` | Basiszinssatz in Prozent; leer bei festem Satz |
| `satz` | Jahressatz in Prozent |
| `zins_ungerundet` | mindestens sechs Nachkommastellen, abgeschnitten (Richtung null), nicht gerundet. Nur so zeigt der Wert, ob kaufmännisch auf- oder abgerundet wird; ein auf sechs Stellen gerundetes x,xx4999996 sähe aus wie x,xx5000. Der Test prüft, dass der exakte Wert des Programms mit diesen Stellen beginnt |
| `zins_gerundet` | kaufmännisch auf Cent (E-33) |

Spalten von `<id>.anrechnung.csv`:

| Spalte | Inhalt |
|---|---|
| `zahlung` | Wertstellung der Zahlung |
| `betrag` | Zahlbetrag |
| `bestandteil` | wie im Rechenweg; leer bei `gruppe = ueberzahlung` |
| `gruppe` | `kosten`, `zinsen`, `hauptforderung` oder `ueberzahlung` |
| `angerechnet` | Betrag, der aus dieser Zahlung auf die Gruppe des Bestandteils entfällt; bei `gruppe = ueberzahlung` der Rest, der sich nicht mehr anrechnen lässt |
| `offen_danach` | offener Betrag dieser Gruppe des Bestandteils nach der Anrechnung; leer bei `gruppe = ueberzahlung` |

Formatbeispiel mit ausgedachten Werten, kein Testfall: Hauptforderung 1.000,00 € mit festem Jahreszins von 5 % ab 15.03.2025, `act_365`, `zahltag = alter_betrag`, Anrechnung nach `bgb_367`, eine Zahlung von 200,00 € mit Wertstellung 20.05.2025, Stichtag 30.06.2025.

```csv
bestandteil,von,bis,grund,tage,tagesbasis,basis,basiszins,satz,zins_ungerundet,zins_gerundet
hauptforderung,2025-03-15,2025-05-20,zinsbeginn,67,365,1000.00,,5,9.178082,9.18
hauptforderung,2025-05-21,2025-06-30,zahlung,41,365,809.18,,5,4.544709,4.54
```

```csv
zahlung,betrag,bestandteil,gruppe,angerechnet,offen_danach
2025-05-20,200.00,hauptforderung,zinsen,9.18,0.00
2025-05-20,200.00,hauptforderung,hauptforderung,190.82,809.18
```

**Golden-Fall GK-0002 „Teilzahlung und Erlass des Rests“ (M9b, E-58).** Konstruierter Fall; die Erwartungswerte berechnet die Review-KI außerhalb der Sitzung, die den Programmcode schreibt, auf zwei Wegen, sobald der Erlass gebaut wird. Sie werden danach unverändert übertragen. Alle Daten sind ausgedacht.

- **Akte:** nicht tituliert, kein Verbraucherdarlehen, Anrechnung `bgb_367`, `tageszaehlung = act_365`, `zinsbeginn = genannter_tag`, `zahltag = alter_betrag`, `teilung = kalender`, keine Teilungstage, Tag der Eröffnung 01.03.2024.
- **Bestandteile** in dieser Reihenfolge:
  1. `hauptforderung` 2.000,00 €, entstanden 20.11.2023, fällig 31.01.2024; Zinsregel `fest` mit 6 % Jahreszins ab 01.02.2024, ohne Ende.
  2. `kosten_vorgerichtlich` 150,00 €, entstanden 15.02.2024; Zinsregel `keine`.
- **Zahlungen:** 14.06.2024 500,00 €; 29.11.2024 1.000,00 €.
- **Ereignisse:** `vergleich_angeboten` am 02.09.2024, vom Schuldner, Betrag 1.000,00 €, gültig bis 30.09.2024; `vergleich_vereinbart` am 16.09.2024, Betrag 1.000,00 €, zahlbar bis 30.11.2024, ohne Rate; `erlass` am 02.12.2024 mit Umfang `rest`.
- **Festschreibungen:** Stichtag 30.06.2024, erfasst am 01.07.2024; Stichtag 31.12.2024, erfasst am 02.01.2025.
- **Erwartet zum Stichtag 31.12.2024:** Summen (Hauptforderung, Zinsen, Kosten, Gesamt, alle 0,00 €), Ausgleichstag 02.12.2024, Status `nachwirkung` (Quittung und Erledigungsmeldung bei Auskunfteien offen), keine Merkmale; dazu der Rechenweg, die Anrechnung beider Zahlungen, der Erlass je Bestandteil und Gruppe und die Buchungen beider Festschreibungen in den CSV-Dateien unten. Abschnitte mit Basis 0,00 € stehen nicht im Rechenweg.

Eingaben in der YAML-Datei, zusätzlich zu den bisherigen Feldern:

```yaml
akte:
  eroeffnet_am: 2024-03-01
ereignisse:
  - typ: vergleich_angeboten
    datum: 2024-09-02
    von: schuldner
    betrag: "1000.00"
    gueltig_bis: 2024-09-30
  - typ: vergleich_vereinbart
    datum: 2024-09-16
    betrag: "1000.00"
    zahlbar_bis: 2024-11-30
  - typ: erlass
    datum: 2024-12-02
    umfang: rest
festschreibungen:
  - stichtag: 2024-06-30
    erfasst_am: 2024-07-01
  - stichtag: 2024-12-31
    erfasst_am: 2025-01-02
erwartung:
  ausgleichstag: 2024-12-02
  status: nachwirkung
  merkmale: []
dateien:
  erlass: GK-0002.erlass.csv
  festschreibung: GK-0002.festschreibung.csv
```

Spalten von `<id>.erlass.csv` (Pflicht bei konstruierten Fällen mit Erlass), je Erlass eine Zeile je Bestandteil und Gruppe, auf die etwas erlassen wird, in der Reihenfolge der Verteilung:

| Spalte | Inhalt |
|---|---|
| `erlass` | Tag des Erlasses |
| `umfang` | `rest` oder `betrag` |
| `bestandteil` | wie im Rechenweg |
| `gruppe` | `kosten`, `zinsen` oder `hauptforderung` |
| `erlassen` | Betrag, der auf diese Gruppe des Bestandteils entfällt |
| `offen_danach` | offener Betrag dieser Gruppe des Bestandteils nach dem Erlass |

Spalten von `<id>.festschreibung.csv` (Pflicht bei konstruierten Fällen mit Festschreibung), je Buchung einer Festschreibung eine Zeile je Konto:

| Spalte | Inhalt |
|---|---|
| `stichtag` | Stichtag der Festschreibung |
| `art` | `zinslauf`, `anrechnung` oder `erlass` (Kap. 4.3) |
| `korrigiert` | Stichtag des korrigierten Zeitraums bei einer Korrekturbuchung, sonst leer |
| `konto` | `<bestandteil>` für das Konto des Bestandteils, `<bestandteil>.zinsen` für sein Zinskonto (bei mehreren Zinsregeln ab der zweiten `.zinsen_2` usw.), `zahlungen`, `zinsaufwand` oder `erlass` |
| `betrag` | Soll positiv, Haben negativ (Kap. 4.1); je Stichtag, Art und `korrigiert` ist die Summe null |

Reihenfolge: nach Stichtag, darin nach Art in der Reihenfolge der Tabelle oben, darin nach `korrigiert` (leer zuerst), darin nach Konto in der Reihenfolge der Bestandteile, Zinskonten direkt nach ihrem Bestandteil, dann `zahlungen`, `zinsaufwand`, `erlass`. Konten mit 0,00 € stehen nicht darin.

---

## 13 Meilensteine (ohne Termine)

| Nr. | Meilenstein | Ergebnis |
|---|---|---|
| M0 | Repo-Fundament | Lizenz, `CLAUDE.md`, CI (Ruff, Pyright, pytest), DCO-Prüfung, `SECURITY.md`, Issue-Vorlagen |
| M1 | Buchungskern | Konten, Buchungen, Postings, Invarianten, Storno |
| M2 | Stammdaten und Zinsen | Basiszinsreihe, Zins-Engine, erste Golden Files |
| M3 | Anrechnung | Regeln nach § 367 und § 497 BGB, Abgleich mit der Forderungsaufstellung |
| M4 | Fristen und Status | Fristenkatalog, Verjährung, Statusmodell, Nachwirkungs-Aufgaben |
| M5 | Oberfläche | API, KERN-Grundgerüst, Akten, Dashboard, Seite „Lizenzen“, Lizenzhinweise im Frontend-Bundle |
| M6 | Import | CSV-Profile, CAMT.053, Zuordnung |
| M7 | Schreiben | V-01 bis V-06, PDF |
| M8 | Dokumente und Backup | Verschlüsselung, Recovery-Key, Backup und Restore |
| M9 | Installer | Linux, dann macOS, dann Windows; Docker-Images mit `THIRD-PARTY-LICENSES`; Update und Veröffentlichen per Knopf (Kap. 11.2). Abgeschlossen (M9-1 bis M9-8) |
| M9a | Mehrere Benutzer | Mehrere Benutzer je Haushalt mit Einladung, Schlüsselpaar und eigenem Wiederherstellungsschlüssel je Benutzer (E-51), Entfernen mit Schlüsselwechsel (E-52), Betriebsarten `haushalt_gemeinsam` und `haushalt_getrennt` mit Wahl in der Oberfläche und Rolle Verwalter (E-53), Eigentümer und Freigaben einer Akte (E-54), Audit-Log (E-55), Sicherung, Wiederherstellung und Update mit mehreren Benutzern (E-56). Nach M9, vor M9b (Entscheidungen vom 09.12. und 13.12.2026) |
| M9b | Verhandlungsakte und Übernahme | Schriftverkehr, Notizen, Einschätzung, Ruhen, Bestreiten mit Umfang, Wiedervorlagen und Einträge am Gläubiger (E-57); Vergleich und Erlass (E-58); Titel, Vertreter, öffentlich-rechtliche Forderungen (E-59); Stand von Schriftstücken (E-60); Modul Liquidität (E-61); verschlüsselte Texte (E-62); Übernahme aus anderen Programmen mit vollständiger Historie (E-63). Kap. 1.2 bleibt: keine Liquiditätsrechnung und keine automatische Einschätzung der Durchsetzbarkeit im Modul Verbindlichkeiten |
| M9c | Sprachmodelle | MCP-Server des Finanzmanagers, nur lokal, je Benutzer freizuschalten; lesen, berechnen, Schreiben entwerfen, Änderungen nur als Vorschlag (E-64) |
| M10 | Release 0.1 | Öffentliche Beta mit SBOM |

---

## 14 Offene Prüfpunkte

Geschlossene Prüfpunkte stehen im Entscheidungsprotokoll (Kap. 2); ihre Nummern werden nicht neu vergeben. Geschlossen sind P-04 (E-22), P-05 (E-23), P-06 (E-24), P-12 (E-21), P-13 (E-33), P-14 (E-30), P-15 (E-34), P-07 (E-35), P-19 (E-37), P-16 (E-39), T-03 (E-44), P-10 (E-45), T-02 (E-48), T-01 (E-49) und T-04 (E-51).

| Nr. | Frage | Auswirkung |
|---|---|---|
| P-01 | Gilt § 193 BGB für das Ende der Verjährungsfrist? Einstellbar, Voreinstellung: anwenden (E-36, Kap. 5.5) | Fristende an Wochenenden und Feiertagen |
| P-02 | Wirkt der Neubeginn durch Teilzahlung (§ 212 Abs. 1 Nr. 1 BGB) für alle Bestandteile oder nur für den angerechneten? Einstellbar, Voreinstellung: alle (Kap. 5.5) | Verjährungsberechnung |
| P-03 | Verzinsung von Verfahrenskosten aus dem Mahnverfahren: ab wann, zu welchem Satz? | Zinsregel für Kosten |
| P-08 | Plausibilitätsprüfung der Höhe von Inkassokosten: Release 1 oder später? | Häufigste Abweichungsquelle |
| P-09 | Wortlaut von Disclaimer und Abgrenzung zur Rechtsdienstleistung, auch für Antworten von Sprachmodellen über den MCP-Server (E-64) | Haftung |
| P-11 | Gläubigersicht: eigenes Modul mit eigenen Tabellen, oder Teil des Moduls Verbindlichkeiten (dann mit `akte.richtung`)? Wie wird die gemeinsame Rechenlogik (Zinsen, Anrechnung) genutzt, ohne E-17 zu verletzen? Entscheidung vor Beginn der Gläubigersicht | Zuschnitt der Module, Tabelle `akte` |
| P-17 | Rücklastschrift und zurückgegebene Zahlungen: Zählt eine zurückgegebene Zahlung für den Neubeginn der Verjährung (§ 212 Abs. 1 Nr. 1 BGB) noch? Das ist eine Rechtsfrage, die das Fachkonzept nicht beantwortet. Wie wird eine Rücklastschrift erfasst und gebucht? Fest steht nur: Sie ist kein Storno, sondern ein tatsächliches Ereignis (E-26). Für die Verjährung einstellbar, Voreinstellung: zählt als Abschlagszahlung (Neubeginn, E-36, Kap. 5.5); Erfassung und Buchung bleiben offen | Verjährung (Kap. 5.5), Ereignistypen, Buchungsarten |
| P-18 | Ereignis `zahlung` und Buchung: Sind das Datum des Ereignisses und die Wertstellung der Buchung immer gleich? Kap. 3 richtet Fristen nach der Wertstellung, Kap. 5.4 und 5.5 leiten sie aus dem Ereignis ab. Bekommt die Neubuchung nach Storno und Neubuchung ein eigenes Ereignis `zahlung`? Ohne Ereignis gäbe es keinen Neubeginn der Verjährung. Welches Datum für den Neubeginn der Verjährung zählt, berührt eine Rechtsfrage | Fristen, Verjährung |
| P-20 | Überzahlung: Wird eine Überzahlung auf Positionen angerechnet, die später entstehen, z. B. neue Vollstreckungskosten? Wenn ja, ab welcher Wertstellung? | Anrechnung, Restschuld, Status |
| P-21 | Mehrere Benutzer (E-53): Genügt eine Trennung nur in der Oberfläche, wenn Haushaltsmitglieder getrennte Schulden verwalten und wer den Rechner verwaltet alles sehen kann? Bis zur Klärung: Trennung in der Oberfläche mit dem Hinweis aus Kap. 11.1 (Rechte). Den Wortlaut des Hinweises hat Henry am 15.12.2026 entschieden; offen bleibt nur, ob die Trennung in der Oberfläche genügt | Betriebsart `haushalt_getrennt`, Hinweistexte |
| P-22 | Mehrere Benutzer (E-53): Darf ein Verwalter einen getrennten Haushalt für alle öffnen, ohne dass jeder Betroffene zustimmt? Bis zur Klärung: kein Wechsel von `haushalt_getrennt` nach `haushalt_gemeinsam` | Wechsel der Betriebsart |
| P-23 | Mehrere Benutzer (E-54): Darf ein Verwalter die Akten einer entfernten Person einem anderen übertragen, und unter welchen Bedingungen? Bis zur Klärung: Die Akten bleiben bei ihr und sind für niemanden sichtbar; eine Übertragung geschieht nur ausdrücklich und steht im Audit-Log | Akten entfernter Personen |
| P-24 | Audit-Log (E-55): Darf es festhalten, wer wann was geändert hat, und wie lange? Dürfte es auch Anmeldungen festhalten? Bis zur Klärung: ohne Werte und ohne Anmeldungen, unbegrenzt | Inhalt und Aufbewahrung des Audit-Logs |
| P-25 | Sicherung (E-56): Eine Sicherung enthält die Daten aller Haushaltsmitglieder und öffnet sich mit dem Passwort jedes von ihnen. Was muss die Oberfläche dazu sagen? Bis zur Klärung: derselbe Hinweis wie bei P-21 | Hinweistexte zu Sicherungen |
| P-26 | Öffentlich-rechtliche Forderungen (E-59): Was gilt für Verjährung, Rechtsbehelfsfristen, Zinsen und Anrechnung? Bis zur Klärung: nur Kennzeichen und Hinweis, keine berechnete Verjährung und keine Rechtsbehelfsfrist; Zinsen, Anrechnung und Restschuld wie bei jeder Akte | Fristen, Verjährung |
| P-27 | Teilerlass (E-58): Wie ist ein Teilerlass zu verteilen, wenn der Gläubiger nichts bestimmt? Bis zur Klärung: nach der Anrechnungsregel der Akte, auf Wunsch auf genannte Bestandteile | Restschuld, Zinsen, Buchung des Erlasses |
| P-28 | Behaupteter Titel (E-59): Wie zählt ein Titel, den der Gläubiger nur behauptet, für die Verjährung? Bis zur Klärung: Restschuld und Status mit dem Titel; die Verjährung in beiden Varianten, deutlich als ungeklärt markiert, mit dem Vorschlag V-01 (Kap. 5.5) | Verjährung |
| T-05 | Heimnetz-Betrieb unter Windows (E-49): Bisher bietet der Windows-Installer nur den Betrieb an `127.0.0.1` (Entscheidung vom 13.12.2026, nicht in M9). Dazu gehörten mindestens: der Dienst `https` (Caddy) mit einem Port, den Docker Desktop über `127.0.0.1` hinaus veröffentlicht; eine Regel der Windows-Firewall nur für private Netzwerke; der Import des Stammzertifikats in den Zertifikatspeicher des Benutzers (Firefox gesondert); die Prüfung der Zertifikatskette in PowerShell ohne openssl; der Nachweis, dass Docker Desktop mit WSL2 die Adresse des Clients an den Dienst `https` weitergibt (Sperre je Gerät, `geraetesperre`). Setzt Tests auf einem echten Docker Desktop voraus | Windows-Installer (Kap. 11.2), Sperre je Gerät |
