// SPDX-License-Identifier: AGPL-3.0-or-later
// Hauptkonto, Unterkonten und Töpfe in der Übersicht (Fachkonzept Kap. 5.10, E-78). Alle Werte sind
// erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Konten } from "./Konten";
import { FREMD, GIRO, TOPF } from "./testkonten";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LISTE = "/api/konten/bankkonten";
const HAUPT = {
  ...GIRO,
  stand: "60.00",
  stand_mit_toepfen: "100.00",
  summe: { betrag: "192.59", waehrung: "EUR", umgerechnet: true, unvollstaendig: false, ohne_stand: 0 },
};
const DOLLAR = {
  ...FREMD,
  eigen: true,
  sichtbar: false,
  name: "Reise",
  waehrung: "USD",
  stand: "100.00",
  hauptkonto_id: GIRO.id,
  umrechnung: { betrag: "92.59", kurs: "1.08", tag: "2026-12-23", eigener: false },
};
const LEER = () => new Response(null, { status: 204 });

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, methode: string, pfad: string) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method === methode && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

describe("Unterkonten", () => {
  it("zeigt das Hauptkonto mit Summe und darunter alles, was dazugehört", async () => {
    bildeApiNach({
      [LISTE]: [HAUPT, DOLLAR, TOPF],
      "/api/konten/wechselkurse": { zustimmung: null, waehrungen: [], eigene: [] },
    });
    const { container } = render(<Konten />);
    const zeile = (await screen.findByText("Alltag")).closest("li")!;
    expect(zeile.textContent).toContain("Zusammen 192,59\u00a0€");
    expect(within(zeile).getByText("Teils umgerechnet")).toBeTruthy();
    const unten = zeile.querySelector("details")!;
    expect(unten.open).toBe(true);
    expect(unten.querySelector("summary")!.textContent).toBe("1 Unterkonto, 1 Topf von Alltag");
    const zeilen = [...unten.querySelector("ul")!.children].map((z) => z.textContent!);
    expect(zeilen[0]).toBe("Dieses Konto allein100,00\u00a0€");
    expect(zeilen[1]).toContain("Notgroschen");
    expect(zeilen[1]).toContain("40,00\u00a0€");
    expect(zeilen[2]).toBe("Noch nicht zugeordnet60,00\u00a0€");
    expect(zeilen[3]).toContain("Reise100,00\u00a0USD");
    // Ein Topf hat keinen eigenen Stand bei der Bank, also fehlt auch keiner.
    expect(screen.queryByText("Kontostand nicht angegeben")).toBeNull();
    expect(await barrieren(container)).toEqual([]);
  });

  it("ordnet ein Konto einem Hauptkonto unter; wer es sieht, folgt daraus", async () => {
    const zweites = { ...GIRO, id: FREMD.id, name: "Zweites" };
    const pfad = `${LISTE}/${zweites.id}`;
    const attrappe = bildeApiNach({ [LISTE]: [GIRO, zweites], [pfad]: LEER });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Konto ändern: Zweites" }));
    const wahl = screen.getByLabelText<HTMLSelectElement>(/^Gehört zu/);
    expect([...wahl.options].map((o) => o.text)).toEqual(["Keinem anderen Konto", "Alltag"]);
    fireEvent.change(wahl, { target: { value: GIRO.id } });
    expect(screen.queryByLabelText(/^Für alle im Haushalt/)).toBeNull();
    expect(screen.getByText("Wer es sieht, richtet sich nach dem Hauptkonto.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", pfad)).toMatchObject([
        { hauptkonto_id: GIRO.id, topf: false },
      ]),
    );
  });

  it("ändert an einem Topf nur Name und Schließen", async () => {
    const pfad = `${LISTE}/${TOPF.id}`;
    const attrappe = bildeApiNach({ [LISTE]: [HAUPT, TOPF], [pfad]: LEER });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Topf ändern: Notgroschen" }));
    expect(screen.queryByLabelText("Kontostand in Euro")).toBeNull();
    expect(screen.queryByLabelText(/^IBAN/)).toBeNull();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Reserve" } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", pfad)).toMatchObject([
        { name: "Reserve", hauptkonto_id: GIRO.id, topf: true, bekannter_stand: null },
      ]),
    );
  });
});

