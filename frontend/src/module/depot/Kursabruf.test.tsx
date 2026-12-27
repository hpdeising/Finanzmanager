// SPDX-License-Identifier: AGPL-3.0-or-later
// Kursabruf im Depot (Fachkonzept Kap. 5.7, 11.1; E-73). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
};
const UMRECHNUNG = {
  kurs: "141",
  waehrung: "USD",
  referenzkurs: "1.25",
  tag: "2025-06-09",
  vorlaeufig: false,
};
const IN_DOLLAR = { ...PROBE, waehrung: "USD", kurs: "112.8", umrechnung: UMRECHNUNG };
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
      "Stückzahlen, Beträge und Namen werden nicht gesendet",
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
    const treffer = { name: "Welt", boersenplatz: "XX", waehrung: "EUR", isin: null, art: null };
    const attrappe = bildeApiNach({
      [K]: AN,
      [`${K}/suche`]: [
        { ...treffer, kennung: "TESTW.XX" },
        { ...treffer, kennung: "TESTW.YY", boersenplatz: "YY", waehrung: "USD" },
      ],
      [`${K}/test`]: { ...PROBE, andere_isin: true },
      [pfad]: {},
    });
    const { container } = render(<Kursabruf />);
    expect(await screen.findByText(/Anleihe, kein Abruf/)).toBeTruthy();
    await klicke("Zuordnen");
    await klicke("Über die ISIN suchen");
    expect(await gesendet(attrappe, "POST", "/suche")).toEqual({ begriff: PAPIER.isin });
    await screen.findByText(/^2 Treffer\./);
    const feld = screen.getByLabelText<HTMLInputElement>("Kennung bei der Quelle");
    expect(feld.value).toBe(""); // geraten wird nichts
    await klicke("TESTW.XX wählen");
    expect(feld.value).toBe("TESTW.XX");
    const speichern = () =>
      screen.getByRole<HTMLButtonElement>("button", { name: "Zuordnung speichern" });
    expect(speichern().disabled).toBe(true);
    await klicke("Kurs testen");
    const ergebnis = await screen.findByRole("status", { name: "Ergebnis des Tests" });
    for (const teil of ["Welt", "XX", "10.06.2025", "11,25\u00a0€", "EUR", "andere ISIN"]) {
      expect(ergebnis.textContent).toContain(teil);
    }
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

describe("Fremde Währung", () => {
  const meldung = "Die Wechselkurse sind gerade nicht abrufbar.";

  it("fragt vor den ersten Wechselkursen und zeigt dann beide Beträge", async () => {
    const pfad = `${K}/kennungen/${PAPIER.id}`;
    const ohne = { tag: null, kurs: null, umrechnung: null, zustimmung_noetig: true };
    const antworten: Record<string, unknown> = {
      [K]: AN,
      [`${K}/test`]: { ...IN_DOLLAR, ...ohne },
      [`PUT ${K}/wechselkurse`]: { ...AN, ezb_zugestimmt: true },
      [pfad]: {},
    };
    const attrappe = bildeApiNach(antworten);
    const { container } = render(<Kursabruf />);
    await klicke("Zuordnen");
    setze("Kennung bei der Quelle", "TESTW.YY");
    await klicke("Kurs testen");
    const hinweis = await screen.findByRole("note", { name: "Kurse in fremder Währung umrechnen" });
    expect(hinweis.textContent).toContain("https://ezb.example/kurse/");
    expect(hinweis.textContent).toContain("nur deine IP-Adresse, keine Wertpapiere");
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
    expect(screen.queryByRole("note", { name: "Kurse in fremder Währung umrechnen" })).toBeNull();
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
      [pfad]: {},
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
      if (!anfrage.url.endsWith(K)) return antwort([KURZ]);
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
