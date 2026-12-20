import asyncio
import json
from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

from deeptutor.services.llm.metrics import CallMeasurement, TurnUsage
from deeptutor.services.llm.usage_ledger import ledger_path, record_call
from deeptutor.services.session import get_session_store
from deeptutor.services.workspace import get_content_workspace_service
from deeptutor.services.workspace.context import workspace_context
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from test_deeptutor_browser import workspace_home as workspace_home

from leornian.entrypoints.api import create_app
from leornian.entrypoints.workspace_service_usage import _meter, _resolver
from leornian.entrypoints.workspace_usage import _course_record, _report
from leornian.platform.config import Settings
from leornian.platform.service_pricing import service_estimate, service_snapshot


def test_service_prices_keep_units_and_unknown_receipts_separate():
    records = []
    for service, unit, quantity, price, expected in (
        ("ocr", "pages", 2, 2, 4), ("rerank", "requests", 1, 2, .002),
        ("embedding", "tokens", 300, 5, .0015), ("stt", "audio_seconds", 90, 2, 3),
        ("tts", "characters", 500, 2, 1), ("videogen", "video_seconds", 8, 3, 24),
        ("imagegen", "images", 2, 3, 6),
    ):
        rate = {"currency": "CNY", "unit": unit, "price": price}
        source = {"name": "Shared", "service_rates": {service: {"same": rate}}}
        snapshot = service_snapshot(source, "connection:a", service, "same")
        rate["price"] = 0
        snapshot["quantities"] = {} if unit in {"requests", "tokens"} else {unit: quantity}
        entry = {
            "workspace_provider_id": None, "workspace_provider_name": None,
            "provider": "custom", "model": "same", "service_usage": snapshot,
            "status": "result_recorded", "usage": {"total_tokens": 300} if unit == "tokens" else {},
            "dispatched_at": datetime(2025, 1, 1, tzinfo=UTC), "id": uuid4(),
            "conversation_id": None, "turn_id": None,
        }
        record = _course_record(entry)
        assert record["cost"].amount == expected
        records.append(record)
        records.append(_course_record({**entry, "status": "unknown"}))
    report = _report([], records, 2025, ZoneInfo("UTC"))
    assert len(report["channels"]) == 7
    assert report["unpriced_calls"] == 7
    assert all(row["workspace_provider_id"] == "connection:a" for row in report["channels"])
    assert service_estimate({"unit": "video_seconds", "price": 1}, {}) is None


def test_native_service_snapshot_applies_to_new_calls_only(workspace_home):
    from deeptutor.services.config.provider_runtime import resolve_tts_runtime_config
    from deeptutor.services.llm.usage_ledger import usage_records

    price = {"currency": "USD", "price": 2.5, "unit": "characters"}
    reference = {"connection_id": "school", "binding": "openai"}
    catalog = {
        "connections": [{
            "id": "school", "name": "School", "provider": "openai",
            "service_rates": {"tts": {"voice": price}},
        }],
        "services": {"tts": {
            "active_profile_id": "p", "active_model_id": "m",
            "profiles": [{"id": "p", "provider_ref": reference, "binding": "openai",
                          "models": [{"id": "m", "model": "voice"}]}],
        }},
    }
    config = _resolver("tts", resolve_tts_runtime_config)(catalog)
    price["price"] = 100

    async def synthesize(text, config):
        assert dict(config.extra_headers) == {}
        return b"unknown audio duration", "audio/unknown"

    measured = _meter(synthesize)
    asyncio.run(measured(text="hello", config=config))
    asyncio.run(measured("world", config=config))
    records = usage_records(0, 10**10)
    report = _report(records, [], datetime.now(UTC).year, ZoneInfo("UTC"))
    channel, = report["channels"]
    assert channel["service"] == "tts"
    assert channel["workspace_provider_id"] == "connection:school"
    assert channel["quantities"] == {"characters": 10}
    assert channel["estimated_costs"] == {"USD": .025}


