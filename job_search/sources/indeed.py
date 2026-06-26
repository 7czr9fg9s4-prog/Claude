"""Indeed job search via RSS feeds (no API key needed)."""
import hashlib
import xml.etree.ElementTree as ET

import requests

BASE = "https://de.indeed.com/rss"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; JobSearchBot/1.0)"}


def _make_url(query: str, location: str) -> str:
    import urllib.parse
    params = urllib.parse.urlencode({"q": query, "l": location, "lang": "en_GB"})
    return f"{BASE}?{params}"


def _parse_feed(xml_text: str, source_location: str) -> list[dict]:
    jobs = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return jobs

    ns = {"dc": "http://purl.org/dc/elements/1.1/"}
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        url = (item.findtext("link") or "").strip()
        desc = (item.findtext("description") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        company = (item.findtext("source") or item.findtext("dc:creator", namespaces=ns) or "").strip()

        if not title or not url:
            continue

        job_id = "indeed_" + hashlib.md5(url.encode()).hexdigest()[:12]
        jobs.append({
            "id": job_id,
            "title": title,
            "company": company,
            "location": source_location,
            "url": url,
            "source": "indeed",
            "posted_at": pub_date,
            "snippet": desc[:200] if desc else "",
        })
    return jobs


def fetch(roles: list[str], location: str = "Berlin") -> list[dict]:
    jobs = []
    seen_ids: set[str] = set()

    for role in roles:
        url = _make_url(role, location)
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            for job in _parse_feed(resp.text, location):
                if job["id"] not in seen_ids:
                    seen_ids.add(job["id"])
                    jobs.append(job)
        except Exception as exc:
            print(f"[indeed] Error fetching '{role}' in {location}: {exc}")

    return jobs
