# SPDX-License-Identifier: AGPL-3.0-or-later
# Oberfläche (docker-compose.yml): Build mit Node, ausgeliefert von nginx, das /api an das
# Backend weiterleitet. Gebaut wird lokal oder beim Veröffentlichen einer Fassung
# (.github/workflows/veroeffentlichen.yml).
# Kontext ist das Wurzelverzeichnis des Repositorys, weil der Build CLAUDE.md liest.
FROM node:22.24.0-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS bau

WORKDIR /repo/frontend
COPY CLAUDE.md /repo/CLAUDE.md
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM nginx:1.31.0-alpine@sha256:2f07d83bf561b506400dc183b1b2003803e39efbd22451f848adaba14d28c7c7
COPY betrieb/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=bau /repo/frontend/dist /usr/share/nginx/html
EXPOSE 80
