import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_dynamic_plans import document
from test_teaching_delivery import body, drain, provider, report
from test_teaching_delivery import managed as managed
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.agent_runtime.contracts import Receipt, RoleSpec
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.agent_runtime.policies import estimate_tokens, fit_optional_history
from leornian.agent_runtime.repository import Runs
from leornian.bootstrap.material_consumers import prepare_consumer_in
from leornian.bootstrap.planning_materials import PlanningMaterials
from leornian.bootstrap.route_discussion import (
    ALIGNED_REVIEW_LAYOUT,
    ALIGNED_REVIEW_LAYOUTS,
    ASSIGNMENT_LAYOUT,
    ASSIGNMENT_LAYOUTS,
    EVIDENCE_LAYOUT,
    EVIDENCE_WINDOW_LAYOUT,
    FOCUSED_REVIEW_LAYOUT,
    FOCUSED_REVIEW_LAYOUTS,
    KEYED_REQUIREMENTS_LAYOUT,
    ORDERED_WINDOW_LAYOUT,
    PLANNING_BOOK,
    PLANNING_CONTEXT,
    PLANNING_FACTS,
    PLANNING_OBSERVATIONS,
    PROTOCOL_FIRST_LAYOUT,
    RETRIEVAL_LAYOUT,
    REVIEW_ASSIGNMENT,
    REVIEW_CONTEXT_LAYOUT,
    REVIEW_ENVELOPE_LAYOUT,
    REVIEW_FRAME_LAYOUT,
    REVIEW_PACKED_LAYOUT,
    REVIEW_PREFIX_LAYOUT,
    REVIEW_REFERENCES_LAYOUT,
    REVIEW_ROWS_LAYOUT,
    SESSION_PREFIX_LAYOUT,
    SHARED_CONTRACT_LAYOUT,
    SHARED_PLANNING_RULES,
    SHARED_REVIEW_LAYOUT,
    STABLE_CONTEXT_LAYOUT,
    RouteDiscussionReply,
    compact_planning_evidence,
    compact_planning_facts,
    expand_route_citations,
    indexed_planning_facts,
    number_route_citations,
    planning_head,
    planning_protocol_facts,
    planning_requirements_view,
    reference_goal_prefix,
    reviewed_requirements_view,
    revision_context,
    route_candidate,
    share_book_across_stages,
    share_evidence_window,
    split_discussion_observations,
    stable_planning_context,
)
from leornian.bootstrap.teaching_delivery import (
    TeachingDelivery,
    compact_review_window,
    indexed_review_candidate,
    planning_assignment,
    route_review_delta,
    separate_planning_channels,
)
from leornian.bootstrap.teaching_memory import TeachingMemory, excerpt
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.delivery.events import Events
from leornian.modules.identity.application import Identity
from leornian.modules.knowledge.intake import MaterialIntake
from leornian.modules.knowledge.intake_contracts import MaterialDemandInput
from leornian.modules.knowledge.source_acquisition import MaterialSources
from leornian.modules.learning.contracts import PlanDocument
from leornian.modules.tutor.contracts import PlanningInput
from leornian.modules.tutor.deliveries import Deliveries
from leornian.modules.tutor.infrastructure import PgTutorStore
from leornian.modules.tutor.route_requirements import RouteRequirements
from leornian.platform.config import Settings
from leornian.shared_kernel.errors import BusinessError


def discuss(managed, session, workflow, text, route=None, revision=0, requirements=None, rag=None,
            ready=False):
    tutor, settings, conversation = managed
    start = route is not None
    if route is not None and "assumptions" in route:
        route = {**route, "assumptions": []}
    with tutor.database.transaction(snapshot=True) as connection:
        saved = RouteRequirements(connection).get(conversation.id)
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(
            text=text, expected_revision=revision, discussion=True, start_plan=start,
            expected_requirements_revision=saved["revision"] if start and saved else None,
        ),
    )
    reply = {"text": "请补充每周可学习的时间。" if route is None
             else "已根据你的目标整理完整路线。", "route": route}
    if ready:
        reply["ready_for_route"] = True
    if requirements:
        reply["requirement_updates"] = [
            {"key": key, "value": value, "source_turn_id": str(accepted.turn_id),
             "source_quote": text}
            for key, value in requirements.items()
        ]
    if rag:
        reply["rag_intent"] = {
            **rag, "learner_evidence": [{
                "source_turn_id": str(accepted.turn_id), "source_quote": text,
            }],
        }
    gateway, sent, _ = provider(settings, author=json.dumps(reply))
    result = drain(tutor, settings, accepted, gateway, session.token)
    assert result.status == "accepted"
    assert not sent[0].get("tools")
    slot = -2 if settings.planning_facts_first else role_slot(sent[0]["messages"])
    assert "NOT a lesson tutor" in sent[0]["messages"][slot]["content"]
    assert sent[0]["messages"][:slot] == sent[1]["messages"][:slot]
    end = -1 if start or settings.planning_facts_first else None
    review_start = slot + 1
    if sent[1]["messages"][review_start]["content"].startswith(REVIEW_ASSIGNMENT):
        assignment = sent[1]["messages"][review_start]
        assert assignment["role"] == "user" and assignment["content"].startswith(REVIEW_ASSIGNMENT)
        assert text not in assignment["content"]
        review_start += 1
    assert sent[0]["messages"][slot + 1:end] == sent[1]["messages"][review_start:-1]
    assert "Independently review" in sent[1]["messages"][slot]["content"]
    assert "NOT a lesson tutor" not in sent[1]["messages"][slot]["content"]
    return accepted, sent, workflow.snapshot(session.token)


def role_slot(messages):
    return next(index for index, message in enumerate(messages)
                if index and message["role"] == "system")


def role_rules(messages):
    return messages[role_slot(messages)]["content"]


def review_rules(messages):
    return json.loads(role_rules(messages).split("\nPlanning review rules: ", 1)[1])


def planning_review(messages):
    payload = json.loads(messages[-1]["content"])
    for message in messages:
        if message["content"].startswith(REVIEW_ASSIGNMENT):
            header = json.loads(message["content"].removeprefix(REVIEW_ASSIGNMENT))
            payload.update(header)
            candidate = payload["candidate"]
            candidate.update(header.get("candidate_flags", {}))
            if "candidate_route" in header:
                candidate["route"] = header["candidate_route"]
            if route := candidate.get("route"):
                route.update({field: [] for field in header.get("empty_candidate_route_lists", [])})
                if "candidate_curriculum" in header:
                    route["curriculum"].update(header["candidate_curriculum"])
                curriculum = route.get("curriculum") or {}
                if "technology_names" in curriculum:
                    curriculum["technologies"] = [
                        {"name": name} for name in curriculum.pop("technology_names")
                    ]
                if "node_fields" in header:
                    defaults = route.pop("node_defaults", {})
                    for index, row in enumerate(route["nodes"]):
                        node = dict(zip(header["node_fields"], row, strict=False))
                        if "node_order" in header:
                            node["key"] = f"n{index + 1}"
                            if node.get("prerequisite_keys", "prev") == "prev":
                                node["prerequisite_keys"] = [f"n{index}"] if index else []
                        route["nodes"][index] = {**defaults, **node}
            break
    return payload


def test_review_prefix_is_stable_across_courses_without_changing_v4_receipts():
    def review(layout, goal):
        context = {"goal": {"title": goal}, "route_requirements": {"learner_stated": {}}}
        return TeachingDelivery.review_role({
            "kind": "planning", "candidate_call_id": uuid4(), "issues": [], "output_multiplier": 1,
            "candidate": json.dumps({"text": goal, "route": None}),
            "candidate_input": [
                {"role": "system", "content": "Fixed capabilities"},
                {"role": "system", "content": "Private author instructions"},
                {"role": "user", "content": PLANNING_CONTEXT + json.dumps(context)},
                {"role": "user", "content": goal},
            ],
            "context_manifest": {
                "route_discussion": 1, "planning_prompt_layout": layout,
                "planning_policy": "model-first.v1",
                "route_requirements": context["route_requirements"],
            },
        }).messages

    first = review(REVIEW_PREFIX_LAYOUT, "Course A")
    second = review(REVIEW_PREFIX_LAYOUT, "Course B")
    assert first[:2] == second[:2] and first[2] != second[2]
    assert "Private author instructions" not in json.dumps(first)
    current = json.loads(first[-1]["content"])
    previous = json.loads(review(PROTOCOL_FIRST_LAYOUT, "Course A")[-1]["content"])
    assert current["candidate"] == json.loads(previous["candidate"])
    assert current["required_checks"] == previous["required_checks"]
    rules = review_rules(first)
    assert rules.pop("stage_instruction") == previous["planning_stage"]["instruction"]
    for key, value in rules.items():
        assert key not in current and previous[key] == value


def test_planning_prefix_excludes_course_and_live_state_and_keeps_distinct_requirements():
    recipe = {"recipe_id": "python", "recipe_revision": 2}
    fact = {"value": "one hour", "source_quote": "60 minutes", "source_turn_id": "turn"}
    remembered = {
        "value": excerpt("one hour", 500), "source_quote": excerpt("60 minutes", 400),
        "source_turn_id": "turn",
    }
    memory = {"learner_stated": {"revision": 3, "facts": {
        "availability": remembered, "goal": {**remembered, "source_turn_id": "other"},
        "preferences": {**remembered, "value": excerpt("one hour more", 8)},
    }}}
    catalogs = []
    for language, status in (("zh", "ready"), ("en", "stopped")):
        context = {
            "goal": {"id": str(uuid4())}, "response_language": language,
            "execution_environments": {
                "recipes": [recipe], "recipe_defaults": {"network": "none"},
                "engine": {"status": status},
                "demands": [
                    {"requirement": {**recipe, "network": "none"}, "decision": "allow"},
                    {"requirement": {**recipe, "recipe_revision": 1}, "decision": "deny"},
                ],
            },
            "route_requirements": {"revision": 3, "learner_stated": {
                key: fact for key in memory["learner_stated"]["facts"]
            }},
            "learning_memory": memory,
        }
        catalogs.append(planning_protocol_facts(context))
        assert context["execution_environments"] == {
            "engine": {"status": status}, "demands": [
                {"requirement": {"recipe_id": "python"}, "decision": "allow"},
                {"requirement": {**recipe, "recipe_revision": 1}, "decision": "deny"},
            ],
        }
        assert context["response_language"] == language
        assert set(context["learning_memory"]["learner_stated"]["facts"]) == {"goal", "preferences"}
        assert context["route_requirements"]["learner_stated"]["availability"] == fact
        assert memory["learner_stated"]["facts"]["availability"] == remembered
    assert catalogs[0] == catalogs[1] == {
        "execution_environments": {"recipes": [recipe], "recipe_defaults": {"network": "none"}},
    }


@pytest.mark.parametrize("layout", [SHARED_CONTRACT_LAYOUT, SESSION_PREFIX_LAYOUT])
def test_shared_contract_is_stable_before_the_catalog_and_keeps_private_roles_separate(layout):
    from leornian.bootstrap.route_design import SHARED_DESIGN_RULES, design_instructions

    def head(layout, designing):
        return planning_head(
            {"execution_environments": {"recipes": [["tool"]]} if designing else {}},
            layout=layout, shared_review=True, designing=designing,
        )

    discussion = head(layout, False)
    design = head(layout, True)
    assert discussion.split('{"execution_environments"')[0] == (
        design.split('{"execution_environments"')[0]
    )
    assert "Not required does not mean forbidden" in discussion
    assert SHARED_DESIGN_RULES in design and SHARED_DESIGN_RULES not in discussion
    assert "NOT a lesson tutor" not in design
    assert "PORT=8080" not in design_instructions({}, shared_contract=True)
    assert "PORT=8080" in design_instructions({})
    assert SHARED_DESIGN_RULES not in head(REVIEW_PACKED_LAYOUT, True)


def test_compact_fields_keep_design_limits_and_recipe_overrides():
    from leornian.bootstrap.route_design import DesignReply, planning_schema
    from leornian.bootstrap.route_discussion import trim_schema_titles

    schema = DesignReply.model_json_schema()
    trim_schema_titles(schema)
    compact = planning_schema(schema, compact=True)
    shapes = {}
    for line in compact.splitlines()[1:]:
        name, fields = line.split(": ", 1)
        shapes[name], _ = json.JSONDecoder().raw_decode(fields)
    for name, model in (("Top-level fields", schema), *schema["$defs"].items()):
        assert shapes[name].keys() == model["properties"].keys()
        assert [key for key, field in shapes[name].items() if not field.startswith("?")] == (
            model.get("required", [])
        )
    assert shapes["DesignNode"]["minutes"] == "integer(5..240)"
    assert shapes["DesignNode"]["cites"] == "?[integer(1..)]"
    assert shapes["RouteDesign"]["environment_dependencies"] == "?[CourseEnvironment](..16)"
    assert shapes["CourseEnvironment"]["database"] == "?sqlite|postgresql|mysql|null"
    assert shapes["CourseEnvironment"]["build"] == '?stdio|vite|http="stdio"'
    assert schema["$defs"]["CourseDependency"]["properties"]["version"]["pattern"] in (
        shapes["CourseDependency"]["version"]
    )
    assert len(compact) < len(planning_schema(schema, compact=False))
    recipes = [{"recipe_id": name, "recipe_revision": 2, "estimated_disk_bytes": None,
                "dependency_lock": [name]} for name in ("a", "b", "c")]
    defaults = {"network": "none", "recipe_revision": 1}
    context = {
        "execution_environments": {"recipes": recipes, "recipe_defaults": defaults,
                                   "demands": [{"requirement": {**defaults, **recipes[1]}}]},
        "route_requirements": {},
    }
    catalog = planning_protocol_facts(context, packed=True, compact_fields=True)[
        "execution_environments"
    ]
    assert catalog["recipe_fields"] == ["dependency_lock", "recipe_id"]
    assert [{**catalog["recipe_defaults"], **dict(zip(catalog["recipe_fields"], row, strict=True))}
            for row in catalog["recipes"]] == [{**defaults, **row} for row in recipes]
    assert context["execution_environments"]["demands"] == [{"requirement": {"recipe_id": "b"}}]
    assert defaults["recipe_revision"] == 1


def test_planning_catalog_reuses_urls_without_losing_order_versions_or_duplicates():
    mirrors = ["https://packages.example.org/releases/standard", "https://mirror.example.org/"]
    recipes = [{"recipe_id": name + "-local-standard-recipe.v1",
                "sources": [*mirrors, mirrors[index % 2]],
                "dependency_lock": [f"package=={index}"]}
               for index, name in enumerate(["python", "java", "node", "go"])]
    original = deepcopy(recipes)
    automatic = [recipe["recipe_id"] for recipe in reversed(recipes)]
    context = {"execution_environments": {"recipes": recipes, "automatic_recipe_ids": automatic},
               "route_requirements": {}}
    catalog = planning_protocol_facts(
        context, packed=True, compact_fields=True, index_sources=True, index_automatic=True,
    )["execution_environments"]
    decoded = []
    for row in catalog["recipes"]:
        recipe = dict(zip(catalog["recipe_fields"], row, strict=True))
        recipe["sources"] = [catalog["source_urls"][index] for index in recipe["sources"]]
        decoded.append(recipe)
    assert decoded == recipes == original
    assert [decoded[row]["recipe_id"] for row in catalog["automatic_rows"]] == automatic


def test_packed_planning_catalog_and_checked_evidence_are_lossless():
    recipes = [{"recipe_id": name, "version": index, "dependencies": [f"p=={index}"]}
               for index, name in enumerate(("a", "b", "c"), 1)]
    context = {
        "execution_environments": {"recipes": recipes, "recipe_defaults": {"network": "none"},
                                   "demands": [{"requirement": {**recipes[0], "network": "none"}}]},
        "route_requirements": {},
    }
    old = planning_protocol_facts(deepcopy(context))
    packed = planning_protocol_facts(context, packed=True)["execution_environments"]
    assert [dict(zip(packed["recipe_fields"], row, strict=True))
            for row in packed["recipes"]] == old["execution_environments"]["recipes"]
    assert context["execution_environments"]["demands"] == [{"requirement": {"recipe_id": "a"}}]
    assert packed["recipe_defaults"] == {"network": "none"}
    facet = {"facet": "Scope", "status": "supported", "evidence": []}
    for status in ("supported", "missing"):
        lexical = [{**facet, "status": status}]
        context = {"material_goal_coverage": {"required": [facet], "lexical_coverage": lexical}}
        compact_planning_evidence(context, [], packed=True)
        coverage = context["material_goal_coverage"]
        if status == "supported":
            assert coverage[coverage["lexical_coverage_from"]] == lexical
            assert "lexical_coverage" not in coverage
        else:
            assert coverage["lexical_coverage"] == lexical


