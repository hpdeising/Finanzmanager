# SPDX-License-Identifier: AGPL-3.0-or-later
# Oberfläche (docker-compose.yml): Build mit Node, ausgeliefert von nginx, das /api an das
# Backend weiterleitet. Gebaut wird lokal oder beim Veröffentlichen einer Fassung
# (.github/workflows/veroeffentlichen.yml).
# Kontext ist das Wurzelverzeichnis des Repositorys, weil der Build CLAUDE.md liest.
FROM node:22.24.0-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS bau

WORKDIR /repo/frontend
COPY CLAUDE.md /repo/CLAUDE.md
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM nginx:1.31.11-alpine@sha256:25a0ee122bb000ec1286aa01f6dd34c8e01fb1a2c730e723398c513093cdc2c8
# Korrekturen von Alpine, die das Basis-Image noch nicht enthält; sonst verhindern sie als bekannte
# Schwachstellen das Release (Fachkonzept 11.2). Ohne Paketquelle bricht der Bau ab. nginx selbst
# bleibt bei der Fassung des Basis-Images: Es ist dort auf sie festgelegt.
RUN apk upgrade --no-cache
COPY betrieb/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=bau /repo/frontend/dist /usr/share/nginx/html
EXPOSE 80
