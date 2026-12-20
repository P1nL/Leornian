"""Assessment's public read facade for committed evidence, including failed attempts."""

from leornian.modules.assessment.evidence_contracts import OwnedEvidence


class AssessmentEvidence:
    def __init__(self, connection, item_context):
        self.connection = connection
        self.item_context = item_context

    def covered_checks(self, actor, receipts):
        gates = self.connection.execute(
            "SELECT id,pack_id FROM assessment.concept_gates "
            "WHERE actor_id=%s AND id=ANY(%s) AND status IN ('passed','not_passed')",
            (actor.id, receipts),
        ).fetchall()
        coverage = self.item_context.gate_targets(actor, [gate["pack_id"] for gate in gates])
        return {gate["id"]: coverage.get(gate["pack_id"], []) for gate in gates}

    def failed_checks(self, actor):
        """Only finalized independent checks can contradict a previous formal pass."""
        return self.connection.execute(
            "SELECT DISTINCT ON (plan_id,plan_revision,node_key,dimension) "
            "plan_id,plan_revision,node_key,id,completed_at,dimension FROM ("
            "SELECT plan_id,plan_revision,node_key,id,completed_at,CASE WHEN "
            "policy_version='concept-gate.v1' THEN 'concept' ELSE 'execution' END AS dimension "
            "FROM assessment.concept_gates WHERE actor_id=%s AND status='not_passed' "
            "UNION ALL SELECT plan_id,plan_revision,node_key,id,completed_at,"
            "CASE WHEN kind='choice' THEN 'concept' ELSE 'execution' END "
            "FROM assessment.transfer_checks t WHERE actor_id=%s AND status='not_passed' "
            "AND NOT EXISTS (SELECT 1 FROM assessment.practice_assistance a WHERE "
            "a.actor_id=t.actor_id AND a.pack_id=t.candidate_pack_id AND a.slot=t.candidate_slot "
            "AND a.created_at<=t.completed_at) "
            "AND NOT EXISTS (SELECT 1 FROM assessment.practice_hints h WHERE "
            "h.actor_id=t.actor_id AND h.pack_id=t.candidate_pack_id AND h.slot=t.candidate_slot "
            "AND h.created_at<=t.completed_at)) checks "
            "ORDER BY plan_id,plan_revision,node_key,dimension,completed_at DESC,id",
            (actor.id, actor.id),
        ).fetchall()

    def assistance_before(self, actor, pack_id, slot, occurred_at):
        return [
            {**row, "created_at": row["created_at"].isoformat(), "id": str(row["id"])}
            for row in self.connection.execute(
                "SELECT id,assistance_kind,created_at FROM assessment.practice_assistance "
                "WHERE actor_id=%s AND pack_id=%s AND slot=%s AND created_at<=%s "
                "UNION ALL SELECT id,assistance_kind,created_at FROM assessment.practice_hints "
                "WHERE actor_id=%s AND pack_id=%s AND slot=%s AND created_at<=%s "
                "ORDER BY created_at,id",
                (actor.id, pack_id, slot, occurred_at, actor.id, pack_id, slot, occurred_at),
            ).fetchall()
        ]

    def question_signals(self, actor, pack_id, slot):
        """Read submitted answers and assistance in receipt order, without timing inferences."""
        key = (actor.id, pack_id, slot)
        attempts = self.connection.execute(
            "SELECT correct,created_at,'wrong_choice' AS error_type FROM assessment.choice_results "
            "WHERE actor_id=%s AND pack_id=%s AND slot=%s UNION ALL "
            "SELECT correct,created_at,profile_version FROM assessment.response_results "
            "WHERE actor_id=%s AND pack_id=%s AND slot=%s ORDER BY created_at", key * 2,
        ).fetchall()
        outcomes, errors = [], []
        for attempt in attempts:
            correct = attempt["correct"]
            outcome = "observed" if correct is None else "passed" if correct else "not_passed"
            outcomes.append(outcome)
            if correct is False:
                errors.append(attempt["error_type"])
        for table in ("python_attempts", "program_attempts"):
            rows = self.connection.execute(
                f"SELECT status,created_at FROM assessment.{table} "
                "WHERE actor_id=%s AND pack_id=%s AND slot=%s "
                "AND purpose IN ('training','gate') AND status<>'queued' ORDER BY attempt_number",
                key,
            ).fetchall()
            for row in rows:
                attempts.append(row)
                outcomes.append(row["status"])
                if row["status"] != "passed":
                    failure = "execution_error" if row["status"] == "error" else "case_mismatch"
                    errors.append(failure)
        if slot.startswith("assessment_") and not outcomes:
            gate = self.connection.execute(
                "SELECT result,completed_at FROM assessment.concept_gates WHERE actor_id=%s "
                "AND pack_id=%s AND status IN ('passed','not_passed') AND result IS NOT NULL",
                key[:2],
            ).fetchone()
            for result in gate["result"] if gate else []:
                if result.get("slot") == slot and "correct" in result:
                    attempts.append({"created_at": gate["completed_at"]})
                    outcomes.append("passed" if result["correct"] else "not_passed")
                    if not result["correct"]:
                        errors.append("wrong_choice")
        hints = self.connection.execute(
            "SELECT level FROM assessment.practice_hints WHERE actor_id=%s AND pack_id=%s "
            "AND slot=%s ORDER BY level", key,
        ).fetchall()
        revealed = self.connection.execute(
            "SELECT 1 FROM assessment.practice_assistance WHERE actor_id=%s AND pack_id=%s "
            "AND slot=%s", key,
        ).fetchone()
        first = None
        if attempts and outcomes[0] in {"passed", "not_passed"} and not self.assistance_before(
            actor, pack_id, slot, attempts[0]["created_at"],
        ):
            first = outcomes[0] == "passed"
        transfers = self.connection.execute(
            "SELECT status,opened_at FROM assessment.transfer_checks WHERE actor_id=%s "
            "AND candidate_pack_id=%s AND candidate_slot=%s AND status IN ('passed','not_passed') "
            "ORDER BY completed_at,id", key,
        ).fetchall()
        return {
            "first_independent_correct": first, "outcomes": outcomes, "error_types": errors,
            "hint_levels": [row["level"] for row in hints], "answer_revealed": bool(revealed),
            "independent_transfer": [
                row["status"] == "passed" for row in transfers if not self.assistance_before(
                    actor, pack_id, slot, row["opened_at"],
                )
            ],
        }

    def _pack_results(self, actor, pack_ids=None):
        def results(table, condition, *, pack="pack_id", order="completed_at"):
            # Table and column names are fixed by the assessment owner.
            scope = f"AND {pack}=ANY(%s) " if pack_ids is not None else ""
            params = (actor.id, pack_ids) if pack_ids is not None else (actor.id,)
            return self.connection.execute(
                f"SELECT * FROM assessment.{table} WHERE actor_id=%s {scope}"
                f"AND {condition} ORDER BY {order},id", params,
            )

        finished = "status IN ('passed','not_passed')"
        for row in results("concept_gates", finished):
            dimension = "concept" if row["policy_version"] == "concept-gate.v1" else "execution"
            yield row, "concept_gate", dimension, row["policy_version"], True
        for row in results("transfer_checks", finished, pack="candidate_pack_id"):
            yield row, "new_context_transfer", "transfer", row["policy_version"], True
        for row in results("choice_results", "TRUE", order="created_at"):
            yield row, "choice_practice", "concept", "choice-practice.v1", False
        for row in results("response_results", "TRUE", order="created_at"):
            yield row, "response_practice", "concept", row["profile_version"], False
        training = "purpose='training' AND status IN ('passed','not_passed','error')"
        for table in ("python_attempts", "program_attempts"):
            for row in results(table, training):
                policy = row.get("policy_version") or row["comparison_profile"]
                yield row, table.removesuffix("s"), "execution", policy, False

    @staticmethod
    def _outcome(row):
        if row.get("status"):
            return row["status"]
        if row.get("correct") is None:
            return "observed"
        return "passed" if row["correct"] else "not_passed"

    def course_activity(self, actor, plan_id, revision):
        """Project receipts without answer text, hidden tests or an assumption of independence."""
        packs = self.item_context.course_packs(actor, plan_id, revision)
        if not packs:
            return []
        ids = list(packs)
        covered = self.item_context.gate_targets(actor, ids)
        assistance = self.connection.execute(
            "SELECT id,pack_id,slot,assistance_kind,created_at,level "
            "FROM assessment.practice_hints "
            "WHERE actor_id=%s AND pack_id=ANY(%s) UNION ALL "
            "SELECT id,pack_id,slot,assistance_kind,created_at,NULL "
            "FROM assessment.practice_assistance "
            "WHERE actor_id=%s AND pack_id=ANY(%s) ORDER BY created_at,id",
            (actor.id, ids, actor.id, ids),
        )
        receipts = []
        first_help = {}
        for row in assistance:
            first_help.setdefault((row["pack_id"], row["slot"]), row["created_at"])
            receipts.append({
                "node_key": packs[row["pack_id"]], "receipt_id": row["id"],
                "occurred_at": row["created_at"], "kind": row["assistance_kind"],
                "level": row["level"],
            })
        for row, kind, dimension, _, formal in self._pack_results(actor, ids):
            pack_id = row.get("pack_id") or row["candidate_pack_id"]
            slot = row.get("slot") or row.get("candidate_slot")
            help_at = first_help.get((pack_id, slot))
            started = row.get("started_at") or row.get("opened_at") or row["created_at"]
            receipts.append({
                "node_key": packs[pack_id], "receipt_id": row["id"], "kind": kind,
                "occurred_at": row.get("completed_at") or row["created_at"],
                "outcome": self._outcome(row), "dimension": dimension,
                "independent": formal and (help_at is None or help_at > started),
                **({"covered_targets": covered[pack_id]}
                   if kind == "concept_gate" and pack_id in covered else {}),
            })
        return receipts

    def list(self, actor):
        facts = []
        context = self.item_context

        def pack_fact(row, kind, dimension, policy, formal):
            occurred_at = row.get("completed_at") or row["created_at"]
            pack_id = row.get("pack_id") or row.get("candidate_pack_id")
            if not pack_id:
                return
            slot = row.get("slot") or row.get("candidate_slot")
            provenance = context.for_pack(actor, pack_id)
            submitted_at = row.get("started_at") or row.get("opened_at") or row["created_at"]
            assistance = self.assistance_before(actor, pack_id, slot, submitted_at) if slot else []
            exposure = context.exposure_before(actor, pack_id, slot, submitted_at)
            if formal and row.get("exposures"):
                # Gate's captured exposure snapshot is the authority at admission time.
                exposure = [
                    {"key": fact["key"]} for fact in row["exposures"] if "key" in fact
                ]
            outcome = self._outcome(row)
            facts.append(OwnedEvidence(
                source_receipt=row["id"], evidence_kind=kind, dimension=dimension,
                outcome=outcome, occurred_at=occurred_at, pack_id=pack_id, slot=slot,
                policy_version=policy, assistance=assistance, exposure=exposure,
                independence="assisted" if assistance else (
                    "independent_gate" if formal and outcome in {"passed", "not_passed"}
                    else "practice"
                ), **provenance,
            ))

        for result in self._pack_results(actor):
            pack_fact(*result)
        for row in self.connection.execute(
            "SELECT * FROM assessment.attempts WHERE actor_id=%s "
            "AND status IN ('passed','not_passed','error') ORDER BY completed_at,id", (actor.id,),
        ).fetchall():
            facts.append(OwnedEvidence(
                source_receipt=row["id"], evidence_kind="baseline_execution", dimension="execution",
                outcome=row["status"], occurred_at=row["completed_at"], track_id=row["track_id"],
                item_version=row["item_version"], policy_version="baseline-three-cases.v1",
                independence="practice",
            ))
        return sorted(facts, key=lambda fact: (fact.occurred_at, str(fact.source_receipt)))