def test_planning_evidence_compacts_only_matching_frozen_spans():
    ref = {"document_id": "doc", "document_revision": 2, "block_id": "chapter",
           "content_digest": "original", "selection_id": "read", "span": {"start": 0, "end": 3}}
    binding = {"binding_id": "manual", "binding_revision": 3, "purpose": "planning"}
    citation = {**binding, "ref": ref}
    other = {**ref, "content_digest": "other"}
    context = {
        "bound_materials": [{**binding, "blocks": [{"ref": ref, "text": "abc"}]}],
        "material_citations": [{"number": 1}],
        "material_goal_coverage": {"required": [{"evidence": [
            {**ref, "selection_id": None}, other,
        ]}]},
    }
    compact_planning_evidence(context, [{**citation, "binding_revision": 4}])
    assert "material_citations" in context
    assert context["bound_materials"][0]["blocks"][0]["ref"] == ref
    compact_planning_evidence(context, [citation])
    assert "material_citations" not in context
    assert context["bound_materials"][0]["blocks"] == [{
        "number": 1, "document_id": "doc", "document_revision": 2,
        "span": ref["span"], "text": "abc",
    }]
    assert context["material_goal_coverage"]["required"][0]["evidence"] == [1, other]
    assert citation["ref"]["content_digest"] == "original"


def test_planning_evidence_references_only_the_same_checked_batch_and_gaps():
    coverage = {"status": "partial", "synopsis": "Checked", "missing_facets": ["A", "B"]}
    batch = {"demand_id": "current", "status": "ready", "coverage_status": "partial",
             "synopsis": "Checked", "missing_topics": ["A", "B"]}
    for changes in ({}, {"demand_id": "other"}, {"missing_topics": ["A"]}, {"status": "queued"}):
        context = {"material_demand": {"id": "current"}, "material_goal_coverage": coverage,
                   "rag_batches": {"batches": [{**batch, **changes}]}}
        compact_planning_evidence(context, [], reference_gaps=True)
        actual = context["material_goal_coverage"]
        if changes:
            assert actual["missing_facets"] == ["A", "B"]
        else:
            assert actual["missing_facets_from"] == "same_batch.missing_topics"
            assert actual["synopsis_from_demand"] == "current"
            assert "missing_facets" not in actual
        assert coverage["missing_facets"] == ["A", "B"]


def test_v5_keeps_exact_block_and_chapter_metadata_and_nonempty_memory():
    blocks = [
        {"number": 1, "text": "A", "document_id": "doc", "document_revision": 3,
         "source_page": 1, "span": {"start": 0, "end": 1}},
        {"number": 2, "text": "B", "document_id": "doc", "document_revision": 3,
         "source_page": 2, "span": {"start": 1, "end": 2}},
    ]
    chapters = [
        {"chapter_number": 1, "title": "A", "document_id": "doc", "source_url": "url-a"},
        {"chapter_number": 2, "title": "B", "document_id": "doc", "source_url": "url-b"},
    ]
    context = compact_planning_facts({
        "goal": {"id": str(uuid4()), "title": "A and B"},
        "bound_materials": [{"binding_revision": 2, "blocks": blocks}],
        "rag_batches": {"curriculum_sources": [{"book_number": 1, "chapters": chapters}]},
        "execution_environments": {"engine": {"status": "stopped"}},
        "learning_memory": {"project_state": {"basis": "submitted_snapshots", "submissions": []},
                            "unresolved": ["still open"]},
    })
    assert next(iter(context)) == "execution_environments"
    assert context["learning_memory"]["unresolved"] == ["still open"]
    source = context["bound_materials"][0]
    assert source["block_defaults"] == {"document_id": "doc", "document_revision": 3}
    assert [{**source["block_defaults"], **block} for block in source["blocks"]] == blocks
    book = context["rag_batches"]["curriculum_sources"][0]
    assert book["chapter_defaults"] == {"document_id": "doc"}
    assert [{**book["chapter_defaults"], **item} for item in book["chapters"]] == chapters


def test_v6_indexes_only_exact_chapters_and_keeps_unmatched_evidence():
    original = {
        "route_requirements": {},
        "material_demand": {"id": "demand", "goal_text": "Check the book"},
        "material_goal_coverage": {
            "required": [{"facet": "Check the book", "evidence": [1]}, {"facet": "Other"}],
        },
        "rag_batches": {
            "batches": [{"demand_id": "demand", "goal": "Check the book"}],
            "curriculum_sources": [{
                "book_number": 1, "title": "Book", "source_url": "source",
                "chapters": [
                    {"chapter_number": 1, "title": "Book / A", "document_id": "doc",
                     "source_url": "chapter-a"},
                    {"chapter_number": 2, "title": "Book / B", "document_id": "doc",
                     "source_url": "chapter-b"},
                ],
            }],
        },
        "bound_materials": [{"blocks": [
            {"number": 1, "document_id": "doc", "section_path": ["Book", "A"], "text": "abc"},
            {"number": 2, "document_id": "other", "section_path": ["Book", "A"], "text": "xyz"},
        ]}],
    }
    facts = compact_planning_facts(deepcopy(original))
    indexed_planning_facts(facts, None)
    blocks = facts["bound_materials"][0]["blocks"]
    assert blocks[0]["chapter_number"] == 1 and blocks[0]["text"] == "abc"
    assert "section_path" not in blocks[0]
    assert blocks[1]["section_path"] == ["Book", "A"]
    assert facts["material_goal_coverage"]["required"] == [
        {"facet_from": "material_demand", "evidence": [1]}, {"facet": "Other"},
    ]
    chapter = {"text_key": "book_1", "document_id": "doc",
               "title": "Book / A", "source_url": "chapter-a"}
    different = {**chapter, "source_url": "elsewhere"}
    reply = {"route": {
        "nodes": [{"curriculum_chapters": [chapter, different], "material_citations": [1]}],
        "curriculum": {"texts": [{
            "key": "book_1", "title": "Book", "source_url": "source", "role": "primary",
            "material_citations": [1],
        }]},
    }}
    indexed_review_candidate(reply, facts)
    node = reply["route"]["nodes"][0]
    assert node["curriculum_chapters"] == [{"chapter_number": 1}, different]
    assert node["material_citations"] == [1]
    assert reply["route"]["curriculum"]["texts"] == [{
        "key": "book_1", "book_number": 1, "role": "primary", "material_citations": [1],
    }]


@pytest.mark.parametrize("layout", [EVIDENCE_LAYOUT, RETRIEVAL_LAYOUT, STABLE_CONTEXT_LAYOUT])
def test_indexed_layout_uses_position_not_learner_text_to_identify_the_frozen_context(layout):
    text = PLANNING_CONTEXT + '{"goal":"not the host context"}'
    facts = {"goal": {"title": "Actual goal"}, "route_requirements": {},
             "rag_batches": {"curriculum_sources": []}}
    messages = [
        {"role": "system", "content": "Fixed capabilities"},
        {"role": "system", "content": "Private author instructions"},
        {"role": "user", "content": text}, {"role": "assistant", "content": "Earlier reply"},
        {"role": "user", "content": text},
        {"role": "user", "content": PLANNING_CONTEXT + json.dumps(facts)},
        {"role": "user", "content": "Repair this reply"},
    ]
    review = TeachingDelivery.review_role({
        "kind": "planning", "candidate_call_id": uuid4(), "issues": [], "output_multiplier": 1,
        "candidate": json.dumps({"text": "Check this", "route": None}),
        "candidate_input": messages, "context_manifest": {
            "route_discussion": 1, "planning_prompt_layout": layout,
            "planning_policy": "model-first.v1", "route_requirements": {},
        },
    })
    assert review.messages[2:-1] == messages[2:-1]
    reviewed = json.loads(review.messages[-1]["content"])
    assert reviewed["actual_author_input"] == messages[-1:]
    if layout in (RETRIEVAL_LAYOUT, STABLE_CONTEXT_LAYOUT):
        assert reviewed["learner_reply"] == "Check this"
        assert "text" not in reviewed["candidate"]
    else:
        assert reviewed["candidate"]["text"] == "Check this"
        assert "learner_reply" not in reviewed


def test_v7_only_internal_steps_can_omit_reply_text():
    manifest = {
        "planning_policy": "model-first.v1", "route_discussion": 1,
        "planning_prompt_layout": RETRIEVAL_LAYOUT, "planning_requested": False,
    }
    task = {"context_manifest": manifest}
    gap = json.dumps({"material_gaps": ["Check required version support."]})
    with pytest.raises(ValueError, match="text"):
        route_candidate(task, gap)
    with pytest.raises(ValueError, match="text"):
        route_candidate(task, '{"text":""}')
    assert route_candidate(task, '{"text":"","request_plan":true}').text is None
    with pytest.raises(ValueError, match="learner quote"):
        TeachingDelivery.candidate(task, '{"request_plan":true}')
    with pytest.raises(ValueError, match="learner quote"):
        TeachingDelivery.candidate(task, '{"text":"","request_plan":true}')
    manifest["planning_requested"] = True
    assert route_candidate(task, gap).text is None
    with pytest.raises(ValueError, match="text"):
        route_candidate(task, json.dumps({"route": document(), "request_plan": True}))
    manifest["planning_prompt_layout"] = EVIDENCE_LAYOUT
    with pytest.raises(ValueError, match="text"):
        route_candidate(task, gap)


def test_v7_reviewer_sees_current_values_and_findings_not_superseded_replies():
    repair = {"role": "user", "content": json.dumps({
        "repair_strategy": "diagnostic",
        "issues": [{"code": "invalid_delivery_candidate", "previous_response": "Rejected text"}],
        "previous_candidate": "Obsolete answer",
    })}
    payload = {"actual_author_input": [repair, repair]}
    reply = {
        "text": "Review your plan.", "material_gaps": [],
        "requirement_updates": [{"key": "availability", "value": "Three 15-minute sessions",
                                 "source_quote": "15 minutes each, three times"}],
    }
    separate_planning_channels(payload, reply, {"planning_requested": True})
    assert payload["actual_author_input"] == [repair]
    assert payload["prior_findings"] == [{"code": "invalid_delivery_candidate"}]
    assert payload["verified_quotes"] == {"availability": "15 minutes each, three times"}
    assert reply["requirement_updates"] == [
        {"key": "availability", "value": "Three 15-minute sessions"},
    ]


def test_review_numbers_only_exact_frozen_citations():
    first = {"binding_revision": 1, "ref": {"block_id": "first"}}
    second = {"binding_revision": 1, "ref": {"block_id": "second"}}
    changed = {**first, "binding_revision": 2}
    manifest = {"planning_prompt_layout": "shared-facts.v1",
                "material_context_citations": [first, second]}
    route = {"nodes": [{"material_citations": [second, changed]}],
             "curriculum": {"texts": [{"material_citations": [first]}]}}
    number_route_citations(route, manifest)
    assert route["nodes"][0]["material_citations"] == [2, changed]
    assert route["curriculum"]["texts"][0]["material_citations"] == [1]
    expand_route_citations(route, manifest["material_context_citations"])
    assert route["nodes"][0]["material_citations"] == [second, changed]
    assert route["curriculum"]["texts"][0]["material_citations"] == [first]


@pytest.mark.parametrize("facts_first", [False, True])
def test_discussion_clarifies_then_delivers_unconfirmed_route(
    managed, session, workflow, facts_first,
):
    tutor, settings, conversation = managed
    settings = replace(settings, planning_facts_first=facts_first)
    tutor = TutorWorkflow(tutor.database, settings)
    managed = tutor, settings, conversation
    slot = -2 if facts_first else 2
    _, initial, first = discuss(
        managed, session, workflow, "零基础，想学习 Python。",
        requirements={"goal": "学习 Python", "prior_knowledge": "零基础"}, ready=True,
    )
    assert not first.plans and not first.teaching_sessions
    assert "PlanDocument" not in initial[0]["messages"][slot]["content"]
    assert "environment_recipes" not in initial[0]["messages"][slot]["content"]
    assert '"recipes":' not in initial[0]["messages"][0]["content"]
    assert '"demands":' not in initial[0]["messages"][0]["content"]
    if not facts_first:
        assert "node counts, grouping and order" in initial[0]["messages"][slot]["content"]
        fields, _ = json.JSONDecoder().raw_decode(
            initial[0]["messages"][slot]["content"].split("Top-level fields: ", 1)[1],
        )
        assert {"text", "route", "request_plan", "requirement_updates"} <= fields.keys()
        assert "reply" not in fields and fields["route"] == "?null"
        assert fields["requirement_updates"] == "?RequirementValues"
        assert '"goal":' not in initial[0]["messages"][0]["content"]
        assert "goal" in planning_context(initial[0]["messages"])
        assert "No route design yet" in role_rules(initial[1]["messages"])
    assert first.turns[0].turns[-1].assistant_text == "请补充每周可学习的时间。"
    _, sent, second = discuss(
        managed, session, workflow, "每周五小时，先做文件整理工具。", document(),
    )
    assert any("零基础" in message["content"] for message in sent[0]["messages"])
    assert any("请补充每周" in message["content"] for message in sent[0]["messages"])
    historical = [json.loads(message["content"]) for message in sent[0]["messages"]
                  if message["role"] == "assistant"]
    assert historical == [{"text": first.turns[0].turns[-1].assistant_text}]
    history_index, context_index = (1, 3) if facts_first else (3, 2)
    assert sent[0]["messages"][history_index]["content"] == "零基础，想学习 Python。"
    assert sent[0]["messages"][context_index]["content"].startswith("Planning context (data): ")
    reviewer = json.loads(sent[1]["messages"][-1]["content"])
    if facts_first:
        assert list(reviewer)[:4] == [
            "kind", "planning_material_checks", "route_discussion_checks", "actual_author_input",
        ]
    else:
        rules = review_rules(sent[1]["messages"])
        assert {"planning_material_checks", "review_focus"} <= rules.keys()
        assert not rules.keys() & reviewer.keys()
        assert "零基础" not in role_rules(sent[1]["messages"])
        assert "每周五小时" not in role_rules(sent[1]["messages"])
    if facts_first:
        assert reviewer["actual_author_input"] == sent[0]["messages"][-1:]
    else:
        assert reviewer["learner_message"] == sent[0]["messages"][-1]["content"]
    assert "route_requirements" not in reviewer
    assert planning_context(sent[1]["messages"]) == planning_context(sent[0]["messages"])
    if not facts_first:
        facts = planning_context(sent[0]["messages"])
        assert "engine" in facts["execution_environments"]
        assert "recipes" not in facts["execution_environments"]
        assert "learning_memory" not in facts
        assert facts["route_requirements"]["learner_stated"]["prior_knowledge"]["value"] == "零基础"
        assert "only this requirement exchange" not in role_rules(sent[1]["messages"])
    example, _ = json.JSONDecoder().raw_decode(
        role_rules(sent[0]["messages"]).split("Format-only JSON example: ", 1)[1],
    )
    parsed = route_candidate({"context_manifest": {
        "planning_policy": "model-first.v1", "planning_requested": True, "route_design": 1,
    }}, json.dumps(example))
    assert parsed.route and parsed.route.assumptions == []
    assert parsed.route.curriculum.basis == "model_knowledge"
    assert parsed.route.nodes[1].prerequisite_keys == ["n1"]
    plan = second.plans[0]
    assert plan.active is None and len(plan.latest.document.nodes) == 2
    assert plan.latest.document.nodes[0].objective == document()["nodes"][0]["objective"]
    assert second.turns[0].turns[-1].assistant_text == "已根据你的目标整理完整路线。"
    assert all(run.purpose == "planning" for run in second.runs)
    assert not second.teaching_sessions
    assert tutor.confirm_plan(session.token, plan.id, 1).active.revision == 1
    assert not workflow.snapshot(session.token).teaching_sessions


def test_model_first_route_reuses_course_state_without_waiting_for_optional_material(
    managed, session, workflow, monkeypatch,
):
    tutor, _settings, conversation = managed
    discuss(
        managed, session, workflow, "Learn Python by building a file organizer.",
        requirements={"goal": "Learn Python by building a file organizer."}, ready=True,
        rag={
            "action": "prepare", "goal": "Optional pathlib reference", "topics": ["file paths"],
            "reason": "A supplemental reference is useful for this goal.",
        },
    )

    def unnecessary_wait(*_args, **_kwargs):
        pytest.fail("A model-first route must not wait for an optional reference batch")

    monkeypatch.setattr(PlanningMaterials, "ready_in", unnecessary_wait)
    route = {
        **document(),
        "curriculum": {
            "basis": "model_knowledge", "technologies": [{"name": "Python", "version": None}],
            "texts": [], "project": {
                "title": "File organizer", "outcome": "Preview intended file moves.",
                "conventions": ["Keep the preview separate from file changes."],
            },
        },
    }
    route.pop("assumptions", None)
    route["nodes"][0]["project_milestone"] = "Preview directory entries."
    _accepted, sent, snapshot = discuss(
        managed, session, workflow, "Please create the complete route.", route,
    )
    assert len(sent) == 2 and len(snapshot.plans) == 1
    review = planning_review(sent[1]["messages"])
    assert review["host_facts"] == {
        "node_count": len(route["nodes"]),
        "total_minutes": sum(node["estimated_minutes"] for node in route["nodes"]),
        "all_nodes_uncited": True,
    }
    assert {"goal_coverage", "prerequisites", "learner_feasibility", "source_grounding",
            "planning_material_checks", "route_requirement_checks", "route_discussion_checks",
            "execution_environment_checks"} == set(review["required_checks"])
    assert "host checks structure" in role_rules(sent[1]["messages"])
    rules = review_rules(sent[1]["messages"])
    assert "citations support the objectives" in rules["stage_instruction"]
    assert "invented readiness" in rules["execution_environment_checks"]
    assert "tests, delivery, change and recovery" in rules["goal_coverage"]
    plan = snapshot.plans[0]
    assert plan.active is None
    assert plan.latest.document.assumptions == []
    assert plan.latest.document.curriculum.basis == "model_knowledge"
    assert plan.latest.document.curriculum.texts == []
    with tutor.database.transaction() as connection:
        assert len(MaterialIntake(connection).planning_batches(
            session.actor, conversation.goal_id,
        )) == 1
    confirmed = tutor.confirm_plan(session.token, plan.id, 1)
    assert confirmed.active.document.curriculum.project.conventions == (
        ["Keep the preview separate from file changes."]
    )
    assert not workflow.snapshot(session.token).teaching_sessions


