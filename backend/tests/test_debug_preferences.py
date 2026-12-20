from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from leornian.modules.tutor.debug_help import (
    debugging_default,
    debugging_preferences,
    select_debugging_default,
)

NOW = datetime(2026, 12, 1, tzinfo=UTC)
BOUNDS = {"id": str(uuid4()), "text": "遇到这种越界"}
VALUE_USE = {"id": str(uuid4()), "text": "取到值后再运算的问题"}


def choice(days, node, mode, *, condition=None, scope="request", conversation="course"):
    return {
        "id": str(uuid4()), "conversation_id": conversation, "node_key": node,
        "created_at": NOW - timedelta(days=days), "mode": mode, "scope": scope,
        **({"condition": condition} if condition else {}),
    }


def inferred(*events, condition=None):
    return {
        "mode": events[0]["mode"], "basis": "inferred",
        "turn_ids": [event["id"] for event in events],
        **({"condition_id": condition["id"]} if condition else {}),
    }


def stated(event):
    return {
        "mode": event["mode"], "basis": "stated", "turn_ids": [event["id"]],
        **({"condition_id": event["condition"]["id"]} if event.get("condition") else {}),
    }


def test_conditions_learn_separately_without_creating_a_global_default():
    old_bounds = choice(4, "lists", "hint", condition=BOUNDS)
    old_values = choice(3, "dictionary", "example", condition=VALUE_USE)
    new_bounds = choice(2, "strings", "hint", condition=BOUNDS)
    new_values = choice(1, "functions", "example", condition=VALUE_USE)
    preferences = debugging_preferences(
        [new_values, new_bounds, old_values, old_bounds], NOW,
    )

    assert preferences["default"] is None
    assert select_debugging_default(preferences, BOUNDS["id"]) == inferred(
        new_bounds, old_bounds, condition=BOUNDS,
    )
    assert select_debugging_default(preferences, VALUE_USE["id"]) == inferred(
        new_values, old_values, condition=VALUE_USE,
    )


def test_pending_condition_remains_available_and_uses_global_fallback():
    first = choice(4, "lists", "hint")
    second = choice(3, "strings", "hint")
    scoped = choice(1, "dictionary", "example", condition=VALUE_USE)
    preferences = debugging_preferences([scoped, second, first], NOW)

    assert preferences["default"] == inferred(second, first)
    assert preferences["conditions"] == [{
        **VALUE_USE, "default": inferred(second, first),
    }]
    with pytest.raises(ValueError, match="Unknown debugging preference condition"):
        select_debugging_default(preferences, BOUNDS["id"])


@pytest.mark.parametrize("newer_is_global", [False, True])
def test_latest_applicable_standing_setting_wins(newer_is_global):
    global_ = choice(
        1 if newer_is_global else 2, "general", "hint", scope="standing",
    )
    scoped = choice(
        2 if newer_is_global else 1, "dictionary", "example",
        scope="standing", condition=VALUE_USE,
    )
    events = [global_, scoped] if newer_is_global else [scoped, global_]
    preferences = debugging_preferences(events, NOW)

    assert preferences["default"] == stated(global_)
    assert select_debugging_default(preferences, VALUE_USE["id"]) == stated(
        global_ if newer_is_global else scoped,
    )


def test_standing_setting_beats_more_recent_inferred_choices():
    global_ = choice(50, "general", "wait", scope="standing")
    first = choice(2, "lists", "hint", condition=BOUNDS)
    second = choice(1, "strings", "hint", condition=BOUNDS)
    assert debugging_default([second, first, global_], NOW, BOUNDS["id"]) == stated(global_)

    scoped = choice(50, "lists", "hint", scope="standing", condition=BOUNDS)
    first = choice(2, "dictionary", "example")
    second = choice(1, "functions", "example")
    assert debugging_default([second, first, scoped], NOW, BOUNDS["id"]) == stated(scoped)


def test_condition_clear_removes_only_its_evidence_and_falls_back_to_global():
    global_ = choice(5, "general", "wait", scope="standing")
    old = choice(4, "lists", "hint", scope="standing", condition=BOUNDS)
    other = choice(3, "dictionary", "example", scope="standing", condition=VALUE_USE)
    reset = choice(2, "strings", "clear", scope="standing", condition=BOUNDS)
    recent = choice(1, "tuples", "hint", condition=BOUNDS)
    preferences = debugging_preferences([recent, reset, other, old, global_], NOW)

    assert preferences["default"] == stated(global_)
    assert select_debugging_default(preferences, BOUNDS["id"]) == stated(global_)
    assert select_debugging_default(preferences, VALUE_USE["id"]) == stated(other)


def test_global_clear_cuts_off_all_prior_condition_and_global_evidence():
    old = choice(5, "lists", "hint", condition=BOUNDS)
    other = choice(4, "dictionary", "example", scope="standing", condition=VALUE_USE)
    global_ = choice(3, "general", "wait", scope="standing")
    reset = choice(2, "general", "clear", scope="standing")
    recent = choice(1, "strings", "hint", condition=BOUNDS)
    preferences = debugging_preferences([recent, reset, global_, other, old], NOW)

    assert preferences == {
        "default": None, "conditions": [{**BOUNDS, "default": None}],
    }


def test_scoped_habit_needs_distinct_contexts_and_expires_with_its_evidence():
    first = choice(25, "lists", "hint", condition=BOUNDS)
    repeated = choice(2, "lists", "hint", condition=BOUNDS)
    preferences = debugging_preferences([repeated, first], NOW)
    assert select_debugging_default(preferences, BOUNDS["id"]) is None

    second = choice(2, "lists", "hint", condition=BOUNDS, conversation="another-course")
    assert debugging_default([second, first], NOW, BOUNDS["id"]) == inferred(
        second, first, condition=BOUNDS,
    )
    expired = debugging_preferences([second, first], NOW + timedelta(days=6))
    assert select_debugging_default(expired, BOUNDS["id"]) is None


def test_scoped_habit_survives_one_opposite_choice_and_changes_after_two():
    first = choice(5, "lists", "hint", condition=BOUNDS)
    second = choice(4, "strings", "hint", condition=BOUNDS)
    temporary = choice(3, "tuples", "example", condition=BOUNDS, scope="once")
    contrary = choice(2, "arrays", "example", condition=BOUNDS)
    history = [contrary, temporary, second, first]
    assert debugging_default(history, NOW, BOUNDS["id"]) == inferred(
        second, first, condition=BOUNDS,
    )

    another = choice(1, "vectors", "example", condition=BOUNDS)
    assert debugging_default([another, *history], NOW, BOUNDS["id"]) == inferred(
        another, contrary, condition=BOUNDS,
    )


def test_unscoped_choices_preserve_the_existing_default_contract():
    first = choice(2, "lists", "hint")
    second = choice(1, "strings", "hint")
    assert debugging_preferences([second, first], NOW) == {
        "default": inferred(second, first), "conditions": [],
    }
