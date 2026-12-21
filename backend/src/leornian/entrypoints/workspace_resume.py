"""Resume an orphaned workspace question without replaying the learner's first request."""

import asyncio
from contextlib import suppress
from copy import copy
from uuid import UUID

from deeptutor.multi_user.context import get_current_user
from deeptutor.runtime.coordination.worker_identity import owner_process_may_be_alive
from deeptutor.services.session import get_session_store
from deeptutor.services.session._turn_runtime_shared import _TurnExecution

from leornian.agent_runtime.collaboration import WorkContext
from leornian.agent_runtime.dialogue import DialogueTurn
from leornian.agent_runtime.user_waits import UserWait
from leornian.bootstrap.work_actions import WorkActions, tool_output
from leornian.bootstrap.work_context import local_owner
from leornian.entrypoints.dialogue import ordinary_store
from leornian.entrypoints.workspace_actions import WORK_TOOL, recovered_wait
from leornian.shared_kernel.errors import BusinessError


class ResumedJournal:
    """Check both the new worker lease and the existing durable journal fence."""

    def __init__(self, runtime, turn, lease, prefix):
        self.store = runtime.store
        self.coordinator = runtime.coordinator
        self.turn = turn
        self.lease = lease
        self.prefix = prefix

    def __getattr__(self, name):
        return getattr(self.store, name)

    async def _check(self, turn_id, token):
        live = await self.coordinator.get_lease(turn_id)
        if (not live or turn_id != self.turn["id"] or live.owner_id != self.lease.owner_id
                or token != live.fencing_token or token != self.lease.fencing_token):
            raise asyncio.CancelledError
        return self.turn["fencing_token"]

    async def transition_turn(self, turn_id, status, *, fencing_token, **options):
        fence = await self._check(turn_id, fencing_token)
        return await self.store.transition_turn(turn_id, status, fencing_token=fence, **options)

    async def append_events(self, turn_id, events, *, fencing_token):
        fence = await self._check(turn_id, fencing_token)
        return await self.store.append_events(turn_id, events, fencing_token=fence)

    async def add_message(self, **message):
        await self._check(self.turn["id"], self.lease.fencing_token)
        if message["role"] != "assistant" or message["session_id"] != self.turn["session_id"]:
            raise BusinessError("resume_not_allowed", "恢复时只能继续原消息。")
        message["content"] = self.prefix + message["content"]
        return await self.store.add_message(**message)


async def _record_interruption(journal, settings, wait, row, events):
    """An accepted decision can have had an effect even when no stream event survived."""
    session = await ordinary_store(wait.session)
    messages = await session.get_messages_for_context(wait.session)
    last = messages[-1] if messages else None
    if not last or (last.get("metadata") or {}).get("turn_id") != wait.turn:
        raise BusinessError("stale_version", "原对话分支已改变。")
    saved = row["request"]["continuation"]
    context = WorkContext.model_validate(saved["work"]) if saved["work"] else None
    actions = WorkActions(
        wait.database, settings, wait.actor_id, wait.session, wait.turn,
        context.work_id if context else None, saved["binding"], context,
    )
    operation = row["request"]["operation"]
    fence = journal.lease.fencing_token
    await journal._check(wait.turn, fence)
    receipt = await asyncio.to_thread(
        actions.recorded, UUID(operation), wait.call, interrupted=True,
    )
    summary = {
        "completed": "本机操作已完成，回复中断。请核对原操作回执。",
        "declined": "已拒绝本机操作。",
        "cancelled": "本机操作已取消。",
        "failed": "本机操作失败，请核对原操作回执。",
    }.get(receipt["status"], "本机操作结果未知，请先核对原结果。")
    if not any(
        event["type"] == "tool_result" and event["metadata"].get("operation_id") == operation
        and "work_result" in (event["metadata"].get("tool_metadata") or {}) for event in events
    ):
        await journal.append_events(wait.turn, [{
            "type": "tool_result", "content": tool_output(receipt),
            "metadata": {
                "trace_kind": "tool_result", "tool_name": WORK_TOOL, "operation_id": operation,
                "tool_call_id": wait.call, "call_id": wait.call, "action": receipt["action"],
                "tool_metadata": {"work_result": receipt},
            },
        }], fencing_token=fence)
    if last["role"] == "user":
        await journal.add_message(
            session_id=wait.session, role="assistant", capability="chat", content=summary,
            parent_message_id=last["id"], metadata={"turn_id": wait.turn}, events=[],
        )
    if await journal.transition_turn(
        wait.turn, "failed", expected_status=journal.turn["status"], fencing_token=fence,
        error=summary, failure_code="interrupted_after_approval", retryable=False,
    ):
        await asyncio.to_thread(wait.resolve, receipt)
        await asyncio.to_thread(DialogueTurn(wait.database, row["dialogue_id"]).finish, "failed")


