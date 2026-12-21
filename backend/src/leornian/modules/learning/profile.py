from collections import defaultdict
from uuid import uuid4

from psycopg.types.json import Jsonb

from leornian.modules.learning.competencies import DEFINITIONS
from leornian.modules.learning.profile_contracts import PriorLearningEvidence
from leornian.shared_kernel.errors import BusinessError


class LearningProfiles:
    def __init__(self, connection, sources_current, failed_checks, covered_checks):
        self.connection = connection
        self.sources_current = sources_current
        self.failed_checks = failed_checks
        self.covered_checks = covered_checks

    def confirmed(self, actor, revision_id, *, editing=False):
        row = self.connection.execute(
            "SELECT r.id,r.plan_id,r.revision,r.document,p.goal_id,p.active_revision "
            "FROM learning.plan_revisions r JOIN learning.plans p ON p.id=r.plan_id "
            "JOIN learning.goals g ON g.id=p.goal_id AND g.actor_id=p.actor_id "
            "JOIN learning.plan_confirmations c ON c.plan_id=r.plan_id AND c.revision=r.revision "
            "WHERE r.id=%s AND p.actor_id=%s AND g.deleted_at IS NULL "
            + ("FOR UPDATE OF p FOR SHARE OF g" if editing else ""),
            (revision_id, actor.id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "Confirmed course revision not found.")
        if editing and row["revision"] != row["active_revision"]:
            raise BusinessError("stale_version", "The active course revision has changed.")
        return row

    def history(self, actor, course):
        records = defaultdict(list)
        for row in self.connection.execute(
            "SELECT id,node_key,version,help_policy,reflection,recorded_at,"
            "disputed_prior,use_prior "
            "FROM learning.node_profile_revisions "
            "WHERE actor_id=%s AND plan_id=%s AND plan_revision=%s ORDER BY node_key,version",
            (actor.id, course["plan_id"], course["revision"]),
        ):
            records[row["node_key"]].append(row)
        return records

    def update(self, actor, course, node_key, data):
        # The plan lock acquired by confirmed() also serializes first writes and confirmation.
        node = next((n for n in course["document"]["nodes"] if n["key"] == node_key), None)
        if not node:
            raise BusinessError("not_found", "Course node not found.")
        scope = (actor.id, course["plan_id"], course["revision"], node_key)
        previous = self.connection.execute(
            "SELECT version,help_policy,reflection,disputed_prior,use_prior "
            "FROM learning.node_profile_revisions "
            "WHERE actor_id=%s AND plan_id=%s AND plan_revision=%s AND node_key=%s "
            "ORDER BY version DESC LIMIT 1", scope,
        ).fetchone() or {
            "version": 0, "help_policy": "adaptive", "reflection": None,
            "use_prior": True, "disputed_prior": [],
        }
        use_prior = previous["use_prior"] if data.use_prior is None else data.use_prior
        disputed = previous["disputed_prior"]
        if data.disputed_prior is not None:
            disputed = sorted(set(data.disputed_prior))
            candidates = self.prior_evidence(
                actor, course["id"], course["document"].get("curriculum"), [node],
            ).get(node_key, [])
            if set(disputed) - {item.receipt_id for item in candidates}:
                raise BusinessError("stale_version", "请重新核对当前节点可用的历史证据。")
        reflection = data.reflection.model_dump(mode="json") if data.reflection else None
        version = previous["version"]
        unchanged = (data.help_policy == previous["help_policy"]
                     and use_prior == previous["use_prior"]
                     and disputed == previous["disputed_prior"]
                     and reflection == previous["reflection"])
        if unchanged and data.expected_version in (version, version - 1):
            return
        if data.expected_version != version:
            raise BusinessError("stale_version", "Refresh the learner's latest agreement.")
        self.connection.execute(
            "INSERT INTO learning.node_profile_revisions"
            "(id,actor_id,plan_id,plan_revision,node_key,version,help_policy,reflection,"
            "disputed_prior,use_prior) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (uuid4(), *scope, version + 1, data.help_policy,
             Jsonb(reflection) if reflection else None, disputed, use_prior),
        )

    def teaching_preferences(self, actor, plan_id, plan_revision, node_key):
        """Pass matching prior checks. Saved help choices and reflections are historical."""
        current = self.connection.execute(
            "SELECT r.id,r.document->'curriculum' AS curriculum,n.node,"
            "h.use_prior "
            "FROM learning.plans p JOIN learning.goals g ON g.id=p.goal_id "
            "AND g.actor_id=p.actor_id AND g.deleted_at IS NULL "
            "JOIN learning.plan_revisions r ON r.plan_id=p.id AND r.revision=p.active_revision "
            "CROSS JOIN LATERAL jsonb_array_elements(r.document->'nodes') AS n(node) "
            "LEFT JOIN LATERAL (SELECT use_prior "
            "FROM learning.node_profile_revisions "
            "WHERE actor_id=p.actor_id AND plan_id=p.id AND plan_revision=r.revision "
            "AND node_key=n.node->>'key' ORDER BY version DESC LIMIT 1) h ON true "
            "WHERE p.id=%s AND p.actor_id=%s AND r.revision=%s AND n.node->>'key'=%s",
            (plan_id, actor.id, plan_revision, node_key),
        ).fetchone()
        if not current or current["use_prior"] is False:
            return {}
        preferences = {}
        prior = self.prior_evidence(
            actor, current["id"], current["curriculum"], [current["node"]],
        ).get(node_key)
        if prior:
            disputed = self._disputed_prior(actor)
            preferences["prior_evidence"] = [
                item.model_dump(include={"competency", "dimension", "status"})
                for item in prior if item.receipt_id not in disputed
            ]
            if not preferences["prior_evidence"]:
                return {}
        return preferences

    def _checks(self, actor, revision_id):
        failures = self.failed_checks(actor)
        fields = ("plan_id", "plan_revision", "node_key", "id", "completed_at", "dimension")
        columns = [[failure[key] for failure in failures] for key in fields]
        rows = self.connection.execute(
            "WITH checks AS ("
            " SELECT plan_id,plan_revision,node_key,evidence_gate_id AS receipt,completed_at,"
            " 'concept' AS dimension,true AS passed FROM learning.node_progress WHERE actor_id=%s"
            " UNION ALL SELECT plan_id,plan_revision,node_key,gate_id,completed_at,'execution',true"
            " FROM learning.execution_evidence WHERE actor_id=%s "
            " UNION ALL SELECT *,false FROM unnest(%s::uuid[],%s::integer[],%s::text[],"
            "%s::uuid[],%s::timestamptz[],%s::text[])"
            ") SELECT e.*,p.goal_id,r.document->>'title' AS course,"
            "r.document->'curriculum' AS curriculum,n.node,"
            "(rc.id IS NULL OR rc.next_due_at<=now() OR rc.last_rating='again' "
            "OR rc.status='paused') AS due "
            "FROM checks e JOIN learning.plans p ON p.id=e.plan_id AND p.actor_id=%s "
            "JOIN learning.goals g ON g.id=p.goal_id AND g.deleted_at IS NULL "
            "JOIN learning.plan_revisions r ON r.plan_id=p.id AND r.revision=e.plan_revision "
            "JOIN learning.plan_confirmations c ON c.plan_id=p.id AND c.revision=r.revision "
            "CROSS JOIN LATERAL jsonb_array_elements(r.document->'nodes') AS n(node) "
            "LEFT JOIN learning.review_cards rc ON rc.actor_id=p.actor_id "
            "AND rc.source_receipt=e.receipt "
            "WHERE (r.id IS DISTINCT FROM %s OR NOT e.passed) "
            "AND n.node->>'key'=e.node_key AND n.node ? 'competencies' "
            "ORDER BY e.completed_at DESC,e.receipt",
            (actor.id, actor.id, *columns, actor.id, revision_id),
        )
        rows = rows.fetchall()
        receipts = [
            row["receipt"] for row in rows
            if any((item.get("task") or {}).get("verification")
                   for item in row["node"]["competencies"])
        ]
        coverage = self.covered_checks(actor, receipts) if receipts else {}
        return rows, coverage

    def _disputed_prior(self, actor):
        """Keep disputed receipts visible to the learner but out of later model requests."""
        return {
            row["receipt"] for row in self.connection.execute(
                "SELECT unnest(disputed_prior) AS receipt FROM ("
                "SELECT DISTINCT ON (p.plan_id,p.plan_revision,p.node_key) p.disputed_prior "
                "FROM learning.node_profile_revisions p JOIN learning.plans l ON l.id=p.plan_id "
                "JOIN learning.goals g ON g.id=l.goal_id AND g.deleted_at IS NULL "
                "WHERE p.actor_id=%s ORDER BY p.plan_id,p.plan_revision,p.node_key,p.version DESC"
                ") AS current_profiles", (actor.id,),
            )
        }

    def planning_evidence(self, actor, names):
        """Before the rubric is agreed, expose only explicitly relevant catalog references."""
        if not names:
            return []
        rows, coverage = self._checks(actor, None)
        if not rows:
            return []
        disputed = self._disputed_prior(actor)
        selected = {}
        for row in rows:
            node = row["node"]
            for skill in node["competencies"]:
                identity = skill.get("definition_id")
                if identity not in names or identity in selected:
                    continue
                version = skill.get("definition_version")
                if (identity, version) not in DEFINITIONS:
                    continue
                if skill["name"] not in coverage.get(row["receipt"], ()):
                    continue
                if (row["receipt"] in disputed
                        or not self.sources_current(actor, row["goal_id"], node)):
                    selected[identity] = None
                    continue
                selected[identity] = {
                    "definition_id": identity, "version": version, "dimension": row["dimension"],
                    "status": "needs_recheck" if row["due"] or not row["passed"] else "prior_pass",
                    "receipt": str(row["receipt"]),
                }
        return [item for item in selected.values() if item][:6]

    def prior_evidence(self, actor, revision_id, curriculum, nodes):
        """Match the current rubric, never copy a grade or an old course's private content."""
        targets = defaultdict(list)
        for node in nodes:
            for skill in node.get("competencies", []):
                identity = skill.get("definition_id")
                if not identity:
                    targets[("name", skill["name"])].append((node, skill))
                    continue
                definition = DEFINITIONS.get((identity, skill["definition_version"]))
                if definition:
                    for key in (identity, *definition.related):
                        targets[("id", key)].append((node, skill))
        if not targets:
            return {}
        rows, coverage = self._checks(actor, revision_id)
        matches = defaultdict(dict)
        conflicts = set()
        for row in rows:
            old = row["node"]
            candidates = [
                (previous, node, skill)
                for previous in old["competencies"]
                for node, skill in targets.get(
                    ("id", previous["definition_id"]) if previous.get("definition_id")
                    else ("name", previous["name"]), ()
                )
                if (skill["name"], row["dimension"]) not in matches[node["key"]]
            ]
            if not candidates:
                continue
            if not self.sources_current(actor, row["goal_id"], old):
                continue
            for previous, node, skill in candidates:
                key = (skill["name"], row["dimension"])
                target = (node["key"], *key)
                verification = (previous.get("task") or {}).get("verification")
                if verification and previous["name"] not in coverage.get(row["receipt"], ()):
                    continue
                if not row["passed"]:
                    if previous.get("definition_id") == skill.get("definition_id"):
                        conflicts.add(target)
                    continue
                if key in matches[node["key"]]:
                    continue
                reason = _recheck_reason(curriculum, node, skill, row, previous)
                if target in conflicts:
                    reason = "后续独立检验出现相反结果"
                label = "概念" if row["dimension"] == "concept" else "执行"
                detail = f"{reason}，需要在当前条件下复核" if reason else "可先尝试应用"
                matches[node["key"]][key] = PriorLearningEvidence(
                    course=row["course"], revision=row["plan_revision"], node=old["title"],
                    competency=skill["name"], dimension=row["dimension"],
                    status="needs_recheck" if reason else "prior_gate_pass",
                    detail=f"曾通过相关节点的{label}考核，{detail}。",
                    occurred_at=row["completed_at"], receipt_id=row["receipt"],
                )
        return {key: list(values.values()) for key, values in matches.items()}


