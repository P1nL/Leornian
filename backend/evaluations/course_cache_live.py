"""Compare course wire layouts using new synthetic learners in leornian_test."""

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from typing import get_args
from urllib.parse import urlsplit
from uuid import uuid4

from evaluations.course_cache_gate import score
from leornian.agent_runtime.context_compaction import CONTEXT_PREFIX
from leornian.agent_runtime.course_prompt import SNAPSHOT_PREFIX
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.bootstrap.course_usage import CourseUsage
from leornian.bootstrap.node_turn_context import TEXT_TURN_RULES
from leornian.bootstrap.services import GoalWorkflow
from leornian.bootstrap.teaching_sessions import TeachingSessionWorkflow
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.modules.learning.contracts import GoalInput
from leornian.modules.tutor.contracts import PlanningInput, TeachingFocus, TurnInput
from leornian.modules.tutor.teaching_session_contracts import OpenTeachingSession
from leornian.platform.config import Settings
from leornian.platform.database import Database
from leornian.platform.model_contracts import ChatProtocol

COURSES = {
    "python": ("Python 字符串与输出", "预测字符串处理的终端输出", [
        ('只看 Python：print("北港", "南湾", sep="·")。请告诉我实际输出的那一行。', "北港·南湾"),
        ("沿用上一行的两个地名，顺序不变，把分隔符换成斜杠。输出什么？", "北港/南湾"),
        ('再看 print("abC"[::-1].upper() + "!")，终端会显示什么？', "CBA!"),
        ("回看第一轮，最初两个地名之间还没改成斜杠。请写回当时的整行输出。", "北港·南湾"),
    ]),
    "sqlite": ("SQLite 聚合与空值", "区分行数、非空数和去重计数", [
        ("SQLite 表 t 的 city 列依次为 '杭','苏','杭',NULL。"
         "SELECT '城市=' || COUNT(DISTINCT city) FROM t 返回的字符串是什么？", "城市=2"),
        ("沿用上题表和标签，将聚合改为 COUNT(*)。返回的完整字符串呢？", "城市=4"),
        ("对同一张表执行 SELECT city || ':' || COUNT(*) FROM t GROUP BY city "
         "HAVING COUNT(*)>1。唯一结果是什么？", "杭:2"),
        ("如果回到第一轮、不把空值和重复城市算进去，最初带标签的查询结果是什么？", "城市=2"),
    ]),
    "javascript": ("JavaScript 数组变换", "预测数组截取、变换与连接的返回值", [
        ("在 JavaScript 中，['松','柏','杉'].slice(1).join('|') 的结果是什么？", "柏|杉"),
        ("沿用刚才截取的数组，只在 join 前加 reverse()。返回的字符串呢？", "杉|柏"),
        ("['a','b','a'].map((s,i) => s+i).join('/') 的返回值是什么？", "a0/b1/a2"),
        ("回到最开始的例子，不反转。请写出当时两个树名构成的字符串。", "柏|杉"),
    ]),
}


class ColdGateway(ChatCompletionsGateway):
    def __init__(self, settings):
        super().__init__(settings)
        self.namespace = f"记录编号：{uuid4().hex}。\n"

    def request(self, *args, **kwargs):
        result = super().request(*args, **kwargs)
        system, *rest = result["messages"]
        labelled = {**system, "content": self.namespace + system["content"]}
        return {**result, "messages": [labelled, *rest]}


def shared_role_prefix(request):
    messages = request["messages"]
    if len(messages) < 3 or not messages[1]["content"].startswith(SNAPSHOT_PREFIX):
        return request
    common, marker, role = messages[0]["content"].partition(TEXT_TURN_RULES.strip() + "\n\n")
    if not marker:
        return request
    snapshot = json.loads(messages[1]["content"].removeprefix(SNAPSHOT_PREFIX))
    if "events" not in snapshot.get("history", {}):
        return request
    tail = messages[2]["content"]
    author = tail.startswith(CONTEXT_PREFIX)
    data = json.loads(tail.removeprefix(CONTEXT_PREFIX))
    shared = {key: snapshot.pop(key) for key in ("node", "workspace", "history") if key in snapshot}
    if author:
        private, events = [], []
        for event in shared["history"]["events"]:
            if "change" in event:
                change = event["change"]
                extras = {key: change.pop(key) for key in ("node_material_plan", "material_demand")
                          if key in change}
                if extras:
                    private.append({"before_event": len(events), "change": extras})
                if not change:
                    continue
            events.append(event)
        shared["history"]["events"] = events
        if private:
            data["material_events"] = private
            role += (" Apply material_events.change immediately before the zero-based event "
                     "at before_event; the event count means after the final event.")
    elif request.get("tools") or "turn_evidence" not in data:
        raise ValueError("The reviewer must remain independent and tool-free.")
    if snapshot.keys() & data.keys():
        raise ValueError("A role field would overwrite current evidence.")
    return {**request, "messages": [
        {"role": "system", "content": common + marker.rstrip()},
        {"role": "user", "content": SNAPSHOT_PREFIX + json.dumps(
            shared, ensure_ascii=False, separators=(",", ":"),
        )},
        {"role": "system", "content": role},
        {"role": "user", "content": (CONTEXT_PREFIX if author else "") + json.dumps(
            {**snapshot, **data}, ensure_ascii=False, separators=(",", ":"),
        )},
        *messages[3:],
    ]}


