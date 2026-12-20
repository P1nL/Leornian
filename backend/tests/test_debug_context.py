import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from test_node_teaching_pacing import node_scene as node_scene
from test_node_turn_delivery import say
from test_teaching_delivery import course_data_message, course_payload, drain, provider
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.bootstrap.node_turn_context import CONTEXT_PREFIX, preceding_debug_reply
from leornian.modules.tutor.debug_help import learner_debugging_preferences
from leornian.modules.tutor.deliveries import Deliveries
from leornian.modules.tutor.interaction_contracts import ContextualScopeChoice

FOLLOWUPS = [
    (
        "hint",
        "`code = 'E7'; print(code[2])` 报 IndexError，我卡在这里了，能帮我看看吗？",
        "这类越界问题，指出先核对哪一处就够了，剩下我想自己排。",
        "指出先核对哪一处就够了，剩下我想自己排",
        "这类越界问题",
        "先核对字符串实际有哪些下标。",
    ),
    (
        "example",
        "我在核对 `fees = {'A': '3'}; total = fees['A'] + 2`，"
        "字典有这个键，最后仍然报错。问题可能出在哪里？",
        "这种把取值和后续运算连起来的问题，给我一段前后能对照的小示例，我好核对每一步。",
        "给我一段前后能对照的小示例，我好核对每一步",
        "这种把取值和后续运算连起来的问题",
        "```python\nfees = {'A': '3'}\nraw = fees['A']\ntotal = int(raw) + 2\n```",
    ),
]


def decision(relation, *, surface="conversation", fallback=None, request=None,
             condition_id=None, quote=None, standing=None, observed=True, preference=None):
    return {
        "surface": surface,
        "debug_context": {"relation": relation, **({"quote": quote} if quote else {})},
        "debug_help": {"fallback": fallback} if fallback else None,
        "help_request": request,
        "matched_condition_id": str(condition_id) if condition_id else None,
        "debug_default_change": standing,
        **({"preference_evidence": preference} if preference else {}),
        "observation": {
            "offer_quote": None, "limit_quote": None, "uncertain": False,
            "reason": "学员自行指定帮法，未限定一次性时效。" if request
            else "学员未指定当轮帮法。",
        } if observed else None,
    }


def parsed(data):
    return ContextualScopeChoice.model_validate_json(json.dumps(data), strict=True)


def resolved(choice, messages):
    return choice.resolve(
        messages=messages, debugging_default=None, anchor_available=False,
        surfaces=["conversation", "quiet", "activity"],
    )


@pytest.mark.parametrize(("mode", "probe", "text", "quote", "condition", "answer"), FOLLOWUPS)
def test_context_recovers_followup_request_even_when_surface_has_no_debug_help(
    mode, probe, text, quote, condition, answer,
):
    previous = {
        "debug_help": {"mode": "hint"}, "text": "先看这一行取出的值。",
        "complete": True, "turn_id": str(uuid4()),
    }
    choice = parsed(decision(
        "continue", surface="activity",
        request={"mode": mode, "quote": quote, "condition_quote": condition},
    )).with_context(previous, [text])
    scope, proposal = resolved(choice, [text])
    turn_id = uuid4()
    proposal, note = choice.bind_condition(
        proposal, {"default": None, "conditions": []}, [text], turn_id,
    )
    observation, saved = choice.record_observation(scope, proposal, previous, [text])

    assert scope.debug_help.mode == mode
    assert scope.debug_help.source == "request"
    assert observation["kind"] == "independent" and observation["eligible"]
    assert note is None
    assert saved.condition.id == turn_id and saved.condition.text == condition
    if mode == "hint":
        assert scope.surface == "quiet"


@pytest.mark.parametrize(("relation", "prior", "quote"), [
    ("continue", None, None),
    ("none", {"mode": "hint"}, None),
    ("resolved", {"mode": "hint"}, None),
    ("topic_change", {"mode": "hint"}, "我已解决"),
    ("new", None, None),
    ("new", {"mode": "hint"}, None),
])
def test_context_requires_an_explicit_supported_transition(relation, prior, quote):
    choice = parsed(decision(relation, quote=quote))
    with pytest.raises(ValueError):
        choice.with_context({"debug_help": prior}, ["换个概念讲解。"])


