"""Learner feedback and review decisions for immutable, actually delivered questions."""

from uuid import uuid4

from leornian.modules.item_bank.authorship import indexed
from leornian.modules.item_bank.generation_contracts import QuestionQuality
from leornian.shared_kernel.errors import BusinessError

DEFECTS = ("incorrect", "ambiguous", "out_of_scope")


def needs_review(category, signals):
    if category in DEFECTS:
        return True
    if category != "too_hard":
        return False
    return (
        signals["first_independent_correct"] is False
        and signals["outcomes"].count("not_passed") >= 2
        and bool(signals["hint_levels"])
        and "passed" not in signals["outcomes"]
        and not any(signals["independent_transfer"])
    )


class ItemQuality:
    def __init__(self, connection):
        self.connection = connection

    def exposed(self, actor, pack_id):
        return [row["slot"] for row in self.connection.execute(
            "SELECT DISTINCT slot FROM item_bank.exposure_facts "
            "WHERE actor_id=%s AND pack_id=%s AND kind='question' ORDER BY slot",
            (actor.id, pack_id),
        ).fetchall()]

    def feedback(self, actor, pack, data):
        if pack["status"] != "published" or data.slot not in self.exposed(actor, pack["id"]):
            raise BusinessError("precondition_failed", "Feedback requires a delivered question.")
        self.connection.execute(
            "INSERT INTO item_bank.quality_feedback(id,actor_id,pack_id,slot,category,comment) "
            "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (actor_id,pack_id,slot,category) "
            "DO UPDATE SET comment=excluded.comment WHERE item_bank.quality_feedback.comment "
            "IS DISTINCT FROM excluded.comment",
            (uuid4(), actor.id, pack["id"], data.slot, data.category, data.comment),
        )

    def findings(self, actor, pack_id, evidence):
        reports = self.connection.execute(
            "SELECT slot,category,comment FROM item_bank.quality_feedback WHERE actor_id=%s "
            "AND pack_id=%s AND category=ANY(%s) ORDER BY slot,category",
            (actor.id, pack_id, [*DEFECTS, "too_hard"]),
        ).fetchall()
        result = []
        for report in reports:
            signals = evidence.question_signals(actor, pack_id, report["slot"])
            if needs_review(report["category"], signals):
                result.append({**report, "learning_evidence": signals})
        return result

    def for_question(self, actor, pack, slot, signals):
        feedback = self.connection.execute(
            "SELECT slot,category,comment FROM item_bank.quality_feedback "
            "WHERE actor_id=%s AND pack_id=%s AND slot=%s ORDER BY created_at,id",
            (actor.id, pack["id"], slot),
        ).fetchall()
        versions = self.connection.execute(
            "WITH RECURSIVE history AS (SELECT id,predecessor_id,document FROM item_bank.packs "
            "WHERE actor_id=%s AND id=%s UNION ALL SELECT p.id,p.predecessor_id,p.document "
            "FROM item_bank.packs p JOIN history h ON h.predecessor_id=p.id) "
            "SELECT document FROM history WHERE document IS NOT NULL", (actor.id, pack["id"]),
        ).fetchall()
        questions = [indexed(row["document"]["items"])[slot] for row in versions]
        child = self.connection.execute(
            "SELECT id,document FROM item_bank.packs WHERE actor_id=%s AND predecessor_id=%s "
            "AND document IS NOT NULL", (actor.id, pack["id"]),
        ).fetchone()
        revised = child and indexed(child["document"]["items"])[slot] != questions[0]
        return QuestionQuality(
            slot=slot, feedback=feedback, **signals,
            revision_count=sum(a != b for a, b in zip(questions, questions[1:], strict=False)),
            revised_in=child["id"] if revised else None,
            review_requested=any(needs_review(entry["category"], signals) for entry in feedback),
        )
