import hashlib
import platform
import re
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

import httpx

WSL_VERSION = "3.0.5"
PACKAGES = {
    "AMD64": ("x64", 367788032,
              "2313efc5873e3f8552f42e77f950fabd913c0289078fa89d2100f3421a525eaa"),
    "ARM64": ("arm64", 341422080,
              "0596d4e3f4df1d7c78eed39ac83576863a9fd663c90fac35f76ba7d2c8d79157"),
}


def download_package(target, *, size, sources, client):
    for url in sources:
        try:
            with client.stream("GET", url) as response:
                response.raise_for_status()
                if response.url.scheme != "https":
                    continue
                written = 0
                with target.open("wb") as output:
                    for chunk in response.iter_bytes(256 * 1024):
                        written += len(chunk)
                        if written > size:
                            break
                        output.write(chunk)
                if written == size:
                    return
        except httpx.HTTPError:
            continue
    raise RuntimeError("无法从 GitHub 或备用加速线路取得完整的 WSL 安装包，请检查网络后重试。")


def verify_package(target, expected):
    with target.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise RuntimeError("WSL 安装包与微软发布的 SHA-256 不一致，已停止安装。")


def run_installer(system, name, arguments):
    import pywintypes
    import win32event
    import win32process
    from win32com.shell import shell, shellcon

    try:
        result = shell.ShellExecuteEx(
            fMask=shellcon.SEE_MASK_NOCLOSEPROCESS, lpVerb="runas", lpFile=str(system / name),
            lpParameters=subprocess.list2cmdline(arguments), lpDirectory=str(system), nShow=1,
        )
    except pywintypes.error as error:
        if error.winerror == 1223:
            raise RuntimeError("Windows 授权已取消。可稍后重试。") from None
        raise RuntimeError("Windows 未能启动安装程序。") from error
    handle = result["hProcess"]
    try:
        win32event.WaitForSingleObject(handle, win32event.INFINITE)
        code = win32process.GetExitCodeProcess(handle)
    finally:
        handle.Close()
    if code not in (0, 3010):
        raise RuntimeError(f"Windows 安装未完成（{name}: {code}）。请查看系统提示后重试。")
    return code == 3010


def request_wsl_install():
    import win32api
    import win32con
    import win32file

    choice = win32api.MessageBox(
        0, "将安装微软的 WSL 2 并启用虚拟机平台。GitHub 不可达时会尝试备用加速线路。"
        "Windows 会请求管理员权限；不会安装 Ubuntu 或自动重启。",
        "Leornian · 安装 WSL 2", win32con.MB_YESNO | win32con.MB_ICONINFORMATION
        | win32con.MB_DEFBUTTON2,
    )
    if choice != win32con.IDYES:
        return {"requested": False}
    system = Path(win32api.GetSystemDirectory())
    try:
        version = subprocess.run([system / "wsl.exe", "--version"], stdin=subprocess.DEVNULL,
                                 capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
                                 timeout=5, check=False)
        text = version.stdout.decode("utf-16le" if b"\0" in version.stdout else "utf8", "replace")
        installed = version.returncode == 0 and re.search(r"^WSL[^:：\r\n]*[:：]\s*\d+\.\d+",
                                                          text, re.IGNORECASE | re.MULTILINE)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        installed = False
    restart = False
    if not installed:
        package = PACKAGES.get(platform.machine().upper())
        if not package:
            raise RuntimeError("此设备架构没有受支持的 WSL 安装包。")
        arch, size, digest = package
        name = f"wsl.{WSL_VERSION}.0.{arch}.msi"
        direct = f"https://github.com/microsoft/WSL/releases/download/{WSL_VERSION}/{name}"
        with tempfile.TemporaryDirectory(prefix="Leornian-WSL-") as temporary:
            target = Path(temporary) / name
            with httpx.Client(follow_redirects=True, timeout=12) as client:
                download_package(target, size=size, sources=(direct, f"https://hk.gh-proxy.com/{direct}"),
                                 client=client)
            handle = win32file.CreateFile(
                str(target), win32con.GENERIC_READ, win32con.FILE_SHARE_READ,
                None, win32con.OPEN_EXISTING, 0, None,
            )
            with closing(handle):
                verify_package(target, digest)
                restart = run_installer(system, "msiexec.exe", [
                    "/i", str(target), "/passive", "/norestart",
                ])
    feature_restart = run_installer(system, "dism.exe", [
        "/online", "/enable-feature", "/featurename:VirtualMachinePlatform", "/all", "/norestart",
    ])
    return {"requested": True, "restart_required": restart or feature_restart}
