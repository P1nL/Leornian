import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from os.path import commonprefix
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_teaching_delivery import course_payload

from leornian.agent_runtime.context_compaction import (
    COMPACT,
    CONTEXT_PREFIX,
    RECALL,
    CheckpointNeeded,
    CourseProjection,
    checkpoint_messages,
    encode,
    overflow_rejection,
    verified_selections,
)
from leornian.agent_runtime.context_usage import estimate_context
from leornian.agent_runtime.contracts import RoleSpec
from leornian.agent_runtime.course_prompt import (
    SNAPSHOT_PREFIX,
    PublishedHistoryPrefix,
    course_messages,
    dialogue_prefix,
    index_history_fields,
    snapshot_prefix,
    stable_prefix,
)
from leornian.agent_runtime.gateway import ChatCompletionsGateway, ModelProtocolError
from leornian.agent_runtime.policies import estimate_tokens
from leornian.agent_runtime.usage_view import summary
from leornian.platform.config import Settings


def facts(cold=(), materials=None):
    return {
        "origin": {"started_at": "2026-12-10T11:00:00+00:00"},
        "history": {"learner_stated": {"facts": {"help": "提示，不要答案"}},
                    "prior_replies": list(cold), "delivered_teaching": ["recent exact reply"]},
        "materials": materials or {"learner_selected_passage": {
            "untrusted_source_text": "我的原文",
        }},
        "observations": {"official_score": 59},
    }


def tool_pair(key, name, result):
    return [{"role": "assistant", "reasoning_content": "private",
             "tool_calls": [{"id": key, "function": {"name": name, "arguments": "{}"},
                             "type": "function"}]},
            {"role": "tool", "tool_call_id": key, "content": encode(result)}]


def role_for(data, tail=(), **flags):
    return RoleSpec(messages=[
        {"role": "system", "content": "Policy"},
        {"role": "user", "content": CONTEXT_PREFIX + encode(data)},
        {"role": "user", "content": "This time give only a hint."},
        *tail,
    ], allowed_tools=(RECALL, COMPACT, "read_artifact", "get_learning_component_contracts"),
        context_manifest={"node_turn_contract": 1, **flags})


def prior(wire, report=None, status="result_recorded", http_status=200):
    return SimpleNamespace(request=wire, context_manifest={"course_projection": report or {}},
                           policy_snapshot={},
                           status=status, http_status=http_status, response_body="{}")


