// SPDX-License-Identifier: AGPL-3.0-or-later
// Erfundene Konten und Umsätze für die Tests der Kontenseiten.
import type { Kategorie, Konto, Umsatz } from "./texte";

export const GIRO: Konto = {
  id: "11111111-1111-4111-8111-111111111111",
  art: "giro",
  name: "Alltag",
  bank: "Musterbank",
  iban: "DE02120300000000202051",
  nicht_lesbar: false,
  eigen: true,
  bekannter_stand: "100.00",
  bekannt_am: "2025-12-31",
  bekannt_offen: false,
  anfangsbestand: "100.00",
  anfang_am: "2026-01-01",
  sichtbar: false,
  geschlossen_am: null,
  stand: "-12.50",
  waehrung: "EUR",
  umrechnung: null,
  moegliche_dubletten: 1,
  letzter_umsatz_am: "2026-02-03",
};

export const FREMD: Konto = {
  ...GIRO,
  id: "22222222-2222-4222-8222-222222222222",
  art: "sparen",
  name: "Urlaub",
  bank: null,
  iban: null,
  eigen: false,
  sichtbar: true,
  stand: "300.00",
  moegliche_dubletten: 0,
};

export const EINKAUF = {
  id: "33333333-3333-4333-8333-333333333333",
  bankkonto_id: GIRO.id,
  buchungstag: "2026-02-03",
  valuta: null,
  betrag: "-12.50",
  waehrung: "EUR",
  umrechnung: null,
  gegenueber: "Beispielmarkt",
  gegen_iban: null,
  verwendungszweck: "Einkauf 4711",
  notiz: null,
  nicht_lesbar: false,
  herkunft: "import",
  stand: "gebucht",
  eigen: true,
  kategorien: [],
  vorschlag: null,
  zuordnung: null,
} as unknown as Umsatz;

export const DOPPELT: Umsatz = {
  ...EINKAUF,
  id: "44444444-4444-4444-8444-444444444444",
  stand: "moegliche_dublette",
};

export const STROM: Kategorie = {
  id: "66666666-6666-4666-8666-666666666661",
  name: "Strom",
  nicht_lesbar: false,
  richtung: "ausgabe",
  ausgeblendet: false,
  benutzt: false,
};

export const MIETE: Kategorie = {
  ...STROM,
  id: "66666666-6666-4666-8666-666666666662",
  name: "Wohnen",
  benutzt: true,
};
