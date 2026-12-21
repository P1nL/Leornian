"""Inspect and update the selected project's Git history under the work grant."""

import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError

from .local_files import LocalFiles, private_path


class GitView(Contract):
    output: str


def _git(files: LocalFiles, *arguments: str):
    git = shutil.which("git")
    directory = files.root / ".git"
    if not git:
        raise BusinessError("precondition_failed", "请先配置本机 Git。")
    if not files.directory or directory.is_symlink() or directory.is_junction():
        raise BusinessError("precondition_failed", "请在授权的工程根目录操作 Git。")
    if arguments[0] != "init" and not directory.is_dir():
        raise BusinessError("precondition_failed", "请先在作品目录初始化 Git。")
    environment = {name: os.environ[name] for name in ("PATH", "SYSTEMROOT", "WINDIR", "TMP")
                   if name in os.environ}
    environment.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
                       GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_LITERAL_PATHSPECS="1", GIT_CEILING_DIRECTORIES=str(files.root.parent))
    if arguments[0] == "commit":
        # Use the learner's configured authorship without importing hooks or credentials.
        for field in ("name", "email"):
            value = subprocess.run(
                [git, "config", "--global", "--get", f"user.{field}"],
                capture_output=True, timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if value.returncode == 0:
                for role in ("AUTHOR", "COMMITTER"):
                    environment[f"GIT_{role}_{field.upper()}"] = value.stdout.decode().strip()
    try:
        result = subprocess.run(
            [git, "--no-pager", "-c", "core.quotepath=false", "-c", "core.fsmonitor=false",
             "-c", f"core.hooksPath={os.devnull}", "-c", "commit.gpgSign=false", *arguments],
            cwd=files.root, env=environment, stdin=subprocess.DEVNULL, capture_output=True,
            timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as error:
        if arguments[0] in {"commit", "init", "add", "switch"}:
            raise OSError("Git 操作超时，请核对原仓库。") from error
        raise BusinessError("precondition_failed", "读取 Git 超时，请核对仓库。") from None
    except OSError:
        raise BusinessError("precondition_failed", "请核对本机 Git 安装和仓库状态。") from None
    return result


def git_head(files: LocalFiles):
    if not files.directory or not (files.root / ".git").is_dir() or not shutil.which("git"):
        return None
    result = _git(files, "rev-parse", "--verify", "HEAD")
    return result.stdout.decode("ascii").strip() if result.returncode == 0 else None


def git_position(files: LocalFiles):
    result = _git(files, "symbolic-ref", "--quiet", "HEAD")
    return {"head": git_head(files), "branch": result.stdout.decode("utf8").strip() or None}


def create_branch(files: LocalFiles, name: str, expected_head: str):
    if (not expected_head or name.startswith("-") or name.startswith("@")
            or _git(files, "check-ref-format", "--branch", name).returncode):
        raise BusinessError("invalid_request", "请核对新分支名称和当前提交。")
    if git_head(files) != expected_head:
        raise BusinessError("stale_version", "分支起点已变化，请重新核对。")
    if _git(files, "switch", "-c", name).returncode:
        raise BusinessError("precondition_failed", "新分支创建失败，请查看当前仓库状态。")
    return {"branch": name, "commit": git_head(files)}


def remote_target(files: LocalFiles, name: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_./-]{0,127}", name):
        raise BusinessError("invalid_request", "请使用已有远端名称。")
    result = _git(files, "remote", "get-url", name)
    address = result.stdout.decode("utf8").rstrip("\r\n")
    if result.returncode or not address or any(c in address for c in "\r\n\0"):
        raise BusinessError("not_found", "请先核对已关联的远端。")
    if Path(address).is_absolute() and not address.startswith(("//", "\\\\")):
        return address
    parsed = urlsplit(address)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.query or parsed.fragment or "\\" in address):
        raise BusinessError("precondition_failed", "请使用没有内嵌凭据的 HTTPS 仓库地址。")
    return address


def remote_branches(address: str):
    """Query the approved URL outside the working repository's config and hooks."""
    git = shutil.which("git")
    if not git:
        raise BusinessError("precondition_failed", "请先配置本机 Git。")
    environment = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "TMP")
                   if key in os.environ}
    environment.update(
        GIT_ALLOW_PROTOCOL="file" if Path(address).is_absolute() else "https",
        GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
    )
    with TemporaryDirectory(prefix="leornian-refs-") as folder:
        environment["GIT_CEILING_DIRECTORIES"] = str(Path(folder).parent)
        try:
            result = subprocess.run(
                [git, "-c", "http.followRedirects=false", "-c", "credential.helper=",
                 "ls-remote", "--heads", "--refs", "--", address],
                cwd=folder, env=environment, stdin=subprocess.DEVNULL, capture_output=True,
                timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired):
            raise BusinessError("precondition_failed", "无法读取远端分支。") from None
    if result.returncode:
        raise BusinessError("precondition_failed", "请核对远端地址和访问权限。")
    return {"output": result.stdout[:12000].decode("utf8", errors="replace")}


