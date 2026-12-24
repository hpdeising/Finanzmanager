// SPDX-License-Identifier: AGPL-3.0-or-later
// Zahlungserinnerung und Forderungsaufstellung (Fachkonzept Kap. 9, E-70): Entwürfe ohne Drohung
// und ohne rechtliche Bewertung. Versendet wird nichts.
import { useEffect, useState, type FormEvent } from "react";

import {
  AbsenderMerken,
  alsDaten,
  AnschriftFelder,
  ausDaten,
  bieteAn,
  LEER,
  useAbsender,
} from "../../kern/Anschrift";
import { api, fehlertext } from "../../kern/api/client";
import { heute } from "../../kern/datum";
import { Absenden, Auswahl, Haken, Textfeld } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { LAENGE, oderNichts } from "./formulare";
import type { Forderung } from "./texte";

const BASIS = "/api/forderungen/forderungen/{forderung_id}/schreiben";
const ARTEN = [
  ["F-01", "Zahlungserinnerung"],
  ["F-02", "Forderungsaufstellung"],
] as const;

export function Schreiben({ daten, abgelegt }: { daten: Forderung; abgelegt: () => void }) {
  const [art, setArt] = useState<(typeof ARTEN)[number][0]>("F-01");
  const [empfaenger, setEmpfaenger] = useState(LEER);
  const [stichtag, setStichtag] = useState(heute());
  const [bis, setBis] = useState("");
  const [weg, setWeg] = useState("");
  const [format, setFormat] = useState<"pdf" | "docx">("pdf");
  const [ablegen, setAblegen] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [fertig, setFertig] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const { absender, setAbsender, merken, setMerken, merkeOderVergiss } = useAbsender();

  const id = daten.id;
  useEffect(() => {
    void api
      .GET(BASIS, { params: { path: { forderung_id: id } } })
      .then(({ data }) => data && setEmpfaenger(ausDaten(data.empfaenger)));
  }, [id]);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    setLaeuft(true);
    setFertig(null);
    const alsEntwurf = ablegen && format === "pdf";
    const { data, error, response } = await api.POST(`${BASIS}/{nummer}`, {
      params: { path: { forderung_id: id, nummer: art }, query: { format, ablegen: alsEntwurf } },
      body: {
        absender: alsDaten(absender),
        empfaenger: alsDaten(empfaenger),
        stichtag,
        zahlbar_bis: art === "F-01" ? oderNichts(bis) : null,
        zahlungsweg: art === "F-01" ? oderNichts(weg) : null,
      },
      parseAs: "blob",
    });
    setLaeuft(false);
    if (!(data instanceof Blob)) {
      if (response.status === 503 && format === "pdf") {
        setFormat("docx");
        setFehler(`${fehlertext(error)} „Word“ ist jetzt ausgewählt.`);
      } else {
        setFehler(fehlertext(error));
      }
      return;
    }
    const name = `${art}.${format}`;
    bieteAn(data, name);
    setFehler(await merkeOderVergiss());
    setFertig(
      `${name} ist heruntergeladen.${alsEntwurf ? " Es liegt als Entwurf bei den Dokumenten." : ""}`,
    );
    if (alsEntwurf) abgelegt();
  }

  if (daten.irrtuemlich_am) {
    return <p className="kern-body">Zu einer geschlossenen Forderung gibt es keine Schreiben.</p>;
  }
  return (
    <section aria-label="Schreiben" className="kern-stack">
      <p className="kern-body">
        Das Programm erstellt einen Entwurf. Prüfe ihn, bevor du ihn abschickst; das Programm
        versendet nichts und bewertet nichts rechtlich.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {fertig && <Meldung art="success">{fertig}</Meldung>}
      <form className="kern-stack" onSubmit={(e) => void absenden(e)}>
        <Auswahl id="fsch-art" label="Schreiben" werte={ARTEN} wert={art} setWert={setArt} />
        <Textfeld
          id="fsch-stichtag"
          label="Gerechnet zum"
          type="date"
          wert={stichtag}
          setWert={setStichtag}
        />
        {art === "F-01" && (
          <>
            <Textfeld
              id="fsch-bis"
              label="Zahlung erbeten bis"
              optional
              type="date"
              wert={bis}
              setWert={setBis}
            />
            <Textfeld
              id="fsch-weg"
              label="Zahlung an"
              hinweis="Etwa Name und IBAN deines Kontos."
              optional
              wert={weg}
              setWert={setWeg}
              maxLength={LAENGE.name}
            />
          </>
        )}
        <AnschriftFelder
          id="fsch-absender"
          titel="Absender"
          wert={absender}
          setWert={setAbsender}
          ortPflicht
        />
        <AbsenderMerken id="fsch-merken" merken={merken} setMerken={setMerken} />
        <AnschriftFelder
          id="fsch-empfaenger"
          titel="Empfänger"
          wert={empfaenger}
          setWert={setEmpfaenger}
          ortPflicht={false}
        />
        <Auswahl
          id="fsch-format"
          label="Format"
          werte={[
            ["pdf", "PDF"],
            ["docx", "Word (zum Bearbeiten)"],
          ]}
          wert={format}
          setWert={setFormat}
        />
        {format === "pdf" && (
          <Haken
            id="fsch-ablegen"
            label="Als Entwurf bei den Dokumenten ablegen"
            wert={ablegen}
            setWert={setAblegen}
          />
        )}
        <Absenden laeuft={laeuft}>Entwurf herunterladen</Absenden>
      </form>
    </section>
  );
}
