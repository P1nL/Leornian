from typing import Literal

from leornian.shared_kernel.contracts import Contract

Feature = Literal["hints", "demonstrations", "practice", "examples"]
ACTIONS = {
    "hints": {"learning_hints.v1"},
    "demonstrations": {"learning_demo_events.v1"},
    "practice": {"learning_practice.v2", "learning_responses.v1"},
    "examples": {"learning_example_runs.v1", "learning_example_runs.v2"},
}


class FeatureSetting(Contract):
    enabled: bool


class CourseCapabilities:
    def __init__(self, db):
        self.db = db

    def current(self, actor):
        off = {
            r["feature"]
            for r in self.db.execute(
                "SELECT feature FROM tutor.disabled_course_features WHERE actor_id=%s", (actor.id,)
            )
        }
        return {key: key not in off for key in ACTIONS}

    def change(self, actor, key, data):
        if data.enabled:
            self.db.execute(
                "DELETE FROM tutor.disabled_course_features WHERE actor_id=%s AND feature=%s",
                (actor.id, key),
            )
        else:
            self.db.execute(
                "INSERT INTO tutor.disabled_course_features(actor_id,feature) "
                "VALUES(%s,%s) ON CONFLICT DO NOTHING",
                (actor.id, key),
            )
        return self.current(actor)

    def for_turn(self, actor, turn_id, data, *, created, source=None):
        if created and not source:
            off = [k for k, enabled in self.current(actor).items() if not enabled]
        else:
            off = self.db.execute(
                "SELECT disabled_course_features FROM tutor.turns WHERE id=%s", (source or turn_id,)
            ).fetchone()["disabled_course_features"]
        if not off:
            return data, off
        if created:
            self.db.execute(
                "UPDATE tutor.turns SET disabled_course_features=%s WHERE id=%s", (off, turn_id)
            )
        excluded = set().union(*(ACTIONS[key] for key in off))
        offered = data.presentation_capabilities
        enabled = [a for a in offered.actions if a not in excluded]
        return data.model_copy(
            update={"presentation_capabilities": offered.model_copy(update={"actions": enabled})}
        ), off
