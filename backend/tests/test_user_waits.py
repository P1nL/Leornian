import asyncio
from uuid import uuid4

import pytest

from leornian.agent_runtime.collaboration import Collaboration
from leornian.agent_runtime.user_waits import UserWait
from leornian.shared_kernel.errors import BusinessError


def test_same_message_survives_suspension_reconnect_and_duplicate_reply(database, session):
    wait = UserWait(database, session.actor.id, "session", "turn", "call")
    prompt = {"operation": "create", "name": "heading.md"}
    row = wait.start("original", "approval", prompt)
    assert (row["suspend_at"] - row["created_at"]).total_seconds() == 180
    assert wait.start("original", "approval", prompt)["id"] == row["id"]
    with pytest.raises(BusinessError, match="范围"):
        wait.start("original", "approval", {**prompt, "name": "other.md"})

    async def decide_later():
        incoming = asyncio.Queue()
        task = asyncio.create_task(wait.receive(row, incoming.get, seconds=0))
        while True:
            with database.transaction() as connection:
                suspended = wait.current(connection)
            if suspended["status"] == "suspended":
                break
            await asyncio.sleep(0.01)
        assert suspended["answer"] is None
        incoming.put_nowait({"text": "仅此一次"})
        assert await task == {"text": "仅此一次"}
    asyncio.run(asyncio.wait_for(decide_later(), timeout=5))
    resumed = UserWait(database, session.actor.id, "session", "turn", "call")
    assert resumed.answer({"text": "仅此一次"})["id"] == row["id"]
    with pytest.raises(BusinessError, match="已经收到"):
        resumed.answer({"text": "拒绝"})
    assert resumed.resolve({"written": True}) == {"written": True}
    assert resumed.resolve({"written": False}) == {"written": True}


def test_closed_session_cannot_restore_a_pending_approval(database, session):
    wait = UserWait(database, session.actor.id, "session", str(uuid4()), "call")
    row = wait.start("original", "approval", {"operation": "edit"})
    with database.transaction() as connection:
        Collaboration(connection, session.actor.id).end(wait.session, row["generation"])
    with pytest.raises(BusinessError, match="已结束"):
        wait.answer({"text": "允许"})
