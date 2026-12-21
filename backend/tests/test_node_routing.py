import json
from dataclasses import replace

import httpx
import pytest
from test_composition_delivery import composition_provider
from test_node_teaching_pacing import greeting_editor
from test_node_teaching_pacing import node_scene as node_scene
from test_node_turn_delivery import say
from test_teaching_delivery import body, course_payload, drain, provider, report
from test_tutor_runtime import calls
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.agent_runtime.course_prompt import APPEND_ONLY_HISTORY_LAYOUT
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.agent_runtime.tools import REGISTRY
from leornian.bootstrap.learning_evidence import LearningEvidenceWorkflow
from leornian.bootstrap.node_turn_context import (
    activity_tools,
    prepared_skill_handle,
    select_skill,
)
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.modules.tutor.contracts import TurnInput
from leornian.modules.tutor.deliveries import Deliveries
from leornian.modules.tutor.interaction_contracts import TeachingScope
from leornian.modules.tutor.node_reply import MissingHandoff, node_candidate, split_review_request
from leornian.modules.tutor.node_routing import choose_node_scope, node_review_reason
from leornian.modules.tutor.teaching_skills import teaching_method


def reply(text, *, step="can_continue", **fields):
    return json.dumps({
        "text": text, "interaction": {"type": "none"},
        "pacing": {"next_step": step, "resume_at": "下一个例子"}, **fields,
    }, ensure_ascii=False)


def task_and_checks(tutor, accepted):
    with tutor.database.transaction() as connection:
        task = Deliveries(connection).for_run(accepted.run_id)
        checks = connection.execute(
            "SELECT * FROM tutor.delivery_checks WHERE task_id=%s ORDER BY created_at",
            (task["id"],),
        ).fetchall()
    return task, checks


@pytest.mark.parametrize("node_scene", [{
    "title": "读一张老照片", "summary": "辨认照片上的题记和实际拍摄时间。",
    "assumptions": ["只讨论题记可以支持的结论。"],
    "curriculum": {"basis": "model_knowledge", "texts": [], "learning_design": {
        "outcome": "区分照片和题记能证明的内容", "framework": "concept",
        "mode": "exploration", "supporting_frameworks": ["humanities"],
    }},
    "nodes": [{"key": "text", "title": "核对题记", "objective": "区分实物与推断",
               "estimated_minutes": 10, "framework": "humanities", "competencies": [{
                   "name": "判断来源", "depth": 3, "priority": "core",
                   "responsibility": "independent", "evidence": "说明题记能支持什么",
               }]}],
}], indirect=True)
def test_new_node_adapts_help_despite_saved_choices_and_preserves_actual_help(
    node_scene, session, workflow,
):
    client, _, focus, conversation, host, settings = node_scene
    tutor = TutorWorkflow(host.database, replace(settings, course_inline_scope=True))
    revision = workflow.snapshot(session.token).plans[0].active.id
    path = f"/v1/plan-revisions/{revision}/learning-profile/text"
    assert client.put(path, json={
        "expected_version": 0, "help_policy": "A5", "reflection": None,
    }).status_code == 200
    accepted = tutor.submit(session.token, conversation.id, "help-on-this-photo", TurnInput(
        text="只给提示，别告诉我答案。", focus=focus, node_pacing=True, teaching_session_revision=1,
        presentation_capabilities={"versions": ["learning_composition.v2"]},
    ))
    assert client.put(path, json={
        "expected_version": 1, "help_policy": "A3", "reflection": None,
    }).status_code == 200
    text = "先看看这行字是写在照片的哪一面。"
    gateway, sent, _ = provider(tutor.settings, json.dumps({"text": text, "reported_help": "A1"}))
    assert drain(tutor, tutor.settings, accepted, gateway, session.token).status == "accepted"
    task, checks = task_and_checks(tutor, accepted)
    skill = task["context_manifest"]["teaching_skill"]
    assert (skill["framework"], skill["mode"], skill["activity"]) == (
        "humanities", "exploration", "quiet",
    )
    assert skill["help_policy"] == "adaptive"
    assert "preference_version" not in skill
    assert skill["responsibilities"] == ["independent"]
    assert task["candidate_input"]["reported_help"] == "A1"
    assert json.loads(task["candidate"])["text"] == text
    assert "reported_help" not in task["candidate"]
    assert len(checks) == 1
    for wire in sent:
        assert "source attribution" in json.dumps(wire)
        assert "Adapt help each turn" in json.dumps(wire)
        assert "formal assessment rules" in json.dumps(wire)
        assert "Default help A5" not in json.dumps(wire)
    assert "只给提示，别告诉我答案。" in json.dumps(sent[0], ensure_ascii=False)
    frozen = {**skill, "version": 1, "help_policy": "A5", "preference_version": 1}
    assert "Default help A5" in teaching_method(frozen)
    assert "reported_help" not in course_payload(sent[-1])["turn_evidence"]
    profile = LearningEvidenceWorkflow(host.database).profile(session.token, revision)
    observed = {item.dimension: item.evidence for item in profile.nodes[0].dimensions}
    assert profile.nodes[0].help_policy == "A3"
    assert any(item.source == "teaching" and item.receipt_id == accepted.turn_id
               for item in observed["progress"])
    report = next(item for item in observed["collaboration"] if item.source == "model")
    assert report.receipt_id == accepted.turn_id
    assert "导师自报提供了提示" in report.detail and "按任务调整" in report.detail
    assert any(item.source == "agreement" and "完整示范" in item.detail
               for item in observed["collaboration"])


