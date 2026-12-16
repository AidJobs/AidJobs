-- T2-04 PR2: us_state and us_state_basis on jobs. Promoted to [active] for deploy apply.
-- Empty columns only (no row writes / backfill). Rollback stays held/t204_us_state_rollback.sql
-- (not listed in the manifest). Landings/readers switch is a later PR.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.jobs
    ADD COLUMN IF NOT EXISTS us_state text,
    ADD COLUMN IF NOT EXISTS us_state_basis text;

COMMENT ON COLUMN public.jobs.us_state IS
    'US state or DC postal code (T2-04). Null together with us_state_basis when the job is not one US place with a recognised state.';

COMMENT ON COLUMN public.jobs.us_state_basis IS
    'How us_state was read (T2-04): employer_region, location_postal, or location_name. Null exactly when us_state is null.';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'jobs_us_state_basis_ck'
    ) THEN
        ALTER TABLE public.jobs
            ADD CONSTRAINT jobs_us_state_basis_ck CHECK (
                (
                    us_state IS NULL
                    AND us_state_basis IS NULL
                )
                OR (
                    us_state IS NOT NULL
                    AND us_state_basis IS NOT NULL
                    AND us_state IN (
                        'AK', 'AL', 'AR', 'AZ', 'CA', 'CO', 'CT', 'DC', 'DE', 'FL',
                        'GA', 'HI', 'IA', 'ID', 'IL', 'IN', 'KS', 'KY', 'LA', 'MA',
                        'MD', 'ME', 'MI', 'MN', 'MO', 'MS', 'MT', 'NC', 'ND', 'NE',
                        'NH', 'NJ', 'NM', 'NV', 'NY', 'OH', 'OK', 'OR', 'PA', 'RI',
                        'SC', 'SD', 'TN', 'TX', 'UT', 'VA', 'VT', 'WA', 'WI', 'WV',
                        'WY'
                    )
                    AND us_state_basis IN (
                        'employer_region',
                        'location_postal',
                        'location_name'
                    )
                )
            );
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_jobs_us_state
    ON public.jobs (us_state)
    WHERE us_state IS NOT NULL;

COMMIT;
