"""Measure teaching through a delivered learning artifact and its follow-up turn."""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from time import monotonic
from typing import get_args
from urllib.parse import urlsplit
from uuid import uuid4

from evaluations.generation_study import fixed_submission, generation_cases, open_node, pack_request
from evaluations.python_debugging_live import PRESENTATION, calls_for, summarize
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.bootstrap.item_supply import ItemSupply
from leornian.bootstrap.learning_artifacts import LearningArtifactWorkflow
from leornian.bootstrap.services import GoalWorkflow
from leornian.bootstrap.teaching_continuations import TeachingContinuationWorkflow
from leornian.bootstrap.teaching_sessions import TeachingSessionWorkflow
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.modules.item_bank.practice_pool import PracticePool
from leornian.modules.item_bank.supply_contracts import REVIEW_ROLES, SLOTS
from leornian.modules.tutor.composition_delivery_contracts import (
    CompositionAnswerAction,
    CompositionRespondAction,
)
from leornian.modules.tutor.contracts import TeachingFocus, TurnInput
from leornian.modules.tutor.demo_contracts import (
    DemoCompleteAction,
    DemoEventAction,
    DemoStartAction,
)
from leornian.modules.tutor.learning_artifact_contracts import RespondAction
from leornian.modules.tutor.teaching_session_contracts import (
    OpenTeachingSession,
    ReturnToMain,
    SetContinuationPolicy,
)
from leornian.platform.config import Settings
from leornian.platform.database import Database
from leornian.platform.model_contracts import ChatProtocol

CASES = Path(__file__).with_name("cache_artifacts.json")


def artifact_cases():
    courses = generation_cases()
    return {name: {**courses[name], **sample}
            for name, sample in json.loads(CASES.read_text(encoding="utf-8")).items()}


class SampleFailure(Exception):
    """A delivered turn or recorded action failed a study criterion."""


def require(condition, reason):
    if not condition:
        raise SampleFailure(reason)


def publish_fixture(database, token, case, plan_id, source_id, builder, fixture):
    """Use the same published exercises across runs. Only teaching calls are measured."""
    from test_item_supply import review, run_model

    supply = ItemSupply(database, fixture)
    accepted = supply.submit(token, plan_id, str(uuid4()), pack_request(case, fixed=True))
    document = fixed_submission(case, "correct", source_id, {
        "base_pack_id": None, "write_slots": SLOTS,
    })
    run_model(builder, fixture, accepted.run_id, document)
    answers = []
    for slot, item in case["items"].items():
        value = ({"selected_key": item["correct_key"]} if case["kind"] == "choice"
                 else {"response": item["response"]})
        answers.append({"slot": slot, **value})
    for role in ("blind", *REVIEW_ROLES):
        pack = supply.get(token, accepted.pack_id)
        require(pack.pending_role == role and pack.pending_run_id, "fixture_stage_failed")
        run_model(builder, fixture, pack.pending_run_id,
                  {"answers": answers} if role == "blind" else review())
    published = supply.publish(token, accepted.pack_id)
    require(published.status == "published", "fixture_publish_failed")
    return accepted.pack_id


