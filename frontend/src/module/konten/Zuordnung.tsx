// SPDX-License-Identifier: AGPL-3.0-or-later
// Einen Umsatz einer Zahlung eines anderen Moduls zuordnen oder als Umbuchung verbinden
// (Fachkonzept Kap. 4.6, E-68, E-72). Übernommen wird nur, was die Person bestätigt.
import { useEffect, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Absenden, Knopf } from "../../kern/formular";
import { ohneVorzeichen } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Aufteilung, geprueft, type Teil } from "./Aufteilung";
import { kontoname, type Konto, type Umsatz } from "./texte";

type Zahlung = Schemas["ZahlungsvorschlagAusgabe"];
type Gegenumsatz = Schemas["GegenumsatzAusgabe"];

export async function verknuepfe(
  umsatz: Umsatz,
  quelle: string,
  teile: Schemas["VerknuepfungsteilEingabe"][],
) {
  const { error } = await api.POST("/api/konten/umsaetze/{umsatz_id}/verknuepfung", {
    params: { path: { umsatz_id: umsatz.id } },
    body: { quelle, teile },
  });
  return error ? fehlertext(error) : null;
}

export async function bucheUm(umsatz: Umsatz, gegenumsatz_id: string) {
  const { error } = await api.POST("/api/konten/umsaetze/{umsatz_id}/umbuchung", {
    params: { path: { umsatz_id: umsatz.id } },
    body: { gegenumsatz_id },
  });
  return error ? fehlertext(error) : null;
}

type Offen = Schemas["OffenerVorschlag"];

/** Der einzige Vorschlag zu einem Umsatz, bereit zum Übernehmen; bei mehreren keiner. */
export function einziger({ umsatz, zahlungen, umbuchungen }: Offen) {
  if (zahlungen.length + umbuchungen.length !== 1) return null;
  const [zahlung] = zahlungen;
  const [gegen] = umbuchungen;
  return () => (zahlung ? uebernimmZahlung(umsatz, zahlung) : bucheUm(umsatz, gegen!.umsatz_id));
}

const uebernimmZahlung = (umsatz: Umsatz, z: Zahlung) =>
  verknuepfe(umsatz, z.quelle, [
    { ziel: z.ziel, betrag: ohneVorzeichen(umsatz.betrag), buchung_id: z.buchung_id },
  ]);

