// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Umsatz in der Liste (Fachkonzept Kap. 4.3, 4.5, E-68). Gebuchte Umsätze werden nie geändert:
// Korrigieren und Stornieren lassen den alten Eintrag stehen. Frei änderbar ist nur die Notiz.
import { useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Dialogknopf } from "../../kern/Dialogknopf";
import { Absenden, Knopf, Mehrzeilig } from "../../kern/formular";
import { formatiereBetrag, ohneVorzeichen } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import {
  formatiereIban,
  kontoname,
  NICHT_LESBAR,
  NOTIZ_LAENGE,
  umsatztitel,
  UMSATZSTAND,
  type Kategorie,
  type Konto,
  type Umsatz,
} from "./texte";
import { Zuordnen } from "./Zuordnung";
import { KategorieWahl, setzeKategorien } from "./KategorieWahl";
import { UmsatzFormular } from "./UmsatzFormular";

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
    <form className="kern-stack" onSubmit={(e) => void speichere(e)} aria-label="Notiz">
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

function Angaben({ umsatz: u, konto }: { umsatz: Umsatz; konto: Konto | undefined }) {
  const angaben = [
    ["Betrag", formatiereBetrag(u.betrag)],
    ["Konto", kontoname(konto)],
    ["Gebucht am", formatiereDatum(u.buchungstag)],
    ["Wertstellung", u.valuta && formatiereDatum(u.valuta)],
    ["Gegenüber", u.gegenueber],
    ["IBAN des Gegenübers", u.gegen_iban && formatiereIban(u.gegen_iban)],
    ["Verwendungszweck", u.verwendungszweck],
    ["Herkunft", u.herkunft === "import" ? "Aus einem Kontoauszug" : "Von Hand erfasst"],
    ["Stand", UMSATZSTAND[u.stand]],
  ] as const;
  return (
    <dl className="kern-description-list">
      {angaben.map(
        ([name, wert]) =>
          wert && (
            <div className="kern-description-list-item" key={name}>
              <dt className="kern-description-list-item__key">{name}</dt>
              <dd className="kern-description-list-item__value fm-umbruch">{wert}</dd>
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
    const { error } = await api.POST("/api/konten/umsaetze/{umsatz_id}/storno", {
      params: { path: { umsatz_id: umsatz.id } },
    });
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  if (korrigiert) {
    return <UmsatzFormular konten={[]} kontoId="" umsatz={umsatz} fertig={fertig} />;
  }
  return (
    <div className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {umsatz.nicht_lesbar && (
        <Meldung art="warning">Ein Text dieses Umsatzes lässt sich nicht öffnen.</Meldung>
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

/** Was am Umsatz hängt: Kategorien, Zuordnung, Notiz. */
function hinweise(u: Umsatz, konten: Konto[]): string[] {
  const kategorien = u.kategorien.map((k) =>
    u.kategorien.length > 1
      ? `${k.name ?? NICHT_LESBAR}: ${formatiereBetrag(k.betrag)}`
      : (k.name ?? NICHT_LESBAR),
  );
  const zuordnung =
    u.zuordnung?.art === "umbuchung"
      ? [`Umbuchung: ${kontoname(konten.find((k) => k.id === u.zuordnung?.gegenkonto_id))}`]
      : (u.zuordnung?.verknuepft ?? []).map(
          (v) =>
            `${v.quelle_name}${v.ziel ? `: ${v.ziel}` : ""}${v.storniert ? " (dort storniert)" : ""}`,
        );
  return [...kategorien, ...zuordnung, ...(u.notiz ? ["Mit Notiz"] : [])];
}

export function Umsatzzeile({
  umsatz: u,
  konten,
  kategorien,
  geaendert,
}: {
  umsatz: Umsatz;
  konten: Konto[];
  kategorien: Kategorie[];
  geaendert: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  const titel = umsatztitel(u);
  const konto = konten.find((k) => k.id === u.bankkonto_id);
  const frei = u.eigen && u.stand === "gebucht" && u.zuordnung === null;
  const etiketten = hinweise(u, konten);
  const offen = u.eigen && u.stand === "moegliche_dublette";
  async function entscheide(ist_dublette: boolean) {
    const { error } = await api.POST("/api/konten/umsaetze/{umsatz_id}/dublette", {
      params: { path: { umsatz_id: u.id } },
      body: { ist_dublette },
    });
    if (error) setFehler(fehlertext(error));
    else geaendert();
  }
  async function loese() {
    const { error } = await api.DELETE("/api/konten/umsaetze/{umsatz_id}/zuordnung", {
      params: { path: { umsatz_id: u.id } },
    });
    if (error) setFehler(fehlertext(error));
    else geaendert();
  }
  async function nimmVorschlag(kategorie_id: string) {
    const grund = await setzeKategorien(u, [
      { ziel: kategorie_id, betrag: ohneVorzeichen(u.betrag) },
    ]);
    if (grund) setFehler(grund);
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
        <p className={`fm-betrag fm-fett${u.stand === "gebucht" ? "" : " fm-leise"}`}>
          {formatiereBetrag(u.betrag)}
        </p>
      </div>
      {(u.stand !== "gebucht" || etiketten.length > 0) && (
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
          {etiketten.map((text) => (
            <li key={text}>
              <span className="fm-etikett fm-etikett--umbruch">{text}</span>
            </li>
          ))}
        </ul>
      )}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {offen && (
        <p className="fm-klein" id={`doppelt-${u.id}`}>
          Am selben Tag gibt es schon einen Umsatz mit gleichem Betrag und Zweck. Dieser hier zählt
          erst, wenn du entscheidest.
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
            <Knopf onClick={() => void entscheide(true)}>Doppelt, zählt nicht</Knopf>
          </>
        )}
        {frei && u.vorschlag && (
          <Knopf art="secondary" onClick={() => void nimmVorschlag(u.vorschlag!.kategorie_id)}>
            Kategorie „{u.vorschlag.name ?? NICHT_LESBAR}“ übernehmen
          </Knopf>
        )}
        {frei && (
          <>
            <Dialogknopf text="Kategorie" titel={`Kategorie: ${titel}`} klein>
              {(schliessen) => (
                <KategorieWahl
                  umsatz={u}
                  kategorien={kategorien}
                  fertig={() => {
                    schliessen();
                    geaendert();
                  }}
                />
              )}
            </Dialogknopf>
            <Dialogknopf text="Zuordnen" titel={`Zuordnen: ${titel}`} klein>
              {(schliessen) => (
                <Zuordnen
                  umsatz={u}
                  konten={konten}
                  fertig={() => {
                    schliessen();
                    geaendert();
                  }}
                />
              )}
            </Dialogknopf>
          </>
        )}
        {u.eigen && u.zuordnung !== null && (
          <Rueckfrage
            text="Zuordnung lösen"
            frage={
              u.zuordnung.art === "umbuchung"
                ? "Beide Umsätze zählen dann wieder als Einnahme und Ausgabe."
                : "Der Umsatz zählt dann wieder als Einnahme oder Ausgabe. Die Zahlung bleibt dort, wo sie erfasst ist."
            }
            ja="Ja, lösen"
            tue={loese}
          />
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
