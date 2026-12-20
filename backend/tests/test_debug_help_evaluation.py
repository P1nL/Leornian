import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from evaluations.debug_help import Dataset, local_prediction, measure

FIXTURE = Path(__file__).parents[1] / "evaluations/debug_help_fixture.json"


def test_comparison_uses_one_prefix_excludes_target_lesson_and_tallies_unwanted_help():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    rows = data["learners"][0]["history"]
    rows.extend([{**rows[0], "id": "later-acceptance", "available_at": "2026-11-20T09:01:00Z"},
                 {**rows[0], "id": "same-node", "node_key": "functions",
                  "conversation_id": "course-b", "created_at": "2026-11-03T08:00:00Z",
                  "available_at": "2026-11-03T08:01:00Z", "scope": "once"}])
    dataset = Dataset.model_validate(data)
    assert measure(dataset)["hindsight"] == "not_run"
    banks, recalled, removed = {}, [], []

    def handle(request):
        path = request.url.path.split("/")
        bank = path[4]
        if request.method == "PUT":
            assert bank not in banks
            banks[bank] = []
        elif request.method == "DELETE":
            removed.append(bank)
        elif path[-1] == "memories":
            items = json.loads(request.content)["items"]
            banks[bank] = [item["document_id"] for item in items]
            return httpx.Response(200, json={"success": True, "bank_id": bank,
                                             "items_count": len(items), "async": False})
        elif path[-1] == "reflect":
            query = json.loads(request.content)["query"]
            assert dataset.learners[0].probes[len(recalled)].expressed_quote not in query
            recalled.append(banks[bank])
            return httpx.Response(200, json={"structured_output": {"mode": "abstain"}})
        return httpx.Response(200, json={})

    with httpx.Client(base_url="http://localhost:8888", transport=httpx.MockTransport(handle)) as c:
        scores = measure(dataset, lambda rows, **kwargs: local_prediction(c, rows, **kwargs))
    assert scores["native"] == {"eligible": 4, "matched": 2, "repeat_matched": 2,
                                "wrong_help": 1, "missed_help": 1, "abstained": 1}
    assert scores["hindsight"]["abstained"] == 4  # Stub transport, not a Hindsight result.
    assert scores["per_learner"]["fixture-a"] == {
        "repeat_matched_delta": -2, "wrong_help_delta": -1,
    }
    assert recalled[0] == ["t1"] and recalled[1] == ["t1", "t2"]
    assert all("later-acceptance" not in ids for ids in recalled)
    assert sorted(removed) == sorted(banks) and len(banks) == 4


def test_anonymous_export_still_needs_comparison_permission_and_a_future_label():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    with pytest.raises(ValidationError, match="permission"):
        Dataset.model_validate({**data, "origin": "approved_learner_export"})
    case = data["learners"][0]["probes"][0]
    case["expressed_at"] = case["decision_at"]
    with pytest.raises(ValidationError, match="later learner"):
        Dataset.model_validate(data)
