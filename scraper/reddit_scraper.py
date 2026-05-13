import logging
import time
from typing import Generator

import requests

logger = logging.getLogger(__name__)

# Reddit requires a descriptive User-Agent or it will rate-limit aggressively
_USER_AGENT = "HealthDashboard/1.0 (no-auth JSON scraper)"
_BASE = "https://www.reddit.com"
# Respect Reddit's crawl-delay: 1 request/2 seconds for unauthenticated clients
_REQUEST_DELAY = 2  # seconds between requests
_INTER_SUBREDDIT_SLEEP = 3  # seconds between subreddits


class RedditScraper:
    """Scrapes Reddit posts and comments using the public JSON API (no credentials needed)."""

    def __init__(self, config: dict):
        self.features = config["features"]
        self.posts_per_subreddit = config["schedule"]["posts_per_subreddit"]
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": _USER_AGENT})

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def scrape(self, subreddits: list[str], since_utc: float | None = None) -> list[dict]:
        """Fetch posts and comments newer than *since_utc* across all subreddits."""
        results = []
        for sub_name in subreddits:
            logger.info("Scraping r/%s", sub_name)
            try:
                mentions = list(self._scrape_subreddit(sub_name, since_utc))
                results.extend(mentions)
                logger.info("  → %d matching items from r/%s", len(mentions), sub_name)
            except Exception as exc:
                logger.error("Failed to scrape r/%s: %s", sub_name, exc)
            time.sleep(_INTER_SUBREDDIT_SLEEP)
        return results

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _scrape_subreddit(self, sub_name: str, since_utc: float | None) -> Generator[dict, None, None]:
        posts = self._fetch_posts(sub_name)
        for post in posts:
            if since_utc and post["created_utc"] <= since_utc:
                continue

            matched = self._match_features(post["title"] + " " + post["body"])
            if matched:
                yield {**post, "features": matched}

            # Fetch comments for this post and check them too
            try:
                for comment in self._fetch_comments(sub_name, post["id"]):
                    if since_utc and comment["created_utc"] <= since_utc:
                        continue
                    c_matched = self._match_features(comment["body"])
                    if c_matched:
                        yield {**comment, "title": post["title"], "features": c_matched}
                time.sleep(_REQUEST_DELAY)
            except Exception as exc:
                logger.warning("Could not fetch comments for %s: %s", post["id"], exc)

    def _fetch_posts(self, sub_name: str) -> list[dict]:
        """Fetch up to posts_per_subreddit posts from /r/<sub>/new.json."""
        posts = []
        after = None
        limit = min(self.posts_per_subreddit, 100)  # Reddit max per page is 100

        while len(posts) < self.posts_per_subreddit:
            params = {"limit": limit, "raw_json": 1}
            if after:
                params["after"] = after

            url = f"{_BASE}/r/{sub_name}/new.json"
            resp = self._get(url, params=params)
            if resp is None:
                break

            children = resp.get("data", {}).get("children", [])
            if not children:
                break

            for child in children:
                d = child.get("data", {})
                posts.append(self._post_data(d))

            after = resp.get("data", {}).get("after")
            if not after or len(posts) >= self.posts_per_subreddit:
                break

            time.sleep(_REQUEST_DELAY)

        return posts[:self.posts_per_subreddit]

    def _fetch_comments(self, sub_name: str, post_id: str) -> list[dict]:
        """Fetch top-level comments for a post."""
        url = f"{_BASE}/r/{sub_name}/comments/{post_id}.json"
        resp = self._get(url, params={"limit": 100, "depth": 1, "raw_json": 1})
        if resp is None or not isinstance(resp, list) or len(resp) < 2:
            return []

        comments = []
        for child in resp[1].get("data", {}).get("children", []):
            d = child.get("data", {})
            if child.get("kind") == "t1" and d.get("body") and d.get("body") != "[deleted]":
                comments.append(self._comment_data(d, sub_name))
        return comments

    def _get(self, url: str, params: dict | None = None):
        """GET with retry on rate-limit (429) and basic error handling."""
        for attempt in range(3):
            try:
                resp = self.session.get(url, params=params, timeout=15)
                if resp.status_code == 429:
                    wait = int(resp.headers.get("Retry-After", 60))
                    logger.warning("Rate limited — waiting %ds", wait)
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                data = resp.json()
                # Reddit sometimes wraps in a list (comments endpoint)
                return data
            except Exception as exc:
                logger.error("Request failed (%s): %s", url, exc)
                if attempt < 2:
                    time.sleep(5)
        return None

    def _match_features(self, text: str) -> list[str]:
        text_lower = text.lower()
        return [
            f["name"] for f in self.features
            if any(kw.lower() in text_lower for kw in f["keywords"])
        ]

    @staticmethod
    def _post_data(d: dict) -> dict:
        return {
            "id": d.get("id", ""),
            "type": "post",
            "subreddit": d.get("subreddit", ""),
            "author": d.get("author", "[deleted]"),
            "title": d.get("title", ""),
            "body": d.get("selftext", ""),
            "url": f"https://reddit.com{d.get('permalink', '')}",
            "score": d.get("score", 0),
            "upvote_ratio": d.get("upvote_ratio"),
            "num_comments": d.get("num_comments", 0),
            "created_utc": d.get("created_utc", 0),
        }

    @staticmethod
    def _comment_data(d: dict, subreddit: str) -> dict:
        return {
            "id": d.get("id", ""),
            "type": "comment",
            "subreddit": subreddit,
            "author": d.get("author", "[deleted]"),
            "body": d.get("body", ""),
            "url": f"https://reddit.com{d.get('permalink', '')}",
            "score": d.get("score", 0),
            "upvote_ratio": None,
            "num_comments": None,
            "created_utc": d.get("created_utc", 0),
        }
