-- AidJobs production public-schema baseline (T1-04 / W-67).
-- Generated read-only on the Lightsail host (hybrid: pg_dump for SELECT-able
-- tables + pg_catalog DDL for the rest). No row data.
-- RDS-only SET (pg_attver=...) stripped; psql restrict/unrestrict meta-commands stripped;
-- Supabase-era CREATE POLICY / ENABLE ROW LEVEL SECURITY stripped for vanilla
-- PostgreSQL 17 CI (app roles use BYPASSRLS; role CI uses infra/roles/).
-- Auth schema omitted (public only).
--
-- Already-applied infra/migrations/*.sql absorbed into this file (do not re-run
-- on a fresh DB built from this baseline):
--   migration_fix_sources_table.sql, add_country_city_columns.sql, add_job_deletion_audit.sql, add_operation_index.sql, phase2_observability.sql, phase4_geocoding.sql, phase4_quality_scoring.sql, unicef_blank_desc_enrich_run_kind.sql, w06_crawl_run_lifecycle.sql, w37_captured_fields.sql, w39_crawl_health_mail.sql, w39_listing_ids_hash.sql, w52_sources_status_check.sql, w53_sources_type_check.sql, w69_d7_first_seen.sql
-- Gate 8: gate8_organisations.sql applied (#560). gate8_organisation_foreign_keys.sql
-- is [active] (FK promote; apply on Lightsail deploy when AIDJOBS_MIGRATE_DB_URL set).
-- C-1: c1_jobs_source_id_index.sql is [active] (promote; applied on Lightsail deploy by
-- migrate.py apply). Index only; not in this dump.
-- S-2: s2_safety_tables.sql is [active] (promote; applied on Lightsail deploy by
-- migrate.py apply). Three tables (scheduler_lease, catalogue_signals, crawl_requests); not in
-- this dump.
-- C-3: c3_jobs_tsv_trigger_columns.sql is [active] (promote; applied on Lightsail deploy by
-- migrate.py apply). This dump keeps the trigger on every UPDATE until the next refresh.
-- R-3: r3_jobs_content_digest.sql is [active] (promote; applied on Lightsail deploy by
-- migrate.py apply). jobs.content_digest and its trigger function and trigger; not in this dump.
-- Per-job check: pjc_job_check.sql is [active] (promote; applied on Lightsail deploy by
-- migrate.py apply). jobs.last_confirmed_at and job_check_days; not in this dump.
--

--
-- PostgreSQL database dump
--

-- Dumped from database version 17.12
-- Dumped by pg_dump version 17.12 (Ubuntu 17.12-1.pgdg24.04+1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: benefits; Type: TABLE; Schema: public; Owner: -
--

--
-- Public functions (before triggers that reference them)
--

--
-- Public functions (before triggers that reference them)
--

CREATE OR REPLACE FUNCTION public.get_deletion_impact(source_uuid uuid)
 RETURNS TABLE(total_jobs integer, active_jobs integer, shortlists_count integer, enrichment_reviews_count integer, enrichment_history_count integer, enrichment_feedback_count integer, ground_truth_count integer)
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_catalog'
AS $function$
                BEGIN
                    RETURN QUERY
                    SELECT 
                        COUNT(*)::INT as total_jobs,
                        COUNT(*) FILTER (WHERE status = 'active' AND deleted_at IS NULL)::INT as active_jobs,
                        (SELECT COUNT(*)::INT FROM shortlists s 
                         INNER JOIN jobs j ON s.job_id = j.id 
                         WHERE j.source_id = source_uuid AND j.deleted_at IS NULL) as shortlists_count,
                        (SELECT COUNT(*)::INT FROM enrichment_reviews er
                         INNER JOIN jobs j ON er.job_id = j.id
                         WHERE j.source_id = source_uuid AND j.deleted_at IS NULL) as enrichment_reviews_count,
                        (SELECT COUNT(*)::INT FROM enrichment_history eh
                         INNER JOIN jobs j ON eh.job_id = j.id
                         WHERE j.source_id = source_uuid AND j.deleted_at IS NULL) as enrichment_history_count,
                        (SELECT COUNT(*)::INT FROM enrichment_feedback ef
                         INNER JOIN jobs j ON ef.job_id = j.id
                         WHERE j.source_id = source_uuid AND j.deleted_at IS NULL) as enrichment_feedback_count,
                        (SELECT COUNT(*)::INT FROM enrichment_ground_truth egt
                         INNER JOIN jobs j ON egt.job_id = j.id
                         WHERE j.source_id = source_uuid AND j.deleted_at IS NULL) as ground_truth_count
                    FROM jobs
                    WHERE source_id = source_uuid AND deleted_at IS NULL;
                END;
                $function$
;

CREATE OR REPLACE FUNCTION public.jobs_tsv_update()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_catalog'
AS $function$
            BEGIN
                NEW.search_tsv := 
                    setweight(to_tsvector('english', COALESCE(NEW.title, '')), 'A') ||
                    setweight(to_tsvector('english', COALESCE(NEW.org_name, '')), 'B') ||
                    setweight(to_tsvector('english', COALESCE(NEW.description_snippet, '')), 'C') ||
                    setweight(to_tsvector('english', COALESCE(array_to_string(NEW.mission_tags, ' '), '')), 'D');
                RETURN NEW;
            END;
            $function$
;

CREATE TABLE public.benefits (
    key text NOT NULL,
    label text NOT NULL
);

--
-- Name: countries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.countries (
    code_iso2 text NOT NULL,
    name text NOT NULL
);

--
-- Name: crawl_health_mail; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.crawl_health_mail (
    attempted_on date NOT NULL,
    attempted_at timestamp with time zone DEFAULT now() NOT NULL,
    delivery text NOT NULL,
    http_status integer,
    CONSTRAINT crawl_health_mail_delivery_allowed CHECK ((delivery = ANY (ARRAY['pending'::text, 'sent'::text, 'log_only'::text, 'failed'::text])))
);

--
-- Name: TABLE crawl_health_mail; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.crawl_health_mail IS 'One row per UTC calendar day the crawl-health message was attempted (W-39).';

--
-- Name: COLUMN crawl_health_mail.attempted_on; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_health_mail.attempted_on IS 'UTC calendar day of the attempt; primary key so a day is claimed once.';

--
-- Name: COLUMN crawl_health_mail.delivery; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_health_mail.delivery IS 'pending while sending; sent | log_only | failed when finished.';

--
-- Name: COLUMN crawl_health_mail.http_status; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_health_mail.http_status IS 'Provider HTTP status only when Resend was called; never a body or key.';

--
-- Name: crawl_locks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.crawl_locks (
    source_id uuid NOT NULL,
    locked_at timestamp with time zone DEFAULT now()
);

--
-- Name: crawl_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.crawl_logs (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    source_id uuid,
    found integer DEFAULT 0,
    inserted integer DEFAULT 0,
    updated integer DEFAULT 0,
    skipped integer DEFAULT 0,
    status text NOT NULL,
    message text,
    ran_at timestamp with time zone DEFAULT now(),
    duration_ms integer,
    error_type text,
    http_status integer,
    content_size_bytes integer,
    retry_attempt integer DEFAULT 0,
    crawler_version text,
    active_at_start integer,
    listing_complete boolean,
    listing_expected integer,
    listing_stop text,
    valid_count integer,
    failed_saves integer,
    unrecorded integer,
    matched_active integer,
    observed integer,
    counted boolean,
    expired integer,
    returned integer,
    listing_ids_hash text,
    listing_id_count integer,
    run_kind text
);

--
-- Name: COLUMN crawl_logs.active_at_start; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.active_at_start IS 'The source''s open jobs that were not hidden when the run started (W-06).';

--
-- Name: COLUMN crawl_logs.listing_complete; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.listing_complete IS 'Whether the reader read the whole listing; empty when the reader reports no completeness (W-06).';

--
-- Name: COLUMN crawl_logs.listing_expected; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.listing_expected IS 'The total the listing itself states, when it states one (W-06).';

--
-- Name: COLUMN crawl_logs.listing_stop; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.listing_stop IS 'Why the reader stopped reading the listing (W-06).';

--
-- Name: COLUMN crawl_logs.valid_count; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.valid_count IS 'Listing rows admitted by the crawl (W-06).';

--
-- Name: COLUMN crawl_logs.failed_saves; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.failed_saves IS 'Jobs whose save failed (W-06).';

--
-- Name: COLUMN crawl_logs.unrecorded; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.unrecorded IS 'Admitted rows whose sighting was not recorded: an identity conflict, a row the writer refused, or one the save step dropped (W-06).';

--
-- Name: COLUMN crawl_logs.matched_active; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.matched_active IS 'Open jobs, not hidden at the start, that the crawl''s rows matched (W-06).';

--
-- Name: COLUMN crawl_logs.observed; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.observed IS 'Known jobs seen through a thin listing row (W-36).';

--
-- Name: COLUMN crawl_logs.counted; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.counted IS 'Whether the run counts as evidence of absence, under contract section 6 (W-06).';

--
-- Name: COLUMN crawl_logs.expired; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.expired IS 'Jobs this run expired by absence (W-06).';

--
-- Name: COLUMN crawl_logs.returned; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.returned IS 'Expired jobs this run saw again and made open (W-06).';

--
-- Name: COLUMN crawl_logs.listing_ids_hash; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.listing_ids_hash IS 'SHA-256 of sorted unique normalised apply URLs when the listing was complete (W-39).';

--
-- Name: COLUMN crawl_logs.listing_id_count; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.listing_id_count IS 'Number of distinct normalised apply URLs in listing_ids_hash (W-39).';

--
-- Name: COLUMN crawl_logs.run_kind; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.crawl_logs.run_kind IS 'Null = listing crawl. blank_desc_enrich = capped job-page description fill (no listing).';

--
-- Name: domain_policies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.domain_policies (
    host text NOT NULL,
    max_concurrency integer DEFAULT 1,
    min_request_interval_ms integer DEFAULT 3000,
    max_pages integer DEFAULT 10,
    max_kb_per_page integer DEFAULT 1024,
    allow_js boolean DEFAULT false,
    last_seen_status text,
    updated_at timestamp with time zone DEFAULT now()
);

--
-- Name: donors; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.donors (
    key text NOT NULL,
    label text NOT NULL
);

--
-- Name: enrichment_feedback; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.enrichment_feedback (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    job_id uuid,
    feedback_type text,
    field_name text,
    original_value text,
    corrected_value text,
    feedback_notes text,
    submitted_by uuid,
    submitted_at timestamp with time zone DEFAULT now(),
    processed boolean DEFAULT false,
    processed_at timestamp with time zone,
    CONSTRAINT enrichment_feedback_feedback_type_check CHECK ((feedback_type = ANY (ARRAY['correction'::text, 'flag_incorrect'::text, 'flag_missing'::text])))
);

--
-- Name: enrichment_ground_truth; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.enrichment_ground_truth (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    job_id uuid,
    title text NOT NULL,
    description_snippet text,
    org_name text,
    location_raw text,
    impact_domain text[],
    functional_role text[],
    experience_level text,
    sdgs integer[],
    labeled_by text,
    labeled_at timestamp with time zone DEFAULT now(),
    notes text,
    is_active boolean DEFAULT true
);

--
-- Name: enrichment_history; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.enrichment_history (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    job_id uuid,
    enrichment_before jsonb,
    enrichment_after jsonb,
    changed_fields text[],
    change_reason text,
    changed_by text,
    changed_at timestamp with time zone DEFAULT now(),
    enrichment_version integer
);

--
-- Name: enrichment_reviews; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.enrichment_reviews (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    job_id uuid,
    status text DEFAULT 'pending'::text,
    reviewer_id uuid,
    review_notes text,
    original_enrichment jsonb,
    corrected_enrichment jsonb,
    created_at timestamp with time zone DEFAULT now(),
    reviewed_at timestamp with time zone,
    updated_at timestamp with time zone DEFAULT now(),
    CONSTRAINT enrichment_reviews_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text, 'needs_review'::text])))
);

--
-- Name: extraction_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.extraction_logs (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    url text NOT NULL,
    raw_page_id uuid,
    status text NOT NULL,
    reason text,
    extracted_fields jsonb,
    created_at timestamp with time zone DEFAULT now(),
    source_id uuid
);

--
-- Name: TABLE extraction_logs; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.extraction_logs IS 'Logs every extraction attempt with status and extracted fields for monitoring';

--
-- Name: COLUMN extraction_logs.status; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.extraction_logs.status IS 'Extraction status: OK (success), PARTIAL (some fields missing), EMPTY (no jobs found), DB_FAIL (database error)';

--
-- Name: failed_inserts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.failed_inserts (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    source_url text,
    error text NOT NULL,
    payload jsonb,
    raw_page_id uuid,
    attempt_at timestamp with time zone DEFAULT now(),
    source_id uuid,
    resolved_at timestamp with time zone,
    resolution_notes text,
    operation text
);

--
-- Name: TABLE failed_inserts; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.failed_inserts IS 'Tracks jobs that failed to insert into the database for debugging and resolution';

--
-- Name: COLUMN failed_inserts.operation; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.failed_inserts.operation IS 'Operation that failed: insert, update, or process';

--
-- Name: jobs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.jobs (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    source_id uuid,
    org_name text,
    title text NOT NULL,
    location_raw text,
    country text,
    country_iso text,
    city text,
    level_norm text,
    mission_tags text[],
    international_eligible boolean,
    deadline date,
    apply_url text,
    description_snippet text,
    canonical_hash text NOT NULL,
    fetched_at timestamp with time zone DEFAULT now(),
    last_seen_at timestamp with time zone DEFAULT now(),
    status text DEFAULT 'active'::text,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now(),
    search_tsv tsvector,
    career_type text,
    contract_type text,
    work_modality text,
    country_name text,
    region_code text,
    functional_tags text[],
    benefits text[],
    policy_flags text[],
    donor_context text[],
    project_modality text,
    procurement_vehicle text,
    crisis_type text[],
    response_phase text,
    humanitarian_cluster text[],
    surge_required boolean,
    deployment_timeframe text,
    duty_station_hardship text,
    work_hours text,
    contract_duration_months integer,
    contract_urgency text,
    application_window jsonb,
    compensation_visible boolean DEFAULT false,
    compensation_type text,
    compensation_min_usd numeric,
    compensation_max_usd numeric,
    compensation_currency text,
    compensation_confidence numeric,
    data_provenance text,
    freshness_days integer,
    duplicate_of uuid,
    raw_metadata jsonb,
    org_type text,
    priority_score numeric,
    view_count integer DEFAULT 0,
    apply_count integer DEFAULT 0,
    bookmark_count integer DEFAULT 0,
    expired_at timestamp with time zone,
    featured boolean DEFAULT false,
    verified boolean DEFAULT false,
    salary_range_text text,
    remote_eligible boolean,
    visa_sponsorship boolean,
    language_requirements text[],
    education_level text,
    experience_years integer,
    source_priority integer,
    quality_score numeric,
    normalized_at timestamp with time zone,
    impact_domain text[],
    impact_confidences jsonb,
    functional_role text[],
    functional_confidences jsonb,
    experience_level text,
    estimated_experience_years jsonb,
    experience_confidence numeric,
    sdgs integer[],
    sdg_confidences jsonb,
    sdg_explanation text,
    matched_keywords text[],
    confidence_overall numeric,
    low_confidence boolean DEFAULT false,
    low_confidence_reason text,
    embedding_input text,
    enriched_at timestamp with time zone,
    enrichment_version integer DEFAULT 1,
    deleted_at timestamp with time zone,
    deleted_by text,
    deletion_reason text,
    data_quality_score integer,
    data_quality_issues jsonb,
    latitude numeric(10,7),
    longitude numeric(10,7),
    geocoded_at timestamp with time zone,
    geocoding_source text,
    is_remote boolean DEFAULT false,
    quality_grade text,
    quality_factors jsonb,
    quality_issues text[],
    needs_review boolean DEFAULT false,
    quality_scored_at timestamp with time zone,
    description text,
    posted_on date,
    locations text[],
    advert_language text,
    first_seen_at timestamp with time zone,
    working_end_at date
);

--
-- Name: COLUMN jobs.country; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.country IS 'Country name from geocoding or extraction';

--
-- Name: COLUMN jobs.country_iso; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.country_iso IS 'ISO country code (e.g., US, GB, NG)';

--
-- Name: COLUMN jobs.city; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.city IS 'City name from geocoding or extraction';

--
-- Name: COLUMN jobs.salary_range_text; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.salary_range_text IS 'Salary as the employer writes it (W-37).';

--
-- Name: COLUMN jobs.quality_score; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.quality_score IS 'Data quality score (0.0 to 1.0)';

--
-- Name: COLUMN jobs.data_quality_score; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.data_quality_score IS 'Data quality score (0-100) calculated during extraction';

--
-- Name: COLUMN jobs.data_quality_issues; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.data_quality_issues IS 'JSON array of data quality issues and warnings';

--
-- Name: COLUMN jobs.latitude; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.latitude IS 'Latitude from geocoding (decimal degrees)';

--
-- Name: COLUMN jobs.longitude; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.longitude IS 'Longitude from geocoding (decimal degrees)';

--
-- Name: COLUMN jobs.geocoded_at; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.geocoded_at IS 'Timestamp when location was geocoded';

--
-- Name: COLUMN jobs.geocoding_source; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.geocoding_source IS 'Source of geocoding: nominatim, google, or heuristic';

--
-- Name: COLUMN jobs.is_remote; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.is_remote IS 'True if job is remote/work from home';

--
-- Name: COLUMN jobs.quality_grade; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.quality_grade IS 'Quality grade: high, medium, low, very_low';

--
-- Name: COLUMN jobs.quality_factors; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.quality_factors IS 'JSON object with individual field scores';

--
-- Name: COLUMN jobs.quality_issues; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.quality_issues IS 'Array of data quality issues found';

--
-- Name: COLUMN jobs.needs_review; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.needs_review IS 'True if job needs manual review';

--
-- Name: COLUMN jobs.quality_scored_at; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.quality_scored_at IS 'Timestamp when quality was scored';

--
-- Name: COLUMN jobs.description; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.description IS 'Full description as plain text: cleaned, capped, email addresses and phone numbers removed (W-37).';

--
-- Name: COLUMN jobs.posted_on; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.posted_on IS 'The employer''s own posting date, when published (W-37).';

--
-- Name: COLUMN jobs.locations; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.locations IS 'Every location the employer publishes, as written (W-37).';

--
-- Name: COLUMN jobs.advert_language; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.advert_language IS 'The language the advert itself declares, for example en-GB (W-37).';

--
-- Name: COLUMN jobs.first_seen_at; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.first_seen_at IS 'When AidJobs first stored this job (W-69 / D-7). Set once on insert; never moved.';

--
-- Name: COLUMN jobs.working_end_at; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.jobs.working_end_at IS 'Working end date for jobs with no employer deadline (first seen + 60 days, extended on a successful re-check). Null when a stored deadline exists (W-69 / D-7).';

--
-- Name: jobs_side; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.jobs_side (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    source_id uuid,
    org_name text,
    title text,
    apply_url text,
    location_raw text,
    status text DEFAULT 'active'::text,
    fetched_at timestamp with time zone DEFAULT now(),
    last_seen_at timestamp with time zone DEFAULT now(),
    created_at timestamp with time zone DEFAULT now()
);

--
-- Name: levels; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.levels (
    key text NOT NULL,
    label text NOT NULL
);

--
-- Name: link_validations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.link_validations (
    url text NOT NULL,
    is_valid boolean NOT NULL,
    status_code integer,
    final_url text,
    redirect_count integer DEFAULT 0,
    error_message text,
    validated_at timestamp with time zone DEFAULT now()
);

--
-- Name: missions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.missions (
    key text NOT NULL,
    label text NOT NULL,
    sdg_links text[]
);

--
-- Name: policy_flags; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.policy_flags (
    key text NOT NULL,
    label text NOT NULL
);

--
-- Name: raw_pages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.raw_pages (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    url text NOT NULL,
    status integer,
    fetched_at timestamp with time zone DEFAULT now(),
    http_headers jsonb,
    storage_path text,
    content_length integer,
    notes text,
    source_id uuid,
    created_at timestamp with time zone DEFAULT now()
);

--
-- Name: TABLE raw_pages; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.raw_pages IS 'Stores raw HTML content fetched from job board URLs for debugging and re-extraction';

--
-- Name: COLUMN raw_pages.storage_path; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.raw_pages.storage_path IS 'Path to stored HTML file (Supabase Storage bucket path or filesystem path)';

--
-- Name: robots_cache; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.robots_cache (
    host text NOT NULL,
    robots_txt text,
    fetched_at timestamp with time zone,
    crawl_delay_ms integer,
    disallow jsonb
);

--
-- Name: shortlists; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.shortlists (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id uuid,
    job_id uuid,
    created_at timestamp with time zone DEFAULT now()
);

--
-- Name: sources; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sources (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    org_name text,
    careers_url text NOT NULL,
    source_type text DEFAULT 'html'::text NOT NULL,
    parser_hint text,
    status text DEFAULT 'pending_validation'::text NOT NULL,
    crawl_frequency_days integer DEFAULT 3,
    last_crawled_at timestamp with time zone,
    last_crawl_status text,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now(),
    notes text,
    org_type text,
    time_window text,
    next_run_at timestamp with time zone,
    last_crawl_message text,
    consecutive_failures integer DEFAULT 0,
    consecutive_nochange integer DEFAULT 0,
    priority integer DEFAULT 0,
    last_success_at timestamp with time zone,
    total_crawls integer DEFAULT 0,
    total_jobs_found integer DEFAULT 0,
    avg_crawl_duration_ms integer,
    last_error text,
    retry_count integer DEFAULT 0,
    enabled_at timestamp with time zone,
    disabled_at timestamp with time zone,
    tags text[],
    metadata jsonb,
    CONSTRAINT sources_status_allowed CHECK ((status = ANY (ARRAY['active'::text, 'paused'::text, 'deleted'::text, 'pending_validation'::text]))),
    CONSTRAINT sources_type_allowed CHECK ((source_type = ANY (ARRAY['html'::text, 'rss'::text, 'api'::text])))
);

--
-- Name: synonyms; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.synonyms (
    type text NOT NULL,
    raw_value text NOT NULL,
    canonical_key text NOT NULL
);

--
-- Name: tags; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tags (
    key text NOT NULL,
    label text NOT NULL
);

--
-- Name: work_modalities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.work_modalities (
    key text NOT NULL,
    label text NOT NULL
);

--
-- Name: benefits benefits_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.benefits
    ADD CONSTRAINT benefits_pkey PRIMARY KEY (key);

--
-- Name: countries countries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.countries
    ADD CONSTRAINT countries_pkey PRIMARY KEY (code_iso2);

--
-- Name: crawl_health_mail crawl_health_mail_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.crawl_health_mail
    ADD CONSTRAINT crawl_health_mail_pkey PRIMARY KEY (attempted_on);

--
-- Name: crawl_locks crawl_locks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.crawl_locks
    ADD CONSTRAINT crawl_locks_pkey PRIMARY KEY (source_id);

--
-- Name: crawl_logs crawl_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.crawl_logs
    ADD CONSTRAINT crawl_logs_pkey PRIMARY KEY (id);

--
-- Name: domain_policies domain_policies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.domain_policies
    ADD CONSTRAINT domain_policies_pkey PRIMARY KEY (host);

--
-- Name: donors donors_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.donors
    ADD CONSTRAINT donors_pkey PRIMARY KEY (key);

--
-- Name: enrichment_feedback enrichment_feedback_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrichment_feedback
    ADD CONSTRAINT enrichment_feedback_pkey PRIMARY KEY (id);

--
-- Name: enrichment_ground_truth enrichment_ground_truth_job_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrichment_ground_truth
    ADD CONSTRAINT enrichment_ground_truth_job_id_key UNIQUE (job_id);

--
-- Name: enrichment_ground_truth enrichment_ground_truth_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrichment_ground_truth
    ADD CONSTRAINT enrichment_ground_truth_pkey PRIMARY KEY (id);

--
-- Name: enrichment_history enrichment_history_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrichment_history
    ADD CONSTRAINT enrichment_history_pkey PRIMARY KEY (id);

--
-- Name: enrichment_reviews enrichment_reviews_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrichment_reviews
    ADD CONSTRAINT enrichment_reviews_pkey PRIMARY KEY (id);

--
-- Name: extraction_logs extraction_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.extraction_logs
    ADD CONSTRAINT extraction_logs_pkey PRIMARY KEY (id);

--
-- Name: failed_inserts failed_inserts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.failed_inserts
    ADD CONSTRAINT failed_inserts_pkey PRIMARY KEY (id);

--
-- Name: jobs jobs_canonical_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.jobs
    ADD CONSTRAINT jobs_canonical_hash_key UNIQUE (canonical_hash);

--
-- Name: jobs jobs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.jobs
    ADD CONSTRAINT jobs_pkey PRIMARY KEY (id);

--
-- Name: jobs_side jobs_side_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.jobs_side
    ADD CONSTRAINT jobs_side_pkey PRIMARY KEY (id);

--
-- Name: levels levels_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.levels
    ADD CONSTRAINT levels_pkey PRIMARY KEY (key);

--
-- Name: link_validations link_validations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.link_validations
    ADD CONSTRAINT link_validations_pkey PRIMARY KEY (url);

--
-- Name: missions missions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.missions
    ADD CONSTRAINT missions_pkey PRIMARY KEY (key);

--
-- Name: policy_flags policy_flags_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.policy_flags
    ADD CONSTRAINT policy_flags_pkey PRIMARY KEY (key);

--
-- Name: raw_pages raw_pages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.raw_pages
    ADD CONSTRAINT raw_pages_pkey PRIMARY KEY (id);

--
-- Name: robots_cache robots_cache_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.robots_cache
    ADD CONSTRAINT robots_cache_pkey PRIMARY KEY (host);

--
-- Name: shortlists shortlists_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.shortlists
    ADD CONSTRAINT shortlists_pkey PRIMARY KEY (id);

--
-- Name: shortlists shortlists_user_id_job_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.shortlists
    ADD CONSTRAINT shortlists_user_id_job_id_key UNIQUE (user_id, job_id);

--
-- Name: sources sources_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sources
    ADD CONSTRAINT sources_pkey PRIMARY KEY (id);

--
-- Name: synonyms synonyms_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.synonyms
    ADD CONSTRAINT synonyms_pkey PRIMARY KEY (type, raw_value);

--
-- Name: tags tags_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tags
    ADD CONSTRAINT tags_pkey PRIMARY KEY (key);

--
-- Name: work_modalities work_modalities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.work_modalities
    ADD CONSTRAINT work_modalities_pkey PRIMARY KEY (key);

--
-- Name: idx_crawl_logs_source_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_crawl_logs_source_id ON public.crawl_logs USING btree (source_id, ran_at DESC);

--
-- Name: idx_enrichment_feedback_field; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_feedback_field ON public.enrichment_feedback USING btree (field_name);

--
-- Name: idx_enrichment_feedback_job_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_feedback_job_id ON public.enrichment_feedback USING btree (job_id);

--
-- Name: idx_enrichment_feedback_processed; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_feedback_processed ON public.enrichment_feedback USING btree (processed) WHERE (processed = false);

--
-- Name: idx_enrichment_ground_truth_active; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_ground_truth_active ON public.enrichment_ground_truth USING btree (is_active) WHERE (is_active = true);

--
-- Name: idx_enrichment_ground_truth_job_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_ground_truth_job_id ON public.enrichment_ground_truth USING btree (job_id);

--
-- Name: idx_enrichment_history_changed_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_history_changed_at ON public.enrichment_history USING btree (changed_at);

--
-- Name: idx_enrichment_history_changed_by; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_history_changed_by ON public.enrichment_history USING btree (changed_by);

--
-- Name: idx_enrichment_history_job_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_history_job_id ON public.enrichment_history USING btree (job_id);

--
-- Name: idx_enrichment_reviews_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_reviews_created_at ON public.enrichment_reviews USING btree (created_at);

--
-- Name: idx_enrichment_reviews_job_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_reviews_job_id ON public.enrichment_reviews USING btree (job_id);

--
-- Name: idx_enrichment_reviews_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrichment_reviews_status ON public.enrichment_reviews USING btree (status) WHERE (status = 'pending'::text);

--
-- Name: idx_extraction_logs_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_extraction_logs_created_at ON public.extraction_logs USING btree (created_at DESC);

--
-- Name: idx_extraction_logs_raw_page_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_extraction_logs_raw_page_id ON public.extraction_logs USING btree (raw_page_id);

--
-- Name: idx_extraction_logs_source_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_extraction_logs_source_id ON public.extraction_logs USING btree (source_id);

--
-- Name: idx_extraction_logs_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_extraction_logs_status ON public.extraction_logs USING btree (status);

--
-- Name: idx_extraction_logs_url; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_extraction_logs_url ON public.extraction_logs USING btree (url);

--
-- Name: idx_failed_inserts_attempt_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_failed_inserts_attempt_at ON public.failed_inserts USING btree (attempt_at DESC);

--
-- Name: idx_failed_inserts_raw_page_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_failed_inserts_raw_page_id ON public.failed_inserts USING btree (raw_page_id);

--
-- Name: idx_failed_inserts_resolved_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_failed_inserts_resolved_at ON public.failed_inserts USING btree (resolved_at) WHERE (resolved_at IS NULL);

--
-- Name: idx_failed_inserts_source_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_failed_inserts_source_id ON public.failed_inserts USING btree (source_id);

--
-- Name: idx_failed_inserts_source_url; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_failed_inserts_source_url ON public.failed_inserts USING btree (source_url);

--
-- Name: idx_jobs_career_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_career_type ON public.jobs USING btree (career_type);

--
-- Name: idx_jobs_city; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_city ON public.jobs USING btree (city) WHERE (city IS NOT NULL);

--
-- Name: idx_jobs_country; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_country ON public.jobs USING btree (country);

--
-- Name: idx_jobs_country_iso; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_country_iso ON public.jobs USING btree (country_iso);

--
-- Name: idx_jobs_deleted_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_deleted_at ON public.jobs USING btree (deleted_at) WHERE (deleted_at IS NOT NULL);

--
-- Name: idx_jobs_enriched_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_enriched_at ON public.jobs USING btree (enriched_at);

--
-- Name: idx_jobs_experience_level; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_experience_level ON public.jobs USING btree (experience_level);

--
-- Name: idx_jobs_functional_role; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_functional_role ON public.jobs USING gin (functional_role);

--
-- Name: idx_jobs_geocoded_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_geocoded_at ON public.jobs USING btree (geocoded_at);

--
-- Name: idx_jobs_impact_domain; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_impact_domain ON public.jobs USING gin (impact_domain);

--
-- Name: idx_jobs_international; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_international ON public.jobs USING btree (international_eligible);

--
-- Name: idx_jobs_international_eligible; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_international_eligible ON public.jobs USING btree (international_eligible);

--
-- Name: idx_jobs_is_remote; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_is_remote ON public.jobs USING btree (is_remote);

--
-- Name: idx_jobs_latitude_longitude; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_latitude_longitude ON public.jobs USING btree (latitude, longitude) WHERE ((latitude IS NOT NULL) AND (longitude IS NOT NULL));

--
-- Name: idx_jobs_level_norm; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_level_norm ON public.jobs USING btree (level_norm);

--
-- Name: idx_jobs_low_confidence; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_low_confidence ON public.jobs USING btree (low_confidence) WHERE (low_confidence = true);

--
-- Name: idx_jobs_needs_review; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_needs_review ON public.jobs USING btree (needs_review) WHERE (needs_review = true);

--
-- Name: idx_jobs_org_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_org_type ON public.jobs USING btree (org_name);

--
-- Name: idx_jobs_quality_grade; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_quality_grade ON public.jobs USING btree (quality_grade);

--
-- Name: idx_jobs_quality_score; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_quality_score ON public.jobs USING btree (data_quality_score) WHERE (data_quality_score IS NOT NULL);

--
-- Name: idx_jobs_response_phase; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_response_phase ON public.jobs USING btree (response_phase);

--
-- Name: idx_jobs_sdgs; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_sdgs ON public.jobs USING gin (sdgs);

--
-- Name: idx_jobs_search_tsv; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_search_tsv ON public.jobs USING gin (search_tsv);

--
-- Name: idx_jobs_status_deadline; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_jobs_status_deadline ON public.jobs USING btree (status, deadline);

--
-- Name: idx_link_validations_validated_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_link_validations_validated_at ON public.link_validations USING btree (validated_at);

--
-- Name: idx_raw_pages_fetched_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_raw_pages_fetched_at ON public.raw_pages USING btree (fetched_at DESC);

--
-- Name: idx_raw_pages_source_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_raw_pages_source_id ON public.raw_pages USING btree (source_id);

--
-- Name: idx_raw_pages_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_raw_pages_status ON public.raw_pages USING btree (status);

--
-- Name: idx_raw_pages_url; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_raw_pages_url ON public.raw_pages USING btree (url);

--
-- Name: idx_sources_careers_url; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX idx_sources_careers_url ON public.sources USING btree (careers_url);

--
-- Name: idx_sources_next_run_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_sources_next_run_at ON public.sources USING btree (next_run_at);

--
-- Name: idx_sources_org_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_sources_org_type ON public.sources USING btree (org_type);

--
-- Name: idx_sources_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_sources_status ON public.sources USING btree (status);

--
-- Name: jobs jobs_tsv_trigger; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER jobs_tsv_trigger BEFORE INSERT OR UPDATE ON public.jobs FOR EACH ROW EXECUTE FUNCTION public.jobs_tsv_update();

--
-- Name: crawl_logs crawl_logs_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.crawl_logs
    ADD CONSTRAINT crawl_logs_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.sources(id) ON DELETE CASCADE;

--
-- Name: enrichment_feedback enrichment_feedback_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrichment_feedback
    ADD CONSTRAINT enrichment_feedback_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.jobs(id) ON DELETE CASCADE;

--
-- Name: enrichment_ground_truth enrichment_ground_truth_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrichment_ground_truth
    ADD CONSTRAINT enrichment_ground_truth_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.jobs(id) ON DELETE CASCADE;

--
-- Name: enrichment_history enrichment_history_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrichment_history
    ADD CONSTRAINT enrichment_history_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.jobs(id) ON DELETE CASCADE;

--
-- Name: enrichment_reviews enrichment_reviews_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrichment_reviews
    ADD CONSTRAINT enrichment_reviews_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.jobs(id) ON DELETE CASCADE;

--
-- Name: extraction_logs extraction_logs_raw_page_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.extraction_logs
    ADD CONSTRAINT extraction_logs_raw_page_id_fkey FOREIGN KEY (raw_page_id) REFERENCES public.raw_pages(id) ON DELETE SET NULL;

--
-- Name: extraction_logs extraction_logs_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.extraction_logs
    ADD CONSTRAINT extraction_logs_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.sources(id) ON DELETE CASCADE;

--
-- Name: failed_inserts failed_inserts_raw_page_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.failed_inserts
    ADD CONSTRAINT failed_inserts_raw_page_id_fkey FOREIGN KEY (raw_page_id) REFERENCES public.raw_pages(id) ON DELETE SET NULL;

--
-- Name: failed_inserts failed_inserts_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.failed_inserts
    ADD CONSTRAINT failed_inserts_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.sources(id) ON DELETE CASCADE;

--
-- Name: jobs jobs_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.jobs
    ADD CONSTRAINT jobs_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.sources(id) ON DELETE SET NULL;

--
-- Name: raw_pages raw_pages_source_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.raw_pages
    ADD CONSTRAINT raw_pages_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.sources(id) ON DELETE CASCADE;

--
-- Name: shortlists shortlists_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.shortlists
    ADD CONSTRAINT shortlists_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.jobs(id) ON DELETE CASCADE;

--
-- Name: crawl_locks admin_only_crawl_locks; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: crawl_logs admin_only_crawl_logs; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: domain_policies admin_only_domain_policies; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: enrichment_feedback admin_only_enrichment_feedback; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: enrichment_ground_truth admin_only_enrichment_ground_truth; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: enrichment_history admin_only_enrichment_history; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: enrichment_reviews admin_only_enrichment_reviews; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: robots_cache admin_only_robots_cache; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: sources admin_only_sources; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: benefits; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: countries; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: crawl_health_mail; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: crawl_locks; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: crawl_logs; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: domain_policies; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: donors; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: enrichment_feedback; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: enrichment_ground_truth; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: enrichment_history; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: enrichment_reviews; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: extraction_logs; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: extraction_logs extraction_logs_service_all; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: failed_inserts; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: failed_inserts failed_inserts_service_all; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: jobs; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: jobs_side; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: levels; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: link_validations; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: shortlists manage_own_shortlists; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: missions; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: policy_flags; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: benefits public_read_benefits; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: countries public_read_countries; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: donors public_read_donors; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: levels public_read_levels; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: missions public_read_missions; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: policy_flags public_read_policy_flags; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: synonyms public_read_synonyms; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: tags public_read_tags; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: work_modalities public_read_work_modalities; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: raw_pages; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: raw_pages raw_pages_service_all; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: jobs read_active_jobs; Type: POLICY; Schema: public; Owner: -
--

--
-- Name: robots_cache; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: shortlists; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: sources; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: synonyms; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: tags; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- Name: work_modalities; Type: ROW SECURITY; Schema: public; Owner: -
--

--
-- PostgreSQL database dump complete
--

-- ---------------------------------------------------------------------------
-- Tables without SELECT for aidjobs_app: DDL from pg_catalog (read-only).
-- ---------------------------------------------------------------------------

-- catalog DDL: public.aidjobs_schema_migrations
CREATE TABLE public."aidjobs_schema_migrations" (
    "filename" text NOT NULL,
    "checksum" text NOT NULL,
    "applied_at" timestamp with time zone DEFAULT now() NOT NULL,
    "kind" text NOT NULL,
    CONSTRAINT "aidjobs_schema_migrations_kind_check" CHECK (kind = ANY (ARRAY['absorbed'::text, 'applied'::text])),
    CONSTRAINT "aidjobs_schema_migrations_pkey" PRIMARY KEY (filename)
);

-- catalog DDL: public.clusters
CREATE TABLE public."clusters" (
    "key" text NOT NULL,
    "label" text NOT NULL,
    CONSTRAINT "clusters_pkey" PRIMARY KEY (key)
);

-- catalog DDL: public.contracts
CREATE TABLE public."contracts" (
    "key" text NOT NULL,
    "label" text NOT NULL,
    CONSTRAINT "contracts_pkey" PRIMARY KEY (key)
);

-- catalog DDL: public.crisis_types
CREATE TABLE public."crisis_types" (
    "key" text NOT NULL,
    "label" text NOT NULL,
    CONSTRAINT "crisis_types_pkey" PRIMARY KEY (key)
);

-- catalog DDL: public.find_earn_submissions
CREATE TABLE public."find_earn_submissions" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "url" text NOT NULL,
    "source_type" text,
    "status" text DEFAULT 'pending'::text,
    "detected_jobs" integer DEFAULT 0,
    "notes" text,
    "submitted_by" text,
    "submitted_at" timestamp with time zone DEFAULT now(),
    CONSTRAINT "find_earn_submissions_pkey" PRIMARY KEY (id),
    CONSTRAINT "find_earn_submissions_url_key" UNIQUE (url)
);

-- catalog DDL: public.functional
CREATE TABLE public."functional" (
    "key" text NOT NULL,
    "label" text NOT NULL,
    CONSTRAINT "functional_pkey" PRIMARY KEY (key)
);

-- catalog DDL: public.job_deletion_audit
CREATE TABLE public."job_deletion_audit" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "source_id" uuid,
    "deleted_by" text NOT NULL,
    "deletion_type" text NOT NULL,
    "jobs_count" integer NOT NULL,
    "deletion_reason" text,
    "metadata" jsonb,
    "created_at" timestamp with time zone DEFAULT now(),
    CONSTRAINT "job_deletion_audit_deletion_type_check" CHECK (deletion_type = ANY (ARRAY['hard'::text, 'soft'::text, 'batch'::text])),
    CONSTRAINT "job_deletion_audit_pkey" PRIMARY KEY (id)
);

CREATE INDEX idx_job_deletion_audit_created_at ON public.job_deletion_audit USING btree (created_at DESC);

CREATE INDEX idx_job_deletion_audit_deleted_by ON public.job_deletion_audit USING btree (deleted_by);

CREATE INDEX idx_job_deletion_audit_source_id ON public.job_deletion_audit USING btree (source_id, created_at DESC);

-- catalog DDL: public.org_types
CREATE TABLE public."org_types" (
    "key" text NOT NULL,
    "label" text NOT NULL,
    "parent" text,
    CONSTRAINT "org_types_pkey" PRIMARY KEY (key)
);

-- catalog DDL: public.payments
CREATE TABLE public."payments" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "user_id" uuid,
    "provider" text,
    "provider_ref" text,
    "amount_cents" integer,
    "currency" text DEFAULT 'USD'::text,
    "status" text,
    "created_at" timestamp with time zone DEFAULT now(),
    CONSTRAINT "payments_pkey" PRIMARY KEY (id)
);

-- catalog DDL: public.response_phases
CREATE TABLE public."response_phases" (
    "key" text NOT NULL,
    "label" text NOT NULL,
    CONSTRAINT "response_phases_pkey" PRIMARY KEY (key)
);

-- catalog DDL: public.rewards
CREATE TABLE public."rewards" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "user_id" uuid,
    "kind" text,
    "days" integer,
    "issued_at" timestamp with time zone DEFAULT now(),
    CONSTRAINT "rewards_pkey" PRIMARY KEY (id)
);

-- catalog DDL: public.takedowns
CREATE TABLE public."takedowns" (
    "domain_or_url" text NOT NULL,
    "reason" text,
    "created_at" timestamp with time zone DEFAULT now(),
    CONSTRAINT "takedowns_pkey" PRIMARY KEY (domain_or_url)
);

-- catalog DDL: public.users
CREATE TABLE public."users" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "email" text,
    "is_pro" boolean DEFAULT false,
    "created_at" timestamp with time zone DEFAULT now(),
    CONSTRAINT "users_pkey" PRIMARY KEY (id),
    CONSTRAINT "users_email_key" UNIQUE (email)
);
