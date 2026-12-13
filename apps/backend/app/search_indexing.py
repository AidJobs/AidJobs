"""Notify search engines of new and closed job URLs (UX-24 PR 2).

IndexNow (Bing and others) and Google's Indexing API. Fire-and-forget after a
successful crawl finish or daily pass; never blocks or fails a crawl. Feature
stays off when the matching env vars are unset.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from datetime import date, datetime, timezone
from typing import Any, Iterable, Optional, Sequence
from urllib.parse import urlparse

import httpx

from app.job_url import absolute_job_url, public_site_url

logger = logging.getLogger(__name__)

GOOGLE_SCOPE = "https://www.googleapis.com/auth/indexing"
GOOGLE_PUBLISH_URL = "https://indexing.googleapis.com/v3/urlNotifications:publish"
INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"
GOOGLE_DAILY_PUBLISH_CAP = 200
INDEXNOW_BATCH = 100

_lock = threading.Lock()
_notify_busy = False
_notify_pending: list[tuple[list[str], list[str]]] = []
_google_day: Optional[date] = None
_google_used = 0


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


def _load_job_rows(job_ids: Sequence[str]) -> list[dict[str, Any]]:
    if not job_ids:
        return []
    import psycopg2
    from psycopg2.extras import RealDictCursor

    from app.db_config import db_config

    conn_params = db_config.get_connection_params()
    if not conn_params:
        logger.warning("[search_indexing] no database connection params; skipping notify")
        return []
    conn = psycopg2.connect(**conn_params, connect_timeout=5)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id::text AS id, title, posted_on
                FROM jobs
                WHERE id = ANY(%s::uuid[])
                """,
                (list(job_ids),),
            )
            return [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()


def _urls_for_update(rows: Iterable[dict[str, Any]]) -> list[str]:
    urls: list[str] = []
    for row in rows:
        if row.get("posted_on") is None:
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


def _google_day_budget() -> int:
    global _google_day, _google_used
    today = datetime.now(timezone.utc).date()
    with _lock:
        if _google_day != today:
            _google_day = today
            _google_used = 0
        return max(0, GOOGLE_DAILY_PUBLISH_CAP - _google_used)


def _consume_google_budget(n: int) -> None:
    global _google_used
    with _lock:
        _google_used += max(0, n)


def _b64url(data: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _rsa_sha256_sign(private_key_pem: str, message: bytes) -> bytes:
    """Sign with OpenSSL (available on the server); avoids adding google-auth to the lock.

    The PEM is written mode 0600 and overwritten before unlink so a crash leaves less residue.
    """
    import os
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


def _google_access_token(info: dict[str, Any]) -> Optional[str]:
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
        token = (response.json() or {}).get("access_token")
        return token if isinstance(token, str) and token else None
    except Exception:
        logger.exception("[search_indexing] Google credentials refresh failed")
        return None


def _publish_google(urls: Sequence[str], notification_type: str) -> None:
    if not urls:
        return
    info = _google_credentials_info()
    if not info:
        return
    budget = _google_day_budget()
    if budget <= 0:
        logger.warning(
            "[search_indexing] Google daily publish quota reached; deferring %d %s",
            len(urls),
            notification_type,
        )
        return
    batch = list(urls)[:budget]
    token = _google_access_token(info)
    if not token:
        return
    sent = 0
    try:
        with httpx.Client(timeout=20.0) as client:
            for url in batch:
                response = client.post(
                    GOOGLE_PUBLISH_URL,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    json={"url": url, "type": notification_type},
                )
                if response.status_code in (200, 201):
                    sent += 1
                    continue
                body = (response.text or "")[:200]
                if response.status_code in (403, 429) or "quota" in body.lower():
                    logger.warning(
                        "[search_indexing] Google quota/rate response %s; stopping for today",
                        response.status_code,
                    )
                    _consume_google_budget(GOOGLE_DAILY_PUBLISH_CAP)
                    break
                logger.warning(
                    "[search_indexing] Google publish %s failed: HTTP %s %s",
                    notification_type,
                    response.status_code,
                    body,
                )
    except Exception:
        logger.exception("[search_indexing] Google publish request failed")
    finally:
        _consume_google_budget(sent)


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
    if not indexing_configured():
        return
    updated_ids = [str(x) for x in updated_ids if x]
    deleted_ids = [str(x) for x in deleted_ids if x]
    if not updated_ids and not deleted_ids:
        return
    try:
        update_rows = _load_job_rows(updated_ids)
        delete_rows = _load_job_rows(deleted_ids)
        update_urls = _urls_for_update(update_rows)
        delete_urls = _urls_for_delete(delete_rows)
        if update_urls:
            _submit_indexnow(update_urls)
            _publish_google(update_urls, "URL_UPDATED")
        if delete_urls:
            _submit_indexnow(delete_urls)
            _publish_google(delete_urls, "URL_DELETED")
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
    if not succeeded or not indexing_configured():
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
                notify_job_url_changes(
                    updated_ids=pending_updated, deleted_ids=pending_deleted
                )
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