def test_only_reviewed_nonexecuting_scope_can_skip_the_planning_catalog(managed, session):
    tutor, settings, conversation = managed
    text = "只在纸上推演 Python 表达式，不执行代码。请制定路线。"
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text=text, expected_revision=0, discussion=True),
    )
    handoff = {
        "ready_for_route": True, "request_plan": True, "plan_request_quote": "请制定路线。",
        "requirement_updates": {"goal": "只在纸上推演 Python 表达式，不执行代码。"},
        "no_execution_quote": "只在纸上推演 Python 表达式，不执行代码。",
    }
    gateway, sent, _ = provider(settings, author=json.dumps(handoff))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "waiting_dependency"
    assert "no_execution_quote" in role_rules(sent[0]["messages"])
    assert all(sum(message["content"].startswith(PLANNING_OBSERVATIONS)
                   for message in call["messages"]) == 1 for call in sent)
    review = planning_review(sent[1]["messages"])
    assert review["candidate"]["no_execution_quote"] == handoff["no_execution_quote"]
    assert "execution_environment_checks" in review["required_checks"]
    assert "no_execution_quote" in review_rules(sent[1]["messages"])["review_focus"]
    tutor.resume_delivery(session.token, accepted.delivery_task_id)
    gateway, designed, _ = provider(settings, author=json.dumps({
        "text": "请确认路线。", "route": {
            "title": "表达式", "summary": "手算表达式", "technologies": [{"name": "Python"}],
            "project": {"title": "纸上推演", "outcome": "逐步计算表达式的值"},
            "nodes": [{"title": "算术", "objective": "写出整数除法的结果。", "minutes": 10}],
        },
    }))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    for call in designed:
        messages = call["messages"]
        assert "needs no program execution" in messages[0]["content"]
        assert "recipe_fields" not in messages[0]["content"]
        assert "CourseDependency" not in role_rules(messages)
        assert text in json.dumps(messages, ensure_ascii=False)
    assert "execution_environment_checks" in planning_review(designed[1]["messages"])[
        "required_checks"
    ]

    task = {"context_manifest": {
        "route_discussion": 1, "planning_policy": "model-first.v1",
        "planning_prompt_layout": SESSION_PREFIX_LAYOUT, "planning_requested": False,
        "route_requirements": {"revision": 0, "learner_stated": {}, "learner_messages": [
            {"turn_id": str(accepted.turn_id), "text": text},
        ]},
    }}
    with pytest.raises(ValueError, match="no_execution_quote"):
        TeachingDelivery.candidate(task, json.dumps({**handoff, "no_execution_quote": "伪造引文"}))
    task["candidate"] = TeachingDelivery.candidate(task, json.dumps({
        **handoff, "requirement_updates": {
            **handoff["requirement_updates"], "excluded_scope": "不看 Python 代码",
        },
    }))
    task["issues"] = [{"target_ref": "candidate.requirement_updates_by_key.excluded_scope"}]
    corrected = json.loads(TeachingDelivery.candidate(task, '{"excluded_scope":null}'))
    assert [change["key"] for change in corrected["requirement_updates"]] == ["goal"]
    assert corrected["no_execution_quote"] == handoff["no_execution_quote"]
    with pytest.raises(ValueError):
        TeachingDelivery.candidate(task, '{"excluded_scope":null,"goal":"different"}')


def test_compact_design_reviews_assembled_route_with_recorded_request(managed, session, workflow):
    tutor, settings, conversation = managed
    discuss(
        managed, session, workflow, "I want to learn Python functions.",
        requirements={"goal": "Learn Python functions"}, ready=True,
    )
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()), PlanningInput(
            text="Create my plan.", discussion=True, start_plan=True,
            expected_revision=0, expected_requirements_revision=1,
        ),
    )
    gateway, sent, _ = provider(settings, author=json.dumps({
        "text": "Review your plan.", "route": {
            "title": "Functions", "summary": "Write and call functions.",
            "technologies": [{"name": "Python"}],
            "project": {"title": "Converter", "outcome": "Convert a temperature."},
            "nodes": [
                {"title": "Define", "objective": "Create a function.", "minutes": 15},
                {"title": "Call", "objective": "Call the function.", "minutes": 20, "after": [1]},
            ],
        },
    }))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert len(sent) == 2
    review = planning_review(sent[1]["messages"])
    candidate = review["candidate"]
    assert review["learner_reply"] == "Review your plan."
    rules = role_rules(sent[1]["messages"])
    assert "Only a published route appears in the separate route panel" in rules
    assert "Do not require repeating the route there" in rules
    assert "until the learner explicitly confirms it" in rules
    assert "internal_retrieval" not in review
    assert not {"text", "material_gaps", "rag_intent"} & candidate.keys()
    assert candidate["ready_for_route"] is True and candidate["request_plan"] is False
    assert review["planning_stage"]["name"] == "complete_route"
    assert review["host_facts"]["total_minutes"] == 35
    assert candidate["route"]["nodes"][1]["prerequisite_keys"] == ["n1"]
    plan = workflow.snapshot(session.token).plans[0]
    assert plan.active is None
    assert plan.latest.document == PlanDocument.model_validate(candidate["route"])


def test_history_exploration_round_trips_through_review_revision_and_confirmation(
    managed, session, workflow,
):
    tutor, settings, conversation = managed
    goal = "我只想弄清这张老照片的题记能证明什么。"
    discuss(managed, session, workflow, goal, requirements={"goal": goal}, ready=True)
    design = {
        "outcome": "区分题记与拍摄日期。", "mode": "exploration", "framework": "humanities",
        "supporting_frameworks": ["concept"],
    }
    evidence = {
        "name": "辨别日期的依据", "depth": 1, "priority": "core",
        "definition_id": "humanities.source", "definition_version": "1",
        "responsibility": "independent", "evidence": "说明题记能证明和不能证明的事。",
    }
    route = {
        "title": "一张老照片", "summary": "核对题记与画面。", "learning_design": design,
        "nodes": [{"title": "题记的含义", "minutes": 10, "objective": "辨别日期的依据。",
                   "framework": "concept", "competencies": [evidence]}],
    }
    _, calls, snapshot = discuss(managed, session, workflow, "请制定计划。", route)
    assert len(calls) == 2
    review = planning_review(calls[1]["messages"])
    assert "outcome_coverage_checks" in review["required_checks"]
    assert "independent judgment" in review_rules(calls[1]["messages"])["outcome_coverage_checks"]
    assert [item["id"] for item in review["competency_definitions"]] == ["humanities.source"]
    assert "humanities.source" in role_rules(calls[0]["messages"])
    candidate = review["candidate"]["route"]
    assert candidate["curriculum"]["learning_design"] == design
    assert candidate["curriculum"]["technologies"] == []
    assert "project" not in candidate["curriculum"]
    assert candidate["nodes"][0]["competencies"] == [evidence]
    plan = snapshot.plans[0]
    assert plan.active is None
    first = plan.latest.document
    assert first.curriculum.contract == "route-curriculum.v2"
    assert not first.environment_recipes and not first.environment_dependencies
    assert first == PlanDocument.model_validate(candidate)

    state = snapshot.turns[0].turns[-1].planning_state
    request = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()), PlanningInput(
            text="也要说明日期的不确定性。", discussion=True, start_plan=True,
            expected_revision=1, expected_requirements_revision=state.requirements_revision,
        ),
    )
    revised_outcome = "区分题记与拍摄日期，说明日期的不确定性。"
    gateway, sent, _ = provider(settings, author=json.dumps({
        "text": "请核对修订后的目标。",
        "route_patch": {"curriculum": {"learning_design": {"outcome": revised_outcome}}},
    }))
    assert drain(tutor, settings, request, gateway, session.token).status == "accepted"
    revised = planning_review(sent[1]["messages"])
    assert revised["plan_review_reuse"]["scope"] == "full"
    assert "outcome_coverage_checks" in revised["required_checks"]
    with pytest.raises(BusinessError):
        tutor.confirm_plan(session.token, plan.id, 1)
    active = tutor.confirm_plan(session.token, plan.id, 2).active
    assert active.document.nodes == first.nodes
    assert active.document.curriculum.learning_design.model_dump() == {
        **design, "outcome": revised_outcome,
    }
    with tutor.database.transaction(snapshot=True) as connection:
        from leornian.modules.learning.planning import Plans

        plans = Plans(connection)
        old = plans.curriculum_snapshot(session.actor, plan.id, 1)
        current = plans.curriculum_snapshot(session.actor, plan.id, 2)
    assert old["learning_design"] == design
    nodes = active.document.nodes
    memory = TeachingMemory._curriculum(current, nodes, nodes[0])
    assert memory["learning_design"]["outcome"] == revised_outcome
    assert memory["nodes"][0]["competencies"] == [evidence]
    assert "project" not in memory and not memory["technologies"]


def test_course_local_method_is_reviewed_and_only_reaches_its_own_nodes(
    managed, session, workflow,
):
    from leornian.modules.assessment.portfolio import portfolio_rubric
    from leornian.modules.learning.planning import Plans

    tutor, _, _ = managed
    goal = "我想用自定方法记录乐句的停顿，再比较两种说法。"
    discuss(managed, session, workflow, goal, requirements={"goal": goal}, ready=True)
    local = {"name": "个人乐句标记", "method": "对比两次听辨的停顿标记。",
             "criteria": "指出两种停顿位置所对应的表达差异。", "basis": "learner_goal"}
    skill = {
        "name": "听辨停顿", "definition_id": "local.phrasing", "definition_version": "1",
        "priority": "core", "depth": 2, "responsibility": "independent", "evidence": "提交标注。",
        "task": {"scenario": "对比两次朗读", "criteria": "标出两处停顿。", "learner": "判断差异"},
    }
    route = {
        "title": "乐句标记", "summary": goal,
        "learning_design": {"framework": "concept", "outcome": goal,
                            "local_framework": local, "mode": "capability"},
        "nodes": [
            {"title": "标注停顿", "minutes": 10, "objective": "标记停顿。",
             "competencies": [skill]},
            {"title": "界定说法", "minutes": 10, "objective": "举出两种说法的反例。",
             "competencies": [{**skill, "name": "概念辨析", "definition_id": "concept.boundary"}]},
        ],
    }
    _, calls, snapshot = discuss(managed, session, workflow, "请制定计划。", route)
    review = planning_review(calls[1]["messages"])
    assert "outcome_coverage_checks" in review["required_checks"]
    rules = review_rules(calls[1]["messages"])["outcome_coverage_checks"]
    assert "local framework" in rules and "planning_evidence" in rules
    plan = snapshot.plans[0]
    assert plan.active is None
    active = tutor.confirm_plan(session.token, plan.id, 1).active
    with tutor.database.transaction(snapshot=True) as connection:
        curriculum = Plans(connection).curriculum_snapshot(session.actor, plan.id, 1)
    nodes = active.document.nodes
    first, second = (TeachingMemory._curriculum(curriculum, nodes, n) for n in nodes)
    assert first["learning_design"]["local_framework"] == local
    assert "local_framework" not in second["learning_design"]
    check, = portfolio_rubric(active.document, nodes[0].key, "stage")
    assert local["criteria"] in check["criterion"] and "标出两处停顿" in check["criterion"]
    raw = active.document.model_dump(mode="json")
    raw["curriculum"]["learning_design"]["local_framework"]["basis"] = "planning_evidence"
    with pytest.raises(ValueError, match="exact planning evidence"):
        PlanDocument.model_validate(raw)
    raw["nodes"][0]["competencies"][0]["definition_id"] = "concept.boundary"
    with pytest.raises(ValueError, match="course-local framework"):
        PlanDocument.model_validate(raw)


def test_engineering_design_covers_support_and_rejects_incomplete_revisions():
    design = {
        "framework": "engineering", "outcome": "家人能记账，升级后能查询旧账。",
        "mode": "capability", "supporting_frameworks": ["mathematics"],
    }
    reconciliation = {
        "name": "核对新旧账目", "priority": "support", "depth": 2,
        "evidence": "逐笔对照导入前后的明细。", "responsibility": "supervise",
    }
    handoff = {
        "name": "交付并验证升级", "priority": "core", "depth": 3,
        "evidence": "提交可运行版本。", "responsibility": "independent",
    }
    route = {
        "title": "家庭记账", "summary": "验证一次升级。", "technologies": [{"name": "Java"}],
        "project": {"title": "家庭账本", "outcome": "保留旧账。"}, "learning_design": design,
        "nodes": [
            {"title": "核对旧账", "objective": "核对总额与明细。", "minutes": 20,
             "competencies": [reconciliation], "framework": "mathematics"},
            {"title": "交付", "objective": "验证升级和恢复。", "minutes": 30,
             "milestone": "旧账可查询。", "competencies": [handoff], "after": [1]},
        ],
    }
    manifest = {
        "route_discussion": 1, "planning_policy": "model-first.v1", "route_design": 1,
        "planning_requested": True, "design_requirements_complete": True,
        "planning_prompt_layout": SESSION_PREFIX_LAYOUT,
        "route_requirements": {"learner_stated": {"goal": {
            "value": "家庭记账", "source_turn_id": str(uuid4()), "source_quote": "家庭记账",
        }}},
    }
    task = {"kind": "planning", "context_manifest": manifest, "fragments": []}
    candidate = TeachingDelivery.candidate(task, json.dumps({"text": "请确认。", "route": route}))
    bound_task = {**task, "context_manifest": {**manifest, "competency_catalog_version": "1"}}
    with pytest.raises(ValueError, match="definition_id"):
        TeachingDelivery.candidate(bound_task, json.dumps({"text": "请确认。", "route": route}))
    bound = json.loads(candidate)
    first, second = bound["route"]["nodes"]
    first["competencies"][0].update(definition_id="local.reconcile", definition_version="1")
    second["competencies"][0].update(definition_id="engineering.delivery", definition_version="1")
    TeachingDelivery.candidate(bound_task, json.dumps(bound))
    for invalid_id, version in (("science.design", "1"), ("engineering.delivery", "99")):
        second["competencies"][0].update(definition_id=invalid_id, definition_version=version)
        with pytest.raises(ValueError):
            TeachingDelivery.candidate(bound_task, json.dumps(bound))
    task.update(candidate=candidate, candidate_call_id=uuid4(), candidate_input=[],
                issues=[], output_multiplier=1, revision=1)
    assert json.loads(candidate)["route"]["nodes"][1]["project_milestone"] == "旧账可查询。"
    reviewer = TeachingDelivery.review_role({
        **task, "context_manifest": {**manifest, "planning_prompt_layout": None},
    })
    response = report(json.loads(reviewer.messages[-1]["content"]))
    call = SimpleNamespace(context_manifest=reviewer.context_manifest)
    check = next(item for item in response["checks"] if item["code"] == "outcome_coverage_checks")
    response["checks"].remove(check)
    with pytest.raises(ValueError, match="assigned checks"):
        TeachingDelivery.adjudicate_review(task, call, json.dumps(response))
    check.update(verdict="changes_required", issues=[{
        "code": "missing_recovery", "target_ref": "route.nodes.n2.competencies",
        "evidence_ref": "升级后能查询旧账", "repair_instruction": "补充旧账验证和恢复演练。",
    }])
    response["checks"].append(check)
    response["verdict"] = "changes_required"
    _, verdict, _ = TeachingDelivery.adjudicate_review(task, call, json.dumps(response))
    assert verdict == "changes_required"
    task["issues"] = check["issues"]
    revision = {"route_patch": {"nodes": {"n2": {"competencies": [
        {**handoff, "evidence": "独立交付新版，再验证明细、恢复与重复导入。"},
    ]}}}}
    patched = route_candidate(task, json.dumps(revision)).route
    assert patched.nodes[0].competencies[0].model_dump() == reconciliation
    assert patched.nodes[1].competencies[0].evidence.endswith("重复导入。")
    for changes in (
        {"competencies": []}, {"competencies": [reconciliation]},
        {"competencies": [handoff, handoff]},
        {"competencies": [{**handoff, "depth": 5}]}, {"framework": "science"},
    ):
        with pytest.raises(ValueError):
            route_candidate(task, json.dumps({"route_patch": {"nodes": {"n2": changes}}}))
    with pytest.raises(ValueError, match="continuing project"):
        route_candidate(task, json.dumps({"route_patch": {"curriculum": {"project": None}}}))
    manifest["learning_design_required"] = True
    with pytest.raises(ValueError, match="Retain the learning design"):
        TeachingDelivery.candidate(task, json.dumps({
            "text": "新版", "route": {**document(), "assumptions": []},
        }))


