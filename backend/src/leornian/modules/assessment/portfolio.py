from psycopg.types.json import Jsonb

from leornian.modules.assessment.portfolio_contracts import (
    PortfolioCheck,
    PortfolioCriterion,
    PortfolioOpinion,
    PortfolioResult,
)
from leornian.modules.learning.contracts import competency_catalog
from leornian.shared_kernel.errors import BusinessError


def portfolio_rubric(document, node_key, level):
    """Freeze the confirmed criteria before the model sees a submission."""
    curriculum = document.curriculum
    design = curriculum.learning_design if curriculum else None
    framework = design.framework if design else None
    definitions = {(item.id, item.version): item for item in competency_catalog()}
    rubric = []
    if level == "course":
        goal = design.outcome if design else document.summary
        if not design and curriculum and curriculum.project:
            goal = curriculum.project.outcome
        rubric.append(PortfolioCriterion(
            node_key=node_key, competency="课程综合成果", criterion=goal, framework=framework,
        ))
    for node in document.nodes:
        if level == "stage" and node.key != node_key:
            continue
        method = node.framework or framework
        if not node.competencies:
            rubric.append(PortfolioCriterion(
                node_key=node.key, competency=node.title, criterion=node.objective,
                framework=method,
            ))
        for skill in node.competencies:
            if level == "course" and skill.priority == "optional":
                continue
            ref = definitions.get((skill.definition_id, skill.definition_version))
            criterion = skill.evidence
            if skill.task and skill.task.criteria not in criterion:
                criterion = f"{criterion}\n{skill.task.criteria}"
            transfer = skill.task and skill.task.verification == "outcome" and skill.task.transfer
            if transfer:
                criterion += (
                    f"\n新情境：{transfer}\n学员：{skill.task.learner}\nAI：{skill.task.ai}"
                )
            standard = ref.criteria if ref else None
            if (design and design.local_framework
                    and (skill.definition_id or "").startswith("local.")):
                local = design.local_framework
                if local.criteria not in criterion:
                    criterion = f"{criterion}\n{local.name}（本课标准）{local.criteria}"
            rubric.append(PortfolioCriterion(
                node_key=node.key, competency=skill.name, criterion=criterion,
                framework=method, definition_id=skill.definition_id,
                definition_version=skill.definition_version,
                professional_standard=standard,
                depth=skill.depth, responsibility=skill.responsibility,
                transfer=transfer or None, learner=skill.task.learner if transfer else None,
                ai=skill.task.ai if transfer else None,
            ))
    if not rubric:
        raise BusinessError("precondition_failed", "此作品没有可核对的课程标准。")
    return [criterion.model_dump(exclude_none=True) for criterion in rubric]


def evaluate_portfolio(
    rubric, content, opinion: PortfolioOpinion, *, files=None, receipt=None, contribution=None,
    require_run=True,
):
    """Only the submitted version can support a finding about the resulting work."""
    by_index = {item.index: item for item in opinion.checks}
    if len(opinion.checks) != len(rubric) or set(by_index) != set(range(1, len(rubric) + 1)):
        raise ValueError("Each frozen criterion requires one independent finding.")
    checks = []
    invalid_quote = False
    missing_transfer = False
    for index, criterion in enumerate(rubric, start=1):
        finding = by_index[index]
        evidence = finding.evidence.strip()
        verdict = finding.verdict
        feedback = finding.feedback
        source_file, source_line = None, None
        if files and evidence:
            for path, text in files.items():
                if evidence in text:
                    source_file = path
                    source_line = text.count("\n", 0, text.index(evidence)) + 1
                    break
        if (evidence and source_file is None and (files or evidence not in content)) or (
            verdict == "met" and not evidence
        ):
            invalid_quote = True
            verdict, evidence = "unverified", ""
            feedback = "本版正文中无法核对评阅所引的依据，请补充可定位的作品内容。"
        if (verdict == "met" and criterion.get("transfer")
                and criterion["responsibility"] in {"collaborate", "supervise"}):
            quotes = {
                "decisions": finding.decision_evidence.strip(),
                "verification": finding.verification_evidence.strip(),
                "assistance_details": finding.ai_evidence.strip(),
            }
            if (not contribution or contribution.assistance != "ai_assisted" or
                    any(not quote or quote not in getattr(contribution, field)
                        for field, quote in quotes.items())):
                verdict = "unverified"
                feedback = "请在本版作品中说明新情境下的关键决定、实际核验和 AI 分工。"
                missing_transfer = True
        checks.append(PortfolioCheck(
            node_key=criterion["node_key"], competency=criterion["competency"],
            criterion=criterion["criterion"], verdict=verdict, evidence=evidence,
            feedback=feedback, source_file=source_file, source_line=source_line,
        ))
    if files and require_run:
        observed = receipt or {}
        if observed.get("status") == "failed" or observed.get("verified") is False:
            verdict, feedback = "revise", "本版编译、运行或输出核对失败，请先复现并修正。"
        elif observed.get("status") == "completed" and observed.get("verified") is True:
            verdict, feedback = "met", "本版在授权环境中运行成功，输出与所给预期完全匹配。"
        else:
            verdict, feedback = "unverified", "请运行本版工程并提供可核对的预期输出。"
        checks.append(PortfolioCheck(
            node_key=rubric[0]["node_key"], competency="工程运行验证",
            criterion="使用本版源码和指定输入复现预期输出", verdict=verdict,
            evidence=observed.get("command_id", ""), feedback=feedback,
        ))
    verdicts = {item.verdict for item in checks}
    status = "accepted"
    if "revise" in verdicts:
        status = "revision_needed"
    elif "unverified" in verdicts:
        status = "insufficient_evidence"
    summary, next_step = opinion.summary, opinion.next_step
    if files and require_run and checks[-1].verdict != "met":
        summary = "本版工程还缺少通过的运行验证。"
        next_step = checks[-1].feedback
    if invalid_quote:
        summary = "部分评阅依据无法在本版正文中核对，请查看各项结论。"
        next_step = "先核对缺少依据的条目，再根据对应标准补充作品或修订内容。"
    elif missing_transfer:
        summary = "本版作品的新情境协作证据待核对。"
        next_step = "请对照作品补充你作出的决定、实际验证和 AI 承担的工作。"
    return PortfolioResult(status=status, summary=summary, next_step=next_step, checks=checks)


