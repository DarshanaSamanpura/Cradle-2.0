-- A position's job description, and where it came from when it was imported
-- from an organization chart template (agent/org_templates/). template_ref is
-- "<template>@<version>:<position key>" — provenance only: an imported position
-- is an ordinary row, never linked back to its template.

ALTER TABLE positions ADD COLUMN description TEXT;
ALTER TABLE positions ADD COLUMN template_ref TEXT;
