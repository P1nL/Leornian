import json
from dataclasses import replace

import httpx
import pytest
from test_deeptutor_browser import workspace_home as workspace_home
from test_user_models import model_setup as model_setup
from test_workspace_models import saved_provider as saved_provider

from leornian.bootstrap.handbook_model import handbook_binding, handbook_gateway
from leornian.platform.config import Settings
from leornian.platform.model_contracts import ModelConnectionPatch, ModelProfilePatch
from leornian.shared_kernel.errors import BusinessError


def _choose(catalog):
    catalog["services"]["llm"].update(
        active_profile_id="lang", active_model_id="main",
        course_models={"tutor.v1": {"profile_id": "lang", "model_id": "speaker"}},
        profiles=[{
            "id": "lang", "name": "Language", "binding": "openai",
            "models": [
                {
                    "id": name, "name": name, "model": name, "reasoning_effort": "low",
                    "provider_ref": {"connection_id": "shared"},
                    "course_reasoning_efforts": {"tutor.v1": "high"},
                    "context_window_tokens": 8192, "max_output_tokens": 1024,
                }
                for name in ("main", "speaker", "aux")
            ],
        }],
    )
    catalog["services"]["task"].update(mode="inherit")


def test_handbook_tracks_auxiliary_assignment_and_provider_revision(
    saved_provider, session, database,
):
    _, catalog, settings = saved_provider
    actor = session.actor
    catalog.update(_choose)
    with database.transaction() as db:
        default = handbook_binding(db, settings, actor)
        assert default["model"] == "main"
        catalog.update(lambda c: c["services"]["task"].update(
            mode="reference", selection={"profile_id": "lang", "model_id": "aux"},
        ))
        with pytest.raises(BusinessError):
            handbook_gateway(db, settings, actor, default)
        frozen = json.loads(json.dumps(handbook_binding(db, settings, actor)))
        transport = httpx.MockTransport(lambda _: pytest.fail("Unexpected outbound call"))
        gateway = handbook_gateway(db, settings, actor, frozen, transport)
        assert gateway.transport is transport and gateway.model_binding == frozen
        assert gateway.settings.model_name == "aux"
        assert gateway.settings.model_protocol == "openai_responses"
        assert gateway.settings.model_reasoning_effort == "low"
        assert gateway.settings.model_max_output_tokens == 1024
        assert gateway.settings.model_api_key not in json.dumps(frozen)
        assert frozen["purpose"] == "tutor-handbook.v1"
        with pytest.raises(BusinessError):
            handbook_gateway(db, settings, actor, {**frozen, "purpose": "different"})
        catalog.update(lambda c: c["connections"][0].update(api_key="offline-rotated"))
        with pytest.raises(BusinessError):
            handbook_gateway(db, settings, actor, frozen)
        catalog.update(lambda c: c["connections"][0].update(
            service_overrides={"llm": {"enabled": False}},
        ))
        with pytest.raises(BusinessError):
            handbook_binding(db, settings, actor)


def test_handbook_accepts_saved_task_profiles(saved_provider, session, database):
    _, catalog, settings = saved_provider

    def configure(current):
        _choose(current)
        current["services"]["task"].update(
            mode="profiles", active_profile_id="tasks", active_model_id="writer",
            profiles=[{
                "id": "tasks", "name": "Tasks", "binding": "openai", "models": [{
                    "id": "writer", "name": "Writer", "model": "aux-writer",
                    "provider_ref": {"connection_id": "shared"}, "reasoning_effort": "none",
                }],
            }],
        )

    catalog.update(configure)
    with database.transaction() as db:
        frozen = handbook_binding(db, settings, session.actor)
        gateway = handbook_gateway(db, settings, session.actor, frozen)
        assert gateway.settings.model_name == "aux-writer"
        assert gateway.settings.model_thinking == "disabled"


def test_handbook_requires_authorized_personal_model(database, session, workflow, model_setup):
    service, settings, connection, profile, data = model_setup
    other = workflow.create_session("Other learner")
    with database.transaction() as db:
        frozen = handbook_binding(db, settings, session.actor)
        assert handbook_gateway(db, settings, session.actor, frozen).settings.model_name == (
            "personal-chat"
        )
        with pytest.raises(BusinessError):
            handbook_binding(db, settings, other.actor)
        with pytest.raises(BusinessError):
            handbook_gateway(db, settings, other.actor, frozen)
    service.patch_connection(
        session.token, connection.id,
        ModelConnectionPatch(expected_revision=1, api_key="offline-rotated"),
    )
    with database.transaction() as db:
        with pytest.raises(BusinessError):
            handbook_gateway(db, settings, session.actor, frozen)
    service.save_profile(
        session.token, "", ModelProfilePatch(
            **data.model_dump(exclude={"allow_private_material"}), allow_private_material=False,
            expected_revision=profile.revision,
        ), profile.id,
    )
    with database.transaction() as db:
        with pytest.raises(BusinessError):
            handbook_binding(db, settings, session.actor)


def test_handbook_explicit_development_channel_freezes_settings(session):
    settings = Settings(
        model_configuration_mode="development", model_enabled=True,
        model_name="offline-model", model_api_key="offline-model-secret",
        model_base_url="https://owned.invalid/v1", model_reasoning_effort="low",
    )
    frozen = handbook_binding(None, settings, session.actor)
    assert settings.model_api_key not in json.dumps(frozen)
    assert handbook_gateway(None, settings, session.actor, frozen).settings is settings
    with pytest.raises(BusinessError):
        handbook_gateway(None, replace(settings, model_api_key="changed"), session.actor, frozen)
    with pytest.raises(BusinessError):
        handbook_gateway(
            None, replace(settings, model_configuration_mode="user"), session.actor, frozen,
        )
