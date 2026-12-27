// SPDX-License-Identifier: AGPL-3.0-or-later
// Erfundenes Depot für die Tests der Oberfläche; das Länderkürzel ZZ ist nicht vergeben.
export const ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd";
export const PAPIER = {
  id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  isin: "ZZ00TESTWLT0",
  name: "Welt-Fonds",
  art: "etf",
  nicht_lesbar: false,
  kurs: {
    id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    tag: "2025-06-02",
    kurs: "12.345",
    herkunft: null,
    abweichend: null,
    sprung: false,
    vorlaeufig: false,
    umrechnung: null,
  },
};
export const ANLEIHE = {
  ...PAPIER,
  id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
  isin: "ZZ00TESTANL9",
  name: "Musteranleihe",
  art: "anleihe",
  kurs: null,
};
export const KURZ = {
  id: ID,
  name: "Altersvorsorge",
  bank: "Musterbank",
  nicht_lesbar: false,
  geschlossen_am: null,
  kurswert: "92.59",
  wertpapiere: 2,
  ohne_kurs: 1,
};
const POSTEN = {
  vorgang_id: "11111111-1111-4111-8111-111111111111",
  angeschafft_am: "2025-01-02",
  stueck: "7.5",
  einstand: "75.00",
};
const VORGANG = {
  id: POSTEN.vorgang_id,
  art: "kauf",
  tag: "2025-01-02",
  wertpapier_id: PAPIER.id,
  stueck: "10",
  betrag: "98.50",
  gebuehr: "1.50",
  steuer: "0.00",
  neu: null,
  alt: null,
  einstand: null,
  angeschafft_am: null,
  fremdwaehrung: null,
  umrechnungskurs: null,
  notiz: "gespart",
  nicht_lesbar: false,
  geldfluss: "-100.00",
  storniert: false,
};
const MAI = {
  beginn: "2025-05-01",
  betrag: "8.00",
  gebuehr: "0.00",
  steuer: "2.00",
  netto: "6.00",
};
export const DEPOT = {
  ...KURZ,
  stichtag: "2025-06-30",
  positionen: [
    {
      wertpapier_id: PAPIER.id,
      stueck: "7.5",
      stueck_ohne_einstand: "0",
      einstand: "75.00",
      kurswert: "92.59",
      kurs_vor_teilung: null,
      gewinn: "17.59",
      posten: [POSTEN],
    },
    {
      wertpapier_id: ANLEIHE.id,
      stueck: "1000",
      stueck_ohne_einstand: "1000",
      einstand: null,
      kurswert: null,
      kurs_vor_teilung: null,
      gewinn: null,
      posten: [{ ...POSTEN, vorgang_id: ANLEIHE.id, stueck: "1000", einstand: null }],
    },
  ],
  abgaenge: [
    {
      vorgang_id: "22222222-2222-4222-8222-222222222222",
      wertpapier_id: PAPIER.id,
      art: "verkauf",
      tag: "2025-03-04",
      stueck: "2.5",
      erloes: "20.00",
      einstand: "25.00",
      gewinn: "-5.00",
      verbrauch: [{ ...POSTEN, stueck: "2.5", einstand: "25.00" }],
    },
  ],
  ausschuettungen: [MAI],
  ausschuettungen_je_jahr: [{ ...MAI, beginn: "2025-01-01" }],
  vorgaenge: [
    VORGANG,
    { ...VORGANG, id: "33333333-3333-4333-8333-333333333333", notiz: null, storniert: true },
  ],
  sparplaene: [
    {
      id: "44444444-4444-4444-8444-444444444444",
      wertpapier_id: PAPIER.id,
      betrag: "25.00",
      rhythmus: "monatlich",
      beginn: "2025-02-01",
      ende: null,
    },
  ],
};
