"""Project confirmed targets from the owning assessment receipts without granting grades."""

from leornian.modules.learning.profile_contracts import CourseAcceptance, TargetResult


def _reviewed_targets(versions, evaluations):
    """Only the latest formal version of each work can supply a current course finding."""
    latest = {}
    for version in versions:
        work = version["work_id"]
        if work not in latest or version["version"] > latest[work]["version"]:
            latest[work] = version
    matched = {}
    for version in latest.values():
        reviews = [
            review for review in evaluations.get(version["id"], ())
            if review["level"] == "course"
        ]
        if not reviews:
            continue
        review = max(reviews, key=lambda row: (row["completed_at"], row["id"]))
        for item in review["rubric"]:
            if not item.get("responsibility"):
                continue
            key = (item["node_key"], item["competency"])
            if key not in matched or review["completed_at"] > matched[key][0]["completed_at"]:
                matched[key] = review, version, item
    return matched


def _outcome(target, match, task):
    if not match:
        return target
    review, version, item = match
    if (target.responsibility != item["responsibility"]
            or target.criterion not in item["criterion"]):
        return target
    if task.get("transfer") and any(
        item.get(field) != task.get(field) for field in ("transfer", "learner", "ai")
    ):
        return target
    finding = next((
        check for check in review["result"]["checks"]
        if check["node_key"] == target.node_key and check["competency"] == target.competency
        and check["criterion"] == item["criterion"]
    ), None)
    if not finding:
        return target
    conflict = (
        version.get("run_recorded_at") and version["run_recorded_at"] > review["completed_at"]
        and (version.get("verified") is False or version.get("run_status") == "failed")
    )
    accepted = review["status"] == "accepted" and finding["verdict"] == "met" and not conflict
    detail = f"第 {version['version']} 版整课评阅"
    if conflict:
        detail += "后出现未通过的运行记录，请复核执行条件。"
    elif accepted:
        detail += "通过。个人能力另依独立检验判断。"
    else:
        detail += "尚有未验证或待修订内容。"
    return target.model_copy(update={
        "status": "met" if accepted else "needs_review",
        "detail": detail,
        "receipt_id": review["id"], "work_id": version["work_id"], "version_id": version["id"],
    })


def _independent_check(target, receipts):
    # A remediation transfer is a practice observation. Only a fresh, independently
    # admitted Gate can satisfy a formal check, including a changed-context target.
    checks = [
        row for row in receipts
        if row["kind"] == "concept_gate" and row["independent"]
        and target.competency in row.get("covered_targets", ())
        and (row["dimension"] == target.verification or target.verification == "transfer")
    ]
    if not checks:
        return target
    latest = max(checks, key=lambda row: (row["occurred_at"], row["receipt_id"]))
    passed = latest["outcome"] == "passed"
    return target.model_copy(update={
        "status": "met" if passed else "needs_review", "receipt_id": latest["receipt_id"],
        "detail": "已通过约定的独立检验。" if passed else "最近的独立检验尚未通过。",
    })


def course_acceptance(document, results, versions, evaluations):
    """Old plans retain their original completion contract and do not acquire new Gates."""
    required = [
        (node["key"], skill) for node in document["nodes"]
        for skill in node.get("competencies", [])
        if skill["priority"] == "core" or (
            skill["priority"] == "support" and (skill.get("task") or {}).get("verification")
        )
    ]
    if not any((skill.get("task") or {}).get("verification") for _, skill in required):
        return None
    reviewed = _reviewed_targets(versions, evaluations)
    criteria = []
    for key, skill in required:
        task = skill.get("task") or {}
        verification = task.get("verification")
        target = TargetResult(
            node_key=key, competency=skill["name"], responsibility=skill["responsibility"],
            criterion=task.get("criteria", skill["evidence"]), verification=verification,
            status="pending", detail="等待与本项目标匹配的评价回执。" if verification
            else "尚需确认该目标的验收方式。",
        )
        if verification == "outcome":
            target = _outcome(target, reviewed.get((key, target.competency)), task)
        elif verification:
            target = _independent_check(target, results.get(key, ()))
        criteria.append(target)
    status = "complete"
    if any(target.status == "needs_review" for target in criteria):
        status = "needs_review"
    elif any(target.status == "pending" for target in criteria):
        status = "pending"
    return CourseAcceptance(status=status, criteria=criteria)
