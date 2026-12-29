// SPDX-License-Identifier: AGPL-3.0-or-later
// Seitenwahl über den Hash der Adresse: #/ ist die Übersicht (Dashboard), #/akten die
// Aktenliste, #/akten/<id> eine Akte mit dem Reiter „Überblick“, #/akten/<id>/<reiter> ein
// anderer Reiter der Akte (verlauf, wiedervorlagen, forderung, notizen, dokumente,
// einstellungen), dahinter optional ?ziel=<kennung> für einen Sprung auf der Seite,
// #/akten/<id>/chat der Chat zur Akte (auf breiten Fenstern neben dem Überblick, E-66),
// #/akten/<id>/schreiben ihre Schreiben,
// #/akten/<id>/chronik leitet auf den Verlauf der Akte (früher die Chronik), #/importe der
// Import, #/importe/<id> ein Importlauf, #/konten die eigenen Konten, #/konten/umsaetze ihre
// Umsätze (dahinter optional /<id> für ein Konto), #/konten/auszug das Einlesen eines
// Kontoauszugs (dahinter optional /<id> für ein Konto), #/konten/zuordnen die Vorschläge zum Zuordnen, #/konten/monat die
// Monatsübersicht, #/konten/kategorien Kategorien und Regeln, #/konten/wechselkurse die
// Wechselkurse, #/liquiditaet die Vorschau der Liquidität, #/liquiditaet/posten Einnahmen und Ausgaben, #/liquiditaet/staende die
// Stände, #/forderungen die eigenen Forderungen, #/forderungen/schuldner die Schuldner,
// #/forderungen/<id> eine Forderung (dahinter optional /rechenweg, /unterlagen, /schreiben),
// #/depot die eigenen Depots, #/depot/wertpapiere Wertpapiere und Kurse (mit /<id> dahinter springt
// die Seite zu einem davon), #/depot/kurse das
// Einlesen von Kursen, #/depot/kursabruf den Abruf bei einer Quelle, #/depot/<id> ein Depot
// (dahinter optional /vorgaenge, /ergebnis, /sparplaene, /einlesen),
// #/zugang Passwort und Wiederherstellungsschlüssel,
// #/haushalt Betriebsart, Personen und Einladungen, #/lizenzen die Lizenzen (auch vor der
// Einrichtung und ohne Anmeldung erreichbar), #/passwort-vergessen das Zurücksetzen mit dem
// Wiederherstellungsschlüssel und #/einladung die Annahme einer Einladung (beide ohne
// Anmeldung).
// Hier, nicht im Kern, setzt sich ein Importlauf (Kern) mit der Zuordnung des Moduls zusammen;
// der Kern kennt kein Modul.
// Vor allem anderen fragt die App den Stand der Sitzung ab: Einrichtung, Anmeldung oder die
// gewählte Seite. Lehnt der Server später eine Anfrage mit 401 ab (Sitzung abgelaufen),
// erscheint wieder die Anmeldung (Fachkonzept 11.1). Ist die Sicherung des
// Wiederherstellungsschlüssels nicht bestätigt, zeigt die App nur sie (E-42); den Schlüssel
// hält sie nur in diesem Zustand, nie im Speicher des Browsers. Nach einem neuen Passwort oder
// einem neuen, bestätigten Wiederherstellungsschlüssel verlangt sie eine neue Sicherung (E-44).
// Die erste Anmeldung nach dem Update auf M9a ersetzt den Wiederherstellungsschlüssel; die App
// sagt dazu, dass der bisherige nur noch ältere Sicherungen öffnet, und verlangt nach der
// Bestätigung eine neue Sicherung (E-56).
// Läuft ein Schlüsselwechsel (nach dem Entfernen einer Person oder offen seit einer früheren
// Anmeldung), treibt die App ihn über jeder Seite in Abschnitten an und zeigt danach den Hinweis
// zur neuen Sicherung (E-52).
// Angemeldet warnt sie über jeder Seite, wenn die Sicherung ausbleibt (Kap. 11.1).
// #/vorschlaege zeigt die offenen Vorschläge eines Sprachmodells; solange es welche gibt, weist
// ein Hinweis über jeder anderen Seite darauf hin (Kap. 11.1, M9c).
import { vergissAbsenderImBrowser } from "./kern/Anschrift";
import { useCallback, useEffect, useRef, useState } from "react";

