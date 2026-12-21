# hippo-ui (dev tool)

Visual interface for the HippoDb memory fabric — browse the concept graph, run
spreading-activation queries, and inspect nodes/edges for whichever fabric
your Cradle agent is writing to. Vendored here from a sibling project for easy
local use; it is **not** part of the shipped agent.

**This is a developer tool, not a product feature.** It is intentionally
*not* wired into `docker-compose.dev.yml` — you build and run it yourself,
on demand, only when you want to look inside the fabric.

---

## What it needs

A HippoDb engine it can reach. `hippo.config.ts` defaults to
`https://hypoapi.luthen.ai` — the shared hosted engine `HIPPODB_URL` in
`backend/.env.example` also defaults to. There's no local HippoDb engine
available in this workspace (see below), so this default is the one that
actually works out of the box. The **browser**, not just the container, has
to be able to reach whatever URL you end up using, since hippo-ui calls the
engine directly from client-side JS.

## Build and run

From this directory:

```bash
docker build -t hippo-ui-dev .
docker run -p 5273:5273 hippo-ui-dev
```

Then open **http://localhost:5273**. (Not 5173 — that's already the Cradle
frontend's own dev server port; hippo-ui uses 5273 so both can run at the
same time.) The status bar at the bottom confirms which engine it's talking
to — should be `hypoapi.luthen.ai` by default.

**To point at a different engine** (your own agent's `HIPPODB_URL`, if it
diverges from the default), override at run time instead of editing
`hippo.config.ts`:

```bash
docker run -p 5273:5273 -e VITE_HIPPO_BASE_URL=<your HIPPODB_URL> hippo-ui-dev
```

**If that engine is local** (running directly on your host machine, not in a
container) — this needs no Docker networking tricks at all, and it's worth
understanding why: `hippo-client.ts`'s `request()` is a plain browser
`fetch()` that runs in the **browser tab**, not inside the container, and
`vite.config.web.ts` sets no `server.proxy`. The container never talks to the
engine — only your browser does, and your browser already runs on the same
machine as a local engine, so it just needs the engine's ordinary address:

```bash
docker run -p 5273:5273 -e VITE_HIPPO_BASE_URL=http://localhost:7700 hippo-ui-dev
```

No `--network host`, no `host.docker.internal`, no `--add-host` — those all
solve a container→host reachability problem this setup doesn't have.
(`host.docker.internal` in particular won't even resolve here: on native
Linux Docker it's only ever added to a container's `/etc/hosts` via
`--add-host`, never to the host's own resolution — and it's moot anyway,
since the container was never the one making this call.)

**The one case that genuinely needs a real, reachable address:** the
container and the browser are on *different* machines — e.g. hippo-ui runs
on a remote dev box, and you open it from your laptop. Then
`VITE_HIPPO_BASE_URL` needs an address *your browser* can reach (the dev
box's LAN/VPN address, a tunnel, etc.). That's an ordinary network-
reachability question, not a Docker one — nothing about `docker run`
changes it.

**Rebuild, don't just restart**, if you change `VITE_HIPPO_BASE_URL` and want
a fresh container — `docker run` reads the env var at container start, so
restarting an old container with a new `-e` value requires re-running `docker
run` (a new container), not `docker start` on the old one.

## Using the app

| Area | What it does |
|---|---|
| **Left sidebar** | Pick a fabric (lists every fabric on the engine — see Security below), plus four tabs: Ingest, Think, Query, Gen |
| **Canvas** | Force-directed concept graph — pan, zoom, drag, minimap, filter by layer (`all` / `long_term` / `short_term`) |
| **Right sidebar** | Inspector for the selected node (facts, timeline, linked concepts) or edge (weight, RL bias, recency) |
| **Think / Query** | Spreading-activation and natural-language queries against the graph — no API key needed |
| **Ingest / Gen** | Claude-based text→concepts and graph→prose — **needs an Anthropic API key**, pasted into the Ingest tab, stored in your browser's `localStorage` |

Graph browsing, Think, Query, and the inspectors all work with no key at all.

## Security — read before pointing this at anything shared

- **The HippoDb engine itself has no authentication**, and the left sidebar
  lists **every fabric on the engine**, not just yours. The default engine
  here is a shared hosted one used by other agents/demos too, so you will see
  their fabrics in that list as well. Don't run this against production data,
  and don't expose port 5273 beyond your own machine.
- The Anthropic key you paste into the Ingest tab is used **directly from
  the browser** and saved to `localStorage` — fine for local, throwaway use;
  don't reuse a key you care about.
- This container runs Vite's **dev server**, not a hardened production
  build — another reason this stays a local, on-demand tool.
