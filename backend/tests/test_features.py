from sqlalchemy import select

from app.models import Delivery, Innings, Match, Prediction, User
from app.services.cricket import scorecard
from app.services.predictions import bucket_for_runs, score_points
from app.services.simulator import Outcome, choose_outcome, deliver


def add_match(db):
    match = Match(id="demo", home_team="India", away_team="Australia", status="live", current_innings=1)
    match.innings.append(Innings(number=1, batting_team="India"))
    db.add(match)
    db.commit()
    return match


def test_prediction_bucket_scoring():
    assert bucket_for_runs(5) == "0-5"
    assert bucket_for_runs(6) == "6-10"
    assert bucket_for_runs(11) == "11+"
    assert score_points("0-5", "0-5") == 10
    assert score_points("0-5", "6-10") == 3
    assert score_points("0-5", "11+") == 0


def test_prediction_lock_and_duplicate_constraint(client, db_session):
    signup = client.post("/api/auth/signup", json={"email": "one@example.com", "password": "long-password-123", "name": "One"}).json()
    token = signup["token"]
    add_match(db_session)
    user = db_session.scalar(select(User).where(User.email == "one@example.com"))
    first = client.post("/api/matches/demo/predictions", headers={"Authorization": f"Bearer {token}"}, json={"innings": 1, "over": 1, "bucket": "0-5"})
    assert first.status_code == 201
    duplicate = client.post("/api/matches/demo/predictions", headers={"Authorization": f"Bearer {token}"}, json={"innings": 1, "over": 1, "bucket": "6-10"})
    assert duplicate.status_code == 409
    assert db_session.scalar(select(Prediction).where(Prediction.user_id == user.id)) is not None


def test_simulator_calculates_legal_balls_and_sequence(db_session):
    add_match(db_session)
    wide = deliver("demo", Outcome(runs=1, extras=1, extra_type="wide", legal=False), db_session)
    legal = deliver("demo", Outcome(runs=4), db_session)
    assert wide["seq"] == 1 and wide["ball"] == 1 and wide["legal_delivery"] is False
    assert legal["seq"] == 2 and legal["ball"] == 1 and legal["over"] == 1
    card = scorecard(db_session, "demo")["innings"][0]
    assert (card["runs"], card["wickets"], card["legal_balls"], card["overs"], card["run_rate"]) == (5, 0, 1, "0.1", 30.0)


def test_prediction_rejected_after_over_starts(client, db_session):
    result = client.post("/api/auth/signup", json={"email": "fan2@example.com", "password": "long-password-123", "name": "Fan"}).json()
    add_match(db_session)
    deliver("demo", Outcome(runs=0), db_session)
    response = client.post(
        "/api/matches/demo/predictions",
        headers={"Authorization": f"Bearer {result['token']}"},
        json={"innings": 1, "over": 1, "bucket": "0-5"},
    )
    assert response.status_code == 409


def test_prediction_rejected_for_non_current_innings_or_limit(client, db_session):
    signup = client.post("/api/auth/signup", json={"email": "innings@example.com", "password": "long-password-123", "name": "Fan"}).json()
    match = add_match(db_session)
    match.innings.append(Innings(number=2, batting_team="Australia"))
    db_session.commit()
    headers = {"Authorization": f"Bearer {signup['token']}"}
    wrong_innings = client.post("/api/matches/demo/predictions", headers=headers, json={"innings": 2, "over": 1, "bucket": "0-5"})
    assert wrong_innings.status_code == 409
    first_innings = db_session.scalar(select(Innings).where(Innings.match_id == "demo", Innings.number == 1))
    first_innings.legal_balls = 120
    db_session.commit()
    over_limit = client.post("/api/matches/demo/predictions", headers=headers, json={"innings": 1, "over": 21, "bucket": "0-5"})
    assert over_limit.status_code == 409


def test_ask_match_only_returns_available_facts(client, db_session):
    add_match(db_session)
    deliver("demo", Outcome(runs=4), db_session)
    response = client.post("/api/matches/demo/ask", json={"question": "What is the current score?"})
    assert response.status_code == 200
    assert "4/0" in response.json()["answer"]
    unknown = client.post("/api/matches/demo/ask", json={"question": "What is the pitch temperature?"})
    assert "not available" in unknown.json()["answer"]


def test_chat_rate_limit_and_moderation(client, db_session):
    from app.api.features import _chat_times
    _chat_times.clear()
    result = client.post("/api/auth/signup", json={"email": "talker@example.com", "password": "long-password-123", "name": "Talker"}).json()
    add_match(db_session)
    headers = {"Authorization": f"Bearer {result['token']}"}
    for index in range(5):
        response = client.post("/api/matches/demo/chat", headers=headers, json={"text": f"Ball {index} is exciting"})
        assert response.status_code == 201
    limited = client.post("/api/matches/demo/chat", headers=headers, json={"text": "One more"})
    assert limited.status_code == 429
    blocked = client.post("/api/matches/demo/chat", headers=headers, json={"text": "go die"})
    assert blocked.status_code == 422


def test_simulate_requires_admin(client):
    signup = client.post("/api/auth/signup", json={"email": "fan3@example.com", "password": "long-password-123", "name": "Fan"}).json()
    response = client.post("/api/matches/demo/simulate", headers={"Authorization": f"Bearer {signup['token']}"})
    assert response.status_code == 403


def test_chat_rejects_whitespace_message(client, db_session):
    result = client.post("/api/auth/signup", json={"email": "blankchat@example.com", "password": "long-password-123", "name": "Fan"}).json()
    add_match(db_session)
    response = client.post(
        "/api/matches/demo/chat",
        headers={"Authorization": f"Bearer {result['token']}"},
        json={"text": "   "},
    )
    assert response.status_code == 422
