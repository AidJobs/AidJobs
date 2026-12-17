-- Gate 8 foreign keys (T2-05).
-- Promoted to [active]; Lightsail deploy applies when AIDJOBS_MIGRATE_DB_URL is set.
-- organisation_id columns stay nullable. Null referencing values are allowed by
-- PostgreSQL FK semantics; do not invent org rows solely to satisfy this migration.

ALTER TABLE sources
    ADD CONSTRAINT sources_organisation_id_fkey
    FOREIGN KEY (organisation_id) REFERENCES organisations(id) ON DELETE RESTRICT;

ALTER TABLE jobs
    ADD CONSTRAINT jobs_organisation_id_fkey
    FOREIGN KEY (organisation_id) REFERENCES organisations(id) ON DELETE RESTRICT;
