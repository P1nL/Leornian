"""Resolve the learner, confirmed revision and live source permissions together."""

from uuid import UUID

from leornian.bootstrap.handbook_evidence import teaching_evidence
from leornian.bootstrap.learning_evidence import portfolio_suggestion, profiles_in
from leornian.modules.assessment.evidence import AssessmentEvidence
from leornian.modules.assessment.portfolio import PortfolioReviews
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.item_bank.evidence_context import EvidenceContext
from leornian.modules.learning.planning import Plans
from leornian.modules.learning.portfolio import PortfolioService
from leornian.modules.tutor.handbook import Handbooks, contains_quote
from leornian.modules.tutor.handbook_contracts import HandbookEntry, HandbookSource, TutorHandbook
from leornian.shared_kernel.errors import BusinessError


def confirmed_course(connection, actor, plan_id, *, editing=False):
    plan = Plans(connection).get(actor, plan_id)
    if not plan.active:
        raise BusinessError("not_found", "请先确认学习路线。")
    return profiles_in(connection).confirmed(actor, plan.active.id, editing=editing)


def observe_in(connection, actor, session_digest, *, plan_id, revision, node_key, kind, ref):
    """Publish a reference in the source transaction. No model work on this path."""
    try:
        course = confirmed_course(connection, actor, plan_id, editing=True)
    except BusinessError as error:
        if error.code in {"not_found", "stale_version"}:
            return
        raise
    if course["revision"] != revision or not any(
        node["key"] == node_key for node in course["document"]["nodes"]
    ):
        return
    Handbooks(connection, actor, course).observe(session_digest, kind, ref, node_key)


