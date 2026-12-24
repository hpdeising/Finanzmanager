// SPDX-License-Identifier: AGPL-3.0-or-later
// Texte zu Posten und Vorschau der Liquidität (Fachkonzept E-69).
import type { Schemas } from "../../kern/api/client";

export type Posten = Schemas["PostenAusgabe"];
export type Postenvorschlag = Schemas["PostenvorschlagAusgabe"];
export type Richtung = Schemas["Postenrichtung"];
export type Vorschau = Schemas["VorschauAusgabe"];
export type Zusatz = Schemas["ZusatzEingabe"];

export const OHNE_NAMEN = "Bezeichnung nicht lesbar";
export const RICHTUNG: Record<Richtung, string> = { ausgabe: "Ausgabe", einnahme: "Einnahme" };
