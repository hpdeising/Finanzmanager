// SPDX-License-Identifier: AGPL-3.0-or-later
// Einen Umsatz von Hand erfassen oder korrigieren (Fachkonzept Kap. 4.3, E-68). Eine Korrektur
// storniert den alten Umsatz und legt einen neuen an.
import { useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { heute } from "../../kern/datum";
import { Absenden, Auswahl, Mehrzeilig, Textfeld } from "../../kern/formular";
import { betragAusEingabe, betragZurEingabe } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { kontoname, NOTIZ_LAENGE, type Konto, type Umsatz } from "./texte";

const RICHTUNG = [
  ["ausgabe", "Ausgabe"],
  ["einnahme", "Einnahme"],
] as const;

export function UmsatzFormular({
  konten,
  kontoId,
  umsatz = null,
  fertig,
}: {
  /** Konten zur Wahl; bei einer Korrektur ohne Bedeutung. */
  konten: Konto[];
  kontoId: string;
  umsatz?: Umsatz | null;
  fertig: () => void;
}) {
  const [konto, setKonto] = useState(kontoId || (konten[0]?.id ?? ""));
  const [richtung, setRichtung] = useState<"ausgabe" | "einnahme">(
    umsatz && !umsatz.betrag.startsWith("-") ? "einnahme" : "ausgabe",
  );
  const [betrag, setBetrag] = useState(
    umsatz ? betragZurEingabe(umsatz.betrag.replace("-", "")) : "",
  );
  const [tag, setTag] = useState(umsatz?.buchungstag ?? heute());
  const [gegenueber, setGegenueber] = useState(umsatz?.gegenueber ?? "");
  const [zweck, setZweck] = useState(umsatz?.verwendungszweck ?? "");
  const [notiz, setNotiz] = useState(umsatz?.notiz ?? "");
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const text = betragAusEingabe(betrag);
    if (text === null) {
      setFehler(
        "Der Betrag ist ungültig, etwa 12,50. Ob er abgeht, sagt die Richtung.",
      );
      return;
    }
    const body = {
      buchungstag: tag,
      betrag: richtung === "ausgabe" ? `-${text}` : text,
      gegenueber: gegenueber.trim() || null,
      gegen_iban: umsatz?.gegen_iban ?? null,
      verwendungszweck: zweck.trim() || null,
      notiz: notiz.trim() || null,
    };
    setLaeuft(true);
    const { error } = umsatz
      ? await api.POST("/api/konten/umsaetze/{umsatz_id}/korrektur", {
          params: { path: { umsatz_id: umsatz.id } },
          body,
        })
      : await api.POST("/api/konten/bankkonten/{konto_id}/umsaetze", {
          params: { path: { konto_id: konto } },
          body,
        });
    setLaeuft(false);
    if (error) setFehler(fehlertext(error));
    else fertig();
  }

  return (
    <form
      className="kern-stack"
      onSubmit={(e) => void absenden(e)}
      aria-label={umsatz ? "Umsatz korrigieren" : "Umsatz erfassen"}
    >
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {umsatz ? (
        <p className="kern-body">
          Der bisherige Umsatz wird storniert, und ein neuer mit diesen Angaben
          entsteht.
        </p>
      ) : (
        <Auswahl
          id="u-konto"
          label="Konto"
          werte={konten.map((k) => [k.id, kontoname(k)] as const)}
          wert={konto}
          setWert={setKonto}
        />
      )}
      <Auswahl
        id="u-richtung"
        label="Richtung"
        werte={RICHTUNG}
        wert={richtung}
        setWert={setRichtung}
      />
      <Textfeld
        id="u-betrag"
        label="Betrag in Euro"
        betrag
        wert={betrag}
        setWert={setBetrag}
      />
      <Textfeld
        id="u-tag"
        label="Tag"
        type="date"
        wert={tag}
        setWert={setTag}
      />
      <Textfeld
        id="u-gegenueber"
        label="Gegenüber"
        hinweis="Wer das Geld bekommt oder von wem es kommt."
        optional
        wert={gegenueber}
        setWert={setGegenueber}
        maxLength={1000}
      />
      <Textfeld
        id="u-zweck"
        label="Verwendungszweck"
        optional
        wert={zweck}
        setWert={setZweck}
        maxLength={10_000}
      />
      <Mehrzeilig
        id="u-notiz"
        label="Notiz"
        optional
        wert={notiz}
        setWert={setNotiz}
        maxLength={NOTIZ_LAENGE}
      />
      <Absenden laeuft={laeuft}>Speichern</Absenden>
    </form>
  );
}
