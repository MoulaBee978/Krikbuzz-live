from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Delivery, Innings, Match


def seed_demo_match(db: Session) -> None:
    if db.get(Match, "demo"):
        return
    match = Match(id="demo", home_team="India", away_team="Australia", status="live", current_innings=1)
    match.innings.append(Innings(number=1, batting_team="India"))
    db.add(match)
    db.commit()


def ensure_live_innings(db: Session, match: Match) -> Innings | None:
    """Resolve the active innings without restarting a completed two-innings match."""
    if match.status == "completed":
        return None
    return db.scalar(select(Innings).where(
        Innings.match_id == match.id,
        Innings.number == match.current_innings,
    ).with_for_update())


def scorecard(db: Session, match_id: str) -> dict:
    match = db.get(Match, match_id)
    if match is None:
        return {}
    innings_data = []
    for innings in sorted(match.innings, key=lambda row: row.number):
        innings_data.append({
            "innings": innings.number,
            "batting_team": innings.batting_team,
            "runs": innings.runs,
            "wickets": innings.wickets,
            "legal_balls": innings.legal_balls,
            "overs": f"{innings.legal_balls // 6}.{innings.legal_balls % 6}",
            "run_rate": round(innings.runs / (innings.legal_balls / 6), 2) if innings.legal_balls else 0.0,
        })
    return {
        "id": match.id,
        "home_team": match.home_team,
        "away_team": match.away_team,
        "status": match.status,
        "current_innings": match.current_innings,
        "innings": innings_data,
    }


def next_sequence(db: Session, match_id: str, innings_number: int) -> int:
    current = db.scalar(select(func.max(Delivery.sequence)).where(Delivery.match_id == match_id))
    return (current or 0) + 1


def delivery_payload(delivery: Delivery) -> dict:
    return {
        "type": "ball",
        "id": delivery.id,
        "match_id": delivery.match_id,
        "innings": delivery.innings_number,
        "seq": delivery.sequence,
        "over": delivery.over_number,
        "ball": delivery.ball_number,
        "runs": delivery.runs,
        "batter": delivery.batter_name,
        "batter_runs": delivery.batter_runs,
        "extras": delivery.extras,
        "extra_type": delivery.extra_type,
        "wicket": delivery.wicket,
        "legal_delivery": delivery.legal_delivery,
        "timestamp": delivery.timestamp.isoformat() if delivery.timestamp else None,
        "commentary_status": delivery.commentary_status,
        "commentary": delivery.commentary,
    }
