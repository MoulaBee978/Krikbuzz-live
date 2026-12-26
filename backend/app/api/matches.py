import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db import SessionLocal, get_db
from app.models import Delivery, Innings, Match, User
from app.services.cricket import delivery_payload, scorecard
from app.services.realtime import hub
from app.services.simulator import deliver

router = APIRouter(prefix="/api/matches", tags=["matches"])


@router.get("")
def list_matches(db: Session = Depends(get_db)) -> list[dict]:
    matches = db.scalars(select(Match).order_by(Match.created_at.desc())).all()
    return [scorecard(db, match.id) for match in matches]


@router.get("/{match_id}/balls")
def list_balls(
    match_id: str,
    since: Annotated[int, Query(ge=0)] = 0,
    db: Session = Depends(get_db),
) -> dict:
    if db.get(Match, match_id) is None:
        raise HTTPException(status_code=404, detail="Match not found")
    balls = db.scalars(
        select(Delivery).where(Delivery.match_id == match_id, Delivery.sequence > since)
        .order_by(Delivery.sequence.asc())
    ).all()
    return {"balls": [delivery_payload(ball) for ball in balls]}


@router.post("/{match_id}/simulate")
async def simulate_ball(match_id: str, _: User = Depends(require_admin)) -> dict:
    payload = await asyncio.to_thread(deliver, match_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="Live match not found")
    await hub.publish(match_id, payload)
    return payload


async def _replay_rows(match_id: str, since: int) -> list[dict]:
    def load() -> list[dict]:
        with SessionLocal() as db:
            rows = db.scalars(select(Delivery).where(
                Delivery.match_id == match_id,
                Delivery.sequence > since,
            ).order_by(Delivery.sequence.asc())).all()
            return [delivery_payload(row) for row in rows]
    return await asyncio.to_thread(load)


