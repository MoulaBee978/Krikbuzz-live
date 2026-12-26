import asyncio
import logging
import random
import threading
from dataclasses import dataclass
from sqlalchemy.orm import Session

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Delivery, Innings, Match
from app.services.cricket import delivery_payload, ensure_live_innings, next_sequence
from app.services.predictions import score_completed_over
from app.services.realtime import hub

logger = logging.getLogger(__name__)
_delivery_lock = threading.Lock()


@dataclass(frozen=True)
class Outcome:
    runs: int
    extras: int = 0
    extra_type: str | None = None
    wicket: bool = False
    legal: bool = True


def choose_outcome(rng: random.Random | None = None) -> Outcome:
    rng = rng or random
    roll = rng.random()
    if roll < 0.035:
        return Outcome(1, extras=1, extra_type="wide", legal=False)
    if roll < 0.05:
        return Outcome(1, extras=1, extra_type="no_ball", legal=False)
    if roll < 0.08:
        return Outcome(1, extras=1, extra_type="bye")
    if roll < 0.105:
        return Outcome(0, wicket=True)
    return Outcome(rng.choices([0, 1, 2, 3, 4, 6], weights=[25, 38, 12, 2, 17, 6])[0])


def _deliver_with_session(db: Session, match_id: str, outcome: Outcome | None = None) -> dict | None:
    match = db.scalar(select(Match).where(Match.id == match_id).with_for_update())
    if match is None:
        return None
    innings = ensure_live_innings(db, match)
    if innings is None:
        return None
    outcome = outcome or choose_outcome()
    batters = ["A. Sharma", "V. Kohli", "S. Iyer", "R. Jadeja"] if innings.batting_team == match.home_team else ["D. Warner", "S. Smith", "M. Labuschagne", "G. Maxwell"]
    batter = random.choice(batters)
    batter_runs = 0 if outcome.extra_type == "bye" else max(0, outcome.runs - outcome.extras)
    sequence = next_sequence(db, match_id, innings.number)
    legal_ball_number = innings.legal_balls % 6 + 1
    over_number = innings.legal_balls // 6 + 1
    delivery = Delivery(
        match_id=match_id,
        innings_id=innings.id,
        innings_number=innings.number,
        sequence=sequence,
        over_number=over_number,
        ball_number=legal_ball_number,
        runs=outcome.runs,
        batter_name=batter,
        batter_runs=batter_runs,
        extras=outcome.extras,
        extra_type=outcome.extra_type,
        wicket=outcome.wicket,
        legal_delivery=outcome.legal,
        commentary_status="pending",
    )
    innings.runs += outcome.runs
    innings.wickets += int(outcome.wicket)
    innings.legal_balls += int(outcome.legal)
    db.add(delivery)
    db.commit()
    db.refresh(delivery)
    if delivery.legal_delivery and delivery.ball_number == 6:
        score_completed_over(db, match_id, innings.number, delivery.over_number)
    if innings.legal_balls >= 120 or innings.wickets >= 10:
        if innings.number % 2 == 1:
            match.current_innings = innings.number + 1
            match.innings.append(Innings(number=innings.number + 1, batting_team=match.away_team))
        else:
            match.status = "completed"
        db.commit()
    return delivery_payload(delivery)


def deliver(match_id: str = "demo", outcome: Outcome | None = None, db_session: Session | None = None) -> dict | None:
    """Persist a delivery; accepts an injected session for tests and transactions."""
    if db_session is not None:
        return _deliver_with_session(db_session, match_id, outcome)
    with _delivery_lock, SessionLocal() as db:
        return _deliver_with_session(db, match_id, outcome)


async def run_demo_simulator(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            payload = await asyncio.to_thread(deliver, "demo")
            if payload:
                # Store first and publish immediately. Commentary is attached asynchronously elsewhere.
                await hub.publish("demo", payload)
                from app.services.commentary import add_commentary
                asyncio.create_task(add_commentary("demo", payload))
        except Exception:
            logger.exception("Demo simulator delivery failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=2.2)
        except TimeoutError:
            pass
