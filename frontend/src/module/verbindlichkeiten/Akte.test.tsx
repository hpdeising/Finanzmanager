// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Akte } from "./Akte";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ID = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const DETAIL = {
  id: ID,
  stichtag: "2025-06-30",
  glaeubiger_id: "5d0f4a3e-1c2b-4a9d-8e7f-6a5b4c3d2e1f",
  glaeubiger_name: "Muster Inkasso",
  aktenzeichen: [
    {
      id: "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
      stelle: "glaeubiger",
      aktenzeichen: "AZ-7",
      vertreter: null,
    },
  ],
  vertreter: null,
  titel: [],
  eroeffnet_am: "2024-03-01",
  verbraucherdarlehen: false,
  oeffentlich_rechtlich: false,
  parameter: {
    anrechnung: "bgb_367",
    reihenfolge: null,
    tageszaehlung: "act_365",
    zinsbeginn: "genannter_tag",
    zahltag: "alter_betrag",
    teilung: "kalender",
    teilungstage: [],
  },
  bestandteile: [
    {
      kennung: "hauptforderung",
      art: "hauptforderung",
      betrag: "1000.00",
      entstanden_am: "2024-01-15",
      faellig_am: null,
      kenntnis_am: null,
      zinsregeln: [],
      aufgeteilt_am: null,
    },
  ],
  ereignisse: [
    {
      id: "9a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
      typ: "zahlung",
      datum: "2025-02-03",
      versaeumnisurteil: false,
      bekanntgabe_am: null,
      gericht_land: null,
      betrag: "150.00",
      storniert: false,
    },
  ],
  berechnung: {
    hauptforderung: "850.00",
    zinsen: "12.34",
    kosten: "0.00",
    restschuld: "862.34",
    ueberzahlung: "0.00",
    nebenforderung: "0.00",
    abschnitte: [],
  },
  fristen: [
    {
      name: "Widerspruch gegen Mahnbescheid",
      norm: "§ 692 Abs. 1 Nr. 3, § 694 Abs. 1 ZPO",
      ausloeser: "zustellung_mahnbescheid",
      ende: "2025-03-17",
      art: "prozessual",
      warnstufen: [],
      hinweis: null,
    },
  ],
  verjaehrung: [],
  verjaehrung_ohne_behauptete_titel: null,
  verjaehrung_pflichthinweis: "Verjährung tritt nicht von selbst ein.",
  hinweis_oeffentlich_rechtlich: null,
  status: {
    status: "mahnverfahren",
    merkmale: [],
    aufgaben: [],
    ausgeglichen_am: null,
    hinweise: [],
    warnungen: [],
  },
  hinweise: [],
  loeschung: { moeglich: false, ereignisse: 1, dokumente: 0, wiedervorlagen: 0, glaeubiger: true },
  irrtuemlich: { geschlossen: false, moeglich: true, stornos: 3, grund: null },
  stufe: "eigentuemer",
  fehlende_angaben: null,
};
const OHNE_BUCHUNGEN = {
  ...DETAIL,
  bestandteile: [],
  ereignisse: [],
  berechnung: null,
  loeschung: { moeglich: true, ereignisse: 1, dokumente: 2, wiedervorlagen: 3, glaeubiger: true },
  irrtuemlich: {
    geschlossen: false,
    moeglich: false,
    stornos: 0,
    grund: "Die Akte hat keine Buchungen; sie lässt sich endgültig löschen.",
  },
};
const IRRTUEMLICH = {
  ...DETAIL,
  fristen: [],
  verjaehrung: [],
  berechnung: null,
  status: {
    status: "geschlossen",
    merkmale: [],
    aufgaben: [],
    ausgeglichen_am: null,
    hinweise: ["Als irrtümlich angelegt geschlossen; alle Buchungen sind storniert."],
    warnungen: [],
  },
  irrtuemlich: {
    geschlossen: true,
    moeglich: false,
    stornos: 0,
    grund: "Die Akte ist schon als irrtümlich angelegt geschlossen.",
  },
};

