import os
import socket

import pytest

from leornian.modules.execution.host_process import run_host_process, terminal_input_version
from leornian.shared_kernel.errors import BusinessError


def test_host_process_fails_closed(tmp_path, monkeypatch):
    if os.name == "nt":
        from leornian.modules.execution import windows_process

        def unavailable():
            raise OSError("AppContainer unavailable")

        monkeypatch.setattr(windows_process, "profile", unavailable)
    with pytest.raises(BusinessError, match="隔离"):
        run_host_process(
            tmp_path, "'unexpected' | Set-Content fallback.txt", access="work", network=False,
            timeout=5, emit=lambda *_: None, cancelled=lambda: False,
        )
    assert not (tmp_path / "fallback.txt").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows AppContainer required")
class TestHostCommands:
    def run(self, root, command, *, access="work", extra=(), timeout=10, observe=None,
            cancelled=lambda: False, network=False):
        output = {"stdout": "", "stderr": ""}

        def capture(channel, text):
            output[channel] += text
            if observe:
                observe(text)

        result = run_host_process(
            root, command, access=access, network=network, timeout=timeout, emit=capture,
            cancelled=cancelled, extra_roots=extra,
        )
        return result, output

    def test_user_approval_binds_every_visible_input_before_launch(self, tmp_path):
        folder = tmp_path / "project"
        folder.mkdir()
        (folder / "task.ps1").write_text("Get-Content data.txt")
        file = folder / "data.txt"
        file.write_text("17")
        approved = terminal_input_version(folder)
        file.write_text("23")
        with pytest.raises(BusinessError, match="工程输入已变化"):
            run_host_process(
                folder, "& ./task.ps1", access="work", network=False, timeout=10,
                approved_version=approved, cancelled=lambda: False,
                on_verified=lambda: pytest.fail("Unexpected grant after a dependency changed"),
                emit=lambda *_: pytest.fail("Command started without a matching snapshot"),
            )

    def test_visible_project_and_readonly_mount(self, tmp_path, monkeypatch):
        project = tmp_path / "project"
        project.mkdir()
        extra = tmp_path / "data"
        extra.mkdir()
        (extra / "sample.txt").write_text("42")
        private = tmp_path / "private.txt"
        private.write_text("hidden")
        (project / "other.txt").hardlink_to(private)
        (project / ".env").write_text("hidden")
        (project / ".git").mkdir()
        (project / ".git/HEAD").write_text("hidden")
        monkeypatch.setenv("LEORNIAN_PRIVATE_TEST", "hidden")
        result, output = self.run(
            project,
            f"""
            if ($env:LEORNIAN_PRIVATE_TEST) {{ throw 'private environment' }}
            if (Test-Path .git) {{ throw 'git' }}
            if (Test-Path .env) {{ throw 'env' }}
            if (Test-Path other.txt) {{ throw 'link' }}
            if ([IO.File]::Exists('{private}')) {{ throw 'outside' }}
            Get-Content Extra1:\\sample.txt
            'blocked' | Set-Content Extra1:\\sample.txt
            """,
            access="extended", extra=(extra,),
        )
        assert result["outcome"] == "failed"
        assert output["stdout"].strip() == "42"
        assert output["stderr"]
        assert (extra / "sample.txt").read_text() == "42"
        assert private.read_text() == "hidden"
        result, _ = self.run(project, "'no' | Set-Content blocked.txt", access="read")
        assert result["outcome"] == "failed"
        assert not (project / "blocked.txt").exists()

    def test_host_disk_conflict_and_unchanged_files(self, tmp_path):
        file = tmp_path / "README.md"
        file.write_text("initial")

        def external_edit(text):
            if "ready" in text:
                file.write_text("external edit")

        result, output = self.run(
            tmp_path, """
            'ready'
            'draft' | Set-Content README.md
            '你好' | Set-Content result.txt
            [Console]::Error.WriteLine('diagnostic')
            """, observe=external_edit,
        )
        assert result == {"outcome": "failed", "exit_code": 0, "changed_files": ["result.txt"],
                          "conflicts": ["README.md"]}
        assert file.read_text() == "external edit"
        assert (tmp_path / "result.txt").read_text(encoding="utf-8").strip() == "你好"
        assert output["stderr"].strip() == "diagnostic"

    def test_cancel_timeout_termination_and_nonzero_exit(self, tmp_path):
        seen = []
        result, _ = self.run(
            tmp_path, """
            'temporary' | Set-Content result.txt
            'running'
            Start-Sleep 20
            """, observe=seen.append, cancelled=lambda: "running" in "".join(seen),
        )
        assert result["outcome"] == "cancelled"
        result, _ = self.run(tmp_path, "pwsh -NoProfile -Command 'Start-Sleep 20'", timeout=2)
        assert result["outcome"] == "timed_out"
        result, _ = self.run(tmp_path, "'failed' | Set-Content result.txt; exit 17")
        assert result["outcome"] == "failed" and result["exit_code"] == 17
        assert not (tmp_path / "result.txt").exists()

    def test_no_network_to_host_listener(self, tmp_path):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            result, output = self.run(
                tmp_path,
                f"""$client = [Net.Sockets.TcpClient]::new()
                    try {{
                        $attempt = $client.ConnectAsync('127.0.0.1', {port})
                        if ($attempt.Wait(2000)) {{ 'connected' }} else {{ 'blocked' }}
                    }}
                    catch {{ $_.Exception.GetBaseException().SocketErrorCode.ToString() }}
                    finally {{ $client.Dispose() }}""",
            )
            assert result["outcome"] == "completed"
            assert output["stdout"].strip() in {"AccessDenied", "blocked"}
            listener.setblocking(False)
            with pytest.raises(BlockingIOError):
                listener.accept()

    def test_authorized_internet_capability_and_build(self, tmp_path):
        source = tmp_path / "run.py"
        source.write_text("from pathlib import Path\nprint(Path('in.txt').read_text())")
        (tmp_path / "in.txt").write_text("version 1")
        result, output = self.run(
            tmp_path, "py run.py; 'version 2' | Set-Content in.txt", network=True,
        )
        assert result["outcome"] == "completed"
        assert "version 1" in output["stdout"]
        assert (tmp_path / "in.txt").read_text().strip() == "version 2"
