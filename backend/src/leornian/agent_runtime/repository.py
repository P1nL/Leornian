from __future__ import annotations

import json
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb

from leornian.agent_runtime.contracts import Lease, Receipt, Run, StoredCall, ToolActivity
from leornian.agent_runtime.tools import LEGACY_TOOLS, contracts
from leornian.agent_runtime.visible_thinking import VisibleThinking
from leornian.shared_kernel.errors import BusinessError

RUN_COLUMNS = (
    "r.id, r.scope_id AS conversation_id, r.input_ref AS turn_id, r.status, "
    "r.cancel_requested, r.error_code, r.created_at, r.completed_at, "
    "CASE r.policy_version WHEN 'planner.v1' THEN 'planning' WHEN 'lesson.v1' THEN 'lesson' "
    "WHEN 'tutor.v1' THEN 'teaching' WHEN 'gate_relation.v1' THEN 'gate' "
    "WHEN 'transfer_relation.v1' THEN 'transfer' "
    "WHEN 'evaluation.v1' THEN 'evaluation' "
    "WHEN 'artifact.v1' THEN 'artifact' "
    "WHEN 'material_check.v1' THEN 'material_check' "
    "ELSE 'item_supply' END AS purpose, "
    "(SELECT count(*) FROM runtime.tool_invocations t WHERE t.run_id = r.id) AS tool_count, "
    "((r.status = 'blocked_unknown' OR (r.status='failed' "
    "AND r.policy_version='gate_relation.v1' AND r.error_code='invalid_relation_batch')) "
    "AND EXISTS (SELECT 1 FROM runtime.external_calls c "
    "WHERE c.run_id = r.id AND c.status = 'result_recorded' AND NOT c.applied) "
    "AND NOT r.cancel_requested) AS can_resume"
)


