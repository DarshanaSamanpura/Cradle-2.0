# frontend/

Vite + React 19 + TypeScript + Tailwind v3 + Zustand + TanStack Query.
Same stack across every Cradle-based project, so components can be lifted
between them.

**Phase 5 placeholder** — scaffolded in Phase 5 of the Cradle build.

## When this folder is filled

```
frontend/
├── Dockerfile
├── package.json
├── vite.config.ts
├── tailwind.config.ts
├── tsconfig.json
├── src/
│   ├── App.tsx              chat page
│   ├── lib/api.ts           backend client (HTTP)
│   ├── lib/agui.ts          chat over AG-UI (@ag-ui/client, POST /api/agui/...)
│   ├── components/          UI primitives
│   └── pages/               routes
└── index.html
```

## Daily commands

```bash
make frontend-dev    # start Vite on :5173
cd frontend && npm test    # vitest + @testing-library
```