@pytest.mark.parametrize("repair_succeeds", [True, False])
def test_blank_planning_output_has_a_diagnosed_repair_and_stops_without_progress(
    managed, session, repair_succeeds,
):
    original, settings, conversation = managed
    settings = replace(settings, model_thinking="enabled")
    tutor = TutorWorkflow(original.database, settings)
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text="学习数据整理，每天半小时。", expected_revision=0, discussion=True),
    )
    reply = json.dumps({"text": "你希望整理哪类数据？", "route": None})
    gateway, sent, _ = provider(
        settings, author=lambda i: reply if repair_succeeds and i > 1 else " " * 545,
    )
    result = drain(tutor, settings, accepted, gateway, session.token)
    assert result.status == ("accepted" if repair_succeeds else "blocked_protocol")
    assert len(sent) == (3 if repair_succeeds else 2)
    repair = json.loads(sent[1]["messages"][-1]["content"])
    assert repair["issues"][0]["code"] == "empty_model_response"
    assert "whitespace-only" in repair["issues"][0]["repair_instruction"]
    assert sent[1]["thinking"] == {"type": "enabled"}
    assert sent[1]["response_format"] == {"type": "json_object"}
    with tutor.database.transaction(snapshot=True) as connection:
        records = connection.execute(
            "SELECT response_body FROM runtime.external_calls WHERE run_id=%s ORDER BY step",
            (accepted.run_id,),
        ).fetchall()
    assert json.loads(records[0]["response_body"])["choices"][0]["message"]["content"] == " " * 545
    assert tutor.turn_history(session.token, conversation.id)[0].assistant_text == (
        "你希望整理哪类数据？" if repair_succeeds else None
    )


def test_v8_keeps_evidence_before_volatile_ids_and_preserves_snapshot():
    blocks = [{"number": 1, "text": "Exact passage", "span": {"start": 0, "end": 13}}]
    source = {"binding_id": "first", "binding_revision": 1, "blocks": blocks}
    engine = {"status": "ready", "observed_at": "earlier"}
    first = {"execution_environments": {"engine": engine}, "bound_materials": [source]}
    second = deepcopy(first)
    second["execution_environments"]["engine"]["observed_at"] = "later"
    second["bound_materials"][0]["binding_id"] = "second"
    for snapshot in (first, second):
        stable_planning_context(snapshot)
    prefix = json.dumps(first).split('"binding_id"')[0]
    assert "Exact passage" in prefix and json.dumps(second).startswith(prefix)
    assert first["engine_observed_at"] == engine["observed_at"] == "earlier"
    assert second["engine_observed_at"] == "later"
    assert first["bound_materials"] == [source]
    assert second["bound_materials"][0]["binding_id"] == "second"


def test_shared_review_references_only_exact_goal_prefix_and_preserves_every_node_field():
    short = {"goal": {"motivation": "Learn to read invoices"}}
    reference_goal_prefix(short, "Learn to read invoices in French.", compact=True)
    assert short["goal"] == {"motivation_prefix_chars": len("Learn to read invoices")}
    motivation = "只阅读，不执行。需要理解查找和插入的代价，" * 5
    context = {"goal": {"motivation": motivation}}
    reference_goal_prefix(context, "改成：" + motivation)
    assert context["goal"]["motivation"] == motivation
    message = motivation + "但不要扩展到排序。请制定路线。"
    reference_goal_prefix(context, message)
    assert message[:context["goal"]["motivation_prefix_chars"]] == motivation
    assert "motivation" not in context["goal"]
    nodes = [{"key": f"n{index}", "objective": f"Task {index}", "estimated_minutes": 12,
              "prerequisite_keys": [] if index == 1 else [f"n{index - 1}"],
              "material_citations": [index]} for index in range(1, 5)]
    manifest = {"planning_prompt_layout": SHARED_REVIEW_LAYOUT}
    route = {"nodes": deepcopy(nodes)}
    compact_review_window({}, {"route": route}, manifest)
    assert [dict(zip(route["node_fields"], row, strict=True)) for row in route["nodes"]] == nodes
    nodes[-1]["project_milestone"] = "Consolidate"
    route = {"nodes": deepcopy(nodes)}
    compact_review_window({}, {"route": route}, manifest)
    assert route == {"nodes": nodes}


@pytest.mark.parametrize(("layout", "large"), [
    (SESSION_PREFIX_LAYOUT, False), (SESSION_PREFIX_LAYOUT, True), ("session-prefix.v32", False),
])
def test_book_discussion_reuses_exact_learner_evidence_without_author_policy(layout, large):
    text = "Use the attached book."
    requirements = {"revision": 0, "learner_stated": {},
                    "learner_messages": [{"turn_id": str(uuid4()), "text": text}]}
    manifest = {"route_discussion": 1, "planning_requested": False,
                "planning_policy": "model-first.v1", "route_requirements": requirements,
                "planning_prompt_layout": layout}
    chapter = "Exact chapter" + (" Section." * 400 if large else "")
    context = {"route_requirements": planning_requirements_view(requirements, text),
               "goal": {"title": "A pre-existing course title"},
               "bound_materials": [{"blocks": [{"text": chapter, "number": 1}]}]}
    role = RoleSpec(messages=[
        {"role": "system", "content": "Shared"},
        {"role": "system", "content": "Private author instructions. " * 20},
        {"role": "user", "content": text},
        {"role": "user", "content": PLANNING_CONTEXT + json.dumps(context)},
    ])
    split_discussion_observations(role, context, manifest)
    task = {"context_manifest": manifest, "kind": "planning", "candidate_input": role.messages,
            "candidate_call_id": uuid4(), "revision": 1, "output_multiplier": 1, "issues": [],
            "fragments": []}
    task["candidate"] = TeachingDelivery.candidate(task, json.dumps({
        "text": "How long?", "route": None, "ready_for_route": False,
        "requirement_updates": [{"key": "goal", "value": text}],
    }))
    messages = TeachingDelivery.review_role(task).messages
    assert bool(manifest.get("discussion_evidence_first")) is large
    assert messages[:2] == role.messages[:2]
    assert (messages[2:4] == role.messages[2:4]) is large
    assert sum(message["content"] == text for message in messages) == 1
    assert planning_context(messages)["bound_materials"] == context["bound_materials"]
    assert "Private author" not in json.dumps(messages)
    assert json.dumps(messages).count("Exact chapter") == 1
    assert planning_context(messages)["goal"] == context["goal"]
    assert "goal.title is read-only evidence" in role_rules(messages)
    assert bool(manifest.get("initial_planning_observations")) == (layout == "session-prefix.v32")
    assert planning_context(messages)["route_requirements"]["revision"] == 0
    assert "route_requirements" not in json.loads(messages[-1]["content"])


# Exercise each change in wire ordering, verdict format and evidence threshold once.
@pytest.mark.parametrize(("layout", "large", "shared"), [
    (EVIDENCE_WINDOW_LAYOUT, True, True),
    (ORDERED_WINDOW_LAYOUT, True, True),
    (FOCUSED_REVIEW_LAYOUT, False, False),
    (ALIGNED_REVIEW_LAYOUT, False, False),
    (ASSIGNMENT_LAYOUT, True, True),
    (REVIEW_REFERENCES_LAYOUT, True, True),
    (REVIEW_CONTEXT_LAYOUT, False, False),
    ("session-prefix.v25", False, True),
    (SESSION_PREFIX_LAYOUT, False, False),
    (SESSION_PREFIX_LAYOUT, True, True),
])
def test_bound_text_sharing_and_private_roles_across_layouts(layout, large, shared):
    source = {"blocks": [{"number": 1, "text": "Bound original. " * (800 if large else 1)}]}
    context = {"bound_materials": [source], "route_requirements": {"learner_stated": {}}}
    manifest = {
        "route_discussion": 1, "planning_prompt_layout": layout,
        "planning_policy": "model-first.v1", "planning_requested": True,
        "route_requirements": context["route_requirements"], "history_after_first_user": True,
    }
    request = {"role": "user", "content": "Please create the plan."}
    role = RoleSpec(policy_version="planner.v1", messages=[
        {"role": "system", "content": "Shared capabilities"},
        {"role": "system", "content": "Private author instructions. " * 80},
        {"role": "user", "content": PLANNING_CONTEXT + json.dumps(context)}, request,
    ])
    share_evidence_window(role, context, manifest)
    assert bool(manifest.get("shared_evidence_window")) is shared
    history = [[{"role": "user", "content": "I know Python."},
                {"role": "assistant", "content": "Understood.",
                 "reasoning_content": "private-author-thought"}]]
    sent = fit_optional_history({"messages": role.messages}, history, {
        "input_limit": 100000, "history_after_first_user": True,
    })["messages"]
    candidate = json.dumps({"text": "Draft.", "route": {**document(), "assumptions": []}})
    task = {
        "kind": "planning", "output_multiplier": 1, "candidate": candidate,
        "candidate_call_id": uuid4(), "candidate_input": sent, "issues": [],
        "context_manifest": manifest, "revision": 1,
    }
    reviewer = TeachingDelivery.review_role(task)
    review = reviewer.messages
    assert sent[0] == review[0]
    assert (sent[1] == review[1]) is shared
    assert planning_context(review) == context
    assert "Private author instructions" not in json.dumps(review)
    assert "reasoning_content" not in json.dumps(review)
    data = json.loads(review[-1]["content"])
    if layout in (REVIEW_REFERENCES_LAYOUT, REVIEW_CONTEXT_LAYOUT, "session-prefix.v25",
                  SESSION_PREFIX_LAYOUT):
        assert data["learner_message"] == request["content"]
    else:
        assert data["actual_author_input"] == [request]
    assert sum("Bound original." in message["content"] for message in review) == 1
    required = reviewer.context_manifest["review_contract_checks"]
    batch = json.dumps({"candidate_call_id": "c1", "checks": required})
    if layout in ASSIGNMENT_LAYOUTS:
        assignment, = [message for message in review
                       if message["content"].startswith(REVIEW_ASSIGNMENT)]
        assert assignment["role"] == "user"
        fields = json.loads(assignment["content"].removeprefix(REVIEW_ASSIGNMENT))
        assert fields["required_checks"] == required
        assert fields["planning_stage"]["name"] == "complete_route"
        assert "required_checks" not in json.loads(review[-1]["content"])
    if layout in FOCUSED_REVIEW_LAYOUTS:
        assert json.loads(review[-1]["content"])["candidate_call_id"] == "c1"
        checks, verdict, _ = TeachingDelivery.adjudicate_review(task, reviewer, batch)
        assert verdict == "accepted" and [mark.code for mark in checks] == required
        for invalid in (required[:-1], [*required, required[0]], [*required, "unknown_code"]):
            with pytest.raises(ValueError):
                TeachingDelivery.adjudicate_review(task, reviewer, json.dumps({"checks": invalid}))
        with pytest.raises(ValueError):
            TeachingDelivery.adjudicate_review({**task, "revision": 2}, reviewer, batch)
    else:
        with pytest.raises(ValueError):
            TeachingDelivery.adjudicate_review(task, reviewer, json.dumps({"checks": required}))
    ordered = layout != EVIDENCE_WINDOW_LAYOUT and shared
    assert bool(manifest.get("ordered_evidence_window")) is ordered
    separate = layout in ALIGNED_REVIEW_LAYOUTS
    gateway = ChatCompletionsGateway(Settings(
        model_protocol="openai_responses", model_enabled=True, model_name="deepseek-flash",
        model_base_url="https://api.deepseek.com", model_api_key="test", model_thinking="",
    ))
    wires = []
    for messages in (sent, review):
        request = gateway.request(
            messages, require_tool=False, allowed_tools=(), json_output=True,
            ordered_system=ordered and not separate, separate_system=separate,
        )
        wire = gateway.check_destination(gateway.endpoint, request)
        assert "_ordered_system" not in wire and "_separate_system" not in wire
        assert any(item["role"] == "system" for item in wire["input"]) is (ordered or separate)
        wires.append(wire)
    author_wire, review_wire = wires
    assert (author_wire["instructions"] == review_wire["instructions"]) is (ordered or separate)
    if separate and not shared:
        assert author_wire["input"][0]["role"] == review_wire["input"][0]["role"] == "system"
        assert author_wire["input"][0] != review_wire["input"][0]
    assert "Private author instructions" not in json.dumps(review_wire)
    assert "private-author-thought" not in json.dumps(review_wire)
    if ordered:
        assert author_wire["input"][:3] == review_wire["input"][:3]
        assert [item["role"] for item in author_wire["input"]] == [
            "user", "user", "assistant", "system", "user",
        ]
        assert author_wire["input"][3] != review_wire["input"][3]


def test_long_book_precedes_the_catalog_and_private_roles_in_both_stages():
    source = {"binding_id": "bound", "blocks": [
        {"number": 1, "section_path": ["A"], "text": "Original paragraph. " * 300},
    ]}
    text = "Use the book."
    requirements = {"revision": 0, "learner_stated": {},
                    "learner_messages": [{"turn_id": str(uuid4()), "text": text}]}
    headers = []
    for discussing in (True, False):
        manifest = {"route_discussion": 1, "planning_prompt_layout": SESSION_PREFIX_LAYOUT,
                    "planning_policy": "model-first.v1", "planning_requested": not discussing,
                    "route_requirements": requirements, "history_after_first_user": True}
        context = {"bound_materials": [source], "route_requirements":
                   planning_requirements_view(requirements, text if discussing else None)}
        learner = {"role": "user", "content": text}
        facts = {"role": "user", "content": PLANNING_CONTEXT + json.dumps(context)}
        catalog = {} if discussing else {"recipes": ["test-recipe"]}
        head = planning_head({"execution_environments": catalog}, layout=SESSION_PREFIX_LAYOUT,
                             shared_review=True, designing=not discussing)
        role = RoleSpec(messages=[
            {"role": "system", "content": head},
            {"role": "system", "content": "Private author"},
            *([learner, facts] if discussing else [facts, learner]),
        ])
        if discussing:
            split_discussion_observations(role, context, manifest)
        else:
            share_evidence_window(role, context, manifest)
        share_book_across_stages(role, context, manifest, discussing=discussing)
        sent = fit_optional_history({"messages": role.messages}, [[
            {"role": "user", "content": "Earlier question"},
            {"role": "assistant", "content": "Earlier reply", "reasoning_content": "private"},
        ]], {"input_limit": 100000, "history_after_first_user": True})["messages"]
        reply = ({"text": "How long?", "route": None, "ready_for_route": False,
                  "requirement_updates": [{"key": "goal", "value": text}]} if discussing else
                 {"text": "Draft.", "route": {**document(), "assumptions": []}})
        task = {"kind": "planning", "context_manifest": manifest, "candidate_input": sent,
                "candidate_call_id": uuid4(), "revision": 1, "output_multiplier": 1,
                "issues": [], "fragments": []}
        task["candidate"] = (
            TeachingDelivery.candidate(task, json.dumps(reply)) if discussing else json.dumps(reply)
        )
        review = TeachingDelivery.review_role(task).messages
        assert sent[:2] == review[:2]
        assert json.loads(review[1]["content"].removeprefix(PLANNING_BOOK)) == [source]
        assert "bound_materials" not in planning_context(review)
        assert "Private author" not in json.dumps(review) and "reasoning_content" not in str(review)
        assert ("test-recipe" in str(review)) is not discussing
        assert "Earlier reply" in str(review) and text in str(review)
        headers.append(sent[:2])
    assert headers[0] == headers[1]


def test_v9_requirement_checkpoint_rejects_new_input_or_revision_changes():
    checkpoint = {"turn_id": "current", "revision": 5, "review_call_id": "accepted-review"}
    requirements = {"revision": 5, "learner_messages": [], "learner_stated": {
        "goal": {"value": "Learn Python", "source_quote": "Learn Python now",
                 "source_turn_id": "current"},
        "availability": {"value": "20 minutes", "source_quote": "I have twenty minutes.",
                         "source_turn_id": "earlier"},
    }}
    projected = reviewed_requirements_view(requirements, checkpoint)
    assert projected["reviewed_revision"] == 5
    assert projected["learner_stated"]["goal"] == {"value": "Learn Python"}
    assert projected["learner_stated"]["availability"]["source_quote"] == "I have twenty minutes."
    assert reviewed_requirements_view(requirements, checkpoint, compact=True) == projected
    current = deepcopy(requirements)
    current["learner_stated"]["availability"]["source_turn_id"] = "current"
    assert reviewed_requirements_view(current, checkpoint, compact=True) == {
        "reviewed_revision": 5,
        "learner_stated_values": {"goal": "Learn Python", "availability": "20 minutes"},
    }
    assert reviewed_requirements_view(requirements, {**checkpoint, "revision": 4}) is None
    assert reviewed_requirements_view(requirements, {**checkpoint, "review_call_id": None}) is None
    assert reviewed_requirements_view({**requirements, "learner_messages": [
        {"turn_id": "new", "text": "Change my goal."},
    ]}, checkpoint) is None


