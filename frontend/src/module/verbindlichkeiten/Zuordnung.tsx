// SPDX-License-Identifier: AGPL-3.0-or-later
// Zuordnung importierter Zahlungen zu Akten (Fachkonzept Kap. 8, Schritte 4 bis 6): Vorschlag
// anzeigen, auf eine oder mehrere Akten aufteilen, bestätigen. Erst die Bestätigung bucht.
import { useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { betragAusEingabe, formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";

type Zeile = Schemas["ZeileAusgabe"];
type Akte = Schemas["AktenZeile"];
type Vorschlag = Schemas["VorschlagAusgabe"];

const GRUND: Record<Schemas["Grund"], string> = {
  gegen_iban: "IBAN des Gläubigers",
  aktenzeichen: "Aktenzeichen im Verwendungszweck",
  rate: "Betrag der vereinbarten Rate",
};

function aktenname(akte: Akte | undefined): string {
  if (!akte) {
    return "unbekannte Akte";
  }
  return akte.aktenzeichen_glaeubiger
    ? `${akte.glaeubiger_name} (${akte.aktenzeichen_glaeubiger})`
    : akte.glaeubiger_name;
}

export function Zuordnung({
  laufId,
  zeilen,
  gebucht,
}: {
  laufId: string;
  zeilen: Zeile[];
  gebucht: () => void;
}) {
  const [vorschlaege, setVorschlaege] = useState<Vorschlag[] | null>(null);
  const [akten, setAkten] = useState<Akte[]>([]);
  const [fehler, setFehler] = useState<string | null>(null);

  useEffect(() => {
    void api
      .GET("/api/verbindlichkeiten/import/laeufe/{lauf_id}/vorschlaege", {
        params: { path: { lauf_id: laufId } },
      })
      .then(({ data, error }) => {
        if (error) {
          setFehler(fehlertext(error));
        } else {
          setVorschlaege(data);
        }
      });
    void api.GET("/api/verbindlichkeiten/akten").then(({ data }) => {
      if (data) {
        setAkten(data);
      }
    });
  }, [laufId, zeilen]);

  return (
    <section className="kern-stack" aria-labelledby="zuordnung">
      <h2 className="kern-heading-medium" id="zuordnung">
        Zahlungen zuordnen
      </h2>
      <p className="kern-body">
        Gebucht wird erst, wenn du eine Zeile bestätigst. Je Akte entsteht eine Zahlung mit der
        Wertstellung der Zeile.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {vorschlaege === null && !fehler && <p className="kern-body">Lädt …</p>}
      {vorschlaege !== null &&
        zeilen.map((zeile) => (
          <ZeilenFormular
            key={zeile.id}
            zeile={zeile}
            vorschlag={vorschlaege.find((v) => v.zeile_id === zeile.id)}
            akten={akten}
            gebucht={gebucht}
          />
        ))}
    </section>
  );
}

type Teil = { akteId: string; betrag: string };

function ZeilenFormular({
  zeile,
  vorschlag,
  akten,
  gebucht,
}: {
  zeile: Zeile;
  vorschlag: Vorschlag | undefined;
  akten: Akte[];
  gebucht: () => void;
}) {
  const [teile, setTeile] = useState<Teil[]>([
    { akteId: vorschlag?.vorgeschlagene_akte_id ?? "", betrag: zeile.betrag.replace(".", ",") },
  ]);
  const [duplikatBestaetigt, setDuplikatBestaetigt] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const titel = `Nr. ${zeile.position}: ${formatiereBetrag(zeile.betrag)} am ${formatiereDatum(zeile.datum)}`;
  const vorgeschlagen = akten.find((a) => a.id === vorschlag?.vorgeschlagene_akte_id);

  function aendere(index: number, teil: Partial<Teil>) {
    setTeile(teile.map((alt, i) => (i === index ? { ...alt, ...teil } : alt)));
  }

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const zuordnungen: Schemas["ZuordnungEingabe"][] = [];
    for (const teil of teile) {
      const betrag = betragAusEingabe(teil.betrag);
      if (!teil.akteId || betrag === null) {
        setFehler("Bitte für jeden Teil eine Akte und einen Betrag wie 150,00 angeben.");
        return;
      }
      zuordnungen.push({ akte_id: teil.akteId, betrag });
    }
    const { error } = await api.POST(
      "/api/verbindlichkeiten/import/zeilen/{zeile_id}/bestaetigung",
      {
        params: { path: { zeile_id: zeile.id } },
        body: { zuordnungen, duplikat_bestaetigt: duplikatBestaetigt },
      },
    );
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    gebucht();
  }

  return (
    <form
      onSubmit={(e) => void absenden(e)}
      className="kern-stack"
      aria-label={`Zuordnung ${titel}`}
    >
      <h3 className="kern-heading-small">{titel}</h3>
      <p className="kern-body">
        {zeile.gegen_name ?? zeile.gegen_iban ?? "Ohne Empfänger"} · {zeile.verwendungszweck}
      </p>
      {vorgeschlagen ? (
        <p className="kern-body">
          Vorschlag: {aktenname(vorgeschlagen)}, erkannt an{" "}
          {vorschlag?.treffer
            .find((t) => t.akte_id === vorgeschlagen.id)
            ?.gruende.map((g) => GRUND[g])
            .join(" und ")}
          .
        </p>
      ) : (
        <p className="kern-body">
          Kein eindeutiger Vorschlag
          {vorschlag && vorschlag.treffer.length > 0
            ? `; in Frage kommen ${vorschlag.treffer
                .map((t) => aktenname(akten.find((a) => a.id === t.akte_id)))
                .join(", ")}`
            : ""}
          . Bitte wähle die Akte.
        </p>
      )}
      {zeile.duplikat && (
        <Meldung art="warning">
          Mögliches Duplikat: Eine gleiche Zahlung ist schon gebucht oder steht weiter oben in der
          Datei. Buche sie nur, wenn sie wirklich zweimal geleistet wurde.
        </Meldung>
      )}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {teile.map((teil, index) => (
        <div className="fm-formular" key={index}>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor={`z-${zeile.id}-akte-${index}`}>
              Akte
            </label>
            <div className="kern-form-input__select-wrapper">
              <select
                id={`z-${zeile.id}-akte-${index}`}
                className="kern-form-input__select"
                required
                value={teil.akteId}
                onChange={(e) => aendere(index, { akteId: e.target.value })}
              >
                <option value="">Bitte wählen</option>
                {akten.map((akte) => (
                  <option key={akte.id} value={akte.id}>
                    {aktenname(akte)}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="kern-form-input">
            <label className="kern-label" htmlFor={`z-${zeile.id}-betrag-${index}`}>
              Betrag in Euro
            </label>
            <input
              id={`z-${zeile.id}-betrag-${index}`}
              className="kern-form-input__input"
              inputMode="decimal"
              required
              value={teil.betrag}
              onChange={(e) => aendere(index, { betrag: e.target.value })}
            />
          </div>
        </div>
      ))}
      <div>
        <button
          type="button"
          className="kern-btn kern-btn--tertiary"
          onClick={() => setTeile([...teile, { akteId: "", betrag: "" }])}
        >
          <span className="kern-label">Auf weitere Akte aufteilen</span>
        </button>
      </div>
      {zeile.duplikat && (
        <div className="kern-form-check">
          <input
            id={`z-${zeile.id}-duplikat`}
            type="checkbox"
            className="kern-form-check__checkbox"
            checked={duplikatBestaetigt}
            onChange={(e) => setDuplikatBestaetigt(e.target.checked)}
          />
          <label className="kern-label" htmlFor={`z-${zeile.id}-duplikat`}>
            Ja, die Zahlung wurde zweimal geleistet
          </label>
        </div>
      )}
      <div>
        <button
          type="submit"
          className="kern-btn kern-btn--primary"
          disabled={zeile.duplikat && !duplikatBestaetigt}
        >
          <span className="kern-label">Zahlung buchen</span>
        </button>
      </div>
    </form>
  );
}
