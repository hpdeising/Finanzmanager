// SPDX-License-Identifier: AGPL-3.0-or-later
// Kontenliste und Kontoauszug (Fachkonzept Kap. 4.5, 5.8, 8, E-68, E-76). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { formatiereDatum, heute } from "../../kern/datum";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Kontoauszug } from "./Kontoauszug";
import { Konten } from "./Konten";
import { FREMD, GIRO } from "./testkonten";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LISTE = "/api/konten/bankkonten";
const IMPORTE = `${LISTE}/${GIRO.id}/importe`;
const IMPORT = {
  id: "55555555-5555-4555-8555-555555555555",
  dateiformat: "camt053",
  angelegt_am: "2026-02-04T10:00:00Z",
  zeilen: 3,
  gebucht: 2,
  moegliche_dubletten: 1,
  storniert: 0,
  von: "2026-02-01",
  bis: "2026-02-03",
  schlusssaldo: "87.50",
  schlusssaldo_am: "2026-02-03",
  berechnet: "80.00",
};

const KARTE = {
  ...GIRO,
  art: "kreditkarte",
  iban: null,
  bekannter_stand: "-250.00",
};
const VORSCHAU = {
  zeilen: 3,
  waehrung: "EUR",
  moegliche_dubletten: 1,
  von: "2025-02-01",
  bis: "2026-02-03",
  vorher: { anfang_am: "2026-01-01", anfangsbestand: "100.00", stand_heute: "87.50" },
  nachher: { anfang_am: "2025-02-01", anfangsbestand: "412.30", stand_heute: "87.50" },
  frage: null,
  schlusssaldo: "87.50",
  schlusssaldo_am: "2026-02-03",
  abweichung: null,
  saldo_hinweis: null,
};

async function waehleDatei() {
  const datei = new File(["<Document/>"], "auszug.xml", { type: "text/xml" });
  fireEvent.change(await screen.findByLabelText("Datei"), { target: { files: [datei] } });
  fireEvent.submit(screen.getByRole("form", { name: "Datei wählen" }));
  return screen.findByRole("form", { name: "Vorschau" });
}

const gesendet = (attrappe: ReturnType<typeof bildeApiNach>, methode: string) =>
  anfragen(attrappe).filter((a) => a.method === methode);

