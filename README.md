# Finanzmanager

Selbst gehostete, modulare Finanzverwaltung für Privatpersonen.

> **Status: in Entwicklung.** Ein Testbetrieb auf dem eigenen Rechner ist möglich (Abschnitt „Ausprobieren“). Für echte Daten ist die Software noch nicht freigegeben: Installer und die Prüfung der Systemverschlüsselung folgen erst.

## Worum es geht

Der Finanzmanager besteht aus einem gemeinsamen Kern und Fachmodulen. Das erste Modul **Verbindlichkeiten** hilft Privatpersonen, eigene Schulden und titulierte Altlasten nachvollziehbar zu verwalten:

- Restschuld, aufgeteilt in Hauptforderung, Zinsen und Kosten
- Zinsberechnung mit historischem Basiszinssatz
- Anrechnung von Teilzahlungen nach § 367 BGB bzw. § 497 Abs. 3 BGB
- Fristen und Verjährung, abgeleitet aus erfassten Ereignissen
- Abgleich mit der Forderungsaufstellung des Gläubigers
- Nachwirkung nach dem Ausgleich: Titelherausgabe, Schuldnerverzeichnis, Auskunfteien
- Schreiben als DOCX und PDF

Dazu kommen vier weitere Module:

- **Konten:** heutiger Kontostand genügt, Umsätze aus CSV und CAMT.053 oder von Hand, auch nachträglich ältere, Kategorien, Monatsbudgets; jedes Konto in seiner Währung, Summen in Euro. Unterkonten und Töpfe erkennt es aus der Datei, Auszüge von Revolut ohne Zuordnung der Spalten, auch die eines Geldmarktfonds, mit Zinsen, Gebühren und Einfluss des Wechselkurses
- **Liquidität:** frei verfügbar je Monat, Vorschau über zwölf Monate, „Was wäre, wenn“
- **Eigene Forderungen:** offener Betrag mit Zinsen, Zahlungen, Verjährung, zwei Schreiben
- **Depot:** Bestand, Einstand, Kurse und Ausschüttungen als Tabelle zum Sortieren, Filtern und Speichern, dazu Ertrag und eigene Ziele; auf Wunsch holt es Tagesschlusskurse von einer Quelle deiner Wahl. Auszüge von Revolut liest es ohne Zuordnung der Spalten

Ein Modul für Sachwerte ist noch offen.

## Grundsätze

- Selbst gehostet, Betrieb nur im eigenen Netz, keine Cloud
- Keine Bankanbindung im ersten Release; Zahlungen kommen per CSV- oder CAMT.053-Import
- Doppelte Buchführung als Fundament
- Barrierearme Oberfläche auf Basis von KERN-UX ([Erklärung zur Barrierefreiheit](ACCESSIBILITY.md))

## Ausprobieren

Zum Testen auf dem eigenen Rechner, ohne Programmierkenntnisse:

