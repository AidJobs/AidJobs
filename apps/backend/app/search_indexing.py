"""Notify search engines of new and closed job URLs (UX-24 PR 2; ledger W-66).

IndexNow (Bing and others) and Google's Indexing API. Fire-and-forget after a
successful crawl finish or daily pass; never blocks or fails a crawl. Feature
stays off when the matching env vars are unset.

Google's publish quota is 200 per America/Los_Angeles day (UPDATED + DELETED).
The used count and a durable queue live in a state file under AIDJOBS_DATA_DIR
(chat 1: /var/lib/aidjobs on the server). If that directory is missing or not
writable, Google notify fails closed (IndexNow still runs). No new database
table. Quota raise deferred; work within 200.

S-2: every read-modify-write of the state file holds an exclusive lock on a lock file
beside it (search_indexing_google.json.lock), so two processes (the website and, after
S-5, the crawl program) cannot lose each other's notices; each write goes to its own
temporary file, flushed to disk, then replaces the state file in one step.

S-3: only one process sends. The crawl program (AIDJOBS_PROCESS_ROLE=crawler) never does: its
changes reach the website as catalogue signals, and the website (role web, or all) sends.

S-6: URL_DELETED notices no longer wait for ever. A closed job's page already answers 404, so
Google drops it at its next visit; the notice only hastens that. A delete notice older than
DELETE_MAX_AGE (14 days) is dropped, and at most DELETE_QUEUE_CAP (600, three days of the whole
quota) are kept, the oldest dropped first. Both id lists are read over one connection, and the
access token is reused for up to TOKEN_REUSE_S (55 minutes) instead of being asked for on every
drain. The state file keeps its shape (version 1).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import tempfile
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx

from app.job_url import absolute_job_url, public_site_url

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
try:
    import msvcrt
except ImportError:  # POSIX
    msvcrt = None

logger = logging.getLogger(__name__)

GOOGLE_SCOPE = "https://www.googleapis.com/auth/indexing"
GOOGLE_PUBLISH_URL = "https://indexing.googleapis.com/v3/urlNotifications:publish"
INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"
GOOGLE_DAILY_PUBLISH_CAP = 200
INDEXNOW_BATCH = 100
PACIFIC = ZoneInfo("America/Los_Angeles")
STATE_FILENAME = "search_indexing_google.json"

# Callers (orchestrator crawl finish + daily pass) pass lifecycle expiry ids and D-7
# unread-suppress ids as deleted_ids → Google/IndexNow URL_DELETED. Do not change
# closing rules only to chase the Pacific-day Google quota (D-7 / W-69).
STATE_VERSION = 1
UPDATE_MAX_AGE = timedelta(days=7)
DELETE_MAX_AGE = timedelta(days=14)
DELETE_QUEUE_CAP = 3 * GOOGLE_DAILY_PUBLISH_CAP
# Google grants an access token for an hour (expires_in 3599). Reuse it for 55 minutes, or until
# TOKEN_EXPIRY_MARGIN_S before Google's expiry when that comes sooner.
TOKEN_REUSE_S = 55 * 60
TOKEN_EXPIRY_MARGIN_S = 60
# How long a writer waits for another process's write before skipping Google this time.
STATE_LOCK_TIMEOUT_S = 10.0
_STATE_LOCK_POLL_S = 0.02

# In-process notify state only. The event loop takes it (schedule_notify_after_finish), so it is
# never held for the state file: the file lock alone serialises its readers and writers, threads
# included (each call opens its own handle).
_lock = threading.Lock()
_notify_busy = False
_notify_pending: list[tuple[list[str], list[str]]] = []
_role_refusal_logged = False


def sends_notices_here() -> bool:
    """False in the crawler role (logged once per process): notices are sent by the website."""
    global _role_refusal_logged
    from app.db_connect import ROLE_CRAWLER, process_role

    if process_role() != ROLE_CRAWLER:
        return True
    if not _role_refusal_logged:
        _role_refusal_logged = True
        logger.warning(
            "[search_indexing] not sent: the crawler role never sends search-engine notices;"
            " the website sends them from the catalogue signals"
        )
    return False


def reset_role_log_for_tests() -> None:
    global _role_refusal_logged
    _role_refusal_logged = False

# Only worker threads take _token_lock (never the event loop), so it may be held while a token
# is requested: threads that need one at the same moment share a single request.
_token_lock = threading.Lock()
# (credentials fingerprint, access token, time.monotonic() deadline); never logged.
_token_cache: Optional[tuple[str, str, float]] = None


def _indexnow_key() -> str:
    return (os.getenv("INDEXNOW_KEY") or "").strip()


def _google_credentials_info() -> Optional[dict[str, Any]]:
    # Names include KEY so app.log_safety harvests their values for redaction.
    raw = (os.getenv("GOOGLE_INDEXING_KEY_JSON") or "").strip()
    if not raw:
        path = (os.getenv("GOOGLE_INDEXING_KEY_FILE") or "").strip()
        if not path:
            return None
        try:
            with open(path, encoding="utf-8") as fh:
                raw = fh.read()
        except OSError:
            logger.exception("[search_indexing] could not read credentials file")
            return None
    try:
        info = json.loads(raw)
    except json.JSONDecodeError:
        logger.exception("[search_indexing] GOOGLE_INDEXING_KEY_JSON is not valid JSON")
        return None
    if not isinstance(info, dict) or not info.get("client_email") or not info.get("private_key"):
        logger.error("[search_indexing] credentials JSON missing client_email or private_key")
        return None
    return info


def indexing_configured() -> bool:
    return bool(_indexnow_key() or _google_credentials_info())


def _pacific_today() -> date:
    """Google's publish quota day (midnight America/Los_Angeles). Overridable in tests."""
    return datetime.now(PACIFIC).date()


