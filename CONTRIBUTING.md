# Mitwirken am Finanzmanager

Das Projekt steht in der Konzeptphase. Fachliche Grundlage ist [docs/fachkonzept.md](docs/fachkonzept.md). Die Arbeitsregeln in [CLAUDE.md](CLAUDE.md) gelten für Menschen genauso wie für KI. Für den Umgang miteinander gilt der [Verhaltenskodex](CODE_OF_CONDUCT.md).

## Bevor du loslegst

- Für alles, was über einen Tippfehler hinausgeht: erst ein Issue, dann ein Pull Request.
- Fachliche Fragen (Zinsen, Anrechnung, Fristen, Verjährung) werden im Fachkonzept entschieden, nicht im Code. Änderungen daran bitte zuerst als Issue vorschlagen.
- Keine echten personenbezogenen Daten oder Finanzdaten in Issues, Pull Requests, Tests oder Beispielen.

## Developer Certificate of Origin (DCO)

Jeder Commit braucht einen Sign-off. Damit bestätigst du nach dem [Developer Certificate of Origin 1.1](https://developercertificate.org/), dass du den Beitrag einreichen darfst und er unter der Projektlizenz steht.

```bash
git commit -s -m "feat(verbindlichkeiten): Zinsregel für Kostenfestsetzung"
```

Das ergänzt die Zeile `Signed-off-by: Vorname Nachname <mail@example.org>`. Name und E-Mail müssen zum Autor des Commits passen, sonst schlägt die DCO-Prüfung im Pull Request fehl.

Sign-off vergessen?

- letzter Commit: `git commit --amend -s --no-edit`
- mehrere Commits: `git rebase --signoff main`

Danach den eigenen Branch mit `git push --force-with-lease` aktualisieren.

**KI-gestützte Beiträge** sind willkommen. Den Sign-off gibst trotzdem du, und damit trägst du die Verantwortung für den Inhalt. Nenne das verwendete Werkzeug in der Beschreibung des Pull Requests.

## Ablauf

1. Repository forken, Branch von `main` anlegen.
2. Ein Thema pro Pull Request.
3. Commit-Nachrichten nach [Conventional Commits](https://www.conventionalcommits.org/), z. B. `fix(kern): …`, `docs: …`.
4. Vor dem Push müssen alle Prüfungen grün sein (siehe unten).
5. Pull Request mit ausgefüllter Vorlage öffnen.
6. Gemergt wird per Squash, nachdem die CI grün ist und alle Review-Kommentare erledigt sind.

Workflows aus Forks laufen erst nach Freigabe durch den Maintainer.

## Entwicklungsumgebung

Voraussetzung ist [uv](https://docs.astral.sh/uv/). Es installiert die passende Python-Version und alle Werkzeuge in den Versionen aus `backend/uv.lock`.

```bash
cd backend
uv sync
uv run ruff check          # Lint
uv run ruff format --check # Formatierung
uv run pyright             # Typprüfung (strict)
uv run lint-imports        # Modulgrenzen
uv run pytest              # Tests, einschließlich der Regeln aus CLAUDE.md
```

Optional führt [pre-commit](https://pre-commit.com/) dieselben Prüfungen vor jedem Commit aus: `uv tool install pre-commit`, dann im Repository `pre-commit install`.

### Oberfläche

Voraussetzung ist Node.js in der Version aus `frontend/.nvmrc`. Die Typen der Schnittstelle entstehen aus `frontend/openapi.json` und werden nie von Hand geschrieben; nach einer Änderung an der API die Datei neu erzeugen.

```bash
cd backend && uv run python -m app.api.openapi > ../frontend/openapi.json
cd frontend
npm ci
npm run typecheck   # kopiert KERN, prüft Lizenzen, erzeugt die Typen, dann TypeScript strict
npm test            # Tests, einschließlich der Prüfung auf Barrieren (axe-core)
npm run dev         # Entwicklungsserver an 127.0.0.1:5173; /api geht an 127.0.0.1:8000
```

Das Backend dazu: `uv run uvicorn app.api:erzeuge_app --factory --host 127.0.0.1 --port 8000`.

### Test-Datenbank

Die Tests laufen gegen echtes PostgreSQL 18, weil die Datenbank die Regeln des Buchungskerns selbst erzwingt. Ohne Datenbank schlagen `pytest` und der pre-commit-Hook fehl; Datenbanktests werden nicht übersprungen.

1. PostgreSQL 18 starten, nur an `127.0.0.1`, mit Passwort-Anmeldung, und zwar einen eigenen Cluster nur für Tests: entweder ein lokal installiertes PostgreSQL 18, auf dem keine Finanzmanager-Instanz läuft, oder:

   ```bash
   docker run --rm -d --name fm-test-db -p 127.0.0.1:5433:5432 \
     -e POSTGRES_PASSWORD=<selbst gewählt> postgres:18.7
   ```

   Port 5433, damit der Test-Cluster nicht mit einer Instanz auf 5432 verwechselt wird.

2. Die Adresse eines Superusers setzen (Vorlage: `.env.example`):

   ```bash
   export FINANZMANAGER_TEST_ADMIN_DATABASE_URL=postgresql+psycopg://postgres:<passwort>@127.0.0.1:5433/postgres
   ```

3. Für die Tests von Sichern und Wiederherstellen das Verzeichnis mit `pg_dump` und `pg_restore` 18 setzen; ohne die Variable schlagen diese Tests fehl:

   ```bash
   export FINANZMANAGER_TEST_PG_BIN=/usr/lib/postgresql/18/bin   # Debian/Ubuntu, Paket postgresql-client-18
   ```

Jede Testsitzung legt über das Bootstrap-Skript die Rollen `finanzmanager_owner` und `finanzmanager_app` sowie eine eigene Datenbank `fm_test_<zufall>` an und löscht die Datenbank am Ende wieder. Die Tests laufen als Laufzeitrolle `finanzmanager_app`. Rollen gelten für den ganzen Cluster, und jede Testsitzung setzt ihre Passwörter neu. Deshalb:

- nie gegen den Cluster einer echten Instanz testen; liegt dort eine Datenbank, die einer der beiden Rollen gehört oder ihnen Rechte gibt, brechen die Tests ab,
- nicht zwei Testläufe gleichzeitig gegen denselben Server starten.

Die Property-Tests mit Datenbank laufen lokal gründlich (Profil `db-gruendlich`); die CI setzt `FINANZMANAGER_HYPOTHESIS_DB_PROFIL=db-ci` mit weniger Beispielen.

### Gotenberg für Tests

Die Tests von `kern/dokumente` wandeln ein Word-Dokument mit einem echten Gotenberg in ein PDF um. Ohne Gotenberg schlagen sie fehl; sie werden nicht übersprungen.

```bash
docker run --rm -d --name fm-test-gotenberg -p 127.0.0.1:3001:3000 gotenberg/gotenberg:8.40.0-libreoffice
export FINANZMANAGER_TEST_GOTENBERG_URL=http://127.0.0.1:3001
```

Port 3001, damit der Test-Gotenberg nicht mit einem anderen Dienst auf 3000 verwechselt wird. Die Tests schicken nur ausgedachte Daten.

## Schnittstelle (FastAPI)

Eine Abhängigkeit mit `yield`, die festschreibt (etwa `session.commit()` nach dem `yield`), bekommt `scope="function"`:

```python
Sitzung = Annotated[Session, Depends(sitzung, scope="function")]
```

Ohne diese Angabe beendet FastAPI (ab 0.118) eine solche Abhängigkeit erst, nachdem die Antwort gesendet ist. Dann sieht ein Client nach einer Antwort 201 die Änderung womöglich noch nicht, und ein gescheiterter Commit kommt als Erfolg an (Entscheidung vom 09.12.2026, Fund aus #94).

## Testfälle (Golden Files)

Die Testfälle unter `tests/golden/` gibt es in zwei Sorten: reale Fälle aus echten, anonymisierten Forderungsaufstellungen und konstruierte Fälle mit ausgedachten Daten (Fachkonzept Kap. 12). Erwartungswerte realer Fälle ändern ausschließlich Menschen, und zwar der Maintainer. Die Erwartungswerte konstruierter Fälle berechnet eine KI außerhalb der Sitzung, die den Programmcode schreibt, auf zwei voneinander unabhängigen Wegen, die centgenau übereinstimmen, nie mit dem Programm und ohne Freigabe durch den Maintainer; geändert werden sie nur durch eine neue Berechnung auf beiden Wegen, mit Begründung im Pull Request. Rechnet eine Aufstellung nachweislich falsch, gilt der vom Maintainer nachgerechnete Wert, und der Fall vermerkt die Abweichung; auch eine fehlerhafte Aufstellung taugt deshalb als Testfall. Wenn du einen realen Fall beisteuern möchtest, nutze die Issue-Vorlage „Rechenfehler“ und entferne vorher alle personenbezogenen Daten.

## Sprache

Issues, Pull Requests und Dokumentation auf Deutsch. Im Code: Fachbegriffe deutsch, technische Begriffe englisch, keine Umlaute in Bezeichnern (siehe [CLAUDE.md](CLAUDE.md)).

## Lizenz

Mit deinem Beitrag stimmst du zu, dass er unter der GNU Affero General Public License, Version 3 oder später, veröffentlicht wird.
