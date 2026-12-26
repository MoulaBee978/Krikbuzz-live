import re

from app.core.config import get_settings

# Safe connective vocabulary: grounded answers may be lightly rewritten but not acquire new facts.
_SAFE_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "has", "have", "had", "in", "of", "for", "and", "with", "from", "to", "at", "on", "by", "currently", "verified", "match", "data", "shows", "records", "recorded", "stored", "score", "run", "runs", "wicket", "wickets", "over", "overs", "innings", "rate", "points", "leaderboard", "top", "scorer", "leads", "after", "this", "that", "not", "available", "yet", "no", "information", "as", "per", "scorebook", "delivery", "deliveries", "prediction", "predictions", "exactly", "currently", "stands", "at", "total", "current", "recent", "earned", "none", "completed", "complete", "leader", "fans", "fan", "1st", "2nd", "3rd", "4th", "round", "run-rate", "from",
}


def contains_only_supported_tokens(candidate: str, facts: str) -> bool:
    allowed_words = set(re.findall(r"[a-z]+(?:-[a-z]+)?", facts.lower())) | _SAFE_WORDS
    candidate_words = re.findall(r"[a-z]+(?:-[a-z]+)?", candidate.lower())
    fact_numbers = re.findall(r"\d+(?:\.\d+)?", facts)
    candidate_numbers = re.findall(r"\d+(?:\.\d+)?", candidate)
    return (
        bool(candidate.strip())
        and all(word in allowed_words for word in candidate_words)
        and all(number in fact_numbers for number in candidate_numbers)
    )


async def generate_grounded_explanation(question: str, verified_facts: str) -> str | None:
    """Use Gemini only for wording; reject any result introducing unsupported tokens or numbers."""
    api_key = get_settings().gemini_api_key
    if not api_key:
        return None
    try:
        import httpx
        prompt = (
            "Rephrase the verified match facts into one brief, neutral sentence answering the question. "
            "Do not add any names, numbers, statistics, events, or claims. You may only use words appearing "
            "in the facts plus ordinary grammar words. If the facts do not answer the question, repeat that "
            "they are unavailable.\nQUESTION: " + question[:500] + "\nVERIFIED FACTS: " + verified_facts[:1000]
        )
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.post(
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
                params={"key": api_key},
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0, "maxOutputTokens": 90}},
            )
            response.raise_for_status()
            answer = response.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        return answer if contains_only_supported_tokens(answer, verified_facts) else None
    except Exception:
        return None
