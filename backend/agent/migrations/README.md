# Schema migrations

Numbered SQL files applied once each, in order, when the backend starts in
per-user mode (`agent/migrate.py`). The applied ones are recorded in
`schema_migrations`.

**This folder is Cradle's.** A project's own migrations go in `project/`, numbered
from `0001` there and applied after these — see `project/README.md`. A project
file here would collide with the next Cradle upgrade.

**When to write one:** any change to a table that already exists — a new
column, a widened `CHECK`, a new index on an old table. A brand-new table may
still go in the baseline `init_schema` DDL of its module, but a migration works
for that too.

**Rules:**

- Name it `NNNN_<lowercase_slug>.sql`, one number above the highest here.
- Never edit a file once it has been applied anywhere — startup refuses when a
  checksum changes. Correct a mistake with the next migration. Line endings
  are not a change: the checksum reads CRLF as LF.
- Never delete one. A database that has applied a migration the code does not
  have refuses to start.
- Never edit the baseline `CREATE TABLE` statements to change an existing table.
  Existing databases skip them, so the change would reach fresh databases only.
- The reverse holds for `CREATE OR REPLACE FUNCTION` in a baseline: it is
  re-applied on every start, so change the function there. A migration that
  redefines it would be overwritten at the next start.
- Write plain PostgreSQL. A file runs inside the one transaction that applies
  every pending migration, so do not use statements that cannot run in a
  transaction (`CREATE INDEX CONCURRENTLY`, `VACUUM`).
