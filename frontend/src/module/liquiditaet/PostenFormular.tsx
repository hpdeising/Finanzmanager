// SPDX-License-Identifier: AGPL-3.0-or-later
// Eine regelmäßige oder einmalige Einnahme oder Ausgabe erfassen und ändern (Fachkonzept E-69).
import { useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { Absenden, Textfeld } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import { Rueckfrage } from "../../kern/Rueckfrage";
import type { Posten, Zusatz } from "./texte";
import { useZahlung, Zahlungsfelder } from "./Zahlungsfelder";

const BEZEICHNUNG_LAENGE = 200;

export function PostenFormular({
  posten = null,
  vorlage = null,
  fertig,
}: {
  posten?: Posten | null;
  /** Vorbelegung eines neuen Postens, etwa aus „Was wäre, wenn“ oder aus den Umsätzen. */
  vorlage?: (Zusatz & { bezeichnung?: string }) | null;
  fertig: () => void;
}) {
  const [bezeichnung, setBezeichnung] = useState(posten?.bezeichnung ?? vorlage?.bezeichnung ?? "");
  const [fehler, setFehler] = useState<string | null>(null);
  const zahlung = useZahlung(posten ?? vorlage);
  const abschluss = (error: unknown) => (error ? setFehler(fehlertext(error)) : fertig());

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const angaben = zahlung.lies();
    if (typeof angaben === "string") {
      setFehler(angaben);
      return;
    }
    const body = { ...angaben, bezeichnung };
    const { error } = posten
      ? await api.PUT("/api/liquiditaet/posten/{posten_id}", {
          params: { path: { posten_id: posten.id } },
          body,
        })
      : await api.POST("/api/liquiditaet/posten", { body });
    abschluss(error);
  }
  async function loesche(id: string) {
    const { error } = await api.DELETE("/api/liquiditaet/posten/{posten_id}", {
      params: { path: { posten_id: id } },
    });
    abschluss(error);
  }
  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Posten">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Textfeld
        id="p-bezeichnung"
        label="Bezeichnung"
        hinweis="Etwa Miete, Lohn oder Versicherung."
        wert={bezeichnung}
        setWert={setBezeichnung}
        maxLength={BEZEICHNUNG_LAENGE}
      />
      <Zahlungsfelder id="p" felder={zahlung.felder} />
      <Absenden>Speichern</Absenden>
      {posten && (
        <Rueckfrage
          text="Löschen"
          frage="Der Posten verschwindet aus der Vorschau, auch rückwirkend."
          ja="Ja, löschen"
          tue={() => loesche(posten.id)}
        />
      )}
    </form>
  );
}
