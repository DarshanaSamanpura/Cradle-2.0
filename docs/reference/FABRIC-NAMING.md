# Fabric Naming

A **fabric** is the HippoDb memory space for an agent (or for one user of
a per-user agent). Every fabric is identified by a string name passed to
the HippoDb SDK. Choosing these names carefully prevents deployments from
silently sharing memory.

---

## The problem

When a DEV deployment and a QA deployment of the same agent run against
the same HippoDb server, they need distinct fabric names. Without an
environment prefix, `user_3f2a1b4c` in DEV and `user_3f2a1b4c` in QA
point at the **same** fabric — they share the same brain, corrupting both
environments.

---

## Naming rules

All fabric names are **lowercase**. The logic lives in
`backend/agent/fabric.py:resolve_fabric_name()`.

### When `FABRIC_NAME` is set

| Strategy | Fabric name |
|---|---|
| `single` | `{fabric_name}_shared` |
| `per-user` | `{fabric_name}_user_{user_id}` |

Use this when you need a stable, human-readable name that does not change
across environments (e.g. a shared seed fabric used by all environments).

### When `FABRIC_NAME` is not set (default)

| Strategy | Fabric name |
|---|---|
| `single` | `{app_env}_{agent_name}_shared` |
| `per-user` | `{app_env}_{agent_name}_user_{user_id}` |

This is the recommended default for most projects. Changing `APP_ENV` in
each deployment's `.env` is all that is needed to isolate environments.

---

## `APP_ENV` values

| Value | Intended deployment |
|---|---|
| `LOCAL` | Developer's local machine (default) |
| `DEV` | Shared development server |
| `QA` | QA / staging server |
| `PROD` | Production |

`APP_ENV` is case-insensitive in the `.env` file — `dev`, `Dev`, and `DEV`
are all accepted and normalised to uppercase.

---

## Character restrictions

The fabric name is used verbatim as a URL path segment inside the HippoDb
SDK (`/fabrics/{name}/...`). There is no SDK-level validation — an invalid
name silently produces a broken URL.

**Safe characters (no encoding needed):**

| Character class | Examples |
|---|---|
| Lowercase letters | `a`–`z` |
| Digits | `0`–`9` |
| Underscore | `_` |
| Hyphen | `-` |

**Avoid:**

| Character | Why |
|---|---|
| Spaces | Encoded as `%20`; breaks log grepping and readability |
| Slashes `/` | Corrupts the URL path — `/fabrics/dev/user/think` is misrouted |
| `@`, `#`, `?`, `&` | URL encoding issues or query-string confusion |
| Dots `.` | Valid in URLs but some reverse proxies (nginx) treat them specially |
| Uppercase letters | Technically safe but case-sensitive in log patterns and nginx rules; lowercase is universally safer |

`FABRIC_NAME` enforces the no-spaces rule at settings load time. Mixed-case
is lowercased by `fabric.py` before the name reaches the SDK. Slashes and
other dangerous characters are **not** validated — don't put them in
`AGENT_NAME` or `FABRIC_NAME`.

**Recommendation:** stick to lowercase letters, digits, and underscores.
Hyphens are fine if your `user_id` source produces them (UUID4 does), but
avoid mixing underscores and hyphens in the parts you control (`AGENT_NAME`,
`FABRIC_NAME`) — pick one separator and stay consistent so log grep patterns
stay simple.

---

## Examples

### Default (no `FABRIC_NAME`), agent named `Acorn`

| `APP_ENV` | Strategy | `user_id` | Fabric name |
|---|---|---|---|
| `LOCAL` | `single` | — | `local_acorn_shared` |
| `DEV` | `single` | — | `dev_acorn_shared` |
| `QA` | `per-user` | `abc-123` | `qa_acorn_user_abc-123` |
| `PROD` | `per-user` | `abc-123` | `prod_acorn_user_abc-123` |

### With `FABRIC_NAME=myproject`

| Strategy | `user_id` | Fabric name |
|---|---|---|
| `single` | — | `myproject_shared` |
| `per-user` | `abc-123` | `myproject_user_abc-123` |

---

## Where `user_id` comes from

In per-user agents, `user_id` is a UUID4 generated at registration time
and stored in the PostgreSQL `users` table. It is embedded in the JWT as the
`sub` claim and extracted on every authenticated request. It is **not**
prefixed with anything — `fabric.py` is the only place that adds
structure around it.

---

## Changing the fabric name after data exists

Renaming a fabric means the old data becomes unreachable under the new
name. The HippoDb engine does not automatically migrate or alias fabrics.

If you need to rename (e.g. promoting a DEV fabric to PROD):

1. Export the fabric data from HippoDb under the old name.
2. Import it under the new name.
3. Update `APP_ENV` (or `FABRIC_NAME`) in the deployment's `.env`.
4. Restart the agent.

For per-user agents this must be done per-user fabric. There is no bulk
rename utility in the current SDK version.

---

## Implementation reference

| File | Role |
|---|---|
| `backend/agent/fabric.py` | Single source of truth for the naming rule |
| `backend/agent/settings.py` | `app_env` and `fabric_name` settings fields |
| `backend/.env.example` | Template with comments for both vars |
| `backend/tests/test_fabric.py` | Tests covering all naming combinations |
