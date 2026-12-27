// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Knopf, der ein Formular als natives <dialog> öffnet (Entwurf der Aktenseite vom
// 21.12.2026). Das Formular entsteht erst beim Öffnen. Der Fokus geht beim Öffnen auf das erste
// Feld im Dialog, Escape und „Schließen“ schließen ihn, und der Fokus kehrt zum Knopf zurück.
import { X, type LucideIcon } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

/** Was im Dialog den Fokus bekommen kann, in der Reihenfolge des Dokuments. */
const FOKUSSIERBAR =
  'input:not([type="hidden"]):not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), a[href]';

export function Dialogknopf({
  text,
  titel = text,
  kurz,
  Symbol,
  haupt = false,
  klein = false,
  zeile = false,
  children,
}: {
  /** Aufschrift des Knopfs. */
  text: string;
  /** Überschrift des Dialogs; ohne Angabe die Aufschrift. */
  titel?: string;
  /** Kürzere sichtbare Aufschrift, wo mehrere gleiche Knöpfe stehen; vorgelesen wird ``text``. */
  kurz?: string;
  Symbol?: LucideIcon;
  /** Hauptknopf der Leiste (gefüllt); sonst ein Nebenknopf. */
  haupt?: boolean;
  /** Kleiner, flacher Knopf, etwa „Ändern“ an einem Eintrag einer Liste. */
  klein?: boolean;
  /** Der Titel eines Eintrags als Knopf: Er öffnet ihn und kürzt sich auf eine Zeile. */
  zeile?: boolean;
  /** Inhalt des Dialogs; ``schliessen`` schließt ihn, etwa nach dem Speichern. */
  children: (schliessen: () => void) => ReactNode;
}) {
  const [offen, setOffen] = useState(false);
  const knopf = useRef<HTMLButtonElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const titelId = useId();

  useEffect(() => {
    const d = dialog.current;
    if (!offen || d === null) return;
    if (typeof d.showModal === "function" && !d.open) {
      d.showModal();
    }
    // Das erste Feld des Formulars, nicht der Knopf „Schließen“ im Kopf des Dialogs.
    const felder = d.querySelectorAll<HTMLElement>(`.kern-dialog__body :is(${FOKUSSIERBAR})`);
    (felder[0] ?? d.querySelector<HTMLElement>(FOKUSSIERBAR))?.focus();
  }, [offen]);

  function schliessen() {
    const d = dialog.current;
    if (d?.open && typeof d.close === "function") d.close();
    setOffen(false);
    knopf.current?.focus();
  }

  return (
    <>
      <button
        ref={knopf}
        type="button"
        className={
          zeile
            ? "fm-zeilenknopf"
            : `kern-btn ${
                haupt
                  ? "kern-btn--primary"
                  : klein
                    ? "kern-btn--tertiary kern-btn--small"
                    : "kern-btn--secondary"
              }`
        }
        aria-haspopup="dialog"
        {...(kurz ? { "aria-label": text } : {})}
        onClick={() => setOffen(true)}
      >
        {Symbol && <Symbol aria-hidden="true" className="fm-symbol" />}
        <span className={zeile ? "fm-kurz-1" : "kern-label"}>{kurz ?? text}</span>
      </button>
      {offen && (
        <dialog
          ref={dialog}
          className="kern-dialog fm-dialog"
          aria-labelledby={titelId}
          onCancel={(e) => {
            // Escape im Browser: selbst schließen, damit der Fokus zurückkehrt.
            e.preventDefault();
            schliessen();
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.preventDefault();
              schliessen();
            }
          }}
        >
          <header className="kern-dialog__header">
            <h2 className="kern-title kern-title--large" id={titelId}>
              {titel}
            </h2>
            <button
              type="button"
              className="kern-btn kern-btn--tertiary kern-btn--small"
              onClick={schliessen}
            >
              <X aria-hidden="true" className="fm-symbol" />
              <span className="kern-label kern-sr-only">Schließen</span>
            </button>
          </header>
          <section className="kern-dialog__body">{children(schliessen)}</section>
        </dialog>
      )}
    </>
  );
}
