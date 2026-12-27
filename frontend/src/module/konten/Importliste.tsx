// SPDX-License-Identifier: AGPL-3.0-or-later
// Bisher in ein Konto eingelesene Auszüge (Fachkonzept Kap. 8, E-68, E-76, E-78): Vergleich mit dem
// Schlusssaldo, Dubletten zusammen bestätigen, Stand übernehmen, die ganze Datei zurücknehmen.
import { useCallback, useEffect, useState } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { formatiereDatum, formatiereZeitpunkt } from "../../kern/datum";
import { formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import { umsatzzahl, type Konto } from "./texte";

type Import = Schemas["KontoimportAusgabe"];

function Saldo({ i, waehrung }: { i: Import; waehrung: string }) {
  if (i.schlusssaldo === null) {
    return <p className="fm-klein fm-leise">Die Datei nennt keinen Schlusssaldo.</p>;
  }
  const laut = `Schlusssaldo der Datei am ${formatiereDatum(i.schlusssaldo_am)}: ${formatiereBetrag(i.schlusssaldo, waehrung)}.`;
  if (i.berechnet === null) return <p className="fm-klein">{laut}</p>;
  return i.berechnet === i.schlusssaldo ? (
    <p className="fm-klein">{laut} Der berechnete Stand stimmt damit überein.</p>
  ) : (
    <Meldung art="warning">
      {laut} Berechnet sind {formatiereBetrag(i.berechnet, waehrung)}. Prüfe den angegebenen
      Kontostand, mögliche Dubletten und ob ein Auszug dazwischen fehlt.
    </Meldung>
  );
}

function Importzeile({
  i,
  konto,
  geaendert,
}: {
  i: Import;
  konto: Konto;
  geaendert: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  const stand = [
    `${i.gebucht} gebucht`,
    i.moegliche_dubletten > 0 && `${i.moegliche_dubletten} vielleicht doppelt`,
    i.storniert > 0 && `${i.storniert} storniert`,
    i.weitere_konten > 0 &&
      `Datei mit ${i.weitere_konten === 1 ? "einem weiteren Konto" : `${i.weitere_konten} weiteren Konten`}`,
  ].filter(Boolean);
  async function nimmZurueck() {
    const { error } = await api.POST("/api/konten/importe/{import_id}/storno", {
      params: { path: { import_id: i.id } },
    });
    if (error) setFehler(fehlertext(error));
    else geaendert();
  }
  async function bestaetige() {
    const { error } = await api.POST("/api/konten/importe/{import_id}/dubletten", {
      params: { path: { import_id: i.id } },
      body: { anzahl: i.aus_frueherem_import },
    });
    if (error) setFehler(fehlertext(error));
    else geaendert();
  }
  async function uebernimmStand() {
    const { error } = await api.POST("/api/konten/importe/{import_id}/stand", {
      params: { path: { import_id: i.id } },
    });
    if (error) setFehler(fehlertext(error));
    else geaendert();
  }
  const alle = i.aus_frueherem_import;
  const weichtAb = i.schlusssaldo !== null && i.berechnet !== i.schlusssaldo;
  return (
    <li className="fm-stapel-eng">
      <p className="fm-fett">
        {umsatzzahl(i.zeilen)} vom {formatiereDatum(i.von)} bis {formatiereDatum(i.bis)}
      </p>
      <p className="fm-klein fm-leise">
        Eingelesen am {formatiereZeitpunkt(i.angelegt_am)} · {stand.join(" · ")}
      </p>
      <Saldo i={i} waehrung={konto.waehrung} />
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {weichtAb && i.storniert < i.zeilen && (
        <Rueckfrage
          text="Stand aus der Datei übernehmen"
          frage={`Der Kontostand vom ${formatiereDatum(i.schlusssaldo_am)} ist dann ${formatiereBetrag(i.schlusssaldo ?? "", konto.waehrung)}. Der Anfangsbestand und alle Tagesstände werden daraus neu berechnet.`}
          ja="Ja, übernehmen"
          tue={uebernimmStand}
        />
      )}
      {alle > 0 && (
        <Rueckfrage
          text={alle === 1 ? "Als doppelt bestätigen" : `Alle ${alle} als doppelt bestätigen`}
          frage={
            alle === 1
              ? "Ein Umsatz steht schon in einem früheren Auszug und zählt dann nicht noch einmal. Bei den Umsätzen kannst du das zurücknehmen."
              : `${alle} Umsätze stehen schon in einem früheren Auszug und zählen dann nicht noch einmal. Bei den Umsätzen kannst du jede Entscheidung zurücknehmen.`
          }
          ja="Ja, doppelt"
          tue={bestaetige}
        />
      )}
      {i.moegliche_dubletten > alle && (
        <p className="fm-klein">
          {i.moegliche_dubletten - alle === 1
            ? "Über einen Umsatz"
            : `Über ${i.moegliche_dubletten - alle} Umsätze`}{" "}
          entscheidest du{" "}
          <a className="kern-link" href={`#/konten/umsaetze/${konto.id}`}>
            einzeln
          </a>
          .
        </p>
      )}
      {i.storniert < i.zeilen && (
        <Rueckfrage
          text="Import zurücknehmen"
          frage={
            i.weitere_konten > 0
              ? `Alle Umsätze dieser Datei werden storniert, auch die in ${i.weitere_konten === 1 ? "einem weiteren Konto" : `${i.weitere_konten} weiteren Konten`}. Danach kannst du sie neu einlesen.`
              : "Alle Umsätze dieses Imports werden storniert. Danach kannst du die Datei neu einlesen."
          }
          ja="Ja, zurücknehmen"
          tue={nimmZurueck}
        />
      )}
    </li>
  );
}

export function Importliste({
  konto,
  geaendert,
}: {
  konto: Konto;
  /** Ein Umsatz oder Stand ist jetzt anders. */
  geaendert: () => void;
}) {
  const [importe, setImporte] = useState<Import[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const kontoId = konto.id;
  const lade = useCallback(async () => {
    const { data, error } = await api.GET("/api/konten/bankkonten/{konto_id}/importe", {
      params: { path: { konto_id: kontoId } },
    });
    if (data) setImporte(data);
    setFehler(data ? null : fehlertext(error));
  }, [kontoId]);
  useEffect(() => void lade(), [lade]);
  if (fehler) return <Meldung art="danger">{fehler}</Meldung>;
  if (importe === null) return null;
  return (
    <section aria-labelledby="importe">
      <h3 className="kern-heading-small" id="importe">
        Bisher eingelesen
      </h3>
      {importe.length === 0 ? (
        <p className="kern-body">Noch kein Auszug in diesem Konto.</p>
      ) : (
        <ul className="fm-eintraege">
          {importe.map((i) => (
            <Importzeile
              key={i.id}
              i={i}
              konto={konto}
              geaendert={() => {
                geaendert();
                void lade();
              }}
            />
          ))}
        </ul>
      )}
    </section>
  );
}