class Runs:
    def __init__(self, connection: Connection):
        self.connection = connection

    def create(
        self,
        actor_id: UUID,
        conversation_id: UUID,
        turn_id: UUID,
        digest: str,
        policy_version: str = "tutor.v1",
        tools: tuple[str, ...] | None = None,
        configuration_scope: str = "user",
        frozen_tools: dict | None = None,
    ) -> Run:
        run_id = uuid4()
        self.connection.execute(
            "INSERT INTO runtime.runs(id, actor_id, scope_id, input_ref, "
            "session_digest, policy_version, tool_contracts, model_configuration_scope) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                run_id,
                actor_id,
                conversation_id,
                turn_id,
                digest,
                policy_version,
                Jsonb(
                    frozen_tools if frozen_tools is not None else contracts(
                        tools
                        if tools is not None
                        else LEGACY_TOOLS
                        if policy_version == "tutor.v1"
                        else ()
                    )
                ),
                configuration_scope,
            ),
        )
        self.connection.execute("INSERT INTO runtime.wakeups(run_id) VALUES (%s)", (run_id,))
        return self.get(actor_id, run_id)

    def configuration_scope(self, run_id):
        return self.connection.execute(
            "SELECT model_configuration_scope FROM runtime.runs WHERE id=%s", (run_id,)
        ).fetchone()["model_configuration_scope"]

    def admission_snapshot(self, actor_id, run_id):
        return self.connection.execute(
            "SELECT id,actor_id,scope_id,input_ref,session_digest,policy_version,"
            "model_configuration_scope,tool_contracts FROM runtime.runs "
            "WHERE id=%s AND actor_id=%s", (run_id, actor_id),
        ).fetchone()

    def calibration(self, endpoint, model, stage):
        rows = self.connection.execute(
            "SELECT (usage->>'prompt_tokens')::numeric/"
            "(policy_snapshot->>'estimated_input_tokens')::numeric AS ratio "
            "FROM runtime.external_calls WHERE endpoint=%s AND request->>'model'=%s "
            "AND policy_snapshot->>'stage'=%s AND status='result_recorded' "
            "AND jsonb_typeof(usage->'prompt_tokens')='number' "
            "AND (usage->>'prompt_tokens')::numeric>0 "
            "AND (policy_snapshot->>'estimated_input_tokens')::numeric>0 "
            "ORDER BY recorded_at DESC LIMIT 16",
            (endpoint, model, stage),
        ).fetchall()
        return max(float(row["ratio"]) for row in rows) if rows else 1.0

    def get(self, actor_id: UUID, run_id: UUID) -> Run:
        row = self.connection.execute(
            f"SELECT {RUN_COLUMNS} FROM runtime.runs r WHERE r.id = %s AND r.actor_id = %s",
            (run_id, actor_id),
        ).fetchone()
        if row is None:
            raise BusinessError("not_found", "Teaching run not found.")
        return Run(**row)

    def list(self, actor_id: UUID) -> list[Run]:
        rows = self.connection.execute(
            f"SELECT {RUN_COLUMNS} FROM runtime.runs r WHERE r.actor_id = %s "
            "ORDER BY r.created_at DESC, r.id DESC LIMIT 100",
            (actor_id,),
        ).fetchall()
        return [Run(**row) for row in rows]

    def for_turn(self, actor_id: UUID, turn_id: UUID) -> Run:
        row = self.connection.execute(
            "SELECT id FROM runtime.runs WHERE input_ref = %s AND actor_id = %s",
            (turn_id, actor_id),
        ).fetchone()
        return self.get(actor_id, row["id"])

    def turn_run_ids(self, actor_id: UUID, conversation_id: UUID) -> dict[UUID, UUID]:
        rows = self.connection.execute(
            "SELECT id,input_ref FROM runtime.runs WHERE actor_id=%s AND scope_id=%s",
            (actor_id, conversation_id),
        ).fetchall()
        return {row["input_ref"]: row["id"] for row in rows}

    def active(self, conversation_id: UUID) -> bool:
        return (
            self.connection.execute(
                "SELECT id FROM runtime.runs WHERE scope_id = %s "
                "AND status IN ('queued', 'running', 'blocked_unknown')",
                (conversation_id,),
            ).fetchone()
            is not None
        )

    def foreground(self, actor_id, conversation_id):
        row = self.connection.execute(
            "SELECT id FROM runtime.runs WHERE actor_id=%s AND scope_id=%s "
            "AND status IN ('queued','running','blocked_unknown') LIMIT 1",
            (actor_id, conversation_id),
        ).fetchone()
        return self.get(actor_id, row["id"]) if row else None

    def actor_active(self, actor_id):
        return (
            self.connection.execute(
                "SELECT id FROM runtime.runs WHERE actor_id=%s "
                "AND status IN ('queued','running','blocked_unknown') LIMIT 1",
                (actor_id,),
            ).fetchone()
            is not None
        )

    def lock(self, run_id: UUID) -> dict | None:
        return self.connection.execute(
            "SELECT *, lease_until > now() AS lease_valid FROM runtime.runs "
            "WHERE id = %s FOR UPDATE",
            (run_id,),
        ).fetchone()

    def actor_pending(self, actor_id):
        return self.connection.execute(
            "SELECT id,status,policy_version FROM runtime.runs WHERE actor_id=%s "
            "AND status IN ('queued','running','blocked_unknown') ORDER BY created_at LIMIT 1",
            (actor_id,),
        ).fetchone()

    def claim(self, row: dict, seconds: int) -> Lease:
        lease = Lease(run_id=row["id"], token=uuid4())
        self.connection.execute(
            "UPDATE runtime.runs SET status = 'running', lease_token = %s, "
            "lease_until = now() + make_interval(secs => %s), error_code = NULL WHERE id = %s",
            (lease.token, seconds, row["id"]),
        )
        return lease

    def finish(self, run_id: UUID, status: str, code: str | None = None) -> None:
        if status in {"failed", "cancelled"}:
            self.connection.execute(
                "UPDATE runtime.external_calls SET status = 'not_sent' "
                "WHERE run_id = %s AND status = 'prepared'",
                (run_id,),
            )
        self.connection.execute(
            "UPDATE runtime.runs SET status = %s, error_code = %s, lease_token = NULL, "
            "lease_until = NULL, completed_at = CASE WHEN %s = 'blocked_unknown' "
            "THEN NULL ELSE now() END WHERE id = %s",
            (status, code, status, run_id),
        )

    def messages(self, run_id: UUID, messages: list[dict]) -> None:
        self.connection.execute(
            "UPDATE runtime.runs SET messages = %s WHERE id = %s",
            (Jsonb(messages), run_id),
        )

    def protocol_history(self, actor_id: UUID, turn_ids: list[UUID]) -> dict:
        """Private protocol data from accepted teaching authors, never quality reviewers."""
        if not turn_ids:
            return {}
        rows = self.connection.execute(
            "SELECT DISTINCT ON (r.input_ref) r.input_ref,c.response_body,c.request "
            "FROM runtime.runs r JOIN runtime.external_calls c ON c.run_id=r.id "
            "WHERE r.actor_id=%s AND r.input_ref=ANY(%s) AND r.status='succeeded' "
            "AND c.status='result_recorded' AND c.applied "
            "AND COALESCE(c.policy_snapshot->>'stage',r.policy_version) "
            "IN ('tutor.v1','artifact.v1') "
            "ORDER BY r.input_ref,c.step DESC",
            (actor_id, turn_ids),
        ).fetchall()
        history = {}
        for row in rows:
            # The approved author's final input contains every same-turn tool exchange.
            # Stop before user/system input rather than copying its old selected history.
            tail = []
            for message in reversed(row["request"]["messages"]):
                if message["role"] not in {"assistant", "tool"}:
                    break
                tail.insert(0, message)
            message = json.loads(row["response_body"])["choices"][0]["message"]
            history[row["input_ref"]] = tail + [
                {
                    "role": "assistant",
                    "content": message.get("content"),
                    "reasoning_content": message.get("reasoning_content"),
                }
            ]
        return history

    def visible_thinking(self, actor_id: UUID, turn_ids: list[UUID]) -> dict[str, str]:
        """Read old accepted authors through the same filter, without replaying calls."""
        if not turn_ids:
            return {}
        rows = self.connection.execute(
            "SELECT DISTINCT ON (r.input_ref) r.input_ref,c.response_body,c.request "
            "FROM runtime.runs r JOIN runtime.external_calls c ON c.run_id=r.id "
            "WHERE r.actor_id=%s AND r.input_ref=ANY(%s) AND r.status='succeeded' "
            "AND c.status='result_recorded' AND c.applied AND c.response_body IS NOT NULL "
            "AND COALESCE(c.policy_snapshot->>'stage',r.policy_version) "
            "IN ('tutor.v1','planner.v1') ORDER BY r.input_ref,c.step DESC",
            (actor_id, turn_ids),
        ).fetchall()
        result = {}
        for row in rows:
            message = json.loads(row["response_body"])["choices"][0]["message"]
            text = message.get("reasoning_content")
            if not isinstance(text, str):
                continue
            parts = []
            thinking = VisibleThinking(parts.append, messages=row["request"].get("messages", ()))
            thinking.feed(text)
            thinking.finish()
            if parts:
                result[str(row["input_ref"])] = "".join(parts)
        return result

    def bind_sources(self, run_id: UUID, refs: list[dict]) -> None:
        self.connection.execute(
            "UPDATE runtime.runs SET context_refs = %s WHERE id = %s",
            (Jsonb(refs), run_id),
        )

    def latest(self, run_id: UUID) -> StoredCall | None:
        row = self.connection.execute(
            "SELECT id, step, status, endpoint, request, response_body, http_status, applied, "
            "policy_snapshot, context_manifest "
            "FROM runtime.external_calls WHERE run_id = %s ORDER BY step DESC LIMIT 1",
            (run_id,),
        ).fetchone()
        return StoredCall(**row) if row else None

    def first(self, run_id: UUID) -> StoredCall | None:
        row = self.connection.execute(
            "SELECT id, step, status, endpoint, request, response_body, http_status, applied, "
            "policy_snapshot, context_manifest "
            "FROM runtime.external_calls WHERE run_id=%s AND step=1",
            (run_id,),
        ).fetchone()
        return StoredCall(**row) if row else None

    def previous_course_journal(self, run, turn_id, phase, endpoint, manifest):
        from leornian.agent_runtime.course_journal import JOURNAL_LAYOUT

        binding = {key: manifest.get(key) for key in (
            "focus", "plan_binding", "teaching_session", "sources", "model_binding",
            "course_quote_policy_revision",
        )}
        return self.connection.execute(
            "SELECT c.id, r.input_ref::text AS turn_id, "
            "c.request - 'messages' - 'max_tokens' AS options, "
            "(SELECT jsonb_agg(part ORDER BY pos) FROM jsonb_array_elements(c.request->'messages') "
            "WITH ORDINALITY AS item(part,pos) "
            "WHERE pos <= 2+(c.context_manifest->'course_journal'->>'frames')::int) AS messages "
            "FROM runtime.runs r JOIN runtime.external_calls c ON c.run_id=r.id "
            "WHERE r.actor_id=%s AND r.scope_id=%s AND r.input_ref=%s AND r.id<>%s "
            "AND r.status='succeeded' AND c.status='result_recorded' AND c.applied "
            "AND c.http_status=200 AND c.endpoint=%s AND c.context_manifest->>'course_phase'=%s "
            "AND c.context_manifest->>'course_prompt_layout'=%s "
            "AND NOT EXISTS (SELECT FROM jsonb_each(%s::jsonb) b "
            "WHERE coalesce(c.context_manifest->b.key,'null'::jsonb) <> b.value) "
            "ORDER BY c.created_at DESC LIMIT 1",
            (run["actor_id"], run["scope_id"], turn_id, run["id"], endpoint, phase,
             JOURNAL_LAYOUT, Jsonb(binding)),
        ).fetchone()

    def new_history_cut(self, actor_id, conversation_id, binding, turn_ids):
        if not turn_ids:
            return None
        return self.connection.execute(
            "SELECT r.input_ref::text AS turn_id,c.context_manifest->'teaching_checkpoint' "
            "AS checkpoint FROM runtime.runs r JOIN runtime.external_calls c ON c.run_id=r.id "
            "WHERE r.actor_id=%s AND r.scope_id=%s AND r.input_ref=ANY(%s::uuid[]) "
            "AND r.status='succeeded' AND c.status='result_recorded' AND c.applied "
            "AND c.http_status=200 AND c.context_manifest->'learning_memory'->'binding'=%s "
            "AND c.context_manifest#>>'{conversation_history_compaction,reason}' "
            "IN ('pressure','overflow') ORDER BY c.dispatched_at DESC,c.step DESC LIMIT 1",
            (actor_id, conversation_id, turn_ids, Jsonb(binding)),
        ).fetchone()

    def course_history_boundary(self, run, binding, channel):
        # A cutoff chosen for another model or context window is not a learner checkpoint.
        row = self.connection.execute(
            "SELECT c.context_manifest->'conversation_history_compaction' AS boundary "
            "FROM runtime.runs r JOIN runtime.external_calls c ON c.run_id=r.id "
            "WHERE r.actor_id=%s AND r.scope_id=%s "
            "AND (r.id=%s OR c.dispatched_at<=%s) AND c.status='result_recorded' "
            "AND c.http_status=200 AND c.context_manifest ? 'conversation_history_compaction' "
            "AND c.context_manifest->'learning_memory'->'binding'=%s "
            "AND c.endpoint=%s AND c.request->>'model'=%s "
            "AND COALESCE(c.policy_snapshot#>>'{course_channel,protocol}',"
            "split_part(c.request->>'_wire_protocol','.',1),'chat_completions')=%s "
            "AND (c.policy_snapshot->>'context_window')::bigint IS NOT DISTINCT FROM %s::bigint "
            "ORDER BY (c.context_manifest#>>'{conversation_history_compaction,completed_at}')"
            "::timestamptz DESC,c.context_manifest#>>'{conversation_history_compaction,"
            "through_turn_id}' DESC,c.dispatched_at DESC LIMIT 1",
            (run["actor_id"], run["scope_id"], run["id"], run["created_at"],
             Jsonb(binding), *channel),
        ).fetchone()
        return row["boundary"] if row else None

    def receipts(self, run_id):
        return self.connection.execute(
            "SELECT id,step,response_body FROM runtime.external_calls WHERE run_id=%s "
            "AND response_body IS NOT NULL ORDER BY step",
            (run_id,),
        ).fetchall()

    def repair(self, row, digest, messages, call):
        self.connection.execute(
            "UPDATE runtime.runs SET repair_base_messages=COALESCE(repair_base_messages,messages),"
            "messages=%s,session_digest=%s WHERE id=%s",
            (Jsonb(messages), digest, row["id"]),
        )
        if call:
            self.applied(
                call.id
            )  # Invalid known data consumed as invalid, never as a passing result.
        self.resume(row["id"])

    def prepare(
        self, run_id: UUID, endpoint: str, request: dict, policy=None, manifest=None
    ) -> StoredCall:
        latest = self.latest(run_id)
        call_id = uuid4()
        self.connection.execute(
            "INSERT INTO runtime.external_calls(id, run_id, step, status, endpoint, request, "
            "policy_snapshot,context_manifest) VALUES (%s,%s,%s,'prepared',%s,%s,%s,%s)",
            (
                call_id,
                run_id,
                latest.step + 1 if latest else 1,
                endpoint,
                Jsonb(request),
                Jsonb(policy or {}),
                Jsonb(manifest or {}),
            ),
        )
        return self.latest(run_id)

    def prepare_operation(self, actor_id, operation_ref, endpoint, request, policy, manifest):
        self.connection.execute(
            "INSERT INTO runtime.external_calls"
            "(id,actor_id,operation_ref,step,status,endpoint,request,"
            "policy_snapshot,context_manifest) "
            "VALUES (%s,%s,%s,1,'prepared',%s,%s,%s,%s)",
            (
                uuid4(),
                actor_id,
                operation_ref,
                endpoint,
                Jsonb(request),
                Jsonb(policy),
                Jsonb(manifest),
            ),
        )
        return self.operation(operation_ref)

    def operation(self, operation_ref):
        row = self.connection.execute(
            "SELECT id,step,status,endpoint,request,response_body,http_status,applied,"
            "policy_snapshot,context_manifest FROM runtime.external_calls WHERE operation_ref=%s",
            (operation_ref,),
        ).fetchone()
        return StoredCall(**row) if row else None

    def dispatch(self, call_id: UUID) -> bool:
        return (
            self.connection.execute(
                "UPDATE runtime.external_calls SET status = 'dispatching', dispatched_at = now() "
                "WHERE id = %s AND status = 'prepared' RETURNING id",
                (call_id,),
            ).fetchone()
            is not None
        )

    def skip_prepared(self, call_id):
        self.connection.execute(
            "UPDATE runtime.external_calls SET status='not_sent' WHERE id=%s AND status='prepared'",
            (call_id,),
        )

    def record(
        self, call_id: UUID, receipt: Receipt | None = None, *, unknown: bool = False
    ) -> None:
        if unknown:
            self.connection.execute(
                "UPDATE runtime.external_calls SET status = 'unknown', "
                "error_code = 'transport_unknown' "
                "WHERE id = %s AND status = 'dispatching'",
                (call_id,),
            )
            return
        usage = None
        finish_reason = None
        try:
            data = json.loads(receipt.body)
            if isinstance(data, dict) and isinstance(data.get("usage"), dict):
                usage = Jsonb(data["usage"])
            if isinstance(data, dict) and data.get("choices"):
                finish_reason = data["choices"][0].get("finish_reason")
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            pass
        # An explicit 4xx receipt is a known rejection. 5xx may hide upstream work.
        status = (
            "result_recorded"
            if 200 <= receipt.http_status < 300
            else "failed_known"
            if 400 <= receipt.http_status < 500
            else "unknown"
        )
        self.connection.execute(
            "UPDATE runtime.external_calls SET status = %s, response_body = "
            "CASE WHEN request->>'content_purged'='true' THEN NULL ELSE %s END, http_status = %s, "
            "provider_request_id = %s, usage = %s, model_timing = %s, finish_reason=%s, "
            "recorded_at = now(), error_code = NULL "
            "WHERE id = %s AND status IN ('dispatching', 'unknown')",
            (
                status,
                receipt.body,
                receipt.http_status,
                receipt.provider_request_id,
                usage,
                Jsonb(receipt.timing.model_dump(exclude_none=True)) if receipt.timing else None,
                finish_reason,
                call_id,
            ),
        )

    def forget_operation_content(self, operation_ids):
        self.connection.execute(
            "UPDATE runtime.external_calls SET request=jsonb_build_object("
            "'model',request->'model','content_purged',true),response_body=NULL "
            "WHERE operation_ref=ANY(%s)", (operation_ids,),
        )

    def runs_for_inputs(self, turn_ids):
        rows = self.connection.execute(
            "SELECT id FROM runtime.runs WHERE input_ref=ANY(%s)", (turn_ids,),
        ).fetchall()
        return [row["id"] for row in rows]

    def observe_completion(self, run_id, call_id, operation):
        self.connection.execute(
            "UPDATE runtime.external_calls SET provider_completion_id=CASE WHEN "
            "provider_completion_id IS NULL OR provider_completion_id=%s THEN %s ELSE '' END "
            "WHERE id=%s AND run_id=%s AND status IN ('dispatching','unknown') AND "
            "context_manifest ? 'model_binding' AND endpoint='https://api.openai.com/v1/chat/completions'",
            (operation,operation,call_id,run_id),
        )

    def forget_run_content(self, run_ids):
        self.connection.execute(
            "UPDATE runtime.tool_invocations SET arguments='{}',result='{}' "
            "WHERE run_id=ANY(%s) AND name='read_course_context'", (run_ids,),
        )
        self.connection.execute(
            "UPDATE runtime.external_calls SET request=jsonb_build_object("
            "'model',request->'model','content_purged',true),response_body=NULL,provider_completion_id=NULL,"
            "context_manifest=jsonb_build_object('content_purged',true),"
            "status=CASE WHEN status='prepared' THEN 'not_sent' "
            "WHEN status='dispatching' THEN 'unknown' ELSE status END "
            "WHERE run_id=ANY(%s)", (run_ids,),
        )
        self.connection.execute(
            "UPDATE runtime.runs SET messages='[]',context_refs='[]',repair_base_messages=NULL,"
            "cancel_requested=cancel_requested OR status NOT IN ('succeeded','failed','cancelled'),"
            "status=CASE WHEN status IN ('succeeded','failed','cancelled') THEN status "
            "ELSE 'cancelled' END,completed_at=COALESCE(completed_at,now()) "
            "WHERE id=ANY(%s)", (run_ids,),
        )

    def cancel_operations(self, operation_ids):
        self.connection.execute(
            "UPDATE runtime.external_calls SET status=CASE WHEN status='prepared' "
            "THEN 'not_sent' ELSE 'unknown' END WHERE operation_ref=ANY(%s) "
            "AND status IN ('prepared','dispatching')", (operation_ids,),
        )

    def call_run(self, call_id: UUID) -> UUID:
        return self.connection.execute(
            "SELECT run_id FROM runtime.external_calls WHERE id = %s",
            (call_id,),
        ).fetchone()["run_id"]

    def mark_unknown(self, run_id: UUID) -> None:
        self.connection.execute(
            "UPDATE runtime.external_calls SET status = 'unknown', error_code = 'lost_receipt' "
            "WHERE run_id = %s AND status = 'dispatching'",
            (run_id,),
        )

    def tool(
        self,
        run_id: UUID,
        call_id: UUID,
        tool,
        result: dict,
        *,
        outcome="completed",
        duration_ms=0,
    ) -> UUID:
        activity_id = uuid4()
        self.connection.execute(
            "INSERT INTO runtime.tool_invocations(id, run_id, external_call_id, provider_tool_id, "
            "name, arguments, result,outcome,duration_ms) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s,%s,%s)",
            (
                activity_id,
                run_id,
                call_id,
                tool.id,
                tool.name,
                Jsonb(tool.arguments),
                Jsonb(result),
                outcome,
                duration_ms,
            ),
        )
        return activity_id

    def applied(self, call_id: UUID) -> None:
        self.connection.execute(
            "UPDATE runtime.external_calls SET applied = true WHERE id = %s", (call_id,)
        )

    def tool_count(self, run_id: UUID) -> int:
        return self.connection.execute(
            "SELECT count(*) AS count FROM runtime.tool_invocations WHERE run_id = %s",
            (run_id,),
        ).fetchone()["count"]

    def recalled_tool(self, actor_id, run_id, provider_id):
        rows = self.connection.execute(
            "SELECT t.name,t.arguments,t.result,msg->>'content' AS original "
            "FROM runtime.tool_invocations t "
            "JOIN runtime.runs r ON r.id=t.run_id "
            "CROSS JOIN LATERAL jsonb_array_elements(r.messages) msg "
            "WHERE msg->>'role'='tool' AND msg->>'tool_call_id'=t.provider_tool_id "
            "AND r.actor_id=%s AND t.run_id=%s AND t.provider_tool_id=%s LIMIT 2",
            (actor_id, run_id, provider_id),
        ).fetchall()
        return rows[0] if len(rows) == 1 else None

    def tool_outputs(self, run_id, name):
        return [
            row["result"] for row in self.connection.execute(
                "SELECT result FROM runtime.tool_invocations WHERE run_id=%s AND name=%s "
                "ORDER BY created_at,id",
                (run_id, name),
            ).fetchall()
        ]

    def tool_results(self, run_id):
        return self.connection.execute(
            "SELECT t.name,t.result FROM runtime.tool_invocations t "
            "JOIN runtime.external_calls c ON c.id=t.external_call_id WHERE t.run_id=%s "
            "ORDER BY c.step,t.created_at,t.id", (run_id,),
        ).fetchall()

    def activities(self, actor_id, run_id=None):
        return [
            ToolActivity(**row)
            for row in self.connection.execute(
                "SELECT t.id,t.run_id,t.name,t.contract_version,t.outcome,"
                "t.duration_ms,t.created_at "
                "FROM runtime.tool_invocations t JOIN runtime.runs r ON r.id=t.run_id "
                "WHERE r.actor_id=%s AND t.name NOT IN ('context_compact','read_course_context') "
                + ("AND r.id=%s " if run_id else "")
                + "ORDER BY t.created_at DESC,t.id DESC LIMIT 100",
                (actor_id, *((run_id,) if run_id else ())),
            ).fetchall()
        ]

    def cancel(self, run_id: UUID) -> None:
        self.connection.execute(
            "UPDATE runtime.runs SET cancel_requested = true WHERE id = %s",
            (run_id,),
        )
        self.connection.execute(
            "UPDATE runtime.external_calls SET status = 'not_sent' "
            "WHERE run_id = %s AND status = 'prepared'",
            (run_id,),
        )

    def resume(self, run_id: UUID) -> None:
        self.connection.execute(
            "UPDATE runtime.runs SET status = 'queued', error_code = NULL, lease_token = NULL, "
            "lease_until = NULL, completed_at = NULL WHERE id = %s",
            (run_id,),
        )
        self.connection.execute(
            "UPDATE runtime.wakeups SET published_at = NULL WHERE run_id = %s",
            (run_id,),
        )

    def heartbeat(self, lease: Lease, seconds: int) -> bool:
        return (
            self.connection.execute(
                "UPDATE runtime.runs SET lease_until=now()+make_interval(secs=>%s),"
                "heartbeat_at=now() "
                "WHERE id=%s AND lease_token=%s AND status='running' AND NOT cancel_requested "
                "AND lease_until>now() RETURNING id",
                (seconds, lease.run_id, lease.token),
            ).fetchone()
            is not None
        )
