from leornian.modules.knowledge.materials import Materials
from leornian.modules.knowledge.policy import MaterialPolicies
from leornian.modules.knowledge.retrieval import Retrieval
from leornian.modules.knowledge.retrieval_contracts import MaterialEvidence
from leornian.modules.learning.application import Learning
from leornian.modules.learning.infrastructure import PgGoalStore


class MaterialResearch:
    """Read local evidence for a conversation explicitly attached to a learning goal."""

    def __init__(self, connection):
        self.connection = connection

    def lookup(self, actor, goal_id, query, *, refs=None, limit=5) -> list[MaterialEvidence]:
        Learning(PgGoalStore(self.connection)).get_goal(actor, goal_id)
        materials = Materials(self.connection)
        if refs is None:
            if not query.strip() or limit <= 0:
                return []
            policy = MaterialPolicies(self.connection).read(actor).policy
            retrieval = Retrieval(self.connection)
            builds = retrieval.reference_builds(actor, goal_id)
            hits = retrieval.candidates(
                builds, query[:4000], engine=policy.retriever, limit=min(limit, policy.recall_count)
            )
            refs = [retrieval.evidence(hit).ref for hit in hits]
        blocks = materials.read_refs(actor, goal_id, "reference", refs)
        versions = {
            key: materials.version(actor, *key)
            for key in {(r.document_id, r.document_revision) for r in refs}
        }
        evidence = []
        for block in blocks:
            version = versions[block.ref.document_id, block.ref.document_revision]
            evidence.append(MaterialEvidence(
                ref=block.ref, text=block.text, source_page=block.source_page,
                section_path=block.section_path, title=version.title, source_url=version.source_url,
            ))
        return evidence
