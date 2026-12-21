import json
from io import StringIO
from uuid import uuid4

import httpx
import pytest
from test_composition_practice import definition_for
from test_dt_model_protocols import responses_result, sse_response
from test_knowledge_responses import response_definition
from test_teaching_delivery import course_payload, report

from evaluations.artifact_study import ArtifactStudy, artifact_cases
from evaluations.cache_prefix import course_rows, summarize
from evaluations.generation_study import generation_cases
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.platform.config import Settings


def test_artifact_cases_cover_both_course_batches():
    cases = artifact_cases()
    assert cases.keys() == generation_cases().keys()
    assert sum("slot" in case for case in cases.values()) == 7
    assert sum("min_steps" in case for case in cases.values()) == 3
    assert sum("question" in case for case in cases.values()) == 1
    assert sum(case["component"] is None for case in cases.values()) == 1
    for case in cases.values():
        if "slot" in case:
            assert case["slot"] in ("practice_1", "practice_2")
            assert case["items"][case["slot"]]["title"] in case["request"]


def tool(name, **arguments):
    return responses_result(output=[{
        "type": "function_call", "call_id": str(uuid4()), "name": name,
        "arguments": json.dumps(arguments),
    }])


def prepare_visual(component, *, steps=None):
    if component == "CodeEditor":
        return tool(
            "prepare_learning_template", command_key="java-edit", title="公交票价",
            description="请在编辑器里修改表达式。", content={
                "kind": "code_workspace", "filename": "Fare.java", "language": "java",
                "code": "double price = 225 / 100;",
            },
        )
    props = {"label": "演示", "state": "cursor"}
    state = {"type": "playback"}
    if component == "StepPlayer":
        props["items"] = steps or ["第一步", "第二步", "第三步"]
    elif component == "SequenceDiagram":
        props.update(
            participants=[{"id": "guest", "label": "Guest"}, {"id": "staff", "label": "Staff"}],
            steps=[
                {"id": "order", "source": "guest", "target": "staff", "label": "Tea, please."},
                {"id": "ask", "source": "staff", "target": "guest", "label": "For here?"},
                {"id": "reply", "source": "guest", "target": "staff", "label": "To go."},
            ],
        )
    definition = {
        "schema_version": "learning_composition.v2", "title": "互动示例",
        "states": {"cursor": state},
        "components": [{"id": "example", "component": component, "props": props}],
    }
    return tool("prepare_learning_demo_composition", command_key="playback", definition=definition,
                demo_components=["example"])


