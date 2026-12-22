// SPDX-License-Identifier: AGPL-3.0-or-later
// Verlauf einer Akte (Entwurf der Aktenseite vom 21.12.2026; Fachkonzept Kap. 4.5, E-57, E-62):
// ein Zeitstrahl aus Zahlungen, Ereignissen und Schriftverkehr, der die Chronik ersetzt. Alle
// Texte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type Schemas } from "../../kern/api/client";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { zeitpunkt } from "./Schriftverkehr";
import { DETAIL, ID } from "./testakte";
import { PAKET, Verlauf } from "./Verlauf";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const AKTE = DETAIL as unknown as Schemas["AkteSeite"];
const BASIS = `/api/verbindlichkeiten/akten/${ID}`;
const EINTRAG = { betrag: null, storniert: false, nicht_lesbar: false };
const BRIEF = {
  ...EINTRAG,
  id: "9a1b2c3d-4e5f-4a6b-8c7d-0000000000b1",
  typ: "schriftverkehr",
  datum: "2024-03-05",
  uhrzeit: "09:30",
  richtung: "eingehend",
  art: "Brief",
  text: "Mahnung mit Frist\nzweite Zeile",
};
// Dieselbe Kennung wie die Zahlung in DETAIL.
const ZAHLUNG = {
  ...EINTRAG,
  id: "9a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
  typ: "zahlung",
  datum: "2025-02-03",
  uhrzeit: null,
  richtung: null,
  art: null,
  text: null,
  betrag: "150.00",
};
const UNLESBAR = {
  ...BRIEF,
  id: "7c6b5a49-3827-4615-a4b3-c2d1e0f9a8b7",
  datum: "2025-03-07",
  uhrzeit: null,
  richtung: "intern",
  art: null,
  text: null,
  nicht_lesbar: true,
};
const UEBERNAHME = {
  ...EINTRAG,
  id: "3e2d1c0b-9a87-4654-8321-0fedcba98765",
  typ: "stand_uebernommen",
  datum: "2025-04-01",
  uhrzeit: null,
  richtung: null,
  art: null,
  text: null,
};
const LEER = () => new Response(null, { status: 204 });

function zeigeVerlauf(akte: object = AKTE, geaendert = vi.fn()) {
  render(
    <Verlauf
      akte={akte as Schemas["AkteSeite"]}
      bearbeitbar={
        (akte as Schemas["AkteSeite"]).stufe !== "lesen" &&
        !(akte as Schemas["AkteSeite"]).irrtuemlich.geschlossen
      }
      geaendert={geaendert}
    />,
  );
  return geaendert;
}

function punkte(): HTMLElement[] {
  return [...document.querySelectorAll<HTMLElement>(".fm-zeitstrahl__punkt")];
}

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, methode: string, pfad: string) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method === methode && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

describe("zeitpunkt", () => {
  it("nennt die Uhrzeit nur, wenn es eine gibt", () => {
    expect(zeitpunkt("2024-03-05", "09:30")).toBe("05.03.2024, 09:30 Uhr");
    expect(zeitpunkt("2024-03-05", null)).toBe("05.03.2024");
  });
});

