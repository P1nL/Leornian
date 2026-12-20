import hashlib
import subprocess

import httpx
import pytest
from leornian.bootstrap import desktop_engine, wsl_install
from leornian.modules.execution import engine_cli


@pytest.mark.parametrize("direct", [True, False])
def test_wsl_sources_deliver_the_same_pinned_package(tmp_path, direct):
    payload = b"offline WSL fixture"
    calls = []

    def response(request):
        calls.append(request.url.host)
        if not direct and len(calls) == 1:
            raise httpx.ConnectTimeout("offline")
        return httpx.Response(200, content=payload)

    target = tmp_path / "test.msi"
    digest = hashlib.sha256(payload).hexdigest()
    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        wsl_install.download_package(
            target, sources=("https://upstream.invalid/test", "https://mirror.invalid/test"),
            size=len(payload), client=client,
        )
    assert calls == (["upstream.invalid"] if direct else ["upstream.invalid", "mirror.invalid"])
    wsl_install.verify_package(target, digest)
    target.write_bytes(b"x" * len(payload))
    with pytest.raises(RuntimeError, match="SHA-256"):
        wsl_install.verify_package(target, digest)


def test_only_the_packaged_engine_translates_trusted_paths(monkeypatch):
    monkeypatch.setattr(engine_cli, "managed_wsl", lambda: True)
    context = r"D:\Study tools\runner"
    command = engine_cli.engine_command("build", "--file", context + r"\Dockerfile", context)
    prefix = [engine_cli.wsl_executable(), "--distribution", "Leornian-Runner", "--user", "root",
              "--exec", "/usr/bin/docker", "--host", "unix:///var/run/docker.sock"]
    assert command == [*prefix, "build", "--file", "/mnt/d/Study tools/runner/Dockerfile",
                       "/mnt/d/Study tools/runner"]
    assert engine_cli.engine_command("image", "save", "--output", r"C:\Cache\a.tar", "image") == [
        *prefix, "image", "save", "--output", "/mnt/c/Cache/a.tar", "image",
    ]
    with pytest.raises(ValueError):
        engine_cli.engine_command("build", r"\\server\share\runner")
    monkeypatch.setattr(engine_cli, "managed_wsl", lambda: False)
    assert engine_cli.engine_command("build", context) == ["docker", "build", context]


def test_only_an_explicit_setup_imports_the_app_owned_distribution(tmp_path, monkeypatch):
    calls = []
    registration = None
    destination = tmp_path / "runner-wsl"
    monkeypatch.setattr(desktop_engine, "registered_directory", lambda: registration)
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0, raising=False)

    def run(args, **_):
        nonlocal registration
        calls.append(args[1:])
        if args[1] == "--import":
            registration = destination
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RuntimeError, match="首次设置"):
        desktop_engine.prepare_engine(tmp_path, tmp_path, allow_import=False)
    registration = tmp_path / "unrelated"
    with pytest.raises(RuntimeError, match="同名"):
        desktop_engine.prepare_engine(tmp_path, tmp_path, allow_import=True)
    desktop_engine.stop_engine(tmp_path)
    assert not calls
    registration = None
    archive = tmp_path / "runner-rootfs.tar"
    archive.touch()
    desktop_engine.prepare_engine(tmp_path, tmp_path, allow_import=True)
    desktop_engine.stop_engine(tmp_path)
    assert calls == [
        ["--import", "Leornian-Runner", str(destination), str(archive), "--version", "2"],
        ["--distribution", "Leornian-Runner", "--user", "root", "--exec",
         "/usr/local/sbin/leornian-start-engine"],
        ["--terminate", "Leornian-Runner"],
    ]