@pytest.mark.parametrize("legacy_window", [False, True])
@pytest.mark.parametrize("new_scope", [False, True])
def test_window_handoff_only_trims_fully_preserved_discussion_with_new_scope(
    managed, session, workflow, new_scope, legacy_window,
):
    tutor, settings, conversation = managed
    settings = replace(settings, planning_evidence_window=legacy_window)
    tutor = TutorWorkflow(tutor.database, settings)
    managed = tutor, settings, conversation
    original = "I know the syntax and want to organize files."
    _, discussion, _ = discuss(
        managed, session, workflow, original,
        requirements={"goal": "Organize files", "prior_knowledge": "Know the syntax"},
        ready=True,
    )
    text = "Only list paths. Please create a plan." if new_scope else "Please create a plan."
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text=text, discussion=True, expected_revision=0),
    )
    handoff = {
        "ready_for_route": True, "request_plan": True,
        "plan_request_quote": "Please create a plan.",
        "requirement_updates": [{"key": "included_scope", "value": "Only list paths."}]
        if new_scope else [],
    }
    gateway, _, _ = provider(settings, author=json.dumps(handoff))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "waiting_dependency"
    tutor.resume_delivery(session.token, accepted.delivery_task_id)
    gateway, calls, _ = provider(settings, author=json.dumps({
        "text": "Review the draft.", "route": {**document(), "assumptions": []},
    }))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    if not legacy_window:
        headers = []
        for call in [*discussion, *calls]:
            system = call["messages"][0]["content"]
            assert system.startswith(SHARED_PLANNING_RULES)
            assert system.count("Final output contract:") == 1
            assert system.count("? before a type means optional") == 1
            assert "? before a type means optional" not in role_rules(call["messages"])
            headers.append(system.split(PLANNING_FACTS)[0])
        assert all(header == headers[0] for header in headers)
        assert "Final output contract:" in headers[0]
        assert "Independently review" not in role_rules(calls[0]["messages"])
        assert "Independently review" in role_rules(calls[1]["messages"])
        assert "finish_alignment" not in role_rules(calls[1]["messages"])
        assert "Omit ungrounded references" in role_rules(calls[0]["messages"])
        assert '"primary_book"' in role_rules(calls[0]["messages"])
        assert "material_gaps" in role_rules(calls[0]["messages"])
        reference = json.loads(calls[1]["messages"][-1]["content"])["candidate_call_id"]
        assert reference.startswith("c") and reference[1:].isdigit()
    for call in calls:
        facts = planning_context(call["messages"])["route_requirements"]
        assert facts["reviewed_revision"] == 2
        assert original in json.dumps(facts)
        assert any(message["role"] == "assistant" for message in call["messages"]) is not new_scope


def test_assignment_keeps_real_node_columns_and_only_reuses_the_verified_source():
    fields = ["key", "objective", "estimated_minutes"]
    reply = {"route": {"nodes": [["n1", "Read", 10], ["n2", "Apply", 20]],
                       "node_fields": fields}}
    payload = {
        "kind": "planning", "planning_stage": {"name": "complete_route"},
        "required_checks": ["goal_coverage"], "host_facts": {
            "node_count": 2, "nodes_without_material_citations": ["n1"], "updated_requirements": [],
        },
    }
    header = planning_assignment(payload, reply, {})
    assignment = json.loads(header["content"].removeprefix(REVIEW_ASSIGNMENT))
    assert assignment["node_fields"] == fields
    assert "node_fields" not in reply["route"] and "Apply" not in header["content"]
    assert payload["host_facts"]["nodes_without_material_citations"] == ["n1"]
    manifest = {"route_requirements": {"learner_messages": [{"turn_id": "one", "text": "Goal"}]}}
    for source_id in ("one", "different"):
        payload = {
            "kind": "planning", "planning_stage": {"name": "plan_request"},
            "required_checks": ["request_authorization"],
            "verified_quotes": {"all_updates_from": "route_requirements.learner_messages[0]"},
        }
        reply = {"requirement_update_defaults": {"source_turn_id": source_id}}
        assignment = planning_assignment(payload, reply, manifest)
        assert ("verified_quotes" in assignment["content"]) == (source_id == "one")
        assert ("requirement_update_defaults" in reply) == (source_id != "one")


@pytest.mark.parametrize("linear", [True, False])
def test_assignment_rows_preserve_non_linear_dependencies_and_update_evidence(linear):
    fields = ["title", "prerequisite_keys", "key", "objective", "material_citations"]
    nodes = [[f"Topic {index}", [f"n{index - 1}"] if index > 1 else [], f"n{index}",
              "Learn", [index]] for index in range(1, 5)]
    if not linear:
        nodes[-1][1] = ["n1", "n3"]
    updates = [{"key": key, "value": value}
               for key, value in (("goal", "Learn"), ("availability", "1h"), ("scope", "A"))]
    if not linear:
        updates[0]["source_turn_id"] = "earlier"
    reply = {"route": {"nodes": deepcopy(nodes), "node_fields": fields},
             "requirement_updates": deepcopy(updates)}
    payload = {"kind": "planning", "planning_stage": {"name": "complete_route"},
               "required_checks": ["prerequisites", "source_grounding"]}
    header = planning_assignment(payload, reply, {"planning_prompt_layout": REVIEW_ROWS_LAYOUT})
    assignment = json.loads(header["content"].removeprefix(REVIEW_ASSIGNMENT))
    assert assignment["required_checks"] == ["prerequisites", "source_grounding"]
    assert "prev" in assignment["node_order"]
    assert assignment["node_fields"] == [
        "title", "prerequisite_keys", "objective", "material_citations",
    ]
    projected = reply["route"]["nodes"]
    assert [row[1] for row in projected] == [[], "prev", "prev", "prev" if linear else ["n1", "n3"]]
    for index, row in enumerate(projected):
        previous = [f"n{index}"] if row[1] == "prev" else row[1]
        assert [row[0], previous, f"n{index + 1}", *row[2:]] == nodes[index]
    if linear:
        assert [dict(zip(assignment["requirement_update_fields"], row, strict=True))
                for row in reply["requirement_updates"]] == updates
    else:
        assert reply["requirement_updates"] == updates
    nodes[-1][2] = "custom"
    reply = {"route": {"nodes": deepcopy(nodes), "node_fields": fields}}
    payload.update(kind="planning", planning_stage={}, required_checks=["prerequisites"])
    header = planning_assignment(payload, reply, {"planning_prompt_layout": REVIEW_ROWS_LAYOUT})
    assert "node_order" not in header["content"] and reply["route"]["nodes"] == nodes


@pytest.mark.parametrize("last", [[], ["n1"]])
def test_packed_review_expands_two_rows_and_keeps_exact_sources_and_versions(last):
    nodes = [
        {"key": "n1", "title": "Read", "objective": "Read text", "estimated_minutes": 15,
         "prerequisite_keys": [], "material_citations": [1, 3]},
        {"key": "n2", "title": "Explain", "objective": "Explain text", "estimated_minutes": 15,
         "prerequisite_keys": last, "material_citations": [1, 3]},
    ]
    technologies = [{"name": "SQL"}, {"name": "Python", "version": "3.12"}]
    reply = {"route": {"nodes": deepcopy(nodes), "curriculum": {
        "technologies": deepcopy(technologies), "texts": [],
    }}}
    manifest = {"planning_prompt_layout": REVIEW_PACKED_LAYOUT}
    payload = {"kind": "planning", "planning_stage": {}, "required_checks": ["prerequisites"]}
    legacy = deepcopy(reply)
    compact_review_window({}, legacy, {"planning_prompt_layout": REVIEW_REFERENCES_LAYOUT})
    assert legacy["route"]["nodes"] == nodes
    compact_review_window(payload, reply, manifest)
    header = planning_assignment(payload, reply, manifest)
    assignment = json.loads(header["content"].removeprefix(REVIEW_ASSIGNMENT))
    packed = reply["route"]
    assert assignment["candidate_curriculum"]["texts"] == []
    assert packed["curriculum"]["technologies"] == technologies
    assert packed["node_defaults"] == {"estimated_minutes": 15, "material_citations": [1, 3]}
    for index, row in enumerate(packed["nodes"]):
        restored = {"key": f"n{index + 1}", "prerequisite_keys": ["n1"] if index else [],
                    **packed["node_defaults"], **dict(zip(assignment["node_fields"], row,
                                                          strict=False))}
        assert restored == nodes[index]


def test_assignment_frame_moves_only_empty_route_lists_to_the_header():
    route = {"assumptions": [], "environment_gaps": ["missing"], "environment_recipes": [],
             "environment_dependencies": [{"name": "example"}], "nodes": []}
    payload = {"kind": "planning", "planning_stage": {"name": "complete_route"},
               "required_checks": ["execution_environment_checks"]}
    candidate = {"route": deepcopy(route)}
    manifest = {"planning_prompt_layout": REVIEW_FRAME_LAYOUT}
    message = planning_assignment(payload, candidate, manifest)
    frame = json.loads(message["content"].removeprefix(REVIEW_ASSIGNMENT))
    assert frame["empty_candidate_route_lists"] == ["assumptions", "environment_recipes"]
    assert "missing" not in message["content"]
    omitted = frame["empty_candidate_route_lists"]
    assert not candidate["route"].keys() & set(omitted)
    assert {**candidate["route"], **{key: [] for key in omitted}} == route


def test_assignment_envelope_keeps_the_initial_source_bound_to_the_actual_message():
    def review(text, *, revision=0):
        turn_id = str(uuid4())
        requirements = {"revision": revision, "learner_stated": {},
                        "learner_messages": [{"turn_id": turn_id, "text": text}]}
        manifest = {"route_discussion": 1, "planning_requested": False,
                    "planning_policy": "model-first.v1", "route_requirements": requirements,
                    "planning_prompt_layout": REVIEW_ENVELOPE_LAYOUT}
        context = {"route_requirements": planning_requirements_view(requirements, text)}
        role = RoleSpec(messages=[
            {"role": "system", "content": "Shared"},
            {"role": "system", "content": "Private author"},
            {"role": "user", "content": text},
            {"role": "user", "content": PLANNING_CONTEXT + json.dumps(context)},
        ])
        split_discussion_observations(role, context, manifest)
        task = {"context_manifest": manifest, "kind": "planning", "candidate_input": role.messages,
                "candidate_call_id": uuid4(), "revision": 1, "output_multiplier": 1, "issues": [],
                "fragments": []}
        task["candidate"] = TeachingDelivery.candidate(task, json.dumps({
            "text": "How long?", "route": None, "ready_for_route": False,
            "requirement_updates": [{"key": "goal", "value": text}],
        }))
        update, = json.loads(task["candidate"])["requirement_updates"]
        assert (update["source_turn_id"], update["source_quote"]) == (turn_id, text)
        messages = TeachingDelivery.review_role(task).messages
        assert messages[-3] == {"role": "user", "content": text}
        assert "route_requirements" not in json.loads(messages[-1]["content"])
        assert (turn_id in role.messages[-1]["content"]) == bool(revision)
        return messages

    first, second = review("Learn lists"), review("Learn tuples")
    assert first[:-3] == second[:-3]
    assert "learner_message_immediately_before_planning_context" in first[-4]["content"]
    assert "candidate_flags" in first[2]["content"]
    assert "learner_messages" not in review("New goal", revision=2)[-4]["content"]


@pytest.mark.parametrize("last", [["n2"], ["n1", "n2"], []])
def test_assignment_envelope_uses_one_header_and_keeps_nondefault_prerequisites(last):
    nodes = [[[], "n1", "A"], [["n1"], "n2", "B"], [last, "n3", "C"]]
    reply = {"route": {"node_fields": ["prerequisite_keys", "key", "title"],
                       "nodes": deepcopy(nodes)}, "ready_for_route": True, "request_plan": False}
    payload = {"kind": "planning", "planning_stage": {}, "required_checks": ["prerequisites"]}
    manifest = {"planning_prompt_layout": REVIEW_ENVELOPE_LAYOUT}
    message = planning_assignment(payload, reply, manifest)
    header = json.loads(message["content"].removeprefix(REVIEW_ASSIGNMENT))
    assert header["candidate_flags"] == {"ready_for_route": True, "request_plan": False}
    assert header["node_fields"] == ["title", "prerequisite_keys"]
    assert "only the preceding" in header["node_order"]
    assert reply["route"]["nodes"] == [["A"], ["B"], ["C"] if last == ["n2"] else ["C", last]]


def test_assignment_layout_accepts_design_project_patch_only_with_an_unambiguous_base():
    route = {**document(), "assumptions": [], "curriculum": {
        "basis": "model_knowledge", "technologies": [{"name": "Python"}], "texts": [],
        "project": {"title": "Organizer", "outcome": "List files.", "conventions": ["UTF-8"]},
    }}
    manifest = {"planning_prompt_layout": ASSIGNMENT_LAYOUT, "route_design": 1,
                "planning_requested": True, "planning_policy": "model-first.v1"}
    task = {"context_manifest": manifest, "issues": [{"code": "revise"}],
            "candidate": json.dumps({"text": "Draft", "route": route})}
    patch = {"project": {"outcome": "Describe file types."}}
    revised = route_candidate(task, json.dumps({"route_patch": patch}))
    assert revised.route.curriculum.project.title == "Organizer"
    assert revised.route.curriculum.project.outcome == "Describe file types."
    assert revised.route.curriculum.project.conventions == ["UTF-8"]
    assert [node.key for node in revised.route.nodes] == [node["key"] for node in route["nodes"]]
    for invalid in ({**patch, "curriculum": {}}, {"project": {}}, {"project": {"unknown": 1}}):
        with pytest.raises(ValueError):
            route_candidate(task, json.dumps({"route_patch": invalid}))
    manifest["planning_prompt_layout"] = ALIGNED_REVIEW_LAYOUT
    with pytest.raises(ValueError):
        route_candidate(task, json.dumps({"route_patch": patch}))


def test_v9_design_patch_converts_milestone_but_rejects_conflicting_fields():
    route = {**document(), "assumptions": [], "curriculum": {
        "basis": "model_knowledge", "technologies": [{"name": "Python"}], "texts": [],
        "project": {"title": "Organizer", "outcome": "List files."},
    }}
    task = {"context_manifest": {
        "planning_prompt_layout": EVIDENCE_WINDOW_LAYOUT, "route_design": 1,
        "planning_requested": True, "planning_policy": "model-first.v1",
    }, "issues": [{"code": "revise"}], "candidate": json.dumps({"text": "Draft", "route": route})}
    node = {"milestone": "Print the paths."}
    patch = {"route_patch": {"nodes": {"organizer": node}}}
    revised = route_candidate(task, json.dumps(patch))
    assert revised.route.nodes[1].project_milestone == node["milestone"]
    node["project_milestone"] = "Move files."
    with pytest.raises(ValueError, match="only project_milestone"):
        route_candidate(task, json.dumps(patch))


def test_v8_single_message_evidence_is_exact_and_does_not_authorize_a_plan():
    turn_id = str(uuid4())
    text = "Only use the supplied book. I have twenty minutes. Cite the chapters."
    requirements = {"learner_messages": [{"turn_id": turn_id, "text": text}], "learner_stated": {}}
    manifest = {
        "route_discussion": 1, "planning_policy": "model-first.v1",
        "planning_prompt_layout": STABLE_CONTEXT_LAYOUT, "route_requirements": requirements,
    }
    task = {"kind": "planning", "context_manifest": manifest, "fragments": []}
    changes = [{"key": "goal", "value": "Use and cite the book"},
               {"key": "availability", "value": "20 minutes"}]
    reply = {"text": "What would you like to learn?", "requirement_updates": changes}

    def candidate(**overrides):
        return json.loads(TeachingDelivery.candidate(task, json.dumps({**reply, **overrides})))

    checked = candidate()
    assert all(item["source_quote"] == text and item["source_turn_id"] == turn_id
               for item in checked["requirement_updates"])
    facts = {item["key"]: item for item in checked["requirement_updates"]}
    view = planning_requirements_view({"learner_stated": facts}, None, shared_quotes=True)
    assert view["learner_stated_defaults"] == {"source_quote": text, "source_turn_id": turn_id}
    wire = {"actual_author_input": []}
    separate_planning_channels(wire, checked, manifest)
    assert wire["verified_quotes"] == {"all_updates_from": "route_requirements.learner_messages[0]"}
    with pytest.raises(ValueError, match="learner quote"):
        candidate(request_plan=True, ready_for_route=True)
    for invalid in ({"source_turn_id": str(uuid4())}, {"source_quote": "Only use…chapters."}):
        with pytest.raises(ValueError):
            candidate(requirement_updates=[{**changes[0], **invalid}])
    requirements["learner_messages"].append({"turn_id": str(uuid4()), "text": "One more thing"})
    with pytest.raises(ValueError, match="source_quote"):
        candidate()
    requirements["learner_messages"] = [{"turn_id": turn_id, "text": "long " * 81}]
    with pytest.raises(ValueError, match="source_quote"):
        candidate()
    requirements["learner_messages"][0]["text"] = text
    manifest["planning_prompt_layout"] = RETRIEVAL_LAYOUT
    with pytest.raises(ValueError, match="source_quote"):
        candidate()


