import re

from app.core.config import get_settings

# Safe local fallback: rejects common explicit slurs/threats without retaining user text in logs.
_BLOCKED_TERMS = re.compile(r"\b(?:kill yourself|go die|n[i1]gg(?:er|a)|f[a@]gg?[o0]t|c[u*]nt)\b", re.IGNORECASE)


def fallback_blocks(text: str) -> bool:
    return bool(_BLOCKED_TERMS.search(text))


async def is_abusive(text: str) -> bool:
    settings = get_settings()
    if settings.gemini_api_key:
        try:
            import httpx
            prompt = (
                "Classify this fan chat text for targeted hate, threats, or explicit personal abuse. "
                "Return only BLOCK or ALLOW. Text: " + text[:500]
            )
            async with httpx.AsyncClient(timeout=3.0) as client:
                response = await client.post(
                    "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
                    params={"key": settings.gemini_api_key},
                    json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0, "maxOutputTokens": 5}},
                )
                response.raise_for_status()
                answer = response.json()["candidates"][0]["content"]["parts"][0]["text"].strip().upper()
            if answer.startswith("BLOCK"):
                return True
            if answer.startswith("ALLOW"):
                return fallback_blocks(text)
            # Unrecognized or malformed model output is not treated as an allow decision.
            return True
        except Exception:
            # Documented safe degraded mode: explicit high-confidence term filter; provider outages
            # do not disable local checks or pretend that AI moderation was available.
            pass
    return fallback_blocks(text)
