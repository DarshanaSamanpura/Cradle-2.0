# Cutting a Cradle release (maintainers)

`CHANGELOG.md` is Cradle's only version history (`CRADLE-DECISIONS.md` #118). A
project made from Cradle has no `git pull` path back to this repo, so that file —
copied into the project and reconciled by Claude Code
([`UPGRADING-CRADLE.md`](UPGRADING-CRADLE.md)) — is how it catches up. Each entry must
therefore say what changed, why, and how a project upgrades through it.

When a new version (e.g. `v2.4.0`) is tagged:

1. **Turn `[Unreleased]` into the version's entry** in `CHANGELOG.md`: a heading
   `## [2.4.0] - <date>`, a short paragraph saying whether it is a patch, minor or major
   release and why, then its changes, each citing its `CRADLE-DECISIONS.md` number.
2. **End the entry with `### Upgrading from v<previous>`** — the steps a project takes,
   numbered and in order: settings, migrations, commands to run
   (`make register-functions`, `make authz-grant`), code a project may have replaced, and
   a final `make check`.
3. **Bump `cradle_version:`** in the template `AGENT.md` front-matter to the new tag, so a
   project made from this point has its starting version stamped.
4. **If this release is patch-only** (same major.minor): also run
   `make cut-patch FROM=<previous-tag> TO=<new-tag>` and publish the resulting
   `cradle-patch-<from>-to-<to>.py` with the release — it lets an already-started project
   take the release mechanically instead of through the reconciliation guide. The command
   refuses if the diff between the two tags touches anything project-owned, which is the
   check that a "patch" tag stayed patch-scoped; if it refuses, this is not a patch — use
   the minor/major process. Step 3's stamp is the one exception: it is left out of the
   patch, and the generated script writes the project's own stamp.
5. **Tag** the release commit. The merge-to-main pipeline's `announce_to_hq.py` reads the
   step 3 stamp to tell Luthen HQ which version shipped.

The long release notes of v2.3.1 and earlier (`release_note.md`,
`docs/released_versions/`) are in git at tag `v2.3.1`; nothing new is written there.
