import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_jobs (
    id          TEXT PRIMARY KEY,
    title       TEXT,
    company     TEXT,
    location    TEXT,
    url         TEXT,
    source      TEXT,
    posted_at   TEXT,
    seen_at     REAL NOT NULL
);
"""


class JobDB:
    def __init__(self, db_path: str = "data/jobs.db"):
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self.db_path = db_path
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def is_new(self, job_id: str) -> bool:
        with self._conn() as conn:
            row = conn.execute("SELECT 1 FROM seen_jobs WHERE id=?", (job_id,)).fetchone()
            return row is None

    def mark_seen(self, jobs: list[dict]):
        now = datetime.now(timezone.utc).timestamp()
        with self._conn() as conn:
            conn.executemany(
                """INSERT OR IGNORE INTO seen_jobs
                   (id, title, company, location, url, source, posted_at, seen_at)
                   VALUES (:id, :title, :company, :location, :url, :source, :posted_at, :seen_at)""",
                [{**j, "seen_at": now} for j in jobs],
            )