describe("Konten", () => {
  it("sagt ohne Konto, was zuerst zu tun ist", async () => {
    bildeApiNach({ [LISTE]: [] });
    const { container } = render(<Konten />);
    expect(await screen.findByText(/^Noch kein Konto. Lege zuerst eines an/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("zeigt Stand und Hinweise und lässt fremde Konten in Ruhe", async () => {
    bildeApiNach({ [LISTE]: [GIRO, FREMD] });
    const { container } = render(<Konten />);
    const eigen = (await screen.findByText("Alltag")).closest("li")!;
    expect(eigen.textContent).toContain("−12,50\u00a0€");
    expect(eigen.textContent).toContain("Girokonto · Musterbank · DE02 1203 0000 0000 2020 51");
    expect(within(eigen).getByText("1 Umsatz vielleicht doppelt")).toBeTruthy();
    const fremd = screen.getByText("Urlaub").closest("li")!;
    expect(within(fremd).getByText("Von einer anderen Person")).toBeTruthy();
    expect(within(fremd).queryByRole("button", { name: /Konto ändern/ })).toBeNull();
    expect(await barrieren(container)).toEqual([]);
  });

  it("legt ein Konto mit dem Stand von heute an, nicht sichtbar für andere", async () => {
    const attrappe = bildeApiNach({ [LISTE]: [] });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Konto anlegen" }));
    fireEvent.change(screen.getByLabelText("Name"), {
      target: { value: "Karte" },
    });
    fireEvent.change(screen.getByLabelText("Kontostand in Euro"), {
      target: { value: "−1.080,5" },
    });
    expect(screen.getByLabelText<HTMLInputElement>("Stand vom").value).toBe(heute());
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
    const koerper = JSON.parse(await gesendet(attrappe, "POST")[0]!.clone().text()) as object;
    expect(koerper).toMatchObject({
      art: "giro",
      name: "Karte",
      bank: null,
      bekannter_stand: "-1080.5",
      bekannt_am: heute(),
      sichtbar: false,
      geschlossen_am: null,
    });
  });

  it("nimmt den offenen Betrag einer Kreditkarte ohne Minus", async () => {
    const pfad = `${LISTE}/${KARTE.id}`;
    const attrappe = bildeApiNach({
      [LISTE]: [KARTE],
      [pfad]: () => new Response(null, { status: 204 }),
    });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Konto ändern" }));
    const feld = screen.getByLabelText<HTMLInputElement>("Offener Betrag in Euro");
    expect(feld.value).toBe("250,00");
    fireEvent.change(feld, { target: { value: "310,40" } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(gesendet(attrappe, "PUT")).toHaveLength(1));
    expect(await gesendet(attrappe, "PUT")[0]!.json()).toMatchObject({
      bekannter_stand: "-310.40",
      bekannt_am: "2025-12-31",
    });
  });

  it("legt ein Konto ohne bekannten Stand an und sagt, was dann gilt", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [{ ...GIRO, bekannter_stand: null, bekannt_am: null }],
    });
    const { container } = render(<Konten />);
    expect(await screen.findByText("Kontostand nicht angegeben")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Konto anlegen" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Neu" } });
    fireEvent.click(screen.getByLabelText("Ich kenne den Stand nicht"));
    expect(screen.queryByLabelText("Kontostand in Euro")).toBeNull();
    expect(screen.getByText(/^Das Konto beginnt mit 0,00 € vor dem ersten Umsatz/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
    expect(await gesendet(attrappe, "POST")[0]!.json()).toMatchObject({
      bekannter_stand: null,
      bekannt_am: null,
    });
  });

  it("zeigt einen Tag in der Zukunft als Fehler am Feld und begrenzt den Kalender", async () => {
    bildeApiNach({ [LISTE]: [] });
    const { container } = render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Konto anlegen" }));
    const feld = screen.getByLabelText<HTMLInputElement>("Stand vom");
    expect(feld.max).toBe(heute());
    expect(feld.getAttribute("aria-invalid")).toBeNull();
    fireEvent.change(feld, { target: { value: "2999-01-01" } });
    const text = `Der Tag darf nicht in der Zukunft liegen. Heute ist der ${formatiereDatum(heute())}.`;
    const fehler = screen.getByText(text).closest("p")!;
    expect(feld.parentElement!.contains(fehler)).toBe(true);
    expect(feld.getAttribute("aria-invalid")).toBe("true");
    expect(feld.getAttribute("aria-describedby")).toContain(fehler.id);
    expect(await barrieren(container)).toEqual([]);
  });
});

describe("Kontoauszug", () => {
  it("zeigt zuerst die Vorschau und liest erst danach ein", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO],
      [`GET ${IMPORTE}`]: [],
      [`POST ${IMPORTE}`]: { id: IMPORT.id },
      [`${IMPORTE}/vorschau`]: VORSCHAU,
      "/api/import/csv-profile": [],
    });
    const { container } = render(<Kontoauszug kontoId={GIRO.id} />);
    const formular = await waehleDatei();
    expect(gesendet(attrappe, "POST").map((a) => new URL(a.url).pathname)).toEqual([
      `${IMPORTE}/vorschau`,
    ]);
    const angaben = [...formular.querySelectorAll("dl > div")].map((z) => z.textContent);
    expect(angaben).toEqual([
      "Zeitraum der Datei01.02.2025 bis 03.02.2026",
      "Inhalt3 Umsätze, davon 1 vielleicht doppelt; er zählt erst nach deiner Entscheidung",
      "Beginn des Kontos01.02.2025 (bisher 01.01.2026)",
      "Berechneter Anfangsbestand412,30\u00a0€ (bisher 100,00\u00a0€)",
      "Stand heute87,50\u00a0€",
    ]);
    expect(screen.getByText("Der Saldo der Datei passt zum berechneten Stand.")).toBeTruthy();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.submit(formular);
    expect(await screen.findByText(/^Der Auszug ist eingelesen/)).toBeTruthy();
    const einlesen = gesendet(attrappe, "POST").at(-1)!;
    expect(new URL(einlesen.url).pathname).toBe(IMPORTE);
    expect(await einlesen.text()).toBe("<Document/>");
  });

  it("fragt nach dem Tag des Stands und liest ohne Antwort nicht ein", async () => {
    const frage = { tag: "2026-02-03", umsaetze: 2, enthalten: 2, antwort: "offen" };
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO],
      [`GET ${IMPORTE}`]: [],
      [`${IMPORTE}/vorschau`]: { ...VORSCHAU, frage, schlusssaldo: null },
      "/api/import/csv-profile": [],
    });
    const { container } = render(<Kontoauszug kontoId={GIRO.id} />);
    const formular = await waehleDatei();
    expect(
      within(formular).getByRole("group", {
        name: "Du hast den Kontostand vom 03.02.2026 angegeben. Waren die 2 Umsätze der Datei von diesem Tag darin schon enthalten?",
      }),
    ).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.submit(formular);
    expect(await screen.findByText(/^Beantworte zuerst die Frage/)).toBeTruthy();
    expect(gesendet(attrappe, "POST")).toHaveLength(1);
    fireEvent.click(within(formular).getByLabelText("Nein, erst danach gekommen"));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(2));
    const zweite = new URL(gesendet(attrappe, "POST")[1]!.url);
    expect(zweite.pathname).toBe(`${IMPORTE}/vorschau`);
    expect(zweite.searchParams.get("im_stand_enthalten")).toBe("false");
  });

  it("sagt, wenn der Saldo der Datei die Frage beantwortet", async () => {
    const frage = { tag: "2026-02-03", umsaetze: 3, enthalten: 1, antwort: "datei" };
    bildeApiNach({
      [LISTE]: [GIRO],
      [IMPORTE]: [],
      [`${IMPORTE}/vorschau`]: { ...VORSCHAU, frage },
      "/api/import/csv-profile": [],
    });
    render(<Kontoauszug kontoId={GIRO.id} />);
    await waehleDatei();
    expect(screen.getByText(/Laut Saldo der Datei waren davon 1 im angegebenen Stand/)).toBeTruthy();
    expect(screen.queryByRole("radio")).toBeNull();
  });

  it("nennt Tag und Differenz und übernimmt den Stand nur auf Wunsch", async () => {
    const abweichung = {
      tag: "2026-02-02",
      laut_datei: "95.00",
      berechnet: "100.00",
      differenz: "-5.00",
    };
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO],
      [`GET ${IMPORTE}`]: [],
      [`POST ${IMPORTE}`]: { id: IMPORT.id },
      [`${IMPORTE}/vorschau`]: { ...VORSCHAU, abweichung },
      "/api/import/csv-profile": [],
    });
    render(<Kontoauszug kontoId={GIRO.id} />);
    const formular = await waehleDatei();
    expect(formular.textContent).toContain(
      "Am 02.02.2026 nennt die Datei 95,00\u00a0€, berechnet sind 100,00\u00a0€. Das sind 5,00\u00a0€ Unterschied.",
    );
    const haken = within(formular).getByRole<HTMLInputElement>("checkbox", {
      name: /^Stand aus der Datei übernehmen: 87,50.€ am 03\.02\.2026$/,
    });
    expect(haken.checked).toBe(false);
    fireEvent.click(haken);
    await waitFor(() => expect(haken.checked).toBe(true));
    fireEvent.submit(formular);
    await screen.findByText(/^Der Auszug ist eingelesen/);
    const uebernehmen = gesendet(attrappe, "POST").map((a) =>
      new URL(a.url).searchParams.get("stand_uebernehmen"),
    );
    expect(uebernehmen).toEqual([null, "true", "true"]);
  });

  it("übernimmt den Stand eines früheren Imports erst nach Rückfrage", async () => {
    const pfad = `/api/konten/importe/${IMPORT.id}/stand`;
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO],
      [IMPORTE]: [IMPORT],
      "/api/import/csv-profile": [],
      [pfad]: () => new Response(null, { status: 204 }),
    });
    render(<Kontoauszug kontoId={GIRO.id} />);
    fireEvent.click(await screen.findByRole("button", { name: "Stand aus der Datei übernehmen" }));
    expect(screen.getByText(/^Der Kontostand vom 03.02.2026 ist dann 87,50/)).toBeTruthy();
    expect(gesendet(attrappe, "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Ja, übernehmen" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
  });

  it("vergleicht den Schlusssaldo und nimmt einen Import erst nach Rückfrage zurück", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO],
      [IMPORTE]: [IMPORT],
      "/api/import/csv-profile": [],
      [`/api/konten/importe/${IMPORT.id}/storno`]: () => new Response(null, { status: 204 }),
    });
    const { container } = render(<Kontoauszug kontoId={GIRO.id} />);
    expect(await screen.findByText(/Berechnet sind 80,00/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Import zurücknehmen" }));
    expect(gesendet(attrappe, "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Ja, zurücknehmen" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
  });

  it("bestätigt überlappende Zeilen zusammen und nennt vorher ihre Zahl", async () => {
    const pfad = `/api/konten/importe/${IMPORT.id}/dubletten`;
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO],
      [IMPORTE]: [{ ...IMPORT, moegliche_dubletten: 58, aus_frueherem_import: 57 }],
      "/api/import/csv-profile": [],
      [pfad]: () => new Response(null, { status: 204 }),
    });
    render(<Kontoauszug kontoId={GIRO.id} />);
    fireEvent.click(await screen.findByRole("button", { name: "Alle 57 als doppelt bestätigen" }));
    expect(screen.getByText(/^57 Umsätze stehen schon in einem früheren Auszug/)).toBeTruthy();
    expect(screen.getByText(/^Über einen Umsatz entscheidest du/)).toBeTruthy();
    expect(gesendet(attrappe, "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Ja, doppelt" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
    expect(await gesendet(attrappe, "POST")[0]!.json()).toEqual({ anzahl: 57 });
  });

  it("verlangt Datei und Profil und bietet für ein fremdes Konto kein Formular an", async () => {
    bildeApiNach({
      [LISTE]: [GIRO, FREMD],
      [IMPORTE]: [],
      [`${LISTE}/${FREMD.id}/importe`]: [],
      "/api/import/csv-profile": [],
    });
    render(<Kontoauszug kontoId={GIRO.id} />);
    fireEvent.click(await screen.findByRole("button", { name: "Weiter zur Vorschau" }));
    expect(await screen.findByText("Wähle eine Datei.")).toBeTruthy();
    cleanup();
    render(<Kontoauszug kontoId={FREMD.id} />);
    expect(await screen.findByText(/oder es gehört dir nicht/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Weiter zur Vorschau" })).toBeNull();
  });
});
