// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Umsatz in der Liste (Fachkonzept Kap. 4.3, 4.5, E-68). Gebuchte Umsätze werden nie geändert:
// Korrigieren und Stornieren lassen den alten Eintrag stehen. Frei änderbar ist nur die Notiz.
import { useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Knopf, Mehrzeilig } from "../../kern/formular";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import {
  formatiereIban,
  kontoname,
  NOTIZ_LAENGE,
  UMSATZSTAND,
  type Konto,
  type Umsatz,
} from "./texte";
import { UmsatzFormular } from "./UmsatzFormular";

/** Womit eine Zeile den Umsatz nennt, auch für Screenreader. */
export const umsatztitel = (u: Umsatz) =>
  u.gegenueber ??
  u.verwendungszweck ??
  (u.betrag.startsWith("-") ? "Ausgabe ohne Angabe" : "Einnahme ohne Angabe");

function Notiz({ umsatz, fertig }: { umsatz: Umsatz; fertig: () => void }) {
  const [notiz, setNotiz] = useState(umsatz.notiz ?? "");
  const [fehler, setFehler] = useState<string | null>(null);
  async function speichere(ereignis: FormEvent) {
    ereignis.preventDefault();
    const { error } = await api.PUT("/api/konten/umsaetze/{umsatz_id}/notiz", {
      params: { path: { umsatz_id: umsatz.id } },
      body: { notiz: notiz.trim() || null },
    });
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => void speichere(e)}
      aria-label="Notiz"
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Mehrzeilig
        id="n-notiz"
        label="Notiz"
        optional
        wert={notiz}
        setWert={setNotiz}
        maxLength={NOTIZ_LAENGE}
      />
      <Absenden>Notiz speichern</Absenden>
    </form>
  );
}

function Angaben({
  umsatz: u,
  konto,
}: {
  umsatz: Umsatz;
  konto: Konto | undefined;
}) {
  const angaben = [
    ["Betrag", formatiereBetrag(u.betrag)],
    ["Konto", kontoname(konto)],
    ["Gebucht am", formatiereDatum(u.buchungstag)],
    ["Wertstellung", u.valuta && formatiereDatum(u.valuta)],
    ["Gegenüber", u.gegenueber],
    ["IBAN des Gegenübers", u.gegen_iban && formatiereIban(u.gegen_iban)],
    ["Verwendungszweck", u.verwendungszweck],
    [
      "Herkunft",
      u.herkunft === "import" ? "Aus einem Kontoauszug" : "Von Hand erfasst",
    ],
    ["Stand", UMSATZSTAND[u.stand]],
  ] as const;
  return (
    <dl className="kern-description-list">
      {angaben.map(
        ([name, wert]) =>
          wert && (
            <div className="kern-description-list-item" key={name}>
              <dt className="kern-description-list-item__key">{name}</dt>
              <dd className="kern-description-list-item__value fm-umbruch">
                {wert}
              </dd>
            </div>
          ),
      )}
    </dl>
  );
}

function Einzelheiten({
  umsatz,
  konto,
  fertig,
}: {
  umsatz: Umsatz;
  konto: Konto | undefined;
  fertig: () => void;
}) {
  const [korrigiert, setKorrigiert] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  async function storniere() {
    const { error } = await api.POST(
      "/api/konten/umsaetze/{umsatz_id}/storno",
      {
        params: { path: { umsatz_id: umsatz.id } },
      },
    );
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  if (korrigiert) {
    return (
      <UmsatzFormular konten={[]} kontoId="" umsatz={umsatz} fertig={fertig} />
    );
  }
  return (
    <div className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {umsatz.nicht_lesbar && (
        <Meldung art="warning">
          Ein Text dieses Umsatzes lässt sich nicht öffnen.
        </Meldung>
      )}
      <Angaben umsatz={umsatz} konto={konto} />
      {umsatz.eigen && <Notiz umsatz={umsatz} fertig={fertig} />}
      {umsatz.eigen && umsatz.stand === "gebucht" && (
        <div className="fm-aktionen">
          <Knopf onClick={() => setKorrigiert(true)}>Korrigieren</Knopf>
          <Rueckfrage
            text="Stornieren"
            frage="Der Umsatz zählt dann nicht mehr. Er bleibt als storniert erhalten."
            ja="Ja, stornieren"
            tue={storniere}
          />
        </div>
      )}
    </div>
  );
}

export function Umsatzzeile({
  umsatz: u,
  konto,
  geaendert,
}: {
  umsatz: Umsatz;
  konto: Konto | undefined;
  geaendert: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  const titel = umsatztitel(u);
  const offen = u.eigen && u.stand === "moegliche_dublette";
  async function entscheide(ist_dublette: boolean) {
    const { error } = await api.POST(
      "/api/konten/umsaetze/{umsatz_id}/dublette",
      {
        params: { path: { umsatz_id: u.id } },
        body: { ist_dublette },
      },
    );
    if (error) setFehler(fehlertext(error));
    else geaendert();
  }
  return (
    <li className="fm-stapel-eng">
      <div className="fm-umsatz">
        <div className="fm-stapel-eng">
          <p className="fm-fett fm-kurz-1">{titel}</p>
          {u.verwendungszweck && u.verwendungszweck !== titel && (
            <p className="fm-klein fm-kurz-1">{u.verwendungszweck}</p>
          )}
          <p className="fm-klein fm-leise fm-umbruch">
            {formatiereDatum(u.buchungstag)} · {kontoname(konto)}
          </p>
        </div>
        <p
          className={`fm-betrag fm-fett${u.stand === "gebucht" ? "" : " fm-leise"}`}
        >
          {formatiereBetrag(u.betrag)}
        </p>
      </div>
      {(u.stand !== "gebucht" || u.notiz) && (
        <ul className="fm-etiketten" aria-label={`Hinweise zu ${titel}`}>
          {u.stand !== "gebucht" && (
            <li>
              <span
                className={`fm-etikett${u.stand === "moegliche_dublette" ? " fm-etikett--frist" : ""}`}
              >
                {UMSATZSTAND[u.stand]}
              </span>
            </li>
          )}
          {u.notiz && (
            <li>
              <span className="fm-etikett">Mit Notiz</span>
            </li>
          )}
        </ul>
      )}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {offen && (
        <p className="fm-klein" id={`doppelt-${u.id}`}>
          Am selben Tag gibt es schon einen Umsatz mit gleichem Betrag und
          Zweck. Dieser hier zählt erst, wenn du entscheidest.
        </p>
      )}
      <div
        className="fm-aktionen"
        role="group"
        aria-label={titel}
        {...(offen ? { "aria-describedby": `doppelt-${u.id}` } : {})}
      >
        {offen && (
          <>
            <Knopf art="secondary" onClick={() => void entscheide(false)}>
              Eigener Umsatz, zählt mit
            </Knopf>
            <Knopf onClick={() => void entscheide(true)}>
              Doppelt, zählt nicht
            </Knopf>
          </>
        )}
        <Dialogknopf text="Ansehen" titel={titel} klein>
          {(schliessen) => (
            <Einzelheiten
              umsatz={u}
              konto={konto}
              fertig={() => {
                schliessen();
                geaendert();
              }}
            />
          )}
        </Dialogknopf>
      </div>
    </li>
  );
}
