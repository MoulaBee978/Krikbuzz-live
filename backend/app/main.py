import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.auth import router as auth_router
from app.api.features import router as features_router
from app.api.matches import router as matches_router
from app.core.config import get_settings
from app.db import SessionLocal, get_db
from app.schemas import HealthResponse
from app.services.cricket import seed_demo_match
from app.services.realtime import hub
from app.services.auth import hash_password
from app.services.simulator import run_demo_simulator
from app.models import User

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.app_env == "test":
        yield
        return
    migration_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(migration_config, "head")
    with SessionLocal() as db:
        seed_demo_match(db)
        if settings.admin_email and settings.admin_password:
            email = settings.admin_email.strip().lower()
            admin = db.scalar(select(User).where(User.email == email))
            if admin is None:
                db.add(User(email=email, name="Krikbuzz Admin", password_hash=hash_password(settings.admin_password), role="admin"))
                db.commit()
        if settings.demo_fan_email and settings.demo_fan_password:
            email = settings.demo_fan_email.strip().lower()
            demo_fan = db.scalar(select(User).where(User.email == email))
            if demo_fan is None:
                db.add(User(email=email, name="Demo Fan", password_hash=hash_password(settings.demo_fan_password), role="fan"))
                db.commit()
    stop_event = asyncio.Event()
    simulator = asyncio.create_task(run_demo_simulator(stop_event))
    yield
    stop_event.set()
    await simulator


app = FastAPI(title="Krikbuzz Live API", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(auth_router)
app.include_router(matches_router)
app.include_router(features_router)


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {
        "name": "Krikbuzz Live API",
        "status": "ok",
        "health": "/api/health",
        "docs": "/docs",
    }


@app.get("/api")
@app.get("/api/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)) -> HealthResponse:
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return HealthResponse(status="ok")


@app.websocket("/ws")
async def match_websocket(websocket: WebSocket, matchId: str = "demo", since: int = 0):
    match_id = matchId.strip()
    if not match_id or since < 0:
        await websocket.close(code=1008, reason="Invalid matchId or since sequence")
        return
    await hub.connect_with_replay(match_id, websocket, since)
    try:
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive_text(), timeout=25)
                if message.lower() == "ping":
                    await websocket.send_text('{"type":"pong"}')
            except TimeoutError:
                await websocket.send_text('{"type":"heartbeat"}')
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await hub.disconnect(match_id, websocket)
