<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# cffi: Herkunft der ergänzten Lizenztexte

`cffi` 2.1.1 (MIT-0) kommt über `cryptography` und `argon2-cffi-bindings` ins Image. Das Wheel
enthält eine native Bibliothek (`_cffi_backend`) mit statisch eingebautem libffi (MIT). Der eigene
Lizenztext deckt nur `cffi` ab; der von libffi steht hier (CLAUDE.md, Abschnitt Lizenzen; E-20,
Fachkonzept 11.3).

## Welche Fassung eingebaut ist

libffi 3.4.6. Das Wheel nennt sie nirgends. Sie steht im Bauskript der Wheels
<https://github.com/python-cffi/cffi>, Tag `v2.1.1`, Commit
`fd33e7700f0ebafe6f30bd5053f13327221b77a2`, `.github/workflows/ci.yaml`, Job `linux`: Es lädt
`libffi/archive/v3.4.6.tar.gz` für alle Linux-Wheels, `x86_64` und `aarch64`, und baut es statisch
ein. Gegenprobe am Wheel für `x86_64` (SHA-256 `c1453022…`, derselbe Hash wie in `backend/uv.lock`):
Die Bibliothek enthält das Symbol `cffistatic_ffi_call`, das nur dieses Bauskript vergibt, und nicht
`ffi_get_version`, das es ab libffi 3.5 gibt.

## Texte

`1-libffi.txt` enthält, je mit einer Kopfzeile:

- unverändert die Datei `LICENSE` aus <https://github.com/libffi/libffi>, Tag `v3.4.6`, Commit
  `3d0ce1e6fcf19f853894862abcbac0ae78a7be60` (SHA-256
  `67894089811f93fca47a76f85e017da6f8582d4ba0905963c6e0f1ad6df7a195`),
- die Urhebervermerke der Quelldateien, auf die `LICENSE` verweist, für die Dateien, die auf Linux
  `x86_64` und `aarch64` eingebaut werden (`Makefile.am`, `configure.host`). Ihr Lizenztext ist der
  aus `LICENSE`. `src/dlmalloc.c` ist gemeinfrei.

## Bei einer neuen Version

Die Fassung von libffi im Bauskript des neuen Tags nachsehen, die Texte erneuern und diese Datei,
`.github/skripte/stueckliste_nativ.py` und `C_PAKETE` in `tests/test_drittlizenzen.py` anpassen. Der
Test schlägt fehl, bis die Version dort nachgetragen ist.
