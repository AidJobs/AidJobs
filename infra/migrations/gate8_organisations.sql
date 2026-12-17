-- Gate 8 organisation rows (T2-05 Slice B).
-- Promoted from held/ into [active] for the deploy migrate apply path.
-- Still needs named production-apply awareness: merge applies this file on Lightsail
-- when AIDJOBS_MIGRATE_DB_URL is set. FK file stays held until after backfill counts.
-- Group by the trimmed source name only. Do not fold case or merge spellings.
-- sources.org_name and jobs.org_name stay.
-- EIN / IRS columns are present from first create (T2-05 Slice A) but left NULL on INSERT.
-- Matching and cohort cutover need separate approvals (EIN backfill apply; cohort merge).

CREATE TABLE IF NOT EXISTS organisations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    type TEXT,
    website_url TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    -- Tax / D-5 fields (nullable until EIN match pipeline writes them).
    ein TEXT NULL,
    -- IRS EO subsection / status text as stored from the match source (e.g. 501(c)(3)).
    irs_subsection TEXT NULL,
    -- Allowed ein_match_basis values (document only; no DB CHECK in this held file):
    --   irs_bmf_name  — matched via IRS EO BMF name lookup
    --   manual        — owner / operator confirmed
    --   unmatched     — reviewed, no EIN assigned (still not a public nonprofit claim)
    -- NULL means not yet processed by the match pipeline.
    ein_match_basis TEXT NULL,
    ein_matched_at TIMESTAMPTZ NULL,
    -- D-5 phase-1 exclusions when known (e.g. university, hospital, c6, c5).
    excluded_reason TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Unique when set; many orgs may remain without an EIN.
CREATE UNIQUE INDEX IF NOT EXISTS organisations_ein_unique
    ON organisations (ein)
    WHERE ein IS NOT NULL;

ALTER TABLE sources
    ADD COLUMN IF NOT EXISTS organisation_id UUID;

ALTER TABLE jobs
    ADD COLUMN IF NOT EXISTS organisation_id UUID;

WITH grouped AS (
    SELECT
        btrim(org_name) AS name,
        CASE
            WHEN count(DISTINCT btrim(org_type)) FILTER (
                WHERE org_type IS NOT NULL AND btrim(org_type) <> ''
            ) = 1
            THEN min(btrim(org_type)) FILTER (
                WHERE org_type IS NOT NULL AND btrim(org_type) <> ''
            )
            ELSE NULL
        END AS type
    FROM sources
    WHERE btrim(coalesce(org_name, '')) <> ''
    GROUP BY btrim(org_name)
),
slugged AS (
    SELECT
        name,
        type,
        coalesce(
            nullif(
                trim(both '-' from lower(regexp_replace(name, '[^a-zA-Z0-9]+', '-', 'g'))),
                ''
            ),
            'org'
        ) AS base_slug
    FROM grouped
),
ranked AS (
    SELECT
        name,
        type,
        base_slug,
        row_number() OVER (PARTITION BY base_slug ORDER BY name) AS slug_rank
    FROM slugged
)
-- INSERT leaves EIN / IRS / exclusion fields NULL (defaults); match pipeline fills later.
INSERT INTO organisations (id, name, slug, type, website_url, status)
SELECT
    gen_random_uuid(),
    name,
    CASE
        WHEN slug_rank = 1 THEN base_slug
        ELSE base_slug || '-' || slug_rank::text
    END,
    type,
    NULL,
    'active'
FROM ranked
ON CONFLICT (name) DO NOTHING;

UPDATE sources AS source_row
SET organisation_id = organisation.id
FROM organisations AS organisation
WHERE btrim(source_row.org_name) = organisation.name
  AND source_row.organisation_id IS DISTINCT FROM organisation.id;

UPDATE jobs AS job_row
SET organisation_id = source_row.organisation_id
FROM sources AS source_row
WHERE job_row.source_id = source_row.id
  AND source_row.organisation_id IS NOT NULL
  AND job_row.organisation_id IS DISTINCT FROM source_row.organisation_id;
