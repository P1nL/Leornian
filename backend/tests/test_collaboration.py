from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from leornian.agent_runtime.collaboration import Collaboration, WorkContext
from leornian.entrypoints.api import create_app
from leornian.platform.config import Settings
from leornian.shared_kernel.errors import BusinessError


def test_controls_are_independent_and_reject_old_sessions(database, workflow, session):
    app = create_app(Settings(database_url=database.url, workspace_home=""))
    client = TestClient(app, headers={"Authorization": f"Bearer {session.token}"})
    path = "/v1/collaboration"
    defaults = client.get(f"{path}/defaults").json()
    assert defaults == {"access": "work", "approval": "ask", "revision": 0}
    changed = {**defaults, "approval": "existing"}
    assert client.put(f"{path}/defaults", json=changed).json()["revision"] == 1
    assert client.put(f"{path}/defaults", json=defaults).status_code == 409
    key = str(uuid4())
    url = f"{path}/sessions/{key}?surface=course"
    assert client.get(url).json()["mode"] == "guide"
    change = {"expected_revision": 0, "defaults_revision": 1, "mode": "direct"}
    current = client.patch(url, json=change).json()
    assert current["approval"] == "existing" and current["access"] == "work"
    assert client.patch(url, json=change).status_code == 409
    assert client.patch(url, json={
        **change, "expected_revision": 1, "generation": current["generation"], "access": "read",
    }).json()["mode"] == "direct"
    assert client.get(url).json()["access"] == "read"
    other = workflow.create_session("Other learner")
    assert client.get(url, headers={"Authorization": f"Bearer {other.token}"}).json() == {
        **defaults, "mode": "guide", "generation": None, "defaults_revision": 0,
    }
    assert client.delete(f"{url}&generation={current['generation']}").status_code == 204
    assert client.get(url).json()["mode"] == "guide"
    assert client.patch(url, json={
        **change, "generation": current["generation"],
    }).status_code == 409


def test_work_context_never_moves_between_works(database, session):
    with database.transaction() as connection:
        preferences = Collaboration(connection, session.actor.id)
        assert preferences.mode("a", "work") == "direct"
        assert preferences.mode("b", "course_work") == "co_create"
        initial = WorkContext(work_id=uuid4(), path="a.md", revision="first")
        preferences.bind("a", initial)
        second = initial.model_copy(update={"revision": "second"})
        preferences.bind("a", second)
        assert preferences.context("a") == second
        assert preferences.context("b") is None
        with pytest.raises(BusinessError, match="对应作品"):
            preferences.bind("a", WorkContext(work_id=uuid4()))


def test_sign_out_expires_learner_sessions_and_waits_only(database, session, workflow):
    from leornian.agent_runtime.user_waits import UserWait

    other = workflow.create_session("Other learner")
    first = UserWait(database, session.actor.id, "work", "turn", "choice")
    second = UserWait(database, other.actor.id, "work", "other", "choice")
    first.start("first", "approval", {"operation": str(uuid4())})
    second.start("second", "approval", {"operation": str(uuid4())})
    workflow.end_session(session.token)
    workflow.end_session(session.token)
    with pytest.raises(BusinessError, match="已结束"):
        first.answer({"text": "仅此一次"})
    assert second.pending()["status"] == "waiting"