def test_skill_dispatch_respects_deferral_and_capabilities_even_after_refresh():
    scope = TeachingScope(surface="activity")
    tools = ("learning_get_context", "prepare_learning_template", "request_teaching_artifact",
             "list_learning_artifact_candidates", "prepare_learning_demo_composition")
    manifest = {"turn_scope": {"surface": "activity"}, "teaching_skill": {"version": 1},
                "activity_kind": "choice", "practice_deferred": True}
    assert select_skill(manifest, scope, tools)["unavailable"] == "practice_deferred"
    manifest["turn_scope"]["practice_choice"] = {"choice": "request", "quote": "我想做练习"}
    assert select_skill(manifest, scope, tools)["activity"] == "choice"
    manifest["teaching_skill"]["practice_disabled"] = True
    assert select_skill(manifest, scope, tools)["unavailable"] == "practice_disabled"
    manifest["activity_kind"] = "demo"
    assert select_skill(manifest, scope, tools[:-1])["unavailable"] == "demo"
    manifest["teaching_skill"] = select_skill(manifest, scope, tools)
    for mode in ("grouped", "fixed", "native"):
        manifest["course_tool_mode"] = mode
        assert activity_tools(tools, manifest, {"learning_get_context"}) == (
            "learning_get_context", "prepare_learning_demo_composition",
        )
    request = {"role": "assistant", "tool_calls": [{
        "id": "prep", "function": {"name": "prepare_learning_demo_composition"},
    }]}
    result = {"role": "tool", "tool_call_id": "prep",
              "content": json.dumps({"status": "completed", "candidate": {"id": "card"}})}
    assert prepared_skill_handle([request, result], manifest) == "card"
    assert prepared_skill_handle([request, {**result, "tool_call_id": "other"}], manifest) is None
    assert prepared_skill_handle([request, result, {"role": "user"}], manifest) is None


