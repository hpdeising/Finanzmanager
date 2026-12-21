// SPDX-License-Identifier: AGPL-3.0-or-later
// Übernahme mit Stand (Fachkonzept E-65): Eine Akte, die mit ihrem Stand übernommen wurde, trägt
// das Merkmal „Stand übernommen“. Die Seite zeigt, was ihr noch fehlt, und bietet an, sie als
// vollständig zu markieren; das ist ein Ereignis, nichts wird überschrieben. Eine Nebenforderung,
// die nur als Summe vorliegt, wird hier in Kosten und Zinsen aufgeteilt: Das Programm storniert
// den Bestandteil und bucht die Teile neu; bestehende Buchungen bleiben unverändert.
import { useState, type FormEvent } from "react";

import { api, fehlertext, type Schemas } from "../../kern/api/client";
import { betragAusEingabe, formatiereBetrag } from "../../kern/geld";
import { Meldung } from "../../kern/Meldung";
import { BESTANDTEILART, EREIGNISTYP, FEHLANGABE, TITELART } from "./texte";

type Detail = Schemas["AkteSeite"];

/** Die Arten, in die eine Nebenforderung aufgeteilt wird: Kosten und Zinsen. */
export const TEILARTEN = [
  "zinsen",
  "kosten_vorgerichtlich",
  "kosten_verfahren",
  "kosten_vollstreckung",
] as const;
type Teilart = (typeof TEILARTEN)[number];

/** Worauf sich eine fehlende Angabe bezieht, als kurzer Text; sonst leer. */
export function bezugText(f: Schemas["FehlendeAngabeAusgabe"], akte: Detail): string {
  if (f.bestandteil !== null) {
    const teil = akte.bestandteile.find((t) => t.kennung === f.bestandteil);
    if (teil === undefined) {
      return f.bestandteil;
    }
    const art = BESTANDTEILART[teil.art];
    return teil.kennung !== teil.art ? `${art} „${teil.kennung}“` : art;
  }
  if (f.titel_id !== null) {
    const titel = akte.titel.find((t) => t.id === f.titel_id);
    return titel ? TITELART[titel.art] : "";
  }
  if (f.ereignis_id !== null) {
    const ereignis = akte.ereignisse.find((e) => e.id === f.ereignis_id);
    return ereignis ? EREIGNISTYP[ereignis.typ] : "";
  }
  return "";
}

/** Wo im Reiter „Forderung“ eine fehlende Angabe ergänzt wird. */
const FEHLT_BEI: Record<Schemas["Fehlangabe"], string> = {
  aufteilung: "bestandteile",
  zinsregel: "bestandteile",
  entstehung: "bestandteile",
  faelligkeit: "bestandteile",
  titel_stelle: "titel",
  titel_aktenzeichen: "titel",
  zustellung: "titel",
};

/**
 * Was einer mit Stand übernommenen Akte fehlt, berechnet vom Programm (E-65), dazu der Hinweis,
 * Zahlungen aus dem Schriftverkehr nachzutragen, und die Aktion „Als vollständig markieren“.
 */
