from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from deeptutor.modules import catalog
from deeptutor.multi_user import context, model_access, tool_access
from deeptutor.services.config import provider_runtime
from deeptutor.services.llm.exceptions import LLMConfigError
from deeptutor.services.model_selection import runtime
from deeptutor.services.settings import interface_settings

from leornian.entrypoints.workspace_api import note_generation_availability


@pytest.fixture
def settings(monkeypatch):
    user = SimpleNamespace(is_admin=True)
    chat = Mock(return_value=SimpleNamespace(model="chat", effective_url="http://example.test"))
    imagegen = Mock(side_effect=ValueError("No active image-generation model is configured."))
    monkeypatch.setattr(catalog, "contribution_enabled", lambda *_: True)
    monkeypatch.setattr(context, "get_current_user", lambda: user)
    monkeypatch.setattr(tool_access, "allowed_optional_tools", lambda: None)
    monkeypatch.setattr(interface_settings, "get_enabled_optional_tools", lambda: ["imagegen"])
    monkeypatch.setattr(runtime, "resolve_llm_config_for_selection", chat)
    monkeypatch.setattr(provider_runtime, "resolve_imagegen_runtime_config", imagegen)
    return user, chat, imagegen


def test_reads_default_and_selected_models_without_calling_a_provider(settings):
    _, chat, imagegen = settings
    assert note_generation_availability() == {"chat": True, "imagegen": "model_missing"}
    chat.assert_called_once_with(None)

    imagegen.side_effect = None
    imagegen.return_value = SimpleNamespace(api_key="offline-fixture")
    assert note_generation_availability("profile", "model") == {"chat": True, "imagegen": "ready"}
    chat.assert_called_with({"profile_id": "profile", "model_id": "model"})


def test_missing_chat_and_disallowed_image_tool_are_reported_separately(settings, monkeypatch):
    _, chat, imagegen = settings
    chat.side_effect = LLMConfigError("No active LLM model is configured.")
    monkeypatch.setattr(tool_access, "allowed_optional_tools", lambda: set())
    assert note_generation_availability() == {"chat": False, "imagegen": "tool_disabled"}
    imagegen.assert_not_called()


def test_account_without_a_granted_chat_model_does_not_inherit_admin_model(settings, monkeypatch):
    user, chat, _ = settings
    user.is_admin = False
    monkeypatch.setattr(
        model_access, "allowed_llm_options", lambda: {"active": None, "options": []},
    )
    assert note_generation_availability()["chat"] is False
    chat.assert_not_called()