def test_keyed_requirements_preserve_single_source_and_limit_review_corrections():
    text = "只学 A 和 B，按顺序各一节。现在制定路线。"
    turn = str(uuid4())
    manifest = {
        "route_discussion": 1, "planning_policy": "model-first.v1",
        "planning_prompt_layout": KEYED_REQUIREMENTS_LAYOUT, "planning_requested": False,
        "route_requirements": {"learner_messages": [{"turn_id": turn, "text": text}],
                               "learner_stated": {}, "revision": 0},
    }
    task = {"kind": "planning", "context_manifest": manifest, "fragments": [], "issues": [],
            "repair_strategy": "diagnostic", "output_multiplier": 1}
    values = {"goal": "学 A 和 B", "included_scope": "只学 A 和 B"}
    request = {"request_plan": True, "ready_for_route": True, "plan_request_quote": "现在制定路线",
               "requirement_updates": values}
    original = TeachingDelivery.candidate(task, json.dumps(request))
    with pytest.raises(ValueError, match="duplicate"):
        route_candidate(task, '{"requirement_updates":{"goal":"A","goal":"B"}}')
    with pytest.raises(ValueError, match="learner quote"):
        TeachingDelivery.candidate(task, json.dumps({**request, "plan_request_quote": "同意"}))
    role = RoleSpec(policy_version="planner.v1", context_manifest=manifest, messages=[
        {"role": "system", "content": "Shared contract"},
        {"role": "system", "content": "Private planning instructions"},
        {"role": "user", "content": text},
    ])
    task.update(candidate=original, issues=[{
        "code": "missing_grouping",
        "target_ref": "candidate.requirement_updates_by_key.included_scope",
    }])
    repair = json.loads(TeachingDelivery.author_role(role, task).messages[-1]["content"])
    assert repair["previous_candidate"]["requirement_updates"] == values
    assert repair["editable_keys"] == ["included_scope"] and text not in str(repair)
    patch = {"requirement_patch": {"included_scope": "只学 A 和 B，按顺序各一节"}}
    revised = json.loads(TeachingDelivery.candidate(task, json.dumps(patch)))
    assert revised["plan_request_quote"] == request["plan_request_quote"]
    assert revised["requirement_updates"][0] == json.loads(original)["requirement_updates"][0]
    assert revised["requirement_updates"][1] == {
        "key": "included_scope", "value": "只学 A 和 B，按顺序各一节",
        "source_turn_id": turn, "source_quote": text,
    }
    for invalid in ({"requirement_patch": {"goal": "B"}}, {**patch, "request_plan": False},
                    {"requirement_patch": {"included_scope": values["included_scope"]}}):
        with pytest.raises(ValueError):
            TeachingDelivery.candidate(task, json.dumps(invalid))
    manifest["route_requirements"]["learner_messages"].append({"turn_id": str(uuid4()),
                                                               "text": "再加一节。"})
    for invalid in (request, patch):
        with pytest.raises(ValueError):
            TeachingDelivery.candidate(task, json.dumps(invalid))


def test_requirement_revision_uses_prior_findings_without_skipping_independent_checks(
    managed, session,
):
    import httpx

    tutor, settings, conversation = managed
    text = "我有基础，只学比例，每次十五分钟。现在制定路线。"
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text=text, expected_revision=0, discussion=True),
    )
    reviews = []
    authors = []

    def handle(request):
        messages = json.loads(request.content)["messages"]
        if not any(item["content"].startswith(REVIEW_ASSIGNMENT) for item in messages):
            authors.append(messages)
            assert "previously_passed" not in str(messages)
            if len(authors) == 1:
                result = {
                    "request_plan": True, "plan_request_quote": "现在制定路线",
                    "ready_for_route": True,
                    "requirement_updates": {"goal": "只学比例", "availability": "每次五十分钟",
                                            "prior_knowledge": "有基础"},
                }
            else:
                assert authors[0] == messages[:-1]
                result = {"requirement_patch": {"availability": "每次十五分钟"}}
        else:
            review = planning_review(messages)
            result = report(review)
            if not reviews:
                assert "revision_focus" not in review
                check = next(item for item in result["checks"]
                             if item["code"] == "requirement_fidelity")
                check.update(verdict="changes_required", issues=[{
                    "code": "wrong_time",
                    "target_ref": "candidate.requirement_updates_by_key.availability",
                    "evidence_ref": "每次十五分钟", "repair_instruction": "保留原时长。",
                }])
                result["verdict"] = "changes_required"
            else:
                focus = review["revision_focus"]
                assert focus["changed"] == ["requirement_updates.availability"]
                assert focus["recheck"] == ["requirement_fidelity"]
                assert set(focus["previously_passed"]) == (
                    set(review["required_checks"]) - {"requirement_fidelity"}
                )
                assert review["required_checks"] == reviews[0]["required_checks"]
                assert "每次十五分钟" in str(review["candidate"])
                assert "每次五十分钟" not in str(review["candidate"])
            reviews.append(review)
        return httpx.Response(200, json=body(json.dumps(result)))

    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(handle))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "waiting_dependency"
    assert len(authors) == len(reviews) == 2


def test_v8_partial_project_patch_retains_curriculum_and_revalidates():
    route = {**document(), "assumptions": [], "curriculum": {
        "basis": "model_knowledge", "technologies": [{"name": "Python"}], "texts": [],
        "project": {"title": "Organizer", "outcome": "Print paths and totals.",
                    "conventions": ["Keep the source files unchanged."]},
    }}
    task = {"kind": "planning", "context_manifest": {
        "route_discussion": 1, "planning_requested": True, "planning_policy": "model-first.v1",
        "planning_prompt_layout": STABLE_CONTEXT_LAYOUT,
    }, "fragments": [], "issues": [{"code": "revise"}],
        "candidate": json.dumps({"text": "Draft", "route": route})}
    patch = {"route_patch": {
        "curriculum": {"project": {"outcome": "Print paths."}},
        "nodes": {"organizer": {"objective": "Print paths."}},
    }}
    revised = route_candidate(task, json.dumps(patch)).route
    expected = deepcopy(route)
    expected["curriculum"]["project"]["outcome"] = "Print paths."
    expected["nodes"][1]["objective"] = "Print paths."
    assert revised == PlanDocument.model_validate(expected)
    with pytest.raises(ValueError):
        route_candidate(task, '{"route_patch":{"curriculum":{"project":{"title":""}}}}')
    task["context_manifest"]["planning_prompt_layout"] = RETRIEVAL_LAYOUT
    with pytest.raises(ValueError, match="technologies"):
        route_candidate(task, json.dumps(patch))


def test_route_patch_revalidates_the_whole_candidate_and_preserves_other_fields():
    route = document()
    route["assumptions"] = []
    task = {"kind": "planning", "context_manifest": {
        "route_discussion": 1, "planning_requested": True, "planning_policy": "model-first.v1",
        "route_requirements": {"learner_stated": {
            "goal": {"source_turn_id": str(uuid4()), "source_quote": "Process a row"},
        }},
    }, "fragments": [], "issues": [{"code": "revise"}],
        "candidate": json.dumps({"text": "Draft", "route": route})}
    key = route["nodes"][0]["key"]

    def patch(changes):
        return json.loads(TeachingDelivery.candidate(task, json.dumps(
            {"route_patch": {"nodes": {key: changes}}},
        )))

    result = patch({"objective": "Check the first row."})
    assert result["route"]["nodes"][0]["objective"] == "Check the first row."
    assert result["route"]["title"] == route["title"]
    assert result["text"] == "Draft"
    wording = json.loads(TeachingDelivery.candidate(task, json.dumps({
        "text": "Please review the proposed route.", "route_patch": {},
    })))
    assert wording["route"] == RouteDiscussionReply.model_validate_json(
        task["candidate"], strict=True,
    ).route.model_dump(mode="json")
    assert wording["text"] == "Please review the proposed route."
    with pytest.raises(ValueError, match="revised text"):
        route_candidate(task, '{"text":"Draft","route_patch":{}}')
    with pytest.raises(ValueError, match="revised text"):
        route_candidate({**task, "issues": []}, '{"text":"New","route_patch":{}}')
    with pytest.raises(ValueError, match="only the reply text"):
        route_candidate(task, '{"text":"New","route_patch":{},"request_plan":true}')
    with pytest.raises(ValueError):
        patch({"prerequisite_keys": [key]})
    with pytest.raises(ValueError):
        patch({"key": "replacement"})


def test_route_repair_keeps_one_failed_response_after_the_unchanged_evidence_prefix():
    manifest = {"route_discussion": 1, "planning_requested": True}
    role = RoleSpec(
        policy_version="planner.v1", context_manifest=manifest,
        messages=[
            {"role": "system", "content": "Fixed planning contract."},
            {"role": "system", "content": "Exact planning evidence." * 100},
            {"role": "user", "content": "Please create the complete route."},
        ],
    )
    task = {
        "kind": "planning", "context_manifest": manifest, "fragments": [],
        "candidate": "Older rejected route." * 100, "repair_strategy": "diagnostic",
        "output_multiplier": 1,
    }
    missing = json.dumps({"text": "A primary source for TypeScript is missing."})
    malformed = '{"text":"The same source is still missing","route":null'
    baseline = TeachingDelivery.author_role(role, {**task, "issues": []}).messages
    prompts = []
    for raw in (missing, malformed):
        diagnostics = TeachingDelivery.candidate_diagnostics(task, raw)
        repaired = TeachingDelivery.author_role(role, {
            **task, "issues": [{
                "code": "invalid_delivery_candidate", "diagnostics": diagnostics,
                "previous_response": raw,
            }],
        })
        prompts.append(repaired.messages)
        payload = json.loads(repaired.messages[-1]["content"])
        assert repaired.messages[:-1] == baseline
        assert payload["issues"][0]["previous_response"] == raw
        assert "previous_candidate" not in payload
        assert "route=null" in payload["instruction"]
    assert prompts[0][:-1] == prompts[1][:-1]
    missing_issue = TeachingDelivery.candidate_diagnostics(task, missing)[0]
    syntax_issue = TeachingDelivery.candidate_diagnostics(task, malformed)[0]
    assert missing_issue["type"] == "missing_route_or_material_gaps"
    assert syntax_issue["type"] == "json_invalid" and syntax_issue["position"] > 0
    shifted = TeachingDelivery.candidate_diagnostics(task, ' ' * 20 + malformed)
    assert shifted[0]["position"] != syntax_issue["position"]
    assert TeachingDelivery.diagnostic_keys(shifted) == TeachingDelivery.diagnostic_keys(
        [syntax_issue],
    )


def test_route_repair_locates_reply_fields_misplaced_inside_a_large_route():
    task = {"kind": "planning", "fragments": [], "context_manifest": {
        "route_discussion": 1, "planning_requested": True, "planning_policy": "model-first.v1",
        "route_requirements": {"learner_stated": {"goal": {
            "value": "Learn file iteration", "source_turn_id": str(uuid4()),
            "source_quote": "Learn file iteration",
        }}},
    }}
    route = {**document(), "assumptions": []}
    malformed = (
        '{"text":"Draft","route":' + json.dumps(route)[:-1]
        + ',"material_gaps":[],"rag_intent":{"action":"none"}}'
    )
    diagnostics = TeachingDelivery.candidate_diagnostics(task, malformed)
    assert diagnostics[0]["type"] == "json_invalid"
    assert diagnostics[1]["path"] == ["route", "material_gaps"]
    assert "route LAST" in diagnostics[1]["message"]
    with pytest.raises(ValueError):
        TeachingDelivery.candidate(task, malformed)
    corrected = json.dumps({
        "text": "Draft", "material_gaps": [], "rag_intent": {"action": "none"}, "route": route,
    })
    validated = json.loads(TeachingDelivery.candidate(task, corrected))
    assert [node["key"] for node in validated["route"]["nodes"]] == ["paths", "organizer"]
    assert validated["material_gaps"] == []


@pytest.mark.parametrize("repair_succeeds", [True, False])
def test_requested_route_repairs_distinct_errors_and_stops_repeated_syntax_across_restart(
    managed, session, workflow, repair_succeeds,
):
    tutor, settings, conversation = managed
    discuss(
        managed, session, workflow, "学习 Python 文件整理。",
        requirements={"goal": "学习 Python 文件整理"}, ready=True,
    )
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(
            text="请制定完整路线。", expected_revision=0, discussion=True,
            start_plan=True, expected_requirements_revision=1,
        ),
    )
    missing = json.dumps({"text": "The route needs a suitable primary source."})
    malformed = '{"text":"Return a complete route","route":'
    responses = [
        missing, malformed,
        json.dumps({"text": "完整路线。", "route": {**document(), "assumptions": []}})
        if repair_succeeds else ' ' * 40 + malformed,
    ]
    gateway, sent, _ = provider(settings, author=lambda index: responses[index - 1])
    for _ in range(8):
        tutor = TutorWorkflow(tutor.database, settings)
        AgentLoop(tutor, gateway).run(accepted.run_id)
        result = tutor.delivery_task(session.token, accepted.delivery_task_id)
        if result.status in {"accepted", "blocked_protocol"}:
            break
    assert result.status == ("accepted" if repair_succeeds else "blocked_protocol")
    assert len(sent) == (4 if repair_succeeds else 3)
    assert sent[1]["messages"][:-1] == sent[2]["messages"][:-1]
    catalog = sent[0]["messages"][0]["content"].split(PLANNING_FACTS, 1)[1]
    ordered, _ = json.JSONDecoder().raw_decode(catalog)
    assert next(iter(ordered)) == "execution_environments"
    assert next(iter(ordered["execution_environments"])) == "recipes"
    dynamic = planning_context(sent[0]["messages"])
    assert list(dynamic).index("rag_batches") < list(dynamic).index("route_requirements")
    repairs = [json.loads(wire["messages"][-1]["content"]) for wire in sent[1:3]]
    assert repairs[0]["issues"][0]["diagnostics"][0]["type"] == (
        "missing_route_or_material_gaps"
    )
    assert repairs[1]["issues"][0]["diagnostics"][0]["type"] == "json_invalid"
    assert repairs[0]["issues"][0]["previous_response"] == missing
    assert repairs[1]["issues"][0]["previous_response"] == malformed
    assert all("previous_candidate" not in payload for payload in repairs)
    if repair_succeeds:
        assert len(workflow.snapshot(session.token).plans) == 1
    else:
        with tutor.database.transaction(snapshot=True) as connection:
            task = Deliveries(connection).for_run(accepted.run_id)
            assert task["issues"][0]["diagnostics"][0]["type"] == "json_invalid"
        AgentLoop(TutorWorkflow(tutor.database, settings), gateway).run(accepted.run_id)
        assert len(sent) == 3
        assert not workflow.snapshot(session.token).plans


def test_revision_context_keeps_confirmed_evidence_and_marks_only_actual_changes():
    baseline = {"requirements": {"goal": {"value": "Python"}, "availability": {"value": "20m"}}}
    requirements = {"learner_stated": {
        "level": {"value": "intermediate", "source_quote": "I know the basics"},
        "goal": {"value": "Python", "source_turn_id": "later"},
    }, "learner_messages": [{"text": "Change the schedule."}]}
    context = {"route_requirements": deepcopy(requirements), "patch_base_revision": 7}
    revision_context(context, requirements, baseline)
    assert context["changes_from_reviewed_plan"] == {"updated": ["level"], "withdrawn": [
        "availability",
    ]}
    assert context["route_requirements"] == requirements
    assert list(context["route_requirements"]["learner_stated"]) == ["goal", "level"]


def test_route_review_delta_reopens_dependants_and_global_changes():
    nodes = [
        {"key": key, "prerequisite_keys": previous, "estimated_minutes": 15}
        for key, previous in [("first", []), ("second", ["first"]), ("third", ["second"])]
    ]
    baseline = {"route": {"nodes": nodes}, "requirements": {"goal": {"value": "Python"}}}
    route = {"nodes": [nodes[0], {**nodes[1], "estimated_minutes": 30}, nodes[2]]}
    requirements = {"learner_stated": baseline["requirements"]}
    local = route_review_delta(baseline, route, requirements, [])
    assert local["scope"] == "delta"
    assert local["affected_node_keys"] == ["second", "third"]
    assert local["changed_node_fields"] == {"second": ["estimated_minutes"]}
    assert local["previous_total_minutes"] == 45
    timing = route_review_delta(baseline, route, requirements, [
        {"key": "included_scope", "value": "Only change the second node to 30 minutes"},
    ])
    assert timing["reused_node_keys"] == ["first"]
    assert timing["changed_requirements"] == ["included_scope"]
    for revision, updates in (
        (route, [{"key": "goal", "value": "Rust"}]),
        ({**route, "curriculum": {"texts": ["different"]}}, []),
        ({"nodes": nodes[:-1]}, []),
        ({"nodes": list(reversed(nodes))}, []),
    ):
        changed = route_review_delta(baseline, revision, requirements, updates)
        assert changed["scope"] == "full"
        assert not changed["reused_node_keys"]


