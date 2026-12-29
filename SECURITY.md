# Sicherheitsrichtlinie

## Sicherheitslücken melden

Bitte melde Sicherheitslücken **nicht** über öffentliche Issues, Pull Requests oder Diskussionen.

Nutze stattdessen die vertrauliche Meldefunktion von GitHub:
[Sicherheitslücke melden](https://github.com/hpdeising/Finanzmanager/security/advisories/new)

Hilfreich sind:

- betroffene Version oder Commit
- Beschreibung der Lücke und mögliche Auswirkungen
- Schritte zum Nachvollziehen

Bitte keine echten personenbezogenen Daten oder Finanzdaten in die Meldung aufnehmen.

## Was danach passiert

- Meldungen werden vertraulich behandelt und vorrangig bearbeitet.
- Das Projekt wird ehrenamtlich gepflegt. Feste Reaktionszeiten können wir nicht zusagen.
- Details werden erst veröffentlicht, wenn eine Korrektur verfügbar ist. Auf Wunsch wirst du im Advisory genannt.

## Unterstützte Versionen

Unterstützt wird die jeweils jüngste veröffentlichte Fassung. Sicherheitskorrekturen kommen als neue Fassung; ältere Fassungen bekommen keine.

## Prüfung der Abhängigkeiten

Dependabot schlägt neue Fassungen der Abhängigkeiten vor. Vor jedem Release gleicht der Workflow „Veröffentlichen“ die eigenen und die mitgenutzten Images (PostgreSQL, Gotenberg, Caddy) mit einer Schwachstellen-Datenbank ab:

- **Eigene Images:** Eine bekannte Schwachstelle der Stufe „hoch“ oder „kritisch“, für die es eine korrigierte Fassung gibt, verhindert das Release.
- **Mitgenutzte Images:** Sie verhindert das Release, sobald der Hersteller das Image neu gebaut hat. Vorher können wir sie dort nicht beheben; eine veröffentlichte Fassung kann deshalb bekannte Schwachstellen in diesen Images enthalten.

Begründete Ausnahmen mit Ablaufdatum stehen in [`schwachstellen-ausnahmen.toml`](.github/skripte/schwachstellen-ausnahmen.toml). Die jüngste veröffentlichte Fassung und der Stand von `main` werden jede Woche erneut geprüft. Ein öffentliches Issue nennt dann, was ein Release verhindern würde, und je mitgenutztem Image die Zahl der übrigen Funde.

## Geltungsbereich

| Gehört dazu | Gehört nicht dazu |
|---|---|
| Code in diesem Repository | Lücken in fremden Abhängigkeiten; bitte beim jeweiligen Projekt melden, ein Hinweis an uns ist willkommen |
| Installer und Docker-Konfiguration | Betrieb entgegen der Dokumentation, z. B. mit ins Internet freigegebenen Ports |
| Verschlüsselung, Anmeldung, Rechteprüfung | Rechenfehler bei Zinsen, Anrechnung oder Fristen; dafür gibt es die Issue-Vorlage „Rechenfehler“ |