describe("Verlauf", () => {
  it("zeigt alle Einträge als Zeitstrahl, das Neueste oben", async () => {
    bildeApiNach({
      [`POST ${BASIS}/chronik`]: [BRIEF, ZAHLUNG, UNLESBAR],
      [`${BASIS}/dokumente`]: [],
    });
    // Mit „lesen“ ohne Knöpfe, damit nur die Einträge selbst im Text stehen.
    zeigeVerlauf({ ...AKTE, stufe: "lesen" });
    await screen.findByText("05.03.2024, 09:30 Uhr");
    expect(punkte().map((p) => p.textContent)).toEqual([
      "07.03.2025SchriftverkehrIntern (eigener Vermerk)nicht lesbar",
      "03.02.2025Zahlung150,00\u00a0€",
      `05.03.2024, 09:30 UhrSchriftverkehrEingehend · Brief${BRIEF.text}`,
    ]);
    // Der Text behält seine Umbrüche und ist auf zwei Zeilen gekürzt.
    const text = within(punkte()[2]!).getByText(/Mahnung mit Frist/);
    expect(text.className).toContain("fm-mehrzeilig");
    expect(text.className).toContain("fm-kurz-2");
    expect(screen.getByRole("heading", { name: "Verlauf" })).toBeTruthy();
    expect(await barrieren(document.body)).toEqual([]);
  });

  it("bietet Ändern und Löschen beim Schriftverkehr, Stornieren bei der Zahlung", async () => {
    bildeApiNach({
      [`POST ${BASIS}/chronik`]: [BRIEF, ZAHLUNG, UEBERNAHME],
      [`${BASIS}/dokumente`]: [],
    });
    zeigeVerlauf();
    await screen.findByText("05.03.2024, 09:30 Uhr");
    const [uebernahme, zahlung, brief] = punkte();
    expect(within(brief!).getByRole("button", { name: "Ändern" })).toBeTruthy();
    expect(within(brief!).getByRole("button", { name: "Löschen" })).toBeTruthy();
    expect(within(zahlung!).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Stornieren",
    ]);
    // Die Ereignisse der Übernahme mit Stand bleiben (E-65).
    expect(within(uebernahme!).queryByRole("button")).toBeNull();
  });

  it.each([
    ["mit der Stufe „lesen“", { ...AKTE, stufe: "lesen" }],
    ["an einer irrtümlich angelegten Akte", { ...AKTE, irrtuemlich: { geschlossen: true } }],
  ])("bietet %s nichts zum Bearbeiten an", async (_fall, akte) => {
    bildeApiNach({ [`POST ${BASIS}/chronik`]: [BRIEF, ZAHLUNG], [`${BASIS}/dokumente`]: [] });
    zeigeVerlauf(akte);
    await screen.findByText("05.03.2024, 09:30 Uhr");
    for (const punkt of punkte()) {
      expect(within(punkt).queryByRole("button")).toBeNull();
    }
  });

  it("sendet Richtung und Suche im Rumpf, nie in der Adresse", async () => {
    const attrappe = bildeApiNach({ [`POST ${BASIS}/chronik`]: [], [`${BASIS}/dokumente`]: [] });
    zeigeVerlauf();
    expect(await screen.findByText("Noch keine Einträge.")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Intern (eigener Vermerk)" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Eingehend" }));
    fireEvent.change(screen.getByRole("searchbox", { name: /^Suche im Schriftverkehr/ }), {
      target: { value: "  Mahnung Frist " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Anzeigen" }));
    expect(await screen.findByText("Keine Einträge zu dieser Auswahl.")).toBeTruthy();
    expect(await koerper(attrappe, "POST", `${BASIS}/chronik`)).toEqual([
      { richtungen: [], suche: "" },
      { richtungen: ["eingehend", "intern"], suche: "Mahnung Frist" },
    ]);
    for (const anfrage of anfragen(attrappe)) {
      expect(new URL(anfrage.url).search).toBe("");
    }
    fireEvent.click(screen.getByRole("button", { name: "Alle zeigen" }));
    await waitFor(() =>
      expect(
        anfragen(attrappe).filter((a) => new URL(a.url).pathname === `${BASIS}/chronik`),
      ).toHaveLength(3),
    );
    expect(await screen.findByText("Noch keine Einträge.")).toBeTruthy();
  });

  it("wählt nach Art aus dem Geladenen aus und zählt je Art", async () => {
    const attrappe = bildeApiNach({
      [`POST ${BASIS}/chronik`]: [BRIEF, ZAHLUNG, UNLESBAR, UEBERNAHME],
      [`${BASIS}/dokumente`]: [],
    });
    zeigeVerlauf();
    await screen.findByText("05.03.2024, 09:30 Uhr");
    const gruppe = screen.getByRole("group", { name: "Nach Art filtern" });
    const knoepfe = within(gruppe).getAllByRole("button");
    expect(knoepfe.map((k) => [k.textContent, k.getAttribute("aria-pressed")])).toEqual([
      ["Alle 4", "true"],
      ["Schriftverkehr 2", "false"],
      ["Ereignisse 1", "false"],
      ["Zahlungen 1", "false"],
    ]);
    fireEvent.click(within(gruppe).getByRole("button", { name: /^Zahlungen/ }));
    expect(punkte()).toHaveLength(1);
    expect(punkte()[0]!.textContent).toContain("150,00\u00a0€");
    expect(
      within(gruppe).getByRole("button", { name: /^Zahlungen/ }).getAttribute("aria-pressed"),
    ).toBe("true");
    // Ausgewählt wird nur aus dem Geladenen; der Server bekommt keine neue Anfrage.
    expect(anfragen(attrappe).filter((a) => a.method === "POST")).toHaveLength(1);
  });

  it("zeigt zuerst die neuesten Einträge und lädt ältere nach, mit dem Fokus darauf", async () => {
    const viele = Array.from({ length: PAKET + 3 }, (_, i) => ({
      ...BRIEF,
      id: `00000000-0000-4000-8000-${String(i).padStart(12, "0")}`,
      datum: `2024-01-${String(i + 1).padStart(2, "0")}`,
      uhrzeit: null,
      text: `Vermerk ${i + 1}`,
    }));
    bildeApiNach({ [`POST ${BASIS}/chronik`]: viele, [`${BASIS}/dokumente`]: [] });
    zeigeVerlauf();
    await screen.findByText(`Vermerk ${PAKET + 3}`);
    expect(punkte()).toHaveLength(PAKET);
    expect(screen.queryByText("Vermerk 3")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "3 ältere Einträge anzeigen" }));
    expect(punkte()).toHaveLength(PAKET + 3);
    expect(document.activeElement).toBe(punkte()[PAKET]);
    expect(punkte()[PAKET]!.textContent).toContain("Vermerk 3");
    expect(screen.queryByRole("button", { name: /ältere Einträge? anzeigen/ })).toBeNull();
  });

  it("zeigt den ganzen Text nur auf Wunsch, wenn er länger als zwei Zeilen ist", async () => {
    // happy-dom misst nicht: Der gekürzte Text ist hier höher als sein Rahmen.
    vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      const lang = (this.textContent ?? "").length > 20;
      return this.classList.contains("fm-kurz-2") && lang ? 80 : 40;
    });
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(40);
    bildeApiNach({ [`POST ${BASIS}/chronik`]: [BRIEF, ZAHLUNG], [`${BASIS}/dokumente`]: [] });
    zeigeVerlauf();
    await screen.findByText("05.03.2024, 09:30 Uhr");
    const knopf = await screen.findByRole("button", { name: "Ganzen Text anzeigen" });
    const text = document.getElementById(knopf.getAttribute("aria-controls") ?? "")!;
    expect(text.textContent).toBe(BRIEF.text);
    expect(knopf.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(knopf);
    expect(knopf.textContent).toBe("Weniger anzeigen");
    expect(knopf.getAttribute("aria-expanded")).toBe("true");
    expect(text.className).not.toContain("fm-kurz-2");
    fireEvent.click(knopf);
    expect(text.className).toContain("fm-kurz-2");
  });

  it("nennt die Belege eines Eintrags als Etikett zum Herunterladen", async () => {
    bildeApiNach({
      [`POST ${BASIS}/chronik`]: [BRIEF],
      [`${BASIS}/dokumente`]: [
        {
          id: "d0c00000-0000-4000-8000-000000000001",
          art: "pdf",
          dateiname: "mahnung.pdf",
          groesse: 1000,
          angelegt_am: "2024-03-05T10:00:00Z",
          belegt: [BRIEF.id],
          entwurf: false,
          bezeichnung: null,
          bezeichnung_nicht_lesbar: false,
          datum_schreiben: null,
          versendet_am: null,
          gegenstandslos: false,
        },
      ],
    });
    zeigeVerlauf();
    const beleg = await screen.findByRole("link", { name: "mahnung.pdf" });
    expect(beleg.getAttribute("href")).toBe(
      `${BASIS}/dokumente/d0c00000-0000-4000-8000-000000000001/inhalt`,
    );
    expect(beleg.closest("ul")?.getAttribute("aria-label")).toBe("Belege");
  });

  it("ändert einen Schriftverkehr im Dialog und lädt die Akte neu", async () => {
    const attrappe = bildeApiNach({
      [`POST ${BASIS}/chronik`]: [BRIEF],
      [`${BASIS}/dokumente`]: [],
      [`PUT ${BASIS}/schriftverkehr/${BRIEF.id}`]: LEER(),
    });
    const geaendert = zeigeVerlauf();
    const aendern = await screen.findByRole("button", { name: "Ändern" });
    fireEvent.click(aendern);
    const dialog = await screen.findByRole("dialog", { name: "Schriftverkehr ändern" });
    expect(document.activeElement).toBe(within(dialog).getByLabelText("Datum"));
    const text = within(dialog).getByRole("textbox", { name: /^Text/ }) as HTMLTextAreaElement;
    expect(text.value).toBe(BRIEF.text);
    fireEvent.change(within(dialog).getByLabelText(/^Uhrzeit/), { target: { value: "" } });
    fireEvent.change(text, { target: { value: "Mahnung, Frist bis 31.03." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(geaendert).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(aendern);
    expect(await koerper(attrappe, "PUT", `${BASIS}/schriftverkehr/${BRIEF.id}`)).toEqual([
      {
        datum: "2024-03-05",
        uhrzeit: null,
        richtung: "eingehend",
        art: "Brief",
        text: "Mahnung, Frist bis 31.03.",
      },
    ]);
  });

  it("warnt beim Ändern, dass Speichern einen unlesbaren Text ersetzt", async () => {
    bildeApiNach({ [`POST ${BASIS}/chronik`]: [UNLESBAR], [`${BASIS}/dokumente`]: [] });
    zeigeVerlauf();
    fireEvent.click(await screen.findByRole("button", { name: "Ändern" }));
    const dialog = await screen.findByRole("dialog", { name: "Schriftverkehr ändern" });
    expect(within(dialog).getByText(/lässt sich nicht öffnen/)).toBeTruthy();
    expect((within(dialog).getByRole("textbox", { name: /^Text/ }) as HTMLTextAreaElement).value)
      .toBe("");
  });

  it("fragt vor dem Löschen eines Schriftverkehrs nach", async () => {
    const attrappe = bildeApiNach({
      [`POST ${BASIS}/chronik`]: [BRIEF],
      [`${BASIS}/dokumente`]: [],
      [`DELETE ${BASIS}/ereignisse/${BRIEF.id}`]: LEER(),
    });
    const geaendert = zeigeVerlauf();
    fireEvent.click(await screen.findByRole("button", { name: "Löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "Behalten" }));
    expect(anfragen(attrappe).filter((a) => a.method === "DELETE")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig löschen" }));
    await waitFor(() => expect(geaendert).toHaveBeenCalledTimes(1));
    expect(anfragen(attrappe).filter((a) => a.method === "DELETE")).toHaveLength(1);
  });

  it("storniert eine Zahlung und zeigt die Meldung des Servers, wenn es scheitert", async () => {
    bildeApiNach({
      [`POST ${BASIS}/chronik`]: [ZAHLUNG],
      [`${BASIS}/dokumente`]: [],
      [`POST ${BASIS}/zahlungen/${ZAHLUNG.id}/storno`]: new Response(
        JSON.stringify({ detail: "Die Zahlung ist schon storniert." }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      ),
    });
    const geaendert = zeigeVerlauf();
    fireEvent.click(await screen.findByRole("button", { name: "Stornieren" }));
    expect(await screen.findByText("Die Zahlung ist schon storniert.")).toBeTruthy();
    expect(geaendert).not.toHaveBeenCalled();
  });
});