async def _continue(runtime, execution, wait, row, queue):
    """Park a lightweight reply queue. Rebuild the model adapter only after user input."""
    started = False
    turn_id = execution.turn_id
    try:
        answer = await queue.get()
        if not answer:
            raise asyncio.CancelledError
        store = await ordinary_store(wait.session)
        messages = await store.get_messages_for_context(wait.session)
        user = next((m for m in reversed(messages) if m["role"] == "user"
                     and (m.get("metadata") or {}).get("turn_id") == wait.turn), None)
        if not user or user["id"] != messages[-1]["id"]:
            raise BusinessError("stale_version", "原对话分支已改变。")
        choice = await asyncio.to_thread(wait.answer, answer)
        saved = choice["request"]["continuation"]
        if not await runtime.store.transition_turn(
            turn_id, "running", expected_status="waiting_input",
            fencing_token=execution.lease.fencing_token,
        ):
            raise BusinessError("stale_version", "原回合状态已变化。")
        execution.awaiting_user_reply = False
        execution.payload.update(
            capability="chat", content=user["content"], language=saved["language"],
            persist_user_message=False, regenerate=True, regenerated_from_message_id=user["id"],
            tools=saved["tools"], llm_selection=saved["llm_selection"],
            parent_message_id=user["id"],
        )
        token = recovered_wait.set(choice | {"dialogue_id": row["dialogue_id"]})
        try:
            started = True
            await runtime._run_turn(execution)
        finally:
            recovered_wait.reset(token)
    except (asyncio.CancelledError, BusinessError):
        if not execution.shutdown_requested and not execution.lease_lost:
            await runtime._transition_execution(execution, "cancelled")
            await asyncio.to_thread(DialogueTurn(wait.database, row["dialogue_id"]).finish,
                                    "cancelled")
    finally:
        if not started:
            runtime._reply_queues.pop(turn_id, None)
            runtime._executions.pop(turn_id, None)
            if execution.coordination_task:
                execution.coordination_task.cancel()
                with suppress(asyncio.CancelledError):
                    await execution.coordination_task
            await runtime.coordinator.release_turn(execution.lease)


async def release_waits(container, database, settings):
    """Leave a durable question, with no live task or lease, on a clean shutdown."""
    actor = local_owner(settings)
    if not actor:
        return
    rows = await asyncio.to_thread(UserWait.recoverable, database, actor, get_current_user().id)
    if not rows:
        return
    store = get_session_store()
    runtime = container.runtime_registry.get(store)
    for row in rows:
        turn_id = row["turn_key"]
        execution = runtime._executions.get(turn_id)
        if not execution or not execution.awaiting_user_reply or not execution.task:
            continue
        wait = UserWait(database, actor, row["session_key"], turn_id, row["tool_call_id"])
        if not await asyncio.to_thread(wait.suspend, shutdown=True):
            continue
        await runtime._flush_buffered_events(execution)
        execution.shutdown_requested = True
        execution.lease_lost = True
        execution.task.cancel()
        await asyncio.gather(execution.task, return_exceptions=True)
        turn = await store.get_turn(turn_id)
        if turn and turn["status"] == "running":
            await store.transition_turn(
                turn_id, "waiting_input", expected_status="running",
                fencing_token=turn["fencing_token"],
            )


async def restore_waits(container, database, settings):
    """Reacquire abandoned input waits before the generic worker-loss sweep."""
    actor = local_owner(settings)
    if not actor:
        return
    rows = await asyncio.to_thread(UserWait.recoverable, database, actor, get_current_user().id)
    if not rows:
        return
    store = get_session_store()
    runtime = container.runtime_registry.get(store)
    coordinator = runtime.coordinator
    for row in rows:
        turn_id = row["turn_key"]
        if await coordinator.get_lease(turn_id):
            continue
        turn = await store.get_turn(turn_id)
        answered = row["status"] == "answered"
        if (not turn or (turn["status"] != "waiting_input"
                         and not (answered and turn["status"] == "running"))
                or turn["session_id"] != row["session_key"] or turn["capability"] != "chat"
                or coordinator.mode == "memory" and not row["request"].get("owner_released")
                and owner_process_may_be_alive(turn)):
            continue
        events = await store.get_turn_events(turn_id)
        if not any(event["type"] == "wait_for_input"
                   and event["metadata"].get("tool_call_id") == row["tool_call_id"]
                   for event in events):
            continue
        lease = await coordinator.acquire_turn(
            turn_id, f"{runtime._coordination_scope}:{turn['session_id']}", runtime.owner_id,
        )
        if not lease:
            continue
        try:
            # The event sequence must continue past the original decision card.
            if not await coordinator.read_events(turn_id, events[-1]["seq"] - 1):
                await coordinator.publish_event(turn_id, events[-1])
            prefix = "".join(event["content"] for event in events if event["type"] == "content")
            resumed = copy(runtime)
            resumed.store = ResumedJournal(runtime, turn, lease, prefix)
            wait = UserWait(database, actor, row["session_key"], turn_id, row["tool_call_id"])
            if answered:
                try:
                    await _record_interruption(resumed.store, settings, wait, row, events)
                except (BusinessError, OSError):
                    # An expired authorization leaves the generic worker-loss sweep in charge.
                    pass
                await coordinator.release_turn(lease)
                continue
            if not await asyncio.to_thread(wait.suspend):
                await coordinator.release_turn(lease)
                continue
            execution = _TurnExecution(
                turn_id=turn_id, session_id=wait.session, capability="chat", payload={},
                lease=lease, awaiting_user_reply=True, next_seq=events[-1]["seq"] + 1,
            )
            queue = asyncio.Queue()
            runtime._executions[turn_id] = execution
            runtime._reply_queues[turn_id] = queue
            execution.task = asyncio.create_task(
                _continue(resumed, execution, wait, row, queue),
            )
            execution.coordination_task = asyncio.create_task(
                resumed._coordinate_execution(execution),
            )
        except BaseException:
            await coordinator.release_turn(lease)
            raise
