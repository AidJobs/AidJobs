"""Change-only catalogue rebuild (R-3).

``jobs.content_digest`` is kept by a database trigger on every INSERT of a job and every
UPDATE that names a covered column (infra/migrations/held/r3_jobs_content_digest.sql), so the
crawler's save, an admin edit, expiry and a backfill all leave the digest of the row they
wrote. While that column is absent the catalogue pass is exactly the one before R-3: one
catalogue lookup per process finds no column and nothing else changes.

With the column, each pass reads one REPEATABLE READ snapshot:

* the open job ids alone (``open_ids_sql``): ids no longer open are removed;
* each open job's digest, ``last_seen_at`` and the inputs from outside the row
  (``sources.org_type``, ``organisations.ein`` and ``excluded_reason``): a job whose values
  differ from the last pass, or that is new, is changed;
* the full rows and the title-facts inputs of the changed jobs only.

The search index and the landings then re-derive only the changed jobs (country once per job,
hubs once when both ask with the same inputs) and re-emit only the landings touched by changed
or removed jobs or by a new ``last_seen_at``. The result is the one a full rebuild gives.

``drop_ids``, a new day and R-1's 6-hour refresh stay incremental: the baseline is the
database snapshot, not the served index, and no derived field depends on the day. Anything
that cannot be proved equal is a full rebuild: the first pass, a rules or trigger change,
title facts, landings or the search index rebuilt outside the pass, or an error.
"""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterable, Iterator, NamedTuple, Optional

logger = logging.getLogger(__name__)

TRIGGER_NAME = "r3_jobs_content_digest_trigger"
FUNCTION_NAME = "jobs_content_digest_update"
STATEMENT_TIMEOUT = "15s"
# After a failed look for the column, wait this long before looking again.
PROBE_RETRY_S = 300.0
# After this many failed loads in a row, stay on the full pass for FAILURE_BACKOFF_S.
FAILURES_BEFORE_BACKOFF = 3
FAILURE_BACKOFF_S = 3600.0
_now = time.monotonic

# Every jobs column the catalogue reads, except id (the key) and last_seen_at (read each pass).
# With the per-job rule on, last_seen_at also reads created_at and last_confirmed_at, each pass
# too. The check columns (last_confirmed_at, last_checked_at, link_status) stay out of it.
DIGEST_COLUMNS = (
    "title",
    "org_name",
    "location_raw",
    "country_iso",
    "us_state",
    "is_remote",
    "deadline",
    "apply_url",
    "source_id",
    "organisation_id",
    "description",
    "contract_type",
    "advert_language",
    "status",
    "deleted_at",
)
# The UPDATE OF list of the trigger: a sighting's last_seen_at does not fire it.
TRIGGER_COLUMNS = DIGEST_COLUMNS + ("content_digest",)
# Text forms that do not depend on the session's settings.
_AS_TEXT = {
    "is_remote": "{c}::text",
    "deadline": (
        "(CASE WHEN isfinite({c}) THEN ({c} - DATE '2000-01-01')::text ELSE {c}::text END)"
    ),
    "source_id": "{c}::text",
    "organisation_id": "{c}::text",
    "deleted_at": "({c} IS NULL)::text",
}


def digest_sql(alias: str) -> str:
    """The content digest of the jobs row ``alias``: length-prefixed values, NULL marked."""
    parts = []
    for column in DIGEST_COLUMNS:
        value = _AS_TEXT.get(column, "{c}").format(c=f"{alias}.{column}")
        parts.append(f"coalesce(octet_length({value})::text || ':' || {value}, '-')")
    return "md5(\n        " + "\n        || ".join(parts) + "\n    )"


def function_body() -> str:
    """The trigger function's body, as the migration creates it."""
    same = "\n            AND ".join(
        f"OLD.{c} IS NOT DISTINCT FROM NEW.{c}" for c in DIGEST_COLUMNS
    )
    return (
        "\nBEGIN\n"
        "    IF TG_OP = 'UPDATE'\n"
        f"            AND {same}\n"
        "            AND NEW.content_digest IS NOT DISTINCT FROM OLD.content_digest THEN\n"
        "        RETURN NEW;\n"
        "    END IF;\n"
        f"    NEW.content_digest := {digest_sql('NEW')};\n"
        "    RETURN NEW;\n"
        "END;\n"
    )


def function_fingerprint(body: str) -> str:
    return hashlib.sha256("".join(body.split()).encode("utf-8")).hexdigest()


FUNCTION_FINGERPRINT = function_fingerprint(function_body())

