import json
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from test_composition_delivery import composition_provider
from test_dt_model_protocols import responses_result, sse_response
from test_dynamic_plans import setup_planner as setup_planner
from test_node_teaching_pacing import greeting_editor
from test_node_teaching_pacing import node_scene as node_scene
from test_node_turn_delivery import say
from test_teaching_delivery import (
    body,
    course_data_message,
    course_payload,
    drain,
    report,
    scope_decision,
)
from test_teaching_memory import memory_setup as memory_setup
from test_teaching_memory import save_turn
from test_tutor_runtime import calls, response
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.agent_runtime.context_compaction import CHECKPOINT, COMPACT, CONTEXT_PREFIX, RECALL
from leornian.agent_runtime.course_journal import JOURNAL_LAYOUT, apply_changes
from leornian.agent_runtime.course_prompt import (
    APPEND_ONLY_HISTORY_LAYOUT,
    COURSE_SESSION_LAYOUT,
    FOCUSED_HISTORY_LAYOUT,
    SNAPSHOT_PREFIX,
    STABLE_FACTS_LAYOUT,
    PublishedHistoryPrefix,
    course_messages,
)
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.agent_runtime.repository import Runs
from leornian.agent_runtime.tools import REGISTRY, course_tool_catalog
from leornian.bootstrap.execution_environments import ExecutionEnvironmentWorkflow
from leornian.bootstrap.node_turn_context import TEXT_TURN_RULES
from leornian.bootstrap.teaching_context import compaction_context
from leornian.bootstrap.teaching_delivery import BOUNDARY_FACT_POLICY, FOCUSED_FACT_POLICY
from leornian.bootstrap.teaching_memory import TeachingMemory
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.entrypoints.api import create_app
from leornian.modules.execution.environment_contracts import EnvironmentDecisionInput
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.knowledge.application import Knowledge
from leornian.modules.tutor.contracts import TeachingFocus
from leornian.modules.tutor.deliveries import Deliveries
from leornian.modules.tutor.learning_memory import LearningMemory
from leornian.shared_kernel.errors import BusinessError

QUOTE = "Keep the original loop boundary unchanged."
FINAL = json.dumps({"text": "请先检查循环边界。", "interaction": {"type": "none"},
                    "pacing": {"next_step": "wait_for_reply", "resume_at": "边界条件",
                               "check_topic": None}})


def seed(scene, *, idle=False):
    _, _, focus, conversation, tutor, _ = scene
    state = SimpleNamespace(database=tutor.database, conversation=conversation,
                            plan=SimpleNamespace(id=focus["plan_id"]))
    start = datetime.now(UTC) - timedelta(minutes=90 if idle else 1)
    ids = [save_turn(state, node=focus["node_key"], text="提示，不要答案。",
                     reply=QUOTE + f" Example {index}: " + "行号不是成绩。" * 148,
                     at=start + timedelta(seconds=index)) for index in range(6)]
    return state, ids


def hosted(settings, author, on_summary=None, *, scope=None):
    sent = []

    def handle(request):
        wire = json.loads(request.content)
        sent.append(wire)
        if decision := scope_decision(wire):
            if scope:
                decision = scope_decision(wire, scope(wire))
            return httpx.Response(200, json=decision)
        system = wire["messages"][0]["content"]
        if system.startswith("Select a short verbatim"):
            assert "tools" not in wire
            sources = json.loads(wire["messages"][-1]["content"])
            if on_summary:
                return on_summary(sources)
            return httpx.Response(200, json=body(json.dumps({"selections": [
                {"turn_id": item["turn_id"], "quote": QUOTE} for item in sources
            ]})))
        if "Independently review" in system:
            payload = course_payload(wire)
            return httpx.Response(200, json=body(json.dumps(report(payload))))
        return author(wire)

    return ChatCompletionsGateway(settings, httpx.MockTransport(handle)), sent


def exchange(name, arguments, key):
    result = response(name=name, arguments=json.dumps(arguments))
    result["choices"][0]["message"]["tool_calls"][0]["id"] = key
    return httpx.Response(200, json=result)


def history(wire):
    return course_payload(wire)["history"]


def prior_replies(snapshot):
    if "dialogue" in snapshot:
        return snapshot["dialogue"][:snapshot["older_reply_count"]]
    return snapshot["prior_replies"]


@pytest.fixture
def inline_scene(node_scene, session, request):
    _, root, focus, conversation, original, settings = node_scene
    settings = replace(settings, course_inline_scope=True, course_adaptive_routing=True,
                       **getattr(request, "param", {}))
    tutor = TutorWorkflow(original.database, settings)
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = f"Bearer {session.token}"
    return client, root, focus, conversation, tutor, settings


def test_inline_demo_instructions_follow_the_current_request(inline_scene, session):
    client, _, focus, _, tutor, settings = inline_scene
    author_prefix = None
    for text, expected in (("请用滑块交互演示字符串切片", True), ("请只用一句话解释索引", False)):
        accepted = say(inline_scene, text)
        response_text = "取左边界到右边界之前的字符。"
        if expected:
            response_text += (
                '\n```leornian-ui\n{"v":1,"id":"letters","title":"切片",'
                '"kind":"slice","items":["a","b","c"]}\n```'
            )

        def author(wire, response_text=response_text):
            return httpx.Response(200, json=body(json.dumps({
                "text": response_text,
                "scope_choice": {"surface": "conversation", "handoff": "wait_for_reply",
                                 "resume_at": "切片", "debug_context": {"relation": "none"}},
            })))

        gateway, sent = hosted(settings, author)
        assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
        tool_names = {tool["function"]["name"] for tool in sent[0].get("tools", [])}
        assert "read_course_context" in tool_names
        assert not tool_names.intersection({
            "list_learning_program_candidates", "list_learning_response_candidates",
            "get_learning_program_supply", "get_learning_component_contracts",
        })
        current = sent[0]["messages"][0]["content"]
        assert "fenced leornian-ui" not in current
        if author_prefix is not None:
            assert current == author_prefix
        author_prefix = current
        assert ("fenced leornian-ui" in course_payload(sent[0])["current_method"]) is expected
        audited = [course_payload(wire)["current_method"] for wire in sent
                   if "Independently review" in wire["messages"][0]["content"]]
        assert any("Python index highlighting" in prompt for prompt in audited) is expected
    plan = next(course for course in client.get("/v1/course-progress").json()
                if course["plan_id"] == str(focus["plan_id"]))
    step = next(node for node in plan["nodes"] if node["key"] == focus["node_key"])
    assert step["study_status"] == "studied"
    assert step["concept_passed_at"] is None and step["execution_passed_at"] is None


@pytest.mark.parametrize("inline_scene", [{"course_focused_review": True}, {}], indirect=True)
def test_focused_history_rejects_false_continuity_without_skipping_review(inline_scene, session):
    _, _, _, _, tutor, settings = inline_scene
    question = "读列表时报了越界错误，请给我一个提示。"
    accepted = say(inline_scene, question)
    answer = "先对照你访问的下标和列表长度。"

    def respond(request):
        wire = json.loads(request.content)
        payload = course_payload(wire)
        if "turn_evidence" not in payload:
            assert "scope_choice" in payload["reply_contract"]
            result = {"scope_choice": {
                "surface": "conversation", "finish_intent": "continue",
                "debug_context": {"relation": "continue", "quote": question},
                "debug_help": {"fallback": "hint"},
                "help_request": {"mode": "hint", "quote": "请给我一个提示"},
            }, "text": answer}
        else:
            assert "tools" not in wire
            scope = payload["turn_evidence"]["turn_scope"]
            assert scope["debug_context"] == {"relation": "unknown"}
            assert scope["surface"] == "quiet" and scope["debug_help"]["source"] == "request"
            assert payload["turn_evidence"]["debug_preference_effects"]["standing_change"] is None
            draft = payload["candidate"]
            if not settings.course_focused_review:
                assert isinstance(draft, dict) and draft["text"] == answer
                checks = payload["execution_environment_checks"]
                assert "Host guidance fits professional projects" in checks
                assert "Require isolated execution for untrusted code and formal checks" in checks
            else:
                assert json.loads(draft)["text"] == answer
            result = {"checks": [
                {"code": code, "verdict": "accepted", "finish_intent": "continue"}
                if code == "finish_alignment" else code for code in payload["required_checks"]
            ]}
        return httpx.Response(200, json=body(json.dumps(result)))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(respond))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    manifests = [item["context_manifest"] for item in calls(tutor.database, accepted.run_id)]
    assert [item["course_phase"] for item in manifests] == ["author", "review"]
    layout = FOCUSED_HISTORY_LAYOUT if settings.course_focused_review else COURSE_SESSION_LAYOUT
    assert all(item["course_prompt_layout"] == layout for item in manifests)
    assert manifests[-1]["short_review_codes"]
    assert not manifests[-1]["debug_admission"]["memory_allowed"]
    assert not manifests[-1]["debug_admission"]["default_allowed"]


@pytest.mark.parametrize("step", ["wait_for_reply", "can_continue"])
def test_inline_handoff_is_expanded_before_independent_review(inline_scene, session, step):
    client, root, _, _, tutor, settings = inline_scene
    accepted = say(inline_scene, "引号标记字符串的边界，我理解得对吗？")
    answer = "这里的引号标出字符串边界。"

    def handle(request):
        wire = json.loads(request.content)
        payload = course_payload(wire)
        if "turn_evidence" not in payload:
            policy = wire["messages"][0]["content"]
            schema, _ = json.JSONDecoder().raw_decode(
                policy.split("Complete inline chat reply schema (conversation or quiet): ", 1)[1],
            )
            assert schema["required"] == ["text", "scope_choice"]
            assert schema["properties"]["text"]["minLength"] == 1
            scope = schema["properties"]["scope_choice"]
            assert "handoff" in scope["required"] and "finish_intent" not in scope["properties"]
            assert "$defs" not in scope and "DebugContextDecision" in schema["$defs"]
            assert r'escaping inner quotes as \"' in policy
            return httpx.Response(200, json=body(json.dumps({
                "scope_choice": {"surface": "conversation", "handoff": step,
                                 "resume_at": "引号", "debug_context": {"relation": "none"}},
                "text": answer,
            })))
        assert not wire.get("tools")
        assert payload["candidate"]["pacing"]["next_step"] == step
        assert payload["candidate"]["pacing"]["resume_at"] == "引号"
        assert "handoff" not in payload["turn_evidence"]["turn_scope"]
        result = report(payload)
        mark = next(check for check in result["checks"] if check["code"] == "finish_alignment")
        mark.update(finish_intent="continue")
        return httpx.Response(200, json=body(json.dumps(result)))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    records = calls(tutor.database, accepted.run_id)
    assert [row["context_manifest"]["course_phase"] for row in records] == ["author", "review"]
    assert all(row["context_manifest"]["course_prompt_layout"] == COURSE_SESSION_LAYOUT
               for row in records)
    assert client.get(root).json()["node_window"]["next_step"] == step