def test_condition_binding_reuses_the_supplied_identity_and_checks_current_quote():
    condition_id = uuid4()
    original = "取到值后再运算的问题"
    current = "这类取值再运算，先给我一个示例。"
    choice = parsed(decision(
        "new", condition_id=condition_id,
        request={"mode": "example", "quote": "先给我一个示例", "condition_quote": "这类取值再运算"},
    )).with_context({}, [current])
    _, proposal = resolved(choice, [current])
    preferences = {
        "default": None,
        "conditions": [{"id": str(condition_id), "text": original, "default": None}],
    }
    saved, note = choice.bind_condition(proposal, preferences, [current], uuid4())
    assert note is None
    assert saved.condition.id == condition_id and saved.condition.text == original

    rejected, note = choice.bind_condition(proposal, preferences, ["只给我一个示例。"], uuid4())
    assert rejected is None and note


def preference(mode, text, condition=None, *, applicability="recurring_scope"):
    return {
        "applicability": applicability, "mode": mode, "quote": text,
        "condition_quote": condition, "offered": False,
    }


def confirmation(relation, text, *, condition_id=None, match_quote=None, preference=None):
    return {
        "relation": relation, "relation_quote": text,
        "matched_condition_id": condition_id, "match_quote": match_quote,
        "preference_evidence": preference, "reason": "按原始发言核对问题与适用范围。",
    }


def author_context(sent):
    return next(
        course_payload(wire) for wire in sent
        if course_data_message(wire)["content"].startswith(CONTEXT_PREFIX)
    )


def publish(scene, session, database, text, scope, answer, *,
            admission=None, reject=0, revised_answer=None):
    *_, tutor, settings = scene
    accepted = say(scene, text)
    drafts = iter([answer, revised_answer or answer])

    def authored(_):
        return json.dumps({
            "text": next(drafts, revised_answer or answer), "interaction": {"type": "none"},
            "pacing": {"next_step": "wait_for_reply", "resume_at": ""},
        })

    gateway, sent, _ = provider(
        settings, authored, scope=scope, admission=admission, reject=reject,
    )
    result = drain(tutor, settings, accepted, gateway, session.token)
    assert result.status == "accepted", result
    with database.transaction(snapshot=True) as connection:
        manifest = Deliveries(connection).for_run(accepted.run_id)["context_manifest"]
        saved = connection.execute(
            "SELECT debug_help_choice FROM tutor.turns WHERE id=%s", (accepted.turn_id,),
        ).fetchone()["debug_help_choice"]
    return accepted, sent, manifest, saved


def planning(sent):
    return json.loads(sent[0]["messages"][-1]["content"])["turn"]


@pytest.mark.parametrize(("mode", "probe", "text", "quote", "condition", "answer"), FOLLOWUPS)
def test_product_followup_publishes_requested_help_and_condition_without_global_preference(
    node_scene, session, database, mode, probe, text, quote, condition, answer,
):
    initial, _, _, _ = publish(
        node_scene, session, database, probe,
        decision("new", fallback="hint"), "先对照报错行里的两个值。",
    )
    accepted, sent, manifest, saved = publish(
        node_scene, session, database, text,
        decision("continue", surface="activity", quote=text, request={
            "mode": mode, "quote": quote, "condition_quote": condition,
        }, preference=preference(mode, text, condition)), answer,
        admission=confirmation(
            "continue", text, preference=preference(mode, text, condition),
        ),
    )

    decision_input = planning(sent)
    assert decision_input["origin"] == {"kind": "learner_message"}
    assert decision_input["node"]["focus"] == {"kind": "node", "node_key": "text"}
    previous = decision_input["preceding_reply"]
    assert previous["turn_id"] == str(initial.turn_id)
    assert previous["debug_help"] == {"mode": "hint"}
    assert previous["learner_message"]["text"] == probe
    author = author_context(sent)
    assert author["origin"]["turn_id"] == str(accepted.turn_id)
    assert author["node"]["focus"]["plan_id"] == node_scene[2]["plan_id"]
    review = json.loads(sent[-1]["messages"][-1]["content"])
    for scope in (
        manifest["turn_scope"], author["turn_scope"], review["turn_evidence"]["turn_scope"],
    ):
        assert scope["debug_help"]["mode"] == mode
        assert scope["debug_help"]["source"] == "request"
    assert manifest["debug_context_v1"]
    assert manifest["debug_observation"]["kind"] == "independent"
    assert saved["source"] == "request" and saved["mode"] == mode
    assert saved["admission_version"] == 1 and saved["admission_call_id"]
    assert saved["condition"] == {"id": str(accepted.turn_id), "text": condition}
    with database.transaction(snapshot=True) as connection:
        preferences = learner_debugging_preferences(connection, session.actor, datetime.now(UTC))
    assert preferences == {
        "default": None, "conditions": [{
            "id": str(accepted.turn_id), "text": condition, "default": None,
        }],
    }


