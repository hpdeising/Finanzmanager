# Entwurf M9a – Mehrere Benutzer

**Stand:** 13.12.2026. **Status:** Entwurf zur Entscheidung mit Henry. Nichts davon ist umgesetzt. Nach der Entscheidung geht der Text ins Fachkonzept (Kap. 2, 4.5, 11.1, 11.2, 14); diese Datei wird dann gelöscht.

**Gegenstand:** Meilenstein M9a (Fachkonzept Kap. 13) mit dem Prüfpunkt T-04 (Kap. 14), den Betriebsarten `haushalt_gemeinsam` und `haushalt_getrennt` (E-41), Eigentümer und Freigaben einer Akte und dem Audit-Log (Kap. 11.1).

**Grenzen des Entwurfs:**

- Nur etablierte Verfahren und Bibliotheken, keine eigene Kryptografie (CLAUDE.md). Alles Nötige steckt schon im Projekt: `cryptography` (AES-256-GCM, HKDF-SHA256, X25519, HPKE nach RFC 9180) und `argon2-cffi` (Argon2id). Eine neue Abhängigkeit braucht der Entwurf nicht.
- Rechtsnormen ergänzt der Entwurf nicht. Wo Recht berührt ist, steht eine offene Rechtsfrage (Abschnitt 12).
- Begriffe: Der **Haushaltsschlüssel** ist der DEK aus Kap. 11.1, der Dokumente und kleine Datensätze wie den gemerkten Absender verschlüsselt. Ein **Umschlag** ist ein mit einem anderen Schlüssel verschlüsselter Schlüssel. **Verwalter** ist eine neue Rolle (Frage 6).

## 0 Kurzfassung der Empfehlungen

| Nr. | Frage | Empfehlung |
|---|---|---|
| 1 | Wie bekommt ein weiterer Benutzer den Haushaltsschlüssel? | Einladung mit Einladungscode; der Code öffnet einmal einen Umschlag des Haushaltsschlüssels. Dazu ein Schlüsselpaar je Benutzer |
| 2 | Wiederherstellungsschlüssel weiterer Benutzer | Jeder Benutzer hat seinen eigenen |
| 3 | Entfernen eines Benutzers | Zugang sperren, dann Schlüsselwechsel: neuer Haushaltsschlüssel, Dokumente neu verschlüsseln, neues Schlüsselpaar der Sicherung, sofort eine neue Sicherung |
| 4 | Ein Schlüssel für den Haushalt oder mehrere? | Einer je Haushalt; die Trennung leistet die Oberfläche, nicht die Verschlüsselung |
| 5 | Betriebsarten | Wahl in der Oberfläche beim Einladen des zweiten Benutzers, nicht im Installer; Wechsel nur von `haushalt_gemeinsam` nach `haushalt_getrennt` |
| 6 | Wer verwaltet Benutzer? | Rolle Verwalter; der erste Benutzer ist Verwalter; mindestens einer bleibt |
| 7 | Eigentümer und Freigaben | Eigentümer ist, wer die Akte anlegt; Freigaben „lesen“ und „bearbeiten“; nur der Eigentümer gibt frei und überträgt |
| 8 | Audit-Log | Wer, wann, welche Entität, welche Aktion, welche Felder, ohne Werte; die Datenbank schreibt es per Trigger und lässt nur Anhängen zu |

## 1 Ausgangslage

Was heute gilt (Fachkonzept Kap. 11.1, E-41, E-42, E-44, E-47, E-50):

- Je Haushalt gibt es einen Benutzer und einen Haushaltsschlüssel mit 256 Bit. Er liegt in zwei Umschlägen vor (`schluessel_umschlag`): einer mit einem Schlüssel aus dem Passwort, einer mit einem Schlüssel aus dem Wiederherstellungsschlüssel. Beide Schlüssel leitet Argon2id ab. Die Zusatzdaten jedes Umschlags nennen Art und Benutzer.
- Während einer Sitzung steht der Haushaltsschlüssel nur mit einem Schlüssel aus dem Sitzungstoken umschlossen in der Datenbank. Das Token kennt nur der Browser. Der Server hält den Haushaltsschlüssel also nur während einer Anfrage im Speicher.
- Dokumente sind mit dem Haushaltsschlüssel verschlüsselt, Schlüsselversion 1. Einen Wechsel des Haushaltsschlüssels sieht M8 nicht vor.
- Sicherungen: Der Haushalt hat ein Schlüsselpaar für HPKE. Der öffentliche Schlüssel verschlüsselt die Sicherung ohne Anmeldung, der private ist mit dem Haushaltsschlüssel umschlossen. Der Kopf jeder Sicherung trägt die Umschläge zum Zeitpunkt der Sicherung. Eine Sicherung öffnet deshalb, wer das damalige Passwort oder den damaligen Wiederherstellungsschlüssel kennt.
- Die Datenbank ist nicht feldverschlüsselt. Akten, Ereignisse und Beträge liegen im Klartext; geschützt sind sie über die Systemverschlüsselung und die Anmeldung.
- `buchung.erfasst_von` nennt schon heute den Benutzer.
- Das Schema kennt die Betriebsarten `einzel`, `haushalt_gemeinsam` und `haushalt_getrennt`; die Einrichtung setzt immer `einzel`.

