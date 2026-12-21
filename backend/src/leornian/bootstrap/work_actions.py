"""Enforce the scope of each requested operation at admission, dispatch and resumption."""

import json
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from leornian.agent_runtime.collaboration import Collaboration, WorkContext
from leornian.bootstrap.host import HostWorkflow, require_device, work_course_links
from leornian.modules.assessment.gates import Gates
from leornian.modules.execution.local_files import (
    LocalEdit,
    LocalFiles,
    picked_location,
    read_only_inputs,
)
from leornian.modules.execution.work_git import (
    commit,
    create_branch,
    git_position,
    git_view,
    initialize,
    remote_branches,
    remote_target,
)
from leornian.modules.execution.work_operations import WorkAction, WorkOperations
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.learning.portfolio_works import Works
from leornian.platform.models import UserModels
from leornian.shared_kernel.errors import BusinessError

READ_ONLY = {"tree", "read", "search", "git_status", "git_diff", "git_history", "git_branches"}
LOCATION = {"open", "create"}
APPROVALS = {"仅此一次": "once", "本次会话允许": "session", "此作品始终允许": "work"}


def _confirmed_location(data, scope):
    selected = scope.get("selected_location")
    if not selected:
        raise BusinessError("precondition_failed", "请在本条消息中选择作品。")
    current = picked_location(data.path or selected["path"], create=data.action == "create")
    if current != selected:
        raise BusinessError("stale_version", "所选文件或目录已被替换或修改，请重新核对。")
    return selected["path"]


def _approval(action, access, versions):
    if action.action in LOCATION:
        return action.action, action.path
    if action.action in READ_ONLY:
        return None
    if action.action == "terminal":
        if action.paths:
            scope = json.dumps(action.paths, ensure_ascii=False) + "\n" + action.text
            return ("network_inputs" if action.network else "terminal_inputs"), scope
        if action.network:
            return "network", action.text
        if access != "extended":
            return "terminal", action.text
    if action.action in {"git_commit", "git_init"}:
        return action.action, ", ".join(action.paths) or "."
    if action.action == "git_remote_branches":
        return action.action, versions["remote"]
    if action.action == "git_new_branch":
        return action.action, action.path
    if access == "read":
        return action.action, action.path or action.text
    return None


def _state(files: LocalFiles, data: WorkAction):
    if data.action == "git_remote_branches":
        return {"remote": remote_target(files, data.path)}
    if data.action == "git_commit":
        return {**git_position(files), "files": {
            name: files.read(name).revision for name in data.paths
        }}
    if data.action == "git_new_branch":
        return git_position(files)
    if data.action in {"edit", "write"}:
        path = files.resolve(data.path)
        if data.action == "write" and path.exists():
            raise BusinessError("stale_version", "文件已存在，请读取后使用精确替换。")
        if data.action == "edit":
            current = files.read(data.path)
            if current.content.count(data.original) != 1:
                raise BusinessError("stale_version", "待替换原文需要在当前文件中唯一匹配。")
            return {data.path: current.revision}
    return {}


def _search(files, data):
    matches = []
    todo = [data.path]
    while todo and len(matches) < 40:
        for entry in files.tree(todo.pop()).entries:
            if entry.directory:
                if entry.name not in {"node_modules", ".venv", "target", "dist", ".next"}:
                    todo.append(entry.path)
                continue
            try:
                item = files.read(entry.path)
            except (OSError, BusinessError):
                continue
            for number, text in enumerate(item.content.splitlines(), 1):
                if data.text.casefold() in text.casefold():
                    matches.append({"path": entry.path, "line": number, "text": text[:320]})
                    if len(matches) == 40:
                        return {"matches": matches}
    return {"matches": matches}


