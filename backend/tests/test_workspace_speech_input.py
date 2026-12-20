from types import SimpleNamespace
from unittest.mock import Mock

from deeptutor.services.config import provider_runtime

from leornian.entrypoints.workspace_api import speech_input_availability


def test_speech_input_reports_only_the_active_transcription_status(monkeypatch):
    resolve = Mock(side_effect=ValueError("No active STT model"))
    monkeypatch.setattr(provider_runtime, "resolve_stt_runtime_config", resolve)
    assert speech_input_availability() == {"configured": False}

    resolve.side_effect = None
    resolve.return_value = SimpleNamespace(model="transcription", base_url="local")
    assert speech_input_availability() == {"configured": True}