## 2 Was die Trennung leisten kann

Diese Grenze bestimmt mehrere Antworten unten, deshalb steht sie vorn.

- **Innerhalb der Oberfläche** lässt sich durchsetzen, dass ein Benutzer nur Akten sieht, die ihm gehören oder freigegeben sind.
- **Gegen jemanden mit Zugriff auf den Rechner** (Docker, `.env`, Datenbank) schützt keine Variante die Akten, denn die Datenbank ist nicht feldverschlüsselt. Wer den Rechner verwaltet, sieht alles. Das ist im Haushalt oft dieselbe Person wie der Verwalter.
- **Gegen jemanden mit einer Sicherungsdatei** schützt nur, was die Sicherung verschlüsselt. Wer eine Sicherung öffnen kann, hat die ganze Datenbank des Haushalts.

Eine Trennung per Verschlüsselung zwischen Benutzern eines Haushalts brächte deshalb wenig: Sie schützte nur die Dokumente, nicht die Akten selbst. Frage 4 behandelt das ausführlich.

## 3 Frage 1: Wie bekommt ein weiterer Benutzer den Haushaltsschlüssel?

T-04: ohne dass der Server ihn im Klartext hält.

**Variante A – Einladungscode trägt einen Umschlag.** Ein angemeldeter Verwalter lädt ein. Der Server erzeugt einen Einladungscode im Format des Einmalcodes (zwölf Zeichen, 60 Bit, E-50) und umschließt den Haushaltsschlüssel mit einem Schlüssel, den Argon2id aus dem Code ableitet. Die Oberfläche zeigt den Code einmal; der Verwalter gibt ihn der Person. Mit dem Code legt die Person Anmeldename und Passwort fest. Der Server öffnet damit den Umschlag, legt die Umschläge des neuen Benutzers an und löscht die Einladung.

- Vorteile: nutzt nur, was es gibt; ein Schritt für die eingeladene Person; der Server hält den Haushaltsschlüssel nie dauerhaft im Klartext.
- Nachteile: Bis zur Annahme ist der Code ein Geheimnis, das den Zugang öffnet. Er braucht deshalb eine kurze Gültigkeit und darf nur einmal gelten.

**Variante B – Schlüsselpaar je Benutzer und Freischalten.** Jeder Benutzer bekommt ein Schlüsselpaar (X25519). Der private Schlüssel ist mit Passwort und Wiederherstellungsschlüssel umschlossen, so wie heute der Haushaltsschlüssel. Den Haushaltsschlüssel bekommt jeder Benutzer als HPKE-Umschlag an seinen öffentlichen Schlüssel, mit demselben Verfahren wie die Sicherung. Eine neue Person registriert sich zuerst ohne Haushaltsschlüssel; dann schaltet ein angemeldeter Verwalter sie frei, und der Server umschließt den Haushaltsschlüssel an ihren öffentlichen Schlüssel.

- Vorteile: Kein Geheimnis wandert von Hand zu Hand. Vor allem kann der Server den Haushaltsschlüssel jedem Benutzer neu zustellen, ohne dessen Passwort zu kennen. Das braucht der Schlüsselwechsel (Frage 3).
- Nachteile: zwei Schritte. Die Registrierung ohne Code wäre für jeden im Heimnetz offen, sie braucht also doch einen Code. Mehr Umschläge, mehr Code.

**Variante C – Schlüssel beim Server.** Der Server hält den Haushaltsschlüssel mit einem Schlüssel aus der `.env` umschlossen.

- Vorteile: am einfachsten.
- Nachteile: Der Schlüssel liegt neben den Daten. Das ist praktisch Klartext und verfehlt T-04. Verworfen.

**Empfehlung: A und B zusammen.** Ein Schlüsselpaar je Benutzer wie in B, weil nur so der Schlüsselwechsel nach dem Entfernen eines Benutzers ohne die Passwörter der anderen geht. Die Übergabe läuft wie in A über einen Einladungscode, in einem Schritt für die eingeladene Person:

1. Der Verwalter lädt ein. Der Server erzeugt den Code, umschließt den Haushaltsschlüssel mit einem Schlüssel aus dem Code (Argon2id, eigenes Salz) und speichert Umschlag, Ablaufzeit und den einladenden Verwalter in der neuen Tabelle `einladung`.
2. Die Person gibt Code, Anmeldename und Passwort ein. Der Server öffnet den Umschlag, legt ihr Schlüsselpaar an, umschließt den privaten Schlüssel mit dem Passwort und den Haushaltsschlüssel an ihren öffentlichen Schlüssel. Dann löscht er die Einladung und zeigt den Wiederherstellungsschlüssel (Frage 2).
3. Der Code gilt einmal und 24 Stunden lang. Der Verwalter kann eine offene Einladung zurückziehen. Ein falscher Code antwortet immer gleich und verbraucht die Einladung nicht. Eine Sperre nach Fehlversuchen entfällt wie beim Einmalcode, weil Raten bei 60 Bit nicht lohnt (E-50).
4. Die Tabelle `einladung` kommt nicht in die Sicherung, wie `sitzung`. Sonst öffnete ein Code, den jemand auf dem Bildschirm gesehen hat, auch nach seinem Ablauf noch den Umschlag in einer älteren Sicherung.

