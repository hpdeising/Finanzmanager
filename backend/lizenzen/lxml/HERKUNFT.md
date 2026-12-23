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

Dazu kommt ElementTree, von dem Teile des Python-Codes in `lxml` abgeleitet sind: `LICENSES.txt`
verweist nur auf `doc/licenses/elementtree.txt`, und diese Datei fehlt im Wheel. Der Text steht in
`5-elementtree.txt`.

Ebenso verweist `LICENSES.txt` für Code aus CPython (PSF-2.0) nur auf
<https://docs.python.org/3/license.html>. Der Text steht in `6-cpython.txt`.

## Was aus CPython stammt

`LICENSES.txt` nennt `difflib` und `xml.etree`, aber nicht alle Dateien. Verglichen am 23.12.2026:
`lxml-6.2.1.tar.gz` mit <https://github.com/python/cpython>, Tag `v3.14.0b2`, Commit
`12d3f883ae8aa6297a575511b14fa1e82248427d`. Die Python- und Cython-Quellen im Wheel gleichen denen
im Archiv.

| Datei in lxml | in CPython (`Lib/`) | Befund |
|---|---|---|
| `html/_difflib.py`, auch übersetzt | `difflib.py` | Kopie; die Datei nennt selbst „CPython 3.14b2+“ und die PSF-Lizenz. Von rund 2100 Zeilen sind etwa 75 geändert oder neu |
| `_elementpath.py`, auch übersetzt | `xml/etree/ElementPath.py` | gemeinsame Abschnitte, von `LICENSES.txt` genannt; der Vermerk von Fredrik Lundh steht in der Datei |
| `ElementInclude.py` | `xml/etree/ElementInclude.py` | gemeinsame Abschnitte, darunter `include()` mit Basisadresse und Höchsttiefe; der Vermerk von Fredrik Lundh steht in der Datei |
| `serializer.pxi`, übersetzt in `etree` | `xml/etree/ElementTree.py` | `canonicalize()` und `C14NWriterTarget` stimmen fast wörtlich überein; kein Vermerk in der Datei |
| `etree.pyx`, `saxparser.pxi`, übersetzt in `etree` | `xml/etree/ElementTree.py` | wenige Zeilen: die Beschreibung von `indent()` und das Sammeln von Text im `TreeBuilder` |

In welche Richtung die gemeinsamen Abschnitte von `xml.etree` übernommen sind, zeigt der Vergleich
nicht. `6-cpython.txt` nennt sie deshalb vorsorglich alle. Es enthält neben der Lizenz von CPython
den Vermerk aus `ElementTree.py`, weil er in `serializer.pxi` fehlt.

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
| `5-elementtree.txt` | Archiv `lxml-6.2.1.tar.gz` von PyPI: `doc/licenses/elementtree.txt`, gleich der Datei im Repository beim Tag `lxml-6.2.1` | `0497ae8138811ef4466ede653bab7a59feb3d3c14f9ed50fc33a00aeb5bec32e` |
| `6-cpython.txt` | <https://github.com/python/cpython>, Tag `v3.14.0b2`, Commit `12d3f883ae8aa6297a575511b14fa1e82248427d`: `LICENSE`, gleich der Datei beim Tag `v3.14.0`; Vermerk aus `Lib/xml/etree/ElementTree.py` | `LICENSE`: `b0e25a78cffb43f4d92de8b61ccfa1f1f98ecbc22330b54b5251e7b6ba010231` |

Die Archive von zlib (`02dd159783677a749c04adbdd02b55b8a2bcc7e054f51b76b549199a916ad584`) und
libiconv (`3b08f5f4f9b4eb82f151a7040bfd6fe6c6fb922efe4b1659c66ea933276965e8`) haben die SHA-256, die
`buildlibxml.py` verlangt. Geladen wurden sie vom Spiegel <https://tarballs.nixos.org>.

`timsort.h` gehört dazu, weil `xpath.c` es einbindet. Von libiconv ist nur die Bibliothek eingebaut
(LGPL-2.1-or-later), nicht das Programm `iconv` (GPL).

## Quelltexte am Release

libiconv steht unter der LGPL und steckt statisch in `lxml`. Am Release liegen deshalb seine
Quelltexte und alles, was der Bau von `lxml` mit einer geänderten libiconv braucht (Fachkonzept
11.3). Liste mit Prüfsummen: `.github/skripte/quellarchive.toml`. `4-libiconv.txt` verweist
darauf; für `{{RELEASE}}` setzt `app/kern/web/lizenzen.py` die Adresse des Releases ein.

So geht der Neubau, mit den Dateien vom Release und einem C-Compiler:

1. `lxml-6.2.1.tar.gz` entpacken und `libxml2-2.14.6-backport1.patch` in dessen Hauptordner legen.
2. Dort einen Ordner `libs` anlegen, mit den Archiven von libxml2, libxslt und zlib und dem der
   geänderten libiconv, diese unter einer eigenen Nummer, etwa `libiconv-1.18.99.tar.gz`: Zu den
   Namen der Originale prüft `buildlibxml.py` die Prüfsumme.
3. Mit `CFLAGS=-fPIC STATIC_DEPS=true ZLIB_VERSION=1.4 LIBICONV_VERSION=1.18.99
   LIBXML2_VERSION=2.14.6 LIBXSLT_VERSION=1.1.43` als Umgebung `python setup.py bdist_wheel`
   aufrufen (`setuptools` und `wheel` nötig, Cython nicht). Ohne `-fPIC` scheitert das Linken.

Ausprobiert am 23.12.2026 mit diesen Archiven unter Linux (x86_64) und Python 3.12.

## Bei einer neuen Version

Die Fassungen abfragen, im Quelltext von libxml2 und libxslt nach neuen abweichenden Vermerken
suchen, in den Quellen von `lxml` nach neuem Code aus CPython, die Texte erneuern und diese Datei und `C_PAKETE` in `tests/test_drittlizenzen.py` anpassen.
Dazu `.github/skripte/quellarchive.toml`, auch um Patches aus `LIBRARY_PATCHES` in
`buildlibxml.py`, die im Archiv von `lxml` fehlen. Die Tests schlagen fehl, bis Version und Archive
dort nachgetragen sind.
