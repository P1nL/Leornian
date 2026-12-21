from leornian.modules.learning.profile_contracts import (
    NodeLearningProfile,
    ProfileDimension,
    ProfileEvidence,
)

HELP_LABELS = {
    "adaptive": "按任务调整", "A0": "独立实践", "A1": "提示", "A2": "分步指导",
    "A3": "共同完成", "A4": "委托执行", "A5": "完整示范",
}
TEACHING_EVENTS = {
    "turn": "导师已发布教学回复", "finish": "已确认结束本节点",
    "timeline_end": "已播放到演示结尾", "preview_snapshot": "已提交演示预览",
}
CHECKS = {"concept": "概念", "execution": "执行", "transfer": "新情境迁移"}
RESULTS = {
    "passed": "通过", "not_passed": "未通过", "error": "执行出错", "observed": "已提交，待核对",
}
WORK_RESULTS = {
    "accepted": "已满足作品标准", "revision_needed": "有待修订项",
    "insufficient_evidence": "依据不足",
}


def _receipt(source, row, detail):
    return ProfileEvidence(
        source=source, detail=detail, occurred_at=row["occurred_at"], receipt_id=row["receipt_id"],
    )


def _dimension(name, summary, records):
    return ProfileDimension(
        dimension=name, summary=summary,
        evidence=sorted(
            records, key=lambda item: (item.occurred_at, item.receipt_id), reverse=True,
        ),
    )


def _agreements(history):
    policy = "adaptive"
    reflection = None
    for row in history:
        ref = {"receipt_id": row["id"], "occurred_at": row["recorded_at"]}
        if policy != row["help_policy"]:
            policy = row["help_policy"]
            yield _receipt("agreement", ref, "帮助约定改为" + HELP_LABELS[policy])
        if reflection != row["reflection"]:
            reflection = row["reflection"]
            detail = "已清除复盘" if not reflection else "已更新复盘"
            if reflection and reflection["assistance"]:
                detail += "，自述使用了" + HELP_LABELS[reflection["assistance"]]
            yield _receipt("reflection", ref, detail)


def _work_records(contributions, progress, collaboration, outcomes):
    scope = {"simulation": "模拟", "local": "本机", "real": "实际使用", "unknown": "范围待核对"}
    help_labels = {
        "ai_assisted": "使用 AI", "independent": "独立完成", "other_help": "使用其他帮助",
        "unknown": "帮助情况未知",
    }
    for version, reviews in contributions:
        title = f"作品第 {version['version']} 版"
        ref = {"receipt_id": version["id"], "occurred_at": version["created_at"]}
        progress.append(_receipt("portfolio", ref, f"已保存{title}"))
        reported = help_labels[version["assistance"]]
        if version["has_decisions"]:
            reported += "，已记录关键决定"
        collaboration.append(_receipt("portfolio", ref, f"{title} · 学员自述{reported}"))
        context = f"{title} · 自报{scope[version['scope']]}"
        if version["has_verification"]:
            context += "，附有验证说明"
        outcomes.append(_receipt("portfolio", ref, context))
        if version.get("run_id"):
            verified = version.get("verified")
            if verified is True:
                result = "本机运行输出与预期一致"
            elif verified is False:
                result = "本机运行未通过预期检查"
            else:
                result = "运行结果待核对"
            outcomes.append(_receipt(
                "portfolio", {
                    "receipt_id": version["run_id"], "occurred_at": version["run_recorded_at"],
                },
                f"{title} · {version['project_language']} · "
                f"{version['file_count']} 个文件 · {result}",
            ))
        for review in reviews:
            level = "整课" if review["level"] == "course" else "节点"
            outcomes.append(ProfileEvidence(
                source="assessment", receipt_id=review["id"], occurred_at=review["completed_at"],
                detail=f"{title} · {level}评阅 · {WORK_RESULTS[review['status']]}",
            ))


def _local_records(operations, collaboration, outcomes):
    names = {
        "edit": "修改文件", "write": "创建文件", "undo": "撤销修改",
        "terminal": "运行主机命令", "git_commit": "提交本地版本",
    }
    states = {
        "completed": "已执行", "failed": "执行失败", "cancelled": "已取消",
        "declined": "未获批准", "unknown": "执行结果未知",
    }
    for row in operations:
        name = names[row["operation"]]
        status = row["status"]
        decision = "学员已批准，" if row["requested_approval"] and status == "completed" else ""
        detail = f"本机作品 · {name} · {decision}{states[status]}"
        if status == "declined":
            detail = f"本机作品 · 学员已拒绝或要求调整「{name}」"
        collaboration.append(_receipt("portfolio", row, detail))
        if row["operation"] == "terminal" and status != "declined":
            if row["exit_code"] is not None:
                detail += f"，退出码 {row['exit_code']}"
            outcomes.append(_receipt("portfolio", row, detail + "。任务结果需另行核对。"))