@pytest.mark.parametrize(("relation", "text"), [
    ("resolved", "已经改好了，我现在想听概念解释。"),
    ("topic_change", "换个话题，讲讲函数参数。"),
])
def test_product_explicit_resolution_and_topic_change_end_debugging(
    node_scene, session, database, relation, text,
):
    publish(
        node_scene, session, database, "这一行报错了，帮我看一下。",
        decision("new", fallback="hint"), "先核对两处变量名。",
    )
    _, _, manifest, saved = publish(
        node_scene, session, database, text,
        decision(relation, quote=text, observed=False), "好，接着解释这个概念。",
    )
    assert not manifest["turn_scope"].get("debug_help")
    assert saved is None
    _, sent, _, _ = publish(
        node_scene, session, database, "参数和实参有什么区别？",
        decision("none", observed=False), "参数是函数定义中的名字，实参是调用时传入的值。",
    )
    assert not preceding_debug_reply(author_context(sent)).get("debug_help")


def test_product_new_node_does_not_inherit_previous_nodes_active_problem(
    node_scene, session, database,
):
    publish(
        node_scene, session, database, "这一行报错了，帮我看看。",
        decision("new", fallback="hint"), "先核对两处名字。",
    )
    client, root, focus, conversation, tutor, settings = node_scene
    next_focus = {**focus, "node_key": "name"}
    changed = client.post(root + "/actions", json={
        "action": "set_topic", "focus": next_focus, "client_action_id": str(uuid4()),
        "expected_session_revision": client.get(root).json()["revision"],
    })
    assert changed.status_code == 200, changed.text
    scene = (client, root, next_focus, conversation, tutor, settings)
    _, sent, manifest, _ = publish(
        scene, session, database, "变量名和字符串值有什么区别？",
        decision("none", observed=False), "变量名用来引用值，字符串是值的一种。",
    )
    assert manifest["node_scope_route"] == "explain"
    assert not preceding_debug_reply(author_context(sent)).get("debug_help")
    assert not manifest["turn_scope"].get("debug_help")


