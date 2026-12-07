// SPDX-License-Identifier: AGPL-3.0-or-later
// Komponenten der Dashboard-Widgets (Fachkonzept Kap. 10). Ein Modul registriert seine
// Komponenten hier; der Kern kennt kein Modul und wird für ein neues Widget nicht geändert.
import type { ComponentType } from "react";

export type WidgetEigenschaften = { titel: string; pfad: string };
export type WidgetKomponente = ComponentType<WidgetEigenschaften>;

const komponenten = new Map<string, WidgetKomponente>();

/** Komponente für ein Widget mit Kennung ``<modul>.<name>`` registrieren. */
export function registriereWidget(kennung: string, komponente: WidgetKomponente): void {
  komponenten.set(kennung, komponente);
}

export function widgetKomponente(kennung: string): WidgetKomponente | undefined {
  return komponenten.get(kennung);
}
