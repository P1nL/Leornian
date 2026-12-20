import os
import subprocess
from pathlib import Path

from leornian.modules.execution.engine_cli import WSL_DISTRO, wsl_executable


def registered_directory():
    import winreg

    try:
        registry = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Lxss",
        )
    except FileNotFoundError:
        return None
    with registry:
        for index in range(winreg.QueryInfoKey(registry)[0]):
            with winreg.OpenKey(registry, winreg.EnumKey(registry, index)) as entry:
                try:
                    name = winreg.QueryValueEx(entry, "DistributionName")[0]
                    if name.casefold() == WSL_DISTRO.casefold():
                        base = winreg.QueryValueEx(entry, "BasePath")[0]
                        return Path(os.path.expandvars(base).removeprefix("\\\\?\\")).resolve()
                except FileNotFoundError:
                    continue
    return None


def stop_engine(state):
    if registered_directory() == (state / "runner-wsl").resolve():
        subprocess.run([wsl_executable(), "--terminate", WSL_DISTRO], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=30, check=True)


def prepare_engine(resources, state, *, allow_import):
    destination = (state / "runner-wsl").resolve()
    registered = registered_directory()
    if registered is not None and registered != destination:
        raise RuntimeError("同名 WSL 发行版不属于本应用，未启动或修改。")
    flags = {"capture_output": True, "creationflags": subprocess.CREATE_NO_WINDOW}
    if registered is None:
        if not allow_import:
            raise RuntimeError("请在首次设置中准备本机隔离引擎。")
        archive = resources / "runner-rootfs.tar"
        if not archive.is_file():
            raise RuntimeError("发行包缺少专用沙盒，请补全 Leornian 安装。")
        destination.mkdir(parents=True, exist_ok=True)
        result = subprocess.run([
            wsl_executable(), "--import", WSL_DISTRO, str(destination), str(archive),
            "--version", "2",
        ], timeout=240, **flags)
        if result.returncode or registered_directory() != destination:
            raise RuntimeError("专用环境未准备成功。请检查 WSL 2，按 Windows 提示重启后重试。")
    result = subprocess.run([
        wsl_executable(), "--distribution", WSL_DISTRO, "--user", "root", "--exec",
        "/usr/local/sbin/leornian-start-engine",
    ], timeout=75, **flags)
    if result.returncode:
        raise RuntimeError("专用隔离引擎尚未就绪。请检查 WSL 2 后重新准备。")
