import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from test_debug_context import author_context, confirmation, preference
from test_dynamic_plans import document, run
from test_dynamic_plans import setup_planner as setup_planner
from test_dynamic_plans import submit as request_plan
from test_node_teaching_pacing import node_scene as node_scene
from test_teaching_delivery import drain, provider
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.agent_runtime.contracts import TurnAccepted
from leornian.agent_runtime.loop import AgentLoop
from leornian.modules.tutor.debug_help import debugging_default, learner_debugging_default
from leornian.modules.tutor.deliveries import Deliveries
from leornian.modules.tutor.interaction_contracts import ObservedScopeChoice, PacedLearningReply


def observed(reason, *, offer=None, limit=None, uncertain=False):
    return {"reason": reason, "offer_quote": offer, "limit_quote": limit, "uncertain": uncertain}


def reply(text, mode=None, source=None, quote=None, *, next_step="wait_for_reply", **extra):
    return {"text": text, "interaction": {"type": "none"},
            "pacing": {"next_step": next_step, "resume_at": ""},
            **({"debug_help": {"mode": mode, "source": source, "quote": quote, **extra}}
               if mode else {})}


def test_requests_exceptions_and_corrections_reach_the_next_author_and_reviewer(
    node_scene, session, database, workflow, setup_planner,
):
    client, root, _, conversation, tutor, settings = node_scene
    turns = f"/v1/conversations/{conversation.id}/turns"
    previous_conversation = None

    def teach(
        text, answer, mode, source, *, quote=None, change=None,
        expected_default=None, observation=None, saved=None, replay=False,
        applicability=None,
    ):
        nonlocal previous_conversation
        state = client.get(root).json()
        data = {"text": text, "node_pacing": True, "focus": state["focus"],
                "teaching_session_revision": state["revision"]}
        headers = {"Idempotency-Key": str(uuid4())}
        request = client.post(turns, headers=headers, json=data)
        assert request.status_code == 202, request.text
        accepted = TurnAccepted(**request.json())
        relation = "continue" if previous_conversation == conversation.id else "new"
        evidence = preference(
            change["mode"] if change else mode, text,
            applicability="explicit_future" if change else applicability,
        ) if change or applicability else None
        scope = {"surface": "conversation", "debug_help": {
            "fallback": "example" if mode != "example" else "hint",
        }, "debug_default_change": change, "observation": observation,
            "debug_context": {"relation": relation, "quote": text},
            "preference_evidence": evidence}
        if quote:
            scope["help_request"] = {
                "mode": mode, "quote": quote,
            }
        gateway, sent, _ = provider(
            settings, json.dumps({"text": answer}), scope=scope,
            admission=confirmation(relation, text, preference=evidence),
        )
        assert drain(tutor, settings, accepted, gateway, session.token).status == "accepted"
        previous_conversation = conversation.id
        assert len(sent) == 4
        if replay:
            assert client.post(turns, headers=headers, json=data).json() == request.json()
        planning = json.loads(sent[0]["messages"][-1]["content"])["turn"]
        initial = author_context(sent)
        checked = json.loads(sent[-1]["messages"][-1]["content"])
        assert "debugging_default" not in planning
        assert "learner_messages" not in planning["history"]
        assert "delivered_here" not in planning["history"]
        assert "preceding_reply" in planning
        assert "debugging_default" not in initial
        assert "debugging_default" not in checked["turn_evidence"]
        assert checked["turn_evidence"]["learner_messages"] == [text]
        assert "optional_debug_memory" not in checked
        assert "observation" not in checked["turn_evidence"]["turn_scope"]
        assert json.loads(checked["candidate"])["text"] == answer
        effective = checked["turn_evidence"]["turn_scope"]["debug_help"]
        assert (effective["mode"], effective["source"]) == (mode, source)
        history = tutor.turn_history(session.token, conversation.id)
        assert next(t for t in history if t.id == accepted.turn_id).assistant_text == answer
        with database.transaction(snapshot=True) as connection:
            task = Deliveries(connection).for_run(accepted.run_id)
            default = task["context_manifest"].get("debugging_default")
            receipt = task["context_manifest"]["debug_observation"]
            assert receipt["reason"]
            if observation:
                assert receipt["reason"] == observation["reason"]
            if receipt.get("preceding_reply_id"):
                assert receipt["preceding_reply_id"] == planning["preceding_reply"]["turn_id"]
            assert (
                {k: default[k] for k in ("mode", "basis")} if default else None
            ) == expected_default
            turn = connection.execute(
                "SELECT debug_help_choice FROM tutor.turns WHERE id=%s", (accepted.turn_id,),
            ).fetchone()
        actual = turn["debug_help_choice"]
        if actual:
            assert actual["admission_version"] == 1 and actual["admission_call_id"]
            actual = {k: v for k, v in actual.items() if not k.startswith("admission_")}
        assert actual == saved

    def observe(mode, quote):
        return {"source": "request", "mode": mode, "quote": quote}

    hint = {"basis": "inferred", "mode": "hint"}
    demo = {"basis": "stated", "mode": "example"}
    clue = "只给个方向"
    first = observe("hint", clue)
    teach("调试时我都想自己找改法。这里调不通，" + clue,
          "看看传入的是数还是文字。", "hint", "request", quote=clue,
          observation=observed("学员说明调试时一贯想自己找改法。"), saved=first, replay=True,
          applicability="recurring_scope")
    # Ineligible evidence does not change the reply or write a preference.
    teach("这个报错也只给个方向", "看看变量名。", "hint", "request", quote=clue,
          observation=observed("无法判断是否回应了邀请。", uncertain=True))
    first_conversation = conversation.id
    planner, _, conversation = setup_planner
    assert conversation.id != first_conversation
    route = request_plan(setup_planner, session)
    run(setup_planner, route.run_id, document())
    plan = next(p for p in workflow.snapshot(session.token).plans
                if p.goal_id == conversation.goal_id)
    planner.confirm_plan(session.token, plan.id, 1)
    root = f"/v2/conversations/{conversation.id}/teaching-session"
    turns = f"/v1/conversations/{conversation.id}/turns"
    assert client.post(root + "/actions", json={
        "action": "open", "expected_session_revision": 0, "client_action_id": str(uuid4()),
        "focus": {"kind": "node", "plan_id": str(plan.id), "expected_plan_revision": 1,
                  "node_key": plan.latest.document.nodes[0].key},
    }).status_code == 200
    new_clue = "别告诉我改法，指一下看哪里"
    second = observe("hint", new_clue)
    teach("调试时我都想自己找改法。名字这里又报错了。" + new_clue,
          "对照声明和使用的名字。", "hint", "request",
          quote=new_clue, observation=observed("学员再次说明调试时的通用帮法。"), saved=second,
          applicability="recurring_scope")
    teach("这句为什么调不通？", "对照两处大小写。", "hint", "default", expected_default=hint)
    once = "这次直接演示"
    teach(once, "例如 `name = 'Ada'` 后写 `print(name)`。", "example", "request",
          quote=once, observation=observed("明确说这次。", limit="这次"),
          applicability="current_only")
    teach("另一个也报错了，帮我看看。", "把两处变量名并排核对。", "hint", "default",
          expected_default=hint)
    wait = "这次让我自己试"
    teach(wait, "好，我等你。", "wait", "request", quote=wait,
          applicability="current_only")
    assert client.get(root).json()["node_window"]["next_step"] == "wait_for_reply"
    new_default = "以后调试先演示一遍"
    standing = {"mode": "example", "quote": new_default}
    teach(wait + "，" + new_default, "好，这次你自己试。", "wait", "request",
          quote=wait, change=standing,
          saved={**standing, "source": "standing"})
    teach("这一行又报错了", "例如先写 `n = 1` 再写 `print(n)`。", "example", "default",
          expected_default=demo)
    other = workflow.create_session("Another learner")
    with database.transaction(snapshot=True) as connection:
        at = datetime.now(UTC)
        assert learner_debugging_default(connection, session.actor, at)["mode"] == "example"
        assert learner_debugging_default(connection, other.actor, at) is None
    reset = "以后别固定一种调试方式"
    clear = {"mode": "clear", "quote": reset}
    teach(reset, "好，以后按当时的问题来。", "wait", "situation",
          change=clear, saved={**clear, "source": "standing"})
    with database.transaction(snapshot=True) as connection:
        assert learner_debugging_default(connection, session.actor, datetime.now(UTC)) is None
        sources = connection.execute(
            "SELECT debug_help_choice FROM tutor.turns WHERE conversation_id IN (%s,%s) "
            "AND debug_help_choice IS NOT NULL ORDER BY created_at",
            (first_conversation, conversation.id),
        ).fetchall()
    choices = [
        {k: v for k, v in r["debug_help_choice"].items() if not k.startswith("admission_")}
        for r in sources
    ]
    assert choices == [first, second, {**standing, "source": "standing"},
                       {**clear, "source": "standing"}]


