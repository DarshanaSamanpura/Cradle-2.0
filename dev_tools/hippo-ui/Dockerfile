FROM node:20-alpine

WORKDIR /app

# This image only runs the web Vite dev server (see CMD below) — it never
# launches Electron. Skip its postinstall binary download so `npm ci` never
# needs to reach github.com; without this, the build fails with
# "getaddrinfo EAI_AGAIN github.com" on networks that block/can't resolve it
# (e.g. Docker Desktop on Windows behind a VPN).
ENV ELECTRON_SKIP_BINARY_DOWNLOAD=1

COPY package*.json ./
RUN npm ci

COPY . .

# The HippoDb endpoint comes from hippo.config.ts, which defaults to the
# same shared hosted engine `HIPPODB_URL` defaults to in backend/.env.example
# — no override needed for the common case. If your agent's HIPPODB_URL
# diverges from that default, override at `docker run` time instead of
# editing the file — see the sibling README.md for the exact commands:
#   docker run -e VITE_HIPPO_BASE_URL=<your HIPPODB_URL> ...

# 5273, not 5173 — the Cradle frontend's own dev server already uses 5173,
# so both can run at the same time without a port clash.
EXPOSE 5273

# Runs the Vite dev server, not a production static build — this is a
# local/dev-only tool, not something to expose publicly. See README.md.
CMD ["npx", "vite", "--config", "vite.config.web.ts", "--host", "0.0.0.0"]
