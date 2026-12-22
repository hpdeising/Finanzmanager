// SPDX-License-Identifier: AGPL-3.0-or-later
// Überblick einer Akte (Entwurf der Aktenseite vom 21.12.2026): was ansteht, Zusammensetzung der
// Restschuld mit Tabelle, was fehlt (E-65) und was zuletzt passiert ist. Alle Daten sind
// erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type Schemas } from "../../kern/api/client";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { DETAIL, ID } from "./testakte";
import { Ueberblick } from "./Ueberblick";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const BASIS = `/api/verbindlichkeiten/akten/${ID}`;
const AKTE = DETAIL as unknown as Schemas["AkteSeite"];
type Frist = Schemas["FristAusgabe"];
const WIEDERVORLAGE = {
  kategorie: "wiedervorlage",
  erledigt_am: null,
  notiz: null,
  notiz_nicht_lesbar: false,
  angelegt_am: "2025-06-01T08:00:00Z",
};
const WIEDERVORLAGEN = [
  {
    ...WIEDERVORLAGE,
    id: "a0000000-0000-4000-8000-000000000001",
    betreff: "Eingang der ersten Rate prüfen",
    faellig_am: "2025-06-20",
    stand: "ueberfaellig",
  },
  {
    ...WIEDERVORLAGE,
    id: "a0000000-0000-4000-8000-000000000002",
    betreff: "Antwort auf das Angebot prüfen",
    faellig_am: "2025-07-02",
    stand: "bald",
    notiz_nicht_lesbar: true,
  },
  {
    ...WIEDERVORLAGE,
    id: "a0000000-0000-4000-8000-000000000003",
    betreff: "Nach der Abtretung fragen",
    faellig_am: "2025-08-01",
    stand: "offen",
  },
  {
    ...WIEDERVORLAGE,
    id: "a0000000-0000-4000-8000-000000000004",
    betreff: "Kontoauszug ablegen",
    faellig_am: "2025-09-01",
    stand: "offen",
  },
  {
    ...WIEDERVORLAGE,
    id: "a0000000-0000-4000-8000-000000000005",
    betreff: "Alte Sache",
    faellig_am: "2025-01-01",
    erledigt_am: "2025-01-02",
    stand: "erledigt",
  },
];
const VERLAUF = ["2025-01-10", "2025-02-03", "2025-03-04", "2025-04-05"].map((datum, i) => ({
  id: `b0000000-0000-4000-8000-00000000000${i}`,
  typ: "schriftverkehr",
  datum,
  uhrzeit: null,
  richtung: "eingehend",
  art: "Brief",
  text: `Brief Nummer ${i + 1}`,
  nicht_lesbar: false,
  betrag: null,
  storniert: false,
}));

function zeige(akte: object = AKTE, bearbeitbar = true, geaendert = vi.fn()) {
  render(
    <Ueberblick
      akte={akte as Schemas["AkteSeite"]}
      bearbeitbar={bearbeitbar}
      geaendert={geaendert}
    />,
  );
  return geaendert;
}

function karte(name: string): HTMLElement {
  return screen.getByRole("heading", { name, level: 2 }).closest("section")!;
}

