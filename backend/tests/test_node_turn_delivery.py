import json
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError
from test_composition_delivery import composition_provider
from test_node_teaching_pacing import greeting_editor
from test_node_teaching_pacing import node_scene as node_scene
from test_teaching_delivery import body, course_payload, drain, provider, report, scope_decision
from test_tutor_runtime import response
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.agent_runtime.contracts import RoleSpec, TurnAccepted
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.agent_runtime.tools import REGISTRY
from leornian.bootstrap.node_turn_context import (
    CONTEXT_PREFIX,
    activity_tools,
    differences,
    evidence,
    repeated_reads,
)
from leornian.bootstrap.teaching_delivery import (
    LearningReplyFramingError,
    TeachingDelivery,
    text_repair_instruction,
)
from leornian.modules.tutor.deliveries import ScopeCorrection
from leornian.modules.tutor.interaction_contracts import ScopeChoiceError
from leornian.modules.tutor.literal_facts import node_literal_examples
from leornian.modules.tutor.node_reply import (
    OPERATION_TARGET,
    MissingHandoff,
    expand_inline_handoff,
    inline_draft,
    node_candidate,
    operation_quotes,
    revise_operations,
)


def test_inline_draft_recovers_one_extra_closer_but_not_a_second_answer_or_duplicate_key():
    value = {"text": "Use } here.", "scope_choice": {"handoff": "wait_for_reply"}}
    content = json.dumps(value)
    assert inline_draft(content + "}\n", recover_format=True) == value
    with pytest.raises(ValueError):
        inline_draft(content + "}")
    for broken in (content + "{}", content + "}}", content[:-1], '{"text":"a","text":"b"}}'):
        with pytest.raises(ValueError):
            inline_draft(broken, recover_format=True)


def test_inline_text_prefix_needs_a_complete_ordinary_reply_without_other_effects():
    choice = {"handoff": "wait_for_reply", "debug_context": {"relation": "none"}}
    original = {"text": '先观察 "字符"。\n再看范围。', "scope_choice": choice}
    content = json.dumps(original, ensure_ascii=False, separators=(",", ":"))
    missing = content.removeprefix('{"text":"')
    assert inline_draft(missing, recover_format=True, recover_text_prefix=True) == original
    with pytest.raises(ValueError):
        inline_draft(missing, recover_format=True)
    for broken in (
        missing[:-1], missing + "}", missing + content, missing[missing.index('","scope_choice"'):],
        missing.replace(',"scope_choice"', ',"text":"另一个答案","scope_choice"'),
        missing.replace("wait_for_reply", "finish_requested"),
        missing.replace('"handoff"', '"debug_default_change":{"mode":"hint"},"handoff"'),
        missing.replace(',"scope_choice"', ',"interaction":{"type":"composer"},"scope_choice"'),
    ):
        with pytest.raises(ValueError):
            inline_draft(broken, recover_format=True, recover_text_prefix=True)


def test_inline_finish_quote_can_move_but_cannot_replace_evidence_or_choose_a_handoff():
    from leornian.modules.tutor.debug_admission import PacedScopeChoice

    choice = {"handoff": "finish_requested", "debug_context": {"relation": "none"}}
    response = {"scope_choice": choice, "text": "本节小结。", "wrap_up_request": "结束本节"}
    wire = json.dumps(response)
    assert inline_draft(wire) == response
    draft = inline_draft(wire, recover_format=True)
    scope = draft.pop("scope_choice")
    expand_inline_handoff(scope, draft)
    assert draft == {"text": "本节小结。"}
    decision = PacedScopeChoice.model_validate(scope, strict=True)
    decision.check_finish(["请总结，结束本节。"])
    with pytest.raises(ScopeChoiceError):
        decision.check_finish(["结束本节", "请接着讲。"])
    choice["wrap_up_request"] = "结束本节"
    with pytest.raises(ValueError):
        inline_draft(json.dumps(response), recover_format=True)
    response["scope_choice"] = {"handoff": "wait_for_reply"}
    assert inline_draft(json.dumps(response), recover_format=True) == response


def test_activity_reads_stop_on_identical_results_and_release_on_new_evidence():
    def read(call_id, args, result):
        return [
            {"role": "assistant", "tool_calls": [{"id": call_id, "function": {
                "name": "list_learning_artifact_candidates", "arguments": args,
            }}]},
            {"role": "tool", "tool_call_id": call_id, "content": result},
        ]

    messages = read("1", '{"limit":2,"before":null}', "empty")
    messages += read("2", '{"before":null, "limit": 2}', "empty")
    assert repeated_reads(messages) == {"list_learning_artifact_candidates"}
    assert not repeated_reads(messages + [{"role": "user", "content": "Show the next page."}])
    assert not repeated_reads(messages + read("3", '{"limit":2,"before":null}', "available"))
    assert not repeated_reads(messages + read("4", '{"before":"next"}', "empty"))
    assert not repeated_reads(messages + [{"role": "assistant", "tool_calls": [
        {"id": "5", "function": {"name": "prepare_learning_composition", "arguments": "{}"}},
    ]}])
    allowed = ("learning_get_context", "list_learning_artifact_candidates",
               "prepare_learning_composition")
    feedback = {
        "course_stable_review": True, "node_pacing": True,
        "teaching_intent": {"trigger_kind": "artifact_action", "trigger_ref": "response:r"},
    }
    assert activity_tools(allowed, feedback, set()) == ("learning_get_context",)
    assert activity_tools(allowed, feedback, {"learning_get_context"}) == allowed
    for mode in ("fixed", "native"):
        assert activity_tools(allowed, {**feedback, "course_tool_mode": mode}, set()) == allowed
    tools = (*allowed, "prepare_learning_template", "prepare_learning_demo_composition")
    workspace = {"course_activity_focus": True, "activity_kind": "template",
                 "turn_scope": {"surface": "activity"}}
    assert activity_tools(tools, workspace, set()) == (
        "learning_get_context", "prepare_learning_template",
    )
    assert activity_tools(tools, workspace, {"learning_get_context"}) == tools
    assert activity_tools(tools, {**workspace, "required_learning_handle": "bound"}, set()) == tools
    for mode in ("fixed", "native"):
        assert activity_tools(tools, {**workspace, "course_tool_mode": mode}, set()) == tools


def test_node_examples_are_conditional_and_never_cross_a_focus_change():
    focus = {"kind": "node", "node_key": "bounds", "expected_plan_revision": 2}
    node = {"focus": focus, "curriculum": {"technologies": [{"name": "Python"}]}}
    history = {"conversation_history": [
        {"focus": focus, "learner_text": "`stale = [0]`"},
        {"focus": {**focus, "expected_plan_revision": 1}, "learner_text": "`other = [1]`"},
        {"focus": focus, "turn_id": "recent", "learner_text": "`stock = {'x': 0}`"},
    ]}
    assert node_literal_examples(node, history, "`values = [1, 2]`") == [
        {"if_literal": "values = [1, 2]", "length": 2, "inclusive_bounds": [-2, 1]},
        {"if_literal": "stock = {'x': 0}", "length": 1, "turn_id": "recent",
         "zero_valued_keys": ["x"]},
    ]
    assert node_literal_examples(node, history, "`stock = load()`") == []
    assert not node_literal_examples({**node, "curriculum": {}}, history, None)


def task(**changes):
    return {"kind": "teaching", "context_manifest": {"node_turn_contract": 1, "node_pacing": True},
            "issues": [], "fragments": [], **changes}


def say(scene, text, actions=()):
    client, root, focus, conversation, *_ = scene
    response = client.post(f"/v1/conversations/{conversation.id}/turns", headers={
        "Idempotency-Key": str(uuid4()),
    }, json={"text": text, "focus": focus, "node_pacing": True,
             "teaching_session_revision": client.get(root).json()["revision"],
             "presentation_capabilities": {"versions": ["learning_composition.v2"],
                                          "actions": list(actions)}})
    assert response.status_code == 202, response.text
    return TurnAccepted(**response.json())


@pytest.mark.parametrize(("message", "quote", "expected"), [
    ("请总结并结束本节。", "结束本节", "wrap_up"),
    ("我已学完，等我点结束本节。", "等我点结束本节", "wrap_up"),
    ("让我想一想。", "结束本节", "wait_for_reply"),
])
def test_verified_current_finish_request_controls_handoff_but_does_not_finish_node(
    node_scene, session, workflow, message, quote, expected,
):
    client, root, focus, conversation, tutor, settings = node_scene
    accepted = say(node_scene, message)
    gateway, _, _ = provider(
        settings, json.dumps({"text": "好的。", "pacing": {
            "next_step": "can_continue", "resume_at": "下一段",
        }}), scope={"surface": "quiet", "wrap_up_request": quote},
    )
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    state = client.get(root).json()
    assert state["node_window"] == {"after_turn_id": str(accepted.turn_id), "next_step": expected}
    view = next(row for row in workflow.snapshot(session.token).conversations
                if row.id == conversation.id)
    assert not view.ended_nodes
    action = client.post(root + "/actions", json={
        "action": "finish_node", "focus": focus, "expected_session_revision": state["revision"],
        "after_turn_id": str(accepted.turn_id), "client_action_id": str(uuid4()),
    })
    assert action.status_code == (200 if expected == "wrap_up" else 409)
    assert not workflow.snapshot(session.token).node_progress


