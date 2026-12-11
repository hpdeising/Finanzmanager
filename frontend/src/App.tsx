// SPDX-License-Identifier: AGPL-3.0-or-later
// Seitenwahl über den Hash der Adresse: #/ ist die Übersicht (Dashboard), #/akten die
// Aktenliste, #/akten/<id> eine Akte, #/akten/<id>/schreiben ihre Schreiben, #/importe der
// Import, #/importe/<id> ein Importlauf, #/zugang Passwort und Wiederherstellungsschlüssel,
// #/lizenzen die Lizenzen (auch vor der Einrichtung und ohne Anmeldung erreichbar),
// #/passwort-vergessen das Zurücksetzen mit dem Wiederherstellungsschlüssel (ohne Anmeldung).
// Hier, nicht im Kern, setzt sich ein Importlauf (Kern) mit der Zuordnung des Moduls zusammen;
// der Kern kennt kein Modul.
// Vor allem anderen fragt die App den Stand der Sitzung ab: Einrichtung, Anmeldung oder die
// gewählte Seite. Lehnt der Server später eine Anfrage mit 401 ab (Sitzung abgelaufen),
// erscheint wieder die Anmeldung (Fachkonzept 11.1). Ist die Sicherung des
// Wiederherstellungsschlüssels nicht bestätigt, zeigt die App nur sie (E-42); den Schlüssel
// hält sie nur in diesem Zustand, nie im Speicher des Browsers. Nach einem neuen Passwort oder
// einem neuen, bestätigten Wiederherstellungsschlüssel verlangt sie eine neue Sicherung (E-44).
// Angemeldet warnt sie über jeder Seite, wenn die Sicherung ausbleibt (Kap. 11.1).
import { useCallback, useEffect, useRef, useState } from "react";

import { api, beiAbgelaufenerSitzung, setzeCsrfToken, type Schemas } from "./kern/api/client";
import { Anmeldung } from "./kern/Anmeldung";
import { Dashboard } from "./kern/dashboard/Dashboard";
import { Einrichtung } from "./kern/Einrichtung";
import { Importe } from "./kern/import/Importe";
import { Lauf } from "./kern/import/Lauf";
import { Lizenzen } from "./kern/Lizenzen";
import { PasswortVergessen } from "./kern/PasswortVergessen";
import { Rahmen } from "./kern/Rahmen";
import { SicherungFaellig } from "./kern/SicherungFaellig";
// Registriert außerdem das Widget „Sicherung“ des Kerns.
import { SicherungsWarnung } from "./kern/Sicherungsstand";
import { Wiederherstellung } from "./kern/Wiederherstellung";
import { Zugang } from "./kern/Zugang";
import { Akte } from "./module/verbindlichkeiten/Akte";
import { Aktenliste } from "./module/verbindlichkeiten/Aktenliste";
import { Schreiben, vergissAbsenderImBrowser } from "./module/verbindlichkeiten/Schreiben";
import { Zuordnung } from "./module/verbindlichkeiten/Zuordnung";
// Registriert die Dashboard-Widgets des Moduls beim Kern.
import "./module/verbindlichkeiten/widgets";

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const neu = () => setHash(window.location.hash);
    window.addEventListener("hashchange", neu);
    return () => window.removeEventListener("hashchange", neu);
  }, []);
  return hash;
}