export function FehlendeAngaben({
  akte,
  bearbeiten,
  fertig,
}: {
  akte: Detail;
  bearbeiten: boolean;
  fertig: () => void;
}) {
  const [fehler, setFehler] = useState<string | null>(null);
  const fehlend = akte.fehlende_angaben ?? [];

  async function vollstaendig() {
    const { error } = await api.POST("/api/verbindlichkeiten/akten/{akte_id}/vollstaendig", {
      params: { path: { akte_id: akte.id } },
    });
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    fertig();
  }

  return (
    <section aria-labelledby="was-fehlt" className="kern-stack fm-f-fehlt">
      <h2 className="kern-heading-medium" id="was-fehlt">
        Was fehlt
      </h2>
      <p className="fm-klein fm-leise">
        Diese Akte wurde mit ihrem Stand übernommen. Ergänze, was fehlt, und trage Zahlungen aus dem
        Schriftverkehr nach. Bis die Akte als vollständig markiert ist, lässt sie sich nicht
        festschreiben.
      </p>
      {fehlend.length > 0 ? (
        <ul className="fm-pruefliste">
          {fehlend.map((f, i) => {
            // Bei der Aufteilung sagt die Angabe schon, worum es geht.
            const bezug = f.angabe === "aufteilung" ? "" : bezugText(f, akte);
            const text = FEHLANGABE[f.angabe] + (bezug ? ` (${bezug})` : "");
            return (
              <li key={i}>
                <span className="fm-neben fm-neben--eng fm-pruefliste__text">
                  <span className="fm-kreis" aria-hidden="true" />
                  <span>{text}</span>
                </span>
                {bearbeiten && (
                  <a
                    className="kern-link fm-klein"
                    href={`#/akten/${akte.id}/forderung?ziel=${FEHLT_BEI[f.angabe]}`}
                  >
                    Ergänzen<span className="kern-sr-only">: {text}</span>
                  </a>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="kern-body">Das Programm findet keine fehlende Angabe mehr.</p>
      )}
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {bearbeiten && (
        <div>
          <button
            type="button"
            className="kern-btn kern-btn--secondary"
            onClick={() => void vollstaendig()}
          >
            <span className="kern-label">Als vollständig markieren</span>
          </button>
        </div>
      )}
    </section>
  );
}

type Teil = {
  kennung: string;
  art: Teilart;
  betrag: string;
  entstanden: string;
  faellig: string;
};

function leererTeil(art: Teilart): Teil {
  return { kennung: art, art, betrag: "", entstanden: "", faellig: "" };
}

/**
 * Aufteilung einer nicht aufgeteilten Nebenforderung in Kosten und Zinsen (E-65). Die Summe der
 * Teile muss dem Betrag der Nebenforderung gleichen; das prüft der Server.
 */
export function Aufteilung({
  akteId,
  nebenforderung,
  fertig,
}: {
  akteId: string;
  nebenforderung: Schemas["BestandteilAusgabe"];
  fertig: () => void;
}) {
  const [offen, setOffen] = useState(false);
  const [teile, setTeile] = useState<Teil[]>([
    leererTeil("kosten_vorgerichtlich"),
    leererTeil("zinsen"),
  ]);
  const [fehler, setFehler] = useState<string | null>(null);
  const praefix = `aufteilung-${nebenforderung.kennung}`;

  function aendere(index: number, aenderung: Partial<Teil>) {
    setTeile((alt) => alt.map((t, i) => (i === index ? { ...t, ...aenderung } : t)));
  }

  async function absenden(ereignis: FormEvent) {
    ereignis.preventDefault();
    const eingaben: Schemas["BestandteilEingabe"][] = [];
    for (const t of teile) {
      const betrag = betragAusEingabe(t.betrag);
      if (betrag === null) {
        setFehler("Ein Betrag ist ungültig, etwa 1.234,56.");
        return;
      }
      eingaben.push({
        kennung: t.kennung,
        art: t.art,
        betrag,
        entstanden_am: t.entstanden || null,
        faellig_am: t.faellig || null,
        zinsregeln: [],
      });
    }
    const { error } = await api.POST(
      "/api/verbindlichkeiten/akten/{akte_id}/nebenforderung-aufteilung",
      {
        params: { path: { akte_id: akteId } },
        body: { kennung: nebenforderung.kennung, teile: eingaben },
      },
    );
    if (error) {
      setFehler(fehlertext(error));
      return;
    }
    setFehler(null);
    setOffen(false);
    fertig();
  }

  if (!offen) {
    return (
      <button
        type="button"
        className="kern-btn kern-btn--tertiary kern-btn--small"
        onClick={() => setOffen(true)}
      >
        <span className="kern-label">Nebenforderung aufteilen</span>
      </button>
    );
  }
  return (
    <form
      onSubmit={(e) => void absenden(e)}
      className="kern-stack"
      aria-label="Nebenforderung aufteilen"
    >
      <p className="kern-body">
        Die Teile müssen zusammen {formatiereBetrag(nebenforderung.betrag)} ergeben. Die
        Nebenforderung wird storniert, die Teile werden neu gebucht.
      </p>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {teile.map((t, i) => (
        <fieldset key={i} className="kern-fieldset">
          <legend className="kern-label">Teil {i + 1}</legend>
          <div className="kern-fieldset__body fm-formular">
            <div className="kern-form-input">
              <label className="kern-label" htmlFor={`${praefix}-art-${i}`}>
                Art
              </label>
              <div className="kern-form-input__select-wrapper">
                <select
                  id={`${praefix}-art-${i}`}
                  className="kern-form-input__select"
                  value={t.art}
                  onChange={(e) => {
                    const art = e.target.value as Teilart;
                    aendere(i, {
                      art,
                      kennung: t.kennung === t.art ? art : t.kennung,
                    });
                  }}
                >
                  {TEILARTEN.map((art) => (
                    <option key={art} value={art}>
                      {BESTANDTEILART[art]}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <div className="kern-form-input">
              <label className="kern-label" htmlFor={`${praefix}-kennung-${i}`}>
                Kennung
              </label>
              <input
                id={`${praefix}-kennung-${i}`}
                className="kern-form-input__input"
                required
                value={t.kennung}
                onChange={(e) => aendere(i, { kennung: e.target.value })}
              />
            </div>
            <div className="kern-form-input">
              <label className="kern-label" htmlFor={`${praefix}-betrag-${i}`}>
                Betrag in Euro
              </label>
              <input
                id={`${praefix}-betrag-${i}`}
                className="kern-form-input__input"
                inputMode="decimal"
                required
                value={t.betrag}
                onChange={(e) => aendere(i, { betrag: e.target.value })}
              />
            </div>
            <div className="kern-form-input">
              <label className="kern-label" htmlFor={`${praefix}-entstanden-${i}`}>
                Entstanden am <span className="kern-label__optional">(optional)</span>
              </label>
              <input
                id={`${praefix}-entstanden-${i}`}
                type="date"
                className="kern-form-input__input"
                value={t.entstanden}
                onChange={(e) => aendere(i, { entstanden: e.target.value })}
              />
            </div>
            <div className="kern-form-input">
              <label className="kern-label" htmlFor={`${praefix}-faellig-${i}`}>
                Fällig am <span className="kern-label__optional">(optional)</span>
              </label>
              <input
                id={`${praefix}-faellig-${i}`}
                type="date"
                className="kern-form-input__input"
                value={t.faellig}
                onChange={(e) => aendere(i, { faellig: e.target.value })}
              />
            </div>
          </div>
          {teile.length > 1 && (
            <button
              type="button"
              className="kern-btn kern-btn--tertiary kern-btn--small"
              onClick={() => setTeile((alt) => alt.filter((_, j) => j !== i))}
            >
              <span className="kern-label">Teil entfernen</span>
            </button>
          )}
        </fieldset>
      ))}
      <div className="fm-formular__absenden">
        <button
          type="button"
          className="kern-btn kern-btn--secondary"
          onClick={() => setTeile((alt) => [...alt, leererTeil("kosten_verfahren")])}
        >
          <span className="kern-label">Teil hinzufügen</span>
        </button>
        <button type="submit" className="kern-btn kern-btn--primary">
          <span className="kern-label">Aufteilen</span>
        </button>
        <button
          type="button"
          className="kern-btn kern-btn--tertiary"
          onClick={() => setOffen(false)}
        >
          <span className="kern-label">Abbrechen</span>
        </button>
      </div>
    </form>
  );
}