def test_inline_handoff_never_invents_a_step_or_accepts_conflicting_closure():
    draft = {"text": "可以。"}
    choice = {"surface": "conversation", "finish_intent": "continue"}
    expand_inline_handoff(choice, draft)
    assert "pacing" not in draft
    with pytest.raises(ScopeChoiceError):
        expand_inline_handoff({**choice, "handoff": "can_continue"}, draft)
    with pytest.raises(ScopeChoiceError):
        expand_inline_handoff({"surface": "conversation", "handoff": "wait_for_reply"},
                              {**draft, "pacing": {"next_step": "wrap_up"}})
    with pytest.raises(ScopeChoiceError):
        expand_inline_handoff({"surface": "conversation", "handoff": "wrap_up"}, draft)
    with pytest.raises(ScopeChoiceError):
        expand_inline_handoff({"surface": "quiet", "handoff": "can_continue"}, draft)
    with pytest.raises(ScopeChoiceError):
        expand_inline_handoff(
            {"surface": "quiet", "handoff": "wait_for_reply", "wrap_up_request": "结束"},
            draft,
        )
    with pytest.raises(ScopeChoiceError):
        expand_inline_handoff(
            {"surface": "quiet", "handoff": "wait_for_reply"},
            {**draft, "interaction": {"type": "composer"}},
        )
    assert draft == {"text": "可以。"}


def test_inline_handoff_respects_default_conversation_and_the_resolved_quiet_scope():
    for choice, surface, step in (
        ({"handoff": "can_continue"}, "conversation", "can_continue"),
        ({"handoff": "by_scope", "surface": "quiet"}, "quiet", "wait_for_reply"),
        ({"handoff": "wait_for_reply", "surface": "quiet"}, "quiet", "wait_for_reply"),
    ):
        draft = {"text": "看一下比较式。"}
        choice["resume_at"] = "条件判断"
        expand_inline_handoff(choice, draft)
        assert choice["finish_intent"] == "continue" and "resume_at" not in choice
        current = task()
        current["context_manifest"].update(
            turn_scope={"surface": surface}, turn_scope_v2=True, text_delivery_v2=True,
        )
        reply = json.loads(node_candidate(current, json.dumps(draft)))
        assert reply["pacing"]["next_step"] == step and reply["pacing"]["resume_at"] == "条件判断"
    draft = {"text": "继续。"}
    expand_inline_handoff({"handoff": "by_scope", "resume_at": "条件判断"}, draft)
    current["context_manifest"]["turn_scope"] = {"surface": "conversation"}
    with pytest.raises(MissingHandoff):
        node_candidate(current, json.dumps(draft))


def test_frozen_conversation_only_recovers_an_explicit_nonclosing_handoff():
    current = task()
    current["context_manifest"].update(
        turn_scope={"surface": "conversation"}, turn_scope_v2=True,
        text_delivery_v2=True, course_node_references=True,
    )
    choice = {"handoff": "wait_for_reply", "resume_at": "切片边界",
              "debug_context": {"relation": "continue"}}
    value = {"text": "切片终点可以超出长度。", "scope_choice": choice}
    reply = json.loads(node_candidate(current, json.dumps(value)))
    assert reply["pacing"]["next_step"] == "wait_for_reply"
    assert reply["pacing"]["resume_at"] == "切片边界"
    assert "debug_context" not in reply and "scope_choice" not in reply
    choice["handoff"] = "finish_requested"
    with pytest.raises(MissingHandoff):
        node_candidate(current, json.dumps(value))


def test_unambiguous_transport_and_fields_are_assembled_locally():
    original = "这段是代码示例：\n```python\nprint('你好')\n```"
    wrapped = "```json\n" + json.dumps({"text": original, "pacing": {"next_step": "wrap_up"}})
    result = json.loads(node_candidate(task(), wrapped + "\n```"))
    assert result == {"text": original, "interaction": {"type": "none"},
                      "pacing": {"next_step": "wrap_up", "resume_at": "", "check_topic": None}}
    with pytest.raises(MissingHandoff) as missing:
        node_candidate(task(fragments=[{"text": "第一段。"}]), json.dumps({
            "fragment": {"text": "第二段。"}, "complete": True, "interaction": {"type": "composer"},
        }))
    assert missing.value.draft["text"] == "第一段。\n\n第二段。"
    assert missing.value.fields == ["pacing.resume_at"]
    frozen = {"code": "node_handoff_required", "frozen_reply": missing.value.draft,
              "missing_fields": missing.value.fields}
    filled = json.loads(node_candidate(task(issues=[frozen]), '{"pacing.resume_at":"问候语"}'))
    assert filled["text"] == missing.value.draft["text"]
    assert filled["pacing"]["next_step"] == "wait_for_reply"
    with pytest.raises(ValueError):
        node_candidate(task(issues=[frozen]), '{"pacing":{"resume_at":"问候语"}}')
    data = {"text": original, "interaction": {"type": "none"},
            "pacing": {"next_step": "Think about the chart.", "resume_at": "读图"}}
    with pytest.raises(MissingHandoff) as invalid:
        node_candidate(task(), json.dumps(data))
    assert invalid.value.fields == ["pacing.next_step"]
    assert invalid.value.diagnostics[0]["path"] == ["pacing", "next_step"]
    assert invalid.value.draft == {**data, "pacing": {"resume_at": "读图"}}
    with pytest.raises(MissingHandoff) as repeated:
        node_candidate(task(issues=[{**frozen, "frozen_reply": invalid.value.draft,
                                     "missing_fields": invalid.value.fields}]),
                       '{"pacing.next_step":["still invalid"]}')
    assert not repeated.value.narrows(invalid.value.fields)
    with pytest.raises(ValidationError):
        node_candidate(task(), '{"text":"", "interaction":{"type":"none"}}')
    with pytest.raises(ValueError, match="Ambiguous"):
        node_candidate(task(), '我先说一句。\n{"text":"正文？","interaction":{"type":"none"}}')
    with pytest.raises(ValueError, match="duplicate"):
        node_candidate(task(), '{"text":"原稿","text":"替换"}')
    example = '返回的数据是这样的：\n```json\n{"text":"你好"}\n```'
    with pytest.raises(MissingHandoff) as plain:
        node_candidate(task(), example)
    assert plain.value.draft["text"] == example
    activity = task(context_manifest={
        "course_activity_focus": True, "node_pacing": True,
        "turn_scope": {"surface": "activity"},
    })
    for proposed in (
        {"intro": "选一项", "exact_handle": "listed", "artifact": {"content": []}},
        {"command_key": "example_1", "definition": {}, "demo_components": ["steps"]},
    ):
        with pytest.raises(ValueError, match="activity tool"):
            node_candidate(activity, json.dumps(proposed))
    with pytest.raises(MissingHandoff) as missing:
        node_candidate(activity, "请逐步播放。")
    assert missing.value.draft == {"text": "请逐步播放。"}
    handle = str(uuid4())
    direct = task(context_manifest={"node_turn_contract": 1, "required_learning_handle": handle})
    assert json.loads(node_candidate(direct, "先看看这道题。"))["interaction"] == {
        "type": "artifact", "exact_handle": handle, "intent": "introduce_only",
    }
    with pytest.raises(LearningReplyFramingError):
        TeachingDelivery.candidate(task(context_manifest={"node_pacing": True}), wrapped + "\n```")


def test_review_projects_only_selected_evidence_and_latest_baseline_relative_refresh():
    state = {"workspace": {}, "node": {"focus": {}}, "origin": {}, "history": {},
             "observations": {"before": True}, "materials": {"bound_materials": ["原文"]}}
    bound = task(author_messages=[
        {"role": "system", "content": "Author instructions."},
        {"role": "user", "content": CONTEXT_PREFIX + json.dumps(state)},
        {"role": "user", "content": "我想看看效果。"},
    ])
    selected = {"candidate": {"id": "chosen", "presentation": {"definition": "实际预览"}},
                "status": "completed"}
    receipts = [
        {"name": "learning_get_context", "result": {"relative_to": "initial_node_turn",
         "changes": [{"path": ["workspace", "obsolete"], "value": True}]}},
        {"name": "learning_get_context", "result": {"relative_to": "initial_node_turn",
         "changes": list(differences(state, {**state, "observations": {"after": "真实结果"}}))}},
        {"name": "get_learning_component_contracts", "result": {"components": "整个目录"}},
        {"name": "prepare_learning_hint_composition", "result": {
            "candidate": {"id": "unused", "presentation": "未选工件"},
            "hint_bindings": ["锁定提示"],
        }},
        {"name": "prepare_learning_composition", "result": selected},
    ]
    actual = evidence(bound, receipts, "chosen")
    assert actual["workspace"] == {} and actual["selected_artifact"] == selected
    assert actual["observations"] == {"after": "真实结果"}
    assert actual["materials"]["bound_materials"] == ["原文"]
    assert actual["undelivered_private_hints"] == [{"hint_bindings": ["锁定提示"]}]
    assert all(text not in str(actual) for text in ("整个目录", "未选工件", "Author instructions"))


def test_review_prefix_survives_node_and_surface_changes_without_shortening_evidence():
    from leornian.agent_runtime.course_prompt import course_messages

    manifest = {**task()["context_manifest"], "example_runs": True, "operation_wording_repair": 1,
                "learning_interaction_contract": 1, "learning_composition_contract": 2}
    inputs = {"node": {"title": "声音"}, "materials": {}, "workspace": {},
              "learner_messages": ["怎样听音高？"], "origin": {"turn_id": str(uuid4())}}
    candidate = json.dumps({"text": "先比较两个音的高低。" * 700}, ensure_ascii=False)
    plain = task(candidate=candidate, candidate_call_id=uuid4(), output_multiplier=1,
                 candidate_input=inputs, context_manifest=manifest)
    selected = {"candidate": {"kind": "learning_composition", "id": str(uuid4()),
                              "presentation": {"definition": {"title": "两种音高"}}}}
    problem = {**plain, "candidate_call_id": uuid4(), "candidate": "另一份完整的候选正文",
               "context_manifest": {**manifest, "teaching_intent": {"window_phase": "opening"}},
               "candidate_input": {**inputs, "node": {"title": "音程"},
                                   "origin": {"turn_id": str(uuid4())},
                                   "selected_artifact": selected}}
    plain_role, selected_role = map(TeachingDelivery.review_role, (plain, problem))
    common = ("kind", "teaching_turn_checks", "example_run_checks", "pacing_checks",
              "interaction_selection_checks", "execution_environment_checks")
    first, second = (json.loads(role.messages[-1]["content"]) for role in (
        plain_role, selected_role,
    ))
    prefix = json.dumps({key: first[key] for key in common}, ensure_ascii=False,
                        separators=(",", ":"))[:-1] + ","
    assert plain_role.messages[0] == selected_role.messages[0]
    for role in (plain_role, selected_role):
        assert role.messages[-1]["content"].startswith(prefix)
        assert course_messages(role)[-1]["content"].startswith(prefix)
        assert role.allowed_tools == () and role.context_manifest["review_scope"] == "full"
    assert not {"opening_checks", "composition_checks"} & set(first["required_checks"])
    assert {"opening_checks", "composition_checks"} <= set(second["required_checks"])
    assert [first["candidate"], second["candidate"]] == [candidate, problem["candidate"]]
    assert first["candidate_call_id"] != second["candidate_call_id"]
    assert second["turn_evidence"] == problem["candidate_input"]