describe("Akte", () => {
  it("zeigt Restschuld, Status, Fristen und Zahlungen", async () => {
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
    render(<Akte id={ID} />);
    expect(await screen.findByRole("heading", { name: "Muster Inkasso" })).toBeTruthy();
    expect(screen.getByText("862,34 €")).toBeTruthy();
    expect(screen.getByText("Mahnverfahren")).toBeTruthy();
    expect(screen.getByText("17.03.2025")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Stornieren" })).toBeTruthy();
    expect(screen.getByText("Verjährung tritt nicht von selbst ein.")).toBeTruthy();
  });

  it("zeigt die Bestandteile als Tabelle, die Kennung nur, wo sie mehr sagt als die Art", async () => {
    const mitBestandteilen = {
      ...DETAIL,
      bestandteile: [
        ...DETAIL.bestandteile,
        {
          kennung: "kosten-mahnung-2",
          art: "kosten_vorgerichtlich",
          betrag: "45.50",
          entstanden_am: null,
          faellig_am: "2024-03-01",
          kenntnis_am: null,
          zinsregeln: [{ typ: "fest", satz: "4.5", aufschlag: null, ab: "2024-03-02", bis: null }],
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: mitBestandteilen });
    render(<Akte id={ID} />);
    const tabelle = (await screen.findByText("Bestandteile der Akte")).closest("table");
    expect(tabelle).toBeTruthy();
    const kopf = [...(tabelle?.querySelectorAll("thead th") ?? [])].map((z) => z.textContent);
    expect(kopf).toEqual(["Bezeichnung", "Betrag", "Entstanden am", "Fällig am", "Zinsen"]);
    const zeilen = [...(tabelle?.querySelectorAll("tbody tr") ?? [])].map((zeile) =>
      [...zeile.children].map((z) => z.textContent),
    );
    expect(zeilen).toEqual([
      ["Hauptforderung", "1.000,00 €", "15.01.2024", "–", "–"],
      [
        "Vorgerichtliche Kostenkosten-mahnung-2",
        "45,50 €",
        "–",
        "01.03.2024",
        "Fester Jahreszins laut Titel oder Vertrag: 4,5 % ab 02.03.2024",
      ],
    ]);
  });

  it("zeigt bei einem behaupteten Titel beide Varianten als ungeklärt", async () => {
    const zeile = {
      gegenstand: "hauptforderung",
      bestandteil: "hauptforderung",
      beginn: "2022-05-18",
      hemmungstage: 0,
      neubeginn: null,
      hinweise: [],
    };
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        verjaehrung: [
          {
            ...zeile,
            fall: "rechtskraeftig_festgestellt",
            ende: "2052-05-17",
            norm: "§ 197 Abs. 1 Nr. 3, § 201 BGB; § 700 Abs. 1 ZPO",
            warnstufen: ["2052-04-17"],
            ampel: "gruen",
            tage_bis: 9999,
          },
        ],
        verjaehrung_ohne_behauptete_titel: [
          {
            ...zeile,
            fall: "nicht_tituliert",
            ende: "2024-12-31",
            norm: "§§ 195, 199 Abs. 1 BGB",
            warnstufen: ["2024-12-01"],
            ampel: "gelb",
            tage_bis: 30,
          },
        ],
      },
    });
    render(<Akte id={ID} />);
    const mit = (await screen.findByText("Verjährung mit dem behaupteten Titel")).closest("table");
    const ohne = screen.getByText("Verjährung ohne den behaupteten Titel").closest("table");
    expect(mit?.textContent).toContain("17.05.2052");
    expect(ohne?.textContent).toContain("31.12.2024");
    expect(ohne?.textContent).not.toContain("17.05.2052");
    // Jede Variante hat ihre eigene Ampel.
    expect(mit?.querySelector("tbody td")?.textContent).toBe("Grün");
    expect(ohne?.querySelector("tbody td")?.textContent).toBe("Gelb");
    expect(ohne?.textContent).toContain("31.12.2024, noch 30 Tage");
    expect(screen.queryByText("Verjährung je Gegenstand")).toBeNull();
    const hinweis = screen.getByText(/Die Verjährung ist ungeklärt\./).textContent;
    expect(hinweis).toContain("Kopie des Titels");
    // Entscheidung vom 19.12.2026.
    expect(hinweis).toContain(
      "Bis dahin zählt bei der Warnung vor einem Ratenangebot schon das frühere Ende.",
    );
    expect(hinweis).not.toContain("rechne mit dem früheren Ende");
    expect(screen.getAllByText("ungeklärt")).toHaveLength(2);
    expect(
      screen.getByRole("heading", { name: "Ohne den behaupteten Titel ungeklärt" }),
    ).toBeTruthy();
    const verweise = screen.getAllByRole("link", { name: "Schreiben entwerfen" });
    expect(verweise.map((a) => a.getAttribute("href"))).toEqual([
      `#/akten/${ID}/schreiben`,
      `#/akten/${ID}/schreiben`,
    ]);
    const abschnitt = document.querySelector('section[aria-labelledby="verjaehrung"]');
    expect(await barrieren(abschnitt as HTMLElement)).toEqual([]);
  });

  describe("dasselbe Ende mit und ohne den behaupteten Titel (Entscheidung vom 18.12.2026)", () => {
    const zeile = {
      bestandteil: "hauptforderung",
      beginn: "2022-05-18",
      hemmungstage: 0,
      neubeginn: null,
      hinweise: [],
      fall: "nicht_tituliert",
      norm: "§§ 195, 199 Abs. 1 BGB",
    };
    const zinsen = {
      ...zeile,
      gegenstand: "hauptforderung: Zinsen 2022",
      ende: "2025-12-31",
      warnstufen: ["2025-12-01"],
      ampel: "gelb",
      tage_bis: 30,
    };

    /** Ampel, Gegenstand und Ende je Zeile. */
    function zeilen(tabelle: Element | null | undefined) {
      return [...(tabelle?.querySelectorAll("tbody tr") ?? [])].map((z) =>
        [...z.children].slice(0, 3).map((zelle) => zelle.textContent),
      );
    }

    it("zeigt ein gleiches Ende nur einmal, mit Zusatz, und ein verschiedenes in beiden", async () => {
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...DETAIL,
          verjaehrung: [
            {
              ...zeile,
              gegenstand: "hauptforderung",
              fall: "rechtskraeftig_festgestellt",
              ende: "2052-05-17",
              warnstufen: ["2052-04-17"],
              ampel: "gruen",
              tage_bis: 9497,
            },
            zinsen,
          ],
          verjaehrung_ohne_behauptete_titel: [
            {
              ...zeile,
              gegenstand: "hauptforderung",
              ende: "2024-12-31",
              warnstufen: ["2024-12-01"],
              ampel: "rot",
              tage_bis: -335,
            },
            zinsen,
          ],
        },
      });
      render(<Akte id={ID} />);
      const mit = (await screen.findByText("Verjährung mit dem behaupteten Titel")).closest(
        "table",
      );
      const ohne = screen.getByText("Verjährung ohne den behaupteten Titel").closest("table");
      // Ein gleiches Ende hat eine Ampel, mit Zusatz; ein verschiedenes je Variante eine eigene.
      expect(zeilen(mit)).toEqual([
        ["Grün", "Hauptforderung", "17.05.2052, noch 9497 Tage"],
        [
          "Gelb",
          "Hauptforderung: Zinsen 2022",
          "31.12.2025, noch 30 Tagemit und ohne Titel gleich",
        ],
      ]);
      expect(zeilen(ohne)).toEqual([["Rot", "Hauptforderung", "31.12.2024, abgelaufen"]]);
      expect(screen.getAllByText("mit und ohne Titel gleich")).toHaveLength(1);
      const abschnitt = document.querySelector('section[aria-labelledby="verjaehrung"]');
      expect(await barrieren(abschnitt as HTMLElement)).toEqual([]);
    });

    it("lässt die Variante ohne den Titel weg, wenn alle Enden gleich sind", async () => {
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...DETAIL,
          verjaehrung: [zinsen],
          verjaehrung_ohne_behauptete_titel: [zinsen],
        },
      });
      render(<Akte id={ID} />);
      const mit = (await screen.findByText("Verjährung mit dem behaupteten Titel")).closest(
        "table",
      );
      expect(zeilen(mit)).toEqual([
        [
          "Gelb",
          "Hauptforderung: Zinsen 2022",
          "31.12.2025, noch 30 Tagemit und ohne Titel gleich",
        ],
      ]);
      expect(screen.getAllByText("Gelb")).toHaveLength(1);
      expect(screen.queryByText("Verjährung ohne den behaupteten Titel")).toBeNull();
      expect(screen.queryByRole("heading", { name: /Ohne den behaupteten Titel/ })).toBeNull();
    });

    it("nennt ein offenes Ende in beiden Varianten", async () => {
      const offen = { ...zinsen, ende: null, warnstufen: [], ampel: null, tage_bis: null };
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...DETAIL,
          verjaehrung: [offen],
          verjaehrung_ohne_behauptete_titel: [offen],
        },
      });
      render(<Akte id={ID} />);
      const mit = (await screen.findByText("Verjährung mit dem behaupteten Titel")).closest(
        "table",
      );
      const ohne = screen.getByText("Verjährung ohne den behaupteten Titel").closest("table");
      expect(zeilen(mit)).toEqual([["–", "Hauptforderung: Zinsen 2022", "offen"]]);
      expect(zeilen(ohne)).toEqual([["–", "Hauptforderung: Zinsen 2022", "offen"]]);
    });
  });

  it("zeigt bei einer öffentlich-rechtlichen Forderung den Hinweis statt Fristen und Verjährung", async () => {
    const hinweis =
      "Für öffentlich-rechtliche Forderungen berechnet der Finanzmanager weder Verjährung noch" +
      " Rechtsbehelfsfristen. Trag Fristen als Wiedervorlage ein.";
    const attrappe = bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        oeffentlich_rechtlich: true,
        fristen: null,
        verjaehrung: null,
        hinweis_oeffentlich_rechtlich: hinweis,
      },
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
      [`PUT /api/verbindlichkeiten/akten/${ID}/oeffentlich-rechtlich`]: new Response(null, {
        status: 204,
      }),
    });
    const { container } = render(<Akte id={ID} />);
    expect(await screen.findAllByText(hinweis)).toHaveLength(2);
    expect(screen.getByText(/· öffentlich-rechtlich/)).toBeTruthy();
    expect(screen.queryByText("17.03.2025")).toBeNull();
    expect(screen.queryByText("Keine Fristen.")).toBeNull();
    expect(screen.queryByText("Verjährung tritt nicht von selbst ein.")).toBeNull();
    // Restschuld und Status wie bei jeder Akte.
    expect(screen.getByText("862,34 €")).toBeTruthy();
    expect(screen.getByText("Mahnverfahren")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(
      screen.getByRole("button", { name: "Kennzeichen „öffentlich-rechtlich“ entfernen" }),
    );
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "PUT")).toBe(true));
    const put = anfragen(attrappe).find((a) => a.method === "PUT");
    expect(put!.url).toMatch(/\/oeffentlich-rechtlich$/);
    expect(JSON.parse(await put!.text())).toEqual({ oeffentlich_rechtlich: false });
  });

  it("kennzeichnet eine Akte als öffentlich-rechtlich, aber nicht mit der Stufe „lesen“", async () => {
    const attrappe = bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
      [`PUT /api/verbindlichkeiten/akten/${ID}/oeffentlich-rechtlich`]: new Response(null, {
        status: 204,
      }),
    });
    render(<Akte id={ID} />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Als öffentlich-rechtlich kennzeichnen" }),
    );
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "PUT")).toBe(true));
    const put = anfragen(attrappe).find((a) => a.method === "PUT");
    expect(JSON.parse(await put!.text())).toEqual({ oeffentlich_rechtlich: true });
    cleanup();
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: { ...DETAIL, stufe: "lesen" },
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} />);
    expect(await screen.findByText(/Du darfst sie nur lesen/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /öffentlich-rechtlich/ })).toBeNull();
  });

  it("zeigt an jedem Ende der Verjährung die Ampel, wie das Backend sie liefert", async () => {
    const zeile = {
      bestandteil: "hauptforderung",
      fall: "nicht_tituliert",
      beginn: "2022-01-01",
      hemmungstage: 0,
      neubeginn: null,
      norm: "§§ 195, 199 Abs. 1 BGB",
      hinweise: [],
    };
    const ende = (gegenstand: string, datum: string, ampel: string, tage_bis: number) => ({
      ...zeile,
      gegenstand: `hauptforderung: ${gegenstand}`,
      ende: datum,
      warnstufen: [],
      ampel,
      tage_bis,
    });
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        verjaehrung: [
          ende("ohne Warnung", "2026-12-31", "gruen", 31),
          ende("ab 30 Tagen", "2026-12-30", "gelb", 30),
          ende("am letzten Tag", "2026-11-30", "rot", 0),
          ende("abgelaufen", "2026-11-29", "rot", -1),
        ],
      },
    });
    render(<Akte id={ID} />);
    const tabelle = (await screen.findByText("Verjährung je Gegenstand")).closest("table");
    const zeilen = [...(tabelle?.querySelectorAll("tbody tr") ?? [])].map((z) =>
      [...z.children].slice(0, 3).map((zelle) => zelle.textContent),
    );
    expect(zeilen).toEqual([
      ["Grün", "Hauptforderung: ohne Warnung", "31.12.2026, noch 31 Tage"],
      ["Gelb", "Hauptforderung: ab 30 Tagen", "30.12.2026, noch 30 Tage"],
      ["Rot", "Hauptforderung: am letzten Tag", "30.11.2026, heute"],
      ["Rot", "Hauptforderung: abgelaufen", "29.11.2026, abgelaufen"],
    ]);
    // Dieselbe Darstellung wie im Fristen-Widget: Abzeichen mit Farbe und Wort.
    const abzeichen = [...(tabelle?.querySelectorAll("tbody .kern-badge") ?? [])];
    expect(abzeichen.map((a) => a.className)).toEqual([
      "kern-badge kern-badge--success",
      "kern-badge kern-badge--warning",
      "kern-badge kern-badge--danger",
      "kern-badge kern-badge--danger",
    ]);
    expect(await barrieren(tabelle as HTMLElement)).toEqual([]);
  });

  it("benennt den Gegenstand der Verjährung wie die Bestandteile", async () => {
    const zeile = {
      fall: "nicht_tituliert",
      beginn: "2025-01-01",
      ende: "2027-12-31",
      hemmungstage: 0,
      neubeginn: null,
      norm: "§§ 195, 199 Abs. 1 BGB",
      warnstufen: ["2027-12-01"],
      ampel: "gruen",
      tage_bis: 1000,
      hinweise: [],
    };
    const mitVerjaehrung = {
      ...DETAIL,
      bestandteile: [
        ...DETAIL.bestandteile,
        {
          kennung: "kosten-mahnung-2",
          art: "kosten_vorgerichtlich",
          betrag: "45.50",
          entstanden_am: null,
          faellig_am: "2024-03-01",
          kenntnis_am: null,
          zinsregeln: [],
        },
      ],
      verjaehrung: [
        { ...zeile, gegenstand: "hauptforderung", bestandteil: "hauptforderung" },
        {
          ...zeile,
          gegenstand: "hauptforderung: Zinsen 2024",
          bestandteil: "hauptforderung",
          hinweise: ["Neubeginn am 03.02.2025 (§ 212 Abs. 1 BGB)."],
        },
        { ...zeile, gegenstand: "kosten-mahnung-2", bestandteil: "kosten-mahnung-2" },
        {
          ...zeile,
          gegenstand: "kosten-mahnung-2: Zinsen bis Titulierung",
          bestandteil: "kosten-mahnung-2",
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: mitVerjaehrung });
    render(<Akte id={ID} />);
    const tabelle = (await screen.findByText("Verjährung je Gegenstand")).closest("table");
    expect(tabelle).toBeTruthy();
    const zeilen = [...(tabelle?.querySelectorAll("tbody tr") ?? [])].map((zeile) =>
      [...zeile.children].map((z) => z.textContent),
    );
    expect(zeilen.map((z) => z[1])).toEqual([
      "Hauptforderung",
      "Hauptforderung: Zinsen 2024",
      "Vorgerichtliche Kostenkosten-mahnung-2",
      "Vorgerichtliche Kosten: Zinsen bis Titulierungkosten-mahnung-2",
    ]);
    const kennungen = [...(tabelle?.querySelectorAll("tbody th .kern-body--small") ?? [])];
    expect(kennungen.map((k) => k.textContent)).toEqual(["kosten-mahnung-2", "kosten-mahnung-2"]);
    expect(zeilen[1]?.[4]).toBe("Neubeginn am 03.02.2025 (§ 212 Abs. 1 BGB).");
    expect(tabelle?.textContent).not.toContain("kosten_vorgerichtlich");
    expect(await barrieren(tabelle as HTMLElement)).toEqual([]);
  });

  it("nennt den Tag der Eröffnung und zeigt Rechtsgrund, Notiz und Einschätzung", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/texte`]: {
        rechtsgrund: "Werkvertrag",
        notiz: null,
        einschaetzung: null,
        nicht_lesbar: [],
      },
    });
    render(<Akte id={ID} />);
    expect(await screen.findByText(/eröffnet am 01\.03\.2024/)).toBeTruthy();
    expect(await screen.findByText("Werkvertrag")).toBeTruthy();
    expect(
      screen.getByRole("heading", { name: "Rechtsgrund, Notiz und Einschätzung" }),
    ).toBeTruthy();
  });

  it("verlinkt die Angaben zum Gläubiger", async () => {
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
    render(<Akte id={ID} />);
    const link = await screen.findByRole("link", { name: "Angaben zum Gläubiger" });
    expect(link.getAttribute("href")).toBe(`#/glaeubiger/${DETAIL.glaeubiger_id}`);
  });

  it("verlinkt die Schreiben zur Akte", async () => {
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
    render(<Akte id={ID} />);
    const link = await screen.findByRole("link", { name: "Schreiben entwerfen" });
    expect(link.getAttribute("href")).toBe(`#/akten/${ID}/schreiben`);
  });

  it("verlinkt die Chronik; Schriftverkehr steht dort, nicht in der Tabelle", async () => {
    const mitSchriftverkehr = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "3c2b1a0f-9e8d-4c7b-a6f5-e4d3c2b1a0f9",
          typ: "anerkenntnis",
          datum: "2025-03-04",
          uhrzeit: "14:05",
          storniert: false,
        },
        {
          id: "2b1a0f9e-8d7c-4b6a-95e4-d3c2b1a0f9e8",
          typ: "schriftverkehr",
          datum: "2025-03-04",
          uhrzeit: "09:30",
          richtung: "eingehend",
          art: "Brief",
          storniert: false,
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: mitSchriftverkehr });
    render(<Akte id={ID} />);
    const link = await screen.findByRole("link", { name: "Chronik und Schriftverkehr" });
    expect(link.getAttribute("href")).toBe(`#/akten/${ID}/chronik`);
    expect(screen.getByText(/Ein Schriftverkehr steht/).textContent).toBe(
      "Ein Schriftverkehr steht in der Chronik.",
    );
    expect(screen.getByText("04.03.2025, 14:05 Uhr")).toBeTruthy();
    const tabelle = screen.getByText("04.03.2025, 14:05 Uhr").closest("table")!;
    expect(tabelle.textContent).not.toContain("Schriftverkehr");
    expect(tabelle.querySelectorAll("tbody tr")).toHaveLength(2);
  });

  it("zeigt die Rate eines Ratenplans", async () => {
    const mitRatenplan = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "8b7a6c5d-4e3f-4a2b-9c1d-0e9f8a7b6c5d",
          typ: "ratenplan_vereinbart",
          datum: "2025-01-02",
          versaeumnisurteil: false,
          bekanntgabe_am: null,
          gericht_land: null,
          betrag: null,
          rate: "50.00",
          storniert: false,
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: mitRatenplan });
    render(<Akte id={ID} />);
    expect(await screen.findByText("Rate 50,00 €")).toBeTruthy();
  });

  it("zeigt Umfang und Betrag am Merkmal und am Ereignis des Bestreitens (E-57)", async () => {
    const bestritten = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "6c5b4a39-2817-4f06-9e5d-4c3b2a190807",
          typ: "forderung_bestritten",
          datum: "2025-03-01",
          versaeumnisurteil: false,
          bekanntgabe_am: null,
          gericht_land: null,
          betrag: null,
          rate: null,
          umfang: "teilweise",
          bestritten_betrag: "250.50",
          storniert: false,
        },
      ],
      status: {
        ...DETAIL.status,
        merkmale: ["bestritten"],
        bestreiten: { seit: "2025-03-01", umfang: "teilweise", betrag: "250.50" },
      },
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: bestritten });
    render(<Akte id={ID} />);
    expect(
      await screen.findByText("Bestritten (teilweise bestritten: 250,50 €, seit 01.03.2025)"),
    ).toBeTruthy();
    // Angabe, keine Rechengröße: in der Spalte Betrag steht nichts.
    const zeile = screen.getByText("teilweise bestritten: 250,50 €").closest("tr")!;
    expect(zeile.querySelector(".kern-table__cell--numeric")!.textContent).toBe("–");
  });

  it("zeigt Angebot und Vereinbarung eines Vergleichs am Merkmal und am Ereignis (E-58)", async () => {
    const ereignis = {
      versaeumnisurteil: false,
      bekanntgabe_am: null,
      gericht_land: null,
      storniert: false,
    };
    const vergleich = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          ...ereignis,
          id: "5b4a3928-1706-4f95-8e4d-3b2a19080706",
          typ: "vergleich_angeboten",
          datum: "2025-03-01",
          betrag: "600.00",
          rate: null,
          von: "glaeubiger",
          gueltig_bis: "2025-07-31",
        },
        {
          ...ereignis,
          id: "4a392817-0605-4e84-9d3c-2a1908070605",
          typ: "vergleich_vereinbart",
          datum: "2025-04-01",
          betrag: "550.00",
          rate: "50.00",
          zahlbar_bis: "2025-12-31",
        },
      ],
      status: {
        ...DETAIL.status,
        merkmale: ["vergleich_offen", "vergleich_vereinbart"],
        vergleichsangebot: {
          seit: "2025-03-01",
          von: "glaeubiger",
          betrag: "600.00",
          gueltig_bis: "2025-07-31",
        },
        vergleich: {
          seit: "2025-04-01",
          betrag: "550.00",
          zahlbar_bis: "2025-12-31",
          rate: "50.00",
        },
      },
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: vergleich });
    render(<Akte id={ID} />);
    expect(
      await screen.findByText(
        "Vergleich angeboten (600,00 €, vom Gläubiger, gültig bis 31.07.2025, seit 01.03.2025), " +
          "Vergleich vereinbart (550,00 €, zahlbar bis 31.12.2025, Rate 50,00 €, seit 01.04.2025)",
      ),
    ).toBeTruthy();
    const angebot = screen.getByText("vom Gläubiger, gültig bis 31.07.2025").closest("tr")!;
    expect(angebot.querySelector(".kern-table__cell--numeric")!.textContent).toBe("600,00 €");
    const vereinbart = screen.getByText("zahlbar bis 31.12.2025, Rate 50,00 €").closest("tr")!;
    expect(vereinbart.querySelector(".kern-table__cell--numeric")!.textContent).toBe("550,00 €");
  });

  it("zeigt Umfang und Bestandteile eines Erlasses am Ereignis (E-58)", async () => {
    const erlass = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "3928170a-0605-4e84-9d3c-2a1908070605",
          typ: "erlass",
          datum: "2025-05-20",
          versaeumnisurteil: false,
          bekanntgabe_am: null,
          gericht_land: null,
          storniert: false,
          betrag: "50.00",
          umfang: "betrag",
          bestandteile: ["hauptforderung"],
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: erlass });
    render(<Akte id={ID} />);
    const zeile = (await screen.findByText("ein Betrag, nur auf: Hauptforderung")).closest("tr")!;
    expect(zeile.textContent).toContain("Erlass");
    expect(zeile.querySelector(".kern-table__cell--numeric")!.textContent).toBe("50,00 €");
  });

  it("schlägt nach bezahltem Vergleich den Erlass des Rests vor und bucht erst auf Klick", async () => {
    const bezahlt = {
      ...DETAIL,
      status: {
        ...DETAIL.status,
        merkmale: ["vergleich_vereinbart"],
        vergleich: {
          seit: "2025-04-01",
          betrag: "550.00",
          zahlbar_bis: "2025-12-31",
          rate: null,
          rest_erlassen: true,
        },
      },
    };
    const attrappe = bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: bezahlt,
      [`POST /api/verbindlichkeiten/akten/${ID}/ereignisse`]: { id: "e1" },
    });
    render(<Akte id={ID} />);
    expect(await screen.findByText(/Vorschlag: den Rest erlassen/)).toBeTruthy();
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);
    const datum = screen.getByLabelText("Tag des Erlasses") as HTMLInputElement;
    expect(datum.value).toBe("2025-06-30");
    fireEvent.change(datum, { target: { value: "2025-06-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Rest erlassen" }));
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(true));
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "erlass",
      datum: "2025-06-01",
      umfang: "rest",
    });
  });

  it("zeigt den Vorschlag mit der Stufe „lesen“ ohne Knopf", async () => {
    const bezahlt = {
      ...DETAIL,
      stufe: "lesen",
      status: {
        ...DETAIL.status,
        merkmale: ["vergleich_vereinbart"],
        vergleich: {
          seit: "2025-04-01",
          betrag: "550.00",
          zahlbar_bis: "2025-12-31",
          rate: null,
          rest_erlassen: true,
        },
      },
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: bezahlt });
    render(<Akte id={ID} />);
    expect(await screen.findByText(/Vorschlag: den Rest erlassen/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Rest erlassen" })).toBeNull();
  });

  it("nennt ein Bestreiten ohne Umfang nur mit seinem Beginn", async () => {
    const alt = {
      ...DETAIL,
      status: {
        ...DETAIL.status,
        merkmale: ["bestritten"],
        bestreiten: { seit: "2025-03-01", umfang: null, betrag: null },
      },
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: alt });
    render(<Akte id={ID} />);
    expect(await screen.findByText("Bestritten (seit 01.03.2025)")).toBeTruthy();
  });

  it("zeigt am Merkmal „ruht“, dass Fristen und Verjährung weiterlaufen", async () => {
    const ruhend = { ...DETAIL, status: { ...DETAIL.status, merkmale: ["ruhend"] } };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: ruhend });
    render(<Akte id={ID} />);
    expect(await screen.findByText("Ruht")).toBeTruthy();
    expect(screen.getByText(/Fristen und Verjährung laufen weiter/)).toBeTruthy();
    // Die Fristen stehen weiter da.
    expect(screen.getByText("17.03.2025")).toBeTruthy();
  });

  it("zeigt die Angaben zur Eintragungsanordnung", async () => {
    const mitEintragung = {
      ...DETAIL,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "7c6b5a4d-3e2f-4a1b-8c9d-0f1e2d3c4b5a",
          typ: "eintragungsanordnung",
          datum: "2025-03-01",
          versaeumnisurteil: false,
          bekanntgabe_am: "2025-03-04",
          gericht_land: null,
          betrag: null,
          rate: null,
          dr_aktenzeichen: "DR II 123/26",
          gerichtsvollzieher: "Gerichtsvollzieherin Beispiel",
          storniert: false,
        },
      ],
    };
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: mitEintragung });
    render(<Akte id={ID} />);
    expect(
      await screen.findByText(
        "Bekanntgabe 04.03.2025 · DR II 123/26 · Gerichtsvollzieherin Beispiel",
      ),
    ).toBeTruthy();
  });

  it("zeigt Vertreter und Aktenzeichen; Aktenzeichen lassen sich löschen", async () => {
    const inkasso = {
      id: "3e4f5a6b-7c8d-4e9f-a0b1-c2d3e4f5a6b7",
      name: "Beispiel Forderungsdienst",
      art: "inkasso",
    };
    const zeichenId = "2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e";
    const mitVertreter = {
      ...DETAIL,
      aktenzeichen: [
        ...DETAIL.aktenzeichen,
        { id: zeichenId, stelle: "vertreter", aktenzeichen: "INK-99/25", vertreter: inkasso },
      ],
      vertreter: inkasso,
      ereignisse: [
        ...DETAIL.ereignisse,
        {
          id: "8d7c6b5a-4e3f-4a2b-9c1d-0e9f8a7b6c5d",
          typ: "vertreterwechsel",
          datum: "2025-01-10",
          versaeumnisurteil: false,
          bekanntgabe_am: null,
          gericht_land: null,
          betrag: null,
          rate: null,
          dr_aktenzeichen: null,
          gerichtsvollzieher: null,
          storniert: false,
          vertreter: inkasso,
        },
      ],
    };
    const attrappe = bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: mitVertreter,
      [`DELETE /api/verbindlichkeiten/akten/${ID}/aktenzeichen/${zeichenId}`]: new Response(null, {
        status: 204,
      }),
    });
    render(<Akte id={ID} />);
    expect(await screen.findByRole("heading", { name: "Vertreter und Aktenzeichen" })).toBeTruthy();
    expect(screen.getByText(/Aktenzeichen AZ-7/)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Beispiel Forderungsdienst" });
    expect(link.getAttribute("href")).toBe(`#/vertreter/${inkasso.id}`);
    expect(screen.getByText("INK-99/25")).toBeTruthy();
    expect(screen.getByText(/Vertreter: Beispiel Forderungsdienst/)).toBeTruthy();
    // Der Vertreterwechsel nennt den neuen Vertreter in der Ereignisliste.
    expect(screen.getAllByText("Beispiel Forderungsdienst").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Aktenzeichen INK-99/25 löschen" }));
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(true));
  });

  it("zeigt die Titel und an der Zustellung den Titel, auf den sie verweist", async () => {
    const bescheid = {
      id: "6a5b4c3d-2e1f-4a0b-9c8d-7e6f5a4b3c2d",
      art: "vollstreckungsbescheid",
      stelle: "Amtsgericht Beispielstadt",
      land: "BY",
      aktenzeichen: "25-0000001-0-1",
      erlassen_am: "2025-02-03",
      nachweis: "liegt_vor",
    };
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        titel: [bescheid],
        ereignisse: [
          {
            id: "5e4d3c2b-1a0f-4e9d-8c7b-6a5f4e3d2c1b",
            typ: "zustellung_vollstreckungsbescheid",
            datum: "2025-02-10",
            versaeumnisurteil: false,
            bekanntgabe_am: null,
            gericht_land: null,
            betrag: null,
            rate: null,
            dr_aktenzeichen: null,
            gerichtsvollzieher: null,
            storniert: false,
            vertreter: null,
            titel_id: bescheid.id,
          },
        ],
      },
    });
    render(<Akte id={ID} />);
    expect(await screen.findByRole("heading", { name: "Titel" })).toBeTruthy();
    // Einmal im Abschnitt „Titel“, einmal an der Zustellung.
    expect(
      screen.getAllByText("Vollstreckungsbescheid · Amtsgericht Beispielstadt · 25-0000001-0-1"),
    ).toHaveLength(2);
  });

  it("nennt ohne Vertreter den Gläubiger als Schreibenden", async () => {
    bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
    render(<Akte id={ID} />);
    expect(
      await screen.findByText("Kein Vertreter am Stichtag – der Gläubiger schreibt selbst."),
    ).toBeTruthy();
  });

  it("fügt ein Aktenzeichen eines Vertreters hinzu", async () => {
    const inkasso = {
      id: "3e4f5a6b-7c8d-4e9f-a0b1-c2d3e4f5a6b7",
      name: "Beispiel Forderungsdienst",
      art: "inkasso",
    };
    const attrappe = bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      "/api/verbindlichkeiten/vertreter": [inkasso],
      [`POST /api/verbindlichkeiten/akten/${ID}/aktenzeichen`]: { id: "z1" },
    });
    render(<Akte id={ID} />);
    const formular = await screen.findByRole("form", { name: "Aktenzeichen hinzufügen" });
    expect(formular).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Stelle"), { target: { value: "vertreter" } });
    // Ohne Wahl des Vertreters geht nichts hinaus.
    fireEvent.change(screen.getByLabelText("Aktenzeichen"), { target: { value: "INK-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Aktenzeichen hinzufügen" }));
    expect(await screen.findByText(/Wähle den Vertreter/)).toBeTruthy();
    await screen.findByRole("option", { name: "Beispiel Forderungsdienst (Inkassounternehmen)" });
    const auswahl = screen
      .getAllByLabelText("Vertreter")
      .find((e) => e.id === "az-vertreter") as HTMLSelectElement;
    fireEvent.change(auswahl, { target: { value: inkasso.id } });
    fireEvent.click(screen.getByRole("button", { name: "Aktenzeichen hinzufügen" }));
    await waitFor(() =>
      expect(anfragen(attrappe).some((a) => a.url.endsWith("/aktenzeichen"))).toBe(true),
    );
    const post = anfragen(attrappe).find((a) => a.url.endsWith("/aktenzeichen"));
    expect(JSON.parse(await post!.text())).toEqual({
      stelle: "vertreter",
      aktenzeichen: "INK-1",
      vertreter_id: inkasso.id,
    });
  });

  it("zeigt die Dokumente der Akte", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} />);
    expect(await screen.findByRole("heading", { name: "Dokumente" })).toBeTruthy();
    expect(await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.")).toBeTruthy();
  });

  it("löscht eine Akte mit Buchungen nicht, sondern verweist aufs Schließen", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} />);
    expect(await screen.findByRole("heading", { name: "Akte löschen" })).toBeTruthy();
    expect(screen.getByText(/Diese Akte hat Buchungen/).textContent).toContain(
      "Ereignis „Akte geschlossen“",
    );
    expect(screen.queryByRole("button", { name: "Akte löschen" })).toBeNull();
  });

  it("löscht eine Akte ohne Buchungen erst nach Rückfrage und nennt, was verschwindet", async () => {
    window.location.hash = `#/akten/${ID}`;
    const attrappe = bildeApiNach({
      [`GET /api/verbindlichkeiten/akten/${ID}`]: OHNE_BUCHUNGEN,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
      [`DELETE /api/verbindlichkeiten/akten/${ID}`]: new Response(null, { status: 204 }),
    });
    render(<Akte id={ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Akte löschen" }));
    const frage = screen.getByRole("group", { name: /endgültig löschen\?/ });
    expect(frage.textContent).toContain("1 Ereignis");
    expect(frage.textContent).toContain("2 Dokumente mit ihren Dateien");
    expect(frage.textContent).toContain("3 Wiedervorlagen");
    expect(frage.textContent).toContain("der Gläubiger „Muster Inkasso“");
    expect(frage.textContent).toContain("In älteren Sicherungen bleibt sie bis zu deren Ablauf");
    expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(screen.queryByRole("group", { name: /endgültig löschen\?/ })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Akte löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig löschen" }));
    await waitFor(() => expect(window.location.hash).toBe("#/akten"));
    const geloescht = anfragen(attrappe).find((a) => a.method === "DELETE");
    expect(new URL(geloescht!.url).pathname).toBe(`/api/verbindlichkeiten/akten/${ID}`);
    window.location.hash = "";
  });

  it("schließt eine Akte als irrtümlich angelegt erst nach Rückfrage mit Zahl der Stornos", async () => {
    const attrappe = bildeApiNach({
      [`GET /api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
      [`POST /api/verbindlichkeiten/akten/${ID}/irrtuemlich`]: new Response(null, { status: 204 }),
    });
    render(<Akte id={ID} />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Als irrtümlich angelegt schließen" }),
    );
    const frage = screen.getByRole("group", { name: /als irrtümlich angelegt schließen\?/ });
    expect(frage.textContent).toContain("3 Buchungen werden storniert");
    expect(frage.textContent).toContain("Die Buchungen bleiben sichtbar");
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(screen.queryByRole("group", { name: /als irrtümlich angelegt schließen\?/ })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Als irrtümlich angelegt schließen" }));
    const geladen = anfragen(attrappe).filter((a) => a.method === "GET").length;
    fireEvent.click(screen.getByRole("button", { name: "Stornieren und schließen" }));
    await waitFor(() =>
      expect(anfragen(attrappe).filter((a) => a.method === "GET").length).toBeGreaterThan(geladen),
    );
    const gesendet = anfragen(attrappe).find((a) => a.method === "POST");
    expect(new URL(gesendet!.url).pathname).toBe(`/api/verbindlichkeiten/akten/${ID}/irrtuemlich`);
  });

  it("nennt den Grund, wenn die Akte sich nicht als irrtümlich schließen lässt", async () => {
    const grund = "Die Akte hat eine Festschreibung; deren Buchungen werden nie storniert.";
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        irrtuemlich: { geschlossen: false, moeglich: false, stornos: 0, grund },
      },
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} />);
    expect(await screen.findByText(grund)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Als irrtümlich angelegt schließen" })).toBeNull();
  });

  it("bietet das irrtümliche Schließen ohne Buchungen nicht an", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: OHNE_BUCHUNGEN,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} />);
    await screen.findByRole("button", { name: "Akte löschen" });
    expect(screen.queryByRole("button", { name: "Als irrtümlich angelegt schließen" })).toBeNull();
  });

  it("eine als irrtümlich angelegt geschlossene Akte nimmt nichts mehr an", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: IRRTUEMLICH,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} />);
    expect(
      await screen.findByText(/Diese Akte ist als irrtümlich angelegt geschlossen/),
    ).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Zahlung erfassen" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Ereignis erfassen" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Bestandteil hinzufügen" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Stornieren" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Löschen" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Als irrtümlich angelegt schließen" })).toBeNull();
    // Aktenzeichen bleiben pflegbar, damit Post sich der Akte weiter zuordnen lässt (E-59).
    expect(screen.getByRole("form", { name: "Aktenzeichen hinzufügen" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Aktenzeichen AZ-7 löschen" })).toBeTruthy();
    // Titel ebenso: Sie sind Angaben des Nutzers wie die Aktenzeichen.
    expect(screen.getByRole("form", { name: "Titel hinzufügen" })).toBeTruthy();
    // Dokumente bleiben les- und löschbar (P-10). Gewartet wird, bis die Liste geladen ist;
    // sonst fragt sie erst nach dem Test an, wenn fetch schon nicht mehr nachgebildet ist.
    expect(await screen.findByRole("heading", { name: "Dokumente" })).toBeTruthy();
    expect(await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.")).toBeTruthy();
  });

  it("bietet mit der Stufe „lesen“ nur das Ansehen an (E-54)", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: {
        ...DETAIL,
        loeschung: OHNE_BUCHUNGEN.loeschung,
        stufe: "lesen",
      },
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} />);
    expect(await screen.findByText(/Du darfst sie nur lesen/)).toBeTruthy();
    expect(screen.getByText("862,34 €")).toBeTruthy();
    for (const formular of [
      "Bestandteil",
      "Zahlung",
      "Ereignis",
      "Dokument hochladen",
      "Aktenzeichen hinzufügen",
      "Titel hinzufügen",
    ]) {
      expect(screen.queryByRole("form", { name: formular })).toBeNull();
    }
    expect(screen.queryByRole("button", { name: "Aktenzeichen AZ-7 löschen" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Stornieren" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Akte löschen" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Als irrtümlich angelegt schließen" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Wer sieht diese Akte?" })).toBeNull();
    // Schreiben als Entwurf gehen auch mit „lesen“.
    expect(screen.getByRole("link", { name: /Schreiben/ })).toBeTruthy();
  });

  it("lässt mit der Stufe „bearbeiten“ erfassen, aber nicht löschen oder freigeben", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: { ...DETAIL, stufe: "bearbeiten" },
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    render(<Akte id={ID} />);
    expect(await screen.findByText(/Du darfst sie lesen und bearbeiten/)).toBeTruthy();
    for (const formular of ["Bestandteil", "Zahlung", "Ereignis", "Dokument hochladen"]) {
      expect(screen.getByRole("form", { name: formular })).toBeTruthy();
    }
    expect(screen.getByRole("button", { name: "Stornieren" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Als irrtümlich angelegt schließen" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Wer sieht diese Akte?" })).toBeNull();
  });

  it("zeigt dem Eigentümer, wer die Akte sieht; nach dem Abgeben geht es zur Liste", async () => {
    const jonas = {
      id: "7a2d3c4b-5e6f-4a71-8b9c-0d1e2f3a4b5c",
      anmeldename: "jonas",
      verwalter: false,
      ich: false,
    };
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
      [`/api/verbindlichkeiten/akten/${ID}/freigaben`]: [],
      "/api/benutzer": [jonas],
      "/api/haushalt": { betriebsart: "haushalt_getrennt", bundesland: "SH" },
      [`POST /api/verbindlichkeiten/akten/${ID}/uebertragung`]: new Response(null, {
        status: 204,
      }),
    });
    render(<Akte id={ID} />);
    expect(await screen.findByRole("heading", { name: "Wer sieht diese Akte?" })).toBeTruthy();
    expect(screen.queryByText(/Diese Akte gehört einer anderen Person/)).toBeNull();
    fireEvent.change(await screen.findByLabelText("Neue Eigentümerin oder neuer Eigentümer"), {
      target: { value: jonas.id },
    });
    fireEvent.click(screen.getByRole("button", { name: "Übertragen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig übertragen" }));
    await waitFor(() => expect(window.location.hash).toBe("#/akten"));
    window.location.hash = "";
  });

  describe("Übernahme mit Stand (E-65)", () => {
    const NEBENFORDERUNG = {
      kennung: "nebenforderung",
      art: "nebenforderung_unaufgeteilt",
      betrag: "250.00",
      entstanden_am: null,
      faellig_am: null,
      kenntnis_am: null,
      zinsregeln: [],
      aufgeteilt_am: null,
    };
    const UEBERNOMMEN = {
      ...DETAIL,
      bestandteile: [...DETAIL.bestandteile, NEBENFORDERUNG],
      ereignisse: [
        {
          id: "7c6b5a4d-3e2f-4a1b-9c8d-7e6f5a4b3c2d",
          typ: "stand_uebernommen",
          datum: "2025-06-01",
          versaeumnisurteil: false,
          bekanntgabe_am: null,
          gericht_land: null,
          betrag: null,
          storniert: false,
          bestandteile: [],
        },
      ],
      berechnung: {
        ...DETAIL.berechnung,
        nebenforderung: "250.00",
        restschuld: "1112.34",
      },
      verjaehrung: [
        {
          gegenstand: "nebenforderung",
          bestandteil: "nebenforderung",
          ende: null,
          norm: "",
          hinweise: [],
          ampel: null,
          tage_bis: null,
          fehlt: "aufteilung",
        },
      ],
      status: {
        ...DETAIL.status,
        status: "offen",
        merkmale: ["stand_uebernommen"],
      },
      fehlende_angaben: [
        {
          angabe: "aufteilung",
          bestandteil: "nebenforderung",
          titel_id: null,
          ereignis_id: null,
        },
      ],
    };

    it("zeigt Nebenforderung, was fehlt, und die Verjährung erst nach Aufteilung", async () => {
      bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: UEBERNOMMEN });
      render(<Akte id={ID} />);
      await screen.findByRole("heading", { name: "Muster Inkasso" });
      expect(
        screen.getByText("Nebenforderung, noch nicht aufgeteilt", {
          selector: "dt",
        }),
      ).toBeTruthy();
      expect(screen.getByText("250,00 €", { selector: "dd" })).toBeTruthy();
      expect(screen.getByRole("heading", { name: "Was fehlt" })).toBeTruthy();
      expect(screen.getByText("erst nach Aufteilung")).toBeTruthy();
      expect(
        screen.getByRole("button", { name: "Als vollständig markieren" }),
      ).toBeTruthy();
      expect(
        screen.getByRole("button", { name: "Nebenforderung aufteilen" }),
      ).toBeTruthy();
      // Das Ereignis der Übernahme bleibt; es lässt sich nicht löschen.
      expect(
        screen.getByText("Stand übernommen", { selector: "td" }),
      ).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Löschen" })).toBeNull();
    });

    it("markiert eine aufgeteilte Nebenforderung und bietet kein Aufteilen mehr an", async () => {
      bildeApiNach({
        [`/api/verbindlichkeiten/akten/${ID}`]: {
          ...UEBERNOMMEN,
          bestandteile: [
            ...DETAIL.bestandteile,
            { ...NEBENFORDERUNG, aufgeteilt_am: "2025-06-10" },
          ],
          fehlende_angaben: [],
        },
      });
      render(<Akte id={ID} />);
      expect(
        await screen.findByText(
          "Nebenforderung, noch nicht aufgeteilt: aufgeteilt am 10.06.2025",
        ),
      ).toBeTruthy();
      expect(
        screen.queryByRole("button", { name: "Nebenforderung aufteilen" }),
      ).toBeNull();
    });

    it("ohne das Merkmal kein Abschnitt „Was fehlt“", async () => {
      bildeApiNach({ [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL });
      render(<Akte id={ID} />);
      await screen.findByRole("heading", { name: "Muster Inkasso" });
      expect(screen.queryByRole("heading", { name: "Was fehlt" })).toBeNull();
      expect(
        screen.queryByText("Nebenforderung, noch nicht aufgeteilt", {
          selector: "dt",
        }),
      ).toBeNull();
    });
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({
      [`/api/verbindlichkeiten/akten/${ID}`]: DETAIL,
      [`/api/verbindlichkeiten/akten/${ID}/dokumente`]: [],
    });
    const { container } = render(<Akte id={ID} />);
    await screen.findByRole("heading", { name: "Muster Inkasso" });
    await screen.findByText("Zu dieser Akte gibt es noch keine Dokumente.");
    expect(await barrieren(container)).toEqual([]);
  });
});