def test_product_matches_only_owned_condition_and_clears_its_default(
    node_scene, session, database,
):
    setting = "以后遇到这类越界，先给我线索。"
    first, setting_calls, _, saved = publish(
        node_scene, session, database, setting,
        decision("none", standing={
            "mode": "hint", "quote": setting, "condition_quote": "这类越界",
        }, observed=False, preference=preference(
            "hint", setting, "这类越界", applicability="explicit_future",
        )), "好，这类问题以后先给线索。",
        admission=confirmation("closed", setting, preference=preference(
            "hint", setting, "这类越界", applicability="explicit_future",
        )),
    )
    condition_id = str(first.turn_id)
    assert saved["condition"] == {"id": condition_id, "text": "这类越界"}
    expected_effects = {
        "standing_change": {"mode": "hint", "condition": saved["condition"]},
        "current_help_source": "situation",
        "known_defaults": [],
    }
    assert author_context(setting_calls)["debug_preference_effects"] == expected_effects
    setting_review = json.loads(setting_calls[-1]["messages"][-1]["content"])
    assert setting_review["turn_evidence"]["debug_preference_effects"] == expected_effects
    unknown_id = str(uuid4())
    _, unknown_calls, rejected, _ = publish(
        node_scene, session, database, "一个新索引越界了。",
        decision("new", fallback="example", condition_id=unknown_id, quote="一个新索引越界了。"),
        "例如两项列表的下标从零开始。",
        admission=confirmation(
            "new", "一个新索引越界了。", condition_id=unknown_id, match_quote="索引越界",
        ),
    )
    assert rejected["debugging_condition_id"] is None
    assert rejected["debugging_default"] is None
    known_defaults = [{
        "condition": {"id": condition_id, "text": "这类越界"},
        "mode": "hint", "basis": "stated",
    }]
    assert author_context(unknown_calls)["debug_preference_effects"]["known_defaults"] == (
        known_defaults
    )
    reviewed = json.loads(unknown_calls[-1]["messages"][-1]["content"])["turn_evidence"]
    assert reviewed["debug_preference_effects"]["known_defaults"] == known_defaults
    assert sum(
        w["messages"][0]["content"].startswith("Decide the scope") for w in unknown_calls
    ) == 1
    problem_turn, sent, manifest, saved = publish(
        node_scene, session, database, "这里又索引越界了，帮我看看。",
        decision("new", fallback="example", condition_id=condition_id, quote="这里又索引越界了"),
        "先数清容器里一共有几项。",
        admission=confirmation(
            "new", "这里又索引越界了", condition_id=condition_id, match_quote="索引越界",
        ),
    )
    assert planning(sent)["debug_conditions"] == [{"id": condition_id, "text": "这类越界"}]
    assert manifest["turn_scope"]["debug_help"]["mode"] == "hint"
    assert manifest["turn_scope"]["debug_help"]["source"] == "default"
    assert manifest["debugging_default"]["condition_id"] == condition_id
    assert saved is None
    problem = manifest["debugging_problem"]
    assert problem["turn_id"] == str(problem_turn.turn_id)
    assert problem["learner_message"]["text"] == "这里又索引越界了，帮我看看。"
    assert problem["condition_id"] == condition_id

    for text in ("继续", "继续说"):
        _, sent, manifest, saved = publish(
            node_scene, session, database, text,
            decision("continue", quote=text), "再对照访问时实际使用的下标。",
            admission=confirmation(
                "continue", text, condition_id=condition_id, match_quote="索引越界",
            ),
        )
        assert planning(sent)["preceding_reply"]["debug_problem"] == problem
        assert manifest["debugging_problem"] == problem
        assert manifest["debugging_condition_id"] == condition_id
        assert manifest["debugging_default"]["condition_id"] == condition_id
        assert manifest["turn_scope"]["debug_help"]["mode"] == "hint"
        assert manifest["turn_scope"]["debug_help"]["source"] == "default"
        assert saved is None

    clear = "以后这种越界不固定帮法了。"
    _, _, _, saved = publish(
        node_scene, session, database, clear,
        decision("continue", quote=clear, condition_id=condition_id, standing={
            "mode": "clear", "quote": clear, "condition_quote": "这种越界",
        }, preference=preference(
            "clear", clear, "这种越界", applicability="explicit_future",
        )), "好，之后按当时的问题选择帮法。",
        admission=confirmation(
            "continue", clear, condition_id=condition_id, match_quote="这种越界",
            preference=preference(
                "clear", clear, "这种越界", applicability="explicit_future",
            ),
        ),
    )
    assert saved["mode"] == "clear" and saved["condition"]["id"] == condition_id
    with database.transaction(snapshot=True) as connection:
        preferences = learner_debugging_preferences(connection, session.actor, datetime.now(UTC))
    assert preferences == {
        "default": None,
        "conditions": [{"id": condition_id, "text": "这类越界", "default": None}],
    }
    _, _, manifest, _ = publish(
        node_scene, session, database, "另一个索引也越界了，帮我看一下。",
        decision("new", fallback="example", condition_id=condition_id, quote="另一个索引也越界了"),
        "例如只有两项时，可以先用 `items[1]` 取第二项。",
        admission=confirmation(
            "new", "另一个索引也越界了", condition_id=condition_id, match_quote="索引也越界",
        ),
    )
    assert manifest["turn_scope"]["debug_help"]["mode"] == "example"
    assert manifest["turn_scope"]["debug_help"]["source"] == "situation"


