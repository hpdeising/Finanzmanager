// SPDX-License-Identifier: AGPL-3.0-or-later
// Kursabruf im Depot (Fachkonzept Kap. 5.7, 11.1; E-73). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Depots } from "./Depots";
import { Kursabruf } from "./Kursabruf";
import { ANLEIHE, KURZ, PAPIER } from "./testdepot";
import { Wertpapiere } from "./Wertpapiere";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const K = "/api/depot/kursabruf";
const AUS = {
  eingeschaltet: false,
  feste_adressen: [{ quelle: "eodhd", adresse: "https://eodhd.example/api" }],
  ezb_adresse: "https://ezb.example/kurse/",
  ezb_zugestimmt: false,
  papiere: [],
  quelle: null,
  adresse: null,
  nicht_lesbar: false,
  schluessel_gespeichert: false,
  fundstellen: null,
  kann_suchen: false,
  braucht_kennung: false,
  seit: null,
  faellig: false,
  letzter: null,
};
const OFFEN = {
  wertpapier_id: PAPIER.id,
  isin: PAPIER.isin,
  name: PAPIER.name,
  anleihe: false,
  kennung: null as string | null,
  kennung_name: null as string | null,
  boersenplatz: null as string | null,
  waehrung: null as string | null,
};
const AN = {
  ...AUS,
  eingeschaltet: true,
  quelle: "eodhd",
  schluessel_gespeichert: true,
  kann_suchen: true,
  braucht_kennung: true,
  seit: "2025-06-01T10:00:00Z",
  papiere: [
    OFFEN,
    { ...OFFEN, wertpapier_id: ANLEIHE.id, isin: ANLEIHE.isin, name: ANLEIHE.name, anleihe: true },
  ],
};
const ZUGEORDNET = {
  ...AN,
  papiere: [{ ...OFFEN, kennung: "TESTW.XX", kennung_name: "Welt", waehrung: "EUR" }],
};
const PROBE = {
  name: "Welt",
  boersenplatz: "XX",
  waehrung: "EUR",
  tag: "2025-06-10",
  kurs: "11.25",
  vorlaeufig: false,
  umrechnung: null,
  andere_isin: false,
  zustimmung_noetig: false,
  ohne_wechselkurs: null as string | null,
  auffaellig: null as object | null,
};
const TREFFER = {
  kennung: "TESTW.XX",
  name: "Welt",
  boersenplatz: "XX",
  waehrung: "EUR",
  isin: null,
  art: null,
  kuerzel_wie_im_auszug: null as boolean | null,
  waehrung_wie_im_auszug: null as boolean | null,
};
const UMRECHNUNG = {
  kurs: "141",
  waehrung: "USD",
  referenzkurs: "1.25",
  tag: "2025-06-09",
  vorlaeufig: false,
  eigener: false,
};
const IN_DOLLAR = { ...PROBE, waehrung: "USD", kurs: "112.8", umrechnung: UMRECHNUNG };
const GESPEICHERT = { gespeichert: true, abgerufen: null };
const LEER = {
  papiere: [],
  neue_kurse: 0,
  verworfen: 0,
  unlesbar: 0,
  meldung: null,
  ezb_meldung: null,
};

const klicke = async (name: string) =>
  fireEvent.click((await screen.findAllByRole("button", { name }))[0]!);
const setze = (feld: RegExp | string, value: string) =>
  fireEvent.change(screen.getByLabelText(feld), { target: { value } });
const finde = (attrappe: ReturnType<typeof bildeApiNach>, methode: string, ende: string) =>
  anfragen(attrappe).filter((a) => a.method === methode && a.url.endsWith(ende));
async function gesendet(attrappe: ReturnType<typeof bildeApiNach>, methode: string, ende: string) {
  const anfrage = await waitFor(() => {
    const [treffer] = finde(attrappe, methode, ende);
    expect(treffer).toBeTruthy();
    return treffer!;
  });
  return (await anfrage.clone().json()) as unknown;
}

