<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# docxtpl: Herkunft des Lizenztexts

`docxtpl` 0.20.2 steht unter LGPL-2.1-only (Metadaten des Pakets: `License: LGPL-2.1-only`).
Weder Wheel noch sdist auf PyPI enthalten den Lizenztext. Die LGPL verlangt, dass er mit dem
Programm weitergegeben wird.

`LICENSE.txt` ist unverändert die Datei `LICENSE.txt` aus dem Ursprungsprojekt
<https://github.com/elapouya/python-docx-template>, Tag `v0.20.2`, Commit
`cf5437bdf5d30f9362149ddea508d6d9f008b6cd` (SHA-256 der Datei
`9b872a8a070b8ad329c4bd380fb1bf0000f564c75023ec8e1e6803f15364b9e9`). Sie ist der
unveränderte Text der GNU Lesser General Public License, Version 2.1.

`1-quelltext.verweis` weist auf den Quelltext am Release hin (Fachkonzept 11.3). Im Image liegt das
Paket als Python-Quelltext, gleich dem Ordner `docxtpl/` im Archiv `docxtpl-0.20.2.tar.gz` von PyPI;
die Dateien für Bau und Installation stehen nur in diesem Archiv.

`app/kern/web/lizenzen.py` nimmt den Text in die Seite „Lizenzen“ auf, `app/kern/web/lizenzdatei.py`
in `THIRD-PARTY-LICENSES` des Backend-Images (Fachkonzept 11.3). Bei einer neuen Version von
docxtpl: prüfen, ob das Paket den Text inzwischen selbst mitbringt, sonst diese Datei und den
Text aus dem passenden Tag erneuern.
