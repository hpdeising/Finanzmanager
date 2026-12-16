// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { NeueAkte } from "./NeueAkte";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const GLAEUBIGER = "5d0f4a3e-1c2b-4a9d-8e7f-6a5b4c3d2e1f";
const AKTE = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";

describe("NeueAkte", () => {
  it("legt eine Akte mit dem Kennzeichen „öffentlich-rechtlich“ an", async () => {
    const attrappe = bildeApiNach({
      "GET /api/verbindlichkeiten/glaeubiger": [{ id: GLAEUBIGER, name: "Muster Stadtkasse" }],
      "POST /api/verbindlichkeiten/akten": { id: AKTE },
    });
    const angelegt = vi.fn();
    const { container } = render(<NeueAkte angelegt={angelegt} />);
    await screen.findByRole("option", { name: "Muster Stadtkasse" });
    fireEvent.change(screen.getByLabelText("Gläubiger"), { target: { value: GLAEUBIGER } });
    const kennzeichen = screen.getByLabelText(
      "Öffentlich-rechtliche Forderung, etwa aus einem Bescheid einer Behörde",
    ) as HTMLInputElement;
    expect(kennzeichen.checked).toBe(false);
    fireEvent.click(kennzeichen);
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Akte anlegen" }));
    await waitFor(() => expect(angelegt).toHaveBeenCalledWith(AKTE));
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      glaeubiger_id: GLAEUBIGER,
      aktenzeichen_glaeubiger: null,
      verbraucherdarlehen: false,
      oeffentlich_rechtlich: true,
    });
  });
});
