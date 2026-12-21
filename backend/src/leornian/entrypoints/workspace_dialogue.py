"""Adapt the workspace's prompt, stream and tool effects to the Leornian runtime."""

import asyncio
from time import monotonic
from types import SimpleNamespace
from uuid import uuid4

from deeptutor.agents._shared.capability_result import emit_capability_result
from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.agent_loop import (
    MAX_REASONING_ONLY_RECOVERIES,
    MAX_SETTLEMENT_ROUNDS,
)
from deeptutor.agents.loop.agent_loop import AgentLoop as StreamEffects
from deeptutor.multi_user.context import get_current_user
from deeptutor.multi_user.models import LOCAL_ADMIN_ID
from deeptutor.services.session import get_session_store
from deeptutor.services.workspace import get_content_workspace_service

from leornian.agent_runtime.dialogue import DialogueTurn
from leornian.agent_runtime.loop import AgentLoop
from leornian.bootstrap.dialogue import DialogueSupport
from leornian.bootstrap.work_context import WorkTurn, scope_work_history
from leornian.entrypoints.dialogue import ordinary_store
from leornian.entrypoints.workspace_actions import WorkspaceLoopHost, recovered_wait, work_schema
from leornian.entrypoints.workspace_knowledge import (
    install_workspace_knowledge,
    selected_knowledge,
    verify_selected_knowledge,
)
from leornian.modules.execution.work_operations import WorkOperations
from leornian.modules.tutor.message_blocks import SIMULATION_INSTRUCTION, wants_simulation
from leornian.shared_kernel.errors import BusinessError


class WorkspaceEffects(StreamEffects):
    def __init__(self, turn, support, work=None, **options):
        super().__init__(**options)
        self.turn = turn
        self.support = support
        self.work = work
        self.provider = self.client.chat.completions
        # The SDK client may be pooled across identities. Wrap only this turn's invocation.
        self.client = SimpleNamespace(chat=SimpleNamespace(completions=self))
        self.call_id = None
        self.initial_request = True

    async def run(self):
        # Emit once, after the native adapter has recorded the final model/tool history.
        publish = self.pipeline.emit_result
        self.pipeline.emit_result = False
        try:
            result = await super().run()
        finally:
            self.pipeline.emit_result = publish
        result.update(scheduler="leornian", run_id=str(self.turn.id))
        if publish:
            await emit_capability_result(
                self.stream, result, source=self.source, usage=self.pipeline.usage,
            )
        return result

    def verify_context(self, connection):
        verify_selected_knowledge()
        result = self.support.verify(connection) if self.support else {}
        if self.work:
            result.update(self.work.verify(connection, check_version=self.initial_request))
        return result

    async def create(self, **request):
        if self.call_id is not None:
            raise BusinessError("unknown_unresolved", "上一次模型调用结果待核对，请查看原会话。")
        tools = [tool["function"]["name"] for tool in request.get("tools") or []
                 if tool.get("type") == "function"]
        if self.support:
            # Keep private context outside the workspace's replay history and the stable prefix.
            await ordinary_store(self.support.session_id)
            messages = list(request["messages"])
            position = next((i for i in reversed(range(len(messages)))
                             if messages[i]["role"] == "user"), len(messages))
            messages.insert(position, {"role": "user", "content": self.support.prompt()})
            request["messages"] = messages
        self.call_id = await asyncio.to_thread(
            self.turn.dispatch, self.pipeline.binding, self.pipeline.model, tools,
            self.pipeline.reasoning_effort,
            check_context=self.verify_context,
        )
        self.started = monotonic()
        self.initial_request = False
        try:
            return await self.provider.create(**request)
        except BaseException as exc:
            status = getattr(exc, "status_code", None)
            await asyncio.to_thread(self.turn.reject, self.call_id, status)
            if isinstance(status, int) and 400 <= status < 500:
                # The effects adapter may correct a specifically rejected request option.
                self.call_id = None
            raise

    async def _call_llm(self, **kwargs):
        result = await super()._call_llm(**kwargs)
        if self.call_id is not None:
            await asyncio.to_thread(
                self.turn.complete, self.call_id, result.usage, result.finish_reason,
                monotonic() - self.started,
            )
            self.call_id = None
        return result

    async def _run_loop(self, *, messages, state, checkpoint_boundary, scheduler=None):
        host = WorkspaceLoopHost(self, messages, state, checkpoint_boundary)
        rounds = 0
        if resume := recovered_wait.get():
            if self.turn.id != resume["dialogue_id"] or not self.work:
                raise BusinessError("resume_not_allowed", "原协作已失效。")
            await host.resume_choice(resume)
            rounds = resume["request"]["continuation"]["rounds"]
        outcome = await AgentLoop.stream(
            host,
            max_rounds=max(1, self.pipeline.effective_max_rounds(self.context) - rounds),
            settlement_limit=MAX_SETTLEMENT_ROUNDS,
            empty_limit=MAX_REASONING_ONLY_RECOVERIES,
        )
        if outcome.completed and self.support and self.support.evidence:
            state.sources.append({
                "presentation": "course_material", "title": "课程教材",
                "dialogue_run": str(self.turn.id),
            })
        return outcome


