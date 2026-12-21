// SPDX-License-Identifier: AGPL-3.0-or-later
// Formulare als natives <dialog> (Entwurf der Aktenseite vom 21.12.2026): erst auf Klick, Fokus
// im Dialog, Escape schließt, der Fokus kehrt zum Knopf zurück.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { barrieren } from "../testhilfen";
import { Dialogknopf } from "./Dialogknopf";

afterEach(cleanup);

function Beispiel() {
  return (
    <Dialogknopf text="Zahlung erfassen" haupt>
      {(schliessen) => (
        <form
          aria-label="Zahlung"
          onSubmit={(e) => {
            e.preventDefault();
            schliessen();
          }}
        >
          <label htmlFor="betrag">Betrag</label>
          <input id="betrag" />
          <button type="submit">Speichern</button>
        </form>
      )}
    </Dialogknopf>
  );
}

describe("Dialogknopf", () => {
  it("öffnet das Formular erst auf Klick, mit dem Fokus im ersten Feld", async () => {
    const { container } = render(<Beispiel />);
    expect(screen.queryByRole("form", { name: "Zahlung" })).toBeNull();
    expect(container.querySelector("dialog")).toBeNull();
    const knopf = screen.getByRole("button", { name: "Zahlung erfassen" });
    expect(knopf.getAttribute("aria-haspopup")).toBe("dialog");
    fireEvent.click(knopf);
    const dialog = container.querySelector("dialog")!;
    expect(dialog.open).toBe(true);
    expect(screen.getByRole("heading", { name: "Zahlung erfassen" })).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByLabelText("Betrag"));
    expect(await barrieren(container)).toEqual([]);
  });

  it("schließt mit Escape und gibt den Fokus an den Knopf zurück", () => {
    const { container } = render(<Beispiel />);
    const knopf = screen.getByRole("button", { name: "Zahlung erfassen" });
    fireEvent.click(knopf);
    fireEvent.keyDown(screen.getByLabelText("Betrag"), { key: "Escape" });
    expect(container.querySelector("dialog")).toBeNull();
    expect(document.activeElement).toBe(knopf);
  });

  it("schließt mit „Schließen“ und nach dem Speichern, jedes Mal mit dem Fokus am Knopf", () => {
    const { container } = render(<Beispiel />);
    const knopf = screen.getByRole("button", { name: "Zahlung erfassen" });
    fireEvent.click(knopf);
    fireEvent.click(screen.getByRole("button", { name: "Schließen" }));
    expect(container.querySelector("dialog")).toBeNull();
    expect(document.activeElement).toBe(knopf);
    fireEvent.click(knopf);
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(container.querySelector("dialog")).toBeNull();
    expect(document.activeElement).toBe(knopf);
  });
});
