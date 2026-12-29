// SPDX-License-Identifier: AGPL-3.0-or-later
// Seiten zum Depot (Fachkonzept Kap. 5.7, E-71). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Depot } from "./Depot";
import { Depots } from "./Depots";
import type { Reiter } from "./Kopf";
import { Kursdatei } from "./Kursdatei";
import { ANLEIHE, AUSWERTUNG, DEPOT, ID, KURZ, PAPIER } from "./testdepot";
import { Wertpapiere } from "./Wertpapiere";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const D = "/api/depot";
const GRUND = {
  [`${D}/depots/${ID}`]: DEPOT,
  [`${D}/depots/${ID}/auswertung`]: AUSWERTUNG,
  [`${D}/wertpapiere`]: [PAPIER, ANLEIHE],
};

const gesendet = async (
  attrappe: ReturnType<typeof bildeApiNach>,
  methode: string,
  ende: string,
) => {
  const anfrage = await waitFor(() => {
    const treffer = anfragen(attrappe).find(
      (a) => a.method === methode && new URL(a.url).pathname.endsWith(ende),
    );
    expect(treffer).toBeTruthy();
    return treffer!;
  });
  return (await anfrage.clone().json()) as Record<string, unknown>;
};
const setze = (feld: RegExp | string, value: string) =>
  fireEvent.change(screen.getByLabelText(feld), { target: { value } });
const klicke = async (name: string) =>
  fireEvent.click((await screen.findAllByRole("button", { name }))[0]!);

async function zeige(reiter: Reiter, mehr: Record<string, unknown> = {}) {
  const attrappe = bildeApiNach({ ...GRUND, ...mehr });
  const { container } = render(<Depot id={ID} reiter={reiter} />);
  await screen.findByRole("heading", { name: "Altersvorsorge", level: 1 });
  return { attrappe, container };
}

async function waehleDatei(attrappe: ReturnType<typeof bildeApiNach>) {
  const datei = new File(["x"], "auszug.csv", { type: "text/csv" });
  fireEvent.change(await screen.findByLabelText("Datei"), { target: { files: [datei] } });
  await klicke("Spalten lesen");
  expect((await gesendet(attrappe, "POST", "/csv/spalten")).datei).toBe("eA==");
  await screen.findByRole("heading", { name: "Welche Spalte enthält was?" });
}