def project_node_profile(node_key, history, teaching, results, prior, contributions=(),
                         edit_decisions=(), local_operations=()):
    latest = history[-1] if history else {}
    reflection = latest.get("reflection")
    progress, independent, outcomes = [], [], []
    collaboration = list(_agreements(history))
    for row in teaching:
        progress.append(_receipt("teaching", row, TEACHING_EVENTS[row["kind"]]))
        if row.get("reported_help") in HELP_LABELS:
            help_label = HELP_LABELS[row["reported_help"]]
            policy = HELP_LABELS.get(row["policy"])
            detail = f"导师自报提供了{help_label}"
            if policy:
                detail += f"。本轮约定为{policy}"
            collaboration.append(_receipt("model", row, detail))

    for row in results:
        if row["kind"] in ("hint", "direct_answer"):
            detail = (
                f"已查看第 {row['level']} 级提示" if row["kind"] == "hint" else "已查看练习答案"
            )
            collaboration.append(_receipt("assistance", row, detail))
            continue
        kind = CHECKS[row["dimension"]]
        check = "考核" if row["independent"] else "练习"
        detail = f"{kind}{check} · {RESULTS[row['outcome']]}"
        fact = _receipt("assessment", row, detail)
        outcomes.append(fact)
        if row["independent"]:
            independent.append(fact)

    _work_records(contributions, progress, collaboration, outcomes)
    _local_records(local_operations, collaboration, outcomes)
    for decision in edit_decisions:
        action = "接受" if decision["accepted"] else "拒绝"
        collaboration.append(ProfileEvidence(
            source="portfolio", receipt_id=decision["id"], occurred_at=decision["decided_at"],
            detail=f"已{action}作品草稿的 AI 修改建议。判断依据与最终效果需结合后续验证。",
        ))
    if any(row["kind"] == "finish" for row in teaching):
        progress_summary = "已确认结束本节点"
    elif contributions:
        progress_summary = f"本节点已保存 {len(contributions)} 个作品版本"
    elif progress:
        turns = sum(row["kind"] == "turn" for row in teaching)
        progress_summary = f"已发布 {turns} 轮教学"
    elif outcomes:
        progress_summary = "已有作答记录"
    else:
        progress_summary = "尚无已发布的教学或作答记录"
    passed = sum(row.get("independent") and row["outcome"] == "passed"
                 for row in results if "outcome" in row)
    independent_summary = (
        f"{len(independent)} 次独立检验，{passed} 次通过" if independent
        else "尚缺独立检验证据"
    )
    assistance = sum(r.source in {"assistance", "model"} for r in collaboration)
    collaboration_summary = "尚缺协作过程证据"
    if reflection and (reflection["decision"] or reflection["assistance"]):
        collaboration_summary = "已有学员复盘，关键判断待核对"
    elif edit_decisions:
        collaboration_summary = f"已审查 {len(edit_decisions)} 条修改建议，结果需单独验证"
    elif local_operations:
        collaboration_summary = "已有本机作品协作回执，个人判断与执行结果分别核对"
    elif contributions:
        collaboration_summary = "已记录作品版本，协作与独立判断需分别核对"
    elif assistance:
        collaboration_summary = f"有 {assistance} 条帮助记录，待核对学员承担的判断"

    outcome_summary = "尚缺成果验证记录"
    if outcomes:
        outcome_summary = f"有 {len(outcomes)} 条任务结果，适用范围限于对应任务"
    if contributions:
        version, reviews = contributions[0]
        status = WORK_RESULTS[reviews[-1]["status"]] if reviews else "待评阅"
        outcome_summary = f"作品第 {version['version']} 版 · {status}"
    if reflection and reflection["verification"]:
        current = next(item for item in reversed(collaboration) if item.source == "reflection")
        outcomes.append(current.model_copy(update={"detail": "学员已记录验证办法和结果，待核对"}))
        if len(outcomes) == 1:
            outcome_summary = "已有学员自述的验证记录，待核对"

    return NodeLearningProfile(
        node_key=node_key, version=latest.get("version", 0),
        help_policy=latest.get("help_policy", "adaptive"), reflection=reflection,
        prior_evidence=prior,
        use_prior=latest.get("use_prior", True),
        disputed_prior=sorted({
            item.receipt_id for item in prior if item.receipt_id in latest.get("disputed_prior", [])
        }),
        dimensions=[
            _dimension("progress", progress_summary, progress),
            _dimension("independence", independent_summary, independent),
            _dimension("collaboration", collaboration_summary, collaboration),
            _dimension("outcome", outcome_summary, outcomes),
        ],
    )
