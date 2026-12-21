import logging
from functools import partial
from typing import Protocol
from uuid import UUID

from leornian.agent_runtime.call_diagnostics import call_context
from leornian.agent_runtime.context_compaction import (
    CHECKPOINT,
    CheckpointNeeded,
    CourseProjection,
    body_bytes,
    checkpoint_messages,
    overflow_rejection,
)
from leornian.agent_runtime.contracts import Decision, Lease, RoleSpec, StoredCall
from leornian.agent_runtime.course_journal import FAMILIES, JOURNAL_LAYOUT, journal_request
from leornian.agent_runtime.course_prompt import (
    ACTIVITY_PREFIX_LAYOUT,
    ADAPTIVE_TOOLS_LAYOUT,
    APPEND_ONLY_HISTORY_LAYOUT,
    CHANNEL_TOOLS_LAYOUT,
    CLAIM_SCOPE_LAYOUT,
    COMPACT_SELECTION_LAYOUT,
    COMPACT_SESSION_LAYOUT,
    COURSE_BASELINE_LAYOUT,
    COURSE_PROMPT_LAYOUT,
    COURSE_REVIEW_CONTEXT_LAYOUT,
    COURSE_SESSION_LAYOUT,
    DIALOGUE_PROMPT_LAYOUT,
    DRAFT_FACTS_LAYOUT,
    FACT_REVIEW_LAYOUT,
    FOCUSED_HISTORY_LAYOUT,
    HISTORY_LAYOUT,
    HISTORY_PHASES,
    INDEXED_HISTORY_LAYOUT,
    INLINE_HANDOFF_LAYOUT,
    LITERAL_GUARD_LAYOUT,
    NODE_REFERENCES_LAYOUT,
    PREVIOUS_SESSION_LAYOUT,
    REPLY_ENVELOPE_LAYOUT,
    SESSION_REFERENCES_LAYOUT,
    SHARED_SOURCES_LAYOUT,
    SNAPSHOT_LAYOUT,
    SNAPSHOT_PREFIX,
    SPLIT_HISTORY_LAYOUT,
    STABLE_FACTS_LAYOUT,
    STABLE_HISTORY_LAYOUT,
    STABLE_REVIEW_LAYOUT,
    VERIFIED_TURN_LAYOUT,
    PublishedHistoryPrefix,
    append_method,
    course_messages,
    dialogue_prefix,
    snapshot_prefix,
    stable_prefix,
)
from leornian.agent_runtime.gateway import (
    ChatCompletionsGateway,
    DeliveryUnknown,
    ModelProtocolError,
    parse_decision,
    validate_tools,
)
from leornian.agent_runtime.lease import maintain_lease
from leornian.agent_runtime.policies import estimate_tokens
from leornian.agent_runtime.tools import contracts
from leornian.platform.diagnostics import event
from leornian.shared_kernel.errors import BusinessError


class RuntimePort(Protocol):
    def claim(self, run_id: UUID) -> Lease | None: ...
    def context(self, lease: Lease) -> RoleSpec | None: ...
    def latest(self, lease: Lease) -> StoredCall | None: ...
    def prepare(
        self, lease: Lease, endpoint: str, request: dict, policy=None, manifest=None
    ) -> StoredCall | None: ...
    def heartbeat(self, lease: Lease) -> bool: ...
    def yield_run(self, lease: Lease) -> None: ...
    def token_calibration(self, endpoint: str, model: str, stage: str) -> float: ...
    def previous_course_journal(self, lease, endpoint, manifest, turn_id, phase): ...
    def course_history_boundary(self, lease, binding, channel): ...
    def dispatch(self, lease: Lease, call_id: UUID) -> bool: ...
    def record(self, call_id: UUID, receipt=None, *, unknown: bool = False) -> None: ...
    def apply(self, lease: Lease, call: StoredCall, decision: Decision) -> bool: ...
    def apply_web_lookup(self, lease: Lease, call: StoredCall) -> bool: ...
    def apply_checkpoint(self, lease: Lease, call: StoredCall) -> bool: ...
    def accept_overflow(self, lease: Lease, call: StoredCall) -> bool: ...
    def fail(self, lease: Lease, code: str) -> None: ...
    def block_unknown(self, lease: Lease) -> None: ...


