SEARCH_ROLES = [
    "Product Manager",
    "Senior Product Manager",
    "Senior Product Owner",
    "Product Owner",
]

INDUSTRY_KEYWORDS = [
    "audio",
    "music",
    "renewable",
    "renewables",
    "clean energy",
    "wind",
    "solar",
    "healthcare",
    "health",
    "medtech",
    "digital health",
]

# Primary target location
PRIMARY_LOCATION = "Berlin"

# European cities/countries — jobs here are included if they mention hybrid/remote
EUROPE_LOCATIONS = [
    "amsterdam", "copenhagen", "stockholm", "oslo", "london", "paris",
    "munich", "hamburg", "frankfurt", "vienna", "zurich", "barcelona",
    "madrid", "milan", "lisbon", "dublin", "warsaw", "prague",
    "europe", "european",
]

# Keywords that suggest a job may be doable from Berlin even if based elsewhere
FLEXIBLE_KEYWORDS = [
    "remote", "hybrid", "flexible", "work from home", "wfh",
    "home office", "distributed", "anywhere",
]

# SQLite DB path (created at runtime)
DB_PATH = "data/jobs.db"
