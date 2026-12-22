# syntax=docker/dockerfile:1
# React frontend: build with Node, serve the static files with nginx, proxy /api/ to the API.
# No secrets and no API address are baked in: the browser calls /api/* and nginx forwards it.

FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY . .
RUN npm run build \
 && node docker/csp-hash.mjs dist/index.html docker/security-headers.conf

FROM nginx:1.29-alpine AS runtime
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/docker/security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=6 --start-period=5s \
  CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1