def test_channels_use_dispatch_identity_and_price_each_receipt_in_its_own_currency():
    def record(channel, protocol, usage, currency="CNY", status="result_recorded"):
        return _course_record({
            "workspace_provider_id": channel, "workspace_provider_name": "Same display name",
            "provider": protocol, "model": "shared", "status": status, "usage": usage,
            "token_rates": {"currency": currency, "input": 2, "read": 1, "write": 3, "output": 5},
            "dispatched_at": datetime(2025, 1, 1, tzinfo=UTC),
            "id": uuid4(), "conversation_id": None, "turn_id": None,
        })

    complete = {
        "input_tokens": 30, "output_tokens": 10, "cache_read_input_tokens": 60,
        "cache_creation_input_tokens": 10,
    }
    records = [
        record("a", "anthropic", complete),
        record("a", "anthropic", complete, currency="USD"),
        record("a", "anthropic", {"input_tokens": 300, "output_tokens": 10}),
        record("b", "anthropic", complete, status="unknown"),
        record("a", "openai_responses", None, status="dispatching"),
    ]
    report = _report([], records, 2025, ZoneInfo("UTC"))
    rows = {(row["workspace_provider_id"], row["protocol"]): row for row in report["channels"]}
    assert set(rows) == {("a", "anthropic"), ("b", "anthropic"), ("a", "openai_responses")}
    main = rows["a", "anthropic"]
    assert main["prompt_tokens"] == 500
    assert main["cache_creation_input_tokens"] == 20
    assert main["cache_read_input_tokens"] == 120
    assert main["cache_hit_rate"] == 120 / 200
    assert main["cache_reported_calls"] == 2
    assert main["estimated_costs"] == report["estimated_costs"] == {"CNY": 0.0002, "USD": 0.0002}
    assert main["unpriced_calls"] == 1
    assert report["unpriced_calls"] == 3
    assert rows["b", "anthropic"]["unknown_result_calls"] == 1
    assert rows["a", "openai_responses"]["pending_calls"] == 1