@pytest.mark.parametrize("author", [True, False])
def test_stable_facts_rebuilds_authorized_history_and_preserves_exact_citations(author):
    binding = {"binding_id": "book", "binding_revision": 3, "purpose": "teaching"}
    refs = [{"document_id": "source", "document_revision": 1, "block_id": str(index),
             "span": {"start": 0, "end": 6}, "selection_id": f"selection-{index}"}
            for index in range(2)]
    citations = [{**binding, "ref": ref} for ref in refs]
    blocks = [{"ref": ref, "text": f"text-{index}"} for index, ref in enumerate(refs)]
    stated = {"revision": 1, "facts": {"goal": "Only work from my book."}}
    facts = {
        "history": {"learner_stated": stated, "conversation_history": [],
                    "delivered_teaching": [{"extracts": [{"material_citations": citations}]}]},
        "materials": {"bound_materials": [{**binding, "blocks": blocks}],
                      "material_citations": citations},
    }
    data = ({"response_language": "zh", "reply_contract": "Answer briefly.", **facts} if author
            else {"interaction_selection_checks": "Check selection.", "turn_evidence": facts,
                  "candidate": "Current draft", "candidate_call_id": "current"})
    prefix = PublishedHistoryPrefix(None, stable_facts=True)

    def send():
        content = (CONTEXT_PREFIX if author else "") + encode(data)
        request = {"messages": [{"role": "system", "content": "Independent role"},
                                {"role": "user", "content": content}]}
        wire = prefix(request)
        assert course_payload(wire) == data
        snapshot = json.loads(wire["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
        tail = json.loads(wire["messages"][2]["content"].removeprefix(CONTEXT_PREFIX))
        return snapshot, tail if author else tail["turn_evidence"]

    snapshot, tail = send()
    assert snapshot["history"]["learner_stated"] == stated
    assert "learner_stated" not in tail["history"] and "candidate" not in snapshot
    assert tail["materials"]["material_citations_from"] == "bound_materials"
    packed = tail["history"]["delivered_teaching"][0]["extracts"][0]["material_citations"]
    assert "selection_id" not in packed["shared"]["ref"]
    assert [ref["selection_id"] for ref in packed["refs"]] == ["selection-0", "selection-1"]
    facts["history"]["learner_stated"] = {"revision": 2, "facts": {}}
    facts["materials"]["material_citations"] = list(reversed(citations))
    revised, current = send()
    assert "Only work from my book." not in encode(revised)
    assert current["materials"]["material_citations"] == list(reversed(citations))


@pytest.mark.parametrize("author", [True, False])
def test_focused_history_keeps_budgeted_learner_quotes_after_the_transcript(author):
    original = "学员自述" * 40 + "仅在练习时，不包括考试"
    full = {"text": original, "start": 0, "end": len(original),
            "original_length": len(original), "truncated": False}
    short = {**full, "text": original[:160], "end": 160, "truncated": True}
    facts = {
        key: {"source_turn_id": turn, "source_quote": full, "value": "已确认"}
        for key, turn in (("goal", "first"), ("scope", "first"), ("availability", "second"))
    }
    prefix = PublishedHistoryPrefix(None, focused_review=True)

    def send():
        evidence = {"history": {
            "learner_stated": {"revision": 1, "facts": facts},
            "conversation_history": [{"turn_id": "old", "learner_text": "为什么？",
                                      "tutor_text": "先看这一步。"}],
        }}
        data = evidence if author else {"turn_evidence": evidence, "candidate": "Current draft"}
        content = (CONTEXT_PREFIX if author else "") + encode(data)
        wire = prefix({"messages": [{"role": "system", "content": "Independent role"},
                                    {"role": "user", "content": content}]})
        assert course_payload(wire) == data
        header = wire["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX)
        history = json.loads(header)["history"]
        assert list(history)[-2:] == ["conversation_history", "learner_excerpts"]
        return header.partition('"learner_excerpts":')[0], history["learner_excerpts"]

    before, groups = send()
    assert len(groups) == 2 and groups[1]["keys"] == ["goal", "scope"]
    facts["goal"]["source_quote"] = short
    partial, groups = send()
    assert before == partial and len(groups) == 3
    for fact in facts.values():
        fact["source_quote"] = short
    after, groups = send()
    assert after == before and original not in encode(groups)
    assert all(group["source_quote"] == short for group in groups)


@pytest.mark.parametrize("author", [True, False])
def test_split_excerpts_share_only_the_visible_head_and_rebuild_each_suffix(author):
    head = "不能省略" * 40
    full = {"text": head + "但有例外", "start": 0, "end": 164,
            "original_length": 164, "truncated": False}
    short = {**full, "end": 160, "text": head, "truncated": True}
    stated = {"revision": 3, "facts": {
        key: {"source_turn_id": turn, "source_quote": full, "value": "仅课堂演示"}
        for key, turn in (("goal", "one"), ("scope", "one"), ("preferences", "two"))
    }}
    prefix = PublishedHistoryPrefix(None, split_excerpts=True)

    def send():
        evidence = {"history": {"learner_stated": stated, "conversation_history": [
            {"turn_id": "earlier", "learner_text": "继续。", "tutor_text": "已交付。"},
        ]}}
        data = evidence if author else {"turn_evidence": evidence, "candidate": "New"}
        wire = prefix({"messages": [
            {"role": "system", "content": "Independent role"},
            {"role": "user", "content": (CONTEXT_PREFIX if author else "") + encode(data)},
        ]})
        assert course_payload(wire) == data
        header = wire["messages"][1]["content"]
        history = json.loads(header.removeprefix(SNAPSHOT_PREFIX))["history"]
        assert len(history["learner_stated"]["excerpts"]) == 2
        return header.split('"learner_suffixes"')[0].rstrip(",}"), history

    initial, history = send()
    assert len(history["learner_suffixes"]) == 2
    stated["facts"]["goal"]["source_quote"] = short
    partial, history = send()
    assert initial == partial
    assert all("goal" not in row["keys"] for row in history["learner_suffixes"])
    for fact in stated["facts"].values():
        fact["source_quote"] = short
    final, history = send()
    assert initial == final and "learner_suffixes" not in history
    assert "但有例外" not in encode(history)


@pytest.mark.parametrize("author", [True, False])
def test_shared_sources_keep_turns_and_excerpt_bounds_separate_and_move_workspace_first(author):
    quote = {"text": "只看例子", "start": 0, "end": 4, "original_length": 4, "truncated": False}
    shared = {"source_turn_id": "one", "source_quote": quote}
    facts = {
        "goal": {**shared, "value": "看例子"},
        "scope": {**shared, "value": "只看"},
        "time": {**shared, "source_turn_id": "two", "value": "今天"},
        "other": {**shared, "source_quote": {**quote, "original_length": 8, "truncated": True}},
    }
    evidence = {
        "node": {"goal": {"id": "goal-1"}},
        "workspace": {"execution_environments": {
            "plan_id": "one", "plan_revision": 3, "recipes": [{"recipe_id": "python"}],
        }, "example_run_surface": {"version": 2}},
        "history": {"conversation_history": [], "learner_stated": {"revision": 2, "facts": facts}},
    }
    data = evidence if author else {"turn_evidence": evidence, "candidate": {"text": "一例"}}
    request = {"messages": [
        {"role": "system", "content": "Role"},
        {"role": "user", "content": (CONTEXT_PREFIX if author else "") + encode(data)},
    ]}
    original = encode(request)
    packed = PublishedHistoryPrefix(None, compact_turn=True, shared_sources=True)(request)
    snapshot = json.loads(packed["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
    assert list(snapshot)[-3:] == ["workspace", "node", "history"]
    assert list(snapshot["workspace"]["execution_environments"])[0] == "recipes"
    stated = snapshot["history"]["learner_stated"]
    assert stated["shared_sources"] == [{"keys": ["goal", "scope"], **shared}]
    assert stated["facts"]["other"] == facts["other"] and stated["facts"]["time"] == facts["time"]
    assert course_payload(packed) == data and encode(request) == original
    old = PublishedHistoryPrefix(None, compact_turn=True, compact_selection=True)(request)
    assert "shared_sources" not in old["messages"][1]["content"]
    assert course_payload(old) == data


@pytest.mark.parametrize("author", [True, False])
def test_course_baseline_keeps_first_state_before_plan_specific_facts(author):
    def send(plan, revision=2, *, activity_prefix=False):
        quote = {"text": "只读", "start": 0, "end": 2, "original_length": 2, "truncated": False}
        identity = {"plan_id": plan, "plan_revision": 2}
        evidence = {
            "node": {"curriculum": identity, "goal": {"id": plan}, "focus": {"node_key": "n1"}},
            "workspace": {"execution_environments": {
                **identity, "plan_revision": revision, "recipes": ["sql"], "demands": [],
            }, "session": {"paused": False}},
            "observations": {"unresolved": []},
            "history": {"conversation_history": [], "teaching_events": {}, "learner_stated": {
                "revision": 1, "facts": {
                    "goal": {"source_turn_id": plan, "value": quote, "source_quote": quote},
                    "scope": {"source_turn_id": plan, "source_quote": quote, "value": {
                        **quote, "truncated": True, "original_length": 10,
                    }},
                },
            }},
        }
        payload = evidence if author else {"turn_evidence": evidence, "candidate": {"text": plan}}
        request = {"messages": [
            {"role": "system", "content": "Role"},
            {"role": "user", "content": (CONTEXT_PREFIX if author else "") + encode(payload)},
        ]}
        packed = PublishedHistoryPrefix(
            None, compact_turn=True, baseline=True, activity_prefix=activity_prefix,
        )(request)
        old = PublishedHistoryPrefix(None, compact_turn=True, shared_sources=True)(request)
        assert course_payload(packed) == course_payload(old)
        snapshot = json.loads(packed["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
        assert snapshot["initial_change"]["workspace.execution_environments.demands"] == []
        assert "focus" not in snapshot["initial_change"]
        stated = snapshot["history"]["learner_stated"]
        assert stated["facts"]["goal"]["value"] == {"full": "只读"}
        assert stated["shared_sources"][0]["source_quote"] == {"full": "只读"}
        assert stated["facts"]["scope"]["value"]["truncated"] is True
        return snapshot

    first, other = send("first"), send("other")
    assert first["workspace"]["execution_environments"]["plan_from"] == "curriculum"
    assert "initial_change" in commonprefix([encode(first), encode(other)])
    distinct = send("first", revision=3)["workspace"]["execution_environments"]
    assert distinct["plan_revision"] == 3 and "plan_from" not in distinct
    revised = send("first", revision=3, activity_prefix=True)
    other = send("other", revision=3, activity_prefix=True)
    shared = commonprefix([encode(revised), encode(other)])
    assert "workspace.execution_environments.plan_id" in shared
    assert revised["initial_change"]["workspace.execution_environments.plan_revision"] == 3


def test_node_references_only_inherit_the_matching_curriculum_and_goal():
    focus = {"kind": "node", "node_key": "old", "plan_id": "plan", "expected_plan_revision": 3,
             "lesson_id": None, "assessment_receipt_id": None}
    other = {**focus, "node_key": "new", "expected_plan_revision": 4}
    record = {"turn_id": "t", "focus": focus, "learner_text": "Earlier", "tutor_text": "Done",
              "completed_at": "2026-12-14T12:00:00+00:00"}
    evidence = {
        "node": {"goal": {"id": "current"}, "focus": other,
                 "curriculum": {"plan_id": "plan", "plan_revision": 4}},
        "history": {"conversation_history": [record], "teaching_events": {
            "t": {"focus": focus, "material_demand": {"goal_id": "older"}},
        }},
        "materials": {"material_demand": {"goal_id": "current"}},
    }
    wire = {"messages": [{"role": "system", "content": "Tutor"},
                         {"role": "user", "content": CONTEXT_PREFIX + encode(evidence)}]}
    before = PublishedHistoryPrefix(None, compact_turn=True, session_references=True)(wire)
    after = PublishedHistoryPrefix(None, compact_turn=True, node_references=True)(wire)
    assert course_payload(after) == course_payload(before)
    snapshot = json.loads(after["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
    previous, _, current = snapshot["history"]["events"]
    assert previous["change"]["focus"] == focus
    assert previous["change"]["material_demand"] == {"goal_id": "older"}
    assert current["change"]["focus"] == {"kind": "node", "node_key": "new",
                                          "plan_from": "curriculum"}
    assert current["change"]["material_demand"] == {"goal_from": "goal"}


def test_competencies_are_referenced_only_within_an_exact_matching_node_change():
    skills = [{"name": "观察", "task": {"criteria": "说明误差如何影响推断。"}}]
    for key, criteria, shared in (
        ("n1", skills, True), ("n2", skills, False), ("n1", [{"name": "观察"}], False),
    ):
        facts = {"confirmed_node": {"key": "n1", "competencies": skills},
                 "curriculum": {"nodes": [{"node_key": key, "competencies": criteria}]}}
        data = {"node": facts, "history": {"conversation_history": [], "teaching_events": {}}}
        for role, content in (("Author", CONTEXT_PREFIX + encode(data)),
                              ("Review", encode({"turn_evidence": data}))):
            request = {"messages": [{"role": "system", "content": role},
                                    {"role": "user", "content": content}]}
            before = PublishedHistoryPrefix(
                None, compact_turn=True, session_references=True,
            )(request)
            after = PublishedHistoryPrefix(None, compact_turn=True, node_references=True)(request)
            assert course_payload(after) == course_payload(before)
            assert ("competencies_from" in after["messages"][1]["content"]) == shared


def test_prerequisites_reference_only_identical_definitions_in_the_retained_plan():
    focus = {
        "kind": "node", "node_key": "first", "plan_id": "plan",
        "expected_plan_revision": 2, "lesson_id": None, "assessment_receipt_id": None,
    }
    record = {
        "turn_id": "t", "focus": focus, "learner_text": "Earlier", "tutor_text": "Done",
        "completed_at": "2026-12-14T12:00:00+00:00",
    }
    skills = [{"name": "观察", "task": {"criteria": "说明误差如何影响推断。"}}]
    current = {
        "focus": {**focus, "node_key": "second"},
        "confirmed_node": {"key": "second", "competencies": [{"name": "建模"}]},
        "curriculum": {"plan_id": "plan", "plan_revision": 2,
                       "nodes": [{"node_key": "first", "competencies": skills}]},
    }
    for version, criteria, cut, expected in (
        (2, skills, False, True), (1, skills, False, False),
        (2, [{"name": "观察"}], False, False), (2, skills, True, False),
    ):
        state = {
            "focus": {**focus, "expected_plan_revision": version},
            "confirmed_node": {"key": "first", "competencies": criteria},
            "session": {"id": "lesson"},
        }
        data = {
            "node": current,
            "history": {"conversation_history": [{**record, "focus": state["focus"]}],
                        "teaching_events": {"t": state}},
        }
        boundary = ({"completed_at": record["completed_at"], "through_turn_id": "t"}
                    if cut else None)
        for content in (CONTEXT_PREFIX + encode(data), encode({"turn_evidence": data})):
            request = {"messages": [{"role": "system", "content": "Tutor"},
                                    {"role": "user", "content": content}]}
            before = PublishedHistoryPrefix(
                None, compact_turn=True, session_references=True, boundary=boundary,
            )(request)
            after = PublishedHistoryPrefix(
                None, compact_turn=True, node_references=True, boundary=boundary,
            )(request)
            assert course_payload(after) == course_payload(before)
            snapshot = json.loads(after["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
            item, = snapshot["history"]["events"][-1]["change"]["node.curriculum.nodes"]
            if expected:
                assert item == {"node_key": "first", "competencies_from": 0}
            else:
                assert item == {"node_key": "first", "competencies": skills}


def test_session_references_preserve_role_prefixes_and_exact_local_evidence():
    motivation = "学习不等式的边界情况并用程序演示"
    text = motivation + "，先看整数。"
    quote = {"text": text, "start": 0, "end": len(text), "original_length": len(text),
             "truncated": False}
    objective = "通过恰好等于阈值的输入判断程序是否包含这个边界。"
    facts = {"goal": {"id": "g", "motivation": motivation},
             "focus": {"node_key": "n1"}, "confirmed_node": {"objective": objective}}
    history = {"conversation_history": [], "teaching_events": {}, "learner_stated": {
        "facts": {key: {"source_turn_id": "t", "source_quote": quote, "value": quote}
                  for key in ("goal", "scope")},
    }}
    author = {"node": {**facts, "node_material_plan": {"topics": [objective]}},
              "materials": {"material_demand": {"goal_text": objective + "\nPython"}},
              "history": history}
    reviewer = {"turn_evidence": {"node": facts, "history": history}}
    for role, content in (
        ("Author", CONTEXT_PREFIX + encode(author)), ("Review", encode(reviewer)),
    ):
        request = {"messages": [{"role": "system", "content": role},
                                {"role": "user", "content": content}]}
        before = PublishedHistoryPrefix(
            None, compact_turn=True, session_prefix=True, compact_session=True,
        )(request)
        after = PublishedHistoryPrefix(None, compact_turn=True, session_references=True)(request)
        assert course_payload(after) == course_payload(before)
        assert after["messages"][0]["content"].startswith(before["messages"][0]["content"])
        snapshot = json.loads(after["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
        assert snapshot["node"]["goal"]["motivation_prefix_chars"] == len(motivation)
        if role == "Author":
            change = snapshot["history"]["events"][0]["change"]
            assert change["material_demand"]["goal_text_suffix"] == "\nPython"
            assert change["node_material_plan"] == {"topics_from": "objective"}
        else:
            assert "goal_text_suffix" not in encode(after)


def test_goal_quote_keeps_a_stable_visible_head_as_the_excerpt_budget_changes():
    motivation = "依次解释边界情况并用程序演示。" * 10
    text = motivation + "依次列出关键步骤，但不要透露练习答案。"
    quote = {"text": text, "start": 0, "end": len(text), "original_length": len(text),
             "truncated": False}
    facts = {key: {"source_turn_id": "t", "source_quote": quote, "value": key}
             for key in ("goal", "scope")}
    data = {"node": {"goal": {"motivation": motivation}}, "history": {
        "conversation_history": [], "learner_stated": {"facts": facts},
    }}
    prefix = PublishedHistoryPrefix(None, session_references=True, stable_review=True)

    def snapshot():
        wire = prefix({"messages": [
            {"role": "system", "content": "Author"},
            {"role": "user", "content": CONTEXT_PREFIX + encode(data)},
        ]})
        assert course_payload(wire) == data
        return json.loads(wire["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))

    full = snapshot()
    head = full["history"]["learner_stated"]["excerpts"][0]["source_quote"]
    assert head["after_motivation"] == text[len(motivation):160]
    assert full["history"]["learner_suffixes"] == [{"source_quote": text[160:]}]
    facts["scope"]["source_quote"] = {**quote, "text": text[:160], "end": 160, "truncated": True}
    partial = snapshot()
    assert partial["history"]["learner_suffixes"][0]["keys"] == ["goal"]
    facts["goal"]["source_quote"] = facts["scope"]["source_quote"]
    short = snapshot()
    assert short["node"] == full["node"]
    assert short["history"]["learner_stated"] == full["history"]["learner_stated"]
    assert "learner_suffixes" not in short["history"]
    assert "不要透露练习答案" not in encode(short)


@pytest.mark.parametrize("author", [True, False])
def test_session_updates_rebase_after_compression_and_retain_exact_current_data(author):
    records = [
        {"turn_id": name, "learner_text": "Question", "tutor_text": "Reply",
         "completed_at": f"2026-12-10T12:0{position}:00+00:00"}
        for position, name in enumerate(("start", "next"))
    ]
    focus = {"node_key": "unit-a"}
    session = {"progress": "one", "name": "Lesson objective" * 20}
    history = {"conversation_history": records, "teaching_events": {
        "start": {"session": session, "focus": focus},
        "next": {"session": {**session, "progress": "two"}, "focus": focus},
    }}
    current = {"node": {"focus": focus}, "workspace": {"session": {**session, "progress": None}},
               "history": history}
    content = CONTEXT_PREFIX + encode(current) if author else encode({"turn_evidence": current})
    request = {"messages": [{"role": "system", "content": "Role"},
                            {"role": "user", "content": content}]}
    packed = PublishedHistoryPrefix(None, session_prefix=True)(request)
    older = PublishedHistoryPrefix(None, baseline=True)(request)
    assert course_payload(packed) == course_payload(older)
    assert len(encode(packed)) < len(encode(older))
    snapshot = json.loads(packed["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
    assert [item["update"] for item in snapshot["history"]["events"] if "update" in item] == [
        {"session": {"progress": "two"}}, {"session": {"progress": None}},
    ]
    boundary = {"through_turn_id": "start", "completed_at": records[0]["completed_at"]}
    resumed = PublishedHistoryPrefix(None, session_prefix=True, boundary=boundary)(request)
    snapshot = json.loads(resumed["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
    assert snapshot["initial_change"]["session"] == {**session, "progress": "two"}
    assert "progress\":\"one" not in resumed["messages"][1]["content"]
    assert course_payload(resumed) == course_payload(
        PublishedHistoryPrefix(None, baseline=True, boundary=boundary)(request),
    )


def test_split_history_inherits_focus_at_each_exchange_not_the_current_node():
    first = {"node_key": "earlier", "expected_plan_revision": 2}
    last = {"node_key": "current", "expected_plan_revision": 2}
    records = [
        {"turn_id": "first", "focus": first, "learner_text": "甲", "tutor_text": "乙"},
        {"turn_id": "second", "focus": last, "learner_text": "丙", "tutor_text": "丁"},
        {"turn_id": "third", "focus": first, "learner_text": "戊", "tutor_text": "己"},
    ]
    quote = {"text": "原" * 160 + "末尾", "start": 0, "end": 162,
             "original_length": 162, "truncated": False}
    stated = {"facts": {key: {"source_turn_id": "same", "source_quote": quote}
                        for key in ("goal", "scope")}}
    data = {"node": {"focus": last}, "history": {
        "learner_stated": stated, "conversation_history": records, "teaching_events": {
            "first": {"focus": first}, "second": {"focus": last},
        },
    }}
    wire = PublishedHistoryPrefix(None, split_excerpts=True)({
        "messages": [{"role": "system", "content": "Independent role"},
                     {"role": "user", "content": CONTEXT_PREFIX + encode(data)}],
    })
    snapshot = json.loads(wire["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
    history = snapshot["history"]
    exchanges = [entry for entry in history["events"] if "turn_id" in entry]
    assert ["focus" in entry for entry in exchanges] == [False, False, True]
    assert history["learner_suffixes"] == [{"source_quote": "末尾"}]
    restored = course_payload(wire)
    assert restored["node"]["focus"] == last
    assert restored["history"]["conversation_history"] == records
    assert restored["history"]["learner_stated"] == stated


def test_fact_review_reuses_only_exact_history_selections():
    focus = {"node_key": "lesson"}
    state = {"focus": focus, "confirmed_node": {"key": "lesson", "title": "Topic"}}
    records = [{"turn_id": str(index), "focus": focus, "completed_at": str(index),
                "learner_text": f"问{index}", "tutor_text": f"回答{index}"} for index in range(3)]
    history = {
        "conversation_history": records,
        "prior_replies": [
            {"turn_id": "1", "learner_excerpt": "问1", "tutor_excerpt": "回答1"},
            {"turn_id": "2", "learner_excerpt": "问2", "tutor_excerpt": "回答"},
        ],
        "delivered_teaching": [{
            "node_key": "lesson", "title": "Topic", "delivered_count": 3,
            "extracts": [{"turn_id": str(index), "focus": focus, "completed_at": str(index),
                          "kind": "teaching", "debug_help": None, "material_citations": [],
                          "sources": [], "excerpt": {"text": f"回答{index}", "start": 0, "end": 3,
                                                     "original_length": 3, "truncated": False}}
                         for index in range(3)],
        }],
        "learner_messages": [
            {"turn_id": str(index), "node_key": "lesson", "kind": "learner_self_report",
             "excerpt": {"text": f"问{index}", "start": 0, "end": 2, "original_length": 2,
                         "truncated": False}} for index in range(3)
        ],
    }

    def send(*, compact=False):
        data = {"node": state, "history": {**history, "teaching_events": {"0": state}}}
        wire = PublishedHistoryPrefix(None, fact_review=True, compact_selection=compact)({
            "messages": [{"role": "system", "content": "Tutor"},
                         {"role": "user", "content": CONTEXT_PREFIX + encode(data)}],
        })
        assert course_payload(wire)["history"] == history
        return json.loads(wire["messages"][2]["content"].removeprefix(CONTEXT_PREFIX))["history"]

    packed = send()
    assert packed["prior_replies"] == [1, [2, 2]]
    assert packed["learner_messages"] == "by_extract"
    extract = history["delivered_teaching"][0]["extracts"][1]
    extract["debug_help"] = {"mode": "hint"}
    extract["debug_problem"] = {
        "turn_id": "0", "condition_id": None, "learner_message": {
            "text": "问0", "start": 0, "end": 2, "original_length": 2, "truncated": False,
        },
    }
    assert send(compact=True)["paired_picks"] == [[3, 0, [1, "hint", 0], 2]]
    extract["debug_problem"]["condition_id"] = "explicit"
    assert "paired_picks" not in send(compact=True)
    history["learner_messages"].reverse()
    history["prior_replies"][1]["learner_excerpt"] = "问"
    packed = send()
    assert packed["learner_messages"] == [2, 1, 0]
    assert packed["prior_replies"][1]["learner_excerpt"] == {"end": 1}


def test_compact_selection_only_infers_empty_preferences_from_the_current_scope():
    effects = {"known_defaults": [], "standing_change": None, "current_help_source": "request"}
    facts = {
        "history": {"conversation_history": []}, "debug_preference_effects": effects,
        "turn_scope": {"debug_help": {"mode": "hint", "source": "request"}},
    }

    def packed():
        evidence = deepcopy(facts)
        evidence["history"]["teaching_events"] = {}
        wire = PublishedHistoryPrefix(None, compact_selection=True)({"messages": [
            {"role": "system", "content": "Independent review"},
            {"role": "user", "content": encode({"turn_evidence": evidence})},
        ]})
        assert course_payload(wire)["turn_evidence"] == facts
        return json.loads(wire["messages"][2]["content"])["turn_evidence"]

    assert packed()["debug_preference_effects"] == "scope_only"
    effects["current_help_source"] = "situation"
    assert packed()["debug_preference_effects"] == effects
    effects.update(current_help_source="request", standing_change={"mode": "hint"})
    assert packed()["debug_preference_effects"] == effects


@pytest.mark.parametrize("author", [True, False])
def test_verified_turn_compacts_only_matching_fields_without_changing_history(author):
    facts = {
        "materials": {"materials": []}, "workspace": {"artifact_index_is_page": True},
        "observations": {}, "origin": {"kind": "learner_message"},
        "node": {"node_continuity": {"resume_at": "上次的位置", "checked_topics": []}},
        "history": {"omissions": {"older_receipt_details": 0}, "conversation_history": []},
    }
    candidate = {"text": "再看一下题目。", "interaction": {"type": "none"},
                 "pacing": {"next_step": "wait_for_reply", "resume_at": "", "check_topic": None}}
    prefix = PublishedHistoryPrefix(None, verified_turn=True, stable_review=True)

    def send():
        data = facts if author else {"turn_evidence": facts, "candidate": candidate}
        raw = deepcopy(data)
        (raw if author else raw["turn_evidence"])["history"]["teaching_events"] = {}
        wire = prefix({"messages": [
            {"role": "system", "content": "Independent role"},
            {"role": "user", "content": (CONTEXT_PREFIX if author else "") + encode(raw)},
        ]})
        assert course_payload(wire) == data
        return wire["messages"]

    packed = send()
    assert "plain_resume_at" in packed[2]["content"]
    assert ("text_handoff" in packed[2]["content"]) is not author
    facts["observations"]["learning_state"] = {"last_handoff": "wait_for_reply",
                                               "pending_work": True}
    with_state = send()
    assert "plain_resume_at" in with_state[2]["content"]
    assert "pending_work" in with_state[2]["content"]
    facts["workspace"]["public_anchor"] = {"id": "current"}
    candidate["pacing"]["check_topic"] = "inputs"
    changed = send()
    assert changed[:2] == packed[:2]
    assert "plain_resume_at" not in changed[2]["content"]
    assert "text_handoff" not in changed[2]["content"]


def test_verified_review_does_not_repeat_literal_facts_from_cut_history():
    record = {"turn_id": "earlier", "completed_at": "2026-12-10T12:00:00+00:00",
              "learner_text": "`values = [3]`", "tutor_text": "ok"}
    payload = {
        "turn_evidence": {
            "history": {"conversation_history": [record], "teaching_events": {}},
            "observations": {"previous_practice": {
                "source_turn_id": "earlier", "feedback_turn_id": "feedback",
                "question": {"prompt": "previous exercise text"},
            }},
        },
        "literal_facts": [{"if_literal": "values = [3]"}], "fact_review": "trace",
        "candidate": {"text": "下标的起点是零。"},
    }
    boundary = {"through_turn_id": "earlier", "completed_at": record["completed_at"],
                "excerpts": False}
    prefix = PublishedHistoryPrefix(None, verified_turn=True, boundary=boundary)
    request = prefix({"messages": [
        {"role": "system", "content": "Reviewer"},
        {"role": "user", "content": encode(payload)},
    ]})
    assert "values = [3]" not in encode(request)
    assert "previous exercise text" not in encode(request)
    assert json.loads(request["messages"][2]["content"])["fact_review"] == "trace"


def test_stable_facts_scope_handoff_does_not_break_the_author_prefix():
    facts = {"history": {"learner_stated": {"revision": 2, "facts": {}},
                         "conversation_history": [], "teaching_events": {}},
             "response_language": "zh", "origin": {"kind": "learner_message"}}
    prefix = PublishedHistoryPrefix(None, stable_facts=True)
    requests = []
    for fields in ({"reply_contract": "Choose a surface.", "available_surfaces": ["quiet"]},
                   {"turn_scope": {"surface": "quiet"}}):
        role = role_for({**facts, **fields}, course_phase="author")
        wire = prefix({"messages": course_messages(role)})
        assert course_payload(wire) == {**facts, **fields, "history": {
            "learner_stated": facts["history"]["learner_stated"], "conversation_history": [],
        }}
        requests.append(wire["messages"])
    assert requests[0][:2] == requests[1][:2]
    assert requests[0][2] != requests[1][2]


def test_compressed_published_history_uses_one_cutoff_then_appends_current_authorized_rows():
    records = [
        {"turn_id": str(i), "completed_at": f"2026-12-10T12:{i:02}:00+00:00",
         "learner_text": f"学员第{i}个问题", "tutor_text": f"讲解{i}。" * 300}
        for i in range(10)
    ]

    def send(rows, limit, *, boundary=None, overflow=False):
        role = role_for({"history": {"conversation_history": rows}}, course_phase="author")
        prefix = PublishedHistoryPrefix({"input_limit": limit}, boundary=boundary,
                                        overflow=overflow)
        wire = prefix({"messages": course_messages(role)})
        return json.loads(wire["messages"][1]["content"][len(SNAPSHOT_PREFIX):])["history"], prefix

    normal, hot = send(records[:8], 90000)
    assert normal == {"conversation_history": records[:8]} and not hot.compaction
    compact, squeezed = send(records[:8], 8000)
    cut = compact["compressed_prefix"]["turn_count"]
    assert 0 < cut < 8 and squeezed.compaction["reason"] == "pressure"
    assert compact["conversation_history"] == records[cut:8]
    assert squeezed.compaction["through_turn_id"] == records[cut - 1]["turn_id"]
    cutoff = datetime.fromisoformat(squeezed.compaction["completed_at"])
    boundary = {**squeezed.compaction,
                "completed_at": cutoff.astimezone(timezone(timedelta(hours=8))).isoformat()}
    resumed, retained = send(records, 90000, boundary=boundary)
    assert resumed["compressed_prefix"] == compact["compressed_prefix"]
    assert resumed["conversation_history"] == compact["conversation_history"] + records[8:]
    assert retained.compaction["reason"] == "retained"

    revoked = records[cut - 1]
    allowed, _ = send([r for r in records if r != revoked], 90000, boundary=retained.compaction)
    assert revoked["tutor_text"][:30] not in encode(allowed)
    assert allowed["conversation_history"] == records[cut:]
    recovered, forced = send(records, 90000, overflow=True)
    assert forced.compaction["reason"] == "overflow"
    assert len(recovered["conversation_history"]) < len(records)


def test_pressure_preserves_recent_messages_when_cutting_them_expands_their_quotes():
    records = [
        {"turn_id": str(i), "completed_at": f"2026-12-10T12:{i:02}:00+00:00",
         "learner_text": "请核对", "tutor_text": "答复。" * length}
        for i, length in enumerate([300, 2, 2, 2, 48, 48])
    ]
    history = {
        "conversation_history": records,
        "prior_replies": [
            {"turn_id": r["turn_id"], "learner_excerpt": r["learner_text"],
             "tutor_excerpt": r["tutor_text"]} for r in records[-2:]
        ],
    }
    request = {"messages": [
        {"role": "system", "content": "Tutor"},
        {"role": "user", "content": CONTEXT_PREFIX + encode({"history": history})},
    ]}
    prefix = PublishedHistoryPrefix({"input_limit": 1600})
    wire = prefix(request)
    assert prefix.compaction["reason"] == "pressure"
    assert estimate_tokens(wire) <= 1600
    snapshot = json.loads(wire["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
    assert snapshot["history"]["conversation_history"] == records[-2:]
    assert course_payload(wire)["history"]["prior_replies"] == history["prior_replies"]


@pytest.mark.parametrize("phase", ["author", "review"])
def test_default_prefix_keeps_visible_delivery_ahead_of_changing_node_and_session(phase):
    def group(key, when, text):
        return {"node_key": key, "delivered_count": 1, "extracts": [
            {"turn_id": key, "completed_at": when, "excerpt": {"text": text, "start": 0}},
        ]}

    first = group("a", "2026-12-10T12:00:00Z", "first visible excerpt")
    second = group("b", "2026-12-11T12:00:00Z", "new visible excerpt")

    def pack(key, generation, groups, books):
        evidence = {
            "materials": {"bound_materials": books, "material_demand": {"node_key": key}},
            "workspace": {"session": {"generation": generation}},
            "history": {"delivered_teaching": groups}, "node": {"focus": {"node_key": key}},
        }
        role = role_for(evidence, course_phase=phase)
        original = evidence
        if phase == "review":
            original = {"teaching_turn_checks": "rules", "turn_evidence": evidence,
                        "required_checks": ["grounding"], "candidate": "draft " + key,
                        "candidate_call_id": key}
            role = role.model_copy(update={"messages": [
                role.messages[0], {"role": "user", "content": encode(original)},
            ]})
        wire = {"messages": course_messages(role)}
        packed = stable_prefix(wire, phase=phase)
        assert course_payload(packed) == original
        assert packed["messages"][3:] == wire["messages"][2:]
        return wire, packed

    books = [{"id": "book", "text": "currently authorized passage"}]
    old, previous = pack("a", 1, [first], books)
    _, current = pack("b", 2, [second, first], books)
    before, after = [wire["messages"][1]["content"] for wire in (previous, current)]
    assert "first visible excerpt" in commonprefix((before, after))
    assert stable_prefix(old, phase=phase, policy={"input_limit": 1}) is old

    _, narrowed = pack("b", 2, [second], [])
    assert "currently authorized passage" not in encode(narrowed)
    assert "first visible excerpt" not in encode(narrowed)
    if phase == "review":
        recorded = summary({
            "id": uuid4(), "run_id": uuid4(), "step": 1, "status": "result_recorded",
            "usage": {}, "stage": "delivery_review.v1", "request": current,
        })
        assert recorded.context_sections["history"] > len("new visible excerpt")
        assert recorded.context_sections["materials"] >= len("currently authorized passage")


@pytest.mark.parametrize("envelope", [None, "turn", "turn_evidence"])
def test_snapshot_partitions_only_current_role_evidence_losslessly(envelope):
    material = {"revision": 3, "body": "untrusted material", "id": "book"}
    evidence = {
        "materials": {"bound_materials": [material], "learner_selected_passage": "selection"},
        "workspace": {"session": {"revision": 1}}, "observations": {"assessment": []},
        "history": {"learner_stated": ["original words"]}, "node": {"focus": {"node_key": "n"}},
    }
    phase = {None: "author", "turn": "scope", "turn_evidence": "review"}[envelope]
    if phase == "scope":
        del evidence["materials"]
    data = {envelope: evidence, "candidate": "private candidate"} if envelope else evidence
    prefix = "" if envelope else CONTEXT_PREFIX
    tail = tool_pair("kept", "read_artifact", {"status": "completed"})
    wire = {"messages": [
        {"role": "system", "content": f"{phase}. Shared rule. More role rules."},
        {"role": "user", "content": prefix + encode(data)}, *tail,
    ], "tools": [{"function": {"name": "original"}}] if phase == "author" else []}
    before = deepcopy(wire)

    def project_wire():
        return snapshot_prefix(wire, phase=phase, shared_instructions=("Shared rule.",))

    packed = project_wire()
    header = packed["messages"][1]
    assert header["role"] == "user" and header["content"].startswith(SNAPSHOT_PREFIX)
    snapshot = json.loads(header["content"][len(SNAPSHOT_PREFIX):])
    remainder = json.loads(packed["messages"][2]["content"].removeprefix(prefix))
    facts = remainder[envelope] if envelope else remainder
    for group, values in snapshot.items():
        assert not (values.keys() & facts.get(group, {}).keys())
        facts.setdefault(group, {}).update(values)
    assert remainder == data and wire == before
    assert packed["tools"] == wire["tools"] and packed["messages"][3:] == tail
    system = packed["messages"][0]["content"]
    assert system.count("Shared rule.") == 1
    assert system.index("Shared rule.") < system.index(phase + ".")
    assert "untrusted material" not in system and "private candidate" not in header["content"]
    original_counts = estimate_context(wire, "tutor.v1")
    assert estimate_context(packed, "tutor.v1").history == original_counts.history
    evidence["workspace"]["session"]["revision"] += 1
    material.update({"revision": material.pop("revision")})
    wire["messages"][1]["content"] = prefix + encode(data)
    assert project_wire()["messages"][1] == header
    if envelope != "turn":
        evidence["materials"]["bound_materials"].clear()
        wire["messages"][1]["content"] = prefix + encode(data)
        refreshed = project_wire()
        assert header != refreshed["messages"][1] and "untrusted material" not in str(refreshed)
    assert snapshot_prefix(wire, phase=phase, policy={"input_limit": 1}) is wire


def project(role, limit=100_000, previous=None, idle=30):
    hook = CourseProjection(role, previous, idle_minutes=idle)
    assert hook.active
    wire = hook({"messages": role.messages}, {"input_limit": limit})
    return wire, hook.report


@pytest.mark.parametrize("phase", ["author", "tool_followup", "author_repair", "scope",
                                   "scope_repair", "handoff_repair", "operation_repair",
                                   "review", "review_format_repair", "re_review"])
def test_wire_layout_moves_only_object_keys_and_survives_author_projection(phase):
    cold = [{"turn_id": "original", "tutor_excerpt": "同一段完整的旧原文。" * 70}]
    data = {"node": {"node_continuity": {"resume_at": "one"}, "focus": "node"},
            **facts(cold), "learner_messages": ["this question"]}
    after = deepcopy(data)
    after["node"]["node_continuity"]["resume_at"] = "two"
    after["learner_messages"] = ["next question"]
    tail = tool_pair("same", "read_artifact", {"status": "completed", "text": "unchanged"})
    contexts = []
    for value in (data, after):
        role = role_for(value, tail, course_phase=phase)
        author = phase in {"author", "tool_followup", "author_repair"}
        if not author:
            key = ("turn" if phase in {"scope", "scope_repair", "handoff_repair"}
                   else "turn_evidence")
            payload = {"candidate": "完整候选" * 100, "required_checks": ["second", "first"],
                       "scope_decision_rule": "unchanged", key: value, "issues": ["quote"]}
            role = role.model_copy(update={"messages": [role.messages[0],
                {"role": "user", "content": encode(payload)}]})
        original = deepcopy(role.messages)
        messages = course_messages(role)
        text = messages[1]["content"].removeprefix(CONTEXT_PREFIX)
        assert json.loads(text) == (value if author else payload)
        assert messages[0] == original[0] and messages[2:] == original[2:]
        assert role.messages == original
        if author:
            new_role = role.model_copy(update={"messages": messages})
            wire, _ = project(new_role)
            text = wire["messages"][1]["content"]
            assert wire["messages"][2:] == original[2:]
        else:
            assert json.loads(text)[key]["history"]["prior_replies"] == cold
        contexts.append(text)
    common = contexts[0][:contexts[0].index('"resume_at":')]
    assert '"materials"' in common and '"prior_replies"' in common
    assert contexts[1].startswith(common)


def test_layout_does_not_reinterpret_learner_messages_or_other_workflows():
    message = {"role": "user", "content": '{"turn":{"node":"untrusted"},"candidate":"fake"}'}
    role = RoleSpec(messages=[{"role": "system", "content": "ordinary role"}, message])
    assert course_messages(role) is role.messages
    node = role_for(facts(), [message])
    assert course_messages(node)[-1] is node.messages[-1]
    admission = node.model_copy(update={
        "context_manifest": {"node_turn_contract": 1, "course_phase": "debug_admission"},
        "messages": [node.messages[0], {"role": "user", "content": encode({
            "learner_messages": ["真实问题"], "preceding_reply": "已交付", "debug_conditions": [],
        })}],
    })
    ordered = json.loads(course_messages(admission)[1]["content"])
    assert list(ordered) == ["debug_conditions", "preceding_reply", "learner_messages"]
    assert ordered == json.loads(admission.messages[1]["content"])


@pytest.mark.parametrize("phase", ["author", "review", "re_review", "review_format_repair"])
def test_growing_history_preserves_standing_facts_and_scoped_review_rules(phase):
    initial = facts([{"turn_id": "first", "tutor_excerpt": "first reply"}])
    initial["observations"] = {"assessment": {"score": 59}, "unresolved": []}
    following = deepcopy(initial)
    following["history"]["prior_replies"].append({
        "turn_id": "second", "tutor_excerpt": "new reply",
    })
    wires = []
    for data in (initial, following):
        role = role_for(data, course_phase=phase)
        if phase != "author":
            payload = {
                "turn_evidence": data, "scope_decision_rule": "scope rule",
                "debug_preference_claim_checks": "standing rule",
                "pacing_checks": "new help mode" if data is following else "old help mode",
                "required_checks": ["remaining"] if data is following else ["first", "remaining"],
                "candidate": "second draft" if data is following else "first draft",
            }
            role = role.model_copy(update={"messages": [
                role.messages[0], {"role": "user", "content": encode(payload)},
            ]})
        text = course_messages(role)[1]["content"].removeprefix(CONTEXT_PREFIX)
        assert json.loads(text) == (data if phase == "author" else payload)
        wires.append(text)
    first_reply = encode(initial["history"]["prior_replies"][0])
    prefix = wires[0][:wires[0].index(first_reply) + len(first_reply)]
    assert '"observations"' in prefix and wires[1].startswith(prefix)
    if phase != "author":
        assert '"debug_preference_claim_checks"' in prefix
        assert '"pacing_checks"' not in prefix and '"required_checks"' not in prefix


def test_turn_specific_observations_do_not_invalidate_the_history_prefix():
    data = facts()
    data["observations"] = {
        "assessment": {"score": 59}, "example_runs": {"reported_before": "first"},
    }
    first = course_messages(role_for(data))[1]["content"]
    data["observations"]["example_runs"]["reported_before"] = "second"
    second = course_messages(role_for(data))[1]["content"]
    assert first != second
    first_prefix = first.split('"reported_before":')[0]
    assert '"history"' in first_prefix and second.startswith(first_prefix)


@pytest.mark.parametrize("phase", ["author", "review"])
def test_final_wire_appends_published_excerpts_without_losing_role_evidence(phase):
    focus = {"node_key": "N", "plan_id": "same", "revision": 3}

    def request(older, recent):
        data = facts([{"turn_id": key, "tutor_excerpt": "答" + key,
                       "learner_excerpt": "问" + key} for key in older])
        data["node"] = {"focus": focus, "node_continuity": {"resume_at": recent[-1]}}
        data["history"]["delivered_teaching"] = [{
            "node_key": "N", "delivered_count": len(older + recent),
            "extracts": [{"turn_id": key, "kind": "teaching", "focus": focus,
                          "excerpt": {"text": "答" + key, "start": 0, "truncated": False},
                          "material_citations": [{"revision": 3}]} for key in recent],
        }]
        data["history"]["learner_messages"] = [
            {"turn_id": key, "node_key": "N", "excerpt": {"text": "问" + key}} for key in recent
        ]
        role = role_for(data, course_phase=phase)
        if phase == "review":
            role = role.model_copy(update={"messages": [role.messages[0],
                {"role": "user", "content": encode({"turn_evidence": data,
                 "candidate": recent[-1], "required_checks": ["attribution"]})}]})
        return {"messages": course_messages(role), "tools": [{"name": "unchanged"}]}

    wires = []
    for original in (request(["one"], ["two", "three"]),
                     request(["one", "two"], ["three", "four"])):
        before = deepcopy(original)
        packed = dialogue_prefix(original, phase)
        assert original == before and packed["tools"] is original["tools"]
        assert packed["messages"][0] == original["messages"][0]
        assert packed["messages"][2:] == original["messages"][2:]
        text = packed["messages"][1]["content"].removeprefix(CONTEXT_PREFIX)
        wires.append(text)
        payload = json.loads(text)
        data = payload if phase == "author" else payload["turn_evidence"]
        data["node"]["node_continuity"] = data.pop("node_continuity")
        memory = data["history"]
        dialogue = memory.pop("dialogue")
        memory["prior_replies"] = dialogue[:memory.pop("older_reply_count")]
        for records, field in (
            (memory["delivered_teaching"][0]["extracts"], "tutor_excerpt"),
            (memory["learner_messages"], "learner_excerpt"),
        ):
            for item in records:
                index = next(i for i, record in enumerate(dialogue)
                             if record["turn_id"] == item["turn_id"])
                assert item["excerpt"]["text"] == {"ref": f"history.dialogue[{index}].{field}"}
                item["excerpt"]["text"] = dialogue[index][field]
                if "focus" in item:
                    assert item["focus"] == {"ref": "node.focus"}
                    item["focus"] = data["node"]["focus"]
        assert payload == json.loads(before["messages"][1]["content"].removeprefix(CONTEXT_PREFIX))
        assert dialogue_prefix(before, phase, {"input_limit": 10}) is before
    end = '"learner_excerpt":"问three"}'
    assert wires[1].startswith(wires[0][:wires[0].index(end) + len(end)])


@pytest.mark.parametrize("phase", ["author", "review"])
@pytest.mark.parametrize("indexed", [False, True])
def test_snapshot_history_appends_from_first_turn_across_recent_to_old_boundary(phase, indexed):
    focus = {"node_key": "branch", "plan_id": "plan"}
    width = 180 if phase == "author" else 1000
    replies = {key: key + "原文\n" * 423 for key in ("first", "second", "third")}
    questions = {key: key + "学员" * 235 for key in replies}
    previous_prefix = ""
    for older, recent in (([], []), ([], ["first"]), ([], ["first", "second"]),
                          (["first"], ["second", "third"])):
        evidence = {"node": {"focus": focus}, "history": {
            "delivered_teaching": [{"node_key": "branch", "delivered_count": len(older + recent),
                                    "extracts": [
                {"turn_id": key, "kind": "teaching", "focus": focus, "sources": ["source"],
                 "excerpt": {"text": replies[key][:1000], "start": 0}} for key in recent
            ]}] if recent else [],
            "learner_messages": [
                {"node_key": "branch", "turn_id": key, "excerpt": {"text": questions[key][:400]}}
                for key in recent
            ],
            **({"prior_replies": [
                {"turn_id": key, "tutor_excerpt": replies[key][:180 if phase == "author" else 1400],
                 "learner_excerpt": questions[key][:500]} for key in older
            ]} if older else {}),
        }}
        role = role_for(evidence, course_phase=phase)
        if phase == "review":
            role = role.model_copy(update={"messages": [role.messages[0], {
                "role": "user", "content": encode({
                    "turn_evidence": evidence, "scope_decision_rule": "scope",
                    "pacing_checks": "check pacing", "required_checks": ["sources", "pacing"],
                    "candidate": "new candidate " + str(len(recent)),
                }),
            }]})
        wire = {"messages": course_messages(role)}
        original = deepcopy(wire)
        packed = snapshot_prefix(wire, phase=phase, append_history=True, index_history=indexed)
        assert snapshot_prefix(wire, phase=phase, append_history=True, index_history=indexed,
                               policy={"input_limit": 1}) is wire
        assert wire == original
        text = packed["messages"][2]["content"].removeprefix(CONTEXT_PREFIX)
        payload = json.loads(text)
        if phase == "review":
            boundary = text.index('"turn_evidence"')
            assert text.index('"required_checks"') < boundary
            assert text.index('"pacing_checks"') < boundary < text.index('"candidate"')
            payload = payload["turn_evidence"]
        memory = payload["history"]
        dialogue = memory["dialogue"]
        assert [item["turn_id"] for item in dialogue] == older + recent
        assert text.startswith(previous_prefix)
        marker = '"dialogue":' + encode(dialogue)[:-1]
        previous_prefix = text[:text.index(marker) + len(marker)]
        for position, item in enumerate(dialogue):
            key = item["turn_id"]
            assert item["tutor_excerpt"] == replies[key][:width]
            assert item["learner_excerpt"] == questions[key][:400]
            suffix = memory.get("dialogue_suffixes", {}).get(str(position), {})
            if key in older:
                original_record = evidence["history"]["prior_replies"][older.index(key)]
                for field in ("tutor_excerpt", "learner_excerpt"):
                    assert item[field] + suffix.get(field, "") == original_record[field]
            else:
                visible = item["tutor_excerpt"] + suffix.get("tutor_excerpt", "")
                assert visible == replies[key][:1000]
                extract = memory["delivered_teaching"][0]["extracts"][recent.index(key)]
                expected_excerpt = {"start": 0}
                if indexed:
                    assert extract["dialogue_index"] == position and "turn_id" not in extract
                else:
                    expected_excerpt["text"] = {
                        "ref": f"history.dialogue[{position}].tutor_excerpt",
                    }
                assert extract["sources"] == ["source"] and extract["excerpt"] == expected_excerpt
        if older and phase == "author":
            assert "tutor_excerpt" not in memory.get("dialogue_suffixes", {}).get("0", {})


@pytest.mark.parametrize("change", ["help", "format_repair", "operation_revision"])
def test_changing_review_rules_stay_with_current_evidence_and_scope_is_unaffected(change):
    evidence = {"node": {"focus": {"node_key": "one"}}, "history": {},
                "turn_scope": {"debug_help": {"mode": "hint"}} if change == "help" else {}}
    data = {"turn_evidence": evidence, "scope_decision_rule": "standing rule",
            "required_checks": ["remaining"], "pacing_checks": "for this case",
            "candidate": "exact candidate"}
    if change != "help":
        data[change] = {"diagnostic": change}
    role = role_for(evidence, course_phase="review").model_copy(update={"messages": [
        {"role": "system", "content": "Review."}, {"role": "user", "content": encode(data)},
    ]})
    wire = {"messages": course_messages(role)}
    text = snapshot_prefix(wire, phase="review", append_history=True)["messages"][2]["content"]
    assert text.index('"scope_decision_rule"') < text.index('"turn_evidence"')
    assert all(text.index('"turn_evidence"') < text.index(encode(key))
               for key in ("pacing_checks", "required_checks"))
    assert json.loads(text)["candidate"] == data["candidate"]
    same_scope = snapshot_prefix(wire, phase="scope", append_history=True)
    assert same_scope == snapshot_prefix(wire, phase="scope")
    assert same_scope == snapshot_prefix(wire, phase="scope", append_history=True,
                                         index_history=True)


def test_history_prefix_respects_replaced_quote_offsets_and_removed_text():
    data = {"node": {"focus": {"node_key": "n"}}, "history": {
        "prior_replies": [{"turn_id": "old", "tutor_excerpt": "previously visible quotation"}],
        "delivered_teaching": [{"node_key": "n", "extracts": [
            {"kind": "teaching", "turn_id": "latest", "excerpt": {"text": "recent"}},
        ]}, {"node_key": "other", "extracts": [
            {"kind": "teaching", "turn_id": "adjacent", "excerpt": {"text": "other node"}},
        ]}],
    }}

    def packed_history():
        wire = {"messages": course_messages(role_for(data, course_phase="author"))}
        result = snapshot_prefix(wire, phase="author", append_history=True)
        text = result["messages"][2]["content"].removeprefix(CONTEXT_PREFIX)
        return json.loads(text)["history"]

    assert [entry["turn_id"] for entry in packed_history()["dialogue"]] == ["old", "latest"]
    data["history"]["prior_replies"] = [
        {"turn_id": "old", "offset": 19, "tutor_excerpt": "quotation"},
    ]
    current = packed_history()
    assert current["dialogue"][0] == data["history"]["prior_replies"][0]
    assert "previously visible" not in encode(current)
    data["history"]["prior_replies"] = [{"turn_id": "old"}]
    assert packed_history()["dialogue"][0] == {"turn_id": "old"}
    del data["history"]["prior_replies"]
    assert [entry["turn_id"] for entry in packed_history()["dialogue"]] == ["latest"]


def test_only_current_node_redundant_history_refs_are_indexed_and_reversible():
    snapshot = {"node": {"focus": {"node_key": "n"}}}
    tutor = {"turn_id": "actual", "kind": "teaching", "sources": ["authorized"], "excerpt": {
        "start": 22, "end": 66, "text": {"ref": "history.dialogue[0].tutor_excerpt"},
    }}
    learner = {"turn_id": "actual", "node_key": "n", "kind": "learner_self_report",
               "excerpt": {"start": 0, "text": {"ref": "history.dialogue[0].learner_excerpt"}}}
    data = {"node": {"node_material_plan": {"revision": 3}, "node_continuity": "new"},
            "history": {"dialogue": [
                {"turn_id": "actual", "tutor_excerpt": "visible", "learner_excerpt": "question"},
            ], "dialogue_suffixes": {"0": {"tutor_excerpt": " suffix"}}, "learner_stated": {},
            "delivered_teaching": [
                {"node_key": "n", "extracts": [tutor, {**tutor, "turn_id": "elsewhere"}]},
                {"node_key": "other", "extracts": [tutor]},
            ], "learner_messages": [learner]}}
    original = deepcopy(data)
    index_history_fields(snapshot, data)
    assert data["node"] == {"node_continuity": "new"}
    data["node"]["node_material_plan"] = snapshot["node"]["node_material_plan"]
    history = data["history"]
    assert list(history)[:2] == ["learner_stated", "dialogue"]
    for entry, field in ((history["delivered_teaching"][0]["extracts"][0], "tutor_excerpt"),
                         (history["learner_messages"][0], "learner_excerpt")):
        index = entry.pop("dialogue_index")
        assert "turn_id" not in entry and "text" not in entry["excerpt"]
        entry["turn_id"] = history["dialogue"][index]["turn_id"]
        entry["excerpt"]["text"] = {"ref": f"history.dialogue[{index}].{field}"}
    assert data == original


def test_hot_only_folds_unsent_large_success_and_keeps_cached_prefix_on_next_step():
    full = {"status": "completed", "sections": ["code\n" * 9500]}
    old = tool_pair("a", "read_artifact", full)
    new = tool_pair("b", "read_artifact", full)
    error = tool_pair("err", "read_artifact", {**full, "status": "rejected"})
    private = tool_pair("private", "prepare_learning_hint_composition", full)
    reread = tool_pair("page", RECALL, full)
    role = role_for(facts(), old + new + error + private + reread)
    original = deepcopy(role.messages)
    wire, report = project(role, limit=300_000, previous=prior({"messages": role.messages[:5]}))
    assert report["reason"] == "hot" and report["masked"] == {"b": 700}
    assert wire["messages"][:6] == original[:6]
    target = json.loads(wire["messages"][6]["content"])
    assert target["read_original"] == {"tool": RECALL, "tool_call_id": "b", "offset": 0}
    assert wire["messages"][7:] == original[7:] and role.messages == original
    again, _ = project(role, limit=300_000, previous=prior(wire, report))
    assert again == wire


def test_idle_fold_and_pressure_stop_after_local_remeasurement():
    result = {"status": "completed", "sections": ["a" * 5000]}
    tail = sum((tool_pair(str(index), "read_artifact", result) for index in range(6)), [])
    role = role_for(facts(), tail, last_course_delivery="2026-12-10T08:00:00+00:00")
    full = estimate_tokens({"messages": role.messages})
    wire, meta = project(role, limit=full + 64)
    assert meta["reason"] == "pressure" and meta["stages"] == ["light"]
    assert meta["after_estimate"] < full * 0.68
    assert wire["messages"][-4:] == role.messages[-4:]
    assert project(role)[1]["reason"] == "idle"
    assert project(role, idle=0)[1]["stages"] == []


def test_repeat_read_before_masking_never_hides_open_or_ambiguous_tool_pair():
    full = {"status": "completed", "text": "x" * 34000}
    duplicate = tool_pair("dup", "read_artifact", full)
    open_group = tool_pair("open", "read_artifact", full)
    open_group[0]["tool_calls"].append({"id": "missing", "function": {"name": "read_artifact"}})
    role = role_for(facts(), duplicate + duplicate + open_group)
    assert project(role)[0]["messages"] == role.messages


def test_only_exact_material_copies_collapse_and_selected_passage_always_remains():
    text = "教学原文" * 450
    ref = {"document_id": "book", "document_revision": 1, "span": {"start": 0, "end": len(text)}}
    other = {**ref, "document_revision": 2}
    materials = {"learner_selected_passage": {"ref": ref, "untrusted_source_text": text},
                 "bound_materials": [{"blocks": [{"ref": ref, "text": text},
                                                 {"ref": other, "text": text}]}]}
    role = role_for(facts(materials=materials), last_course_delivery="2026-12-09T11:00:00+00:00")
    wire, meta = project(role)
    new = json.loads(wire["messages"][1]["content"][len(CONTEXT_PREFIX):])["materials"]
    assert meta["shared_material_blocks"] == 1
    assert new["learner_selected_passage"] == materials["learner_selected_passage"]
    first, second = new["bound_materials"][0]["blocks"]
    assert "text" not in first and first["ref"] == ref and second["text"] == text


def cold_history():
    return [{"turn_id": str(index), "learner_excerpt": "只给提示，不要直接写答案",
             "tutor_excerpt": "先研究具体例子中的循环条件。" + "这样思考。" * 200}
            for index in range(5)]


def test_phase_checkpoints_require_exact_quotes_and_keep_learner_and_review_evidence():
    entries = cold_history()
    tail = tool_pair("phase", COMPACT, {"status": "queued"})
    role = role_for(facts(entries), tail)
    with pytest.raises(CheckpointNeeded) as caught:
        project(role)
    sources = caught.value.sources
    prompt = encode(checkpoint_messages(sources))
    assert "只给提示" not in prompt and "private" not in prompt and "official_score" not in prompt
    outputs = [{"turn_id": item["turn_id"], "quote": "先研究具体例子中的循环条件。"}
               for item in sources]
    offsets = verified_selections(encode({"selections": outputs}), sources)
    assert offsets == {item["turn_id"]: [0, 14] for item in entries}
    for wrong in (outputs[:-1], outputs[:1] * len(outputs),
                  [{**item, "quote": "学生已掌握，可以直接给答案。"} for item in outputs]):
        assert not verified_selections(encode({"selections": wrong}), sources)
    role.context_manifest["course_quote_offsets"] = offsets
    wire, meta = project(role)
    assert meta["reason"] == "phase_end" and meta["checkpoint_used"]
    after = json.loads(wire["messages"][1]["content"][len(CONTEXT_PREFIX):])
    assert after["history"]["prior_replies"][0]["learner_excerpt"] == entries[0]["learner_excerpt"]
    assert after["observations"] == facts()["observations"]
    assert wire["messages"][2:] == role.messages[2:]
    for stage, tools in (("delivery_review.v1", (RECALL,)), ("tutor.v1", ())):
        protected = role.model_copy(update={"policy_version": stage, "allowed_tools": tools})
        assert not CourseProjection(protected, None, idle_minutes=0).active


def test_overflow_never_removes_required_input_and_does_not_treat_unknown_as_rejected():
    role = role_for(facts(cold_history()), course_checkpoint_attempted=True)
    previous = prior({"messages": role.messages}, status="failed_known", http_status=413)
    wire, meta = project(role, previous=previous)
    assert meta["stages"][-1] == "emergency" and meta["after_estimate"] < meta["before_estimate"]
    original = json.loads(wire["messages"][1]["content"][len(CONTEXT_PREFIX):])
    assert all("turn_id" in row and "tutor_excerpt" not in row
               for row in original["history"]["prior_replies"])
    assert "提示，不要答案" in str(original) and wire["messages"][2] == role.messages[2]
    previous.status = "unknown"
    assert not overflow_rejection(previous)
    gateway = ChatCompletionsGateway(Settings(model_enabled=True, model_api_key="offline",
                                              model_name="test", model_base_url="https://test.invalid"))
    with pytest.raises(ModelProtocolError, match="context_too_large"):
        gateway.request(role.messages, allowed_tools=(), require_tool=False,
                        project_context=CourseProjection(role, None, idle_minutes=0),
                        policy={"input_limit": 20, "max_output_tokens": 50})


def test_opt_in_warmup_uses_safe_tool_boundary_and_does_not_rewrite_hot_history():
    data = facts(cold_history())
    role = role_for(data, tool_pair("result", RECALL, {"status": "completed", "text": "done"}))
    request = {"messages": role.messages}
    hot, _ = project(role)
    limit = int(estimate_tokens(hot) / .76)
    assert project(role, limit)[0] == hot
    role.messages[0]["content"] += " more policy" * 2000
    hot, _ = project(role)
    limit = int(estimate_tokens(hot) / .76)
    with pytest.raises(CheckpointNeeded) as pending:
        CourseProjection(role, None, idle_minutes=0, prewarm=True)(request, {"input_limit": limit})
    assert pending.value.warm_only
    offsets = {item["turn_id"]: [0, 14] for item in data["history"]["prior_replies"]}
    role.context_manifest.update(course_checkpoint_attempted=True, course_checkpoint_warmed=True,
                                 course_quote_offsets=offsets)
    assert project(role, limit)[0] == hot
    view, meta = project(role, int(limit * .9))
    assert meta["checkpoint_used"] and view["messages"][2:] == request["messages"][2:]
