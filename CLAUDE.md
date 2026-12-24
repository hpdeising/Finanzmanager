# CLAUDE.md – Arbeitsregeln für den Finanzmanager

Diese Datei gilt für jede KI, die in diesem Repository Code schreibt oder prüft. Fachliche Quelle der Wahrheit ist `docs/fachkonzept.md`.

- Widersprechen sich Fachkonzept und Code, ist der Code falsch.
- Widersprechen sich Fachkonzept und deine Überzeugung, hältst du an und fragst nach. Nicht improvisieren.

## Projekt in einem Satz

Selbst gehostete, modulare Finanzverwaltung für Privatpersonen (AGPL-3.0-or-later). Ein Kern trägt Fachmodule: „Verbindlichkeiten“ für eigene Schulden und titulierte Altlasten (Restschuld, Zinsen, Anrechnung, Fristen, Erledigung), dazu „Konten“, „Liquidität“, „Forderungen“ und „Depot“ (Fachkonzept Kap. 1.3).

## Stack (verbindlich)

| Bereich | Technik |
|---|---|
| Backend | Python ≥ 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (typisiert), Alembic |
| Datenbank | PostgreSQL ≥ 18 |
| Frontend | React, TypeScript (strict), KERN-UX |
| API-Typen | OpenAPI aus FastAPI; Frontend-Typen werden daraus generiert, nie von Hand geschrieben |
| Dokumente | docxtpl, Gotenberg für PDF |
| Tests | pytest, hypothesis |
| Qualität | Ruff (Lint und Format), Pyright strict, import-linter (Modulgrenzen), pre-commit |
| Betrieb | Docker Compose |

Neue Frameworks oder Bibliotheken nur mit Begründung im Pull Request.

## Unverhandelbare Regeln

### Modulgrenzen

- Der Kern (`backend/app/kern/`) enthält keine Fachlogik eines Moduls.
- Module (`backend/app/module/<name>/`) hängen vom Kern ab, nie umgekehrt.
- Das Rechenwerk (`backend/app/rechenwerk/`) steht zwischen Kern und Modulen: Zinsen, Anrechnung und Verjährung als reine Rechnung, ohne Datenbank, ohne API und ohne Oberfläche. Module nutzen es; es importiert kein Modul und aus dem Kern nur `geld`, `stammdaten` und `zeit` (Fachkonzept E-70).
- Module importieren sich nicht gegenseitig. Austausch nur über Kern-Schnittstellen (Fachkonzept E-72) und Ereignisse.
- Ein Modul meldet seine Rollen, Buchungsarten, Ereignistypen, Stammdaten, Vorlagen und Dashboard-Widgets beim Kern an.
- Die CI prüft diese Grenzen mit import-linter. Die Regeln dort werden nicht gelockert, um einen Build grün zu bekommen.

### Geld

- Beträge ausschließlich als `decimal.Decimal`. `float` ist in `backend/app/` verboten.
- Datenbank: `NUMERIC(19,4)`. JSON: Beträge als String (`"125.30"`), nie als Zahl.
- Gerundet wird nur über die zentrale Funktion in `kern/geld`. Nirgends sonst `quantize`.

### Datum und Fristen

- Fachliche Daten als `datetime.date`. Zeitstempel als `datetime` mit Zeitzone UTC.
- Fristen werden aus Ereignissen berechnet, nie gespeichert.

### Buchungen

- Buchungen und Postings werden nie geändert oder gelöscht. Ein Erfassungsfehler wird nur durch Storno und Neubuchung korrigiert.
- Differenzen der Berechnung für einen festgeschriebenen Zeitraum gleicht die nächste Festschreibung mit einer Korrekturbuchung aus (Fachkonzept E-25, Kap. 5.2 Schritt 7). Sie ist eine neue Buchung und ändert keine bestehende. Buchungen einer Festschreibung werden nie storniert (E-28).
- Die Summe der Postings je Buchung ist null. Der Datenbank-Constraint dafür wird nie entfernt, deaktiviert oder umgangen.

### Recht

- Rechtsregeln werden nur so umgesetzt, wie sie im Fachkonzept stehen. Keine Normen erfinden, keine Normen aus dem Gedächtnis ergänzen.
- Jede Funktion, die eine Rechtsregel umsetzt, nennt die Norm im Docstring (z. B. `§ 367 Abs. 1 BGB`).
- Offene Prüfpunkte (P-xx im Fachkonzept) nicht eigenmächtig entscheiden. Sie werden konfigurierbar umgesetzt, mit dem Default aus dem Fachkonzept.

### Stammdaten

- Basiszinssatz, Pfändungsfreigrenzen, Feiertage, Gerichte und Löschfristen kommen nur aus `stammdaten/*.yaml`. Nie im Code hartkodieren.
- Fehlt ein gültiger Stammdatensatz für einen Stichtag: Fehler werfen, nicht schätzen.

### Golden Files

