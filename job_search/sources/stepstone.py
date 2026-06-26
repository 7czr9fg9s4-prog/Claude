"""Stepstone job search via RSS feed."""
import hashlib
import urllib.parse
import xml.etree.ElementTree as ET

import requests

BASE_RSS = "https://www.stepstone.de/5/ergebnisliste.html"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; JobSearchBot/1.0)"}


def _make_url(query: str, location: str) -> str:
    params = urllib.parse.urlencode({"what": query, "where": location, "action": "sort_relevance"})
    return f"https://www.stepstone.de/jobs/{urllib.parse.quote(query.replace(' ','-'))}/in-{urllib.parse.quote(location.replace(' ','-'))}.html?ra=true"


def _rss_url(query: str, location: str) -> str:
    params = urllib.parse.urlencode({"q": query, "l": location})
    return f"https://www.stepstone.de/rss/joboffers?{params}"


def _parse_rss(xml_text: str) -> list[dict]:
    jobs = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return jobs

    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        url = (item.findtext("link") or "").strip()
        desc = (item.findtext("description") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()

        # Extract company and location from description if possible
        company = ""
        location_found = ""
        for child in item:
            tag = child.tag.split("}")[-1].lower()
            if "company" in tag or "creator" in tag:
                company = (child.text or "").strip()
            if "location" in tag or "city" in tag:
                location_found = (child.text or "").strip()

        if not title or not url:
            continue

        job_id = "stepstone_" + hashlib.md5(url.encode()).hexdigest()[:12]
        jobs.append({
            "id": job_id,
            "title": title,
            "company": company,
            "location": location_found or "Berlin",
            "url": url,
            "source": "stepstone",
            "posted_at": pub_date,
            "snippet": desc[:200] if desc else "",
        })
    return jobs


def fetch(roles: list[str], location: str = "Berlin") -> list[dict]:
    jobs = []
    seen_ids: set[str] = set()

    for role in roles:
        url = _rss_url(role, location)
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            for job in _parse_rss(resp.text):
                if job["id"] not in seen_ids:
                    seen_ids.add(job["id"])
                    jobs.append(job)
        except Exception as exc:
            print(f"[stepstone] Error fetching '{role}' in {location}: {exc}")

    return jobs