def _utc_now() -> datetime:
    """Clock for queue ages. Overridable in tests."""
    return datetime.now(timezone.utc)


def _monotonic() -> float:
    """Clock for the access token's reuse. Overridable in tests."""
    return time.monotonic()


def _data_dir() -> Optional[Path]:
    raw = (os.getenv("AIDJOBS_DATA_DIR") or "").strip()
    if not raw:
        return None
    path = Path(raw)
    try:
        if path.is_dir() and os.access(path, os.W_OK):
            return path
    except OSError:
        return None
    return None


def _state_path() -> Optional[Path]:
    base = _data_dir()
    return None if base is None else base / STATE_FILENAME


def _empty_state(day: date) -> dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "pacific_day": day.isoformat(),
        "used": 0,
        "queue": [],
    }


def _load_state(path: Path, day: date) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except FileNotFoundError:
        return _empty_state(day)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("[search_indexing] state file unreadable (%s); starting empty", exc)
        return _empty_state(day)
    if not isinstance(data, dict):
        return _empty_state(day)
    stored_day = data.get("pacific_day")
    used = data.get("used", 0)
    queue = data.get("queue") or []
    if not isinstance(queue, list):
        queue = []
    if stored_day != day.isoformat():
        # New Pacific day: keep the durable queue, reset the count.
        return {
            "version": STATE_VERSION,
            "pacific_day": day.isoformat(),
            "used": 0,
            "queue": [item for item in queue if isinstance(item, dict) and item.get("url")],
        }
    try:
        used_n = int(used)
    except (TypeError, ValueError):
        used_n = 0
    return {
        "version": STATE_VERSION,
        "pacific_day": day.isoformat(),
        "used": max(0, used_n),
        "queue": [item for item in queue if isinstance(item, dict) and item.get("url")],
    }


class StateFileBusy(Exception):
    """Another process held the state file lock for longer than the wait allowed."""


def _try_lock(fd: int) -> bool:
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        elif msvcrt is not None:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        return True
    except (BlockingIOError, PermissionError):
        return False
    except OSError as exc:
        # msvcrt reports a held lock as EDEADLOCK (36) or EACCES (13).
        if exc.errno in (13, 36):
            return False
        raise


def _unlock(fd: int) -> None:
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)
    elif msvcrt is not None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


