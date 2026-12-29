// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Umsatz im Dialog, mit allem, was sich an ihm tun lässt (Fachkonzept Kap. 4.3, 4.5, E-68).
// Gebuchte Umsätze werden nie geändert: Korrigieren und Stornieren lassen den alten Eintrag
// stehen. Frei änderbar ist nur die Notiz.
import { useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Absenden, Auswahl, Knopf, Mehrzeilig } from "../../kern/formular";
import { formatiereBetrag, ohneVorzeichen } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { KategorieWahl } from "./KategorieWahl";
import {
  formatiereIban,
  istFremd,
  kategorisierbar,
  kontotitel,
  NICHT_LESBAR,
  NOTIZ_LAENGE,
  umgerechnet,
  UMSATZSTAND,
  UMSCHICHTUNG,
  verschiebeziele,
  type Kategorie,
  type Konto,
  type Umsatz,
} from "./texte";
import { UmsatzFormular } from "./UmsatzFormular";
import { Zuordnen } from "./Zuordnung";

/** Zahlung in einem anderen Bereich, Umbuchung oder Umschichtung, als Text. */
export function zugehoerigkeit(u: Umsatz, konten: Konto[]): string | null {
  if (u.zuordnung === null) return null;
  if (u.zuordnung.art === "umschichtung") {
    const ziel = u.zuordnung.gegenkonto_id;
    return ziel === null ? UMSCHICHTUNG : `${UMSCHICHTUNG}: ${kontotitel(konten, ziel)}`;
  }
  if (u.zuordnung.art === "umbuchung") {
    return `${u.zuordnung.ist_umtausch ? "Umtausch" : "Umbuchung"}: ${kontotitel(konten, u.zuordnung.gegenkonto_id)}`;
  }
  return u.zuordnung.verknuepft
    .map(
      (v) =>
        `${v.quelle_name}${v.ziel ? `: ${v.ziel}` : ""}${v.storniert ? " (dort storniert)" : ""}`,
    )
    .join(", ");
}

/** "−100,00 € in 108,00 USD, darin 1,00 € Gebühr (Bankgebühren)" */
function umtauschtext(u: Umsatz): string | null {
  const t = u.zuordnung?.umtausch;
  if (!t) return null;
  const gebuehr =
    t.gebuehr !== null &&
    `, darin ${formatiereBetrag(t.gebuehr, t.abgang_waehrung)} Gebühr (${t.gebuehr_kategorie ?? NICHT_LESBAR})`;
  return `${formatiereBetrag(ohneVorzeichen(t.abgang), t.abgang_waehrung)} in ${formatiereBetrag(t.zugang, t.zugang_waehrung)}${gebuehr || ""}`;
}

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

/** Zwischen einem Konto und seinen Töpfen (Fachkonzept Kap. 5.10). */
function Verschieben({
  umsatz,
  konten,
  fertig,
}: {
  umsatz: Umsatz;
  konten: Konto[];
  fertig: () => void;
}) {
  const [ziel, setZiel] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (ziel === "") return setFehler("Wähle einen Topf.");
    setLaeuft(true);
    const { error } = await api.POST("/api/konten/bankkonten/{konto_id}/verschiebung", {
      params: { path: { konto_id: ziel } },
      body: { umsatz_ids: [umsatz.id] },
    });
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig();
  }
  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Verschieben">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Auswahl
        id="uv-ziel"
        label="Topf"
        hinweis="Der Kontostand bei der Bank bleibt gleich."
        leer="Bitte wählen"
        werte={verschiebeziele(konten, [umsatz])}
        wert={ziel}
        setWert={setZiel}
      />
      <Absenden laeuft={laeuft}>Verschieben</Absenden>
    </form>
  );
}

