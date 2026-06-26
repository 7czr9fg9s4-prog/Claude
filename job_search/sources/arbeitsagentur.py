"""Bundesagentur für Arbeit (German Federal Employment Agency) — free public REST API."""
import hashlib

import requests

# Public API — no auth required for basic job search
BASE = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v4/jobs"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; JobSearchBot/1.0)",
    "OAuthAccessToken": "jobboerse-jobsuche",  # public token for this endpoint
}


def fetch(roles: list[str], location: str = "Berlin, Deutschland") -> list[dict]:
    jobs = []
    seen_ids: set[str] = set()

    for role in roles:
        params = {
            "was": role,
            "wo": location,
            "umkreis": 0,
            "angebotsart": 1,  # 1 = jobs (not internships etc.)
            "page": 0,
            "size": 25,
        }
        try:
            resp = requests.get(BASE, params=params, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            for item in data.get("stellenangebote") or []:
                ref = item.get("refnr", "")
                url = f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}"
                job_id = "ba_" + hashlib.md5(ref.encode()).hexdigest()[:12]

                arbeitgeber = item.get("arbeitgeber", "")
                arbeitsort = item.get("arbeitsort", {})
                city = arbeitsort.get("ort", location)
                region = arbeitsort.get("region", "")
                loc_str = f"{city}, {region}".strip(", ")

                title = item.get("titel", "")
                if not title or job_id in seen_ids:
                    continue
                seen_ids.add(job_id)
                jobs.append({
                    "id": job_id,
                    "title": title,
                    "company": arbeitgeber,
                    "location": loc_str,
                    "url": url,
                    "source": "arbeitsagentur",
                    "posted_at": item.get("eintrittsdatum", ""),
                    "snippet": item.get("stellenbeschreibung", "")[:200],
                })
        except Exception as exc:
            print(f"[arbeitsagentur] Error fetching '{role}': {exc}")

    return jobs
