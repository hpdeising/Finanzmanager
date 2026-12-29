// SPDX-License-Identifier: AGPL-3.0-or-later
// Umsätze mit Suche, Filter, Korrektur, Storno und Dubletten (Fachkonzept Kap. 4.3, E-68).
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { DOPPELT, EINKAUF, FREMD, GIRO, MIETE, STROM, TOPF } from "./testkonten";
import { Umsaetze } from "./Umsaetze";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const SUCHE = "/api/konten/umsaetze/suche";
const liste = (umsaetze: unknown[], anzahl = umsaetze.length) => ({
  umsaetze,
  anzahl,
  eintraege: anzahl,
  zinsmonate: [] as object[],
  je_seite: 50,
  eingaenge: "0.00",
  ausgaenge: "-12.50",
  waehrung: "EUR",
  umgerechnet: false,
  ohne_kurs: [],
});
const LEER = () => new Response(null, { status: 204 });

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, pfad: string) {
  const treffer = anfragen(attrappe).filter((a) => new URL(a.url).pathname === pfad);
  return Promise.all(
    treffer.map(async (a) => JSON.parse(await a.clone().text()) as Record<string, unknown>),
  );
}

describe("Umsaetze", () => {
  it("verweist ohne Konto auf die Konten", async () => {
    bildeApiNach({ "/api/konten/bankkonten": [], [SUCHE]: liste([]) });
    render(<Umsaetze />);
    const link = await screen.findByRole("link", {
      name: "Lege zuerst ein Konto an.",
    });
    expect(link.getAttribute("href")).toBe("#/konten");
  });

  it("zeigt Umsätze und schickt die Suche im Körper, nie in der Adresse", async () => {
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      [SUCHE]: liste([EINKAUF], 51),
    });
    const { container } = render(<Umsaetze kontoId={GIRO.id} />);
    expect(await screen.findByText("Beispielmarkt")).toBeTruthy();
    expect(screen.getByText(/^51 Umsätze/).textContent).toContain("Ausgänge −12,50\u00a0€");
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Ältere" }));
    await waitFor(async () => expect((await koerper(attrappe, SUCHE)).at(-1)?.seite).toBe(2));
    fireEvent.change(screen.getByLabelText("Suchen"), {
      target: { value: " Markt " },
    });
    await waitFor(async () =>
      expect((await koerper(attrappe, SUCHE)).at(-1)).toMatchObject({
        suche: "Markt",
        seite: 1,
        konto_id: GIRO.id,
      }),
    );
    expect(anfragen(attrappe).some((a) => a.url.includes("Markt"))).toBe(false);
  });

  it("fasst die täglichen Zinsen eines Monats zusammen und klappt sie auf", async () => {
    const FONDS = { ...GIRO, id: FREMD.id, art: "geldmarktfonds", name: "Geldmarkt" };
    const zinsen = [1, 2].map((n) => ({
      ...EINKAUF,
      id: `55555555-5555-4555-8555-55555555555${n}`,
      bankkonto_id: FONDS.id,
      buchungstag: `2026-02-0${3 - n}`,
      betrag: "0.02",
      gegenueber: null,
      verwendungszweck: `Zinsen Tag ${n}`,
      gebuehr: "0.0012",
      vor_gebuehr: "0.0212",
    }));
    bildeApiNach({
      "/api/konten/bankkonten": [GIRO, FONDS],
      [SUCHE]: {
        ...liste([EINKAUF, zinsen[0], DOPPELT, zinsen[1]], 60),
        eintraege: 50,
        zinsmonate: [
          { umsatz_ids: zinsen.map((z) => z.id), betrag: "0.04", gebuehren: "0.0024" },
        ],
      },
    });
    const { container } = render(<Umsaetze />);
    const kopf = (await screen.findByText("Zinsen im Februar 2026")).closest("summary")!;
    expect(kopf.textContent).toContain("2 Tage · nach Abzug von 0,0024\u00a0€ Gebühren · Geldmarkt");
    expect(kopf.textContent).toContain("0,04\u00a0€");
    // Seiten zählen Zeilen der Liste, nicht Umsätze.
    expect(screen.queryByRole("button", { name: "Ältere" })).toBeNull();
    const aufklapper = kopf.closest("details")!;
    expect(aufklapper.open).toBe(false);
    const tage = within(aufklapper);
    expect(tage.getAllByRole("listitem", { hidden: true })).toHaveLength(2);
    aufklapper.open = true;
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(tage.getByRole("button", { name: "Zinsen Tag 1" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Zinsen vor Gebühren").nextSibling!.textContent).toBe(
      "0,0212\u00a0€",
    );
  });

  it("erfasst eine Ausgabe mit Minus", async () => {
    const pfad = `/api/konten/bankkonten/${GIRO.id}/umsaetze`;
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      [SUCHE]: liste([]),
      [pfad]: { id: EINKAUF.id },
    });
    render(<Umsaetze />);
    fireEvent.click(await screen.findByRole("button", { name: "Umsatz erfassen" }));
    const formular = screen.getByRole("form", { name: "Umsatz erfassen" });
    fireEvent.change(within(formular).getByLabelText("Betrag in Euro"), {
      target: { value: "-5" },
    });
    fireEvent.submit(formular);
    expect(await within(formular).findByText(/^Der Betrag ist ungültig/)).toBeTruthy();
    fireEvent.change(within(formular).getByLabelText("Betrag in Euro"), {
      target: { value: "7,9" },
    });
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, pfad)).toMatchObject([{ betrag: "-7.9", notiz: null }]),
    );
  });

  it("fragt am Tag des angegebenen Stands, ob der Umsatz darin enthalten war", async () => {
    const pfad = `/api/konten/bankkonten/${GIRO.id}/umsaetze`;
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [{ ...GIRO, bekannt_am: "2026-02-03", bekannt_offen: true }],
      [SUCHE]: liste([]),
      [pfad]: { id: EINKAUF.id },
    });
    const { container } = render(<Umsaetze />);
    fireEvent.click(await screen.findByRole("button", { name: "Umsatz erfassen" }));
    const formular = screen.getByRole("form", { name: "Umsatz erfassen" });
    fireEvent.change(within(formular).getByLabelText("Betrag in Euro"), { target: { value: "5" } });
    expect(within(formular).queryByRole("radio")).toBeNull();
    fireEvent.change(within(formular).getByLabelText("Tag"), { target: { value: "2026-02-03" } });
    expect(await barrieren(container)).toEqual([]);
    fireEvent.submit(formular);
    expect(await within(formular).findByText(/^Sage noch, ob der Umsatz/)).toBeTruthy();
    fireEvent.click(within(formular).getByLabelText("Nein, er kam erst danach"));
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, pfad)).toMatchObject([
        { betrag: "-5", im_stand_enthalten: false },
      ]),
    );
  });

  it("korrigiert über einen neuen Umsatz und storniert erst nach Rückfrage", async () => {
    const pfad = `/api/konten/umsaetze/${EINKAUF.id}`;
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      [SUCHE]: liste([EINKAUF]),
      [`${pfad}/korrektur`]: { id: DOPPELT.id },
      [`${pfad}/storno`]: LEER,
    });
    render(<Umsaetze />);
    fireEvent.click(await screen.findByRole("button", { name: "Beispielmarkt" }));
    fireEvent.click(screen.getByRole("button", { name: "Stornieren" }));
    expect(screen.getByText(/bleibt als storniert erhalten/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Nein, zurück" }));
    expect(anfragen(attrappe).some((a) => a.url.endsWith("/storno"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Korrigieren" }));
    const formular = screen.getByRole("form", { name: "Umsatz korrigieren" });
    expect(within(formular).getByLabelText<HTMLInputElement>("Betrag in Euro").value).toBe("12,50");
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, `${pfad}/korrektur`)).toMatchObject([
        { betrag: "-12.50", gegenueber: "Beispielmarkt" },
      ]),
    );
  });

  it("lässt über eine mögliche Dublette entscheiden", async () => {
    const pfad = `/api/konten/umsaetze/${DOPPELT.id}/dublette`;
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      [SUCHE]: liste([DOPPELT]),
      [pfad]: LEER,
    });
    render(<Umsaetze />);
    fireEvent.click(await screen.findByRole("button", { name: "Doppelt, zählt nicht" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, pfad)).toEqual([{ ist_dublette: true }]),
    );
  });

  it("sagt, welchem Umsatz eine Zeile gleicht", async () => {
    const gleicht = {
      id: EINKAUF.id,
      buchungstag: "2026-02-01",
      gegenueber: "Beispielmarkt",
      verwendungszweck: null,
      herkunft: "hand",
      stand: "gebucht",
      selbe_datei: false,
    };
    bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      [SUCHE]: liste([
        { ...DOPPELT, gleicht },
        { ...DOPPELT, id: "a", gleicht: { ...gleicht, herkunft: "import" } },
        { ...DOPPELT, id: "b", gleicht: { ...gleicht, herkunft: "import", selbe_datei: true } },
        { ...DOPPELT, id: "c", stand: "dublette", gleicht },
        {
          ...DOPPELT,
          id: "d",
          stand: "dublette",
          gleicht: { ...gleicht, gegenueber: null, stand: "storniert" },
        },
        { ...DOPPELT, id: "e", stand: "dublette", gleicht: { ...gleicht, stand: "storniert" } },
      ]),
    });
    render(<Umsaetze />);
    const hand = "Gleicher Betrag wie der Umsatz vom 01.02.2026, „Beispielmarkt“, den du von Hand";
    expect(await screen.findByText(new RegExp(`^${hand}.*wenn du entscheidest\\.$`))).toBeTruthy();
    expect(screen.getByText(/„Beispielmarkt“, aus einem früheren Auszug\./)).toBeTruthy();
    expect(screen.getByText(/^Diese Zeile steht in derselben Datei noch einmal\./)).toBeTruthy();
    // Auch eine bestätigte Dublette lässt sich zurücknehmen.
    const bestaetigt = screen.getByText(/von Hand erfasst hast\. Zählt nicht\.$/).parentElement!;
    expect(within(bestaetigt).getAllByRole("button")).toHaveLength(1);
    const storniert = "Der gleiche Umsatz vom 01.02.2026";
    expect(screen.getByText(`${storniert} ist inzwischen storniert. Zählt nicht.`)).toBeTruthy();
    expect(
      screen.getByText(`${storniert}, „Beispielmarkt“, ist inzwischen storniert. Zählt nicht.`),
    ).toBeTruthy();
  });

  it("setzt die Kategorie in der Zeile und bietet eine Regel für jedes Mal an", async () => {
    const pfad = `/api/konten/umsaetze/${EINKAUF.id}/kategorien`;
    const regel = { kategorie_id: STROM.id, suchtext: "Beispielmarkt", sucht_in: "gegenueber" };
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      "/api/konten/kategorien": [STROM, MIETE],
      [SUCHE]: liste([EINKAUF]),
      [pfad]: LEER,
      "POST /api/konten/regeln": { id: "regel" },
      "GET /api/konten/regeln": [{ ...regel, id: "regel", treffer: 3, reihenfolge: 1 }],
      "/api/konten/regeln/anwendung": { zugeordnet: 3 },
    });
    const { container } = render(<Umsaetze />);
    const wahl = () => screen.getByRole<HTMLSelectElement>("combobox", { name: /^Kategorie: / });
    await screen.findByRole("option", { name: "Strom" });
    const vorher = (await koerper(attrappe, SUCHE)).length;
    fireEvent.change(wahl(), { target: { value: STROM.id } });
    fireEvent.click(
      await screen.findByRole("button", { name: "Für „Beispielmarkt“ immer verwenden" }),
    );
    expect(await koerper(attrappe, pfad)).toEqual([
      { teile: [{ kategorie_id: STROM.id, betrag: "-12.50" }] },
    ]);
    // Die Liste bleibt stehen, sonst verlöre die Auswahl den Fokus.
    expect(wahl().value).toBe(STROM.id);
    expect((await koerper(attrappe, SUCHE)).length).toBe(vorher);
    const formular = screen.getByRole("form", { name: "Regel" });
    expect(await barrieren(container)).toEqual([]);
    fireEvent.submit(formular);
    fireEvent.click(await screen.findByRole("button", { name: "Auf 3 Umsätze anwenden" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "/api/konten/regeln/anwendung")).toEqual([
        { regel_id: "regel" },
      ]),
    );
    const angelegt = anfragen(attrappe).filter(
      (a) => a.method === "POST" && a.url.endsWith("/regeln"),
    );
    expect(await angelegt[0]!.json()).toEqual(regel);
  });

  it("gibt mehreren Umsätzen zusammen eine Kategorie", async () => {
    const zweiter = { ...EINKAUF, id: "55555555-5555-4555-8555-555555555555" };
    const einnahme = { ...EINKAUF, id: "e", betrag: "9.00", buchungstag: "2026-01-31" };
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO, FREMD],
      "/api/konten/kategorien": [STROM, MIETE],
      [SUCHE]: liste([EINKAUF, zweiter, DOPPELT, einnahme]),
      "/api/konten/umsaetze/kategorie": LEER,
    });
    const { container } = render(<Umsaetze />);
    await screen.findByRole("heading", { name: "Februar 2026" });
    expect(screen.getByRole("heading", { name: "Januar 2026" })).toBeTruthy();
    // Eine mögliche Dublette bekommt keine Kategorie und keinen Haken.
    expect(screen.getAllByRole("checkbox", { name: /^Auswählen/ })).toHaveLength(3);
    fireEvent.click(screen.getByLabelText(/^Alle auf dieser Seite/));
    const formular = screen.getByRole("form", { name: "Ausgewählte Umsätze" });
    expect(within(formular).getByText(/^Einnahmen und Ausgaben haben/)).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: /9,00/ }));
    expect(within(formular).getByText("2 ausgewählt")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.submit(formular);
    expect(await within(formular).findByText("Wähle, was mit den Umsätzen geschehen soll.")).toBeTruthy();
    fireEvent.change(within(formular).getByRole("combobox"), { target: { value: MIETE.id } });
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, "/api/konten/umsaetze/kategorie")).toEqual([
        { umsatz_ids: [EINKAUF.id, zweiter.id], kategorie_id: MIETE.id },
      ]),
    );
    await waitFor(() => expect(screen.queryByText("2 ausgewählt")).toBeNull());
  });

  it("warnt vor dem Ersetzen vorhandener Kategorien und wählt nur die übrigen", async () => {
    const teil = { kategorie_id: STROM.id, name: "Strom", betrag: "-12.50" };
    const eine = { ...EINKAUF, id: "f1", kategorien: [teil] };
    const zwei = {
      ...EINKAUF,
      id: "f2",
      kategorien: [
        { ...teil, betrag: "-10.00" },
        { kategorie_id: MIETE.id, name: "Miete", betrag: "-2.50" },
      ],
    };
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      "/api/konten/kategorien": [STROM, MIETE],
      [SUCHE]: liste([EINKAUF, eine, zwei]),
      "/api/konten/umsaetze/kategorie": LEER,
    });
    render(<Umsaetze />);
    const haken = await screen.findAllByRole("checkbox", { name: /^Auswählen/ });
    fireEvent.click(haken[0]!);
    expect(screen.queryByText(/schon eine Kategorie/)).toBeNull();
    fireEvent.click(haken[1]!);
    expect(screen.getByText("1 davon hat schon eine Kategorie. Sie wird ersetzt.")).toBeTruthy();
    fireEvent.click(haken[2]!);
    expect(
      screen.getByText(
        "2 davon haben schon eine Kategorie, 1 ist aufgeteilt. Beides wird ersetzt.",
      ),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Nur die ohne Kategorie" }));
    expect(screen.getByText("1 ausgewählt")).toBeTruthy();
    const formular = screen.getByRole("form", { name: "Ausgewählte Umsätze" });
    fireEvent.change(within(formular).getByRole("combobox"), { target: { value: MIETE.id } });
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, "/api/konten/umsaetze/kategorie")).toEqual([
        { umsatz_ids: [EINKAUF.id], kategorie_id: MIETE.id },
      ]),
    );
  });

  it("ordnet als Umschichtung ein und bietet auch dafür eine Regel an", async () => {
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      "/api/konten/kategorien": [STROM],
      [SUCHE]: liste([EINKAUF]),
      "/api/konten/umsaetze/umschichtung": LEER,
      "POST /api/konten/regeln": { id: "regel" },
      "GET /api/konten/regeln": [],
    });
    const { container } = render(<Umsaetze />);
    fireEvent.change(await screen.findByRole("combobox", { name: /^Kategorie: / }), {
      target: { value: "umschichtung" },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: "Für „Beispielmarkt“ immer verwenden" }),
    );
    expect(await koerper(attrappe, "/api/konten/umsaetze/umschichtung")).toEqual([
      { umsatz_ids: [EINKAUF.id] },
    ]);
    expect(screen.queryByRole("combobox", { name: /^Kategorie: / })).toBeNull();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.submit(screen.getByRole("form", { name: "Regel" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "/api/konten/regeln")).toEqual([
        { kategorie_id: null, suchtext: "Beispielmarkt", sucht_in: "gegenueber" },
      ]),
    );
  });

  it("übernimmt einen Vorschlag für eine Umschichtung", async () => {
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      "/api/konten/kategorien": [STROM],
      [SUCHE]: liste([{ ...EINKAUF, vorschlag: { kategorie_id: null, name: null } }]),
      "/api/konten/umsaetze/umschichtung": LEER,
    });
    render(<Umsaetze />);
    fireEvent.click(await screen.findByRole("button", { name: /^Vorschlag „Umschichtung“/ }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "/api/konten/umsaetze/umschichtung")).toHaveLength(1),
    );
    // Die Regel gibt es schon.
    expect(screen.queryByRole("button", { name: /immer verwenden/ })).toBeNull();
  });

  it("verschiebt Umsätze in einen Topf, auch Umbuchungen", async () => {
    const umbuchung = {
      ...EINKAUF,
      id: "u",
      zuordnung: { art: "umbuchung", verknuepft: [], gegenkonto_id: TOPF.id, umtausch: null },
    };
    const pfad = `/api/konten/bankkonten/${TOPF.id}/verschiebung`;
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO, TOPF],
      "/api/konten/kategorien": [STROM],
      [SUCHE]: liste([EINKAUF, umbuchung]),
      [pfad]: { verschoben: 2 },
    });
    const { container } = render(<Umsaetze />);
    // Ein Topf steht mit dem Namen seines Kontos da.
    expect(await screen.findByText("Umbuchung: Alltag: Notgroschen")).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/^Alle auf dieser Seite/));
    const formular = screen.getByRole("form", { name: "Ausgewählte Umsätze" });
    const wahl = within(formular).getByRole<HTMLSelectElement>("combobox");
    expect([...wahl.options].map((o) => o.text)).toEqual(["Topf wählen", "Notgroschen"]);
    expect(await barrieren(container)).toEqual([]);
    fireEvent.change(wahl, { target: { value: `topf:${TOPF.id}` } });
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, pfad)).toEqual([{ umsatz_ids: [EINKAUF.id, "u"] }]),
    );
  });

  it("verschiebt einen einzelnen Umsatz zurück und nennt Beginn und Gebühr", async () => {
    const pfad = `/api/konten/bankkonten/${GIRO.id}/verschiebung`;
    const imTopf = {
      ...EINKAUF,
      bankkonto_id: TOPF.id,
      begonnen_am: "2026-02-01",
      gebuehr: "2.50",
    };
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO, TOPF],
      "/api/konten/kategorien": [],
      [SUCHE]: liste([imTopf]),
      [pfad]: { verschoben: 1 },
    });
    render(<Umsaetze />);
    fireEvent.click(await screen.findByRole("button", { name: "Beispielmarkt" }));
    const angaben = [...document.querySelectorAll("dl > div")].map((z) => z.textContent);
    expect(angaben).toContain("Begonnen am01.02.2026");
    expect(angaben).toContain("Gebühr2,50\u00a0€, im Betrag schon abgezogen");
    expect(angaben).toContain("KontoAlltag: Notgroschen");
    fireEvent.click(screen.getByRole("button", { name: "In einen Topf verschieben" }));
    fireEvent.change(screen.getByLabelText("Topf"), { target: { value: GIRO.id } });
    fireEvent.submit(screen.getByRole("form", { name: "Verschieben" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, pfad)).toEqual([{ umsatz_ids: [EINKAUF.id] }]),
    );
  });

  it("zählt aktive Filter am Knopf für schmale Fenster", async () => {
    bildeApiNach({ "/api/konten/bankkonten": [GIRO], [SUCHE]: liste([EINKAUF]) });
    render(<Umsaetze kontoId={GIRO.id} />);
    const knopf = await screen.findByRole("button", { name: "Filter (1)" });
    expect(knopf.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(knopf);
    fireEvent.change(screen.getByLabelText("Von"), { target: { value: "2026-02-01" } });
    expect(screen.getByRole("button", { name: "Filter (2)" }).getAttribute("aria-expanded")).toBe(
      "true",
    );
  });
});
