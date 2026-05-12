import re
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

_analyzer = SentimentIntensityAnalyzer()

# VADER compound score thresholds (standard convention)
_POSITIVE_THRESHOLD = 0.05
_NEGATIVE_THRESHOLD = -0.05

# Question patterns: ends with ?, or starts with interrogative word
_QUESTION_RE = re.compile(
    r"(\?)|(\b(how|why|what|when|where|who|which|is|are|does|do|can|could|should|would|will)\b.{5,}\?)",
    re.IGNORECASE,
)

# Phrases that often signal a recurring pain point or feature request
_RECURRING_SIGNALS = [
    "keep asking", "asked before", "every time", "still not", "still no",
    "when will", "please add", "need a way", "wish there was", "feature request",
    "anyone else", "is it just me", "does anyone know", "how do i", "not working",
    "broken", "bug", "issue with", "problem with", "can't figure out",
]


def analyse(item: dict) -> dict:
    """Enrich a scraped item with sentiment and question metadata."""
    text = _full_text(item)
    scores = _analyzer.polarity_scores(text)
    compound = scores["compound"]

    sentiment_label = (
        "positive" if compound >= _POSITIVE_THRESHOLD
        else "negative" if compound <= _NEGATIVE_THRESHOLD
        else "neutral"
    )

    is_question = bool(_QUESTION_RE.search(text))
    recurring_signals = [s for s in _RECURRING_SIGNALS if s in text.lower()]

    return {
        **item,
        "sentiment_compound": round(compound, 4),
        "sentiment_positive": round(scores["pos"], 4),
        "sentiment_negative": round(scores["neg"], 4),
        "sentiment_neutral": round(scores["neu"], 4),
        "sentiment_label": sentiment_label,
        "is_question": is_question,
        "recurring_signals": recurring_signals,
    }


def compute_nps_like_score(items: list[dict]) -> dict:
    """Compute an NPS-style score from a collection of analysed items.

    Formula mirrors NPS: score = % promoters − % detractors (range −100 → +100).
    Promoters  = sentiment_label == 'positive'
    Detractors = sentiment_label == 'negative'
    """
    total = len(items)
    if total == 0:
        return {"score": None, "positive_pct": 0, "negative_pct": 0, "neutral_pct": 0, "total": 0}

    positive = sum(1 for i in items if i.get("sentiment_label") == "positive")
    negative = sum(1 for i in items if i.get("sentiment_label") == "negative")
    neutral = total - positive - negative

    positive_pct = round(positive / total * 100, 1)
    negative_pct = round(negative / total * 100, 1)
    neutral_pct = round(neutral / total * 100, 1)
    score = round(positive_pct - negative_pct, 1)

    return {
        "score": score,
        "positive_pct": positive_pct,
        "negative_pct": negative_pct,
        "neutral_pct": neutral_pct,
        "total": total,
    }


def extract_recurring_questions(items: list[dict], min_signal_count: int = 2) -> list[dict]:
    """Return items flagged as questions with recurring signal phrases,
    sorted by combined upvote score descending."""
    flagged = [
        i for i in items
        if i.get("is_question") or len(i.get("recurring_signals", [])) >= 1
    ]
    # Deduplicate by post title similarity (simple: exact title match)
    seen_titles: dict[str, dict] = {}
    for item in flagged:
        title = item.get("title", "").lower().strip()
        if title not in seen_titles:
            seen_titles[title] = {**item, "occurrence_count": 1}
        else:
            seen_titles[title]["occurrence_count"] += 1
            # Keep the highest-score version
            if item.get("score", 0) > seen_titles[title].get("score", 0):
                seen_titles[title].update(item)

    results = [v for v in seen_titles.values() if v["occurrence_count"] >= min_signal_count or v.get("is_question")]
    results.sort(key=lambda x: x.get("score", 0), reverse=True)
    return results


def _full_text(item: dict) -> str:
    return f"{item.get('title', '')} {item.get('body', '')}".strip()
