<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# lxml: Herkunft der ergänzten Lizenztexte

`lxml` 6.2.1 (BSD-3-Clause) kommt über `docxtpl` und `python-docx` ins Image. Das Wheel enthält
native Bibliotheken (`lxml/etree`, `lxml/objectify`) mit statisch eingebautem libxml2, libxslt,
libexslt, zlib und libiconv. Die mitgelieferte `LICENSES.txt` reicht dafür nicht (CLAUDE.md,
Abschnitt Lizenzen; E-20, Fachkonzept 11.3):

| Bibliothek | in `LICENSES.txt` von lxml | hier |
|---|---|---|
| libxml2 | Datei `Copyright` wörtlich; für `dict.c` und `list.c` nur ein Verweis auf den Quelltext | `1-libxml2.txt`: dazu die Vermerke aus `dict.c`, `list.c` und `timsort.h` |
| libxslt, libexslt | vollständig | `2-libxslt.txt`: derselbe Text, damit die Prüfung der Stückliste ihn findet |
| zlib | nur Name und Link | `3-zlib.txt` |
| libiconv | nur Name und Link | `4-libiconv.txt` |

## Welche Fassungen eingebaut sind

Das Wheel nennt alle selbst: libxml2 2.14.6 und libxslt 1.1.43 (`lxml.etree`), libexslt 0.8.24 und
zlib 1.4 (mitgelieferte Kopfdateien), libiconv 1.18 (`_libiconv_version`). Dazu passt der Bau der
Wheels in <https://github.com/lxml/lxml>, Tag `lxml-6.2.1`, Commit
`a5004e9b37769ef8d57671de3743f87ef8a5d59c`: `pyproject.toml` und `.github/workflows/wheels.yml`
nennen diese Fassungen, `buildlibxml.py` lädt sie und prüft ihre SHA-256.

libxml2 und libxslt baut `lxml` mit je einem Patch ein (`libxml2-2.14.6-backport1.patch`,
`libxslt-1.1.43-backport1.patch`). Beide bringen keine weiteren Lizenzvermerke mit. zlib und
libiconv sind unverändert.

## Texte

Alle Texte sind unverändert; davor stehen Kopfzeilen, bei Vermerken aus Quelldateien fehlen die
Kommentarzeichen.

| Datei | Quelle | SHA-256 |
|---|---|---|
| `1-libxml2.txt` | <https://github.com/GNOME/libxml2>, Tag `v2.14.6`, Commit `d23960a130c5bb82779c9405fbbf85e65fb3c57c`: `Copyright`, Vermerke aus `dict.c`, `list.c`, `timsort.h` | `Copyright`: `5d4873884a890122a4b9b20ad56ac6f7da1d796a5bfcf04a427970ac96217626` |
| `2-libxslt.txt` | <https://github.com/GNOME/libxslt>, Tag `v1.1.43`, Commit `71be7a32637760d769b193d95e0c745ecb86b679`: `Copyright` (libxslt und libexslt) | `7e48e290b6bfccc2ec1b297023a1d77f2fd87417f71fbb9f50aabef40a851819` |
| `3-zlib.txt` | <https://github.com/madler/zlib>, Tag `v1.4`, Commit `99623ef7097352da7993ba614161fd6a311e046e`: `LICENSE`, gleich der Datei im Archiv `zlib-1.4.tar.gz` | `e32ff4e00d9d94930537635291da39e7e612703334bf6fde8c7f1686fe8a45a2` |
| `4-libiconv.txt` | Archiv `libiconv-1.18.tar.gz`: Vermerk aus `lib/iconv.c`, `COPYING.LIB` | `COPYING.LIB`: `20e50fe7aae3e56378ebf0417d9de904f55a0e61e4df315333e632a4d3555d95` |

Die Archive von zlib (`02dd159783677a749c04adbdd02b55b8a2bcc7e054f51b76b549199a916ad584`) und
libiconv (`3b08f5f4f9b4eb82f151a7040bfd6fe6c6fb922efe4b1659c66ea933276965e8`) haben die SHA-256, die
`buildlibxml.py` verlangt. Geladen wurden sie vom Spiegel <https://tarballs.nixos.org>.

`timsort.h` gehört dazu, weil `xpath.c` es einbindet. Von libiconv ist nur die Bibliothek eingebaut
(LGPL-2.1-or-later), nicht das Programm `iconv` (GPL).

## Bei einer neuen Version

Die Fassungen abfragen, im Quelltext von libxml2 und libxslt nach neuen abweichenden Vermerken
suchen, die Texte erneuern und diese Datei und `C_PAKETE` in `tests/test_drittlizenzen.py` anpassen.
Der Test schlägt fehl, bis die Version dort nachgetragen ist.
