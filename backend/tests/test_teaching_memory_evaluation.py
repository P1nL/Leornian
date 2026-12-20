import json
from pathlib import Path

from evaluations.teaching_memory import Dataset, blind, compare, history_at

FIXTURE = Path(__file__).parents[1] / "evaluations/teaching_memory_fixture.json"


def test_historical_prefix_withholds_the_target_lesson_and_late_evidence():
    group = Dataset.model_validate_json(FIXTURE.read_bytes()).learners[1]
    probe = group.probes[0]
    first = group.history[0]
    same_lesson = first.model_copy(update={"lesson": probe.lesson, "id": "in-target-lesson"})
    unavailable = first.model_copy(update={"available_at": probe.decision_at, "id": "too-late"})
    observed = history_at([unavailable, same_lesson, *reversed(group.history)], probe)
    assert [json.loads(line)["id"] for line in observed.splitlines()] == ["d1", "d2"]
    assert probe.later_choice.learner_words not in observed


def test_failed_snapshot_is_not_retried_or_scored_as_an_empty_profile():
    dataset = Dataset.model_validate_json(FIXTURE.read_bytes())
    dataset = dataset.model_copy(update={"learners": [dataset.learners[0]]})
    attempts = []

    def summarize(history):
        attempts.append(history)
        raise RuntimeError("Operation remains pending")

    rows = compare(dataset, summarize, lambda _probe, _memory: {"text": "Tutor reply"})
    assert len(attempts) == 1
    assert len(rows) == 3
    assert all("pending" in row["memory"]["error"] for row in rows)
    assert all("hindsight" not in row["answers"] for row in rows)
    assert list(blind(rows)) == []


def test_blinded_cases_show_actual_replies_and_no_memory_source():
    dataset = Dataset.model_validate_json(FIXTURE.read_bytes())
    dataset = dataset.model_copy(update={"learners": [dataset.learners[0]]})
    rows = compare(
        dataset, lambda _: "stored summary", lambda _, memory: {
            "text": "先查下标范围。" if memory == "stored summary" else "看看循环会到哪里。",
        },
    )
    cases = list(blind(rows))
    assert len(cases) == len(rows)
    for (case, key), row in zip(cases, rows, strict=True):
        assert set(case) == {"case", "request", "situation", "later_choice", "later_expression",
                             "A", "B"}
        assert case["later_expression"] == row["later_expression"]
        assert all(case[label] == row["answers"][arm]["text"] for label, arm in key.items())