def offline_study(database, case, *, text_only=False, timeout=False, discover_first=False,
                  native_choice=False, switch=False, endpoint="https://fixture.invalid",
                  wrong_template_tool=False, activity_prefix=True):
    settings = Settings(
        database_url=database.url, model_configuration_mode="development", model_enabled=True,
        model_name="offline", model_protocol="openai_responses", model_api_key="fixture",
        model_base_url=endpoint, model_context_tokens=131072,
        model_max_output_tokens=32768, delivery_enabled=True, course_context_prewarm=False,
        course_activity_prefix=activity_prefix,
    )
    wires = []
    introduced = False
    switching = False

    def respond(wire):
        nonlocal introduced, switching
        if "Independently review" in wire["instructions"]:
            payload = course_payload(wire)
            return responses_result(json.dumps(report(payload)))
        start_demo = (switch and introduced and not switching
                      and case["switch_to_demo"]["request"] in
                      json.dumps(wire["input"], ensure_ascii=False))
        if start_demo:
            introduced = False
            switching = True
        if introduced and "question" not in case:
            return responses_result(json.dumps({
                "text": "我们根据刚才提交的结果继续。",
                "interaction": {"type": "none"},
                "pacing": {"next_step": "wait_for_reply", "resume_at": case["topic"]},
            }))
        if introduced or text_only or case["component"] is None:
            return responses_result(json.dumps({
                "text": "我们来看看刚才的例子。",
                "scope_choice": {"handoff": "wait_for_reply", "resume_at": case["topic"],
                                 "debug_context": {"relation": "none"}},
            }))
        if len(wires) == 1 or start_demo:
            if discover_first:
                return tool("list_learning_artifact_candidates")
            kind = "practice" if "slot" in case else "demo" if "min_steps" in case else "template"
            if start_demo:
                kind = "demo"
            elif native_choice:
                kind = "choice"
            return responses_result(json.dumps({
                "scope_choice": {"surface": "activity", "finish_intent": "continue",
                                 "debug_context": {"relation": "none"}, "activity_kind": kind},
                "text": "准备互动。",
            }))
        if discover_first and len(wires) == 2:
            assert not wire.get("tools")
            return responses_result(json.dumps({
                "surface": "activity", "finish_intent": "continue", "activity_kind": "practice",
                "debug_context": {"relation": "none"},
            }))
        if wrong_template_tool:
            if len(wires) == 2:
                return tool("prepare_learning_artifact", artifact={"title": "公交票价"})
            if len(wires) == 3:
                assert "prepare_learning_template" in {t["name"] for t in wire["tools"]}
                return prepare_visual("CodeEditor")
            assert not wire.get("tools")
            assert "The replacement tool succeeded" in json.dumps(wire["input"])
            result = next(
                item for item in wire["input"] if item.get("type") == "function_call_output"
            )
            handle = json.loads(result["output"])["candidate"]["id"]
            introduced = True
            return responses_result(json.dumps({
                "text": "请在编辑区修改这行代码。",
                "interaction": {"type": "artifact", "exact_handle": handle},
                "pacing": {"next_step": "wait_for_action", "resume_at": case["topic"]},
            }))
        last = wire["input"][-1]
        choice = case["kind"] == "choice"
        if last.get("type") != "function_call_output":
            if switching:
                return prepare_visual("StepPlayer", steps=["值=5", "值=1", "值=4", "值=1"])
            if "slot" not in case:
                return prepare_visual(case["component"])
            return tool("list_learning_artifact_candidates" if choice
                        else "list_learning_response_candidates")
        value = json.loads(last["output"])
        if "items" in value:
            source = next(item for item in value["items"]
                          if item["content_ref"]["slot"] == case["slot"])
            if not native_choice:
                return tool(
                    "prepare_learning_practice_composition" if choice
                    else "prepare_learning_response_composition",
                    command_key="exercise",
                    definition=definition_for(source) if choice else response_definition(source),
                    owner_bindings=[{"component_id": "response" if choice else "answer",
                                     "candidate_id": source["id"]}],
                )
            handle = source["id"]
        else:
            assert value["status"] == "completed", value
            handle = value["candidate"]["id"]
            assert not wire.get("tools"), "A completed preparation needs selection only"
            assert "Preparation succeeded" in json.dumps(wire)
        introduced = True
        return responses_result(json.dumps({
            "text": "请在工件里试一试。",
            "interaction": {"type": "artifact", "intent": "introduce_only",
                            "exact_handle": handle},
            "pacing": {"next_step": "wait_for_action", "resume_at": case["topic"]},
        }))

    def handle(request):
        wire = json.loads(request.content)
        wires.append(wire)
        if timeout:
            raise httpx.ReadTimeout("Unknown teaching outcome", request=request)
        result = respond(wire)
        result["usage"]["input_tokens_details"] = {"cached_tokens": 7}
        return sse_response({"type": "response.completed", "response": result})

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    output = StringIO()
    ArtifactStudy(case, gateway, output).run(switch=switch)
    return json.loads(output.getvalue()), wires