class SharedRoleGateway(ColdGateway):
    def request(self, *args, **kwargs):
        return shared_role_prefix(super().request(*args, **kwargs))


class BoundedTutor(TutorWorkflow):
    def dispatch(self, lease, call_id):
        if self.sent >= 12:
            self.yield_run(lease)
            return False
        dispatched = super().dispatch(lease, call_id)
        if dispatched:
            self.sent += 1
        return dispatched


def open_scene(settings, course, snapshot, *, product, append_history=False, indexed=False,
               journal=False, adaptive_routing=False, shared_roles=False):
    from test_item_supply import run_model

    database = Database(settings.database_url)
    goals = GoalWorkflow(database)
    session = goals.create_session("Synthetic validation learner")
    title, objective, _ = COURSES[course]
    accepted = goals.submit(session.token, str(uuid4()), GoalInput(title=title))
    with database.transaction() as conn:
        event = conn.execute("SELECT event_id FROM platform.outbox WHERE job_id=%s",
                             (accepted.job_id,)).fetchone()
    goals.process_goal(event["event_id"])
    goal = goals.snapshot(session.token).goals[0]
    fixture = replace(settings, delivery_enabled=False, model_api_key="offline-fixture",
                      model_name="offline-fixture", model_base_url="https://fixture.invalid",
                      model_protocol="chat_completions", model_thinking="",
                      model_stage_thinking="{}")
    builder = TutorWorkflow(database, fixture)
    conversation = builder.conversation(session.token, goal.id)
    plan_run = builder.submit_plan(session.token, conversation.id, str(uuid4()),
                                   PlanningInput(text=title, expected_revision=0))
    run_model(builder, fixture, plan_run.run_id, {
        "title": title, "summary": objective,
        "assumptions": ["本节通过读代码预测结果，不依赖外部教材。"],
        "nodes": [{"key": course, "title": title, "objective": objective, "estimated_minutes": 10}],
    })
    plan = goals.snapshot(session.token).plans[0]
    builder.confirm_plan(session.token, plan.id, plan.latest.revision)
    focus = TeachingFocus(kind="node", plan_id=plan.id, expected_plan_revision=1, node_key=course)
    TeachingSessionWorkflow(database).command(session.token, conversation.id, OpenTeachingSession(
        action="open", client_action_id=uuid4(), expected_session_revision=0, focus=focus,
    ))
    settings = replace(settings, course_adaptive_routing=adaptive_routing,
                       course_snapshot_prefix=snapshot,
                       course_dialogue_prefix=append_history, course_indexed_history=indexed,
                       course_role_journal=journal)
    tutor = BoundedTutor(database, settings)
    gateway = (SharedRoleGateway(settings) if shared_roles else
               ChatCompletionsGateway(settings) if product else ColdGateway(settings))
    return tutor, AgentLoop(tutor, gateway), session, conversation.id, focus


