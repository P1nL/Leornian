"""Read the selected project's local Git state without changing the index."""

import os
import subprocess

from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError

from .local_files import LocalFiles


class GitView(Contract):
    output: str


def git_view(files: LocalFiles, view: str) -> GitView:
    if not files.directory or not (files.root / ".git").exists():
        raise BusinessError("precondition_failed", "请先在作品目录初始化 Git。")
    commands = {
        "status": ["status", "--short", "--branch"],
        "history": ["log", "-40", "--oneline", "--decorate", "--no-show-signature"],
        "diff": ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "HEAD", "--"],
    }
    environment = {name: os.environ[name] for name in ("PATH", "SYSTEMROOT", "WINDIR", "TMP")
                   if name in os.environ}
    environment.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
                       GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    try:
        result = subprocess.run(
            ["git", "--no-pager", "-c", "core.quotepath=false", "-c", "core.fsmonitor=false",
             "-c", f"core.hooksPath={os.devnull}", *commands[view]],
            cwd=files.root, env=environment, stdin=subprocess.DEVNULL, capture_output=True,
            timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        raise BusinessError("precondition_failed", "请核对本机 Git 安装和仓库状态。") from None
    if result.returncode:
        raise BusinessError("precondition_failed", "无法读取此 Git 记录，请检查仓库和首次提交。")
    return GitView(output=result.stdout[:256_000].decode("utf8", errors="replace"))