@contextlib.contextmanager
def _state_file_lock(path: Path, timeout: Optional[float] = None):
    """Exclusive lock across processes (flock on Linux, a byte-range lock on Windows) on a
    lock file beside the state file. The lock file is never replaced or deleted, unlike the
    state file. Each call opens its own descriptor, so threads exclude each other too.
    Raises StateFileBusy after `timeout` seconds (default STATE_LOCK_TIMEOUT_S)."""
    wait = STATE_LOCK_TIMEOUT_S if timeout is None else timeout
    lock_path = path.with_name(path.name + ".lock")
    # flock needs no write access; msvcrt's byte-range lock is taken on a read-write handle.
    mode = os.O_RDONLY if fcntl is not None else os.O_RDWR
    fd = os.open(lock_path, mode | os.O_CREAT, 0o644)
    try:
        give_up = time.monotonic() + wait
        while not _try_lock(fd):
            if time.monotonic() >= give_up:
                raise StateFileBusy(f"{lock_path.name} held for over {wait:g}s")
            time.sleep(_STATE_LOCK_POLL_S)
        try:
            yield
        finally:
            _unlock(fd)
    finally:
        os.close(fd)


def _save_state(path: Path, state: dict[str, Any]) -> None:
    """Write to a temporary file of its own in the same directory, flush it to disk, then
    replace the state file with it: a reader sees the old file or the new one, never part.
    Then flush the directory (POSIX), so the replace is not lost to a power cut."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, separators=(",", ":"), ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.chmod(tmp, 0o644)  # as the file was before (mkstemp makes it 0600)
        except OSError:
            pass
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    _fsync_dir(path.parent)


def _fsync_dir(directory: Path) -> None:
    """Flush the directory so the replace itself survives a power loss. POSIX only: Windows
    cannot open a directory this way. Best effort; the new file is already complete."""
    if os.name != "posix":
        return
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _stamp(value: Any, now: datetime) -> str:
    """A queued notice's time as stored: kept when it parses, else `now` (a notice with no
    usable time then ages from the first run that reads it, instead of never)."""
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()
    if isinstance(value, str):
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            return value
        except ValueError:
            pass
    return now.isoformat()


def _parse_at(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return _utc_now()


def _merge_queue(
    queue: list[dict[str, Any]],
    *,
    update_urls: Sequence[str],
    delete_urls: Sequence[str],
    now: datetime,
) -> list[dict[str, Any]]:
    """Merge new notices. A newer notice replaces an older one for the same URL.

    Last write in this merge wins: deletes are applied first, then updates, so a
    reopen (URL_UPDATED) after an unsent URL_DELETED restores the live URL. A delete
    queued again keeps the time it was first queued, so it still ages.
    Drop stale updates older than UPDATE_MAX_AGE, deletes older than DELETE_MAX_AGE, and
    the oldest deletes beyond DELETE_QUEUE_CAP (same time: by URL).
    """
    by_url: dict[str, dict[str, Any]] = {}
    for item in queue:
        url = item.get("url")
        kind = item.get("type")
        if not url or kind not in ("URL_UPDATED", "URL_DELETED"):
            continue
        by_url[str(url)] = {
            "url": str(url),
            "type": kind,
            "at": _stamp(item.get("at"), now),
        }
    for url in delete_urls:
        queued = by_url.get(url)
        at = queued["at"] if queued and queued["type"] == "URL_DELETED" else now.isoformat()
        by_url[url] = {"url": url, "type": "URL_DELETED", "at": at}
    for url in update_urls:
        by_url[url] = {"url": url, "type": "URL_UPDATED", "at": now.isoformat()}

    update_cutoff = now - UPDATE_MAX_AGE
    delete_cutoff = now - DELETE_MAX_AGE
    drop: set[str] = set()
    deletes: list[dict[str, Any]] = []
    dropped = old_deletes = 0
    for item in by_url.values():
        at = _parse_at(item.get("at"))
        if item["type"] == "URL_UPDATED":
            if at < update_cutoff:
                dropped += 1
                drop.add(item["url"])
        elif at < delete_cutoff:
            old_deletes += 1
            drop.add(item["url"])
        else:
            deletes.append(item)
    over_cap = max(0, len(deletes) - DELETE_QUEUE_CAP)
    if over_cap:
        deletes.sort(key=lambda i: (_parse_at(i.get("at")), i["url"]))
        drop.update(i["url"] for i in deletes[:over_cap])
    if dropped:
        logger.info(
            "[search_indexing] dropped %d Google updates older than %d days (sitemap covers them)",
            dropped,
            UPDATE_MAX_AGE.days,
        )
    if old_deletes or over_cap:
        logger.info(
            "[search_indexing] dropped %d Google delete notice(s): %d older than %d days, "
            "%d oldest over the %d kept (the closed pages answer 404 anyway)",
            old_deletes + over_cap,
            old_deletes,
            DELETE_MAX_AGE.days,
            over_cap,
            DELETE_QUEUE_CAP,
        )
    return [item for item in by_url.values() if item["url"] not in drop]


def _ordered_queue(queue: list[dict[str, Any]]) -> list[dict[str, Any]]:
    deletes = [i for i in queue if i.get("type") == "URL_DELETED"]
    updates = [i for i in queue if i.get("type") == "URL_UPDATED"]
    deletes.sort(key=lambda i: _parse_at(i.get("at")))
    updates.sort(key=lambda i: _parse_at(i.get("at")), reverse=True)
    return deletes + updates


def _canonical_id(job_id: str) -> Optional[str]:
    """The form PostgreSQL gives for id::text, so rows can be matched back to either list.
    None when it is not a UUID: one such id would make the ::uuid[] cast fail both lists."""
    try:
        return str(uuid.UUID(job_id))
    except (AttributeError, TypeError, ValueError):
        return None


def _load_job_rows(
    updated_ids: Sequence[str], deleted_ids: Sequence[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Rows for both id lists, read with one query over one connection. psycopg2.connect is
    looked up at call time, so the db_connect wrapper installed at startup applies (its pool
    and its rollback on close). An id in both lists is in both results."""
    updated = {c for c in map(_canonical_id, updated_ids) if c}
    deleted = {c for c in map(_canonical_id, deleted_ids) if c}
    not_uuids = {i for i in (*updated_ids, *deleted_ids) if _canonical_id(i) is None}
    if not_uuids:
        logger.warning("[search_indexing] skipped %d job id(s) that are not UUIDs", len(not_uuids))
    job_ids = sorted(updated | deleted)
    if not job_ids:
        return [], []
    import psycopg2
    from psycopg2.extras import RealDictCursor

    from app.db_config import db_config
    from contracts.d7 import d7_columns_ready

    conn_params = db_config.get_connection_params()
    if not conn_params:
        logger.warning("[search_indexing] no database connection params; skipping notify")
        return [], []
    conn = psycopg2.connect(**conn_params, connect_timeout=5)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if d7_columns_ready(cur):
                cur.execute(
                    """
                    SELECT id::text AS id, title, posted_on, first_seen_at, created_at
                    FROM jobs
                    WHERE id = ANY(%s::uuid[])
                    """,
                    (job_ids,),
                )
            else:
                cur.execute(
                    """
                    SELECT id::text AS id, title, posted_on, created_at
                    FROM jobs
                    WHERE id = ANY(%s::uuid[])
                    """,
                    (job_ids,),
                )
            rows = [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()
    return (
        [row for row in rows if str(row.get("id")) in updated],
        [row for row in rows if str(row.get("id")) in deleted],
    )


def _urls_for_update(rows: Iterable[dict[str, Any]]) -> list[str]:
    """URL_UPDATED when the job has a date for markup (posted_on, else first_seen/created)."""
    urls: list[str] = []
    for row in rows:
        if (
            row.get("posted_on") is None
            and row.get("first_seen_at") is None
            and row.get("created_at") is None
        ):
            continue
        title = row.get("title") or ""
        job_id = row.get("id")
        if not job_id:
            continue
        urls.append(absolute_job_url(title, str(job_id)))
    return urls


def _urls_for_delete(rows: Iterable[dict[str, Any]]) -> list[str]:
    urls: list[str] = []
    for row in rows:
        title = row.get("title") or ""
        job_id = row.get("id")
        if not job_id:
            continue
        urls.append(absolute_job_url(title, str(job_id)))
    return urls


def _b64url(data: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _rsa_sha256_sign(private_key_pem: str, message: bytes) -> bytes:
    """Sign with OpenSSL (available on the server); avoids adding google-auth to the lock.

    The PEM is written mode 0600 and overwritten before unlink so a crash leaves less residue.
    """
    import subprocess
    import tempfile

    fd, path = tempfile.mkstemp(suffix=".pem", text=True)
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            pass
        with os.fdopen(fd, "w") as fh:
            fd = -1  # ownership transferred
            fh.write(private_key_pem)
            fh.flush()
            os.fsync(fh.fileno())
        proc = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", path],
            input=message,
            capture_output=True,
            check=True,
            timeout=15,
        )
        return proc.stdout
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            size = os.path.getsize(path)
            with open(path, "wb") as wipe:
                wipe.write(b"\0" * size)
                wipe.flush()
                os.fsync(wipe.fileno())
        except OSError:
            pass
        try:
            os.unlink(path)
        except OSError:
            pass


def _google_jwt_assertion(info: dict[str, Any]) -> str:
    import time

    now = int(time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claim = _b64url(
        json.dumps(
            {
                "iss": info["client_email"],
                "scope": GOOGLE_SCOPE,
                "aud": "https://oauth2.googleapis.com/token",
                "iat": now,
                "exp": now + 3600,
            },
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{claim}".encode()
    signature = _b64url(_rsa_sha256_sign(info["private_key"], signing_input))
    return f"{header}.{claim}.{signature}"


def _credentials_fingerprint(info: dict[str, Any]) -> str:
    import hashlib

    digest = hashlib.sha256()
    digest.update(str(info.get("client_email") or "").encode())
    digest.update(b"\0")
    digest.update(str(info.get("private_key") or "").encode())
    return digest.hexdigest()


def _google_access_token(info: dict[str, Any]) -> Optional[str]:
    """An access token for these credentials: the cached one while it is fresh, else a new one.
    A failed request is not cached, so the next drain asks again."""
    global _token_cache
    key = _credentials_fingerprint(info)
    with _token_lock:
        cached = _token_cache
        if cached is not None and cached[0] == key and _monotonic() < cached[2]:
            return cached[1]
        asked_at = _monotonic()
        fetched = _fetch_google_access_token(info)
        if fetched is None:
            _token_cache = None
            return None
        token, expires_in = fetched
        reuse = min(TOKEN_REUSE_S, expires_in - TOKEN_EXPIRY_MARGIN_S)
        _token_cache = (key, token, asked_at + reuse) if reuse > 0 else None
        return token


def _forget_google_access_token(token: str) -> None:
    """Google refused this token (HTTP 401): ask for a new one next time."""
    global _token_cache
    with _token_lock:
        if _token_cache is not None and _token_cache[1] == token:
            _token_cache = None


def _fetch_google_access_token(info: dict[str, Any]) -> Optional[tuple[str, int]]:
    """(access token, seconds Google says it lasts) from Google's token endpoint, or None."""
    try:
        assertion = _google_jwt_assertion(info)
        with httpx.Client(timeout=20.0) as client:
            response = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                },
            )
        if response.status_code != 200:
            logger.warning(
                "[search_indexing] Google token HTTP %s %s",
                response.status_code,
                (response.text or "")[:200],
            )
            return None
        body = response.json() or {}
        token = body.get("access_token")
        if not isinstance(token, str) or not token:
            return None
        raw_expiry = body.get("expires_in")
        try:
            expires_in = 3600 if raw_expiry is None else int(raw_expiry)
        except (TypeError, ValueError):
            expires_in = 3600
        return token, expires_in
    except Exception:
        logger.exception("[search_indexing] Google credentials refresh failed")
        return None


def _enqueue_and_drain_google(
    *,
    update_urls: Sequence[str] = (),
    delete_urls: Sequence[str] = (),
) -> None:
    """Persist notices under AIDJOBS_DATA_DIR and send within the Pacific-day quota.

    Deletes first, then newest updates. Same URL with update then delete keeps delete only.
    Updates older than seven days are dropped (sitemap covers them); deletes older than
    DELETE_MAX_AGE are dropped and at most DELETE_QUEUE_CAP are kept, the oldest dropped first.
    On local cap or Google 403/429, remaining items stay queued for the next Pacific day.
    """
    info = _google_credentials_info()
    if not info:
        return
    path = _state_path()
    if path is None:
        logger.error(
            "[search_indexing] AIDJOBS_DATA_DIR unset, missing, or not writable; "
            "Google indexing skipped (fail closed; IndexNow still sent)"
        )
        return

    day = _pacific_today()
    now = _utc_now()
    try:
        with _state_file_lock(path):
            state = _load_state(path, day)
            state["queue"] = _merge_queue(
                list(state.get("queue") or []),
                update_urls=update_urls,
                delete_urls=delete_urls,
                now=now,
            )
            try:
                _save_state(path, state)
            except OSError:
                logger.exception("[search_indexing] could not write Google state file")
                return
            budget = max(0, GOOGLE_DAILY_PUBLISH_CAP - int(state.get("used") or 0))
            ordered = _ordered_queue(list(state["queue"]))
            if budget <= 0:
                logger.warning(
                    "[search_indexing] Google Pacific-day quota full (%s); %d notice(s) queued",
                    day.isoformat(),
                    len(ordered),
                )
                return
            if not ordered:
                return
            to_send = list(ordered)
    except (StateFileBusy, OSError) as exc:
        logger.warning(
            "[search_indexing] Google state file busy or its lock unusable (%s); "
            "%d update(s) and %d delete(s) not queued for Google this time (IndexNow sent)",
            exc,
            len(update_urls),
            len(delete_urls),
        )
        return

    token = _google_access_token(info)
    if not token:
        return

    sent_keys: list[tuple[str, str]] = []
    quota_hit = False
    try:
        with httpx.Client(timeout=20.0) as client:
            for item in to_send:
                if len(sent_keys) >= budget:
                    break
                response = client.post(
                    GOOGLE_PUBLISH_URL,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    json={"url": item["url"], "type": item["type"]},
                )
                if response.status_code in (200, 201):
                    sent_keys.append((item["url"], item["type"]))
                    continue
                body = (response.text or "")[:200]
                if response.status_code in (403, 429) or (
                    response.status_code >= 400 and "quota" in body.lower()
                ):
                    logger.warning(
                        "[search_indexing] Google quota/rate response %s; "
                        "queueing remaining for next Pacific day",
                        response.status_code,
                    )
                    quota_hit = True
                    break
                if response.status_code == 401:
                    _forget_google_access_token(token)
                logger.warning(
                    "[search_indexing] Google publish %s failed: HTTP %s %s",
                    item["type"],
                    response.status_code,
                    body,
                )
                break
    except Exception:
        logger.exception("[search_indexing] Google publish request failed")

    sent_set = set(sent_keys)
    try:
        with _state_file_lock(path):
            state = _load_state(path, day)
            # Drop only what Google accepted; keep the rest (including a failed item).
            remaining = [
                item
                for item in (state.get("queue") or [])
                if (item.get("url"), item.get("type")) not in sent_set
            ]
            state["queue"] = remaining
            if quota_hit:
                state["used"] = GOOGLE_DAILY_PUBLISH_CAP
            else:
                state["used"] = min(
                    GOOGLE_DAILY_PUBLISH_CAP, int(state.get("used") or 0) + len(sent_keys)
                )
            try:
                _save_state(path, state)
            except OSError:
                logger.exception("[search_indexing] could not write Google state file")
            if sent_keys or remaining:
                logger.info(
                    "[search_indexing] Google sent=%d used=%d/%d queued=%d pacific_day=%s",
                    len(sent_keys),
                    state["used"],
                    GOOGLE_DAILY_PUBLISH_CAP,
                    len(state["queue"]),
                    day.isoformat(),
                )
    except (StateFileBusy, OSError) as exc:
        logger.warning(
            "[search_indexing] Google state file busy or its lock unusable (%s); "
            "%d sent notice(s) stay queued and may be sent again",
            exc,
            len(sent_keys),
        )


def _submit_indexnow(urls: Sequence[str]) -> None:
    key = _indexnow_key()
    if not key or not urls:
        return
    host = urlparse(public_site_url()).hostname or "www.aidjobs.co"
    key_location = f"https://{host}/{key}.txt"
    try:
        with httpx.Client(timeout=20.0) as client:
            for i in range(0, len(urls), INDEXNOW_BATCH):
                chunk = list(urls[i : i + INDEXNOW_BATCH])
                response = client.post(
                    INDEXNOW_ENDPOINT,
                    json={
                        "host": host,
                        "key": key,
                        "keyLocation": key_location,
                        "urlList": chunk,
                    },
                )
                if response.status_code not in (200, 202):
                    logger.warning(
                        "[search_indexing] IndexNow failed: HTTP %s %s",
                        response.status_code,
                        (response.text or "")[:200],
                    )
    except Exception:
        logger.exception("[search_indexing] IndexNow request failed")


def notify_job_url_changes(
    *,
    updated_ids: Sequence[str] = (),
    deleted_ids: Sequence[str] = (),
) -> None:
    """Synchronous notify for the given job ids. Safe to call from a worker thread."""
    if not indexing_configured() or not sends_notices_here():
        return
    updated_ids = [str(x) for x in updated_ids if x]
    deleted_ids = [str(x) for x in deleted_ids if x]
    if not updated_ids and not deleted_ids:
        return
    try:
        update_rows, delete_rows = _load_job_rows(updated_ids, deleted_ids)
        update_urls = _urls_for_update(update_rows)
        delete_urls = _urls_for_delete(delete_rows)
        # IndexNow: everything, every time (no Google quota).
        if update_urls:
            _submit_indexnow(update_urls)
        if delete_urls:
            _submit_indexnow(delete_urls)
        # Google: durable queue, deletes first, Pacific-day cap.
        if _google_credentials_info():
            _enqueue_and_drain_google(update_urls=update_urls, delete_urls=delete_urls)
        logger.info(
            "[search_indexing] notified updates=%d deletes=%d",
            len(update_urls),
            len(delete_urls),
        )
    except Exception:
        logger.exception("[search_indexing] notify_job_url_changes failed")


def _finish_notify_locked_state() -> Optional[tuple[list[str], list[str]]]:
    global _notify_busy
    with _lock:
        _notify_busy = False
        if not _notify_pending:
            return None
        return _notify_pending.pop(0)


def schedule_notify_after_finish(
    *,
    updated_ids: Sequence[str] = (),
    deleted_ids: Sequence[str] = (),
    succeeded: bool = True,
    loop: Optional[asyncio.AbstractEventLoop] = None,
) -> None:
    """After a successful crawl/pass commit, notify search engines (non-blocking)."""
    if not succeeded or not indexing_configured() or not sends_notices_here():
        return
    updated = [str(x) for x in updated_ids if x]
    deleted = [str(x) for x in deleted_ids if x]
    if not updated and not deleted:
        return

    global _notify_busy
    with _lock:
        if _notify_busy:
            _notify_pending.append((updated, deleted))
            return
        _notify_busy = True

    async def _run() -> None:
        pending_updated, pending_deleted = updated, deleted
        try:
            while True:
                await asyncio.to_thread(
                    notify_job_url_changes,
                    updated_ids=pending_updated,
                    deleted_ids=pending_deleted,
                )
                nxt = _finish_notify_locked_state()
                if nxt is None:
                    return
                pending_updated, pending_deleted = nxt
                with _lock:
                    global _notify_busy
                    _notify_busy = True
        except Exception:
            logger.exception("[search_indexing] scheduled notify task failed")
            _finish_notify_locked_state()

    if loop is not None:
        try:
            loop.call_soon_threadsafe(lambda: loop.create_task(_run()))
        except RuntimeError:
            logger.warning("[search_indexing] notify skipped; the event loop is closed")
            _finish_notify_locked_state()
        return
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        try:
            pending_updated, pending_deleted = updated, deleted
            while True:
                notify_job_url_changes(updated_ids=pending_updated, deleted_ids=pending_deleted)
                nxt = _finish_notify_locked_state()
                if nxt is None:
                    return
                pending_updated, pending_deleted = nxt
                with _lock:
                    _notify_busy = True
        except Exception:
            logger.exception("[search_indexing] inline notify failed")
            _finish_notify_locked_state()
        return
    running.create_task(_run())
