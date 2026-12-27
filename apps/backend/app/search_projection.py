"""Commit step for the crawler's job writes. This module does not write jobs itself."""


def commit_and_schedule(conn, recorded, loop=None) -> None:
    """Commit the job writes.

    The name and the unused recorded and loop arguments stay because
    crawler_v2/simple_crawler.py calls it this way.
    """
    conn.commit()
