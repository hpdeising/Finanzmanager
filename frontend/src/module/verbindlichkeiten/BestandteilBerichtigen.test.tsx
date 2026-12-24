// SPDX-License-Identifier: AGPL-3.0-or-later
// Bestandteil berichtigen und stornieren (Fachkonzept Kap. 4.1). Alles erfunden.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { BestandteilAktionen } from "./BestandteilBerichtigen";

const AKTE = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const BASIS = `/api/verbindlichkeiten/akten/${AKTE}/bestandteile`;

function zeige(antworten: Record<string, unknown>) {
  const attrappe = bildeApiNach(antworten);
  const fertig = vi.fn();
  const { container } = render(
    <BestandteilAktionen
      akteId={AKTE}
      fertig={fertig}
      teil={{
        kennung: "Rechnung 7",
        art: "hauptforderung",
        betrag: "1000.00",
        entstanden_am: "2024-01-15",
        faellig_am: "2024-01-31",
        kenntnis_am: "2024-02-01",
        zinsregeln: [],
      }}
    />,
  );
  return { attrappe, fertig, container };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Bestandteil", () => {
  it("berichtigt Betrag und Tage und lässt den Rest, wie er ist", async () => {
    const { attrappe, fertig, container } = zeige({ [`POST ${BASIS}/berichtigung`]: {} });
    fireEvent.click(screen.getByRole("button", { name: "Berichtigen" }));
    expect(screen.getByRole("heading", { name: "Rechnung 7 berichtigen" })).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    const betrag = screen.getByLabelText("Betrag in Euro");
    fireEvent.change(betrag, { target: { value: "elf" } });
    fireEvent.submit(betrag.closest("form")!);
    expect(await screen.findByText(/Der Betrag ist ungültig/)).toBeTruthy();
    expect(anfragen(attrappe)).toHaveLength(0);
    fireEvent.change(betrag, { target: { value: "1.200,50" } });
    fireEvent.change(screen.getByLabelText(/^Fällig am/), { target: { value: "" } });
    fireEvent.submit(betrag.closest("form")!);
    await waitFor(() => expect(fertig).toHaveBeenCalledOnce());
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(await anfragen(attrappe)[0]!.json()).toEqual({
      kennung: "Rechnung 7",
      betrag: "1200.50",
      entstanden_am: "2024-01-15",
      faellig_am: null,
      kenntnis_am: "2024-02-01",
    });
  });

  it("storniert erst nach Rückfrage und zeigt, warum es nicht geht", async () => {
    const grund = "Ein Erlass nennt diesen Bestandteil.";
    const { attrappe, fertig } = zeige({
      [`POST ${BASIS}/storno`]: new Response(JSON.stringify({ detail: grund }), {
        status: 422,
        headers: { "Content-Type": "application/json" },
      }),
    });
    fireEvent.click(screen.getByRole("button", { name: "Stornieren" }));
    expect(anfragen(attrappe)).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Ja, stornieren" }));
    expect(await screen.findByText(grund)).toBeTruthy();
    expect(await anfragen(attrappe)[0]!.json()).toEqual({ kennung: "Rechnung 7" });
    expect(fertig).not.toHaveBeenCalled();
  });
});