function Angaben({ umsatz: u, konten }: { umsatz: Umsatz; konten: Konto[] }) {
  const angaben = [
    ["Betrag", formatiereBetrag(u.betrag, u.waehrung)],
    [
      "Umgerechnet",
      istFremd(u) &&
        (u.umrechnung
          ? umgerechnet(u.umrechnung, u.waehrung)
          : "Kein Wechselkurs; der Betrag fehlt in Summen in Euro."),
    ],
    [
      "Betrag laut Abrechnung",
      u.zuordnung?.euro_betrag && formatiereBetrag(u.zuordnung.euro_betrag),
    ],
    ["Konto", kontotitel(konten, u.bankkonto_id)],
    [
      "Zinsen vor Gebühren",
      u.vor_gebuehr &&
        konten.find((k) => k.id === u.bankkonto_id)?.art === "geldmarktfonds" &&
        formatiereBetrag(u.vor_gebuehr, u.waehrung),
    ],
    [
      "Gebühr",
      u.gebuehr && `${formatiereBetrag(u.gebuehr, u.waehrung)}, im Betrag schon abgezogen`,
    ],
    ["Begonnen am", u.begonnen_am && formatiereDatum(u.begonnen_am)],
    ["Gebucht am", formatiereDatum(u.buchungstag)],
    ["Wertstellung", u.valuta && formatiereDatum(u.valuta)],
    ["Gegenüber", u.gegenueber],
    ["IBAN des Gegenübers", u.gegen_iban && formatiereIban(u.gegen_iban)],
    ["Verwendungszweck", u.verwendungszweck],
    ["Herkunft", u.herkunft === "import" ? "Aus einem Kontoauszug" : "Von Hand erfasst"],
    ["Stand", UMSATZSTAND[u.stand]],
    [
      "Kategorie",
      u.kategorien
        .map((k) => `${k.name ?? NICHT_LESBAR}: ${formatiereBetrag(k.betrag, u.waehrung)}`)
        .join(", "),
    ],
    ["Gehört zu", zugehoerigkeit(u, konten)],
    ["Umtausch", umtauschtext(u)],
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

export function Umsatzdetails({
  umsatz,
  konten,
  kategorien,
  fertig,
}: {
  umsatz: Umsatz;
  konten: Konto[];
  kategorien: Kategorie[];
  fertig: () => void;
}) {
  const [ansicht, setAnsicht] = useState<
    "angaben" | "kategorie" | "zuordnen" | "korrigieren" | "verschieben"
  >("angaben");
  const [fehler, setFehler] = useState<string | null>(null);
  const pfad = { params: { path: { umsatz_id: umsatz.id } } };
  const abschluss = (error: unknown) => (error ? setFehler(fehlertext(error)) : fertig());
  if (ansicht === "korrigieren") {
    return (
      <UmsatzFormular
        konten={konten}
        kontoId={umsatz.bankkonto_id}
        umsatz={umsatz}
        fertig={fertig}
      />
    );
  }
  if (ansicht === "kategorie") {
    return <KategorieWahl umsatz={umsatz} kategorien={kategorien} fertig={fertig} />;
  }
  if (ansicht === "verschieben") {
    return <Verschieben umsatz={umsatz} konten={konten} fertig={fertig} />;
  }
  if (ansicht === "zuordnen") {
    return <Zuordnen umsatz={umsatz} konten={konten} kategorien={kategorien} fertig={fertig} />;
  }
  return (
    <div className="kern-stack">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {umsatz.nicht_lesbar && (
        <Meldung art="warning">Ein Text dieses Umsatzes lässt sich nicht öffnen.</Meldung>
      )}
      <Angaben umsatz={umsatz} konten={konten} />
      {umsatz.eigen && umsatz.stand === "gebucht" && (
        <div className="fm-aktionen">
          {kategorisierbar(umsatz) && (
            <>
              <Knopf art="secondary" onClick={() => setAnsicht("kategorie")}>
                Auf Kategorien aufteilen
              </Knopf>
              <Knopf art="secondary" onClick={() => setAnsicht("zuordnen")}>
                Zuordnen
              </Knopf>
            </>
          )}
          {umsatz.zuordnung !== null && (
            <Rueckfrage
              text="Zuordnung lösen"
              frage={
                umsatz.zuordnung.wieder_umschichtung
                  ? "Die vorherige Umschichtung bleibt eine. Der andere Umsatz zählt dann wieder als Einnahme oder Ausgabe."
                  : umsatz.zuordnung.umtausch?.gebuehr
                  ? "Beide Umsätze zählen dann wieder als Einnahme und Ausgabe, die Gebühr nicht mehr für sich."
                  : umsatz.zuordnung.art === "umbuchung"
                  ? "Beide Umsätze zählen dann wieder als Einnahme und Ausgabe."
                  : umsatz.zuordnung.art === "umschichtung"
                  ? "Der Umsatz zählt dann wieder als Einnahme oder Ausgabe."
                  : "Der Umsatz zählt dann wieder als Einnahme oder Ausgabe. Die Zahlung bleibt dort, wo sie erfasst ist."
              }
              ja="Ja, lösen"
              tue={async () =>
                abschluss(
                  (await api.DELETE("/api/konten/umsaetze/{umsatz_id}/zuordnung", pfad)).error,
                )
              }
            />
          )}
          {verschiebeziele(konten, [umsatz]).length > 0 && (
            <Knopf onClick={() => setAnsicht("verschieben")}>In einen Topf verschieben</Knopf>
          )}
          <Knopf onClick={() => setAnsicht("korrigieren")}>Korrigieren</Knopf>
          <Rueckfrage
            text="Stornieren"
            frage="Der Umsatz zählt dann nicht mehr. Er bleibt als storniert erhalten."
            ja="Ja, stornieren"
            tue={async () =>
              abschluss((await api.POST("/api/konten/umsaetze/{umsatz_id}/storno", pfad)).error)
            }
          />
        </div>
      )}
      {umsatz.eigen && <Notiz umsatz={umsatz} fertig={fertig} />}
    </div>
  );
}