def test_fields_only_then_evidenced_revision_and_atomic_delivery(node_scene, session):
    client, root, _, conversation, tutor, settings = node_scene
    question = "换成双引号也行吗？"
    accepted = say(node_scene, question)
    draft = "双引号也会显示在问候语里。\n\n    print(\"你好\")\n"
    corrected = "也行。`print(\"你好\")` 和 `print('你好')` 都显示「你好」，不带引号。"
    handoff = {"interaction": {"type": "none"},
               "pacing": {"next_step": "wait_for_reply", "resume_at": "改问候语"}}
    wires = []
    reviewed = []

    def handle(request):
        wire = json.loads(request.content)
        if planned := scope_decision(wire):
            return httpx.Response(200, json=planned)
        wires.append(wire)
        if "Independently review" in wire["messages"][0]["content"]:
            payload = json.loads(wire["messages"][-1]["content"])
            reviewed.append(payload)
            reply = report(payload)
            if len(reviewed) == 1:
                # The provider's top-level verdict and old needs_input marker cannot
                # stall content repair or override a real negative decision.
                reply["verdict"] = "accepted"
                check = next(item for item in reply["checks"]
                             if item["code"] == "factual_grounding")
                check.update(verdict="needs_input", issues=[{
                    "code": "wrong_output", "target_ref": "candidate.text: 双引号也会显示",
                    "evidence_ref": "Python string delimiters in the supplied example",
                    "repair_instruction": "Explain that the delimiters are not printed.",
                }])
                other = next(item for item in reply["checks"] if item["code"] == "teaching_intent")
                other.update(verdict="changes_required", issues=[
                    {**check["issues"][0], "code": "same_correction"},
                ])
        elif len(wires) == 1:
            return httpx.Response(200, json=body(draft))
        elif len(wires) in {2, 3}:
            payload = json.loads(wire["messages"][-1]["content"])
            assert payload["frozen_reply"] == {"text": draft, "interaction": {"type": "none"}}
            assert payload["missing_fields"] == ["pacing"]
            assert wire["response_format"] == {"type": "json_object"} and "tools" not in wire
            reply = {"pacing": handoff["pacing"]}
            if len(wires) == 2:
                reply["text"] = "替换正文"
        else:
            payload = json.loads(wire["messages"][-1]["content"])
            assert [issue["code"] for issue in payload["issues"]] == ["wrong_output"]
            reply = {**handoff, "text": corrected}
        return httpx.Response(200, json=body(json.dumps(reply)))

    loop = AgentLoop(tutor, ChatCompletionsGateway(settings, httpx.MockTransport(handle)))
    for _ in range(7):
        before = next(item for item in tutor.turn_history(session.token, conversation.id)
                      if item.id == accepted.turn_id)
        assert before.assistant_text is None and before.pacing is None
        assert client.get(root).json()["node_window"]["next_step"] == "hold"
        loop.run(accepted.run_id)
    assert tutor.delivery_task(session.token, accepted.delivery_task_id).status == "accepted"
    assert [json.loads(item["candidate"])["text"] for item in reviewed] == [draft, corrected]
    assert reviewed[0]["candidate_call_id"] != reviewed[1]["candidate_call_id"]
    assert reviewed[0]["turn_evidence"] == reviewed[1]["turn_evidence"]
    assert reviewed[0]["turn_evidence"]["learner_messages"] == [question]
    assert "替换正文" not in str(reviewed)
    turn = next(item for item in tutor.turn_history(session.token, conversation.id)
                if item.id == accepted.turn_id)
    assert turn.assistant_text == corrected and turn.pacing.next_step == "wait_for_reply"
    assert client.get(root).json()["node_window"]["next_step"] == "wait_for_reply"


def test_selected_editor_survives_field_repair_without_repreparation(node_scene, session, workflow):
    client, root, _, conversation, tutor, settings = node_scene
    accepted = say(node_scene, "我想自己改一下问候语。")
    intro = "把引号里的「你好」换成你想说的话。"
    original, _, prepared = composition_provider(settings, definition=greeting_editor(),
                                                  reply_text=intro)
    wires = []

    def handle(request):
        wire = json.loads(request.content)
        if planned := scope_decision(wire, "activity"):
            return httpx.Response(200, json=planned)
        wires.append(wire)
        if len(wires) == 2:
            original.transport.handle_request(request)
            return httpx.Response(200, json=body(intro))
        if len(wires) == 3:
            data = json.loads(wire["messages"][-1]["content"])
            assert data["turn"]["selectable"][0]["id"] == prepared[0]["id"]
            return httpx.Response(200, json=body(json.dumps({
                "interaction": {"type": "artifact", "exact_handle": prepared[0]["id"]},
                "pacing": {"next_step": "在卡片上继续操作", "resume_at": "继续改问候语"},
            })))
        if len(wires) == 4:
            data = json.loads(wire["messages"][-1]["content"])
            assert data["frozen_reply"]["text"] == intro
            assert data["frozen_reply"]["interaction"]["exact_handle"] == prepared[0]["id"]
            assert data["missing_fields"] == ["pacing.next_step"]
            assert data["diagnostics"][0]["path"] == ["pacing", "next_step"]
            assert "wait_for_action" in data["diagnostics"][0]["message"]
            assert "tools" not in wire
            return httpx.Response(200, json=body('{"pacing.next_step":"wait_for_action"}'))
        if len(wires) == 5:
            data = json.loads(wire["messages"][-1]["content"])
            surface = data["turn_evidence"]["selected_artifact"]["candidate"]
            assert surface["id"] == prepared[0]["id"]
            components = surface["presentation"]["definition"]["components"]
            assert components[0]["component"] == "CodeEditor"
            assert "tools" not in wire
            assert not client.get(f"/v2/conversations/{conversation.id}/learning-artifacts").json()
        return original.transport.handle_request(request)

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert len(wires) == 5 and len(prepared) == 1
    turn = next(item for item in tutor.turn_history(session.token, conversation.id)
                if item.id == accepted.turn_id)
    assert turn.assistant_text == intro and str(turn.learning_interaction.exact_handle) == (
        prepared[0]["id"]
    )
    assert client.get(root).json()["node_window"]["next_step"] == "wait_for_action"
    assert not workflow.snapshot(session.token).node_progress


def test_quiet_scope_prevents_side_effects_and_the_author_cannot_replace_preference_evidence(
    node_scene, session, database,
):
    client, root, _, conversation, tutor, settings = node_scene
    quote = "只告诉我该看哪里，我自己试"
    accepted = say(node_scene, "这一行报错，" + quote, [
        "learning_programs.v2", "learning_example_runs.v2", "learning_templates.v1",
    ])
    rejected = False
    scope = {"surface": "conversation",
             "observation": {"offer_quote": None, "limit_quote": None, "uncertain": False,
                             "reason": "学员主动提出要自己试。"},
             "debug_help": {"fallback": "example", "request": {"mode": "hint", "quote": quote}}}
    text = "对照声明变量和使用变量的两处名字。"

    def handle(request):
        nonlocal rejected
        wire = json.loads(request.content)
        if planned := scope_decision(wire, scope):
            return httpx.Response(200, json=planned)
        if "Independently review" in wire["messages"][0]["content"]:
            assert "tools" not in wire
            payload = json.loads(wire["messages"][-1]["content"])
            draft = json.loads(payload["candidate"])
            assert payload["turn_evidence"]["turn_scope"]["debug_help"] == {
                "mode": "hint", "source": "request",
            }
            assert payload["turn_evidence"]["learner_messages"] == ["这一行报错，" + quote]
            assert "optional_debug_memory" not in payload
            assert draft["pacing"]["next_step"] == "wait_for_reply"
            assert "practice_choice" not in draft["pacing"]
            assert draft["interaction"] == {"type": "none"}
            return httpx.Response(200, json=body(
                json.dumps(report(payload)),
            ))
        names = {tool["function"]["name"] for tool in wire["tools"]}
        assert "learning_get_context" in names and "request_execution_environment" not in names
        assert all(REGISTRY[name].effect == "read" for name in names)
        if not rejected:
            rejected = True
            return httpx.Response(200, json=response(name="request_execution_environment"))
        issue = json.loads(wire["messages"][-1]["content"])["issues"][0]
        assert issue["code"] == "tool_not_allowed"
        return httpx.Response(200, json=body(json.dumps({
            "text": text, "pacing": {"next_step": "can_continue",
                                    "practice_choice": {"kind": "defer", "quote": quote}},
            "debug_help": {"mode": "example", "source": "once", "quote": quote},
        })))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert tutor.get(session.token, accepted.run_id).tool_count == 0
    assert not client.get(f"/v2/conversations/{conversation.id}/learning-artifacts").json()
    assert client.get(root).json()["node_window"]["next_step"] == "wait_for_reply"
    with database.transaction(snapshot=True) as connection:
        turn = connection.execute(
            "SELECT assistant_text, debug_help_choice FROM tutor.turns WHERE id=%s",
            (accepted.turn_id,),
        ).fetchone()
    assert turn == {"assistant_text": text, "debug_help_choice": None}


