"""Run a trusted project command within the host's granted work scope."""

import hashlib
import os
import re
import shutil
import stat
import sys
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from leornian.shared_kernel.errors import BusinessError

from .local_files import private_path, read_only_inputs

_MAX_FILES = 25000
_MAX_SIZE = 512 * 1024**2


def _excluded(path: Path):
    name = path.name.casefold()
    return private_path(path) or name.endswith((" ", ".")) or ":" in name or path.is_reserved()


def _plain(path: Path):
    info = path.lstat()
    if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    return stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def _files(folder: Path, *, blocked: list[str] | None = None):
    total = count = 0
    pending = [folder]
    while pending:
        for item in pending.pop().iterdir():
            if _excluded(item) or not _plain(item):
                if blocked is not None:
                    blocked.append(item.relative_to(folder).as_posix())
                continue
            count += 1
            total += item.stat().st_size
            if total > _MAX_SIZE or count > _MAX_FILES:
                raise BusinessError("precondition_failed", "请缩小命令的项目范围至 512 MiB 内。")
            if item.is_dir():
                pending.append(item)
            yield item


def _snapshot(source: Path, destination: Path | None, *, bind_version=False):
    versions = {}
    entries = []
    if (not source.is_absolute() or source.anchor.startswith("\\\\") or
            source == Path(source.anchor) or source.resolve(strict=True) != source or
            not source.is_dir() or not _plain(source) or
            any(_excluded(item) for item in (source, *source.parents) if item.name) or
            destination is not None and destination.is_relative_to(source)):
        raise BusinessError("precondition_failed", "请使用已授权的本机项目目录。")
    for item in _files(source):
        relative = item.relative_to(source)
        copy = destination / relative if destination is not None else None
        if item.is_dir():
            if copy:
                copy.mkdir()
            if bind_version:
                entries.append((relative.as_posix() + "/", b""))
            continue
        with _locked_file(item, write=False) as stream, (
            copy.open("xb") if copy else nullcontext()
        ) as target:
            digest = hashlib.sha256()
            while chunk := stream.read(1024**2):
                if target:
                    target.write(chunk)
                digest.update(chunk)
            versions[relative] = digest.digest()
            if bind_version:
                entries.append((relative.as_posix(), versions[relative]))
    if not bind_version:
        return versions, None
    # Match exactly what the process will see, including empty folders and renamed inputs.
    state = hashlib.sha256()
    for path, digest in sorted(entries):
        state.update(path.encode("utf-8") + b"\0" + digest)
    return versions, state.hexdigest()


def terminal_input_version(root: Path) -> str:
    """Bind a pending approval only to the project inputs already accessible to the learner."""
    if os.name != "nt":
        raise BusinessError("precondition_failed", "请在支持主机隔离执行的 Windows 客户端运行。")
    import pywintypes

    try:
        _, revision = _snapshot(root, None, bind_version=True)
        return revision
    except (OSError, pywintypes.error):
        raise BusinessError("stale_version", "工程输入正在变化，请核对后重新申请。") from None


def _locked_file(path: Path, *, write: bool, create: bool = False):
    """Check the opened file identity and deny concurrent replacement during I/O."""
    import msvcrt

    import win32con
    import win32file

    mode = win32con.GENERIC_READ
    if write:
        mode |= win32con.GENERIC_WRITE
    handle = win32file.CreateFile(
        str(path), mode, 0 if write else win32con.FILE_SHARE_READ, None,
        win32con.CREATE_NEW if create else win32con.OPEN_EXISTING,
        0x00200000, None,  # FILE_FLAG_OPEN_REPARSE_POINT
    )
    actual = Path(win32file.GetFinalPathNameByHandle(handle, 0).removeprefix("\\\\?\\"))
    if actual != path or not _plain(path):
        handle.Close()
        raise OSError("Work file changed while opening")
    flags = os.O_BINARY | (os.O_RDWR if write else os.O_RDONLY)
    return os.fdopen(msvcrt.open_osfhandle(handle.Detach(), flags), "r+b" if write else "rb")


