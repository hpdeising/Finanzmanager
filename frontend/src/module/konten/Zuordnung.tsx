// SPDX-License-Identifier: AGPL-3.0-or-later
// Einen Umsatz einer Zahlung eines anderen Moduls zuordnen oder als Umbuchung verbinden
// (Fachkonzept Kap. 4.6, E-68, E-72), zwischen zwei Währungen als Umtausch (Kap. 5.9, E-77).
// Übernommen wird nur, was die Person bestätigt.
import { useEffect, useRef, useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum } from "../../kern/datum";
import { Absenden, Auswahl, Knopf, Textfeld } from "../../kern/formular";
import {
  betragAusEingabe,
  betragZurEingabe,
  formatiereBetrag,
  ohneVorzeichen,
} from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { inWaehrung } from "../../kern/waehrungen";
import { Aufteilung, geprueft, type Teil } from "./Aufteilung";
import {
  istFremd,
  kontotitel,
  umgerechnet,
  waehlbareKategorien,
  type Kategorie,
  type Konto,
  type Umsatz,
} from "./texte";

type Zahlung = Schemas["ZahlungsvorschlagAusgabe"];
type Gegenumsatz = Schemas["GegenumsatzAusgabe"];

/** So lange wartet die Suche nach der letzten Eingabe des Betrags, in Millisekunden. */
const RUHE = 300;

const OHNE_EUROBETRAG = "Gib den Betrag in Euro laut Abrechnung an, etwa 92,50.";

/**
 * Der Betrag eines Umsatzes in Euro, wie ihn andere Module buchen. Bei einem Konto in fremder
 * Währung nennt ihn die Person; vorgeschlagen ist der umgerechnete.
 */
export function useEurobetrag(umsatz: Umsatz) {
  const [eingabe, setEingabe] = useState(
    umsatz.umrechnung ? betragZurEingabe(ohneVorzeichen(umsatz.umrechnung.betrag)) : "",
  );
  const fremd = istFremd(umsatz);
  return {
    fremd,
    eingabe,
    setEingabe,
    /** `null`, solange die Eingabe kein Betrag ist. */
    betrag: fremd ? betragAusEingabe(eingabe) : ohneVorzeichen(umsatz.betrag),
  };
}

type Eurobetrag = ReturnType<typeof useEurobetrag>;

export function Eurofeld({ umsatz, euro }: { umsatz: Umsatz; euro: Eurobetrag }) {
  if (!euro.fremd) return null;
  return (
    <Textfeld
      id={`z-euro-${umsatz.id}`}
      label="Betrag in Euro laut Abrechnung"
      hinweis={
        umsatz.umrechnung
          ? `Mit diesem Betrag wird die Zahlung dort erfasst. Vorgeschlagen: ${umgerechnet(umsatz.umrechnung, umsatz.waehrung)}.`
          : "Mit diesem Betrag wird die Zahlung dort erfasst. Für diesen Tag gibt es keinen Wechselkurs, deshalb steht hier kein Vorschlag."
      }
      betrag
      wert={euro.eingabe}
      setWert={euro.setEingabe}
    />
  );
}

export async function verknuepfe(
  umsatz: Umsatz,
  quelle: string,
  teile: Schemas["VerknuepfungsteilEingabe"][],
  euro_betrag: string | null = null,
) {
  const { error } = await api.POST("/api/konten/umsaetze/{umsatz_id}/verknuepfung", {
    params: { path: { umsatz_id: umsatz.id } },
    body: { quelle, teile, ...(istFremd(umsatz) ? { euro_betrag } : {}) },
  });
  return error ? fehlertext(error) : null;
}

export async function bucheUm(
  umsatz: Umsatz,
  gegenumsatz_id: string,
  gebuehr?: Schemas["GebuehrEingabe"],
) {
  const { error } = await api.POST("/api/konten/umsaetze/{umsatz_id}/umbuchung", {
    params: { path: { umsatz_id: umsatz.id } },
    body: { gegenumsatz_id, ...(gebuehr ? { gebuehr } : {}) },
  });
  return error ? fehlertext(error) : null;
}

type Offen = Schemas["OffenerVorschlag"];

/**
 * Der einzige Vorschlag zu einem Umsatz, bereit zum Übernehmen; bei mehreren keiner, auch bei einer
 * Zahlung aus einem Konto in fremder Währung: Ihren Betrag in Euro bestätigt die Person.
 */