class ArtifactStudy:
    def __init__(self, case, gateway, output):
        settings = gateway.settings
        target = urlsplit(settings.database_url)
        if target.hostname not in {"localhost", "127.0.0.1"} or target.path != "/leornian_test":
            raise ValueError("Only local leornian_test is accepted.")
        self.database = Database(settings.database_url)
        self.tutor = TutorWorkflow(self.database, settings)
        self.loop = AgentLoop(self.tutor, gateway)
        self.sessions = TeachingSessionWorkflow(self.database)
        self.artifacts = LearningArtifactWorkflow(self.database)
        self.continuations = TeachingContinuationWorkflow(self.database, settings)
        self.case, self.output = case, output
        self.report = {
            "scope": "artifact", "fixture": f"artifact:{case['course']}", "material": "sources",
            "domain": case["domain"], "batch": case["batch"], "model": settings.model_name,
            "protocol": settings.model_protocol, "expected_component": case["component"],
            "runs": [], "sample_complete": False,
        }
        if case.get("allow_native_choice"):
            self.report["expected_artifact_kinds"] = ["knowledge_check", "learning_composition"]
            self.report["composition_component"] = self.report.pop("expected_component")

    def save(self):
        self.report["usage"] = summarize(self.report["runs"])
        self.output.seek(0)
        json.dump(self.report, self.output, ensure_ascii=False, indent=2, default=str)
        self.output.truncate()
        self.output.flush()

    def setup(self):
        learner, plan, source, builder, fixture = open_node(
            self.database, self.tutor.settings, self.case,
        )
        self.token = learner.token
        conversation, = GoalWorkflow(self.database).snapshot(self.token).conversations
        self.cid = conversation.id
        self.report["conversation"] = str(self.cid)
        if "slot" in self.case:
            self.pack_id = publish_fixture(
                self.database, self.token, self.case, plan, source, builder, fixture,
            )
            self.report["fixture_pack"] = str(self.pack_id)
        self.focus = TeachingFocus(
            kind="node", plan_id=plan, expected_plan_revision=1, node_key=self.case["course"],
        )
        if "slot" in self.case:
            self.actor = learner.actor
            self.report["practice_pool"] = {"before": self.unseen_slots()}
        self.open_session()

    def open_session(self):
        state = self.sessions.command(self.token, self.cid, OpenTeachingSession(
            action="open", focus=self.focus, client_action_id=uuid4(), expected_session_revision=0,
        ))
        if state.continuation_policy != "after_result.v1":
            self.sessions.command(self.token, self.cid, SetContinuationPolicy(
                action="set_continuation_policy", policy="after_result.v1",
                expected_session_revision=state.revision, client_action_id=uuid4(),
            ))

    def unseen_slots(self):
        with self.database.transaction(snapshot=True) as conn:
            pool = PracticePool(conn, self.actor, self.focus.plan_id,
                                self.focus.expected_plan_revision, self.focus.node_key)
            pack = pool.packs.row(self.actor, self.pack_id)
            document = pool.packs.published_document(self.actor, self.pack_id)
            return [item.slot for item in document.items
                    if pool.available(pack, item, {"skill": self.case["skill"]})]

    def ask(self, text):
        session = self.sessions.get(self.token, self.cid)
        return self.tutor.submit(self.token, self.cid, str(uuid4()), TurnInput(
            text=text, focus=self.focus, teaching_session_revision=session.revision,
            node_pacing=True, response_language="zh", presentation_capabilities=PRESENTATION,
        ))

    def deliver(self, label, accepted):
        started = monotonic()
        if "first_activity" in self.report:
            label = "switch_" + label
        entry = {"id": label, "node": self.case["course"], "run": str(accepted.run_id),
                 "turn": str(accepted.turn_id), "calls": []}
        self.report["runs"].append(entry)
        self.save()
        while True:
            try:
                self.loop.run(accepted.run_id)
            finally:
                run = self.tutor.get(self.token, accepted.run_id)
                task = self.tutor.delivery_task(self.token, accepted.delivery_task_id)
                entry.update(status=run.status, delivery=task.status, error=run.error_code,
                             reason=task.reason_code, calls=calls_for(self.database, run.id),
                             elapsed_seconds=round(monotonic() - started, 2))
                self.save()
            if run.status != "queued":
                break
        require(run.status == "succeeded" and task.status == "accepted", f"{label}_delivery")
        turn = next(t for t in self.tutor.turn_history(self.token, self.cid)
                    if t.id == accepted.turn_id)
        entry["reply"] = turn.assistant_text
        require(turn.assistant_text and turn.assistant_text.strip(), f"{label}_empty")
        return turn

    def read(self):
        return self.artifacts.get_v2(
            self.token, self.cid, self.artifact_id, response_capability="learning_responses.v1",
            demo_capability="learning_demo_events.v1", hint_capability="learning_hints.v1",
            direct_answer_capability="learning_direct_answers.v1",
            example_capability="learning_example_runs.v2",
            program_capability="learning_programs.v2",
            code_review_capability="learning_code_review.v2",
        )

    def act(self, command):
        receipt = self.artifacts.action(self.token, self.cid, self.artifact_id, command)
        with self.database.transaction(snapshot=True) as conn:
            row = conn.execute(
                "SELECT extract(epoch FROM act.created_at-a.created_at) AS elapsed "
                "FROM tutor.learning_artifacts a JOIN tutor.learning_artifact_actions act "
                "ON act.artifact_id=a.id AND act.actor_id=a.actor_id WHERE a.id=%s "
                "AND a.conversation_id=%s AND act.client_action_id=%s",
                (self.artifact_id, self.cid, command.client_action_id),
            ).fetchone()
        if row:
            # Includes reading and idle time. Keep this outside inference and assessment.
            times = self.report.setdefault("practice_elapsed_seconds", {})
            times[str(command.client_action_id)] = float(row["elapsed"])
        return receipt

    def answer(self, view, node=None):
        if node is None:
            binding = view
            ref = view.content_ref
            require(view.kind == "knowledge_check" and view.presentation.question.slot == ref.slot,
                    "wrong_question")
        else:
            require(len(view.component_bindings) == 1, "expected_one_exercise")
            binding = view.component_bindings[0]
            ref = binding.source.content_ref
            require(binding.component_id == node.id, "wrong_component_binding")
        require(ref.id == self.pack_id and ref.slot == self.case["slot"], "wrong_exercise")
        inventory = self.report["practice_pool"]
        inventory["after_delivery"] = self.unseen_slots()
        require(ref.slot in inventory["before"] and ref.slot not in inventory["after_delivery"],
                "practice_exposure_mismatch")
        inventory["reused_slot"] = ref.slot
        require("respond" in binding.allowed_actions and not binding.result, "not_answerable")
        choice = self.case["kind"] == "choice"
        submission = dict(expected_artifact_revision=view.revision, client_action_id=uuid4(),
                          payload=self.case["answer"])
        if node is None:
            command = RespondAction(action="respond", **submission)
        else:
            action = CompositionRespondAction if choice else CompositionAnswerAction
            command = action(action="respond_component" if choice else "answer_component",
                             component_id=node.id, **submission)
        receipt = self.act(command)
        final = self.read()
        result = final.result if node is None else final.component_bindings[0].result
        require(result and result.id == receipt.result_id
                and final.revision == receipt.artifact_revision, "missing_result")
        self.report.update(slot=ref.slot, correct=result.correct, result=str(result.id))
        require(result.correct is self.case["correct"], "incorrect_feedback")
        return f"{self.case['kind']}:{result.id}"

    def play(self, view, node):
        steps = node.props.items if node.component == "StepPlayer" else node.props.steps
        require(len(steps) >= self.case["min_steps"], "short_demo")
        if "expected_values" in self.case:
            values = []
            for step in steps:
                match = re.match(r"^\s*值\s*[=＝]\s*(-?\d+)(?![\d.])", step)
                values.append(int(match[1]) if match else None)
            self.report["demo_values"] = values
            require(values == self.case["expected_values"], "wrong_demo_order")
        require(len(view.demo_bindings) == 1 and view.demo_bindings[0].component_id == node.id,
                "unbound_demo")
        self.act(DemoStartAction(
            action="start_demo", component_id=node.id, client_action_id=uuid4(),
            expected_artifact_revision=view.revision,
        ))
        started = self.read()
        demo = started.demo_bindings[0]
        require(demo.state == "started" and demo.last_step == len(steps) - 1, "invalid_timeline")
        ack = self.act(DemoEventAction(
            action="acknowledge_demo_event", component_id=node.id, client_action_id=uuid4(),
            expected_artifact_revision=started.revision, generation=demo.generation,
            nonce=demo.nonce, sequence=1, event=demo.event, step_index=demo.last_step,
        ))
        receipt = self.act(DemoCompleteAction(
            action="complete_demo", component_id=node.id, client_action_id=uuid4(),
            expected_artifact_revision=ack.artifact_revision, generation=demo.generation,
            nonce=demo.nonce, sequence=2,
        ))
        final = self.read().demo_bindings[0]
        require(final.state == "completed" and len(final.completions) == 1
                and final.completions[0].id == receipt.result_id, "missing_demo_completion")
        self.report.update(steps=len(steps), result=str(receipt.result_id),
                           evidence=final.completions[0].evidence_kind)
        return f"demo:{receipt.result_id}"

    def follow_result(self, reference):
        intents = [intent for intent in self.continuations.list(self.token, self.cid)
                   if intent.trigger_ref == reference and intent.artifact_id == self.artifact_id]
        require(len(intents) == 1 and intents[0].state == "pending",
                "missing_result_intent")
        intent = intents[0]
        self.report.update(intent=str(intent.id), trigger=reference)
        dispatched = self.continuations.reconcile_once(intent_id=intent.id)
        require(dispatched == 1, "result_not_dispatched")
        accepted = self.tutor.requested_turn(self.token, self.cid, f"teaching-intent:{intent.id}")
        turn = self.deliver("after_result", accepted)
        require(turn.teaching_intent_id == intent.id, "unrelated_followup")

    def ask_about_editor(self, view, node):
        state = view.presentation.definition.states[node.props.state]
        if state.type == "files":
            editable = [file.content for file in state.files if not file.read_only]
        else:
            editable = [] if state.read_only else [state.value]
        expected = "".join(self.case["code"].split())
        require(any(expected in "".join(code.split()) for code in editable),
                "wrong_editor_content")
        turn = self.deliver("question", self.ask(self.case["question"]))
        branches = self.sessions.branches(self.token, self.cid)
        require(any(branch.id == turn.teaching_branch_id and branch.anchor_artifact_id == view.id
                    and branch.anchor_revision == view.revision for branch in branches),
                "unanchored_question")
        session = self.sessions.get(self.token, self.cid)
        resumed = self.sessions.command(self.token, self.cid, ReturnToMain(
            action="return_to_main", branch_id=turn.teaching_branch_id, client_action_id=uuid4(),
            expected_session_revision=session.revision,
        ))
        require(not resumed.active_branch_id and resumed.focus == self.focus, "return_failed")
        self.report["branch"] = str(turn.teaching_branch_id)

    def exercise(self, *, allow_native_choice=False):
        turn = self.deliver("request", self.ask(self.case["request"]))
        artifacts = [item for item in self.artifacts.list_v2(self.token, self.cid)
                     if item.source_turn_id == turn.id]
        interaction = turn.learning_interaction
        waiting = turn.pacing and turn.pacing.next_step == "wait_for_action"
        if self.case["component"] is None:
            require(not artifacts and not waiting
                    and (not interaction or interaction.type == "none"), "unexpected_activity")
            return
        require(interaction and interaction.type == "artifact" and waiting and len(artifacts) == 1,
                "missing_artifact")
        self.artifact_id = artifacts[0].id
        self.report["artifact"] = str(self.artifact_id)
        self.report["artifact_kind"] = artifacts[0].kind
        if (allow_native_choice and self.case["kind"] == "choice"
                and artifacts[0].kind == "knowledge_check"):
            view = self.read()
            require(view.state == "ready" and view.focus == self.focus.model_copy(
                update={"lesson_id": None}), "wrong_practice_focus")
            self.report["component_id"] = None
            self.follow_result(self.answer(view))
            return
        require(artifacts[0].kind == "learning_composition", "wrong_artifact_kind")
        view = self.read()
        nodes = [node for node in view.presentation.definition.components
                 if node.component == self.case["component"]]
        require(len(nodes) == 1 and view.state == "ready" and view.focus == self.focus,
                "wrong_component")
        self.report["component_id"] = nodes[0].id
        if "question" in self.case:
            self.ask_about_editor(view, nodes[0])
        else:
            action = self.answer if "slot" in self.case else self.play
            self.follow_result(action(view, nodes[0]))

    def switch_to_demo(self):
        self.report["first_activity"] = {
            key: self.report.pop(key) for key in (
                "artifact", "artifact_kind", "component_id", "slot", "correct", "result",
                "intent", "trigger", "expected_artifact_kinds", "composition_component",
            )
        }
        demo = self.case["switch_to_demo"]
        self.report["expected_component"] = demo["component"]
        self.case = {"course": self.case["course"], **demo}
        self.exercise()
        first = self.report["first_activity"]
        require(first["artifact"] != self.report["artifact"]
                and first["intent"] != self.report["intent"], "reused_artifact_or_intent")

    def run(self, *, switch=False):
        if switch:
            self.report["fixture"] += ":switch_to_demo"
        try:
            self.setup()
            self.exercise(allow_native_choice=self.case.get("allow_native_choice", False))
            if switch:
                self.switch_to_demo()
            snapshot = GoalWorkflow(self.database).snapshot(self.token)
            require(not snapshot.node_progress and not snapshot.execution_progress,
                    "formal_progress")
            self.report["background_artifact_jobs"] = sum(
                job.conversation_id == self.cid for job in snapshot.artifact_jobs
            )
            require(not self.report["background_artifact_jobs"], "unexpected_background_artifact")
            self.report["sample_complete"] = True
        except SampleFailure as error:
            self.report["stopped_at"] = str(error)
        finally:
            if "practice_pool" in self.report:
                with self.database.transaction(snapshot=True) as conn:
                    self.report["practice_pool"]["new_tasks"] = conn.execute(
                        "SELECT count(*) AS total FROM item_bank.supply_tasks "
                        "WHERE actor_id=%s AND origin_run_id=ANY(%s::uuid[])",
                        (self.actor.id, [run["run"] for run in self.report["runs"]]),
                    ).fetchone()["total"]
            self.save()
        return self.report


