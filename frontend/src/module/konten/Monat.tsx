// SPDX-License-Identifier: AGPL-3.0-or-later
// Einnahmen und Ausgaben eines Monats je Kategorie, mit Vormonat und Budget (Fachkonzept E-68).
// Was zu einem anderen Modul gehört, steht je Herkunft für sich und zählt nirgends doppelt. Alles
// steht in Euro, fremde Währungen umgerechnet zum Kurs des Buchungstags (Kap. 5.9, E-77).
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { heute } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Knopf, Textfeld } from "../../kern/formular";
import { betragAusEingabe, betragZurEingabe, formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Kontenkopf } from "./Kontenkopf";
import { monatsname, NICHT_LESBAR, RICHTUNG, ZU_WECHSELKURSEN, type Richtung } from "./texte";

type Uebersicht = Schemas["MonatsuebersichtAusgabe"];
type Zeile = Schemas["MonatszeileAusgabe"];

/** Erster Tag des Monats, der um `monate` neben dem Monat von `tag` liegt. */
export function verschoben(tag: string, monate: number): string {
  const anfang = new Date(`${tag.slice(0, 7)}-01T00:00:00Z`);
  anfang.setUTCMonth(anfang.getUTCMonth() + monate);
  return anfang.toISOString().slice(0, 10);
}

const zeilenname = (z: Zeile) =>
  z.kategorie_id === null ? "Ohne Kategorie" : (z.name ?? NICHT_LESBAR);

