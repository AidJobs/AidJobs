"""
HTML Storage Module
Stores raw HTML content on local disk for debugging and re-extraction.

The files go under HTML_STORAGE_PATH (default "raw-html", relative to the backend folder). The
cloud-storage option this module once had was never used in production and has been removed.

A listing page is stored again only when its listing changed (C-5): beside the copies of a page,
a small note records the listing ids fingerprint of the last stored copy (remember_listing), and
listing_unchanged compares a new crawl's fingerprint with it.
"""

import os
import json
import logging
from typing import Optional
from pathlib import Path
from datetime import datetime
import hashlib
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


class HTMLStorage:
    """Filesystem storage for raw HTML content"""

    def __init__(self, storage_type: str = "filesystem", storage_path: Optional[str] = None):
        """
        Initialize HTML storage.

        Args:
            storage_type: only "filesystem" exists; any other value is ignored with a warning.
            storage_path: the base directory.
        """
        if (storage_type or "filesystem").lower() != "filesystem":
            logger.warning(
                "HTML storage type %r is not supported; using the filesystem", storage_type
            )
        self.storage_type = "filesystem"
        self.storage_path = storage_path or "raw-html"
        self.base_path = Path(self.storage_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"HTML storage initialized: filesystem at {self.base_path}")

    @staticmethod
    def _url_parts(url: str) -> tuple:
        """(domain folder name, 12-character URL hash)"""
        domain = urlparse(url).netloc.replace('.', '_').replace(':', '_')
        return domain, hashlib.md5(url.encode()).hexdigest()[:12]

    def _generate_path(self, url: str, source_id: Optional[str] = None) -> str:
        """
        Generate a storage path for a URL.

        Args:
            url: The URL to store
            source_id: Optional source ID for organization

        Returns:
            Storage path (relative to base)
        """
        domain, url_hash = self._url_parts(url)
        timestamp = datetime.utcnow().strftime("%Y%m%d")

        # Create path: domain/YYYYMMDD/hash.html
        if source_id:
            path = f"{domain}/{source_id}/{timestamp}/{url_hash}.html"
        else:
            path = f"{domain}/{timestamp}/{url_hash}.html"

        return path

    def store(self, url: str, html_content: str, source_id: Optional[str] = None) -> Optional[str]:
        """
        Store HTML content.

        Args:
            url: The URL that was fetched
            html_content: The HTML content to store
            source_id: Optional source ID for organization

        Returns:
            Storage path if successful, None otherwise
        """
        try:
            storage_path = self._generate_path(url, source_id)
            file_path = self.base_path / storage_path
            file_path.parent.mkdir(parents=True, exist_ok=True)

            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(html_content)

            logger.debug(f"Stored HTML to filesystem: {file_path}")
            return str(storage_path)

        except Exception as e:
            logger.error(f"Error storing HTML: {e}")
            return None

    def _listing_record(self, url: str, source_id: Optional[str]) -> Path:
        """The note of which listing the last stored copy of this page holds (C-5)."""
        domain, url_hash = self._url_parts(url)
        return self.base_path / domain / (source_id or "") / f"{url_hash}.listing.json"

    def remember_listing(
        self, url: str, source_id: Optional[str], listing_ids_hash: str, storage_path: str
    ) -> None:
        """
        Note that the copy just stored at storage_path holds the listing with this ids
        fingerprint. The note carries the file's size and modified time, so a later copy
        written over it without a note makes the note stale. Never raises.
        """
        try:
            stat = (self.base_path / storage_path).stat()
            record = self._listing_record(url, source_id)
            temporary = record.with_name(record.name + ".tmp")
            temporary.write_text(json.dumps({
                "listing_ids_hash": listing_ids_hash,
                "storage_path": storage_path,
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
            }), encoding="utf-8")
            os.replace(temporary, record)
        except Exception as e:
            logger.warning(f"Stored listing not noted: {e}")

    def listing_unchanged(
        self, url: str, source_id: Optional[str], listing_ids_hash: Optional[str]
    ) -> bool:
        """
        True only when the last stored copy of this page is still on disk, unchanged, and holds
        a listing with this ids fingerprint. Anything unknown is False. Never raises.
        """
        if not listing_ids_hash:
            return False
        try:
            note = json.loads(self._listing_record(url, source_id).read_text(encoding="utf-8"))
            if note.get("listing_ids_hash") != listing_ids_hash:
                return False
            stat = (self.base_path / str(note["storage_path"])).stat()
            return stat.st_size == note["size"] and stat.st_mtime_ns == note["mtime_ns"]
        except Exception:
            return False

    def retrieve(self, storage_path: str) -> Optional[str]:
        """
        Retrieve HTML content from storage.

        Args:
            storage_path: The storage path returned by store()

        Returns:
            HTML content if found, None otherwise
        """
        try:
            file_path = self.base_path / storage_path
            if file_path.exists():
                with open(file_path, 'r', encoding='utf-8') as f:
                    return f.read()
            logger.warning(f"HTML file not found: {file_path}")
            return None

        except Exception as e:
            logger.error(f"Error retrieving HTML: {e}")
            return None

    def delete(self, storage_path: str) -> bool:
        """
        Delete HTML content from storage.

        Args:
            storage_path: The storage path to delete

        Returns:
            True if deleted, False otherwise
        """
        try:
            file_path = self.base_path / storage_path
            if file_path.exists():
                file_path.unlink()
                logger.debug(f"Deleted HTML from filesystem: {file_path}")
                return True
            return False

        except Exception as e:
            logger.error(f"Error deleting HTML: {e}")
            return False


# Global instance (lazy initialization)
_html_storage: Optional[HTMLStorage] = None


def get_html_storage() -> HTMLStorage:
    """Get or create the global HTML storage instance"""
    global _html_storage

    if _html_storage is None:
        storage_type = os.getenv("HTML_STORAGE_TYPE", "filesystem").lower()
        storage_path = os.getenv("HTML_STORAGE_PATH", "raw-html")
        _html_storage = HTMLStorage(storage_type=storage_type, storage_path=storage_path)

    return _html_storage