describe("Einrichtung", () => {
  it("ist aus, wählt nichts vor und sagt, was wohin geht", async () => {
    const attrappe = bildeApiNach({ [K]: AUS, [`PUT ${K}`]: AN });
    const { container } = render(<Kursabruf />);
    expect(await screen.findByText(/^Der Kursabruf ist aus\./)).toBeTruthy();
    expect(screen.getByText(/^Anleihen sind vorerst ausgenommen/)).toBeTruthy();
    expect(screen.getByLabelText<HTMLSelectElement>("Quelle").value).toBe("");
    setze("Quelle", "eodhd");
    const hinweis = screen.getByRole("note", { name: "Welche Daten wohin gehen" }).textContent;
    for (const teil of [
      "https://eodhd.example/api",
      "die Kennung oder die ISIN deiner Wertpapiere, den abgefragten Zeitraum und deine IP-Adresse",
      "Stückzahlen und Beträge werden nie gesendet, ein Kürzel oder Name nur, wenn du selbst",
      "Es gelten die Bedingungen des Anbieters",
      "https://ezb.example/kurse/",
      "nur deine IP-Adresse, keine Wertpapiere und keine Währung",
    ]) {
      expect(hinweis).toContain(teil);
    }
    expect(await barrieren(container)).toEqual([]);
    setze("API-Schlüssel", "erfunden");
    setze("Dein Passwort für den Finanzmanager", "geheim-geheim");
    await klicke("Kursabruf einschalten");
    expect(await gesendet(attrappe, "PUT", K)).toEqual({
      passwort: "geheim-geheim",
      quelle: "eodhd",
      adresse: null,
      schluessel: "erfunden",
      fundstellen: null,
    });
    expect(await screen.findByText(/Ordne jetzt deine Wertpapiere zu/)).toBeTruthy();
    expect(finde(attrappe, "POST", K)).toEqual([]);
  });

  it("fragt bei einer eigenen Adresse nach den Fundstellen, ohne etwas vorzugeben", async () => {
    const attrappe = bildeApiNach({ [K]: AUS, [`PUT ${K}`]: AN });
    const { container } = render(<Kursabruf />);
    fireEvent.change(await screen.findByLabelText("Quelle"), { target: { value: "eigene" } });
    expect(screen.getByLabelText<HTMLInputElement>("Adresse mit Platzhaltern").value).toBe("");
    setze("Adresse mit Platzhaltern", "https://kurse.example/{isin}");
    setze("Fundstelle des Datums", "tag");
    setze("Fundstelle des Kurses", "schluss");
    setze("Fundstelle der Währung", "waehrung");
    setze("Dein Passwort für den Finanzmanager", "geheim-geheim");
    expect(screen.getByRole("note").textContent).toContain("https://kurse.example/{isin}");
    expect(await barrieren(container)).toEqual([]);
    await klicke("Kursabruf einschalten");
    expect(await gesendet(attrappe, "PUT", K)).toMatchObject({
      quelle: "eigene",
      schluessel: null,
      fundstellen: { tag: "tag", kurs: "schluss", waehrung: "waehrung" },
    });
  });
});

