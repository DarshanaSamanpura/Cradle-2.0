# k8s/

Kubernetes manifests for deploying a Cradle agent.

**Not supported yet.** Cradle deploys with Docker Compose on one Linux server
(`docker-compose.yml`, README → Deploying; decided 2026-10-06, `CRADLE-DECISIONS.md` #50).
Kubernetes is future work; the layout below is the intended shape, not something
that exists.

## When this folder is filled

```
k8s/
├── README.md           this file
├── dev/                local Docker Desktop K8s
│   ├── namespace.yaml
│   ├── hippodb.yaml
│   ├── elasticsearch.yaml
│   ├── embedding.yaml
│   ├── backend.yaml    agent backend Deployment + Service
│   └── frontend.yaml   frontend Deployment + Service
└── prod/               production overlays (added by dev)
```

## Conventions

- One namespace per agent (e.g., `acorn`, `acorn-staging`, `acorn-test`).
- Images pushed to a local registry for dev (`local-reg:5000/<agent>-backend:vN`).
- Readiness probe hits `/api/health` on the backend.