import { api, beiAbgelaufenerSitzung, setzeCsrfToken, type Schemas } from "./kern/api/client";
import { Anmeldung } from "./kern/Anmeldung";
import { Dashboard } from "./kern/dashboard/Dashboard";
import { EinladungAnnehmen } from "./kern/EinladungAnnehmen";
import { Einrichtung } from "./kern/Einrichtung";
import { Haushalt } from "./kern/Haushalt";
import { Importe } from "./kern/import/Importe";
import { Lauf } from "./kern/import/Lauf";
import { Lizenzen } from "./kern/Lizenzen";
import { PasswortVergessen } from "./kern/PasswortVergessen";
import { Rahmen } from "./kern/Rahmen";
import { Schluesselwechsel } from "./kern/Schluesselwechsel";
import { SicherungFaellig } from "./kern/SicherungFaellig";
// Registriert außerdem das Widget „Sicherung“ des Kerns.
import { SicherungsWarnung } from "./kern/Sicherungsstand";
import "./kern/Vermoegen";
import { Wiederherstellung } from "./kern/Wiederherstellung";
import { Zugang } from "./kern/Zugang";
import { ZurueckgekehrtWarnung } from "./kern/Zurueckgekehrt";
import { Depot } from "./module/depot/Depot";
import { Depots } from "./module/depot/Depots";
import { istDepotreiter } from "./module/depot/Kopf";
import { Kursabruf } from "./module/depot/Kursabruf";
import { Kursdatei } from "./module/depot/Kursdatei";
import { Wertpapiere } from "./module/depot/Wertpapiere";
import { Forderung } from "./module/forderungen/Forderung";
import { Forderungen, Schuldnerliste } from "./module/forderungen/Forderungen";
import { istForderungsreiter } from "./module/forderungen/Kopf";
import { Kategorien } from "./module/konten/Kategorien";
import { Kontoauszug } from "./module/konten/Kontoauszug";
import { Konten } from "./module/konten/Konten";
import { Monat } from "./module/konten/Monat";
import { Umsaetze } from "./module/konten/Umsaetze";
import { Wechselkurse } from "./module/konten/Wechselkurse";
import { Zuordnungsvorschlaege } from "./module/konten/Zuordnungsvorschlaege";
import { Liquiditaet } from "./module/liquiditaet/Liquiditaet";
import { Postenliste } from "./module/liquiditaet/Postenliste";
import { Vorschau } from "./module/liquiditaet/Vorschau";
import { Akte } from "./module/verbindlichkeiten/Akte";
import { istReiter } from "./module/verbindlichkeiten/Aktenkopf";
import { Auslesen } from "./module/verbindlichkeiten/Auslesen";
import { Glaeubiger } from "./module/verbindlichkeiten/Glaeubiger";
import { AktenEntfernter } from "./module/verbindlichkeiten/AktenEntfernter";
import { Aktenliste } from "./module/verbindlichkeiten/Aktenliste";
import { Schreiben } from "./module/verbindlichkeiten/Schreiben";
import { Vertreter } from "./module/verbindlichkeiten/Vertreter";
import { Vorschlaege, VorschlaegeHinweis } from "./module/verbindlichkeiten/Vorschlaege";
import { Zuordnung } from "./module/verbindlichkeiten/Zuordnung";
// Registriert die Dashboard-Widgets des Moduls beim Kern.
import "./module/verbindlichkeiten/widgets";
// Registriert das Dashboard-Widget des Moduls Liquidität beim Kern.
import "./module/liquiditaet/widget";
import "./module/depot/widget";

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const neu = () => setHash(window.location.hash);
    window.addEventListener("hashchange", neu);
    return () => window.removeEventListener("hashchange", neu);
  }, []);
  return hash;
}