describe("Zuordnung", () => {
  it("speichert erst nach Auswahl und Test", async () => {
    const pfad = `${K}/kennungen/${PAPIER.id}`;
    const attrappe = bildeApiNach({
      [K]: AN,
      [`${K}/suche`]: [
        TREFFER,
        { ...TREFFER, kennung: "TESTW.YY", boersenplatz: "YY", waehrung: "USD" },
      ],
      [`${K}/test`]: { ...PROBE, andere_isin: true },
      [pfad]: GESPEICHERT,
    });
    const { container } = render(<Kursabruf />);
    expect(await screen.findByText(/Anleihe, kein Abruf/)).toBeTruthy();
    await klicke("Zuordnen");
    await klicke("Über die ISIN suchen");
    expect(await gesendet(attrappe, "POST", "/suche")).toEqual({
      begriff: PAPIER.isin,
      wertpapier_id: PAPIER.id,
    });
    expect((await screen.findByText(/^2 Treffer\./)).textContent).toContain("in Euro stehen oben");
    const feld = screen.getByLabelText<HTMLInputElement>("Kennung bei der Quelle");
    expect(feld.value).toBe(""); // geraten wird nichts
    await klicke("TESTW.XX wählen");
    expect(feld.value).toBe("TESTW.XX");
    const speichern = () =>
      screen.getByRole<HTMLButtonElement>("button", { name: "Zuordnung speichern" });
    expect(speichern().disabled).toBe(true);
    await klicke("Kurs testen");
    const ergebnis = await screen.findByRole("status", { name: "Ergebnis des Tests" });
    for (const teil of ["Welt", "XX", "10.06.2025", "11,25\u00a0€", "EUR"]) {
      expect(ergebnis.textContent).toContain(teil);
    }
    expect(screen.getByText(/nennt zu dieser Kennung eine andere ISIN/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    setze("Kennung bei der Quelle", "ANDERS.XX");
    expect(speichern().disabled).toBe(true);
    setze("Kennung bei der Quelle", "TESTW.XX");
    fireEvent.click(speichern());
    expect(await gesendet(attrappe, "PUT", pfad)).toEqual({
      kennung: "TESTW.XX",
      waehrung: "EUR",
      name: "Welt",
      boersenplatz: "XX",
    });
  });
});

describe("Abgerufene Kurse der bisherigen Zuordnung", () => {
  const pfad = `${K}/kennungen/${PAPIER.id}`;
  const frage = (kurse: number, von = "2025-02-03") => ({
    gespeichert: false,
    abgerufen: { kurse, von, bis: "2025-06-10" },
  });
  const gesendete = (attrappe: ReturnType<typeof bildeApiNach>) =>
    Promise.all(
      finde(attrappe, "PUT", pfad).map(
        async (a) => ((await a.clone().json()) as Record<string, unknown>)["abgerufene"],
      ),
    );
  async function bisZurFrage() {
    const antworten: Record<string, unknown> = {
      [K]: ZUGEORDNET,
      [`${K}/test`]: PROBE,
      [pfad]: frage(12),
    };
    const attrappe = bildeApiNach(antworten);
    const { container } = render(<Kursabruf />);
    await klicke("Zuordnung ändern");
    setze("Kennung bei der Quelle", "ANDERS.YY");
    await klicke("Kurs testen");
    await screen.findByRole("status", { name: "Ergebnis des Tests" });
    await klicke("Zuordnung speichern");
    const gruppe = await screen.findByRole("group", { name: "Andere Zuordnung" });
    return { antworten, attrappe, container, gruppe };
  }

  it("fragt vor dem Speichern mit Zahl und Zeitraum und wählt nichts vor", async () => {
    const { attrappe, container, gruppe } = await bisZurFrage();
    for (const teil of [
      "12 abgerufene Kurse vom 03.02.2025 bis 10.06.2025",
      "Kurse von Hand und aus Dateien bleiben immer, ebenso Vorgänge, Sparpläne und Kürzel",
    ]) {
      expect(gruppe.textContent).toContain(teil);
    }
    expect(document.activeElement).toBe(gruppe);
    expect(within(gruppe).getAllByRole("button").map((k) => k.textContent)).toEqual([
      "Entfernen und speichern",
      "Behalten und speichern",
      "Abbrechen",
    ]);
    expect(await barrieren(container)).toEqual([]);
    await klicke("Abbrechen");
    // Nichts gespeichert; die Eingabe steht noch da.
    expect(screen.getByLabelText<HTMLInputElement>("Kennung bei der Quelle").value).toBe(
      "ANDERS.YY",
    );
    expect(await gesendete(attrappe)).toEqual([undefined]);
  });

  it.each([
    ["Entfernen und speichern", true],
    ["Behalten und speichern", false],
  ])("speichert mit der Antwort: %s", async (knopf, entfernen) => {
    const { antworten, attrappe } = await bisZurFrage();
    antworten[pfad] = GESPEICHERT;
    await klicke(knopf);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await gesendete(attrappe)).toEqual([undefined, { entfernen, kurse: 12 }]);
  });

  it("fragt neu, wenn sich die Zahl der Kurse geändert hat", async () => {
    const { antworten, attrappe } = await bisZurFrage();
    antworten[pfad] = frage(1, "2025-06-10");
    await klicke("Entfernen und speichern");
    expect(await screen.findByText(/^Inzwischen hat sich die Zahl/)).toBeTruthy();
    const gruppe = screen.getByRole("group", { name: "Andere Zuordnung" });
    expect(gruppe.textContent).toContain("gehört ein abgerufener Kurs vom 10.06.2025");
    antworten[pfad] = GESPEICHERT;
    await klicke("Entfernen und speichern");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await gesendete(attrappe)).at(-1)).toEqual({ entfernen: true, kurse: 1 });
  });
});

