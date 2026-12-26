import asyncio
import random

from app.core.config import get_settings


def fallback_commentary(ball: dict) -> str:
    runs = int(ball.get("runs", 0))
    if ball.get("wicket"):
        return "Gone! A wicket falls." 
    if ball.get("extra_type") == "wide":
        return "Wide down the leg side; an extra run." 
    if ball.get("extra_type") == "no_ball":
        return "No-ball called; an extra run and free hit coming." 
    if ball.get("extra_type") == "bye":
        return "They scamper a bye." 
    if runs == 6:
        return "Launched high and over the rope for six!"
    if runs == 4:
        return "Timed beautifully; races away for four."
    if runs == 0:
        return "A dot ball; the bowler holds the line."
    return f"They take {runs} run{'s' if runs != 1 else ''}."


async def generate_commentary(ball: dict) -> str:
    """Use Gemini when configured; deterministic factual template is the fail-safe."""
    settings = get_settings()
    api_key = getattr(settings, "gemini_api_key", None)
    if not api_key:
        return fallback_commentary(ball)
    try:
        import httpx
        prompt = (
            "Write one short cricket commentary line using only these verified delivery facts. "
            "Do not add players, teams, stats, or events. Facts: "
            f"runs={ball.get('runs')}, extras={ball.get('extras')}, "
            f"extra_type={ball.get('extra_type')}, wicket={ball.get('wicket')}, "
            f"over={ball.get('over')}, ball={ball.get('ball')}."
        )
        async with httpx.AsyncClient(timeout=4.0) as client:
            response = await client.post(
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
                params={"key": api_key},
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2, "maxOutputTokens": 70}},
            )
            response.raise_for_status()
            body = response.json()
        text = body["candidates"][0]["content"]["parts"][0]["text"].strip()
        return text[:240] or fallback_commentary(ball)
    except Exception:
        return fallback_commentary(ball)


async def add_commentary(match_id: str, ball: dict) -> None:
    """Generate and persist commentary without blocking delivery persistence or fanout."""
    line = await generate_commentary(ball)

    def persist() -> None:
        from sqlalchemy import select
        from app.db import SessionLocal
        from app.models import Delivery
        with SessionLocal() as db:
            record = db.scalar(select(Delivery).where(
                Delivery.match_id == match_id,
                Delivery.innings_number == ball["innings"],
                Delivery.sequence == ball["seq"],
            ))
            if record:
                record.commentary = line
                record.commentary_status = "ready"
                db.commit()

    await asyncio.to_thread(persist)
    from app.services.realtime import hub
    await hub.publish(match_id, {"type": "commentary", "seq": ball["seq"], "commentary": line})