describe("Töpfe", () => {
  const AUFTEILUNG = `${LISTE}/${GIRO.id}/aufteilung`;
  const VERTEILUNG = `${LISTE}/${GIRO.id}/verteilung`;

  it("teilt ein Konto nach seinen Umsätzen auf", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO],
      [`GET ${AUFTEILUNG}`]: {
        toepfe: [
          { name: "Urlaub", topf_id: null, umsaetze: 3, betrag: "30.00" },
          { name: "Rad", topf_id: null, umsaetze: 1, betrag: "5.00" },
        ],
        offen: 2,
        betrag_offen: "-7.00",
      },
      [`POST ${AUFTEILUNG}`]: LEER,
      [VERTEILUNG]: { tag: null, toepfe: [] },
    });
    const { container } = render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Töpfe: Alltag" }));
    const formular = await screen.findByRole("form", { name: "In Töpfe aufteilen" });
    expect(formular.textContent).toContain("2 Umsätze (−7,00\u00a0€) passen zu keinem Topf");
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(within(formular).getByLabelText(/^Rad: 1 Umsatz/));
    fireEvent.change(within(formular).getByLabelText("Name für „Urlaub“"), {
      target: { value: "Ferien" },
    });
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, "POST", AUFTEILUNG)).toEqual([
        {
          toepfe: [
            { vorschlag: "Urlaub", name: "Ferien" },
            { vorschlag: "Rad", name: null },
          ],
        },
      ]),
    );
  });

  it("verteilt den bekannten Stand auf Töpfe und legt einen von Hand an", async () => {
    const attrappe = bildeApiNach({
      [`GET ${LISTE}`]: [HAUPT, TOPF],
      [`POST ${LISTE}`]: { id: "neu" },
      [AUFTEILUNG]: { toepfe: [], offen: 0, betrag_offen: "0.00" },
      [`GET ${VERTEILUNG}`]: {
        tag: "2026-02-03",
        toepfe: [{ topf_id: TOPF.id, angegeben: true }],
      },
      [`PUT ${VERTEILUNG}`]: LEER,
    });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Töpfe: Alltag" }));
    const staende = await screen.findByRole("form", { name: "Stände angeben" });
    fireEvent.submit(staende);
    expect(await within(staende).findByText("Gib mindestens einen Stand neu an.")).toBeTruthy();
    const feld = within(staende).getByLabelText<HTMLInputElement>(/^Notgroschen in Euro/);
    expect(feld.value).toBe("40,00");
    fireEvent.change(feld, { target: { value: "55,5" } });
    fireEvent.submit(staende);
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", VERTEILUNG)).toEqual([
        { toepfe: [{ topf_id: TOPF.id, stand: "55.5" }] },
      ]),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Töpfe: Alltag" }));
    const anlegen = await screen.findByRole("form", { name: "Topf anlegen" });
    fireEvent.change(within(anlegen).getByLabelText("Name"), { target: { value: "Rad" } });
    fireEvent.submit(anlegen);
    await waitFor(async () =>
      expect(await koerper(attrappe, "POST", LISTE)).toMatchObject([
        { name: "Rad", hauptkonto_id: GIRO.id, topf: true, waehrung: "EUR" },
      ]),
    );
  });

  it("rechnen am Konto in fremder Währung den ganzen Kontostand um, nicht nur den Rest", async () => {
    const kurs = { kurs: "2.00", tag: "2026-01-30", eigener: false };
    const dollar = {
      ...GIRO,
      waehrung: "USD",
      stand: "20.00",
      stand_mit_toepfen: "100.00",
      umrechnung: { ...kurs, betrag: "10.00" },
      umrechnung_mit_toepfen: { ...kurs, betrag: "50.00" },
    };
    bildeApiNach({ [LISTE]: [dollar, { ...TOPF, waehrung: "USD", stand: "80.00" }] });
    render(<Konten />);
    expect((await screen.findByText(/^Umgerechnet/)).textContent).toMatch(/^Umgerechnet 50,00\u00a0€/);
  });

  describe("denen Entnahmen fehlen", () => {
    const KONTO = { ...GIRO, stand: "-400.00", stand_mit_toepfen: "100.00" };
    const A = { ...TOPF, name: "Topf A", stand: "300.00", anfangsbestand: "0.00", stand_unklar: true };
    const B = { ...A, id: FREMD.id, name: "Topf B", stand: "200.00" };
    const ANGEGEBEN = {
      ...A,
      stand: "60.00",
      stand_unklar: false,
      bekannter_stand: "-240.00",
      bekannt_am: "2026-02-02",
      anfangsbestand: "-240.00",
    };
    const verteilung = (a: boolean, b: boolean) => ({
      tag: "2026-02-03",
      toepfe: [
        { topf_id: A.id, angegeben: a },
        { topf_id: B.id, angegeben: b },
      ],
    });

    it("zeigen statt des Betrags „Stand unklar“ und einen Hinweis mit Knopf", async () => {
      bildeApiNach({ [LISTE]: [KONTO, A, B] });
      const { container } = render(<Konten />);
      const zeile = (await screen.findByText("Topf A")).closest("li")!;
      expect(zeile.textContent).toBe(
        "Topf AÄndernStand unklarEingezahlt abzüglich zugeordneter Entnahmen: 300,00\u00a0€",
      );
      // Der Stand des Kontos und der Rest bleiben, wie sie sind.
      expect(screen.getByText("Alltag").closest("li")!.textContent).toContain("Alltag100,00\u00a0€");
      expect(screen.getByText("Noch nicht zugeordnet").closest("li")!.textContent).toBe(
        "Noch nicht zugeordnet−400,00\u00a0€",
      );
      expect(screen.getByText(/^Die Bank nennt/).textContent).toBe(
        "Die Bank nennt bei Entnahmen nicht, aus welchem Topf sie kamen. Entnahmen über mindestens" +
          " 400,00\u00a0€ sind noch keinem Topf zugeordnet. Gib an, wie viel in jedem Topf liegt.",
      );
      expect(screen.getByRole("button", { name: "Stände angeben: Alltag" })).toBeTruthy();
      expect(await barrieren(container)).toEqual([]);
    });

    it.each(["0.00", "50.00"])("zeigen bei einem Rest von %s ihren Betrag wie bisher", async (rest) => {
      bildeApiNach({ [LISTE]: [{ ...KONTO, stand: rest }, { ...A, stand_unklar: false }] });
      render(<Konten />);
      const zeile = (await screen.findByText("Topf A")).closest("li")!;
      expect(zeile.textContent).toBe("Topf AÄndern300,00\u00a0€");
      expect(screen.queryByText(/^Die Bank nennt/)).toBeNull();
      expect(screen.queryByRole("button", { name: /^Stände angeben/ })).toBeNull();
    });

    const ALLE_ANGEGEBEN = /^Die Töpfe enthalten zusammen/;
    const FEHLEN = /^Die Bank nennt/;
    const NICHT_ZUGEORDNETE = { name: "Nicht zugeordnete Umsätze ansehen in Alltag" };

    // Überzogen: Die Töpfe sind leer, das Konto steht im Minus. Spätere Entnahme: Es fehlt ein Topf.
    it.each([
      ["überzogenes Konto", "0.00", "-50.00"],
      ["spätere Entnahme ohne Namen", "150.00", "100.00"],
    ])("nennen mit Angabe für alle beide möglichen Gründe: %s", async (_, stand, zusammen) => {
      const konto = { ...KONTO, stand: "-50.00", stand_mit_toepfen: zusammen };
      bildeApiNach({ [LISTE]: [konto, { ...ANGEGEBEN, stand }] });
      const { container } = render(<Konten />);
      expect((await screen.findByText(ALLE_ANGEGEBEN)).textContent).toBe(
        "Die Töpfe enthalten zusammen 50,00\u00a0€ mehr als das Konto. Entweder ist das Konto" +
          " überzogen, oder seit deiner Angabe kamen Entnahmen dazu, bei denen die Bank keinen" +
          " Topf nennt. Dann ordne sie einem Topf zu oder gib die Stände neu an.",
      );
      expect(screen.queryByText(FEHLEN)).toBeNull();
      expect(screen.getByRole("button", { name: "Stände angeben: Alltag" })).toBeTruthy();
      expect(screen.getByRole("link", NICHT_ZUGEORDNETE).getAttribute("href")).toBe(
        `#/konten/umsaetze/${GIRO.id}`,
      );
      expect(await barrieren(container)).toEqual([]);
    });

    it("behalten mit Angabe nur für einen Teil den bisherigen Hinweis", async () => {
      bildeApiNach({ [LISTE]: [{ ...KONTO, stand: "-160.00" }, ANGEGEBEN, B] });
      render(<Konten />);
      expect(await screen.findByText(FEHLEN)).toBeTruthy();
      expect(screen.queryByText(ALLE_ANGEGEBEN)).toBeNull();
      expect(screen.queryByRole("link", NICHT_ZUGEORDNETE)).toBeNull();
    });

    it("nennen bei einem Rest von null und ohne offenen Topf keinen Hinweis", async () => {
      bildeApiNach({ [LISTE]: [{ ...KONTO, stand: "0.00" }, ANGEGEBEN] });
      render(<Konten />);
      await screen.findByText("Topf A");
      expect(screen.queryByText(ALLE_ANGEGEBEN)).toBeNull();
      cleanup();
      const zu = { ...ANGEGEBEN, stand: "0.00", geschlossen_am: "2026-02-01" };
      bildeApiNach({ [LISTE]: [{ ...KONTO, stand: "-50.00" }, zu] });
      render(<Konten />);
      await screen.findByText("Topf A");
      expect(screen.queryByText(ALLE_ANGEGEBEN)).toBeNull();
      expect(screen.queryByText(FEHLEN)).toBeNull();
    });

    it("sagen bei einem fremden Konto nur, was es sein kann", async () => {
      const fremd = { ...KONTO, eigen: false, stand: "-50.00" };
      bildeApiNach({ [LISTE]: [fremd, { ...ANGEGEBEN, eigen: false }] });
      render(<Konten />);
      const text = (await screen.findByText(ALLE_ANGEGEBEN)).textContent;
      expect(text).toContain("seit der Angabe ihrer Stände");
      expect(text).not.toContain("ordne");
      expect(screen.queryByRole("link", NICHT_ZUGEORDNETE)).toBeNull();
    });

    it("beginnen im Formular leer, und der Rest rechnet laufend mit", async () => {
      const pfad = `${LISTE}/${GIRO.id}/verteilung`;
      const attrappe = bildeApiNach({
        [`GET ${LISTE}`]: [{ ...KONTO, stand: "-160.00" }, ANGEGEBEN, B],
        [`GET ${pfad}`]: verteilung(true, false),
        [`PUT ${pfad}`]: LEER,
      });
      const { container } = render(<Konten />);
      fireEvent.click(await screen.findByRole("button", { name: "Stände angeben: Alltag" }));
      const formular = await screen.findByRole("form", { name: "Stände angeben" });
      expect(await barrieren(container)).toEqual([]);
      // Der Knopf öffnet nur dieses Formular.
      expect(screen.queryByRole("form", { name: "Topf anlegen" })).toBeNull();
      const a = within(formular).getByLabelText<HTMLInputElement>(/^Topf A/);
      const b = within(formular).getByLabelText<HTMLInputElement>(/^Topf B/);
      expect([a.value, b.value]).toEqual(["60,00", ""]);
      const rest = within(formular).getByRole("status");
      expect(rest.textContent).toBe(
        "Danach noch nicht zugeordnet−160,00\u00a0€Töpfe ohne Angabe bleiben unklar.",
      );
      fireEvent.submit(formular);
      expect(await within(formular).findByText("Gib mindestens einen Stand neu an.")).toBeTruthy();
      fireEvent.change(b, { target: { value: "50" } });
      expect(rest.textContent).toBe(
        "Danach noch nicht zugeordnet−10,00\u00a0€Das ist zusammen mehr, als auf dem Konto liegt.",
      );
      fireEvent.change(b, { target: { value: "5o" } });
      expect(rest.textContent).toBe("Danach noch nicht zugeordnet–");
      fireEvent.submit(formular);
      expect(await within(formular).findByText("Der Stand von „Topf B“ ist ungültig.")).toBeTruthy();
      fireEvent.change(b, { target: { value: "40" } });
      expect(rest.textContent).toBe("Danach noch nicht zugeordnet0,00\u00a0€");
      // Gelöscht gilt wieder, was die Umsätze ergeben: 300 statt 60.
      fireEvent.change(a, { target: { value: "" } });
      expect(rest.textContent).toContain("−240,00\u00a0€");
      fireEvent.change(a, { target: { value: "60,00" } });
      fireEvent.submit(formular);
      await waitFor(async () =>
        expect(await koerper(attrappe, "PUT", pfad)).toEqual([
          { toepfe: [{ topf_id: B.id, stand: "40" }] },
        ]),
      );
    });

    it("nennen ohne Kontostand zuerst diesen und bei fremden Konten keinen Knopf", async () => {
      const ohne = { ...KONTO, bekannter_stand: null, bekannt_am: null };
      bildeApiNach({ [LISTE]: [ohne, A] });
      render(<Konten />);
      expect((await screen.findByText(/^Die Umsätze der Töpfe/)).textContent).toContain(
        "Gib ihn zuerst beim Konto an",
      );
      expect(screen.queryByRole("button", { name: /^Stände angeben/ })).toBeNull();
      cleanup();
      bildeApiNach({ [LISTE]: [{ ...KONTO, eigen: false }, { ...A, eigen: false }] });
      render(<Konten />);
      expect((await screen.findByText(/^Die Bank nennt/)).textContent).not.toContain("Gib an");
      expect(screen.queryByRole("button", { name: /^Stände angeben/ })).toBeNull();
    });
  });
});
