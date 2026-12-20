"""Exercise planning, teaching, question supply and two independent exams for one learner."""

import argparse
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import get_args
from uuid import uuid4

from evaluations.artifact_study import ArtifactStudy, SampleFailure, require
from evaluations.generation_study import estimated_cost, generation_cases, pack_request
from evaluations.python_debugging_live import calls_for, usage
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.bootstrap.concept_gate import ConceptGate
from leornian.bootstrap.item_supply import ItemSupply
from leornian.bootstrap.knowledge import KnowledgeWorkflow
from leornian.bootstrap.services import GoalWorkflow
from leornian.modules.assessment.gate_contracts import GateRequest, GateSubmission
from leornian.modules.item_bank.supply import Packs
from leornian.modules.item_bank.supply_contracts import REVIEW_ROLES, ChoiceInput
from leornian.modules.knowledge.contracts import AdmitSource, SourceInput
from leornian.modules.learning.contracts import GoalInput, LessonRequestInput
from leornian.modules.tutor.contracts import PlanningInput, TeachingFocus
from leornian.modules.tutor.teaching_session_contracts import FinishTeachingNode
from leornian.platform.config import Settings
from leornian.platform.diagnostics import configure_logging
from leornian.platform.model_contracts import ChatProtocol
from leornian.shared_kernel.errors import BusinessError

COURSES = {
    "py_stock": {
        "title": "Python 库存筛选与汇总",
        "note": "库存规则笔记",
        "source_extension": "各项正缺口相加就是总补货量。sum([]) 的值是 0。",
        "goal": "我会读简单的 Python 3 列表，想用库存做纸上推演。第一节学按阈值筛选库存、"
                "计算逐项补货缺口，第二节在第一节基础上学汇总补货量。",
        "lesson": "讲清筛选与逐项补货，不提前讲汇总。",
        "question": "我有点搞不清筛选和计算缺口的区别，用一句话帮我区分。",
        "retake": "可用不同位置的阈值、反推输入或核对错误的补货清单。",
        "next": "沿用刚才的补货场景，这节怎么把各项缺口汇总起来？",
    },
    "java_fares": {
        "title": "Java 票价换算与合计",
        "note": "车票换算笔记",
        "source_extension": "多张票的总价先用整数分求和，再换算为元。假定合计在 int 范围内。",
        "goal": "我认识 Java 的 int 和 double，想用车票做纸上推演。第一节学单张票的分转元、"
                "整数除法与取余，第二节在此基础上学多张票先按分合计再换算。",
        "lesson": "讲清单张票的整数除法、取余和类型转换时机，先不讲多票合计。",
        "question": "为什么右边是两个 int 相除，左边写 double 也可能丢掉小数？请简短解释。",
        "retake": "可以考察反推原票价、检查错误标价或判断两种显示结果何时一致。",
        "next": "如果要一起买三张票，怎样合计才能避免过早丢掉零头？",
    },
}
PLAN_REQUEST = (
    "只安排两节课，每节 20 分钟。只读代码，不运行，不安装环境。"
    "请将我保存的《{note}》作为两节的参考来源，"
    "在每个节点的 source_refs 中引用这条笔记的实际版本。这是参考笔记，不指定教材。"
    "需求已完整，请现在制定路线。"
)


def totals(calls, rates):
    sent = [call for call in calls if call["dispatched_at"] is not None]
    counts = usage(sent)
    elapsed = [(call.get("model_timing") or {}).get("duration_seconds") for call in sent]
    reasoning = [call["tokens"].get("reasoning") for call in sent]
    counts.update(
        reasoning=sum(reasoning) if None not in reasoning else None,
        model_wait_seconds=round(sum(elapsed), 2) if None not in elapsed else None,
        unknown=sum(call["status"] in {"dispatching", "unknown"} for call in sent),
    )
    if rates:
        counts["estimated_cost"] = estimated_cost(sent, rates)
    return counts


