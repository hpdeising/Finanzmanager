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
  hat_vorgang: true,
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

const prozent = (genau: string, anzeige: string) => ({ genau, anzeige });
const NICHTS = { angekommen: "0.00", davor: "0.00" };
const MAI_EINMAL = { angekommen: "6.00", davor: "8.00" };
const JE_MONAT = Array.from({ length: 12 }, (_, i) => (i === 4 ? MAI_EINMAL : NICHTS));

/** Auswertung zu `DEPOT` (Fachkonzept E-82), ohne Ziel und ohne Grenze. */
export const AUSWERTUNG = {
  stichtag: DEPOT.stichtag,
  beginn: "2024-07-01",
  erster_vorgang: "2025-01-02",
  zeilen: [
    {
      wertpapier_id: PAPIER.id,
      anteil: prozent("100", "100"),
      gewinn_prozent: prozent("23.45333333", "23.5"),
      schnitt: "10.00",
      ausschuettungen: MAI_EINMAL,
      ertrag_kurswert: {
        angekommen: prozent("6.48018144", "6.5"),
        davor: prozent("8.64024193", "8.6"),
      },
      ertrag_einstand: { angekommen: prozent("8", "8"), davor: prozent("10.66666667", "10.7") },
      zusammen: { angekommen: "23.59", davor: "25.59" },
      ueber_grenze: false,
      kurse: [
        [{ tag: "2024-08-01", kurs: "10" }],
        [
          { tag: "2025-05-20", kurs: "12" },
          { tag: "2025-06-02", kurs: "12.345" },
        ],
      ],
    },
    {
      wertpapier_id: ANLEIHE.id,
      anteil: null,
      gewinn_prozent: null,
      schnitt: null,
      ausschuettungen: NICHTS,
      ertrag_kurswert: null,
      ertrag_einstand: null,
      zusammen: null,
      ueber_grenze: false,
      kurse: [],
    },
  ],
  summe: {
    kurswert: "92.59",
    anteil: prozent("100", "100"),
    einstand: "75.00",
    gewinn: "17.59",
    gewinn_prozent: prozent("23.45333333", "23.5"),
    ausschuettungen: MAI_EINMAL,
  },
  groesstes: PAPIER.id,
  ausschuettungen: MAI_EINMAL,
  im_monat: { angekommen: "0.50", davor: "0.67" },
  im_monat_vorjahr: null,
  nicht_mehr: { anzahl: 0, ausschuettungen: NICHTS },
  jahre: [{ jahr: 2025, monate: JE_MONAT, monate_rund: JE_MONAT, summe: MAI_EINMAL }],
  ziel: null,
  ziel_angekommen: null,
  ziel_davor: null,
  grenze: null,
  ueber_grenze: 0,
  aeltere_kurse_fehlen: false,
};