def main():
    cases = artifact_cases()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, choices=cases)
    parser.add_argument("--switch-to-demo", action="store_true",
                        help="Continue the same practice session with its scripted demonstration.")
    parser.add_argument("--activity-prefix", action="store_true",
                        help="Measure the v40 activity layout instead of the released v39 layout.")
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--protocol", choices=get_args(ChatProtocol), default="openai_responses")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.switch_to_demo and "switch_to_demo" not in cases[args.case]:
        parser.error("This case has no follow-up demonstration.")
    settings = Settings(
        database_url=os.environ["LEORNIAN_TEST_DATABASE_URL"],
        model_configuration_mode="development",
        model_name=args.model, model_protocol=args.protocol, delivery_enabled=True,
        course_context_prewarm=False, course_activity_prefix=args.activity_prefix,
    )
    gateway = ChatCompletionsGateway(settings)
    gateway.require_ready()
    sys.path.insert(0, str(CASES.parents[1] / "tests"))
    with args.report.open("x", encoding="utf-8") as output:
        report = ArtifactStudy(cases[args.case], gateway, output).run(switch=args.switch_to_demo)
    print(json.dumps(report["usage"]["overall"]))
    return int(not report["sample_complete"])


if __name__ == "__main__":
    raise SystemExit(main())