class CourseMemory:
    @staticmethod
    def planning_checks(connection, actor, text):
        from leornian.modules.learning.contracts import competency_catalog

        names = {
            definition.id for definition in competency_catalog()
            if definition.id in text or definition.title in text
        }
        return profiles_in(connection).planning_evidence(actor, names)

    @staticmethod
    def require_planning_checks(connection, actor, frozen):
        names = {item["definition_id"] for item in frozen}
        current = profiles_in(connection).planning_evidence(actor, names)
        if any(item not in current for item in frozen):
            raise BusinessError("source_not_current", "规划使用的历史证据已变更，请重新核对。")

    def __init__(self, connection, actor, course):
        self.db, self.actor, self.course = connection, actor, course
        self.book = Handbooks(connection, actor, course)
        self.nodes = {node["key"]: node for node in course["document"]["nodes"]}
        self._resolved = {}

    @classmethod
    def for_focus(cls, connection, actor, focus):
        course = confirmed_course(connection, actor, focus.plan_id)
        if course["revision"] != focus.expected_plan_revision:
            raise BusinessError("stale_version", "请重新打开当前路线。")
        return cls(connection, actor, course)

    def node_preferences(self, focus):
        """Keep cross-course checks, submitted work and this route's strategies distinct."""
        preferences = profiles_in(self.db).teaching_preferences(
            self.actor, focus.plan_id, focus.expected_plan_revision, focus.node_key,
        )
        if suggestion := self.work_suggestion(focus):
            preferences["portfolio_review"] = suggestion
        if handbook := self.teaching_context(focus.node_key):
            preferences["handbook"] = handbook
        return preferences

    def work_suggestion(self, focus):
        prerequisites = self.nodes[focus.node_key].get("prerequisite_keys", [])
        return portfolio_suggestion(self.db, self.actor, focus, prerequisites)

    def require_prior(self, focus, frozen):
        live = profiles_in(self.db).teaching_preferences(
            self.actor, focus.plan_id, focus.expected_plan_revision, focus.node_key,
        )
        if any(item not in live.get("prior_evidence", []) for item in frozen):
            raise BusinessError("source_not_current", "当前节点的历史证据已变更，请重新核对。")

    def _evidence(self, signal):
        node = self.nodes.get(signal["node_key"])
        if not node:
            return None
        scope = self.actor, self.course["plan_id"], self.course["revision"]
        kind, ref = signal["kind"], signal["ref"]
        if kind in {"teaching", "feedback", "finish"}:
            return teaching_evidence(
                self.db, self.actor, plan_id=self.course["plan_id"],
                revision=self.course["revision"], node_key=node["key"], kind=kind, ref=ref,
            )
        if not profiles_in(self.db).sources_current(self.actor, self.course["goal_id"], node):
            return None
        if kind == "portfolio":
            versions = PortfolioService(self.db).contributions(*scope, latest_only=True)
            if not versions or versions[0]["node_key"] != node["key"]:
                return None
            latest = versions[0]
            result = PortfolioReviews(self.db).review_feedback(self.actor, ref, latest["id"])
            if result:
                return {
                    "detail": f"作品第 {latest['version']} 版 · {result['suggestion'][:120]}",
                    "outcome": result["status"], "suggestion": result["suggestion"][:400],
                }
        elif kind == "assessment":
            records = AssessmentEvidence(self.db, EvidenceContext(self.db)).course_activity(*scope)
            for receipt in records:
                if (receipt["receipt_id"] == ref and receipt["node_key"] == node["key"]
                        and receipt.get("outcome") in {"passed", "not_passed"}):
                    outcome = "通过" if receipt["outcome"] == "passed" else "需要复核"
                    return {
                        "detail": f"{node['title']} · {outcome}",
                        "dimension": receipt["dimension"], "outcome": receipt["outcome"],
                        "independent": receipt["independent"],
                    }
        return None

    def resolve(self, signals):
        valid = []
        for signal in signals:
            key = signal["id"]
            if key not in self._resolved:
                self._resolved[key] = self._evidence(signal)
            if self._resolved[key]:
                valid.append({**signal, "evidence": self._resolved[key]})
        return valid

    def visible(self, *, nodes=None, entries=None):
        candidates = [
            entry for entry in (self.book.entries if entries is None else entries)
            if not entry.get("removed")
            and (nodes is None or entry["node_key"] is None or entry["node_key"] in nodes)
        ]
        rows = self.resolve(self.book.visible_signals(candidates))
        signals = {str(row["id"]): row for row in rows}
        visible = {}
        for entry in candidates:
            sources = self._entry_sources(entry, signals)
            if sources:
                visible[entry["id"]] = HandbookEntry(
                    **{k: v for k, v in entry.items() if k not in {"signal_ids", "quotes"}},
                    sources=sources,
                )
        return visible

    @staticmethod
    def _entry_sources(entry, signals):
        sources = []
        for ref in entry["signal_ids"]:
            row = signals.get(ref)
            quotes = entry.get("quotes", {}).get(ref, [])
            if not row or any(not contains_quote(row["evidence"], quote) for quote in quotes):
                return None
            detail = row["evidence"]["detail"]
            if quotes:
                detail += "\n" + "、".join(f"「{quote}」" for quote in quotes)
            sources.append(HandbookSource(
                kind=row["kind"], node_key=row["node_key"], ref=row["ref"], detail=detail,
            ))
        return sources

    def view(self):
        job = self.book.latest_job()
        return TutorHandbook(
            plan_id=self.course["plan_id"], revision_id=self.course["id"],
            revision=self.course["revision"], version=self.book.version,
            enabled=self.book.enabled, entries=list(self.visible().values()),
            status=job["state"] if job else "idle", error_code=job["error_code"] if job else None,
            updated_at=self.book.updated_at,
        )

    def teaching_context(self, node_key):
        node = self.nodes.get(node_key)
        if not node or not self.book.entries:
            return None
        relevant = {node_key, *node.get("prerequisite_keys", [])}
        entries = self.visible(nodes=relevant)
        suggestions = [
            item.model_dump(mode="json", include={"id", "node_key", "kind", "origin", "text"})
            for item in entries.values()
            if item.node_key in {None, node_key} or item.kind == "follow_up"
        ]
        if suggestions:
            suggestions.sort(key=lambda item: item["node_key"] not in {None, node_key})
            return {"version": self.book.version, "entries": suggestions[:7]}
        return None

    def require_frozen(self, frozen):
        """A later background update can coexist with a turn already in progress."""
        expected = {item["id"]: item for item in frozen["entries"]}
        original = self.book.snapshot_entries(frozen["version"])
        selected = [item for item in original if item["id"] in expected]
        valid = self.visible(entries=selected)
        for item in self.book.entries:
            if item["id"] in expected and item["origin"] == "learner" and (
                item.get("removed") or item["text"] != expected[item["id"]]["text"]
            ):
                raise BusinessError("stale_version", "学员已更正导师手册。")
        if any(
            key not in valid or valid[key].text != item["text"] for key, item in expected.items()
        ):
            raise BusinessError("source_not_current", "导师手册所依据的记录已不可用。")


class HandbookWorkflow:
    def __init__(self, database):
        self.database = database

    def get(self, token, plan_id):
        with self.database.transaction() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            actor = Identity(PgIdentityStore(db)).authenticate(token)
            return CourseMemory(db, actor, confirmed_course(db, actor, plan_id)).view()

    def change(self, token, plan_id, key: UUID, data):
        with self.database.transaction() as db:
            actor = Identity(PgIdentityStore(db, serialize_actor=True)).authenticate(token)
            course = confirmed_course(db, actor, plan_id, editing=True)
            memory = CourseMemory(db, actor, course)
            memory.book.edit(key, data, memory.visible())
            return memory.view()
