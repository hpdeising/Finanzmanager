// SPDX-License-Identifier: AGPL-3.0-or-later
// Regel „Gegenüber oder Zweck enthält …“ anlegen oder ändern (Fachkonzept E-68).
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { Absenden, Auswahl, Textfeld } from "../../kern/formular";
import { Meldung } from "../../kern/Meldung";
import {
  NICHT_LESBAR,
  paare,
  RICHTUNG,
  SUCHFELD,
  UMSCHICHTUNG,
  UMSCHICHTUNG_HINWEIS,
  UMSCHICHTUNG_WERT,
  type Kategorie,
} from "./texte";

type Regel = Schemas["RegelAusgabe"];

/** Höchstlänge des Suchtexts wie im Backend (Zeichen). */
const NAME_LAENGE = 200;

export function RegelFormular({
  regel,
  vorgabe,
  kategorien,
  fertig,
}: {
  regel: Regel | null;
  /** Womit eine neue Regel beginnt, etwa nach der Wahl einer Kategorie an einem Umsatz. */
  vorgabe?: Schemas["RegelEingabe"];
  kategorien: Kategorie[];
  /** Mit der ID einer neuen Regel. */
  fertig: (neu?: string) => void;
}) {
  const anfang = regel ?? vorgabe;
  const [suchtext, setSuchtext] = useState(anfang?.suchtext ?? "");
  const [suchtIn, setSuchtIn] = useState<Schemas["Suchfeld"]>(anfang?.sucht_in ?? "beides");
  const [kategorie, setKategorie] = useState(
    anfang ? (anfang.kategorie_id ?? UMSCHICHTUNG_WERT) : "",
  );
  const [fehler, setFehler] = useState<string | null>(null);
  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    if (kategorie === "") {
      setFehler("Wähle eine Kategorie.");
      return;
    }
    const body = {
      kategorie_id: kategorie === UMSCHICHTUNG_WERT ? null : kategorie,
      suchtext,
      sucht_in: suchtIn,
    };
    if (regel) {
      const { error } = await api.PUT("/api/konten/regeln/{regel_id}", {
        params: { path: { regel_id: regel.id } },
        body,
      });
      if (error) setFehler(fehlertext(error));
      else fertig();
      return;
    }
    const { data, error } = await api.POST("/api/konten/regeln", { body });
    if (error) setFehler(fehlertext(error));
    else fertig(data.id);
  }
  return (
    <form className="kern-stack" onSubmit={(e) => void absenden(e)} aria-label="Regel">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Auswahl
        id="r-feld"
        label="Suchen in"
        werte={paare(SUCHFELD)}
        wert={suchtIn}
        setWert={setSuchtIn}
      />
      <Textfeld
        id="r-text"
        label="Enthält"
        hinweis="Groß- und Kleinschreibung ist egal."
        wert={suchtext}
        setWert={setSuchtext}
        maxLength={NAME_LAENGE}
      />
      <Auswahl
        id="r-kategorie"
        label="Kategorie"
        hinweis={UMSCHICHTUNG_HINWEIS}
        leer="Bitte wählen"
        werte={[
          ...kategorien
            .filter((k) => !k.ausgeblendet || k.id === regel?.kategorie_id)
            .map((k) => [k.id, `${k.name ?? NICHT_LESBAR} (${RICHTUNG[k.richtung]})`] as const),
          [UMSCHICHTUNG_WERT, UMSCHICHTUNG] as const,
        ]}
        wert={kategorie}
        setWert={setKategorie}
      />
      <Absenden>Speichern</Absenden>
    </form>
  );
}