export function einziger({ umsatz, zahlungen, umbuchungen }: Offen) {
  // Eine Umschichtung steht hier nur, weil ihre andere Seite nicht eindeutig ist (E-80).
  if (umsatz.zuordnung !== null) return null;
  if (zahlungen.length + umbuchungen.length !== 1) return null;
  const [zahlung] = zahlungen;
  if (zahlung && istFremd(umsatz)) return null;
  const [gegen] = umbuchungen;
  return () => (zahlung ? uebernimmZahlung(umsatz, zahlung, ohneVorzeichen(umsatz.betrag)) : bucheUm(umsatz, gegen!.umsatz_id));
}

const uebernimmZahlung = async (umsatz: Umsatz, z: Zahlung, euro: string | null) =>
  euro === null
    ? OHNE_EUROBETRAG
    : verknuepfe(
        umsatz,
        z.quelle,
        [{ ziel: z.ziel, betrag: euro, buchung_id: z.buchung_id }],
        euro,
      );

/** Ein Umtausch, in dessen Abgang eine Gebühr der Bank steckt. */
function MitGebuehr({
  id,
  waehrung,
  kategorien,
  laeuft,
  verbinde,
}: {
  id: string;
  /** Währung des Abgangs. */
  waehrung: string;
  kategorien: Kategorie[];
  laeuft: boolean;
  verbinde: (gebuehr: Schemas["GebuehrEingabe"]) => void;
}) {
  const [betrag, setBetrag] = useState("");
  const [kategorie, setKategorie] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const text = betragAusEingabe(betrag);
    if (text === null) {
      return setFehler(`Die Gebühr ist ungültig, etwa ${betragZurEingabe("2", waehrung)}.`);
    }
    if (kategorie === "") return setFehler("Wähle eine Kategorie für die Gebühr.");
    setFehler(null);
    verbinde({ betrag: text, kategorie_id: kategorie });
  }
  return (
    <details className="fm-aufklapper">
      <summary>Im Betrag steckt eine Gebühr</summary>
      <form className="kern-stack" onSubmit={absenden} aria-label="Umtausch mit Gebühr">
        {fehler && <Meldung art="danger">{fehler}</Meldung>}
        <Textfeld
          id={`${id}-gebuehr`}
          label={`Gebühr in ${inWaehrung(waehrung)}`}
          hinweis="Sie ist im abgebuchten Betrag enthalten und zählt als Ausgabe."
          betrag
          wert={betrag}
          setWert={setBetrag}
        />
        <Auswahl
          id={`${id}-kategorie`}
          label="Kategorie der Gebühr"
          leer="Bitte wählen"
          werte={waehlbareKategorien(kategorien, "ausgabe")}
          wert={kategorie}
          setWert={setKategorie}
        />
        <Absenden laeuft={laeuft}>Mit Gebühr verbinden</Absenden>
      </form>
    </details>
  );
}

