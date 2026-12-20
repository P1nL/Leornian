"""Tutor owns delivery coordination, not plans, lessons, grading or mastery."""

import json
from datetime import datetime
from typing import Literal, get_args
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import Field, model_validator

from leornian.modules.tutor.interaction_contracts import (
    DebugMode,
    FinishIntent,
    LearnerQuote,
    TeachingSurface,
)
from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError


class DeliveryTask(Contract):
    id: UUID
    run_id: UUID
    kind: Literal["teaching", "planning", "lesson", "artifact"]
    status: str
    revision: int
    repair_strategy: str
    created_at: datetime
    updated_at: datetime
    cancel_requested: bool
    can_resume: bool = False
    required_input: list[str] = []
    last_progress_at: datetime | None = None
    reason_code: str | None = None


class DeliveryResume(Contract):
    additional_instruction: str = Field(default="", max_length=4000)


class ScopeCorrection(Contract):
    surface: TeachingSurface
    help_mode: DebugMode | None
    practice_choice: Literal["defer", "request"] | None
    finish_node: bool

    def changes(self, scope):
        return self.model_dump() != {
            "surface": scope["surface"],
            "help_mode": (scope.get("debug_help") or {}).get("mode"),
            "practice_choice": (scope.get("practice_choice") or {}).get("choice"),
            "finish_node": bool(scope.get("wrap_up_request")),
        }


class DeliveryIssue(Contract):
    code: str = Field(min_length=1)
    target_ref: str = Field(min_length=1)
    evidence_ref: str = Field(min_length=1)
    repair_instruction: str = Field(min_length=1)


class ScopedDeliveryIssue(DeliveryIssue):
    scope_correction: ScopeCorrection | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


class QualityCheck(Contract):
    code: str = Field(min_length=1)
    verdict: Literal["accepted", "changes_required", "needs_input"]
    issues: list[DeliveryIssue] = []

    @model_validator(mode="after")
    def actionable(self):
        if (self.verdict == "accepted") != (not self.issues):
            raise ValueError("A failed check needs actionable evidence; pass has no issues.")
        return self


class ReviewDecisions(Contract):
    checks: list[QualityCheck]


class NodeQualityCheck(QualityCheck):
    verdict: Literal["accepted", "changes_required"]


class NodeReviewDecisions(Contract):
    checks: list[NodeQualityCheck]


class ScopedQualityCheck(QualityCheck):
    issues: list[ScopedDeliveryIssue] = []
    finish_intent: FinishIntent | None = Field(default=None, exclude_if=lambda value: value is None)
    finish_quote: LearnerQuote | None = Field(default=None, exclude_if=lambda value: value is None)


class ScopedNodeQualityCheck(ScopedQualityCheck):
    verdict: Literal["accepted", "changes_required"]


class ScopedNodeReviewDecisions(Contract):
    checks: list[ScopedNodeQualityCheck]


DEBUG_MEMORY_EVIDENCE = "debug_memory_evidence"
DEEP_REVIEW_REASONS = ("conflicting_evidence", "complex_code", "uncertain")


def review_escalation(content, candidate_id):
    batch = json.loads(content)
    if not isinstance(batch, dict) or "deep_review_reason" not in batch:
        return None
    if (set(batch) != {"candidate_call_id", "deep_review_reason"}
            or batch["candidate_call_id"] != str(candidate_id)
            or batch["deep_review_reason"] not in DEEP_REVIEW_REASONS):
        raise ValueError("An escalation must identify only this candidate and its reason.")
    return batch["deep_review_reason"]