- `tests/golden/<modul>/` enthält zwei Sorten in getrennten Ordnern:
  - `real/`: anonymisierte reale Fälle. Die Erwartungswerte stammen aus der Aufstellung des Gläubigers. Wo die Aufstellung nachweislich falsch rechnet, gilt der vom Maintainer nachgerechnete Wert; die YAML-Datei vermerkt jede solche Abweichung im Block `abweichungen`. Das Programm bildet Rechenfehler von Gläubigern nicht nach.
  - `konstruiert/`: ausgedachte Daten, keine Daten aus realen Aufstellungen. Die Erwartungswerte berechnet eine KI außerhalb der Sitzung, die den Programmcode schreibt, auf zwei voneinander unabhängigen Wegen, etwa Tabellenkalkulation mit Formeln und exakte Dezimalrechnung. Beide müssen centgenau übereinstimmen, der ungerundete Zins im Rechenweg in allen angegebenen Stellen. Nie mit dem Programm. Konstruierte Fälle brauchen keine Prüfung und keine Freigabe durch den Maintainer.
- Jede YAML-Datei nennt ihre Sorte und die Quelle ihrer Erwartungswerte. Rechenweg und Anrechnung in den CSV-Dateien neben der YAML-Datei tragen dieselbe Kennung und gehören zu den Erwartungswerten, ebenso der Block `abweichungen` (Fachkonzept Kap. 12).
- Erwartungswerte realer Fälle ändern ausschließlich Menschen. Eine KI überträgt nur freigegebene Werte, berechnet sie nie mit dem Programm und ändert sie nie ohne neue Freigabe.
- Erwartungswerte konstruierter Fälle ändern sich nur durch eine neue Berechnung auf beiden Wegen wie oben, mit Begründung im Pull Request.
- Schlägt ein Golden-File-Test fehl, wird der Code korrigiert, nie die Erwartung. Hältst du die Erwartung für falsch: anhalten, Begründung schreiben, auf Entscheidung warten.
- Tests nicht überspringen, nicht als `xfail` markieren, Toleranzen nicht erhöhen.

### Sicherheit und Datenschutz

- Keine Secrets im Repository. Konfiguration über Umgebungsvariablen; Vorlage ist `.env.example`.
- Standardbindung an `127.0.0.1`. Compose veröffentlicht ohne Heimnetz-Betrieb keinen Port außerhalb von `127.0.0.1`; im Heimnetz-Betrieb nur den HTTPS-Dienst (Fachkonzept E-49). Nichts wird ins Internet freigegeben.
- Passwörter mit Argon2id. Dokumente mit AES-256-GCM nach dem Schlüsselmodell im Fachkonzept (Kapitel 11).
- Keine eigene Kryptografie, nur etablierte Bibliotheken (`cryptography`, `argon2-cffi`).
- MCP-Server und Chat haben keinen Zugriff auf Konten, Liquiditätsrechnung, Forderungen und Depot (Fachkonzept Kap. 11.1).
- Logs enthalten keine personenbezogenen Daten: keine Namen, IBANs, Aktenzeichen, keine Beträge mit Personenbezug.
- In Tests, Fixtures und Beispielen nur erfundene oder anonymisierte Daten.

### Lizenzen

- Jede Quelldatei beginnt mit `SPDX-License-Identifier: AGPL-3.0-or-later`.
- Erlaubte Lizenzen für Abhängigkeiten: MIT, MIT-0, BSD, 0BSD, ISC, Apache-2.0, MPL-2.0, PSF-2.0, PostgreSQL, OLDAP-2.8, OFL-1.1, Zlib, Unicode-3.0, Public Domain, LGPL, GPL-3.0, AGPL-3.0. KERN-UX (EUPL-1.2) nur unverändert.
- Die Liste gilt für alle Abhängigkeiten des Projekts, einschließlich der nativen Bibliotheken, die ein Paket mitbringt (z. B. libpq in `psycopg-binary`). Sie gilt nicht für das Betriebssystem des Docker-Basis-Images; dafür gelten dessen eigene Lizenzhinweise (Debian: `/usr/share/doc/*/copyright`), die mit dem Image ausgeliefert und nicht gegen die Liste geprüft werden.
- Bringt ein Paket native Bibliotheken mit, nennt der Pull Request deren Lizenzen, weil der Lizenztest nur die Python-Metadaten liest. Die Bibliotheken gehören in die `THIRD-PARTY-LICENSES` (Fachkonzept 11.3).
- Für gebündelte native Bibliotheken gilt die Lizenz, die das Ursprungsprojekt für die Bibliothek erklärt. Lizenzen einzelner Dateien darin werden nicht gegen diese Liste geprüft; ihre Lizenz- und Hinweistexte werden vollständig in `THIRD-PARTY-LICENSES` übernommen.
- Verbotene Lizenzen für Abhängigkeiten: proprietär, SSPL, BUSL, Commons Clause, Creative Commons mit NC, GPL-2.0-only, unklare Lizenz.
- Die CI prüft die Lizenzen aller Python-Abhängigkeiten gegen diese Liste (`tests/test_lizenzen.py`). Neue Lizenzen kommen nur durch eine Änderung dieser Liste dazu, nie durch eine Ausnahme im Test.
- AGPL § 13: Die Oberfläche verlinkt auf den Quellcode der laufenden Version. Dieser Link wird nicht entfernt.

