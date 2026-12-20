"""Read original, still-admitted course sources rather than an archive of model requests."""

from leornian.agent_runtime.context_compaction import READS
from leornian.agent_runtime.course_prompt import PUBLISHED_HISTORY_LAYOUTS
from leornian.agent_runtime.repository import Runs
from leornian.bootstrap.teaching_memory import TeachingMemory
from leornian.modules.learning.planning import Plans
from leornian.modules.tutor.artifacts import Artifacts
from leornian.modules.tutor.deliveries import Deliveries
from leornian.modules.tutor.learning_memory import LearningMemory
from leornian.shared_kernel.errors import BusinessError


def _page(text, args):
    if args.offset > len(text):
        raise BusinessError("precondition_failed", "Offset outside this original.")
    end = min(len(text), args.offset + args.limit)
    return {"status": "completed", "text": text[args.offset:end], "offset": args.offset,
            "next_offset": end if end < len(text) else None, "length": len(text)}


def recall(connection, actor, conversation, row, focus, args):
    missing = BusinessError("not_found", "No permitted original in this teaching scope.")
    runs = Runs(connection)
    deliveries = Deliveries(connection)
    task = deliveries.for_run(row["id"])
    if not task or focus.kind != "node" or not task["context_manifest"].get("node_turn_contract"):
        raise missing
    if args.tool_call_id:
        saved = runs.recalled_tool(actor.id, row["id"], args.tool_call_id)
        if not saved or saved["name"] not in READS or saved["result"].get("status") != "completed":
            raise missing
        if saved["name"] == "read_artifact":
            store = Artifacts(connection)
            ref = saved["arguments"]
            head = store.head(actor, ref["artifact_id"])
            if head["goal_id"] != conversation.goal_id or head["focus"] != task["focus"]:
                raise missing
            store.get(actor, ref["artifact_id"], ref["revision"])
        return _page(saved["original"], args)
    plan = Plans(connection).get(actor, focus.plan_id)
    if plan.goal_id != conversation.goal_id or not plan.active or (
        plan.active.revision != focus.expected_plan_revision
    ):
        raise missing
    node = next((node for node in plan.active.document.nodes if node.key == focus.node_key), None)
    if node is None:
        raise missing
    frozen = runs.latest(row["id"])
    memory = frozen.context_manifest.get("learning_memory", {}) if frozen else {}
    conversation_history = bool(
        args.turn_id and frozen
        and frozen.context_manifest.get("course_prompt_layout") in PUBLISHED_HISTORY_LAYOUTS
        and memory.get("conversation_history_version") == 1
        and str(args.turn_id) in memory.get("prior_turn_ids", [])
    )
    TeachingMemory._sources(connection, actor, conversation.goal_id,
                            node.source_refs, node.material_citations)
    store = LearningMemory(connection)
    run_ids = runs.turn_run_ids(actor.id, conversation.id)
    manifests = store.delivery_manifests(actor, run_ids.values())
    scope = task["context_manifest"].get("course_recall", {})
    items = []
    result, cursor, more = None, args.before, False
    while True:
        rows = store.history_rows(actor, conversation.id, focus, row["input_ref"],
                                  turn_id=args.turn_id, query=args.query, before=cursor, limit=32,
                                  conversation_history=conversation_history)
        for old in rows:
            origin = node
            if conversation_history:
                origin = next((item for item in plan.active.document.nodes
                               if item.key == old["context_focus"].get("node_key")), None)
            if origin is None:
                continue
            if conversation_history and origin.key != node.key:
                TeachingMemory._sources(connection, actor, conversation.goal_id,
                                        origin.source_refs, origin.material_citations)
            binding = TeachingMemory.history_binding(
                connection, actor, conversation.goal_id, old, origin, run_ids, manifests,
            )
            if binding is None:
                continue
            if conversation_history:
                TeachingMemory.add_history_binding(binding, TeachingMemory.node_binding(origin))
            key = str(old["id"])
            if args.turn_id:
                if args.speaker == "learner" and old["teaching_intent_id"]:
                    raise missing
                text = old["user_text"] if args.speaker == "learner" else old["assistant_text"]
                result = {"turn_id": key, "speaker": args.speaker, **_page(text, args)}
            elif len(items) < 20:
                items.append({"turn_id": key, "completed_at": old["completed_at"].isoformat()})
            else:
                more = True
                break
            TeachingMemory.add_history_binding(scope, binding)
            ids = scope.setdefault("turn_ids", [])
            if key not in ids:
                ids.append(key)
        if more or len(rows) < 32:
            break
        cursor = rows[-1]["id"]
    if args.turn_id and result is None:
        raise missing
    if scope:
        deliveries.context(task["id"], task["author_messages"],
                           {**task["context_manifest"], "course_recall": scope})
    return result or {"status": "completed", "items": items,
                      "next_before": items[-1]["turn_id"] if more else None}
