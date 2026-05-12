"""
Periodic scraper scheduler.

Runs the Reddit scrape → analyse → store → notify pipeline on the configured
interval, then exposes the Flask dashboard on the configured port.

Usage:
    python scheduler.py [--config config.yaml] [--scrape-only] [--dashboard-only]
"""

import argparse
import logging
import os
import sys
import threading
import time
from datetime import datetime, timezone, timedelta

import yaml
from apscheduler.schedulers.background import BackgroundScheduler

from analysis.sentiment import analyse
from dashboard.app import create_app
from notifications.notifier import Notifier
from scraper.reddit_scraper import RedditScraper
from storage.database import Database

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def load_config(path: str) -> dict:
    with open(path) as fh:
        return yaml.safe_load(fh)


def run_scrape(config: dict, db: Database, notifier: Notifier):
    """One full scrape → analyse → store → notify cycle."""
    run_id = db.record_run_start()
    scraper = RedditScraper(config)
    subreddits = config["subreddits"]

    # Use the last stored timestamp so we only fetch new content.
    # On first run, fall back to initial_lookback_days.
    since_utc = db.latest_scraped_utc()
    if since_utc is None:
        lookback = config["schedule"].get("initial_lookback_days", 7)
        since_utc = (datetime.now(timezone.utc) - timedelta(days=lookback)).timestamp()
        logger.info("First run — looking back %d days", lookback)
    else:
        logger.info("Incremental run — fetching items newer than %s",
                    datetime.fromtimestamp(since_utc, tz=timezone.utc).isoformat())

    error = None
    new_items = []
    try:
        raw_items = scraper.scrape(subreddits, since_utc=since_utc)
        new_items = [analyse(item) for item in raw_items]

        inserted = db.upsert_mentions(new_items)
        logger.info("Scrape complete — %d raw items, %d new stored", len(new_items), inserted)

        feature_summaries = db.get_feature_summary()
        notifier.notify_run_summary(new_items, feature_summaries)
        notifier.notify_new_mentions(new_items)

    except Exception as exc:
        logger.exception("Scrape run failed")
        error = str(exc)

    db.record_run_finish(run_id, len(new_items), error)


def main():
    parser = argparse.ArgumentParser(description="Feature Health Dashboard")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--scrape-only", action="store_true", help="Run one scrape then exit")
    parser.add_argument("--dashboard-only", action="store_true", help="Start dashboard without scheduler")
    args = parser.parse_args()

    if not os.path.exists(args.config):
        logger.error("Config file not found: %s", args.config)
        sys.exit(1)

    config = load_config(args.config)
    db = Database(config["storage"]["db_path"])
    notifier = Notifier(config)

    if args.scrape_only:
        run_scrape(config, db, notifier)
        return

    if not args.dashboard_only:
        interval = config["schedule"]["interval_minutes"]
        scheduler = BackgroundScheduler()
        # Run once immediately at startup, then on schedule
        scheduler.add_job(
            run_scrape,
            "interval",
            minutes=interval,
            args=[config, db, notifier],
            next_run_time=datetime.now(timezone.utc),
            id="reddit_scrape",
        )
        scheduler.start()
        logger.info("Scheduler started — running every %d minutes", interval)

    # Start Flask dashboard
    flask_app = create_app(db)
    dash_cfg = config.get("dashboard", {})
    host = dash_cfg.get("host", "0.0.0.0")
    port = dash_cfg.get("port", 5000)
    debug = dash_cfg.get("debug", False)

    logger.info("Dashboard available at http://%s:%d", host if host != "0.0.0.0" else "localhost", port)
    flask_app.run(host=host, port=port, debug=debug, use_reloader=False)


if __name__ == "__main__":
    main()
