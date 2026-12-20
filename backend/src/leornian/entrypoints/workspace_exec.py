import asyncio
import json
from contextvars import ContextVar
from dataclasses import dataclass

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.pipeline import AgenticLoopPipeline
from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolParameter, ToolResult
from deeptutor.multi_user.context import get_current_user
from deeptutor.multi_user.models import LOCAL_ADMIN_ID
from deeptutor.multi_user.tool_access import exec_override
from deeptutor.runtime.registry.tool_registry import get_tool_registry
from deeptutor.tools.builtin_specs import BUILTIN_TOOL_SPEC_BY_NAME, BuiltinToolSpec
from leornian.bootstrap.workspace_runs import WorkspaceGrant, WorkspaceRuns
from leornian.shared_kernel.errors import BusinessError


@dataclass(frozen=True)
class RunScope:
    runs: WorkspaceRuns
    grant: WorkspaceGrant
    session: str
    turn: str


_active: ContextVar[RunScope | None] = ContextVar("leornian_workspace_exec", default=None)


class WorkspacePythonTool(BaseTool):
    def get_definition(self):
        return ToolDefinition(
            name="exec",
            description="Run Python standard-library code in the local Leornian Runner when "
            "execution is needed. Return actual stdout, stderr and exit status. No shell, "
            "workspace files, network, package installation or grades. For ordinary Q&A, "
            "answer directly without running code.",
            parameters=[
                ToolParameter("code", "string", "Complete Python source (up to 20000 characters)."),
                ToolParameter("stdin", "string", "Optional text input, not a file path.", False),
            ],
        )

    async def execute(self, *, code=None, stdin="", language="python", event_sink=None, **kwargs):
        scope = _active.get()
        if scope is None or get_current_user().id != LOCAL_ADMIN_ID or exec_override() is False:
            return ToolResult(content="当前对话没有本机执行许可。", success=False)
        if (language not in ("python", "py", "python3") or kwargs
                or not isinstance(code, str) or not 0 < len(code) <= 20000
                or not isinstance(stdin, str) or len(stdin) > 8192
                or "\x00" in code or "\x00" in stdin):
            return ToolResult(content="请只提供 Python 标准库源码和可选的文本输入。", success=False)
        command = None
        try:
            command = await asyncio.to_thread(
                scope.runs.submit, scope.grant, scope.session, scope.turn, code, stdin,
            )
            deadline = asyncio.get_running_loop().time() + 90
            while True:
                status, report = await asyncio.to_thread(scope.runs.receipt, scope.grant, command)
                if status == "reported":
                    cases = report.get("cases") or []
                    output = cases[0] if cases else report.get("compilation")
                    if output:
                        return ToolResult(
                            content=json.dumps(output, ensure_ascii=False),
                            metadata={"command_id": str(command)},
                            success=output["outcome"] == "completed" and output["exit_code"] == 0,
                        )
                if status not in {"queued", "running"}:
                    return ToolResult(content="本次运行未取得有效回执。", success=False)
                if asyncio.get_running_loop().time() >= deadline:
                    await asyncio.to_thread(scope.runs.receipt, scope.grant, command, cancel=True)
                    return ToolResult(content="等待本机运行超时，未取得输出。", success=False)
                await asyncio.sleep(0.5)
        except BusinessError as error:
            return ToolResult(content=error.message, success=False)
        except asyncio.CancelledError:
            if command is not None:
                await asyncio.to_thread(scope.runs.receipt, scope.grant, command, cancel=True)
            raise


def install_workspace_execution(database, settings):
    runs = WorkspaceRuns(database, settings.workspace_owner_file)

    async def allowed(pipeline, context):
        pipeline.leornian_run_scope = None
        turn = context.runtime.turn_id
        if (not turn or not context.session_id or pipeline._is_partner_turn(context)
                or context.active_capability not in {None, "", "chat", "immersive_reading"}
                or get_current_user().id != LOCAL_ADMIN_ID or exec_override() is False
                or context.allowed_builtin_tools is not None
                and "exec" not in context.allowed_builtin_tools):
            return False
        try:
            grant = WorkspaceGrant.read(settings.workspace_owner_file)
        except BusinessError:
            return False
        pipeline.leornian_run_scope = RunScope(runs, grant, context.session_id, str(turn))
        return True

    async def dispatch(pipeline, **kwargs):
        token = _active.set(getattr(pipeline, "leornian_run_scope", None))
        try:
            return await AgenticLoopPipeline._dispatch_tool_calls(pipeline, **kwargs)
        finally:
            _active.reset(token)

    def augment(pipeline, name, args, context):
        if name == "exec":
            return args
        return AgenticLoopPipeline._augment_tool_kwargs(pipeline, name, args, context)

    AgenticChatPipeline._exec_allowed = allowed
    AgenticChatPipeline._dispatch_tool_calls = dispatch
    AgenticChatPipeline._augment_tool_kwargs = augment
    spec = BuiltinToolSpec("exec", "leornian.entrypoints.workspace_exec:WorkspacePythonTool")
    BUILTIN_TOOL_SPEC_BY_NAME[spec.name] = spec
    get_tool_registry().register(spec.create())