export function App() {
  const hash = useHash();
  const [sitzung, setSitzung] = useState<Schemas["SitzungAusgabe"] | null>(null);
  const [fehler, setFehler] = useState(false);
  // Auftrag an den Sicherungsdienst, dessen Ergebnis der Hinweis zeigt (E-44).
  const [sicherung, setSicherung] = useState<{ auftrag: string | null } | null>(null);
  // Ein neuer Schlüssel zählt erst, wenn er bestätigt ist; der erste nach der Einrichtung
  // ersetzt keinen, den eine Sicherung schon trägt.
  const schluesselErneuert = useRef(false);

  const uebernimm = useCallback((neu: Schemas["SitzungAusgabe"]) => {
    setzeCsrfToken(neu.csrf_token ?? null);
    setSitzung(neu);
  }, []);

  // Den Absender merkt sich jetzt der Server; was ältere Versionen im Browser abgelegt haben,
  // verschwindet beim ersten Laden (E-47).
  useEffect(() => vergissAbsenderImBrowser(), []);

  useEffect(() => {
    beiAbgelaufenerSitzung(() => setSitzung({ eingerichtet: true, angemeldet: false }));
    void api.GET("/api/sitzung").then(({ data }) => {
      if (data) {
        uebernimm(data);
      } else {
        setFehler(true);
      }
    });
    return () => beiAbgelaufenerSitzung(null);
  }, [uebernimm]);

  const zurueckgesetzt = useCallback(
    (neu: Schemas["SitzungAusgabe"]) => {
      uebernimm(neu);
      setSicherung({ auftrag: neu.sicherungsauftrag ?? null });
      window.location.hash = "#/";
    },
    [uebernimm],
  );

  const passwortGeaendert = useCallback(
    (neu: Schemas["SitzungAusgabe"]) => {
      uebernimm(neu);
      setSicherung({ auftrag: neu.sicherungsauftrag ?? null });
    },
    [uebernimm],
  );

  // Ein neuer Schlüssel ersetzt den alten sofort und ist erst nach der Eingabe bestätigt.
  const neuerSchluessel = useCallback((schluessel: string) => {
    schluesselErneuert.current = true;
    setSitzung(
      (alt) =>
        alt && {
          ...alt,
          wiederherstellung_bestaetigt: false,
          wiederherstellungsschluessel: schluessel,
        },
    );
  }, []);

  const bestaetigt = useCallback((auftrag: string | null) => {
    if (schluesselErneuert.current) {
      schluesselErneuert.current = false;
      setSicherung({ auftrag });
    }
    setSitzung(
      (alt) =>
        alt && { ...alt, wiederherstellung_bestaetigt: true, wiederherstellungsschluessel: null },
    );
  }, []);

  const abmelden = useCallback(() => {
    void api.POST("/api/abmeldung").finally(() => {
      setSicherung(null);
      uebernimm({ eingerichtet: true, angemeldet: false });
      window.location.hash = "#/";
    });
  }, [uebernimm]);

  const akte = /^#\/akten\/([0-9a-f-]{36})$/.exec(hash);
  const schreiben = /^#\/akten\/([0-9a-f-]{36})\/schreiben$/.exec(hash);
  const lauf = /^#\/importe\/([0-9a-f-]{36})$/.exec(hash);
  let seite = <Dashboard />;
  if (hash === "#/lizenzen") {
    seite = <Lizenzen />;
  } else if (fehler) {
    seite = <p className="kern-body">Der Server antwortet nicht. Bitte die Seite neu laden.</p>;
  } else if (sitzung === null) {
    seite = <p className="kern-body">Lädt …</p>;
  } else if (!sitzung.eingerichtet) {
    seite = <Einrichtung fertig={uebernimm} />;
  } else if (!sitzung.angemeldet) {
    seite =
      hash === "#/passwort-vergessen" ? (
        <PasswortVergessen angemeldet={zurueckgesetzt} />
      ) : (
        <Anmeldung angemeldet={uebernimm} />
      );
  } else if (sitzung.wiederherstellung_bestaetigt === false) {
    seite = (
      <Wiederherstellung
        schluessel={sitzung.wiederherstellungsschluessel ?? null}
        bestaetigt={bestaetigt}
        neu={neuerSchluessel}
      />
    );
  } else if (hash === "#/zugang") {
    seite = <Zugang geaendert={passwortGeaendert} neuerSchluessel={neuerSchluessel} />;
  } else if (hash === "#/akten") {
    seite = <Aktenliste />;
  } else if (akte?.[1]) {
    seite = <Akte id={akte[1]} />;
  } else if (schreiben?.[1]) {
    seite = <Schreiben akteId={schreiben[1]} />;
  } else if (hash === "#/importe") {
    seite = <Importe />;
  } else if (lauf?.[1]) {
    const laufId = lauf[1];
    seite = (
      <Lauf
        id={laufId}
        zuordnung={(offen, neuLaden) => (
          <Zuordnung laufId={laufId} zeilen={offen} gebucht={neuLaden} />
        )}
      />
    );
  }
  const angemeldet =
    sitzung?.angemeldet && sitzung.anmeldename
      ? { anmeldename: sitzung.anmeldename, abmelden }
      : null;
  const hinweis =
    sicherung && angemeldet && sitzung?.wiederherstellung_bestaetigt !== false ? (
      <SicherungFaellig
        key={sicherung.auftrag ?? "ohne"}
        auftrag={sicherung.auftrag}
        schliessen={() => setSicherung(null)}
      />
    ) : null;
  const warnung =
    angemeldet && sitzung?.wiederherstellung_bestaetigt !== false ? <SicherungsWarnung /> : null;
  return (
    <Rahmen angemeldet={angemeldet}>
      {warnung}
      {hinweis}
      {seite}
    </Rahmen>
  );
}
