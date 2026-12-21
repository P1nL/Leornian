import json
from collections import Counter
from uuid import UUID

from psycopg.types.json import Jsonb

from leornian.agent_runtime.contracts import Decision
from leornian.agent_runtime.gateway import ModelProtocolError
from leornian.agent_runtime.repository import Runs
from leornian.bootstrap.node_turn_context import evidence as node_evidence
from leornian.bootstrap.node_turn_context import (
    initial_facts,
    preceding_debug_reply,
    published_text_turn,
    reviewed_facts,
    select_skill,
)
from leornian.bootstrap.planning_review import bind_revision_checkpoint as bind_revision_checkpoint
from leornian.bootstrap.planning_review import compact_review_window as compact_review_window
from leornian.bootstrap.planning_review import indexed_review_candidate as indexed_review_candidate
from leornian.bootstrap.planning_review import planning_assignment as planning_assignment
from leornian.bootstrap.planning_review import revision_checkpoint as revision_checkpoint
from leornian.bootstrap.planning_review import route_review_delta as route_review_delta
from leornian.bootstrap.planning_review import (
    separate_planning_channels as separate_planning_channels,
)
from leornian.bootstrap.teaching_author import author_role
from leornian.bootstrap.teaching_candidates import InvalidTurnScope as InvalidTurnScope
from leornian.bootstrap.teaching_candidates import (
    LearningReplyFramingError as LearningReplyFramingError,
)
from leornian.bootstrap.teaching_candidates import (
    _plain_candidate,
    candidate,
    candidate_diagnostics,
    correct_finish,
    diagnostic_keys,
    request_handoff,
    standalone_objectives,
)
from leornian.bootstrap.teaching_memory import excerpt
from leornian.bootstrap.teaching_policy import BOUNDARY_FACT_POLICY as BOUNDARY_FACT_POLICY
from leornian.bootstrap.teaching_policy import FOCUSED_FACT_POLICY as FOCUSED_FACT_POLICY
from leornian.bootstrap.teaching_policy import REPLY_FORMAT_ERRORS
from leornian.bootstrap.teaching_policy import text_repair_instruction as text_repair_instruction
from leornian.bootstrap.teaching_review import (
    adjudicate_review,
    candidate_review_issue,
    incomplete_review,
    required_checks,
    review_checks,
    review_repair,
    review_role,
)
from leornian.modules.execution.environments import Environments
from leornian.modules.tutor.debug_admission import (
    ActivityScopeChoice,
    ConservativeScopeChoice,
    DebugAdmissionEvidence,
    PacedScopeChoice,
    admit,
    needs_admission,
)
from leornian.modules.tutor.debug_help import select_debugging_default
from leornian.modules.tutor.deliveries import (
    Deliveries,
    QualityReport,
)
from leornian.modules.tutor.interaction_contracts import (
    ContextualScopeChoice,
    ObservedScopeChoice,
    ScopeChoiceError,
    TeachingScope,
    TeachingScopeChoice,
)
from leornian.modules.tutor.learning_artifacts import LearningArtifacts
from leornian.modules.tutor.node_reply import (
    MissingHandoff,
    expand_inline_handoff,
    inline_draft,
    merge_handoff,
    node_candidate,
    operation_quotes,
    pending_handoff,
    pending_operations,
    pending_text_repair,
    removed_extra_paragraph,
    reusable_draft,
    revise_operations,
    split_review_request,
    stalled_text_revision,
)
from leornian.modules.tutor.node_routing import node_review_reason
from leornian.modules.tutor.teaching_guidance import (
    DEBUG_HELP_POLICY,
    SILENT_OPENING_POLICY,
)
from leornian.shared_kernel.errors import BusinessError