async def _companion_surface(pipeline, context):
    if (not context.session_id or pipeline._current_user_id() != LOCAL_ADMIN_ID
            or pipeline._is_partner_turn(context)):
        return None
    if context.active_capability in {"immersive_reading", "reading"}:
        return "reading"
    if context.active_capability not in {None, "", "chat", "co_writer"}:
        return None
    session = await get_session_store().get_session(context.session_id)
    prefs = (session or {}).get("preferences") or {}
    if prefs.get("note_document_id") or context.metadata.get("note_document_id"):
        return "notes"
    if (prefs.get("workspace_mode") == "immersive_reading" or prefs.get("reading_workspace_id")
            or prefs.get("book_id")):
        return "reading"
    return None


async def _effects(pipeline, context, stream, turn, settings, companion=None):
    support, work, previous = None, None, None
    ordinary = (
        not companion and context.active_capability in {None, "", "chat"} and context.session_id
        and pipeline._current_user_id() == LOCAL_ADMIN_ID and not pipeline._is_partner_turn(context)
    )
    if ordinary or companion:
        work = await asyncio.to_thread(
            WorkTurn.prepare, turn.database, settings, context.session_id,
            model=pipeline.model, base_url=pipeline.base_url, api_key=pipeline.api_key,
            selection=context.metadata.get("llm_selection") or None,
            companion=companion,
        )
        previous = scope_work_history(context, work)
    if context.runtime.workspace is None:
        context.runtime.workspace = get_content_workspace_service().create_runtime_context(
            capability=context.active_capability or pipeline.workspace_namespace,
            session_id=context.session_id or "direct",
            turn_id=context.runtime.turn_id or pipeline._workspace_key(context),
        )
    await pipeline._prepare_deferred_tools(context)
    await pipeline._prepare_kb_manifests(context)
    pipeline._exec_enabled = await pipeline._exec_allowed(context)
    enabled = pipeline._compose_enabled_tools(context)
    tools = []
    schemas = None
    if enabled and pipeline._can_use_native_tool_calling():
        tools = enabled
        schemas = pipeline._build_llm_tool_schemas(enabled, context)
        if schemas is not None and pipeline._tool_view is not None:
            pipeline._tool_view.attach(schemas)
        if schemas:
            prior = (context.runtime.previous_model_turn or {}).get("tools") or []
            order = {item["function"]["name"]: i for i, item in enumerate(prior)}
            schemas.sort(key=lambda item: order.get(item["function"]["name"], len(order)))
    pipeline.leornian_snapshots = work.snapshots(previous) if work else {}
    if (work and work.binding and context.allowed_builtin_tools is None
            and pipeline._can_use_native_tool_calling()
            and not work.facts.get("storage") == "internal"):
        schemas = [*(schemas or []), work_schema()]
    if wants_simulation(context.user_message or ""):
        pipeline.leornian_snapshots["leornian.simulation"] = SIMULATION_INSTRUCTION
    if ordinary and DialogueSupport.requested(context.user_message):
        try:
            support = await asyncio.to_thread(
                DialogueSupport.prepare, turn.database, settings, context.session_id,
                context.user_message, model=pipeline.model, base_url=pipeline.base_url,
                api_key=pipeline.api_key,
            )
        except BusinessError:
            # Missing optional context does not block free conversation.
            support = None
    return WorkspaceEffects(
        turn, support, work, pipeline=pipeline, context=context, stream=stream, enabled_tools=tools,
        tool_schemas=schemas, client=pipeline._build_openai_client(),
    )


async def reconcile_dialogues(database):
    """Reconcile terminal turns after workspace lease recovery."""
    pending = await asyncio.to_thread(DialogueTurn.running, database, get_current_user().id)
    if not pending:
        return
    store = get_session_store()
    terminal = {"failed": "failed", "cancelled": "cancelled", "completed": "succeeded"}
    for row in pending:
        turn = await store.get_turn(row["turn_key"])
        if (turn and turn["session_id"] == row["session_key"]
                and turn["status"] in terminal):
            await asyncio.to_thread(
                DialogueTurn(database, row["id"]).finish, terminal[turn["status"]],
                close_operations=_reconcile_work,
            )


def _reconcile_work(connection, actor, session, turn):
    WorkOperations(connection, actor).recover_terminal_turn(session, turn)


def install_dialogue(database, settings):
    from deeptutor.agents.loop.pipeline import AgenticLoopPipeline

    install_workspace_knowledge()

    def build_system(pipeline, *args, **kwargs):
        result = AgenticLoopPipeline._build_system_prompt(pipeline, *args, **kwargs)
        pipeline._runtime_snapshots.update(getattr(pipeline, "leornian_snapshots", {}))
        return result

    async def run(pipeline, context, stream):
        companion = await _companion_surface(pipeline, context)
        resume = recovered_wait.get()
        if resume:
            if (str(context.session_id) != resume["session_key"]
                    or str(context.runtime.turn_id) != resume["turn_key"]):
                raise BusinessError("resume_not_allowed", "当前回合与原请求不匹配。")
            turn = DialogueTurn(database, resume["dialogue_id"])
        else:
            turn = await asyncio.to_thread(
                DialogueTurn.start, database, pipeline._current_user_id(),
                str(context.session_id or "direct"), str(context.runtime.turn_id or uuid4()),
                companion or str(context.active_capability or "chat"),
            )
        status = "failed"
        try:
            effects = await _effects(pipeline, context, stream, turn, settings, companion)
            with selected_knowledge(pipeline, context):
                result = await effects.run()
            status = "succeeded" if result["completed"] else "paused"
            pipeline.last_result = result
            return pipeline.last_result
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        finally:
            await asyncio.shield(
                asyncio.to_thread(turn.finish, status, close_operations=_reconcile_work)
            )

    AgenticChatPipeline._build_system_prompt = build_system
    AgenticChatPipeline.run = run
