"""Read the selected project's local Git state without changing the index."""

import os
import shutil
import subprocess
from pathlib import Path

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
        if arguments[0] in {"commit", "init", "add"}:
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