COLUMN_SQL = """
    SELECT EXISTS (
        SELECT 1 FROM pg_catalog.pg_attribute a
        WHERE a.attrelid = to_regclass('public.jobs')
          AND a.attname = 'content_digest' AND NOT a.attisdropped
          AND a.atttypid = 'pg_catalog.text'::regtype
    )
"""
# Every BEFORE row trigger on jobs, in firing order: ours must be the last, enabled, and fire
# on every INSERT and every UPDATE of TRIGGER_COLUMNS without a condition.
TRIGGERS_SQL = """
    SELECT t.tgname::text, t.oid::text, t.xmin::text, t.tgenabled::text, t.tgtype::int,
           t.tgqual IS NULL,
           ARRAY(SELECT a.attname::text FROM pg_catalog.pg_attribute a
                  WHERE a.attrelid = t.tgrelid AND a.attnum = ANY(t.tgattr::int2[])
                  ORDER BY 1),
           p.oid::text, p.xmin::text, p.proname::text, n.nspname::text, p.prosrc,
           p.proconfig::text
    FROM pg_catalog.pg_trigger t
    JOIN pg_catalog.pg_proc p ON p.oid = t.tgfoid
    JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
    WHERE t.tgrelid = to_regclass('public.jobs') AND NOT t.tgisinternal
      AND (t.tgtype::int & 3) = 3
    ORDER BY t.tgname::text COLLATE "C"
"""
FUNCTION_CONFIG = '{"search_path=pg_catalog, pg_temp"}'
# The one other BEFORE row trigger allowed on jobs: it writes only search_tsv, so an UPDATE OF
# trigger cannot miss a covered column it changed.
TSV_TRIGGER = ("jobs_tsv_trigger", "jobs_tsv_update", "public")
TSV_FUNCTION_FINGERPRINT = function_fingerprint(
    "BEGIN NEW.search_tsv := setweight(to_tsvector('english', COALESCE(NEW.title, '')), 'A')"
    " || setweight(to_tsvector('english', COALESCE(NEW.org_name, '')), 'B')"
    " || setweight(to_tsvector('english', COALESCE(NEW.description_snippet, '')), 'C')"
    " || setweight(to_tsvector('english', COALESCE(array_to_string(NEW.mission_tags, ' '),"
    " '')), 'D'); RETURN NEW; END;"
)


def _open_sql(alias: str = "") -> str:
    from contracts.open_job import open_jobs_sql

    return open_jobs_sql(alias)


def open_ids_sql() -> str:
    return f"SELECT id::text FROM jobs WHERE {_open_sql()}"


def digest_rows_sql() -> str:
    from app.landings import last_seen_column_sql

    return f"""
    SELECT j.id::text,
           CASE WHEN j.content_digest IS NULL THEN {digest_sql('j')}
                ELSE j.content_digest END,
           {last_seen_column_sql('j')}, s.org_type, o.ein, o.excluded_reason,
           j.posted_on, j.first_seen_at, j.created_at
    FROM jobs j
    LEFT JOIN sources s ON s.id = j.source_id
    LEFT JOIN organisations o ON o.id = j.organisation_id
    WHERE {_open_sql('j')}
"""


def _landing_rows_sql(filtered: bool) -> str:
    from app.landings import open_job_columns_sql

    where = _open_sql("j") + (" AND j.id = ANY(%s::uuid[])" if filtered else "")
    return (
        f"SELECT {open_job_columns_sql()} FROM jobs j"
        " LEFT JOIN sources s ON s.id = j.source_id"
        " LEFT JOIN organisations o ON o.id = j.organisation_id"
        f" WHERE {where}"
    )


def _facts_rows_sql(filtered: bool) -> str:
    """The inputs title_facts_cache._load_open_job_facts reads, for the given jobs."""
    from app import title_facts_cache as tfc

    id_filter = "AND id = ANY(%s::uuid[])" if filtered else ""
    return f"""
        SELECT
            id::text AS id,
            title,
            deadline,
            description AS description_for_facts,
            CASE
                WHEN deadline IS NULL AND description ~* %s
                THEN left(description, %s)
            END AS rolling_source,
            contract_type,
            is_remote,
            advert_language,
            source_id::text AS source_id,
            org_name,
            {tfc.FACTS_DIGEST_SQL} AS digest
        FROM jobs
        WHERE {tfc.OPEN_JOBS_SQL}
        {id_filter}
    """