Zusatzdaten: Der HPKE-Umschlag des Haushaltsschlüssels nennt Haushalt, Benutzer und Schlüsselversion, der Umschlag der Einladung nennt Haushalt und Einladung. So gilt kein Umschlag für einen anderen Benutzer, eine andere Einladung oder eine andere Version.

## 4 Frage 2: Wiederherstellungsschlüssel weiterer Benutzer

**Variante A – eigener Schlüssel je Benutzer.** Jeder Benutzer bekommt bei der Annahme der Einladung seinen eigenen Wiederherstellungsschlüssel und bestätigt dessen Sicherung durch erneute Eingabe, wie heute (E-42). Er umschließt den privaten Schlüssel des Benutzers, nicht mehr direkt den Haushaltsschlüssel.

- Vorteile: Jeder kann sein vergessenes Passwort selbst zurücksetzen. Wer seinen Schlüssel verliert, gefährdet nur sich. Passt zum bestehenden Ablauf.
- Nachteile: mehr Zettel im Haushalt; jeder Schlüssel öffnet die Sicherungen (unten).

**Variante B – ein Schlüssel für den Haushalt.** Nur der erste Benutzer hat einen Wiederherstellungsschlüssel; er setzt die Passwörter aller zurück.

- Vorteile: ein Zettel.
- Nachteile: Wer ihn hat, kann jedes Konto übernehmen. Wer ihn verliert, verliert für alle den Rückweg. Verworfen.

**Variante C – kein Schlüssel für weitere Benutzer; der Verwalter setzt zurück.** Ein vergessenes Passwort setzt der Verwalter mit einer neuen Einladung zurück.

- Vorteile: weniger Zettel.
- Nachteile: Der Verwalter kann damit jedes Konto übernehmen. Ist er nicht erreichbar, kommt niemand weiter.

**Empfehlung: A.** Dazu gilt: Ein Wiederherstellungsschlüssel öffnet nur den eigenen privaten Schlüssel. Damit erreicht er den Haushaltsschlüssel und öffnet jede Sicherung des Haushalts aus der Zeit, in der er galt (Abschnitt 11).

## 5 Frage 3: Was geschieht beim Entfernen eines Benutzers?

Wer entfernt wird, hat keinen Zugang mehr zur Oberfläche. Er kann aber Folgendes behalten haben: sein altes Passwort, seinen Wiederherstellungsschlüssel und vielleicht Zugriff auf das Ziel der Sicherungen, etwa ein gemeinsames NAS. Mit einer älteren Sicherung und seinem alten Passwort kommt er an den Haushaltsschlüssel. Bleibt der Schlüssel gleich, öffnet er damit auch alle späteren Dokumente und, über den privaten Schlüssel der Sicherung, alle späteren Sicherungen.

**Variante A – nur den Zugang sperren.** Sitzungen beenden, Umschläge löschen, Anmeldung sperren.

- Vorteile: sofort, einfach.
- Nachteile: Hat die Person Zugriff auf das Ziel der Sicherungen, liest sie mit ihrem alten Passwort jede künftige Sicherung.

**Variante B – Zugang sperren und Schlüssel wechseln.** Wie A, dann:

1. Neuer Haushaltsschlüssel mit der nächsten Schlüsselversion. Der Server stellt ihn jedem verbleibenden Benutzer als HPKE-Umschlag an seinen öffentlichen Schlüssel zu (Frage 1); Passwörter braucht er dafür nicht.
2. Der alte Haushaltsschlüssel bleibt mit dem neuen umschlossen, bis alles neu verschlüsselt ist; danach wird er gelöscht.
3. Neues Schlüsselpaar der Sicherung, weil die entfernte Person den alten privaten Schlüssel aus einer älteren Sicherung kennen kann.
4. Dokumente und kleine Datensätze werden mit dem neuen Schlüssel neu verschlüsselt. Jedes Dokument wird dabei wie heute erst unter einem Zwischennamen vollständig geschrieben und dann umbenannt (Kap. 11.1, Ablage). Der Lauf lässt sich jederzeit fortsetzen, weil jedes Dokument seine Schlüsselversion trägt.
5. Sofort eine neue Sicherung, wie nach einem neuen Passwort (E-44).

- Vorteile: Künftige Dokumente und Sicherungen sind für die entfernte Person zu.
- Nachteile: Aufwand, weil jedes Dokument neu geschrieben wird; bei einigen hundert Dokumenten bis 20 MiB dauert das Minuten. Ältere Sicherungen bleiben mit dem alten Passwort lesbar, bis die Aufbewahrung sie löscht (höchstens etwa fünf Wochen, die Sicherung von vor dem Update bis zum nächsten Update). Das lässt sich nicht nachträglich ändern, weil das Backend keinen Zugriff auf das Ziel hat (E-44).