def test_usage_combines_receipts_once_and_filters_by_surface(
    database, workflow, session, tmp_path, workspace_home, monkeypatch
):
    zone = ZoneInfo("Asia/Shanghai")
    now = datetime.now(zone)
    boundary = datetime(now.year - 1, 12, 31, 18, tzinfo=UTC)
    owner = tmp_path / "identity.json"
    owner.write_text(json.dumps({"actor": str(session.actor.id)}), encoding="utf8")
    other = workflow.create_session("Other learner")
    app = create_app(Settings(
        database_url=database.url, workspace_home=str(workspace_home),
        workspace_owner_file=str(owner),
    ))

    def call(model, prompt, completion, cached=None):
        return {
            "call_id": uuid4().hex, "model": model, "provider": "test", "estimated": False,
            "prompt_tokens": prompt, "completion_tokens": completion,
            "total_tokens": prompt + completion,
            "cache_read_input_tokens": cached,
            "cache_creation_input_tokens": 0 if cached is not None else None,
        }

    async def native(model, counts, prefs, workspace="", history=False):
        with workspace_context(workspace):
            store = get_session_store()
            chat = await store.create_session(title=model)
            await store.update_session_preferences(chat["id"], {"capability": "chat", **prefs})
            entry = call(model, *counts)
            record_call(
                ledger_path(), entry, started_at=now.timestamp(),
                session_id=chat["id"], turn_id=uuid4().hex, source="chat",
            )
            if history:
                turn = TurnUsage()
                turn.calls.append(entry)
                await store.add_message(chat["id"], "assistant", "Reply", events=[
                    {"type": "done", "metadata": {"usage_summary": turn.summary()}},
                ])

    async def seed_native():
        reading = get_content_workspace_service().create_workspace("Reading workspace")
        await native("chat-model", (100, 20, 40), {}, history=True)
        await native("note-model", (30, 10, 0), {"note_document_id": "a" * 16})
        await native("reading-model", (45, 15, 15), {
            "session_kind": "immersive_reading", "reading_workspace_id": "material-reading",
        }, reading["workspace_id"])
        record_call(
            ledger_path(), call("background-model", 10, 10), started_at=now.timestamp(),
        )

    asyncio.run(seed_native())
    with database.transaction() as db:
        def receipt(learner, operation, model, usage, status="result_recorded", *, channel=None):
            binding = {"protocol": "test"}
            policy = {}
            if channel:
                binding.update(workspace_provider_id=channel, workspace_provider_name="Study")
                policy["token_rates"] = {"currency": "CNY", "input": 2, "read": 1, "output": 5}
            db.execute(
                "INSERT INTO runtime.external_calls(id,actor_id,operation_ref,step,status,endpoint,"
                "request,policy_snapshot,context_manifest,usage,dispatched_at) "
                "VALUES (%s,%s,%s,1,%s,'test',%s,%s,%s,%s,%s)",
                (uuid4(), learner, uuid4(), status, Jsonb({"model": model}), Jsonb(policy),
                 Jsonb({"model_binding": binding, "operation": operation}),
                 Jsonb(usage) if usage is not None else None, boundary),
            )

        receipt(session.actor.id, "study-note-suggestion.v1", "note-model", {
            "input_tokens": 40, "output_tokens": 12, "prompt_cache_hit_tokens": 20,
        }, channel="study-a")
        receipt(session.actor.id, "material-ocr.v1", "missing-model", None, "unknown",
                channel="study-b")
        receipt(session.actor.id, "connection-llm-test.v1", "test-model", {"total_tokens": 7})
        receipt(other.actor.id, "study-note-suggestion.v1", "private-model", {"total_tokens": 999})

    client = TestClient(app)
    key = (workspace_home / ".course-bridge-key").read_text().strip()
    url = f"/api/settings/workspace-usage?year={now.year}&timezone=Asia/Shanghai"
    assert client.get(url, headers={"X-Leornian-Workspace": key}).status_code == 401
    client.headers.update({"X-Leornian-Workspace": key, "Authorization": "Bearer " + other.token})
    assert client.get(url).status_code == 403
    client.headers["Authorization"] = "Bearer " + session.token

    from deeptutor.api.routers import co_writer

    class OfflineEditor:
        async def process(self, **_kwargs):
            CallMeasurement(model="note-edit-model", provider="test").finish(SimpleNamespace(
                usage={"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            ))
            return {"edited_text": "Edited note", "operation_id": "test-note"}

    @contextmanager
    def selected_editor(*_args, **_kwargs):
        yield OfflineEditor()

    monkeypatch.setattr(co_writer, "_selected_edit_agent", selected_editor)
    assert client.post("/api/documents/actions/edit", json={
        "text": "Test note", "instruction": "Rewrite this note",
    }).status_code == 200

    combined = client.get(url).json()
    assert combined["totals"]["total_tokens"] == 304
    assert combined["totals"]["total_calls"] == 8
    assert combined["totals"]["estimated_calls"] == 1
    assert combined["totals"]["cache_hit_rate"] == 75 / 215
    assert combined["missing_token_calls"] == 2
    assert combined["estimated_costs"] == {"CNY": 0.00012}
    assert combined["unpriced_calls"] == 7
    assert sum(group["total_calls"] for group in combined["channels"]) == 8
    channels = {group["workspace_provider_id"]: group for group in combined["channels"]
                if group["model"] == "note-model"}
    assert channels[None]["total_tokens"] == 40
    assert channels[None]["protocol"] is None
    assert channels[None]["cache_read_input_tokens"] == 0
    assert channels[None]["cache_creation_input_tokens"] == 0
    assert channels["study-a"]["total_tokens"] == 52
    assert channels["study-a"]["workspace_provider_name"] == "Study"
    assert channels["study-a"]["protocol"] == "test"
    assert channels["study-a"]["cache_hit_rate"] == 0.5
    assert channels["study-a"]["estimated_costs"] == {"CNY": 0.00012}
    unknown = next(row for row in combined["channels"] if row["model"] == "missing-model")
    assert unknown["unknown_result_calls"] == unknown["missing_token_calls"] == 1
    assert unknown["cache_read_input_tokens"] is None
    assert unknown["total_tokens"] is None
    assert unknown["estimated_costs"] == {}
    chat = client.get(url + "&scope=chat").json()
    assert chat["totals"]["total_tokens"] == 120
    assert chat["totals"]["total_calls"] == 1
    assert chat["models"][0]["model"] == "chat-model"
    assert chat["estimated_costs"] == {}
    assert chat["unpriced_calls"] == 1

    study = client.get(url + "&scope=learning").json()
    assert study["totals"]["total_tokens"] == 157
    assert {row["model"]: row["total_tokens"] for row in study["models"]} == {
        "note-model": 92, "reading-model": 60, "note-edit-model": 5, "missing-model": None,
    }
    assert study["totals"]["cache_hit_rate"] == 35 / 115
    assert study["missing_token_calls"] == 1
    utc = client.get(
        f"/api/settings/workspace-usage?year={now.year}&timezone=UTC&scope=learning"
    ).json()
    assert utc["totals"]["total_tokens"] == (105 if now.astimezone(UTC).year == now.year else None)
    assert utc["estimated_costs"] == {}
    assert client.get("/api/system/update").status_code == 404
