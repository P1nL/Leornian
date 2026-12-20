import os
from pathlib import Path, PureWindowsPath

WSL_DISTRO = "Leornian-Runner"
WSL_SOCKET = "unix:///var/run/docker.sock"


def managed_wsl():
    return os.name == "nt" and os.getenv("LEORNIAN_PACKAGED_WSL") == "1"


def wsl_executable():
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "wsl.exe")


def wsl_path(value):
    path = PureWindowsPath(value)
    if not path.is_absolute() or len(path.drive) != 2 or not path.drive[0].isalpha():
        raise ValueError("The packaged engine requires an absolute local drive path.")
    return "/mnt/" + path.drive[0].lower() + "/" + "/".join(path.parts[1:])


def engine_command(*arguments):
    if not managed_wsl():
        return ["docker", *arguments]
    arguments = list(arguments)
    if arguments[:1] == ["build"]:
        arguments[-1] = wsl_path(arguments[-1])
        if "--file" in arguments:
            index = arguments.index("--file") + 1
            arguments[index] = wsl_path(arguments[index])
    elif arguments[:2] in (["image", "save"], ["image", "load"]):
        for option in ("--output", "--input"):
            if option in arguments:
                index = arguments.index(option) + 1
                arguments[index] = wsl_path(arguments[index])
    return [wsl_executable(), "--distribution", WSL_DISTRO, "--user", "root", "--exec",
            "/usr/bin/docker", "--host", WSL_SOCKET, *arguments]
