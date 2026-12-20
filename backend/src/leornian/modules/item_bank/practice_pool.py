"""Selection and reuse within one learner's published question bank."""

from psycopg.types.json import Jsonb

from leornian.modules.item_bank.authorship import (
    initial_scope,
    instantiate,
    matches_target,
    normalized,
)
from leornian.modules.item_bank.generation_contracts import ContextVariant, ThresholdVariant
from leornian.modules.item_bank.quality import DEFECTS
from leornian.modules.item_bank.supply import Packs
from leornian.modules.item_bank.supply_contracts import SLOTS
from leornian.shared_kernel.errors import BusinessError


def needs_practice(signals):
    """Prefer an unseen application of a difficulty actually observed on this node."""
    if transfers := signals["independent_transfer"]:
        return not transfers[-1]
    if signals["first_independent_correct"] is True:
        return False
    return bool(
        signals["first_independent_correct"] is False
        or signals["hint_levels"] or signals["answer_revealed"]
        or "not_passed" in signals["outcomes"]
    )


class PracticePool:
    def __init__(self, connection, actor, plan_id, revision, node_key):
        self.connection = connection
        self.actor = actor
        self.binding = (actor.id, plan_id, revision, node_key)
        self.packs = Packs(connection)
        self.exposed = self.packs.exposed_prompts(actor)
        self.flagged = {(row["pack_id"], row["slot"]) for row in connection.execute(
            "SELECT f.pack_id,f.slot FROM item_bank.quality_feedback f "
            "JOIN item_bank.packs p ON p.id=f.pack_id WHERE p.actor_id=%s AND p.plan_id=%s "
            "AND p.plan_revision=%s AND p.node_key=%s AND f.category=ANY(%s)",
            (*self.binding, list(DEFECTS)),
        ).fetchall()}

    def prior_skills(self):
        return self.connection.execute(
            "SELECT DISTINCT ON (p.blueprints->e.slot->>'skill',"
            "p.blueprints->e.slot->>'misconception') "
            "p.id,e.slot,p.blueprints->e.slot->>'skill' AS skill,"
            "p.blueprints->e.slot->>'misconception' AS misconception FROM item_bank.packs p "
            "JOIN item_bank.exposures e ON e.pack_id=p.id WHERE p.actor_id=%s AND p.plan_id=%s "
            "AND p.plan_revision=%s AND p.node_key=%s AND p.blueprints ? e.slot "
            "AND e.slot IN ('practice_1','practice_2') ORDER BY p.blueprints->e.slot->>'skill',"
            "p.blueprints->e.slot->>'misconception',e.first_exposed_at DESC,p.id,e.slot",
            self.binding,
        ).fetchall()

    def learning_needs(self, evidence):
        needs = {}
        for prior in self.prior_skills():
            if (prior["id"], prior["slot"]) in self.flagged:
                continue
            signals = evidence.question_signals(self.actor, prior["id"], prior["slot"])
            if needs_practice(signals):
                skill = normalized(prior["skill"])
                needs.setdefault(skill, set()).add(normalized(prior["misconception"] or ""))
        return needs

    @staticmethod
    def priority(design, needs):
        skill = normalized(design.get("skill", ""))
        if skill not in needs:
            return 2
        return 0 if normalized(design.get("misconception", "")) in needs[skill] else 1

    def available(self, pack, item, target):
        return (
            item.slot in SLOTS[:2]
            and (pack["id"], item.slot) not in self.flagged
            and normalized(item.prompt) not in self.exposed.get(pack["kind"], ())
            and matches_target(pack["blueprints"].get(item.slot, {}), item.difficulty, target)
        )

    def previous(self, key, request):
        receipt = self.connection.execute(
            "SELECT request,receipt FROM item_bank.practice_reuse WHERE actor_id=%s "
            "AND command_key=%s", (self.actor.id, key),
        ).fetchone()
        if receipt and receipt["request"] != request:
            raise BusinessError("idempotency_conflict", "The reuse command changed.")
        return receipt["receipt"] if receipt else None

    def remember(self, key, request, receipt):
        self.connection.execute(
            "INSERT INTO item_bank.practice_reuse(actor_id,command_key,request,receipt) "
            "VALUES (%s,%s,%s,%s)", (self.actor.id, key, Jsonb(request), Jsonb(receipt)),
        )
        return receipt

    def pending(self, data, *, session_digest, configuration_scope, course_model):
        """Find an equivalent teaching request under the same authority, including its revisions."""
        formats = data.response_formats.model_dump(mode="json") if data.response_formats else None
        target = data.target.model_dump(mode="json", exclude_none=True) if data.target else None
        environment = data.program_environment
        environment = environment.model_dump(mode="json") if environment else None
        return self.connection.execute(
            "SELECT p.*,t.origin_run_id FROM item_bank.supply_tasks t "
            "JOIN item_bank.packs p ON p.id=t.head_pack_id AND p.actor_id=t.actor_id "
            "WHERE p.actor_id=%s AND p.plan_id=%s AND p.plan_revision=%s AND p.node_key=%s "
            "AND t.origin_run_id IS NOT NULL AND t.status IN ('running','waiting') "
            "AND t.session_digest=%s AND t.model_configuration_scope=%s "
            "AND t.transfer_id IS NULL AND p.gate_feedback_id IS NULL "
            "AND p.transfer_feedback_id IS NULL "
            "AND p.status NOT IN ('cancelled','published') AND p.supply_demand_id IS NULL "
            "AND p.kind=%s AND p.instruction=%s AND p.response_formats IS NOT DISTINCT FROM %s "
            "AND p.practice_target IS NOT DISTINCT FROM %s "
            "AND p.program_environment IS NOT DISTINCT FROM %s "
            "AND p.course_model IS NOT DISTINCT FROM %s ORDER BY t.created_at,t.id",
            (*self.binding, session_digest, configuration_scope, data.kind, data.instruction,
             Jsonb(formats) if formats is not None else None,
             Jsonb(target) if target is not None else None,
             Jsonb(environment) if environment is not None else None,
             Jsonb(course_model) if course_model is not None else None),
        ).fetchall()

    def published(self, data):
        environment = data.program_environment
        environment = environment.model_dump(mode="json") if environment else None
        return self.connection.execute(
            "SELECT p.* FROM item_bank.packs p WHERE actor_id=%s AND plan_id=%s "
            "AND plan_revision=%s AND node_key=%s AND status='published' AND kind=%s "
            "AND program_environment IS NOT DISTINCT FROM %s "
            "AND (%s OR instruction=%s) ORDER BY published_at DESC,id",
            (*self.binding, data.kind, Jsonb(environment) if environment else None,
             bool(data.target), data.instruction),
        ).fetchall()

    def gaps(self, pack, target, formats, reserved):
        """Consider one authorized base. A retained slot never switches its purpose."""
        slots, variants = [], {}
        exposed = self.exposed.get(pack["kind"], set())
        for item in self.packs.document(pack).items:
            slot = item.slot
            design = pack["blueprints"].get(slot, {})
            if (pack["id"], slot) in self.flagged or slot in reserved:
                slots.append(slot)
                continue
            if slot in SLOTS[:2] and (
                not matches_target(design, item.difficulty, target)
                or formats and formats[slot] != item.public().response_type
            ):
                slots.append(slot)
                continue
            if normalized(item.prompt) not in exposed:
                continue
            if slot in SLOTS[:2] and design.get("variant"):
                domain = design["variant"]
                schema = ContextVariant if "labels" in domain else ThresholdVariant
                choice = instantiate(design["template"], schema.model_validate(domain), exposed)
                if choice:
                    variants[slot] = {"item": choice[0], "parameter": choice[1]}
                    continue
            slots.append(slot)
        if (not slots and not variants) or len(slots) == len(SLOTS):
            return None
        return initial_scope(pack["id"], sorted(slots, key=SLOTS.index), variants)