**Variante C – Schlüsselwechsel nur auf Wunsch.** Wie A; den Wechsel aus B löst der Verwalter getrennt aus („Schlüssel wechseln“).

- Vorteile: Wer weiß, dass die Person nie an das Ziel kam, spart den Aufwand.
- Nachteile: Die Entscheidung verlangt ein Verständnis, das man im Haushalt nicht voraussetzen kann. Vergessen ist leicht.

**Empfehlung: B, immer.** Entfernen ist selten, und wer jemanden entfernt, will ihn draußen haben. Dazu:

- **Wer rechnet:** Der Haushaltsschlüssel steht nur in einer Anfrage eines angemeldeten Benutzers zur Verfügung (Kap. 11.1). Den Wechsel treibt deshalb die Oberfläche in Abschnitten an, etwa 20 Dokumente je Anfrage, mit Fortschrittsanzeige. Bricht er ab, setzt ihn die nächste Anmeldung eines berechtigten Benutzers fort. Der Dienst `sicherung` bleibt ohne Haushaltsschlüssel.
- **Hinweis vor dem Entfernen:** „Ältere Sicherungen öffnet sein bisheriges Passwort noch, bis sie ablaufen. Wer an das Ziel der Sicherungen kommt, kann sie lesen.“ Löschen kann der Verwalter ältere Sicherungen nur von Hand im Ziel.
- **Die Zeile in `benutzer` bleibt**, als deaktiviert: `buchung.erfasst_von` und das Audit-Log verweisen auf sie. Anmeldename und Anzeige bleiben, die Anmeldung ist gesperrt, Umschläge, Sitzungen, Gerätesperren und Fehlversuche sind gelöscht.
- **Seine Akten** behandelt Frage 7.

## 6 Frage 4: Ein Haushaltsschlüssel oder mehrere?

In `haushalt_getrennt` liegt die Frage nahe, ob Dokumente verschiedener Benutzer verschiedene Schlüssel brauchen.

**Variante A – ein Schlüssel je Haushalt.** Wie heute; die Trennung setzen Oberfläche und API durch.

- Vorteile: einfach. Freigaben und Übertragungen kosten keine Neuverschlüsselung. Sicherung und Wiederherstellung bleiben, wie sie sind.
- Nachteile: Die Dokumente sind zwischen Benutzern nicht per Verschlüsselung getrennt.

**Variante B – ein Schlüssel je Benutzer.** Dokumente sind mit dem Schlüssel des Eigentümers der Akte verschlüsselt.

- Vorteile: Ein anderer Benutzer kann die Dokumente auch mit einer Sicherung nicht lesen, wenn sie ihm nicht freigegeben sind.
- Nachteile: Jede Freigabe und jede Übertragung muss Schlüssel weitergeben oder neu verschlüsseln. Der private Schlüssel der Sicherung müsste mit mehreren Schlüsseln umschlossen sein. Die Akten selbst liegen trotzdem im Klartext in der Datenbank (Abschnitt 2).

**Variante C – ein Schlüssel je Akte.** Jede Akte hat einen eigenen Schlüssel, umschlossen an jeden Berechtigten.

- Vorteile: Freigabe heißt nur „Umschlag dazu“, Entzug heißt „Schlüssel der Akte wechseln“.
- Nachteile: der größte Aufwand. Schützt ebenfalls nur die Dokumente.

**Empfehlung: A.** B und C trennen die Dokumente, während Akte, Gläubiger, Beträge und Ereignisse im Klartext in derselben Datenbank stehen. Der Gewinn steht in keinem Verhältnis zum Aufwand. Die Oberfläche sagt in `haushalt_getrennt` deutlich, was die Trennung leistet: „Andere Benutzer sehen Ihre Akten in der Oberfläche nicht. Wer den Rechner verwaltet oder eine Sicherung öffnen kann, sieht alle Daten des Haushalts.“ Ob das für eine Trennung zwischen Haushaltsmitgliedern genügt, ist eine offene Rechtsfrage (R-1).

## 7 Frage 5: Betriebsarten

Bedeutung, wie im Fachkonzept angelegt:

- `einzel`: ein Benutzer.
- `haushalt_gemeinsam`: Alle Benutzer sehen und bearbeiten alle Akten (Kap. 11.1, Rechte).
- `haushalt_getrennt`: Jeder sieht nur eigene und freigegebene Akten.

**Wann wird gewählt?**

- Variante A – im Installer (Kap. 11.2 und M9a sehen den Schritt „Betriebsart wählen“ vor). Nachteil: Der Installer läuft, bevor es einen Benutzer gibt; die Frage ist dort abstrakt, und wer allein beginnt, muss sie trotzdem beantworten.
- Variante B – in der Oberfläche, wenn der Verwalter den zweiten Benutzer einlädt. Vorteil: Die Frage kommt, wenn sie zählt, mit beiden Antworten in Worten. Nachteil: weicht vom bisherigen Text in Kap. 11.2 und 13 ab.
- **Empfehlung: B.** Der Installer bleibt ohne neuen Schritt; Kap. 11.2 und M9a werden angepasst.

