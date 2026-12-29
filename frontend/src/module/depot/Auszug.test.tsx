// SPDX-License-Identifier: AGPL-3.0-or-later
// Auszug einer Bank mit Vorlage einlesen (Fachkonzept Kap. 5.7, E-74). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Einlesen } from "./Einlesen";
import { ANLEIHE, ID, PAPIER } from "./testdepot";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const D = "/api/depot";
const PFAD = `${D}/depots/${ID}/auszug`;
const ZEILE = {
  nummer: 2,
  stand: "neu",
  zeitpunkt: "2025-03-03T09:15:00.123456Z",
  tag: "2025-03-03",
  kuerzel: "ABCD",
  wertpapier_id: PAPIER.id,
  art: "kauf",
  stueck: "0.5",
  gesamt: "6.00",
  betrag: "5.00",
  gebuehr: "1.00",
  fremdwaehrung: null,
  umrechnungskurs: null,
  abweichung: false,
};
const VORSCHAU = {
  zeilen: [
    ZEILE,
    {
      ...ZEILE,
      nummer: 3,
      stand: "vorhanden",
      gesamt: "5.55",
      betrag: "5.55",
      gebuehr: null,
      fremdwaehrung: "USD",
      umrechnungskurs: "1.1",
    },
    {
      ...ZEILE,
      nummer: 4,
      art: "ausschuettung",
      stueck: null,
      gesamt: "0.40",
      betrag: "0.40",
      gebuehr: null,
    },
    { ...ZEILE, nummer: 5, stand: "ohne_wertpapier", kuerzel: "WXYZ", wertpapier_id: null },
  ],
  fehler: [{ nummer: 9, fehler: "In der Spalte „FX Rate“ fehlt der Umrechnungskurs." }],
  ein_auszahlungen: 3,
  unbekannt: [{ art: "STOCK SPLIT", anzahl: 2 }],
  kuerzel: [
    { kuerzel: "ABCD", wertpapier_id: PAPIER.id, zeilen: 3, waehrungen: ["EUR", "USD"] },
    { kuerzel: "WXYZ", wertpapier_id: null, zeilen: 1, waehrungen: ["EUR"] },
  ],
  bestand: [
    { wertpapier_id: PAPIER.id, vorher: "7.5", nachher: "8", ueberschritten_am: null },
  ],
};
const FERTIG = {
  ...VORSCHAU,
  zeilen: VORSCHAU.zeilen.slice(0, 3),
  kuerzel: VORSCHAU.kuerzel.slice(0, 1),
};
const GRUND = {
  [`${D}/wertpapiere`]: [PAPIER, ANLEIHE],
  [`${D}/kursabruf`]: { kann_suchen: false },
  [`${PFAD}/vorschau`]: VORSCHAU,
};

const gesendet = async (attrappe: ReturnType<typeof bildeApiNach>, ende: string, letzte = 1) => {
  const treffer = await waitFor(() => {
    const alle = anfragen(attrappe).filter(
      (a) => a.method !== "GET" && new URL(a.url).pathname.endsWith(ende),
    );
    expect(alle.length).toBeGreaterThanOrEqual(letzte);
    return alle.at(-1)!;
  });
  return (await treffer.clone().json()) as Record<string, unknown>;
};
const klicke = async (name: string | RegExp) =>
  fireEvent.click(await screen.findByRole("button", { name }));
const setze = (feld: string, value: string) =>
  fireEvent.change(screen.getByLabelText(feld), { target: { value } });
const wert = (name: string) => screen.getByText(name, { selector: "dt" }).nextSibling!.textContent;

async function oeffne(mehr: Record<string, unknown> = {}) {
  const attrappe = bildeApiNach({ ...GRUND, ...mehr });
  const uebernommen = vi.fn();
  const { container } = render(<Einlesen depotId={ID} uebernommen={uebernommen} />);
  setze("Woher kommt die Datei?", "revolut");
  const datei = new File(["x"], "auszug.csv", { type: "text/csv" });
  fireEvent.change(screen.getByLabelText("Datei"), { target: { files: [datei] } });
  await klicke("Auszug ansehen");
  expect(await gesendet(attrappe, "/auszug/vorschau")).toEqual({
    datei: "eA==",
    vorlage: "revolut",
  });
  return { attrappe, container, uebernommen };
}