def snapshot_changes(files: LocalFiles, revision: str, paths: list[str]):
    result = _git(files, "status", "--porcelain=v1", "-z", "--no-renames", "--ignored",
                  "--untracked-files=all", "--", *paths)
    if result.returncode or git_head(files) != revision:
        raise BusinessError("stale_version", "仓库已变化，请核对快照文件和当前提交。")
    changed = {entry[3:].decode("utf8") for entry in result.stdout.split(b"\0") if entry}
    return [name for name in paths if name in changed]


def _model_diff(files: LocalFiles):
    # Restrict the diff producer before reading any content from private or linked files.
    base = git_head(files)
    options = ["--no-ext-diff", "--no-textconv", "--no-renames", "--no-color"]
    if base:
        options.append(base)
    names = _git(files, "diff", "--name-only", "-z", *options, "--")
    if names.returncode:
        raise BusinessError("precondition_failed", "无法读取当前修改。")
    output = bytearray()
    for name in names.stdout.decode("utf8", errors="replace").split("\0"):
        if not name or private_path(Path(name)):
            continue
        try:
            files.resolve(name)
        except BusinessError:
            continue
        diff = _git(files, "diff", *options, "--", name)
        if diff.returncode:
            raise BusinessError("precondition_failed", "请核对当前文件修改。")
        output.extend(diff.stdout)
        if len(output) >= 12000:
            break
    return GitView(output=output[:12000].decode("utf8", errors="replace"))


def git_view(files: LocalFiles, view: str) -> GitView:
    if files.for_model and view == "diff":
        return _model_diff(files)
    commands = {
        "status": ["status", "--short", "--branch"],
        "branches": ["branch", "--no-color", "--list"],
        "history": ["log", "-40", "--oneline", "--decorate", "--no-show-signature"],
        "diff": ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "HEAD", "--"],
    }
    result = _git(files, *commands[view])
    if result.returncode and view == "diff":
        result = _git(files, *[arg for arg in commands[view] if arg != "HEAD"])
    if result.returncode:
        raise BusinessError("precondition_failed", "无法读取此 Git 记录，请检查仓库和首次提交。")
    return GitView(output=result.stdout[:256_000].decode("utf8", errors="replace"))


def initialize(files: LocalFiles):
    if (files.root / ".git").exists():
        return {"existing": True, "status": git_view(files, "status").output}
    if _git(files, "init", "--quiet").returncode:
        raise BusinessError("precondition_failed", "本地 Git 仓库初始化未完成。")
    return {"existing": False, "status": git_view(files, "status").output}


def commit(files: LocalFiles, paths: list[str], message: str):
    for name in paths:
        if not files.resolve(name).is_file():
            raise BusinessError("stale_version", "请逐项选择需要提交的普通文件。")
    if _git(files, "add", "--intent-to-add", "--", *paths).returncode:
        raise BusinessError("precondition_failed", "请核对待提交的文件和忽略规则。")
    result = _git(files, "commit", "--only", "-m", message, "--", *paths)
    if result.returncode:
        raise BusinessError("precondition_failed", "请核对修改及当前仓库的 Git 作者设置。")
    return {"summary": result.stdout.decode("utf8", errors="replace")[:3000],
            "commit": _git(files, "rev-parse", "HEAD").stdout.decode().strip()}