/** Was an den Beträgen einer Zeile besonders ist; `null`, wenn alles in Euro kam. */
function waehrungshinweis(z: Zeile): string | null {
  const fehlt = z.ohne_kurs.map((o) => formatiereBetrag(o.betrag, o.waehrung)).join(" und ");
  const teile = [
    z.umgerechnet && "teils umgerechnet",
    fehlt && `ohne Wechselkurs fehlen ${fehlt}`,
    z.vormonat_unvollstaendig && "im Vormonat fehlt ein Betrag ohne Wechselkurs",
  ].filter(Boolean);
  if (teile.length === 0) return null;
  const text = teile.join("; ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function Budget({ zeile, monat, fertig }: { zeile: Zeile; monat: string; fertig: () => void }) {
  const [betrag, setBetrag] = useState(zeile.budget ? betragZurEingabe(zeile.budget.betrag) : "");
  const [fehler, setFehler] = useState<string | null>(null);
  async function setze(monatsbetrag: string | null) {
    const { error } = await api.PUT("/api/konten/kategorien/{kategorie_id}/budget", {
      params: { path: { kategorie_id: zeile.kategorie_id ?? "" } },
      body: { ab_monat: monat, monatsbetrag },
    });
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const text = betragAusEingabe(betrag);
    if (text === null) setFehler("Der Betrag ist ungültig, etwa 250,00.");
    else void setze(text);
  }
  return (
    <form className="kern-stack" onSubmit={absenden} aria-label="Budget">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <p className="kern-body">
        Gilt ab {monatsname(monat)} für jeden Monat, bis du es änderst. Frühere Monate bleiben, wie
        sie sind.
      </p>
      <Textfeld
        id="b-betrag"
        label="Budget je Monat in Euro"
        betrag
        wert={betrag}
        setWert={setBetrag}
      />
      <Absenden>Speichern</Absenden>
      {zeile.budget && (
        <div>
          <Knopf onClick={() => void setze(null)}>Ab diesem Monat kein Budget</Knopf>
        </div>
      )}
    </form>
  );
}

function Tabelle({
  richtung,
  u,
  geaendert,
}: {
  richtung: Richtung;
  u: Uebersicht;
  geaendert: () => void;
}) {
  const zeilen = u.zeilen.filter((z) => z.richtung === richtung);
  const ausgaben = richtung === "ausgabe";
  const zahl = "kern-table__cell kern-table__cell--numeric fm-betrag";
  return (
    <section aria-labelledby={`monat-${richtung}`}>
      <h2 className="kern-heading-medium" id={`monat-${richtung}`}>
        {RICHTUNG[richtung]}
      </h2>
      {zeilen.length === 0 ? (
        <p className="kern-body">
          {ausgaben ? "Keine Ausgaben" : "Keine Einnahmen"} in diesem Monat und im Vormonat.
        </p>
      ) : (
        <div className="kern-table-responsive">
          <table className="kern-table kern-table--small fm-tabelle-mit-knopf">
            <caption className="kern-sr-only">
              {RICHTUNG[richtung]} je Kategorie, {monatsname(u.monat)}
            </caption>
            <thead className="kern-table__header">
              <tr>
                <th scope="col">Kategorie</th>
                <th scope="col" className="kern-table__header--numeric">
                  Monat
                </th>
                <th scope="col" className="kern-table__header--numeric">
                  Vormonat
                </th>
                {ausgaben && (
                  <>
                    <th scope="col" className="kern-table__header--numeric">
                      Budget
                    </th>
                    <th scope="col" className="kern-table__header--numeric">
                      Rest
                    </th>
                    <th scope="col">
                      <span className="kern-sr-only">Budget ändern</span>
                    </th>
                  </>
                )}
              </tr>
            </thead>
            <tbody className="kern-table__body">
              {zeilen.map((z) => (
                <tr key={z.kategorie_id ?? "ohne"}>
                  <th scope="row" className="kern-table__cell">
                    {zeilenname(z)}
                    {waehrungshinweis(z) && (
                      <div className="fm-nebenangabe">{waehrungshinweis(z)}</div>
                    )}
                  </th>
                  <td className={zahl}>{formatiereBetrag(z.betrag)}</td>
                  <td className={zahl}>{formatiereBetrag(z.vormonat)}</td>
                  {ausgaben && (
                    <>
                      <td className={zahl}>{z.budget ? formatiereBetrag(z.budget.betrag) : "–"}</td>
                      <td className={zahl}>{z.budget ? formatiereBetrag(z.budget.rest) : "–"}</td>
                      <td className="kern-table__cell">
                        {z.kategorie_id !== null && (
                          <Dialogknopf
                            text={z.budget ? "Ändern" : "Budget festlegen"}
                            titel={`Budget: ${zeilenname(z)}`}
                            klein
                          >
                            {(schliessen) => (
                              <Budget
                                zeile={z}
                                monat={u.monat}
                                fertig={() => {
                                  schliessen();
                                  geaendert();
                                }}
                              />
                            )}
                          </Dialogknopf>
                        )}
                      </td>
                    </>
                  )}
                </tr>
              ))}
              <tr>
                <th scope="row" className="kern-table__cell fm-fett">
                  Zusammen
                </th>
                <td className={`${zahl} fm-fett`}>
                  {formatiereBetrag(ausgaben ? u.ausgaben : u.einnahmen)}
                </td>
                <td className={`${zahl} fm-fett`}>
                  {formatiereBetrag(ausgaben ? u.ausgaben_vormonat : u.einnahmen_vormonat)}
                </td>
                {ausgaben && <td className="kern-table__cell" colSpan={3} />}
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Verknuepft({ u }: { u: Uebersicht }) {
  if (u.verknuepft.length === 0) return null;
  const zahl = "kern-table__cell kern-table__cell--numeric fm-betrag";
  return (
    <section aria-labelledby="monat-verknuepft">
      <h2 className="kern-heading-medium" id="monat-verknuepft">
        Aus anderen Bereichen
      </h2>
      <p className="kern-body">
        Diese Umsätze zählen weder als Einnahme noch als Ausgabe. Sie stehen dort, wohin sie
        gehören.
      </p>
      <div className="kern-table-responsive">
        <table className="kern-table kern-table--small">
          <caption className="kern-sr-only">Umsätze aus anderen Bereichen</caption>
          <thead className="kern-table__header">
            <tr>
              <th scope="col">Herkunft</th>
              <th scope="col" className="kern-table__header--numeric">
                Monat
              </th>
              <th scope="col" className="kern-table__header--numeric">
                Vormonat
              </th>
            </tr>
          </thead>
          <tbody className="kern-table__body">
            {u.verknuepft.map((z) => (
              <tr key={`${z.quelle} ${z.richtung}`}>
                <th scope="row" className="kern-table__cell">
                  {z.name}, {z.richtung === "ausgabe" ? "Ausgang" : "Eingang"}
                </th>
                <td className={zahl}>{formatiereBetrag(z.betrag)}</td>
                <td className={zahl}>{formatiereBetrag(z.vormonat)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function Monat() {
  const [monat, setMonat] = useState(() => verschoben(heute(), 0));
  const [u, setU] = useState<Uebersicht | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [stand, setStand] = useState(0);
  useEffect(() => {
    let aktiv = true;
    void api
      .GET("/api/konten/monat", { params: { query: { stichtag: monat } } })
      .then(({ data, error }) => {
        if (!aktiv) return;
        setFehler(data ? null : fehlertext(error));
        if (data) setU(data);
      });
    return () => {
      aktiv = false;
    };
  }, [monat, stand]);
  const geaendert = useCallback(() => setStand((n) => n + 1), []);
  const leer = u !== null && u.zeilen.length === 0 && u.verknuepft.length === 0;
  return (
    <article className="kern-stack fm-reiterinhalt">
      <Kontenkopf aktiv="#/konten/monat" />
      <nav className="fm-neben" aria-label="Monat wählen">
        <Knopf art="secondary" onClick={() => setMonat((m) => verschoben(m, -1))}>
          Früher
        </Knopf>
        <span className="fm-fett" role="status">
          {monatsname(monat)}
        </span>
        <Knopf
          art="secondary"
          gesperrt={monat >= verschoben(heute(), 0)}
          onClick={() => setMonat((m) => verschoben(m, 1))}
        >
          Später
        </Knopf>
      </nav>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {u === null ? (
        !fehler && <p className="kern-body">Lädt …</p>
      ) : leer ? (
        <p className="kern-body">
          Keine Umsätze in diesem Monat und im Vormonat. Erfasse oder importiere zuerst Umsätze auf
          einem eigenen Konto.
        </p>
      ) : (
        <>
          {(u.unvollstaendig || u.vormonat_unvollstaendig) && (
            <Meldung art="warning">
              Für einige Beträge in fremder Währung gibt es keinen Wechselkurs. Sie fehlen in den
              Summen.{" "}
              <a className="kern-link" href={ZU_WECHSELKURSEN}>
                Kurs eintragen
              </a>
            </Meldung>
          )}
          <Tabelle richtung="ausgabe" u={u} geaendert={geaendert} />
          <Tabelle richtung="einnahme" u={u} geaendert={geaendert} />
          <Verknuepft u={u} />
        </>
      )}
    </article>
  );
}
