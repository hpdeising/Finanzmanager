# SPDX-License-Identifier: AGPL-3.0-or-later
# Backend (docker-compose.yml). Gebaut wird lokal aus dem Quellcode oder beim Veröffentlichen
# einer Fassung (.github/workflows/veroeffentlichen.yml, Fachkonzept Kap. 11.2). Das Image
# enthält /app/THIRD-PARTY-LICENSES (Fachkonzept 11.3, E-48).
# Kontext ist das Wurzelverzeichnis des Repositorys, weil die Anwendung stammdaten/ liest.

# pg_dump und pg_restore für Sicherung und Wiederherstellung (Fachkonzept 11.1, E-44): aus
# demselben PostgreSQL wie die Datenbank, gebaut für Debian bookworm wie das Python-Image.
FROM postgres:18.7-bookworm@sha256:e742a2668255221388004f3a42b6150a2103f5054ab3a4a93ae9e4f01e551c35 AS postgres

# Bau: psycopg mit C-Erweiterung gegen die libpq aus Debians Hauptarchiv (E-48, schließt
# T-02), dazu die übrigen Abhängigkeiten und das Projekt. Compiler, Header und uv bleiben in
# dieser Stufe.
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS bau

ENV PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv

RUN apt-get update \
    && apt-get install --yes --no-install-recommends gcc libc6-dev libpq-dev \
    && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir --disable-pip-version-check "uv==0.11.32"

WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --extra c --no-install-project
COPY backend/ ./
RUN uv sync --locked --no-dev --extra c && rm -rf tests

FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:$PATH

# libpq5 aus Debian für psycopg (E-48); die übrigen Bibliotheken braucht pg_dump.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends \
        libpq5 libgssapi-krb5-2 libldap-2.5-0 liblz4-1 libzstd1 \
    && rm -rf /var/lib/apt/lists/*

# pg_dump und pg_restore bringen die libpq aus dem PostgreSQL-Image mit. Sie ist neuer als die
# Werkzeuge: Das Image liefert zu PostgreSQL 18 die jeweils jüngste libpq, derzeit 19.0. Sie liegt
# getrennt von der libpq der Anwendung; nur die beiden Werkzeuge finden sie, über ihre Aufrufe in
# /usr/local/bin.
COPY --from=postgres /usr/lib/postgresql/18/bin/pg_dump /usr/lib/postgresql/18/bin/pg_restore /usr/lib/postgresql/18/bin/
COPY --from=postgres /usr/lib/*-linux-gnu/libpq.so.5* /usr/lib/postgresql/18/lib/
COPY --from=postgres /usr/share/doc/postgresql-client-18/copyright /tmp/lizenzen/postgresql-client-18
COPY --from=postgres /usr/share/doc/libpq5/copyright /tmp/lizenzen/libpq5
RUN for werkzeug in pg_dump pg_restore; do \
        printf '#!/bin/sh\nLD_LIBRARY_PATH=/usr/lib/postgresql/18/lib exec /usr/lib/postgresql/18/bin/%s "$@"\n' \
            "$werkzeug" > "/usr/local/bin/$werkzeug" \
        && chmod 755 "/usr/local/bin/$werkzeug"; \
    done \
    && pg_dump --version && pg_restore --version

RUN useradd --system --uid 10001 --home-dir /app finanzmanager

COPY --from=bau /app /app
COPY stammdaten/ /app/stammdaten/
COPY vorlagen/ /app/vorlagen/
WORKDIR /app/backend

# Lizenzhinweise Dritter (Fachkonzept 11.3): Python-Pakete wie auf der Seite „Lizenzen“, dazu
# pg_dump, pg_restore und ihre libpq; deren Fassung nennt die Bibliothek selbst. psycopg muss die
# C-Erweiterung mit Debians libpq nutzen.
RUN python -c "import psycopg; assert psycopg.pq.__impl__ == 'c', psycopg.pq.__impl__" \
    && libpq="$(python -c 'import ctypes; n = ctypes.CDLL("/usr/lib/postgresql/18/lib/libpq.so.5").PQlibVersion(); print(f"{n // 10000}.{n % 10000}")')" \
    && python -m app.kern.web.lizenzdatei /app/THIRD-PARTY-LICENSES \
        --nativ "PostgreSQL 18: pg_dump und pg_restore (aus dem PostgreSQL-Image)=/tmp/lizenzen/postgresql-client-18" \
        --nativ "PostgreSQL $libpq: libpq für pg_dump und pg_restore (aus dem PostgreSQL-Image)=/tmp/lizenzen/libpq5" \
    && rm -rf /tmp/lizenzen

# Ablage der verschlüsselten Dokumente (FINANZMANAGER_DOKUMENTE, Fachkonzept 11.1). Ein neues
# Volume übernimmt Eigentümer und Rechte dieses Verzeichnisses.
RUN mkdir -p /var/lib/finanzmanager/dokumente \
    && chown finanzmanager /var/lib/finanzmanager/dokumente \
    && chmod 700 /var/lib/finanzmanager/dokumente

USER finanzmanager
EXPOSE 8000
# Im Container an alle Schnittstellen, aber nur im internen Netz von Compose erreichbar; nach
# außen veröffentlicht Compose die Oberfläche an 127.0.0.1, im Heimnetz-Betrieb zusätzlich den
# Dienst https (Fachkonzept 11.1, E-49), nie das Backend.
CMD ["uvicorn", "app.api:erzeuge_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
