# Übernahmeformat

Mit diesem Format übernimmt der Finanzmanager Bestände aus anderen Programmen (Fachkonzept Kap. 8, E-63, Etappe M9b).

| Datei | Inhalt |
|---|---|
| `schema.json` | JSON Schema (Draft 2020-12) für `paket.json`, Fassung 1, erzeugt aus den Modellen des Programms |
| `beispiel.json` | Ein vollständig erfundenes Beispiel, gültig nach dem Schema |
| `dokumente/` | Erfundene Dokumente, auf die `beispiel.json` verweist |

Das Beispielpaket ist `beispiel.json` als `paket.json` zusammen mit dem Ordner `dokumente/` in einem ZIP-Archiv. Die Tests und die CI übernehmen es als Probelauf und echt.

Ein Übernahmepaket ist ein ZIP-Archiv:

- `paket.json` nach `schema.json`
- `dokumente/<Name>` mit den Dateien, auf die `paket.json` verweist (PDF, JPEG oder PNG bis 20 MiB)

Regeln, die das Schema allein nicht ausdrückt:

- Welche Angaben ein Ereignis je Typ trägt, prüft das Programm wie die API, mit denselben Modellen und denselben Meldungen. Unbekannte Felder und Werte brechen ab; nichts wird stillschweigend verworfen.
- Jede Akte bringt ihre vollständige Historie mit, auch eine erledigte: Ursprungsbeträge, Zinsregeln, jede Zahlung, Titel und Zustellungen. Festschreibungen werden nicht übernommen; das Programm schreibt selbst fest.
- Zahlungen stehen nur unter `zahlungen`, Schriftverkehr nur unter `schriftverkehr`, nie unter `ereignisse`. Eine irrtümlich angelegte Akte wird nicht übernommen.
- Beträge stehen als Text mit Punkt und höchstens zwei Nachkommastellen (`"125.30"`), Zinssätze als Text in Prozent (`"5"`, `"4.12"`), Daten als `JJJJ-MM-TT`. Eine Zahl statt eines Textes bricht ab.
- Herkunftsschlüssel sind undurchsichtig (`^[A-Za-z0-9_-]{1,64}$`) und enthalten keine Namen, weil sie im Bericht stehen. Sie gelten je Haushalt.
- Bringt eine Akte einen `vergleichswert` mit, muss die berechnete Restschuld zu diesem Stichtag übereinstimmen. Sonst wird die Akte nur mit `abweichung_bestaetigt` und `begruendung` übernommen; die Begründung steht danach verschlüsselt in der Notiz der Akte. Die Differenz nennt nur die Ausgabe des Skripts, nie das Protokoll, auch bei einer bestätigten Abweichung: Dann steht sie in einer Zeile „übernommen: …“ mit dem Herkunftsschlüssel der Akte, und das Protokoll zählt die Akte nur unter „davon mit Hinweis“. Fehlt ein Stammdatensatz zum Stichtag, scheitert die Akte.
- Wer sich beim Skript anmeldet, wird Eigentümer des Übernommenen. Sichtbarkeit und Rechte sind dieselben wie bei Eingaben über die Oberfläche, in jeder Betriebsart.
- Ein zweiter Lauf desselben Pakets legt nichts an und ändert nichts: Schon übernommene Akten werden übersprungen, schon übernommene Gläubiger und Vertreter wiederverwendet, nicht geändert. Gläubiger, die ohne Herkunftsschlüssel angelegt wurden, ordnet das Programm nie über den Namen zu.

Das Schema erzeugt `uv run python -m app.kern.uebernahme.schemadatei > ../docs/import/schema.json` im Ordner `backend`. Ein Test vergleicht die eingecheckte Datei mit dem Stand der Modelle.

## Aufruf

Im Ordner der Installation, mit laufendem Finanzmanager:

```
./uebernehmen.sh uebernahme.zip           # Probelauf: alles prüfen, nichts schreiben
./uebernehmen.sh --echt uebernahme.zip    # wirklich übernehmen
```

Unter Windows `.\uebernehmen.ps1 uebernahme.zip` und `.\uebernehmen.ps1 -Echt uebernahme.zip`. Das Skript fragt nach Anmeldename und Passwort; wer sich anmeldet, wird Eigentümer des Übernommenen. Exit-Code 0: nichts gescheitert; 1: Paket abgelehnt oder etwas gescheitert; 2: falscher Aufruf; 3: Anmeldung fehlgeschlagen.

## Änderungen gegenüber dem Entwurf

`schema.json` ist nicht mehr der Entwurf, sondern aus den Modellen erzeugt. Gegenüber dem Entwurf und Fachkonzept Kap. 8 gilt:

### Rahmen

