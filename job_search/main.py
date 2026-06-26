"""Job search agent — fetches, filters, deduplicates, and notifies via Slack."""
import os
import sys

from job_search import config
from job_search.db import JobDB
from job_search.notifier import get_webhook_url, send_slack
from job_search.sources import arbeitsagentur, indeed, stepstone, xing


def _is_relevant(job: dict) -> bool:
    """Return True if the job title matches a target role."""
    title = (job.get("title") or "").lower()
    return any(role.lower() in title for role in config.SEARCH_ROLES)


def _classify_location(job: dict) -> dict:
    """
    Add a 'flexible' flag and normalise the location field.
    Returns the job dict (mutated in place).
    """
    loc = (job.get("location") or "").lower()
    snippet = (job.get("snippet") or "").lower()
    combined = loc + " " + snippet

    is_berlin = "berlin" in loc
    is_flexible = any(kw in combined for kw in config.FLEXIBLE_KEYWORDS)
    is_europe = any(city in loc for city in config.EUROPE_LOCATIONS)

    job["flexible"] = is_flexible

    # Drop jobs that are clearly outside scope: not Berlin, not flexible, not Europe
    if not is_berlin and not is_flexible and not is_europe:
        # Location is genuinely unknown — include so user can decide
        pass

    return job


def _include_job(job: dict) -> bool:
    """
    Decide whether to surface this job to the user.
    - Always include Berlin jobs
    - Include hybrid/remote European jobs
    - Include jobs with unclear/missing location (user can check)
    - Exclude jobs explicitly in non-European locations
    """
    loc = (job.get("location") or "").lower()
    if not loc or loc in ("", "unknown"):
        return True  # unclear — surface it
    if "berlin" in loc:
        return True
    if job.get("flexible"):
        return True
    if any(city in loc for city in config.EUROPE_LOCATIONS):
        return True
    # Has a location but it's not Europe — skip (e.g. New York, Sydney)
    non_europe = ["usa", "united states", "us,", "canada", "australia", "india",
                  "singapore", "china", "japan", "brazil", "mexico"]
    if any(ne in loc for ne in non_europe):
        return False
    return True  # default include if unclear


def run():
    db = JobDB(config.DB_PATH)
    webhook_url = get_webhook_url()

    print("Fetching jobs from all sources...")
    all_jobs: list[dict] = []

    # Each source: fetch Berlin + a broader "Germany/Europe" pass
    sources = [
        ("indeed",          indeed.fetch),
        ("stepstone",       stepstone.fetch),
        ("arbeitsagentur",  arbeitsagentur.fetch),
        ("xing",            xing.fetch),
    ]

    for name, fetch_fn in sources:
        print(f"  [{name}] fetching Berlin...")
        try:
            all_jobs.extend(fetch_fn(config.SEARCH_ROLES, "Berlin"))
        except Exception as exc:
            print(f"  [{name}] failed: {exc}")

        # Second pass: remote/Europe listings
        if name in ("indeed", "stepstone"):
            print(f"  [{name}] fetching Remote/Europe...")
            try:
                all_jobs.extend(fetch_fn(config.SEARCH_ROLES, "Remote"))
            except Exception as exc:
                print(f"  [{name}] remote pass failed: {exc}")

    print(f"Total raw results: {len(all_jobs)}")

    # Deduplicate by id within this run
    seen: set[str] = set()
    unique_jobs = []
    for job in all_jobs:
        if job["id"] not in seen:
            seen.add(job["id"])
            unique_jobs.append(job)

    # Classify and filter
    filtered = []
    for job in unique_jobs:
        if not _is_relevant(job):
            continue
        _classify_location(job)
        if not _include_job(job):
            continue
        filtered.append(job)

    print(f"After filtering: {len(filtered)} relevant jobs")

    # Remove already-seen jobs
    new_jobs = [j for j in filtered if db.is_new(j["id"])]
    print(f"New (not seen before): {len(new_jobs)}")

    if new_jobs:
        # Sort: Berlin first, then hybrid/remote, then other
        def sort_key(j):
            loc = (j.get("location") or "").lower()
            if "berlin" in loc:
                return 0
            if j.get("flexible"):
                return 1
            return 2

        new_jobs.sort(key=sort_key)
        send_slack(new_jobs, webhook_url)
        db.mark_seen(new_jobs)
        print(f"Sent {len(new_jobs)} jobs to Slack.")
    else:
        print("No new jobs found — nothing sent to Slack.")


if __name__ == "__main__":
    run()