def _perform(files, operation, data, scope):
    if data.action == "tree":
        tree = files.tree(data.path)
        return {"git": tree.git, "entries": [
            item.path + ("/" if item.directory else "") for item in tree.entries[:200]
        ]}
    if data.action == "read":
        item = files.read(data.path)
        return {"revision": item.revision, "text": item.content[data.offset:data.offset + 8000],
                "length": len(item.content)}
    if data.action == "search":
        return _search(files, data)
    if data.action in {"write", "edit"}:
        current = None
        text = data.text
        if data.action == "edit":
            current = files.read(data.path)
            text = current.content.replace(data.original, data.text, 1)
        item = files.edit(LocalEdit(
            path=data.path, content=text, expected_revision=scope["versions"].get(data.path),
            command_id=operation,
        ))
        return {"path": data.path, "revision": item.revision, "change_id": str(operation)}
    if data.action == "undo":
        return {"restored": files.undo(UUID(data.text), operation)}
    if data.action == "git_init":
        return initialize(files)
    if data.action == "git_commit":
        return commit(files, data.paths, data.text)
    if data.action == "git_new_branch":
        return create_branch(files, data.path, scope["versions"]["head"])
    if data.action == "git_remote_branches":
        return remote_branches(scope["versions"]["remote"])
    return {"output": git_view(files, data.action.removeprefix("git_")).output[:12000]}