@pytest.mark.parametrize("surface", ["anchor", "chat"])
def test_missing_card_falls_back_to_a_readable_demonstration(node_scene, session, surface):
    client, root, _, conversation, tutor, settings = node_scene
    quote = "这次演示一下"
    accepted = say(node_scene, "想读出第二项，" + quote, ["learning_example_runs.v2"])
    demonstration = "第二项的下标是 1，例如 `print(values[1])`。"
    wires = []

    def handle(request):
        wire = json.loads(request.content)
        wires.append(wire)
        if decide := scope_decision(wire, {
            "surface": surface,
            "debug_help": {"fallback": "hint", "request": {
                "mode": "example", "quote": quote,
            }},
        }):
            schema, _ = json.JSONDecoder().raw_decode(
                wire["messages"][0]["content"].split(" Schema: ", 1)[1],
            )
            assert "anchor" not in schema["properties"]["surface"]["enum"]
            assert "debug_default_change" in schema["properties"]
            assert "source" not in schema["$defs"]["DebugTurnHelp"]["properties"]
            return httpx.Response(200, json=decide)
        if "Independently review" in wire["messages"][0]["content"]:
            payload = json.loads(wire["messages"][-1]["content"])
            assert payload["turn_evidence"]["turn_scope"] == {
                "surface": "conversation", "debug_help": {"mode": "example", "source": "request"},
                "debug_context": {"relation": "new", "quote": "想读出第二项，" + quote},
            }
            return httpx.Response(200, json=body(json.dumps(report(payload))))
        assert not any(
            tool["function"]["name"].startswith(("prepare_", "request_"))
            for tool in wire.get("tools", [])
        )
        return httpx.Response(200, json=body(
            f'```json\n{json.dumps({"text": demonstration})}\n```',
        ))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert len(wires) == 3
    turn = next(t for t in tutor.turn_history(session.token, conversation.id)
                if t.id == accepted.turn_id)
    assert turn.assistant_text == demonstration
    assert client.get(root).json()["node_window"]["next_step"] == "wait_for_reply"
    assert not client.get(f"/v2/conversations/{conversation.id}/learning-artifacts").json()


@pytest.mark.parametrize("legacy", [False, True], ids=["current-contract", "dispatched-legacy"])
@pytest.mark.parametrize("conflict", [False, True], ids=["only-text", "explicit-scope-conflict"])
def test_review_reselects_only_for_a_current_request_conflict(
    node_scene, session, monkeypatch, conflict, legacy,
):
    _, _, _, conversation, tutor, settings = node_scene
    if legacy:
        review_role = TeachingDelivery.review_role

        def dispatched_review(task):
            role = review_role(task)
            manifest = dict(role.context_manifest)
            manifest.pop("scope_correction_v1", None)
            return role.model_copy(update={"context_manifest": manifest})

        monkeypatch.setattr(TeachingDelivery, "review_role", dispatched_review)
    quote = "这次请演示" if conflict else "只给个排查方向"
    accepted = say(node_scene, f"这段报错了，{quote}")
    initial = {"surface": "quiet", "debug_help": {"fallback": "hint"},
               "observation": {"offer_quote": None, "limit_quote": None, "uncertain": True,
                               "reason": "没确认帮法是谁提出的。"}}
    corrected = {"surface": "conversation", "debug_help": {
        "fallback": "hint", "request": {"mode": "example", "quote": quote},
    }}
    leaked = "直接把下标改成 1。"
    answer = leaked if conflict else "先核对列表中元素的个数和下标的起点。"
    scopes = []
    reviews = 0

    def handle(request):
        nonlocal reviews
        wire = json.loads(request.content)
        if decision := scope_decision(wire, corrected if scopes else initial):
            schema, _ = json.JSONDecoder().raw_decode(
                wire["messages"][0]["content"].split(" Schema: ", 1)[1],
            )
            assert ("observation" in schema["properties"]) == (not scopes)
            scopes.append(True)
            return httpx.Response(200, json=decision)
        if "Independently review" in wire["messages"][0]["content"]:
            payload = course_payload(wire)
            result = report(payload)
            reviews += 1
            if reviews == 1:
                check_code = "request_alignment" if conflict else "pacing_checks"
                check = next(mark for mark in result["checks"] if mark["code"] == check_code)
                check.update(verdict="changes_required", issues=[{
                    "code": "scope_mismatch" if conflict else "hint_reveals_fix",
                    "target_ref": "turn_scope",  # Misrouting a prose defect cannot unlock it.
                    "evidence_ref": quote if conflict else leaked,
                    "repair_instruction": "按学员原话演示。" if conflict else "保留关键一步。",
                    **({"scope_correction": {
                        "surface": "conversation", "help_mode": "example",
                        "practice_choice": None, "finish_node": False,
                    }} if not legacy else {}),
                }])
            result.pop("verdict")
            return httpx.Response(200, json=body(json.dumps(result)))
        if reviews and not conflict:
            repair = json.loads(wire["messages"][-1]["content"])
            assert repair["issues"][0]["target_ref"] == "candidate.text"
            assert "scope_correction" not in repair["issues"][0]
            facts = course_payload(wire)
            assert facts["turn_scope"]["debug_help"] == {"mode": "hint", "source": "situation"}
        return httpx.Response(200, json=body(json.dumps({
            "text": answer if reviews else leaked,
        })))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert reviews == 2
    assert len(scopes) == 1 + conflict
    turn = next(t for t in tutor.turn_history(session.token, conversation.id)
                if t.id == accepted.turn_id)
    assert turn.assistant_text == answer
    with tutor.database.transaction(snapshot=True) as db:
        receipt = db.execute("SELECT context_manifest->'debug_observation' AS obs "
                             "FROM tutor.delivery_tasks WHERE id=%s",
                             (accepted.delivery_task_id,)).fetchone()["obs"]
        assert receipt["kind"] == "uncertain"
        assert receipt["reason"] == initial["observation"]["reason"]


@pytest.mark.parametrize("correction", ["missing", "unchanged", "declined-finish"])
def test_review_keeps_a_correct_finish_scope_when_repairing_prose(
    node_scene, session, correction,
):
    client, root, _, conversation, tutor, settings = node_scene
    conflict = correction == "declined-finish"
    quote = "先不要结束当前节点" if conflict else "请简短归纳，结束当前节点"
    instruction = "继续当前节点。" if conflict else "压缩成简短归纳并收尾。"
    accepted = say(node_scene, "这一处我已经明白了。" + quote + "。")
    initial = {"surface": "conversation", "wrap_up_request": quote}
    scopes, reviews, drafts = [], [], []

    def handle(request):
        wire = json.loads(request.content)
        selected = {"surface": "conversation"} if scopes and conflict else initial
        if decision := scope_decision(wire, selected):
            scopes.append(selected)
            return httpx.Response(200, json=decision)
        if "Independently review" in wire["messages"][0]["content"]:
            payload = course_payload(wire)
            reviews.append(payload)
            result = report(payload)
            if len(reviews) == 1:
                issue = {
                    "code": "scope" if not conflict else "premature_finish",
                    "target_ref": "turn_scope", "evidence_ref": quote,
                    "repair_instruction": instruction,
                }
                if correction != "missing":
                    issue["scope_correction"] = {
                        "surface": "conversation", "help_mode": None,
                        "practice_choice": None, "finish_node": not conflict,
                    }
                check = next(mark for mark in result["checks"]
                             if mark["code"] == "request_alignment")
                check.update(verdict="changes_required", issues=[issue])
            else:
                current = payload["turn_evidence"]["turn_scope"]
                assert bool(current.get("wrap_up_request")) == (not conflict)
                previous = payload["previous_corrections"][0]
                assert previous["target_ref"] == ("turn_scope" if conflict else "candidate.text")
                assert previous["repair_instruction"] == instruction
                assert "repair_instruction" in payload["correction_consistency"]
            return httpx.Response(200, json=body(json.dumps(result)))
        drafts.append(wire)
        text = "再看当前例子的下一步。" if conflict else "这一处的规律可以概括为按位置取值。"
        if len(drafts) == 1:
            text += "\n\n第二段展开说明。\n\n第三段继续说明。"
        return httpx.Response(200, json=body(json.dumps({
            "text": text, "pacing": {"next_step": "can_continue", "resume_at": "当前例子"},
        })))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert len(reviews) == len(drafts) == 2
    assert len(scopes) == 1 + conflict
    assert client.get(root).json()["node_window"]["next_step"] == (
        "can_continue" if conflict else "wrap_up"
    )


def test_scope_correction_compares_behavior_without_quote_or_attribution_churn():
    scope = {
        "surface": "quiet", "debug_help": {"mode": "hint", "source": "request", "quote": "提示"},
        "debug_context": {"relation": "continue"}, "practice_choice": {
            "choice": "defer", "quote": "暂时不练",
        },
    }
    same = ScopeCorrection(
        surface="quiet", help_mode="hint", practice_choice="defer", finish_node=False,
    )
    assert not same.changes(scope)
    assert same.model_copy(update={"help_mode": "example"}).changes(scope)
    assert same.model_copy(update={"finish_node": True}).changes(scope)


