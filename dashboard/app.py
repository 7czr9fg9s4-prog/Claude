import json
import os
import sys
from datetime import datetime, timezone, timedelta

from flask import Flask, jsonify, render_template, request

# Allow running from any working directory
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from storage.database import Database

app = Flask(__name__)
_db: Database | None = None


@app.template_filter("timestamp_fmt")
def _timestamp_fmt(ts):
    if not ts:
        return "—"
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        return str(ts)


@app.template_filter("fromjson")
def _fromjson(value):
    if not value:
        return []
    try:
        return json.loads(value)
    except Exception:
        return []


def create_app(db: Database) -> Flask:
    global _db
    _db = db
    return app


def _db_instance() -> Database:
    if _db is None:
        raise RuntimeError("Database not initialised – call create_app(db) first")
    return _db


# ------------------------------------------------------------------
# Pages
# ------------------------------------------------------------------

@app.route("/")
def index():
    db = _db_instance()
    days = int(request.args.get("days", 30))
    since = (datetime.now(timezone.utc) - timedelta(days=days)).timestamp()

    summaries = db.get_feature_summary(since_utc=since)
    runs = db.get_recent_runs(limit=5)
    overall_items = db.get_mentions(since_utc=since, limit=1000)

    # Overall NPS-like score across all features
    from analysis.sentiment import compute_nps_like_score
    overall_nps = compute_nps_like_score(overall_items)

    return render_template(
        "index.html",
        summaries=summaries,
        runs=runs,
        overall_nps=overall_nps,
        days=days,
    )


@app.route("/feature/<path:feature_name>")
def feature_detail(feature_name):
    db = _db_instance()
    days = int(request.args.get("days", 30))
    since = (datetime.now(timezone.utc) - timedelta(days=days)).timestamp()

    mentions = db.get_mentions(feature=feature_name, since_utc=since, limit=200)
    questions = db.get_flagged_questions(feature=feature_name, limit=20)
    trend = db.get_sentiment_over_time(feature=feature_name, days=days)

    from analysis.sentiment import compute_nps_like_score
    nps = compute_nps_like_score(mentions)

    return render_template(
        "feature.html",
        feature=feature_name,
        mentions=mentions,
        questions=questions,
        nps=nps,
        trend=trend,
        days=days,
    )


# ------------------------------------------------------------------
# JSON API (used by Chart.js)
# ------------------------------------------------------------------

@app.route("/api/trend")
def api_trend():
    db = _db_instance()
    feature = request.args.get("feature")
    days = int(request.args.get("days", 30))
    data = db.get_sentiment_over_time(feature=feature, days=days)
    return jsonify(data)


@app.route("/api/summary")
def api_summary():
    db = _db_instance()
    days = int(request.args.get("days", 30))
    since = (datetime.now(timezone.utc) - timedelta(days=days)).timestamp()
    return jsonify(db.get_feature_summary(since_utc=since))


@app.route("/api/mentions")
def api_mentions():
    db = _db_instance()
    feature = request.args.get("feature")
    days = int(request.args.get("days", 30))
    since = (datetime.now(timezone.utc) - timedelta(days=days)).timestamp()
    return jsonify(db.get_mentions(feature=feature, since_utc=since, limit=100))