@pytest.mark.parametrize("adaptive", [False, True])
def test_same_ordinary_turn_baseline_and_adaptive(node_scene, session, adaptive):
    _, _, focus, conversation, host, settings = node_scene
    tutor = TutorWorkflow(host.database, replace(settings, course_adaptive_routing=adaptive))
    accepted = tutor.submit(session.token, conversation.id, "same-explanation", TurnInput(
        text="给我举个循环的例子。", focus=focus, node_pacing=True, teaching_session_revision=1,
        presentation_capabilities={"versions": ["learning_composition.v2"]},
    ))
    gateway, sent, _ = provider(settings, reply("循环可以依次输出三个名字。"))
    drain(tutor, settings, accepted, gateway, session.token)
    task, checks = task_and_checks(tutor, accepted)
    actual = calls(tutor.database, accepted.run_id)
    assert len(actual) == len(sent) == (1 if adaptive else 3)
    assert all(row["applied"] for row in actual)
    assert task["status"] == "accepted" and len(checks) == (0 if adaptive else 1)
    author = next(row for row in actual if row["context_manifest"]["course_phase"] == "author")
    assert author["context_manifest"]["course_prompt_layout"] == APPEND_ONLY_HISTORY_LAYOUT
    if adaptive:
        assert task["phase"] == "author"
        assert task["candidate_input"]["review_routing"] == {"mode": "direct", "reason": None}
        assert task["context_manifest"]["turn_scope"] == {"surface": "conversation"}
        assert not actual[0]["context_manifest"].get("deciding_turn_scope")
    else:
        assert "review_routing" not in task["candidate_input"]
        assert actual[0]["context_manifest"]["deciding_turn_scope"]
    turn = next(t for t in tutor.turn_history(session.token, conversation.id)
                if t.id == accepted.turn_id)
    assert turn.assistant_text == "循环可以依次输出三个名字。"
    AgentLoop(tutor, gateway).run(accepted.run_id)
    assert len(sent) == len(actual)


@pytest.mark.parametrize(("question", "reason", "scope_route"), [
    ("只给提示，别告诉我答案。", None, "hint_only"),
    ("Explain recursion.", "uncertain", "explain"),
])
def test_required_review_hides_candidate_and_author_signal(
    node_scene, session, question, reason, scope_route,
):
    *_, conversation, tutor, settings = node_scene
    accepted = say(node_scene, question)
    signal = {"review_reason": reason} if reason else {}
    gateway, sent, _ = provider(settings, reply("先看看最小的输入。", **signal))
    AgentLoop(tutor, gateway).run(accepted.run_id)
    task, checks = task_and_checks(tutor, accepted)
    assert task["status"] == "checking" and not checks and len(sent) == 1
    assert task["context_manifest"]["node_scope_route"] == scope_route
    assert task["candidate_input"]["review_routing"] == (
        {"mode": "required", "reason": "author_requested", "author_reason": reason}
        if reason else {"mode": "required", "reason": "protected_scope"}
    )
    assert "review_reason" not in json.loads(task["candidate"])
    assert next(t for t in tutor.turn_history(session.token, conversation.id)
                if t.id == accepted.turn_id).assistant_text is None
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    payload = json.loads(sent[-1]["messages"][-1]["content"])
    assert len(sent) == 2 and "review_routing" not in payload["turn_evidence"]
    assert "review_reason" not in json.loads(payload["candidate"])
    assert len(task_and_checks(tutor, accepted)[1]) == 1


def test_resolved_reference_can_skip_review_without_skipping_scope(node_scene, session):
    *_, tutor, settings = node_scene
    first = say(node_scene, "什么是递归？")
    gateway, _, _ = provider(settings, reply("递归指函数调用自身求解更小的问题。"))
    assert drain(tutor, settings, first, gateway, session.token).status == "accepted"
    second = say(node_scene, "为什么呢？")
    gateway, sent, _ = provider(settings, reply("每次把问题变小，最后到达基本情形。"))
    assert drain(tutor, settings, second, gateway, session.token).status == "accepted"
    task, checks = task_and_checks(tutor, second)
    assert task["context_manifest"]["node_scope_route"] == "resolve_reference"
    assert len(sent) == 2 and not checks
    records = calls(tutor.database, second.run_id)
    assert [item["context_manifest"]["course_phase"] for item in records] == ["scope", "author"]


