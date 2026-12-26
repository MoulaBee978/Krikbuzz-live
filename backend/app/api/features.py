import asyncio
import time
import threading
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db import get_db
from app.models import ChatMessage, Delivery, Innings, Match, Prediction, PredictionResult, User
from app.schemas_features import AskCreate, ChatCreate, PredictionCreate
from app.services.moderation import is_abusive
from app.services.grounded_qa import generate_grounded_explanation
from app.services.predictions import create_prediction
from app.services.realtime import hub

router = APIRouter(prefix="/api/matches", tags=["fan features"])
_chat_times: dict[int, deque[float]] = defaultdict(deque)
_chat_lock = threading.Lock()


@router.post("/{match_id}/predictions", status_code=status.HTTP_201_CREATED)
def make_prediction(
    match_id: str,
    payload: PredictionCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if db.get(Match, match_id) is None:
        raise HTTPException(status_code=404, detail="Match not found")
    try:
        prediction = create_prediction(db, user.id, match_id, payload.innings, payload.over, payload.bucket)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except Exception as exc:
        db.rollback()
        if "uq_prediction_user_over" in str(exc) or "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="You already predicted this over") from None
        raise
    return {"id": prediction.id, "innings": prediction.innings_number, "over": prediction.over_number, "bucket": prediction.bucket}


@router.get("/{match_id}/leaderboard")
def leaderboard(match_id: str, db: Session = Depends(get_db)):
    if db.get(Match, match_id) is None:
        raise HTTPException(status_code=404, detail="Match not found")
    rows = db.execute(
        select(User.id, User.name, func.coalesce(func.sum(PredictionResult.points), 0).label("points"))
        .join(Prediction, Prediction.user_id == User.id)
        .outerjoin(PredictionResult, PredictionResult.prediction_id == Prediction.id)
        .where(Prediction.match_id == match_id)
        .group_by(User.id, User.name)
        .order_by(func.coalesce(func.sum(PredictionResult.points), 0).desc(), User.name.asc())
    ).all()
    return {"leaderboard": [{"user_id": row.id, "name": row.name, "points": int(row.points)} for row in rows]}


@router.post("/{match_id}/chat", status_code=status.HTTP_201_CREATED)
async def post_chat(
    match_id: str,
    payload: ChatCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if db.get(Match, match_id) is None:
        raise HTTPException(status_code=404, detail="Match not found")
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Message cannot be blank")
    if await is_abusive(text):
        raise HTTPException(status_code=422, detail="Message blocked by chat moderation")
    now = time.monotonic()
    with _chat_lock:
        times = _chat_times[user.id]
        while times and now - times[0] >= 10:
            times.popleft()
        if not times:
            _chat_times.pop(user.id, None)
            times = _chat_times[user.id]
        if len(times) >= 5:
            raise HTTPException(status_code=429, detail="Maximum 5 messages per 10 seconds")
        times.append(now)
    message = ChatMessage(match_id=match_id, user_id=user.id, text=text)
    db.add(message)
    db.commit()
    db.refresh(message)
    event = {"type": "chat", "id": message.id, "match_id": match_id, "user": user.name, "text": message.text, "created_at": message.created_at.isoformat() if message.created_at else None}
    await hub.publish(match_id, event)
    return event


@router.get("/{match_id}/chat")
def get_chat(match_id: str, db: Session = Depends(get_db)):
    if db.get(Match, match_id) is None:
        raise HTTPException(status_code=404, detail="Match not found")
    messages = db.scalars(select(ChatMessage).where(ChatMessage.match_id == match_id).order_by(ChatMessage.created_at.desc()).limit(50)).all()
    return {"messages": [{"id": message.id, "user": message.user.name, "text": message.text, "created_at": message.created_at.isoformat() if message.created_at else None} for message in reversed(messages)]}


@router.post("/{match_id}/ask")
async def ask_match(
    match_id: str,
    payload: AskCreate,
    db: Session = Depends(get_db),
):
    match = db.get(Match, match_id)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    question = payload.question.lower()
    current = db.scalar(select(Innings).where(Innings.match_id == match_id, Innings.number == match.current_innings))
    if any(term in question for term in ("top scorer", "highest scorer", "most runs")):
        rows = db.execute(
            select(Delivery.batter_name, func.sum(Delivery.batter_runs).label("runs"))
            .where(Delivery.match_id == match_id, Delivery.innings_number == (current.number if current else 0))
            .group_by(Delivery.batter_name).order_by(func.sum(Delivery.batter_runs).desc()).limit(1)
        ).first()
        answer = f"Verified from innings {current.number} deliveries: {rows.batter_name} leads with {rows.runs} runs." if rows and rows.runs else "That information is not available in the stored match data yet."
    elif any(term in question for term in ("score", "runs", "wickets", "overs", "run rate")):
        if current is None:
            answer = "That information is not available in the stored match data yet."
        else:
            overs = f"{current.legal_balls // 6}.{current.legal_balls % 6}"
            rate = round(current.runs / (current.legal_balls / 6), 2) if current.legal_balls else 0
            answer = f"Verified innings {current.number}: {current.runs}/{current.wickets} in {overs} overs (run rate {rate:.2f})."
    elif any(term in question for term in ("recent", "last ball", "last delivery")):
        rows = db.scalars(select(Delivery).where(Delivery.match_id == match_id).order_by(Delivery.sequence.desc()).limit(5)).all()
        if not rows:
            answer = "No deliveries are available in the stored match data yet."
        else:
            items = [f"{row.over_number}.{row.ball_number}: {row.runs} run(s){', wicket' if row.wicket else ''}" for row in reversed(rows)]
            answer = "Verified recent deliveries: " + "; ".join(items) + "."
    elif any(term in question for term in ("innings summary", "innings highlights", "summarize the innings")):
        summary_innings = db.scalar(select(Innings).where(Innings.match_id == match_id).order_by(Innings.number.desc()).limit(1))
        if summary_innings is None:
            answer = "That information is not available in the stored match data yet."
        else:
            deliveries = db.scalars(select(Delivery).where(
                Delivery.match_id == match_id,
                Delivery.innings_number == summary_innings.number,
            )).all()
            boundaries = sum(1 for delivery in deliveries if delivery.runs == 4 or delivery.runs == 6)
            highest = db.execute(
                select(Delivery.batter_name, func.sum(Delivery.batter_runs).label("runs"))
                .where(Delivery.match_id == match_id, Delivery.innings_number == summary_innings.number)
                .group_by(Delivery.batter_name).order_by(func.sum(Delivery.batter_runs).desc()).limit(1)
            ).first()
            top_line = f"{highest.batter_name} top-scored with {highest.runs} runs" if highest else "no batter runs are recorded"
            overs = f"{summary_innings.legal_balls // 6}.{summary_innings.legal_balls % 6}"
            answer = (
                f"Verified innings {summary_innings.number} summary: "
                f"1) {summary_innings.runs}/{summary_innings.wickets} in {overs} overs; "
                f"2) {top_line}; "
                f"3) {boundaries} boundary delivery/deliveries were recorded."
            )
    elif "leaderboard" in question or "prediction points" in question:
        rows = db.execute(
            select(User.name, func.coalesce(func.sum(PredictionResult.points), 0).label("points"))
            .join(Prediction, Prediction.user_id == User.id)
            .outerjoin(PredictionResult, PredictionResult.prediction_id == Prediction.id)
            .where(Prediction.match_id == match_id).group_by(User.id, User.name)
            .order_by(func.sum(PredictionResult.points).desc()).limit(3)
        ).all()
        answer = "Verified prediction leaderboard: " + "; ".join(f"{row.name} {int(row.points)} points" for row in rows) + "." if rows else "The prediction leaderboard is not available yet."
    else:
        answer = "I can answer from stored match data about the current score, wickets, overs, top scorer, recent deliveries, or prediction leaderboard. That information is not available for this question."
    generated = await generate_grounded_explanation(payload.question, answer)
    if generated and generated != answer:
        return {"answer": f"Verified facts: {answer}\nGenerated wording (checked against those facts): {generated}"}
    return {"answer": answer}
