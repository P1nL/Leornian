"""Teaching tool commands enqueue the original supply owner without starting a nested Run."""

from leornian.agent_runtime.repository import Runs
from leornian.bootstrap.item_supply import ItemSupply
from leornian.modules.assessment.evidence import AssessmentEvidence
from leornian.modules.assessment.gates import Gates
from leornian.modules.assessment.transfers import Transfers
from leornian.modules.item_bank.authorship import normalized
from leornian.modules.item_bank.evidence_context import EvidenceContext
from leornian.modules.item_bank.practice_pool import PracticePool
from leornian.modules.item_bank.supply import Packs
from leornian.modules.item_bank.supply_contracts import PackRequest
from leornian.modules.item_bank.tasks import SupplyTasks
from leornian.modules.knowledge.application import Knowledge
from leornian.modules.learning.planning import Plans
from leornian.shared_kernel.errors import BusinessError


class PracticeSupply:
    @staticmethod
    def select(connection, actor, pool, data, materials):
        target = data.target.model_dump(exclude_none=True) if data.target else None
        formats = data.response_formats.model_dump() if data.response_formats else {}
        needed = list(formats.values()) or [None]
        sources, selected, chosen = [], set(), []
        best = None
        packs = pool.published(data)
        needs = {}
        if packs and not target:
            needs = pool.learning_needs(AssessmentEvidence(connection, EvidenceContext(connection)))
        for pack in packs:
            try:
                ItemSupply.current(connection, actor, pack)
                document = pool.packs.published_document(actor, pack["id"])
            except BusinessError as exc:
                if exc.code not in {"stale_version", "source_not_current", "not_found",
                                    "precondition_failed", "unauthorized"}:
                    raise
                continue
            reserved = set()
            for item in document.items:
                if not item.slot.startswith("practice_"):
                    continue
                try:
                    Transfers(connection).require_regular_practice(actor, pack["id"], item.slot)
                except BusinessError as exc:
                    if exc.code != "precondition_failed":
                        raise
                    reserved.add(item.slot)
                    continue
                kind = item.public().response_type if formats else None
                prompt = normalized(item.prompt)
                if (kind not in needed or prompt in selected
                        or not pool.available(pack, item, target)):
                    continue
                source = {"pack_id": str(pack["id"]), "slot": item.slot}
                rank = pool.priority(pack["blueprints"].get(item.slot, {}), needs)
                if needs and rank:
                    sources.append((rank, kind, prompt, source))
                    continue
                selected.add(prompt)
                chosen.append(source)
                needed.remove(kind)
                if not needed:
                    return chosen, None
            # Only copy content covered by the new author binding, including exact editions.
            previous = pool.packs.material_context(pack)
            if previous and previous.author_citations != materials.author_citations:
                continue
            if target and not any(
                normalized(design["skill"]) == normalized(target["skill"])
                for design in pack["blueprints"].values()
            ):
                continue
            scope = pool.gaps(pack, target, formats, reserved)
            if scope and (best is None or len(scope["slots"]) < len(best["slots"])):
                best = scope
        for _, kind, prompt, source in sorted(sources, key=lambda row: row[0]):
            if kind in needed and prompt not in selected:
                selected.add(prompt)
                chosen.append(source)
                needed.remove(kind)
                if not needed:
                    return chosen, None
        return [], best

    @staticmethod
    def require_scope(row, focus, tool):
        if row["tool_contracts"].get(tool) != 1:
            raise BusinessError("precondition_failed", "Run has no practice supply capability.")
        if focus.kind != "node":
            raise BusinessError(
                "precondition_failed", "Choose an exact confirmed node before requesting practice."
            )

    @staticmethod
    def require_kind(row, kind):
        required = (
            "prepare_learning_response_composition" if kind == "response"
            else "prepare_learning_program_composition"
            if kind in {
                "sql_query", "python_project", "project_stdio", "web_project", "http_project",
            }
            else "prepare_learning_practice_composition"
        )
        if row["tool_contracts"].get(required) != 1:
            raise BusinessError(
                "precondition_failed", "This Run cannot present that practice kind."
            )

    @staticmethod
    def request_in(
        connection, actor, conversation, row, focus, args,
        *, tool="request_learning_practice_supply", course_model=None,
    ):
        PracticeSupply.require_scope(row, focus, tool)
        PracticeSupply.require_kind(row, args.kind)
        # Serialize selection and registration for distinct tool commands on the same plan.
        plan = Plans(connection).get(actor, focus.plan_id, lock=True)
        if plan.goal_id != conversation.goal_id:
            raise BusinessError("not_found", "Practice request is outside this conversation.")
        if not plan.active or plan.active.revision != focus.expected_plan_revision:
            raise BusinessError("stale_version", "Practice supply needs the exact confirmed plan.")
        node = next((n for n in plan.active.document.nodes if n.key == focus.node_key), None)
        if not node:
            raise BusinessError("source_not_current", "The requested node is not in the plan.")
        data = PackRequest(
            expected_plan_revision=focus.expected_plan_revision,
            node_key=focus.node_key,
            kind=args.kind,
            instruction=args.instruction,
            response_formats=getattr(args, "response_formats", None),
            program_environment=getattr(args, "program_environment", None),
            target=args.target,
            automatic=True,
        )
        packs = Packs(connection)
        key = f"teaching-supply:{row['input_ref']}:{args.command_key}"
        pool = PracticePool(connection, actor, plan.id, plan.active.revision, node.key)
        request = {"plan_id": str(plan.id), **data.model_dump(mode="json")}
        if previous := pool.previous(key, request):
            return previous
        material_context = ItemSupply.prepare_material_context(connection, actor, plan, node)
        scope = None
        if not connection.execute(
            "SELECT id FROM item_bank.packs WHERE actor_id=%s AND idempotency_key=%s",
            (actor.id, key),
        ).fetchone():
            Gates(connection).require_no_exam(actor)
            sources, scope = PracticeSupply.select(connection, actor, pool, data, material_context)
            if sources:
                return pool.remember(key, request, {
                    "status": "available", "pack_id": sources[0]["pack_id"], "sources": sources,
                    "message": "List these published practice candidates now, then prepare "
                    "a composition.",
                })
            for pending in pool.pending(
                data, session_digest=row["session_digest"],
                configuration_scope=row["model_configuration_scope"], course_model=course_model,
            ):
                origin = Runs(connection).get(actor.id, pending["origin_run_id"])
                if origin.cancel_requested or origin.status == "cancelled":
                    continue
                ItemSupply.current(connection, actor, pending)
                return pool.remember(key, request, {
                    "status": "accepted", "task_id": str(pending["supply_task_id"]),
                    "pack_id": str(pending["id"]),
                    "message": "This supply task already exists. Finish this turn and read its "
                    "status later. Only published candidates can be delivered.",
                })
        pack, created = packs.request(
            actor, plan.id, key,
            data, Knowledge(connection).current(actor, plan.goal_id, node.source_refs),
            session_digest=row["session_digest"],
            course_model=course_model,
            material_context=material_context, author_scope=scope,
        )
        ItemSupply.current(connection, actor, pack)
        task = SupplyTasks(connection).for_pack(actor, pack["id"])
        if created:
            SupplyTasks(connection).bind_origin(
                actor, task["id"], row["id"], row["model_configuration_scope"]
            )
            ItemSupply.event(connection, actor.id, pack["id"])
        return {
            "status": "accepted", "task_id": str(task["id"]), "pack_id": str(pack["id"]),
            "message": "Registered with the original supply task. It yields to this teaching "
            "turn, then uses author, public-only blind solve, six reviews and publication. "
            "Not a candidate or delivered interaction. Finish this turn; read task status "
            "later and list published candidates in the selecting Run.",
        }

    @staticmethod
    def status_in(
        connection, actor, row, focus, args, *, tool="get_learning_practice_supply",
    ):
        PracticeSupply.require_scope(row, focus, tool)
        tasks = SupplyTasks(connection)
        task = tasks.get(actor, args.task_id)
        if not task:
            raise BusinessError("not_found", "Practice supply task not found.")
        pack = Packs(connection).row(actor, task["head_pack_id"])
        if (pack["plan_id"], pack["plan_revision"], pack["node_key"]) != (
            focus.plan_id, focus.expected_plan_revision, focus.node_key
        ):
            raise BusinessError("not_found", "Practice supply belongs to another teaching scope.")
        PracticeSupply.require_kind(row, pack["kind"])
        reader = ("get_learning_program_supply" if pack["program_environment"] is not None
                  else "get_learning_practice_supply")
        if tool != reader:
            raise BusinessError(
                "precondition_failed",
                f"This task uses {reader}. If just queued, finish this reply; the task "
                "yields to this turn. Do not request it again.",
            )
        ready = pack["status"] == "published" and task["status"] != "cancelled"
        return {
            "status": "completed", "task_id": str(task["id"]), "pack_id": str(pack["id"]),
            "kind": pack["kind"], "supply_status": task["status"], "action": task["action"],
            "reason": task["reason"], "pack_status": pack["status"],
            "revision": pack["revision"], "response_formats": pack["response_formats"],
            **({"program_environment": pack["program_environment"]}
               if pack["program_environment"] else {}),
            "next_action": (
                "List published candidates in this Run, then prepare a checked composition."
                if ready else "Do not loop on status or create duplicate requests. Finish this "
                "turn and use the task panel. Cancellation is final; UNKNOWN never grants resend."
            ),
        }
