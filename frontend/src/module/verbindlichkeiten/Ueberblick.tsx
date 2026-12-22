// SPDX-License-Identifier: AGPL-3.0-or-later
// Überblick einer Akte (Entwurf der Aktenseite vom 21.12.2026): was ansteht, woraus die
// Restschuld besteht, was einer mit Stand übernommenen Akte fehlt (E-65) und was zuletzt
// passiert ist. Alle Beträge, Stände und Fristen kommen fertig vom Server; die Seite rechnet
// nichts. Der Balken zeigt die Teile der Restschuld im Verhältnis ihrer Beträge, die Tabelle
// darunter dieselben Werte als Text (Kap. 10: jedes Diagramm hat eine Tabellenansicht).
// Wiedervorlagen sind Termine, die man sich selbst setzt; sie sind getrennt von den berechneten
// Fristen (E-57).
import { useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, heute } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { ErlassVorschlag } from "./Erlass";
import { istNull, merkmaleText } from "./ereignistexte";
import { FehlendeAngaben } from "./StandUebernommen";
import { AUFGABE, FRISTART } from "./texte";
import { OHNE_FILTER } from "./Schriftverkehr";
import { useVerlauf, Verlaufspunkt } from "./Verlauf";
import { erledigtEingabe, StandEtikett } from "./Wiedervorlagen";

type Frist = Schemas["FristAusgabe"];

/**
 * Auswahl für „Was steht an?“ nach der Regel des Widgets „Fristen“ (Fachkonzept Kap. 10):
 * Fristen, die heute oder später enden; Notfristen oben, sonst nach Fristende. Abgelaufene
 * Fristen stehen in der vollständigen Liste im Reiter Forderung. Berechnet wird nichts, die
 * Fristen und ihr Ende kommen aus der API; `heute` ist das Datum des Browsers wie bei
 * „Erledigt“.
 */
export function anstehendeFristen(fristen: readonly Frist[], stichtag: string): Frist[] {
  return fristen
    .filter((f) => f.ende >= stichtag)
    .sort(
      (a, b) =>
        Number(a.art !== "notfrist") - Number(b.art !== "notfrist") ||
        a.ende.localeCompare(b.ende) ||
        a.name.localeCompare(b.name),
    );
}

type Detail = Schemas["AkteSeite"];
type Wiedervorlage = Schemas["WiedervorlageAusgabe"];

/** Wie viele offene Wiedervorlagen und Einträge des Verlaufs der Überblick zeigt. */
const WIEDERVORLAGEN_IM_UEBERBLICK = 3;
const ZULETZT = 3;

