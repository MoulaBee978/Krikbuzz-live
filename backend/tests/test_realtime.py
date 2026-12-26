import asyncio
import json
import time

from fastapi.testclient import TestClient

from app.main import app
from app.services.realtime import hub


class FakeSocket:
    def __init__(self, gate=None):
        self.messages = []
        self.gate = gate
        self.started = asyncio.Event()

    async def accept(self):
        return None

    async def send_text(self, text):
        if self.gate is not None and not self.messages:
            self.started.set()
            await self.gate.wait()
        self.messages.append(text)



def test_50_client_fanout_under_one_second():
    async def exercise():
        clients = [FakeSocket() for _ in range(50)]
        for client in clients:
            await hub.connect("load-test", client)
        started = time.monotonic()
        await hub.publish("load-test", {"type": "ball", "seq": 1, "runs": 4})
        elapsed = time.monotonic() - started
        assert elapsed < 1
        assert all(len(client.messages) == 1 for client in clients)
        for client in clients:
            await hub.disconnect("load-test", client)
    asyncio.run(exercise())


def test_replay_precedes_publish_during_reconnect():
    async def exercise():
        gate = asyncio.Event()
        client = FakeSocket(gate=gate)
        hub.replay_loader = lambda match_id, since: [
            {"type": "ball", "seq": 2},
            {"type": "ball", "seq": 3},
        ]
        replay = asyncio.create_task(hub.connect_with_replay("race-test", client, 1))
        await client.started.wait()
        live = asyncio.create_task(hub.publish("race-test", {"type": "ball", "seq": 4}))
        await asyncio.sleep(0)
        assert len(client.messages) == 0
        gate.set()
        await asyncio.gather(replay, live)
        assert [json.loads(message)["seq"] for message in client.messages] == [2, 3, 4]
        await hub.disconnect("race-test", client)
        hub.replay_loader = None
    asyncio.run(exercise())


def test_ws_endpoint_replays_missed_ball_in_order():
    hub.replay_loader = lambda match_id, since: [
        {"type": "ball", "seq": 9},
        {"type": "ball", "seq": 10},
    ]
    try:
        with TestClient(app) as client:
            with client.websocket_connect("/ws?matchId=demo&since=8") as socket:
                assert json.loads(socket.receive_text())["seq"] == 9
                assert json.loads(socket.receive_text())["seq"] == 10
    finally:
        hub.replay_loader = None