def test_rejected_hint_is_revised_and_rechecked_on_the_frozen_scope(node_scene, session):
    *_, conversation, tutor, settings = node_scene
    question = "只给提示，别告诉我答案。"
    accepted = say(node_scene, question)
    drafts, reviews = [], []

    def respond(request):
        wire = json.loads(request.content)
        if "Independently review" in wire["messages"][0]["content"]:
            payload = json.loads(wire["messages"][-1]["content"])
            reviews.append(payload)
            result = report(payload)
            if len(reviews) == 1:
                alignment = next(mark for mark in result["checks"]
                                 if mark["code"] == "request_alignment")
                alignment.update(verdict="changes_required", issues=[{
                    "code": "answer_disclosed", "target_ref": "turn_scope",
                    "evidence_ref": question, "repair_instruction": "Give a clue, not the answer.",
                }])
        else:
            drafts.append(wire)
            result = {"text": "答案是 42。" if len(drafts) == 1 else "先看循环从哪一项开始。"}
        return httpx.Response(200, json=body(json.dumps(result)))

    loop = AgentLoop(tutor, ChatCompletionsGateway(settings, httpx.MockTransport(respond)))
    for _ in range(4):
        turn = next(t for t in tutor.turn_history(session.token, conversation.id)
                    if t.id == accepted.turn_id)
        assert turn.assistant_text is None
        loop.run(accepted.run_id)
    assert tutor.get(session.token, accepted.run_id).status == "succeeded"
    task, checks = task_and_checks(tutor, accepted)
    assert len(reviews) == len(drafts) == 2
    assert [row["verdict"] for row in checks] == ["changes_required", "accepted"]
    assert checks[0]["candidate_call_id"] != checks[1]["candidate_call_id"]
    assert task["context_manifest"]["node_scope_route"] == "hint_only"
    repair = json.loads(drafts[1]["messages"][-1]["content"])
    assert repair["issues"][0]["target_ref"] == "candidate.text"
    turn = next(t for t in tutor.turn_history(session.token, conversation.id)
                if t.id == accepted.turn_id)
    assert turn.assistant_text == "先看循环从哪一项开始。"


def test_short_acknowledgement_clarifies_previous_offer_without_new_scope_call(node_scene, session):
    *_, tutor, settings = node_scene
    first = say(node_scene, "什么是递归？")
    gateway, _, _ = provider(settings, reply("你想要提示还是完整解法？", step="wait_for_reply"))
    assert drain(tutor, settings, first, gateway, session.token).status == "accepted"
    second = say(node_scene, "好")
    gateway, sent, _ = provider(settings, reply("你想先看提示，还是完整解法？"))
    assert drain(tutor, settings, second, gateway, session.token).status == "accepted"
    task, checks = task_and_checks(tutor, second)
    assert task["context_manifest"]["node_scope_route"] == "clarify"
    assert len(sent) == 2 and len(checks) == 1
    assert sent[0]["tools"] and all(
        REGISTRY[tool["function"]["name"]].effect == "read" for tool in sent[0]["tools"]
    )
    assert task["candidate_input"]["reply_constraint"] == "clarify"
    assert course_payload(sent[0])["reply_constraint"] == "clarify"
    assert json.loads(task["candidate"])["pacing"]["next_step"] == "wait_for_reply"


def test_active_workspace_still_requires_review_for_a_clear_question(node_scene, session):
    *_, tutor, settings = node_scene
    activity = say(node_scene, "我想自己试着写一句。")
    gateway, _, prepared = composition_provider(
        settings, definition=greeting_editor(), reply_text="在编辑器中改写问候语。",
        pacing={"next_step": "wait_for_action", "resume_at": "问候语"},
    )
    assert drain(tutor, settings, activity, gateway, session.token).status == "accepted"
    assert len(prepared) == 1
    followup = say(node_scene, "什么是字符串？")
    gateway, sent, _ = provider(settings, reply("字符串是一段有序的文字。"))
    assert drain(tutor, settings, followup, gateway, session.token).status == "accepted"
    task, checks = task_and_checks(tutor, followup)
    assert task["context_manifest"]["node_pending_work"]
    assert task["context_manifest"]["node_scope_route"] == "explain"
    assert task["candidate_input"]["review_routing"] == {"mode": "required",
                                                         "reason": "classroom_work"}
    assert len(sent) == 2 and len(checks) == 1