/** Alte Adresse: ersetzt sie durch die neue, sodass „Zurück“ im Browser nicht wieder hierher führt. */
function Weiterleitung({ ziel }: { ziel: string }) {
  useEffect(() => {
    window.location.replace(ziel);
  }, [ziel]);
  return null;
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
  // Die Anmeldung hat eben die Schlüssel aus der Zeit vor M9a umgestellt (E-56).
  const [umgestellt, setUmgestellt] = useState(false);
  // Ein Schlüsselwechsel ist offen; die App setzt ihn fort (E-52).
  const [wechsel, setWechsel] = useState(false);
  // Zählt, wie oft der Verwalter eine zurückgekehrte Person behalten hat; das Banner fragt dann
  // sofort neu, statt bis zur nächsten Minute zu warten (E-56).
  const [behalten, setBehalten] = useState(0);
  // Erst wenn feststeht, ob über der Seite die Warnung zur Sicherung steht, erscheint die
  // Übersicht; sonst rutschte sie beim Laden nach unten. Die Wartezeit ist begrenzt (Kap. 10).
  const [sicherungGeprueft, setSicherungGeprueft] = useState(false);
  const geprueft = useCallback(() => setSicherungGeprueft(true), []);

  const uebernimm = useCallback((neu: Schemas["SitzungAusgabe"]) => {
    setzeCsrfToken(neu.csrf_token ?? null);
    setSitzung(neu);
    setWechsel(Boolean(neu.angemeldet && neu.schluesselwechsel_laeuft));
  }, []);

  const wechselFertig = useCallback((auftrag: string | null) => {
    setWechsel(false);
    setSicherung({ auftrag });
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

  const anmeldungErfolgt = useCallback(
    (neu: Schemas["SitzungAusgabe"]) => {
      if (neu.schluessel_umgestellt) {
        schluesselErneuert.current = true;
        setUmgestellt(true);
      }
      uebernimm(neu);
    },
    [uebernimm],
  );

  const eingeladen = useCallback(
    (neu: Schemas["SitzungAusgabe"]) => {
      uebernimm(neu);
      window.location.hash = "#/";
    },
    [uebernimm],
  );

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
    setUmgestellt(false);
    setSitzung(
      (alt) =>
        alt && { ...alt, wiederherstellung_bestaetigt: true, wiederherstellungsschluessel: null },
    );
  }, []);

  const abmelden = useCallback(() => {
    void api.POST("/api/abmeldung").finally(() => {
      setSicherung(null);
      setUmgestellt(false);
      uebernimm({ eingerichtet: true, angemeldet: false });
      window.location.hash = "#/";
    });
  }, [uebernimm]);

  const akte = /^#\/akten\/([0-9a-f-]{36})(?:\/([a-z]+))?(?:\?ziel=([\w-]+))?$/.exec(hash);
  const reiter = akte ? (akte[2] ?? "ueberblick") : null;
  const schreiben = /^#\/akten\/([0-9a-f-]{36})\/schreiben$/.exec(hash);
  const auslesen = /^#\/akten\/([0-9a-f-]{36})\/auslesen\/([0-9a-f-]{36})$/.exec(hash);
  const chronik = /^#\/akten\/([0-9a-f-]{36})\/chronik$/.exec(hash);
  const lauf = /^#\/importe\/([0-9a-f-]{36})$/.exec(hash);
  const umsaetze = /^#\/konten\/umsaetze(?:\/([0-9a-f-]{36}))?$/.exec(hash);
  const auszug = /^#\/konten\/auszug(?:\/([0-9a-f-]{36}))?$/.exec(hash);
  const forderung = /^#\/forderungen\/([0-9a-f-]{36})(?:\/([a-z]+))?$/.exec(hash);
  const forderungsreiter = forderung?.[2] ?? "ueberblick";
  const depot = /^#\/depot\/([0-9a-f-]{36})(?:\/([a-z]+))?$/.exec(hash);
  const wertpapiere = /^#\/depot\/wertpapiere(?:\/([0-9a-f-]{36}))?$/.exec(hash);
  const depotreiter = depot?.[2] ?? "bestand";
  const glaeubiger = /^#\/glaeubiger\/([0-9a-f-]{36})$/.exec(hash);
  const vertreter = /^#\/vertreter\/([0-9a-f-]{36})$/.exec(hash);
  let seite = sicherungGeprueft ? <Dashboard /> : <p className="kern-body">Lädt …</p>;
  if (hash === "#/lizenzen") {
    seite = <Lizenzen />;
  } else if (fehler) {
    seite = <p className="kern-body">Der Server antwortet nicht. Bitte die Seite neu laden.</p>;
  } else if (sitzung === null) {
    seite = <p className="kern-body">Lädt …</p>;
  } else if (!sitzung.eingerichtet) {
    seite = <Einrichtung fertig={uebernimm} />;
  } else if (!sitzung.angemeldet) {
    if (hash === "#/passwort-vergessen") {
      seite = <PasswortVergessen angemeldet={zurueckgesetzt} />;
    } else if (hash === "#/einladung") {
      seite = <EinladungAnnehmen angemeldet={eingeladen} />;
    } else {
      seite = <Anmeldung angemeldet={anmeldungErfolgt} />;
    }
  } else if (sitzung.wiederherstellung_bestaetigt === false) {
    seite = (
      <Wiederherstellung
        schluessel={sitzung.wiederherstellungsschluessel ?? null}
        bestaetigt={bestaetigt}
        neu={neuerSchluessel}
        umgestellt={umgestellt}
      />
    );
  } else if (hash === "#/zugang") {
    seite = <Zugang geaendert={passwortGeaendert} neuerSchluessel={neuerSchluessel} />;
  } else if (hash === "#/haushalt") {
    seite = (
      <Haushalt
        entfernt={(stand) =>
          stand.laeuft ? setWechsel(true) : wechselFertig(stand.sicherungsauftrag ?? null)
        }
        behalten={() => setBehalten((n) => n + 1)}
        verwaltung={<AktenEntfernter />}
      />
    );
  } else if (hash === "#/akten") {
    seite = <Aktenliste />;
  } else if (akte?.[1] && (istReiter(reiter) || reiter === "chat")) {
    seite = (
      <Akte
        id={akte[1]}
        reiter={reiter === "chat" ? "ueberblick" : reiter}
        chat={reiter === "chat"}
        ziel={akte[3]}
      />
    );
  } else if (schreiben?.[1]) {
    seite = <Schreiben akteId={schreiben[1]} />;
  } else if (auslesen?.[1] && auslesen[2]) {
    seite = <Auslesen key={auslesen[2]} akteId={auslesen[1]} dokumentId={auslesen[2]} />;
  } else if (chronik?.[1]) {
    seite = <Weiterleitung ziel={`#/akten/${chronik[1]}/verlauf`} />;
  } else if (glaeubiger?.[1]) {
    seite = <Glaeubiger id={glaeubiger[1]} />;
  } else if (vertreter?.[1]) {
    seite = <Vertreter id={vertreter[1]} />;
  } else if (hash === "#/vorschlaege") {
    seite = <Vorschlaege />;
  } else if (hash === "#/konten") {
    seite = <Konten />;
  } else if (hash === "#/konten/zuordnen") {
    seite = <Zuordnungsvorschlaege />;
  } else if (hash === "#/konten/monat") {
    seite = <Monat />;
  } else if (hash === "#/konten/kategorien") {
    seite = <Kategorien />;
  } else if (hash === "#/konten/wechselkurse") {
    seite = <Wechselkurse />;
  } else if (umsaetze) {
    seite = <Umsaetze key={umsaetze[1] ?? "alle"} kontoId={umsaetze[1]} />;
  } else if (auszug) {
    seite = <Kontoauszug key={auszug[1] ?? "alle"} kontoId={auszug[1] ?? null} />;
  } else if (hash === "#/forderungen") {
    seite = <Forderungen />;
  } else if (hash === "#/forderungen/schuldner") {
    seite = <Schuldnerliste />;
  } else if (forderung?.[1] && istForderungsreiter(forderungsreiter)) {
    seite = <Forderung key={forderung[1]} id={forderung[1]} reiter={forderungsreiter} />;
  } else if (hash === "#/depot") {
    seite = <Depots />;
  } else if (wertpapiere) {
    seite = <Wertpapiere ziel={wertpapiere[1]} />;
  } else if (hash === "#/depot/kursabruf") {
    seite = <Kursabruf />;
  } else if (hash === "#/depot/kurse") {
    seite = <Kursdatei />;
  } else if (depot?.[1] && istDepotreiter(depotreiter)) {
    seite = <Depot key={depot[1]} id={depot[1]} reiter={depotreiter} />;
  } else if (hash === "#/liquiditaet") {
    seite = <Vorschau />;
  } else if (hash === "#/liquiditaet/posten") {
    seite = <Postenliste />;
  } else if (hash === "#/liquiditaet/staende") {
    seite = <Liquiditaet />;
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
      ? {
          anmeldename: sitzung.anmeldename,
          abmelden,
          eingeschraenkt: sitzung.wiederherstellung_bestaetigt === false,
        }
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
    angemeldet && sitzung?.wiederherstellung_bestaetigt !== false ? (
      <SicherungsWarnung geprueft={geprueft} />
    ) : null;
  const zurueckgekehrt =
    angemeldet && sitzung?.wiederherstellung_bestaetigt !== false ? (
      <ZurueckgekehrtWarnung key={behalten} />
    ) : null;
  const vorschlaege =
    angemeldet && sitzung?.wiederherstellung_bestaetigt !== false ? <VorschlaegeHinweis /> : null;
  const schluesselwechsel =
    wechsel && angemeldet && sitzung?.wiederherstellung_bestaetigt !== false ? (
      <Schluesselwechsel fertig={wechselFertig} />
    ) : null;
  return (
    <Rahmen angemeldet={angemeldet}>
      {warnung}
      {zurueckgekehrt}
      {vorschlaege}
      {schluesselwechsel}
      {hinweis}
      {seite}
    </Rahmen>
  );
}