**Wechsel der Betriebsart:**

- Von `haushalt_gemeinsam` nach `haushalt_getrennt`: erlaubt, durch einen Verwalter. Jede Akte behält ihren Eigentümer (Frage 7), Freigaben entstehen keine. Vorher nennt die Oberfläche, dass jeder danach nur noch seine Akten sieht.
- Von `haushalt_getrennt` nach `haushalt_gemeinsam`: legt alle Akten für alle offen. **Empfehlung:** in M9a nicht anbieten. Wer es braucht, gibt die Akten einzeln frei. Ob eine Öffnung ohne Zustimmung jedes Betroffenen überhaupt zulässig wäre, ist eine offene Rechtsfrage (R-2).
- Zurück nach `einzel`: wenn nur noch ein Benutzer aktiv ist, automatisch. Eigentümer bleiben gespeichert.

## 8 Frage 6: Wer verwaltet Benutzer?

- Variante A – jeder Benutzer darf einladen und entfernen. Einfach, aber jeder kann jeden aussperren.
- Variante B – Rolle Verwalter. Nur ein Verwalter lädt ein, entfernt, ernennt andere zum Verwalter, wechselt die Betriebsart und zieht Einladungen zurück. Der erste Benutzer ist Verwalter. Den letzten Verwalter kann niemand entfernen oder herabstufen.
- **Empfehlung: B.** Der Verwalter sieht in `haushalt_getrennt` keine fremden Akten, nur die Liste der Benutzer und die Einträge der Benutzerverwaltung im Audit-Log. Die Sperre eines anderen Benutzers hebt er nicht auf; sie läuft nach 15 Minuten ab (Kap. 11.1). Ein Passwort setzt er nicht zurück; dafür hat jeder seinen Wiederherstellungsschlüssel (Frage 2).

## 9 Frage 7: Eigentümer und Freigaben einer Akte

**Eigentümer:** Wer die Akte anlegt. Bestehende Akten bekommen bei der Migration den einzigen Benutzer. Der Eigentümer wird in jeder Betriebsart gespeichert, damit ein späterer Wechsel nach `haushalt_getrennt` geht.

**Stufen der Freigabe:**

| Recht | Darf |
|---|---|
| lesen | Akte, Berechnung, Fristen, Verjährung, Ereignisse und Dokumente ansehen, Dokumente herunterladen, Schreiben als Entwurf erzeugen, ohne sie abzulegen |
| bearbeiten | zusätzlich Ereignisse, Zahlungen, Bestandteile und Dokumente erfassen und entfernen, Schreiben an der Akte ablegen, Zahlungen aus dem Import zuordnen |
| Eigentümer | zusätzlich freigeben und Freigaben entziehen, übertragen, löschen (E-45), als irrtümlich angelegt schließen (E-46) |

**Übertragung:** Der Eigentümer überträgt die Akte an einen anderen aktiven Benutzer. Seine eigene Stufe wählt er dabei: keine, lesen oder bearbeiten. Eine Annahme durch den Empfänger gibt es in dieser Empfehlung nicht.

**Akten eines entfernten Benutzers in `haushalt_getrennt`:**

- Variante A: Vor dem Entfernen muss der Verwalter jede Akte einem verbleibenden Benutzer übertragen. Nachteil: Der Verwalter sieht damit die Akten eines anderen.
- Variante B: Die Akten bleiben beim deaktivierten Benutzer und sind für niemanden sichtbar, außer über schon bestehende Freigaben. Ein Verwalter kann sie später ausdrücklich übertragen; das Audit-Log hält es fest.
- **Empfehlung: B.** Ob und wann eine Übertragung ohne Zustimmung des Betroffenen zulässig ist, ist eine offene Rechtsfrage (R-3). Löschen lässt sich eine Akte mit Buchungen ohnehin nicht (E-45).

**Was sonst in `haushalt_getrennt` getrennt sein muss** (in `haushalt_gemeinsam` sieht jeder alles):

- **Gläubiger:** Ein Gläubiger ist sichtbar, wenn eine sichtbare Akte ihn nutzt oder der Benutzer ihn angelegt hat. Sonst verriete die Liste der Gläubiger fremde Schulden.
- **Import:** Ein Kontoauszug gehört dem Benutzer, der ihn importiert; nur er sieht die Zeilen. Zuordnungsvorschläge gibt es nur zu Akten mit dem Recht „bearbeiten“.
- **Dashboard:** Restschuld, Fristen, Raten und Aufgaben nur aus sichtbaren Akten. Das Widget „Sicherung“ und der Hinweis bei ausbleibender Sicherung gelten für alle.
- **Gemerkter Absender:** schon heute je Benutzer (E-47).
- **API:** Jede Anfrage auf eine Akte, ein Dokument oder einen Beleg prüft die Stufe. Eine fremde Akte antwortet wie eine nicht vorhandene (404), damit niemand anhand der Antwort erkennt, dass es sie gibt.