class PortfolioReviews:
    def __init__(self, connection):
        self.connection = connection

    def for_run(self, actor, run_id):
        return self.connection.execute(
            "SELECT * FROM assessment.portfolio_reviews WHERE actor_id=%s AND run_id=%s",
            (actor.id, run_id),
        ).fetchone()

    def latest(self, actor, version_id, level):
        return self.connection.execute(
            "SELECT * FROM assessment.portfolio_reviews "
            "WHERE actor_id=%s AND version_id=%s AND level=%s "
            "ORDER BY created_at DESC,id DESC LIMIT 1", (actor.id, version_id, level),
        ).fetchone()

    def replay(self, actor, key, version_id, level):
        row = self.connection.execute(
            "SELECT r.* FROM assessment.portfolio_review_requests c "
            "JOIN assessment.portfolio_reviews r ON r.id=c.review_id AND r.actor_id=c.actor_id "
            "WHERE c.actor_id=%s AND c.request_key=%s", (actor.id, key),
        ).fetchone()
        if row and (row["version_id"], row["level"]) != (version_id, level):
            raise BusinessError("idempotency_conflict", "此评阅请求已绑定其他作品或范围。")
        return row

    def remember(self, actor, key, review_id):
        self.connection.execute(
            "INSERT INTO assessment.portfolio_review_requests(actor_id,request_key,review_id) "
            "VALUES (%s,%s,%s)", (actor.id, key, review_id),
        )

    def create(self, actor, review_id, version_id, level, run_id, rubric, model, receipt=None):
        return self.connection.execute(
            "INSERT INTO assessment.portfolio_reviews "
            "(id,actor_id,version_id,level,run_id,rubric,course_model,execution_receipt) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (review_id, actor.id, version_id, level, run_id, Jsonb(rubric),
             Jsonb(model) if model else None, Jsonb(receipt) if receipt else None),
        ).fetchone()

    def record(self, review, content, opinion, *, files=None, contribution=None, require_run=True):
        result = evaluate_portfolio(
            review["rubric"], content, opinion, files=files,
            receipt=review.get("execution_receipt"),
            contribution=contribution, require_run=require_run,
        )
        self.connection.execute(
            "UPDATE assessment.portfolio_reviews SET result=%s,completed_at=now() "
            "WHERE id=%s AND result IS NULL",
            (Jsonb(result.model_dump(mode="json")), review["id"]),
        )
        return result

    def results(self, actor, version_ids):
        if not version_ids:
            return []
        return self.connection.execute(
            "SELECT id,version_id,level,completed_at,result->>'status' AS status,rubric,result "
            "FROM assessment.portfolio_reviews WHERE actor_id=%s AND version_id=ANY(%s) "
            "AND result IS NOT NULL ORDER BY completed_at,id", (actor.id, version_ids),
        ).fetchall()

    def last_suggestion(self, actor, version_id):
        row = self.connection.execute(
            "SELECT result->>'next_step' AS suggestion FROM assessment.portfolio_reviews "
            "WHERE actor_id=%s AND version_id=%s AND result IS NOT NULL "
            "ORDER BY completed_at DESC,id DESC LIMIT 1", (actor.id, version_id),
        ).fetchone()
        return row["suggestion"] if row else None

    def review_feedback(self, actor, review_id, version_id):
        """Share public feedback only, excluding both manuscripts and learner notes."""
        return self.connection.execute(
            "SELECT result->>'next_step' AS suggestion,result->>'status' AS status "
            "FROM assessment.portfolio_reviews WHERE actor_id=%s AND id=%s "
            "AND version_id=%s AND result IS NOT NULL", (actor.id, review_id, version_id),
        ).fetchone()
