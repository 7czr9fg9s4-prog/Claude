import json
import logging
import smtplib
import ssl
from email.mime.text import MIMEText
from typing import Any

import requests

logger = logging.getLogger(__name__)


class Notifier:
    """Dispatches alerts via configured channels when thresholds are crossed."""

    def __init__(self, config: dict):
        self.cfg = config.get("notifications", {})

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def notify_run_summary(self, new_items: list[dict], feature_summaries: list[dict]):
        """Called after each scrape run with newly discovered items."""
        if not new_items:
            return

        alerts = self._build_alerts(new_items, feature_summaries)
        if not alerts:
            return

        message = self._format_message(alerts, new_items)

        if self.cfg.get("console", True):
            self._console(message)

        if self.cfg.get("webhook", {}).get("enabled"):
            self._webhook(message)

        if self.cfg.get("email", {}).get("enabled"):
            self._email(message)

    def notify_new_mentions(self, items: list[dict]):
        """Called immediately when items above the mention_alert_count threshold arrive."""
        by_feature: dict[str, list] = {}
        for item in items:
            for feature in item.get("features", []):
                by_feature.setdefault(feature, []).append(item)

        threshold = self.cfg.get("mention_alert_count", 5)
        for feature, feat_items in by_feature.items():
            if len(feat_items) >= threshold:
                msg = (
                    f"[Alert] '{feature}' mentioned {len(feat_items)} times in this scrape run.\n"
                    + self._items_snippet(feat_items[:3])
                )
                if self.cfg.get("console", True):
                    self._console(msg)
                if self.cfg.get("webhook", {}).get("enabled"):
                    self._webhook(msg)
                if self.cfg.get("email", {}).get("enabled"):
                    self._email(msg)

    # ------------------------------------------------------------------
    # Alert building
    # ------------------------------------------------------------------

    def _build_alerts(self, new_items: list[dict], feature_summaries: list[dict]) -> list[str]:
        alerts = []
        threshold = self.cfg.get("alert_threshold", 10)
        mention_threshold = self.cfg.get("mention_alert_count", 5)

        # Group new items by feature
        by_feature: dict[str, list] = {}
        for item in new_items:
            for f in item.get("features", []):
                by_feature.setdefault(f, []).append(item)

        for feature, items in by_feature.items():
            if len(items) >= mention_threshold:
                alerts.append(f"'{feature}': {len(items)} new mentions this run")

            # Check for heavily negative sentiment batch
            neg_count = sum(1 for i in items if i.get("sentiment_label") == "negative")
            neg_pct = neg_count / len(items) * 100 if items else 0
            if neg_pct >= threshold and neg_count >= 3:
                alerts.append(
                    f"'{feature}': high negative sentiment — {neg_pct:.0f}% of new mentions are negative"
                )

            # Flag questions
            questions = [i for i in items if i.get("is_question")]
            if questions:
                alerts.append(f"'{feature}': {len(questions)} new question(s) flagged")

        return alerts

    @staticmethod
    def _format_message(alerts: list[str], new_items: list[dict]) -> str:
        lines = ["=== Feature Health Alert ===", f"New items this run: {len(new_items)}", ""]
        lines += [f"• {a}" for a in alerts]
        return "\n".join(lines)

    @staticmethod
    def _items_snippet(items: list[dict]) -> str:
        lines = []
        for item in items:
            lines.append(f"  [{item.get('sentiment_label','?')}] {item.get('title','')[:80]} — {item.get('url','')}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Channels
    # ------------------------------------------------------------------

    @staticmethod
    def _console(message: str):
        logger.info("\n%s", message)
        print(f"\n{message}\n")

    def _webhook(self, message: str):
        url = self.cfg["webhook"]["url"]
        payload = {"text": message}  # Slack / Discord compatible
        try:
            resp = requests.post(url, json=payload, timeout=10)
            resp.raise_for_status()
        except Exception as exc:
            logger.error("Webhook notification failed: %s", exc)

    def _email(self, message: str):
        ecfg = self.cfg["email"]
        msg = MIMEText(message)
        msg["Subject"] = "Feature Health Dashboard Alert"
        msg["From"] = ecfg["from_addr"]
        msg["To"] = ", ".join(ecfg["to_addrs"])
        try:
            ctx = ssl.create_default_context()
            with smtplib.SMTP(ecfg["smtp_host"], ecfg["smtp_port"]) as smtp:
                smtp.starttls(context=ctx)
                smtp.login(ecfg["username"], ecfg["password"])
                smtp.sendmail(ecfg["from_addr"], ecfg["to_addrs"], msg.as_string())
        except Exception as exc:
            logger.error("Email notification failed: %s", exc)
