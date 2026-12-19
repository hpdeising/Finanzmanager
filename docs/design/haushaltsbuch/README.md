# Haushaltsbuch – Entwurf für eine neue Oberfläche

**Stand:** Entwurf vom 19.12.2026. Nicht entschieden, nicht umgesetzt.

Dieser Ordner beschreibt eine Oberfläche für den Finanzmanager ohne KERN-UX: wärmer, mit Bildern statt nur Tabellen, mit geführter Erfassung. Er ändert nichts am Programm. Bis der Maintainer anders entscheidet, gilt E-03 des Fachkonzepts (React, TypeScript, KERN-UX) und der Stack in `CLAUDE.md`.

- Widersprechen sich dieser Entwurf und `docs/fachkonzept.md`, gilt das Fachkonzept.
- Was der Entwurf am Fachkonzept berührt und was der Maintainer vorher entscheiden muss, steht in [fachkonzept-abgleich.md](fachkonzept-abgleich.md).
- Wie aus dem Entwurf Code wird, steht in [umsetzung.md](umsetzung.md).

## Grundsätze

- **Bilder vor Tabellen.** Ein Ring, ein Balken, ein Zeitstrahl sagen auf einen Blick, wofür eine Tabelle zehn Zeilen braucht. Die Tabelle steht trotzdem darunter, unter „Als Tabelle“.
- **Eine Frage je Karte.** Jede Karte hat eine Überschrift, höchstens eine große Zahl und höchstens einen Hauptknopf.
- **Führen statt abfragen.** Was mehr als vier Felder braucht, wird eine Schrittfolge mit einer Frage je Schritt.
- **Ruhig bleiben.** Es geht um Schulden. Kein Lob im Voraus, kein Alarm ohne Frist, keine Ausrufezeichen, keine Emojis.
- **Nichts erfinden.** Die Oberfläche zeigt, was das Programm berechnet. Sie rechnet nicht selbst und rät zu nichts.

## Was in diesem Ordner liegt

| Pfad | Inhalt |
|---|---|
| [gestaltung.md](gestaltung.md) | Farben, Schrift, Maße, Diagramme, Sprache, Barrierefreiheit; mit allen Werten und Kontrasten |
| [stil/tokens.css](stil/tokens.css) | Alle Werte als Variablen `--fm-…`, hell und dunkel. Maßgeblich für jeden Wert |
| [stil/bauteile.css](stil/bauteile.css) | Die Klassen der Bauteile. Verwendet nur Variablen aus `tokens.css` |
| [bauteile/](bauteile/) | Je Bauteil eine Richtlinie: Zweck, Aufbau, Zustände, Regeln, Daten |
| [vorschau/](vorschau/) | Je Bauteil eine eigenständige HTML-Seite mit erfundenen Daten |
| [symbole.md](symbole.md) | Die 28 Symbole und ihre festen Bedeutungen |
| [illustrationen/](illustrationen/) | Drei Zeichnungen für Leerzustände |
| [fachkonzept-abgleich.md](fachkonzept-abgleich.md) | Berührungspunkte mit dem Fachkonzept, offene Entscheidungen G-01 bis G-11 |
| [umsetzung.md](umsetzung.md) | Schritte, Zuordnung von KERN-Klassen, Lücken, Abnahme |
| [lizenzen/](lizenzen/) | Lizenztext zu den Symbolen (Lucide, ISC), die in den Vorschauen stecken |

## Vorschauen ansehen

Aus der Wurzel des Repositorys:

```
python3 -m http.server 8000 --bind 127.0.0.1
```

Dann `http://127.0.0.1:8000/docs/design/haushaltsbuch/vorschau/` öffnen. Die Leiste oben schaltet zwischen hell, dunkel und der Einstellung des Systems.

Die Schrift Atkinson Hyperlegible Next liegt nicht im Repository. Die Vorschauen laden sie aus `frontend/node_modules`, sobald das Paket dort installiert ist (Schritt 2 in [umsetzung.md](umsetzung.md)); bis dahin erscheint die Systemschrift. Größen, Abstände und Farben stimmen in beiden Fällen, nur die Laufweite weicht ab.

## Was die Vorschauen sind und was nicht

- Statische Vorlagen aus HTML und CSS. Die kleinen Skripte in vier Vorschauen (Zeiger im Diagramm, Regler) zeigen nur das Verhalten; sie sind kein Code für das Programm.
- Alle Daten sind erfunden: „Beispiel Inkasso GmbH“, „Muster Versand GmbH“, „GK-0001“, Anmeldename „erika“.
- Texte in den Vorschauen sind Beispiele. Maßgeblich für jeden Wortlaut sind das Fachkonzept und die Texte im Code. Wo es den Text im Programm schon gibt, steht er in der Vorschau so wie dort.
- Die Vorschau „Übersicht“ zeigt, wie Karten zusammenstehen. Sie ist kein vollständiges Dashboard: Welche Widgets es gibt, steht im Fachkonzept, Kap. 10.
- Zwei Vorschauen zeigen Funktionen, die es im Fachkonzept nicht gibt: Verlaufskarte (G-04) und Ratenregler (G-05). Sie werden nicht ohne Entscheidung umgesetzt.

## Lizenzen

- Texte, CSS, HTML und Illustrationen in diesem Ordner stehen wie das Projekt unter AGPL-3.0-or-later.
- Die Symbole in den Vorschauen stammen aus Lucide (ISC; einige Zeichnungen stammen aus Feather und stehen unter MIT). Der Lizenztext liegt unter [lizenzen/lucide/](lizenzen/lucide/).
- Die Schrift Atkinson Hyperlegible Next steht unter OFL-1.1. Sie kommt bei der Umsetzung als Abhängigkeit ins Frontend, mit Lizenztext; beide Lizenzen stehen auf der Liste in `CLAUDE.md`.