class AgentLoop:
    def __init__(self, port: RuntimePort, gateway: ChatCompletionsGateway):
        self.port = port
        self.gateway = gateway

    @staticmethod
    async def stream(host, *, max_rounds, settlement_limit, empty_limit):
        """Schedule interactive effects. A transport failure never authorizes a new call."""
        state = dict(rounds=0, exploration_rounds=0, settlement_rounds=0,
                     tool_steps=0, reasoning_budget_recoveries=0)
        empty = 0
        redirected = False
        recovered = False

        async def invoke(operation, **arguments):
            return await host.invoke(operation, arguments, state.copy())

        async def finish():
            result = await invoke("forced_finish", reason="budget", error="")
            state["rounds"] += result["extraRounds"]

        while True:
            settling = state["exploration_rounds"] >= max_rounds
            if settling and state["settlement_rounds"] >= settlement_limit:
                if recovered:
                    await invoke("reject_finish")
                    break
                recovery = await invoke("prepare_recovery")
                if recovery["rejected"]:
                    await invoke("reject_finish")
                    break
                if not recovery["available"]:
                    await finish()
                    break
                recovered = True
            if settling and state["settlement_rounds"] == 0:
                await invoke("begin_settlement")
            result = await invoke("call_round", first=state["rounds"] == 0, settling=settling)
            state["rounds"] += 1
            state["settlement_rounds" if settling else "exploration_rounds"] += 1
            if result.get("recoveryRejected"):
                await invoke("reject_finish")
                break
            if result["hasTools"]:
                dispatch = await invoke("dispatch_tools")
                state["tool_steps"] += 1
                if dispatch["pause"]:
                    if await invoke("resolve_pause"):
                        continue
                    break
                action = await invoke("after_tools")
                if action["override"]:
                    await invoke("finish", override=True)
                    break
                if action["terminate"]:
                    await invoke("terminate")
                    break
                continue
            if result["reasoningBudgetExhausted"] or result["truncated"]:
                if result["reasoningBudgetExhausted"]:
                    if state["reasoning_budget_recoveries"]:
                        await invoke("raise_reasoning_budget")
                    state["reasoning_budget_recoveries"] += 1
                await invoke("continue_truncated")
                continue
            if not result["hasText"]:
                empty += 1
                await invoke("recover_empty", force=empty >= empty_limit)
                if empty >= empty_limit:
                    await finish()
                    break
                continue
            decision = await invoke("check_finish")
            if not decision["redirect"]:
                await invoke("finish", override=decision["override"])
                break
            if redirected:
                await invoke("reject_finish")
                break
            redirected = True
            await invoke("redirect_finish")
        host.sync_state(state)
        if host.outcome is None:
            raise RuntimeError("The dialogue ended without a delivery result.")
        return host.outcome

    def run(self, run_id: UUID) -> None:
        lease = self.port.claim(run_id)
        if lease is None:
            return
        try:
            # A scheduling quantum is not a generation-task attempt limit. Item repairs are
            # separate durable wakeups; the interactive Tutor retains its tool-loop contract.
            for _ in range(4):
                role = self.port.context(lease)
                if role is None:
                    return
                call = self.port.latest(lease)
                gateway = (
                    self.port.gateway_for(lease, role, call, self.gateway)
                    if hasattr(self.port, "gateway_for")
                    else self.gateway
                )
                if gateway is None:
                    return
                if call is None or call.applied:
                    channel = role.context_manifest.get("review_channel")
                    if channel and (
                        gateway.endpoint != channel["endpoint"]
                        or gateway.settings.model_name != channel["model"]
                        or channel.get("protocol") not in {None, gateway.settings.model_protocol}
                        or channel.get("binding") != gateway.model_binding
                    ):
                        self.port.fail(lease, "provider_configuration_changed")
                        return
                    supply = role.policy_version.startswith("item_") or (
                        role.policy_version == "transfer_relation.v1"
                    )
                    if call and call.step >= 3 and not supply and not role.completion_driven:
                        self.port.fail(lease, "step_limit")
                        return
                    if (
                        call
                        and call.applied
                        and call.policy_snapshot
                        and not call.context_manifest.get("node_web_lookup")
                        and call.policy_snapshot.get("stage") != CHECKPOINT
                        and role.messages
                        and role.messages[-1]["role"] == "tool"
                    ):
                        # Finish the tool turn under its original protocol/channel policy.
                        policy = dict(call.policy_snapshot)
                    elif (
                        gateway.settings.delivery_enabled
                        or gateway.settings.model_reasoning_effort
                        or gateway.settings.model_thinking == "enabled"
                        or gateway.settings.model_stage_thinking.strip() not in {"", "{}"}
                    ):
                        policy = gateway.policy(role)
                    else:
                        policy = None
                    if role.context_manifest.get("review_tier") == "recheck" and not policy:
                        self.port.fail(lease, "provider_configuration_changed")
                        return
                    if policy:
                        policy["estimator_factor"] = self.port.token_calibration(
                            gateway.endpoint,
                            gateway.settings.model_name,
                            role.policy_version,
                        )
                    options = dict(
                        require_tool=call is None and bool(role.allowed_tools)
                        and role.require_initial_tool,
                        allowed_tools=role.allowed_tools,
                        json_output=(role.json_output or role.policy_version != "tutor.v1")
                        and not bool(role.allowed_tools),
                        policy=policy,
                        optional_history=role.optional_history,
                        output_tokens=4800
                        if role.policy_version
                        in {
                            "item_author.v1",
                            "item_blind.v1",
                            "item_review.v1",
                            "gate_relation.v1",
                            "transfer_relation.v1",
                        }
                        else None,
                    )
                    if role.context_manifest.get("planning_aligned_review"):
                        options["separate_system"] = True
                    elif role.context_manifest.get("ordered_evidence_window"):
                        options["ordered_system"] = True
                    projection = CourseProjection(
                        role, call, idle_minutes=gateway.settings.course_context_idle_minutes,
                        prewarm=gateway.settings.course_context_prewarm,
                    )
                    warm_only = False
                    memory = role.context_manifest.get("learning_memory", {})
                    published = (memory.get("conversation_history_version") == 1
                                 and not gateway.settings.course_snapshot_prefix
                                 and not gateway.settings.course_dialogue_prefix)
                    messages = course_messages(role, include_conversation_history=published)
                    node_layout = messages is not role.messages
                    if role.course_turn_instruction:
                        instruction = role.course_turn_instruction
                        if (policy or {}).get("course_channel", {}).get("ordered_system"):
                            options["ordered_system"] = True
                            messages = [
                                *messages[:2], {"role": "system", "content": instruction},
                                *messages[2:],
                            ]
                        elif (node_layout and role.context_manifest.get("incremental_guidance")
                              and role.context_manifest.get("course_phase") in HISTORY_PHASES):
                            messages = append_method(messages, instruction)
                        else:
                            system = dict(messages[0])
                            system["content"] += instruction
                            messages = [system, *messages[1:]]
                    with_snapshot = (node_layout and gateway.settings.course_snapshot_prefix
                                     and not role.optional_history)
                    with_dialogue = (node_layout and not with_snapshot
                                     and gateway.settings.course_dialogue_prefix)
                    phase = role.context_manifest.get("course_phase")
                    with_history = (with_snapshot and gateway.settings.course_dialogue_prefix
                                    and phase in HISTORY_PHASES)
                    indexed = with_history and gateway.settings.course_indexed_history
                    snapshot_layout = None
                    history_prefix = None
                    if with_snapshot:
                        options["finalize_context"] = partial(
                            snapshot_prefix, phase=phase, append_history=with_history,
                            index_history=indexed,
                            shared_instructions=role.shared_instructions, policy=policy,
                        )
                        snapshot_layout = (INDEXED_HISTORY_LAYOUT if indexed else
                                           HISTORY_LAYOUT if with_history else SNAPSHOT_LAYOUT)
                    elif with_dialogue:
                        options["finalize_context"] = partial(
                            dialogue_prefix, phase=phase, policy=policy,
                        )
                    elif node_layout and published and phase in HISTORY_PHASES:
                        history_channel = (
                            gateway.endpoint, gateway.settings.model_name,
                            gateway.settings.model_protocol, (policy or {}).get("context_window"),
                        )
                        boundary = self.port.course_history_boundary(
                            lease, memory["binding"], history_channel,
                        )
                        history_prefix = PublishedHistoryPrefix(
                            policy, shared_instructions=role.shared_instructions,
                            boundary=boundary, overflow=overflow_rejection(call),
                            compact_turn=bool(
                                role.context_manifest.get("node_delivery_v3")
                                or role.context_manifest.get("course_tool_mode")
                            ),
                            stable_facts=bool(role.context_manifest.get("course_stable_facts")),
                            focused_review=bool(role.context_manifest.get("course_focused_review")),
                            split_excerpts=bool(role.context_manifest.get("course_split_excerpts")),
                            fact_review=bool(role.context_manifest.get("course_fact_review")),
                            verified_turn=bool(role.context_manifest.get("course_verified_turn")),
                            compact_selection=bool(
                                role.context_manifest.get("course_compact_selection"),
                            ),
                            shared_sources=bool(role.context_manifest.get("course_shared_sources")),
                            baseline=bool(role.context_manifest.get("course_baseline")),
                            session_prefix=bool(role.context_manifest.get("course_session_prefix")),
                            compact_session=bool(role.context_manifest.get("course_compact_session")),
                            session_references=bool(
                                role.context_manifest.get("course_session_references"),
                            ),
                            node_references=bool(role.context_manifest.get("course_node_references")),
                            stable_review=bool(role.context_manifest.get("course_stable_review")),
                            activity_prefix=bool(role.context_manifest.get("course_activity_prefix")),
                            compact_receipt=bool(role.context_manifest.get("course_activity_focus")),
                        )
                        options["finalize_context"] = history_prefix
                        scope = role.context_manifest.get("turn_scope") or {}
                        if (role.allowed_tools and role.json_output
                                and (role.context_manifest.get("course_adaptive_tools")
                                     or role.context_manifest.get("turn_scope_v2") and (
                                         role.context_manifest.get("inline_scope")
                                         or scope.get("surface") in {"quiet", "conversation"}
                                     ))):
                            options["final_json_content"] = True
                        snapshot_layout = (STABLE_FACTS_LAYOUT if history_prefix.stable_facts
                                           else APPEND_ONLY_HISTORY_LAYOUT)
                        if role.context_manifest.get("course_activity_prefix"):
                            snapshot_layout = ACTIVITY_PREFIX_LAYOUT
                        elif role.context_manifest.get("course_activity_focus"):
                            snapshot_layout = COURSE_SESSION_LAYOUT
                        elif role.context_manifest.get("course_stable_review"):
                            snapshot_layout = STABLE_REVIEW_LAYOUT
                        elif role.context_manifest.get("course_tool_mode"):
                            snapshot_layout = CHANNEL_TOOLS_LAYOUT
                        elif role.context_manifest.get("course_adaptive_tools"):
                            snapshot_layout = ADAPTIVE_TOOLS_LAYOUT
                        elif history_prefix.node_references:
                            snapshot_layout = NODE_REFERENCES_LAYOUT
                        elif history_prefix.session_references:
                            snapshot_layout = SESSION_REFERENCES_LAYOUT
                        elif history_prefix.session_prefix:
                            snapshot_layout = (
                                COMPACT_SESSION_LAYOUT if history_prefix.compact_session
                                else PREVIOUS_SESSION_LAYOUT
                            )
                        elif role.context_manifest.get("course_review_context"):
                            snapshot_layout = COURSE_REVIEW_CONTEXT_LAYOUT
                        elif history_prefix.baseline:
                            snapshot_layout = COURSE_BASELINE_LAYOUT
                        elif role.context_manifest.get("course_reply_envelope"):
                            snapshot_layout = REPLY_ENVELOPE_LAYOUT
                        elif role.context_manifest.get("course_inline_handoff"):
                            snapshot_layout = INLINE_HANDOFF_LAYOUT
                        elif history_prefix.shared_sources:
                            snapshot_layout = SHARED_SOURCES_LAYOUT
                        elif role.context_manifest.get("course_literal_guard"):
                            snapshot_layout = LITERAL_GUARD_LAYOUT
                        elif role.context_manifest.get("course_claim_scope"):
                            snapshot_layout = CLAIM_SCOPE_LAYOUT
                        elif role.context_manifest.get("course_draft_facts"):
                            snapshot_layout = DRAFT_FACTS_LAYOUT
                        elif history_prefix.compact_selection:
                            snapshot_layout = COMPACT_SELECTION_LAYOUT
                        elif history_prefix.verified_turn:
                            snapshot_layout = VERIFIED_TURN_LAYOUT
                        elif history_prefix.fact_review:
                            snapshot_layout = FACT_REVIEW_LAYOUT
                        elif history_prefix.split_excerpts:
                            snapshot_layout = SPLIT_HISTORY_LAYOUT
                        elif history_prefix.focused_review:
                            snapshot_layout = FOCUSED_HISTORY_LAYOUT
                    elif (node_layout and phase in HISTORY_PHASES and not role.optional_history
                          and role.context_manifest.get("node_routing_v1")):
                        options["finalize_context"] = partial(
                            stable_prefix, phase=phase, policy=policy,
                            shared_instructions=role.shared_instructions,
                        )
                        snapshot_layout = STABLE_HISTORY_LAYOUT
                    if snapshot_layout:
                        options["snapshot_breakpoints"] = True
                    try:
                        request = gateway.request(
                            messages, **options,
                            **({"project_context": projection} if projection.active else {}),
                        )
                    except CheckpointNeeded as pending:
                        summary_policy = {
                            **policy, "stage": CHECKPOINT,
                            "final_output_target_tokens": min(
                                2048, policy["final_output_target_tokens"],
                            ),
                            "max_output_tokens": min(4096, policy["max_output_tokens"]),
                            "model_max_output_tokens": min(4096, policy["model_max_output_tokens"]),
                        }
                        try:
                            request = gateway.request(checkpoint_messages(pending.sources),
                                                      require_tool=False, allowed_tools=(),
                                                      json_output=True, policy=summary_policy)
                        except ModelProtocolError as error:
                            if error.code != "context_too_large":
                                raise
                            projection.allow_summary = False
                            request = gateway.request(messages, **options,
                                                      project_context=projection)
                        else:
                            policy = summary_policy
                            warm_only = pending.warm_only
                    journal = None
                    if (gateway.settings.course_role_journal and with_snapshot
                            and phase in FAMILIES and not overflow_rejection(call)
                            and not (policy and policy.get("stage") == CHECKPOINT)
                            and (indexed or FAMILIES[phase] == "scope")):
                        lookup = partial(
                            self.port.previous_course_journal, lease, gateway.endpoint,
                            {**role.context_manifest, "model_binding": gateway.model_binding},
                        )
                        request, journal = journal_request(
                            request, phase, lookup, policy,
                            learner_inputs=role.course_learner_inputs,
                        )
                    if overflow_rejection(call) and (
                        body_bytes(request) >= body_bytes(call.request)
                        or body_bytes(request["messages"]) >= body_bytes(call.request["messages"])
                    ):
                        self.port.fail(lease, "context_too_large")
                        return
                    manifest = {
                        **role.context_manifest,
                        "tool_contracts": contracts(role.allowed_tools),
                        "selected_history": [
                            pair[0]["content"].split("\n", 1)[0]
                            for pair in role.optional_history
                            if pair[0] in request["messages"]
                        ],
                    }
                    if projection.report:
                        manifest["course_projection"] = projection.report
                    if history_prefix and history_prefix.compaction:
                        manifest["conversation_history_compaction"] = history_prefix.compaction
                        manifest.pop("lookup_index_conflict", None)
                        manifest.pop("literal_conflicts", None)
                    if manifest.get("node_turn_contract") == 1:
                        if policy and policy.get("stage") == CHECKPOINT:
                            manifest["course_phase"] = "checkpoint"
                        elif node_layout:
                            layout = (DIALOGUE_PROMPT_LAYOUT if with_dialogue
                                      else COURSE_PROMPT_LAYOUT)
                            if snapshot_layout and request["messages"][1]["content"].startswith(
                                SNAPSHOT_PREFIX,
                            ):
                                layout = snapshot_layout
                            manifest["course_prompt_layout"] = layout
                            if journal:
                                manifest.update(course_prompt_layout=JOURNAL_LAYOUT,
                                                course_journal=journal)
                    if warm_only:
                        manifest["course_prewarm"] = True
                    if gateway.model_binding:
                        manifest["model_binding"] = gateway.model_binding
                    if call and call.status == "not_sent":
                        manifest["replaces_unsent_call_id"] = str(call.id)
                    if policy:
                        policy["estimated_input_tokens"] = estimate_tokens(request)
                    call = self.port.prepare(lease, gateway.endpoint, request, policy, manifest)
                if call is None:
                    return
                lookup = bool(call.context_manifest.get("node_web_lookup"))
                checkpoint = call.policy_snapshot.get("stage") == CHECKPOINT
                if call.status == "prepared":
                    gateway.check_destination(call.endpoint, call.request)
                    if not self.port.dispatch(lease, call.id):
                        return
                    gateway.operation_callback = (
                        partial(self.port.observe_completion, lease, call.id)
                        if call.endpoint == "https://api.openai.com/v1/chat/completions"
                        and call.context_manifest.get("model_binding")
                        and hasattr(self.port, "observe_completion") else None
                    )
                    if checkpoint:
                        gateway.progress_callback = None
                    elif hasattr(self.port, "model_progress"):
                        gateway.progress_callback = partial(
                            self.port.model_progress, lease, role.policy_version,
                        )
                    gateway.thinking_callback = (
                        partial(self.port.model_thinking, lease, role.policy_version)
                        if hasattr(self.port, "model_thinking")
                        and not lookup
                        and not checkpoint
                        and not call.context_manifest.get("deciding_turn_scope")
                        and role.policy_version in {"planner.v1", "tutor.v1"}
                        else None
                    )
                    with (
                        call_context(call, run_id=run_id, stage=role.policy_version),
                        maintain_lease(
                            self.port, lease, gateway.settings.heartbeat_seconds
                        ) as lost,
                    ):
                        try:
                            receipt = gateway.send(
                                call.endpoint, call.request, policy=call.policy_snapshot or None
                            )
                        except DeliveryUnknown:
                            self.port.record(call.id, unknown=True)
                        else:
                            self.port.record(call.id, receipt)
                        if lost.is_set():
                            return
                    call = self.port.latest(lease)
                    if call is None:
                        return
                if call.status in {"dispatching", "unknown"}:
                    event("runtime.unknown_encountered", level=logging.WARNING, run_id=run_id,
                          call_id=call.id, call_status=call.status)
                    self.port.block_unknown(lease)
                    return
                if lookup and call.status in {"result_recorded", "failed_known"}:
                    if self.port.apply_web_lookup(lease, call):
                        self.port.yield_run(lease)
                    return
                if checkpoint and call.status in {"result_recorded", "failed_known"}:
                    if self.port.apply_checkpoint(lease, call):
                        self.port.yield_run(lease)
                    return
                if call.status == "failed_known":
                    report = call.context_manifest.get("course_projection", {})
                    if report and overflow_rejection(call):
                        if not report.get("overflow_recovery") and self.port.accept_overflow(
                            lease, call,
                        ):
                            self.port.yield_run(lease)
                        else:
                            self.port.fail(lease, "context_too_large")
                        return
                    self.port.fail(lease, "provider_rejected")
                    return
                if call.status != "result_recorded" or call.response_body is None:
                    return
                decision = parse_decision(
                    call.response_body,
                    max_chars=call.policy_snapshot.get("response_bytes", 16000),
                    thinking_tools=(call.request.get("thinking") == {"type": "enabled"}
                        or call.request.get("enable_thinking") is True)
                    and bool(call.request.get("tools")),
                    recover_arguments=role.recover_tool_errors,
                    native_wire=call.request.get("_wire_protocol"),
                )
                validate_tools(
                    decision,
                    role.allowed_tools,
                    request=call.request,
                    recover_arguments=role.recover_tool_errors,
                )
                if not self.port.apply(lease, call, decision):
                    return
                if role.completion_driven:
                    self.port.yield_run(lease)
                    return
        except ModelProtocolError as error:
            event("runtime.protocol_error", level=logging.WARNING, run_id=run_id, reason=error.code)
            self.port.fail(lease, error.code)
        except BusinessError as error:
            event("runtime.business_error", level=logging.WARNING, run_id=run_id, reason=error.code)
            self.port.fail(lease, error.code)
