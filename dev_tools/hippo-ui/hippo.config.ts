/**
 * HippoDb connection config.
 *
 * Set `url` to the HippoDb engine this UI should talk to. The UI connects to
 * exactly one engine at a time.
 *
 * Defaults to the shared hosted engine Cradle agents use by default
 * (`HIPPODB_URL` in `backend/.env.example`) — there's no local HippoDb engine
 * in this workspace, so this is the one that actually works out of the box.
 * Override it (see below) only if you're pointing at a different engine.
 *
 * Notes:
 *   - The value is read when Vite starts, so restart `npm run dev` (or rebuild)
 *     after changing it. The dev server auto-restarts on save.
 *   - A `VITE_HIPPO_BASE_URL` environment variable, if set, overrides this file.
 *     That is the escape hatch for containers; leave it unset to use this file.
 *   - The browser calls this URL directly, so it must be reachable from the
 *     browser (not only from the host) and must be https:// if the UI is served
 *     over https, or the request is blocked as mixed content.
 */
const hippoConfig = {
  url: 'https://hypoapi.luthen.ai',
}

export default hippoConfig

// The Vite configs publish the resolved URL back into process.env.VITE_HIPPO_BASE_URL, and Vite
// re-evaluates this file every time it restarts the dev server. By that second evaluation the
// variable holds our own previous answer rather than the user's, which would pin the dev server to
// whatever the URL was when it first started. So capture the genuine override once, in a key we
// never write to, and read that from then on.
const OVERRIDE_STASH = 'HIPPO_URL_ENV_OVERRIDE'
if (process.env[OVERRIDE_STASH] === undefined) {
  process.env[OVERRIDE_STASH] = process.env.VITE_HIPPO_BASE_URL?.trim() ?? ''
}

/** Endpoint actually used: VITE_HIPPO_BASE_URL wins, then this file. Trailing slashes stripped. */
export function resolveHippoUrl(): string {
  const raw = (process.env[OVERRIDE_STASH] || hippoConfig.url).trim()
  return raw.replace(/\/+$/, '')
}