def read_review_checks(
    content, candidate_call_id, *, frozen=(), assigned=None, memory_format=0,
    scope_correction=False, short_accepts=(), require_fact_result=False,
    allow_frozen_fact_result=False, optional_fact_result=False,
):
    """Read candidate checks and separately extract any confirmed preference evidence."""
    batch = json.loads(content)
    fields = {"checks", "candidate_call_id", "verdict"}
    if require_fact_result or optional_fact_result or (
        allow_frozen_fact_result and assigned is not None and "factual_grounding" in frozen
    ):
        fields.add("fact_result")
    if memory_format >= 2:
        fields.add(DEBUG_MEMORY_EVIDENCE)
    if not isinstance(batch, dict) or batch.keys() - fields:
        raise ValueError("Expected a batch of review checks.")
    if "candidate_call_id" in batch and batch["candidate_call_id"] != str(candidate_call_id):
        raise ValueError("The review named a different candidate.")
    rows = batch.get("checks")
    if not isinstance(rows, list):
        raise ValueError("The review checks must be a list.")

    checks, seen, invalid = {}, set(), set()
    # The prompt offers two node verdicts. A provider's legacy needs_input still carries
    # actionable findings and is adjudicated as a content revision for node teaching.
    check_type = ScopedQualityCheck if scope_correction else QualityCheck
    for row in rows:
        if isinstance(row, str) and row in short_accepts and row != "finish_alignment":
            row = {"code": row, "verdict": "accepted"}
        if not isinstance(row, dict) or not isinstance(code := row.get("code"), str) or not code:
            raise ValueError("Every check must have a code.")
        if code in frozen or assigned is not None and code not in assigned:
            continue
        if code in seen:
            checks.pop(code, None)
            invalid.add(code)
            continue
        seen.add(code)
        try:
            checks[code] = check_type.model_validate(row, strict=True)
        except ValueError:
            invalid.add(code)
    fact = checks.get("factual_grounding")
    check_result = require_fact_result or optional_fact_result and "fact_result" in batch
    if check_result and fact and fact.verdict == "accepted":
        result = batch.get("fact_result")
        if not isinstance(result, str) or not result.strip() or len(result) > 160:
            del checks["factual_grounding"]
            invalid.add("factual_grounding")
    memory = batch.get(DEBUG_MEMORY_EVIDENCE)
    confirmed = None
    if memory_format == 2 and memory is True:
        confirmed = True
    elif memory_format == 3 and memory in get_args(DebugMode):
        confirmed = memory
    elif memory_format == 4 and memory == "eligible":
        confirmed = True
    if memory_format:
        legacy = checks.pop(DEBUG_MEMORY_EVIDENCE, None)
        invalid.discard(DEBUG_MEMORY_EVIDENCE)
        if memory_format == 1:
            confirmed = legacy is not None and legacy.verdict == "accepted"
    return checks, invalid, confirmed


class QualityReport(Contract):
    candidate_call_id: UUID
    verdict: Literal["accepted", "changes_required", "needs_input"]
    checks: list[QualityCheck] = Field(min_length=1)

    @model_validator(mode="after")
    def consistent(self):
        if len({item.code for item in self.checks}) != len(self.checks):
            raise ValueError("Duplicate quality checks.")
        if review_verdict(self.checks) != self.verdict:
            raise ValueError("Overall verdict contradicts the checks.")
        return self


def review_verdict(checks, *, teaching_node=False):
    if all(check.verdict == "accepted" for check in checks):
        return "accepted"
    if not teaching_node and any(check.verdict == "needs_input" for check in checks):
        return "needs_input"
    return "changes_required"


RUBRICS = {
    "teaching": ["request_alignment", "factual_grounding", "teaching_intent", "claim_boundaries"],
    "planning": ["goal_coverage", "prerequisites", "learner_feasibility", "source_grounding"],
    "lesson": ["objective_coverage", "source_grounding", "example_consistency", "recall_quality"],
    "artifact": ["request_alignment", "source_grounding", "revision_fidelity", "claim_boundaries"],
}
TERMINAL = {"accepted", "cancelled", "superseded"}


