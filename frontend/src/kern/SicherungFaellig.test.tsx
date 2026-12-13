// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { SICHERN_WINDOWS } from "./SichernBefehl";
import { ALTE_SICHERUNGEN, SicherungFaellig } from "./SicherungFaellig";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AUFTRAG = "0b5f3c2e-6a1d-4c8e-9f7a-2d4e6b8a0c1f";
const STAND = `/api/sicherungsauftraege/${AUFTRAG}`;
const DATEI = "finanzmanager-20261208T213000Z.sicherung";
const LAEUFT = "Der Finanzmanager legt jetzt eine neue Sicherung an.";

type Stand = { status: string; datei: string | null; fehler: string | null };

/** Nacheinander diese Stände liefern, danach immer den letzten. */
function staende(...folge: Stand[]) {
  const attrappe = vi.fn((anfrage: Request) => {
    const index = Math.min(attrappe.mock.calls.length - 1, folge.length - 1);
    expect(new URL(anfrage.url).pathname).toBe(STAND);
    return Promise.resolve(
      new Response(JSON.stringify({ id: AUFTRAG, ...folge[index] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
  vi.stubGlobal("fetch", attrappe);
  return attrappe;
}

function hinweis(): string {
  return screen.getByText((_, element) => Boolean(element?.matches(".kern-alert__body p")))
    .textContent!;
}

describe("Neue Sicherung nach einer Änderung am Zugang", () => {
  it("meldet zuerst die laufende Sicherung und dann ihren Namen", async () => {
    const attrappe = staende(
      { status: "offen", datei: null, fehler: null },
      { status: "laeuft", datei: null, fehler: null },
      { status: "fertig", datei: DATEI, fehler: null },
    );
    render(<SicherungFaellig auftrag={AUFTRAG} schliessen={() => {}} abstand={5} />);
    expect(hinweis()).toContain(LAEUFT);
    expect(hinweis()).toContain(ALTE_SICHERUNGEN);
    await waitFor(() => expect(hinweis()).toContain(DATEI));
    expect(screen.getByRole("status").textContent).toContain("Erledigt");
    expect(hinweis()).toContain(ALTE_SICHERUNGEN);
    expect(hinweis()).not.toContain("./sichern.sh");
    expect(anfragen(attrappe)).toHaveLength(3);
    // Danach fragt der Hinweis nicht weiter.
    await new Promise((r) => setTimeout(r, 30));
    expect(anfragen(attrappe)).toHaveLength(3);
  });

  it("nennt bei einem Fehlschlag den Grund und rät zu ./sichern.sh", async () => {
    staende({ status: "fehlgeschlagen", datei: null, fehler: "Das Ziel ist kein Verzeichnis." });
    render(<SicherungFaellig auftrag={AUFTRAG} schliessen={() => {}} />);
    await waitFor(() => expect(hinweis()).toContain("./sichern.sh"));
    expect(hinweis()).toContain(`unter Windows ${SICHERN_WINDOWS}`);
    expect(hinweis()).not.toContain("Testbetrieb");
    expect(hinweis()).toContain("Das Ziel ist kein Verzeichnis.");
    expect(hinweis()).toContain(ALTE_SICHERUNGEN);
    expect(screen.getByRole("status").textContent).toContain("Achtung");
  });

  it("rät zu ./sichern.sh, wenn die Sicherung zu lange ausbleibt", async () => {
    const attrappe = staende({ status: "offen", datei: null, fehler: null });
    render(<SicherungFaellig auftrag={AUFTRAG} schliessen={() => {}} abstand={5} frist={40} />);
    await waitFor(() => expect(hinweis()).toContain("./sichern.sh"));
    expect(hinweis()).not.toContain(LAEUFT);
    const gezaehlt = anfragen(attrappe).length;
    await new Promise((r) => setTimeout(r, 30));
    expect(anfragen(attrappe)).toHaveLength(gezaehlt);
  });

  it("rät zu ./sichern.sh, wenn es den Auftrag nicht gibt", async () => {
    bildeApiNach({});
    render(<SicherungFaellig auftrag={AUFTRAG} schliessen={() => {}} />);
    await waitFor(() => expect(hinweis()).toContain("./sichern.sh"));
  });

  it("rät ohne Auftrag sofort zu ./sichern.sh und fragt nichts ab", () => {
    const attrappe = bildeApiNach({});
    render(<SicherungFaellig auftrag={null} schliessen={() => {}} />);
    expect(hinweis()).toContain("./sichern.sh");
    expect(hinweis()).toContain(SICHERN_WINDOWS);
    expect(hinweis()).toContain(ALTE_SICHERUNGEN);
    expect(anfragen(attrappe)).toHaveLength(0);
  });

  it("hört beim Schließen auf zu fragen", async () => {
    const attrappe = staende({ status: "laeuft", datei: null, fehler: null });
    const schliessen = vi.fn();
    const { unmount } = render(
      <SicherungFaellig auftrag={AUFTRAG} schliessen={schliessen} abstand={5} />,
    );
    await waitFor(() => expect(anfragen(attrappe).length).toBeGreaterThan(1));
    fireEvent.click(screen.getByRole("button", { name: "Hinweis schließen" }));
    expect(schliessen).toHaveBeenCalledOnce();
    unmount();
    const gezaehlt = anfragen(attrappe).length;
    await new Promise((r) => setTimeout(r, 30));
    expect(anfragen(attrappe)).toHaveLength(gezaehlt);
  });

  it("hat keine Barrieren", async () => {
    staende({ status: "fertig", datei: DATEI, fehler: null });
    const { container } = render(<SicherungFaellig auftrag={AUFTRAG} schliessen={() => {}} />);
    await waitFor(() => expect(hinweis()).toContain(DATEI));
    expect(await barrieren(container)).toEqual([]);
  });
});