## Arbeitsweise

- Arbeitssprache ist Deutsch: Nachrichten an den Maintainer, Pull-Request-Beschreibungen, Commit-Nachrichten (nach dem Präfix der Conventional Commits), Kommentare, Docstrings, Testnamen und Texte der Oberfläche. Englisch nur für feste technische Begriffe, Bezeichner und wörtliche Ausgaben von Werkzeugen. Das gilt auch nach einer Zusammenfassung des bisherigen Verlaufs.
- Rechenlogik: erst den Test (aus dem Fachkonzept oder einem Golden File), dann den Code.
- Ein Thema pro Pull Request. Keine Umbauten nebenbei.
- Vor jedem Commit müssen diese Prüfungen grün sein: `ruff check`, `ruff format --check`, `pyright`, `pytest`.
- Commits nach Conventional Commits, mit DCO-Sign-off (`git commit -s`).
- KI-Beteiligung wird über `Co-Authored-By` angegeben. Commit-Nachrichten und PR-Beschreibungen enthalten keine Sitzungslinks (z. B. `Claude-Session: …`).
- Bezeichner: Fachbegriffe deutsch wie im Fachkonzept (`Akte`, `Bestandteil`, `Anrechnung`, `Zinsregel`), technische Begriffe englisch. Keine Umlaute in Bezeichnern (`glaeubiger`).
- Datenbankänderungen nur über Alembic-Migrationen. Gemergte Migrationen werden nie geändert.
- Bei Unklarheit fragen statt raten. Annahmen im Pull Request ausdrücklich nennen.

## Verzeichnisstruktur

```
backend/
  app/
    api/              # FastAPI-App, Registrierung der Router
    kern/
      db/             # Basis der Modelle, Betragstyp, Engine, Sitzung, Bootstrap der Datenbankrollen
      geld/           # Decimal-Hilfen, zentrale Rundung
      haushalt/       # Haushalt als Installationseinheit
      ledger/         # Konten, Buchungen, Postings, Invarianten
      stammdaten/     # Laden und Validieren der YAML-Dateien
      import_/        # CSV, CAMT.053
      dokumente/      # Vorlagen, PDF, Verschlüsselung
      sicherheit/
      dashboard/      # Widget-Registrierung
    rechenwerk/       # Begriffe und Eingaben der Berechnung, Fristende
      zinsen/
      anrechnung/
      verjaehrung/
    module/
      verbindlichkeiten/
        domain/       # Akte, Ereignis, Titel, Vertreter, Wiedervorlage
        fristen/      # Fristenkatalog
        api/
      konten/         # M9f, je Modul mit eigenem api/
      liquiditaet/
      forderungen/    # M9h
      depot/          # M9i
  migrations/
  tests/
    kern/
    rechenwerk/
    module/
      verbindlichkeiten/
    property/
    golden/
      verbindlichkeiten/
frontend/
  src/
    kern/
    module/
      verbindlichkeiten/
stammdaten/
vorlagen/
  verbindlichkeiten/
  forderungen/    # M9h
installer/
  linux/
  macos/
  windows/
docs/
```

## Prüfauftrag für Reviews (zweite KI, Community)

Prüfe den Pull Request gegen `docs/fachkonzept.md` und diese Datei. Melde mindestens:

1. `float` oder Rundung außerhalb von `kern/geld`
2. Rechtsregel ohne Normzitat oder abweichend vom Fachkonzept
3. Geänderte Erwartungswerte in `tests/golden/`, auch in den CSV-Dateien zu Rechenweg und Anrechnung und im Block `abweichungen`
4. Änderung bestehender Buchungen statt Storno oder Korrekturbuchung; Storno einer Buchung, die eine Festschreibung erzeugt hat
5. Hartkodierte Stammdaten (Zinssätze, Freigrenzen, Stichtage)
6. Personenbezogene Daten in Logs, Tests oder Beispielen
7. Neue Abhängigkeit ohne Lizenzangabe oder mit verbotener Lizenz
8. Offene Ports, Secrets, eigene Kryptografie
9. Geänderte Rechenlogik ohne passenden Test
10. Verletzte Modulgrenzen: Kern importiert ein Modul, Module importieren sich gegenseitig, Fachlogik im Kern, Datenbank, API oder ein Modul im Rechenwerk

Ordne jeden Fund als „blockierend“ oder „Hinweis“ ein. Keine Zusammenfassung des Pull Requests, kein Lob, nur Funde mit Datei und Zeile.
