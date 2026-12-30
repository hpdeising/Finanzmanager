// SPDX-License-Identifier: AGPL-3.0-or-later
// Kontenliste und Kontoformular (Fachkonzept Kap. 4.5, 5.8, E-68, E-76). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { formatiereDatum, heute } from "../../kern/datum";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Konten } from "./Konten";
import { FREMD, GIRO } from "./testkonten";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LISTE = "/api/konten/bankkonten";
const KARTE = {
  ...GIRO,
  art: "kreditkarte",
  iban: null,
  bekannter_stand: "-250.00",
};
const gesendet = (attrappe: ReturnType<typeof bildeApiNach>, methode: string) =>
  anfragen(attrappe).filter((a) => a.method === methode);

describe("Konten", () => {
  it("sagt ohne Konto, was zuerst zu tun ist", async () => {
    bildeApiNach({ [LISTE]: [] });
    const { container } = render(<Konten />);
    expect(await screen.findByText(/^Noch kein Konto. Lies einen Kontoauszug ein/)).toBeTruthy();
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

  it("legt geschlossene Konten ans Ende, zugeklappt", async () => {
    const zu = { geschlossen_am: "2026-01-31", stand: "0.00", moegliche_dubletten: 0 };
    const alt = { ...GIRO, ...zu, id: "a1", name: "Altes Giro" };
    const darunter = { ...GIRO, ...zu, id: "a2", name: "Altes Tagesgeld", hauptkonto_id: "a1" };
    const summe = {
      betrag: "42.50",
      waehrung: "EUR",
      umgerechnet: false,
      unvollstaendig: false,
      ohne_stand: 0,
    };
    const haupt = { ...GIRO, id: "a3", name: "Reisen", summe };
    const dollar = { ...GIRO, id: "a4", name: "Reisen USD", hauptkonto_id: "a3", stand: "50.00" };
    const einzeln = { ...darunter, id: "a5", name: "Urlaub 2025", hauptkonto_id: "a3", stand: "5.00" };
    // Geschlossen, aber mit offenem Unterkonto: Es bleibt oben, sonst fehlte dieses.
    const halb = { ...alt, id: "a6", name: "Halb zu", summe };
    const offen = { ...GIRO, id: "a7", name: "Noch offen", hauptkonto_id: "a6" };
    bildeApiNach({ [LISTE]: [alt, darunter, haupt, dollar, einzeln, halb, offen] });
    const { container } = render(<Konten />);
    const kopf = await screen.findByText("Geschlossene Konten");
    const abschnitt = kopf.closest("details")!;
    expect(abschnitt.open).toBe(false);
    // Nach dem Abschnitt kommt kein Konto mehr.
    expect(abschnitt.parentElement!.lastElementChild).toBe(abschnitt);
    const namen = (e: Element) => [...e.querySelectorAll("a.fm-fett")].map((a) => a.textContent);
    expect(namen(abschnitt)).toEqual(["Altes Giro", "Altes Tagesgeld", "Urlaub 2025"]);
    expect(namen(abschnitt.previousElementSibling!)).toEqual([
      "Reisen",
      "Reisen USD",
      "Halb zu",
      "Noch offen",
    ]);
    expect(within(abschnitt).getByText(/Unterkonto von „Reisen“/)).toBeTruthy();
    expect(screen.getByText("Reisen").closest("li")!.textContent).toContain(
      "Mit geschlossenen Unterkonten",
    );
    expect(await barrieren(container)).toEqual([]);
  });

  it("zeigt ohne geschlossenes Konto keinen Abschnitt dafür", async () => {
    bildeApiNach({ [LISTE]: [GIRO] });
    render(<Konten />);
    await screen.findByText("Alltag");
    expect(screen.queryByText("Geschlossene Konten")).toBeNull();
  });

  it("zeigt am Geldmarktfonds die Entwicklung im gewählten Zeitraum", async () => {
    const fonds = { ...GIRO, art: "geldmarktfonds", name: "Geldmarkt USD", iban: null, waehrung: "USD" };
    const pfad = `${LISTE}/${GIRO.id}/entwicklung`;
    const werte = {
      von: "2026-01-01",
      bestand: "0.00",
      eingezahlt: "100.00",
      ausgezahlt: "40.02",
      zinsen: "0.0736",
      gebuehren: "0.0036",
      wechselkurs: "-1.25",
      kurs_fehlt_am: null,
    };
    const antworten: Record<string, unknown> = { [LISTE]: [fonds], [pfad]: werte };
    const attrappe = bildeApiNach(antworten);
    const { container } = render(<Konten />);
    const bereich = await screen.findByRole("region", { name: "Entwicklung von Geldmarkt USD" });
    const zeile = async (name: string) =>
      (await within(bereich).findByText(name)).nextSibling!.textContent;
    expect(await zeile("Eingezahlt")).toBe("100,00\u00a0USD");
    expect(await zeile("Ausgezahlt")).toBe("40,02\u00a0USD");
    expect(await zeile("Zinsen")).toBe("0,0736\u00a0USD");
    expect(await zeile("Gebühren")).toBe("0,0036\u00a0USD");
    expect(await zeile("Wechselkurs")).toBe("−1,25\u00a0€");
    expect(within(bereich).queryByText(/^Bestand am/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Töpfe: Geldmarkt USD" })).toBeNull();
    expect(await barrieren(container)).toEqual([]);
    antworten[pfad] = { ...werte, bestand: "20.00", wechselkurs: null, kurs_fehlt_am: "2026-03-04" };
    fireEvent.change(within(bereich).getByLabelText("Zeitraum"), {
      target: { value: "zwoelf_monate" },
    });
    expect(await zeile("Bestand am 01.01.2026")).toBe("20,00\u00a0USD");
    expect(await zeile("Wechselkurs")).toBe("Kurs fehlt");
    expect(within(bereich).getByText(/Für den 04\.03\.2026 gibt es keinen Wechselkurs/)).toBeTruthy();
    const anfrage = gesendet(attrappe, "POST").at(-1)!;
    expect(await anfrage.json()).toEqual({ zeitraum: "zwoelf_monate" });
  });

  it("nennt am Geldmarktfonds in Euro keinen Wechselkurs", async () => {
    const pfad = `${LISTE}/${GIRO.id}/entwicklung`;
    bildeApiNach({
      [LISTE]: [{ ...GIRO, art: "geldmarktfonds" }],
      [pfad]: {
        von: null,
        bestand: "0.00",
        eingezahlt: "5.00",
        ausgezahlt: "0.00",
        zinsen: "0.00",
        gebuehren: "0.00",
        wechselkurs: null,
        kurs_fehlt_am: null,
      },
    });
    render(<Konten />);
    expect(await screen.findByText("Eingezahlt")).toBeTruthy();
    expect(screen.queryByText("Wechselkurs")).toBeNull();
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
    fireEvent.click(await screen.findByRole("button", { name: "Konto ändern: Alltag" }));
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