@pytest.mark.parametrize("problem", ["missing", "quoted", "frozen", "composer"])
def test_inline_text_format_repair_keeps_review_independent(
    inline_scene, session, problem,
):
    *_, tutor, settings = inline_scene
    inline = problem != "frozen"
    accepted = say(inline_scene, "字符串里有引号，我想知道要不要打印出来。" if inline
                   else "打印字符串时引号也会显示吗？")
    answer = 'print("Hi") 只会显示 Hi，不显示两边的引号。'
    decision = {"scope_choice": {"handoff": "wait_for_reply", "resume_at": "引号",
                                 "debug_context": {"relation": "none"}}} if inline else {
        "pacing": {"next_step": "wait_for_reply", "resume_at": "引号"},
    }
    correct = json.dumps({"text": answer, **decision}, ensure_ascii=False)
    if problem == "quoted":
        broken = correct.replace(r'\"', '"')
    elif problem == "composer":
        broken = json.dumps({
            "text": answer, "interaction": {"type": "composer"},
            "scope_choice": {**decision["scope_choice"], "handoff": "can_continue"},
        })
    else:
        broken = json.dumps(decision)
    attempts = []

    def author(wire):
        attempts.append(wire)
        if len(attempts) == 1:
            return httpx.Response(200, json=body(broken))
        issue, = json.loads(wire["messages"][-1]["content"])["issues"]
        diagnostic, = issue["diagnostics"]
        assert issue["previous_response"] == broken
        assert "material_gaps" not in issue["repair_instruction"]
        assert ("scope_choice" in issue["repair_instruction"]) is inline
        if problem == "composer":
            assert diagnostic["path"] == ["scope_choice", "handoff"]
            assert "wait_for_reply" in diagnostic["message"]
        else:
            assert diagnostic["type"] == ("json_invalid" if problem == "quoted" else "missing")
            assert diagnostic["path"] == ([] if problem == "quoted" else ["text"])
        return httpx.Response(200, json=body(correct))

    gateway, sent = hosted(settings, author)
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert [row["context_manifest"]["course_phase"]
            for row in calls(tutor.database, accepted.run_id)] == [
        "author", "author_repair", "review",
    ]
    candidate = course_payload(sent[-1])["candidate"]
    assert candidate["text"] == answer
    assert candidate["pacing"]["next_step"] == "wait_for_reply"
    assert not sent[-1].get("tools")


def test_review_recovers_missed_finish_without_rewriting_or_advancing(inline_scene, session):
    client, root, _, conversation, tutor, settings = inline_scene
    question = "我已经确认返回值是 7。请一句话总结，结束本节。"
    accepted = say(inline_scene, question)
    text = "返回值传给调用者，打印仅负责显示。"
    reviews = []

    def handle(request):
        wire = json.loads(request.content)
        payload = course_payload(wire)
        if "turn_evidence" not in payload:
            assert not reviews
            return httpx.Response(200, json=body(json.dumps({
                "scope_choice": {"surface": "conversation", "finish_intent": "continue",
                                 "debug_context": {"relation": "none"}},
                "text": text, "pacing": {"next_step": "wait_for_reply", "resume_at": "下一节"},
            })))
        reviews.append(payload)
        assert "tools" not in wire
        candidate = payload["candidate"]
        assert candidate["text"] == text
        assert payload["turn_evidence"]["learner_messages"] == [question]
        assert payload["candidate_call_id"] == f"c{len(reviews)}"
        assert candidate["pacing"]["next_step"] == (
            "wait_for_reply" if len(reviews) == 1 else "wrap_up"
        )
        result = report(payload)
        mark = next(check for check in result["checks"] if check["code"] == "finish_alignment")
        mark.update(finish_intent="finish_requested", finish_quote="请一句话总结，结束本节。")
        return httpx.Response(200, json=body(json.dumps(result)))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert [row["context_manifest"]["course_phase"]
            for row in calls(tutor.database, accepted.run_id)] == ["author", "review", "re_review"]
    corrected = reviews[1]["turn_evidence"]["turn_scope"]
    assert corrected["wrap_up_request"] == "请一句话总结，结束本节。"
    state = client.get(root).json()
    assert state["node_window"]["next_step"] == "wrap_up"
    assert state["focus"]["node_key"] == "text"
    turn = next(item for item in tutor.turn_history(session.token, conversation.id)
                if item.id == accepted.turn_id)
    assert turn.assistant_text == text


@pytest.mark.parametrize(("question", "intent", "mistaken_finish"), [
    ("请先总结一下，但先别结束。", "continue", True),
    ("等我做完练习再结束这一节。", "continue", False),
    ("现在要不要结束呢？", "uncertain", False),
])
def test_nonfinal_intent_cannot_offer_finish_even_with_wrap_up_pacing(
    inline_scene, session, question, intent, mistaken_finish,
):
    client, root, _, _, tutor, settings = inline_scene
    accepted = say(inline_scene, question)

    def handle(request):
        wire = json.loads(request.content)
        payload = course_payload(wire)
        if "turn_evidence" not in payload:
            choice = {"surface": "conversation", "finish_intent": intent,
                      "debug_context": {"relation": "none"}}
            if mistaken_finish:
                choice.update(finish_intent="finish_requested", wrap_up_request="结束")
            return httpx.Response(200, json=body(json.dumps({
                "scope_choice": choice,
                "text": "你想现在结束吗？" if intent == "uncertain" else "我们先保留当前进度。",
                "pacing": {"next_step": "wrap_up", "resume_at": ""},
            })))
        first = payload["candidate_call_id"] == "c1"
        expected = "wrap_up" if mistaken_finish and first else "wait_for_reply"
        assert payload["candidate"]["pacing"]["next_step"] == expected
        result = report(payload)
        finish = next(check for check in result["checks"] if check["code"] == "finish_alignment")
        finish["finish_intent"] = intent
        finish.pop("finish_quote", None)
        return httpx.Response(200, json=body(json.dumps(result)))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert [row["context_manifest"]["course_phase"]
            for row in calls(tutor.database, accepted.run_id)] == [
        "author", "review", *(["re_review"] if mistaken_finish else []),
    ]
    assert client.get(root).json()["node_window"]["next_step"] == "wait_for_reply"


def test_finish_check_cannot_be_omitted_or_quote_another_turn(inline_scene, session):
    client, root, _, _, tutor, settings = inline_scene
    accepted = say(inline_scene, "我想再问一个问题，请先别结束。")
    reviews = []

    def handle(request):
        payload = course_payload(json.loads(request.content))
        if "turn_evidence" not in payload:
            return httpx.Response(200, json=body(json.dumps({
                **json.loads(FINAL),
                "scope_choice": {"surface": "conversation", "finish_intent": "continue",
                                 "debug_context": {"relation": "none"}},
            })))
        result = report(payload)
        mark = next(check for check in result["checks"] if check["code"] == "finish_alignment")
        if not reviews:
            mark.pop("finish_intent")
        else:
            assert payload["required_checks"] == ["finish_alignment"]
            mark.update(finish_intent="finish_requested", finish_quote="结束本节。")
        reviews.append(payload)
        return httpx.Response(200, json=body(json.dumps(result)))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    task = drain(tutor, settings, accepted, gateway, session.token)
    assert task.status == "blocked_protocol" and len(reviews) == 2
    assert client.get(root).json()["node_window"]["next_step"] != "wrap_up"


@pytest.mark.parametrize("finish", [True, False])
def test_prior_debugging_does_not_block_a_quoted_finish_or_allow_silent_resolution(
    inline_scene, session, finish,
):
    client, root, _, _, tutor, settings = inline_scene
    first = say(inline_scene, "字符串下标越界了，请举个例子。")
    gateway, _ = hosted(settings, lambda wire: httpx.Response(200, json=body(json.dumps({
        "scope_choice": {
            "surface": "conversation", "finish_intent": "continue",
            "debug_context": {"relation": "new", "quote": "字符串下标越界了"},
            "debug_help": {"fallback": "example"},
        },
        "text": "例如 'E7'[2] 会越界，'E7'[1:9] 则返回 '7'。",
    }))))
    assert drain(tutor, settings, first, gateway, session.token).status == "accepted"
    question = "请一句话收尾，结束本节。" if finish else "请总结一下，先不结束。"
    accepted = say(inline_scene, question)
    answer = "单个下标越界会报错，切片越界会截断。"

    def author(wire):
        choice = {
            "surface": "conversation", "debug_context": {"relation": "none"},
            "finish_intent": "finish_requested" if finish else "continue",
        }
        if finish:
            choice["wrap_up_request"] = "结束本节"
        if wire["messages"][-1]["content"] != question:
            assert not finish
            issue = json.loads(wire["messages"][-1]["content"])["issues"][0]
            diagnostic, = issue["diagnostics"]
            assert diagnostic["path"] == ["scope_choice", "debug_context", "relation"]
            assert "preceding" in diagnostic["message"] and "unknown" in diagnostic["message"]
            choice["debug_context"] = {"relation": "unknown"}
        return httpx.Response(200, json=body(json.dumps({
            "scope_choice": choice, "text": answer,
            **({} if finish else {"pacing": {"next_step": "wait_for_reply", "resume_at": ""}}),
        })))

    gateway, sent = hosted(settings, author)
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert [row["context_manifest"]["course_phase"]
            for row in calls(tutor.database, accepted.run_id)] == [
        "author", *([] if finish else ["author_repair"]), "review",
    ]
    review = course_payload(sent[-1])
    scope = review["turn_evidence"]["turn_scope"]
    assert scope["debug_context"] == {"relation": "unknown"}
    assert not scope.get("debug_help") and not review.get("optional_debug_memory")
    assert "finish_alignment" in review["required_checks"] and "tools" not in sent[-1]
    assert review["candidate"]["text"] == answer
    state = client.get(root).json()
    assert state["focus"]["node_key"] == "text"
    assert state["node_window"]["next_step"] == ("wrap_up" if finish else "wait_for_reply")


def test_teaching_style_events_follow_current_permission_and_do_not_reach_review(
    inline_scene, session,
):
    client, _, _, _, tutor, settings = inline_scene
    style = "先给简短回答"
    assert client.put("/v1/teaching-style/detail", json={
        "expected_revision": 0, "choice": style,
    }).is_success

    def author(wire):
        return httpx.Response(200, json=body(json.dumps({
            **json.loads(FINAL),
            "scope_choice": {"surface": "conversation", "finish_intent": "continue",
                             "debug_context": {"relation": "none"}},
        })))

    for index in range(3):
        if index == 2:
            assert client.put("/v1/teaching-style/detail", json={
                "expected_revision": 1, "choice": "",
            }).is_success
        accepted = say(inline_scene, f"第 {index + 1} 个字符串例子，为什么要加引号？")
        gateway, sent = hosted(settings, author)
        assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
        assert len(sent) == 2 and style not in str(sent[-1])
        assert sent[0]["messages"][1]["content"].count(style) == int(index < 2)
        facts = course_payload(sent[0])
        if index < 2:
            assert facts["explicit_teaching_style"]["learner_confirmed"] == [style]
        else:
            assert "explicit_teaching_style" not in facts
        assert facts["observations"]["assessment"]["total_receipts"] == 0