/** Vorschläge zu einem Umsatz, jeder mit eigenem Knopf. */
export function Vorschlagsliste({
  umsatz,
  konten,
  kategorien,
  euro,
  zahlungen,
  umbuchungen,
  fertig,
}: {
  umsatz: Umsatz;
  konten: Konto[];
  kategorien: Kategorie[];
  /** Betrag der Zahlung in Euro; `null`, solange er fehlt. */
  euro: string | null;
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
  const abgang = umsatz.betrag.startsWith("-");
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
                onClick={() => uebernimm(() => uebernimmZahlung(umsatz, z, euro))}
              >
                {z.buchung_id ? "Verknüpfen" : "Zahlung übernehmen"}
              </Knopf>
            </div>
          </li>
        ))}
        {umbuchungen.map((g) => {
          const tausch = g.waehrung !== umsatz.waehrung;
          return (
            <li key={g.umsatz_id}>
              <p className="fm-umbruch">
                {tausch ? "Umtausch" : "Umbuchung"} {abgang ? "auf" : "von"}{" "}
                <span className="fm-fett">
                  {kontotitel(konten, g.bankkonto_id)}
                </span>{" "}
                am {formatiereDatum(g.buchungstag)}
                {tausch && <>: {formatiereBetrag(g.betrag, g.waehrung)}</>}
              </p>
              <div className="fm-aktionen">
                <Knopf
                  art="secondary"
                  gesperrt={laeuft}
                  onClick={() => uebernimm(() => bucheUm(umsatz, g.umsatz_id))}
                >
                  {tausch ? "Als Umtausch verbinden" : "Als Umbuchung verbinden"}
                </Knopf>
              </div>
              {tausch && (
                <MitGebuehr
                  id={`g-${umsatz.id}-${g.umsatz_id}`}
                  waehrung={abgang ? umsatz.waehrung : g.waehrung}
                  kategorien={kategorien}
                  laeuft={laeuft}
                  verbinde={(gebuehr) => uebernimm(() => bucheUm(umsatz, g.umsatz_id, gebuehr))}
                />
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}

function VonHand({
  umsatz,
  euro,
  ziele,
  fertig,
}: {
  umsatz: Umsatz;
  euro: string | null;
  ziele: Schemas["QuellenzieleAusgabe"];
  fertig: () => void;
}) {
  const [teile, setTeile] = useState<Teil[]>([{ ziel: "", betrag: "" }]);
  const [fehler, setFehler] = useState<string | null>(null);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const neu = euro === null ? OHNE_EUROBETRAG : geprueft(teile, euro);
    const grund = typeof neu === "string" ? neu : await verknuepfe(umsatz, ziele.quelle, neu, euro);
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
        gesamt={euro ?? "0"}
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
  kategorien,
  fertig,
}: {
  umsatz: Umsatz;
  konten: Konto[];
  kategorien: Kategorie[];
  fertig: () => void;
}) {
  const [v, setV] = useState<Schemas["ZuordnungsvorschlaegeAusgabe"] | null>(null);
  const geladen = useRef(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const euro = useEurobetrag(umsatz);
  const genannt = euro.fremd ? euro.betrag : null;
  // Welche Zahlung passt, hängt am Betrag in Euro. Er steht nie in der Adresse.
  useEffect(() => {
    let aktiv = true;
    const pfad = { params: { path: { umsatz_id: umsatz.id } } };
    const adresse = "/api/konten/umsaetze/{umsatz_id}/vorschlaege";
    const wecker = setTimeout(
      () => {
        void (
          genannt === null
            ? api.GET(adresse, pfad)
            : api.POST(adresse, { ...pfad, body: { euro_betrag: genannt } })
        ).then(({ data, error }) => {
          if (!aktiv) return;
          setFehler(data ? null : fehlertext(error));
          if (data) setV(data);
        });
      },
      geladen.current ? RUHE : 0,
    );
    geladen.current = true;
    return () => {
      aktiv = false;
      clearTimeout(wecker);
    };
  }, [umsatz.id, genannt]);
  if (v === null) {
    return fehler ? <Meldung art="danger">{fehler}</Meldung> : <p className="kern-body">Lädt …</p>;
  }
  const waehlbar = v.ziele.filter((q) => q.ziele.length > 0);
  const vorschlaege = v.zahlungen.length + v.umbuchungen.length;
  return (
    <div className="kern-stack">
      <p className="kern-body">
        Ein zugeordneter Umsatz zählt weder als Einnahme noch als Ausgabe und verliert seine
        Kategorie.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {(v.zahlungen.length > 0 || waehlbar.length > 0) && <Eurofeld umsatz={umsatz} euro={euro} />}
      {vorschlaege > 0 && (
        <Vorschlagsliste
          umsatz={umsatz}
          konten={konten}
          kategorien={kategorien}
          euro={euro.betrag}
          zahlungen={v.zahlungen}
          umbuchungen={v.umbuchungen}
          fertig={fertig}
        />
      )}
      {waehlbar.map((q) => (
        <details className="fm-aufklapper" key={q.quelle} open={vorschlaege === 0}>
          <summary>{q.quelle_name}: selbst wählen</summary>
          <VonHand umsatz={umsatz} euro={euro.betrag} ziele={q} fertig={fertig} />
        </details>
      ))}
      {vorschlaege === 0 && waehlbar.length === 0 && (
        <p className="kern-body">
          Zu diesem Umsatz passt nichts: keine Akte, kein gleicher Betrag auf einem anderen eigenen
          Konto und kein Umtausch in eine andere Währung in den fünf Tagen davor oder danach.
        </p>
      )}
    </div>
  );
}
