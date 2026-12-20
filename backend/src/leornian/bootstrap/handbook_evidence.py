"""Resolve the original teaching permissions each time a handbook source is read."""

from datetime import datetime
from uuid import UUID

from leornian.modules.tutor.handbook_evidence import teaching_evidence as published_evidence
from leornian.shared_kernel.errors import BusinessError


def teaching_evidence(connection, actor, *, plan_id, revision, node_key, kind, ref):
    from leornian.agent_runtime.repository import Runs
    from leornian.bootstrap.teaching_memory import UNAVAILABLE, TeachingMemory
    from leornian.modules.learning.infrastructure import PgGoalStore
    from leornian.modules.learning.planning import Plans
    from leornian.modules.tutor.learning_memory import LearningMemory

    source = published_evidence(
        connection, actor, plan_id=plan_id, revision=revision, node_key=node_key,
        kind=kind, ref=ref,
    )
    if not source:
        return None
    try:
        plan = Plans(connection).get(actor, plan_id)
        if (not plan.active or plan.active.revision != revision
                or str(plan.goal_id) != source["goal_id"]
                or not PgGoalStore(connection).visible_titles(actor, [plan.goal_id])):
            return None
        node = next((item for item in plan.active.document.nodes if item.key == node_key), None)
        if not node:
            return None
        TeachingMemory._sources(
            connection, actor, plan.goal_id, node.source_refs, node.material_citations,
        )
        turn_id = UUID(source["turn_id"])
        run_ids = Runs(connection).runs_for_inputs([turn_id])
        deliveries = LearningMemory(connection).delivery_manifests(actor, run_ids)
        run_id = run_ids[0] if run_ids else None
        turn = {
            "id": turn_id, "purpose": "teaching", "context_focus": source["focus"],
            "completed_at": datetime.fromisoformat(source["completed_at"]),
            "assistant_text": source["teaching"], "learning_interaction": None,
        }
        if not TeachingMemory._turn(
            connection, actor, plan.goal_id, turn, deliveries.get(run_id), node, run_id,
        ):
            return None
    except BusinessError as error:
        if error.code not in UNAVAILABLE:
            raise
        return None
    return {key: source[key] for key in ("turn_id", "learner", "teaching", "feedback", "detail")}
