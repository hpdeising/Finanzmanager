# SPDX-License-Identifier: AGPL-3.0-or-later
# Oberfläche für den Testbetrieb (docker-compose.yml): Build mit Node, ausgeliefert von nginx,
# das /api an das Backend weiterleitet. Gebaut wird lokal und nie veröffentlicht (M9).
# Kontext ist das Wurzelverzeichnis des Repositorys, weil der Build CLAUDE.md liest.
FROM node:22.23.5-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS bau

WORKDIR /repo/frontend
COPY CLAUDE.md /repo/CLAUDE.md
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM nginx:1.29.8-alpine@sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de
COPY betrieb/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=bau /repo/frontend/dist /usr/share/nginx/html
EXPOSE 80
