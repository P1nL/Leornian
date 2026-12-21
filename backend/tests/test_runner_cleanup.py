import importlib.util
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def controller():
    source = Path(__file__).parents[2] / "services" / "runner" / "controller.py"
    spec = importlib.util.spec_from_file_location("runner_cleanup", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def runner(controller):
    from runner_runtime import sandbox
    return sandbox


def result(code, stdout=b"", stderr=b""):
    return SimpleNamespace(returncode=code, stdout=stdout, stderr=stderr)


def test_automatic_removal_race_needs_confirmed_absence(runner, monkeypatch):
    commands = []
    responses = iter([
        result(1, stderr=b"removal of container is already in progress"),
        result(0, stdout=b"removing\n"),
        result(1, stderr=b"Error: No such object: owned-container"),
    ])

    def docker(command, **_kwargs):
        commands.append(command)
        return next(responses)

    monkeypatch.setattr(runner.subprocess, "run", docker)
    runner._remove_container("owned-container")
    assert commands[0] == ["docker", "rm", "--force", "owned-container"]
    assert len(commands) == 3
    assert all(command[-1] == "owned-container" for command in commands)


def test_unconfirmed_running_container_stops_controller(runner, monkeypatch):
    responses = iter([result(1, stderr=b"permission denied"), result(0, stdout=b"running\n")])
    monkeypatch.setattr(runner.subprocess, "run", lambda *args, **kwargs: next(responses))
    with pytest.raises(runner.CleanupError):
        runner._remove_container("owned-container")


def test_timed_out_removal_can_complete_only_after_confirmed_absence(runner, monkeypatch):
    calls = []

    def docker(command, **_kwargs):
        calls.append(command)
        if len(calls) == 1:
            raise subprocess.TimeoutExpired(command, 8)
        return result(1, stderr=b"Error: No such container: owned-container")

    monkeypatch.setattr(runner.subprocess, "run", docker)
    runner._remove_container("owned-container")
    assert calls[-1] == [
        "docker", "inspect", "--format", "{{.State.Status}}", "owned-container",
    ]


def test_unknown_volume_creation_never_continues_execution(runner, monkeypatch):
    def docker(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(["docker", "volume", "create"], 10)

    monkeypatch.setattr(runner, "_docker", docker)
    with pytest.raises(runner.CleanupError, match="owned-volume"):
        runner._new_volume("owned-volume")


def test_optional_program_probe_failure_does_not_upgrade_or_disable_old_runner(runner, monkeypatch):
    from runner_runtime import stdio
    runner = stdio
    def unavailable(_image):
        raise RuntimeError("Optional program runtime not prepared.")

    monkeypatch.setattr(runner, "_python_versions", unavailable)
    assert runner.program_environments() == []

    def unknown_cleanup(_image):
        raise runner.CleanupError("Runtime inspection cleanup unconfirmed.")

    monkeypatch.setattr(runner, "_python_versions", unknown_cleanup)
    with pytest.raises(runner.CleanupError):
        runner.program_environments()


def test_terminal_wait_keeps_the_engine_visible(controller, monkeypatch):
    from runner_runtime import api_client

    from leornian.modules.execution import environment_runtime

    clock, calls = [0], []
    monkeypatch.setattr(environment_runtime, "engine_observation", lambda: {"status": "ready"})
    def api(path, _token, body, **_options):
        calls.append((clock[0], path, body))
        return {"allowed": True}
    monkeypatch.setattr(api_client, "api", api)
    monkeypatch.setattr(controller, "api", api)
    ready, checked, finished = threading.Event(), threading.Event(), threading.Event()

    def wait(seconds):
        assert ready.is_set() and checked.is_set()
        clock[0] += seconds
        if clock[0] > 50:
            finished.set()

    monkeypatch.setattr(finished, "wait", wait)
    controller._observe_engine("controller", ready, checked, finished)
    verify = api_client._execution_authorizer({
        "interactive": True, "job_id": "example", "claim_token": "claim",
    }, "controller")
    for clock[0] in (0, 9, 10, 12, 30, 50, 52):
        assert verify()
    observations = [(moment, obs) for moment, path, obs in calls
                    if path == "/internal/environment-engine"]
    assert observations == [(moment, {"status": "ready"}) for moment in (0, 10, 20, 30, 40, 50)]
    assert sum(path == "/internal/executions/example/verify" for _, path, _ in calls) == 7


def test_claimed_image_timeout_has_one_terminal_receipt(controller, monkeypatch):
    ready = threading.Event()
    ready.set()
    receipts = []

    def inspect(_release):
        raise subprocess.TimeoutExpired("image inspect", 10)

    installer = SimpleNamespace(program_environments=lambda: ([], []), release=inspect)
    claim = {
        "job_id": "job", "claim_token": "claim",
        "program": {"environment_release_id": "release", "inputs": ["x", "y"]},
    }
    monkeypatch.setattr(controller, "_stop_requested", lambda: bool(receipts))
    monkeypatch.setattr(controller, "program_environments", lambda: [])
    monkeypatch.setattr(controller, "api", lambda path, *_: (
        claim if path == "/internal/executions/claim" else None
    ))
    monkeypatch.setattr(controller, "_report", lambda path, _, body: receipts.append((path, body)))
    controller._serve(installer, "test", ready, ready)
    (path, receipt), = receipts
    assert path == "/internal/executions/job/report" and receipt["claim_token"] == "claim"
    assert len(receipt["cases"]) == 2
    assert all(row["outcome"] == "infrastructure_error" and
               row["stderr"] == "image_inspection_unavailable" for row in receipt["cases"])


def test_failed_verification_closes_execution_without_reporting_revocation(runner, monkeypatch):
    from runner_runtime import api_client

    def unavailable(*args, **kwargs):
        raise TimeoutError()

    claim = {"job_id": "job", "claim_token": "claim"}
    monkeypatch.setattr(api_client, "api", unavailable)
    verify = api_client._execution_authorizer(claim, "controller")
    assert not verify() and verify.failure == "execution_verification_unavailable"
    monkeypatch.setattr(api_client, "api", lambda *args, **kwargs: {"allowed": False})
    revoked = api_client._execution_authorizer(claim, "controller")
    assert not revoked() and revoked.failure is None


def test_only_initial_read_can_recheck_a_timeout(runner, monkeypatch):
    from runner_runtime import api_client

    replies = iter((TimeoutError(), True, TimeoutError(), True))

    def reading(*args, **kwargs):
        result = next(replies)
        if isinstance(result, TimeoutError):
            raise result
        return {"allowed": result}

    monkeypatch.setattr(api_client, "api", reading)
    verify = api_client._execution_authorizer({"job_id": "job", "claim_token": "claim"}, "test")
    assert verify()
    assert not verify()
    assert verify.failure == "execution_verification_unavailable"
    assert next(replies) is True