def test_counterexample_expiration_and_cross_conversation_scope():
    now = datetime.now(UTC)

    def event(days, conversation, mode, scope="request"):
        return {"id": str(uuid4()), "conversation_id": conversation, "node_key": "intro",
                "mode": mode, "scope": scope, "created_at": now - timedelta(days=days)}

    first, repeated = event(25, "first", "hint"), event(2, "second", "hint")
    assert debugging_default([repeated, first], now)["basis"] == "inferred"
    contrary = event(1, "third", "example")
    assert debugging_default([contrary, repeated], now) is None
    original = debugging_default([repeated, first], now)
    assert debugging_default([contrary, repeated, first], now) == original
    another = event(0, "fourth", "example")
    revised = debugging_default([another, contrary, repeated, first], now)
    assert revised["mode"] == "example"
    assert revised["turn_ids"] == [str(another["id"]), str(contrary["id"])]
    assert debugging_default([{**repeated, "conversation_id": "first", "node_key": "loops"},
                              first], now)["mode"] == "hint"
    assert debugging_default([repeated, first], now + timedelta(days=6)) is None
    standing = event(300, "old", "wait", "standing")
    assert debugging_default([repeated, first, standing], now)["mode"] == "wait"


@pytest.mark.parametrize(("previous", "obs", "kind"), [
    ({"text": "要先看示例还是要方向？", "complete": True},
     observed("回答了上一条的选项。", offer="要先看示例还是要方向"), "offered"),
    ({"text": "看看这个错误。", "complete": True},
     observed("回答了选项。", offer="要示例还是方向"), "uncertain"),
    ({"text": "看看这个", "complete": False}, observed("可能是主动提出。"), "uncertain"),
    ({"complete": True}, observed("只限这次。", limit="今天"), "uncertain"),
])
def test_attribution_needs_the_visible_offer_and_current_time_expression(previous, obs, kind):
    messages = ["只给个方向"]
    choice = ObservedScopeChoice.model_validate({
        "debug_help": {"fallback": "example", "request": {"mode": "hint", "quote": messages[0]}},
        "observation": obs,
    })
    scope, proposal = choice.resolve(messages=messages, debugging_default=None,
                                     anchor_available=False, surfaces=["conversation", "quiet"])
    receipt, counted = choice.record_observation(scope, proposal, previous, messages)
    assert counted is None and receipt["kind"] == kind and receipt["reason"] == obs["reason"]
    assert scope.debug_help.mode == "hint"


