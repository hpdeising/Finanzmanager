<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# argon2-cffi-bindings: Herkunft des ergänzten Lizenztexts

`argon2-cffi-bindings` 26.2.0 (MIT) kommt über `argon2-cffi` ins Image. Das Wheel enthält eine
native Bibliothek (`_argon2_cffi_bindings/_ffi`) mit eingebautem libargon2, der Referenz von Argon2.
Der eigene Lizenztext deckt nur `argon2-cffi-bindings` ab; der von libargon2 steht hier (CLAUDE.md,
Abschnitt Lizenzen; E-20, Fachkonzept 11.3).

## Welche Fassung eingebaut ist

Das Wheel nennt sie nirgends. Der Quelltext liegt im sdist (SHA-256 `f21ab89b…`, derselbe Hash wie
in `backend/uv.lock`) unter `extras/libargon2`; `CMakeLists.txt` baut ihn ein. Er gleicht Datei für
Datei dem Commit `f57e61e19229e23c4445b85494dbf7c07de721cb` (25.06.2021) aus
<https://github.com/P-H-C/phc-winner-argon2>. Eine eigene Fassungsnummer hat dieser Stand nicht;
`20190702-27-gf57e61e` heißt: 27 Commits nach dem letzten Release `20190702` (`git describe --tags`).

## Text

`1-libargon2.txt` ist, nach einer Kopfzeile, unverändert die Datei `LICENSE` dieses Stands (SHA-256
`ac36638bcfcedb75441a5daeeaf4ef75b565911712583c272830e9fa7fddb590`). libargon2 steht wahlweise unter
CC0-1.0 oder Apache-2.0; genutzt wird es unter Apache-2.0. Die Datei enthält beide Texte und den
Urhebervermerk. Die eingebauten Quelldateien tragen denselben Vermerk.

## Bei einer neuen Version

`extras/libargon2` im neuen sdist mit dem Ursprungsprojekt vergleichen, den Text erneuern und diese
Datei, `.github/skripte/stueckliste_nativ.py` und `C_PAKETE` in `tests/test_drittlizenzen.py`
anpassen. Der Test schlägt fehl, bis die Version dort nachgetragen ist.
