<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# pyyaml: Herkunft des ergänzten Lizenztexts

`pyyaml` 6.0.5 (MIT) ist eine direkte Abhängigkeit des Backends. Das Wheel enthält eine native
Bibliothek (`yaml/_yaml`) mit statisch eingebautem libyaml (MIT). Der eigene Lizenztext nennt
dieselben Urheber, aber andere Jahre (2017-2021 statt 2017-2020), und erwähnt libyaml nicht; dessen
Text steht deshalb hier (CLAUDE.md, Abschnitt Lizenzen; E-20, Fachkonzept 11.3).

## Welche Fassung eingebaut ist

libyaml 0.2.6. Die Bibliothek nennt sie selbst (`yaml._yaml.get_version_string()`). Dazu passt der
Bau der Wheels in <https://github.com/yaml/pyyaml>, Tag `6.0.5`, Commit
`49e3d3a50246d84656b8670c10a5256119be9de8`: `LIBYAML_REF` ist dort `0.2.6`, und
`packaging/build/libyaml.sh` baut nur die statische Bibliothek.

## Text

`1-libyaml.txt` ist, nach einer Kopfzeile, unverändert die Datei `License` aus
<https://github.com/yaml/libyaml>, Tag `0.2.6`, Commit `fc96aa689026e314f2177e69a2903ef045aec571`
(SHA-256 `c40112449f254b9753045925248313e9270efa36d226b22d82d4cc6c43c57f29`). Die Quelldateien von
libyaml tragen keine eigenen Vermerke.

## Bei einer neuen Version

Die Fassung von libyaml abfragen, den Text erneuern und diese Datei und `C_PAKETE` in
`tests/test_drittlizenzen.py` anpassen. Der Test schlägt fehl, bis die Version dort nachgetragen
ist.
