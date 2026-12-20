from fastapi.testclient import TestClient
from test_deeptutor_browser import workspace_home as workspace_home

from leornian.entrypoints.api import create_app
from leornian.platform.config import Settings


def test_workspace_calendar_and_task_blocks(workspace_home, monkeypatch):
    from deeptutor.api.routers import tools
    from deeptutor.runtime.registry import tool_registry
    from deeptutor.services.cron import service as cron_service
    from deeptutor.tools.builtin_specs import BUILTIN_TOOL_SPEC_BY_NAME

    monkeypatch.setattr(cron_service, "_service", None)
    monkeypatch.setattr(tool_registry, "_default_registry", None)
    monkeypatch.setattr(tool_registry, "_default_plugin_scope", None)
    monkeypatch.setattr(tools, "BUILTIN_TOOL_TYPES", tools.BUILTIN_TOOL_TYPES)
    fetch_spec = BUILTIN_TOOL_SPEC_BY_NAME["web_fetch"]
    monkeypatch.setitem(BUILTIN_TOOL_SPEC_BY_NAME, fetch_spec.name, fetch_spec)

    app = create_app(Settings(workspace_home=str(workspace_home)))
    bounds = {"start": "2027-01-11T00:00:00Z", "end": "2027-01-18T00:00:00Z"}

    with TestClient(app) as client:
        assert client.get("/api/calendar/calendars").status_code == 403
        client.headers["X-Leornian-Workspace"] = (workspace_home / ".course-bridge-key").read_text(
            encoding="ascii"
        )
        modules = client.get("/api/modules")
        assert modules.is_success, modules.text
        calendar = next(row for row in modules.json()["modules"] if row["id"] == "calendar")
        assert calendar["ready"], calendar["issues"]

        calendars = client.get("/api/calendar/calendars")
        assert calendars.is_success, calendars.text
        assert any(entry["is_default"] for entry in calendars.json()["calendars"])

        board = client.post("/api/task-board/cards", json={"title": "Review notes"})
        assert board.status_code == 201, board.text
        [card] = board.json()["cards"]
        event = client.post(
            "/api/calendar/events",
            json={
                "title": card["title"],
                "start": "2027-01-12T10:00:00Z",
                "end": "2027-01-12T11:00:00Z",
                "task_id": card["id"],
            },
        )
        assert event.status_code == 201, event.text
        events = client.get("/api/calendar/events", params=bounds)
        assert events.is_success, events.text
        [occurrence] = events.json()["occurrences"]
        assert occurrence["event_id"] == event.json()["event"]["id"]
        assert occurrence["task_id"] == card["id"]

        blocks = client.get("/api/calendar/task-blocks")
        assert blocks.is_success, blocks.text
        assert blocks.json() == {card["id"]: 1}
        layers = client.get("/api/calendar/layers", params=bounds)
        assert layers.is_success, layers.text
        assert layers.json()["workspace_id"] == ""