1. **Docker installieren:** unter Windows und macOS [Docker Desktop](https://docs.docker.com/desktop/), unter Linux Docker Engine mit dem Compose-Plugin. Nötig sind Docker Engine 25 und Docker Compose 2.24 oder neuer.
2. **Den Finanzmanager herunterladen:** auf GitHub unter „Code“ → „Download ZIP“ und entpacken, oder per `git clone`.
3. **Starten:** im entpackten Ordner ein Terminal öffnen und
   - unter Linux und macOS `./ausprobieren.sh`,
   - unter Windows in PowerShell `powershell -ExecutionPolicy Bypass -File .\ausprobieren.ps1`

   eingeben. Unter Windows blockiert die Ausführungsrichtlinie ein heruntergeladenes Skript, wenn man es nur mit `.\ausprobieren.ps1` aufruft; der längere Befehl erlaubt es für diesen einen Aufruf. Beim ersten Start legt das Skript eine Datei `.env` mit zufälligen Passwörtern und einem **Einmalcode** an und baut die Programme aus dem Quellcode; das dauert einige Minuten. Am Ende zeigt es die Adresse und den Einmalcode an. Dazu lädt Docker den PDF-Dienst Gotenberg herunter; er belegt rund 2,5 GB Speicherplatz.
4. **Öffnen:** im Browser <http://127.0.0.1:8080>. Beim ersten Aufruf fragt der Finanzmanager nach dem Einmalcode aus dem Terminal und nach dem Bundesland und legt deinen Zugang an: einen Anmeldenamen und ein Passwort mit mindestens 12 Zeichen. Der Einmalcode sorgt dafür, dass nur du den Haushalt einrichtest; danach verfällt er. Dann zeigt der Finanzmanager deinen **Wiederherstellungsschlüssel**: Schreib ihn auf und gib ihn zur Bestätigung noch einmal ein. Mit ihm setzt du über „Passwort vergessen?“ ein neues Passwort; ohne Passwort und ohne Schlüssel bleibt nur, alle Daten zu löschen (Schritt 7). Passwort und Schlüssel änderst du unter „Zugang“. Nach 30 Minuten ohne Aktivität oder spätestens nach 12 Stunden meldet der Finanzmanager dich ab.
5. **Beispielakte (optional):** Nach Schritt 4 legt `docker compose exec backend python -m app.module.verbindlichkeiten.beispiel` eine Akte mit erfundenen Daten an (Aktenzeichen GK-0001, ein Vollstreckungsbescheid mit Zinsen, Kosten und zwei Zahlungen). Ein zweiter Aufruf legt keine zweite an.
6. **Stoppen:** `docker compose down`. Die Daten bleiben erhalten; der nächste Start (Schritt 3) macht dort weiter.
7. **Alle Daten löschen:** `docker compose down --volumes`. Das löscht den ganzen Haushalt mit Datenbank und Dokumenten; die Sicherungen im Ziel der Sicherungen (Vorgabe: Ordner `sicherungen`) bleiben. Sollen auch sie weg, lösche sie danach dort. Aus der Oberfläche heraus lässt sich ein Haushalt nicht löschen.

**Dokumente:** In einer Akte lädst du unter „Dokumente“ PDF-, JPEG- und PNG-Dateien bis 20 MiB hoch, auf Wunsch als Beleg zu einem Ereignis. Der Finanzmanager speichert sie verschlüsselt im Docker-Volume `dokumente`; öffnen kann sie nur, wer angemeldet ist. Schritt 7 löscht auch sie. Ein Dokument löschst du endgültig in der Akte; in älteren Sicherungen bleibt es bis zu deren Ablauf. Eine Akte ohne Buchungen, etwa eine irrtümlich angelegte, löschst du unter „Akte löschen“ samt Ereignissen und Dokumenten; eine Akte mit Buchungen lässt sich nur schließen. Wurde sie irrtümlich angelegt, schließt du sie dort „als irrtümlich angelegt“: Der Finanzmanager storniert dann alle ihre Buchungen, die Akte nimmt nichts mehr an und erscheint nur noch mit dem Filter „auch irrtümlich angelegte“ in der Aktenliste.

**Mehrere Personen:** Eingerichtet ist der Haushalt zunächst für dich allein; dein Zugang ist Verwalter. Weitere Personen lädst du auf der Seite „Haushalt“ ein: Der Finanzmanager zeigt einen Einladungscode, der einmal und 24 Stunden gilt. Die Person öffnet die Adresse, wählt „Einladung annehmen“ und legt mit dem Code ihren eigenen Zugang und Wiederherstellungsschlüssel an. Bei der ersten Einladung wählst du die Betriebsart: „Gemeinsam“ (alle Personen sehen und bearbeiten alle Akten) oder „Getrennt“ (jede Person sieht nur ihre eigenen Akten und die, die ihr jemand freigibt). Von „Gemeinsam“ kannst du später auf „Getrennt“ umstellen, zurück geht es nicht. Installer und Update fragen nach der Betriebsart nicht. Eine Person entfernst du auf derselben Seite: Ihr Zugang ist sofort gesperrt; der Finanzmanager verschlüsselt die Dokumente mit einem neuen Schlüssel und sichert, sobald das fertig ist. Ältere Sicherungen öffnet ihr bisheriges Passwort weiter, bis sie ablaufen. Wer an das Sicherungsziel kommt und dieses Passwort kennt, kann sie lesen; vorher löschen lassen sie sich nur von Hand im Sicherungsziel.

**Sichern:** Der Finanzmanager sichert Datenbank und Dokumente verschlüsselt in eine Datei im Ziel der Sicherungen, ohne dein Zutun:

- **täglich** um 3:30 Uhr. War der Rechner um diese Zeit aus, holt er die Sicherung beim nächsten Start nach. Scheitert sie, etwa weil das NAS nicht erreichbar ist, versucht er es nach einer Stunde wieder.
- **sofort**, wenn du Passwort oder Wiederherstellungsschlüssel änderst, und zeigt dann den Namen der neuen Sicherung. Scheitert das, sagt er es dir, und du sicherst selbst. Ebenso, wenn eine Person eine Einladung annimmt, und nach dem Entfernen einer Person, sobald die Dokumente neu verschlüsselt sind.

Selbst sicherst du jederzeit mit `./sichern.sh` (unter Windows `powershell -ExecutionPolicy Bypass -File .\sichern.ps1`). Öffnen lässt sich eine Sicherung nur mit dem Passwort oder dem Wiederherstellungsschlüssel, die beim Sichern galten, und zwar von jeder Person, die damals zum Haushalt gehörte; jede öffnet die ganze Sicherung, auch die Akten der anderen. Behalten werden je eine Sicherung der 7 jüngsten Tage und der 4 jüngsten Wochen, an denen gesichert wurde; ältere löscht die nächste Sicherung.

**Warnung, wenn die Sicherung ausbleibt:** Die Übersicht zeigt im Widget „Sicherung“, wann zuletzt gesichert wurde. Ist der letzte Versuch gescheitert, die letzte Sicherung älter als 36 Stunden oder gibt es noch keine, steht über jeder Seite eine Warnung mit dem Grund und dem Rat zu `./sichern.sh` (unter Windows `sichern.ps1`). Sie lässt sich nicht wegklicken und verschwindet mit der nächsten erfolgreichen Sicherung.

**Ziel der Sicherungen:** Vorgabe ist der Ordner `sicherungen` im Ordner des Finanzmanagers. Fällt der Rechner aus, ist er mit weg; wähle deshalb besser eine externe Platte oder ein NAS. Dazu in der `.env` die Zeile `FINANZMANAGER_SICHERUNGSZIEL=` auf den Ordner setzen, ohne Anführungszeichen, etwa `FINANZMANAGER_SICHERUNGSZIEL=/media/platte/finanzmanager` oder unter Windows `FINANZMANAGER_SICHERUNGSZIEL=E:\Finanzmanager`, und neu starten (Schritt 3). Das Ziel muss beim Start eingehängt sein. Anlegen tut das Skript nur die Vorgabe `sicherungen`; einen eigenen Ordner legst du vorher selbst an. Fehlt er, hört das Skript auf, bevor es etwas ändert: „Ziel fehlt: Ist die Platte oder das NAS eingehängt?“ Ebenso, wenn er unter `/mnt`, `/media` oder `/run/media` (Linux) oder `/Volumes` (macOS) liegt und dort gerade kein Laufwerk eingehängt ist, wie bei `install.sh`. Im Ziel legt es die Datei `finanzmanager-sicherungsziel.txt` an, bitte nicht löschen: Der Finanzmanager sichert nur in einen Ordner, in dem sie liegt. Fehlt sie, etwa weil die Platte oder das NAS gerade nicht eingehängt ist und der Ordner leer auf der Systemplatte liegt, sichert er nicht und meldet „Ziel nicht eingehängt oder falsch gewählt“; `sichern.sh` ebenso. Der nächste Start mit `ausprobieren.sh` oder `install.sh` legt sie wieder an. Ist eine veröffentlichte Fassung installiert (Images in der `.env`), hört `ausprobieren.sh` auf und verweist auf `install.sh`. Die Uhrzeit der täglichen Sicherung stellst du mit `FINANZMANAGER_SICHERUNG_UHRZEIT=` ein (`HH:MM`). Fehlen die beiden Zeilen in einer älteren `.env`, ergänze sie. Schritt 7 löscht das Ziel nicht.

**Wiederherstellen:** `./wiederherstellen.sh sicherungen/<Datei>` (unter Windows `powershell -ExecutionPolicy Bypass -File .\wiederherstellen.ps1 sicherungen\<Datei>`; bei einem anderen Ziel dessen Ordner statt `sicherungen`) fragt nach Passwort oder Wiederherstellungsschlüssel aus der Zeit der Sicherung. Das Skript hält den Finanzmanager an, prüft die Sicherung und ersetzt erst dann alle Daten durch ihren Stand; schlägt eine Prüfung fehl, bleibt alles, wie es war. Danach meldest du dich neu an. Den Stand der Sicherung für die Warnung übernimmt der Finanzmanager aus dem laufenden Bestand, nicht aus der Sicherung. Bringt die Sicherung eine Person zurück, die inzwischen entfernt ist, nennt das Skript ihren Anmeldenamen und stellt nur wieder her, wenn du mit „ja“ antwortest; ihr Passwort öffnet dann wieder den Finanzmanager. Danach erinnert die Oberfläche den Verwalter daran, sie auf der Seite „Haushalt“ erneut zu entfernen oder ausdrücklich zu behalten. Soll die Person bleiben, behält er sie dort mit „Behalten“; dann verschwindet der Hinweis.

**Sicherung probeweise prüfen:** `./wiederherstellen.sh --nur-pruefen sicherungen/<Datei>` (unter Windows `powershell -ExecutionPolicy Bypass -File .\wiederherstellen.ps1 sicherungen\<Datei> -NurPruefen`) macht dieselben Prüfungen, ersetzt aber nichts: Der Finanzmanager läuft weiter, und niemand wird abgemeldet. So siehst du, ob sich eine Sicherung im Ernstfall öffnen und einspielen lässt, etwa nach einem neuen Passwort. Ohne Datei prüft `./wiederherstellen.sh --nur-pruefen` die jüngste Sicherung im Ziel (unter Windows `-NurPruefen` ohne Datei). Mit `--nur-schluessel` (unter Windows `-NurSchluessel`) öffnet nur der Wiederherstellungsschlüssel die Sicherung, nicht das Passwort: So prüfst du, ob der aufgeschriebene Schlüssel stimmt.

Ist Port 8080 belegt, in der `.env` eine Zeile `FINANZMANAGER_PORT=8081` ergänzen und neu starten.

**Umstieg von PostgreSQL 16 auf 18:** Der Testbetrieb nutzt jetzt PostgreSQL 18. Wer schon mit einer früheren Fassung (PostgreSQL 16) getestet hat, löscht die alten Testdaten vorher mit `docker compose down --volumes`, noch mit der alten Fassung. Ist die neue Fassung schon da, entfernt `docker volume rm finanzmanager_daten` die alten Testdaten. Die Testdaten gehen dabei verloren; eine Übernahme gibt es nicht.

**Umstieg auf die Fassung mit Anmeldung:** Wer schon mit einer Fassung ohne Anmeldung getestet hat, hat einen Haushalt ohne Benutzer und kann sich nicht anmelden. Dann die alten Testdaten mit `docker compose down --volumes` löschen und neu starten; eine Übernahme gibt es nicht.

**Umstieg auf die Fassung mit Wiederherstellungsschlüssel:** Wer schon mit Anmeldung getestet hat, meldet sich nach dem Neustart einmal neu an und bekommt dabei seinen Wiederherstellungsschlüssel. Die Daten bleiben erhalten.

**Wichtig:** Die tägliche Sicherung läuft nur, solange der Finanzmanager läuft. Der Testbetrieb ist nur auf diesem Rechner erreichbar (`127.0.0.1`), nicht im Netz; für den Zugriff von anderen Geräten im Heimnetz siehe „Betrieb im Heimnetz“. Die Datenbank selbst ist nicht verschlüsselt; wer echte Daten eingibt, schützt den Rechner mit Systemverschlüsselung (BitLocker, FileVault, LUKS) und wählt als Ziel der Sicherungen eine externe Platte oder ein NAS.

## Installieren unter Linux

**Veröffentlichte Fassung:** Auf GitHub unter „Releases“ das Archiv `finanzmanager-<Fassung>.tar.gz` und die Datei `finanzmanager-<Fassung>.tar.gz.sha256` laden, mit `sha256sum -c finanzmanager-<Fassung>.tar.gz.sha256` prüfen und mit `tar xzf finanzmanager-<Fassung>.tar.gz` entpacken. Im entpackten Ordner startest du dann `installer/linux/install.sh`.

`installer/linux/install.sh` richtet den Finanzmanager zum Dauerbetrieb auf diesem Rechner ein. Vorgabe ist wie beim Ausprobieren nur `127.0.0.1`; auf Wunsch ist er im Heimnetz über HTTPS erreichbar (siehe „Betrieb im Heimnetz“). Docker installiert es nicht selbst: Fehlen Docker Engine oder das Compose-Plugin, sind sie älter als Docker Engine 25 und Docker Compose 2.24 oder darf dein Benutzer Docker nicht verwenden, nennt es die offizielle Anleitung (<https://docs.docker.com/engine/install/>) und hört auf. Sonst

1. legt es beim ersten Mal die `.env` mit zufälligen Passwörtern und dem Einmalcode an; eine vorhandene, etwa aus dem Ausprobieren, bleibt samt Daten und bekommt nur einen Einmalcode, wenn ihr einer fehlt,
2. fragt es nach dem Ziel der Sicherungen und der Uhrzeit der täglichen Sicherung. Liegt das Ziel unter `/mnt` oder `/media` und ist dort gerade kein Laufwerk eingehängt, hört es auf, damit die Sicherungen nicht unbemerkt auf der Systemplatte landen. Sonst legt es im Ziel die Markierung `finanzmanager-sicherungsziel.txt` an (siehe „Ziel der Sicherungen“),
3. fragt es, ob der Finanzmanager nur auf diesem Rechner (1, Vorgabe) oder im Heimnetz über HTTPS (2) erreichbar sein soll, und im Heimnetz nach Rechnername, IP-Adresse, Port und Zertifikat (siehe „Betrieb im Heimnetz“),
4. startet es die Container. Liegt eine `bilder.env` bei, wie im Archiv einer veröffentlichten Fassung, lädt Docker die Images von `ghcr.io` über ihren festen Digest; sonst, etwa in einem Git-Klon, baut es sie aus dem Quellcode wie beim Ausprobieren. Mit `--aus-quellcode` baut es auch dann selbst, wenn eine `bilder.env` beiliegt,
5. prüft es, ob Datenbank und `.env` auf einem mit LUKS verschlüsselten Laufwerk liegen, und warnt, wenn nicht,
6. zeigt es, solange der Haushalt noch nicht eingerichtet ist, den Einmalcode an und bittet dich, im Browser damit den Haushalt, deinen Zugang und den Wiederherstellungsschlüssel anzulegen wie beim Ausprobieren (Schritt 4). Mit der Bestätigung des Schlüssels sichert der Finanzmanager zum ersten Mal; darauf wartet das Skript. Dann fragt es nach deinem aufgeschriebenen Wiederherstellungsschlüssel, ohne ihn anzuzeigen, und prüft damit die erste Sicherung wie `./wiederherstellen.sh --nur-pruefen --nur-schluessel`. Öffnet der Schlüssel sie nicht, endet das Skript mit Fehler: Dann den Schlüssel prüfen. Mit Strg+C brichst du jederzeit ab; das Skript nennt dann den Befehl für die Probe später. Ist der Haushalt schon eingerichtet, bietet es die Probe über die jüngste Sicherung an.

Ziel, Uhrzeit und Erreichbarkeit änderst du, indem du das Skript noch einmal startest. Ohne Rückfragen, etwa für eigene Skripte: `installer/linux/install.sh --ohne-rueckfragen --ziel /media/platte/finanzmanager --uhrzeit 02:00`; die Probe entfällt dann, und das Skript nennt den Befehl dafür. Eine veröffentlichte Fassung startest du nach dem Stoppen wieder mit `docker compose up --detach` oder mit `install.sh`, nicht mit `ausprobieren.sh`: Das baut aus dem Quellcode und scheitert an den Images mit Digest.

### Aktualisieren

Archiv und Prüfsumme der neuen Fassung laden wie oben, aber nicht entpacken. Im Ordner der laufenden Installation startest du:

```sh
installer/linux/update.sh ~/Downloads/finanzmanager-<Fassung>.tar.gz
```

Unter macOS heißt das Skript `installer/macos/update.sh`; es arbeitet genauso.

Das Skript prüft die Prüfsumme, hält Backend, Oberfläche und Sicherungsdienst an und legt eine Sicherung an. Fehlt im Ziel die Markierung, hört es vorher auf, ohne etwas zu ändern. Erst dann spielt es die neuen Dateien ein, lädt die neuen Images über ihren Digest und startet sie; die Datenbank wird dabei migriert. Zum Schluss prüft es, ob das Backend die neue Fassung meldet und die Oberfläche antwortet, im Heimnetz-Betrieb auch über HTTPS. Deine `.env` mit Passwörtern, Ziel, Uhrzeit und Erreichbarkeit bleibt.

Scheitert ein Schritt nach der Sicherung, kehrt das Skript zur Vorversion zurück: alte Dateien, alte Images und, wenn die neue Fassung die Datenbank schon migriert haben kann, die Sicherung von eben. Migrationen laufen nur vorwärts, deshalb führt der Weg zurück über die Sicherung; dafür fragt `wiederherstellen.sh` nach deinem Passwort oder dem Wiederherstellungsschlüssel. Die Sicherung von vor dem Update steht in `finanzmanager-vor-update.txt` im Ziel; die Aufbewahrung löscht sie nicht, bis ein neueres Update eine neue anlegt. So bleibt der Weg zurück zur Vorversion auch nach weiteren Sicherungen am selben Tag offen.

**Update auf die Fassung mit mehreren Personen:** Bei der ersten Anmeldung danach bekommst du einen neuen Wiederherstellungsschlüssel. Schreib ihn auf und bestätige ihn; vorher zeigt der Finanzmanager nichts anderes. Mit der Bestätigung sichert er sofort. Der alte Schlüssel öffnet danach nur noch ältere Sicherungen, auch die von vor dem Update. Der Haushalt bleibt bei einer Person, bis du jemanden einlädst (siehe „Mehrere Personen“).

**Vom Ausprobieren auf eine veröffentlichte Fassung:** Auch eine aus dem Quellcode gebaute Installation, aus dem Ausprobieren oder mit `--aus-quellcode`, stellt `update.sh` (unter Windows `update.ps1`) auf eine veröffentlichte Fassung um, mit Daten, `.env` und Sicherungen. Das Skript meldet dann „aus dem Quellcode gebaut → <Fassung>“ und arbeitet sonst wie oben. Danach läuft der Finanzmanager mit den Images aus dem Release; `ausprobieren.sh` (`ausprobieren.ps1`) lehnt ihn dann ab. Wer lieber weiter aus dem Quellcode baut, aktualisiert mit `git pull` und `installer/linux/install.sh --aus-quellcode`.

## Installieren unter macOS

Archiv und Prüfsumme laden wie unter Linux, mit `shasum -a 256 -c finanzmanager-<Fassung>.tar.gz.sha256` prüfen und im Terminal mit `tar xzf finanzmanager-<Fassung>.tar.gz` entpacken. Im entpackten Ordner startest du `installer/macos/install.sh`.

Der Finanzmanager läuft in Docker Desktop (<https://docs.docker.com/desktop/setup/install/mac-install/>) oder OrbStack (<https://orbstack.dev/download>); beide sind für den privaten Gebrauch kostenlos. Fehlt beides, bietet das Skript an, die Downloadseite zu öffnen, und hört auf; installiert wird nichts. Läuft Docker nicht, bittet es, Docker Desktop oder OrbStack zu starten. Sonst geht es weiter wie unter Linux: `.env`, Ziel und Uhrzeit der Sicherungen, Start der Container, Wiederherstellungsprobe, mit denselben Angaben (`--ziel`, `--uhrzeit`, `--ohne-rueckfragen`, `--aus-quellcode` und die Angaben zum Heimnetz). Unterschiede:

- Liegt das Ziel unter `/Volumes` und ist die Platte oder das NAS gerade nicht verbunden, hört das Skript auf.
- Es prüft, ob FileVault die Platte mit der Installation und mit den Daten von Docker (in deiner Library) verschlüsselt, und warnt, wenn nicht.
- Die tägliche Sicherung läuft nur, solange Docker Desktop oder OrbStack läuft; eine verpasste holt der Finanzmanager nach. Damit das nach einem Neustart von selbst geschieht, in Docker Desktop oder OrbStack „Beim Anmelden starten“ einschalten.

## Installieren unter Windows

**Voraussetzungen:** Windows 10 oder 11 (64 Bit) mit [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/), für den privaten Gebrauch kostenlos. Docker Desktop braucht die Virtualisierung des Prozessors (im BIOS/UEFI eingeschaltet) und WSL2 (in PowerShell als Administrator `wsl --install`, danach neu starten) und muss auf Linux-Container eingestellt sein, die Vorgabe. Der Installer prüft das nur und nennt, was fehlt; installiert wird nichts. Der Windows-Installer ist nicht gegen ein echtes Docker Desktop getestet.

**Installation:** Archiv und Prüfsumme laden wie unter Linux. In PowerShell im Download-Ordner prüfen: `(Get-FileHash .\finanzmanager-<Fassung>.tar.gz).Hash` muss dem Wert in der Datei `.sha256` gleichen (Groß- und Kleinschreibung zählen nicht). Entpacken mit `tar -xzf .\finanzmanager-<Fassung>.tar.gz` und im entpackten Ordner starten:

```powershell
powershell -ExecutionPolicy Bypass -File .\installer\windows\install.ps1
```

Die Ausführungsrichtlinie blockiert ein heruntergeladenes Skript sonst; der Befehl erlaubt es für diesen einen Aufruf. Das Skript arbeitet wie unter Linux in sieben Schritten: Voraussetzungen prüfen, `.env` mit zufälligen Passwörtern und dem Einmalcode anlegen (nur für deinen Benutzer lesbar), Ziel und Uhrzeit der Sicherungen erfragen und das Ziel markieren, Erreichbarkeit (nur `127.0.0.1`), Container starten, Systemverschlüsselung prüfen, Wiederherstellungsprobe. Es prüft, ob BitLocker (unter Windows Home: Geräteverschlüsselung) die Laufwerke mit der Installation und mit den Daten von Docker Desktop schützt, und warnt, wenn nicht. Ein Ziel der Sicherungen als Netzwerkpfad (`\\NAS\Freigabe`) nimmt es nicht an. Ein Netzlaufwerk mit Buchstaben geht: verbinde die Freigabe im Explorer als Netzlaufwerk, etwa als `Z:`, und gib `Z:\Finanzmanager` als Ziel an. Ohne Rückfragen: `-OhneRueckfragen -Ziel E:\Finanzmanager -Uhrzeit 02:00`; mit `-AusQuellcode` baut es die Images selbst. Damit die tägliche Sicherung auch nach einem Neustart läuft, in Docker Desktop „Start Docker Desktop when you sign in to your computer“ einschalten; eine verpasste holt der Finanzmanager nach. Den Heimnetz-Betrieb gibt es unter Windows noch nicht.

**Aktualisieren:** Archiv und Prüfsumme der neuen Fassung laden, nicht entpacken, und im Ordner der laufenden Installation starten:

```powershell
powershell -ExecutionPolicy Bypass -File .\installer\windows\update.ps1 $HOME\Downloads\finanzmanager-<Fassung>.tar.gz
```

Es arbeitet wie `update.sh` (siehe „Aktualisieren“ unter Linux): Prüfsumme, Sicherung mit Kennzeichnung in `finanzmanager-vor-update.txt`, neue Dateien und Images, Funktionsprüfung und bei einem Fehler zurück zur Vorversion, nötigenfalls über die Sicherung von eben.

**Sichern und Wiederherstellen:** wie unter „Ausprobieren“ beschrieben, mit `powershell -ExecutionPolicy Bypass -File .\sichern.ps1` und `powershell -ExecutionPolicy Bypass -File .\wiederherstellen.ps1 <Ziel>\<Datei>`. Die Probe mit dem aufgeschriebenen Wiederherstellungsschlüssel über die jüngste Sicherung: `powershell -ExecutionPolicy Bypass -File .\wiederherstellen.ps1 -NurPruefen -NurSchluessel`.

## Signatur und Stückliste prüfen

Freiwillig, für alle, die es genau wissen wollen: Ab der Fassung nach v0.1.0a7 sind die beiden Images signiert, und am Release hängt je Image eine Stückliste (SBOM, Format CycloneDX). Installation und Update prüfen beides noch nicht selbst. Du brauchst die [GitHub CLI](https://cli.github.com/) (`gh`), angemeldet mit `gh auth login`.

**Signatur:** Sie belegt, dass ein Image in diesem Repository vom Workflow „Veröffentlichen“ gebaut wurde und seither unverändert ist. Die beiden Images stehen mit ihrem Digest in der `bilder.env` am Release und nach der Installation in der `.env`, als `FINANZMANAGER_BACKEND_BILD` und `FINANZMANAGER_FRONTEND_BILD`. Setz den Wert für `<Image>` ein, einmal je Image:

```sh
gh attestation verify "oci://<Image>" --repo hpdeising/Finanzmanager --signer-workflow hpdeising/Finanzmanager/.github/workflows/veroeffentlichen.yml
```

Endet der Befehl mit einem Fehler, das Image nicht verwenden.

**Stückliste:** `finanzmanager-backend-<Fassung>.cdx.json` und `finanzmanager-frontend-<Fassung>.cdx.json` nennen die Python- und npm-Pakete, die eingebauten nativen Bibliotheken und die Pakete des Basis-Images. Beide sind genauso signiert:

```sh
gh attestation verify finanzmanager-backend-<Fassung>.cdx.json --repo hpdeising/Finanzmanager --signer-workflow hpdeising/Finanzmanager/.github/workflows/veroeffentlichen.yml
```

Zu welchem Image eine Stückliste gehört, sagt der Digest unter `metadata.component.hashes`; er gleicht dem in der `bilder.env`.

**Quelltexte Dritter:** Ab der Fassung nach v0.1.0a7 hängen am Release auch die Quelltexte der Bibliotheken unter LGPL im Backend-Image (libiconv, psycopg, docxtpl) und die Quellen, aus denen lxml mit libiconv gebaut ist; für Installation und Update brauchst du sie nicht.

## Betrieb im Heimnetz

Auf Wunsch öffnest du den Finanzmanager auch von Laptop, Tablet oder Telefon im eigenen Heimnetz, nur verschlüsselt über HTTPS. Den Weg ins Internet öffnet der Finanzmanager nicht; richte dafür auch keine Portfreigabe im Router ein. Unter Windows gibt es das noch nicht; dort bleibt der Finanzmanager an `127.0.0.1`.

**Voraussetzungen:**

- Der Rechner mit dem Finanzmanager hat im Router eine **feste IP-Adresse** (in der FRITZ!Box etwa unter „Heimnetz“ → „Netzwerk“ → Gerät bearbeiten → „Diesem Netzwerkgerät immer die gleiche IPv4-Adresse zuweisen“).
- Er hat einen **Namen**, unter dem die Geräte im Heimnetz ihn finden, etwa `finanzen.fritz.box`: Die FRITZ!Box löst den Gerätenamen mit der Endung `.fritz.box` auf, andere Router mit ihrer eigenen Endung. Prüfe auf einem anderen Gerät mit `ping finanzen.fritz.box`, ob der Name die feste Adresse ergibt. Klappt das nicht, gib bei der Installation zusätzlich die IP-Adresse an und öffne den Finanzmanager über sie.
- Port 443 ist auf dem Rechner frei, sonst wählst du einen anderen. Ist er belegt, etwa von einem anderen Webserver, oder darf Docker ihn nicht öffnen (Ports unter 1024 bei Docker ohne Root-Rechte), sagt das Skript das und nennt den Ausweg `--https-port 8443`; die Adresse lautet dann zum Beispiel `https://finanzen.fritz.box:8443`.

**Einrichten:** `installer/linux/install.sh` (unter macOS `installer/macos/install.sh`) noch einmal starten und bei „Erreichbar“ `2` wählen, dann Name, auf Wunsch die IP-Adresse, Port und Zertifikat angeben. Ohne Rückfragen:

```sh
installer/linux/install.sh --ohne-rueckfragen --netz heimnetz --rechnername finanzen.fritz.box --ip 192.168.178.20
```

`--https-port` wählt einen anderen Port als 443, `--zertifikat ORDNER` eigene Zertifikatsdateien (siehe unten), `--ip keine` entfernt die IP-Adresse wieder. Zurück auf „nur dieser Rechner“ mit `--netz lokal` (oder `1` bei der Rückfrage): Das Skript hält den HTTPS-Dienst an und entfernt ihn. Datenbank, Dokumente und Sicherungen fasst ein Wechsel nie an, und `update.sh` behält die Wahl. Am Ende nennt das Skript die Adresse, etwa `https://finanzen.fritz.box`, und den Pfad des Stammzertifikats. Auf dem Rechner selbst bleibt zusätzlich `http://127.0.0.1:8080` erreichbar, von anderen Geräten nicht.

**Einmalcode für die Einrichtung:** Den Haushalt anlegen kann nur, wer den Einmalcode kennt, den `install.sh` bis zur Einrichtung im Terminal anzeigt. Ein anderes Gerät im Heimnetz, das die Adresse erreicht, kann ihn also nicht vor dir anlegen. Gib den Code nicht weiter und tippe ihn nur auf einem Gerät ein, dem du traust. Mit der Einrichtung verfällt er.

**Sperre je Gerät:** Fünf falsche Passwörter sperren die Anmeldung für 15 Minuten, aber nur auf dem Gerät, von dem sie kamen. Erst mehr als 50 Fehlversuche in 15 Minuten sperren alle Geräte im Heimnetz, nie den Browser auf dem Rechner mit dem Finanzmanager. Das Gerät erkennt der Finanzmanager an seiner Adresse. Geräte, die über IPv6 zugreifen, zählen zusammen als ein Gerät; unter macOS gibt Docker Desktop die Adresse nicht immer weiter, dann zählen alle Geräte im Heimnetz als eines.

**Stammzertifikat einrichten:** Vorgabe ist eine eigene Zertifizierungsstelle, die der Finanzmanager beim ersten Start anlegt; sie stellt das Zertifikat für den Rechnernamen und die IP-Adresse aus und erneuert es selbst. Ihr privater Schlüssel bleibt im Docker-Volume `zertifizierungsstelle`. Ihr Stammzertifikat, nur den öffentlichen Teil, legt das Skript als `finanzmanager-stammzertifikat.crt` in den Ordner des Finanzmanagers und nennt seinen SHA-256-Fingerabdruck. Jedes Gerät, das den Finanzmanager öffnet, braucht es einmal; ohne warnt der Browser, und dann bitte nicht einfach „Trotzdem fortfahren“ wählen. Bring die Datei auf einem Weg, dem du traust, auf die Geräte, etwa per USB-Stick, AirDrop oder `scp`. Vergleiche danach den Fingerabdruck, etwa mit `openssl x509 -in finanzmanager-stammzertifikat.crt -noout -fingerprint -sha256` oder in der Anzeige des Geräts.

- **Windows:** Doppelklick auf die Datei → „Zertifikat installieren“ → „Aktueller Benutzer“ → „Alle Zertifikate in folgendem Speicher speichern“ → „Vertrauenswürdige Stammzertifizierungsstellen“. Oder in PowerShell: `Import-Certificate -FilePath .\finanzmanager-stammzertifikat.crt -CertStoreLocation Cert:\CurrentUser\Root`. Danach den Browser neu starten.
- **macOS:** Doppelklick öffnet die Schlüsselbundverwaltung; das Zertifikat in den Schlüsselbund „Anmeldung“ legen, dann doppelt anklicken und unter „Vertrauen“ bei „Bei Verwendung dieses Zertifikats“ „Immer vertrauen“ wählen. Oder im Terminal: `security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db finanzmanager-stammzertifikat.crt`.
- **iOS und iPadOS:** Datei per AirDrop oder Mail öffnen, dann unter „Einstellungen“ → „Profil geladen“ installieren. Zusätzlich unter „Einstellungen“ → „Allgemein“ → „Info“ → „Zertifikatsvertrauenseinstellungen“ das volle Vertrauen für „Finanzmanager“ einschalten; ohne diesen Schritt warnt Safari weiter.
- **Android:** Datei auf das Gerät kopieren, dann unter „Einstellungen“ → „Sicherheit“ (je nach Hersteller „Sicherheit und Datenschutz“ → „Weitere Sicherheitseinstellungen“) → „Verschlüsselung und Anmeldedaten“ → „Zertifikat installieren“ → „CA-Zertifikat“ wählen. Android warnt dabei, dass das Netz überwacht werden könnte; das ist bei einer eigenen Zertifizierungsstelle normal. Chrome nutzt das Zertifikat danach.
- **Firefox** hat eine eigene Liste: „Einstellungen“ → „Datenschutz & Sicherheit“ → „Zertifikate anzeigen“ → „Zertifizierungsstellen“ → „Importieren“ und „Dieser CA vertrauen, um Websites zu identifizieren“ ankreuzen. Unter Windows und macOS übernimmt Firefox meist auch die Stammzertifikate des Systems; warnt er trotzdem, wie beschrieben importieren. Firefox für Android nutzt die Stammzertifikate des Systems erst, wenn unter „Einstellungen“ → „Über Firefox“ (fünfmal auf das Logo tippen) → „Geheime Einstellungen“ „Use third party CA certificates“ eingeschaltet ist.
- **Linux:** Debian und Ubuntu: `sudo cp finanzmanager-stammzertifikat.crt /usr/local/share/ca-certificates/finanzmanager.crt && sudo update-ca-certificates`. Chrome und Firefox unter Linux haben eigene Listen; dort wie bei Firefox oben unter „Zertifikate verwalten“ importieren.

Das Stammzertifikat ist nicht auf einen Namen beschränkt: Wer den privaten Schlüssel aus dem Volume hätte, also Zugriff auf Docker auf diesem Rechner, könnte Zertifikate für beliebige Websites ausstellen, denen deine Geräte vertrauen. Richte es deshalb nur auf eigenen Geräten ein und entferne es dort wieder, wenn du den Heimnetz-Betrieb aufgibst.

**Neues Stammzertifikat:** Geht das Volume `zertifizierungsstelle` verloren, etwa durch `docker compose down --volumes` (Schritt 7 beim Ausprobieren) im Heimnetz-Betrieb, legt der nächste Start eine neue Zertifizierungsstelle an. Das Skript meldet das mit „ACHTUNG: Das Stammzertifikat ist neu“; dann braucht **jedes Gerät das neue** Stammzertifikat, das alte entfernst du dort. Die Sicherungen enthalten die Zertifizierungsstelle nicht. Nach dem Wechsel zurück auf „nur dieser Rechner“ bleibt ihr Volume, auch bei `docker compose down --volumes`, damit ein späterer Wechsel ins Heimnetz das alte Stammzertifikat weiter nutzt. Endgültig weg ist sie mit `docker volume rm finanzmanager_zertifizierungsstelle`.

**Eigene Zertifikatsdateien:** Statt der eigenen Zertifizierungsstelle nimmt der Finanzmanager auch ein Zertifikat, das du selbst besorgst. Lege dazu in einem Ordner `zertifikat.pem` (das Zertifikat im PEM-Format, auf Wunsch mit Zwischenzertifikaten dahinter) und `schluessel.pem` (der private Schlüssel im PEM-Format, ohne Passwort) ab, gib den Schlüssel nur für dich frei (`chmod 600 schluessel.pem`) und installiere mit `--zertifikat /pfad/zum/ordner`. Das Skript prüft vor dem Start, dass beide Dateien da sind, der Schlüssel nicht für andere lesbar ist und zum Zertifikat gehört, das Zertifikat nicht abgelaufen ist und unter den alternativen Namen (Subject Alternative Name) den Rechnernamen und gegebenenfalls die IP-Adresse nennt; sonst hört es mit einer Meldung auf. Ein neues Zertifikat legst du in denselben Ordner und startest das Skript erneut. Unter macOS muss der Ordner für Docker freigegeben sein (in Docker Desktop unter „Settings“ → „Resources“ → „File sharing“; Ordner unter `/Users` sind es von Haus aus).

**Firewall:** Docker öffnet den HTTPS-Port an der Firewall des Rechners vorbei, unter Linux etwa an `ufw`: Eine Regel dort, die den Port sperrt, wirkt nicht. Die Grenze zum Internet ist der Router; deshalb dort keine Portfreigabe für den Finanzmanager einrichten. Alle übrigen Dienste veröffentlicht der Finanzmanager weiterhin nicht oder nur an `127.0.0.1`.

## Sprachmodelle anbinden (MCP)

Auf Wunsch liest eine App mit einem Sprachmodell deine Akten über den MCP-Server des Finanzmanagers: Sie fragt Restschuld und Berechnung ab, entwirft Schreiben und schlägt Zahlungen, Ereignisse, Wiedervorlagen oder Schriftverkehr vor. Ändern kann sie nichts: Ein Vorschlag wirkt erst, wenn du ihn auf der Seite „Vorschläge“ übernimmst. Jeder Zugriff steht im Audit-Log. Akten, die einer anderen Person gehören, liest sie nur, wenn der Eigentümer das erlaubt (Akte, Reiter „Einstellungen“). Welches Modell die App nutzt, entscheidet allein die App. Bei einem Modell in der Cloud gehen die gelesenen Daten an dessen Anbieter; mit einem lokalen Modell in einer App, die MCP über stdio unterstützt, bleiben sie auf deinen Rechnern. Der Finanzmanager speichert für diesen Weg keine Schlüssel von KI-Anbietern und öffnet keinen Port dafür. Ohne eigene App geht es auch: [Chat in der Akte](#chat-in-der-akte).

**Freischalten:** Der Zugang ist aus, bis du ihn auf der Seite „Zugang“ im Abschnitt „Zugang für Sprachmodelle“ mit deinem Passwort freischaltest; jede Person nur für sich. Die Seite zeigt das Zugangstoken genau einmal und dazu einen fertigen Eintrag für die Konfiguration der App. Wer das Token kennt, kann deine Daten lesen; geh damit um wie mit deinem Passwort. Auf derselben Seite widerrufst du den Zugang; das Token gilt dann sofort nicht mehr, auch in einer laufenden Verbindung.

**App auf demselben Rechner:** Den Eintrag aus der Seite „Zugang“ in die Konfigurationsdatei der App übernehmen (bei den meisten Apps der Abschnitt `mcpServers`) und `<Installationsverzeichnis>` durch den Ordner des Finanzmanagers ersetzen; `install.sh` und `install.ps1` nennen ihn am Ende. Unter Windows den Pfad mit `/` schreiben, etwa `C:/Users/erika/finanzmanager/docker-compose.yml`, dann braucht er in der JSON-Datei keine Maskierung. Die App startet damit `docker compose … exec -T -e FINANZMANAGER_MCP_TOKEN backend finanzmanager-mcp`. Das Token steht nur unter `env`; `-e FINANZMANAGER_MCP_TOKEN` ohne Wert reicht es aus der Umgebung weiter, deshalb steht es in keiner Befehlszeile und in keiner Prozessliste.

**Über SSH, etwa für eine VM ohne Bildschirm:** Läuft der Finanzmanager auf einem anderen Rechner im Heimnetz, startet die App denselben Befehl über SSH. Das bleibt stdio, ohne neuen Port; der Rechner braucht nur den SSH-Dienst, den er für die Verwaltung ohnehin hat. Das Token bleibt in der Konfiguration der App, SSH bringt es verschlüsselt als Umgebungsvariable mit (`SendEnv`), und der SSH-Dienst gibt es an den Befehl weiter (`AcceptEnv`).

1. Auf dem Rechner mit dem Finanzmanager einmal erlauben, dass der SSH-Dienst diese eine Variable annimmt (Debian und Ubuntu; auf anderen Systemen heißt der Dienst oft `sshd`, oder die Zeile gehört in `/etc/ssh/sshd_config`):

   ```sh
   echo 'AcceptEnv FINANZMANAGER_MCP_TOKEN' | sudo tee /etc/ssh/sshd_config.d/finanzmanager-mcp.conf
   sudo systemctl try-reload-or-restart ssh
   ```

   `sudo sshd -T | grep -i acceptenv` zeigt danach `FINANZMANAGER_MCP_TOKEN`.
2. Auf dem Rechner mit der App eine Anmeldung per Schlüssel einrichten, denn die App kann kein Passwort eintippen: `ssh-keygen -t ed25519`, dann `ssh-copy-id erika@finanzen.fritz.box`. Einmal von Hand verbinden und den Fingerabdruck des Rechners bestätigen. Der Benutzer auf dem Rechner braucht dieselben Rechte an Docker wie bei der Installation. Die Probe muss ohne jede Rückfrage durchlaufen:

   ```sh
   ssh -T erika@finanzen.fritz.box docker compose -f /home/erika/finanzmanager/docker-compose.yml ps
   ```

   **Unter Windows** gibt es `ssh-copy-id` nicht. In PowerShell legst du stattdessen einen eigenen Schlüssel nur für diesen Zweck an und hinterlegst ihn auf dem Rechner mit dem Finanzmanager; dabei fragt `ssh` einmal nach dem Fingerabdruck und nach deinem Passwort dort:

   ```powershell
   New-Item -ItemType Directory -Force $HOME\.ssh | Out-Null
   ssh-keygen -t ed25519 -f $HOME\.ssh\finanzmanager-mcp
   Get-Content $HOME\.ssh\finanzmanager-mcp.pub | ssh erika@finanzen.fritz.box "umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys"
   ```

   Die Frage nach der Passphrase beantwortest du zweimal mit der Eingabetaste, denn auch die kann die App nicht eintippen. **Achtung:** Ein Schlüssel ohne Passphrase gibt jedem, der die Datei hat, Zugriff auf den Rechner mit dem Finanzmanager, mit allen Rechten deines Benutzers dort. Kopiere `finanzmanager-mcp` deshalb nirgendwohin, auch nicht in einen Cloud-Speicher; brauchst du ihn nicht mehr oder ist er in fremde Hände geraten, lösch seine Zeile in `~/.ssh/authorized_keys` auf dem Rechner mit dem Finanzmanager. Die Probe nennt den Schlüssel und verbietet jede Rückfrage:

   ```powershell
   ssh -i $HOME\.ssh\finanzmanager-mcp -o BatchMode=yes -T erika@finanzen.fritz.box docker compose -f /home/erika/finanzmanager/docker-compose.yml ps
   ```

3. In der Konfiguration der App statt des Eintrags von der Seite „Zugang“ diesen, mit deinem Rechner, deinem Ordner und dem Token:

   ```json
   {
     "mcpServers": {
       "finanzmanager": {
         "command": "ssh",
         "args": [
           "-o", "SendEnv=FINANZMANAGER_MCP_TOKEN", "-T", "erika@finanzen.fritz.box",
           "docker", "compose", "-f", "/home/erika/finanzmanager/docker-compose.yml",
           "exec", "-T", "-e", "FINANZMANAGER_MCP_TOKEN", "backend", "finanzmanager-mcp"
         ],
         "env": { "FINANZMANAGER_MCP_TOKEN": "<Zugangstoken>" }
       }
     }
   }
   ```

   Unter Windows kommen der Schlüssel und das Verbot von Rückfragen an den Anfang von `args`. Den Pfad mit `/` schreiben, dann braucht er in der JSON-Datei keine Maskierung; ohne `BatchMode=yes` wartete die App bei einem Fehler still auf eine Antwort, die niemand geben kann:

   ```json
   "args": [
     "-i", "C:/Users/erika/.ssh/finanzmanager-mcp", "-o", "BatchMode=yes",
     "-o", "SendEnv=FINANZMANAGER_MCP_TOKEN", "-T", "erika@finanzen.fritz.box",
     "docker", "compose", "-f", "/home/erika/finanzmanager/docker-compose.yml",
     "exec", "-T", "-e", "FINANZMANAGER_MCP_TOKEN", "backend", "finanzmanager-mcp"
   ]
   ```

So steht das Token auf keinem der beiden Rechner in einer Befehlszeile und damit nicht in der Prozessliste (`ps`). Schreib es deshalb nie in den Befehl, etwa als `FINANZMANAGER_MCP_TOKEN=… docker compose …` hinter `ssh`: Dann stünde es in der Befehlszeile der Shell auf dem Rechner. Leg es auch nicht in einer Datei auf dem Rechner mit dem Finanzmanager ab: Das Token öffnet deinen privaten Schlüssel, und dort liegen schon die verschlüsselten Daten. Antwortet die App mit „Kein gültiger Zugang“, fehlt meist die Zeile `AcceptEnv` oder `SendEnv`, oder der Zugang wurde widerrufen oder neu freigeschaltet. Den ganzen Weg, direkt und über SSH, prüft die CI im Job „Ende zu Ende (Sprachmodell)“.

## Chat in der Akte

In jeder Akte kannst du mit einem Sprachmodell deiner Wahl über genau diese Akte sprechen. Es fragt Restschuld, Berechnung, Verlauf und Fristen über den Finanzmanager ab, statt selbst zu rechnen, entwirft Schreiben und schlägt Einträge vor. Buchen, ändern oder löschen kann es nichts: Ein Vorschlag wirkt erst, wenn du ihn auf der Seite „Vorschläge“ übernimmst. An jeder Antwort steht, was das Modell abgefragt hat. Antworten können falsch sein und sind keine Rechtsberatung.

**Einrichten:** Der Chat ist aus, bis du ihn auf der Seite „Zugang“ mit deinem Passwort einschaltest; jede Person nur für sich und mit eigenem Zugang zum Anbieter. Zur Auswahl stehen Anthropic, Google, Mistral, OpenAI und „Anderer Anbieter oder eigener Rechner“ für jeden Dienst mit einer Schnittstelle im OpenAI-Format. „Verbindung prüfen“ sendet keine Daten aus deinen Akten. „Entfernen“ löscht Schlüssel und Einstellungen.

**Wohin die Daten gehen:** Stellst du eine Frage, gehen sie, das Gespräch und die abgefragten Daten der Akte an die eingestellte Adresse, sonst nirgendwohin. Es gelten die Bedingungen des Anbieters. Dokumente schickt der Finanzmanager nicht mit, nur ihre Liste. Sollen die Daten deinen Rechner nicht verlassen, nimm ein lokales Modell.

**Akten anderer Personen:** Du kannst sie nur mit einem Sprachmodell besprechen, wenn der Eigentümer es in der Akte unter „Einstellungen“ erlaubt. Das gilt auch für den Zugang über MCP.

### Modell auf demselben Rechner

Der Finanzmanager läuft in Docker. `localhost` meint dort den Container, nicht deinen Rechner. Deinen Rechner erreicht er unter `host.docker.internal`; trage auf der Seite „Zugang“ unter „Anderer Anbieter oder eigener Rechner“ zum Beispiel für [Ollama](https://ollama.com) diese Adresse ein:

```text
http://host.docker.internal:11434/v1
```

Unter Windows und macOS mit Docker Desktop genügt das meist. Unter Linux lauscht ein solcher Dienst in der Regel nur an `127.0.0.1`, und dort erreicht ihn der Container nicht. Er muss also zusätzlich an einer Adresse außerhalb von `127.0.0.1` lauschen. Nimm dafür nur die Adresse des Docker-Netzes, nicht `0.0.0.0`: Sonst erreicht jedes Gerät im Heimnetz dein Modell, meist ohne Passwort. So geht es mit Ollama als Dienst von systemd:

1. Adresse des Docker-Netzes anzeigen, meist `172.17.0.1`:

   ```bash
   docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}'
   ```

2. Die Einstellungen des Dienstes öffnen:

   ```bash
   sudo systemctl edit ollama
   ```

   Diese Zeilen eintragen, mit der Adresse aus Schritt 1. Ollama startet damit erst nach Docker, weil es die Adresse vorher nicht gibt:

   ```ini
   [Unit]
   After=docker.service
   Wants=docker.service

   [Service]
   Environment="OLLAMA_HOST=172.17.0.1:11434"
   Environment="OLLAMA_CONTEXT_LENGTH=64000"
   ```

3. Neu starten:

   ```bash
   sudo systemctl restart ollama
   ```

Ollama lauscht dann nur noch an dieser Adresse; der Befehl `ollama` braucht sie auch, etwa `OLLAMA_HOST=172.17.0.1:11434 ollama list`. Blockiert eine Firewall die Verbindung, erlaube Port 11434 nur für die Netze von Docker. Mit `ufw` und Dockers üblichem Adressbereich:

```bash
sudo ufw allow from 172.16.0.0/12 to 172.17.0.1 port 11434 proto tcp
```

`OLLAMA_CONTEXT_LENGTH` vergrößert, was sich das Modell merken kann; mit der kleinen Vorgabe fallen ihm schon die Daten einer Akte wieder heraus. Ein größerer Wert braucht mehr Speicher. Das Modell muss außerdem Werkzeuge unterstützen („Tools“ in der Modellliste von Ollama), sonst kann es die Akte nicht lesen.

Für ein Modell auf einem anderen Rechner im Heimnetz trägst du dessen private IP-Adresse oder Namen ein. HTTP ohne Verschlüsselung nimmt der Finanzmanager nur bei privaten Adressen an, sonst ist HTTPS Pflicht.

## Konten in fremder Währung

Beim Anlegen eines Kontos wählst du seine Währung; danach steht sie fest. Am Konto und an seinen Umsätzen gilt diese Währung. Summen über mehrere Konten, Monatsübersicht, Budgets, Liquidität und „Vermögen und Schulden“ stehen in Euro.

- **Umrechnen:** Ein Kontostand zählt zum letzten Kurs, ein Umsatz zum Kurs seines Tages. Kurs und Tag stehen am Konto und am Umsatz, umgerechnete Summen sind gekennzeichnet. Ändert sich nur der Wechselkurs, ist das keine Einnahme und keine Ausgabe.
- **Umtausch:** Tauschst du zwischen zwei eigenen Konten, verbindest du beide Umsätze unter „Zuordnen“. Gebucht werden genau die Beträge deiner Bank. Steckt eine Gebühr darin, gibst du sie mit einer Kategorie an.
- **Zahlungen auf Akten, eigene Forderungen und Vorgänge im Depot:** Sie bleiben in Euro. Du gibst den Betrag laut Abrechnung an; das Programm schlägt einen vor.
- **Einlesen:** CAMT.053 geht in jeder Währung. Ein CSV-Profil kann eine Spalte für die Währung nennen. Passt die Datei nicht zum Konto, sagt es das Programm und führt dich zu einem passenden.

**Wechselkurse** lädt das Programm von der Europäischen Zentralbank (EZB), sobald du ein Konto oder Wertpapier in fremder Währung hast und einmal zugestimmt hast. Die EZB erfährt nur deine IP-Adresse. Nennt sie für eine Währung keinen Kurs, trägst du unter „Konten“, „Wechselkurse ansehen und eintragen“ einen eigenen ein. Ohne Kurs steht der Betrag in seiner Währung da, und neben der Summe steht, was fehlt.

## Kurse automatisch abrufen

Im Depot kannst du Tagesschlusskurse von einer Quelle deiner Wahl holen lassen. Der Abruf ist aus, bis du ihn unter „Depot“, „Kursabruf“ mit deinem Passwort einschaltest; jede Person nur für sich und mit eigenem Zugang. Kurse von Hand und aus CSV- und Excel-Dateien gehen weiterhin ohne ihn und werden nie überschrieben.

**Quellen:** Zur Wahl stehen EODHD mit eigenem API-Schlüssel und „Eigene Adresse“ für jeden Dienst, der Kurse als JSON liefert. Bei der eigenen Adresse gibst du eine URL mit `{isin}` oder `{kennung}` an und sagst, wo Datum, Kurs und Währung in der Antwort stehen, zum Beispiel `kurse.*.datum`. Verlangt der Dienst einen Zeitraum, setzt das Programm ihn auf Wunsch ein: `{von}` und `{bis}` als `JJJJ-MM-TT`, `{von_unix}` und `{bis_unix}` als Unix-Zeit in Sekunden. Auch das Datum in der Antwort darf Unix-Zeit sein. Es gelten die Bedingungen des Anbieters.

**Was gesendet wird:** Der Anbieter erfährt die Kennung oder die ISIN deiner Wertpapiere, den abgefragten Zeitraum und deine IP-Adresse. Stückzahlen, Beträge und Namen sendet der Finanzmanager nicht.

**Kurse in fremder Währung** rechnet das Programm in Euro um und zeigt beide Beträge. Dafür lädt es die [Euro-Referenzkurse der Europäischen Zentralbank](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) (EZB). Die EZB erfährt nur deine IP-Adresse, keine Wertpapiere und keine Währung. Vor dem ersten Mal fragt dich das Programm, einmal für Depot und Konten zusammen; hast du nur Wertpapiere und Konten in Euro, geht nichts dorthin. Es gilt der Referenzkurs des Kurstags oder der letzte davor. Der umgerechnete Kurs kann leicht von der App deiner Bank abweichen. Währungen ohne Referenzkurs der EZB lassen sich nicht umrechnen.

**Wann:** beim ersten Öffnen des Depots an einem Tag und mit „Kurse jetzt abrufen“, nur für Wertpapiere mit Bestand. Ein Kurs vom Tag des Abrufs ist vorläufig, weil der Handel noch laufen kann; der nächste Abruf ersetzt ihn. Anleihen sind vorerst ausgenommen, weil dort Kurse in Prozent gelten.

Läuft die Quelle auf demselben Rechner, erreichst du sie wie ein lokales Modell unter `host.docker.internal`, siehe [Modell auf demselben Rechner](#modell-auf-demselben-rechner).

## Kontoauszug einlesen

Wähle unter „Konten“ den Knopf „Kontoauszug einlesen“ und deine Datei. CAMT.053 und Kontoauszüge von Revolut (CSV oder Excel mit deutschen Überschriften) erkennt das Programm selbst; für andere CSV- und Excel-Dateien legst du unter „Import“ einmal ein CSV-Profil an. Eine Datei darf mehrere Konten und bis zu 25.000 Umsätze enthalten. Auch der Auszug eines Geldmarktfonds von Revolut geht als CSV oder Excel, nicht als PDF; er nennt keinen Kontostand, deshalb vergleichst du den berechneten mit der App und bestätigst ihn mit „Stimmt“.

- **Vorschau:** Zuerst siehst du, welche Konten und Töpfe die Datei enthält und welche davon neu sind. Du kannst sie umbenennen, einem vorhandenen Konto zuordnen oder auslassen. Beim nächsten Auszug sind sie bekannt. Gespeichert wird erst mit „Einlesen“.
- **Schon angelegt:** Hast du bei derselben Bank schon ein passendes Konto von Hand angelegt, fragt die Vorschau, ob es dasselbe ist. So steht es nicht doppelt da.
- **Unterkonten und Töpfe:** Ein Unterkonto hat einen eigenen Kontostand, etwa ein Konto derselben Bank in Dollar. Ein Topf ist Geld, das die Bank im Stand eines Kontos mitzählt, etwa ein Pocket, ein Space oder ein Sparziel.
- **Noch nicht zugeordnet:** Nennt die Datei bei einer Auszahlung keinen Topf und kommen mehrere infrage, rät das Programm nicht. Der Umsatz steht dann hier, bis du ihn zuordnest. Die Summe stimmt immer mit dem Kontostand der Bank überein.
- **Stand unklar:** Nennt die Bank bei Einzahlungen den Topf, bei Entnahmen aber nicht, kennt das Programm den Stand der Töpfe nicht. Unter „Stände angeben“ trägst du ein, wie viel in jedem liegt, auch schon in der Vorschau. Rechnet die Liquidität mit einem solchen Topf, warnt sie davor. Wählst du dort das ganze Konto, zählt es mit seinem Kontostand samt allen Töpfen.
- **Überschneidungen:** Schon eingelesene Umsätze erkennt das Programm, bei Revolut auch solche, die vorher mit einem CSV-Profil kamen.
- **Umschichtung:** Geht Geld auf ein Konto, das du hier nicht führst, ordne den Umsatz als „Umschichtung“ ein. Er zählt dann weder als Einnahme noch als Ausgabe.

Ein vorhandenes Konto teilst du unter „Töpfe“ nachträglich auf, ohne etwas neu einzulesen.

### Excel statt CSV

Überall, wo das Programm CSV liest, geht auch Excel (`.xlsx`), zum Beispiel wenn dein Handy den Auszug beim Öffnen so gespeichert hat. Hat Excel einen Wert umgewandelt, und der ursprüngliche ist nicht eindeutig, nennt das Programm Zeile und Spalte und rät nicht. Lade den Auszug dann neu herunter und wähle ihn, ohne ihn vorher zu öffnen. Das alte Format `.xls`, Dateien mit Passwort und Dateien mit Makros liest es nicht.

## Depotauszug von Revolut einlesen

Lade den Auszug deines Depots bei Revolut herunter und wähle ihn im Depot unter „Datei einlesen“ mit der Vorlage „Revolut“. CSV und Excel (`.xlsx`) gehen beide. Eine Verbindung zu deiner Bank baut der Finanzmanager nicht auf.

- **Kürzel:** Der Auszug nennt nur Börsenkürzel, keine ISIN. Du ordnest jedes Kürzel einmal einem Wertpapier zu; beim nächsten Auszug ist das bekannt. Hast du einen Kursabruf mit Suche eingerichtet, kannst du einen Treffer gleich auch dafür verwenden.
- **Überschneidungen:** Du kannst jeden Monat den Auszug „seit Beginn“ einlesen. Schon übernommene Zeilen erkennt das Programm, auch wenn du den Vorgang inzwischen storniert hast.
- **Gebühren:** Der Auszug hat dafür keine Spalte. Weicht der Gesamtbetrag deutlich von Stück mal Preis ab, vermutet das Programm eine Gebühr; du kannst sie abwählen.
- **Steuern:** Bei Ausschüttungen steht der gutgeschriebene Betrag. Ob Steuer abgezogen wurde, sagt der Auszug nicht.
- **Unbekanntes:** Arten, die das Programm noch nicht kennt, etwa eine Teilung, nennt die Vorschau mit ihrer Anzahl. Erfasse sie von Hand.

Dateien anderer Banken liest du mit „Andere Datei“ und ordnest die Spalten selbst zu.

## Fehlersuche

**Netz `10.207.52.240/29` belegt:** Der Finanzmanager legt immer, auch ohne Heimnetz-Betrieb, ein Docker-Netz mit dem festen Bereich `10.207.52.240/29` an (Adressen `10.207.52.240` bis `10.207.52.247`). Der Bereich ist fest, weil die Oberfläche die Adresse des HTTPS-Dienstes kennen muss (Sperre je Gerät).

- Bricht der Start mit „Pool overlaps with other one on this address space“ ab, nutzt schon ein anderes Docker-Netz diesen Bereich. Welches, zeigt `docker network inspect $(docker network ls -q) --format '{{.Name}} {{range .IPAM.Config}}{{.Subnet}} {{end}}'`. Gib diesem Netz einen anderen Bereich oder entferne es, dann starte das Skript erneut.
- Liegen Geräte im Heimnetz oder ein VPN in diesem Bereich, erreicht der Rechner sie nicht, solange der Finanzmanager läuft. Auch dann hilft nur, das andere Netz zu verlegen.

## Wichtiger Hinweis

Der Finanzmanager rechnet, erinnert und erstellt Entwürfe. Er leistet **keine Rechtsberatung**. Berechnungen sind Näherungen auf Grundlage der erfassten Daten; maßgeblich sind Titel und Forderungsaufstellung des Gläubigers. Bei Schulden beraten anerkannte Schuldnerberatungsstellen der Wohlfahrtsverbände und Kommunen, in der Regel kostenlos.

## Dokumentation

- [Fachkonzept](docs/fachkonzept.md): fachliche Quelle der Wahrheit
- [CLAUDE.md](CLAUDE.md): verbindliche Arbeitsregeln für KI-gestützte Entwicklung und Reviews

## Mitwirken

Siehe [CONTRIBUTING.md](CONTRIBUTING.md). Jeder Commit braucht einen DCO-Sign-off. Für alle Beteiligten gilt der [Verhaltenskodex](CODE_OF_CONDUCT.md).

## Veröffentlichen

Eine Fassung veröffentlichen die Maintainer über GitHub: unter Actions den Workflow „Veröffentlichen“ wählen, „Run workflow“ auf `main`.

- **Probelauf** (Häkchen „veroeffentlichen“ aus, die Vorgabe): Der Lauf baut Backend und Oberfläche mit der Fassung aus `backend/pyproject.toml`. Er prüft die Lizenzhinweise Dritter in den Images und startet sie im Testbetrieb: Migrationen, Oberfläche und `/api/info` mit dieser Fassung. Danach erzeugt und prüft er die Stücklisten; sie hängen 30 Tage als Artefakt `stuecklisten` am Lauf. Ebenso lädt und prüft er die Quellarchive (Artefakt `quellarchive`). Zuletzt gleicht er die Images mit einer Schwachstellen-Datenbank ab. Veröffentlicht und signiert wird nichts.
- **Veröffentlichen** (Häkchen an, nur auf `main`): Vorher prüft der Lauf, dass es den Tag `v<Fassung>` noch nicht gibt und die CI auf genau diesem Commit grün ist. Dann macht er dieselben Prüfungen wie der Probelauf. Danach setzt er den Tag auf den geprüften Commit, legt die Images unter ghcr.io ab, erzeugt die Stücklisten, signiert Images und Stücklisten und legt das Release mit Archiv, Prüfsumme, `bilder.env`, Stücklisten und Quellarchiven an. Scheitert ein Schritt, entsteht kein Release; „Re-run failed jobs“ wiederholt den Lauf auf demselben Stand. Fassungen mit `a`, `b` oder `rc` erscheinen als Vorabversion.

Mach vor dem Veröffentlichen einen Probelauf auf demselben Stand: Eine Lücke in den Stücklisten fällt dann auf, bevor der Tag gesetzt ist. Nennt der Lauf nativen Code „ohne Angabe, was darin steckt“, hat ein Python-Paket eine Bibliothek ohne eigene Stückliste dazubekommen; sie gehört in `.github/skripte/stueckliste_nativ.py`. Passen die Quellarchive nicht zum Image, gehört die neue Fassung mit Prüfsumme in `.github/skripte/quellarchive.toml`.

**Bekannte Schwachstellen:** Alle Funde stehen als Tabelle in der Zusammenfassung des Laufs. Tag und Release verhindern nur Funde der Stufe „hoch“ oder „kritisch“, für die es eine korrigierte Fassung gibt:

- In den eigenen Images und den npm-Paketen immer. Behoben werden sie mit der korrigierten Fassung.
- In fremden Images (PostgreSQL, Gotenberg, Caddy) nur, wenn es für denselben Tag inzwischen einen neuen Bau gibt. Der Lauf nennt dann das Image und den neuen Digest. Trag ihn in `docker-compose.yml` ein und bei PostgreSQL und Gotenberg auch in `.github/workflows/ci.yml`.

Geht das nicht, kommt eine Ausnahme mit Begründung und Ablaufdatum in `.github/skripte/schwachstellen-ausnahmen.toml`. Der Workflow „Schwachstellen“ prüft jede Woche und per Knopf das jüngste Release und den Stand von `main`. Was danach ein Release verhindern würde, steht im Issue „Sicherheit: bekannte Schwachstellen“, darunter je fremdem Image die Zahl der übrigen Funde. Verhindert nichts ein Release, schließt der Lauf das Issue.

Vorher die Fassung in `backend/pyproject.toml` erhöhen, mit `uv lock` und neu erzeugter `frontend/openapi.json`. Den Text des Releases legst du als `docs/versionen/v<Fassung>.md` an; fehlt die Datei, steht dort nur ein allgemeiner Hinweis zur Installation. Ein Tag `v<Fassung>`, von Hand auf einen Stand von `main` gesetzt, löst denselben Lauf ebenfalls aus.

## Sicherheit

Sicherheitslücken bitte nicht als öffentliches Issue melden, sondern wie in [SECURITY.md](SECURITY.md) beschrieben.

## Lizenz

Copyright © 2026 hpdeising und Mitwirkende.

GNU Affero General Public License, Version 3 oder später ([LICENSE](LICENSE)). Wer den Finanzmanager verändert und anderen über ein Netzwerk bereitstellt, muss ihnen den geänderten Quellcode zugänglich machen.