def test_invalid_preference_write_does_not_stall_current_help(node_scene, session):
    client, root, focus, conversation, tutor, settings = node_scene
    accepted = client.post(f"/v1/conversations/{conversation.id}/turns",
                           headers={"Idempotency-Key": str(uuid4())}, json={
                               "text": "说一下往哪里排查，我自己改", "node_pacing": True,
                               "focus": focus, "teaching_session_revision": 1,
                           })
    work = TurnAccepted(**accepted.json())
    text = "先对照声明和使用的变量名。"
    gateway, sent, _ = provider(settings, json.dumps({"text": text}), scope={
        "surface": "conversation",
        "debug_help": {"fallback": "example", "request": {
            "mode": "hint", "quote": "说一下往哪里排查",
        }},
        "debug_default_change": {"mode": "example", "quote": "以后直接演示"},
    })
    assert drain(tutor, settings, work, gateway, session.token).status == "accepted"
    assert len(sent) == 4
    with tutor.database.transaction(snapshot=True) as connection:
        state = connection.execute(
            "SELECT assistant_text,debug_help_choice FROM tutor.turns WHERE id=%s", (work.turn_id,),
        ).fetchone()
    assert state == {"assistant_text": text, "debug_help_choice": None}


def test_timer_cannot_set_a_debugging_preference(node_scene, session):
    client, root, focus, _, tutor, settings = node_scene
    accepted = client.post(root + "/continue", json={
        "focus": focus, "expected_session_revision": 1, "after_turn_id": None,
    })
    work = TurnAccepted(**accepted.json())
    candidate = reply("看这个例子。", "example", "situation", next_step="can_continue",
                      set_default={"mode": "example", "quote": "以后直接演示"})
    gateway, _, _ = provider(
        settings, json.dumps(candidate),
        scope={"surface": "conversation", "debug_help": candidate["debug_help"]},
    )
    AgentLoop(tutor, gateway).run(work.run_id)
    delivery = tutor.delivery_task(session.token, work.delivery_task_id)
    assert delivery.status == "repairing"
    with tutor.database.transaction(snapshot=True) as connection:
        assert Deliveries(connection).for_run(work.run_id)["issues"][0]["code"] == (
            "invalid_debug_help_source"
        )
        state = connection.execute(
            "SELECT assistant_text,debug_help_choice FROM tutor.turns WHERE id=%s", (work.turn_id,),
        ).fetchone()
    assert state == {"assistant_text": None, "debug_help_choice": None}


@pytest.mark.parametrize("mode", ["wait", "hint"])
def test_learner_keeps_the_floor(mode):
    with pytest.raises(ValidationError):
        PacedLearningReply.model_validate(reply("我说完后继续。", mode, "once", "让我试",
                                               next_step="can_continue"))
