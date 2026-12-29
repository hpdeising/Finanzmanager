// SPDX-License-Identifier: AGPL-3.0-or-later
// Reiter „Bestand“ und „Ertrag und Ziele“ (Fachkonzept Kap. 5.7, E-82). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Depot } from "./Depot";
import type { Reiter } from "./Kopf";
import { ANLEIHE, AUSWERTUNG, DEPOT, ID, PAPIER } from "./testdepot";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const D = "/api/depot";
const PFAD = `${D}/depots/${ID}`;
const [POSITION] = DEPOT.positionen;
const [ZEILE] = AUSWERTUNG.zeilen;

async function zeige(reiter: Reiter, mehr: Record<string, unknown> = {}) {
  const attrappe = bildeApiNach({
    [PFAD]: DEPOT,
    [`${PFAD}/auswertung`]: AUSWERTUNG,
    [`${D}/wertpapiere`]: [PAPIER, ANLEIHE],
    ...mehr,
  });
  const { container } = render(<Depot id={ID} reiter={reiter} />);
  await screen.findByRole("heading", { name: "Altersvorsorge", level: 1 });
  return { attrappe, container };
}

const mitWerten = (werte: Partial<Record<keyof typeof AUSWERTUNG, unknown>>) => ({
  [`${PFAD}/auswertung`]: { ...AUSWERTUNG, ...werte },
});

/** Ein Depot mit `anzahl` Fonds: „Fonds 1“ mit dem kleinsten Kurswert, der letzte mit dem größten. */
function viele(anzahl: number) {
  const id = (n: number) => `aaaaaaaa-aaaa-4aaa-8aaa-${String(n).padStart(12, "0")}`;
  const nummern = Array.from({ length: anzahl }, (_, i) => i + 1);
  return {
    [PFAD]: {
      ...DEPOT,
      wertpapiere: anzahl,
      ohne_kurs: 0,
      positionen: nummern.map((n) => ({
        ...POSITION!,
        wertpapier_id: id(n),
        kurswert: `${n}.00`,
      })),
    },
    [`${PFAD}/auswertung`]: {
      ...AUSWERTUNG,
      groesstes: id(anzahl),
      zeilen: nummern.map((n) => ({ ...ZEILE!, wertpapier_id: id(n) })),
    },
    [`${D}/wertpapiere`]: nummern.map((n) => ({
      ...PAPIER,
      id: id(n),
      name: `Fonds ${n}`,
      isin: `ZZ00TEST${String(n).padStart(4, "0")}`,
      art: n % 2 === 0 ? "aktie" : "etf",
    })),
  };
}

/** Der feste Verweis neben der Überschrift, nicht der im Hinweis darunter. */
const verweisZumAbruf = () =>
  within(screen.getByRole("heading", { name: "Wertpapiere" }).parentElement!)
    .getByRole("link", { name: "Kursabruf" })
    .getAttribute("href");

const kennzahl = (titel: string) => screen.getByText(titel, { selector: "dt" }).parentElement!;
const tabelle = (name: string) => screen.getByRole("table", { name });
const namen = (name: string) =>
  within(tabelle(name).querySelector("tbody")!)
    .getAllByRole("rowheader")
    .map((zelle) => (zelle.querySelector("button") ?? zelle).textContent);
const klicke = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const geschrieben = async (attrappe: ReturnType<typeof bildeApiNach>, methode: string) => {
  const anfrage = await waitFor(() => {
    const treffer = anfragen(attrappe).filter((a) => a.method === methode);
    expect(treffer.length).toBeGreaterThan(0);
    return treffer.at(-1)!;
  });
  return { url: new URL(anfrage.url), koerper: (await anfrage.clone().json()) as unknown };
};

