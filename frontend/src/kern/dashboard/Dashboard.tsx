// SPDX-License-Identifier: AGPL-3.0-or-later
// Übersicht der ganzen Finanzverwaltung (Fachkonzept Kap. 10): zeigt die beim Kern angemeldeten
// Widgets, geordnet allein nach dem Bereich, den jedes Widget anmeldet. Links stehen Aufgaben und
// breite Tabellen, rechts die Lage, je Modul eine Gruppe und zuletzt das System. Der Rahmen kennt
// kein Modul; ein neues Modul erscheint durch seine Anmeldung. Jedes Widget fragt seine Daten
// selbst ab.
// Damit beim Laden nichts springt, wächst jede Spalte von oben nach unten: Unter einem Widget, das
// noch lädt (WidgetLaedt), erscheint das nächste erst, wenn sein Inhalt da ist.
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { api, fehlertext, type Schemas } from "../api/client";
import { Meldung } from "../Meldung";
import { LadeKontext } from "./bausteine";
import { widgetKomponente } from "./register";

type Widget = Schemas["WidgetAusgabe"];
type Bereich = Widget["bereich"];

/** Bereiche je Spalte in ihrer Reihenfolge; schmal steht die linke Spalte über der rechten. */
const LINKS: readonly Bereich[] = ["aufgaben", "tabelle"];
const RECHTS: readonly Bereich[] = ["lage", "modul", "system"];

/** Danach erscheint alles, auch wenn ein Widget noch lädt, in Millisekunden. */
export const WARTEN_HOECHSTENS = 10_000;

/** Eine Karte der Übersicht: ein einzelnes Widget oder die Gruppe eines Moduls. */
type Karte = { schluessel: string; bereich: Bereich; gruppe: string | null; widgets: Widget[] };

/** Karten einer Spalte: nach Bereich, darin in der Reihenfolge des Registers. */
function karten(widgets: Widget[], bereiche: readonly Bereich[]): Karte[] {
  const ergebnis: Karte[] = [];
  for (const bereich of bereiche) {
    for (const widget of widgets.filter((w) => w.bereich === bereich)) {
      const modul = widget.kennung.split(".")[0] ?? widget.kennung;
      const gruppe =
        bereich === "modul"
          ? ergebnis.find((k) => k.bereich === bereich && k.schluessel === modul)
          : undefined;
      if (gruppe) {
        gruppe.widgets.push(widget);
      } else if (bereich === "modul") {
        const name = widget.modulname ?? widget.titel;
        ergebnis.push({ schluessel: modul, bereich, gruppe: name, widgets: [widget] });
      } else {
        ergebnis.push({ schluessel: widget.kennung, bereich, gruppe: null, widgets: [widget] });
      }
    }
  }
  return ergebnis;
}

export function Dashboard() {
  const [widgets, setWidgets] = useState<Widget[] | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [ladend, setLadend] = useState<ReadonlySet<string>>(new Set());
  const [gewartet, setGewartet] = useState(false);

  useEffect(() => {
    void api.GET("/api/dashboard").then(({ data, error }) => {
      if (error) {
        setFehler(fehlertext(error));
      } else {
        setWidgets(data);
      }
    });
    const zeitgeber = setTimeout(() => setGewartet(true), WARTEN_HOECHSTENS);
    return () => clearTimeout(zeitgeber);
  }, []);

  const melde = useCallback((kennung: string, laedt: boolean) => {
    setLadend((alt) => {
      const neu = new Set(alt);
      if (laedt) {
        neu.add(kennung);
      } else {
        neu.delete(kennung);
      }
      return neu;
    });
  }, []);

  const laedt = (widget: Widget) => !gewartet && ladend.has(widget.kennung);

  /** Die Karten einer Spalte; was unter einem ladenden Widget steht, wartet unsichtbar. */
  function spalte(inhalt: Karte[]): ReactNode {
    let wartet = false;
    return inhalt.map((karte) => {
      const klasse = `fm-widget${wartet ? " fm-wartet" : ""}`;
      const teile = karte.widgets.map((widget) => {
        const teil = { widget, wartet };
        wartet ||= laedt(widget);
        return teil;
      });
      if (karte.gruppe === null) {
        return teile.map(({ widget }) => (
          <Einzelwidget key={widget.kennung} widget={widget} klasse={klasse} melde={melde} />
        ));
      }
      const id = `gruppe-${karte.schluessel}`;
      return (
        <section
          key={id}
          className={`${klasse} fm-widget--gruppe`}
          data-bereich={karte.bereich}
          aria-labelledby={id}
        >
          <h2 className="kern-heading-medium" id={id}>
            {karte.gruppe}
          </h2>
          {teile.map(({ widget, wartet: verdeckt }) => (
            <Einzelwidget
              key={widget.kennung}
              widget={widget}
              klasse={`fm-widget__abschnitt${verdeckt ? " fm-wartet" : ""}`}
              melde={melde}
              inGruppe
            />
          ))}
        </section>
      );
    });
  }

  const links = karten(widgets ?? [], LINKS);
  const rechts = karten(widgets ?? [], RECHTS);
  const linksLaedt = links.some((karte) => karte.widgets.some(laedt));
  return (
    <section className="kern-stack fm-uebersicht">
      <h1 className="kern-heading-large">Übersicht</h1>
      {fehler && <Meldung art="danger">{fehler}</Meldung>}
      {widgets === null && !fehler && <p className="kern-body">Lädt …</p>}
      {widgets !== null && (
        <div
          className={`fm-uebersicht__spalten${
            links.length > 0 && rechts.length > 0 ? " fm-uebersicht__spalten--zwei" : ""
          }`}
        >
          {links.length > 0 && (
            <div
              className={`fm-uebersicht__spalte fm-uebersicht__links${linksLaedt ? " fm-laedt" : ""}`}
            >
              {spalte(links)}
            </div>
          )}
          {rechts.length > 0 && (
            <div className="fm-uebersicht__spalte fm-uebersicht__rechts">{spalte(rechts)}</div>
          )}
        </div>
      )}
    </section>
  );
}

/** Ein Widget mit Überschrift: als eigene Karte oder als Abschnitt in der Gruppe eines Moduls. */
function Einzelwidget({
  widget,
  klasse,
  melde,
  inGruppe = false,
}: {
  widget: Widget;
  klasse: string;
  melde: (kennung: string, laedt: boolean) => void;
  inGruppe?: boolean;
}) {
  const { kennung, titel, pfad, bereich } = widget;
  const Komponente = widgetKomponente(kennung);
  const id = `widget-${kennung.replace(".", "-")}`;
  const Titel = inGruppe ? "h3" : "h2";
  const meldeEigenes = useCallback((laedt: boolean) => melde(kennung, laedt), [melde, kennung]);
  return (
    <section
      className={klasse}
      data-bereich={inGruppe ? undefined : bereich}
      aria-labelledby={id}
    >
      <Titel className={inGruppe ? "kern-heading-small" : "kern-heading-medium"} id={id}>
        {titel}
      </Titel>
      <LadeKontext value={meldeEigenes}>
        {Komponente ? (
          <Komponente titel={titel} pfad={pfad} />
        ) : (
          <p className="kern-body">Für dieses Widget fehlt die Anzeige.</p>
        )}
      </LadeKontext>
    </section>
  );
}