def _recheck_reason(curriculum, node, skill, row, previous):
    prior, old = row["curriculum"], row["node"]
    current = curriculum["learning_design"]
    earlier = prior["learning_design"]
    if skill.get("definition_id") != previous.get("definition_id"):
        return "两项能力有迁移联系，关键判断不同"
    if skill.get("definition_version") != previous.get("definition_version"):
        return "能力定义版本有变化"
    if (current["framework"] != earlier["framework"]
            or (node.get("framework") or current["framework"])
            != (old.get("framework") or earlier["framework"])
            or set(current.get("supporting_frameworks", []))
            != set(earlier.get("supporting_frameworks", []))):
        return "学科框架有变化"
    if curriculum.get("technologies", []) != prior.get("technologies", []):
        return "技术或版本有变化"
    if row["due"]:
        return "复习证据已到期或仍需补充"
    if len(old["competencies"]) != 1 and not (previous.get("task") or {}).get("verification"):
        return "原考核涉及多项能力"
    if ((node.get("source_refs") or skill.get("definition_id"))
            and node.get("source_refs", []) != old.get("source_refs", [])
            or node.get("material_citations", []) != old.get("material_citations", [])
            or node.get("curriculum_chapters", []) != old.get("curriculum_chapters", [])
            or curriculum.get("texts", []) != prior.get("texts", [])):
        return "教材或引用范围有变化"
    if (current["mode"] != earlier["mode"] or previous["depth"] < skill["depth"]
            or previous["evidence"] != skill["evidence"]
            or previous.get("task") != skill.get("task")
            or previous["responsibility"] != skill["responsibility"]):
        return "取证条件或目标要求有变化"
    return None