def test_route_revisions_and_request_mode_keep_original_receipts(managed, session, workflow):
    tutor, _, conversation = managed
    discuss(
        managed, session, workflow, "学习路径处理，已有编程基础。",
        requirements={"goal": "学习路径处理", "prior_knowledge": "已有编程基础"}, ready=True,
    )
    accepted, _, first = discuss(managed, session, workflow, "先给我完整路线。", document())
    _, revision_calls, revised = discuss(
        managed, session, workflow, "加一点难度。", document(title="Revised route"), 1,
    )
    assert revised.plans[0].latest.revision == 2 and revised.plans[0].active is None
    with tutor.database.transaction() as connection:
        key = connection.execute(
            "SELECT idempotency_key FROM tutor.turns WHERE id=%s", (accepted.turn_id,),
        ).fetchone()["idempotency_key"]
        ids = Runs(connection).turn_run_ids(session.actor.id, conversation.id)
        assert ids[accepted.turn_id] == accepted.run_id
        assert Runs(connection).turn_run_ids(uuid4(), conversation.id) == {}
        assert Runs(connection).turn_run_ids(session.actor.id, uuid4()) == {}
        assert Deliveries(connection).accepted_plan_review(
            conversation.id, accepted.turn_id, {},
        ) is None
    with pytest.raises(BusinessError, match="mode changed"):
        tutor.submit_plan(session.token, conversation.id, key,
                          PlanningInput(text="先给我完整路线。", expected_revision=0))
    assert first.plans[0].latest.revision == 1
    reuse = json.loads(revision_calls[1]["messages"][-1]["content"])["plan_review_reuse"]
    assert set(reuse["reused_node_keys"]) == {node["key"] for node in document()["nodes"]}
    assert not reuse["affected_node_keys"]
    assert reuse["accepted_check_id"] and reuse["review_call_id"]
    assert planning_context(revision_calls[0]["messages"])["patch_base_revision"] == 1
    reviewed = json.loads(revision_calls[1]["messages"][-1]["content"])["candidate"]
    assert all(node["unchanged_from_latest"] for node in reviewed["route"]["nodes"])
    assert revised.plans[0].latest.document.nodes == first.plans[0].latest.document.nodes


def test_local_revision_patch_requires_matching_latest_revision():
    baseline = {**document(), "assumptions": []}
    key = baseline["nodes"][1]["key"]
    manifest = {
        "planning_policy": "model-first.v1", "planning_requested": True,
        "accepted_plan_review": {"route": baseline}, "plan_base_revision": 3,
        "patch_base_revision": 3,
    }
    patch = json.dumps({
        "text": "Updated duration.",
        "route_patch": {"nodes": {key: {"estimated_minutes": 37}}},
    })
    reply = route_candidate({"context_manifest": manifest}, patch)
    assert reply.route.nodes[1].estimated_minutes == 37
    assert reply.route.nodes[0].objective == baseline["nodes"][0]["objective"]
    manifest["plan_base_revision"] = 4
    with pytest.raises(ValueError, match="retained draft"):
        route_candidate({"context_manifest": manifest}, patch)


@pytest.mark.parametrize("planning_policy", [None, "model-first.v1"])
def test_discussion_proposals_reuse_plan_source_validation(planning_policy):
    route = document(sources=[{"source_id": str(uuid4()), "revision": 1}])
    route["assumptions"] = []
    task = {"kind": "planning", "context_manifest": {
        "route_discussion": 1, "planning_requested": True,
        "planning_policy": planning_policy,
    }, "fragments": []}
    with pytest.raises(ValueError, match="unsupported source"):
        TeachingDelivery.candidate(task, json.dumps({"text": "A route", "route": route}))


@pytest.mark.parametrize("stage", ["discussion", "plan_request", "material_gap", "complete_route"])
def test_route_review_contract_matches_the_current_stage(stage):
    reply = {"text": "Current-stage reply.", "route": None}
    if stage == "plan_request":
        reply.update(request_plan=True, plan_request_quote="Please create the plan.")
    if stage == "complete_route":
        reply["route"] = {**document(), "assumptions": []}
    task = {
        "kind": "planning", "candidate_call_id": uuid4(), "candidate": json.dumps(reply),
        "candidate_input": [], "issues": [], "output_multiplier": 1,
        "context_manifest": {
            "route_discussion": 1,
            "planning_requested": stage in {"material_gap", "complete_route"},
            "route_requirements": {"learner_stated": {}},
        },
    }
    role = TeachingDelivery.review_role(task)
    payload = json.loads(role.messages[-1]["content"])
    revised = TeachingDelivery.review_role({
        **task, "candidate_call_id": uuid4(),
        "candidate": json.dumps({**reply, "text": "Revised reply."}),
    })
    assert role.messages[-1]["content"].split('"candidate":')[0] == (
        revised.messages[-1]["content"].split('"candidate":')[0]
    )
    assert json.loads(revised.messages[-1]["content"])["candidate"] != payload["candidate"]
    assert payload["planning_stage"]["name"] == stage
    assert payload["planning_stage"]["route_required"] == (stage == "complete_route")
    if stage == "complete_route":
        assert {"goal_coverage", "prerequisites", "source_grounding"} <= set(
            payload["required_checks"],
        )
        assert "environment_recipes" in payload["execution_environment_checks"]
    else:
        assert not {"goal_coverage", "prerequisites", "source_grounding"} & set(
            payload["required_checks"],
        )
        assert "full-route coverage checks" in payload["route_requirement_checks"]
        if stage == "plan_request":
            assert "request_authorization" in payload["required_checks"]
            assert "route=null is REQUIRED" in payload["planning_stage"]["instruction"]


@pytest.mark.parametrize("discussion", [False, True])
@pytest.mark.parametrize("gaps", [[], ["A native build is not supported."]])
def test_route_review_preserves_environment_defaults_and_declared_gaps(discussion, gaps):
    route = PlanDocument.model_validate({
        **document(), "environment_recipes": ["typescript-standard.v1"],
        "environment_dependencies": [{
            "language": "typescript", "title": "Vue reading list", "build": "vite",
            "dependencies": [
                {"name": "vite", "version": "5.4.11"},
                {"name": "vue", "version": "3.5.13"},
                {"name": "@vitejs/plugin-vue", "version": "5.2.1"},
            ],
        }],
        "environment_gaps": gaps,
    })
    candidate = (
        RouteDiscussionReply(text="A route draft.", route=route).model_dump_json()
        if discussion else route.model_dump_json()
    )
    task = {
        "kind": "planning", "candidate_call_id": uuid4(), "candidate": candidate,
        "candidate_input": [], "issues": [], "output_multiplier": 1,
        "context_manifest": {"route_discussion": 1} if discussion else {},
    }
    normalized = json.loads(candidate)
    original_route = normalized["route"] if discussion else normalized
    assert ("environment_gaps" in original_route) == bool(gaps)

    role = TeachingDelivery.review_role(task)
    payload = json.loads(role.messages[-1]["content"])
    reviewed = json.loads(payload["candidate"])
    reviewed_route = reviewed["route"] if discussion else reviewed

    assert reviewed_route["environment_gaps"] == gaps
    assert reviewed_route["environment_recipes"] == original_route["environment_recipes"]
    assert reviewed_route["environment_dependencies"] == original_route["environment_dependencies"]
    assert PlanDocument.model_validate(reviewed_route) == route
    assert task["candidate"] == candidate
    assert "execution_environment_checks" in payload["required_checks"]


def test_material_wait_does_not_block_clarification_and_resumes_the_original_route_task(
    managed, session, workflow, monkeypatch,
):
    tutor, settings, conversation = managed
    ready = False

    def materials(*args, **kwargs):
        if not ready:
            raise BusinessError("material_pending", "official_material_preparation_pending")
        return None

    monkeypatch.setattr(
        "leornian.bootstrap.teaching_context.consumer_material_required_in", lambda *_: True,
    )
    monkeypatch.setattr(
        "leornian.bootstrap.material_consumers.consumer_material_required_in", lambda *_: True,
    )
    monkeypatch.setattr(
        "leornian.bootstrap.planning_materials.PlanningMaterials.ready_in", materials,
    )
    _, sent, first = discuss(
        managed, session, workflow, "I want to learn Python.",
        requirements={"goal": "Learn Python"}, ready=True,
        rag={"action": "prepare", "goal": "Python beginner file tools", "topics": ["file paths"],
             "reason": "Prepare a first useful learning-direction batch."},
    )
    assert len(sent) == 2 and not first.plans
    discussion = json.loads(sent[1]["messages"][-1]["content"])
    assert discussion["learner_reply"] == "请补充每周可学习的时间。"
    assert discussion["internal_retrieval"]["rag_intent"]["action"] == "prepare"
    assert "rag_intent" not in discussion["candidate"]
    assert "material_preparation" not in planning_context(sent[0]["messages"])
    assert "batches" not in planning_context(sent[0]["messages"])["rag_batches"]

    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text="Beginner, five hours a week. Please draft the complete route.",
                      expected_revision=0, discussion=True, start_plan=True,
                      expected_requirements_revision=1),
    )
    gateway, calls, _ = provider(settings, author=json.dumps({
        "text": "The route draft is ready; check the required dependency compatibility.",
        "route": {**document(), "assumptions": []}, "ready_for_route": True,
        "material_gaps": ["Confirm compatibility of the explicitly required dependency."],
    }))
    waiting = drain(tutor, settings, accepted, gateway, session.token)
    assert waiting.status == "waiting_dependency" and len(calls) == 2
    review_payload = planning_review(calls[-1]["messages"])
    assert review_payload["planning_stage"]["name"] == "material_gap"
    assert review_payload["learner_reply"] is None
    assert "text" not in review_payload["candidate"]
    assert review_payload["internal_retrieval"]["material_gaps"] == [
        "Confirm compatibility of the explicitly required dependency.",
    ]
    with tutor.database.transaction() as connection:
        task = Deliveries(connection).for_run(accepted.run_id)
        draft = task["context_manifest"]["planning_route_draft"]
        demand = MaterialIntake(connection).demand(
            session.actor, task["context_manifest"]["material_demand"]["id"],
        )
        assert demand.goal_text == "confirm compatibility of the explicitly required dependency."
        assert [node["key"] for node in draft["nodes"]] == ["paths", "organizer"]
    assert tutor.resume_delivery(session.token, accepted.delivery_task_id).status == (
        "waiting_dependency"
    )
    pending = workflow.snapshot(session.token)
    assert len(calls) == 2 and not pending.plans
    assert pending.turns[0].turns[-1].assistant_text is None
    assert pending.turns[0].turns[-1].stage_replies == []
    assert any(
        step.title == "等待RAG解析" and step.status == "waiting"
        and step.material_demand_id == demand.id
        for step in pending.turns[0].turns[-1].thinking_steps
    )
    original = pending.turns[0].turns[-1]
    recorded = next(
        step for step in original.thinking_steps if step.tool_name == "material_preparation"
    )
    legacy = recorded.model_copy(update={"material_demand_id": None})
    with tutor.database.transaction(snapshot=True) as connection:
        events = Events(connection)
        linked = events.attach_reply_thinking(session.actor.id, original, None, [legacy])
        assert linked.thinking_steps[0].material_demand_id == demand.id
        changed = original.model_copy(update={"material_demand_id": uuid4()})
        unlinked = events.attach_reply_thinking(session.actor.id, changed, None, [legacy])
        assert unlinked.thinking_steps[0].material_demand_id is None

    ready = True
    tutor.resume_delivery(session.token, accepted.delivery_task_id)
    gateway, resumed, _ = provider(settings, author=json.dumps({
        "text": "Here is the complete route.", "route": {**document(), "assumptions": []},
    }))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert "material_preparation" not in planning_context(resumed[0]["messages"])
    assert planning_context(resumed[0]["messages"])["route_draft"] == draft
    final = workflow.snapshot(session.token)
    assert len(final.turns[0].turns) == 2
    assert final.turns[0].turns[-1].id == accepted.turn_id
    assert final.turns[0].turns[-1].stage_replies == []
    assert final.plans[0].active is None


def planning_context(messages):
    observations = {}
    for message in messages:
        if message["content"].startswith(PLANNING_OBSERVATIONS):
            observations.update(json.loads(message["content"].removeprefix(PLANNING_OBSERVATIONS)))
    context = json.loads(next(
        message["content"].removeprefix(PLANNING_CONTEXT)
        for message in messages if message["content"].startswith(PLANNING_CONTEXT)
    ))
    return {**observations, **context}


@pytest.mark.parametrize("newer_request", [False, True])
def test_ready_materials_automatically_resume_a_diagnosed_original_route_without_new_messages(
    managed, session, workflow, monkeypatch, newer_request,
):
    tutor, settings, conversation = managed
    ready = False

    def materials(*_args, **_kwargs):
        if not ready:
            raise BusinessError("material_pending", "approved_source_required")

    monkeypatch.setattr(
        "leornian.bootstrap.teaching_context.consumer_material_required_in", lambda *_: True,
    )
    monkeypatch.setattr(
        "leornian.bootstrap.material_consumers.consumer_material_required_in", lambda *_: True,
    )
    monkeypatch.setattr(
        "leornian.bootstrap.planning_materials.PlanningMaterials.ready_in", materials,
    )
    monkeypatch.setattr(
        "leornian.bootstrap.planning_materials.PlanningMaterials.blockage_in",
        lambda *_: None if ready else SimpleNamespace(
            status="waiting_config", reason_code="approved_source_required",
        ),
    )
    discuss(
        managed, session, workflow, "学习 Java 后端开发，每周十小时。",
        requirements={"goal": "Java 后端开发"}, ready=True,
        rag={"action": "prepare", "goal": "Java backend", "topics": ["Maven", "Spring Boot"],
             "reason": "The learner requested this direction."},
    )
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text="请制定完整路线。", expected_revision=0, discussion=True,
                      start_plan=True, expected_requirements_revision=1),
    )
    gateway, initial_calls, _ = provider(settings, author=json.dumps({
        "text": "Check the learner-required framework compatibility.",
        "route": {**document(), "assumptions": []},
        "material_gaps": ["Confirm compatibility of the learner-required framework."],
    }))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "waiting_input"
    assert len(initial_calls) == 2
    blocked = tutor.turn_history(session.token, conversation.id)[0]
    assert blocked.planning_state.material_blocked and blocked.completed_at
    with tutor.database.transaction() as connection:
        task = Deliveries(connection).for_run(accepted.run_id)
        assert task["context_manifest"]["awaiting_route_materials"]
        assert task["context_manifest"]["material_demand"]["id"] == str(blocked.material_demand_id)
    ready = True
    if newer_request:
        tutor.submit_plan(
            session.token, conversation.id, str(uuid4()),
            PlanningInput(text="先调整一下项目目标。", expected_revision=0, discussion=True),
        )
        with tutor.database.transaction() as connection:
            Deliveries(connection).material_ready(blocked.material_demand_id)
            assert Deliveries(connection).for_run(accepted.run_id)["status"] == "waiting_input"
        with pytest.raises(BusinessError, match="更新的路线请求"):
            tutor.resume_delivery(session.token, accepted.delivery_task_id)
        return
    with tutor.database.transaction() as connection:
        Deliveries(connection).material_ready(blocked.material_demand_id)
        assert Deliveries(connection).for_run(accepted.run_id)["status"] == "waiting_dependency"
    assert tutor.reconcile_deliveries(planning_run_id=accepted.run_id) == 1
    gateway, resumed_calls, _ = provider(settings, author=json.dumps({
        "text": "完整路线已经整理完成。", "route": {**document(), "assumptions": []},
    }))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    final = workflow.snapshot(session.token)
    turns = next(page.turns for page in final.turns if page.conversation_id == conversation.id)
    assert len(turns) == 2 and turns[-1].id == accepted.turn_id
    assert not turns[-1].planning_state.material_blocked
    assert len(resumed_calls) == 2 and final.plans[0].active is None
    with pytest.raises(BusinessError, match="已经交付"):
        tutor.resume_delivery(session.token, accepted.delivery_task_id)


