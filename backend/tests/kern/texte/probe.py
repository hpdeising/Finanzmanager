# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eine Probetabelle mit zwei verschlüsselten Texten, nur für Tests des Kerns (E-62).

Sie hängt an einer eigenen Basis, nicht an der der Anwendung; die Tests legen sie in ihrer
Transaktion an, die am Ende zurückgerollt wird. Alle Texte sind erfunden.
"""

import uuid
from typing import Final

from sqlalchemy import ColumnElement, Integer, LargeBinary, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from app.kern.texte import Texttabelle, verschluessele_text


class _ProbeBasis(DeclarativeBase):
    pass


class Probe(_ProbeBasis):
    __tablename__ = "probe_text"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    haushalt_id: Mapped[uuid.UUID] = mapped_column()
    notiz: Mapped[bytes | None] = mapped_column(LargeBinary)
    einschaetzung: Mapped[bytes | None] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)


def _im_haushalt(haushalt_id: uuid.UUID) -> ColumnElement[bool]:
    return Probe.haushalt_id == haushalt_id


PROBE: Final = Texttabelle(
    kennung="test.probe",
    modell=Probe,
    spalten=("notiz", "einschaetzung"),
    haushalt=_im_haushalt,
)

ALT: Final = Texttabelle(
    kennung="test.probe_alt",
    modell=Probe,
    spalten=("notiz", "einschaetzung"),
    haushalt=_im_haushalt,
    altes_format=lambda zeile, version: f"test/probe/{zeile}/{version}",
)


def lege_tabelle_an(session: Session) -> None:
    session.execute(
        text(
            "CREATE TABLE probe_text (id uuid PRIMARY KEY, haushalt_id uuid NOT NULL,"
            " notiz bytea, einschaetzung bytea, schluesselversion integer NOT NULL)"
        )
    )


def lege_zeile_an(
    session: Session,
    dek: bytes,
    *,
    haushalt_id: uuid.UUID,
    version: int = 1,
    notiz: str | None = "Ratenzahlung angeboten",
    einschaetzung: str | None = None,
) -> uuid.UUID:
    zeile_id = uuid.uuid4()
    session.add(
        Probe(
            id=zeile_id,
            haushalt_id=haushalt_id,
            notiz=None
            if notiz is None
            else verschluessele_text(dek, PROBE, "notiz", zeile_id, version, notiz),
            einschaetzung=None
            if einschaetzung is None
            else verschluessele_text(dek, PROBE, "einschaetzung", zeile_id, version, einschaetzung),
            schluesselversion=version,
        )
    )
    session.flush()
    return zeile_id