@dataclass
class WorkActions:
    database: object
    settings: object
    actor_id: UUID
    session: str
    turn: str
    work_id: UUID | None
    binding: dict
    context: WorkContext | None = None

    def _course(self, conn, actor):
        current = Collaboration(conn, self.actor_id).context(self.session)
        if self.context is not None and self.context != current:
            raise BusinessError("stale_version", "提问引用的作品已变化，请重新核对。")
        if not current or not current.plan_id:
            return None
        if current.work_id != self.work_id:
            raise BusinessError("stale_version", "当前协作对象已变化。")
        links = work_course_links(Works(conn).catalog(actor, self.work_id)[0], current)
        return links[0] if current.node_key else None

    def _owner(self, conn):
        actor = Identity(PgIdentityStore(conn)).get_actor(self.actor_id)
        require_device(self.settings, actor)
        Gates(conn).require_no_exam(actor)
        UserModels(conn, self.settings).validate_binding(actor, self.binding, require_private=True)
        return actor

    def _files(self, conn, actor, *, writing=False):
        if not self.work_id:
            raise BusinessError("precondition_failed", "请先打开或创建本地作品。")
        work = Works(conn).require(actor, self.work_id)
        if work["kind"] != "local":
            raise BusinessError("precondition_failed", "此工具限本地作品使用。")
        return LocalFiles(conn, self.actor_id, self.work_id, writing=writing, for_model=True)

    def pending(self, operation):
        with self.database.transaction() as conn:
            actor = self._owner(conn)
            row = WorkOperations(conn, self.actor_id).get(operation)
            if (row["session_key"] != self.session or row["turn_key"] != self.turn
                    or row["status"] != "pending"):
                raise BusinessError("resume_not_allowed", "原操作已处理或已失效。")
            if row["work_id"]:
                self.work_id = row["work_id"]
                self._files(conn, actor)
            return row

    def recorded(self, operation, call, *, interrupted=False):
        """Recover an effect's identity and outcome without replaying its inputs or output."""
        with self.database.transaction() as conn:
            actor = self._owner(conn)
            operations = WorkOperations(conn, self.actor_id)
            row = operations.get(operation, lock=True)
            if (row["session_key"] != self.session or row["turn_key"] != self.turn
                    or row["call_key"] != call or not self._scope_current(conn, row)):
                raise BusinessError("resume_not_allowed", "该操作不属于当前协作范围。")
            work_id = row["work_id"]
            if row["operation"] in LOCATION and (row["result"] or {}).get("work_id"):
                work_id = UUID(row["result"]["work_id"])
                if interrupted and not self.work_id:
                    current = Collaboration(conn, self.actor_id).context(self.session)
                    self.work_id = current.work_id if current else None
            if work_id:
                if work_id != self.work_id:
                    raise BusinessError("stale_version", "原作品已切换。")
                self._files(conn, actor)
            if interrupted and row["status"] in {"running", "pending"}:
                operations.recover_terminal_turn(self.session, self.turn)
                row = operations.get(operation)
            return {
                "operation_id": str(operation), "action": row["operation"], "status": row["status"],
            }

    def prepare(self, call: str, data: WorkAction):
        with self.database.transaction() as conn:
            actor = self._owner(conn)
            control = Collaboration(conn, self.actor_id).get(
                self.session, "work", create=True, lock=True,
            )
            operations = WorkOperations(conn, self.actor_id)
            existing = operations.find(
                self.work_id, control.generation, self.session, self.turn, call, data,
            )
            if existing:
                if self.work_id:
                    self._files(conn, actor)
                return existing
            if data.action not in READ_ONLY:
                operations.ensure_known(self.work_id, data)
            versions = {}
            if data.action in LOCATION:
                if self.work_id:
                    raise BusinessError(
                        "precondition_failed", "请从普通对话或作品首页打开其他作品。",
                    )
                if data.path and not Path(data.path).is_absolute():
                    raise BusinessError("invalid_request", "请让用户选择本机绝对路径。")
            else:
                files = self._files(conn, actor)
                versions = _state(files, data)
                if not files.directory and data.action == "terminal":
                    raise BusinessError("precondition_failed", "运行工程命令需要打开文件夹。")
            permission = _approval(data, control.access, versions)
            if permission and data.action not in LOCATION:
                if any((grant.capability, grant.target) == permission
                       for grant in operations.grants(self.work_id, control.generation)):
                    permission = None
            if permission and control.approval == "existing":
                raise BusinessError("precondition_failed", "该操作超出已有权限，请使用已授权范围。")
            scope = {
                "access": control.access, "revision": control.revision,
                "defaults_revision": control.defaults_revision,
                "permission": list(permission) if permission else None,
                "versions": versions,
            }
            if permission and data.action == "terminal":
                from leornian.modules.execution.host_process import terminal_input_version

                scope["terminal_version"] = terminal_input_version(files.root)
            if self.work_id:
                scope["course"] = self._course(conn, actor)
            if data.action in LOCATION and data.path:
                scope["selected_location"] = picked_location(
                    data.path, create=data.action == "create",
                )
            return operations.prepare(
                self.work_id, control.generation, self.session, self.turn, call, data, scope,
            )

    def claim(self, operation, answer):
        with self.database.transaction() as conn:
            actor = self._owner(conn)
            control = Collaboration(conn, self.actor_id).get(self.session, "work", lock=True)
            operations = WorkOperations(conn, self.actor_id)
            row = operations.get(operation, lock=True)
            data = WorkAction.model_validate(row["request"])
            scope = row["scope"]
            if (row["generation"] != control.generation or row["session_key"] != self.session
                    or row["turn_key"] != self.turn or row["work_id"] != self.work_id
                    or scope["revision"] != control.revision
                    or scope["defaults_revision"] != control.defaults_revision):
                raise BusinessError("stale_version", "协作范围已改变，请重新核对操作。")
            if row["status"] in {"running", "unknown"}:
                raise BusinessError("unknown_unresolved", "当前操作结果尚待核对，请勿重发。")
            if row["status"] != "pending":
                return row, row["result"] or {"status": row["status"]}
            if self.work_id and scope.get("course") != self._course(conn, actor):
                raise BusinessError("stale_version", "操作对应的课程节点已变化。")
            permission = scope["permission"]
            inputs = data.paths if data.action == "terminal" else []
            if permission:
                if answer not in APPROVALS:
                    result = {"status": "declined", "feedback": answer}
                    operations.finish(operation, "declined", result)
                    return row, result
                lifetime = APPROVALS[answer]
                if data.action in LOCATION:
                    if lifetime != "once":
                        raise BusinessError("precondition_failed", "打开或创建作品仅支持单次批准。")
                    _confirmed_location(data, scope)
                if inputs:
                    scope["input_roots"] = read_only_inputs(inputs)
                if data.action == "terminal" and not scope.get("terminal_version"):
                    raise BusinessError("stale_version", "原命令未绑定工程输入，请重新核对。")
                if lifetime != "once" and data.action not in LOCATION:
                    if data.action != "terminal":
                        generation = control.generation if lifetime == "session" else None
                        operations.grant(self.work_id, generation, *permission)
                    scope["lifetime"] = lifetime
            else:
                required = _approval(data, control.access, scope["versions"])
                if required and not any(
                    (grant.capability, grant.target) == required
                    for grant in operations.grants(self.work_id, control.generation)
                ):
                    raise BusinessError("precondition_failed", "该次操作的许可已撤销。")
                if inputs:
                    bound = operations.input_grant(self.work_id, control.generation, required)
                    if not bound or bound != read_only_inputs(inputs):
                        raise BusinessError("stale_version", "只读输入目录已更换，请重新授权。")
                    scope["input_roots"] = bound
            if data.action not in LOCATION:
                files = self._files(conn, actor, writing=data.action not in READ_ONLY)
                if _state(files, data) != scope["versions"]:
                    raise BusinessError("stale_version", "原文件已更新，请重新核对差异。")
            if data.action not in READ_ONLY:
                operations.ensure_known(self.work_id, data)
            operations.claim(operation, scope)
            return row, None

    def execute(self, operation, answer, emit, cancelled):
        row, recorded = self.claim(operation, answer)
        if recorded is not None:
            return recorded
        data = WorkAction.model_validate(row["request"])
        scope = row["scope"]
        try:
            if data.action == "terminal":
                result = self._terminal(row, data, emit, cancelled)
            else:
                with self.database.transaction() as conn:
                    actor = self._owner(conn)
                    if cancelled() or not self._active(conn, row):
                        raise BusinessError("resume_not_allowed", "协作已取消或授权已改变。")
                    if data.action in LOCATION:
                        controls = Collaboration(conn, self.actor_id)
                        bound = controls.context(self.session)
                        if bound:
                            raise BusinessError(
                                "precondition_failed", "请在普通对话中打开新作品，或使用作品首页。",
                            )
                        location = _confirmed_location(data, scope)
                        work = HostWorkflow(self.database, self.settings).open_in(
                            conn, actor, location, create=data.action == "create",
                        )
                        controls.bind(self.session, WorkContext(work_id=work.id))
                        result = {"work_id": str(work.id), "title": work.title}
                    else:
                        files = self._files(conn, actor, writing=data.action not in READ_ONLY)
                        if _state(files, data) != scope["versions"]:
                            raise BusinessError("stale_version", "原文件已变化。")
                        result = _perform(files, operation, data, scope)
                    WorkOperations(conn, self.actor_id).finish(operation, "completed", result)
                    return result
        except BusinessError as error:
            result = {"outcome": "failed", "message": error.message}
        except (OSError, ValueError):
            result = {"outcome": "unknown", "message": "操作中断，请核对原结果。"}
        with self.database.transaction() as conn:
            status = result["outcome"]
            if status not in {"completed", "cancelled", "unknown"}:
                status = "failed"
            WorkOperations(conn, self.actor_id).finish(operation, status, result)
        return result

    def _active(self, conn, row):
        operations = WorkOperations(conn, self.actor_id)
        current = operations.get(row["id"])
        if current["cancel_requested"] or current["status"] != "running":
            return False
        return self._scope_current(conn, row)

    def _scope_current(self, conn, row):
        operations = WorkOperations(conn, self.actor_id)
        control = Collaboration(conn, self.actor_id).get(self.session, "work")
        scope = row["scope"]
        if (row["generation"] != control.generation or scope["revision"] != control.revision
                or scope["defaults_revision"] != control.defaults_revision):
            return False
        if scope.get("course"):
            actor = Identity(PgIdentityStore(conn)).get_actor(self.actor_id)
            if scope["course"] != self._course(conn, actor):
                return False
        data = WorkAction.model_validate(row["request"])
        if scope.get("input_roots") and read_only_inputs(data.paths) != scope["input_roots"]:
            return False
        required = _approval(data, control.access, scope["versions"])
        if required and (not scope["permission"] or scope.get("lifetime")):
            return any((g.capability, g.target) == required
                       and (not scope.get("lifetime") or g.lifetime == scope["lifetime"])
                       for g in operations.grants(self.work_id, control.generation))
        return True

    def _terminal(self, row, data, emit, cancelled):
        from leornian.modules.execution.host_process import run_host_process

        with self.database.transaction() as conn:
            root = self._files(conn, self._owner(conn)).root

        def grant_verified_input():
            # The approval is not reusable until the command's actual input copy matches.
            scope = row["scope"]
            with self.database.transaction() as conn:
                self._files(conn, self._owner(conn))
                operations = WorkOperations(conn, self.actor_id)
                current = operations.get(row["id"], lock=True)
                current["scope"].pop("lifetime", None)
                if cancelled() or not self._active(conn, current):
                    raise BusinessError("resume_not_allowed", "协作已取消或授权已改变。")
                generation = row["generation"] if scope["lifetime"] == "session" else None
                operations.grant(
                    self.work_id, generation, *scope["permission"], inputs=scope.get("input_roots"),
                )

        def stopped():
            if cancelled():
                return True
            try:
                with self.database.transaction() as conn:
                    self._files(conn, self._owner(conn))
                    return not self._active(conn, row)
            except (BusinessError, OSError):
                return True

        output = {"stdout": "", "stderr": ""}

        def write(channel, text):
            output[channel] = (output[channel] + text)[-16000:]
            emit(channel, text)

        timing = {}
        result = run_host_process(
            root, data.text, access=row["scope"]["access"], network=data.network,
            timeout=data.timeout, emit=write, cancelled=stopped, timing=timing,
            extra_roots=tuple(Path(path) for path in data.paths),
            approved_inputs=row["scope"].get("input_roots"),
            approved_version=row["scope"].get("terminal_version"),
            on_verified=grant_verified_input if row["scope"].get("lifetime") else None,
        )
        return {**output, **result, "timing": timing}


