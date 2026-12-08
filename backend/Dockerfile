# SPDX-License-Identifier: AGPL-3.0-or-later
# Backend für den Testbetrieb (docker-compose.yml). Gebaut wird lokal aus dem Quellcode und nie
# veröffentlicht; Images mit THIRD-PARTY-LICENSES folgen mit M9 (Fachkonzept Kap. 11.2, 11.3).
# Kontext ist das Wurzelverzeichnis des Repositorys, weil die Anwendung stammdaten/ liest.
FROM python:3.15.2-slim-bookworm@sha256:498829c717b1e59fc42f0e7865eafe4e04ca0f70a3769d4ae70ba218df54507c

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
RUN uv sync --locked --no-dev && rm -rf tests

USER finanzmanager
EXPOSE 8000
# Im Container an alle Schnittstellen, aber nur im internen Netz von Compose erreichbar; nach
# außen veröffentlicht Compose nur die Oberfläche an 127.0.0.1 (Fachkonzept 11.1).
CMD ["uvicorn", "app.api:erzeuge_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
