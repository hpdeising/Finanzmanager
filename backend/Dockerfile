# SPDX-License-Identifier: AGPL-3.0-or-later
# Backend für den Testbetrieb (docker-compose.yml). Gebaut wird lokal aus dem Quellcode und nie
# veröffentlicht; Images mit THIRD-PARTY-LICENSES folgen mit M9 (Fachkonzept Kap. 11.2, 11.3).
# Kontext ist das Wurzelverzeichnis des Repositorys, weil die Anwendung stammdaten/ liest.
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH=/app/.venv/bin:$PATH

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
