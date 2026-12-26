import asyncio

from sqlalchemy import select

from app.models import Innings, Match, Prediction, PredictionResult, User
from app.services.commentary import fallback_commentary, generate_commentary
from app.services.moderation import fallback_blocks, is_abusive
from app.services.predictions import score_completed_over
from app.services.simulator import Outcome, deliver


def test_fallback_moderation_and_commentary_are_safe(monkeypatch):
    from app.core.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_api_key", None)
    assert fallback_blocks("go die")
    assert not fallback_blocks("Great shot, what a game")
    assert asyncio.run(is_abusive("go die")) is True
    assert asyncio.run(generate_commentary({"runs": 4, "wicket": False})) == "Timed beautifully; races away for four."
    assert "wicket" in fallback_commentary({"wicket": True}).lower()


def test_prediction_is_scored_once_when_over_finishes(db_session):
    user = User(email="scorer@example.com", name="Scorer", password_hash="not-used", role="fan")
    match = Match(id="score-demo", home_team="India", away_team="Australia", status="live", current_innings=1)
    innings = Innings(number=1, batting_team="India")
    match.innings.append(innings)
    db_session.add_all([user, match])
    db_session.commit()
    prediction = Prediction(user_id=user.id, match_id=match.id, innings_number=1, over_number=1, bucket="6-10")
    db_session.add(prediction)
    db_session.commit()
    for _ in range(5):
        deliver(match.id, Outcome(runs=1), db_session)
    final_ball = deliver(match.id, Outcome(runs=2), db_session)
    assert final_ball["ball"] == 6
    result = db_session.scalar(select(PredictionResult).where(PredictionResult.prediction_id == prediction.id))
    assert result is not None
    assert result.actual_bucket == "6-10"
    assert result.points == 10
    score_completed_over(db_session, match.id, 1, 1)
    assert len(db_session.scalars(select(PredictionResult).where(PredictionResult.prediction_id == prediction.id)).all()) == 1


def test_grounded_explanation_rejects_unverified_facts():
    from app.services.grounded_qa import contains_only_supported_tokens

    facts = "Verified innings 1: 42/2 in 6.0 overs (run rate 7.00)."
    assert contains_only_supported_tokens("Verified innings 1 is 42/2 in 6.0 overs.", facts)
    assert not contains_only_supported_tokens("Verified innings 1 is 142/2 in 6.0 overs.", facts)
    assert not contains_only_supported_tokens("India scored 42/2 in 6.0 overs.", facts)


def test_moderation_fails_closed_on_unknown_provider_output(monkeypatch):
    from app.core.config import get_settings
    from app.services import moderation

    monkeypatch.setattr(get_settings(), "gemini_api_key", "configured")

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "uncertain"}]}}]}

    class Client:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            return Response()

    import httpx
    monkeypatch.setattr(httpx, "AsyncClient", Client)
    assert asyncio.run(moderation.is_abusive("ordinary fan message")) is True