describe("Falsches Wertpapier", () => {
  const AUFFAELLIG = {
    preis: "10",
    tag: "2025-02-03",
    art: "kauf",
    faktor: "3.5",
    kurs_hoeher: true,
    bereinigt: true,
  };
  const pfad = `${K}/kennungen/${PAPIER.id}`;
  const wertpapier = `/api/depot/wertpapiere/${PAPIER.id}`;

  it("warnt bei auffälligem Kurs und speichert nur mit eigener Bestätigung", async () => {
    const attrappe = bildeApiNach({
      [K]: AN,
      [`${K}/test`]: { ...PROBE, kurs: "104.56", auffaellig: AUFFAELLIG },
      [pfad]: GESPEICHERT,
    });
    const { container } = render(<Kursabruf />);
    await klicke("Zuordnen");
    setze("Kennung bei der Quelle", "TESTW.XX");
    await klicke("Kurs testen");
    const warnung = (await screen.findByText(/^Der Kurs passt nicht zu deinem letzten Handel/))
      .textContent;
    for (const teil of [
      "etwa 3,5-mal so hoch",
      "104,56\u00a0€ vom 10.06.2025",
      "Dein letzter Kauf: 10,00\u00a0€ je Stück am 03.02.2025, um die Teilung bereinigt",
      "das falsche Papier, ein Hinterlegungsschein (ADR, GDR) statt der Aktie",
      "eine nicht erfasste Teilung oder ein echter Kursverlauf",
    ]) {
      expect(warnung).toContain(teil);
    }
    expect(await barrieren(container)).toEqual([]);
    expect(screen.queryByRole("button", { name: "Zuordnung speichern" })).toBeNull();
    expect(finde(attrappe, "PUT", pfad)).toEqual([]);
    await klicke("Trotzdem speichern");
    expect(await gesendet(attrappe, "PUT", pfad)).toMatchObject({ kennung: "TESTW.XX" });
  });

  it("sucht nach Kürzel oder Namen und kennzeichnet Treffer aus dem Auszug", async () => {
    const attrappe = bildeApiNach({
      [K]: AN,
      [`${K}/suche`]: [
        { ...TREFFER, waehrung: "USD", kuerzel_wie_im_auszug: true, waehrung_wie_im_auszug: true },
        {
          ...TREFFER,
          kennung: "TESTW.YY",
          kuerzel_wie_im_auszug: true,
          waehrung_wie_im_auszug: false,
        },
        {
          ...TREFFER,
          kennung: "ANDERS.ZZ",
          waehrung: null,
          kuerzel_wie_im_auszug: false,
          waehrung_wie_im_auszug: null,
        },
      ],
    });
    const { container } = render(<Kursabruf />);
    await klicke("Zuordnen");
    expect(screen.getByText(/genau das, was du ins Suchfeld schreibst/).textContent).toContain(
      "zählt dort als Abfrage",
    );
    setze("Kürzel oder Name", "Welt Fonds");
    fireEvent.submit(screen.getByRole("form", { name: "Bei der Quelle suchen" }));
    expect(await gesendet(attrappe, "POST", "/suche")).toEqual({
      begriff: "Welt Fonds",
      wertpapier_id: PAPIER.id,
    });
    const liste = await screen.findByRole("region", { name: "Treffer" });
    expect(liste.textContent).toContain("Kürzel und Währung wie in deinem Auszug stehen oben");
    const hinweise = [...liste.querySelectorAll("li")].map((li) =>
      [...li.querySelectorAll("p.kern-body")].map((p) => p.textContent),
    );
    expect(hinweise).toEqual([
      ["Kürzel und Währung wie im Auszug"],
      ["Andere Währung als im Auszug"],
      [],
    ]);
    expect(await barrieren(container)).toEqual([]);
    expect(finde(attrappe, "POST", "/test")).toEqual([]);
  });

  it("ändert die ISIN im Fenster, fragt nach dem Abgerufenen und macht dort weiter", async () => {
    const neueIsin = "ZZ00TESTAKT3";
    const antworten: Record<string, unknown> = {
      [K]: ZUGEORDNET,
      [`${K}/test`]: { ...PROBE, andere_isin: true },
      "/api/depot/wertpapiere": [PAPIER],
      [`PUT ${wertpapier}`]: { gespeichert: false, kennungen: 1, kurse: 12 },
    };
    const attrappe = bildeApiNach(antworten);
    const { container } = render(<Kursabruf />);
    await klicke("Zuordnung ändern");
    await klicke("Kurs testen");
    await screen.findByText(/nennt zu dieser Kennung eine andere ISIN/);
    await klicke("Wertpapier ändern");
    await screen.findByLabelText("ISIN");
    setze("ISIN", neueIsin);
    await klicke("Speichern");
    const frage = await screen.findByRole("group", { name: "Neue ISIN" });
    expect(frage.textContent).toContain("eine Kennung und 12 abgerufene Kurse");
    expect(frage.textContent).toContain("Kurse von Hand und aus Dateien bleiben immer");
    expect(document.activeElement).toBe(frage);
    expect(await barrieren(container)).toEqual([]);
    antworten[`PUT ${wertpapier}`] = { gespeichert: true, kennungen: 0, kurse: 0 };
    antworten[K] = { ...AN, papiere: [{ ...OFFEN, isin: neueIsin }] };
    await klicke("Entfernen und speichern");
    expect(await screen.findByText(new RegExp(`entweder die ISIN ${neueIsin}`))).toBeTruthy();
    const gesendete = await Promise.all(
      finde(attrappe, "PUT", wertpapier).map((a) => a.clone().json() as Promise<unknown>),
    );
    expect(gesendete).toEqual([
      { isin: neueIsin, name: PAPIER.name, art: "etf", abgerufenes_entfernen: null },
      { isin: neueIsin, name: PAPIER.name, art: "etf", abgerufenes_entfernen: true },
    ]);
    // Die entfernte Kennung steht nicht mehr im Feld, der alte Test zählt nicht mehr.
    expect(screen.getByLabelText<HTMLInputElement>("Kennung bei der Quelle").value).toBe("");
    expect(screen.queryByRole("status", { name: "Ergebnis des Tests" })).toBeNull();
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("nennt ohne Wechselkurs den Grund und den Weg zu den eigenen Kursen", async () => {
    const ohne = "Die EZB nennt keinen Referenzkurs. Prüfe zuerst, ob es das richtige Papier ist.";
    const leer = { tag: null, kurs: null, waehrung: "TWD", ohne_wechselkurs: ohne };
    bildeApiNach({
      [K]: AN,
      [`${K}/test`]: { ...PROBE, ...leer },
      [`POST ${K}`]: {
        ...LEER,
        papiere: [
          { wertpapier_id: PAPIER.id, name: PAPIER.name, stand: "ohne_wechselkurs", meldung: ohne },
        ],
      },
    });
    render(<Kursabruf />);
    await klicke("Zuordnen");
    setze("Kennung bei der Quelle", "TESTW.XX");
    await klicke("Kurs testen");
    await screen.findByText(new RegExp(ohne));
    const verweis = screen.getByRole("link", { name: "Wechselkurse ansehen und eintragen" });
    expect(verweis.getAttribute("href")).toBe("#/konten/wechselkurse");
    expect(screen.queryByRole("button", { name: "Einverstanden" })).toBeNull();
    const speichern = screen.getByRole<HTMLButtonElement>("button", { name: "Zuordnung speichern" });
    expect(speichern.disabled).toBe(true);
    await klicke("Schließen");
    await klicke("Kurse jetzt abrufen");
    expect(await screen.findByText("Kein Wechselkurs")).toBeTruthy();
    expect(screen.getByText(/^Keine neuen Kurse\. Für ein Wertpapier fehlen neue/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Wechselkurse ansehen und eintragen" })).toBeTruthy();
  });

  it("sagt, wenn zum eigenen Wechselkurs umgerechnet ist", async () => {
    const umrechnung = { ...UMRECHNUNG, waehrung: "TWD", eigener: true };
    bildeApiNach({ [K]: AN, [`${K}/test`]: { ...IN_DOLLAR, waehrung: "TWD", umrechnung } });
    render(<Kursabruf />);
    await klicke("Zuordnen");
    setze("Kennung bei der Quelle", "TESTW.XX");
    await klicke("Kurs testen");
    expect((await screen.findByText(/^112,80/)).textContent).toContain(
      "umgerechnet zu deinem Kurs vom 09.06.2025",
    );
  });
});

describe("Fremde Währung", () => {
  const meldung = "Die Wechselkurse sind gerade nicht abrufbar.";

  it("fragt vor den ersten Wechselkursen und zeigt dann beide Beträge", async () => {
    const pfad = `${K}/kennungen/${PAPIER.id}`;
    const ohne = { tag: null, kurs: null, umrechnung: null, zustimmung_noetig: true };
    const antworten: Record<string, unknown> = {
      [K]: AN,
      [`${K}/test`]: { ...IN_DOLLAR, ...ohne },
      "PUT /api/wechselkurse/zustimmung": {},
      [pfad]: GESPEICHERT,
    };
    const attrappe = bildeApiNach(antworten);
    const { container } = render(<Kursabruf />);
    await klicke("Zuordnen");
    setze("Kennung bei der Quelle", "TESTW.YY");
    await klicke("Kurs testen");
    const hinweis = await screen.findByRole("note", { name: "Fremde Währungen in Euro umrechnen" });
    expect(hinweis.textContent).toContain("https://ezb.example/kurse/");
    expect(hinweis.textContent).toContain("nur deine IP-Adresse, keine Konten, keine Wertpapiere");
    const speichern = () =>
      screen.getByRole<HTMLButtonElement>("button", { name: "Zuordnung speichern" });
    expect(speichern().disabled).toBe(true);
    expect(await barrieren(container)).toEqual([]);
    antworten[`${K}/test`] = IN_DOLLAR;
    await klicke("Einverstanden");
    const ergebnis = await screen.findByText(/^112,80/);
    expect(ergebnis.textContent).toBe(
      "112,80\u00a0€ · 141,00\u00a0USD, umgerechnet zum EZB-Kurs vom 09.06.2025",
    );
    expect(screen.getByText("1 € = 1,25 USD")).toBeTruthy();
    expect(screen.getByText(/leicht von der App deiner Bank abweichen/)).toBeTruthy();
    expect(screen.queryByRole("note", { name: "Fremde Währungen in Euro umrechnen" })).toBeNull();
    fireEvent.click(speichern());
    expect(await gesendet(attrappe, "PUT", pfad)).toMatchObject({
      kennung: "TESTW.YY",
      waehrung: "USD",
    });
  });

  it("speichert bei einer Adresse mit ISIN nur die Währung", async () => {
    const pfad = `${K}/kennungen/${PAPIER.id}`;
    const attrappe = bildeApiNach({
      [K]: { ...AN, quelle: "eigene", kann_suchen: false, braucht_kennung: false },
      [`${K}/test`]: { ...IN_DOLLAR, umrechnung: { ...UMRECHNUNG, vorlaeufig: true } },
      [pfad]: GESPEICHERT,
    });
    render(<Kursabruf />);
    await klicke("Kurs testen");
    const dialog = await screen.findByRole("dialog");
    expect(screen.queryByRole("button", { name: "Währung speichern" })).toBeNull();
    fireEvent.submit(dialog.querySelector("form")!);
    expect(await screen.findByText(/^Vorläufig umgerechnet/)).toBeTruthy();
    await klicke("Währung speichern");
    expect(await gesendet(attrappe, "PUT", pfad)).toMatchObject({ kennung: null, waehrung: "USD" });
  });

  it("fragt nach dem erneuten Einschalten wieder nach der Zustimmung", async () => {
    const papiere = [{ ...OFFEN, kennung: "TESTW.YY", waehrung: "GBX" }];
    bildeApiNach({ [K]: { ...AN, papiere }, "/api/depot/depots": [KURZ] });
    render(<Kursabruf />);
    expect(await screen.findByRole("button", { name: "Einverstanden" })).toBeTruthy();
    expect(screen.getByText(/Kurse in GBX \(Pence\)/)).toBeTruthy();
    cleanup();
    render(<Depots />);
    expect(await screen.findByText(/braucht das Programm deine Zustimmung/)).toBeTruthy();
  });

  it("sagt, dass geholte Kurse auf die Umrechnung warten", async () => {
    const zeile = { wertpapier_id: PAPIER.id, name: "Welt-Fonds", meldung: null };
    bildeApiNach({
      [K]: { ...ZUGEORDNET, ezb_zugestimmt: true },
      [`POST ${K}`]: {
        ...LEER,
        papiere: [{ ...zeile, stand: "nicht_umgerechnet" }],
        ezb_meldung: meldung,
      },
    });
    render(<Kursabruf />);
    await klicke("Kurse jetzt abrufen");
    const { textContent } = await screen.findByRole("region", { name: "Ergebnis des Abrufs" });
    for (const teil of ["Achtung", meldung, "der nächste Abruf rechnet sie um", "Noch nicht umge"]) {
      expect(textContent).toContain(teil);
    }
  });
});

describe("Abruf", () => {
  it("nennt beim Anhalten den Grund und was fehlt", async () => {
    const meldung = "Die Grenze deines Tarifs beim Anbieter ist erreicht.";
    const attrappe = bildeApiNach({
      [K]: ZUGEORDNET,
      [`POST ${K}`]: {
        papiere: [
          { wertpapier_id: PAPIER.id, name: "Welt-Fonds", stand: "neu", meldung: null },
          { wertpapier_id: ANLEIHE.id, name: "Zett-Aktie", stand: "offen", meldung: null },
        ],
        neue_kurse: 1,
        verworfen: 2,
        unlesbar: 1,
        meldung,
        ezb_meldung: null,
      },
    });
    const { container } = render(<Kursabruf />);
    await klicke("Kurse jetzt abrufen");
    const ergebnis = await screen.findByRole("region", { name: "Ergebnis des Abrufs" });
    for (const teil of [
      meldung,
      "Ein neuer Kurs.",
      "Für ein Wertpapier fehlen",
      "2 Kurse",
      "Übersprungen: ein Eintrag ohne lesbares Datum oder Kurs.",
    ]) {
      expect(ergebnis.textContent).toContain(teil);
    }
    expect(screen.getByText("Zett-Aktie").closest("li")!.textContent).toContain("Fehlt noch");
    expect(await gesendet(attrappe, "POST", K)).toEqual({ anlass: "knopf" });
    expect(await barrieren(container)).toEqual([]);
  });

  it("holt beim Öffnen im Hintergrund, zeigt die Depots sofort und lädt sie danach neu", async () => {
    let fertig = () => {};
    const warte = new Promise<void>((weiter) => (fertig = weiter));
    let faellig = true;
    const antwort = (koerper: unknown) =>
      new Response(JSON.stringify(koerper), { headers: { "Content-Type": "application/json" } });
    const attrappe = vi.fn(async (anfrage: Request) => {
      if (anfrage.method === "POST") {
        faellig = false;
        await warte;
        return antwort(LEER);
      }
      if (!anfrage.url.endsWith(K)) return antwort([{ ...KURZ, hat_vorgang: false }]);
      const letzter = { am: "2025-06-11T08:00:00Z", offen: 1, meldung: "Die Quelle ist gestört." };
      return antwort({ ...ZUGEORDNET, faellig, letzter: faellig ? null : letzter });
    });
    vi.stubGlobal("fetch", attrappe);
    render(<Depots />);
    expect(await screen.findByText("Kurse werden im Hintergrund abgerufen …")).toBeTruthy();
    expect(await screen.findByText("Altersvorsorge")).toBeTruthy();
    const vorher = attrappe.mock.calls.filter(([a]) => a.url.endsWith("/depots")).length;
    fertig();
    expect(await screen.findByText(/Die Quelle ist gestört\. Für ein Wertpapier/)).toBeTruthy();
    const nachher = attrappe.mock.calls.filter(([a]) => a.url.endsWith("/depots")).length;
    expect(nachher).toBe(vorher + 1);
    expect(attrappe.mock.calls.filter(([a]) => a.method === "POST")).toHaveLength(1);
  });

  it("schweigt und fragt nichts, solange er aus ist", async () => {
    const attrappe = bildeApiNach({ [K]: AUS, "/api/depot/depots": [KURZ] });
    render(<Depots />);
    await screen.findByText("Altersvorsorge");
    await waitFor(() => expect(finde(attrappe, "GET", K)).toHaveLength(1));
    expect(finde(attrappe, "POST", K)).toEqual([]);
    expect(screen.queryByText(/abgerufen/)).toBeNull();
  });
});

describe("Kurse", () => {
  it("zeigen Herkunft, Abweichung, Sprung und ob sie vorläufig sind", async () => {
    const abgerufen = { ...PAPIER.kurs, herkunft: "quelle", sprung: true, vorlaeufig: true };
    const vonHand = { ...PAPIER.kurs, herkunft: "hand", abweichend: "12.4" };
    const umgerechnet = {
      ...PAPIER.kurs,
      herkunft: "quelle",
      umrechnung: { ...UMRECHNUNG, vorlaeufig: true },
    };
    bildeApiNach({
      "/api/depot/wertpapiere": [
        { ...PAPIER, kurs: abgerufen },
        { ...PAPIER, id: ANLEIHE.id, name: "Zwei", kurs: vonHand },
        { ...PAPIER, id: "3", name: "Drei", kurs: umgerechnet },
        { ...PAPIER, id: "4", name: "Vier", kurs: { ...vonHand, umrechnung: UMRECHNUNG } },
      ],
    });
    render(<Wertpapiere />);
    const erstes = (await screen.findByText("Welt-Fonds")).closest("li")!.textContent;
    expect(erstes).toContain("abgerufen");
    expect(erstes).toContain("Auffälliger Sprung");
    expect(erstes).toContain("Vorläufiger Kurs");
    const zweites = screen.getByText("Zwei").closest("li")!.textContent;
    expect(zweites).toContain("von Hand");
    expect(zweites).not.toContain("Vorläufiger Kurs");
    expect(zweites).toContain("Deine Quelle nennt für diesen Tag 12,40\u00a0€.");
    const quelle = "141,00\u00a0USD, umgerechnet zum EZB-Kurs vom 09.06.2025";
    const drittes = screen.getByText("Drei").closest("li")!.textContent;
    expect(drittes).toContain(`abgerufen · ${quelle}`);
    expect(drittes).toContain("Vorläufig umgerechnet");
    const viertes = screen.getByText("Vier").closest("li")!.textContent;
    expect(viertes).toContain(`Deine Quelle nennt für diesen Tag 12,40\u00a0€ · ${quelle}.`);
    expect(screen.getAllByText(/leicht von der App deiner Bank/)).toHaveLength(1);
  });
});
