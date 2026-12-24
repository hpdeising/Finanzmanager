// SPDX-License-Identifier: AGPL-3.0-or-later
// Kategorien eines Umsatzes wählen oder aufteilen (Fachkonzept E-68). Die Kategorie ist eine
// Angabe am Umsatz; sie ändert keine Buchung.
import { useState, type FormEvent } from "react";

import { api, fehlertext } from "../../kern/api/client";
import { Absenden, Knopf } from "../../kern/formular";
import { betragZurEingabe, ohneVorzeichen } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { Aufteilung, geprueft, type Teil } from "./Aufteilung";
import { NICHT_LESBAR, richtungVon, type Kategorie, type Umsatz } from "./texte";

export async function setzeKategorien(umsatz: Umsatz, teile: { ziel: string; betrag: string }[]) {
  const minus = umsatz.betrag.startsWith("-") ? "-" : "";
  const { error } = await api.PUT("/api/konten/umsaetze/{umsatz_id}/kategorien", {
    params: { path: { umsatz_id: umsatz.id } },
    body: { teile: teile.map((t) => ({ kategorie_id: t.ziel, betrag: `${minus}${t.betrag}` })) },
  });
  return error ? fehlertext(error) : null;
}

export function KategorieWahl({
  umsatz,
  kategorien,
  fertig,
}: {
  umsatz: Umsatz;
  kategorien: Kategorie[];
  fertig: () => void;
}) {
  const gesamt = ohneVorzeichen(umsatz.betrag);
  const benutzt = umsatz.kategorien.map((k) => k.kategorie_id);
  const [teile, setTeile] = useState<Teil[]>(() =>
    umsatz.kategorien.length > 0
      ? umsatz.kategorien.map((k) => ({
          ziel: k.kategorie_id,
          betrag: betragZurEingabe(ohneVorzeichen(k.betrag)),
        }))
      : [{ ziel: umsatz.vorschlag?.kategorie_id ?? "", betrag: "" }],
  );
  const [fehler, setFehler] = useState<string | null>(null);
  const werte = kategorien
    .filter((k) => k.richtung === richtungVon(umsatz))
    .filter((k) => !k.ausgeblendet || benutzt.includes(k.id))
    .map((k) => [k.id, k.name ?? NICHT_LESBAR] as const);

  async function speichere(neu: { ziel: string; betrag: string }[]) {
    const grund = await setzeKategorien(umsatz, neu);
    if (grund) setFehler(grund);
    else fertig();
  }
  function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const neu = geprueft(teile, gesamt);
    if (typeof neu === "string") setFehler(neu);
    else void speichere(neu);
  }

  return (
    <form className="kern-stack" onSubmit={absenden} aria-label="Kategorie">
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      <Aufteilung
        id="kat"
        label="Kategorie"
        werte={werte}
        gesamt={gesamt}
        teile={teile}
        setTeile={setTeile}
      />
      <Absenden>Speichern</Absenden>
      {benutzt.length > 0 && (
        <div>
          <Knopf onClick={() => void speichere([])}>Ohne Kategorie</Knopf>
        </div>
      )}
    </form>
  );
}
