import logging
import time
from datetime import datetime, timezone
from typing import Generator

import praw
from praw.models import Comment, Submission

logger = logging.getLogger(__name__)


class RedditScraper:
    """Scrapes Reddit posts and comments, respecting API rate limits."""

    # PRAW enforces 60 req/min for OAuth, 30 req/min for read-only.
    # We add a small sleep between subreddit fetches to stay safe.
    INTER_SUBREDDIT_SLEEP = 2  # seconds

    def __init__(self, config: dict):
        reddit_cfg = config["reddit"]
        kwargs = {
            "client_id": reddit_cfg["client_id"],
            "client_secret": reddit_cfg["client_secret"],
            "user_agent": reddit_cfg["user_agent"],
        }
        if reddit_cfg.get("username") and reddit_cfg.get("password"):
            kwargs["username"] = reddit_cfg["username"]
            kwargs["password"] = reddit_cfg["password"]

        self.reddit = praw.Reddit(**kwargs)
        self.reddit.read_only = not (reddit_cfg.get("username") and reddit_cfg.get("password"))
        self.features = config["features"]
        self.posts_per_subreddit = config["schedule"]["posts_per_subreddit"]

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def scrape(self, subreddits: list[str], since_utc: float | None = None) -> list[dict]:
        """Fetch posts (and their top-level comments) newer than *since_utc*.

        Returns a flat list of mention dicts ready for the analysis layer.
        """
        results = []
        for sub_name in subreddits:
            logger.info("Scraping r/%s", sub_name)
            try:
                mentions = list(self._scrape_subreddit(sub_name, since_utc))
                results.extend(mentions)
                logger.info("  → %d matching items from r/%s", len(mentions), sub_name)
            except Exception as exc:
                logger.error("Failed to scrape r/%s: %s", sub_name, exc)
            time.sleep(self.INTER_SUBREDDIT_SLEEP)
        return results

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _scrape_subreddit(self, sub_name: str, since_utc: float | None) -> Generator[dict, None, None]:
        subreddit = self.reddit.subreddit(sub_name)
        posts_checked = 0

        for submission in subreddit.new(limit=self.posts_per_subreddit):
            if since_utc and submission.created_utc <= since_utc:
                continue

            posts_checked += 1
            matched_features = self._match_features(submission.title + " " + (submission.selftext or ""))

            if matched_features:
                yield self._submission_to_dict(submission, matched_features)

            # Check top-level comments for feature mentions too
            submission.comments.replace_more(limit=0)
            for comment in submission.comments.list():
                if since_utc and comment.created_utc <= since_utc:
                    continue
                c_features = self._match_features(comment.body)
                if c_features:
                    yield self._comment_to_dict(comment, submission, c_features)

        logger.debug("  Checked %d posts in r/%s", posts_checked, sub_name)

    def _match_features(self, text: str) -> list[str]:
        """Return names of features mentioned in *text*."""
        text_lower = text.lower()
        matched = []
        for feature in self.features:
            if any(kw.lower() in text_lower for kw in feature["keywords"]):
                matched.append(feature["name"])
        return matched

    @staticmethod
    def _submission_to_dict(submission: Submission, features: list[str]) -> dict:
        return {
            "id": submission.id,
            "type": "post",
            "subreddit": submission.subreddit.display_name,
            "author": str(submission.author) if submission.author else "[deleted]",
            "title": submission.title,
            "body": submission.selftext or "",
            "url": f"https://reddit.com{submission.permalink}",
            "score": submission.score,
            "upvote_ratio": submission.upvote_ratio,
            "num_comments": submission.num_comments,
            "created_utc": submission.created_utc,
            "features": features,
        }

    @staticmethod
    def _comment_to_dict(comment: Comment, submission: Submission, features: list[str]) -> dict:
        return {
            "id": comment.id,
            "type": "comment",
            "subreddit": submission.subreddit.display_name,
            "author": str(comment.author) if comment.author else "[deleted]",
            "title": submission.title,
            "body": comment.body,
            "url": f"https://reddit.com{comment.permalink}",
            "score": comment.score,
            "upvote_ratio": None,
            "num_comments": None,
            "created_utc": comment.created_utc,
            "features": features,
        }
