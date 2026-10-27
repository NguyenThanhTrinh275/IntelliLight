# syntax=docker/dockerfile:1.7
# Web (milestone 11): the React build served by nginx, /api and /ws proxied to the Backend.
# Build from the repo root:
#   docker build -f services/web/Dockerfile -t intellilight/web:<tag> .
FROM node:22.11.0-alpine3.20 AS build
WORKDIR /web
COPY services/web/package.json services/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY services/web/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27.3-alpine
COPY services/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