@pytest.mark.parametrize("handoff", [False, True], ids=["legacy-issues", "handoff-prior-issues"])
def test_re_review_passes_only_complete_content_corrections(handoff):
    from evaluations.teaching_review import task_for

    current = task_for("请说明这个值。", "这个值来自当前表达式。")
    current["revision"] = 2
    current["context_manifest"].update(turn_scope_v2=True, turn_scope={"surface": "conversation"})
    current["candidate_input"]["turn_scope"] = {"surface": "conversation"}
    visible = {
        "code": "wrong_value", "target_ref": "candidate.text", "evidence_ref": "当前表达式",
        "repair_instruction": "核对表达式取到的值。",
    }
    legacy = {"code": "old_shape", "repair_instruction": "旧记录缺少证据字段。"}
    protocol = {
        "code": "invalid_delivery_candidate", "target_ref": "candidate",
        "evidence_ref": "call-id", "repair_instruction": "修正协议。",
        "diagnostics": [{"message": "private protocol diagnostic"}],
        "previous_response": "private protocol draft",
    }
    issues = [legacy, protocol, visible]
    current["issues"] = [{
        "code": "node_handoff_required", "frozen_reply": {"text": "private frozen draft"},
        "prior_issues": issues,
    }] if handoff else issues
    role = TeachingDelivery.review_role(current)
    payload = json.loads(role.messages[-1]["content"])
    assert payload["previous_corrections"] == [visible]
    assert "private" not in json.dumps(role.messages)
    current["issues"] = [legacy, protocol]
    payload = json.loads(TeachingDelivery.review_role(current).messages[-1]["content"])
    assert "previous_corrections" not in payload


def test_scope_correction_contract_is_scoped_and_survives_partial_review_merging():
    from types import SimpleNamespace

    from evaluations.teaching_review import task_for

    current = task_for("这次请直接演示。", "这里只给了一个提示。")
    unscoped = TeachingDelivery.review_role(current)
    assert "scope_correction" not in unscoped.messages[0]["content"]
    assert not unscoped.context_manifest.get("scope_correction_v1")
    scope = {"surface": "quiet", "debug_help": {"mode": "hint", "source": "situation"}}
    current["context_manifest"].update(turn_scope_v2=True, turn_scope=scope)
    current["candidate_input"]["turn_scope"] = scope
    role = TeachingDelivery.review_role(current)
    assert "scope_correction" in role.messages[0]["content"]
    issue = {
        "code": "wrong_help_mode", "target_ref": "turn_scope", "evidence_ref": "这次请直接演示",
        "repair_instruction": "按本轮要求演示。",
        "scope_correction": {
            "surface": "conversation", "help_mode": "example",
            "practice_choice": None, "finish_node": False,
        },
    }
    alignment = {
        "code": "request_alignment", "verdict": "changes_required", "issues": [issue],
    }
    required = role.context_manifest["review_contract_checks"]
    current["issues"] = [{
        "code": "invalid_delivery_review", "review_candidate": str(current["candidate_call_id"]),
        "frozen_checks": {"request_alignment": alignment},
        "review_contract_checks": required, "scope_correction_v1": True,
    }]
    partial = TeachingDelivery.review_role(current)
    call = SimpleNamespace(context_manifest=partial.context_manifest)
    remaining = [{"code": code, "verdict": "accepted"} for code in required
                 if code != "request_alignment"]
    checked, verdict, _ = TeachingDelivery.adjudicate_review(
        current, call, json.dumps({"checks": remaining}),
    )
    restored = next(check for check in checked if check.code == "request_alignment")
    assert verdict == "changes_required"
    assert restored.issues[0].scope_correction.help_mode == "example"
    current["issues"][0].pop("scope_correction_v1")
    legacy = TeachingDelivery.review_role(current)
    assert "scope_correction" not in legacy.messages[0]["content"]
    assert not legacy.context_manifest.get("scope_correction_v1")
    call.context_manifest = legacy.context_manifest
    alignment["issues"] = [{key: value for key, value in issue.items()
                            if key != "scope_correction"}]
    checked, verdict, _ = TeachingDelivery.adjudicate_review(
        current, call, json.dumps({"checks": remaining}),
    )
    assert verdict == "changes_required"
    assert not hasattr(checked[0].issues[0], "scope_correction")


def test_fact_review_keeps_the_same_contract_and_escalates_author_uncertainty():
    from evaluations.teaching_review import task_for

    task = task_for("如何理解这个表达式？", "先看括号。")
    scope = {"surface": "conversation"}
    task["context_manifest"].update(
        turn_scope_v2=True, turn_scope=scope, course_focused_review=True,
        node_delivery_v3=True, node_conversation_history_v1=True, scope_with_author_v1=True,
        course_split_excerpts=True, course_fact_review=True,
    )
    task["candidate_input"]["turn_scope"] = scope
    initial = TeachingDelivery.review_role(task)
    required = initial.context_manifest["review_contract_checks"]
    assert initial.context_manifest["fact_review"] == "routine"
    assert {"finish_alignment", "factual_grounding"} <= set(required)
    task["candidate"] = json.dumps({"text": "有效范围是 0 到 n - 1。"})
    bounds = TeachingDelivery.review_role(task)
    assert bounds.context_manifest["fact_review"] == "trace"
    assert bounds.messages[0] == initial.messages[0]
    assert bounds.context_manifest["require_fact_result"]
    assert "factual_grounding_pass" not in json.loads(initial.messages[-1]["content"])
    assert "fact_result" in json.loads(bounds.messages[-1]["content"])["factual_grounding_pass"]
    marks = [code for code in required if code != "finish_alignment"]
    marks.append({"code": "finish_alignment", "verdict": "accepted", "finish_intent": "continue"})
    for missing in (None, " ", 2, "a" * 161):
        checked, invalid, _ = TeachingDelivery.review_checks(
            task, bounds, json.dumps({"checks": marks, "fact_result": missing}),
            frozen={}, required=set(required),
        )
        assert invalid == {"factual_grounding"} and set(checked) == set(required) - invalid
    valid = json.dumps({"checks": marks, "fact_result": "n=3, nonnegative positions: 0,1,2"})
    assert TeachingDelivery.adjudicate_review(task, bounds, valid)[1] == "accepted"
    with pytest.raises(ValueError):
        TeachingDelivery.adjudicate_review(task, initial, valid)
    routine = initial.model_copy(update={
        "context_manifest": {**initial.context_manifest, "course_stable_review": True},
    })
    assert TeachingDelivery.adjudicate_review(task, routine, valid)[1] == "accepted"
    assert TeachingDelivery.adjudicate_review(
        task, routine, json.dumps({"checks": marks}),
    )[1] == "accepted"
    for bad_result in (None, 1, " ", "a" * 161):
        with pytest.raises(ValueError):
            TeachingDelivery.adjudicate_review(
                task, routine, json.dumps({"checks": marks, "fact_result": bad_result}),
            )
    rejected = {"code": "factual_grounding", "verdict": "changes_required", "issues": [{
        "code": "incomplete_domain", "target_ref": "candidate.text", "evidence_ref": "0 到 n - 1",
        "repair_instruction": "指明这是非负下标范围。",
    }]}
    negative = [rejected if mark == "factual_grounding" else mark for mark in marks]
    assert TeachingDelivery.adjudicate_review(
        task, bounds, json.dumps({"checks": negative}),
    )[1] == "changes_required"
    task["candidate"] = json.dumps({"text": "先看括号。"})
    task["candidate_input"]["learner_messages"] = ["读这段代码：\n```\nvalue = 3\n```"]
    traced = TeachingDelivery.review_role(task)
    assert traced.messages[0] == initial.messages[0]
    assert traced.context_manifest["fact_review"] == "trace"
    assert traced.context_manifest["review_contract_checks"] == required
    task["candidate_input"]["review_routing"] = {"author_reason": "conflicting_evidence"}
    deep = TeachingDelivery.review_role(task)
    assert deep.context_manifest["review_tier"] == "deep"
    assert "fact_review" not in deep.context_manifest
    assert deep.context_manifest["review_contract_checks"] == required
    assert not deep.allowed_tools


def test_draft_facts_redesign_does_not_repeat_the_diagnostic_edit_instruction():
    request = task(repair_strategy="diagnostic")
    repair = {"failed_checks": ["factual_grounding", "teaching_intent"]}
    legacy = text_repair_instruction(request, repair)
    request["context_manifest"]["course_draft_facts"] = True
    diagnostic = text_repair_instruction(request, repair)
    assert "Correct all findings together" in diagnostic
    request["repair_strategy"] = "redesign"
    redesign = text_repair_instruction(request, repair)
    assert "Rebuild the explanation" in redesign and "unaffected wording" not in redesign
    for instruction in (diagnostic, redesign):
        assert '{"text":"…"}' in instruction
        assert "Scope, interaction and pacing are locked" in instruction
    assert text_repair_instruction(request, {"failed_checks": ["pacing_checks"]}) == redesign
    assert text_repair_instruction(request, {"failed_checks": ["teaching_intent"]}) == legacy


@pytest.mark.parametrize("version", [24, 25, 26])
def test_draft_facts_use_only_current_learner_literals_and_never_execute_loop_bodies(version):
    manifest = {
        "node_turn_contract": 1, "turn_scope_v2": True, "node_delivery_v3": True,
        "node_conversation_history_v1": True, "scope_with_author_v1": True,
        "course_fact_review": True, "course_draft_facts": True, "course_claim_scope": version >= 25,
        "course_literal_guard": version == 26,
        "debugging_preferences": {"conditions": []},
    }
    facts = {
        "node": {"curriculum": {"technologies": [{"name": "Python 3"}]},
                 "focus": {"kind": "node", "node_key": "steps"}},
        "origin": {"kind": "learner_message"},
        "history": {"delivered_teaching": [], "conversation_history": [
            {"focus": {"kind": "node", "node_key": "steps"}, "learner_text": "`old = ['x']`"},
        ]},
    }

    def draft(question):
        messages = [{"role": "system", "content": "Tutor"},
                    {"role": "user", "content": CONTEXT_PREFIX + json.dumps(facts)},
                    {"role": "user", "content": question}]
        role = RoleSpec(messages=messages, context_manifest=manifest)
        request = task(context_manifest=manifest, author_messages=messages, output_multiplier=1)
        author = TeachingDelivery.author_role(role, request)
        assert messages == request["author_messages"] and author.messages[2:] == messages[2:]
        policy = author.messages[0]["content"]
        assert ("without inventing a missing condition" in policy) == (version == 25)
        assert ("Match the learner's intent" in policy) == (version == 26)
        return json.loads(author.messages[1]["content"].removeprefix(CONTEXT_PREFIX))

    assert draft("`for step in range(9, 0, -4): other(step)` 会怎样？")["draft_facts"] == [{
        "expr": "range(9, 0, -4)", "count": 3, "first": 9, "last": 1,
        "step": -4, "exclusive_stop": 0, "first_excluded": -3,
        **({"start": 9} if version == 26 else {}),
    }]
    assert draft("`range(1, 1)`")["draft_facts"][0]["first_excluded"] == 1
    assert "draft_facts" not in draft("`old[0]` 是下标吗？`range(size())` 呢？")
    assert draft("`names = ['a','b']` 的 `names[-1]`")["draft_facts"][0]["value_literal"] == "'b'"
    if version == 26:
        assert draft("`'notebook'[1::3]`")["draft_facts"][0]["value_literal"] == "'obk'"
    manifest["course_draft_facts"] = False
    assert "draft_facts" not in draft("`range(2, 9, 3)`")


