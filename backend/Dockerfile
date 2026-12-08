# SPDX-License-Identifier: AGPL-3.0-or-later
# Backend für den Testbetrieb (docker-compose.yml). Gebaut wird lokal aus dem Quellcode und nie
# veröffentlicht; Images mit THIRD-PARTY-LICENSES folgen mit M9 (Fachkonzept Kap. 11.2, 11.3).
# Kontext ist das Wurzelverzeichnis des Repositorys, weil die Anwendung stammdaten/ liest.

# pg_dump und pg_restore für Sicherung und Wiederherstellung (Fachkonzept 11.1, E-44): aus
# demselben PostgreSQL wie die Datenbank, gebaut für Debian bookworm wie das Python-Image.
FROM postgres:18.7-bookworm@sha256:e742a2668255221388004f3a42b6150a2103f5054ab3a4a93ae9e4f01e551c35 AS postgres

FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH=/app/.venv/bin:$PATH

# Laufzeitbibliotheken von pg_dump und libpq aus Debian; libpq selbst kommt von PostgreSQL.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends \
        libgssapi-krb5-2 libldap-2.5-0 liblz4-1 libzstd1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=postgres /usr/lib/postgresql/18/bin/pg_dump /usr/lib/postgresql/18/bin/pg_restore /usr/local/bin/
COPY --from=postgres /usr/lib/*-linux-gnu/libpq.so.5* /usr/local/lib/
RUN ldconfig && pg_dump --version && pg_restore --version

RUN python -m pip install --no-cache-dir --disable-pip-version-check "uv==0.11.32" \
    && useradd --system --uid 10001 --home-dir /app finanzmanager

WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY backend/ ./
COPY stammdaten/ /app/stammdaten/
COPY vorlagen/ /app/vorlagen/
RUN uv sync --locked --no-dev && rm -rf tests

# Ablage der verschlüsselten Dokumente (FINANZMANAGER_DOKUMENTE, Fachkonzept 11.1). Ein neues
# Volume übernimmt Eigentümer und Rechte dieses Verzeichnisses.
RUN mkdir -p /var/lib/finanzmanager/dokumente \
    && chown finanzmanager /var/lib/finanzmanager/dokumente \
    && chmod 700 /var/lib/finanzmanager/dokumente

USER finanzmanager
EXPOSE 8000
# Im Container an alle Schnittstellen, aber nur im internen Netz von Compose erreichbar; nach
# außen veröffentlicht Compose nur die Oberfläche an 127.0.0.1 (Fachkonzept 11.1).
CMD ["uvicorn", "app.api:erzeuge_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