class TeachingDelivery:
    """Coordinate committed replies, review outcomes and recovery."""

    review_repair = staticmethod(review_repair)
    review_checks = staticmethod(review_checks)
    candidate_review_issue = staticmethod(candidate_review_issue)
    incomplete_review = staticmethod(incomplete_review)
    adjudicate_review = staticmethod(adjudicate_review)
    review_role = staticmethod(review_role)
    author_role = staticmethod(author_role)
    _plain_candidate = staticmethod(_plain_candidate)
    standalone_objectives = staticmethod(standalone_objectives)
    candidate = staticmethod(candidate)
    candidate_diagnostics = staticmethod(candidate_diagnostics)
    diagnostic_keys = staticmethod(diagnostic_keys)
    request_handoff = staticmethod(request_handoff)
    correct_finish = staticmethod(correct_finish)
    required_checks = staticmethod(required_checks)

    @staticmethod
    def recover_waiting_reply(connection, row, task):
        if not task["context_manifest"].get("awaiting_route_materials") or task["candidate"]:
            return False
        turn = connection.execute(
            "SELECT stage_replies FROM tutor.turns WHERE id=%s", (row["input_ref"],),
        ).fetchone()
        call = Runs(connection).latest(row["id"])
        if (
            not turn or turn["stage_replies"] or not call or not call.applied
            or call.status != "result_recorded" or not call.response_body
        ):
            return False
        from leornian.bootstrap.route_discussion import read_planning_reply

        try:
            choice = json.loads(call.response_body)["choices"][0]
            content = choice["message"]["content"]
            reply = read_planning_reply(content, call.context_manifest)
            if reply.route:
                try:
                    Environments.route_requirements(
                        reply.route.environment_recipes, reply.route.environment_dependencies,
                    )
                except BusinessError as error:
                    raise ValueError("Use maintained route environment recipes") from error
            if choice.get("finish_reason") != "stop" or not (
                reply.ready_for_route or reply.route is not None
            ):
                return False
            manifest = dict(call.context_manifest)
            if manifest.get("route_discussion") != 1:
                return False
            candidate = TeachingDelivery.candidate(
                {**task, "context_manifest": manifest}, content,
            )
        except (ValueError, TypeError, KeyError, IndexError):
            return False
        store = Deliveries(connection)
        manifest["recovering_legacy_planning_reply"] = True
        store.context(task["id"], call.request["messages"], manifest)
        store.candidate(task, call.id, candidate, call.request["messages"])
        Runs(connection).messages(row["id"], [])
        return True

    @staticmethod
    def apply(connection, row, call, decision):
        store = Deliveries(connection)
        task = store.for_run(row["id"])
        if not task:
            return None
        runs = Runs(connection)
        checking_admission = call.context_manifest.get("checking_debug_admission")
        inline = call.context_manifest.get("inline_scope")
        candidate_call_id = call.id
        reused_candidate = None
        if call.context_manifest.get("deciding_turn_scope") or checking_admission or inline:
            manifest = task["context_manifest"]
            session = manifest.get("teaching_session") or {}
            anchor_available = (
                bool(session.get("anchor_artifact_id")) and not session.get("anchor_unavailable")
            )
            memory = None
            frozen = {}
            resolution = {
                "debugging_default": manifest.get("debugging_default"),
                "anchor_available": anchor_available,
                "surfaces": call.context_manifest.get("scope_surfaces"),
            }
            try:
                if call.context_manifest.get("debug_memory_v1"):
                    messages = [m["content"] for m in task["author_messages"][2:]
                                if m["role"] == "user"]
                    classify = (call.context_manifest.get("debug_observation_v1")
                                and "debug_observation" not in manifest)
                    contextual = call.context_manifest.get("debug_context_v1")
                    guarded = manifest.get("debug_admission_v1")
                    choice_type = (
                        ActivityScopeChoice if call.context_manifest.get("course_activity_focus")
                        else PacedScopeChoice if call.context_manifest.get("node_delivery_v3")
                        else ConservativeScopeChoice if guarded
                        else ContextualScopeChoice if contextual
                        else ObservedScopeChoice if classify else TeachingScopeChoice
                    )
                    pending = manifest.get("debug_admission_pending")
                    if inline:
                        draft = inline_draft(
                            decision.content,
                            recover_format=bool(call.context_manifest.get("course_stable_review")),
                            recover_text_prefix=(
                                call.context_manifest.get("course_phase") == "author"
                                and call.context_manifest.get("node_scope_route") == "semantic"
                                and call.context_manifest.get("course_staged_reads")
                                and decision.content[:1].isalpha()
                                and json.loads(call.response_body)["choices"][0].get(
                                    "finish_reason",
                                ) == "stop"
                            ),
                        )
                        if not isinstance(draft, dict) or "scope_choice" not in draft:
                            raise ScopeChoiceError(
                                "", "Missing scope_choice. Return the decision with the reply.",
                            )
                        inline_choice = draft.pop("scope_choice")
                        if call.context_manifest.get("course_inline_handoff"):
                            expand_inline_handoff(
                                inline_choice, draft,
                                reply_envelope=call.context_manifest.get("course_reply_envelope"),
                            )
                        proposal = json.dumps(inline_choice)
                    elif checking_admission:
                        proposal = json.dumps(pending["choice"])
                    else:
                        proposal = decision.content
                    choice = choice_type.model_validate_json(proposal, strict=True)
                    if isinstance(choice, PacedScopeChoice):
                        choice.check_finish(messages)
                        frozen["finish_intent"] = choice.finish_intent
                        if choice.finish_intent == "uncertain":
                            choice = choice.model_copy(update={"surface": "quiet"})
                    previous = preceding_debug_reply(initial_facts(task))
                    admission = manifest.get("debug_admission")
                    if guarded and not admission:
                        preferences = manifest["debugging_preferences"]
                        if not checking_admission and needs_admission(
                            choice, preferences, previous,
                            focused=bool(manifest.get("course_focused_review")),
                        ):
                            store.context(task["id"], task["author_messages"], {
                                **manifest,
                                **({"inline_scope_call_id": str(call.id)} if inline else {}),
                                "debug_admission_pending": {
                                    "choice": choice.model_dump(mode="json"),
                                    "scope_call_id": str(call.id),
                                    "surfaces": call.context_manifest.get("scope_surfaces"),
                                    **({"draft": draft} if inline
                                       and manifest.get("text_delivery_v2")
                                       and not task["fragments"] and not task["revision"]
                                       and isinstance(draft.get("text"), str)
                                       and not draft.keys() & {"fragment", "complete"} else {}),
                                },
                            })
                            runs.applied(call.id)
                            return True, None
                        verified = None
                        if checking_admission:
                            resolution["surfaces"] = pending["surfaces"]
                            try:
                                verified = DebugAdmissionEvidence.model_validate_json(
                                    decision.content, strict=True,
                                )
                            except (TypeError, ValueError):
                                # An optional memory check may abstain without blocking help.
                                pass
                        result = admit(
                            choice, verified, preferences, previous, messages,
                            allow_wrap_up=bool(call.context_manifest.get("node_wrap_up_v1")),
                        )
                        choice = result.choice
                        admission = {
                            **result.receipt,
                            "memory_allowed": result.memory_allowed,
                            "default_allowed": result.default_allowed,
                            "scope_call_id": pending["scope_call_id"] if pending else str(call.id),
                            "check_call_id": str(call.id) if checking_admission else None,
                        }
                        frozen["debug_admission"] = admission
                        frozen["debug_scope_choice"] = choice.model_dump(mode="json")
                    elif guarded:
                        # Body/surface repairs cannot reopen an already settled memory decision.
                        settled = choice_type.model_validate_json(
                            json.dumps(manifest["debug_scope_choice"]), strict=True,
                        )
                        choice = choice.model_copy(update={
                            key: getattr(settled, key) for key in (
                                "debug_context", "debug_default_change", "matched_condition_id",
                                "preference_evidence", "observation",
                            )
                        })
                    if contextual:
                        choice = choice.with_context(previous, messages)
                        preferences = manifest["debugging_preferences"]
                        relation = choice.debug_context.relation
                        problem = None
                        if relation == "new":
                            problem = {
                                "turn_id": str(row["input_ref"]),
                                "learner_message": excerpt("\n".join(messages), 1000),
                            }
                        elif relation == "continue":
                            problem = dict(previous.get("debug_problem") or {
                                "turn_id": previous["turn_id"],
                                "learner_message": previous.get("learner_message"),
                            })
                            narrowed = any(
                                item and item.condition_quote
                                for item in (choice.help_request, choice.debug_default_change)
                            )
                            if not guarded and not choice.matched_condition_id and not narrowed:
                                prior_condition = problem.get("condition_id")
                                if any(item["id"] == prior_condition
                                       for item in preferences["conditions"]):
                                    choice = choice.model_copy(update={
                                        "matched_condition_id": UUID(prior_condition),
                                    })
                        default = select_debugging_default(
                            preferences, choice.matched_condition_id,
                        ) if not guarded or admission["default_allowed"] else None
                        resolution["debugging_default"] = default
                        frozen["debugging_default"] = default
                        frozen["debugging_condition_id"] = (
                            str(choice.matched_condition_id)
                            if choice.matched_condition_id else None
                        )
                        if problem:
                            problem["condition_id"] = frozen["debugging_condition_id"]
                        frozen["debugging_problem"] = problem
                    scope, memory = choice.resolve(
                        messages=messages, **resolution,
                        legacy_limit=not call.context_manifest.get("debug_memory_format"),
                        allow_wrap_up=bool(call.context_manifest.get("node_wrap_up_v1")),
                    )
                    if isinstance(choice, ActivityScopeChoice):
                        frozen["activity_kind"] = (
                            choice.activity_kind if scope.surface == "activity" else None
                        )
                    condition_note = None
                    if contextual:
                        scope = scope.model_copy(update={
                            "debug_context": choice.debug_context,
                        })
                        memory, condition_note = choice.bind_condition(
                            memory, preferences, messages, row["input_ref"],
                        )
                    if classify:
                        observation, memory = choice.record_observation(
                            scope, memory, previous, messages,
                        )
                        if observation and condition_note:
                            observation.update(
                                kind="uncertain", eligible=False, check_note=condition_note,
                            )
                        frozen["debug_observation"] = observation
                    elif "debug_observation" in manifest:
                        # A scope correction can change this reply, never the original observation.
                        memory = None
                    if guarded and not admission["memory_allowed"]:
                        memory = None
                        if classify and (observation := frozen.get("debug_observation")):
                            if observation["eligible"]:
                                observation.update(kind="unverified", eligible=False)
                            observation["admission"] = admission
                    if contextual and frozen["debugging_problem"]:
                        recorded = memory.model_dump(mode="json") if memory else (
                            manifest.get("debug_memory") or {}
                        )
                        if (recorded.get("condition") and scope.debug_help
                                and recorded["mode"] == scope.debug_help.mode):
                            frozen["debugging_problem"]["condition_id"] = (
                                recorded["condition"]["id"]
                            )
                else:
                    scope = TeachingScope.model_validate_json(
                        decision.content, strict=True,
                    ).resolve(**resolution)
            except (TypeError, ValueError) as error:
                raise InvalidTurnScope(error, inline=inline) from None
            if (
                scope.surface == "anchor" and not anchor_available
                or scope.surface == "activity" and session.get("branch_id")
            ):
                raise ModelProtocolError("invalid_turn_scope")
            if scope.debug_help:
                from leornian.bootstrap.teaching_sessions import TeachingSessionWorkflow
                from leornian.modules.identity.application import Identity
                from leornian.modules.identity.infrastructure import PgIdentityStore

                actor = Identity(PgIdentityStore(connection)).get_actor(row["actor_id"])
                TeachingSessionWorkflow.check_debug_help(
                    connection, actor, row,
                    {**task, "context_manifest": {**manifest, **frozen}},
                    scope.debug_help, publishing=False,
                )
            if scope.practice_choice:
                from leornian.modules.tutor.infrastructure import PgTutorStore

                turn = PgTutorStore(connection).get_turn(row["scope_id"], row["input_ref"])
                if scope.practice_choice.quote not in turn.user_text:
                    raise ModelProtocolError("practice_choice_needs_learner_quote")
            updated = {key: value for key, value in manifest.items()
                       if key != "debug_admission_pending"}
            memory_data = memory.model_dump(mode="json") if memory else None
            if manifest.get("debug_admission_v1"):
                if not admission["memory_allowed"]:
                    updated.pop("debug_memory", None)
                elif memory_data:
                    memory_data.update(
                        admission_version=1, admission_call_id=admission["check_call_id"],
                    )
            updated = {
                **updated, **frozen,
                "turn_scope": scope.model_dump(mode="json", exclude_none=True),
                **({"debug_memory": memory_data} if memory_data else {}),
            }
            if manifest.get("teaching_skill"):
                skill = select_skill(updated, scope, row["tool_contracts"])
                updated["teaching_skill"] = skill
                if skill.get("unavailable"):
                    # Discard the proposed activity introduction. The next author response
                    # must respect the actual classroom capabilities and the current request.
                    updated["turn_scope"]["surface"] = "conversation"
                    updated.pop("activity_kind", None)
            updated.pop("scope_after_compaction", None)
            if inline and scope.surface in {"activity", "anchor"}:
                updated["inline_scope_call_id"] = str(call.id)
            store.context(task["id"], task["author_messages"], updated)
            resume_author = (task.get("protocol_repair") or {}).get("resume_author")
            if resume_author is not None:
                store.finish_scope_repair(task["id"], resume_author)
                task = {**task, "issues": resume_author["issues"],
                        "repair_strategy": resume_author["strategy"], "protocol_repair": {}}
            task = {**task, "context_manifest": updated}
            if checking_admission and reusable_draft(
                pending, updated["turn_scope"], admission,
                messages=messages if manifest.get("course_staged_reads") else (),
            ):
                try:
                    reused_candidate = node_candidate(task, json.dumps(pending["draft"]))
                except (ValueError, TypeError):
                    pass
                if reused_candidate:
                    candidate_call_id = UUID(pending["scope_call_id"])
            if reused_candidate is None and (not inline or scope.surface in {"activity", "anchor"}):
                runs.applied(call.id)
                return True, None
            if inline:
                if not draft.keys() & {"text", "fragment"}:
                    raise ModelProtocolError("invalid_delivery_candidate")
                decision = Decision(content=json.dumps(
                    draft, ensure_ascii=False, separators=(",", ":"),
                ))
        if task["phase"] != "review":
            node_turn = task["context_manifest"].get("node_turn_contract") == 1
            patching = node_turn and pending_handoff(task)
            repair = pending_operations(task)
            try:
                if reused_candidate:
                    candidate = reused_candidate
                elif repair:
                    candidate, replacements = revise_operations(
                        task["candidate"], repair["quotes"], decision.content,
                    )
                else:
                    candidate = TeachingDelivery.candidate(task, decision.content)
            except MissingHandoff as missing:
                if patching and not missing.narrows(patching["missing_fields"]):
                    raise ModelProtocolError("invalid_node_handoff") from None
                return TeachingDelivery.request_handoff(store, task, runs, call, missing)
            except BusinessError as error:
                store.state(
                    task["id"],
                    "waiting_input",
                    issues=[
                        {
                            "code": "needs_input",
                            "repair_instruction": error.message,
                        }
                    ],
                )
                runs.applied(call.id)
                runs.finish(row["id"], "failed", "delivery_needs_input")
                return False, None
            except LearningReplyFramingError:
                raise ModelProtocolError("learning_reply_framing_required") from None
            except (ValueError, TypeError, KeyError):
                if repair:
                    raise ModelProtocolError("invalid_operation_replacements") from None
                if patching:
                    raise ModelProtocolError("invalid_node_handoff") from None
                raise ModelProtocolError("invalid_delivery_candidate") from None
            if isinstance(candidate, list):
                runs.messages(row["id"], [])
                store.fragments(task["id"], candidate)
                runs.applied(call.id)
                return True, None
            manifest = task["context_manifest"]
            adaptive = node_turn and manifest.get("node_routing_v1") and manifest.get("node_pacing")
            author_reason = None
            author_evidence = {}
            direct = False
            if adaptive:
                candidate, author_reason = split_review_request(
                    candidate, author_evidence=author_evidence,
                )
            if store.rejected_unchanged(task, candidate):
                raise ModelProtocolError("unchanged_delivery_candidate")
            inputs = call.request["messages"]
            if task["kind"] == "teaching":
                from leornian.bootstrap.learning_artifacts import LearningArtifactWorkflow
                from leornian.modules.identity.application import Identity
                from leornian.modules.identity.infrastructure import PgIdentityStore

                actor = Identity(PgIdentityStore(connection)).get_actor(row["actor_id"])
                try:
                    reply = LearningArtifactWorkflow.validate_reply_in(
                        connection, actor, row, task, candidate,
                    )
                except ModelProtocolError as error:
                    if reused_candidate:
                        runs.applied(call.id)
                        return True, None
                    if node_turn and error.code == "learning_reply_selection_required":
                        return TeachingDelivery.request_handoff(
                            store, task, runs, call,
                            MissingHandoff({"text": candidate}, ["interaction"]),
                        )
                    raise
                if node_turn:
                    handle = getattr(reply.interaction, "exact_handle", None) if reply else None
                    receipts = runs.tool_results(row["id"])
                    inputs = node_evidence(task, receipts, str(handle) if handle else None)
                    inputs.update(author_evidence)
                    if repair and inputs == reviewed_facts(task):
                        inputs["operation_revision"] = {
                            **{key: value for key, value in repair.items() if key != "quotes"},
                            "replacements": replacements,
                            "issues": [{key: value for key, value in issue.items()
                                        if key != "operation_repair"} for issue in task["issues"]],
                        }
                    if (not task["context_manifest"].get("course_literal_guard")
                            and not author_reason and pending_text_repair(task)
                            and inputs == reviewed_facts(task)
                            and (revision := removed_extra_paragraph(task, candidate))):
                        inputs["text_revision"] = revision
                    if adaptive:
                        reason = "admitted_draft" if reused_candidate else node_review_reason(
                            task, reply, inputs, receipts, author_reason,
                        )
                        if not reason and LearningArtifacts(connection).has_open_node_work(
                            actor, row["scope_id"], task["focus"],
                        ):
                            reason = "classroom_work"
                        direct = reason is None
                        inputs["review_routing"] = {
                            "mode": "direct" if direct else "required", "reason": reason,
                            **({"author_reason": author_reason} if author_reason else {}),
                        }
            if not direct and (checkpoint := bind_revision_checkpoint(
                task, candidate, inputs, candidate_call_id, decision.content,
            )):
                store.context(task["id"], task["author_messages"], {
                    **manifest, "revision_checkpoint": checkpoint,
                })
            store.candidate(task, candidate_call_id, candidate, inputs, direct=direct)
            runs.messages(row["id"], [])
            if direct:
                return False, Decision(content=candidate)
            runs.applied(call.id)
            return True, None
        required = TeachingDelivery.required_checks(task, call)
        memory_confirmed = None
        try:
            if "review_contract_checks" in call.context_manifest:
                checks, verdict, memory_confirmed = TeachingDelivery.adjudicate_review(
                    task, call, decision.content,
                )
            else:
                # A dispatched historical call still holds its original wire contract.
                report = QualityReport.model_validate_json(decision.content, strict=True)
                returned = {c.code for c in report.checks}
                if (
                    report.candidate_call_id != task["candidate_call_id"]
                    or not required <= returned
                ):
                    raise ValueError("Review has wrong candidate or incomplete coverage.")
                frozen = task["issues"][0].get("frozen_checks", {}) if task["issues"] else {}
                if not set(frozen) <= returned or any(
                    check.code in frozen and check.model_dump(mode="json") != frozen[check.code]
                    for check in report.checks
                ):
                    raise ValueError("Format correction changed an existing check.")
                checks, verdict = report.checks, report.verdict
        except (ValueError, TypeError):
            raise ModelProtocolError("invalid_delivery_review") from None
        reported_issues = [issue for check in checks for issue in check.issues]
        finish = next((check for check in checks if check.code == "finish_alignment"), None)
        mismatch = None
        if "finish_alignment" in required and finish:
            intent = task["context_manifest"].get("finish_intent", "continue")
            will_close = json.loads(task["candidate"])["pacing"]["next_step"] == "wrap_up"
            if (finish.finish_intent != intent
                    or will_close != (finish.finish_intent == "finish_requested")):
                mismatch = {
                    "code": "finish_intent_mismatch", "target_ref": "turn_scope",
                    "evidence_ref": finish.finish_quote or task["candidate_input"][
                        "learner_messages"
                    ][-1],
                    "repair_instruction": (
                        "Reconcile the learner's last clause, body and handoff. Independent "
                        f"finish decision: {finish.finish_intent}. Never end on ambiguity."
                    ),
                }
                verdict = "changes_required"
        memory = task["context_manifest"].get("debug_memory")
        save_memory = (not task["context_manifest"].get("debug_observation_v1")
                       and verdict == "accepted" and memory) and (
            memory["source"] == "standing" or call.context_manifest.get("confirm_debug_memory")
            and (memory_confirmed is True or memory_confirmed == memory["mode"])
        )
        store.check(task, call.id, verdict,
                    [issue.model_dump(mode="json") for issue in reported_issues]
                    + ([mismatch] if mismatch else []),
                    debug_memory=memory if save_memory else None)
        if verdict == "accepted":
            store.state(task["id"], "accepted", issues=[])
            return False, Decision(content=task["candidate"])
        runs.applied(call.id)
        if mismatch and not reported_issues and TeachingDelivery.correct_finish(
            store, task, call, finish,
        ):
            return True, None
        corrections = {}
        scoped_v2 = task["context_manifest"].get("turn_scope_v2")
        fixed_limit = task["context_manifest"].get("node_scope_route") in {"hint_only", "clarify"}
        learner_messages = task["candidate_input"].get("learner_messages", []) if scoped_v2 else ()
        for check in checks:
            for issue in check.issues:
                target = issue.target_ref
                if scoped_v2 and target == "turn_scope" and (
                    fixed_limit or check.code != "request_alignment"
                    or not issue.evidence_ref.strip()
                    or not any(issue.evidence_ref in text for text in learner_messages)
                    or (call.context_manifest.get("scope_correction_v1") and (
                        issue.scope_correction is None
                        or not issue.scope_correction.changes(
                            task["context_manifest"]["turn_scope"],
                        )
                    ))
                ):
                    target = "candidate.text"
                accepted_issue = issue.model_dump(mode="json")
                if target != "turn_scope":
                    accepted_issue.pop("scope_correction", None)
                accepted_issue["target_ref"] = target
                corrections.setdefault(
                    (target, issue.evidence_ref, issue.repair_instruction),
                    accepted_issue,
                )
        issues = list(corrections.values())
        if mismatch:
            issues.append(mismatch)
        if verdict == "needs_input":
            store.state(task["id"], "waiting_input", issues=issues)
            runs.finish(row["id"], "failed", "delivery_needs_input")
            return False, None
        if task["context_manifest"].get("turn_scope") and any(
            issue["target_ref"] == "turn_scope" for issue in issues
        ):
            updated = {
                key: value for key, value in task["context_manifest"].items()
                if key not in {"turn_scope", "node_scope_route", "finish_intent"}
                and (key != "debug_memory" or task["context_manifest"].get("debug_observation_v1"))
            }
            if skill := updated.get("teaching_skill"):
                updated.pop("activity_kind", None)
                updated["teaching_skill"] = {**skill, "activity": "choose"}
                updated["teaching_skill"].pop("unavailable", None)
            store.context(task["id"], task["author_messages"], updated)
        if task["context_manifest"].get("operation_wording_repair") and (
            task["candidate_input"].get("selected_artifact")
            or task["candidate_input"]["workspace"].get("public_anchor")
        ) and (quotes := operation_quotes(task["candidate"], issues)):
            issues[0]["operation_repair"] = {
                "candidate_call_id": str(task["candidate_call_id"]), "review_call_id": str(call.id),
                "quotes": quotes, "failed_checks": [check.code for check in checks
                                                    if check.verdict != "accepted"],
            }
        if (task["context_manifest"].get("text_delivery_v2")
                and published_text_turn(task["context_manifest"])
                and issues and all(issue["target_ref"] == "candidate.text" for issue in issues)
                and not task["candidate_input"].get("selected_artifact")
                and not task["candidate_input"]["workspace"].get("public_anchor")):
            if stalled_text_revision(task, issues):
                store.repair(task, issues)
                store.state(task["id"], "blocked_protocol")
                runs.finish(row["id"], "failed", "delivery_protocol_stalled")
                return False, None
            issues[0]["text_repair"] = {
                "candidate_call_id": str(task["candidate_call_id"]), "review_call_id": str(call.id),
                "failed_checks": [check.code for check in checks if check.verdict != "accepted"],
            }
        if checkpoint := revision_checkpoint(task, call.id, checks, issues):
            store.context(task["id"], task["author_messages"], {
                **task["context_manifest"], "revision_checkpoint": checkpoint,
            })
        store.repair(task, issues)
        store.fragments(task["id"], [])
        return True, None

    @staticmethod
    def failure(connection, row, code, *, diagnostics=None):
        store = Deliveries(connection)
        task = store.for_run(row["id"])
        if not task:
            return False
        runs = Runs(connection)
        call = runs.latest(row["id"])
        if task["cancel_requested"]:
            store.state(task["id"], "cancelled")
            return False
        if code in {
            "unauthorized",
            "model_unavailable",
            "provider_configuration_changed",
            "provider_rejected",
        }:
            if code == "provider_rejected" and call and call.http_status == 429:
                store.state(task["id"], "waiting_dependency")
                return False
            if code == "provider_rejected" and call and call.http_status == 402:
                store.context(task["id"], task["author_messages"], {
                    **task["context_manifest"], "payment_required": True,
                })
            store.state(task["id"], "waiting_config")
            return False
        if code in {"stale_version", "not_found"}:
            store.state(task["id"], "superseded")
            return False
        if code in {
            "source_not_current", "context_too_large", "precondition_failed", "material_pending",
        }:
            store.state(task["id"], "waiting_dependency")
            return False
        if not call or call.status != "result_recorded":
            return False
        bound_candidate = call.context_manifest.get("review_candidate_id")
        if task["phase"] == "review" and bound_candidate not in {
            None, str(task["candidate_call_id"]),
        }:
            code = "review_candidate_changed"
        if task["phase"] == "review" and task["kind"] == "teaching" and (
            disposition := TeachingDelivery.incomplete_review(call, code)
        ):
            reason, tier = disposition
            required = TeachingDelivery.required_checks(task, call)
            prior = TeachingDelivery.candidate_review_issue(task)
            retained = {**prior.get("retained_rejections", {}),
                        **{key: mark for key, mark in prior.get("frozen_checks", {}).items()
                           if mark["verdict"] != "accepted"}}
            issue = {
                "code": "delivery_review_incomplete", "reason": reason,
                "review_candidate": bound_candidate or str(task["candidate_call_id"]),
                "review_call": str(call.id),
                **({"scope_correction_v1": True} if call.context_manifest.get(
                    "scope_correction_v1"
                ) else {}),
                "review_contract_checks": [
                    *(call.context_manifest.get("review_contract_checks") or sorted(required)),
                    *sorted(retained.keys() - required),
                ],
                "retained_rejections": retained,
            }
            runs.applied(call.id)
            if tier:
                issue.update(code="review_followup", tier=tier, channel={
                    "endpoint": call.endpoint, "model": call.request["model"],
                    "protocol": call.policy_snapshot.get("review_protocol"),
                    "binding": call.context_manifest.get("model_binding"),
                })
                store.state(task["id"], "checking", issues=[issue])
                runs.resume(row["id"])
                return True
            store.state(task["id"], "blocked_protocol", issues=[issue])
            return False
        issue = {
            "code": code,
            "target_ref": "candidate",
            "evidence_ref": str(call.id),
            "repair_instruction": "Correct the complete known response according to the contract.",
        }
        if code == "tool_not_allowed" and task["context_manifest"].get("course_activity_focus"):
            issue["repair_instruction"] = (
                "The rejected tool name was unavailable. Use the exact advertised function "
                "for this activity. If a matching candidate has since been prepared, finish "
                "now with its exact handle. Do not queue a second copy."
            )
        if code == "invalid_delivery_candidate" and task["phase"] != "review":
            raw = json.loads(call.response_body)["choices"][0]["message"]["content"]
            manifest = call.context_manifest or task["context_manifest"]
            diagnostics = TeachingDelivery.candidate_diagnostics(
                {**task, "context_manifest": manifest}, raw,
            )
            issue.update(
                diagnostics=diagnostics,
                repair_instruction=(
                    "Correct each listed field or JSON syntax error and return the complete "
                    "current-stage reply. Keep unresolved planning evidence as material_gaps. "
                    "A completed stop response with invalid JSON is a syntax error, not proof "
                    "of an output-token limit."
                ),
                previous_response=raw,
            )
            if manifest.get("course_reply_envelope") and manifest.get("inline_scope"):
                issue["repair_instruction"] = (
                    "Correct the listed fields. Return text first, then scope_choice with its "
                    "handoff in the same object. Keep valid decisions. No separate pacing."
                )
            elif manifest.get("course_reply_envelope"):
                issue["repair_instruction"] = (
                    "Correct the listed fields or JSON syntax. Keep the frozen teaching decision "
                    r'and follow reply_contract. Escape inner quotes as \" and newlines as \n.'
                )
        if code == "empty_model_response":
            issue["repair_instruction"] = (
                "The previous call completed but its final content was empty or whitespace-only. "
                "Return a nonempty final answer matching the supplied output contract, not just "
                "reasoning. When JSON is required, begin with { and end with }, put all reply "
                "text inside its fields, and do not add prose or Markdown fences. "
                "This is an output-format repair; preserve confirmed facts and requirements."
            )
        if code == "repeated_comprehension_check":
            issue["repair_instruction"] = (
                "This sticking point was already checked. Remove the unsolicited test itself, "
                "not just its label. Explain differently or continue the unfinished objective."
            )
        if code == "opening_requires_explanation":
            issue["repair_instruction"] = SILENT_OPENING_POLICY
        if code == "missing_teaching_action_surface":
            issue["repair_instruction"] = (
                "The rejected reply assigned an action without a workspace or pending operation. "
                "Use the tools for a matching editable, visual or owner-backed activity. If a "
                "candidate has since been prepared, select its exact handle now; do not prepare it "
                "again. For an actual run, an inert editor is insufficient. "
                "Do not substitute a terminal or change only the pacing label. If the learner "
                "only needs thinking time, wait_for_reply without adding an exercise."
            )
        if code == "practice_is_deferred":
            issue["repair_instruction"] = (
                "The learner deferred practice. Remove the request to run, prove, report or take "
                "a substitute quiz. Teach what remains or wrap up without requiring evidence."
            )
        if code == "practice_choice_needs_learner_quote":
            issue["repair_instruction"] = (
                "Use a verbatim quote from the current human turn for practice_choice. "
                "Omit the field in automatic turns or when no preference was expressed."
            )
        if code in {"invalid_debug_help_source", "invalid_debug_help_run"}:
            issue["repair_instruction"] = DEBUG_HELP_POLICY
        if code == "invalid_turn_scope":
            if diagnostics:
                issue["diagnostics"] = diagnostics
                issue["repair_instruction"] = (
                    "Correct the listed scope fields using the current learner's words. "
                    "Keep the valid parts of the reply; do not invent evidence."
                )
            else:
                issue["repair_instruction"] = (
                    "Select an available surface that fits the current learner request and "
                    "debugging mode. Use anchor only when the public card is available."
                )
            if (call.context_manifest.get("course_reply_envelope")
                    and call.context_manifest.get("inline_scope")
                    and any(item["type"] == "json_invalid" for item in diagnostics or ())):
                issue["repair_instruction"] = (
                    r'Fix JSON syntax only: escape quotes inside strings as \" and newlines as '
                    r'\n. Keep the answer and decisions. Return one object with text first and '
                    "scope_choice including handoff."
                )
            elif call.context_manifest.get("inline_scope"):
                issue["repair_instruction"] += (
                    " Return scope_choice with debug_context and the reply in ONE object. "
                    "Use the supplied scope_choice schema, not an already resolved turn_scope."
                )
        if code == "unchanged_delivery_candidate":
            issue["repair_instruction"] = (
                "This exact artifact already failed on the same input. Make a substantive "
                "content/structure correction; it will not be re-reviewed unchanged."
            )
        if code in REPLY_FORMAT_ERRORS:
            issue["repair_instruction"] = (
                "This Run already has a completed prepared candidate. Reuse its tool receipt. "
                if code == "learning_reply_selection_required" else
                "The reply mixes prose with an interaction envelope or has invalid JSON syntax. "
                "Correct its framing without creating another presentation. "
            ) + (
                "Return one complete LearningReply JSON. Select an exact candidate.id only "
                "from a completed tool receipt in this Run, with intent=introduce_only. If no "
                "appropriate prepared artifact exists, explicitly set interaction.type=none "
                "and explain the actual unfinished state in text. Keep all explanations "
                "inside text; do not prepare again or invent an id."
            )
            try:
                raw = json.loads(call.response_body)["choices"][0]["message"]["content"]
                if isinstance(raw, str) and raw.strip():
                    issue["previous_response"] = raw
            except (ValueError, KeyError, TypeError, IndexError):
                pass
        if task["phase"] == "review":
            if code == "output_truncated" and (
                call.policy_snapshot.get("max_output_tokens", 0)
                < call.policy_snapshot.get("model_max_output_tokens", 0)
            ):
                connection.execute(
                    "UPDATE tutor.delivery_tasks SET output_multiplier=output_multiplier*2 "
                    "WHERE id=%s",
                    (task["id"],),
                )
            frozen = {
                **TeachingDelivery.candidate_review_issue(task).get("retained_rejections", {}),
                **TeachingDelivery.review_repair(task).get("frozen_checks", {}),
            }
            previous_codes = set(frozen)
            required = TeachingDelivery.required_checks(task, call)
            # Only freeze attributable checks from a completed response, never its
            # reasoning content or truncated output.
            try:
                choice = json.loads(call.response_body)["choices"][0]
                if choice.get("finish_reason") == "stop":
                    checks, invalid, _ = TeachingDelivery.review_checks(
                        task, call, choice["message"]["content"], frozen=frozen, required=required,
                    )
                    required |= invalid
                    if (task["context_manifest"].get("debug_admission_v1")
                            and "request_alignment" in invalid):
                        frozen.clear()
                    frozen.update({key: mark.model_dump(mode="json")
                                   for key, mark in checks.items()})
            except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                pass
            issue.update(
                code="invalid_delivery_review", frozen_checks=frozen,
                review_candidate=str(task["candidate_call_id"]),
                review_contract_checks=sorted(required),
            )
            if call.context_manifest.get("scope_correction_v1"):
                issue["scope_correction_v1"] = True
            signature = {
                "candidate": str(task["candidate_call_id"]),
                "phase": "review",
                "required": sorted(required),
                "checks": frozen,
                "output_tokens": call.policy_snapshot.get("max_output_tokens"),
            }
            if set(frozen) != previous_codes:
                connection.execute(
                    "UPDATE tutor.delivery_tasks SET last_progress_at=now() WHERE id=%s",
                    (task["id"],),
                )
            state = "checking"
        else:
            expandable = call.policy_snapshot.get(
                "max_output_tokens", 0
            ) < call.policy_snapshot.get("model_max_output_tokens", 0)
            if code == "output_truncated":
                issue["repair_instruction"] = (
                    "Use a valid fragment envelope to deliver the remaining content in parts. "
                    "Do not concatenate incomplete JSON."
                )
            locked = pending_handoff(task)
            if locked:
                raw = None
                try:
                    raw = json.loads(call.response_body)["choices"][0]["message"].get("content")
                    merged = merge_handoff(locked, raw)
                except (ValueError, TypeError, KeyError, IndexError):
                    merged = None
                if merged is None or code in {"invalid_node_handoff", "output_truncated"}:
                    issue = {**locked, "last_error": code}
                    if code == "invalid_node_handoff" and isinstance(raw, str):
                        issue["diagnostics"] = TeachingDelivery.candidate_diagnostics(task, raw)
                else:
                    issue["previous_response"] = json.dumps(merged, ensure_ascii=False)
            elif task["context_manifest"].get("node_turn_contract") == 1:
                try:
                    choice = json.loads(call.response_body)["choices"][0]
                    if choice["finish_reason"] == "stop" and choice["message"].get("content"):
                        issue["previous_response"] = choice["message"]["content"]
                except (ValueError, TypeError, KeyError, IndexError):
                    pass
            issues = (
                task["issues"] if pending_operations(task) or pending_text_repair(task)
                else [*(locked.get("prior_issues", []) if locked else task["issues"]), issue]
                if code == "unchanged_delivery_candidate"
                else [issue]
            )
            repairing_scope = call.context_manifest.get("deciding_turn_scope") or (
                code == "invalid_turn_scope" and call.context_manifest.get("inline_scope")
            )
            signature = {
                "candidate": str(task["candidate_call_id"]),
                "phase": "scope" if repairing_scope else "author",
                "output_tokens": call.policy_snapshot.get("max_output_tokens"),
            }
            state = "repairing"
        previous = task.get("protocol_repair") or {}
        previous = previous if previous.get("checkpoint") == signature else {}
        errors = previous.get("errors", [])
        diagnostic_keys = TeachingDelivery.diagnostic_keys(issue.get("diagnostics", []))
        error_key = json.dumps([code, diagnostic_keys]) if diagnostic_keys else code
        if error_key in errors:
            store.state(
                task["id"], "blocked_protocol",
                issues=[issue] if state == "checking" else issues,
            )
            runs.applied(call.id)
            return False
        if diagnostic_keys and previous.get("diagnostics") and (
            Counter(diagnostic_keys) < Counter(previous["diagnostics"])
        ):
            connection.execute(
                "UPDATE tutor.delivery_tasks SET last_progress_at=now() WHERE id=%s",
                (task["id"],),
            )
        repair_record = {
            "checkpoint": signature, "errors": [*errors, error_key],
            "diagnostics": diagnostic_keys,
        }
        if signature["phase"] == "scope":
            repair_record["resume_author"] = (task.get("protocol_repair") or {}).get(
                "resume_author", {"issues": task["issues"], "strategy": task["repair_strategy"]},
            )
        connection.execute(
            "UPDATE tutor.delivery_tasks SET protocol_repair=%s WHERE id=%s",
            (Jsonb(repair_record), task["id"]),
        )
        if state == "checking":
            store.state(task["id"], state, issues=[issue])
        else:
            store.repair(task, issues, truncated=code == "output_truncated" and expandable)
        runs.applied(call.id)
        runs.resume(row["id"])
        return True
