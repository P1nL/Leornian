from collections import defaultdict

from leornian.agent_runtime.repository import Runs
from leornian.bootstrap.material_consumers import read_citations_in
from leornian.bootstrap.portfolio_runs import PortfolioRuns
from leornian.modules.assessment.evidence import AssessmentEvidence
from leornian.modules.assessment.portfolio import PortfolioReviews
from leornian.modules.execution.work_operations import WorkOperations
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.item_bank.evidence_context import EvidenceContext
from leornian.modules.knowledge.application import Knowledge
from leornian.modules.knowledge.contracts import SourceRef
from leornian.modules.learning.evidence import project_evidence
from leornian.modules.learning.material_contracts import MaterialCitation
from leornian.modules.learning.planning import Plans
from leornian.modules.learning.portfolio import PortfolioService
from leornian.modules.learning.profile import LearningProfiles
from leornian.modules.learning.profile_contracts import LearningProfile
from leornian.modules.learning.profile_evidence import project_node_profile
from leornian.modules.learning.progress import Progress
from leornian.modules.learning.target_results import course_acceptance
from leornian.modules.tutor.deliveries import Deliveries
from leornian.modules.tutor.infrastructure import PgTutorStore
from leornian.shared_kernel.errors import BusinessError


def profiles_in(connection):
    def sources_current(actor, goal_id, node):
        try:
            Knowledge(connection).current(
                actor, goal_id, [SourceRef(**ref) for ref in node.get("source_refs", [])],
            )
            read_citations_in(
                connection, actor, goal_id,
                [MaterialCitation(**item) for item in node.get("material_citations", [])],
            )
        except BusinessError as error:
            if error.code not in {"not_found", "source_not_current", "stale_version",
                                  "precondition_failed"}:
                raise
            return False
        return True

    assessment = AssessmentEvidence(connection, EvidenceContext(connection))
    return LearningProfiles(
        connection, sources_current, assessment.failed_checks, assessment.covered_checks,
    )


def portfolio_suggestion(connection, actor, focus, prerequisites=()):
    versions = PortfolioService(connection).contributions(
        actor, focus.plan_id, focus.expected_plan_revision,
    )
    current = {}
    for version in versions:
        current.setdefault(version["work_id"], version)
    candidates = [
        v for v in current.values()
        if v["active"] and (v["node_key"] == focus.node_key or v["node_key"] in prerequisites)
    ]
    if candidates:
        latest = min(candidates, key=lambda v: v["node_key"] != focus.node_key)
        advice = PortfolioReviews(connection).last_suggestion(actor, latest["id"])
        if advice:
            return {"version": latest["version"], "next_step": advice}
    return None


class LearningEvidenceWorkflow:
    def __init__(self, database):
        self.database = database

    def courses(self, token):
        with self.database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            courses = Progress(connection).courses(actor)
            activity = PgTutorStore(connection).study_progress(actor)
            for course in courses:
                if course["confirmed"]:
                    scope = (str(course["plan_id"]), str(course["revision"]))
                    course["nodes"] = [
                        node.model_copy(update={"study_status": activity.get((*scope, node.key))})
                        for node in course["nodes"]
                    ]
            return courses

    def get(self, token, plan_id=None, node_key=None):
        with self.database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            if plan_id:
                Plans(connection).get(actor, plan_id)
            evidence = AssessmentEvidence(connection, EvidenceContext(connection)).list(actor)
            if plan_id:
                evidence = [fact for fact in evidence if fact.plan_id == plan_id]
            if node_key:
                evidence = [fact for fact in evidence if fact.node_key == node_key]
            return project_evidence(evidence)

    def profile(self, token, revision_id):
        with self.database.transaction() as connection:
            # Live permissions require shared row locks on the source versions.
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            profiles = profiles_in(connection)
            course = profiles.confirmed(actor, revision_id)
            return self._project(connection, actor, profiles, course)

    def update_node(self, token, revision_id, node_key, data):
        with self.database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            profiles = profiles_in(connection)
            course = profiles.confirmed(actor, revision_id, editing=True)
            profiles.update(actor, course, node_key, data)
            return self._project(connection, actor, profiles, course, node_key).nodes[0]

    @staticmethod
    def _project(connection, actor, profiles, course, node_key=None):
        document = course["document"]
        scope = (actor, course["plan_id"], course["revision"])
        nodes = [n for n in document["nodes"] if node_key is None or node_key == n["key"]]
        history = profiles.history(actor, course)
        prior = profiles.prior_evidence(actor, course["id"], document.get("curriculum"), nodes)
        conversation, activity = PgTutorStore(connection).course_activity(
            actor, course["goal_id"], course["plan_id"], course["revision"],
        )
        teaching = defaultdict(list)
        if activity:
            runs = Runs(connection).turn_run_ids(actor.id, conversation)
            reports = Deliveries(connection).reported_help(
                actor, [runs[r["receipt_id"]] for r in activity if r["receipt_id"] in runs],
            )
            for row in activity:
                if row["kind"] == "turn":
                    row.update(reports.get(runs.get(row["receipt_id"]), {}))
                teaching[row["node_key"]].append(row)
        assessment = AssessmentEvidence(connection, EvidenceContext(connection))
        results = defaultdict(list)
        for receipt in assessment.course_activity(*scope):
            results[receipt["node_key"]].append(receipt)
        portfolio = PortfolioService(connection)
        versions = portfolio.contributions(*scope)
        decisions = defaultdict(list)
        for decision in portfolio.edit_decisions(*scope):
            decisions[decision["node_key"]].append(decision)
        local = defaultdict(list)
        links = portfolio.active_local_links(*scope)
        if links:
            for row in WorkOperations(connection, actor.id).course_activity(
                course["plan_id"], course["revision"],
            ):
                if (row["work_id"], row["node_key"]) in links:
                    local[row["node_key"]].append(row)
        PortfolioRuns.evidence_in(connection, actor, versions)
        contributions = defaultdict(list)
        evaluations = defaultdict(list)
        for review in PortfolioReviews(connection).results(actor, [v["id"] for v in versions]):
            evaluations[review["version_id"]].append(review)
        for version in versions:
            contributions[version["node_key"]].append((version, evaluations[version["id"]]))
        return LearningProfile(
            revision_id=course["id"], plan_id=course["plan_id"], revision=course["revision"],
            acceptance=course_acceptance(document, results, versions, evaluations),
            nodes=[
                project_node_profile(
                    key, history[key], teaching[key], results[key], prior.get(key, []),
                    contributions[key], decisions[key], local[key],
                )
                for key in (node["key"] for node in nodes)
            ],
        )