@pytest.mark.parametrize("window", [False, True])
def test_requirements_survive_history_trimming_and_explicit_changes(
    managed, session, workflow, window,
):
    tutor, settings, conversation = managed
    settings = replace(settings, planning_evidence_window=window)
    tutor = TutorWorkflow(tutor.database, settings)
    managed = tutor, settings, conversation
    first, initial, _ = discuss(
        managed, session, workflow, "零基础，每天只能学习十五分钟。",
        requirements={"availability": "每天十五分钟", "prior_knowledge": "零基础"},
    )
    second, sent, _ = discuss(
        managed, session, workflow, "现在改为每天三十分钟。",
        requirements={"availability": "每天三十分钟"},
    )
    author = sent[0]["messages"]
    for prior, current in zip(initial, sent, strict=True):
        assert prior["messages"][:2] == current["messages"][:2]
        offset = 2 if window else 1
        assert current["messages"][offset]["content"].startswith(PLANNING_OBSERVATIONS)
        assert current["messages"][offset + 1]["content"] == "零基础，每天只能学习十五分钟。"
        assert current["messages"][offset + 2]["role"] == "assistant"
        context_index = next(index for index, message in enumerate(current["messages"])
                             if message["content"].startswith(PLANNING_CONTEXT))
        assert current["messages"][context_index - 1]["content"] == "现在改为每天三十分钟。"
    context = planning_context(author)
    assert context["route_requirements"]["learner_messages"] == [{
        "turn_id": str(second.turn_id), "text_from": "preceding_learner_message",
    }]
    assert context["route_requirements"]["learner_stated_defaults"] == {
        "source_turn_id": str(first.turn_id),
        "source_quote": "零基础，每天只能学习十五分钟。",
    }
    old_facts = context["route_requirements"]["learner_stated"]
    assert old_facts["availability"]["value"] == "每天十五分钟"
    assert planning_context(sent[1]["messages"])["route_requirements"] == (
        context["route_requirements"]
    )
    rules = review_rules(sent[1]["messages"])
    if window:
        assert "merged requirements" in rules["route_requirement_checks"]
    else:
        assert "merged constraints" in rules["review_focus"]

    third = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text="我们继续讨论内容范围。", expected_revision=0, discussion=True),
    )
    role = tutor.context(tutor.claim(third.run_id))
    assert role.context_manifest["planning_prompt_layout"] == (
        EVIDENCE_WINDOW_LAYOUT if window else SESSION_PREFIX_LAYOUT
    )
    facts = planning_context(role.messages)["route_requirements"]["learner_stated"]
    assert facts["availability"]["value"] == "每天三十分钟"
    assert facts["availability"]["source_turn_id"] == str(second.turn_id)
    assert facts["prior_knowledge"]["source_turn_id"] == str(first.turn_id)
    request = {"messages": role.messages}
    fitted = fit_optional_history(
        request, role.optional_history, {"input_limit": estimate_tokens(request)},
    )
    assert fitted["messages"] == role.messages
    assert fitted["messages"][-2]["content"] == "我们继续讨论内容范围。"
    assert planning_context(fitted["messages"])["route_requirements"]["learner_stated"] == facts


def test_mandatory_source_is_checked_with_plan_request_before_drafting(
    managed, session, workflow, monkeypatch,
):
    tutor, settings, conversation = managed
    text = "Please create a route using only chapters one and two of my manual."
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text=text, expected_revision=0, discussion=True),
    )
    monkeypatch.setattr(
        "leornian.bootstrap.material_consumers.consumer_material_required_in", lambda *_: True,
    )

    def pending(*_args):
        raise BusinessError("material_pending", "planning_material_batch_pending")

    monkeypatch.setattr(PlanningMaterials, "ready_in", pending)
    gap = "Please provide the titles and cited learning objectives of manual chapters one and two."
    gateway, sent, _ = provider(settings, author=json.dumps({
        "ready_for_route": True,
        "request_plan": True, "plan_request_quote": "Please create a route",
        "requirement_updates": [{"key": "goal", "value": text, "source_quote": text}],
        "material_gaps": [gap],
    }))
    result = drain(tutor, settings, accepted, gateway, session.token)
    assert result.status == "waiting_dependency"
    assert len(sent) == 2
    author = role_rules(sent[0]["messages"])
    assert "For request_plan=true omit text" in author
    assert "Briefly state what you will check" not in author
    review = planning_review(sent[1]["messages"])
    assert review["learner_reply"] is None
    assert review["internal_retrieval"] == {"material_gaps": [gap]}
    assert review["verified_quotes"] == {"goal": text}
    assert "source_quote" not in review["candidate"]["requirement_updates"][0]
    assert "material_gaps" not in review["candidate"]
    assert "text" not in review["candidate"]
    assert "learner_reply is the chat message" in role_rules(sent[1]["messages"])
    assert "pending or rejected proposal" in role_rules(sent[1]["messages"])
    assert "internal_retrieval is private" in role_rules(sent[1]["messages"])
    assert {"request_authorization", "material_gap_scope"} <= set(review["required_checks"])
    assert [entry["key"] for entry in review["candidate"]["requirement_updates"]] == ["goal"]
    instruction = review_rules(sent[1]["messages"])["stage_instruction"]
    assert "SAME task, without another learner turn" in instruction
    assert "Never ask for nodes or an outline" in instruction
    assert "mandatory source text" in instruction
    assert "readiness and no missing learner information" in sent[1]["messages"][0]["content"]
    assert "Reject invented mandatory subtopics" in instruction
    reply = review["candidate"]
    assert reply["requirement_updates"][0]["source_turn_id"] == str(accepted.turn_id)
    assert not reply["route"]
    assert not workflow.snapshot(session.token).plans
    turn = tutor.turn_history(session.token, conversation.id)[0]
    assert turn.assistant_text is None and turn.stage_replies == []
    assert turn.planning_state.material_gaps == [gap]


def test_requirement_updates_need_frozen_learner_evidence():
    turn_id = str(uuid4())
    task = {"kind": "planning", "fragments": [], "context_manifest": {
        "route_discussion": 1,
        "route_requirements": {"revision": 0, "learner_stated": {},
                               "learner_messages": [{"turn_id": turn_id, "text": "每天十五分钟"}]},
    }}
    change = {"key": "availability", "value": "每天十五分钟",
              "source_turn_id": str(uuid4()), "source_quote": "每天十五分钟"}
    reply = {"text": "请补充学习基础。", "requirement_updates": [change]}
    with pytest.raises(ValueError, match="exact supplied learner"):
        TeachingDelivery.candidate(task, json.dumps(reply))
    change.update(source_turn_id=turn_id, source_quote="每天三十分钟")
    with pytest.raises(ValueError, match="exact supplied learner"):
        TeachingDelivery.candidate(task, json.dumps(reply))
    task["context_manifest"]["planning_policy"] = "model-first.v1"
    task["context_manifest"]["route_requirements"]["learner_messages"].append(
        {"turn_id": str(uuid4()), "text": "每天十五分钟"},
    )
    del change["source_turn_id"]
    change["source_quote"] = "每天十五分钟"
    with pytest.raises(ValueError, match="source_turn_id"):
        TeachingDelivery.candidate(task, json.dumps(reply))


def test_plan_button_requires_checked_information_and_a_quoted_message_can_start(
    managed, session, workflow,
):
    tutor, settings, conversation = managed
    settings = replace(settings, planning_evidence_window=True)
    tutor = TutorWorkflow(tutor.database, settings)
    managed = tutor, settings, conversation
    with pytest.raises(BusinessError, match="补齐"):
        tutor.submit_plan(
            session.token, conversation.id, str(uuid4()),
            PlanningInput(
                text="制定计划", expected_revision=0, discussion=True, start_plan=True,
                expected_requirements_revision=1,
            ),
        )
    _, _, snapshot = discuss(
        managed, session, workflow, "I know basic syntax and want to learn file iteration.",
        requirements={"goal": "Learn file iteration", "prior_knowledge": "Know basic syntax"},
        rag={
            "action": "prepare", "goal": "Learn file iteration; library choice pending.",
            "topics": ["File iteration", "Iterating over files"], "reason": "Initial discovery.",
        },
        ready=True,
    )
    assert snapshot.turns[0].turns[-1].planning_state.information_complete
    original = snapshot.runs[-1].id
    assert tutor.get(session.token, original).status == "succeeded"
    discuss(
        managed, session, workflow, "Use pathlib for this project.",
        requirements={"included_scope": "Use pathlib for this project"}, ready=True,
    )
    text = "No other requirements. Please create the plan."
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text=text, expected_revision=0, discussion=True),
    )
    gateway, calls, _ = provider(settings, author=json.dumps({
        "text": "Preparing your requested plan.", "ready_for_route": True,
        "request_plan": True, "plan_request_quote": text,
    }))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "waiting_dependency"
    waiting = workflow.snapshot(session.token).turns[0].turns[-1]
    assert waiting.planning_requested and waiting.assistant_text is None
    assert not waiting.stage_replies and len(calls) == 2
    assert waiting.planning_state.material_topics == []
    with tutor.database.transaction(snapshot=True) as connection:
        demand = PlanningMaterials.for_turn_in(connection, session.actor, conversation, waiting)
    assert demand.preparation == "initial"
    assert waiting.planning_state.material_goal == (
        "Learning goal: Learn file iteration\nIncluded scope: Use pathlib for this project"
    )
    assert "Current planning_requested=false: route MUST be null" in (
        role_rules(calls[0]["messages"])
    )
    tutor.resume_delivery(session.token, accepted.delivery_task_id)
    gateway, followup_calls, _ = provider(settings, author=json.dumps({
        "text": "Your plan.", "route": {**document(), "assumptions": []},
    }))
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert "Current planning_requested=true: use route_patch" in (
        role_rules(followup_calls[0]["messages"])
    )
    reviewed = planning_context(followup_calls[0]["messages"])["route_requirements"]
    assert reviewed["reviewed_revision"] == waiting.planning_state.requirements_revision
    assert reviewed == planning_context(followup_calls[1]["messages"])["route_requirements"]
    assert "route_requirements" not in json.loads(followup_calls[1]["messages"][-1]["content"])


def test_rejected_candidate_does_not_publish_requirements(managed, session):
    tutor, settings, conversation = managed
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text="每天十五分钟。", expected_revision=0, discussion=True),
    )
    revisions = []

    def author(_):
        with tutor.database.transaction() as connection:
            saved = RouteRequirements(connection).get(conversation.id)
            revisions.append(saved["revision"] if saved else 0)
        return json.dumps({
            "text": "请补充基础。" if len(revisions) == 1 else "先确认一下目前的学习基础。",
            "requirement_updates": [{
                "key": "availability", "value": "每天十五分钟",
                "source_turn_id": str(accepted.turn_id), "source_quote": "每天十五分钟",
            }],
        })

    gateway, _, _ = provider(settings, author=author, reject=1)
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert revisions == [0, 0]
    with tutor.database.transaction() as connection:
        saved = RouteRequirements(connection).get(conversation.id)
    assert saved["revision"] == 1
    assert saved["learner_stated"]["availability"]["value"] == "每天十五分钟"


def test_checked_material_intents_reuse_the_same_scope_and_only_add_new_topics(
    managed, session, workflow,
):
    tutor, _, conversation = managed
    intent = {"action": "prepare", "goal": "Relational querying", "topics": ["Filtering"],
              "reason": "The learner has supplied a useful direction."}
    first, _, _ = discuss(
        managed, session, workflow, "I want to learn relational querying.", rag=intent,
    )
    with tutor.database.transaction() as connection:
        earlier = PgTutorStore(connection).get_turn(conversation.id, first.turn_id)
        legacy = prepare_consumer_in(
            connection, session.actor, conversation, earlier, "planning", earlier.context_focus,
        )
    repeated, _, _ = discuss(
        managed, session, workflow, "I want to learn relational querying.",
        rag={**intent, "goal": " relational   querying "},
    )
    extra, _, _ = discuss(
        managed, session, workflow, "Add indexes.",
        rag={**intent, "action": "supplement", "topics": ["Indexes"]},
    )
    with tutor.database.transaction() as connection:
        store = PgTutorStore(connection)
        one = store.get_turn(conversation.id, first.turn_id)
        two = store.get_turn(conversation.id, repeated.turn_id)
        three = store.get_turn(conversation.id, extra.turn_id)
        batches = MaterialIntake(connection).planning_batches(session.actor, conversation.goal_id)
        assert MaterialIntake(connection).demand(session.actor, legacy.id).status == "cancelled"
        assert MaterialIntake(connection).demand(
            session.actor, one.material_demand_id,
        ).status == "cancelled"
    assert one.material_demand_id == two.material_demand_id
    assert three.material_demand_id != one.material_demand_id
    assert [batch.preparation for batch in batches] == ["incremental"]
    assert batches[0].goal_text == "relational querying\nindexes"
    assert three.planning_state.material_goal == one.planning_state.material_goal
    assert three.planning_state.material_topics == ["Filtering", "Indexes"]
    returned, _, _ = discuss(
        managed, session, workflow, "Return to filtering.", rag=intent,
    )
    with tutor.database.transaction() as connection:
        latest = PgTutorStore(connection).get_turn(conversation.id, returned.turn_id)
        assert latest.material_demand_id != one.material_demand_id
        assert MaterialIntake(connection).demand(
            session.actor, one.material_demand_id,
        ).status == "cancelled"
        assert [item.id for item in MaterialIntake(connection).planning_batches(
            session.actor, conversation.goal_id,
        )] == [latest.material_demand_id]


def test_exhausted_material_reply_uses_real_search_receipts_and_needs_no_learner_repair(
    managed, session, monkeypatch,
):
    tutor, _settings, conversation = managed
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text="Please make the route.", expected_revision=0, discussion=True),
    )
    monkeypatch.setattr(
        PlanningMaterials, "blockage_in",
        staticmethod(lambda *_: SimpleNamespace(
            status="waiting_dependency", reason_code="material_discovery_exhausted",
        )),
    )
    monkeypatch.setattr(
        MaterialSources, "discovery",
        lambda *_args, **_kwargs: SimpleNamespace(
            id=uuid4(),
            missing_facets=["Plan the requested learning direction", "Version compatibility"],
        ),
    )
    with tutor.database.transaction() as connection:
        demand = MaterialIntake(connection).ensure_consumer_demand(
            session.actor, f"planning-batch:{uuid4()}",
            MaterialDemandInput(
                goal_id=conversation.goal_id, purpose="planning", scope_mode="teaching_goal",
                goal_text="Plan the requested learning direction",
            ),
        )
        PgTutorStore(connection).bind_material_demand(accepted.turn_id, demand.id)
        run = connection.execute(
            "SELECT * FROM runtime.runs WHERE id=%s", (accepted.run_id,),
        ).fetchone()
        task = Deliveries(connection).for_run(accepted.run_id)
        assert tutor._planning_wait(connection, session.actor, run, task, demand)
    reply = tutor.turn_history(session.token, conversation.id)[0].assistant_text
    assert "本轮没有已完成的联网补搜回执" in reply
    assert "Version compatibility" in reply and "Plan the requested learning direction" not in reply
    assert "已尝试目录候选、公开替代来源和定向补搜" not in reply
    summary = tutor.delivery_task(session.token, accepted.delivery_task_id)
    assert summary.reason_code == "material_discovery_exhausted"
    assert not summary.required_input and not summary.can_resume


def test_legacy_swallowed_reply_is_recovered_for_review_without_replaying_the_author(
    managed, session, workflow, monkeypatch,
):
    tutor, settings, conversation = managed

    def waiting(*_args, **_kwargs):
        raise BusinessError("material_pending", "official_material_preparation_pending")

    monkeypatch.setattr(
        "leornian.bootstrap.teaching_context.consumer_material_required_in", lambda *_: True,
    )
    monkeypatch.setattr(
        "leornian.bootstrap.material_consumers.consumer_material_required_in", lambda *_: True,
    )
    monkeypatch.setattr("leornian.bootstrap.teaching_context.ensure_consumer_material_in", waiting)
    monkeypatch.setattr(
        "leornian.bootstrap.material_consumers.ensure_consumer_material_in", waiting,
    )
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(
            text="Learn relational querying. Please draft the route.",
            expected_revision=0, discussion=True,
        ),
    )
    with tutor.database.transaction() as connection:
        turn = PgTutorStore(connection).get_turn(conversation.id, accepted.turn_id)
        prepare_consumer_in(
            connection, session.actor, conversation, turn, "planning", turn.context_focus,
            session_digest=Identity.digest(session.token),
        )
    lease = tutor.claim(accepted.run_id)
    role = tutor.context(lease)
    gateway, sent, _ = provider(settings, author=lambda _: pytest.fail("Author was replayed"))
    policy = gateway.policy(role)
    request = gateway.request(role.messages, require_tool=False, allowed_tools=(), policy=policy)
    prepared = tutor.prepare(lease, gateway.endpoint, request, policy, role.context_manifest)
    assert tutor.dispatch(lease, prepared.id)
    text = "The requirements are clear. I am preparing the agreed references."
    tutor.record(prepared.id, Receipt(body=json.dumps(body(json.dumps({
        "text": text, "route": None, "ready_for_route": True,
        "requirement_updates": [{
            "key": "goal", "value": "Learn relational querying",
            "source_turn_id": str(accepted.turn_id),
            "source_quote": "Learn relational querying",
        }],
    }))), http_status=200))
    with tutor.database.transaction() as connection:
        runs = Runs(connection)
        row = runs.lock(accepted.run_id)
        runs.applied(prepared.id)
        Deliveries(connection).await_route_materials(accepted.delivery_task_id)
        runs.messages(accepted.run_id, [])
        tutor._finish(connection, row, "failed", "material_pending")
    assert tutor.resume_delivery(session.token, accepted.delivery_task_id).status == "checking"
    assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
    assert len(sent) == 1 and "Independently review" in role_rules(sent[0]["messages"])
    turn = workflow.snapshot(session.token).turns[0].turns[-1]
    assert turn.assistant_text == text and not turn.stage_replies
    tutor.reconcile_deliveries()
    assert len(sent) == 1 and tutor.get(session.token, accepted.run_id).status == "succeeded"