@pytest.mark.parametrize(("inline_scene", "agrees", "followup_mode"), [
    ({}, True, "example"), ({}, False, "example"), ({}, True, "hint"),
    ({"course_stable_facts": True}, False, "example"),
    ({"course_split_excerpts": True}, True, "hint"),
    ({"course_fact_review": True}, True, "example"),
], indirect=["inline_scene"])
def test_inline_hint_and_followup_keep_blind_admission_and_independent_review(
    inline_scene, session, agrees, followup_mode,
):
    client, root, _, _, tutor, settings = inline_scene

    def exchange_turn(question, relation, mode, answer):
        accepted = say(inline_scene, question)
        continuing = relation == "continue"
        direct = not settings.course_stable_facts
        fact_review = direct and (not settings.course_split_excerpts or settings.course_fact_review)
        repair_context = continuing and not agrees and direct
        attempts = 0
        choice = {
            "finish_intent": "continue",
            "surface": "conversation", "debug_context": {"relation": relation, "quote": question},
            "debug_help": {"fallback": mode}, "help_request": {"mode": mode, "quote": question},
            "observation": {"offer_quote": None, "limit_quote": None, "uncertain": False,
                            "reason": "学员直接提出本轮请求。"},
        }

        def author(wire):
            nonlocal attempts
            if wire["messages"][0]["content"].startswith("Check debugging evidence"):
                assert "scope_choice" not in str(wire) and "待核验草稿" not in str(wire)
                assert answer not in str(wire)
                if direct:
                    policy = wire["messages"][0]["content"]
                    assert "preference_evidence" not in policy
                    assert "PreferenceEvidence" not in policy
                    assert "matched_condition_id" in policy and "relation_quote" in policy
                return httpx.Response(200, json=body(json.dumps({
                    "relation": relation if agrees else "new", "relation_quote": question,
                    "reason": "根据学员的最新表述判断。",
                })))
            payload = course_payload(wire)
            if continuing and "turn_scope" not in payload:
                tail = json.loads(course_data_message(wire)["content"].removeprefix(CONTEXT_PREFIX))
                assert tail["preceding_debug"]["conversation_index"] == 0
                assert tail["preceding_debug"]["debug_problem"] == 0
                assert payload["preceding_debug"]["debug_problem"]["turn_id"] == (
                    payload["history"]["conversation_history"][0]["turn_id"]
                )
            if "turn_scope" in payload:
                assert payload["turn_scope"]["debug_help"]["mode"] == "example"
                assert not agrees and "text" in payload["reply_contract"]
                assert "invalid_turn_scope" not in json.dumps(wire)
                return httpx.Response(200, json=body(json.dumps({
                    "text": answer, "debug_context": {"relation": "continue"},
                    "scope_choice": {"surface": "activity"}, "surface": "activity",
                })))
            assert "scope_choice" in payload["reply_contract"]
            if repair_context and attempts:
                assert "tools" not in wire
            else:
                assert wire["tools"] and all(REGISTRY[item["function"]["name"]].effect == "read"
                                             for item in wire["tools"])
            attempts += 1
            if repair_context and attempts == 1:
                return httpx.Response(200, json=body(json.dumps({
                    "scope_choice": {"finish_intent": "continue",
                                     "debug_context": {"relation": "none"}},
                    "text": "原稿缺少调试关系",
                })))
            return httpx.Response(200, json=body(json.dumps({
                "scope_choice": choice,
                "text": "待核验草稿" if continuing and not agrees else answer,
            })))

        gateway, sent = hosted(settings, author)
        assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
        rows = calls(tutor.database, accepted.run_id)
        assert [row["context_manifest"]["course_phase"] for row in rows] == [
            "author", *(["author_repair"] if repair_context else []),
            *(["debug_admission"] if continuing else []),
            *(["continued_author"] if continuing and not agrees else []), "review",
        ]
        checked = course_payload(sent[-1])
        admission_index = 2 if repair_context else 1
        if fact_review:
            assert checked["fact_review"] == ("trace" if mode == "example" else "routine")
            assert rows[-1]["context_manifest"]["fact_review"] == checked["fact_review"]
            if continuing:
                assert rows[admission_index]["context_manifest"]["relation_only_review"]
        if continuing:
            assert "debug_admission_pending" not in rows[admission_index]["context_manifest"]
            assert checked["candidate_call_id"] == "c1"
            assert rows[-1]["context_manifest"]["review_candidate_id"] == str(
                rows[0 if agrees else -2]["id"]
            )
            assert checked["turn_evidence"]["turn_scope"]["surface"] == (
                "quiet" if mode == "hint" else "conversation"
            )
        assert checked["turn_evidence"]["turn_scope"]["debug_help"]["mode"] == mode
        draft = checked["candidate"]
        assert (draft if direct else json.loads(draft))["text"] == answer
        assert "scope_choice" not in checked["candidate"] and "待核验草稿" not in str(checked)
        assert client.get(root).json()["node_window"]["next_step"] == "wait_for_reply"

    exchange_turn("列表越界了，只给我一个提示。", "new", "hint", "先比较下标和列表长度。")
    if followup_mode == "example":
        exchange_turn("还是这一行，这次做个示范。", "continue", "example",
                      "例如，只有一个元素时可以取第 0 项。")
    else:
        exchange_turn("这一行再提示我一下。", "continue", "hint", "注意下标从哪里开始。")


def test_inline_text_prefix_recovery_preserves_full_review(inline_scene, session):
    _, _, _, _, tutor, settings = inline_scene
    accepted = say(inline_scene, "我比较了两个切片，为什么右边界超过长度也能取值？")
    answer = "切片在可用范围内截取，终点超过末尾依然可以返回已有的字符。"
    missing = answer + '","scope_choice":{"handoff":"wait_for_reply","resume_at":"切片范围",' \
        '"debug_context":{"relation":"none"}}}'
    gateway, sent = hosted(settings, lambda _: httpx.Response(200, json=body(missing)))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    rows = calls(tutor.database, accepted.run_id)
    assert [row["context_manifest"]["course_phase"] for row in rows] == ["author", "review"]
    assert rows[-1]["context_manifest"]["review_candidate_id"] == str(rows[0]["id"])
    checked = course_payload(sent[-1])
    assert checked["candidate"]["text"] == answer
    assert checked["candidate"]["pacing"]["next_step"] == "wait_for_reply"
    assert "factual_grounding" in checked["required_checks"]


def test_closed_debug_explanation_still_gets_independent_review(inline_scene, session):
    _, _, _, _, tutor, settings = inline_scene
    question = "我发现表里没有这个键。键不存在和值为零是两回事，对吗？"
    reply = "对，零可以是已有键对应的值，键是否存在需要另外核对。"

    def author(wire):
        policy = wire["messages"][0]["content"]
        if policy.startswith("Check debugging evidence"):
            assert reply not in str(wire)
            return httpx.Response(200, json=body(json.dumps({
                "relation": "closed", "relation_quote": question,
                "reason": "学员已说明缺键原因，只在核对概念。",
            })))
        assert "use resolved without debug_help" in policy
        assert "For fallback=hint" in policy
        first = question not in str(wire)
        return httpx.Response(200, json=body(json.dumps({
            "text": "先对照查找键和已有键。" if first else reply,
            "scope_choice": {
                "surface": "quiet" if first else "conversation", "handoff": "wait_for_reply",
                "resume_at": "核对字典中的键",
                "debug_context": {
                    "relation": "new" if first else "continue",
                    "quote": "查字典时报错" if first else "我发现表里没有这个键",
                },
                **({"debug_help": {"fallback": "hint"}} if first else {}),
                "observation": {"offer_quote": None, "limit_quote": None, "uncertain": False,
                                "reason": "核对相同的字典。"},
            },
        })))

    gateway, sent = hosted(settings, author)
    for text in ("查字典时报错，帮我看看。", question):
        accepted = say(inline_scene, text)
        assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    rows = calls(tutor.database, accepted.run_id)
    assert [row["context_manifest"]["course_phase"] for row in rows] == [
        "author", "debug_admission", "review",
    ]
    manifest = rows[-1]["context_manifest"]
    assert manifest["review_candidate_id"] == str(rows[0]["id"])
    assert manifest["turn_scope"] == {
        "surface": "conversation", "debug_context": {"relation": "unknown"},
    }
    assert not manifest.get("debug_memory") and not manifest.get("debugging_problem")
    assert not manifest["debug_admission"]["default_allowed"]
    assert not manifest["debug_admission"]["memory_allowed"]
    assert course_payload(sent[-1])["candidate"]["text"] == reply


@pytest.mark.parametrize("inline_scene", [
    {"course_stable_facts": True}, {"course_focused_review": True},
    {"course_split_excerpts": True}, {"course_split_excerpts": True, "course_fact_review": True},
], indirect=True)
def test_verified_future_preference_without_duplicate_setting_refreshes_inline_draft(
    inline_scene, session,
):
    _, _, _, conversation, tutor, settings = inline_scene
    question = "下标越界了。以后排错默认只给提示，这次也一样。"
    accepted = say(inline_scene, question)
    evidence = {"applicability": "explicit_future", "mode": "hint", "quote": question,
                "condition_quote": "排错", "offered": False}
    reply = "先核对下标与长度的关系。"

    def author(wire):
        if wire["messages"][0]["content"].startswith("Check debugging evidence"):
            assert "scope_choice" not in str(wire) and "临时稿" not in str(wire)
            observed = {"preference_evidence": evidence}
            if settings.course_focused_review or settings.course_split_excerpts:
                assert "preceding_reply.debug_help" in wire["messages"][0]["content"]
                assert "preference_evidence" in wire["messages"][0]["content"]
                observed = {
                    "preference_evidence": {**evidence, "condition_quote": "以后排错"},
                    "equivalent_condition_quotes": ["排错"],
                }
            return httpx.Response(200, json=body(json.dumps({
                "relation": "new", "relation_quote": "下标越界了",
                **observed, "reason": "学员明确提出未来的排错方式。",
            })))
        payload = course_payload(wire)
        if "turn_scope" not in payload:
            return httpx.Response(200, json=body(json.dumps({
                "scope_choice": {
                    "surface": "quiet", "finish_intent": "continue",
                    "debug_context": {"relation": "new", "quote": "下标越界了"},
                    "help_request": {"mode": "hint", "quote": "只给提示"},
                    "preference_evidence": evidence,
                },
                "text": "临时稿：偏好没有保存。",
            })))
        assert payload["debug_preference_effects"]["standing_change"]["mode"] == "hint"
        return httpx.Response(200, json=body(json.dumps({"text": reply})))

    gateway, sent = hosted(settings, author)
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    rows = calls(tutor.database, accepted.run_id)
    assert [row["context_manifest"]["course_phase"] for row in rows] == [
        "author", "debug_admission", "continued_author", "review",
    ]
    assert "relation_only_review" not in rows[1]["context_manifest"]
    assert [wire["messages"][0]["content"].count(FOCUSED_FACT_POLICY.strip()) for wire in sent] == (
        [1, 0, 1, 1] if settings.course_focused_review or settings.course_split_excerpts
        else [0, 0, 0, 0]
    )
    boundaries = [wire["messages"][0]["content"].count(BOUNDARY_FACT_POLICY.strip())
                  for wire in sent]
    assert boundaries == (
        [1, 0, 1, 1] if settings.course_split_excerpts else [0, 0, 0, 0]
    )
    review = course_payload(sent[-1])
    candidate = review["candidate"]
    assert (candidate if settings.course_split_excerpts else json.loads(candidate))["text"] == reply
    assert review["turn_evidence"]["debug_preference_effects"]["standing_change"]["mode"] == "hint"
    turn = next(item for item in tutor.turn_history(session.token, conversation.id)
                if item.id == accepted.turn_id)
    assert turn.assistant_text == reply