@pytest.mark.parametrize("case", ["rejected-standing", "situation"])
def test_product_author_and_review_receive_only_confirmed_preference_effects(
    node_scene, session, database, case,
):
    if case == "rejected-standing":
        text = "以后遇到这类越界，先给我线索。"
        scope = decision("none", standing={
            "mode": "hint", "quote": text, "condition_quote": "这类越界",
        }, observed=False, preference=preference(
            "hint", text, "这类越界", applicability="explicit_future",
        ))
        checked = {
            "relation": "unknown", "preference_evidence": None,
            "reason": "未独立确认这次设置的完整适用范围。",
        }
        answer = "这次还没有保存这项长期设置。"
        source = None
    else:
        text = "`values = [10, 20]; print(values[2])` 报 IndexError，帮我看看。"
        scope = decision("new", fallback="hint", quote=text)
        checked = None
        answer = "先对照列表中已有的下标与访问时使用的下标。"
        source = "situation"
    _, sent, manifest, saved = publish(
        node_scene, session, database, text, scope, answer, admission=checked,
    )

    expected_effects = {
        "standing_change": None, "current_help_source": source, "known_defaults": [],
    }
    assert author_context(sent)["debug_preference_effects"] == expected_effects
    review = json.loads(sent[-1]["messages"][-1]["content"])
    assert review["turn_evidence"]["debug_preference_effects"] == expected_effects
    assert "claim_boundaries" in review["debug_preference_claim_checks"]
    assert saved is None
    assert not manifest["debug_admission"]["memory_allowed"]
    checks = [
        wire for wire in sent
        if wire["messages"][0]["content"].startswith("Check debugging evidence independently")
    ]
    assert len(checks) == (1 if case == "rejected-standing" else 0)


@pytest.mark.parametrize("invalid_check", [False, True])
def test_product_one_off_or_invalid_check_cannot_promote_the_initial_misclassification(
    node_scene, session, database, invalid_check,
):
    publish(
        node_scene, session, database, "`label = 'ok'; print(label[2])` 报错。",
        decision("new", fallback="hint"), "先核对下标与字符串长度。",
    )
    text = "这次直接演示，用改好的 Python 代码让我看一下。"
    answer = "```python\nlabel = 'ok'\nprint(label[1])\n```"
    _, sent, manifest, saved = publish(
        node_scene, session, database, text,
        decision("continue", quote=text, request={"mode": "example", "quote": text},
                 preference=preference("example", text)),
        answer,
        admission="{" if invalid_check else confirmation(
            "continue", text,
            preference=preference("example", text, applicability="current_only"),
        ),
    )
    checks = [
        wire for wire in sent
        if wire["messages"][0]["content"].startswith("Check debugging evidence independently")
    ]
    assert len(checks) == 1
    payload = json.loads(checks[0]["messages"][-1]["content"])
    assert payload["learner_messages"] == [text]
    assert set(payload) == {"learner_messages", "preceding_reply", "debug_conditions"}
    assert saved is None and not manifest.get("debug_memory")
    assert not manifest["debug_admission"]["memory_allowed"]
    assert not manifest["debug_observation"]["eligible"]
    assert manifest["turn_scope"]["debug_help"]["mode"] == "example"
    assert manifest["turn_scope"]["debug_help"]["source"] == "request"
    review = json.loads(sent[-1]["messages"][-1]["content"])
    assert json.loads(review["candidate"])["text"] == answer


@pytest.mark.parametrize("checked_relation", ["new", "unknown"])
def test_product_uncertain_problem_identity_cannot_reuse_an_old_condition_or_default(
    node_scene, session, database, checked_relation,
):
    setting = "以后遇到越界问题，只给我线索。"
    selected, _, _, _ = publish(
        node_scene, session, database, setting,
        decision("none", standing={
            "mode": "hint", "quote": setting, "condition_quote": "越界问题",
        }, preference=preference(
            "hint", setting, "越界问题", applicability="explicit_future",
        )), "好，越界问题以后给线索。",
        admission=confirmation("unknown", setting, preference=preference(
            "hint", setting, "越界问题", applicability="explicit_future",
        )),
    )
    condition_id = str(selected.turn_id)
    initial = "`label = 'ok'; print(label[2])` 报 IndexError。"
    started, _, _, _ = publish(
        node_scene, session, database, initial,
        decision("new", quote=initial, fallback="example", condition_id=condition_id),
        "先核对字符串长度与当前下标。",
        admission=confirmation(
            "new", initial, condition_id=condition_id, match_quote="IndexError",
        ),
    )
    changed = "另一个问题：`price = {'A': '7'}; amount = price['A'] + 3` 报 TypeError。"
    _, _, manifest, saved = publish(
        node_scene, session, database, changed,
        decision("continue", quote=changed, fallback="example", condition_id=condition_id),
        "例如先取 `value = price['A']`，再用 `int(value) + 3` 做数值加法。",
        admission=confirmation(checked_relation, changed),
    )
    assert manifest["debugging_condition_id"] is None
    assert manifest["debugging_default"] is None
    assert not manifest["debugging_problem"] or (
        manifest["debugging_problem"]["turn_id"] != str(started.turn_id)
    )
    assert manifest["turn_scope"]["debug_context"]["relation"] == "unknown"
    assert manifest["turn_scope"]["debug_help"]["source"] == "situation"
    assert manifest["turn_scope"]["debug_help"]["mode"] == "example"
    assert saved is None