class Deliveries:
    def discard_source_inputs(self, run_ids):
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET author_messages='[]',context_manifest='{}',"
            "candidate=NULL,candidate_input='[]',fragments='[]',issues='[]',protocol_repair='{}',"
            "cancel_requested=true,status=CASE WHEN status IN ('accepted','superseded') THEN "
            "status ELSE 'cancelled' END WHERE run_id=ANY(%s)", (run_ids,),
        )
        self.connection.execute(
            "UPDATE tutor.delivery_checks SET issues='[]' WHERE task_id IN "
            "(SELECT id FROM tutor.delivery_tasks WHERE run_id=ANY(%s))", (run_ids,),
        )

    def __init__(self, connection):
        self.connection = connection

    def create(self, actor, run_id, kind, focus):
        row = self.connection.execute(
            "INSERT INTO tutor.delivery_tasks(id,actor_id,run_id,kind,focus) "
            "VALUES(%s,%s,%s,%s,%s) RETURNING *",
            (uuid4(), actor.id, run_id, kind, Jsonb(focus)),
        ).fetchone()
        return self.summary(row)

    def for_run(self, run_id):
        return self.connection.execute(
            "SELECT * FROM tutor.delivery_tasks WHERE run_id=%s", (run_id,)
        ).fetchone()

    def review_verdicts(self, actor, call_ids):
        return {row["review_call_id"]: row["verdict"] for row in self.connection.execute(
            "SELECT c.review_call_id,c.verdict FROM tutor.delivery_checks c "
            "JOIN tutor.delivery_tasks d ON d.id=c.task_id "
            "WHERE d.actor_id=%s AND c.review_call_id=ANY(%s) "
            "ORDER BY c.created_at,c.id", (actor.id, call_ids),
        )}

    def reported_help(self, actor, run_ids):
        return {row["run_id"]: row for row in self.connection.execute(
            "SELECT run_id,candidate_input->>'reported_help' AS reported_help,"
            "context_manifest->'teaching_skill'->>'help_policy' AS policy "
            "FROM tutor.delivery_tasks WHERE actor_id=%s AND run_id=ANY(%s) "
            "AND kind='teaching' AND status='accepted' AND candidate_input ? 'reported_help'",
            (actor.id, run_ids),
        )}

    def row(self, actor, task_id):
        row = self.connection.execute(
            "SELECT * FROM tutor.delivery_tasks WHERE actor_id=%s AND id=%s",
            (actor.id, task_id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "Delivery task not found.")
        return row

    @staticmethod
    def blocked_reason(row):
        if row["status"] == "waiting_config" and row["context_manifest"].get("payment_required"):
            if row["phase"] == "review":
                return "review_payment_required"
            return "model_payment_required"
        if row["status"] == "blocked_protocol":
            if any(issue.get("code") == "delivery_review_incomplete" for issue in row["issues"]):
                return "delivery_review_incomplete"
            return "delivery_protocol_stalled"
        return None

    @staticmethod
    def summary(row):
        blockage = row.get("context_manifest", {}).get("material_blockage") if row["status"] in {
            "waiting_input", "waiting_config", "waiting_dependency",
        } else None
        required_input = (
            [item.get("repair_instruction", "") for item in row["issues"]]
            if row["status"] == "waiting_input" else []
        )
        if required_input and row.get("context_manifest", {}).get("learning_hint_contract") == 1:
            # Private review findings may quote levels the learner has not requested.
            required_input = [
                "The hint review needs more input. "
                "Add clarification in the original task to resume."
            ]
        return DeliveryTask(
            **{key: row[key] for key in DeliveryTask.model_fields if key in row},
            can_resume=row["status"] in {
                "waiting_input", "waiting_dependency", "waiting_config", "blocked_protocol",
            }
            and not row["cancel_requested"]
            and blockage not in {"material_discovery_exhausted", "material_quality_pending"},
            required_input=required_input,
            reason_code=Deliveries.blocked_reason(row) or blockage,
        )

    def page(self, actor, before=None, limit=50):
        anchor = self.row(actor, before) if before else None
        rows = self.connection.execute(
            "SELECT * FROM tutor.delivery_tasks WHERE actor_id=%s "
            + ("AND (created_at,id)<(%s,%s) " if anchor else "")
            + "ORDER BY created_at DESC,id DESC LIMIT %s",
            (actor.id, *((anchor["created_at"], anchor["id"]) if anchor else ()), limit),
        ).fetchall()
        return [self.summary(row) for row in rows]

    def context(self, task_id, messages, manifest):
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET author_messages=%s,context_manifest=%s WHERE id=%s",
            (Jsonb(messages), Jsonb(manifest), task_id),
        )

    def finish_scope_repair(self, task_id, resume):
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET issues=%s,repair_strategy=%s,protocol_repair='{}',"
            "status=%s,updated_at=now() WHERE id=%s",
            (Jsonb(resume["issues"]), resume["strategy"],
             "repairing" if resume["issues"] else "generating", task_id),
        )

    def accepted_plan_review(self, conversation_id, turn_id, turn_run_ids):
        rows = self.connection.execute(
            "SELECT c.id,c.review_call_id,c.issues,d.context_manifest "
            "FROM tutor.delivery_checks c JOIN tutor.delivery_tasks d ON d.id=c.task_id "
            "JOIN unnest(%s::uuid[],%s::uuid[]) AS r(run_id,turn_id) ON r.run_id=d.run_id "
            "JOIN tutor.turns t ON t.id=r.turn_id "
            "WHERE t.conversation_id=%s AND t.id<>%s AND t.completed_at IS NOT NULL "
            "AND d.kind='planning' AND c.verdict='accepted' AND c.review_call_id IS NOT NULL "
            "AND (t.created_at,t.id)<(SELECT created_at,id FROM tutor.turns WHERE id=%s) "
            "ORDER BY t.created_at DESC,c.created_at DESC",
            (list(turn_run_ids.values()), list(turn_run_ids), conversation_id, turn_id, turn_id),
        ).fetchall()
        for row in rows:
            try:
                candidate = json.loads(row["issues"]["candidate"])
            except (ValueError, TypeError, KeyError):
                continue
            route = candidate.get("route") if isinstance(candidate, dict) else None
            if route:
                return {
                    "check_id": str(row["id"]), "review_call_id": str(row["review_call_id"]),
                    "route": route,
                    "requirements": row["context_manifest"].get("route_requirements", {}).get(
                        "learner_stated", {},
                    ),
                }
        return None

    def await_route_materials(
        self, task_id, material_demand=None, *, turn_id=None, blockage=None, route_draft=None,
        requirement_checkpoint=None,
    ):
        manifest = self.connection.execute(
            "SELECT context_manifest FROM tutor.delivery_tasks WHERE id=%s", (task_id,),
        ).fetchone()["context_manifest"]
        retained = manifest.get("retained_planning_refs", [])
        for ref in manifest.get("material_context_refs", []):
            if ref not in retained:
                retained.append(ref)
        updates = {"retained_planning_refs": retained, "material_blockage": blockage}
        if requirement_checkpoint:
            updates["requirement_checkpoint"] = requirement_checkpoint
        if route_draft is not None:
            updates["planning_route_draft"] = route_draft.model_dump(mode="json")
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET author_messages='[]',candidate=NULL,"
            "candidate_call_id=NULL,fragments='[]',phase='author',"
            "context_manifest=(context_manifest-'material_preparation') || "
            "'{\"route_discussion\":1,\"planning_requested\":true,"
            "\"awaiting_route_materials\":true}'::jsonb || %s "
            "WHERE id=%s",
            (Jsonb(updates), task_id),
        )
        if material_demand:
            self.connection.execute(
                "UPDATE tutor.delivery_tasks SET context_manifest=context_manifest||%s::jsonb "
                "WHERE id=%s",
                (Jsonb({"material_demand": {
                    "id": str(material_demand.id), "revision": material_demand.revision,
                }}), task_id),
            )
        if turn_id:
            self.connection.execute(
                "UPDATE tutor.delivery_tasks SET context_manifest=context_manifest||%s::jsonb "
                "WHERE id=%s",
                (Jsonb({"material_wait_turn_id": str(turn_id)}), task_id),
            )

    def node_material_available(self, demand_id):
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET next_action_at=now() WHERE kind='teaching' "
            "AND NOT cancel_requested AND status='waiting_dependency' AND author_messages='[]' "
            "AND focus->>'kind'='node' AND context_manifest->'material_demand'->>'id'=%s",
            (str(demand_id),),
        )

    def material_ready(self, demand_id):
        self.connection.execute(
            "UPDATE tutor.delivery_tasks d SET next_action_at=now(),status='waiting_dependency' "
            "WHERE NOT cancel_requested AND "
            "(status='waiting_dependency' OR (status='waiting_input' AND EXISTS("
            "SELECT 1 FROM tutor.turns t "
            "WHERE t.id::text=d.context_manifest->>'material_wait_turn_id' "
            "AND t.planning_state->>'material_blocked'='true' "
            "AND NOT EXISTS(SELECT 1 FROM tutor.turns newer "
            "WHERE newer.conversation_id=t.conversation_id AND newer.purpose='planning' "
            "AND (newer.created_at,newer.id)>(t.created_at,t.id))))) "
            "AND context_manifest->>'awaiting_route_materials'='true' "
            "AND context_manifest->>'planning_requested'='true' "
            "AND context_manifest->'material_demand'->>'id'=%s", (str(demand_id),),
        )

    def continue_route_discussion(self, task_id):
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET next_action_at=now(),"
            "context_manifest=context_manifest-'awaiting_route_materials' "
            "WHERE id=%s AND status='waiting_dependency'", (task_id,),
        )

    def state(self, task_id, status, *, issues=None):
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET status=%s,updated_at=now(),"
            "issues=COALESCE(%s,issues),next_action_at=CASE WHEN %s='waiting_dependency' "
            "THEN now()+interval '30 seconds' ELSE now() END WHERE id=%s",
            (status, Jsonb(issues) if issues is not None else None, status, task_id),
        )

    def candidate(self, row, call_id, text, messages, *, direct=False):
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET candidate_call_id=%s,candidate=%s,status=%s,"
            "revision=revision+1,candidate_input=%s,phase=%s,updated_at=now(),"
            "last_progress_at=now(),protocol_repair='{}' WHERE id=%s",
            (call_id, text, "accepted" if direct else "checking", Jsonb(messages),
             "author" if direct else "review", row["id"]),
        )

    def check(self, row, call_id, verdict, issues, *, debug_memory=None):
        self.connection.execute(
            "INSERT INTO tutor.delivery_checks"
            "(id,task_id,candidate_call_id,review_call_id,verdict,issues) "
            "VALUES(%s,%s,%s,%s,%s,%s)",
            (
                uuid4(),
                row["id"],
                row["candidate_call_id"],
                call_id,
                verdict,
                Jsonb(
                    {
                        "issues": issues,
                        "candidate": row["candidate"],
                        "input": row["author_messages"],
                        **({"debug_memory": debug_memory} if debug_memory else {}),
                    }
                ),
            ),
        )
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET last_progress_at=now(),protocol_repair='{}' "
            "WHERE id=%s", (row["id"],),
        )

    def accepted_debug_memory(self, task):
        row = self.connection.execute(
            "SELECT issues->'debug_memory' AS choice FROM tutor.delivery_checks "
            "WHERE task_id=%s AND candidate_call_id=%s AND verdict='accepted' "
            "ORDER BY created_at DESC LIMIT 1",
            (task["id"], task["candidate_call_id"]),
        ).fetchone()
        return row["choice"] if row else None

    def rejected_unchanged(self, row, candidate):
        return (
            self.connection.execute(
                "SELECT id FROM tutor.delivery_checks WHERE task_id=%s "
                "AND verdict='changes_required' AND issues->>'candidate'=%s "
                "AND issues->'input'=%s LIMIT 1",
                (row["id"], candidate, Jsonb(row["author_messages"])),
            ).fetchone()
            is not None
        )

    def repair(self, row, issues, *, truncated=False):
        previous = {item.get("code") for item in row["issues"]}
        recurring = bool(previous & {item.get("code") for item in issues})
        recurring = (
            recurring
            or self.connection.execute(
                "SELECT id FROM tutor.delivery_checks WHERE task_id=%s "
                "AND candidate_call_id IS DISTINCT FROM %s AND EXISTS("
                "SELECT 1 FROM jsonb_array_elements(CASE WHEN jsonb_typeof(issues)='object' "
                "THEN issues->'issues' ELSE issues END) issue "
                "WHERE issue->>'code'=ANY(%s)) LIMIT 1",
                (row["id"], row["candidate_call_id"], [item.get("code") for item in issues]),
            ).fetchone()
            is not None
        )
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET status='repairing',phase='author',issues=%s,"
            "repair_strategy=%s,output_multiplier=output_multiplier*%s,"
            "updated_at=now() WHERE id=%s",
            (
                Jsonb(issues),
                "redesign" if recurring else "diagnostic",
                2 if truncated else 1,
                row["id"],
            ),
        )

    def fragments(self, task_id, fragments):
        self.connection.execute(
            "UPDATE tutor.delivery_tasks SET last_progress_at=CASE "
            "WHEN jsonb_array_length(%s::jsonb)>jsonb_array_length(fragments) THEN now() "
            "ELSE last_progress_at END,protocol_repair=CASE "
            "WHEN jsonb_array_length(%s::jsonb)>jsonb_array_length(fragments) THEN '{}'::jsonb "
            "ELSE protocol_repair END,fragments=%s WHERE id=%s",
            (Jsonb(fragments), Jsonb(fragments), Jsonb(fragments), task_id),
        )