describe("Depots und Wertpapiere", () => {
  it("sagt ohne Depot und ohne Wertpapier, was zuerst zu tun ist", async () => {
    bildeApiNach({ [`${D}/depots`]: [], [`${D}/wertpapiere`]: [] });
    const { container, unmount } = render(<Depots />);
    expect(await screen.findByText(/^Noch kein Depot. Lege zuerst eines an/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    unmount();
    render(<Wertpapiere />);
    expect(await screen.findByText(/^Noch kein Wertpapier/)).toBeTruthy();
  });

  it("springt zu dem Wertpapier, das die Adresse nennt", async () => {
    bildeApiNach({ [`${D}/wertpapiere`]: [PAPIER, ANLEIHE] });
    render(<Wertpapiere ziel={ANLEIHE.id} />);
    const zeile = (await screen.findByText("Musteranleihe")).closest("li")!;
    expect(document.activeElement).toBe(zeile);
    cleanup();
    render(<Wertpapiere ziel="unbekannt" />);
    await screen.findByText("Musteranleihe");
    expect(document.activeElement).toBe(document.body);
  });

  it("nennt neben dem Kurswert, was ohne Kurs fehlt", async () => {
    const ohne = { ...KURZ, id: PAPIER.id, name: "Neu", wertpapiere: 1, kurswert: "0.00" };
    bildeApiNach({ [`${D}/depots`]: [KURZ, ohne] });
    render(<Depots />);
    const zeile = (await screen.findByText("Altersvorsorge")).closest("li")!;
    expect(zeile.textContent).toContain("92,59\u00a0€");
    expect(zeile.textContent).toContain("1 davon ohne Kurs");
    expect(screen.getByText("Neu").closest("li")!.textContent).toContain("Kein Kurs");
  });

  it("zeigt Kurse mit Datum und trägt einen neuen ein", async () => {
    const pfad = `${D}/wertpapiere/${PAPIER.id}/kurse`;
    const attrappe = bildeApiNach({ [`${D}/wertpapiere`]: [PAPIER, ANLEIHE], [pfad]: {} });
    const { container } = render(<Wertpapiere />);
    const zeile = (await screen.findByText("Welt-Fonds")).closest("li")!;
    expect(zeile.textContent).toContain("12,345\u00a0€");
    expect(zeile.textContent).toContain("Kurs vom 02.06.2025");
    expect(screen.getByText("Musteranleihe").closest("li")!.textContent).toContain("Kein Kurs");
    expect(await barrieren(container)).toEqual([]);
    await klicke("Kurs eintragen");
    setze("Kurs in Euro je Stück", "1.012,5");
    setze("Kurs vom", "2025-06-03");
    await klicke("Speichern");
    const koerper = await gesendet(attrappe, "POST", "/kurse");
    expect(koerper).toEqual({ tag: "2025-06-03", kurs: "1012.5" });
  });

  describe("Alle Kurse", () => {
    const pfad = `${D}/wertpapiere/${PAPIER.id}`;
    const stand = (kurse: number) =>
      kurse === 0
        ? { kurse, von: null, bis: null }
        : { kurse, von: "2025-02-03", bis: "2025-06-10" };
    async function oeffneKurse(papier: object, anzahl: number) {
      const antworten: Record<string, unknown> = {
        [`${D}/wertpapiere`]: [papier],
        [`${pfad}/kurse`]: [PAPIER.kurs],
        [`${pfad}/abgerufene-kurse`]: stand(anzahl),
      };
      const attrappe = bildeApiNach(antworten);
      const { container } = render(<Wertpapiere />);
      await klicke("Alle Kurse");
      await screen.findByRole("button", { name: "Kurs löschen" });
      return { antworten, attrappe, container };
    }
    const entfernen = { name: "Abgerufene Kurse entfernen" };
    const geloescht = (attrappe: ReturnType<typeof bildeApiNach>) =>
      anfragen(attrappe)
        .filter((a) => a.url.endsWith("/abgerufene-kurse/entfernen"));

    it("entfernt nach Rückfrage nur die abgerufenen", async () => {
      const { antworten, attrappe, container } = await oeffneKurse(PAPIER, 12);
      await klicke(entfernen.name);
      const frage = screen.getByRole("group", entfernen);
      expect(frage.textContent).toContain("12 abgerufene Kurse vom 03.02.2025 bis 10.06.2025");
      expect(frage.textContent).toContain("Kurse von Hand und aus Dateien bleiben");
      expect(await barrieren(container)).toEqual([]);
      expect(geloescht(attrappe)).toEqual([]);
      antworten[`POST ${pfad}/abgerufene-kurse/entfernen`] = { entfernt: true, abgerufen: stand(0) };
      antworten[`${pfad}/abgerufene-kurse`] = stand(0);
      await klicke("Ja, entfernen");
      await waitFor(() => expect(screen.queryByRole("button", entfernen)).toBeNull());
      expect(screen.getByText("Die abgerufenen Kurse sind entfernt.")).toBeTruthy();
      expect(await gesendet(attrappe, "POST", "/entfernen")).toEqual({ kurse: 12 });
    });

    it("entfernt nichts, wenn sich die Zahl geändert hat", async () => {
      const { antworten } = await oeffneKurse(PAPIER, 12);
      await klicke(entfernen.name);
      antworten[`POST ${pfad}/abgerufene-kurse/entfernen`] = { entfernt: false, abgerufen: stand(13) };
      antworten[`${pfad}/abgerufene-kurse`] = stand(13);
      await klicke("Ja, entfernen");
      expect(await screen.findByText(/^Inzwischen hat sich die Zahl/)).toBeTruthy();
      await klicke(entfernen.name);
      expect(screen.getByRole("group", entfernen).textContent).toContain("13 abgerufene Kurse");
    });

    it("bietet ohne abgerufene Kurse nichts zum Entfernen an", async () => {
      const { attrappe } = await oeffneKurse(PAPIER, 0);
      await waitFor(() =>
        expect(anfragen(attrappe).some((a) => a.url.endsWith("/abgerufene-kurse"))).toBe(true),
      );
      expect(screen.queryByRole("button", entfernen)).toBeNull();
    });

    it("zeigt den Knopf auch, wenn die Kurse noch auf die Umrechnung warten", async () => {
      await oeffneKurse({ ...PAPIER, kurs: null }, 2);
      expect(await screen.findByRole("button", entfernen)).toBeTruthy();
    });
  });
});

describe("Depot", () => {
  it("zeigt realisierte Verluste und Ausschüttungen je Jahr und Monat", async () => {
    const { container } = await zeige("ergebnis");
    expect(screen.getByText("Verlust 5,00\u00a0€", { normalizer: (t) => t })).toBeTruthy();
    const jahr = screen.getByRole("table", { name: "Ausschüttungen je Jahr" });
    expect(within(jahr).getByRole("rowheader", { name: "2025" })).toBeTruthy();
    const monat = screen.getByRole("table", { name: "Ausschüttungen je Monat" });
    expect(within(monat).getByRole("rowheader", { name: "05/2025" })).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("erfasst einen Kauf mit einem neuen Wertpapier", async () => {
    const { attrappe, container } = await zeige("vorgaenge", {
      [`POST ${D}/wertpapiere`]: { id: ANLEIHE.id },
      [`POST ${D}/depots/${ID}/vorgaenge`]: { id: ID },
    });
    await klicke("Vorgang erfassen");
    setze("Tag", "2025-02-03");
    setze("Wertpapier", "neu");
    setze("ISIN", "ZZ00TESTNEU2");
    setze("Name des Wertpapiers", "Neuer Fonds");
    setze("Stückzahl", "0,12345678");
    setze(/^Betrag in Euro/, "1.000,00");
    setze(/^Gebühr in Euro/, "1,50");
    expect(await barrieren(container)).toEqual([]);
    await klicke("Speichern");
    expect(await gesendet(attrappe, "POST", "/wertpapiere")).toEqual({
      isin: "ZZ00TESTNEU2",
      name: "Neuer Fonds",
      art: "etf",
    });
    expect(await gesendet(attrappe, "POST", "/vorgaenge")).toEqual({
      art: "kauf",
      tag: "2025-02-03",
      wertpapier_id: ANLEIHE.id,
      stueck: "0.12345678",
      betrag: "1000.00",
      gebuehr: "1.50",
      fremdwaehrung: null,
      notiz: null,
    });
  });

  it("lehnt eine unklare Zahl ab, ohne etwas zu senden", async () => {
    const { attrappe } = await zeige("vorgaenge");
    await klicke("Vorgang erfassen");
    setze("Stückzahl", "1.5");
    setze(/^Betrag in Euro/, "10,00");
    await klicke("Speichern");
    expect((await screen.findByRole("alert")).textContent).toContain("Stückzahl");
    expect(anfragen(attrappe).every((a) => a.method === "GET")).toBe(true);
  });

  it("berichtigt einen Vorgang mit den bisherigen Werten als Vorgabe", async () => {
    const pfad = `${D}/vorgaenge/${DEPOT.vorgaenge[0]!.id}`;
    const { attrappe } = await zeige("vorgaenge", { [`PUT ${pfad}`]: { id: ID } });
    expect(screen.getAllByText("Storniert")).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Berichtigen" })).toHaveLength(1);
    await klicke("Berichtigen");
    expect((screen.getByLabelText("Stückzahl") as HTMLInputElement).value).toBe("10");
    setze("Stückzahl", "12");
    await klicke("Speichern");
    const koerper = await gesendet(attrappe, "PUT", pfad);
    expect(koerper).toMatchObject({ stueck: "12", betrag: "98.50", gebuehr: "1.50" });
    expect(koerper.steuer).toBeUndefined();
  });

  it("zeigt 5.000 Vorgänge in Paketen und filtert nach Wertpapier, Art und Jahr", async () => {
    const [muster] = DEPOT.vorgaenge;
    const vorgaenge = Array.from({ length: 5000 }, (_, i) => ({
      ...muster!,
      id: `viele-${i}`,
      notiz: null,
      art: i % 10 === 0 ? "ausschuettung" : "kauf",
      wertpapier_id: i % 2 === 0 ? PAPIER.id : ANLEIHE.id,
      tag: `${2025 - Math.floor(i / 1000)}-03-04`,
      storniert: i === 4999,
    }));
    const { container } = await zeige("vorgaenge", {
      [`${D}/depots/${ID}`]: { ...DEPOT, vorgaenge },
    });
    const liste = screen.getByRole("region", { name: "Vorgänge" });
    const zeilen = () => liste.querySelectorAll("li").length;
    expect(zeilen()).toBe(50);
    expect(screen.getByText("5.000 von 5.000 Vorgängen, die neuesten zuerst")).toBeTruthy();
    await klicke("50 weitere von 4.950 anzeigen");
    expect(zeilen()).toBe(100);
    expect(await barrieren(container)).toEqual([]);

    setze("Wertpapier", PAPIER.id);
    expect(zeilen()).toBe(50);
    setze("Art", "ausschuettung");
    setze("Jahr", "2023");
    expect(screen.getByText(/^100 von 5\.000/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Filter (3)" })).toBeTruthy();
    expect(liste.querySelector("li")!.textContent).toContain("Ausschüttung Welt-Fonds");
    // Der einzige stornierte steht ganz hinten und ist trotzdem gleich zu finden.
    setze("Wertpapier", "");
    setze("Jahr", "");
    setze("Art", "storniert");
    expect(zeilen()).toBe(1);
    expect(liste.querySelector("li")!.textContent).toContain("Storniert");
    setze("Jahr", "2025");
    expect(screen.getByText("Kein Vorgang passt zum Filter.")).toBeTruthy();
  });

  it("fragt vor dem Storno nach", async () => {
    const pfad = `${D}/vorgaenge/${DEPOT.vorgaenge[0]!.id}/storno`;
    const { attrappe } = await zeige("vorgaenge", { [`POST ${pfad}`]: {} });
    await klicke("Stornieren");
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);
    await klicke("Ja, stornieren");
    await waitFor(() =>
      expect(anfragen(attrappe).some((a) => new URL(a.url).pathname === pfad)).toBe(true),
    );
  });

  it("legt einen Sparplan an", async () => {
    const { attrappe, container } = await zeige("sparplaene", {
      [`POST ${D}/depots/${ID}/sparplaene`]: { id: ID },
    });
    expect(screen.getByText(/monatlich ab 01.02.2025/)).toBeTruthy();
    await klicke("Sparplan anlegen");
    expect(await barrieren(container)).toEqual([]);
    setze("Wertpapier", PAPIER.id);
    setze("Rate in Euro", "50");
    setze("Erste Rate am", "2025-07-01");
    await klicke("Speichern");
    expect(await gesendet(attrappe, "POST", "/sparplaene")).toEqual({
      wertpapier_id: PAPIER.id,
      betrag: "50",
      rhythmus: "monatlich",
      beginn: "2025-07-01",
      ende: null,
    });
  });

  it("legt einen täglichen Sparplan an", async () => {
    const { attrappe } = await zeige("sparplaene", {
      [`POST ${D}/depots/${ID}/sparplaene`]: { id: ID },
    });
    await klicke("Sparplan anlegen");
    setze("Wertpapier", PAPIER.id);
    setze("Rate in Euro", "2,50");
    setze("Rhythmus", "taeglich");
    expect(screen.getByText(/Feiertage zählen mit, das Programm kennt sie nicht/)).toBeTruthy();
    setze("Erste Rate am", "2025-07-01");
    await klicke("Speichern");
    expect(await gesendet(attrappe, "POST", "/sparplaene")).toMatchObject({
      betrag: "2.50",
      rhythmus: "taeglich",
    });
  });
});

describe("CSV-Dateien", () => {
  it("ordnet Spalten zu und übernimmt nur angehakte Zeilen", async () => {
    const zeile = {
      nummer: 2,
      stand: "neu",
      fehler: null,
      isin: PAPIER.isin,
      name: "Welt-Fonds",
      neues_wertpapier: false,
      art: "kauf",
      tag: "2025-02-03",
      stueck: "10",
      betrag: "100.00",
      gebuehr: "0.00",
      steuer: null,
    };
    const { attrappe, container } = await zeige("einlesen", {
      [`${D}/csv/spalten`]: {
        zeilen: 3,
        spalten: [
          { name: "Datum", werte: null },
          { name: "Vorgang", werte: ["Wertpapierkauf", "Zinsen"] },
          { name: "ISIN", werte: [PAPIER.isin] },
          { name: "Anzahl", werte: null },
          { name: "Kurswert", werte: null },
        ],
      },
      [`${D}/depots/${ID}/csv/vorschau`]: {
        uebergangen: 1,
        zeilen: [
          zeile,
          { ...zeile, nummer: 3, stand: "moegliche_dublette" },
          { ...zeile, nummer: 4, stand: "fehler", fehler: "Die ISIN stimmt nicht." },
        ],
      },
      [`${D}/depots/${ID}/csv`]: { anzahl: 1 },
    });
    await waehleDatei(attrappe);
    expect(await barrieren(container)).toEqual([]);
    await klicke("Zeilen ansehen");
    expect((await gesendet(attrappe, "POST", "/csv/vorschau")).spalten).toEqual({
      tag: "Datum",
      isin: "ISIN",
      art: "Vorgang",
      arten: { Wertpapierkauf: "kauf" },
      stueck: "Anzahl",
      betrag: "Kurswert",
      art_neuer_wertpapiere: "etf",
    });
    expect(await screen.findByText("Zeile 4: Die ISIN stimmt nicht.")).toBeTruthy();
    expect(screen.getByText("Gibt es vielleicht schon")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    await klicke("1 Vorgang übernehmen");
    expect((await gesendet(attrappe, "POST", `${ID}/csv`)).zeilen).toEqual([2]);
    expect(await screen.findByText("Ein Vorgang ist im Depot.")).toBeTruthy();
  });

  it("übernimmt Kurse mit einem Tag für alle Zeilen", async () => {
    const attrappe = bildeApiNach({
      [`${D}/csv/spalten`]: {
        zeilen: 1,
        spalten: [
          { name: "ISIN", werte: null },
          { name: "Kurs", werte: null },
        ],
      },
      [`${D}/kurse/csv/vorschau`]: {
        uebergangen: 2,
        zeilen: [
          {
            nummer: 2,
            stand: "neu",
            fehler: null,
            isin: PAPIER.isin,
            name: "Welt-Fonds",
            tag: "2025-06-03",
            kurs: "12.5",
          },
        ],
      },
      [`${D}/kurse/csv`]: { anzahl: 1 },
    });
    render(<Kursdatei />);
    await waehleDatei(attrappe);
    setze("Alle Kurse sind vom", "2025-06-03");
    await klicke("Kurse ansehen");
    expect((await gesendet(attrappe, "POST", "/csv/vorschau")).spalten).toEqual({
      isin: "ISIN",
      kurs: "Kurs",
      tag_fest: "2025-06-03",
    });
    expect(await screen.findByText("Welt-Fonds, 03.06.2025")).toBeTruthy();
    await klicke("1 Kurs übernehmen");
    expect(await screen.findByText(/^Ein Kurs ist\s+gespeichert/)).toBeTruthy();
  });
});