def approval_card(row):
    action = WorkAction.model_validate(row["request"])
    if action.action == "open" and not action.path:
        return {"questions": [{
            "id": str(row["id"]), "header": "打开本地作品",
            "prompt": "请选择要在本次对话中打开的文件或文件夹。",
            "local_work_picker": True, "allow_free_text": False, "multi_select": False,
            "options": [{"label": "拒绝"}],
        }]}
    allowed = ["仅此一次"] if action.action in LOCATION else list(APPROVALS)
    names = {
        "open": "打开本地作品", "create": "创建本地作品", "edit": "修改文件",
        "write": "创建文件", "undo": "撤销修改", "git_init": "初始化本地仓库",
        "git_commit": "提交选定文件", "terminal": "运行主机命令",
        "git_new_branch": "从当前提交创建并切换分支",
        "git_remote_branches": "只读查询远端分支",
    }
    if action.action == "git_remote_branches":
        details = [action.path, row["scope"]["versions"]["remote"]]
    elif action.action == "git_new_branch":
        details = [action.path, row["scope"]["versions"]["head"]]
    elif action.action == "terminal" and action.paths:
        details = [action.text, *(
            f"只读输入 Extra{i}: {path}" for i, path in enumerate(action.paths, 1)
        )]
    elif action.action == "edit":
        replacement = action.text or "（删除原文）"
        details = [action.path, f"原文\n{action.original}", f"替换为\n{replacement}"]
    else:
        details = [action.path, *action.paths, action.text]
    if action.network:
        details.append("此命令请求网络访问。")
    prompt = names[action.action] + "\n" + "\n".join(item for item in details if item)
    return {"questions": [{
        "id": str(row["id"]), "header": "批准操作", "prompt": prompt,
        "options": [{"label": label} for label in [*allowed, "拒绝"]],
        "multi_select": False, "allow_free_text": True, "placeholder": "也可输入调整要求",
    }]}


def response_text(raw, operation):
    answers = raw.get("answers")
    if answers:
        answer = next((item for item in answers if item.get("questionId") == str(operation)), None)
        return str(answer.get("text", "")) if answer else "拒绝"
    return str(raw.get("text", "")).strip()


def tool_output(result):
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))