class DigestRow(NamedTuple):
    digest: str
    last_seen_at: Any
    org_type: Any
    ein: Any
    excluded_reason: Any
    posted_on: Any = None
    first_seen_at: Any = None
    created_at: Any = None

    def key(self) -> tuple:
        # last_seen_at stays out: a sighting takes the re-seen path. The sort dates
        # belong here so a posted_on or first-seen change rebuilds listed_on.
        return (self.digest, self.org_type, self.ein, self.excluded_reason,
                self.posted_on, self.first_seen_at, self.created_at)


def _connect():
    import psycopg2

    from app.db_config import db_config

    params = db_config.get_connection_params()
    if not params:
        raise RuntimeError("no database connection params for the catalogue pass")
    return psycopg2.connect(**params, connect_timeout=5)


def _probe_digest() -> bool:
    conn = _connect()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = %s", (STATEMENT_TIMEOUT,))
                cur.execute(COLUMN_SQL)
                row = cur.fetchone()
                return bool(row and row[0] is True)
    finally:
        conn.close()


class _Snapshot:
    """Reads inside one REPEATABLE READ, READ ONLY transaction."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def _all(self, sql: str, params: Any = None) -> list:
        with self.conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    def trigger_identity(self) -> Optional[tuple]:
        if self._all(COLUMN_SQL)[0][0] is not True:
            return None
        rows = self._all(TRIGGERS_SQL)
        if not rows:
            return None
        (name, oid, xmin, enabled, kind, no_when, columns, foid, fxmin, fname, schema,
         body, config) = rows[-1]
        if not (
            name == TRIGGER_NAME and enabled == "O" and kind == 23 and no_when
            and sorted(columns or ()) == sorted(TRIGGER_COLUMNS)
            and fname == FUNCTION_NAME and schema == "public"
            and config == FUNCTION_CONFIG
            and function_fingerprint(body) == FUNCTION_FINGERPRINT
        ):
            return None
        for other in rows[:-1]:
            if ((other[0], other[9], other[10]) != TSV_TRIGGER
                    or function_fingerprint(other[11]) != TSV_FUNCTION_FINGERPRINT):
                return None
        return (oid, xmin, foid, fxmin)

    def open_ids(self) -> list[str]:
        return [r[0] for r in self._all(open_ids_sql())]

    def digest_rows(self) -> dict[str, DigestRow]:
        return {r[0]: DigestRow(*r[1:]) for r in self._all(digest_rows_sql())}

    def landing_rows(self, ids: Optional[list[str]] = None) -> list[dict[str, Any]]:
        from psycopg2.extras import RealDictCursor

        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(_landing_rows_sql(ids is not None), None if ids is None else (ids,))
            return [dict(r) for r in cur.fetchall()]

    def facts_digests(self) -> dict[str, str]:
        from app import title_facts_cache as tfc

        with self.conn.cursor() as cur:
            return tfc._read_open_digests(cur)

    def facts_rows(self, ids: Optional[list[str]] = None) -> Iterator[dict[str, Any]]:
        from psycopg2.extras import RealDictCursor

        from app import title_facts_cache as tfc
        from contracts.deadline_text import ROLLING_SQL_PREFILTER_REGEX

        params: tuple[Any, ...] = (ROLLING_SQL_PREFILTER_REGEX, tfc.SECTOR_DESCRIPTION_LIMIT)
        if ids is not None:
            params = params + (ids,)
        name = f"catalogue_facts_{threading.get_ident()}"
        with self.conn.cursor(name=name, cursor_factory=RealDictCursor) as cur:
            cur.itersize = tfc.TITLE_FACTS_FETCH_BATCH
            cur.execute(_facts_rows_sql(ids is not None), params)
            while True:
                rows = cur.fetchmany(tfc.TITLE_FACTS_FETCH_BATCH)
                if not rows:
                    return
                for row in rows:
                    yield row
                    row["description_for_facts"] = None
                    row["rolling_source"] = None


@contextmanager
def _snapshot() -> Iterator[_Snapshot]:
    conn = _connect()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                cur.execute("SET LOCAL statement_timeout = %s", (STATEMENT_TIMEOUT,))
            yield _Snapshot(conn)
    finally:
        conn.close()


def select_changed_ids(
    previous: dict[str, tuple], current: dict[str, DigestRow]
) -> list[str]:
    """New jobs and jobs whose digest or outside inputs differ from the last pass."""
    return sorted(i for i, row in current.items() if previous.get(i) != row.key())


def select_removed_ids(previous: Iterable[str], open_ids: Iterable[str]) -> list[str]:
    still_open = set(open_ids)
    return sorted(i for i in previous if i not in still_open)


# --- per-job derivation -----------------------------------------------------------------------


def _hub_membership(**kwargs: Any) -> set[str]:
    from app import landings

    return landings.hub_membership(**kwargs)


class _Part(NamedTuple):
    org: str
    # (kind, slug, label) of every landing but the organisation's, repeats kept.
    memberships: tuple
    card: Optional[dict[str, Any]]
    seen: Any
    index_row: Optional[dict[str, Any]]


# Any new input to _derive (or to what it calls) must be covered by DIGEST_COLUMNS,
# DigestRow.key or _rules_key, or an unchanged part could be reused stale.
def _derive(job: dict[str, Any]) -> _Part:
    """Everything one job adds to the landings and the search index, worked out once."""
    from app import landings as lm
    from app import public_search_index as psi

    shared = psi.hub_membership is lm.hub_membership
    answers: dict[tuple, frozenset] = {}

    def hubs_of(**kw: Any) -> frozenset:
        key = tuple(
            (k, tuple(v) if k == "browse_sectors" else v) for k, v in sorted(kw.items())
        )
        found = answers.get(key)
        if found is None:
            found = answers[key] = frozenset(_hub_membership(**kw))
        return found

    index_row = None
    if job.get("id") and job.get("org_name"):
        index_row = psi.enrich_index_row(job, hubs_of=hubs_of if shared else None)

    org_name = (job.get("org_name") or "").strip()
    if not org_name:
        return _Part("", (), None, None, index_row)
    facts = job.get("facts") if isinstance(job.get("facts"), dict) else {}
    card = {k: job.get(k) for k in lm._LIST_FIELDS}
    out: list[tuple[str, str, str]] = []
    iso = (job.get("country_iso") or "").strip().upper()
    if len(iso) == 2 and iso.isalpha():
        out.append((lm.KIND_COUNTRY, lm.country_slug(iso), iso))
    state_slug = lm.us_state_slug_from_stored(str(job.get("us_state") or "") or None)
    ein = job.get("ein")
    excluded_reason = job.get("excluded_reason")
    ein_s = str(ein) if ein else None
    excluded_s = str(excluded_reason) if excluded_reason else None
    org_type = str(job.get("org_type") or "")
    if state_slug and lm.is_us_domestic_nonprofit(
        country_iso=iso or None, org_type=org_type, ein=ein_s, excluded_reason=excluded_s
    ):
        out.append((lm.KIND_STATE, state_slug, lm.US_STATE_LABELS[state_slug]))
    browse = lm._browse_sectors_of(facts)
    for hub in hubs_of(
        org_type=org_type,
        org_name=org_name,
        title=str(job.get("title") or ""),
        browse_sectors=browse,
        country_iso=iso or None,
        is_remote=bool(job.get("is_remote")),
        ein=ein_s,
        excluded_reason=excluded_s,
    ):
        out.append((lm.KIND_HUB, hub, lm.HUB_LABELS.get(hub, hub)))
    for sector in browse:
        if sector in lm.BROWSE_SECTORS:
            out.append((lm.KIND_SECTOR, lm.slugify_label(sector), sector))
    for fn in facts.get("functions") or []:
        if isinstance(fn, str) and fn in lm.FUNCTIONS:
            out.append((lm.KIND_FUNCTION, lm.slugify_label(fn), fn))
    for role in facts.get("roles") or []:
        if isinstance(role, str) and role in lm.ROLE_LABELS:
            out.append((lm.KIND_ROLE, lm.slugify_label(role), role))
    return _Part(org_name, tuple(out), card, lm._as_datetime(job.get("last_seen_at")), index_row)


def _reseen(part: _Part, job: dict[str, Any]) -> _Part:
    """The same job with another last_seen_at: only that field changes."""
    from app import landings as lm
    from app import public_search_index as psi

    value = job.get("last_seen_at")
    card = None if part.card is None else {**part.card, "last_seen_at": value}
    index_row = part.index_row
    if index_row is not None:
        index_row = {
            **index_row,
            "last_seen_at": psi._last_seen_str(value),
            "_last_seen_dt": psi._as_datetime(value),
        }
    return part._replace(
        card=card, seen=None if card is None else lm._as_datetime(value), index_row=index_row
    )


def _same_content(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a is b:
        return True
    if a.keys() != b.keys():
        return False
    return all(a[k] is b[k] or a[k] == b[k] for k in a if k != "last_seen_at")


class Derived:
    """The landings and search index of a job list, with what each job added. Never mutated."""

    def __init__(self, jobs, parts, buckets, entries, org_slugs, catalog, index) -> None:
        self.jobs: dict[str, dict[str, Any]] = jobs
        self.parts: dict[str, _Part] = parts
        # (kind, slug) -> {job id: (label, times counted)}
        self.buckets: dict[tuple[str, str], dict[str, tuple[str, int]]] = buckets
        self.entries: dict[tuple[str, str], dict[str, Any]] = entries
        self.org_slugs: dict[str, str] = org_slugs
        self.catalog: list[dict[str, Any]] = catalog
        self.index: list[dict[str, Any]] = index

    @classmethod
    def build(cls, jobs: list[dict[str, Any]]) -> "Derived":
        return cls({}, {}, {}, {}, {}, [], []).update(jobs)

    @staticmethod
    def _keys(part: _Part, org_slugs: dict[str, str]) -> dict[tuple[str, str], tuple[str, int]]:
        from app import landings as lm

        if not part.org:
            return {}
        keys = {(lm.KIND_ORG, org_slugs[part.org]): (part.org, 1)}
        for kind, slug, label in part.memberships:
            key = (kind, slug)
            prior = keys.get(key)
            keys[key] = (label, 1 if prior is None else prior[1] + 1)
        return keys

    def update(self, jobs: list[dict[str, Any]]) -> "Derived":
        """A new Derived for ``jobs`` (sorted by id), re-deriving only what changed."""
        from app import landings as lm

        new_jobs: dict[str, dict[str, Any]] = {}
        parts: dict[str, _Part] = {}
        touched_jobs: list[str] = []
        for job in jobs:
            job_id = str(job.get("id") or "")
            if job_id in new_jobs:
                raise ValueError("duplicate job id")
            new_jobs[job_id] = job
            old = self.jobs.get(job_id)
            if old is job:
                parts[job_id] = self.parts[job_id]
            elif old is not None and _same_content(old, job):
                if old.get("last_seen_at") == job.get("last_seen_at"):
                    parts[job_id] = self.parts[job_id]
                else:
                    parts[job_id] = _reseen(self.parts[job_id], job)
                    touched_jobs.append(job_id)
            else:
                parts[job_id] = _derive(job)
                touched_jobs.append(job_id)
        removed = [i for i in self.jobs if i not in new_jobs]

        names = {(j.get("org_name") or "").strip() for j in jobs}
        names.discard("")
        org_slugs = self.org_slugs if names == self.org_slugs.keys() else lm.assign_org_slugs(
            names)
        if org_slugs is not self.org_slugs:
            moved = {n for n, s in org_slugs.items() if self.org_slugs.get(n, s) != s}
            if moved:
                seen = set(touched_jobs)
                touched_jobs.extend(
                    i for i, p in parts.items() if p.org in moved and i not in seen
                )

        buckets = dict(self.buckets)
        dirty: set[tuple[str, str]] = set()

        def bucket(key):
            if key not in dirty:
                dirty.add(key)
                buckets[key] = dict(buckets.get(key) or {})
            return buckets[key]

        for job_id in removed + touched_jobs:
            old_part = self.parts.get(job_id)
            if old_part is not None:
                for key in self._keys(old_part, self.org_slugs):
                    bucket(key).pop(job_id, None)
        for job_id in touched_jobs:
            for key, value in self._keys(parts[job_id], org_slugs).items():
                bucket(key)[job_id] = value

        entries = dict(self.entries)
        for key in dirty:
            members = buckets[key]
            if not members:
                del buckets[key]
                entries.pop(key, None)
                continue
            entries[key] = _entry(key, members, parts)
        catalog = sorted(entries.values(), key=lambda e: (e["kind"], -(e["count"]), e["slug"]))
        index = [p.index_row for p in parts.values() if p.index_row is not None]
        return Derived(new_jobs, parts, buckets, entries, org_slugs, catalog, index)


def _entry(key: tuple[str, str], members: dict[str, tuple[str, int]],
           parts: dict[str, _Part]) -> dict[str, Any]:
    from app import landings as lm

    kind, slug = key
    count = 0
    orgs: set[str] = set()
    last = None
    label = ""
    cards: list[dict[str, Any]] = []
    for job_id in sorted(members):
        part = parts[job_id]
        label, times = members[job_id]
        count += times
        orgs.add(part.org)
        last = lm._max_seen(last, part.seen)
        cards.extend([part.card] * times)
    limits = lm.build_catalog_from_jobs.__kwdefaults__ or {}
    return {
        "kind": kind,
        "slug": slug,
        "label": label,
        "count": count,
        "org_count": len(orgs),
        "indexable": count >= limits.get("index_on", lm.INDEX_ON),
        "path": lm.path_for(kind, slug),
        "last_seen_at": last.isoformat() if last is not None else None,
        "_jobs": lm.cap_landing_jobs(
            cards, limit=limits.get("jobs_on_landing", lm.JOBS_ON_LANDING)),
    }


# --- the pass ---------------------------------------------------------------------------------


class _State(NamedTuple):
    keys: dict[str, tuple]
    jobs: dict[str, dict[str, Any]]
    facts: dict
    rules: tuple
    trigger: tuple
    derived: Derived
    swapped: Any
    # The search index generation of that swap; drop_ids leaves it as it is.
    generation: int


_lock = threading.Lock()
_ready: Optional[bool] = None
_probe_after = 0.0
_failures = 0
_resume_at = 0.0
_state: Optional[_State] = None
_last_mode = "held"
_off_logged = False
_rules_seen: Optional[str] = None


def last_mode() -> str:
    """How the latest pass ran: held, full, incremental or fallback."""
    return _last_mode


def _set_mode(mode: str) -> None:
    global _last_mode
    _last_mode = mode


def _forget_state() -> None:
    global _state
    with _lock:
        _state = None


def _standard_loaders() -> bool:
    """The change-only path stands in for the two standard loaders, so it runs only while
    those are the loaders the pass would call."""
    from app import landings, title_facts_cache

    facts, load = title_facts_cache.rebuild_sync, landings.load_open_landing_jobs
    return (
        getattr(facts, "__module__", None) == "app.title_facts_cache"
        and getattr(facts, "__name__", None) == "rebuild_sync"
        and getattr(load, "__module__", None) == "app.landings"
        and getattr(load, "__name__", None) == "load_open_landing_jobs"
    )


def prepare() -> Optional["ChangePass"]:
    """A change-only pass when jobs.content_digest exists; None while it is held."""
    global _ready, _probe_after
    from app.db_config import db_config

    if not _standard_loaders():
        return None
    if _ready is None:
        if _now() < _probe_after:
            _set_mode("held")
            return None
        try:
            found = _probe_digest()
        except Exception as exc:
            _probe_after = _now() + PROBE_RETRY_S
            if db_config.get_connection_params():
                logger.warning(
                    "[catalogue_incremental] could not look for jobs.content_digest (%s);"
                    " full pass", type(exc).__name__)
            _set_mode("held")
            return None
        _ready = bool(found)
        if not _ready:
            logger.info(
                "[catalogue_incremental] no jobs.content_digest column (the R-3 migration is"
                " held); every catalogue pass is a full one")
    if not _ready:
        _set_mode("held")
        return None
    if _now() < _resume_at:
        _set_mode("fallback")
        return None
    return ChangePass()


def _rules_key() -> tuple:
    from app import landings as lm
    from app import public_search_index as psi
    from app import title_facts_cache as tfc
    from contracts import open_job
    from contracts.roster import ROSTER_TITLE_RE

    return (
        tfc._rules_version(),
        open_job.OPEN_JOBS_SQL,
        ROSTER_TITLE_RE.pattern,
        tfc.OPEN_JOBS_SQL,
        lm.INDEX_ON,
        lm.JOBS_ON_LANDING,
        tuple(lm.HUBS),
        tuple(sorted(lm.HUB_LABELS.items())),
        tuple(lm._LIST_FIELDS),
        tuple(lm.ROLE_LABELS),
        tuple(sorted(lm.US_STATE_LABELS.items())),
        repr(lm.BROWSE_SECTORS),
        repr(lm.FUNCTIONS),
        tuple(id(f) for f in (
            lm.hub_membership, psi.hub_membership, psi.resolve_iso, psi.enrich_index_row,
            lm.is_us_domestic_nonprofit, lm.organisation_ein_verified, tfc.facts_of,
            lm.assign_org_slugs, lm.cap_landing_jobs, psi.haystack_tokens,
        )),
    )


def _fallback_reason(state: Optional[_State], rules: tuple, trigger: tuple) -> Optional[str]:
    from app import catalogue_rebuild as rebuild
    from app import landings, public_search_index
    from app import title_facts_cache as tfc

    if state is None:
        return "no earlier pass to build on"
    if rules[0] is None:
        return "facts rules version unknown"
    if rules != state.rules:
        return "rules changed"
    if trigger != state.trigger:
        return "digest trigger changed"
    with tfc._lock:
        if tfc._cache is not state.facts:
            return "title facts replaced outside the pass"
    with rebuild._fp_lock:
        swapped = rebuild._swapped
    if swapped is None or swapped is not state.swapped:
        return "last swap not recorded"
    # drop_ids only removes served rows; the baseline still holds the database's jobs, and
    # R-1 swaps and calls the hook because the index version moved.
    with public_search_index._cv:
        if (not public_search_index._built
                or public_search_index._published_generation != state.generation):
            return "search index rebuilt outside the pass"
    with landings._lock:
        if landings._catalog is not swapped.catalog:
            return "landings replaced outside the pass"
    return None


def _finish_row(row: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    """The row as landings.load_open_landing_jobs returns it."""
    from app import landings

    row["ein_verified"] = landings.organisation_ein_verified(
        row.get("ein"), row.get("excluded_reason"))
    row["facts"] = dict(facts)
    return row


class ChangePass:
    def __init__(self) -> None:
        self.jobs: list[dict[str, Any]] = []
        self.mode = "full"
        self.changed: list[str] = []
        self.removed: list[str] = []
        self._keys: dict[str, tuple] = {}
        self._by_id: dict[str, dict[str, Any]] = {}
        self._facts: dict = {}
        self._rules: tuple = ()
        self._trigger: tuple = ()
        self._base: Optional[Derived] = None
        self._derived: Optional[Derived] = None

    def load(self) -> bool:
        """Fill title facts and ``jobs``. False when the trigger cannot be trusted."""
        global _off_logged, _rules_seen, _failures
        from app import title_facts_cache as tfc

        started = time.monotonic()
        with _lock:
            state = _state
        with _snapshot() as snap:
            trigger = snap.trigger_identity()
            if trigger is None:
                _forget_state()
                if not _off_logged:
                    _off_logged = True
                    logger.warning(
                        "[catalogue_incremental] the jobs.content_digest trigger is missing or"
                        " not the expected one; full passes")
                _set_mode("held")
                return False
            _off_logged = False
            rules = _rules_key()
            reason = _fallback_reason(state, rules, trigger)
            open_ids = snap.open_ids()
            current = snap.digest_rows()
            if set(open_ids) != current.keys() or len(open_ids) != len(current):
                raise RuntimeError("open ids and digests disagree")
            if any(not row.digest for row in current.values()):
                raise RuntimeError("an open job has no digest")

            with tfc._lock:
                prev_facts, prev_digests = tfc._cache, tfc._digests
            facts: dict[str, dict[str, Any]] = {}
            digests: dict[str, str] = {}
            by_id: dict[str, dict[str, Any]] = {}
            facts_read = 0
            if reason is None and state is not None:
                self.mode = "incremental"
                self.changed = select_changed_ids(state.keys, current)
                self.removed = select_removed_ids(state.keys, open_ids)
                changed = set(self.changed)
                for job_id, row in current.items():
                    if job_id in changed:
                        continue
                    facts[job_id] = prev_facts[job_id]
                    digests[job_id] = prev_digests[job_id]
                    old = state.jobs[job_id]
                    by_id[job_id] = (
                        old if old.get("last_seen_at") == row.last_seen_at
                        else {**old, "last_seen_at": row.last_seen_at}
                    )
                if self.changed:
                    for row in snap.facts_rows(self.changed):
                        facts_read += 1
                        job_id = str(row["id"])
                        if job_id in prev_facts and prev_digests.get(job_id) == row["digest"]:
                            facts[job_id] = prev_facts[job_id]
                        else:
                            facts[job_id] = tfc._facts_from_open_row(row)
                        digests[job_id] = row["digest"]
                    for row in snap.landing_rows(self.changed):
                        job_id = str(row["id"])
                        by_id[job_id] = _finish_row(row, facts[job_id])
                self._base = state.derived
            else:
                self.mode = "full"
                if _rules_seen is not None and _rules_seen != rules[0]:
                    prev_facts, prev_digests = {}, {}
                elif not prev_digests:
                    try:
                        loaded = tfc._load_snapshot()
                    except Exception:
                        logger.exception("[title_facts] loading saved facts failed; full rebuild")
                        loaded = None
                    if loaded is not None:
                        prev_facts, prev_digests = loaded
                        with tfc._persist_lock:
                            tfc._persisted_digests = prev_digests
                fetch: Optional[list[str]] = None
                if prev_facts and prev_digests:
                    now = snap.facts_digests()
                    keep, fetch = tfc._plan_incremental(prev_facts, prev_digests, now)
                    for job_id in keep:
                        facts[job_id] = prev_facts[job_id]
                        digests[job_id] = now[job_id]
                if fetch is None or fetch:
                    for row in snap.facts_rows(fetch):
                        facts_read += 1
                        job_id = str(row["id"])
                        facts[job_id] = tfc._facts_from_open_row(row)
                        digests[job_id] = row["digest"]
                for row in snap.landing_rows(None):
                    job_id = str(row["id"])
                    by_id[job_id] = _finish_row(row, facts[job_id])
            if by_id.keys() != current.keys() or facts.keys() != current.keys():
                raise RuntimeError("loaded jobs and open ids disagree")

        with tfc._lock:
            tfc._cache = facts
            tfc._digests = digests
        _rules_seen = rules[0]
        tfc._persist_after_rebuild(facts, digests)

        self._by_id = by_id
        self._keys = {i: row.key() for i, row in current.items()}
        self._facts = facts
        self._rules, self._trigger = rules, trigger
        self.jobs = [by_id[i] for i in sorted(by_id)]
        _failures = 0
        _set_mode(self.mode)
        if self.mode == "incremental":
            logger.info(
                "[catalogue_incremental] %s changed and %s removed of %s open jobs"
                " (%s facts rows read) in %.1fs",
                len(self.changed), len(self.removed), len(self.jobs), facts_read,
                time.monotonic() - started)
        else:
            logger.info(
                "[catalogue_incremental] full rebuild of %s open jobs (%s; %s facts rows read)"
                " in %.1fs",
                len(self.jobs), reason, facts_read, time.monotonic() - started)
        return True

    def _record(self, derived: Derived, recorded: Any, generation: int) -> None:
        global _state
        with _lock:
            _state = _State(self._keys, self._by_id, self._facts, self._rules, self._trigger,
                            derived, recorded, generation)

    def kept(self) -> None:
        """R-1 kept the landings and index: remember the new digests for the next pass."""
        global _state
        from app import catalogue_rebuild as rebuild
        from app import public_search_index as psi

        if self._base is not None:
            with _lock:
                if _state is not None and self._base is _state.derived:
                    _state = _state._replace(keys=self._keys, jobs=self._by_id,
                                             facts=self._facts)
            return
        # A full load whose catalogue R-1 kept: memory has the same content and may lag only
        # in last_seen_at, so this load becomes the baseline for the next pass.
        with rebuild._fp_lock:
            recorded = rebuild._swapped
        with psi._cv:
            generation = psi._published_generation
            same = recorded is not None and psi._index_version == recorded.index_version
        if not same:
            _forget_state()
            return
        try:
            derived = Derived.build(self.jobs)
        except Exception:
            logger.exception("[catalogue_incremental] could not record the kept catalogue")
            _forget_state()
            return
        self._record(derived, recorded, generation)

    def build(self) -> Optional[Derived]:
        """The landings and index for ``jobs``; None when they must be built the full way."""
        try:
            base = self._base
            self._derived = base.update(self.jobs) if base is not None else Derived.build(
                self.jobs)
        except Exception:
            logger.exception(
                "[catalogue_incremental] change-only build failed; building in full")
            self._derived = None
            self.mode = "fallback"
            _set_mode("fallback")
            _forget_state()
        return self._derived

    def swapped(self, generation: int) -> None:
        """Record this pass's build once it was published under ``generation``.

        The served index may lack ids dropped during the load; the baseline keeps the
        database's jobs, which the next swap publishes again if they are still open.
        """
        from app import catalogue_rebuild as rebuild
        from app import public_search_index as psi

        derived = self._derived
        with rebuild._fp_lock:
            recorded = rebuild._swapped
        if derived is None or recorded is None or recorded.catalog is not derived.catalog:
            _forget_state()
            return
        with psi._cv:
            published = psi._published_generation == generation
        if not published:
            _forget_state()
            return
        self._record(derived, recorded, generation)


def failed() -> None:
    """The change-only load failed: this pass and the next are full."""
    global _failures, _resume_at
    _forget_state()
    _set_mode("fallback")
    _failures += 1
    if _failures >= FAILURES_BEFORE_BACKOFF:
        _resume_at = _now() + FAILURE_BACKOFF_S
        logger.warning(
            "[catalogue_incremental] %s failed loads in a row; staying on the full pass for"
            " %.0f minutes", _failures, FAILURE_BACKOFF_S / 60)


def reset_for_tests() -> None:
    global _ready, _state, _last_mode, _off_logged, _rules_seen
    global _probe_after, _failures, _resume_at
    with _lock:
        _state = None
    _ready = None
    _probe_after = 0.0
    _failures = 0
    _resume_at = 0.0
    _last_mode = "held"
    _off_logged = False
    _rules_seen = None
