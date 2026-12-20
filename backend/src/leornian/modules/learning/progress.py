from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from leornian.modules.assessment.contracts import (
    ConceptCompletion,
    ProgramCompletion,
    PythonCompletion,
)
from leornian.modules.learning.contracts import LearningMode, NodeProgress
from leornian.modules.learning.execution_contracts import ExecutionProgress
from leornian.modules.learning.reviews import Reviews
from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError


class CourseNodeResult(Contract):
    key: str
    title: str
    concept_passed_at: datetime | None
    execution_passed_at: datetime | None
    study_status: Literal["studied", "finished"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


class CourseProgress(Contract):
    plan_id: UUID
    revision_id: UUID
    revision: int
    title: str
    confirmed: bool
    nodes: list[CourseNodeResult]
    mode: LearningMode | None = Field(default=None, exclude_if=lambda mode: mode is None)


class Progress:
    def __init__(self, connection):
        self.connection = connection

    def require_prerequisites(self, actor, plan_id, revision, node):
        completed = {
            row["node_key"]
            for row in self.connection.execute(
                "SELECT node_key FROM learning.node_progress WHERE actor_id=%s AND plan_id=%s "
                "AND plan_revision=%s",
                (actor.id, plan_id, revision),
            ).fetchall()
        }
        if not set(node.prerequisite_keys) <= completed:
            raise BusinessError("precondition_failed", "Complete prerequisite concept Gates first.")

    def apply(self, actor, completion: ConceptCompletion):
        inserted = self.connection.execute(
            "INSERT INTO learning.concept_evidence(gate_id,actor_id,plan_id,plan_revision,node_key,"
            "policy_version,passed_items,total_items) VALUES(%s,%s,%s,%s,%s,%s,2,2) "
            "ON CONFLICT DO NOTHING RETURNING gate_id",
            (
                completion.gate_id,
                actor.id,
                completion.plan_id,
                completion.plan_revision,
                completion.node_key,
                completion.policy_version,
            ),
        ).fetchone()
        if not inserted:
            return False
        changed = (
            self.connection.execute(
                "INSERT INTO learning.node_progress(actor_id,plan_id,plan_revision,node_key,"
                "evidence_gate_id) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING "
                "RETURNING node_key",
                (
                    actor.id,
                    completion.plan_id,
                    completion.plan_revision,
                    completion.node_key,
                    completion.gate_id,
                ),
            ).fetchone()
            is not None
        )
        if changed:
            Reviews(self.connection).schedule_node_completed(
                actor, completion.plan_id, completion.plan_revision, completion.node_key,
                completion.gate_id,
            )
        return changed

    def list(self, actor):
        return [
            NodeProgress(**row)
            for row in self.connection.execute(
                "SELECT plan_id,plan_revision,node_key,evidence_gate_id,completed_at "
                "FROM learning.node_progress WHERE actor_id=%s "
                "ORDER BY completed_at DESC LIMIT 100",
                (actor.id,),
            ).fetchall()
        ]

    def courses(self, actor):
        # Select the confirmed version even if a newer draft exists. Written
        # answers, reading activity and older gates never complete this version.
        rows = self.connection.execute(
            "SELECT p.id, r.id AS revision_id, r.revision, r.document->>'title' AS title, "
            "r.document->'curriculum'->'learning_design'->>'mode' AS mode, "
            "p.active_revision IS NOT NULL AS confirmed, n.node->>'key' AS key,"
            "n.node->>'title' AS node_title, g.completed_at AS concept_passed_at,"
            "x.completed_at AS execution_passed_at FROM learning.plans p "
            "JOIN learning.goals goal ON goal.id=p.goal_id AND goal.deleted_at IS NULL "
            "JOIN learning.plan_revisions r ON r.plan_id=p.id "
            "AND r.revision=coalesce(p.active_revision,p.latest_revision) "
            "CROSS JOIN LATERAL jsonb_array_elements(r.document->'nodes') "
            "WITH ORDINALITY AS n(node,ord) "
            "LEFT JOIN learning.node_progress g ON g.actor_id=p.actor_id AND g.plan_id=p.id "
            "AND g.plan_revision=r.revision AND g.node_key=n.node->>'key' "
            "LEFT JOIN LATERAL (SELECT max(e.completed_at) AS completed_at "
            "FROM learning.execution_evidence e WHERE e.actor_id=p.actor_id AND e.plan_id=p.id "
            "AND e.plan_revision=r.revision AND e.node_key=n.node->>'key') x ON true "
            "WHERE p.actor_id=%s ORDER BY r.created_at DESC,p.id,n.ord", (actor.id,)
        )
        plans = {}
        for row in rows:
            plan = plans.setdefault(row["id"], {
                "plan_id": row["id"], "revision_id": row["revision_id"],
                "revision": row["revision"], "title": row["title"],
                "confirmed": row["confirmed"], "mode": row["mode"], "nodes": [],
            })
            plan["nodes"].append(CourseNodeResult(
                key=row["key"], title=row["node_title"], concept_passed_at=row["concept_passed_at"],
                execution_passed_at=row["execution_passed_at"],
            ))
        return list(plans.values())

    def apply_python(self, actor, completion: PythonCompletion):
        return self._apply_execution(actor, completion)

    def apply_program(self, actor, completion: ProgramCompletion):
        return self._apply_execution(actor, completion)

    def _apply_execution(self, actor, completion):
        changed = (
            self.connection.execute(
                "INSERT INTO learning.execution_evidence"
                "(gate_id,actor_id,plan_id,plan_revision,node_key,policy_version) "
                "VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING gate_id",
                (
                    completion.gate_id,
                    actor.id,
                    completion.plan_id,
                    completion.plan_revision,
                    completion.node_key,
                    completion.policy_version,
                ),
            ).fetchone()
            is not None
        )
        if changed:
            Reviews(self.connection).schedule_node_completed(
                actor, completion.plan_id, completion.plan_revision, completion.node_key,
                completion.gate_id,
            )
        return changed

    def python_list(self, actor):
        return [
            ExecutionProgress(**row)
            for row in self.connection.execute(
                "SELECT gate_id,plan_id,plan_revision,node_key,policy_version,completed_at "
                "FROM learning.execution_evidence WHERE actor_id=%s "
                "ORDER BY completed_at DESC LIMIT 100",
                (actor.id,),
            ).fetchall()
        ]
