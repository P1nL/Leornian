"""Host routing for paced node teaching, using raw learner speech and bound facts."""

import re

from leornian.modules.tutor.literal_facts import python_literal_facts

_HINT = re.compile(
    r"(?:请|这次)?(?:只给|只要|给)(?:我)?(?:一个|一点|个)?提示"
    r"(?:[，,、 ]*(?:不要|别|不用)(?:直接)?(?:给|告诉)?(?:我)?(?:答案|解法))?"
    r"|(?:just (?:a|one) hint|(?:please )?(?:give me )?(?:a |one )?hint only)"
    r"(?:[,; ]+(?:no (?:answer|solution)|not the answer))?", re.I,
)
_ACK = re.compile(r"好[的啊]?|行|可以|嗯|是的|ok(?:ay)?|sure|yes", re.I)
_REFERENT = re.compile(r"那(?:这个|那个|它)呢|为什么呢|what about (?:this|that)|why is that", re.I)
_POINTS_TO_WORK = re.compile(r"这|那|当前|刚才|上[一面]|\b(?:this|that|it|previous|above)\b", re.I)
_CHOICE = re.compile(
    r"(?:提示|思路).{0,45}(?:还是|或者).{0,45}(?:答案|解法|示范)"
    r"|(?:答案|解法|示范).{0,45}(?:还是|或者).{0,45}(?:提示|思路)"
    r"|\b(?:hint|solution|answer)\b[^?.!]{0,65}\bor\b[^?.!]{0,65}\b(?:hint|solution|answer)\b",
    re.I,
)
_EXPLANATION = re.compile(
    r"(?:请|能否|可以|能不能)?(?:帮我|给我)?(?:解释|讲解|讲讲|讲一下|介绍|说说|举例|举个|举一个|什么是|为什么).+"
    r"|(?:请)?用.{1,12}例子(?:讲讲|说明|解释).+|(?:请)?(?:给我|给)(?:举)?(?:一个|个).+例子"
    r"|.+(?:是什么|是什么意思|的区别|有什么区别|有什么用|怎么理解|会.{0,12}吗)"
    r"|(?:(?:please |can you |could you )?(?:explain|describe|give (?:me )?an example of)"
    r"|what (?:is|are)|why (?:is|does|do|are)|how (?:does|do))\s+.+", re.I,
)
_QUALIFIER = re.compile(
    r"不要|不许|不能|只给|只要|只需|别给|先别|提示|答案|检查|批改|评分|提交|练习|做题|报错|调试|"
    r"我的代码|我的程序|我写的|这段代码|通过测试|这道题|这题|作业|试跑|运行结果|"
    r"结束|收尾|讲完|记住|以后|默认|冲突|矛盾|"
    r"\b(?:only|don.t|do not|without|instead|hint|answer|solution|grade|exercise|homework|"
    r"quiz|debug|error|my code|submission|remember|conflict|finish|end|wrap up)\b", re.I,
)
_VERIFIABLE_CLAIM = re.compile(
    r"[\d`$=<>{}\[\]]|https?://|原文|引用|通过|得分|正确答案|运行|版本|安装|已掌握|"
    r"\b(?:score|passed|verified|installed|executed|version|mastered)\b", re.I,
)


def choose_node_scope(messages, previous, *, pending_work, preferences):
    if len(messages) != 1:
        return "semantic", None
    text = messages[0].strip().rstrip("。！？?!．. ").strip()
    last_sentence = re.split(r"[。！？?!\n]", previous.get("text", "").rstrip("。！？?! \n"))[-1]
    if (_ACK.fullmatch(text) and previous.get("complete") and _CHOICE.search(last_sentence)):
        return "clarify", {"surface": "quiet"}
    if previous.get("debug_help") or preferences.get("default") or preferences.get("conditions"):
        return "semantic", None
    if _HINT.fullmatch(text):
        return "hint_only", {"surface": "quiet"}
    if not previous.get("complete"):
        return "semantic", None
    if _REFERENT.fullmatch(text):
        return ("resolve_reference" if previous.get("text") and not pending_work else "semantic",
                None)
    if (len(text) <= 160 and _EXPLANATION.fullmatch(text)
            and not (pending_work and _POINTS_TO_WORK.search(text))
            and not re.search(r"[\n\r；;，,。！？?!:{}=]|```", text)
            and not _QUALIFIER.search(text)):
        return "explain", {"surface": "conversation"}
    return "semantic", None


def node_review_reason(task, reply, facts, receipts, author_reason):
    manifest = task["context_manifest"]
    if task["kind"] != "teaching" or task["focus"].get("kind") != "node":
        return "protected_scope"
    if author_reason:
        return "author_requested"
    if task["revision"] or task["issues"]:
        return "revision"
    route = manifest.get("node_scope_route")
    scope = manifest.get("turn_scope") or {}
    if scope.get("debug_help") or scope.get("practice_choice") or scope.get("wrap_up_request"):
        return "protected_scope"
    if route == "resolve_reference" and manifest.get("scope_with_author_v1"):
        return "protected_scope"
    if route == "resolve_reference" and (
        scope.get("surface") != "conversation"
        or (scope.get("debug_context") or {}).get("relation") != "none"
        or manifest.get("debug_memory") or manifest.get("debug_observation")
    ):
        return "protected_scope"
    if route not in {"explain", "resolve_reference", "node_window"}:
        return "protected_scope"
    session = manifest.get("teaching_session") or {}
    if (manifest.get("node_pending_work") or session.get("branch_id")
            or manifest.get("required_learning_handle") or facts.get("selected_artifact")
            or facts.get("undelivered_private_hints") or facts["workspace"].get("public_anchor")):
        return "classroom_work"
    if (not reply or reply.interaction.type == "artifact" or reply.debug_help
            or reply.pacing.practice_choice or reply.pacing.check_topic
            or reply.pacing.next_step in {"wait_for_action", "wrap_up"}):
        return "teaching_action"
    observed = facts["observations"]
    if (observed.get("assessment_feedback") or observed.get("public_result")
            or observed.get("unresolved") or observed.get("example_runs")
            or observed.get("project_state", {}).get("submissions")
            or facts["materials"].get("learner_selected_passage")):
        return "learner_evidence"
    documents = {(ref["document_id"], ref["document_revision"])
                 for ref in manifest.get("material_context_refs", ())}
    if len(manifest.get("sources", ())) + len(documents) > 1:
        return "multiple_sources"
    if any(entry["name"] not in {"learning_get_context", "read_course_context",
                                 "context_compact"} for entry in receipts):
        return "tool_evidence"
    if manifest.get("course_literal_guard") and not (
        manifest.get("incremental_guidance") and route == "explain"
        and scope == {"surface": "conversation"} and not documents and not manifest.get("sources")
        and reply.interaction.type == "none" and reply.pacing.next_step == "can_continue"
        and not manifest.get("debug_memory") and not manifest.get("debug_observation")
        and len(reply.text) <= 400 and not _VERIFIABLE_CLAIM.search(reply.text)
    ):
        return "independent_review"
    if manifest.get("course_verified_turn") and python_literal_facts(
        facts, reply.text, boundaries=manifest.get("course_draft_facts", False),
    ):
        return "literal_facts"
    return None