@pytest.mark.parametrize("name", artifact_cases())
def test_artifact_delivery_action_and_followup(database, name):
    case = artifact_cases()[name]
    result, wires = offline_study(database, case)
    runs = result["runs"]
    assert result["sample_complete"], (result.get("stopped_at"), [
        (run["id"], run["error"], run["reason"]) for run in runs
    ])
    assert result["usage"]["overall"]["cached_input"] == 7 * len(wires)
    assert result["usage"]["overall"]["calls"] == len(wires)
    assert result["background_artifact_jobs"] == 0
    assert "get_learning_component_contracts" not in {t["name"] for t in wires[0]["tools"]}
    assert "programming Tutor" not in wires[0]["instructions"]
    assert "Use the subject and level" in wires[0]["instructions"]
    assert "Use the subject and level" in wires[len(runs[0]["calls"]) - 1]["instructions"]
    assert len(runs) == (2 if case["component"] else 1)
    with database.transaction(snapshot=True) as conn:
        rows = course_rows(conn, [result])
    groups = summarize(rows, str.split)["groups"]
    assert groups["teaching"]["calls"] == len(wires)
    assert groups["teaching/turn_first"]["calls"] == len(runs[0]["calls"])
    assert groups["teaching"]["tool_tokens"] == sum(
        len(json.dumps(wire["tools"], ensure_ascii=False, separators=(",", ":")).split())
        for wire in wires if wire.get("tools")
    )
    if "slot" in case or "min_steps" in case:
        assert runs[1]["id"] == "after_result"
        assert result["trigger"].endswith(":" + result["result"])
        followup = wires[len(runs[0]["calls"])]
        assert result["result"] in json.dumps(followup)
        assert "Dotted change keys" in followup["instructions"]
        assert result["trigger"] in json.dumps(followup)
        for wire in (followup, wires[-1]):
            data = course_payload(wire)
            evidence = data.get("turn_evidence", data)
            public = evidence["observations"]["public_result"]
            assert public["id"] == evidence["origin"]["source_artifact_id"]
            assert public["revision"] == evidence["origin"]["source_revision"]
            assert evidence["origin"]["trigger_ref"] == result["trigger"]
            assert result["result"] in json.dumps(public)
            assert "timeline_item_id" not in public and "content_identity" not in evidence["origin"]
            assert all("nonce" not in binding for binding in public.get("demo_bindings", []))
        assert {tool["name"] for tool in followup["tools"]} == {
            "learning_get_context", "read_course_context", "context_compact",
        }
        if "slot" in case:
            assert result["trigger"].startswith(("choice:", "response:"))
            assert result["correct"] is case["correct"]
            pool = result["practice_pool"]
            assert pool["reused_slot"] == case["slot"] and pool["new_tasks"] == 0
            assert set(pool["before"]) == {"practice_1", "practice_2"}
            assert set(pool["after_delivery"]) == set(pool["before"]) - {case["slot"]}
        else:
            assert result["evidence"] == "learner_demo_report.v1"
            assert "playback event" in followup["instructions"]
            assert "prepare_learning_demo_composition" in {t["name"] for t in wires[1]["tools"]}
            assert "get_learning_component_contracts" in {t["name"] for t in wires[1]["tools"]}
            assert "request_learning_program_supply" not in {t["name"] for t in wires[1]["tools"]}
    elif "question" in case:
        assert result["branch"] and runs[1]["id"] == "question"
        initial_review = wires[len(runs[0]["calls"]) - 1]
        assert initial_review["instructions"] == wires[-1]["instructions"]
        assert "A hint points to what to inspect" in json.dumps(wires[-1])
        assert {t["name"] for t in wires[1]["tools"]} <= {
            "learning_get_context", "read_course_context", "context_compact",
            "get_execution_environments", "prepare_learning_template",
        }
    else:
        assert "artifact" not in result


def test_listing_before_scope_loads_the_matching_tools_without_relisting(database):
    result, wires = offline_study(database, artifact_cases()["py_stock"], discover_first=True)
    assert result["sample_complete"] and result["practice_pool"]["new_tasks"] == 0
    preparation = wires[2]
    tools = {tool["name"] for tool in preparation["tools"]}
    assert "prepare_learning_practice_composition" in tools
    assert "prepare_learning_demo_composition" not in tools
    assert "prepare_learning_program_composition" not in tools
    assert "list_learning_program_candidates" in tools
    assert "prepare_learning_program_composition" not in preparation["instructions"]
    assert [call["phase"] for call in result["runs"][0]["calls"]][:2] == ["author", "scope"]
    assert "With relation=none, omit debug_help and help_request" in wires[1]["instructions"]


