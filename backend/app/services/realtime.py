import asyncio
import json
from collections import defaultdict
from typing import Any, Callable

from fastapi import WebSocket
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Delivery
from app.services.cricket import delivery_payload


class MatchHub:
    """Single-process fanout hub. Its interface is intentionally transport-neutral for Redis later."""

    def __init__(self) -> None:
        self._clients: dict[str, set[WebSocket]] = defaultdict(set)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._last_seq: dict[WebSocket, int] = {}
        self.replay_loader: Callable[[str, int], list[dict[str, Any]]] | None = None

    async def connect(self, match_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._locks[match_id]:
            self._clients[match_id].add(websocket)

    async def disconnect(self, match_id: str, websocket: WebSocket) -> None:
        async with self._locks[match_id]:
            self._clients[match_id].discard(websocket)
            self._last_seq.pop(websocket, None)
            if not self._clients[match_id]:
                self._clients.pop(match_id, None)
                self._locks.pop(match_id, None)

    async def publish(self, match_id: str, message: dict[str, Any]) -> None:
        serialized = json.dumps(message, separators=(",", ":"), default=str)
        async with self._locks[match_id]:
            clients = tuple(self._clients.get(match_id, ()))
            eligible: list[WebSocket] = []
            for client in clients:
                seq = message.get("seq") if message.get("type") == "ball" else None
                if seq is not None and seq <= self._last_seq.get(client, 0):
                    continue
                eligible.append(client)

            async def send(client: WebSocket) -> bool:
                try:
                    await asyncio.wait_for(client.send_text(serialized), timeout=0.8)
                    seq = message.get("seq") if message.get("type") == "ball" else None
                    if seq is not None:
                        self._last_seq[client] = seq
                    return True
                except Exception:
                    return False

            results = await asyncio.gather(*(send(client) for client in eligible))
            stale = [client for client, succeeded in zip(eligible, results, strict=True) if not succeeded]
            for client in stale:
                self._clients[match_id].discard(client)
                self._last_seq.pop(client, None)

    async def connect_with_replay(self, match_id: str, websocket: WebSocket, since: int) -> None:
        await websocket.accept()
        # Hold the same lock used by publish across replay and subscription. Events
        # committed before the snapshot are replayed; later publishes wait their turn.
        async with self._locks[match_id]:
            def read_missed() -> list[dict[str, Any]]:
                if self.replay_loader is not None:
                    return self.replay_loader(match_id, since)
                with SessionLocal() as db:
                    records = db.scalars(
                        select(Delivery).where(
                            Delivery.match_id == match_id,
                            Delivery.sequence > since,
                        ).order_by(Delivery.sequence.asc())
                    ).all()
                    return [delivery_payload(row) for row in records]

            missed = await asyncio.to_thread(read_missed)
            last_seq = since
            for event in missed:
                await asyncio.wait_for(
                    websocket.send_text(json.dumps(event, separators=(",", ":"), default=str)),
                    timeout=0.8,
                )
                last_seq = max(last_seq, int(event["seq"]))
            self._clients[match_id].add(websocket)
            self._last_seq[websocket] = last_seq


hub = MatchHub()
