"""One synthetic learner, mock model responses and real workflow boundaries."""

import json
from io import StringIO

import httpx
from test_composition_practice import definition_for
from test_item_supply import review
from test_route_discussion import planning_context
from test_teaching_delivery import body, provider
from test_tools_artifacts import tool_body

from evaluations.generation_study import fixed_submission
from evaluations.learning_path import LearningPath
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.platform.config import Settings


def test_learning_path_reuses_both_exercises_and_only_new_exam_grants_progress(database):
    settings = Settings(
        database_url=database.url, model_configuration_mode="development", model_enabled=True,
        model_name="offline", model_api_key="fixture", model_base_url="https://fixture.invalid",
        model_context_tokens=131072, model_max_output_tokens=32768, delivery_enabled=True,
    )
    reviewer, _, _ = provider(settings)
    transcript = []
    answers = {}

    def reply(value):
        return httpx.Response(200, json=body(json.dumps(value, ensure_ascii=False)))

    def respond(request):
        messages = json.loads(request.content)["messages"]
        transcript.append(request.url.path)
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        if "Independently review" in system:
            return reviewer.transport.handle_request(request)
        if "Planning contract." in system:
            context = planning_context(messages)
            if not context["planning_requested"]:
                return reply({
                    "ready_for_route": True, "request_plan": True, "route": None,
                    "plan_request_quote": "请现在制定路线。",
                    "requirement_updates": {"goal": "用库存做纸上推演"},
                })
            source = context["materials"][0]["source_id"]
            return reply({"text": "请查看路线。", "route": {
                "title": "库存补货", "summary": "筛选后汇总缺口。",
                "technologies": [{"name": "Python"}],
                "project": {"title": "补货清单", "outcome": "会计算补货量。"},
                "nodes": [{"title": topic, "objective": topic, "minutes": 20,
                           "source_refs": [{"source_id": source, "revision": 1}],
                           "after": [1] if i else []}
                          for i, topic in enumerate(("按阈值筛选库存", "汇总补货量"))],
            }})
        if system.startswith("Write a Leornian"):
            source = json.loads(messages[1]["content"])["materials"][0]["source_id"]
            return reply({
                "title": "库存", "introduction": "比较数量。",
                "sections": [{"heading": "判断阈值", "explanation": "只保留低于阈值的库存。",
                              "code_example": "", "source_refs": [
                                  {"source_id": source, "revision": 1},
                              ]}], "recall_prompts": ["等于阈值时怎样处理？"],
            })
        if "Leornian item-bank role" in system:
            context = json.loads(messages[1]["content"])
            if "questions" in context:
                assert "correct_key" not in messages[1]["content"]
                return reply({"answers": [{"slot": slot, "selected_key": key}
                                          for slot, key in answers.items()]})
            if "candidate" in context:
                assert len(context["candidate"]["items"]) == 5
                checks = review()
                if len(path.report["packs"]) == 3 and context["review_role"] == "difficulty":
                    checks["items"][-1].update(
                        verdict="revise", reason="补救题要让等于阈值时的两种判断产生不同结果。",
                    )
                return reply(checks)
            submission = fixed_submission(
                path.case, "correct", context["materials"][0]["source_id"], context["author_task"],
            )
            for design in submission["blueprints"]:
                if design["slot"].startswith("practice_"):
                    design["misconception"] = context["practice_target"]["misconception"]
            if len(path.report["exams"]) == 2:
                assert "沿用原练习" in context["learner_instruction"]
                item, = submission["items"]
                if "gate_feedback" in context:
                    assert item["slot"] == "assessment_1"
                    item["prompt"] = "阈值为 8，哪个库存列表的有序正缺口是 [4, 2]？"
                    options = ["[4, 8, 6]", "[4, 2]", "[6, 4]", "[4, 4]"]
                else:
                    assert "previous_gate_feedback" in context and item["slot"] == "remediation_1"
                    item["prompt"] = "阈值 6，库存 [2, 6]。低于阈值的库存是哪一项？"
                    options = ["只有 2", "只有 6", "两项都低于", "两项都不低于"]
                item.update(correct_key="A", explanation=options[0],
                            options=[{"key": k, "text": v}
                                     for k, v in zip("ABCD", options, strict=True)])
            elif path.report["exams"]:
                new_items = [
                    ("库存 [1, 3]，阈值为 3，低于阈值的有几项？", ["1", "0", "2", "3"]),
                    ("库存为 4，阈值为 7，需要补多少？", ["3", "7", "4", "0"]),
                    ("阈值为 6，哪个库存列表的有序正缺口是 [2, 1]？",
                     ["[4, 6, 5]", "[2, 1]", "[5, 4]", "[4, 4]"]),
                    ("库存 [1, 2, 3]，阈值是哪个整数时恰好有两个库存值要补？",
                     ["3", "1", "2", "4"]),
                    ("阈值为 5，库存为 5，按规则要不要补货？",
                     ["不补货", "补 1 件", "补 5 件", "无法确定"]),
                ]
                for item, (prompt, options) in zip(submission["items"], new_items, strict=True):
                    item.update(prompt=prompt, correct_key="A", explanation=options[0],
                                options=[{"key": k, "text": v}
                                         for k, v in zip("ABCD", options, strict=True)])
            answers.update({item["slot"]: item["correct_key"] for item in submission["items"]})
            return reply(submission)
        if "Review Leornian assessment independence" in system:
            assert "correct_key" not in messages[-1]["content"]
            pairs = json.loads(messages[-1]["content"])["required_comparisons"]
            return reply({"comparisons": [
                {**pair, "verdict": "answer_leakage", "reason": "练习反馈已给出相同解法。"}
                if len(path.report["exams"]) == 2 and pair["left"] == "assessment_1"
                and pair["right"] == "training:practice_1" else
                {**pair, "verdict": "distinct_decision", "reason": "需要推演新的输入。"}
                for pair in pairs
            ], "exposure_summary": "已讲阈值判断，保留实际作答记录。"})
        label = path.report["runs"][-1]["id"]
        choice = {"debug_context": {"relation": "none"}, "handoff": "wait_for_reply"}
        if label == "request":
            if messages[-1]["role"] != "tool":
                tools = {t["function"]["name"] for t in json.loads(request.content)["tools"]}
                if "prepare_learning_practice_composition" not in tools:
                    return reply({"text": "准备练习。", "scope_choice": {
                        **choice, "surface": "activity", "handoff": "by_scope",
                    }})
                return httpx.Response(200, json=tool_body("list_learning_artifact_candidates", {}))
            data = json.loads(messages[-1]["content"])
            if "items" in data:
                assert len(data["items"]) == 2 - len(path.report["exercises"])
                source = next(q for q in data["items"]
                              if q["content_ref"]["slot"] == path.case["slot"])
                if path.report["exercises"]:
                    return reply({
                        "text": "请独立完成第二题。",
                        "interaction": {"type": "artifact", "intent": "introduce_only",
                                        "exact_handle": source["id"]},
                        "pacing": {"next_step": "wait_for_action", "resume_at": "筛选"},
                    })
                return httpx.Response(200, json=tool_body("prepare_learning_practice_composition", {
                    "command_key": path.case["slot"], "definition": definition_for(source),
                    "owner_bindings": [{"component_id": "response", "candidate_id": source["id"]}],
                }))
            assert data["status"] == "completed", data
            return reply({"text": "请作答。", "interaction": {
                "type": "artifact", "intent": "introduce_only",
                "exact_handle": data["candidate"]["id"],
            }, "pacing": {"next_step": "wait_for_action", "resume_at": "筛选"}})
        if label == "after_result":
            return reply({"text": "对照阈值检查每个库存。", "interaction": {"type": "none"},
                          "pacing": {"next_step": "can_continue", "resume_at": "筛选"}})
        if label == "wrap_up":
            choice.update(handoff="finish_requested", wrap_up_request="我确认结束本节点")
        return reply({"text": "逐项检查后再计算补货量。", "scope_choice": choice})

    output = StringIO()
    path = LearningPath(ChatCompletionsGateway(settings, httpx.MockTransport(respond)), output)
    path.run()
    result = json.loads(output.getvalue())
    assert result["sample_complete"], result.get("stopped_at")
    assert result["overall"]["calls"] == len(transcript)
    assert result["teaching_supply_tasks"] == 0
    assert result["expected_artifact_kinds"] == ["knowledge_check", "learning_composition"]
    assert result["composition_component"] == "ChoiceAnswer"
    assert [item["artifact_kind"] for item in result["exercises"][:2]] == [
        "learning_composition", "knowledge_check",
    ]
    assert [item["pool"]["reused_slot"] for item in result["exercises"][:2]] == [
        "practice_1", "practice_2",
    ]
    assert result["remediation"]["passed"] and not result["remediation"]["progress"]
    first, blocked, second = result["exams"]
    assert len({first["pack"], blocked["pack"], second["pack"]}) == 3
    assert blocked["reason"] == "assessment_not_independent"
    assert [p["authored"] for p in result["packs"][-2:]] == [["assessment_1"], ["remediation_1"]]
    assert first["status"] == "not_passed" and first["progress"] == 0
    assert second["status"] == "passed" and second["progress"] == 1
    assert result["runs"][-1]["node"] == result["route"][1]["key"]
