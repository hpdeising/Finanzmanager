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