def _sync_file(path: Path, expected: bytes | None, data: bytes):
    if path.resolve() != path or path.exists() and not _plain(path):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent.resolve() != path.parent:
        return False
    with _locked_file(path, write=True, create=expected is None) as out:
        if expected is not None and hashlib.file_digest(out, "sha256").digest() != expected:
            return False
        out.seek(0)
        out.write(data)
        out.truncate()
    return True


def _apply(work, root, versions, result, cancelled):
    import pywintypes

    outputs = [item for item in _files(work, blocked=result["conflicts"]) if item.is_file()]
    for item in outputs:
        relative = item.relative_to(work)
        expected = versions.pop(relative, None)
        data = item.read_bytes()
        if expected == hashlib.sha256(data).digest():
            continue
        if cancelled():
            result["outcome"] = "cancelled"
            return
        try:
            applied = _sync_file(root / relative, expected, data)
        except (OSError, pywintypes.error):
            applied = False
        result["changed_files" if applied else "conflicts"].append(relative.as_posix())
    # Deletes and renamed originals require their own, explicit file operations.
    result["conflicts"].extend(path.as_posix() for path in versions)
    if result["conflicts"]:
        result["outcome"] = "failed"


def _tools(command: str, directory: Path):
    program_files = Path(os.environ["ProgramFiles"])
    shell = program_files / "PowerShell/7/pwsh.exe"
    paths = [shell.parent, Path(os.environ["SystemRoot"]) / "System32",
             program_files / "Git/cmd", program_files / "dotnet", program_files / "nodejs"]
    for name in ("javac", "go", "gcc", "clang", "cargo", "rustc"):
        tool = shutil.which(name)
        if tool and Path(tool).resolve().is_relative_to(program_files):
            paths.append(Path(tool).parent)
    # A per-user Python install and WinGet Node runtime are private to the user.
    # Stage only redistributable binaries and stdlib, never site-packages or PATH.
    if re.search(r"\b(py|python[0-9.]*|pip|venv)\b", command, re.I):
        base = Path(sys.base_prefix)
        python = directory / "python"
        python.mkdir()
        for source in [base / "python.exe", *base.glob("*.dll")]:
            shutil.copyfile(source, python / source.name)
        ignore = shutil.ignore_patterns("site-packages", "test", "tests", "__pycache__")
        for component in ("DLLs", "Lib"):
            shutil.copytree(base / component, python / component, ignore=ignore)
        paths.insert(0, python)
    npm = re.search(r"\b(npm|npx)\b", command, re.I)
    if npm or re.search(r"\bnode\b", command, re.I):
        node = shutil.which("node")
        if node and not Path(node).resolve().is_relative_to(program_files):
            tools = directory / "node"
            tools.mkdir()
            shutil.copyfile(node, tools / "node.exe")
            paths.insert(0, tools)
            if npm:
                source = Path(node).resolve().parent
                for executable in ("npm.cmd", "npx.cmd"):
                    shutil.copyfile(source / executable, tools / executable)
                shutil.copytree(source / "node_modules/npm", tools / "node_modules/npm")
    return shell, os.pathsep.join(map(str, paths))