@pytest.mark.parametrize("inline_scene", [{}, {"course_stable_facts": True}], indirect=True)
@pytest.mark.parametrize("scenario", ["trim", "rewrite", "stalled"])
def test_inline_text_revision_preserves_handoff_and_checks_impact(inline_scene, session, scenario):
    _, _, _, conversation, tutor, settings = inline_scene
    accepted = say(inline_scene, "字符串外面的引号也会显示吗？请只解释这一点。",
                   actions=("learning_example_runs.v2",))
    base = "字符串边界的引号不会显示。"
    extra = "请再完成一组练习。"
    draft = base + "\n\n" + extra
    reviews = []
    edits = []

    def handle(request):
        wire = json.loads(request.content)
        data = course_payload(wire)
        if "Independently review" in wire["messages"][0]["content"]:
            reviews.append(data)
            candidate = data["candidate"]
            if isinstance(candidate, str):
                candidate = json.loads(candidate)
            assert candidate["pacing"]["resume_at"] == "字符串边界"
            assert candidate["pacing"]["next_step"] == "wait_for_reply"
            result = report(data)
            if len(reviews) == 1 or settings.course_stable_facts:
                assert "revision_focus" not in data
            else:
                focus = data["revision_focus"]
                assert focus["changed"] == ["text"]
                assert focus["recheck"] == ["pacing_checks"]
                assert set(focus["previously_passed"]) == set(data["required_checks"]) - {
                    "pacing_checks",
                }
            if len(reviews) == 1 or scenario == "stalled":
                check = next(item for item in result["checks"] if item["code"] == "pacing_checks")
                check.update(verdict="changes_required", issues=[{
                    "code": "extra_task", "target_ref": "candidate.text",
                    "evidence_ref": extra, "repair_instruction": "Remove the extra assignment.",
                }])
                result["verdict"] = "changes_required"
            elif scenario == "trim" and settings.course_stable_facts:
                assert candidate["text"] == base
                assert data["text_revision"]["removed_suffix"] == "\n\n" + extra
                assert data["text_revision"]["candidate_call_id"] == reviews[0]["candidate_call_id"]
                assert "text_removal_impact" in data["required_checks"]
                assert "factual_grounding" in data["required_checks"]
            else:
                assert "text_revision" not in data
                assert data["required_checks"] == reviews[0]["required_checks"]
                if not settings.course_stable_facts:
                    assert len(data["required_checks"]) == 9
                    assert data["fact_review"] == "trace"
            return httpx.Response(200, json=body(json.dumps(result)))
        if not reviews:
            reply = {"scope_choice": {"surface": "conversation",
                                      "finish_intent": "continue",
                                      "debug_context": {"relation": "none"}},
                     "text": draft, "pacing": {"next_step": "wait_for_reply",
                                               "resume_at": "字符串边界"}}
        else:
            assert "All other fields are locked" in data["reply_contract"]
            edits.append(wire)
            instruction = json.loads(wire["messages"][-1]["content"])
            assert instruction["locked_handoff"]["pacing"]["resume_at"] == "字符串边界"
            if scenario == "stalled":
                reply = {"text": base + "。" * len(edits) + "\n\n" + extra}
            elif scenario == "rewrite":
                reply = {"text": "用于标记字符串边界的引号不是内容。"}
            elif len(edits) == 1:
                reply = {"text": "未经审核的收尾", "pacing": {"next_step": "wrap_up"}}
            else:
                assert instruction["last_errors"]
                reply = {"text": base}
        return httpx.Response(200, json=body(json.dumps(reply)))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    task = drain(tutor, settings, accepted, gateway, session.token)
    turn = next(item for item in tutor.turn_history(session.token, conversation.id)
                if item.id == accepted.turn_id)
    if scenario == "stalled":
        assert task.status == "blocked_protocol" and task.reason_code == "delivery_protocol_stalled"
        assert len(reviews) == 3 and turn.assistant_text is None
    else:
        assert task.status == "accepted" and len(reviews) == 2
        assert len(edits) == (2 if scenario == "trim" else 1)
        candidate = reviews[-1]["candidate"]
        assert turn.assistant_text == (
            json.loads(candidate) if isinstance(candidate, str) else candidate
        )["text"]
        assert reviews[-1]["candidate_call_id"] != reviews[0]["candidate_call_id"]


def test_inline_activity_waits_for_authorized_preparation(inline_scene, session):
    _, _, _, conversation, tutor, settings = inline_scene
    accepted = say(inline_scene, "我想自己改一下问候语。")
    intro = "把引号里的「你好」换成你想说的话。"
    provider, sent, prepared = composition_provider(
        settings, definition=greeting_editor(), reply_text=intro,
        pacing={"next_step": "wait_for_action", "resume_at": "继续改问候语"},
    )
    proposals = []

    def handle(request):
        wire = json.loads(request.content)
        if not proposals:
            assert "activity" in course_payload(wire)["available_surfaces"]
            assert all(REGISTRY[item["function"]["name"]].effect == "read"
                       for item in wire["tools"])
            proposals.append(wire)
            return httpx.Response(200, json=body(json.dumps({
                "scope_choice": {"surface": "activity", "finish_intent": "continue",
                                 "debug_context": {"relation": "none"}},
                "text": "未经准备的临时稿",
            })))
        assert "未经准备的临时稿" not in str(wire)
        return provider.transport.handle_request(request)

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert "prepare_learning_composition" in {item["function"]["name"] for item in sent[0]["tools"]}
    assert len(prepared) == 1 and "tools" not in sent[-1]
    turn = next(item for item in tutor.turn_history(session.token, conversation.id)
                if item.id == accepted.turn_id)
    assert turn.assistant_text == intro
    assert str(turn.learning_interaction.exact_handle) == prepared[0]["id"]


@pytest.mark.parametrize(("choice", "path"), [
    (None, []),
    ({"debug_context": {"relation": "none"}}, ["finish_intent"]),
    ({"debug_context": {"relation": "none"}, "finish_intent": "finish_requested",
      "wrap_up_request": "请结束本节"}, ["wrap_up_request"]),
])
def test_invalid_inline_scope_repairs_the_draft_without_a_standalone_decision(
    inline_scene, session, choice, path,
):
    *_, tutor, settings = inline_scene
    accepted = say(inline_scene, "字符串里有引号，我想知道要不要打印出来。")
    attempts = []

    def author(wire):
        attempts.append(wire)
        if len(attempts) == 1:
            return httpx.Response(200, json=body(json.dumps({
                "text": "未核验的回答", **({"scope_choice": choice} if choice else {}),
            })))
        issue = json.loads(wire["messages"][-1]["content"])["issues"][0]
        assert issue["code"] == "invalid_turn_scope"
        assert "scope_choice" in issue["repair_instruction"]
        diagnostic, = issue["diagnostics"]
        assert diagnostic["path"] == ["scope_choice", *path]
        assert diagnostic["message"]
        return httpx.Response(200, json=body(json.dumps({
            "scope_choice": {"surface": "conversation", "finish_intent": "continue",
                             "debug_context": {"relation": "none"}},
            "text": "表示字符串边界的引号不会打印出来。",
            "pacing": {"next_step": "wait_for_reply", "resume_at": "字符串"},
        })))

    gateway, sent = hosted(settings, author)
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert [row["context_manifest"]["course_phase"]
            for row in calls(tutor.database, accepted.run_id)] == [
        "author", "author_repair", "review",
    ]
    assert "未核验的回答" not in str(course_payload(sent[-1]))
    assert not sent[-1].get("tools")