describe("Bestand", () => {
  it("nennt die vier Kennzahlen und was darin fehlt", async () => {
    const { container } = await zeige("bestand");
    expect(kennzahl("Kurswert").textContent).toContain("92,59\u00a0€Einstand 75,00\u00a0€");
    expect(kennzahl("Kurswert").textContent).toContain("Ein Wertpapier hat keinen Kurs");
    const gewinn = kennzahl("Gewinn, nicht realisiert").textContent;
    expect(gewinn).toContain("+17,59\u00a0€");
    expect(gewinn).toContain("+23,5\u00a0% auf den Einstand");
    expect(gewinn).toContain("Ohne die Stücke mit unbekanntem Einstand (1 Wertpapier)");
    const aus = kennzahl("Ausschüttungen, 12 Monate").textContent;
    expect(aus).toContain("6,00\u00a0€");
    expect(aus).toContain("0,50\u00a0€ im Monat, nach Gebühr und Steuer");
    expect(kennzahl("Größter Anteil").textContent).toContain("100,0\u00a0%Welt-Fonds");
    expect(await barrieren(container)).toEqual([]);
  });

  it("zeigt je Wertpapier alle Spalten und unten die Summe", async () => {
    await zeige("bestand");
    const [, fonds, , anleihe, , summe] = within(tabelle("Wertpapiere im Depot")).getAllByRole(
      "row",
      { hidden: true },
    );
    for (const teil of [
      "Welt-FondsETF",
      "7,5",
      "12,345\u00a0€",
      "92,59\u00a0€",
      "100,0\u00a0%",
      "+17,59\u00a0€",
      "+23,5\u00a0%",
      "6,00\u00a0€",
    ]) {
      expect(fonds!.textContent).toContain(teil);
    }
    expect(
      screen.getByRole("img", {
        name: "Kurs in 12 Monaten von 10,00\u00a0€ auf 12,345\u00a0€",
      }),
    ).toBeTruthy();
    // Die Lücke von mehr als 31 Tagen: ein Punkt für sich, dann eine Linie.
    expect(fonds!.querySelectorAll("circle")).toHaveLength(1);
    expect(fonds!.querySelectorAll("polyline")).toHaveLength(1);
    for (const teil of ["Kein Kurs", "Einstand unbekannt", "Zu wenige Kurse", "Nennwert"]) {
      expect(anleihe!.textContent).toContain(teil);
    }
    expect(summe!.textContent).toBe(
      "Summe92,59\u00a0€100,0\u00a0%+17,59\u00a0€+23,5\u00a0%6,00\u00a0€",
    );
  });

  it("öffnet die Einzelheiten direkt unter der Zeile", async () => {
    const { container } = await zeige("bestand");
    const knopf = screen.getByRole("button", { name: "Welt-Fonds" });
    expect(knopf.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(knopf);
    expect(knopf.getAttribute("aria-expanded")).toBe("true");
    const mehr = knopf.closest("tr")!.nextElementSibling!;
    expect(mehr.id).toBe(knopf.getAttribute("aria-controls"));
    for (const teil of [
      "ISINZZ00TESTWLT0",
      "Kurs12,345\u00a0€ vom 02.06.2025",
      "Einstand75,00\u00a0€",
      "Schnitt je Stück10,00\u00a0€",
      "6,5\u00a0% des Kurswerts",
      "Wann gekauft",
      "Vorgänge dieses Wertpapiers (2)",
      "Kurse der 12 Monate (3)",
    ]) {
      expect(mehr.textContent).toContain(teil);
    }
    expect(within(mehr as HTMLElement).getByText("Kurs eintragen")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(knopf);
    expect(mehr.textContent).toBe("");
  });

  it("nennt statt eines Kurses von vor der Teilung deren Tag", async () => {
    const alt = { ...POSITION, kurswert: null, gewinn: null, kurs_vor_teilung: "2025-06-03" };
    await zeige("bestand", { [PFAD]: { ...DEPOT, positionen: [alt], wertpapiere: 1 } });
    const zeile = screen.getByRole("button", { name: "Welt-Fonds" }).closest("tr")!;
    expect(zeile.textContent).toContain("Kurs von vor einer Teilung");
    // Spalten: Name, Stück, Kurs, 12 Monate, Kurswert.
    expect([2, 4].map((n) => zeile.children[n]!.textContent)).toEqual(["–", "–"]);
    klicke("Welt-Fonds");
    expect(
      screen.getByText(
        "Der letzte Kurs ist von vor der Teilung am 03.06.2025. Trage einen neuen ein.",
      ),
    ).toBeTruthy();
  });

  it("trägt Hinweise zum Kurs als Zeichen in der Zeile, voll in den Einzelheiten", async () => {
    const kurs = {
      ...PAPIER.kurs,
      herkunft: "quelle",
      sprung: true,
      vorlaeufig: true,
      abweichend: "12.00",
      umrechnung: {
        kurs: "14.10",
        waehrung: "USD",
        tag: "2025-06-02",
        eigener: false,
        vorlaeufig: false,
      },
    };
    await zeige("bestand", { [`${D}/wertpapiere`]: [{ ...PAPIER, kurs }, ANLEIHE] });
    const zeile = screen.getByRole("button", { name: "Welt-Fonds" }).closest("tr")!;
    for (const teil of ["Kurssprung", "Vorläufiger Kurs", "Quelle nennt anderen", "Umgerechnet"]) {
      expect(zeile.textContent).toContain(teil);
    }
    klicke("Welt-Fonds");
    const mehr = zeile.nextElementSibling!.textContent;
    for (const teil of ["Auffälliger Sprung", "lief der Tag noch", "Deine Quelle nennt", "USD"]) {
      expect(mehr).toContain(teil);
    }
  });

  it("sortiert nach genauen Werten, dreht um und lässt Zeilen ohne Wert am Ende", async () => {
    await zeige("bestand", viele(12));
    const liste = () => namen("Wertpapiere im Depot");
    const spalte = (name: string) => screen.getByRole("columnheader", { name });
    expect(liste().slice(0, 3)).toEqual(["Fonds 12", "Fonds 11", "Fonds 10"]);
    expect(spalte("Kurswert").getAttribute("aria-sort")).toBe("descending");
    fireEvent.click(within(spalte("Kurswert")).getByRole("button"));
    expect(liste().slice(0, 3)).toEqual(["Fonds 1", "Fonds 2", "Fonds 3"]);
    expect(spalte("Kurswert").getAttribute("aria-sort")).toBe("ascending");
    fireEvent.click(within(spalte("Wertpapier")).getByRole("button"));
    expect(spalte("Wertpapier").getAttribute("aria-sort")).toBe("ascending");
    expect(spalte("Kurswert").getAttribute("aria-sort")).toBe("none");
    expect(within(spalte("12 Monate")).queryByRole("button")).toBeNull();
    // Dasselbe über das Auswahlfeld der schmalen Ansicht.
    fireEvent.change(screen.getByLabelText("Sortieren nach"), { target: { value: "kurswert" } });
    expect(liste()[0]).toBe("Fonds 12");
    klicke("Größte zuerst");
    expect(liste()[0]).toBe("Fonds 1");
  });

  it("lässt ein Wertpapier ohne Kurs in beiden Richtungen am Ende", async () => {
    await zeige("bestand");
    expect(namen("Wertpapiere im Depot")).toEqual(["Welt-Fonds", "Musteranleihe"]);
    fireEvent.click(
      within(screen.getByRole("columnheader", { name: "Kurswert" })).getByRole("button"),
    );
    expect(namen("Wertpapiere im Depot")).toEqual(["Welt-Fonds", "Musteranleihe"]);
  });

  it("sucht nach Name und ISIN, filtert nach Art und fragt die Summe dazu ab", async () => {
    const summe = { ...AUSWERTUNG.summe, kurswert: "3.00", anteil: { genau: "4", anzeige: "4" } };
    const { attrappe } = await zeige("bestand", {
      ...viele(12),
      [`POST ${PFAD}/auswertung/summe`]: summe,
    });
    const suche = screen.getByLabelText("Name oder ISIN suchen");
    fireEvent.change(suche, { target: { value: "zz00test0003" } });
    expect(namen("Wertpapiere im Depot")).toEqual(["Fonds 3"]);
    const fuss = tabelle("Wertpapiere im Depot").querySelector("tfoot")!;
    expect(fuss.textContent).toContain("Summe, 1 Wertpapier");
    expect(fuss.textContent).not.toContain("€");
    const { url, koerper } = await geschrieben(attrappe, "POST");
    expect(url.search).toBe("?stichtag=2025-06-30");
    expect(koerper).toEqual({ wertpapiere: ["aaaaaaaa-aaaa-4aaa-8aaa-000000000003"] });
    await waitFor(() => expect(fuss.textContent).toContain("3,00\u00a0€4,0\u00a0%"));

    fireEvent.change(suche, { target: { value: "" } });
    klicke("Aktie");
    expect(namen("Wertpapiere im Depot")).toHaveLength(6);
    expect(screen.getByRole("button", { name: "Aktie" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.change(suche, { target: { value: "Fonds 3" } });
    expect(screen.getByText("Kein Wertpapier passt dazu.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("zeigt erst 25 Wertpapiere und auf Wunsch den Rest", async () => {
    await zeige("bestand", viele(30));
    expect(namen("Wertpapiere im Depot")).toHaveLength(25);
    klicke("Die übrigen 5 zeigen");
    expect(namen("Wertpapiere im Depot")).toHaveLength(30);
    klicke("Nur die ersten 25 zeigen");
    expect(namen("Wertpapiere im Depot")).toHaveLength(25);
  });

  it("speichert alle passenden Zeilen in der gezeigten Reihenfolge als CSV", async () => {
    const erzeugt = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:beispiel");
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockReturnValue(undefined);
    await zeige("bestand", {
      [`${D}/wertpapiere`]: [{ ...PAPIER, name: "=Welt;Fonds" }, ANLEIHE],
    });
    klicke("Als CSV speichern");
    const text = await (erzeugt.mock.calls[0]![0] as Blob).text();
    expect(text.replace("\uFEFF", "").split("\r\n")).toEqual([
      "Wertpapier;ISIN;Art;Stück;Kurs;Kurs vom;Kurswert;Anteil in %;Einstand;Gewinn;Gewinn in %;Ausschüttungen 12 Monate",
      '"\'=Welt;Fonds";ZZ00TESTWLT0;ETF;7,5;12,345;02.06.2025;92,59;100;75,00;17,59;23,45333333;6,00',
      "Musteranleihe;ZZ00TESTANL9;Anleihe;1000;;;;;;;;0,00",
      "",
    ]);
  });

  it("kommt mit einem leeren, geschlossenen Depot zurecht", async () => {
    await zeige("bestand", {
      [PFAD]: {
        ...DEPOT,
        positionen: [],
        wertpapiere: 0,
        ohne_kurs: 0,
        geschlossen_am: "2025-06-01",
      },
      ...mitWerten({
        zeilen: [],
        groesstes: null,
        summe: { ...AUSWERTUNG.summe, kurswert: null, einstand: null, gewinn: null },
      }),
    });
    expect(screen.getByText(/Geschlossen am 01.06.2025/)).toBeTruthy();
    expect(kennzahl("Kurswert").textContent).toContain("0,00\u00a0€");
    expect(screen.getByText(/^Kein Bestand an diesem Tag/)).toBeTruthy();
    expect(verweisZumAbruf()).toBe("#/depot/kursabruf");
  });

  it("führt immer zum Kursabruf, ohne dass etwas fehlt", async () => {
    const { container } = await zeige("bestand", mitWerten({ aeltere_kurse_fehlen: false }));
    expect(verweisZumAbruf()).toBe("#/depot/kursabruf");
    expect(await barrieren(container)).toEqual([]);
  });

  it("führt bei vielen fehlenden Kursen zum Nachladen", async () => {
    await zeige("bestand", mitWerten({ aeltere_kurse_fehlen: true }));
    const hinweis = screen.getByText(/^Vielen Wertpapieren fehlen ältere Kurse/);
    expect(within(hinweis).getByRole("link", { name: "Kursabruf" }).getAttribute("href")).toBe(
      "#/depot/kursabruf",
    );
    expect(verweisZumAbruf()).toBe("#/depot/kursabruf");
  });
});

describe("Ertrag und Ziele", () => {
  const STAND = { erreicht: 50, ueberschlag: "200.00", ertrag: { genau: "6", anzeige: "6" } };
  const MIT_ZIEL = mitWerten({
    ziel: "1.00",
    ziel_angekommen: STAND,
    ziel_davor: { ...STAND, erreicht: 67, ueberschlag: "150.00" },
    grenze: "25",
    ueber_grenze: 1,
    zeilen: [{ ...ZEILE!, ueber_grenze: true }, AUSWERTUNG.zeilen[1]],
  });

  it("nennt ohne Ziel und Grenze nur, was ist", async () => {
    const { container } = await zeige("ertrag");
    const karte = screen.getByRole("region", { name: "Dein Depot zahlt im Schnitt" });
    expect(karte.textContent).toContain("0,50\u00a0€ im Monat");
    expect(karte.textContent).toContain("01.07.2024 bis 30.06.2025, geteilt durch 12, nach Gebühr");
    expect(karte.textContent).toContain("Das Depot beginnt erst am 02.01.2025.");
    expect(within(karte).getByRole("button", { name: "Ziel festlegen" })).toBeTruthy();
    expect(karte.textContent).not.toContain("Überschlag");
    const anteile = screen.getByRole("region", { name: "Hängt zu viel an einem Papier?" });
    expect(within(anteile).getByRole("button", { name: "Grenze festlegen" })).toBeTruthy();
    expect(anteile.textContent).not.toContain("deiner Grenze");
    expect(await barrieren(container)).toEqual([]);
  });

  it("rechnet mit dem Umschalter überall vor Gebühr und Steuer", async () => {
    await zeige("ertrag", MIT_ZIEL);
    const seite = screen.getByRole("article");
    expect(seite.textContent).toContain("50\u00a0% deines Ziels von 1,00\u00a0€");
    expect(seite.textContent).toContain("Kurswert von rund 200\u00a0€. Gerechnet nach Gebühr");
    expect(screen.getByRole("status").textContent).toContain("was angekommen ist");
    klicke("Vor Gebühr und Steuer");
    expect(screen.getByRole("status").textContent).toContain("vor Gebühr und Steuer");
    expect(seite.textContent).toContain("0,67\u00a0€ im Monat");
    expect(seite.textContent).toContain("67\u00a0% deines Ziels von 1,00\u00a0€");
    expect(seite.textContent).toContain("Kurswert von rund 150\u00a0€. Gerechnet vor Gebühr");
    expect(seite.textContent).toContain("ohne Kursänderung");
    expect(seite.textContent).toContain("2025: 8,00\u00a0€");
    expect(tabelle("Ertrag je Wertpapier").textContent).toContain("+25,59\u00a0€");
    expect(tabelle("Ausschüttungen je Monat").textContent).toContain("Mai8,00\u00a0€");
  });

  it("speichert Ziel und Grenze erst mit dem Knopf und entfernt sie wieder", async () => {
    const { attrappe, container } = await zeige("ertrag", {
      ...MIT_ZIEL,
      [`PUT ${PFAD}/ziel`]: {},
      [`PUT ${PFAD}/grenze`]: {},
    });
    klicke("Ziel ändern");
    const ziel = screen.getByLabelText<HTMLInputElement>("Ausschüttungen im Monat in Euro");
    expect(ziel.value).toBe("1,00");
    expect(await barrieren(container)).toEqual([]);
    fireEvent.change(ziel, { target: { value: "50.5" } });
    klicke("Speichern");
    expect((await screen.findByRole("alert")).textContent).toContain("Betrag ist ungültig");
    expect(anfragen(attrappe).every((a) => a.method === "GET")).toBe(true);
    fireEvent.change(ziel, { target: { value: "1.050,50" } });
    klicke("Speichern");
    expect((await geschrieben(attrappe, "PUT")).koerper).toEqual({ betrag: "1050.50" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    klicke("Grenze ändern");
    fireEvent.change(screen.getByLabelText("Grenze in Prozent"), { target: { value: "12,5 %" } });
    klicke("Speichern");
    await waitFor(async () =>
      expect((await geschrieben(attrappe, "PUT")).koerper).toEqual({ prozent: "12.5" }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    klicke("Grenze ändern");
    klicke("Grenze entfernen");
    await waitFor(async () =>
      expect((await geschrieben(attrappe, "PUT")).koerper).toEqual({ prozent: null }),
    );
  });

  it.each([
    [0, "Kein Papier liegt über deiner Grenze von 25\u00a0%."],
    [1, "Ein Papier liegt über deiner Grenze von 25\u00a0%."],
    [3, "3 Papiere liegen über deiner Grenze von 25\u00a0%."],
  ])("sagt zur Grenze nur, wie viele darüber liegen: %i", async (ueber_grenze, satz) => {
    await zeige("ertrag", mitWerten({ grenze: "25", ueber_grenze }));
    expect(screen.getByText(satz, { normalizer: (t) => t })).toBeTruthy();
  });

  it("stellt das gewählte Jahr neben das davor; künftige Monate bleiben offen", async () => {
    const [jahr] = AUSWERTUNG.jahre;
    await zeige(
      "ertrag",
      mitWerten({
        jahre: [jahr, { ...jahr, jahr: 2024 }, { ...jahr, jahr: 2023 }],
        im_monat_vorjahr: { angekommen: "0.40", davor: "0.60" },
      }),
    );
    expect(screen.getByText(/2024 waren es 0,40/)).toBeTruthy();
    const kopf = () =>
      within(tabelle("Ausschüttungen je Monat"))
        .getAllByRole("columnheader")
        .map((zelle) => zelle.textContent);
    expect(kopf()).toEqual(["Monat", "2024", "2025"]);
    const juli = screen.getByRole("rowheader", { name: "Juli" }).closest("tr")!;
    expect(juli.textContent).toBe("Juli0,00\u00a0€–");
    fireEvent.change(screen.getByLabelText("Jahr"), { target: { value: "2023" } });
    expect(kopf()).toEqual(["Monat", "2023"]);
  });

  it("fasst verkaufte Wertpapiere in einer Zeile zusammen, damit die Summe aufgeht", async () => {
    await zeige(
      "ertrag",
      mitWerten({
        nicht_mehr: { anzahl: 2, ausschuettungen: { angekommen: "4.00", davor: "5.00" } },
        ausschuettungen: { angekommen: "10.00", davor: "13.00" },
      }),
    );
    const ertrag = tabelle("Ertrag je Wertpapier");
    expect(namen("Ertrag je Wertpapier").at(-1)).toBe("Nicht mehr im Bestand (2 Wertpapiere)");
    expect(ertrag.textContent).toContain("6,5\u00a0%8,0\u00a0%92,59\u00a0€+23,59\u00a0€");
    expect(ertrag.querySelector("tfoot")!.textContent).toBe("Summe10,00\u00a0€92,59\u00a0€");
  });
});
