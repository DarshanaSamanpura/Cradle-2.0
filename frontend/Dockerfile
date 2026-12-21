# syntax=docker/dockerfile:1.6
#
# Cradle frontend — Vite static build served by nginx.
# Multi-stage: build with node:20, then serve the dist/ from nginx:alpine.
# Final image is ~25MB.

# ─── Builder ────────────────────────────────────────────────────────
FROM node:20-alpine AS builder

WORKDIR /app

# Deps layer — reuses when source changes but package.json doesn't.
COPY package.json package-lock.json* ./
RUN npm ci

COPY . .
RUN npm run build

# ─── Runtime ────────────────────────────────────────────────────────
FROM nginx:alpine AS runtime

# Static assets from the build
COPY --from=builder /app/dist /usr/share/nginx/html

# Nginx config: SPA fallback + proxy /api to the backend
# service over docker-compose's network.
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
