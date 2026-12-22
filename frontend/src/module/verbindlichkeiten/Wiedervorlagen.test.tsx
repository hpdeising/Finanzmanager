// SPDX-License-Identifier: AGPL-3.0-or-later
// Wiedervorlagen an Akte und Gläubiger (Fachkonzept Kap. 4.5, 5.4; E-57). Alle Texte sind
// erfunden.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { heute } from "../../kern/datum";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { NeueWiedervorlage, Wiedervorlagen } from "./Wiedervorlagen";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AKTE = "3c2b1a09-8f7e-4d6c-9b5a-493827160f5e";
const GLAEUBIGER = "5d0f4a3e-1c2b-4a9d-8e7f-6a5b4c3d2e1f";
const AN_AKTE = `/api/verbindlichkeiten/akten/${AKTE}/wiedervorlagen`;
const AM_GLAEUBIGER = `/api/verbindlichkeiten/glaeubiger/${GLAEUBIGER}/wiedervorlagen`;
const OFFEN = {
  id: "9a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
  betreff: "Antwort zum Ratenangebot",
  kategorie: "frist_gegenseite",
  faellig_am: "2025-06-28",
  erledigt_am: null,
  notiz: "Zusage kam telefonisch,\nschriftlich fehlt sie.",
  notiz_nicht_lesbar: false,
  stand: "ueberfaellig",
  angelegt_am: "2025-06-01T10:00:00Z",
};
const ERLEDIGT = {
  ...OFFEN,
  id: "7c6b5a49-3827-4615-a4b3-c2d1e0f9a8b7",
  betreff: "Kontoauszug prüfen",
  kategorie: "kontrolle",
  faellig_am: "2025-05-02",
  erledigt_am: "2025-05-03",
  notiz: null,
  stand: "erledigt",
};
const UNLESBAR = {
  ...OFFEN,
  id: "4f3e2d1c-0b9a-4876-9543-210fedcba987",
  betreff: "Unterlagen nachreichen",
  kategorie: "eigene_frist",
  notiz: null,
  notiz_nicht_lesbar: true,
  stand: "bald",
};
const LEER = () => new Response(null, { status: 204 });

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, methode: string, pfad: string) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method === methode && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

/** Stand und Inhalt je Eintrag einer Liste, ohne die Knöpfe. */
function eintraege(name: string | RegExp): (string | null)[][] {
  const bereich = screen.getByRole("region", { name });
  return [...bereich.querySelectorAll("li.fm-wv")].map((li) => [
    li.querySelector(".fm-wv__stand")?.textContent ?? null,
    li.querySelector(".fm-wv__inhalt")?.textContent ?? null,
  ]);
}

