// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { widgetKomponente } from "../../kern/dashboard/register";
import { barrieren, bildeApiNach } from "../../testhilfen";
import "./widgets";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const D = "/api/verbindlichkeiten/dashboard";
const AKTE = {
  id: "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11",
  glaeubiger_name: "Muster Inkasso",
  aktenzeichen: "AZ-7",
};
const ANTWORTEN = {
  [`${D}/restschuld`]: {
    hauptforderung: "1000.00",
    zinsen: "12.34",
    kosten: "50.00",
    gesamt: "1062.34",
    nicht_berechnet: 1,
  },
  [`${D}/fristen`]: [
    {
      akte: AKTE,
      frist: {
        name: "Einspruch gegen Vollstreckungsbescheid",
        norm: "§ 700 Abs. 1, § 339 Abs. 1 ZPO",
        ende: "2025-07-04",
        art: "notfrist",
        hinweis: null,
      },
      ampel: "rot",
      tage_bis: 2,
    },
  ],
  [`${D}/raten`]: [
    {
      akte: AKTE,
      gezahlt: "200.00",
      restschuld: "800.00",
      fortschritt: 20,
      laufende_rate: "10.00",
      deckt_zinszuwachs_nicht: true,
    },
  ],
  [`${D}/zinszuwachs`]: { gesamt: "4.11", je_akte: [{ akte: AKTE, betrag: "4.11" }] },
  [`${D}/status`]: { anzahl: [{ status: "tituliert", anzahl: 2 }], nicht_berechnet: 0 },
  [`${D}/nachwirkung`]: {
    aufgaben: [
      {
        akte: AKTE,
        typ: "quittung_anfordern",
        norm: "§ 368 BGB",
        faellig_ab: "2025-06-01",
        information: false,
      },
    ],
    loeschdaten: [{ akte: AKTE, tag: "2027-07-01", norm: "§ 882e Abs. 1 ZPO" }],
  },
};

function zeige(name: string) {
  const Komponente = widgetKomponente(`verbindlichkeiten.${name}`);
  if (Komponente === undefined) {
    throw new Error(`Widget ${name} ist nicht registriert.`);
  }
  bildeApiNach(ANTWORTEN);
  return render(<Komponente titel={name} pfad={`${D}/${name}`} />);
}

describe("Widgets des Moduls Verbindlichkeiten", () => {
  it("Restschuld nach Gruppen, Beträge als Text", async () => {
    zeige("restschuld");
    expect(await screen.findByText("1.062,34 €")).toBeTruthy();
    expect(screen.getByText("12,34 €")).toBeTruthy();
    expect(screen.getByText(/1 Akte ohne Berechnung/)).toBeTruthy();
  });

  it("Fristen mit Ampel in Worten und Link zur Akte", async () => {
    zeige("fristen");
    expect(await screen.findByText("Rot")).toBeTruthy();
    expect(screen.getByText(/noch 2 Tage/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Muster Inkasso/ }).getAttribute("href")).toBe(
      `#/akten/${AKTE.id}`,
    );
  });

  it("Raten mit Fortschritt und Warnung", async () => {
    zeige("raten");
    expect(await screen.findByText("20 %")).toBeTruthy();
    expect(screen.getByText("Rate deckt Zinszuwachs nicht")).toBeTruthy();
  });

  it("Raten kompakt in vier Spalten; der Fortschritt steht unter dem Gezahlten", async () => {
    zeige("raten");
    await screen.findByText("20 %");
    const kopf = screen.getAllByRole("columnheader").map((z) => z.textContent);
    expect(kopf).toEqual(["Akte", "Gezahlt", "Restschuld", "Rate"]);
    const gezahlt = screen.getByText("20 %").closest("td");
    expect(gezahlt?.textContent).toContain("200,00 €");
    // Name und Aktenzeichen bilden einen Link; das Aktenzeichen trennt nicht am Bindestrich.
    const link = screen.getByRole("link", { name: "Muster Inkasso (AZ-7)" });
    expect(link.querySelector(".fm-ungetrennt")?.textContent).toBe("(AZ-7)");
  });

  it("Zinszuwachs pro Monat", async () => {
    zeige("zinszuwachs");
    expect((await screen.findAllByText("4,11 €")).length).toBe(2);
  });

  it("Akten nach Status", async () => {
    zeige("status");
    expect(await screen.findByText("Tituliert")).toBeTruthy();
    expect(screen.getByText("2")).toBeTruthy();
  });

  it("Nachwirkung mit offenen Aufgaben und Löschdaten", async () => {
    zeige("nachwirkung");
    expect(await screen.findByText(/Quittung/)).toBeTruthy();
    expect(screen.getByText(/01\.07\.2027/)).toBeTruthy();
  });

  it.each(["restschuld", "fristen", "raten", "zinszuwachs", "status", "nachwirkung"])(
    "%s hat keine automatisch erkennbaren Barrieren",
    async (name) => {
      const { container } = zeige(name);
      await screen.findAllByText(/./);
      await new Promise((r) => setTimeout(r, 20));
      expect(await barrieren(container)).toEqual([]);
    },
  );
});
