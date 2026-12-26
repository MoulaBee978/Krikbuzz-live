from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Delivery, Innings, Match, Prediction, PredictionResult

BUCKETS = ["0-5", "6-10", "11+"]


def bucket_for_runs(runs: int) -> str:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_points(predicted: str, actual: str) -> int:
    distance = abs(BUCKETS.index(predicted) - BUCKETS.index(actual))
    return 10 if distance == 0 else 3 if distance == 1 else 0


def create_prediction(db: Session, user_id: int, match_id: str, innings_number: int, over_number: int, bucket: str) -> Prediction:
    innings = db.scalar(select(Innings).where(
        Innings.match_id == match_id,
        Innings.number == innings_number,
    ).with_for_update())
    match = db.get(Match, match_id)
    if innings is None or match is None:
        raise ValueError("Innings not found")
    if match.status != "live" or match.current_innings != innings_number:
        raise ValueError("Predictions are only open for the live innings")
    if innings.legal_balls >= 120 or over_number > 20:
        raise ValueError("Predictions are closed for this innings")
    # Accept only the next unstarted over. Existence of any legal or illegal delivery locks it.
    current_over = innings.legal_balls // 6 + 1
    if over_number != current_over:
        raise ValueError("Predictions are only open for the next over")
    started = db.scalar(select(Delivery.id).where(
        Delivery.match_id == match_id,
        Delivery.innings_number == innings_number,
        Delivery.over_number == over_number,
    ).limit(1))
    if started is not None:
        raise ValueError("Predictions are locked because the over has started")
    prediction = Prediction(
        user_id=user_id,
        match_id=match_id,
        innings_number=innings_number,
        over_number=over_number,
        bucket=bucket,
    )
    db.add(prediction)
    db.commit()
    db.refresh(prediction)
    return prediction


def score_completed_over(db: Session, match_id: str, innings_number: int, over_number: int) -> None:
    rows = db.scalars(select(Delivery).where(
        Delivery.match_id == match_id,
        Delivery.innings_number == innings_number,
        Delivery.over_number == over_number,
    )).all()
    if not rows or not any(row.legal_delivery and row.ball_number == 6 for row in rows):
        return
    actual = bucket_for_runs(sum(row.runs for row in rows))
    predictions = db.scalars(select(Prediction).where(
        Prediction.match_id == match_id,
        Prediction.innings_number == innings_number,
        Prediction.over_number == over_number,
    )).all()
    for prediction in predictions:
        existing = db.scalar(select(PredictionResult).where(PredictionResult.prediction_id == prediction.id))
        if existing is None:
            db.add(PredictionResult(
                prediction_id=prediction.id,
                actual_bucket=actual,
                points=score_points(prediction.bucket, actual),
            ))
    db.commit()