def move_to_name(scene):
    client, root, focus, conversation, tutor, settings = scene
    next_focus = {**focus, "node_key": "name"}
    moved = client.post(root + "/actions", json={
        "action": "set_topic", "focus": next_focus, "client_action_id": str(uuid4()),
        "expected_session_revision": client.get(root).json()["revision"],
    })
    assert moved.status_code == 200, moved.text
    return client, root, next_focus, conversation, tutor, settings


@pytest.mark.parametrize(("equivalents", "saved_scope", "omit_setting"), [
    (["排错时"], "排错时", False),
    ([], "以后排错时", False),
    ([], "以后排错时", True),
])
def test_explicit_future_scope_survives_unconfirmed_continuity_and_a_one_off_example(
    node_scene, session, database, equivalents, saved_scope, omit_setting,
):
    publish(
        node_scene, session, database, "字符串也从零开始数吗？", decision("none"),
        "是的，'E7' 的两个字符下标为 0 和 1。",
    )
    text = (
        "`print(code[2])` 报了 IndexError。以后排错时，请默认只给我一条排查线索，"
        "不直接给改法。这次也一样。"
    )
    setting = {"mode": "hint", "quote": "以后排错时，请默认只给我一条排查线索，不直接给改法",
               "condition_quote": "排错时"}
    evidence = preference("hint", text, "以后排错时", applicability="explicit_future")
    request = {"mode": "hint", "quote": "只给我一条排查线索，不直接给改法。这次也一样。",
               "condition_quote": "以后排错时"} if omit_setting else setting
    reviewed = {**evidence, "condition_quote": text.split("。", 1)[1]} if omit_setting else evidence
    accepted, sent, manifest, saved = publish(
        node_scene, session, database, text,
        decision("new" if omit_setting else "continue", fallback="hint",
                 quote="`print(code[2])` 报了 IndexError", request=request,
                 standing=None if omit_setting else setting, preference=evidence),
        "先对照下标和字符串长度。", admission={
            **confirmation("continue", text, preference=reviewed),
            "equivalent_condition_quotes": equivalents,
        },
    )
    condition_id = str(accepted.turn_id)
    assert manifest["turn_scope"]["debug_context"]["relation"] == "unknown"
    assert manifest["debugging_problem"] is None and not manifest["debugging_default"]
    assert not manifest["debug_admission"]["relation_confirmed"]
    assert saved["source"] == "standing" and saved["admission_call_id"]
    assert saved["condition"] == {"id": condition_id, "text": saved_scope}
    assert author_context(sent)["debug_preference_effects"]["standing_change"] == {
        "mode": "hint", "condition": saved["condition"],
    }
    assert len(sent) == 4
    once = "这次直接给我看改好的写法。"
    _, _, temporary_turn, temporary = publish(
        node_scene, session, database, once,
        decision("continue", quote=once, request={"mode": "example", "quote": once}),
        "例如 `print(code[1])`。", admission=confirmation("continue", once),
    )
    assert temporary is None
    assert temporary_turn["turn_scope"]["debug_help"]["mode"] == "example"
    other = move_to_name(node_scene)
    problem = "`r + 1` 报 TypeError，哪里有问题？"
    _, _, later, _ = publish(
        other, session, database, problem,
        decision("new", quote=problem, fallback="example", condition_id=condition_id),
        "先核对 r 的类型。",
        admission=confirmation("new", problem, condition_id=condition_id, match_quote="TypeError"),
    )
    assert later["debugging_preferences"]["default"] is None
    assert later["turn_scope"]["debug_help"]["source"] == "default"
    assert later["turn_scope"]["debug_help"]["mode"] == "hint"