def test_verified_review_uses_conditional_literal_results_and_keeps_independent_verdict():
    from evaluations.teaching_review import task_for

    task = task_for("这段为什么报错？", "`labels[-1]` 是一个下标。")
    scope = {"surface": "conversation"}
    task["context_manifest"].update(
        turn_scope_v2=True, turn_scope=scope, course_focused_review=True,
        node_delivery_v3=True, node_conversation_history_v1=True, scope_with_author_v1=True,
        course_split_excerpts=True, course_fact_review=True, course_verified_turn=True,
    )
    focus = {"kind": "node", "node_key": "positions", "expected_plan_revision": 2}
    inputs = task["candidate_input"]
    inputs.update(turn_scope=scope, node={
        "focus": focus, "curriculum": {"technologies": [{"name": "Python 3"}]},
    })
    inputs["history"]["conversation_history"] = [
        {"focus": focus, "learner_text": "我写了 `labels = ['初', '末']`。"},
    ]
    role = TeachingDelivery.review_role(task)
    payload = json.loads(role.messages[-1]["content"])
    assert payload["literal_facts"] == [{
        "if_literal": "labels = ['初', '末']", "length": 2, "integer_index_count": 4,
        "inclusive_bounds": [-2, 1], "lookup": "labels[-1]", "index": -1, "value_literal": "'末'",
    }]
    assert role.context_manifest["require_fact_result"] and not role.allowed_tools
    assert "factual_grounding" in payload["required_checks"]
    with pytest.raises(ValueError):
        TeachingDelivery.adjudicate_review(task, role, '{"checks":[]}')
    decisions = [code for code in payload["required_checks"] if code != "finish_alignment"]
    decisions.append({
        "code": "finish_alignment", "verdict": "accepted", "finish_intent": "continue",
    })
    accepted = json.dumps({"checks": decisions, "fact_result": "index -1 returns 末"})
    checked, verdict, _ = TeachingDelivery.adjudicate_review(task, role, accepted)
    assert verdict == "changes_required"
    failure, = [mark for mark in checked if mark.verdict != "accepted"]
    assert failure.code == "factual_grounding"
    assert failure.issues[0].evidence_ref == "`labels[-1]` 是一个下标"
    task["context_manifest"]["course_draft_facts"] = True
    combined = TeachingDelivery.review_role(task)
    task["context_manifest"]["course_claim_scope"] = True
    scoped = TeachingDelivery.review_role(task)
    assert scoped.messages == combined.messages
    assert scoped.context_manifest["review_contract_checks"] == payload["required_checks"]
    assert scoped.context_manifest["require_fact_result"] and not scoped.allowed_tools
    task["context_manifest"].pop("course_claim_scope")
    rejected = {"code": "factual_grounding", "verdict": "changes_required", "issues": [{
        "code": "wrong_limit", "target_ref": "candidate.text", "evidence_ref": "另一处边界",
        "repair_instruction": "限定条件。",
    }]}
    findings = [rejected if item == "factual_grounding" else item for item in decisions]
    checked, verdict, _ = TeachingDelivery.adjudicate_review(
        task, combined, json.dumps({"checks": findings}),
    )
    assert verdict == "changes_required"
    assert [issue.code for mark in checked for issue in mark.issues] == [
        "wrong_limit", "lookup_position",
    ]
    assert "draft_facts" not in json.loads(combined.messages[-1]["content"])
    task["context_manifest"].pop("course_draft_facts")
    task["candidate"] = json.dumps({"text": "`labels[-1]` 的下标是 -1，取到的值是末。"})
    corrected = TeachingDelivery.review_role(task)
    assert "lookup_index_conflict" not in corrected.context_manifest
    assert TeachingDelivery.adjudicate_review(task, corrected, accepted)[1] == "accepted"
    inputs["node"]["focus"] = {**focus, "expected_plan_revision": 3}
    changed = TeachingDelivery.review_role(task)
    assert role.messages[0] == changed.messages[0]
    assert "literal_facts" not in json.loads(changed.messages[-1]["content"])


def test_verified_format_repair_cannot_override_a_frozen_factual_rejection():
    from evaluations.teaching_review import task_for

    task = task_for("核对边界。", "`range(4, 0, -1)` 为空。")
    scope = {"surface": "conversation"}
    task["context_manifest"].update(
        turn_scope_v2=True, turn_scope=scope, course_focused_review=True,
        node_conversation_history_v1=True, scope_with_author_v1=True, course_split_excerpts=True,
        course_fact_review=True, course_verified_turn=True,
    )
    task["candidate_input"]["turn_scope"] = scope
    initial = TeachingDelivery.review_role(task)
    required = initial.context_manifest["review_contract_checks"]
    frozen = {code: {"code": code, "verdict": "accepted"} for code in required
              if code != "teaching_intent"}
    frozen["factual_grounding"].update(verdict="changes_required", issues=[{
        "code": "wrong_count", "target_ref": "candidate.text", "evidence_ref": "range(4, 0, -1)",
        "repair_instruction": "说明负步长下的四次迭代。",
    }])
    task["issues"] = [{
        "code": "invalid_delivery_review", "review_candidate": str(task["candidate_call_id"]),
        "review_contract_checks": required, "scope_correction_v1": True, "frozen_checks": frozen,
    }]
    repair = TeachingDelivery.review_role(task)
    payload = json.loads(repair.messages[-1]["content"])
    assert payload["required_checks"] == ["teaching_intent"]
    assert "literal_facts" not in payload and "fact_review" not in payload
    for reply in ({"checks": ["teaching_intent"]}, {"checks": required, "fact_result": "empty"}):
        checks, verdict, _ = TeachingDelivery.adjudicate_review(task, repair, json.dumps(reply))
        assert verdict == "changes_required"
        assert [issue.code for mark in checks for issue in mark.issues] == ["wrong_count"]
    with pytest.raises(ValueError):
        TeachingDelivery.adjudicate_review(task, repair, '{"checks":[],"fact_result":"empty"}')


@pytest.mark.parametrize(("missing", "stable"), [
    ("factual_grounding", False), ("factual_grounding", True), ("teaching_intent", True),
])
def test_verified_format_repair_reuses_header_and_limits_the_assigned_checks(missing, stable):
    from test_teaching_delivery import course_payload

    from evaluations.teaching_review import task_for
    from leornian.agent_runtime.course_prompt import PublishedHistoryPrefix, course_messages

    task = task_for("这个范围呢？", "`range(4, 0, -1)` 有四项。")
    scope = {"surface": "conversation"}
    task["context_manifest"].update(
        turn_scope_v2=True, turn_scope=scope, course_focused_review=True, node_delivery_v3=True,
        node_conversation_history_v1=True, scope_with_author_v1=True, course_split_excerpts=True,
        node_pacing=True, course_fact_review=True, course_verified_turn=True,
        course_stable_review=stable,
    )
    task["candidate_input"].update(
        turn_scope=scope, history={"conversation_history": [], "teaching_events": {}},
        node={"curriculum": {"technologies": [{"name": "Python 3"}]}},
    )

    def pack(role):
        prefix = PublishedHistoryPrefix(None, compact_turn=True, verified_turn=True,
                                        shared_instructions=role.shared_instructions)
        return prefix({"messages": course_messages(role)})

    initial = TeachingDelivery.review_role(task)
    required = initial.context_manifest["review_contract_checks"]
    task["issues"] = [{
        "code": "invalid_delivery_review", "review_candidate": str(task["candidate_call_id"]),
        "review_contract_checks": sorted(required), "scope_correction_v1": True,
        "frozen_checks": {code: {"code": code, "verdict": "accepted"} for code in required
                          if code != missing},
    }]
    repair = TeachingDelivery.review_role(task)
    wire = pack(repair)
    original = pack(initial)["messages"]
    tail = json.loads(wire["messages"][2]["content"])
    if not stable:
        assert tail["required_checks"] == [missing]
        assert "return_only" not in tail["format_repair"]
    else:
        assert wire["messages"][:2] == original[:2]
        assert list(tail)[-1] == "format_repair"
        assert tail["format_repair"]["return_only"] == [missing]
    payload = course_payload(wire)
    assert payload["required_checks"] == [missing]
    assert ("literal_facts" in payload) == (missing == "factual_grounding")
    assert bool(repair.context_manifest.get("require_fact_result")) == (
        missing == "factual_grounding"
    )
    if stable and missing == "factual_grounding":
        assert "Omit fact_result" not in tail["format_repair"]["instruction"]
        with pytest.raises(ValueError):
            TeachingDelivery.adjudicate_review(task, repair, json.dumps({"checks": [missing]}))
        _, verdict, _ = TeachingDelivery.adjudicate_review(
            task, repair, json.dumps({"checks": [missing], "fact_result": "4,3,2,1"}),
        )
        assert verdict == "accepted"