- **Grenzen des Archivs, die der Entwurf nicht nennt (Annahmen):** `paket.json` höchstens 32 MiB; alle Einträge zusammen entpackt höchstens 2 GiB; das Inhaltsverzeichnis des Archivs höchstens 8 MiB; nur die Verfahren „stored“ und „deflate“; kein Archiv über mehrere Teile.
- **Verhältnis von entpackter zu gepackter Größe:** gezählt über das ganze Archiv, also alle tatsächlich entpackten Bytes gegen die Größe der ZIP-Datei, nicht je Eintrag. Ein Eintrag mit hohem Verhältnis allein lehnt das Paket nicht ab; viele zusammen schon.
- **Namen im Archiv:** Dokumente liegen direkt unter `dokumente/`, ohne Unterordner. Doppelte Namen sind auch solche, die sich nur in Groß- und Kleinschreibung oder in der Unicode-Normalform unterscheiden. Steuerzeichen im Namen brechen ab. Ein Verweis in `paket.json` ist ein Objekt mit `datei` und `sha256` (Kleinbuchstaben, hexadezimal).
- **`paket.json`:** UTF-8 ohne BOM; doppelte Schlüssel, `NaN` und `Infinity` brechen ab. `fassung` ist die ganze Zahl `1`, nicht `1.0` und nicht `true`.
- **Bericht:** Einträge des Archivs nennt er über ihre Nummer („Archiv, Eintrag 3“), nie über ihren Namen, weil Dateinamen Namen von Personen tragen können.
- **Probelauf:** Er führt alle Schritte innerhalb einer Transaktion aus, die am Ende zurückgerollt wird, und prüft dabei auch die Bedingungen, die die Datenbank erst am Ende einer Transaktion prüft. Dokumente legt er nicht ab. Zähler der Datenbank (Sequenzen) können dabei weiterzählen; Daten bleiben keine zurück. Fehlversuche und Sperre der Anmeldung zählen wie bei der Anmeldung in der Oberfläche, auch im Probelauf.
- **`herkunft`:** Die Tabelle gehört dem Modul Verbindlichkeiten (Kap. 4.5) und kommt mit dessen Abschnitten, nicht mit dem Rahmen.

### Abschnitte der Module

Das Schema folgt den Modellen der API; wo der Entwurf anders aussah, gilt jetzt die API.

- **Namen im Schema:** Die Definitionen heißen nach den Modellen (`AktePaket`, `GlaeubigerPaket` …) statt `akte`, `glaeubiger`. Daten stehen als `"format": "date"`; das Programm nimmt nur `JJJJ-MM-TT` an.
- **Gläubiger und Vertreter:** `anschrift` ist ein Text mit Zeilenumbrüchen statt eines Objekts mit `zeilen`, `plz` und `ort`. `ansprechpartner`, `telefon` und `email` stehen direkt am Gläubiger oder Vertreter statt in `kontakt`. Beim Gläubiger ist `art` optional, wie in der Oberfläche.
- **Parameter der Akte:** `parameter` ist Pflicht, seine Felder sind es nicht. Was fehlt, setzt das Programm wie die Oberfläche auf die Voreinstellung des Fachkonzepts (Kap. 5.1).
- **Zahlungen und Ereignisse:** `zahlungen` und `ereignisse` dürfen fehlen. `zurueckgegeben` an einer Zahlung entfällt, weil das Programm dafür kein Ziel hat.
- **Ereignisse:** Die Angaben stehen direkt am Ereignis statt in `angaben`, mit denselben Namen wie in der API (`von`, `betrag`, `gueltig_bis`, `umfang` …). Ein Vertreterwechsel nennt den Vertreter über seinen Herkunftsschlüssel in `vertreter`. `typ` ist eine Liste der bekannten Typen; `zahlung`, `schriftverkehr` und `akte_irrtuemlich` lehnt das Programm ab.
- **Schriftverkehr an der Akte:** in einer eigenen Liste `schriftverkehr` an der Akte, wie bei den Einträgen am Gläubiger, statt als Ereignis mit `text`.
- **Titel:** `stelle` und `aktenzeichen` sind Pflicht, wie in der Oberfläche.
- **Zinsregeln:** `ab` ist optional, wie in der API; ob eine Regel ohne Beginn zulässig ist, prüft das Programm wie dort. `quelle` entfällt, weil das Programm dafür kein Ziel hat.
- **Dokumente:** `datum_schreiben` statt `datum_des_schreibens`, wie in der API. Schlüssel von Titeln und Dokumenten sind 1 bis 64 Zeichen ohne Steuerzeichen.
- **Liquidität:** `quote_insolvenzplan` statt `insolvenzplanquote`, wie in der API. Ein Stand braucht wie in der Oberfläche mindestens eine Angabe.
- **Vergleichswert:** Eine `begruendung` ohne `abweichung_bestaetigt` bricht ab, ebenso eine Bestätigung ohne Begründung. Die Begründung ist höchstens 2000 Zeichen lang.
- **Pflichtabschnitte:** `glaeubiger` und `akten` sind Pflicht, dürfen aber leer sein, etwa in einem Paket nur mit Liquiditätsständen.