function WasStehtAn({
  akte,
  bearbeitbar,
  geaendert,
}: {
  akte: Detail;
  bearbeitbar: boolean;
  geaendert: () => void;
}) {
  const [wiedervorlagen, setWiedervorlagen] = useState<Wiedervorlage[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const s = akte.status;

  useEffect(() => {
    void api
      .GET("/api/verbindlichkeiten/akten/{akte_id}/wiedervorlagen", {
        params: { path: { akte_id: akte.id } },
      })
      .then(({ data, error }) => {
        if (error || !data) {
          setFehler(fehlertext(error));
          return;
        }
        setWiedervorlagen(data);
      });
  }, [akte]);

  async function erledige(w: Wiedervorlage) {
    const { error } = await api.PUT(
      "/api/verbindlichkeiten/akten/{akte_id}/wiedervorlagen/{wiedervorlage_id}",
      {
        params: { path: { akte_id: akte.id, wiedervorlage_id: w.id } },
        body: erledigtEingabe(w),
      },
    );
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    geaendert();
  }

  // Der Server liefert die offenen zuerst, nach fällig am.
  const offen = (wiedervorlagen ?? []).filter((w) => w.stand !== "erledigt");
  const alleFristen = akte.fristen ?? [];
  const fristen = anstehendeFristen(alleFristen, heute());
  const aufgaben = s?.aufgaben ?? [];

  return (
    <section aria-labelledby="was-steht-an" className="kern-stack fm-f-an">
      <h2 className="kern-heading-medium" id="was-steht-an">
        Was steht an?
      </h2>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {wiedervorlagen === null && !fehler && <p className="kern-body">Lädt …</p>}
      {wiedervorlagen !== null && offen.length === 0 && (
        <p className="fm-klein fm-leise">Keine offenen Wiedervorlagen.</p>
      )}
      {offen.length > 0 && (
        <ul className="fm-standliste">
          {offen.slice(0, WIEDERVORLAGEN_IM_UEBERBLICK).map((w) => (
            <li key={w.id} className="fm-stapel-eng">
              <span className="fm-neben fm-neben--eng">
                <StandEtikett stand={w.stand} />
                <span className="fm-klein fm-leise">fällig am {formatiereDatum(w.faellig_am)}</span>
              </span>
              <span className="fm-kurz-2" title={w.betreff}>
                {w.betreff}
              </span>
              <span className="fm-neben fm-neben--eng">
                {/* Eine Notiz, die sich nicht öffnen lässt, ginge beim Erledigen verloren. */}
                {bearbeitbar && !w.notiz_nicht_lesbar && (
                  <button
                    type="button"
                    className="kern-btn kern-btn--secondary kern-btn--small"
                    onClick={() => void erledige(w)}
                  >
                    <span className="kern-label">Erledigt</span>
                  </button>
                )}
                <a
                  className="kern-link fm-klein fm-linkziel"
                  href={`#/akten/${akte.id}/wiedervorlagen?ziel=wv-${w.id}`}
                >
                  Ansehen<span className="kern-sr-only">: {w.betreff}</span>
                </a>
              </span>
            </li>
          ))}
        </ul>
      )}

      {akte.hinweis_oeffentlich_rechtlich ? (
        <Meldung art="info">{akte.hinweis_oeffentlich_rechtlich}</Meldung>
      ) : fristen.length > 0 ? (
        <div className="kern-stack">
          <h3 className="fm-titel-klein">Fristen</h3>
          <ul className="fm-standliste">
            {fristen.map((f) => (
              <li key={`${f.name}-${f.ende}`} className="fm-stapel-eng">
                <span className="fm-neben fm-neben--eng">
                  <span className="fm-etikett">Ende {formatiereDatum(f.ende)}</span>
                  <span className="fm-klein fm-leise">{FRISTART[f.art]}</span>
                </span>
                <span>{f.name}</span>
                <span className="fm-klein fm-leise">
                  {f.norm}
                  {f.hinweis ? ` · ${f.hinweis}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="fm-klein fm-leise">
          {alleFristen.length > 0 ? "Keine anstehenden Fristen." : "Keine Fristen."}
        </p>
      )}
      {!akte.hinweis_oeffentlich_rechtlich && alleFristen.length > fristen.length && (
        <a
          className="kern-link fm-klein fm-linkziel"
          href={`#/akten/${akte.id}/forderung?ziel=fristen`}
        >
          Alle Fristen, auch abgelaufene
        </a>
      )}

      {aufgaben.length > 0 && (
        <div className="kern-stack">
          <h3 className="fm-titel-klein">Nachwirkungs-Aufgaben</h3>
          <ul className="fm-standliste">
            {aufgaben.map((a) => (
              <li key={a.typ}>
                {AUFGABE[a.typ]} ({a.norm}):{" "}
                {a.information
                  ? "Information"
                  : a.erledigt_am
                    ? `erledigt am ${formatiereDatum(a.erledigt_am)}`
                    : `offen, fällig ab ${formatiereDatum(a.faellig_ab)}`}
              </li>
            ))}
          </ul>
        </div>
      )}

      {offen.length > 0 && (
        <a className="kern-link fm-klein fm-linkziel" href={`#/akten/${akte.id}/wiedervorlagen`}>
          {offen.length > WIEDERVORLAGEN_IM_UEBERBLICK
            ? `Alle ${offen.length} Wiedervorlagen`
            : "Zu den Wiedervorlagen"}
        </a>
      )}
    </section>
  );
}

/** Ein Teil der Restschuld mit seiner Farbe im Balken und in der Legende. */
type Teil = { name: string; betrag: string; farbe: string };

function Zusammensetzung({
  akte,
  bearbeitbar,
  geaendert,
}: {
  akte: Detail;
  bearbeitbar: boolean;
  geaendert: () => void;
}) {
  const b = akte.berechnung;
  const s = akte.status;
  const teile: Teil[] = b
    ? [
        { name: "Hauptforderung", betrag: b.hauptforderung, farbe: "fm-farbe-1" },
        { name: "Zinsen", betrag: b.zinsen, farbe: "fm-farbe-2" },
        { name: "Kosten", betrag: b.kosten, farbe: "fm-farbe-3" },
        ...(b.nebenforderung && !istNull(b.nebenforderung)
          ? [
              {
                name: "Nebenforderung, noch nicht aufgeteilt",
                betrag: b.nebenforderung,
                farbe: "fm-farbe-offen",
              },
            ]
          : []),
      ]
    : [];
  // Im Balken nur Teile über null; ohne solche Teile kein Balken.
  const imBalken = teile.filter((t) => !istNull(t.betrag) && !t.betrag.startsWith("-"));
  const offen = b?.nebenforderung && !istNull(b.nebenforderung);

  return (
    <section aria-labelledby="zusammensetzung" className="kern-stack fm-f-zus">
      <h2 className="kern-heading-medium" id="zusammensetzung">
        Woraus besteht die Restschuld?
      </h2>
      {b ? (
        <>
          {imBalken.length > 0 && (
            <div
              className="fm-anteile"
              role="img"
              aria-label={`Zusammensetzung der Restschuld: ${imBalken
                .map((t) => `${t.name} ${formatiereBetrag(t.betrag)}`)
                .join(", ")}`}
            >
              {imBalken.map((t) => (
                // flex-grow nimmt den Betrag als Text, so wie ihn der Server liefert.
                <span
                  key={t.name}
                  className={`fm-anteile__teil ${t.farbe}`}
                  style={{ flexGrow: t.betrag }}
                />
              ))}
            </div>
          )}
          <dl className="fm-legende">
            {teile.map((t) => (
              <div key={t.name} className="fm-legende__zeile">
                <dt>
                  <span className={`fm-legende__farbe ${t.farbe}`} aria-hidden="true" />
                  {t.name}
                </dt>
                <dd>{formatiereBetrag(t.betrag)}</dd>
              </div>
            ))}
            {!istNull(b.ueberzahlung) && (
              <div className="fm-legende__zeile">
                <dt>
                  <span className="fm-legende__farbe" aria-hidden="true" />
                  Überzahlung
                </dt>
                <dd>{formatiereBetrag(b.ueberzahlung)}</dd>
              </div>
            )}
          </dl>
          {offen && (
            <p className="fm-klein fm-leise">
              Die Nebenforderung ist noch nicht in Zinsen und Kosten aufgeteilt. Bis dahin werden
              Zahlungen zuerst auf sie angerechnet.{" "}
              {bearbeitbar && (
                <a className="kern-link" href={`#/akten/${akte.id}/forderung?ziel=bestandteile`}>
                  Nebenforderung aufteilen
                </a>
              )}
            </p>
          )}
          <details className="fm-als-tabelle">
            <summary>Als Tabelle</summary>
            <div className="kern-table-responsive">
              <table className="kern-table">
                <thead className="kern-table__header">
                  <tr>
                    <th scope="col">Teil</th>
                    <th scope="col" className="kern-table__header--numeric">
                      Betrag
                    </th>
                  </tr>
                </thead>
                <tbody className="kern-table__body">
                  {[
                    ...teile,
                    { name: "Überzahlung", betrag: b.ueberzahlung },
                    { name: "Restschuld", betrag: b.restschuld },
                  ].map((t) => (
                    <tr key={t.name}>
                      <th scope="row" className="kern-table__cell">
                        {t.name}
                      </th>
                      <td className="kern-table__cell kern-table__cell--numeric">
                        {formatiereBetrag(t.betrag)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      ) : (
        <p className="kern-body">Die Restschuld ist zu diesem Stichtag nicht berechenbar.</p>
      )}
      {s && s.merkmale.length > 0 && (
        <p className="fm-klein">
          <span className="fm-leise">Merkmale: </span>
          {merkmaleText(s)}
        </p>
      )}
      {s?.vergleich?.rest_erlassen && (
        <ErlassVorschlag
          akteId={akte.id}
          stichtag={akte.stichtag}
          bearbeiten={bearbeitbar}
          fertig={geaendert}
        />
      )}
      {s?.merkmale.includes("ruhend") && (
        <Meldung art="info">
          Die Akte ruht. Fristen und Verjährung laufen weiter, Warnungen bleiben; in Listen steht
          sie am Ende.
        </Meldung>
      )}
    </section>
  );
}

function ZuletztPassiert({ akte }: { akte: Detail }) {
  const { eintraege, fehler } = useVerlauf(akte.id, OHNE_FILTER, akte);
  return (
    <section aria-labelledby="zuletzt" className="kern-stack fm-f-zul">
      <div className="fm-neben fm-zwischen">
        <h2 className="kern-heading-medium" id="zuletzt">
          Zuletzt passiert
        </h2>
        <a className="kern-link fm-klein fm-linkziel" href={`#/akten/${akte.id}/verlauf`}>
          Ganzen Verlauf ansehen
        </a>
      </div>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {eintraege === null && !fehler && <p className="kern-body">Lädt …</p>}
      {eintraege !== null &&
        (eintraege.length === 0 ? (
          <p className="kern-body">Noch keine Einträge.</p>
        ) : (
          <ol className="fm-zeitstrahl">
            {eintraege.slice(0, ZULETZT).map((e) => (
              <Verlaufspunkt key={e.id} eintrag={e} akte={akte} />
            ))}
          </ol>
        ))}
    </section>
  );
}

export function Ueberblick({
  akte,
  bearbeitbar,
  geaendert,
}: {
  akte: Detail;
  bearbeitbar: boolean;
  geaendert: () => void;
}) {
  return (
    <div className="fm-ueberblick">
      <WasStehtAn akte={akte} bearbeitbar={bearbeitbar} geaendert={geaendert} />
      <Zusammensetzung akte={akte} bearbeitbar={bearbeitbar} geaendert={geaendert} />
      {akte.fehlende_angaben && (
        <FehlendeAngaben akte={akte} bearbeiten={bearbeitbar} fertig={geaendert} />
      )}
      <ZuletztPassiert akte={akte} />
    </div>
  );
}
