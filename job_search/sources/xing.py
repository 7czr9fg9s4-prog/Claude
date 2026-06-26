"""Xing job search via scraping (best-effort — may break if Xing changes their HTML)."""
import hashlib
import urllib.parse

import requests
from bs4 import BeautifulSoup

BASE = "https://www.xing.com/jobs/search"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "en-GB,en;q=0.9,de;q=0.8",
}


def fetch(roles: list[str], location: str = "Berlin") -> list[dict]:
    jobs = []
    seen_ids: set[str] = set()

    for role in roles:
        params = {"keywords": role, "location": location, "radius": 0}
        url = f"{BASE}?{urllib.parse.urlencode(params)}"
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")

            # Xing renders job cards with data attributes or specific class names
            # These selectors may need updating if Xing changes their markup
            cards = soup.select("article[data-testid='job-posting-card']") or \
                    soup.select("[class*='JobCard']") or \
                    soup.select("article.jobs-search-result-list__item")

            for card in cards:
                title_el = card.select_one("h2, h3, [class*='title'], [class*='Title']")
                company_el = card.select_one("[class*='company'], [class*='Company'], [class*='employer']")
                loc_el = card.select_one("[class*='location'], [class*='Location'], [class*='city']")
                link_el = card.select_one("a[href*='/jobs/']")

                title = title_el.get_text(strip=True) if title_el else ""
                company = company_el.get_text(strip=True) if company_el else ""
                loc = loc_el.get_text(strip=True) if loc_el else location
                href = link_el["href"] if link_el and link_el.get("href") else ""
                if href and not href.startswith("http"):
                    href = "https://www.xing.com" + href

                if not title:
                    continue

                job_id = "xing_" + hashlib.md5((title + company + href).encode()).hexdigest()[:12]
                if job_id in seen_ids:
                    continue
                seen_ids.add(job_id)
                jobs.append({
                    "id": job_id,
                    "title": title,
                    "company": company,
                    "location": loc,
                    "url": href or url,
                    "source": "xing",
                    "posted_at": "",
                    "snippet": "",
                })
        except Exception as exc:
            print(f"[xing] Error fetching '{role}': {exc}")

    return jobs
