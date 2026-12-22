// SPDX-License-Identifier: AGPL-3.0-or-later
// Bausteine für die Widgets der Übersicht (Fachkonzept Kap. 10). Module verwenden sie, damit ein
// leeres Widget flach bleibt und beim Laden nichts springt.
import { createContext, useContext, useLayoutEffect, type ReactNode } from "react";

/** Danach erscheint alles in der Übersicht, auch wenn ein Widget oder der Stand der Sicherung noch
 *  fehlt, in Millisekunden. */
export const WARTEN_HOECHSTENS = 10_000;

/** Meldet dem Rahmen, ob das Widget noch lädt; außerhalb der Übersicht ohne Wirkung. */
export const LadeKontext = createContext<(laedt: boolean) => void>(() => undefined);

/**
 * Der einzige Inhalt eines Widgets ist ein Satz, etwa „Keine anstehenden Fristen.“: Er steht in
 * einer Zeile mit dem Titel (schicht.css, .fm-widget__satz).
 */
export function WidgetSatz({ children }: { children: ReactNode }) {
  return <p className="kern-body fm-widget__satz">{children}</p>;
}

/** Solange ein Widget lädt; was in der Spalte darunter steht, wartet so lange. */
export function WidgetLaedt() {
  const melde = useContext(LadeKontext);
  // Vor dem Zeichnen, damit nichts erst aufblitzt und dann verschwindet.
  useLayoutEffect(() => {
    melde(true);
    return () => melde(false);
  }, [melde]);
  return <WidgetSatz>Lädt …</WidgetSatz>;
}

/**
 * Titel einer Tabelle in der Übersicht. Die Überschrift des Widgets sagt schon, worum es geht:
 * ``titel`` ist deshalb nur für Screenreader, zu sehen ist allein die ``erklaerung``, klein und
 * leise.
 */
export function Tabellentitel({
  titel,
  erklaerung,
}: {
  titel?: string | undefined;
  erklaerung?: string | undefined;
}) {
  if (erklaerung === undefined) {
    return <caption className="kern-sr-only">{titel}</caption>;
  }
  return (
    <caption className="fm-nebenangabe fm-tabellentitel">
      {titel && <span className="kern-sr-only">{titel} </span>}
      <span className="fm-tabellentitel__erklaerung">{erklaerung}</span>
    </caption>
  );
}