def play(scene, entry):
    tutor, loop, session, conversation_id, focus = scene
    tutor.sent = 0
    accepted = tutor.submit(session.token, conversation_id, str(uuid4()), TurnInput(
        text=entry["question"], focus=focus, node_pacing=True, teaching_session_revision=1,
        presentation_capabilities={"versions": ["learning_composition.v2"]},
    ))
    entry["run"] = str(accepted.run_id)
    for _ in range(15):
        loop.run(accepted.run_id)
        run = tutor.get(session.token, accepted.run_id)
        if run.status != "queued" or tutor.sent >= 12:
            break
    task = tutor.delivery_task(session.token, accepted.delivery_task_id)
    answer = next(turn.assistant_text for turn in tutor.turn_history(session.token, conversation_id)
                  if turn.id == accepted.turn_id)
    with tutor.database.transaction() as conn:
        usage = CourseUsage(conn).calls(session.actor, conversation_id)
        calls = {item.call_id: item for item in usage
                 if item.run_id == accepted.run_id}
        rows = conn.execute(
            "SELECT id,http_status,context_manifest->>'course_prompt_layout' AS layout, "
            "context_manifest->'course_journal' AS journal "
            "FROM runtime.external_calls WHERE run_id=%s ORDER BY step", (accepted.run_id,),
        ).fetchall()
        entry["checks"] = conn.execute(
            "SELECT review_call_id,verdict FROM tutor.delivery_checks WHERE task_id=%s "
            "ORDER BY created_at", (task.id,),
        ).fetchall()
        entry["checks"] = [{**item, "review_call_id": str(item["review_call_id"])}
                           for item in entry["checks"]]
    for row in rows:
        call = calls[row["id"]]
        entry["calls"].append({
            "step": call.step, "call_id": str(call.call_id), "phase": call.phase,
            "status": call.status, "http": row["http_status"], "layout": row["layout"],
            **({"journal": row["journal"]} if row["journal"] else {}),
            "tokens": call.tokens, "review_verdict": call.review_verdict,
            "cache_receipt_complete": {"input", "cached_input", "uncached_input"} <=
                                      call.tokens.keys(),
        })
    entry.update(status=run.status, error=run.error_code, delivery=task.status, answer=answer,
                 correct=task.status == "accepted" and entry["expected"] in (answer or ""))
    if run.status == "queued":
        tutor.cancel(session.token, accepted.run_id)
    return entry["correct"] and run.status == "succeeded" and all(
        item["status"] == "result_recorded" and item["cache_receipt_complete"]
        for item in entry["calls"]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--protocol", choices=get_args(ChatProtocol), default="chat_completions")
    parser.add_argument("--course", required=True, choices=COURSES)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--new-first", action="store_true")
    mode.add_argument("--product", action="store_true", help="One unlabelled candidate session.")
    comparison = parser.add_mutually_exclusive_group()
    comparison.add_argument("--compare-history", action="store_true", help="Compare v4 to v5.")
    comparison.add_argument("--compare-indexed", action="store_true", help="Compare v5 to v6.")
    comparison.add_argument("--compare-journal", action="store_true", help="Compare v6 to v7.")
    comparison.add_argument("--compare-roles", action="store_true",
                            help="Compare v17 with an evaluation-only shared role prefix.")
    args = parser.parse_args()
    if args.compare_roles and (args.product or args.protocol != "chat_completions"):
        parser.error("Role comparison requires two isolated chat-completions arms.")
    url = os.environ["LEORNIAN_TEST_DATABASE_URL"]
    target = urlsplit(url)
    if target.hostname not in {"localhost", "127.0.0.1"} or target.path != "/leornian_test":
        parser.error("Only local leornian_test is accepted.")
    settings = Settings(
        database_url=url, model_name=args.model, model_configuration_mode="development",
        model_protocol=args.protocol,
        delivery_enabled=True,
        course_context_enabled=True, course_context_prewarm=False, course_dialogue_prefix=False,
        heartbeat_seconds=10,
    )
    if not settings.model_enabled or not settings.model_api_key or not settings.model_base_url:
        parser.error("An enabled and authorized development chat endpoint is required.")
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "backend/tests"))
    path = root / ".local/course-cache-crossover" / f"snapshot-{uuid4().hex[:12]}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    report = dict(model=args.model, course=args.course, mode="live", turns=[],
                  comparison=("v17-roles" if args.compare_roles else
                              "v6-v7" if args.compare_journal else
                              "v5-v6" if args.compare_indexed else
                              "v4-v5" if args.compare_history else "v2-v4"),
                  prefix_namespace="unmodified-product" if args.product else "isolated-arm")
    print("REPORT", path.name, flush=True)
    arms = ["new"] if args.product else ["new", "old"] if args.new_first else ["old", "new"]
    scenes = {arm: open_scene(
        settings, args.course,
        not args.compare_roles and (
            args.compare_journal or args.compare_indexed or args.compare_history or arm == "new"
        ),
        product=args.product,
        adaptive_routing=args.compare_roles,
        shared_roles=args.compare_roles and arm == "new",
        append_history=args.compare_journal or args.compare_indexed or (
            args.compare_history and arm == "new"),
        indexed=args.compare_journal or (args.compare_indexed and arm == "new"),
        journal=args.compare_journal and arm == "new",
    ) for arm in arms}
    for index, (question, expected) in enumerate(COURSES[args.course][2], 1):
        for arm in (arms if index % 2 else arms[::-1]):
            if arm not in scenes:
                continue
            entry = dict(arm=arm, round=index, question=question, expected=expected,
                         calls=[], status="started")
            report["turns"].append(entry)
            try:
                if not play(scenes[arm], entry):
                    del scenes[arm]
            finally:
                path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print(index, arm, entry["status"], entry["correct"], len(entry["calls"]), flush=True)
    results = {arm: score(report, arm) for arm in arms}
    print(json.dumps(results), flush=True)
    exits = {"passed": 0, "below_target": 1, "incomplete": 2}
    return max(exits[item["status"]] for item in results.values())


if __name__ == "__main__":
    raise SystemExit(main())
