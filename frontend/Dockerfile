# syntax=docker/dockerfile:1.7

FROM node:22-alpine AS base

RUN mkdir -p /app && chown node:node /app
WORKDIR /app

USER node

COPY --chown=node:node frontend/package.json frontend/package-lock.json* ./
RUN npm ci

FROM base AS dev

COPY --chown=node:node frontend/ ./
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"]

FROM base AS builder

COPY --chown=node:node frontend/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine AS production

COPY deploy/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

USER 101

EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