@pytest.mark.parametrize("phase", ["review", "re_review", "review_format_repair"])
def test_review_rule_prefix_preserves_current_rules_and_dynamic_checks(phase):
    records = [
        {
            "turn_id": f"published-{index}",
            "completed_at": f"2026-12-10T12:0{index}:00+00:00",
            "focus": {"kind": "node", "node_key": "text"},
            "learner_text": f"Question {index}",
            "tutor_text": f"Authorized reply {index}",
        }
        for index in range(2)
    ]
    cases = [
        ({
            "scope_decision_rule": "Compare the effective scope to the current instruction.",
            "debug_preference_claim_checks": "Check the admitted preference effects.",
        }, records),
        ({"scope_decision_rule": "Use the legacy current-instruction rule."}, records[1:]),
        ({}, []),
    ]
    prefix = PublishedHistoryPrefix({"input_limit": 90000})
    for index, (rules, authorized) in enumerate(cases):
        payload = {
            "kind": "teaching",
            "teaching_turn_checks": "Check the visible teaching.",
            **rules,
            "turn_evidence": {
                "node": {"focus": {"node_key": f"node-{index}"}},
                "workspace": {"session": {"id": f"session-{index}"}},
                "history": {"conversation_history": authorized},
                "learner_messages": [f"Current instruction {index}"],
            },
            "pacing_checks": f"Use the current mode {index}.",
            "required_checks": ["pacing_checks"] if phase == "review_format_repair"
            else ["claim_boundaries", "pacing_checks"],
            "candidate": json.dumps({"text": f"Current candidate {index}"}),
            "candidate_call_id": f"candidate-{index}",
        }
        if phase == "re_review":
            payload["previous_corrections"] = [{"repair_instruction": "Keep the current scope."}]
        if phase == "review_format_repair":
            payload["format_repair"] = {"recorded_checks": ["claim_boundaries"]}
        role = SimpleNamespace(
            messages=[
                {"role": "system", "content": "Review the current candidate independently."},
                {"role": "user", "content": json.dumps(payload)},
            ],
            context_manifest={"node_turn_contract": 1, "course_phase": phase},
        )
        request = {
            "messages": course_messages(role),
            "response_format": {"type": "json_object"},
        }
        original = deepcopy(request)
        wire = prefix(request)
        snapshot = json.loads(wire["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
        tail = json.loads(wire["messages"][2]["content"])
        assert request == original
        assert wire["response_format"] == request["response_format"]
        assert course_payload(wire) == payload
        assert snapshot["history"]["conversation_history"] == authorized
        for name in ("scope_decision_rule", "debug_preference_claim_checks"):
            if name in rules:
                assert snapshot[name] == rules[name]
                assert list(snapshot).index(name) < list(snapshot).index("history")
            else:
                assert name not in snapshot
            assert name not in tail
        for name in ("pacing_checks", "required_checks", "candidate", "candidate_call_id"):
            assert name not in snapshot
            assert tail[name] == payload[name]
        assert tail["turn_evidence"]["node"] == payload["turn_evidence"]["node"]
        assert tail["turn_evidence"]["workspace"] == payload["turn_evidence"]["workspace"]
        if index:
            assert records[0]["tutor_text"] not in json.dumps(wire)


@pytest.mark.parametrize("node_scene", [{
    "environment_recipes": ["python-standard.v1"],
    "curriculum": {
        "basis": "model_knowledge",
        "technologies": [{"name": "Python", "version": "3.12"}],
        "texts": [],
        "project": {
            "title": "Greeting", "outcome": "Print a greeting held in a variable.",
            "conventions": ["Use one variable for the greeting."],
        },
    },
}], indirect=True)
@pytest.mark.parametrize("optional_runtime,stable_facts", [(True, False), (False, False),
                                                          (True, True)])
def test_default_history_appends_complete_public_turns_across_node_change(
    node_scene, session, optional_runtime, stable_facts,
):
    _, root, focus, conversation, original, settings = node_scene
    settings = replace(
        settings,
        course_context_enabled=optional_runtime,
        course_adaptive_routing=optional_runtime,
        course_inline_scope=True,
        course_stable_facts=stable_facts,
    )
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = f"Bearer {session.token}"
    tutor = TutorWorkflow(original.database, settings)
    scene = (client, root, focus, conversation, tutor, settings)
    environments = ExecutionEnvironmentWorkflow(original.database)
    demand = next(item for item in environments.snapshot(session.token).demands
                  if item.requirement.recipe_id == "python-standard.v1")
    questions = [
        "第一回合，先讲字符串里的引号。",
        "第二回合，只提示我该看哪里，我自己试。",
        "第三回合，再解释一下两种引号。",
        "请简短总结，结束本节。",
        "第二节先解释变量的作用，这轮先不做练习。",
    ]
    replies = [
        "第一轮的完整公开讲解。" + "原文中的引号会影响这一段示例。" * 40,
        "第二轮只改变字符串里的文字。",
        "第三轮说明两种引号可以围住同一段文字。",
        "字符串由引号围住，本节结束。",
        "变量名可以指向刚才那一段字符串。",
    ]
    published = []
    previous_by_phase = {}
    course_prefix = None
    review_rules = None
    author_system = None
    author_options = None
    private_reasoning = "unpublished-provider-thought"
    assert APPEND_ONLY_HISTORY_LAYOUT == "append-only-history.v17"

    def author(wire):
        index = len(published)
        reply = {
            "text": replies[index],
            "interaction": {"type": "none"},
            "pacing": {
                "next_step": "wrap_up" if index == 3 else "wait_for_reply",
                "resume_at": "" if index == 3 else "下一段文字",
                "check_topic": None,
            },
        }
        if index in {1, 3}:
            reply = {"text": replies[index]}
        if optional_runtime:
            reply["scope_choice"] = {
                **choice(questions[index]),
                "finish_intent": "finish_requested" if index == 3 else "continue",
                "debug_context": {"relation": "none"},
            }
        result = body(json.dumps(reply, ensure_ascii=False))
        result["choices"][0]["message"]["reasoning_content"] = private_reasoning
        return httpx.Response(200, json=result)

    def choice(question):
        if question == questions[1]:
            return {"surface": "quiet"}
        if question == questions[4]:
            return {"surface": "conversation",
                    "practice_choice": {"choice": "defer", "quote": "这轮先不做练习"}}
        return {"surface": "conversation", **(
            {"wrap_up_request": question} if question == questions[3] else {}
        )}

    gateway, sent = hosted(settings, author, scope=lambda wire: choice(
        json.loads(wire["messages"][-1]["content"])["turn"]["learner_messages"][-1],
    ))
    for index, question in enumerate(questions):
        if index == 2:
            environments.decide(
                session.token, demand.id, str(uuid4()),
                EnvironmentDecisionInput(
                    expected_requirement_revision=demand.requirement_revision,
                    expected_decision_revision=demand.decision_revision,
                    decision="decline",
                ),
            )
            demand = next(item for item in environments.snapshot(session.token).demands
                          if item.id == demand.id)
        if index == 4:
            state = client.get(root).json()
            ended = client.post(root + "/actions", json={
                "action": "finish_node",
                "focus": focus,
                "after_turn_id": str(published[-1]["turn_id"]),
                "expected_session_revision": state["revision"],
                "client_action_id": str(uuid4()),
            })
            assert ended.status_code == 200, ended.text
            focus = ended.json()["focus"]
            assert focus["node_key"] == "name"
            scene = (client, root, focus, conversation, tutor, settings)
        accepted = say(scene, question)
        assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
        records = calls(tutor.database, accepted.run_id)
        if optional_runtime:
            assert [row["context_manifest"]["course_phase"] for row in records] == [
                "author", "review",
            ]
        for phase in ("author", "review"):
            call = next(row for row in records
                        if row["context_manifest"].get("course_phase") == phase)
            assert call["context_manifest"]["course_prompt_layout"] == (
                STABLE_FACTS_LAYOUT if stable_facts else
                COURSE_SESSION_LAYOUT if optional_runtime else APPEND_ONLY_HISTORY_LAYOUT
            )
            wire = call["request"]
            assert any(request["messages"] == wire["messages"] for request in sent)
            snapshot = json.loads(wire["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
            if stable_facts or optional_runtime:
                assert list(snapshot)[-1] == "history"
                assert "learner_stated" in snapshot["history"]
            else:
                assert list(snapshot)[-3:] == ["node", "workspace", "history"]
            assert set(snapshot["node"]) == {"goal", "curriculum"}
            assert snapshot["node"]["goal"]["id"] == str(conversation.goal_id)
            curriculum = snapshot["node"]["curriculum"]
            assert set(curriculum) == {
                "plan_id", "plan_revision", "basis", "technologies", "texts", "project",
            }
            assert curriculum["technologies"] == [{"name": "Python", "version": "3.12"}]
            assert curriculum["plan_id"] == focus["plan_id"]
            assert curriculum["plan_revision"] == focus["expected_plan_revision"]
            assert set(snapshot["workspace"]) <= {"execution_environments", "example_run_surface"}
            environment_catalog = snapshot["workspace"]["execution_environments"]
            if optional_runtime and not stable_facts:
                assert set(environment_catalog) == {"plan_from", "recipes"}
                assert environment_catalog["plan_from"] == "curriculum"
                assert "session" in snapshot["initial_change"]
            else:
                assert set(environment_catalog) == {"plan_id", "plan_revision", "recipes"}
            assert "python-standard.v1" in [
                item["recipe_id"] for item in environment_catalog["recipes"]
            ]
            current_course = {key: snapshot[key] for key in ("node", "workspace")}
            if course_prefix is None:
                course_prefix = current_course
            assert current_course == course_prefix
            tail = json.loads(
                course_data_message(wire)["content"].removeprefix(CONTEXT_PREFIX),
            )
            if phase == "review":
                payload = course_payload(wire)
                current_rules = {
                    key: payload[key]
                    for key in ("scope_decision_rule", "debug_preference_claim_checks")
                    if key in payload
                }
                assert current_rules
                if review_rules is None:
                    review_rules = current_rules
                assert current_rules == review_rules
                for key, value in current_rules.items():
                    assert snapshot[key] == value and key not in tail
                    assert list(snapshot).index(key) < list(snapshot).index("history")
                for key in ("pacing_checks", "required_checks", "candidate", "candidate_call_id"):
                    if optional_runtime and key in {"pacing_checks", "required_checks"}:
                        assert key not in tail and snapshot[key] == payload[key]
                        continue
                    assert key not in snapshot
                    if key == "candidate" and "text_handoff" in tail[key]:
                        assert tail[key]["text_handoff"] == payload[key]["pacing"]["next_step"]
                        assert tail[key]["text"] == payload[key]["text"]
                    else:
                        assert tail[key] == payload[key]
                tail = tail["turn_evidence"]
            assert "goal" not in tail["node"]
            if optional_runtime:
                assert "curriculum" not in tail["node"]
                assert tail["origin"] == {"kind": "learner_message"}
            else:
                assert set(tail["node"]["curriculum"]) == {"nodes"}
            assert not {"focus", "confirmed_node", "node_material_plan"} & tail["node"].keys()
            assert "session" not in tail["workspace"]
            payload = course_payload(wire)
            restored = payload.get("turn_evidence", payload)
            assert [item["node_key"] for item in restored["node"]["curriculum"]["nodes"]] == [
                focus["node_key"],
            ]
            assert restored["node"]["focus"] == TeachingFocus(**focus).model_dump(mode="json")
            assert restored["node"]["confirmed_node"]["key"] == focus["node_key"]
            assert restored["workspace"]["session"]["node_pacing"]
            for key in ("plan_id", "plan_revision"):
                assert restored["workspace"]["execution_environments"][key] == curriculum[key]
            actual_environments = tail["workspace"]["execution_environments"]
            assert not {"plan_id", "plan_revision", "recipes"} & actual_environments.keys()
            assert {"engine", "demands", "usable_environments"} <= (
                restored["workspace"]["execution_environments"].keys()
            )
            actual_demand = next(item for item in actual_environments["demands"]
                                 if item["id"] == str(demand.id))
            assert actual_demand["status"] == demand.status
            assert actual_demand["decision"] == demand.decision
            events = snapshot["history"]["events"]
            history_ = [item for item in events if "turn_id" in item]
            if phase == "review":
                assert all(not {"node_material_plan", "material_demand"} & item["change"].keys()
                           for item in events if "change" in item)
            assert [item["turn_id"] for item in history_] == [
                str(item["turn_id"]) for item in published
            ]
            for item, expected, restored_item in zip(
                history_, published, restored["history"]["conversation_history"], strict=True,
            ):
                assert item["learner_text"] == expected["question"]
                assert item["tutor_text"] == expected["reply"]
                assert restored_item["focus"] == expected["focus"]
                if "focus" in item or not optional_runtime or stable_facts:
                    assert item["focus"] == expected["focus"]
                assert item["completed_at"]
            previous = previous_by_phase.get(phase, [])
            assert events[:len(previous)] == previous
            previous_by_phase[phase] = events
            assert private_reasoning not in json.dumps(snapshot)
            if phase == "author":
                assert wire["messages"][-1]["content"] == question
                system = wire["messages"][0]["content"].encode("utf-8")
                if author_system is None:
                    author_system = system
                assert system == author_system
                tools = {item["function"]["name"] for item in wire.get("tools", [])}
                assert tools and all(REGISTRY[name].effect == "read" for name in tools)
                assert (RECALL in tools) == optional_runtime
                assert "response_format" not in wire
                options = {key: value for key, value in wire.items() if key != "messages"}
                if author_options is None:
                    author_options = options
                assert options == author_options
                if optional_runtime:
                    assert "turn_scope" not in tail and "available_surfaces" in tail
                else:
                    assert tail["turn_scope"]["surface"] == choice(question)["surface"]
            else:
                assert "tools" not in wire and wire["response_format"] == {"type": "json_object"}
                if optional_runtime:
                    shared, marker, _ = author_system.partition(TEXT_TURN_RULES.strip().encode())
                    review_system = wire["messages"][0]["content"].encode()
                    assert marker and review_system.startswith(shared + marker)
                payload = course_payload(wire)
                draft = payload["candidate"]
                if isinstance(draft, str):
                    draft = json.loads(draft)
                assert "scope_choice" not in draft
                assert payload["turn_evidence"]["turn_scope"]["surface"] == choice(question)[
                    "surface"
                ]
                if index == 3:
                    assert payload["turn_evidence"]["turn_scope"]["wrap_up_request"] == question
                assert payload["turn_evidence"]["learner_messages"] == [question]
                assert draft["text"] == replies[index]
        visible = next(turn for turn in tutor.turn_history(session.token, conversation.id)
                       if turn.id == accepted.turn_id)
        assert visible.assistant_text == replies[index]
        published.append({
            "turn_id": accepted.turn_id, "question": question,
            "reply": replies[index], "focus": TeachingFocus(**focus).model_dump(mode="json"),
        })
    author_records = [item for item in previous_by_phase["author"] if "turn_id" in item]
    assert author_records == [item for item in previous_by_phase["review"] if "turn_id" in item]
    assert author_records[0]["tutor_text"] == replies[0]
    changes = [item["change"] for item in previous_by_phase["author"] if "change" in item]
    assert [change["confirmed_node"]["key"] for change in changes] == ["text", "name"]
    assert [change["material_demand"]["node_key"] for change in changes] == ["text", "name"]
    if optional_runtime and not stable_facts:
        for change in changes:
            demand = change["material_demand"]
            assert "consumer_ref" not in demand and "created_at" not in demand
            assert demand["plan_from"] == "focus"
    if optional_runtime:
        overflow_requests = []

        def overflow_author(wire):
            overflow_requests.append(wire)
            if len(overflow_requests) == 1:
                return httpx.Response(413, json={"error": {"message": "too large"}})
            return httpx.Response(200, json=body(json.dumps({
                **json.loads(FINAL), "scope_choice": {"surface": "conversation",
                                                      "finish_intent": "continue",
                                                      "debug_context": {"relation": "none"}},
            })))

        compacted = say(scene, "请回顾变量刚才保存的文字。")
        overflow_gateway, _ = hosted(settings, overflow_author)
        assert drain(tutor, settings, compacted, overflow_gateway, session.token).status == (
            "accepted"
        )
        assert len(overflow_requests) == 2
        assert len(json.dumps(overflow_requests[1])) < len(json.dumps(overflow_requests[0]))
        rows = calls(tutor.database, compacted.run_id)
        recovery = next(row for row in rows
                        if row["context_manifest"].get("course_projection", {}).get(
                            "overflow_recovery",
                        ))
        boundary = recovery["context_manifest"]["conversation_history_compaction"]
        assert boundary["reason"] == "overflow"
        saved = recovery["context_manifest"]["teaching_checkpoint"]
        assert saved["last_request"] == str(published[-1]["turn_id"])
        assert saved["handoff"]["resume_at"] == "下一段文字"
        assert saved["practice"]["choice"] == "defer"
        packed = json.loads(recovery["request"]["messages"][1]["content"].removeprefix(
            SNAPSHOT_PREFIX,
        ))["history"]
        prefix = packed["compressed_prefix"]
        assert prefix["through_turn_id"] == boundary["through_turn_id"]
        assert prefix["recent_excerpts"]
        cutoff = next(index for index, item in enumerate(published)
                      if str(item["turn_id"]) == boundary["through_turn_id"])
        assert [item["turn_id"] for item in packed["events"] if "turn_id" in item] == [
            str(item["turn_id"]) for item in published[cutoff + 1:]
        ]

        following = say(scene, "继续说明变量怎样保存另一段文字。")
        following_gateway, _ = hosted(settings, lambda _: httpx.Response(200, json=body(FINAL)))
        assert drain(tutor, settings, following, following_gateway, session.token).status == (
            "accepted"
        )
        following_calls = calls(tutor.database, following.run_id)
        assert [row["context_manifest"]["course_phase"] for row in following_calls] == [
            "scope", "author", "review",
        ]
        decision = following_calls[0]["request"]
        assert not decision.get("tools")
        scope_turn = json.loads(decision["messages"][-1]["content"])["turn"]
        assert scope_turn["learner_messages"] == ["继续说明变量怎样保存另一段文字。"]
        continuity = scope_turn["history"]["compaction_context"]
        assert continuity["before_compression"]["practice"]["quote"] == "这轮先不做练习"
        assert continuity["before_compression"]["handoff"] == saved["handoff"]
        assert continuity["pending_work_now"]
        assert [item["excerpt"]["text"] for item in continuity["prior_learner_requests"]] == [
            questions[-1], "请回顾变量刚才保存的文字。",
        ]
        assert private_reasoning not in str(continuity)
        assert course_payload(following_calls[1]["request"])["history"][
            "compaction_context"
        ] == continuity
        reviewed = course_payload(following_calls[2]["request"])["turn_evidence"]
        assert "practice_choice" not in reviewed["turn_scope"]
        assert reviewed["history"]["compaction_context"] == continuity
        following_author = next(row for row in following_calls
                                if row["context_manifest"].get("course_phase") == "author")
        retained = following_author["context_manifest"]["conversation_history_compaction"]
        assert retained["reason"] == "retained"
        assert "teaching_checkpoint" not in following_author["context_manifest"]
        assert retained["through_turn_id"] == boundary["through_turn_id"]
        following_history = json.loads(
            following_author["request"]["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX),
        )["history"]
        assert following_history["compressed_prefix"] == prefix
        assert following_history["events"][:-1] == packed["events"]
        latest = following_history["events"][-1]
        assert latest["turn_id"] == str(compacted.turn_id)
        assert latest["learner_text"] == "请回顾变量刚才保存的文字。"
        assert latest["tutor_text"] == json.loads(FINAL)["text"]
        resumed = say(scene, "那再换一个变量名，结果会改变吗？")
        next_model = replace(settings, model_name="next-course-model")
        resumed_gateway, _ = hosted(next_model, lambda _: httpx.Response(200, json=body(json.dumps({
            **json.loads(FINAL), "scope_choice": {"surface": "conversation",
                                                  "finish_intent": "continue",
                                                  "debug_context": {"relation": "none"}},
        }))))
        assert drain(tutor, settings, resumed, resumed_gateway, session.token).status == "accepted"
        resumed_calls = calls(tutor.database, resumed.run_id)
        assert [row["context_manifest"]["course_phase"]
                for row in resumed_calls] == ["author", "review"]
        assert "compaction_context" not in course_payload(resumed_calls[0]["request"])["history"]
        restored = course_payload(resumed_calls[0]["request"])["history"]["conversation_history"]
        assert restored[0]["learner_text"] == questions[0]
        assert "conversation_history_compaction" not in resumed_calls[0]["context_manifest"]
        assert private_reasoning not in str(resumed_calls[0]["request"])


def test_compaction_context_uses_only_currently_visible_same_node_sources():
    focus = {"node_key": "current"}
    facts = {
        "node": {"focus": focus},
        "history": {"conversation_history": [
            {"turn_id": "older", "focus": {"node_key": "other"}, "learner_text": "另一节"},
            {"turn_id": "learner", "focus": focus, "learner_text": "为什么？" * 200},
            {"turn_id": "automatic", "focus": focus, "learner_text": None},
        ]},
        "observations": {"unresolved": [{"node_key": "other"}, {"node_key": "current"}]},
    }
    cut = {"turn_id": "automatic", "checkpoint": {
        "handoff": {"turn_id": "withdrawn", "resume_at": "已撤回"},
        "practice": {"turn_id": "older", "choice": "defer"},
        "folded_request": "older", "last_request": "learner",
    }}
    context = compaction_context(cut, facts, False)
    assert not context["before_compression"]
    assert context["unresolved_now"] == [{"node_key": "current"}]
    request, = context["prior_learner_requests"]
    assert request["turn_id"] == "learner" and request["excerpt"]["truncated"]
    assert compaction_context({**cut, "turn_id": "withdrawn"}, facts, False) is None
    first = compaction_context({"turn_id": "learner", "checkpoint": {}}, facts, False)
    assert first["prior_learner_requests"] == [request]
    assert not first["before_compression"]


@pytest.mark.parametrize(("question", "scope", "handoff"), [
    ("回看我之前的例子，只给一个提示。", {"surface": "quiet"}, "wait_for_reply"),
    ("结合我之前的例子总结，结束本节。", {"surface": "conversation", "wrap_up_request": "结束本节"},
     "wrap_up"),
])
def test_text_author_can_read_history_without_changing_handoff(node_scene, session, question,
                                                              scope, handoff):
    client, root, _, _, tutor, settings = node_scene
    _, ids = seed(node_scene)
    accepted = say(node_scene, question)
    authored = []

    def author(wire):
        authored.append(wire)
        if len(authored) == 1:
            return exchange(RECALL, {"turn_id": str(ids[0]), "offset": 0, "limit": len(QUOTE)},
                            "read_previous")
        assert wire["tools"] == authored[0]["tools"]
        result = wire["messages"][-1]
        assert result["role"] == "tool" and result["tool_call_id"] == "read_previous"
        assert json.loads(result["content"])["text"] == QUOTE
        return httpx.Response(200, json=body('{"text":"注意原例的循环边界。"}'))

    gateway, _ = hosted(settings, author, scope=lambda _: scope)
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert len(authored) == 2 and tutor.get(session.token, accepted.run_id).tool_count == 1
    assert client.get(root).json()["node_window"]["next_step"] == handoff


def test_responses_reasoning_only_follows_its_own_node_tool_call(inline_scene, session):
    *_, original, settings = inline_scene
    _, ids = seed(inline_scene)
    settings = replace(settings, model_protocol="openai_responses", model_thinking="enabled",
                       model_name="deepseek-flash", model_stage_thinking="{}")
    tutor = TutorWorkflow(original.database, settings)
    accepted = say(inline_scene, "请回看之前的例子，简短说明边界。")
    reasoning = {"type": "reasoning", "content": [
        {"type": "reasoning_text", "text": "private-lookup-state"},
    ]}
    tool = {"type": "function_call", "call_id": "recall1", "name": RECALL,
            "arguments": json.dumps({"turn_id": str(ids[0]), "offset": 0, "limit": len(QUOTE)})}
    sent = []

    def handle(request):
        wire = json.loads(request.content)
        sent.append(wire)
        if len(sent) == 1:
            assert RECALL in {definition["name"] for definition in wire["tools"]}
            response = responses_result(output=[reasoning, tool])
        elif len(sent) == 2:
            assert wire["instructions"] == sent[0]["instructions"]
            assert wire["tools"] == sent[0]["tools"]
            assert wire["input"][:-3] == sent[0]["input"]
            assert wire["input"][-3:-1] == [reasoning, tool]
            result = wire["input"][-1]
            assert result["type"] == "function_call_output" and result["call_id"] == "recall1"
            assert json.loads(result["output"])["text"] == QUOTE
            response = responses_result(json.dumps({
                "text": "原例中需要保持循环边界不变。",
                "scope_choice": {"debug_context": {"relation": "none"},
                                 "handoff": "wait_for_reply", "resume_at": "循环边界"},
            }))
        else:
            assert "private-lookup-state" not in str(wire) and not wire.get("tools")
            review = course_payload(wire)
            response = responses_result(json.dumps(report(review)))
        return sse_response({"type": "response.completed", "response": response})

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert len(sent) == 3
    assert [item["context_manifest"]["course_phase"]
            for item in calls(tutor.database, accepted.run_id)] == [
        "author", "tool_followup", "review",
    ]


def test_phase_request_durable_summary_recall_and_no_duplicate_charge(node_scene, session):
    state, ids = seed(node_scene)
    *_, tutor, settings = node_scene
    accepted = say(node_scene, "只给提示，回看先前的循环。")
    authored = []

    def author(wire):
        authored.append(wire)
        assert RECALL in {item["function"]["name"] for item in wire["tools"]}
        if len(authored) == 1:
            return exchange(COMPACT, {}, "phase")
        if len(authored) == 2:
            assert all(item["tutor_excerpt"] == QUOTE for item in prior_replies(history(wire)))
            return exchange(RECALL, {"turn_id": str(ids[0]), "offset": 5, "limit": 18}, "reread")
        assert json.loads(wire["messages"][-1]["content"])["text"] == QUOTE[5:23]
        return httpx.Response(200, json=body(FINAL))

    gateway, sent = hosted(settings, author)
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    receipts = calls(state.database, accepted.run_id)
    assert len([r for r in receipts if r["policy_snapshot"]["stage"] == CHECKPOINT]) == 1
    check = next(r for r in receipts if r["policy_snapshot"]["stage"] == CHECKPOINT)
    assert check["applied"] and check["usage"]["prompt_tokens"] == 150
    review = course_payload(sent[-1])
    assert "行号不是成绩" in str(prior_replies(review["turn_evidence"]["history"]))
    assert not {"context_compact", "read_course_context"} & {t.name for t in course_tool_catalog()}
    turn = next(t for t in tutor.turn_history(session.token, state.conversation.id)
                if t.id == accepted.turn_id)
    assert turn.assistant_text == "请先检查循环边界。"
    assert "selections" not in turn.model_dump_json()
    client = node_scene[0]
    usage = client.get(f"/v1/conversations/{state.conversation.id}/usage/calls").json()
    usage = sorted((item for item in usage if item["run_id"] == str(accepted.run_id)),
                   key=lambda item: item["step"])
    assert [item["phase"] for item in usage] == [
        "scope", "author", "checkpoint", "tool_followup", "tool_followup", "review",
    ]
    assert [item["review_verdict"] for item in usage] == [None] * 5 + ["accepted"]
    assert sum(item["tool_boundaries"]["attempts"] for item in usage) == 2
    assert "原文" not in json.dumps(usage, ensure_ascii=False)
    assert client.get(f"/v1/call-receipts/{usage[-1]['call_id']}").json()["review_verdict"] == (
        "accepted"
    )
    accepted2 = say(node_scene, "继续讲。")
    next_gateway, next_sent = hosted(settings, lambda _: httpx.Response(200, json=body(FINAL)))
    assert drain(tutor, settings, accepted2, next_gateway, session.token).status == "accepted"
    next_history = next(history(wire) for wire in next_sent
                        if course_data_message(wire)["content"].startswith(CONTEXT_PREFIX))
    assert next(item for item in prior_replies(next_history)
                if item["turn_id"] == str(ids[0]))["tutor_excerpt"] == QUOTE
    assert not any(r["policy_snapshot"]["stage"] == CHECKPOINT
                   for r in calls(state.database, accepted2.run_id))


@pytest.mark.parametrize("outcome", ["invalid", "rejected", "summary_413", "unknown"])
def test_idle_summary_failure_preserves_facts_and_unknown_never_resends(
    node_scene, session, outcome,
):
    state, _ = seed(node_scene, idle=True)
    *_, tutor, settings = node_scene
    accepted = say(node_scene, "回来继续讲。")
    attempts = []

    def on_summary(sources):
        attempts.append(sources)
        if outcome == "unknown":
            raise httpx.ReadTimeout("offline transport lost the receipt")
        if outcome in {"rejected", "summary_413"}:
            return httpx.Response(413 if outcome == "summary_413" else 400,
                                  json={"error": {"code": "bad_request"}})
        return httpx.Response(200, json=body('{"selections":[{"quote":"invented mastery"}]}'))

    gateway, _ = hosted(settings, lambda _: httpx.Response(200, json=body(FINAL)), on_summary)
    loop = AgentLoop(tutor, gateway)
    for _ in range(7):
        loop.run(accepted.run_id)
    task = tutor.delivery_task(session.token, accepted.delivery_task_id)
    assert task.status == ("blocked_unknown" if outcome == "unknown" else "accepted")
    assert len(attempts) == 1
    records = calls(state.database, accepted.run_id)
    summary = next(r for r in records if r["policy_snapshot"]["stage"] == CHECKPOINT)
    assert summary["status"] == {
        "unknown": "unknown", "invalid": "result_recorded", "rejected": "failed_known",
        "summary_413": "failed_known",
    }[outcome]
    if outcome != "unknown":
        author = next(r for r in records if r["context_manifest"].get("course_projection", {})
                      .get("reason") == "idle")
        assert "行号不是成绩" in str(prior_replies(history(author["request"])))
        assert "invented mastery" not in str(author["request"])


@pytest.mark.parametrize("second_rejection", [False, True])
def test_confirmed_413_only_retries_once_with_smaller_input(node_scene, session, second_rejection):
    state, _ = seed(node_scene)
    *_, tutor, settings = node_scene
    accepted = say(node_scene, "继续。")
    tried = []

    def author(wire):
        tried.append(wire)
        if len(tried) == 1 or second_rejection:
            return httpx.Response(413, json={"error": {"message": "too large"}})
        return httpx.Response(200, json=body(FINAL))

    gateway, _ = hosted(settings, author)
    loop = AgentLoop(tutor, gateway)
    for _ in range(8):
        loop.run(accepted.run_id)
    assert len(tried) == 2 and len(json.dumps(tried[1])) < len(json.dumps(tried[0]))
    assert prior_replies(history(tried[0]))[0]["tutor_excerpt"]
    assert "tutor_excerpt" not in prior_replies(history(tried[1]))[0]
    attempts = [r for r in calls(state.database, accepted.run_id)
                if r["context_manifest"].get("course_projection")]
    assert attempts[0]["status"] == "failed_known" and attempts[0]["http_status"] == 413
    assert attempts[1]["context_manifest"]["course_projection"]["overflow_recovery"]
    if not second_rejection:
        assert tutor.delivery_task(session.token, accepted.delivery_task_id).status == "accepted"


def test_read_scope_search_earliest_original_and_live_denial(node_scene, session, workflow):
    state, ids = seed(node_scene)
    _, _, focus, conversation, tutor, settings = node_scene
    earlier_node = save_turn(state, node="name", reply="An earlier published node explanation.")
    hidden = save_turn(state, node="name", reply="SECRET other revision", revision=2)
    future = save_turn(state, node="text", at=datetime.now(UTC) + timedelta(minutes=10))
    accepted = say(node_scene, "回顾之前课上讲过什么。")
    other = workflow.create_session("Other")
    with state.database.transaction() as conn:
        actor = Identity(PgIdentityStore(conn)).authenticate(other.token)
        assert not LearningMemory(conn).history_rows(
            actor, conversation.id, TeachingFocus(**focus), accepted.turn_id, query="Example",
        )
    chain = [
        {"query": "Example 0:"}, {"query": "published node explanation"},
        {"turn_id": str(ids[0]), "speaker": "learner"},
        {"turn_id": str(earlier_node)},
        {"turn_id": str(hidden)}, {"turn_id": str(future)}, {"turn_id": "malformed"},
    ]
    results = []

    def author(wire):
        if wire["messages"][-1]["role"] == "tool":
            results.append(json.loads(wire["messages"][-1]["content"]))
        if len(results) < len(chain):
            return exchange(RECALL, chain[len(results)], f"read-{len(results)}")
        return httpx.Response(200, json=body(FINAL))

    gateway, _ = hosted(settings, author)
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert [item["turn_id"] for item in results[0]["items"]] == [str(ids[0])]
    assert results[1]["items"] == []
    assert results[2]["text"] == "提示，不要答案。"
    assert results[3]["text"] == "An earlier published node explanation."
    assert [r["status"] for r in results[4:]] == ["rejected"] * 3
    assert "SECRET" not in str(results)
    memory = next(row["context_manifest"]["learning_memory"]
                  for row in calls(state.database, accepted.run_id)
                  if row["context_manifest"].get("course_phase") == "author")
    assert str(earlier_node) in memory["prior_turn_ids"]
    assert str(hidden) not in memory["prior_turn_ids"]
    assert str(future) not in memory["prior_turn_ids"]
    client = node_scene[0]
    path = f"/v1/conversations/{conversation.id}/usage/calls"
    public = [call for call in client.get(path).json() if call["run_id"] == str(accepted.run_id)]
    counters = [call["tool_boundaries"] for call in public]
    assert sum(item["attempts"] for item in counters) == 7
    assert sum(item["denied"] for item in counters) == 0
    assert sum(item["unclassified"] for item in counters) == 2
    assert sum(item["invalid_arguments"] for item in counters) == 1
    other_auth = {"Authorization": f"Bearer {other.token}"}
    assert client.get(path, headers=other_auth).json() == []
    private_detail = client.get(f"/v1/call-receipts/{public[0]['call_id']}", headers=other_auth)
    assert private_detail.status_code == 404
    with state.database.transaction() as conn:
        dependent = LearningMemory(conn).forget_history([ids[0]])
        assert accepted.run_id in dependent
        Deliveries(conn).discard_source_inputs(dependent)
        Runs(conn).forget_run_content(dependent)
        last = Runs(conn).latest(accepted.run_id)
        assert last.request.get("content_purged") and last.response_body is None
        assert all(not result for result in Runs(conn).tool_outputs(accepted.run_id, RECALL))
    assert any(record["usage"] for record in calls(state.database, accepted.run_id))


def test_archived_tool_recall_reads_exact_original_page_without_refolding(
    node_scene, session, monkeypatch,
):
    *_, tutor, settings = node_scene
    original = "one\n" * 9000 + "汉字"
    monkeypatch.setattr("leornian.bootstrap.tools.component_directory",
                        lambda names: [{"name": names[0], "details": original}])
    accepted = say(node_scene, "读一下组件资料。")
    authored = []

    def author(wire):
        authored.append(wire)
        if len(authored) == 1:
            return exchange("get_learning_component_contracts", {"names": ["CodeEditor"]}, "doc")
        result = json.loads(wire["messages"][-1]["content"])
        if len(authored) == 2:
            assert result["read_original"]["tool_call_id"] == "doc"
            return exchange(RECALL, {"tool_call_id": "doc", "offset": 170, "limit": 99}, "page")
        expected = json.dumps({"status": "completed", "schema_version": "learning_composition.v2",
                               "components": [{"name": "CodeEditor", "details": original}]},
                              ensure_ascii=False)
        assert result["text"] == expected[170:269] and result["next_offset"] == 269
        return httpx.Response(200, json=body(FINAL))

    gateway, _ = hosted(settings, author)
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert len(authored) == 3
    report_ = next(r["context_manifest"]["course_projection"]
                   for r in calls(tutor.database, accepted.run_id)
                   if r["context_manifest"].get("course_projection", {}).get("masked"))
    assert report_["after_estimate"] < report_["before_estimate"]


def test_cancel_during_checkpoint_never_installs_quote_or_delivers(node_scene, session):
    state, ids = seed(node_scene, idle=True)
    *_, tutor, settings = node_scene
    accepted = say(node_scene, "继续。")

    def cancel(sources):
        tutor.cancel(session.token, accepted.run_id)
        return httpx.Response(200, json=body(json.dumps({"selections": [
            {"turn_id": item["turn_id"], "quote": QUOTE} for item in sources
        ]})))

    gateway, _ = hosted(settings, lambda _: pytest.fail("unexpected author dispatch"), cancel)
    for _ in range(5):
        AgentLoop(tutor, gateway).run(accepted.run_id)
    assert tutor.delivery_task(session.token, accepted.delivery_task_id).status == "cancelled"
    with state.database.transaction() as conn:
        assert not conn.execute("SELECT 1 FROM tutor.context_quotes WHERE turn_id=ANY(%s)",
                                (ids,)).fetchall()


def test_revocation_invalidates_frozen_history_and_cache_offsets(memory_setup):
    state = memory_setup
    ids = [save_turn(state, node=state.focus.node_key, reply=QUOTE * 22) for _ in range(5)]
    current = save_turn(state, node=state.focus.node_key, complete=False)

    def build(connection):
        return TeachingMemory.build_in(connection, state.actor, state.conversation, state.focus,
                                       before_turn_id=current, node_dialogue=True,
                                       course_history=True)

    with state.database.transaction() as conn:
        store = LearningMemory(conn)
        store.save_quotes({str(ids[0]): [0, len(QUOTE)]})
        snapshot, frozen = build(conn)
        assert frozen["quote_offsets"] == {str(ids[0]): [0, len(QUOTE)]}
        assert any(item["turn_id"] == str(ids[0]) for item in snapshot["prior_replies"])
        Knowledge(conn).revoke(state.actor, state.sources[1].id, 1)
        fresh, manifest = build(conn)
        assert "prior_replies" not in fresh and "quote_offsets" not in manifest
        with pytest.raises(BusinessError, match=".+"):
            TeachingMemory.require_current_in(conn, state.actor, state.conversation.goal_id, frozen)
        assert store.forget_history([ids[0], uuid4()]) == []
        assert not conn.execute("SELECT 1 FROM tutor.context_quotes WHERE turn_id=%s",
                                (ids[0],)).fetchone()


def test_quote_policy_rotation_invalidates_cache_without_downgrade(memory_setup, monkeypatch):
    state = memory_setup
    ids = [save_turn(state, node=state.focus.node_key, reply=QUOTE * 10) for _ in range(5)]
    current = save_turn(state, node=state.focus.node_key, complete=False)
    with state.database.transaction() as conn:
        store = LearningMemory(conn)
        scope = (state.actor, state.conversation.id, state.focus, current)
        store.save_quotes({ids[0]: [0, len(QUOTE)]})
        monkeypatch.setattr("leornian.modules.tutor.learning_memory.QUOTE_POLICY_REVISION", 2)
        assert not store.history_rows(*scope, oldest_quotes=True)
        assert store.history_rows(*scope, turn_id=ids[0])[0]["assistant_text"] == QUOTE * 10
        store.save_quotes({ids[0]: [4, len(QUOTE)]})
        assert store.history_rows(*scope, oldest_quotes=True)[0]["start_offset"] == 4
        monkeypatch.setattr("leornian.modules.tutor.learning_memory.QUOTE_POLICY_REVISION", 1)
        store.save_quotes({ids[0]: [0, len(QUOTE)]})
        assert not store.history_rows(*scope, oldest_quotes=True)


@pytest.mark.parametrize(("dialogue", "snapshot", "indexed", "layout"), [
    (False, False, False, APPEND_ONLY_HISTORY_LAYOUT), (True, False, False, "dialogue-prefix.v3"),
    (False, True, False, "course-snapshot.v4"), (True, True, False, "course-history.v5"),
    (True, True, True, "indexed-history.v6"),
])
def test_prepared_author_dispatch_does_not_reproject(node_scene, session, monkeypatch,
                                                     dialogue, snapshot, indexed, layout):
    *_, tutor, settings = node_scene
    accepted = say(node_scene, "这道练习的循环还要再做一遍吗？")
    settings = replace(settings, course_dialogue_prefix=dialogue, course_snapshot_prefix=snapshot,
                       course_indexed_history=indexed)
    gateway, _ = hosted(settings, lambda _: httpx.Response(200, json=body(FINAL)))
    loop = AgentLoop(tutor, gateway)
    loop.run(accepted.run_id)
    real_dispatch = tutor.dispatch

    def stop(lease, _call_id):
        tutor.yield_run(lease)
        return False

    monkeypatch.setattr(tutor, "dispatch", stop)
    loop.run(accepted.run_id)
    frozen = calls(tutor.database, accepted.run_id)[-1]
    assert frozen["status"] == "prepared" and frozen["context_manifest"]["course_projection"]
    assert frozen["context_manifest"]["course_prompt_layout"] == layout
    messages = frozen["request"]["messages"]
    if snapshot or layout == APPEND_ONLY_HISTORY_LAYOUT:
        assert messages[1]["content"].startswith(SNAPSHOT_PREFIX)
    content = course_data_message(frozen["request"])["content"]
    facts = json.loads(content.removeprefix(CONTEXT_PREFIX))
    assert ("node_continuity" in facts) == (dialogue and not snapshot)
    if snapshot and dialogue:
        assert facts["history"]["dialogue"] == []
    monkeypatch.setattr(tutor, "dispatch", real_dispatch)
    monkeypatch.setattr("leornian.agent_runtime.context_compaction.CourseProjection.__call__",
                        lambda *_: pytest.fail("prepared request was projected again"))
    with monkeypatch.context() as frozen_layout:
        frozen_layout.setattr("leornian.agent_runtime.loop.course_messages",
                              lambda *_: pytest.fail("prepared request was reordered"))
        frozen_layout.setattr("leornian.agent_runtime.loop.dialogue_prefix",
                              lambda *_: pytest.fail("prepared request was packed again"))
        frozen_layout.setattr("leornian.agent_runtime.loop.snapshot_prefix",
                              lambda *args, **kwargs: pytest.fail("prepared snapshot repacked"))
        frozen_layout.setattr("leornian.agent_runtime.loop.stable_prefix",
                              lambda *args, **kwargs: pytest.fail("prepared history repacked"))
        frozen_layout.setattr("leornian.agent_runtime.loop.PublishedHistoryPrefix",
                              lambda *args, **kwargs: pytest.fail("prepared transcript repacked"))
        loop.run(accepted.run_id)
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    row = next(r for r in calls(tutor.database, accepted.run_id) if r["id"] == frozen["id"])
    assert row["status"] == "result_recorded" and row["request"] == frozen["request"]


@pytest.mark.parametrize("existing_revision", [False, True])
def test_recovered_scope_does_not_send_its_rejected_response_to_author(
    node_scene, session, existing_revision,
):
    *_, tutor, settings = node_scene
    accepted = say(node_scene, "这次要接着做前面的循环练习吗？")
    settings = replace(settings, course_snapshot_prefix=True)
    prior_issue = {"code": "request_alignment", "repair_instruction": "Keep the loop example."}
    if existing_revision:
        with tutor.database.transaction() as conn:
            store = Deliveries(conn)
            store.repair(store.for_run(accepted.run_id), [prior_issue])
    scope_calls = []
    rejected = '{"surface":"invalid-scope-output"}'

    def respond(request):
        wire = json.loads(request.content)
        if decision := scope_decision(wire):
            scope_calls.append(wire)
            if len(scope_calls) == 1:
                return httpx.Response(200, json=body(rejected))
            assert json.loads(wire["messages"][-1]["content"])["issues"][0][
                "previous_response"
            ] == rejected
            return httpx.Response(200, json=decision)
        if "Independently review" in wire["messages"][0]["content"]:
            return httpx.Response(200, json=body(json.dumps(
                report(json.loads(wire["messages"][-1]["content"])),
            )))
        assert "invalid-scope-output" not in json.dumps(wire)
        if existing_revision:
            assert json.loads(wire["messages"][-1]["content"])["issues"] == [prior_issue]
        return httpx.Response(200, json=body(FINAL))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(respond))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    rows = calls(tutor.database, accepted.run_id)
    assert len(scope_calls) == 2 and "invalid-scope-output" in rows[0]["response_body"]
    assert rows[2]["context_manifest"]["course_phase"] == (
        "author_repair" if existing_revision else "author"
    )


def test_role_journal_two_deliveries_use_current_candidate_and_owner_scoped_history(
    node_scene, session,
):
    *_, tutor, settings = node_scene
    settings = replace(settings, course_role_journal=True, course_indexed_history=True,
                       course_dialogue_prefix=True, course_snapshot_prefix=True)

    def respond(request):
        wire = json.loads(request.content)
        messages = wire["messages"]
        state = json.loads(messages[2]["content"])["state"]
        for message in messages[3:]:
            patch = json.loads(message["content"])
            apply_changes(state, patch.get("updates", patch.get("current_only")))
        if "turn" in state:
            decision = scope_decision({**wire, "messages": [
                messages[0], {"role": "user", "content": json.dumps(state)},
            ]})
        elif "candidate" in state:
            decision = body(json.dumps(report(state)))
        else:
            decision = body(FINAL)
        return httpx.Response(200, json=decision)

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(respond))
    results = []
    for question in ("先讲一下循环。", "再讲一下循环边界。"):
        accepted = say(node_scene, question)
        assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
        results.append({row["context_manifest"]["course_phase"]: row
                        for row in calls(tutor.database, accepted.run_id)})
    for phase in ("scope", "author", "review"):
        initial, following = (group[phase] for group in results)
        manifest = following["context_manifest"]
        assert manifest["course_prompt_layout"] == JOURNAL_LAYOUT
        assert manifest["course_journal"]["previous_call_id"] == str(initial["id"])
        assert manifest["course_journal"]["action"] == "append"
        assert following["request"]["messages"][:3] == initial["request"]["messages"][:3]
    with tutor.database.transaction() as conn:
        runs = Runs(conn)
        row = runs.lock(accepted.run_id)
        prior = runs.lock(results[0]["scope"]["run_id"])["input_ref"]
        author = results[0]["author"]
        arguments = (prior, "author", author["endpoint"], author["context_manifest"])
        assert runs.previous_course_journal(row, *arguments)["id"] == author["id"]
        for changed in ("actor_id", "scope_id"):
            assert runs.previous_course_journal({**row, changed: uuid4()}, *arguments) is None
        assert runs.previous_course_journal(row, *arguments[:-1], {
            **arguments[-1], "model_binding": {"different_account": True},
        }) is None


@pytest.mark.parametrize("journal", [False, True])
def test_prepared_journal_does_not_dispatch_after_material_revocation(
    memory_setup, session, monkeypatch, journal,
):
    from leornian.bootstrap.teaching_sessions import TeachingSessionWorkflow
    from leornian.bootstrap.tutor import TutorWorkflow
    from leornian.modules.tutor.contracts import TurnInput
    from leornian.modules.tutor.teaching_session_contracts import OpenTeachingSession

    state = memory_setup
    earlier_turn = save_turn(
        state, node=state.focus.node_key, reply="An earlier authorized teaching explanation.",
    )
    focus = state.focus.model_copy(update={"node_key": "paths"})
    settings = replace(state.settings, delivery_enabled=True, course_role_journal=journal,
                       course_indexed_history=journal, course_dialogue_prefix=journal,
                       course_snapshot_prefix=journal, model_context_tokens=65536,
                       model_max_output_tokens=8192)
    tutor = TutorWorkflow(state.database, settings)
    TeachingSessionWorkflow(state.database).command(session.token, state.conversation.id,
        OpenTeachingSession(action="open", client_action_id=uuid4(), expected_session_revision=0,
                            focus=focus))
    accepted = tutor.submit(session.token, state.conversation.id, str(uuid4()), TurnInput(
        text="讲一下当前节点。", focus=focus, teaching_session_revision=1, node_pacing=True,
        presentation_capabilities={"versions": ["learning_composition.v2"]},
    ))
    def respond(request):
        decision = scope_decision(json.loads(request.content))
        assert decision is not None, "Revoked history reached author dispatch."
        return httpx.Response(200, json=decision)

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(respond))
    loop = AgentLoop(tutor, gateway)
    dispatch = tutor.dispatch
    with monkeypatch.context() as held:
        def hold(lease, call_id):
            current = calls(state.database, accepted.run_id)[-1]
            if not journal and current["context_manifest"].get("deciding_turn_scope"):
                return dispatch(lease, call_id)
            tutor.yield_run(lease)
            return False

        held.setattr(tutor, "dispatch", hold)
        loop.run(accepted.run_id)
    prepared = calls(state.database, accepted.run_id)[-1]
    assert prepared["status"] == "prepared"
    assert prepared["context_manifest"]["course_prompt_layout"] == (
        JOURNAL_LAYOUT if journal else COURSE_SESSION_LAYOUT
    )
    if not journal:
        snapshot = json.loads(prepared["request"]["messages"][1]["content"].removeprefix(
            SNAPSHOT_PREFIX,
        ))
        assert next(item["turn_id"] for item in snapshot["history"]["events"]
                    if "turn_id" in item) == str(earlier_turn)
    with state.database.transaction() as conn:
        Knowledge(conn).revoke(state.actor, state.sources[0 if journal else 1].id, 1)
    loop.run(accepted.run_id)
    after = calls(state.database, accepted.run_id)[-1]
    assert after["id"] == prepared["id"]
    assert not after["dispatched_at"] and after["request"] == prepared["request"]
    assert tutor.get(session.token, accepted.run_id).status == "failed"


def test_early_verified_quote_survives_when_original_leaves_recent_window(memory_setup):
    state = memory_setup
    head = save_turn(state, node=state.focus.node_key, reply="开头：" + QUOTE + "后续")
    for index in range(18):
        save_turn(state, node=state.focus.node_key, reply=f"Later delivered explanation {index}")
    current = save_turn(state, node=state.focus.node_key, complete=False)
    with state.database.transaction() as conn:
        LearningMemory(conn).save_quotes({str(head): [3, 3 + len(QUOTE)]})
        memory, manifest = TeachingMemory.build_in(
            conn, state.actor, state.conversation, state.focus, before_turn_id=current,
            node_dialogue=True, course_history=True,
        )
        assert str(head) not in [item["turn_id"] for item in memory["prior_replies"]]
        assert memory["retained_quotes"][0]["tutor_excerpt"] == QUOTE
        assert memory["retained_quotes"][0]["turn_id"] == str(head)
        assert str(head) in manifest["prior_turn_ids"]


def test_no_safe_reduction_stops_before_resending_same_request(node_scene, session):
    _, _, _, _, tutor, settings = node_scene
    accepted = say(node_scene, "没有可压缩的历史。")
    tried = []

    def rejected(wire):
        tried.append(wire)
        return httpx.Response(400, json={"error": {"code": "context_length_exceeded"}})

    gateway, _ = hosted(settings, rejected)
    for _ in range(5):
        AgentLoop(tutor, gateway).run(accepted.run_id)
    assert len(tried) == 1
    assert tutor.get(session.token, accepted.run_id).error_code == "context_too_large"