describe("Auswahl der Vorlage", () => {
  const waehle = () => {
    const datei = new File(["x"], "auszug.csv", { type: "text/csv" });
    fireEvent.change(screen.getByLabelText("Datei"), { target: { files: [datei] } });
  };

  it("schlägt bei passendem Kopf Revolut vor und liest dieselbe Datei gleich ein", async () => {
    const attrappe = bildeApiNach({
      ...GRUND,
      [`${D}/auszuege/erkennen`]: { vorlage: "revolut" },
    });
    const { container } = render(<Einlesen depotId={ID} uebernommen={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Spalten lesen" })).toBeTruthy();
    waehle();
    expect(await screen.findByText(/^Das sieht nach einem Auszug von Revolut aus/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    expect(anfragen(attrappe).some((a) => a.url.endsWith("/vorschau"))).toBe(false);
    await klicke("Mit der Vorlage „Revolut“ einlesen");
    expect(await gesendet(attrappe, "/auszug/vorschau")).toEqual({
      datei: "eA==",
      vorlage: "revolut",
    });
  });

  it("lässt eine fremde Datei beim freien Import und sagt, warum sie nicht lesbar ist", async () => {
    const pfad = `${D}/auszuege/erkennen`;
    const attrappe = bildeApiNach({ [pfad]: { vorlage: null } });
    render(<Einlesen depotId={ID} uebernommen={vi.fn()} />);
    waehle();
    await gesendet(attrappe, "/erkennen");
    expect(screen.queryByText(/^Das sieht nach/)).toBeNull();
    const detail = "Die Excel-Datei ist mit einem Passwort geschützt.";
    bildeApiNach({ [pfad]: new Response(JSON.stringify({ detail }), { status: 422 }) });
    waehle();
    expect(await screen.findByText(detail)).toBeTruthy();
  });
});

describe("Zuordnung der Kürzel", () => {
  it("ordnet ein vorhandenes Wertpapier zu und nennt, was sonst fehlt", async () => {
    const { attrappe, container } = await oeffne({
      [`${D}/auszuege/kuerzel`]: { wertpapier_id: ANLEIHE.id },
    });
    await screen.findByRole("heading", { name: "Welches Wertpapier ist gemeint?" });
    expect(screen.getByText(/^Ein Kürzel ist noch offen/).textContent).toContain("fehlt 1 Zeile");
    await klicke("WXYZ zuordnen");
    expect(screen.queryByRole("button", { name: /suchen$/ })).toBeNull();
    expect(await barrieren(container)).toEqual([]);
    setze("Wertpapier", ANLEIHE.id);
    await klicke("Zuordnung speichern");
    expect(await gesendet(attrappe, "/auszuege/kuerzel")).toEqual({
      vorlage: "revolut",
      kuerzel: "WXYZ",
      wertpapier_id: ANLEIHE.id,
    });
    expect(await screen.findByRole("button", { name: "WXYZ anders zuordnen" })).toBeTruthy();
    expect(screen.queryByText(/noch offen/)).toBeNull();
    await klicke("Weiter zur Vorschau");
    await gesendet(attrappe, "/auszug/vorschau", 2);
    expect(await screen.findByRole("heading", { name: "Was im Auszug steht" })).toBeTruthy();
  });

  it("schlägt Treffer nur auf Knopfdruck vor und speichert erst nach Bestätigung", async () => {
    const { attrappe } = await oeffne({
      [`${D}/kursabruf`]: { kann_suchen: true },
      [`${D}/kursabruf/suche`]: [
        {
          kennung: "WXYZ.XY",
          name: "Beispiel AG",
          boersenplatz: "XY",
          waehrung: "EUR",
          isin: "ZZ00TESTAKT3",
          art: "Common Stock",
          kuerzel_wie_im_auszug: true,
          waehrung_wie_im_auszug: true,
        },
      ],
      [`${D}/auszuege/kuerzel`]: { wertpapier_id: ANLEIHE.id },
    });
    await klicke("WXYZ zuordnen");
    expect(anfragen(attrappe).some((a) => a.url.endsWith("/suche"))).toBe(false);
    await klicke("Nach WXYZ suchen");
    expect(await gesendet(attrappe, "/kursabruf/suche")).toEqual({
      begriff: "WXYZ",
      auszug_waehrungen: ["EUR"],
    });
    expect(await screen.findByText("Kürzel und Währung wie im Auszug")).toBeTruthy();
    await klicke("WXYZ.XY übernehmen");
    expect(anfragen(attrappe).some((a) => a.method === "PUT")).toBe(false);
    await klicke("Zuordnung speichern");
    expect(await gesendet(attrappe, "/auszuege/kuerzel")).toEqual({
      vorlage: "revolut",
      kuerzel: "WXYZ",
      neu: { isin: "ZZ00TESTAKT3", name: "Beispiel AG", art: "aktie" },
    });
    // Ohne Haken bleibt der Kursabruf, wie er ist.
    await screen.findByRole("button", { name: "WXYZ anders zuordnen" });
    expect(anfragen(attrappe).some((a) => /kursabruf\/(test|kennungen)/.test(a.url))).toBe(false);
  });

  const TREFFER = {
    kennung: "WXYZ.XY",
    name: "Beispiel AG",
    boersenplatz: "XY",
    waehrung: "EUR",
    isin: PAPIER.isin,
    art: "Common Stock",
    kuerzel_wie_im_auszug: true,
    waehrung_wie_im_auszug: true,
  };
  const PROBE = {
    name: "Beispiel AG",
    boersenplatz: "XY",
    waehrung: "EUR",
    tag: "2025-06-10",
    kurs: "11.25",
    vorlaeufig: false,
    umrechnung: null,
    andere_isin: false,
    zustimmung_noetig: false,
    ohne_wechselkurs: null,
    auffaellig: null,
  };
  const uebernimm = async (treffer: object, mehr: Record<string, unknown> = {}) => {
    const geoeffnet = await oeffne({
      [`${D}/kursabruf/suche`]: [treffer],
      [`${D}/kursabruf`]: {
        kann_suchen: true,
        ezb_adresse: "https://ezb.example/kurse/",
        ezb_zugestimmt: false,
      },
      "PUT /api/wechselkurse/zustimmung": {},
      [`${D}/auszuege/kuerzel`]: { wertpapier_id: PAPIER.id },
      [`${D}/kursabruf/test`]: PROBE,
      [`${D}/kursabruf/kennungen/${PAPIER.id}`]: { gespeichert: true, abgerufen: null },
      ...mehr,
    });
    await klicke("WXYZ zuordnen");
    await klicke("Nach WXYZ suchen");
    await klicke("WXYZ.XY übernehmen");
    return geoeffnet;
  };
  const haken = () =>
    screen.queryByLabelText<HTMLInputElement>("Auch für den Kursabruf verwenden");

  it("richtet auf Wunsch gleich den Kursabruf ein, nach demselben Test", async () => {
    const { attrappe, container } = await uebernimm(TREFFER);
    expect(haken()!.checked).toBe(false);
    fireEvent.click(haken()!);
    expect(await barrieren(container)).toEqual([]);
    await klicke("Zuordnung speichern");
    // Die Käufe und Verkäufe aus der Datei zählen beim Vergleich mit.
    expect(await gesendet(attrappe, "/kursabruf/test")).toEqual({
      wertpapier_id: PAPIER.id,
      kennung: "WXYZ.XY",
      auszug: { datei: "eA==", vorlage: "revolut", kuerzel: "WXYZ" },
    });
    expect(await gesendet(attrappe, `/kennungen/${PAPIER.id}`)).toEqual({
      kennung: "WXYZ.XY",
      waehrung: "EUR",
      name: "Beispiel AG",
      boersenplatz: "XY",
    });
    expect(
      (await screen.findByText(/^Der Kursabruf nutzt jetzt WXYZ\.XY/)).textContent,
    ).toContain("11,25\u00a0€ vom 10.06.2025");
    expect(screen.getByRole("button", { name: "WXYZ anders zuordnen" })).toBeTruthy();
  });

  it.each([
    [
      "ein gescheiterter Test",
      () => new Response(JSON.stringify({ detail: "Kein aktueller Kurs." }), { status: 502 }),
      "Kein aktueller Kurs.",
    ],
    ["eine andere ISIN", () => ({ ...PROBE, andere_isin: true }), "eine andere ISIN"],
    [
      "kein Wechselkurs",
      () => ({ ...PROBE, tag: null, kurs: null, ohne_wechselkurs: "Kein Referenzkurs." }),
      "Kein Referenzkurs. Wechselkurse ansehen und eintragen",
    ],
    [
      "ein auffälliger Kurs",
      () => ({
        ...PROBE,
        auffaellig: {
          preis: "45",
          tag: "2025-02-03",
          art: "verkauf",
          faktor: "4",
          kurs_hoeher: false,
          bereinigt: false,
        },
      }),
      "Der Preis war etwa 4-mal so hoch",
    ],
  ])("speichert das Kürzel, aber keine Kennung: %s", async (_fall, antwort, grund) => {
    const { attrappe } = await uebernimm(TREFFER, { [`${D}/kursabruf/test`]: antwort() });
    fireEvent.click(haken()!);
    await klicke("Zuordnung speichern");
    const meldung = await screen.findByText(/^Das Kürzel ist zugeordnet\. Für den Kursabruf/);
    expect(meldung.textContent).toContain(grund);
    expect(anfragen(attrappe).some((a) => a.url.includes("/kennungen/"))).toBe(false);
    expect(screen.getByRole("button", { name: "WXYZ anders zuordnen" })).toBeTruthy();
  });

  it("ersetzt keine Kennung mit abgerufenen Kursen, sondern verweist auf den Kursabruf", async () => {
    const abgerufen = { kurse: 12, von: "2025-02-03", bis: "2025-06-10" };
    const { attrappe, container } = await uebernimm(TREFFER, {
      [`${D}/kursabruf/kennungen/${PAPIER.id}`]: { gespeichert: false, abgerufen },
    });
    fireEvent.click(haken()!);
    await klicke("Zuordnung speichern");
    const meldung = await screen.findByText(/^Das Kürzel ist zugeordnet\. Für den Kursabruf/);
    expect(meldung.textContent).toContain("12 abgerufene Kurse vom 03.02.2025 bis 10.06.2025");
    expect(screen.getByRole("link", { name: "Zum Kursabruf" }).getAttribute("href")).toBe(
      "#/depot/kursabruf",
    );
    // Gefragt wird hier nicht, also geht auch keine Antwort zum Server.
    expect(await gesendet(attrappe, `/kennungen/${PAPIER.id}`)).not.toHaveProperty("abgerufene");
    expect(await barrieren(container)).toEqual([]);
  });

  it("lässt bei einer anderen ISIN gleich das Wertpapier ändern", async () => {
    const pfad = `${D}/wertpapiere/${PAPIER.id}`;
    const { attrappe } = await uebernimm(TREFFER, {
      [`${D}/kursabruf/test`]: { ...PROBE, andere_isin: true },
      [`PUT ${pfad}`]: { gespeichert: true, kennungen: 0, kurse: 0 },
    });
    fireEvent.click(haken()!);
    await klicke("Zuordnung speichern");
    await klicke("Wertpapier ändern");
    setze("ISIN", "ZZ00TESTAKT3");
    await klicke("Speichern");
    expect(await gesendet(attrappe, pfad)).toMatchObject({ isin: "ZZ00TESTAKT3" });
    expect(await screen.findByText("Das Wertpapier ist geändert.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("fragt bei fremder Währung vor den ersten Wechselkursen", async () => {
    const umrechnung = {
      kurs: "15",
      waehrung: "USD",
      referenzkurs: "1.25",
      tag: "2025-06-10",
      vorlaeufig: false,
      eigener: false,
    };
    const { attrappe, container } = await uebernimm(
      { ...TREFFER, waehrung: "USD" },
      { [`${D}/kursabruf/test`]: { ...PROBE, waehrung: "USD", kurs: "12", umrechnung } },
    );
    expect(screen.queryByRole("button", { name: "Einverstanden" })).toBeNull();
    fireEvent.click(haken()!);
    expect(screen.getByRole("note").textContent).toContain("https://ezb.example/kurse/");
    expect(await barrieren(container)).toEqual([]);
    await klicke("Zuordnung speichern");
    expect(await screen.findByText(/^Stimme zuerst den Wechselkursen zu/)).toBeTruthy();
    expect(anfragen(attrappe).some((a) => a.url.endsWith("/kuerzel"))).toBe(false);
    await klicke("Einverstanden");
    await waitFor(() => expect(screen.queryByRole("note")).toBeNull());
    await klicke("Zuordnung speichern");
    expect(await gesendet(attrappe, `/kennungen/${PAPIER.id}`)).toMatchObject({ waehrung: "USD" });
    expect((await screen.findByText(/^Der Kursabruf nutzt jetzt/)).textContent).toContain(
      "12,00\u00a0€ vom 10.06.2025 · 15,00\u00a0USD, umgerechnet zum EZB-Kurs vom 10.06.2025.",
    );
  });

  it("bietet den Kursabruf nur mit Währung und für das passende Wertpapier an", async () => {
    await uebernimm({ ...TREFFER, waehrung: null });
    expect(haken()).toBeNull();
    expect(screen.getByText(/passt WXYZ\.XY nicht: Die Quelle nennt dazu keine/)).toBeTruthy();
    cleanup();
    await uebernimm(TREFFER);
    expect(haken()).toBeTruthy();
    setze("Wertpapier", ANLEIHE.id);
    expect(haken()).toBeNull();
  });
});

describe("Vorschau", () => {
  it("fasst zusammen, nennt Unbekanntes und den Bestand nach dem Import", async () => {
    const { container } = await oeffne();
    await klicke("Weiter zur Vorschau");
    await screen.findByRole("heading", { name: "Was im Auszug steht" });
    expect(wert("Neu")).toBe("2");
    expect(wert("Schon vorhanden")).toBe("1");
    expect(wert("Nicht übernommen")).toBe("4 (3 Ein- und Auszahlungen, 1 ohne Wertpapier)");
    expect(wert("Unbekannt")).toBe("2");
    expect(wert("Mit Fehler")).toBe("1");
    expect(screen.getByText(/kennt das Programm noch nicht/).textContent).toContain(
      "STOCK SPLIT (2 Zeilen)",
    );
    expect(screen.getByText(/ihr Kürzel kein Wertpapier hat/).textContent).toContain(
      "WXYZ (1 Zeile)",
    );
    expect(screen.getByText(/^Zeile 9:/)).toBeTruthy();
    expect(screen.getByText(/das Programm berechnet keine/)).toBeTruthy();
    const bestand = screen.getByRole("region", { name: "Bestand nach dem Import" });
    expect(within(bestand).getByText("8 Stück")).toBeTruthy();
    expect(within(bestand).getByText("Bisher 7,5 Stück")).toBeTruthy();
    expect(screen.getByText(/umgerechnet aus USD zum Kurs 1,1/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("übernimmt die Auswahl, ohne vermutete Gebühr und mit bewusst Wiederholtem", async () => {
    const { attrappe, uebernommen } = await oeffne({
      [`${PFAD}/vorschau`]: FERTIG,
      [`${PFAD}/bestand`]: [
        { wertpapier_id: PAPIER.id, vorher: "7.5", nachher: null, ueberschritten_am: "2025-03-04" },
      ],
      [PFAD]: { anzahl: 2 },
    });
    // Alle Kürzel sind bekannt: gleich zur Vorschau.
    const dritte = await screen.findByLabelText<HTMLInputElement>("Kauf Welt-Fonds, Zeile 3");
    expect(dritte.checked).toBe(false);
    fireEvent.click(dritte);
    fireEvent.click(screen.getByLabelText("Ausschüttung Welt-Fonds, Zeile 4"));
    expect(await screen.findByText("Geht nicht auf")).toBeTruthy();
    expect(await gesendet(attrappe, "/auszug/bestand")).toMatchObject({
      zeilen: [{ nummer: 2 }, { nummer: 3 }],
    });
    fireEvent.click(screen.getByLabelText(/^Gebühr 1,00.*aus der Differenz berechnet$/));
    expect(screen.getByText(/Betrag 6,00/)).toBeTruthy();
    await klicke("2 Vorgänge übernehmen");
    expect(await gesendet(attrappe, "/auszug")).toEqual({
      datei: "eA==",
      vorlage: "revolut",
      zeilen: [
        { nummer: 2, ohne_gebuehr: true, nochmal: false },
        { nummer: 3, ohne_gebuehr: false, nochmal: true },
      ],
    });
    expect(await screen.findByText(/^2 Vorgänge sind im Depot/)).toBeTruthy();
    expect(uebernommen).toHaveBeenCalledOnce();
  });

  it("zeigt 5.000 Zeilen in Paketen und übernimmt trotzdem alle", async () => {
    const zeilen = Array.from({ length: 5000 }, (_, i) => ({ ...ZEILE, nummer: i + 2 }));
    const { attrappe } = await oeffne({
      [`${PFAD}/vorschau`]: { ...FERTIG, zeilen },
      [PFAD]: { anzahl: 5000 },
    });
    await screen.findByRole("heading", { name: "Was im Auszug steht" });
    const gezeigt = () => screen.getAllByLabelText(/^Kauf Welt-Fonds, Zeile/).length;
    expect(gezeigt()).toBe(50);
    await klicke("50 weitere von 4950 anzeigen");
    expect(gezeigt()).toBe(100);
    fireEvent.click(screen.getByLabelText("Vermutete Gebühren übernehmen (5000 Zeilen)"));
    await klicke("5000 Vorgänge übernehmen");
    const { zeilen: gesandt } = await gesendet(attrappe, "/auszug");
    expect(gesandt).toHaveLength(5000);
    expect((gesandt as { ohne_gebuehr: boolean }[]).every((z) => z.ohne_gebuehr)).toBe(true);
  });
});