describe("Wiedervorlagen", () => {
  it("zeigt Wiedervorlagen der Akte mit Stand und Kategorie, nie als bloße Frist", async () => {
    bildeApiNach({ [AN_AKTE]: [OFFEN, UNLESBAR, ERLEDIGT] });
    render(<Wiedervorlagen akteId={AKTE} bearbeiten />);
    await screen.findByText("Antwort zum Ratenangebot");
    // Offen in der Liste, erledigt zugeklappt daneben (Entwurf der Aktenseite vom 21.12.2026).
    expect(eintraege(/^Wiedervorlagen/)).toEqual([
      [
        "Überfälligfällig am 28.06.2025",
        `Antwort zum RatenangebotEingetragene Frist der GegenseiteNotiz anzeigen${OFFEN.notiz}`,
      ],
      [
        "Bald fälligfällig am 28.06.2025",
        "Unterlagen nachreichenEingetragene eigene Fristnicht lesbar",
      ],
    ]);
    const erledigt = screen.getByRole("region", { name: /^Erledigte Wiedervorlagen/ });
    expect(erledigt.querySelector("details")?.open).toBe(false);
    expect(eintraege(/^Erledigte Wiedervorlagen/)).toEqual([
      ["erledigt am 03.05.2025fällig am 02.05.2025", "Kontoauszug prüfenKontrolle"],
    ]);
    // Die Notiz steht zugeklappt unter dem Betreff.
    expect(screen.getByText("Notiz anzeigen").closest("details")?.open).toBe(false);
    // Erledigen nur für offene, deren Notiz sich öffnen lässt; wieder öffnen nur erledigte.
    expect(screen.getAllByRole("button", { name: "Erledigt" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Wieder öffnen" })).toHaveLength(1);
    // Neue Wiedervorlagen der Akte kommen über den Dialog im Kopf, nicht über die Liste.
    expect(screen.queryByLabelText("Kategorie")).toBeNull();
    expect(await barrieren(document.body)).toEqual([]);
    cleanup();
    render(<NeueWiedervorlage akteId={AKTE} fertig={() => undefined} />);
    const kategorien = [...screen.getByLabelText("Kategorie").querySelectorAll("option")].map(
      (o) => o.textContent ?? "",
    );
    expect(kategorien.filter((k) => /Frist/.test(k) && !/[Ee]ingetragen/.test(k))).toEqual([]);
  });

  it("zählt die offenen nach Stand", async () => {
    bildeApiNach({
      [AN_AKTE]: [
        OFFEN,
        { ...OFFEN, id: "1b2c3d4e-5f6a-4b7c-8d9e-0f1a2b3c4d5e" },
        UNLESBAR,
        ERLEDIGT,
      ],
    });
    render(<Wiedervorlagen akteId={AKTE} bearbeiten />);
    await screen.findAllByText("Antwort zum Ratenangebot");
    const stand = screen.getByRole("region", { name: "Stand" });
    expect(
      [...stand.querySelectorAll(".fm-legende__zeile")].map((z) => [
        z.querySelector("dt")?.textContent,
        z.querySelector("dd")?.textContent,
      ]),
    ).toEqual([
      ["Überfällig", "2"],
      ["Heute fällig", "0"],
      ["Bald fällig", "1"],
      ["Offen", "0"],
    ]);
    expect(await barrieren(document.body)).toEqual([]);
  });

  it("öffnet eine erledigte Wiedervorlage wieder und behält ihre Angaben", async () => {
    const attrappe = bildeApiNach({
      [AN_AKTE]: [ERLEDIGT],
      [`PUT ${AN_AKTE}/${ERLEDIGT.id}`]: LEER(),
    });
    render(<Wiedervorlagen akteId={AKTE} bearbeiten />);
    await screen.findByText("Kontoauszug prüfen");
    expect(screen.getByText("Keine offenen Wiedervorlagen.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Wieder öffnen" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", `${AN_AKTE}/${ERLEDIGT.id}`)).toEqual([
        {
          betreff: ERLEDIGT.betreff,
          kategorie: ERLEDIGT.kategorie,
          faellig_am: ERLEDIGT.faellig_am,
          erledigt_am: null,
          notiz: null,
        },
      ]),
    );
  });

  it("zeigt ohne Recht zum Bearbeiten nur die Liste", async () => {
    bildeApiNach({ [AN_AKTE]: [OFFEN] });
    render(<Wiedervorlagen akteId={AKTE} bearbeiten={false} />);
    await screen.findByText("Antwort zum Ratenangebot");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Wiedervorlage eintragen" })).toBeNull();
    expect(screen.queryByRole("columnheader", { name: "Korrektur" })).toBeNull();
  });

  it("trägt eine Wiedervorlage am Gläubiger ein", async () => {
    const attrappe = bildeApiNach({
      [AM_GLAEUBIGER]: [],
      [`POST ${AM_GLAEUBIGER}`]: new Response(JSON.stringify({ id: OFFEN.id }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    });
    render(<Wiedervorlagen glaeubigerId={GLAEUBIGER} />);
    expect(await screen.findByText("Am Gläubiger steht keine Wiedervorlage.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Wiedervorlagen am Gläubiger" })).toBeTruthy();
    expect((screen.getByLabelText("Betreff") as HTMLInputElement).maxLength).toBe(300);
    fireEvent.change(screen.getByLabelText("Betreff"), { target: { value: "Auskunft abwarten" } });
    fireEvent.change(screen.getByLabelText("Kategorie"), {
      target: { value: "rechtsbehelf_ausserhalb_katalog" },
    });
    fireEvent.change(screen.getByLabelText("Fällig am"), { target: { value: "2025-07-15" } });
    fireEvent.change(screen.getByLabelText(/^Notiz/), { target: { value: "   " } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(await screen.findByText("Gespeichert.")).toBeTruthy();
    expect(await koerper(attrappe, "POST", AM_GLAEUBIGER)).toEqual([
      {
        betreff: "Auskunft abwarten",
        kategorie: "rechtsbehelf_ausserhalb_katalog",
        faellig_am: "2025-07-15",
        erledigt_am: null,
        notiz: null,
      },
    ]);
  });

  it("erledigt mit dem heutigen Tag und behält Notiz und Angaben", async () => {
    const attrappe = bildeApiNach({
      [AN_AKTE]: [OFFEN],
      [`PUT ${AN_AKTE}/${OFFEN.id}`]: LEER(),
    });
    render(<Wiedervorlagen akteId={AKTE} bearbeiten />);
    await screen.findByText("Antwort zum Ratenangebot");
    fireEvent.click(screen.getByRole("button", { name: "Erledigt" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", `${AN_AKTE}/${OFFEN.id}`)).toEqual([
        {
          betreff: OFFEN.betreff,
          kategorie: OFFEN.kategorie,
          faellig_am: OFFEN.faellig_am,
          erledigt_am: heute(),
          notiz: OFFEN.notiz,
        },
      ]),
    );
  });

  it("ändert eine Wiedervorlage und löscht sie nach Rückfrage", async () => {
    const attrappe = bildeApiNach({
      [AM_GLAEUBIGER]: [UNLESBAR],
      [`PUT ${AM_GLAEUBIGER}/${UNLESBAR.id}`]: LEER(),
      [`DELETE ${AM_GLAEUBIGER}/${UNLESBAR.id}`]: LEER(),
    });
    render(<Wiedervorlagen glaeubigerId={GLAEUBIGER} />);
    await screen.findByText("Unterlagen nachreichen");
    fireEvent.click(screen.getByRole("button", { name: "Ändern" }));
    expect(screen.getByRole("heading", { name: "Wiedervorlage ändern" })).toBeTruthy();
    expect(screen.getByText(/bisherige Notiz lässt sich nicht öffnen/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/^Erledigt am/), { target: { value: "2025-06-30" } });
    fireEvent.change(screen.getByLabelText(/^Notiz/), { target: { value: "neu" } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", `${AM_GLAEUBIGER}/${UNLESBAR.id}`)).toEqual([
        {
          betreff: UNLESBAR.betreff,
          kategorie: "eigene_frist",
          faellig_am: UNLESBAR.faellig_am,
          erledigt_am: "2025-06-30",
          notiz: "neu",
        },
      ]),
    );
    expect(await screen.findByRole("heading", { name: "Wiedervorlage eintragen" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig löschen" }));
    await waitFor(() =>
      expect(
        anfragen(attrappe).filter(
          (a) =>
            a.method === "DELETE" && new URL(a.url).pathname === `${AM_GLAEUBIGER}/${UNLESBAR.id}`,
        ),
      ).toHaveLength(1),
    );
  });

  it("meldet einen Fehler des Servers", async () => {
    bildeApiNach({
      [AN_AKTE]: [OFFEN],
      [`POST ${AN_AKTE}`]: new Response(
        JSON.stringify({
          detail: "Die Akte ist als irrtümlich angelegt geschlossen; sie nimmt nichts mehr an.",
        }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      ),
    });
    const fertig = vi.fn();
    render(<NeueWiedervorlage akteId={AKTE} fertig={fertig} />);
    fireEvent.change(screen.getByLabelText("Betreff"), { target: { value: "Neu" } });
    fireEvent.change(screen.getByLabelText("Fällig am"), { target: { value: "2025-07-15" } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(await screen.findByText(/irrtümlich angelegt geschlossen/)).toBeTruthy();
    expect(fertig).not.toHaveBeenCalled();
  });
});
