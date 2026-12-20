import json
from copy import deepcopy

import pytest
from test_teaching_delivery import course_data_message, course_payload

from leornian.agent_runtime.context_compaction import CONTEXT_PREFIX, encode
from leornian.agent_runtime.course_prompt import PublishedHistoryPrefix
from leornian.modules.learning.evidence import project_evidence

REMOVE = object()
COUNTS = (
    "evidence_count", "passed_count", "failed_count", "error_count",
    "assisted_count", "independent_pass_count",
)


def unobserved_assessment(order=("concept", "execution", "transfer")):
    dimensions = {
        dimension["dimension"]: dimension
        for dimension in project_evidence([]).model_dump(mode="json")["dimensions"]
    }
    return {"dimensions": [dimensions[name] for name in order],
            "total_receipts": 0, "recent_receipts": []}


def assessment_wire(assessment, phase="author", prefix=None):
    facts = {"history": {"conversation_history": []},
             "observations": {"assessment": assessment, "unresolved": []}}
    data = facts if phase == "author" else {
        "kind": "teaching", "turn_evidence": facts, "candidate": "current draft",
        "candidate_call_id": "current",
    }
    request = {"messages": [
        {"role": "system", "content": "Current role policy"},
        {"role": "user", "content": (CONTEXT_PREFIX if phase == "author" else "") + encode(data)},
    ]}
    original = deepcopy(request)
    wire = (prefix or PublishedHistoryPrefix(None))(request)
    assert request == original
    payload = json.loads(course_data_message(wire)["content"].removeprefix(CONTEXT_PREFIX))
    emitted = payload if phase == "author" else payload["turn_evidence"]
    return wire, data, emitted["observations"]["assessment"]


@pytest.mark.parametrize("phase", ["author", "review"])
def test_exact_unobserved_assessment_preserves_dimension_order_and_restores_full_contract(phase):
    order = ("transfer", "concept", "execution")
    wire, original, assessment = assessment_wire(unobserved_assessment(order), phase)
    assert assessment == {"unobserved_dimensions": list(order)}
    assert course_payload(wire) == original


@pytest.mark.parametrize(("path", "replacement"), [
    *[pytest.param(("dimensions", 0, name), 1, id=f"nonzero-{name}") for name in COUNTS],
    pytest.param(("total_receipts",), 1, id="nonzero-total"),
    pytest.param(("total_receipts",), False, id="boolean-total"),
    pytest.param(("total_receipts",), 0.0, id="float-total"),
    pytest.param(("dimensions", 0, "evidence_count"), False, id="boolean-count"),
    pytest.param(("dimensions", 0, "evidence_count"), 0.0, id="float-count"),
    pytest.param(("dimensions", 0, "status"), "practicing", id="observed-status"),
    pytest.param(("dimensions", 0, "status"), "unknown", id="unknown-status"),
    pytest.param(("dimensions", 0, "latest_receipt"), "receipt", id="latest-receipt"),
    pytest.param(("dimensions", 0, "latest_at"), "2026-12-12T00:00:00Z", id="latest-time"),
    pytest.param(("recent_receipts",), [{"source_receipt": "receipt"}], id="recent-receipt"),
    pytest.param(("projector_version",), "future", id="extra-assessment-field"),
    pytest.param(("recent_receipts",), REMOVE, id="missing-assessment-field"),
    pytest.param(("dimensions", 0, "future"), False, id="extra-dimension-field"),
    pytest.param(("dimensions", 0, "latest_receipt"), REMOVE, id="missing-dimension-field"),
    pytest.param(("dimensions", 0, "dimension"), "unknown", id="unknown-dimension"),
    pytest.param(("dimensions", 1, "dimension"), "concept", id="duplicate-dimension"),
    pytest.param(("dimensions",), unobserved_assessment()["dimensions"][:2],
                 id="partially-visible-dimensions"),
    pytest.param(("dimensions",), [], id="empty-dimensions"),
    pytest.param(("dimensions",), {}, id="non-list-dimensions"),
    pytest.param(("dimensions", 0), [], id="non-object-dimension"),
])
def test_assessment_outside_exact_empty_contract_is_emitted_in_full(path, replacement):
    assessment = unobserved_assessment()
    target = assessment
    for key in path[:-1]:
        target = target[key]
    if replacement is REMOVE:
        target.pop(path[-1])
    else:
        target[path[-1]] = replacement
    wire, original, emitted = assessment_wire(assessment)
    assert emitted == assessment
    assert course_payload(wire) == original


@pytest.mark.parametrize("assessment", [None, {}, [], {"score": 59}])
def test_old_or_unstructured_assessment_is_emitted_in_full(assessment):
    wire, original, emitted = assessment_wire(assessment)
    assert emitted == assessment
    assert course_payload(wire) == original


def test_each_call_uses_its_current_authorized_assessment():
    prefix = PublishedHistoryPrefix(None)
    _, _, first = assessment_wire(unobserved_assessment(), prefix=prefix)
    assert first == {"unobserved_dimensions": ["concept", "execution", "transfer"]}
    current = unobserved_assessment()
    current["dimensions"][1].update(
        status="practicing", evidence_count=1, assisted_count=1,
        latest_receipt="current-receipt", latest_at="2026-12-12T00:00:00Z",
    )
    current.update(total_receipts=1, recent_receipts=[{"source_receipt": "current-receipt"}])
    wire, original, emitted = assessment_wire(current, phase="review", prefix=prefix)
    assert emitted == current
    assert course_payload(wire) == original