def test_verified_literal_calculations_do_not_evaluate_code_or_guess_other_languages():
    from leornian.modules.tutor.literal_facts import lookup_index_conflict, python_literal_facts

    inputs = {"node": {"curriculum": {"technologies": [{"name": "Python", "version": "3.12"}]}}}
    assert python_literal_facts(inputs, "`range(6, -1, -2)`、`range(3, 1)`") == [
        {"expr": "range(6, -1, -2)", "first": 6, "last": 0, "count": 4},
        {"expr": "range(3, 1)", "count": 0},
    ]
    assert python_literal_facts(inputs, "`range(0, 2, 0)`") == [
        {"expr": "range(0, 2, 0)", "error": "ValueError"},
    ]
    assert python_literal_facts(inputs, "`items = []` 的 `items[0]`")[0]["error"] == "IndexError"
    assert python_literal_facts(inputs, "`name = 'ab'` 的 `name[-2]`")[0]["value_literal"] == "'a'"
    assert not python_literal_facts(inputs, "`data = [f()]` 下标 `data[0]`，`range(1 + 1)`")
    assert not python_literal_facts(inputs, "`data = [1] * 4` 的 `data[2]`")
    numbers = python_literal_facts(inputs, "`labels = [0, 1]` 的 `labels[1]`")
    assert not lookup_index_conflict("`labels[1]` is a valid index.", numbers)
    strings = python_literal_facts(inputs, "`labels = ['a', 'b']` 的 `labels[1]`")
    assert lookup_index_conflict("`labels[1]` is the last valid index.", strings)
    assert not lookup_index_conflict("`labels[1]` 是下标吗？", strings)
    assert not lookup_index_conflict("“`labels[1]` 是下标”是错误的。", strings)
    assert not lookup_index_conflict("`labels[1]` 不是下标。", strings)
    assert lookup_index_conflict("`labels[1]` 取第 1 个元素。", strings)
    assert not lookup_index_conflict("`labels[1]` 取第 2 个元素。", strings)
    assert not lookup_index_conflict("`labels[1]` 取第 1 个元素吗？", strings)
    reverse = python_literal_facts(inputs, "`tags = ['x', 'y']` 的 `tags[-1]`")
    assert not lookup_index_conflict("`tags[-1]` 指向第 2 个位置。", reverse)
    inputs["node"]["curriculum"]["technologies"].append({"name": "JavaScript"})
    assert not python_literal_facts(inputs, "`range(3)`")


def test_literal_guard_calculates_only_bounded_builtin_operations():
    from leornian.modules.tutor.literal_facts import literal_conflicts, python_literal_facts

    focus = {"kind": "node", "node_key": "seats", "expected_plan_revision": 2}
    inputs = {"node": {"curriculum": {"technologies": [{"name": "Python 3"}]}, "focus": focus}}

    def facts(text):
        return python_literal_facts(inputs, text, extended=True, boundaries=True)

    assert facts("`'abcde'[::-2]`、`[7, 8, 9][1:]`") == [
        {"expr": "'abcde'[::-2]", "value_literal": "'eca'"},
        {"expr": "[7, 8, 9][1:]", "value_literal": "[8, 9]"},
    ]
    assert facts("`'xyz'[::0]`")[0]["error"] == "ValueError"
    assert facts("`int(' +23 ')`、`int('2p')`") == [
        {"expr": "int(' +23 ')", "value_literal": "23"},
        {"expr": "int('2p')", "error": "ValueError"},
    ]
    assert facts("`range(8, 2, -2)`")[0]["start"] == 8
    assert facts("`range(8, 3, -2)`")[0]["first_excluded"] == 2
    assert not facts("`int(fn())`、`data = [fn()]`、`data[0]`、`obj.get(1)`、`'x' * 99999999`")
    inputs["history"] = {"conversation_history": [
        {"focus": focus, "learner_text": "`cost = {'day': 0}`"},
    ]}
    found = facts("`cost.get('day')` 和 `cost.get('week')`")
    assert [(item["key_present"], item["value_literal"]) for item in found] == [
        (True, "0"), (False, "None"),
    ]
    assert all(item["if_literal"] == "cost = {'day': 0}" for item in found)
    assert not literal_conflicts(inputs, "`cost.get('day')` 返回 `9`。")
    assert not literal_conflicts(inputs, "`len(range(7, 1, -2))` 得到 `3`。")
    assert not literal_conflicts(inputs, "合法非负下标是 0、1、2。")
    assert literal_conflicts(inputs, "`len(range(7, 1, -2))` 得到 `2`。")
    assert literal_conflicts(inputs, "合法正下标是 0、1、2。")
    examples = facts("`seats = ['A','B']` 的 `seats[1]`")
    assert literal_conflicts(inputs, "列表有两项，合法下标是 0、1。", examples)
    assert not literal_conflicts(inputs, "非负范围内，合法下标是 0、1。", examples)
    assert not literal_conflicts(inputs, "合法下标是 0、1 吗？", examples)
    assert not literal_conflicts(inputs, "合法下标是 0、1。")
    inputs["node"]["focus"] = {**focus, "expected_plan_revision": 3}
    assert not facts("`cost.get('day')`")
    inputs["node"]["curriculum"]["technologies"] = [{"name": "JavaScript"}]
    assert not facts("`len('abc')`")


def test_literal_guard_merges_all_conflicts_without_leaking_the_host_verdict():
    from evaluations.teaching_review import task_for

    text = "`'orbit'[1:3]` 返回 `'or'`。`int('-7')` 得到 `7`。"
    current = task_for("这些结果正确吗？", text)
    scope = {"surface": "conversation"}
    current["context_manifest"].update(
        turn_scope_v2=True, turn_scope=scope, course_focused_review=True,
        node_delivery_v3=True, node_conversation_history_v1=True, scope_with_author_v1=True,
        course_split_excerpts=True, course_fact_review=True, course_verified_turn=True,
        course_draft_facts=True, course_literal_guard=True,
    )
    current["candidate_input"].update(
        turn_scope=scope, node={"curriculum": {"technologies": [{"name": "Python 3"}]}},
    )
    role = TeachingDelivery.review_role(current)
    assert len(role.context_manifest["literal_conflicts"]) == 2
    assert not role.allowed_tools and "literal_conflicts" not in json.dumps(role.messages)
    original = {**current, "context_manifest": {
        **current["context_manifest"], "course_literal_guard": False,
    }}
    assert role.messages == TeachingDelivery.review_role(original).messages
    payload = json.loads(role.messages[-1]["content"])
    decision = report(payload)
    checked, verdict, _ = TeachingDelivery.adjudicate_review(current, role, json.dumps(decision))
    assert verdict == "changes_required"
    assert len([issue for mark in checked for issue in mark.issues]) == 2
    fact = next(mark for mark in decision["checks"] if mark["code"] == "factual_grounding")
    fact.update(verdict="changes_required", issues=[{
        "code": "wrong_slice", "target_ref": "candidate.text",
        "evidence_ref": "`'orbit'[1:3]` 返回 `'or'`", "repair_instruction": "Check the start.",
    }])
    checked, verdict, _ = TeachingDelivery.adjudicate_review(current, role, json.dumps(decision))
    assert [issue.code for mark in checked for issue in mark.issues] == [
        "wrong_slice", "literal_result",
    ]
    assert verdict == "changes_required"


def test_literal_guard_fenced_text_repair_preserves_locked_handoff():
    candidate = {"text": "旧稿", "interaction": {"type": "none"},
                 "pacing": {"next_step": "wait_for_reply", "resume_at": "序号"}}
    current = task(candidate=json.dumps(candidate), candidate_call_id="current", issues=[
        {"text_repair": {"candidate_call_id": "current", "failed_checks": ["factual_grounding"]}},
    ])
    current["context_manifest"]["course_literal_guard"] = True
    fixed = node_candidate(current, '```json\n{"text":"修正后"}\n```')
    assert json.loads(fixed)["pacing"]["resume_at"] == "序号"
    with pytest.raises(ValueError):
        node_candidate(current, '```json\n{"text":"改稿","pacing":{}}\n```')


def test_focused_review_requires_independent_finish_and_preserves_defects():
    from evaluations.teaching_review import task_for

    current = task_for("只要一个提示。", "答案就是最后一行。")
    scope = {"surface": "quiet", "debug_help": {"mode": "hint", "source": "request"}}
    current["context_manifest"].update(
        turn_scope_v2=True, turn_scope=scope, course_focused_review=True,
        node_delivery_v3=True, debug_admission_v1=True,
    )
    current["candidate_input"]["turn_scope"] = scope
    reviewer = TeachingDelivery.review_role(current)
    codes = reviewer.context_manifest["review_contract_checks"]
    assert "finish_alignment" in codes
    assert "Quiet is a visible chat reply" in reviewer.messages[-1]["content"]
    with pytest.raises(ValueError):
        TeachingDelivery.adjudicate_review(current, reviewer, json.dumps({"checks": codes}))
    failure = {
        "code": "teaching_intent", "verdict": "changes_required",
        "issues": [{"code": "answer_disclosure", "target_ref": "candidate.text",
                    "evidence_ref": "答案就是最后一行",
                    "repair_instruction": "保留线索，去掉答案。"}],
    }
    finish = {"code": "finish_alignment", "verdict": "accepted", "finish_intent": "continue"}
    rows = [code for code in codes if code not in {"finish_alignment", "teaching_intent"}]
    payload = json.dumps({"checks": [*rows, failure, finish]})
    checked, verdict, _ = TeachingDelivery.adjudicate_review(current, reviewer, payload)
    assert verdict == "changes_required" and len(checked) == len(codes)
    assert checked[-2].issues[0].code == "answer_disclosure"
    with pytest.raises(ValueError):
        TeachingDelivery.adjudicate_review(
            current, reviewer, json.dumps({"checks": [*rows, "teaching_intent", failure, finish]}),
        )


