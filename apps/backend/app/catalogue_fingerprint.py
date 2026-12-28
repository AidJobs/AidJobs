"""Catalogue fingerprint (R-1): has anything the website shows changed since the last pass?

The fingerprint is a SHA-256 over every open job the catalogue pass loaded
(``landings.load_open_landing_jobs``), sorted by id: each row's every field, the
attached title facts included, except ``EXCLUDED_FIELDS``. Every other field the
pass loads is an input of something served: a card field, a landing's membership
(hubs, states, sectors), the ``ein_verified`` badge, or the facts. Covering the
whole row rather than a list of card fields means a column added to the load later
is fingerprinted without anyone remembering to add it here.

Excluded:

* ``last_seen_at``: rewritten on every crawl sighting of a job that did not change.
  Cached pages already drop it (the website's ``omitCachedLastSeenAt``), and the
  pass that only re-observed jobs never called the website hook. A skipped pass
  therefore keeps the previous ``last_seen_at`` values in memory; the catalogue pass
  swaps anyway once its last swap is ``catalogue_rebuild.REFRESH_UNCHANGED_AFTER_S``
  old, so they are never more than that stale.

The facts are fingerprinted as computed, not by the title-facts input digest: a
facts-rules change alters the facts of unchanged rows, and a description edit that
leaves the facts alone changes nothing the catalogue serves.

The fingerprint the website was last told about (a revalidate hook answered 2xx) is
saved to ``$AIDJOBS_DATA_DIR/catalogue_fingerprint.json`` under the deployed commit
(``AIDJOBS_GIT_SHA``), so a restart of the same commit with unchanged data does not
call the hook. A new deploy can change what the same rows serve, so another commit,
a missing or unreadable file, or no ``AIDJOBS_GIT_SHA`` counts as changed.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

logger = logging.getLogger(__name__)

EXCLUDED_FIELDS = frozenset({"last_seen_at"})
# Bump when the fingerprint's definition changes (the deployed commit changes too).
FINGERPRINT_VERSION = 1

FILENAME = "catalogue_fingerprint.json"
FILE_SCHEMA = 1
# The file holds one short record; anything larger is not ours.
MAX_FILE_BYTES = 4096

_unavailable_logged = False


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=repr)
    return f"{type(value).__name__}:{value}"


def _row_bytes(row: dict[str, Any]) -> bytes:
    kept = {k: v for k, v in row.items() if k not in EXCLUDED_FIELDS}
    return json.dumps(
        kept, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=_json_default
    ).encode("utf-8")


def catalogue_fingerprint(jobs: Iterable[dict[str, Any]]) -> str:
    """Hex SHA-256 of the open jobs, independent of their order."""
    digest = hashlib.sha256(f"catalogue-fingerprint/{FINGERPRINT_VERSION}\n".encode())
    for row in sorted(jobs, key=lambda r: str(r.get("id") or "")):
        digest.update(_row_bytes(row))
        digest.update(b"\n")
    return digest.hexdigest()


def short(fingerprint: Optional[str]) -> str:
    return (fingerprint or "none")[:12]


def _version() -> Optional[str]:
    sha = (os.environ.get("AIDJOBS_GIT_SHA") or "").strip()
    return f"{FINGERPRINT_VERSION}:{sha}" if sha else None


def _path() -> Optional[Path]:
    from app.search_indexing import _data_dir

    base = _data_dir()
    return None if base is None else base / FILENAME


def _unavailable(why: str) -> None:
    global _unavailable_logged
    if not _unavailable_logged:
        _unavailable_logged = True
        logger.info(
            "[catalogue_fingerprint] %s; the website fingerprint is not kept across restarts"
            " (every startup pass calls the revalidate hook)",
            why,
        )


def load_notified() -> Optional[str]:
    """The fingerprint the website was last told about by this deployed commit, or None."""
    path = _path()
    if path is None:
        _unavailable("AIDJOBS_DATA_DIR unset or not writable")
        return None
    version = _version()
    if version is None:
        _unavailable("AIDJOBS_GIT_SHA unset")
        return None
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_FILE_BYTES + 1)
    except FileNotFoundError:
        logger.info("[catalogue_fingerprint] no saved website fingerprint at %s yet", path)
        return None
    except OSError as exc:
        logger.warning(
            "[catalogue_fingerprint] saved website fingerprint unreadable (%s)", type(exc).__name__
        )
        return None
    try:
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError("too large")
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        logger.warning(
            "[catalogue_fingerprint] saved website fingerprint unreadable (%s)", type(exc).__name__
        )
        return None
    schema = data.get("schema") if isinstance(data, dict) else None
    notified = data.get("notified") if isinstance(data, dict) else None
    # type() rather than isinstance(): True == 1, so a boolean must not pass.
    if type(schema) is not int or schema != FILE_SCHEMA or not isinstance(notified, str):
        logger.warning(
            "[catalogue_fingerprint] saved website fingerprint ignored (unexpected layout)"
        )
        return None
    if data.get("version") != version:
        logger.info(
            "[catalogue_fingerprint] saved website fingerprint ignored (another deploy or"
            " fingerprint version)"
        )
        return None
    return notified


def save_notified(fingerprint: str) -> bool:
    """Atomically record the fingerprint the website now has. Never raises."""
    path = _path()
    version = _version()
    if path is None or version is None:
        return False
    record = {
        "schema": FILE_SCHEMA,
        "version": version,
        "notified": fingerprint,
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    tmp_name: Optional[str] = None
    try:
        fd, tmp_name = tempfile.mkstemp(prefix=f".{FILENAME}.", suffix=".tmp", dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(record, fh, separators=(",", ":"))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
        tmp_name = None
    except Exception as exc:
        logger.warning(
            "[catalogue_fingerprint] could not save the website fingerprint (%s); the next"
            " startup pass calls the revalidate hook",
            type(exc).__name__,
        )
        return False
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
    return True


def reset_for_tests() -> None:
    global _unavailable_logged
    _unavailable_logged = False