describe("Überblick", () => {
  it("zeigt die drei nächsten offenen Wiedervorlagen, Fristen und den Weg zu allen", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2025-03-10T10:00:00") });
    bildeApiNach({
      [`${BASIS}/wiedervorlagen`]: WIEDERVORLAGEN,
      [`POST ${BASIS}/chronik`]: [],
    });
    zeige();
    await screen.findByText("Eingang der ersten Rate prüfen");
    const an = karte("Was steht an?");
    expect(within(an).queryByText("Kontoauszug ablegen")).toBeNull();
    expect(within(an).queryByText("Alte Sache")).toBeNull();
    expect(within(an).getByText("Überfällig").textContent).toBe("Überfällig");
    expect(within(an).getByText("fällig am 20.06.2025")).toBeTruthy();
    // Eine Notiz, die sich nicht öffnen lässt, ginge beim Erledigen verloren: kein Knopf.
    expect(within(an).getAllByRole("button", { name: "Erledigt" })).toHaveLength(2);
    const ansehen = within(an).getByRole("link", {
      name: /^Ansehen\W+Eingang der ersten Rate prüfen$/,
    });
    expect(ansehen.getAttribute("href")).toBe(
      `#/akten/${ID}/wiedervorlagen?ziel=wv-a0000000-0000-4000-8000-000000000001`,
    );
    expect(within(an).getByRole("link", { name: "Alle 4 Wiedervorlagen" })).toBeTruthy();
    // Die berechnete Frist mit Ende, Art und Norm.
    expect(within(an).getByText("Ende 17.03.2025")).toBeTruthy();
    expect(within(an).getByText("Widerspruch gegen Mahnbescheid")).toBeTruthy();
    expect(within(an).getByText("§ 692 Abs. 1 Nr. 3, § 694 Abs. 1 ZPO")).toBeTruthy();
    expect(within(an).queryByRole("link", { name: "Alle Fristen, auch abgelaufene" })).toBeNull();
    expect(await barrieren(document.body)).toEqual([]);
  });

  it("zeigt nur Fristen, die heute oder später enden, Notfristen oben (Kap. 10)", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2025-03-10T10:00:00") });
    const frist = (name: string, ende: string, art: Frist["art"]): Frist => ({
      name,
      norm: "§ 1 Erfundene Norm",
      ausloeser: "zustellung_mahnbescheid",
      ende,
      art,
      warnstufen: [],
      hinweis: null,
    });
    bildeApiNach({ [`${BASIS}/wiedervorlagen`]: [], [`POST ${BASIS}/chronik`]: [] });
    zeige({
      ...AKTE,
      fristen: [
        frist("Abgelaufene Frist", "2025-03-09", "notfrist"),
        frist("Spätere Frist", "2025-04-01", "materiell"),
        frist("Frist bis heute", "2025-03-10", "prozessual"),
        frist("Spätere Notfrist", "2025-05-02", "notfrist"),
      ],
    });
    const an = karte("Was steht an?");
    await within(an).findByText("Keine offenen Wiedervorlagen.");
    const namen = within(an)
      .getAllByRole("listitem")
      .map((li) => li.children[1]?.textContent);
    expect(namen).toEqual(["Spätere Notfrist", "Frist bis heute", "Spätere Frist"]);
    expect(within(an).queryByText("Abgelaufene Frist")).toBeNull();
    const alle = within(an).getByRole("link", { name: "Alle Fristen, auch abgelaufene" });
    expect(alle.getAttribute("href")).toBe(`#/akten/${ID}/forderung?ziel=fristen`);
  });

  it("sagt, wenn alle Fristen abgelaufen sind, und verweist auf die Liste", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2025-03-18T10:00:00") });
    bildeApiNach({ [`${BASIS}/wiedervorlagen`]: [], [`POST ${BASIS}/chronik`]: [] });
    zeige();
    const an = karte("Was steht an?");
    expect(await within(an).findByText("Keine anstehenden Fristen.")).toBeTruthy();
    expect(within(an).queryByText("Widerspruch gegen Mahnbescheid")).toBeNull();
    expect(within(an).getByRole("link", { name: "Alle Fristen, auch abgelaufene" })).toBeTruthy();
  });

  it("erledigt eine Wiedervorlage heute und lädt die Akte neu", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2025-06-30T10:00:00") });
    const attrappe = bildeApiNach({
      [`${BASIS}/wiedervorlagen`]: WIEDERVORLAGEN,
      [`POST ${BASIS}/chronik`]: [],
      [`PUT ${BASIS}/wiedervorlagen/a0000000-0000-4000-8000-000000000001`]: {},
    });
    const geaendert = zeige();
    fireEvent.click((await screen.findAllByRole("button", { name: "Erledigt" }))[0]!);
    await waitFor(() => expect(geaendert).toHaveBeenCalledTimes(1));
    const put = anfragen(attrappe).find((a) => a.method === "PUT")!;
    expect(JSON.parse(await put.text())).toEqual({
      betreff: "Eingang der ersten Rate prüfen",
      kategorie: "wiedervorlage",
      faellig_am: "2025-06-20",
      erledigt_am: "2025-06-30",
      notiz: null,
    });
    vi.useRealTimers();
  });

  it("zeigt die Zusammensetzung als Balken, Legende und Tabelle mit denselben Werten", async () => {
    bildeApiNach({ [`${BASIS}/wiedervorlagen`]: [], [`POST ${BASIS}/chronik`]: [] });
    const mitNebenforderung = {
      ...AKTE,
      berechnung: { ...AKTE.berechnung!, nebenforderung: "40.00", restschuld: "902.34" },
    };
    zeige(mitNebenforderung);
    const zus = karte("Woraus besteht die Restschuld?");
    const balken = within(zus).getByRole("img");
    expect(balken.getAttribute("aria-label")).toBe(
      "Zusammensetzung der Restschuld: Hauptforderung 850,00\u00a0€, Zinsen 12,34\u00a0€, " +
        "Nebenforderung, noch nicht aufgeteilt 40,00\u00a0€",
    );
    // Teile über null, im Verhältnis ihrer Beträge, wie sie der Server liefert.
    const teile = [...balken.querySelectorAll<HTMLElement>(".fm-anteile__teil")];
    expect(teile.map((t) => [t.className, t.style.flexGrow])).toEqual([
      ["fm-anteile__teil fm-farbe-1", "850"],
      ["fm-anteile__teil fm-farbe-2", "12.34"],
      ["fm-anteile__teil fm-farbe-offen", "40"],
    ]);
    expect(within(zus).getByText(/zuerst auf sie angerechnet/)).toBeTruthy();
    expect(
      within(zus).getByRole("link", { name: "Nebenforderung aufteilen" }).getAttribute("href"),
    ).toBe(`#/akten/${ID}/forderung?ziel=bestandteile`);
    const tabelle = within(zus).getByRole("table");
    expect(
      [...tabelle.querySelectorAll("tbody tr")].map((z) =>
        [...z.children].map((c) => c.textContent),
      ),
    ).toEqual([
      ["Hauptforderung", "850,00\u00a0€"],
      ["Zinsen", "12,34\u00a0€"],
      ["Kosten", "0,00\u00a0€"],
      ["Nebenforderung, noch nicht aufgeteilt", "40,00\u00a0€"],
      ["Überzahlung", "0,00\u00a0€"],
      ["Restschuld", "902,34\u00a0€"],
    ]);
    expect(tabelle.closest("details")?.querySelector("summary")?.textContent).toBe("Als Tabelle");
  });

  it("springt aus „Was fehlt“ zu dem Feld, an dem die Angabe fehlt", async () => {
    bildeApiNach({ [`${BASIS}/wiedervorlagen`]: [], [`POST ${BASIS}/chronik`]: [] });
    zeige({
      ...AKTE,
      fehlende_angaben: [
        { angabe: "zinsregel", bestandteil: "hauptforderung", titel_id: null, ereignis_id: null },
        { angabe: "titel_aktenzeichen", bestandteil: null, titel_id: null, ereignis_id: null },
      ],
    });
    const fehlt = karte("Was fehlt");
    const links = within(fehlt).getAllByRole("link");
    expect(links.map((l) => [l.textContent, l.getAttribute("href")])).toEqual([
      [
        "Ergänzen: Zinsregel der Hauptforderung (Hauptforderung)",
        `#/akten/${ID}/forderung?ziel=bestandteile`,
      ],
      ["Ergänzen: Aktenzeichen des Titels", `#/akten/${ID}/forderung?ziel=titel`],
    ]);
    expect(within(fehlt).getByRole("button", { name: "Als vollständig markieren" })).toBeTruthy();
    await screen.findByText("Noch keine Einträge.");
  });

  it("bietet mit „lesen“ nichts zum Ändern an", async () => {
    bildeApiNach({ [`${BASIS}/wiedervorlagen`]: WIEDERVORLAGEN, [`POST ${BASIS}/chronik`]: [] });
    zeige(
      {
        ...AKTE,
        fehlende_angaben: [
          { angabe: "zinsregel", bestandteil: "hauptforderung", titel_id: null, ereignis_id: null },
        ],
      },
      false,
    );
    await screen.findByText("Eingang der ersten Rate prüfen");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("link", { name: /^Ergänzen/ })).toBeNull();
  });

  it("zeigt unter „Zuletzt passiert“ die drei neuesten Einträge", async () => {
    bildeApiNach({ [`${BASIS}/wiedervorlagen`]: [], [`POST ${BASIS}/chronik`]: VERLAUF });
    zeige();
    await screen.findByText("Brief Nummer 4");
    const zul = karte("Zuletzt passiert");
    expect(
      [...zul.querySelectorAll(".fm-zeitstrahl__tag")].map((t) => t.textContent),
    ).toEqual(["05.04.2025", "04.03.2025", "03.02.2025"]);
    expect(
      within(zul).getByRole("link", { name: "Ganzen Verlauf ansehen" }).getAttribute("href"),
    ).toBe(`#/akten/${ID}/verlauf`);
    // Im Überblick keine Knöpfe am Eintrag.
    expect(within(zul).queryByRole("button", { name: "Ändern" })).toBeNull();
  });
});
