// SPDX-License-Identifier: AGPL-3.0-or-later
// Waagerecht scrollende Leisten, etwa die Reiter in schmalen Fenstern.

/**
 * Scrollt die Leiste nur waagerecht so weit, dass `eintrag` ganz darin liegt. Anders als
 * `scrollIntoView` bewegt das die Seite nicht. Liegt der Eintrag schon darin, bleibt alles.
 */
export function rueckeInSicht(leiste: HTMLElement, eintrag: HTMLElement) {
  const l = leiste.getBoundingClientRect();
  const e = eintrag.getBoundingClientRect();
  if (e.left < l.left) {
    leiste.scrollLeft += e.left - l.left;
  } else if (e.right > l.right) {
    leiste.scrollLeft += e.right - l.right;
  }
}