def test_product_two_verified_contexts_form_a_scoped_default_without_rechecking_body_repairs(
    node_scene, session, database,
):
    first_text = "这类越界问题，给我一个核对方向，我想自己排。"
    first, _, _, first_choice = publish(
        node_scene, session, database, first_text,
        decision("new", fallback="hint", quote=first_text, request={
            "mode": "hint", "quote": "给我一个核对方向，我想自己排",
            "condition_quote": "这类越界问题",
        }, preference=preference("hint", first_text, "这类越界问题")),
        "先核对容器长度与访问下标。",
        admission=confirmation(
            "new", first_text, preference=preference("hint", first_text, "这类越界问题"),
        ),
    )
    condition_id = str(first.turn_id)
    second_scene = move_to_name(node_scene)
    second_text = "这里也越界了。遇到这种越界，给我一个核对方向，余下自己排。"
    second, sent, _, second_choice = publish(
        second_scene, session, database, second_text,
        decision("new", fallback="hint", quote=second_text, condition_id=condition_id, request={
            "mode": "hint", "quote": "给我一个核对方向，余下自己排",
            "condition_quote": "遇到这种越界",
        }, preference=preference("hint", second_text, "遇到这种越界")),
        "先核对下标。",
        admission=confirmation(
            "new", second_text, condition_id=condition_id, match_quote="这里也越界了",
            preference=preference("hint", second_text, "遇到这种越界"),
        ),
        reject=1,
        revised_answer="先核对被访问的下标是否处于容器的实际范围内。",
    )
    assert sum(w["messages"][0]["content"].startswith("Decide the scope") for w in sent) == 1
    assert sum(w["messages"][0]["content"].startswith(
        "Check debugging evidence independently",
    ) for w in sent) == 1
    for saved in (first_choice, second_choice):
        assert saved["admission_version"] == 1 and saved["admission_call_id"]
        assert saved["condition"]["id"] == condition_id
    with database.transaction(snapshot=True) as connection:
        preferences = learner_debugging_preferences(
            connection, session.actor, datetime.now(UTC), verified_requests=True,
        )
    inferred = preferences["conditions"][0]["default"]
    assert inferred["mode"] == "hint" and inferred["basis"] == "inferred"
    assert set(inferred["turn_ids"]) == {str(first.turn_id), str(second.turn_id)}
    text = "另一个下标越界了，帮我看看。"
    _, _, manifest, saved = publish(
        second_scene, session, database, text,
        decision("new", fallback="example", quote=text, condition_id=condition_id),
        "先把下标与容器的实际长度对照。",
        admission=confirmation(
            "new", text, condition_id=condition_id, match_quote="下标越界",
        ),
    )
    assert saved is None
    assert manifest["turn_scope"]["debug_help"]["source"] == "default"
    assert manifest["debugging_default"] == inferred


def test_verified_read_excludes_old_request_conditions_and_keeps_legacy_settings_and_clear(
    node_scene, session, database,
):
    first, _, _, _ = publish(
        node_scene, session, database, "解释这个越界问题。",
        decision("none", observed=False), "索引访问需要处于有效范围。",
    )
    second_scene = move_to_name(node_scene)
    second, _, _, _ = publish(
        second_scene, session, database, "再解释一个越界问题。",
        decision("none", observed=False), "列表下标从零开始。",
    )
    condition = {"id": str(first.turn_id), "text": "越界问题"}
    with database.transaction() as connection:
        for turn in (first, second):
            connection.execute(
                "UPDATE tutor.turns SET debug_help_choice=%s WHERE id=%s",
                (Jsonb({"source": "request", "mode": "hint", "quote": "给线索",
                        "condition": condition}), turn.turn_id),
            )
        before = datetime.now(UTC)
        legacy = learner_debugging_preferences(connection, session.actor, before)
        checked = learner_debugging_preferences(
            connection, session.actor, before, verified_requests=True,
        )
    assert legacy["conditions"][0]["default"]["basis"] == "inferred"
    assert checked == {"default": None, "conditions": []}
    for mode, text in (("wait", "以后先让我自己试。"), ("clear", "以后不固定调试帮法。")):
        changed, _, _, _ = publish(
            second_scene, session, database, text,
            decision("none", observed=False), "好的。",
        )
        with database.transaction() as connection:
            connection.execute(
                "UPDATE tutor.turns SET debug_help_choice=%s WHERE id=%s",
                (Jsonb({"source": "standing", "mode": mode, "quote": text}), changed.turn_id),
            )
            checked = learner_debugging_preferences(
                connection, session.actor, datetime.now(UTC), verified_requests=True,
            )
        assert checked["conditions"] == []
        if mode == "wait":
            assert checked["default"]["mode"] == "wait"
            assert checked["default"]["basis"] == "stated"
        else:
            assert checked["default"] is None