## 10 Frage 8: Audit-Log

Kap. 11.1: „Nur anhängend. Es hält fest, wer wann welche Entität geändert hat.“

**Inhalt:**

- Variante A – nur Metadaten: Zeitpunkt (UTC), Benutzer, Entitätstyp, ID, Aktion (angelegt, geändert, gelöscht, storniert, freigegeben, übertragen, …) und die Namen der geänderten Felder, ohne Werte.
- Variante B – mit alten und neuen Werten.
- **Empfehlung: A.** B hätte Namen, Aktenzeichen und Beträge in einer Tabelle, aus der nie etwas gelöscht wird. Eine gelöschte Akte (E-45) bliebe dann in Teilen für immer erhalten. Buchungen sind ohnehin unveränderlich und tragen ihre Geschichte selbst (Kap. 4.1).

**Wer schreibt es:**

- Variante A – die Anwendung in jeder ändernden Funktion. Vorteil: kennt den Zusammenhang. Nachteil: Wer einen Aufruf vergisst, hat eine Lücke.
- Variante B – Trigger in der Datenbank auf den Fachtabellen. Die Anwendung setzt zu Beginn jeder Transaktion den Benutzer (`SET LOCAL`); ohne gesetzten Benutzer lehnt der Trigger eine Änderung durch die Laufzeitrolle ab.
- **Empfehlung: B.** Wie beim Buchungskern darf die Laufzeitrolle das Log nur lesen und anhängen, nicht ändern oder löschen, und keine Trigger abschalten (E-19). Migrationen und Wiederherstellung laufen als Eigentümerrolle und schreiben nichts ins Log; eine Wiederherstellung trägt danach einen eigenen Eintrag ein.

**Umfang:** Änderungen an Akten und allem, was zu ihnen gehört, an Gläubigern, Importen, Freigaben, Benutzern, Rollen, Betriebsart, Passwörtern und Wiederherstellungsschlüsseln (nur „geändert“) sowie der Schlüsselwechsel. Lesende Zugriffe und Anmeldungen nicht. Ein Protokoll, wer wann angemeldet war, wäre ein Verhaltensprotokoll der Haushaltsmitglieder; ob es das geben darf, ist eine offene Rechtsfrage (R-4).

**Wer sieht es:** In `haushalt_gemeinsam` jeder alles. In `haushalt_getrennt` jeder die Einträge zu Entitäten, die er sehen darf, der Verwalter zusätzlich die Benutzerverwaltung.

**Aufbewahrung:** unbegrenzt, weil nur angehängt wird. Die Sicherung enthält das Log. Ob unbegrenzte Aufbewahrung zulässig ist, gehört zu R-4.

## 11 Folgen für Sicherung, Wiederherstellung, Update, Sperre je Gerät und Einmalcode

Bezogen auf die Empfehlungen oben.

### 11.1 Sicherung

- **Kopf:** Er trägt für jeden aktiven Benutzer die Umschläge seines privaten Schlüssels (Passwort und Wiederherstellungsschlüssel) und den HPKE-Umschlag des Haushaltsschlüssels, dazu wie heute den privaten Schlüssel der Sicherung, umschlossen mit dem Haushaltsschlüssel. Geöffnet wird so: Passwort → privater Schlüssel des Benutzers → Haushaltsschlüssel → privater Schlüssel der Sicherung → Dump. Das Format des Kopfs bekommt eine neue Nummer.
- **Wer öffnet:** Jeder Benutzer mit seinem damaligen Passwort oder Wiederherstellungsschlüssel öffnet die ganze Sicherung, also auch die Akten der anderen. Die Alternative, nur Umschläge der Verwalter in den Kopf zu legen, schützt nicht vor dem Verwalter und nimmt den anderen den Rückweg. **Empfehlung:** alle aktiven Benutzer; die Oberfläche sagt es in `haushalt_getrennt` (Frage 4).
- **Anlässe für eine sofortige Sicherung** (heute: neues Passwort, Zurücksetzen, neuer Wiederherstellungsschlüssel): dazu die Annahme einer Einladung und der Abschluss eines Schlüsselwechsels.
- **Nicht gesichert** werden wie heute `sitzung`, `sicherungsauftrag`, `sicherungsstand`, `geraetesperre` und `fehlversuch`, neu auch `einladung` (Frage 1).
- Der Dienst `sicherung` bleibt ohne Haushaltsschlüssel und braucht keine neuen Rechte.

### 11.2 Wiederherstellung

