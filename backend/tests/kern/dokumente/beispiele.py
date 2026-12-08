# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kleine erfundene Dateien je Art; nur die Signatur am Anfang zählt (Fachkonzept 11.1)."""

from typing import Final

PDF: Final = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"
JPEG: Final = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + bytes(32) + b"\xff\xd9"
PNG: Final = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + bytes(17)