def _launch(base, work, command, extra, sid, network, timeout, emit, cancelled, timing):
    from . import windows_process

    scratch = base / "scratch"
    scratch.mkdir()
    windows_process.grant_scratch(scratch, sid, write=True)
    shell, path = _tools(command, base)
    env = {key: os.environ[key] for key in
           ("SystemRoot", "WINDIR", "ProgramFiles", "ComSpec", "PATHEXT")}
    env.update(dict.fromkeys(("USERPROFILE", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA",
                              "HOME", "DOTNET_CLI_HOME"), str(scratch)))
    env.update(PATH=path, LEORNIAN_WORK=str(work), PYTHONNOUSERSITE="1", PYTHONUTF8="1",
               NPM_CONFIG_CACHE=str(scratch / "npm-cache"), NPM_CONFIG_UPDATE_NOTIFIER="false",
               NODE_OPTIONS="--preserve-symlinks --preserve-symlinks-main",
               POWERSHELL_TELEMETRY_OPTOUT="1", DOTNET_CLI_TELEMETRY_OPTOUT="1",
               GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    prefix = [
        "$ErrorActionPreference='Stop'",
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)",
        "$PSStyle.OutputRendering='PlainText'",
        "New-PSDrive -Name Work -PSProvider FileSystem -Root $env:LEORNIAN_WORK | Out-Null",
        "Set-Location Work:\\",
        "Set-Alias py python.exe",
    ]
    for index, source in enumerate(extra, 1):
        mount = base / f"extra{index}"
        mount.mkdir()
        _snapshot(source, mount)
        env[f"LEORNIAN_EXTRA_{index}"] = str(mount)
        prefix.append(f"New-PSDrive -Name Extra{index} -PSProvider FileSystem "
                      f"-Root $env:LEORNIAN_EXTRA_{index} | Out-Null")
    argv = [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
            "\n".join([*prefix, command])]
    if cancelled():
        return {"outcome": "cancelled", "exit_code": None}
    started = monotonic()
    result = windows_process.execute(sid, network, work, argv, env, timeout, emit, cancelled)
    timing["tool_seconds"] = monotonic() - started
    return result


def run_host_process(
    root: Path, command: str, *, access: str, network: bool, timeout: int,
    emit: Callable[[str, str], None], cancelled: Callable[[], bool],
    extra_roots: tuple[Path, ...] = (),
    approved_inputs: dict[str, list[str]] | None = None,
    approved_version: str | None = None,
    on_verified: Callable[[], None] | None = None,
    timing: dict | None = None,
) -> dict:
    if os.name != "nt":
        raise BusinessError("precondition_failed", "请在支持主机隔离执行的 Windows 客户端运行。")
    if (access not in {"read", "work", "extended"} or not command.strip() or "\0" in command
            or timeout <= 0 or type(network) is not bool):
        raise BusinessError("invalid_request", "请核对命令和已授予的项目范围。")
    if extra_roots and not approved_inputs and access != "extended":
        raise BusinessError("precondition_failed", "请先核对额外输入目录的授权。")
    if approved_inputs and read_only_inputs([str(path) for path in extra_roots]) != approved_inputs:
        raise BusinessError("stale_version", "只读输入目录已更换，请重新授权。")
    import pywintypes

    from . import windows_process

    started = monotonic()
    timing = {} if timing is None else timing
    dispatching = False
    try:
        with (
            TemporaryDirectory(prefix="leornian-command-") as folder,
            windows_process.profile() as sid,
        ):
            base = Path(folder)
            windows_process.grant_scratch(base, sid, write=False)
            work = base / "project"
            work.mkdir()
            if access != "read":
                windows_process.grant_scratch(work, sid, write=True)
            identity = root.stat()
            versions, actual = _snapshot(root, work, bind_version=approved_version is not None)
            if approved_version is not None:
                if actual != approved_version:
                    raise BusinessError("stale_version", "批准期间工程输入已变化，请重新核对命令。")
                if on_verified:
                    on_verified()
            dispatching = True
            result = _launch(
                base, work, command, extra_roots, sid, network, timeout, emit, cancelled, timing,
            )
            result.update(changed_files=[], conflicts=[])
            if result["outcome"] == "completed" and access != "read":
                if cancelled():
                    result["outcome"] = "cancelled"
                elif not os.path.samestat(identity, root.stat()) or not _plain(work):
                    result.update(outcome="failed", conflicts=["."])
                else:
                    _apply(work, root, versions, result, cancelled)
            return result
    except (OSError, pywintypes.error) as error:
        if dispatching:
            # The caller records UNKNOWN once the command may have taken effect.
            raise OSError("主机命令执行中断，请核对原回执。") from error
        raise BusinessError("precondition_failed", "本机无法准备或完成隔离命令执行。") from error
    finally:
        timing["file_environment_seconds"] = monotonic() - started - timing.get("tool_seconds", 0)