class LearningPath(ArtifactStudy):
    def __init__(
        self, gateway, output, rates=None, *, course="py_stock", practice_entry="artifact",
    ):
        self.script = COURSES[course]
        case = {**generation_cases()[course], "component": "ChoiceAnswer"}
        super().__init__(case, gateway, output)
        self.goals = GoalWorkflow(self.database)
        self.supply = ItemSupply(self.database, gateway.settings)
        self.gates = ConceptGate(self.database, gateway.settings)
        self.rates = rates
        self.report.update(
            scope="learning_path", fixture=f"learning_path:{course}", operations=[], packs=[],
            exams=[], exercises=[], rates_per_million=rates, answers="scripted_from_published_keys",
            practice_entry=practice_entry, effort=gateway.settings.model_reasoning_effort,
        )
        component = self.report.pop("expected_component")
        if practice_entry == "artifact":
            self.report["expected_artifact_kinds"] = ["knowledge_check", "learning_composition"]
            self.report["composition_component"] = component

    def save(self):
        groups = {"teaching": [call for run in self.report["runs"] for call in run["calls"]]}
        for operation in self.report["operations"]:
            groups.setdefault(operation["group"], []).extend(operation["calls"])
        calls = [call for group in groups.values() for call in group]
        require(len({call["id"] for call in calls}) == len(calls), "duplicate_call")
        self.report["by_stage"] = {k: totals(v, self.rates) for k, v in groups.items()}
        self.report["overall"] = totals(calls, self.rates)
        if self.report["overall"]["unknown"]:
            self.report["recorded_only"] = totals(
                [call for call in calls if call["status"] == "result_recorded"], self.rates,
            )
        super().save()

    def execute(self, group, label, run_id, delivery_id=None):
        entry = {"group": group, "id": label, "run": str(run_id), "calls": []}
        self.report["operations"].append(entry)
        self.save()
        handoff = group == "planning"
        while True:
            try:
                self.loop.run(run_id)
            finally:
                run = self.tutor.get(self.token, run_id)
                entry.update(status=run.status, error=run.error_code,
                             calls=calls_for(self.database, run_id))
                if delivery_id:
                    task = self.tutor.delivery_task(self.token, delivery_id)
                    entry.update(delivery=task.status, reason=task.reason_code)
                self.save()
            if (handoff and entry.get("delivery") == "waiting_dependency"
                    and run.error_code == "material_pending" and entry["calls"]
                    and entry["calls"][-1]["stage"] == "delivery_review.v1"
                    and all(call["status"] == "result_recorded" for call in entry["calls"])):
                handoff = False
                self.tutor.resume_delivery(self.token, delivery_id)
                continue
            if (group == "generation" and run.status == "failed"
                    and run.error_code == "invalid_item_output" and len(entry["calls"]) == 1
                    and entry["calls"][0]["status"] == "result_recorded"):
                self.supply.repair_stage(self.token, self.pack_id)
                entry["repair"] = run.error_code
                continue
            if run.status != "queued":
                break
        print(group, label, run.status, len(entry["calls"]), flush=True)
        require(run.status == "succeeded" and (not delivery_id or entry["delivery"] == "accepted"),
                f"{group}_{label}_incomplete")

    def plan_course(self):
        learner = self.goals.create_session("Synthetic course learner")
        self.token, self.actor = learner.token, learner.actor
        goal = self.script["goal"] + PLAN_REQUEST.format(note=self.script["note"])
        job = self.goals.submit(self.token, str(uuid4()), GoalInput(
            title=self.script["title"], motivation=goal,
        ))
        with self.database.transaction(snapshot=True) as conn:
            event = conn.execute("SELECT event_id FROM platform.outbox WHERE job_id=%s",
                                 (job.job_id,)).fetchone()
        self.goals.process_goal(event["event_id"])
        goal_id = self.goals.job(self.token, job.job_id).result_ref
        knowledge = KnowledgeWorkflow(self.database)
        source = knowledge.create(self.token, goal_id, str(uuid4()), SourceInput(
            title=self.script["note"], source_url=f"https://fixture.invalid/{self.case['course']}",
            excerpt=self.case["source"] + self.script["source_extension"],
        ))
        knowledge.admit(self.token, source.id, AdmitSource(
            expected_revision=1, valid_until=datetime.now(UTC) + timedelta(days=1),
        ))
        self.cid = self.tutor.conversation(self.token, goal_id).id
        self.report["conversation"] = str(self.cid)
        accepted = self.tutor.submit_plan(self.token, self.cid, str(uuid4()), PlanningInput(
            text=goal, expected_revision=0, discussion=True, response_language="zh",
        ))
        self.execute("planning", "route", accepted.run_id, accepted.delivery_task_id)
        plans = self.goals.snapshot(self.token).plans
        require(len(plans) == 1, "missing_route")
        plan = plans[0]
        route = plan.latest.document.nodes
        self.report["route"] = [{"key": n.key, "title": n.title, "minutes": n.estimated_minutes,
                                 "source": any(s.source_id == source.id and s.revision == 1
                                               for s in n.source_refs)} for n in route]
        require(len(route) == 2 and all(n["source"] and n["minutes"] == 20
                                       for n in self.report["route"]), "route_mismatch")
        self.tutor.confirm_plan(self.token, plan.id, plan.latest.revision)
        self.focus = TeachingFocus(kind="node", plan_id=plan.id, node_key=route[0].key,
                                   expected_plan_revision=plan.latest.revision)
        self.case["course"] = route[0].key
        self.open_session()

    def teach(self):
        request = LessonRequestInput(
            node_key=self.focus.node_key, expected_plan_revision=self.focus.expected_plan_revision,
            instruction="根据笔记简明" + self.script["lesson"] + "每节引用笔记。",
        )
        lesson = self.tutor.submit_lesson(self.token, self.focus.plan_id, str(uuid4()), request)
        self.execute("lesson", self.focus.node_key, lesson.run_id, lesson.delivery_task_id)
        self.deliver("explain", self.ask(self.script["question"]))

    def publish(self, *, retake, predecessor=None, gate_feedback=None):
        instruction = self.case["instruction"]
        if gate_feedback:
            instruction += (
                "根据独立性检查修订本版考核。沿用原练习并考虑学员已看到的完整反馈，"
                "考核须作出此前题目、讲解和反馈均未直接给出的新决策。"
            )
        elif retake:
            instruction += (
                "这是复考。换一组全新练习和独立决策，避免重复已经见过的解法和选项。"
                + self.script["retake"]
            )
        else:
            instruction += "两道练习使用不同标题。正式考核须结合新输入做独立决策。"
        # Count revisions of this submission separately from its published predecessor.
        for revision in range(3):
            data = pack_request({**self.case, "instruction": instruction}, predecessor)
            if gate_feedback and revision == 0:
                data = data.model_copy(update={"gate_feedback_id": gate_feedback})
            accepted = self.supply.submit(self.token, self.focus.plan_id, str(uuid4()), data)
            self.pack_id = accepted.pack_id
            entry = {"id": str(self.pack_id), "retake": retake, "predecessor": predecessor}
            self.report["packs"].append(entry)
            pack = self.supply.get(self.token, self.pack_id)
            while pack.pending_run_id:
                self.execute("generation", pack.pending_role, pack.pending_run_id)
                pack = self.supply.get(self.token, self.pack_id)
            generation = self.supply.generation(self.token, pack.id)
            entry.update(status=pack.status, blind=pack.blind_passed, passed=pack.passed_roles,
                         authored=generation.authored_slots, retained=generation.reused_slots)
            self.save()
            if pack.status == "changes_required" and revision < 2:
                predecessor = pack.id
                continue
            require(pack.status == "ready" and pack.blind_passed
                    and set(pack.passed_roles) == set(REVIEW_ROLES), "pack_not_qualified")
            published = self.supply.publish(self.token, pack.id)
            entry["status"] = published.status
            require(published.status == "published", "pack_not_published")
            break

    def question(self, slot):
        # Only the synthetic student selects scripted options. No key enters a tutor request.
        with self.database.transaction(snapshot=True) as conn:
            doc = Packs(conn).published_document(self.actor, self.pack_id)
            return next(item for item in doc.items if item.slot == slot)

    def select_key(self, slot, correct=True):
        item = self.question(slot)
        return next(option.key for option in item.options
                    if (option.key == item.correct_key) == correct)

    def practice(self, slot, *, correct):
        title = self.question(slot).title
        self.case.update(
            slot=slot, correct=correct, answer={"selected_key": self.select_key(slot, correct)},
            request=f"请从题库给我单选练习《{title}》，用可点选、提交和查看反馈的工件，只给这一道。"
                    "我想独立作答，请先别透露答案。",
        )
        inventory = {"before": self.unseen_slots()}
        require(slot in inventory["before"], "no_unseen_practice")
        self.report["practice_pool"] = inventory
        self.exercise(allow_native_choice=True)
        self.report["exercises"].append({
            "pack": str(self.pack_id), "pool": inventory, "entry": "artifact",
            **{key: self.report.pop(key) for key in
               ("artifact", "artifact_kind", "component_id", "slot", "correct", "result",
                "intent", "trigger")},
        })
        self.report.pop("practice_pool")
        self.save()

    def remediate(self):
        snapshot = self.goals.snapshot(self.token)
        assigned = [item for item in snapshot.remediations if item.pack_id == self.pack_id]
        require(len(assigned) == 1 and not snapshot.node_progress, "missing_remediation")
        task = assigned[0]
        question = self.supply.remediation(self.token, task.id)
        require(question.slot == "remediation_1", "wrong_remediation")
        result = self.supply.answer(self.token, self.pack_id, str(uuid4()), ChoiceInput(
            slot=question.slot, selected_key=self.select_key(question.slot),
        ))
        snapshot = self.goals.snapshot(self.token)
        require(result.correct and not snapshot.node_progress and any(
            item.id == task.id and item.status == "passed" for item in snapshot.remediations
        ), "remediation_not_recorded")
        self.report["remediation"] = {"id": str(task.id), "result": str(result.id),
                                      "passed": True, "progress": False}

    def train_in_bank(self, *, first_error=False):
        inventory = {"pack": str(self.pack_id), "before": self.unseen_slots()}
        exercises = self.supply.practice(self.token, self.pack_id)
        inventory["after_delivery"] = self.unseen_slots()
        self.report.setdefault("bank_openings", []).append(inventory)
        slots = sorted(item.slot for item in exercises.questions)
        require(slots == ["practice_1", "practice_2"] and not inventory["after_delivery"],
                "invalid_training_exposure")
        for slot in slots:
            correct = not (slot == "practice_1" and first_error)
            result = self.supply.answer(self.token, self.pack_id, str(uuid4()), ChoiceInput(
                slot=slot, selected_key=self.select_key(slot, correct),
            ))
            self.report["exercises"].append({
                "pack": str(self.pack_id), "entry": "bank", "slot": slot,
                "correct": result.correct, "result": str(result.id),
            })
            require(result.correct == correct, "unexpected_training_result")
            if not correct:
                self.remediate()
        require(not self.goals.snapshot(self.token).node_progress, "early_progress")
        self.save()

    def exam(self, *, retake):
        gate = self.gates.request(self.token, self.pack_id, str(uuid4()), GateRequest(
            expected_plan_revision=self.focus.expected_plan_revision,
        ))
        record = {"id": str(gate.id), "pack": str(self.pack_id), "retake": retake}
        self.report["exams"].append(record)
        self.execute("independence", "retake" if retake else "initial", gate.relation_run_id)
        ready = self.gates.view(self.token, gate.id)
        record.update(status=ready.gate.status, reason=ready.gate.error_code)
        require(not ready.questions and not ready.results, "early_exam_exposure")
        if ready.gate.status == "blocked" and ready.gate.error_code == "assessment_not_independent":
            return gate.id
        require(ready.gate.status == "ready", "exam_not_ready")
        started = self.gates.start(self.token, gate.id)
        require(len(started.questions) == 2 and not started.results, "wrong_exam")
        graded = self.gates.submit(self.token, gate.id, str(uuid4()), GateSubmission(answers=[
            {"slot": item.slot, "selected_key": self.select_key(
                item.slot, correct=retake or item.slot == "assessment_1",
            )} for item in started.questions
        ]))
        progress = self.goals.snapshot(self.token).node_progress
        record.update(status=graded.gate.status, progress=len(progress),
                      correct=[result.correct for result in graded.results])
        by_slot = {result.slot: result.correct for result in graded.results}
        require(len(graded.results) == 2 and by_slot == {
            "assessment_1": True, "assessment_2": retake,
        }, "incorrect_grading")
        if retake:
            require(graded.gate.status == "passed" and len(progress) == 1
                    and progress[0].evidence_gate_id == gate.id
                    and progress[0].node_key == self.focus.node_key, "wrong_progress")
        else:
            require(graded.gate.status == "not_passed" and not progress, "early_progress")
        self.save()
        return None

    def next_node(self):
        turn = self.deliver("wrap_up", self.ask("请简短总结这节课，我确认结束本节点。"))
        state = self.sessions.get(self.token, self.cid)
        require(state.node_window and state.node_window.next_step == "wrap_up"
                and state.node_window.after_turn_id == turn.id, "finish_not_offered")
        state = self.sessions.command(self.token, self.cid, FinishTeachingNode(
            action="finish_node", focus=self.focus, after_turn_id=turn.id,
            expected_session_revision=state.revision, client_action_id=uuid4(),
        ))
        require(state.focus.node_key == self.report["route"][1]["key"], "wrong_next_node")
        self.focus = state.focus
        self.case["course"] = self.focus.node_key
        self.deliver("next_node", self.ask(self.script["next"]))

    def run(self):
        try:
            self.plan_course()
            self.teach()
            self.publish(retake=False)
            if self.report["practice_entry"] == "bank":
                self.train_in_bank(first_error=True)
            else:
                self.practice("practice_1", correct=False)
                self.remediate()
                self.practice("practice_2", correct=True)
            require(not self.unseen_slots(), "exposed_practice_still_available")
            for retake in (False, True):
                if retake:
                    self.publish(retake=True)
                    self.train_in_bank()
                feedback = self.exam(retake=retake)
                if feedback:
                    self.publish(retake=retake, predecessor=self.pack_id, gate_feedback=feedback)
                    self.train_in_bank()
                    require(not self.exam(retake=retake), "revision_not_independent")
            self.next_node()
            self.report["sample_complete"] = True
        except (SampleFailure, BusinessError) as error:
            self.report["stopped_at"] = getattr(error, "code", str(error))
        finally:
            if hasattr(self, "actor"):
                with self.database.transaction(snapshot=True) as conn:
                    self.report["teaching_supply_tasks"] = conn.execute(
                        "SELECT count(*) AS total FROM item_bank.supply_tasks "
                        "WHERE actor_id=%s AND origin_run_id IS NOT NULL", (self.actor.id,),
                    ).fetchone()["total"]
            self.save()
        return self.report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--course", choices=COURSES, default="py_stock")
    parser.add_argument("--effort", choices=("low", "high", "max"), default="")
    parser.add_argument("--protocol", choices=get_args(ChatProtocol), default="openai_responses")
    parser.add_argument("--practice-entry", choices=("artifact", "bank"), default="artifact")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--rates", type=float, nargs=4)
    args = parser.parse_args()
    configure_logging("learning-path")
    settings = Settings(
        database_url=os.environ["LEORNIAN_TEST_DATABASE_URL"],
        model_configuration_mode="development", model_name=args.model,
        model_reasoning_effort=args.effort,
        model_protocol=args.protocol, delivery_enabled=True, course_context_prewarm=False,
    )
    gateway = ChatCompletionsGateway(settings)
    gateway.require_ready()
    with args.report.open("x", encoding="utf-8") as output:
        report = LearningPath(gateway, output, args.rates, course=args.course,
                              practice_entry=args.practice_entry).run()
    print(report.get("stopped_at", "complete"), report["overall"])
    return 2 if report["overall"]["unknown"] else int(not report["sample_complete"])


if __name__ == "__main__":
    raise SystemExit(main())