- Sie muss Sicherungen im alten und im neuen Format des Kopfs öffnen. Ältere Sicherungen aus der Zeit vor M9a bleiben bis zum Ende ihrer Aufbewahrung wichtig.
- **Die Benutzer kommen im Stand der Sicherung zurück.** Wer seitdem entfernt wurde, ist wieder aktiv, mit dem alten Passwort; wer seitdem dazukam, fehlt. **Empfehlung:** Der Prüflauf vergleicht die Benutzer der Sicherung mit dem laufenden Bestand. Kommen entfernte Benutzer zurück, nennt `wiederherstellen.sh` ihre Anmeldenamen und fragt vor dem Umschalten nach. Danach zeigt die Oberfläche dem Verwalter einen Hinweis, sie erneut zu entfernen; das löst wieder den Schlüsselwechsel aus.
- **Abgebrochener Schlüsselwechsel in der Sicherung:** Eine Sicherung kann mitten in einem Wechsel entstehen. Sie trägt dann beide Schlüsselversionen; der Prüflauf entschlüsselt die Stichprobe mit der Version, die jedes Dokument nennt, und die nächste Anmeldung setzt den Wechsel fort.
- `--nur-schluessel` gilt für den Wiederherstellungsschlüssel jedes Benutzers der Sicherung. Die Probe im Installer bleibt beim Benutzer, der den Haushalt eingerichtet hat.

### 11.3 Update

- Die Migration legt an: Schlüsselpaare der Benutzer, HPKE-Umschläge des Haushaltsschlüssels, `einladung`, Rolle am Benutzer, Status „deaktiviert“, Eigentümer und Freigaben der Akten, das Audit-Log samt Triggern und Rechten. Eigentümer bestehender Akten wird der einzige Benutzer, er wird Verwalter. Die Betriebsart bleibt `einzel`.
- **Das Schlüsselpaar des bestehenden Benutzers** kann die Migration nicht anlegen, weil sie kein Passwort kennt. Es entsteht bei der nächsten Anmeldung, wie bei Benutzern aus der Zeit vor dem Schlüsselmodell (E-42).
- **Sein Wiederherstellungsschlüssel** umschließt bisher den Haushaltsschlüssel, künftig den privaten Schlüssel. Bei der Anmeldung ist er nicht zur Hand.
  - Variante A: Der Benutzer bekommt bei der ersten Anmeldung nach dem Update einen neuen Wiederherstellungsschlüssel und bestätigt ihn. Bis dahin zeigt die Oberfläche nichts anderes (E-42).
  - Variante B: Der alte Umschlag bleibt parallel, bis zum ersten Schlüsselwechsel. Das sind zwei Wege mit eigenem Code und eigenen Tests, und der alte Weg fällt beim ersten Wechsel still weg.
  - **Empfehlung: A.** Danach entsteht sofort eine Sicherung im neuen Format. Der Hinweis zum neuen Schlüssel sagt, dass der alte nur noch ältere Sicherungen öffnet.
- Die Rückkehr zur Vorversion (Kap. 11.2) spielt die Sicherung von vor dem Update mit der alten Fassung ein. Sie bleibt unberührt.
- Die Fassung, die M9a bringt, nennt im Text des Releases den neuen Wiederherstellungsschlüssel bei der ersten Anmeldung.

### 11.4 Sperre je Gerät

- Gezählt wird weiter je Benutzer und Gerät (Kap. 11.1). Mehrere Benutzer an einem Gerät sperren sich nicht gegenseitig.
- Wer im Heimnetz mehrere Anmeldenamen kennt, hat je Name fünf Versuche je Gerät und 15 Minuten. Das bleibt bei 12 Zeichen Mindestlänge vertretbar. **Empfehlung:** unverändert.
- Unbekannte Anmeldenamen zählen weiter nicht und antworten wie heute gleich wie ein falsches Passwort. Ein deaktivierter Benutzer antwortet ebenso; die Antwort verrät nicht, dass es ihn gab.
- Die Annahme einer Einladung zählt nicht zur Sperre (Frage 1, wie E-50).

### 11.5 Einmalcode der Einrichtung

- Der Einmalcode (E-50) bleibt allein für die Einrichtung des Haushalts und des ersten Benutzers. Er verfällt wie heute mit der Einrichtung.
- Der Einladungscode hat dasselbe Format und dieselbe Eingabe (Groß- und Kleinschreibung, Leerzeichen und Bindestriche zählen nicht; Vergleich in konstanter Zeit). Er kommt aber aus der Oberfläche, nicht aus der `.env`, gilt 24 Stunden und erscheint wie der Einmalcode in keinem Protokoll und keiner späteren Antwort. Der Weg über die `.env` scheidet aus: Er verlangte für jede Einladung Zugriff auf den Rechner.

## 12 Offene Rechtsfragen

Der Entwurf ergänzt keine Normen. Diese Punkte braucht eine rechtliche Klärung, bevor der Text ins Fachkonzept geht:

- **R-1** Genügt eine Trennung nur in der Oberfläche (Frage 4), wenn Haushaltsmitglieder getrennte Schulden verwalten und der Verwalter des Rechners alles sehen kann? Was muss die Oberfläche dazu sagen?
- **R-2** Darf ein Verwalter einen getrennten Haushalt für alle öffnen, ohne dass jeder Betroffene zustimmt (Frage 5)?
- **R-3** Darf ein Verwalter die Akten eines entfernten Benutzers einem anderen übertragen, und unter welchen Bedingungen (Frage 7)?
- **R-4** Darf das Audit-Log festhalten, wer wann was geändert hat, und wie lange? Dürfte es auch Anmeldungen festhalten (Frage 8)?
- **R-5** Enthält eine Sicherung die Daten aller Haushaltsmitglieder und öffnet jedes mit seinem Passwort (Abschnitt 11.1): Was muss die Oberfläche dazu sagen?

