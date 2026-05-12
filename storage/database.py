import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS mentions (
    id              TEXT PRIMARY KEY,   -- Reddit post/comment id
    type            TEXT NOT NULL,      -- 'post' or 'comment'
    subreddit       TEXT NOT NULL,
    author          TEXT,
    title           TEXT,
    body            TEXT,
    url             TEXT,
    score           INTEGER,
    upvote_ratio    REAL,
    num_comments    INTEGER,
    created_utc     REAL NOT NULL,
    features        TEXT NOT NULL,      -- JSON array of feature names
    sentiment_compound  REAL,
    sentiment_positive  REAL,
    sentiment_negative  REAL,
    sentiment_neutral   REAL,
    sentiment_label     TEXT,
    is_question         INTEGER,        -- 0/1
    recurring_signals   TEXT,           -- JSON array
    scraped_at          REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS scrape_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  REAL NOT NULL,
    finished_at REAL,
    items_found INTEGER,
    error       TEXT
);

CREATE INDEX IF NOT EXISTS idx_mentions_created ON mentions(created_utc);
CREATE INDEX IF NOT EXISTS idx_mentions_feature ON mentions(features);
CREATE INDEX IF NOT EXISTS idx_mentions_sentiment ON mentions(sentiment_label);
"""


class Database:
    def __init__(self, db_path: str):
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self.db_path = db_path
        self._init_schema()

    # ------------------------------------------------------------------
    # Context manager / connection
    # ------------------------------------------------------------------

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

    def _init_schema(self):
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------

    def upsert_mentions(self, items: list[dict]) -> int:
        """Insert or ignore already-seen items. Returns count of new rows."""
        if not items:
            return 0
        now = datetime.now(timezone.utc).timestamp()
        rows = [_item_to_row(i, now) for i in items]
        sql = """
            INSERT OR IGNORE INTO mentions
            (id, type, subreddit, author, title, body, url, score, upvote_ratio,
             num_comments, created_utc, features, sentiment_compound, sentiment_positive,
             sentiment_negative, sentiment_neutral, sentiment_label, is_question,
             recurring_signals, scraped_at)
            VALUES
            (:id, :type, :subreddit, :author, :title, :body, :url, :score, :upvote_ratio,
             :num_comments, :created_utc, :features, :sentiment_compound, :sentiment_positive,
             :sentiment_negative, :sentiment_neutral, :sentiment_label, :is_question,
             :recurring_signals, :scraped_at)
        """
        with self._conn() as conn:
            cursor = conn.executemany(sql, rows)
            return cursor.rowcount

    def record_run_start(self) -> int:
        now = datetime.now(timezone.utc).timestamp()
        with self._conn() as conn:
            cursor = conn.execute("INSERT INTO scrape_runs (started_at) VALUES (?)", (now,))
            return cursor.lastrowid

    def record_run_finish(self, run_id: int, items_found: int, error: str | None = None):
        now = datetime.now(timezone.utc).timestamp()
        with self._conn() as conn:
            conn.execute(
                "UPDATE scrape_runs SET finished_at=?, items_found=?, error=? WHERE id=?",
                (now, items_found, error, run_id),
            )

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    def latest_scraped_utc(self) -> float | None:
        """Return the most recent created_utc stored, or None."""
        with self._conn() as conn:
            row = conn.execute("SELECT MAX(created_utc) AS ts FROM mentions").fetchone()
            return row["ts"] if row and row["ts"] else None

    def get_mentions(
        self,
        feature: str | None = None,
        since_utc: float | None = None,
        limit: int = 500,
    ) -> list[dict]:
        conditions, params = [], []
        if feature:
            conditions.append("json_each.value = ?")
            params.append(feature)
        if since_utc:
            conditions.append("m.created_utc >= ?")
            params.append(since_utc)

        if feature:
            from_clause = "FROM mentions m, json_each(m.features)"
        else:
            from_clause = "FROM mentions m"

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        sql = f"""
            SELECT m.*
            {from_clause}
            {where}
            ORDER BY m.created_utc DESC
            LIMIT ?
        """
        params.append(limit)
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def get_feature_summary(self, since_utc: float | None = None) -> list[dict]:
        """Return per-feature aggregate statistics."""
        conditions, params = [], []
        if since_utc:
            conditions.append("m.created_utc >= ?")
            params.append(since_utc)
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        sql = f"""
            SELECT
                je.value                                    AS feature,
                COUNT(DISTINCT m.id)                        AS mention_count,
                SUM(CASE WHEN m.type='post' THEN 1 ELSE 0 END)      AS post_count,
                SUM(CASE WHEN m.type='comment' THEN 1 ELSE 0 END)   AS comment_count,
                SUM(m.score)                                AS total_upvotes,
                ROUND(AVG(m.score), 1)                      AS avg_upvotes,
                ROUND(AVG(m.sentiment_compound), 4)         AS avg_sentiment,
                SUM(CASE WHEN m.sentiment_label='positive' THEN 1 ELSE 0 END) AS positive_count,
                SUM(CASE WHEN m.sentiment_label='negative' THEN 1 ELSE 0 END) AS negative_count,
                SUM(CASE WHEN m.sentiment_label='neutral'  THEN 1 ELSE 0 END) AS neutral_count,
                SUM(CASE WHEN m.is_question=1 THEN 1 ELSE 0 END)    AS question_count
            FROM mentions m, json_each(m.features) je
            {where}
            GROUP BY je.value
            ORDER BY mention_count DESC
        """
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        results = []
        for row in rows:
            d = dict(row)
            total = d["mention_count"] or 1
            d["positive_pct"] = round(d["positive_count"] / total * 100, 1)
            d["negative_pct"] = round(d["negative_count"] / total * 100, 1)
            d["neutral_pct"]  = round(d["neutral_count"]  / total * 100, 1)
            d["nps_like_score"] = round(d["positive_pct"] - d["negative_pct"], 1)
            results.append(d)
        return results

    def get_sentiment_over_time(self, feature: str | None = None, days: int = 30) -> list[dict]:
        """Daily average sentiment compound score, optionally filtered by feature."""
        from datetime import timedelta
        since = (datetime.now(timezone.utc) - timedelta(days=days)).timestamp()

        if feature:
            sql = """
                SELECT
                    DATE(m.created_utc, 'unixepoch') AS day,
                    ROUND(AVG(m.sentiment_compound), 4) AS avg_sentiment,
                    COUNT(*) AS mentions
                FROM mentions m, json_each(m.features) je
                WHERE je.value = ? AND m.created_utc >= ?
                GROUP BY day ORDER BY day
            """
            params = [feature, since]
        else:
            sql = """
                SELECT
                    DATE(created_utc, 'unixepoch') AS day,
                    ROUND(AVG(sentiment_compound), 4) AS avg_sentiment,
                    COUNT(*) AS mentions
                FROM mentions
                WHERE created_utc >= ?
                GROUP BY day ORDER BY day
            """
            params = [since]

        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def get_recent_runs(self, limit: int = 10) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM scrape_runs ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_flagged_questions(self, feature: str | None = None, limit: int = 50) -> list[dict]:
        conditions = ["m.is_question = 1"]
        params = []
        if feature:
            conditions.append("json_each.value = ?")
            params.append(feature)
        from_clause = "FROM mentions m" + (", json_each(m.features)" if feature else "")
        where = "WHERE " + " AND ".join(conditions)
        sql = f"""
            SELECT m.*
            {from_clause}
            {where}
            ORDER BY m.score DESC
            LIMIT ?
        """
        params.append(limit)
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _item_to_row(item: dict, scraped_at: float) -> dict:
    return {
        "id":                   item["id"],
        "type":                 item["type"],
        "subreddit":            item["subreddit"],
        "author":               item.get("author"),
        "title":                item.get("title"),
        "body":                 item.get("body"),
        "url":                  item.get("url"),
        "score":                item.get("score"),
        "upvote_ratio":         item.get("upvote_ratio"),
        "num_comments":         item.get("num_comments"),
        "created_utc":          item["created_utc"],
        "features":             json.dumps(item.get("features", [])),
        "sentiment_compound":   item.get("sentiment_compound"),
        "sentiment_positive":   item.get("sentiment_positive"),
        "sentiment_negative":   item.get("sentiment_negative"),
        "sentiment_neutral":    item.get("sentiment_neutral"),
        "sentiment_label":      item.get("sentiment_label"),
        "is_question":          int(bool(item.get("is_question"))),
        "recurring_signals":    json.dumps(item.get("recurring_signals", [])),
        "scraped_at":           scraped_at,
    }
