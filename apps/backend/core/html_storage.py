"""
HTML Storage Module
Stores raw HTML content on local disk for debugging and re-extraction.

The files go under HTML_STORAGE_PATH (default "raw-html", relative to the backend folder). The
cloud-storage option this module once had was never used in production and has been removed.
"""

import os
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

    def _generate_path(self, url: str, source_id: Optional[str] = None) -> str:
        """
        Generate a storage path for a URL.

        Args:
            url: The URL to store
            source_id: Optional source ID for organization

        Returns:
            Storage path (relative to base)
        """
        # Parse URL to get domain
        parsed = urlparse(url)
        domain = parsed.netloc.replace('.', '_').replace(':', '_')

        # Generate filename from URL hash
        url_hash = hashlib.md5(url.encode()).hexdigest()[:12]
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
