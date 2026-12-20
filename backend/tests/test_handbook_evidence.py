import json
from uuid import UUID, uuid4

from test_dynamic_plans import setup_planner as setup_planner
from test_node_teaching_pacing import deliver, window
from test_node_teaching_pacing import node_scene as node_scene
from test_teaching_memory import memory_setup as memory_setup
from test_teaching_memory import save_turn
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.bootstrap.handbook_evidence import teaching_evidence
from leornian.modules.knowledge.application import Knowledge


def test_handbook_reads_only_published_owned_current_node_sources(memory_setup, workflow):
    state = memory_setup
    turn = save_turn(state, text="能只列出目录吗？", reply="请比较文件和目录。" * 60)
    pending = save_turn(state, complete=False)
    other = workflow.create_session("Unrelated learner").actor
    with state.database.transaction() as connection:
        def read(actor=state.actor, **changes):
            fields = {
                "plan_id": state.plan.id, "revision": 1, "node_key": "paths",
                "kind": "teaching", "ref": turn,
            }
            return teaching_evidence(connection, actor, **{**fields, **changes})

        evidence = read()
        assert evidence["learner"] == "能只列出目录吗？"
        assert len(evidence["teaching"]) == 240 and len(evidence["detail"]) <= 120
        assert json.loads(json.dumps(evidence)) == evidence
        assert read(other) is None
        assert read(ref=pending) is None
        assert read(kind="feedback") is None
        assert read(kind="finish") is None
        assert read(node_key="organizer") is None
        assert read(revision=2) is None
        assert read(plan_id=uuid4()) is None
        Knowledge(connection).revoke(state.actor, state.sources[0].id, 1)
        assert read() is None


def test_feedback_corrections_and_finish_observe_committed_action_once(
    node_scene, session, database,
):
    client, root, focus, *_ = node_scene
    opening = client.post(root + "/continue", json=window(1, focus)).json()
    deliver(node_scene, session, opening, "问候语用引号标出。", "wrap_up")
    turn = opening["turn_id"]
    for value in ("unsure", "unsure", "helped"):
        result = client.put("/v1/teaching-feedback", json={"turn_id": turn, "value": value})
        assert result.json() == {"turn_id": turn, "value": value}
    action = {
        "action": "finish_node", "focus": focus, "after_turn_id": turn,
        "client_action_id": str(uuid4()), "expected_session_revision": 1,
    }
    for _ in range(2):
        assert client.post(root + "/actions", json=action).status_code == 200
    with database.transaction() as connection:
        rows = connection.execute(
            "SELECT kind,ref,superseded FROM tutor.handbook_signals "
            "WHERE actor_id=%s AND plan_id=%s AND node_key=%s AND kind IN ('feedback','finish') "
            "ORDER BY observed_at",
            (session.actor.id, focus["plan_id"], focus["node_key"]),
        ).fetchall()
        assert [(row["kind"], str(row["ref"]), row["superseded"]) for row in rows] == [
            ("feedback", turn, True), ("feedback", turn, False),
            ("finish", action["client_action_id"], False),
        ]
        for row in rows[1:]:
            source = teaching_evidence(
                connection, session.actor, plan_id=UUID(focus["plan_id"]), revision=1,
                node_key=focus["node_key"], kind=row["kind"], ref=row["ref"],
            )
            assert source["turn_id"] == turn and not source["learner"]
            assert source["teaching"] == "问候语用引号标出。"
            assert source["feedback"] == ("helped" if row["kind"] == "feedback" else None)
