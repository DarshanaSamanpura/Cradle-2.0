# Project migrations

This project's own schema changes — `NNNN_<lowercase_slug>.sql`, numbered from
`0001` in this folder, independently of Cradle's files one level up. They are
recorded as `project:NNNN` and applied after every Cradle migration, on every
start (`agent/migrate.py`, `CRADLE-DECISIONS.md` #58).

The folder above is **Cradle's**: never add a file there. A Cradle upgrade adds
its next numbers there, and a project file with the same number would collide.

The rules are the same as Cradle's (`../README.md`): a new table may go in your
module's baseline `init_schema` DDL; any change to a table that already exists is
a migration here; never edit or delete one once applied.