def test_corrected_template_tool_goes_directly_to_selection_and_review(database):
    result, wires = offline_study(
        database, artifact_cases()["java_fares"], wrong_template_tool=True, activity_prefix=False,
    )
    assert result["sample_complete"] and result["background_artifact_jobs"] == 0
    assert len(result["runs"][0]["calls"]) == 5
    assert "Independently review" in wires[4]["instructions"]
    assert result["branch"]


def test_accepted_text_cannot_pass_a_required_artifact(database):
    result, _ = offline_study(database, artifact_cases()["sql_sales"], text_only=True)
    assert result["runs"][0]["delivery"] == "accepted"
    assert not result["sample_complete"] and result["stopped_at"] == "missing_artifact"


def test_native_choice_still_needs_the_bound_answer_and_continuation(database):
    result, wires = offline_study(
        database, artifact_cases()["py_stock"], native_choice=True, activity_prefix=False,
    )
    assert result["sample_complete"] and result["artifact_kind"] == "knowledge_check"
    offered = {t["name"] for t in wires[1]["tools"]}
    assert offered == {"list_learning_artifact_candidates", "learning_get_context",
                       "read_course_context", "context_compact"}
    assert "prepare_learning_composition" not in wires[1]["instructions"]
    assert result["component_id"] is None and result["correct"] is False
    assert result["trigger"] == "choice:" + result["result"]
    assert result["practice_pool"]["after_delivery"] == ["practice_2"]
    assert result["runs"][-1]["id"] == "after_result"
    feedback = wires[len(result["runs"][0]["calls"])]
    assert result["trigger"] in json.dumps(feedback)
    assert "timeline_item_id" not in json.dumps(feedback)


@pytest.mark.parametrize("native", [False, True])
def test_demo_switch_carries_the_exact_answered_question_to_both_roles(database, native):
    case = artifact_cases()["py_stock"]
    endpoint = "https://api.deepseek.com" if native else "https://fixture.invalid"
    result, wires = offline_study(database, case, native_choice=native, switch=True,
                                  endpoint=endpoint)
    assert result["sample_complete"], result.get("stopped_at")
    assert result["demo_values"] == [5, 1, 4, 1]
    assert result["first_activity"]["trigger"].startswith("choice:")
    assert result["trigger"].startswith("demo:")
    assert result["practice_pool"]["new_tasks"] == 0
    start = sum(len(run["calls"]) for run in result["runs"][:2])
    stop = start + len(result["runs"][2]["calls"])
    if native:
        assert wires[0]["instructions"] == wires[start]["instructions"]
        instruction = wires[start]["input"][2]
        assert instruction["role"] == "system"
        assert "observations.previous_practice.question" in instruction["content"]
    else:
        assert wires[0]["instructions"] == wires[start]["instructions"]
        current_method = course_payload(wires[start])["current_method"]
        assert "observations.previous_practice.question" in current_method
        assert all(item.get("role") != "system" for item in wires[start]["input"])
    assert wires[0]["tools"] == wires[start]["tools"]
    feedback = wires[len(result["runs"][0]["calls"])]
    assert feedback["instructions"] == wires[stop]["instructions"]
    assert feedback["tools"] == wires[stop]["tools"]
    assert "Independently review" in wires[stop - 1]["instructions"]
    for wire in (wires[start], wires[stop - 1]):
        data = course_payload(wire)
        evidence = data.get("turn_evidence", data)
        source = evidence["observations"]["previous_practice"]
        assert source["artifact_id"] == result["first_activity"]["artifact"]
        assert source["trigger_ref"] == result["first_activity"]["trigger"]
        assert source["question"]["prompt"] == case["items"]["practice_1"]["prompt"]
        assert not source["question"].keys() & {"correct_key", "explanation", "answer"}


def test_unknown_artifact_call_stops_without_resending(database):
    result, wires = offline_study(database, artifact_cases()["sql_sales"], timeout=True)
    assert not result["sample_complete"] and len(wires) == 1
    assert result["runs"][0]["status"] == "blocked_unknown"
    assert result["usage"]["overall"]["cache_percent"] is None