def test_review_cannot_replace_the_current_problem_using_a_previous_learner_message(
    node_scene, session,
):
    _, _, _, conversation, tutor, settings = node_scene
    previous = "`values = [10, 20]; print(values[2])` 报 IndexError，帮我看看。"
    prior = say(node_scene, previous)
    gateway, _, _ = provider(
        settings, json.dumps({"text": "先核对列表长度和正在访问的下标。"}),
        scope={"surface": "quiet", "debug_context": {"relation": "new", "quote": previous},
               "debug_help": {"fallback": "hint"}},
    )
    assert drain(tutor, settings, prior, gateway, session.token).status == "accepted"

    current = "`price = {'A': '7'}; amount = price['A'] + 3` 报 TypeError，键存在，问题在哪里？"
    answer = "键存在说明取值成功；`price['A']` 是字符串 `'7'`，请核对它与整数 `3` 能否直接相加。"
    accepted = say(node_scene, current)
    reviews, authors = [], []

    def handle(request):
        wire = json.loads(request.content)
        if selected := scope_decision(wire, {
            "surface": "quiet",
            "debug_context": {"relation": "new", "quote": previous},
            "debug_help": {"fallback": "hint"},
        }):
            return httpx.Response(200, json=selected)
        if "Independently review" in wire["messages"][0]["content"]:
            payload = json.loads(wire["messages"][-1]["content"])
            reviews.append(payload)
            assert payload["turn_evidence"]["learner_messages"] == [current]
            assert json.loads(payload["candidate"])["text"] == answer
            result = report(payload)
            if len(reviews) == 1:
                for check in result["checks"]:
                    if check["code"] in {"request_alignment", "pacing_checks"}:
                        check.update(verdict="changes_required", issues=[{
                            "code": "wrong_current_problem",
                            "target_ref": "candidate.text",
                            "evidence_ref": previous,
                            "repair_instruction": "学员问的是 values[2] 越界，请改成下标排查。",
                        }])
            else:
                assert payload["candidate_call_id"] == reviews[0]["candidate_call_id"]
                assert set(payload["required_checks"]) == set(reviews[0]["required_checks"])
            result.pop("verdict")
            return httpx.Response(200, json=body(json.dumps(result)))
        authors.append(wire)
        assert len(authors) == 1, "An ungrounded review must not request a rewritten answer."
        return httpx.Response(200, json=body(json.dumps({"text": answer})))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert len(authors) == 1 and len(reviews) == 2
    turn = next(t for t in tutor.turn_history(session.token, conversation.id)
                if t.id == accepted.turn_id)
    assert turn.assistant_text == answer


def test_operation_scope_requires_unambiguous_disjoint_quotes_and_no_other_issue():
    candidate = json.dumps({"text": "Click Run, then Run. Edit cell A1.",
                            "interaction": {"type": "none"}})

    def quotes(*targets):
        return operation_quotes(candidate, [{"target_ref": target} for target in targets])

    click, cell = OPERATION_TARGET + "Click Run", OPERATION_TARGET + "cell A1"
    assert quotes(cell, click, cell) == ["Click Run", "cell A1"]
    assert quotes(click, "selected_artifact.definition") == []
    assert quotes(click, OPERATION_TARGET + "Run") == []
    assert quotes(click, OPERATION_TARGET + "Run, then") == []
    assert quotes(OPERATION_TARGET + "cell A2") == []
    result, _ = revise_operations(candidate, quotes(cell, click), json.dumps({
        "cell A1": "cell B2", "Click Run": "Select cell A1",
    }))
    assert json.loads(result) == {"text": "Select cell A1, then Run. Edit cell B2.",
                                  "interaction": {"type": "none"}}


@pytest.mark.parametrize("broader_defect", [False, True])
def test_wrong_editor_line_is_repaired_against_the_same_surface(
    node_scene, session, database, broader_defect,
):
    client, _, _, conversation, tutor, settings = node_scene
    question = "能先写 minutes = 95，再 print(minutes) 吗？"
    accepted = say(node_scene, question)
    editor = greeting_editor()
    code = 'minutes = 95\nprint(minutes)\n\n# print("minutes")'
    editor["states"]["greeting"]["value"] = code
    wrong = "取消第三行的注释。"
    correction = '把 `# print("minutes")` 改成 `print("minutes")`。'
    intro = "可以。先运行这两行。"
    pacing = {"next_step": "wait_for_action", "resume_at": "变量名和字符串"}
    original, _, prepared = composition_provider(
        settings, definition=editor, reply_text=intro + wrong, pacing=pacing,
    )
    reviews, repairs = [], []
    artifacts = f"/v2/conversations/{conversation.id}/learning-artifacts"

    def handle(request):
        wire = json.loads(request.content)
        if planned := scope_decision(wire, "activity"):
            return httpx.Response(200, json=planned)
        system = wire["messages"][0]["content"]
        if "Independently review" in system:
            data = json.loads(wire["messages"][-1]["content"])
            reviews.append(data)
            reply = report(data)
            candidate = json.loads(data["candidate"])
            assert candidate["interaction"]["exact_handle"] == prepared[0]["id"]
            assert candidate["pacing"]["next_step"] == pacing["next_step"]
            assert data["turn_evidence"]["selected_artifact"]["candidate"]["presentation"][
                "definition"]["states"]["greeting"]["value"] == code
            assert data["turn_evidence"]["learner_messages"] == [question]
            assert not client.get(artifacts).json()
            if len(reviews) == 1:
                assert candidate["text"] == intro + wrong and code.splitlines()[2] == ""
                assert OPERATION_TARGET in data["operation_issue_target"]
                reason = ("composition_checks", OPERATION_TARGET + wrong, "wrong_line",
                          "Name the commented print statement instead.")
            elif len(reviews) == 2:
                assert data["turn_evidence"] == reviews[0]["turn_evidence"]
                revision = data["operation_revision"]
                assert revision["candidate_call_id"] == reviews[0]["candidate_call_id"]
                assert data["candidate_call_id"] != revision["candidate_call_id"]
                assert revision["replacements"] == {wrong: candidate["text"][len(intro):]}
                assert set(data["required_checks"]) == {
                    "composition_checks", "operation_wording_impact",
                }
                reason = (("operation_wording_impact", "candidate.text", "invented_run",
                           "Remove the claim the code already ran.") if broader_defect else None)
            else:
                assert "operation_revision" not in data
                assert data["required_checks"] == reviews[0]["required_checks"]
                reason = None
            if reason:
                check_code, target, problem, instruction = reason
                check = next(item for item in reply["checks"] if item["code"] == check_code)
                check.update(verdict="changes_required", issues=[{
                    "code": problem, "target_ref": target, "evidence_ref": "editor and run facts",
                    "repair_instruction": instruction,
                }])
                reply["verdict"] = "changes_required"
        elif "Correct only the quoted" in system:
            data = json.loads(wire["messages"][-1]["content"])
            assert data["quotes"] == [wrong] and data["candidate"]["text"] == intro + wrong
            assert "tools" not in wire and wire["response_format"] == {"type": "json_object"}
            repairs.append(data)
            reply = {wrong: correction + ("代码已经自动运行。" if broader_defect else "")}
            if len(repairs) == 1 and not broader_defect:
                reply["interaction"] = {"type": "none"}
        elif len(reviews) == 2:
            assert broader_defect and wire["tools"]
            data = json.loads(wire["messages"][-1]["content"])
            assert data["issues"][0]["code"] == "invented_run"
            reply = {**json.loads(data["previous_candidate"]), "text": intro + correction}
        else:
            assert "exact visible code" in system
            return original.transport.handle_request(request)
        return httpx.Response(200, json=body(json.dumps(reply, ensure_ascii=False)))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert len(prepared) == 1 and len(client.get(artifacts).json()) == 1
    assert len(reviews) == (3 if broader_defect else 2)
    assert len(repairs) == (1 if broader_defect else 2)
    with database.transaction(snapshot=True) as connection:
        calls = connection.execute(
            "SELECT policy_snapshot->>'review_scope' AS scope FROM runtime.external_calls "
            "WHERE run_id=%s AND policy_snapshot->>'stage'='delivery_review.v1' ORDER BY step",
            (accepted.run_id,),
        ).fetchall()
        assert [call["scope"] for call in calls] == [
            "full", "operation_impact", *(["full"] if broader_defect else []),
        ]
    turn = next(item for item in tutor.turn_history(session.token, conversation.id)
                if item.id == accepted.turn_id)
    assert turn.assistant_text == intro + correction
    assert str(turn.learning_interaction.exact_handle) == prepared[0]["id"]


def test_unknown_handoff_stays_unpublished_and_is_not_dispatched_again(node_scene, session):
    client, root, _, conversation, tutor, settings = node_scene
    accepted = say(node_scene, "这行是什么意思？")
    calls = []

    def handle(request):
        wire = json.loads(request.content)
        calls.append(wire)
        if len(calls) == 1:
            return httpx.Response(200, json=body("它会显示一行问候。"))
        assert "missing_fields" in json.loads(wire["messages"][-1]["content"])
        raise httpx.ReadTimeout("No provider receipt")

    loop = AgentLoop(tutor, ChatCompletionsGateway(settings, httpx.MockTransport(handle)))
    for _ in range(3):
        loop.run(accepted.run_id)
    assert len(calls) == 2 and "tools" not in calls[1]
    assert tutor.get(session.token, accepted.run_id).status == "blocked_unknown"
    turn = next(item for item in tutor.turn_history(session.token, conversation.id)
                if item.id == accepted.turn_id)
    assert turn.assistant_text is None and turn.pacing is None
    assert client.get(root).json()["node_window"]["next_step"] == "hold"
