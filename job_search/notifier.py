import os
import requests


LOCATION_EMOJI = {
    "berlin": "🟢",   # ideal
    "flexible": "🟡", # remote/hybrid — worth checking
    "other": "🔵",    # europe, location unclear
}


def _location_tag(job: dict) -> str:
    loc = (job.get("location") or "").lower()
    if "berlin" in loc:
        return "🟢 Berlin"
    flags = job.get("flexible", False)
    if flags:
        return "🟡 Hybrid/Remote"
    return "🔵 " + (job.get("location") or "Location unclear")


def send_slack(jobs: list[dict], webhook_url: str):
    if not jobs:
        return

    berlin = [j for j in jobs if "berlin" in (j.get("location") or "").lower()]
    flexible = [j for j in jobs if j.get("flexible") and "berlin" not in (j.get("location") or "").lower()]
    other = [j for j in jobs if j not in berlin and j not in flexible]

    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": f"🔍 {len(jobs)} New Job(s) Found", "emoji": True},
        },
        {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": f"🟢 {len(berlin)} Berlin  🟡 {len(flexible)} Hybrid/Remote  🔵 {len(other)} Other Europe"}],
        },
        {"type": "divider"},
    ]

    for job in jobs:
        loc_tag = _location_tag(job)
        source_label = job.get("source", "").replace("_", " ").title()
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"*<{job['url']}|{job['title']}>*\n"
                    f"🏢 {job.get('company', 'Unknown')}  |  📍 {loc_tag}  |  🗂 {source_label}"
                    + (f"\n_{job['snippet']}_" if job.get("snippet") else "")
                ),
            },
        })

    payload = {"blocks": blocks}
    resp = requests.post(webhook_url, json=payload, timeout=15)
    resp.raise_for_status()


def get_webhook_url() -> str:
    url = os.environ.get("SLACK_WEBHOOK_URL", "")
    if not url:
        raise ValueError("SLACK_WEBHOOK_URL environment variable not set")
    return url