## 13 Verfahren und Bibliotheken

| Zweck | Verfahren | Bibliothek |
|---|---|---|
| Schlüssel aus Passwort, Wiederherstellungsschlüssel und Einladungscode | Argon2id, Parameter wie der Passwort-Hash (RFC 9106) | `argon2-cffi` |
| Umschläge mit symmetrischem Schlüssel, Dokumente, kleine Datensätze | AES-256-GCM, Nonce 96 Bit, Zusatzdaten mit Art, Haushalt, Benutzer und Version | `cryptography` |
| Schlüsselpaar je Benutzer, Umschlag des Haushaltsschlüssels | HPKE nach RFC 9180 (X25519, HKDF-SHA256, AES-256-GCM), dieselbe Suite wie die Sicherung | `cryptography` |
| Schlüssel der Sitzung | HKDF-SHA256 aus dem Sitzungstoken, wie heute | `cryptography` |
| Einladungscode | 60 Bit aus dem Zufallsgenerator des Betriebssystems, Format wie E-50 | Python `secrets` |

## 14 Entscheidungen für Henry

Jede Frage mit der Empfehlung aus diesem Entwurf.

1. **Wie kommt eine weitere Person in den Haushalt?** Ein Verwalter erzeugt in der Oberfläche einen Einladungscode. Mit ihm legt die Person einmal und innerhalb von 24 Stunden ihren Zugang an. *Empfehlung: ja, so; 24 Stunden.*
2. **Bekommt jede Person ein eigenes Schlüsselpaar?** Damit lässt sich der Haushaltsschlüssel später allen neu zustellen, ohne ihre Passwörter zu kennen. *Empfehlung: ja.*
3. **Hat jede Person ihren eigenen Wiederherstellungsschlüssel?** *Empfehlung: ja, jede ihren eigenen, mit Bestätigung wie heute.*
4. **Was geschieht, wenn jemand entfernt wird?** Zugang sofort gesperrt, dann neuer Haushaltsschlüssel, alle Dokumente neu verschlüsselt, neue Schlüssel für die Sicherung und sofort eine neue Sicherung. *Empfehlung: immer so, ohne Wahl.*
5. **Darf der Verwalter beim Entfernen ältere Sicherungen löschen lassen?** Ältere Sicherungen öffnet das alte Passwort der entfernten Person noch, bis sie ablaufen. *Empfehlung: nein, nur ein deutlicher Hinweis; löschen nur von Hand.*
6. **Ein Schlüssel für den ganzen Haushalt oder einer je Person?** *Empfehlung: einer für den Haushalt. Die Oberfläche trennt die Akten und sagt deutlich, dass jemand mit Zugriff auf den Rechner oder eine Sicherung alles sehen kann.*
7. **Wo wählt man „gemeinsam“ oder „getrennt“?** *Empfehlung: in der Oberfläche beim Einladen der zweiten Person, nicht im Installer.*
8. **Darf man die Betriebsart wechseln?** *Empfehlung: von „gemeinsam“ nach „getrennt“ ja, umgekehrt in diesem Schritt nicht.*
9. **Wer verwaltet die Benutzer?** *Empfehlung: eine Rolle „Verwalter“. Die erste Person ist Verwalter, mindestens einer bleibt. Der Verwalter sieht keine fremden Akten.*
10. **Welche Stufen der Freigabe gibt es?** *Empfehlung: „lesen“ und „bearbeiten“. Freigeben, übertragen und löschen darf nur der Eigentümer.*
11. **Was wird aus den Akten einer entfernten Person?** *Empfehlung: Sie bleiben bei ihr und sind für niemanden sichtbar. Der Verwalter kann sie später ausdrücklich übertragen.*
12. **Was steht im Audit-Log?** *Empfehlung: wer, wann, was, welche Felder, aber keine Inhalte. Die Datenbank schreibt es selbst und erlaubt nur Anhängen. Anmeldungen stehen nicht darin.*
13. **Was gilt nach einer Wiederherstellung, wenn darin eine inzwischen entfernte Person steckt?** *Empfehlung: Das Skript nennt sie und fragt nach; danach fordert die Oberfläche den Verwalter auf, sie erneut zu entfernen.*
14. **Was muss die bestehende Person nach dem Update tun?** *Empfehlung: bei der ersten Anmeldung einen neuen Wiederherstellungsschlüssel aufschreiben und bestätigen. Der alte öffnet danach nur noch ältere Sicherungen.*
15. **Die offenen Rechtsfragen R-1 bis R-5.** *Empfehlung: vor der Übernahme ins Fachkonzept klären. Bis dahin gelten die Empfehlungen oben als die vorsichtigere Wahl.*