def test_scope_shortcuts_do_not_expand_an_unresolved_or_changed_request():
    def choose(*messages, **options):
        return choose_node_scope(messages, options.get("previous", {"complete": True}),
                                 pending_work=options.get("pending", False),
                                 preferences=options.get("preferences", {}))[0]

    assert choose("Explain loops.") == "explain"
    assert choose("什么是循环？", pending=True) == "explain"
    assert choose("这行是什么意思？", pending=True) == "semantic"
    assert choose("只给我一个提示", pending=True) == "hint_only"
    previous = {"complete": True, "debug_help": {"mode": "wait"}}
    assert choose("什么是循环？", previous=previous) == "semantic"
    assert choose("give me a hint only", preferences={"conditions": [{"id": "one"}]}) == "semantic"
    assert choose("什么是循环？", "等等，别透露结果。") == "semantic"
    assert choose("解释我的代码为什么没通过测试") == "semantic"
    assert choose("请解释递归，不要给答案。") == "semantic"
    assert choose("好", previous={"complete": False, "text": "想要提示还是答案？"}) == "semantic"
    earlier_offer = {"complete": True, "text": "提示还是解法？能看清吗？"}
    assert choose("好", previous=earlier_offer) == "semantic"
    assert choose("只给提示，别告诉我答案。", previous={"complete": False}) == "hint_only"


def test_author_signal_survives_fragment_and_handoff_but_cannot_waive_review():
    task = {"context_manifest": {"node_routing_v1": True, "node_pacing": True},
            "fragments": [{"text": "第一部分"}], "issues": []}
    content = json.dumps({"fragment": {"text": "第二部分"}, "complete": True,
                          "review_reason": "conflicting_evidence"})
    with pytest.raises(MissingHandoff) as pending:
        node_candidate(task, content)
    issue = pending.value
    saved = {**task, "issues": [{"code": "node_handoff_required", "frozen_reply": issue.draft,
                                 "missing_fields": issue.fields}]}
    patched = node_candidate(saved, json.dumps({
        "interaction": {"type": "none"}, "pacing": {"next_step": "can_continue", "resume_at": ""},
    }))
    candidate, reason = split_review_request(patched)
    assert reason == "conflicting_evidence"
    assert json.loads(candidate)["text"] == "第一部分\n\n第二部分"
    assert "review_reason" not in json.loads(candidate)
    with pytest.raises(ValueError):
        node_candidate({**task, "fragments": []}, reply("candidate", review_reason="skip"))


def test_host_requires_review_even_with_a_routine_reply_and_no_request():
    from leornian.modules.tutor.interaction_contracts import PacedLearningReply

    candidate = PacedLearningReply.model_validate_json(reply("这是演示，不是评分。"))
    task = {"kind": "teaching", "focus": {"kind": "node"}, "revision": 0, "issues": [],
            "context_manifest": {"node_scope_route": "explain"}}
    evidence = {"observations": {}, "materials": {}, "workspace": {}}
    for changes, facts, receipts, reason in (
        ({"node_pending_work": True}, {}, [], "classroom_work"),
        ({}, {"selected_artifact": {"candidate": {"kind": "practice"}}}, [], "classroom_work"),
        ({}, {"undelivered_private_hints": ["locked"]}, [], "classroom_work"),
        ({}, {"observations": {"project_state": {"submissions": [1]}}}, [], "learner_evidence"),
        ({"sources": ["first", "second"]}, {}, [], "multiple_sources"),
        ({}, {}, [{"name": "request_learning_practice_supply"}], "tool_evidence"),
    ):
        bound = {**task, "context_manifest": {**task["context_manifest"], **changes}}
        assert node_review_reason(bound, candidate, {**evidence, **facts}, receipts, None) == reason
    example = PacedLearningReply.model_validate_json(reply("`range(2, 6)` 从 2 到 5。"))
    evidence["node"] = {"curriculum": {"technologies": [{"name": "Python 3"}]}}
    assert node_review_reason(task, example, evidence, [], None) is None
    task["context_manifest"]["course_verified_turn"] = True
    assert node_review_reason(task, example, evidence, [], None) == "literal_facts"
    assert node_review_reason(task, candidate, evidence, [], None) is None
    task["context_manifest"].update(
        course_literal_guard=True, turn_scope={"surface": "conversation"},
    )
    assert node_review_reason(task, candidate, evidence, [], None) == "independent_review"
    task["context_manifest"]["incremental_guidance"] = True
    assert node_review_reason(task, candidate, evidence, [], None) is None
    assert node_review_reason(task, example, evidence, [], None) == "independent_review"
    task["context_manifest"]["sources"] = ["textbook"]
    assert node_review_reason(task, candidate, evidence, [], None) == "independent_review"
