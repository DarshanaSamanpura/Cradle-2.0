-- Documents are searched from document_sections (0035), never loaded into a seat's
-- memory (CRADLE-DECISIONS.md #107): the loading table of 0032 goes. Concepts it
-- already wrote stay in their fabrics — HippoDb deletes nothing.
DROP TABLE IF EXISTS seat_documents;