/** Vorschläge zu einem Umsatz, jeder mit eigenem Knopf. */
export function Vorschlagsliste({
  umsatz,
  konten,
  zahlungen,
  umbuchungen,
  fertig,
}: {
  umsatz: Umsatz;
  konten: Konto[];
  zahlungen: Zahlung[];
  umbuchungen: Gegenumsatz[];
  fertig: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  function uebernimm(tue: () => Promise<string | null>) {
    setLaeuft(true);
    void tue().then((grund) => {
      setLaeuft(false);
      if (grund) setFehler(grund);
      else fertig();
    });
  }
  return (
    <>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <ul className="fm-vorschlagsliste">
        {zahlungen.map((z) => (
          <li key={`${z.quelle} ${z.ziel} ${z.buchung_id ?? ""}`}>
            <p className="fm-umbruch">
              {z.quelle_name}: <span className="fm-fett">{z.bezeichnung}</span>
            </p>
            <p className="fm-klein fm-leise">
              {[...(z.buchung_id ? [] : ["Die Zahlung wird dort erfasst"]), ...z.gruende].join(
                " · ",
              )}
            </p>
            <div className="fm-aktionen">
              <Knopf
                art="secondary"
                gesperrt={laeuft}
                onClick={() => uebernimm(() => uebernimmZahlung(umsatz, z))}
              >
                {z.buchung_id ? "Verknüpfen" : "Zahlung übernehmen"}
              </Knopf>
            </div>
          </li>
        ))}
        {umbuchungen.map((g) => (
          <li key={g.umsatz_id}>
            <p className="fm-umbruch">
              Umbuchung {umsatz.betrag.startsWith("-") ? "auf" : "von"}{" "}
              <span className="fm-fett">
                {kontoname(konten.find((k) => k.id === g.bankkonto_id))}
              </span>{" "}
              am {formatiereDatum(g.buchungstag)}
            </p>
            <div className="fm-aktionen">
              <Knopf
                art="secondary"
                gesperrt={laeuft}
                onClick={() => uebernimm(() => bucheUm(umsatz, g.umsatz_id))}
              >
                Als Umbuchung verbinden
              </Knopf>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function VonHand({
  umsatz,
  ziele,
  fertig,
}: {
  umsatz: Umsatz;
  ziele: Schemas["QuellenzieleAusgabe"];
  fertig: () => void;
}) {
  const [teile, setTeile] = useState<Teil[]>([{ ziel: "", betrag: "" }]);
  const [fehler, setFehler] = useState<string | null>(null);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const neu = geprueft(teile, ohneVorzeichen(umsatz.betrag));
    const grund = typeof neu === "string" ? neu : await verknuepfe(umsatz, ziele.quelle, neu);
    if (grund) setFehler(grund);
    else fertig();
  }
  return (
    <form
      className="kern-stack"
      onSubmit={(e) => void absenden(e)}
      aria-label={`${ziele.quelle_name}, von Hand`}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Aufteilung
        id={`ziel-${ziele.quelle.replace(".", "-")}`}
        label={ziele.quelle_name}
        werte={ziele.ziele.map((z) => [z.kennung, z.bezeichnung] as const)}
        gesamt={ohneVorzeichen(umsatz.betrag)}
        teile={teile}
        setTeile={setTeile}
      />
      <p className="fm-klein fm-leise">
        Die Zahlung wird dort erfasst. Gibt es sie schon, nimm den Vorschlag dazu.
      </p>
      <Absenden>Zahlung übernehmen</Absenden>
    </form>
  );
}

/** Inhalt des Dialogs „Zuordnen“ an einem Umsatz. */
export function Zuordnen({
  umsatz,
  konten,
  fertig,
}: {
  umsatz: Umsatz;
  konten: Konto[];
  fertig: () => void;
}) {
  const [v, setV] = useState<Schemas["ZuordnungsvorschlaegeAusgabe"] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  useEffect(() => {
    void api
      .GET("/api/konten/umsaetze/{umsatz_id}/vorschlaege", {
        params: { path: { umsatz_id: umsatz.id } },
      })
      .then(({ data, error }) => {
        if (data) setV(data);
        else setFehler(fehlertext(error));
      });
  }, [umsatz.id]);
  if (fehler) return <Meldung art="danger">{fehler}</Meldung>;
  if (v === null) return <p className="kern-body">Lädt …</p>;
  const waehlbar = v.ziele.filter((q) => q.ziele.length > 0);
  const vorschlaege = v.zahlungen.length + v.umbuchungen.length;
  return (
    <div className="kern-stack">
      <p className="kern-body">
        Ein zugeordneter Umsatz zählt weder als Einnahme noch als Ausgabe und verliert seine
        Kategorie.
      </p>
      {vorschlaege > 0 && (
        <Vorschlagsliste
          umsatz={umsatz}
          konten={konten}
          zahlungen={v.zahlungen}
          umbuchungen={v.umbuchungen}
          fertig={fertig}
        />
      )}
      {waehlbar.map((q) => (
        <details className="fm-aufklapper" key={q.quelle} open={vorschlaege === 0}>
          <summary>{q.quelle_name}: selbst wählen</summary>
          <VonHand umsatz={umsatz} ziele={q} fertig={fertig} />
        </details>
      ))}
      {vorschlaege === 0 && waehlbar.length === 0 && (
        <p className="kern-body">
          Zu diesem Umsatz passt nichts: keine Akte und kein gleicher Betrag auf einem anderen
          eigenen Konto in den fünf Tagen davor oder danach.
        </p>
      )}
    </div>
  );
}
