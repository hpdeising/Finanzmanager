# Übernahmeformat

Mit diesem Format übernimmt der Finanzmanager Bestände aus anderen Programmen (Fachkonzept Kap. 8, E-63, Etappe M9b).

| Datei | Inhalt |
|---|---|
| `schema.json` | JSON Schema (Draft 2020-12) für `paket.json`, Fassung 1 |
| `beispiel.json` | Ein vollständig erfundenes Beispiel, gültig nach dem Schema |

Ein Übernahmepaket ist ein ZIP-Archiv:

- `paket.json` nach `schema.json`
- `dokumente/<Name>` mit den Dateien, auf die `paket.json` verweist (PDF, JPEG oder PNG bis 20 MiB)

Regeln, die das Schema allein nicht ausdrückt:

- Welche Angaben ein Ereignis je Typ trägt, prüft das Programm wie die API. Unbekannte Felder und Werte brechen ab; nichts wird stillschweigend verworfen.
- Jede Akte bringt ihre vollständige Historie mit, auch eine erledigte: Ursprungsbeträge, Zinsregeln, jede Zahlung, Titel und Zustellungen.
- Herkunftsschlüssel sind undurchsichtig (`^[A-Za-z0-9_-]{1,64}$`) und enthalten keine Namen, weil sie im Bericht stehen.
- Bringt eine Akte einen `vergleichswert` mit, muss die berechnete Restschuld zu diesem Stichtag übereinstimmen. Sonst wird die Akte nur mit `abweichung_bestaetigt` und `begruendung` übernommen.

Bis die Übernahme gebaut ist (M9b), ist Fassung 1 ein Entwurf: Die Umsetzung erzeugt das Schema aus denselben Modellen wie die API und ersetzt diese Datei dann durch die erzeugte. Ändert sich dabei etwas, steht es im Pull Request.

## Aufruf

Im Ordner der Installation, mit laufendem Finanzmanager:

```
./uebernehmen.sh uebernahme.zip           # Probelauf: alles prüfen, nichts schreiben
./uebernehmen.sh --echt uebernahme.zip    # wirklich übernehmen
```

Unter Windows `.\uebernehmen.ps1 uebernahme.zip` und `.\uebernehmen.ps1 -Echt uebernahme.zip`. Das Skript fragt nach Anmeldename und Passwort; wer sich anmeldet, wird Eigentümer des Übernommenen. Exit-Code 0: nichts gescheitert; 1: Paket abgelehnt oder etwas gescheitert; 2: falscher Aufruf; 3: Anmeldung fehlgeschlagen.

## Änderungen gegenüber dem Entwurf

Der Rahmen der Übernahme steht; die Abschnitte der Module und das erzeugte Schema folgen. Bis dahin bleibt `schema.json` der Entwurf. Gegenüber dem Entwurf und Fachkonzept Kap. 8 gilt im Rahmen:

- **Grenzen des Archivs, die der Entwurf nicht nennt (Annahmen):** `paket.json` höchstens 32 MiB; alle Einträge zusammen entpackt höchstens 2 GiB; das Inhaltsverzeichnis des Archivs höchstens 8 MiB; nur die Verfahren „stored“ und „deflate“; kein Archiv über mehrere Teile.
- **Verhältnis von entpackter zu gepackter Größe:** gezählt über das ganze Archiv, also alle tatsächlich entpackten Bytes gegen die Größe der ZIP-Datei, nicht je Eintrag. Ein Eintrag mit hohem Verhältnis allein lehnt das Paket nicht ab; viele zusammen schon.
- **Namen im Archiv:** Dokumente liegen direkt unter `dokumente/`, ohne Unterordner. Doppelte Namen sind auch solche, die sich nur in Groß- und Kleinschreibung oder in der Unicode-Normalform unterscheiden. Steuerzeichen im Namen brechen ab. Ein Verweis in `paket.json` ist ein Objekt mit `datei` und `sha256` (Kleinbuchstaben, hexadezimal).
- **`paket.json`:** UTF-8 ohne BOM; doppelte Schlüssel, `NaN` und `Infinity` brechen ab. `fassung` ist die ganze Zahl `1`, nicht `1.0` und nicht `true`.
- **Bericht:** Einträge des Archivs nennt er über ihre Nummer („Archiv, Eintrag 3“), nie über ihren Namen, weil Dateinamen Namen von Personen tragen können.
- **Probelauf:** Er führt alle Schritte innerhalb einer Transaktion aus, die am Ende zurückgerollt wird, und prüft dabei auch die Bedingungen, die die Datenbank erst am Ende einer Transaktion prüft. Dokumente legt er nicht ab. Zähler der Datenbank (Sequenzen) können dabei weiterzählen; Daten bleiben keine zurück. Fehlversuche und Sperre der Anmeldung zählen wie bei der Anmeldung in der Oberfläche, auch im Probelauf.
- **`herkunft`:** Die Tabelle gehört dem Modul Verbindlichkeiten (Kap. 4.5) und kommt mit dessen Abschnitten, nicht mit dem Rahmen.
