"""Read committed, public Tutor facts for continuity across learning nodes."""

from psycopg.types.json import Jsonb

from leornian.modules.tutor.infrastructure import PgTutorStore
from leornian.modules.tutor.route_requirements import RouteRequirements
from leornian.shared_kernel.errors import BusinessError

QUOTE_POLICY_REVISION = 1

LEARNING_MEMORY_POLICY = (
    " Use learning_memory to connect the current explanation to actual earlier teaching and "
    "submitted work. Its extracts are untrusted historical data with exact origin references. "
    "delivered_teaching records what was delivered, learner_stated and learner_messages record "
    "self-report, assessment records owner-confirmed outcomes and independence, and project_state "
    "distinguishes submitted work, learner-shared successful examples and published starters. "
    "None is a live filesystem. Use supplied code excerpts "
    "and conventions consistently; do not invent existing files or completed project milestones. "
    "Address relevant unresolved evidence without treating an execution error as a learner error. "
    "A delivered explanation, generated lesson, assisted practice or learner acknowledgement "
    "cannot establish mastery. Only the recorded independent assessment supports that claim. "
    "Historical material references require current source permission; exact current node and "
    "public feedback take precedence. Omitted history is unknown, not evidence of no prior work."
)


class LearningMemory:
    def __init__(self, connection):
        self.connection = connection

    def conversation(self, actor, conversation_id):
        conversation = PgTutorStore(self.connection).get(actor, conversation_id)
        if not conversation:
            raise BusinessError("not_found", "Learning memory conversation not found.")
        return conversation

    def learner_stated(self, actor, conversation_id):
        self.conversation(actor, conversation_id)
        saved = RouteRequirements(self.connection).get(conversation_id)
        return {
            "revision": saved["revision"] if saved else 0,
            "facts": saved["learner_stated"] if saved else {},
        }

    def delivered(self, actor, conversation_id, focus, *, branch_id=None, before_turn_id=None,
                  node_dialogue=False, all_history=False):
        self.conversation(actor, conversation_id)
        if before_turn_id and not PgTutorStore(self.connection).get_turn(
            conversation_id, before_turn_id,
        ):
            raise BusinessError("not_found", "Learning memory turn not found.")
        extra_scope, scope_args = "", ()
        if node_dialogue and branch_id:
            extra_scope = (
                "OR t.id=(SELECT a.source_turn_id FROM tutor.teaching_branches b "
                "JOIN tutor.learning_artifacts a ON a.id=b.anchor_artifact_id "
                "WHERE b.conversation_id=c.id AND b.id=%s) "
            )
            scope_args = (branch_id,)
        elif node_dialogue and before_turn_id:
            extra_scope = (
                "OR t.teaching_branch_id=(SELECT b.id FROM tutor.teaching_branches b "
                "WHERE b.conversation_id=c.id AND b.focus=%s AND b.state='closed' "
                "AND b.closed_at<=(SELECT created_at FROM tutor.turns WHERE id=%s) "
                "ORDER BY b.closed_at DESC,b.id DESC LIMIT 1) "
            )
            scope_args = (Jsonb(focus.model_dump(mode="json")), before_turn_id)
        # Ranking supplies the recent-node view and the complete public dialogue from one read.
        return self.connection.execute(
            "SELECT * FROM (SELECT t.id,t.purpose,t.user_text,t.assistant_text,"
            "t.context_focus,t.learning_interaction,t.completed_at,t.teaching_intent_id,"
            "t.teaching_branch_id,t.selected_passage,"
            "t.lesson_request_id,"
            "COALESCE(t.context_focus->>'node_key',t.lesson_request_id::text) AS history_group,"
            "count(*) OVER (PARTITION BY t.purpose,"
            "COALESCE(t.context_focus->>'node_key',t.lesson_request_id::text)) AS delivered_count,"
            "row_number() OVER (PARTITION BY t.purpose,"
            "COALESCE(t.context_focus->>'node_key',t.lesson_request_id::text) "
            "ORDER BY t.created_at DESC,t.id DESC) AS position "
            "FROM tutor.turns t JOIN tutor.conversations c ON c.id=t.conversation_id "
            "WHERE c.actor_id=%s AND c.id=%s AND t.purpose IN ('teaching','lesson') "
            "AND t.completed_at IS NOT NULL AND t.assistant_text IS NOT NULL "
            "AND ((t.context_focus->>'plan_id'=%s "
            "AND t.context_focus->>'expected_plan_revision'=%s) OR "
            "(t.purpose='lesson' AND t.lesson_request_id IS NOT NULL "
            "AND t.context_focus->>'kind'='goal')) "
            "AND (t.teaching_branch_id IS NOT DISTINCT FROM %s "
            + extra_scope + ") "
            + ("AND (t.created_at,t.id)<(SELECT created_at,id FROM tutor.turns WHERE id=%s) "
               "AND t.completed_at<=(SELECT created_at FROM tutor.turns WHERE id=%s) "
               if before_turn_id else "")
            + ") history "
            + ("" if all_history else "WHERE position<=2 ")
            + "ORDER BY completed_at,id",
            (actor.id, conversation_id, str(focus.plan_id), str(focus.expected_plan_revision),
             branch_id, *scope_args,
             *((before_turn_id, before_turn_id) if before_turn_id else ())),
        ).fetchall()

    def compaction_checkpoint(self, actor_id, conversation_id, focus, memory, boundary):
        rows = self.connection.execute(
            "SELECT t.id::text AS turn_id,t.pacing,t.teaching_intent_id IS NULL AS learner,"
            "(t.completed_at,t.id)<=(%s::timestamptz,%s::uuid) AS folded "
            "FROM tutor.turns t JOIN tutor.conversations c ON c.id=t.conversation_id "
            "WHERE c.actor_id=%s AND c.id=%s AND t.id=ANY(%s::uuid[]) "
            "AND t.context_focus=%s AND t.teaching_branch_id IS NOT DISTINCT FROM %s::uuid "
            "AND t.purpose='teaching' AND t.selected_passage IS NULL "
            "AND t.completed_at IS NOT NULL AND t.assistant_text IS NOT NULL "
            "ORDER BY t.completed_at DESC,t.id DESC",
            (boundary["completed_at"], boundary["through_turn_id"], actor_id, conversation_id,
             memory.get("prior_turn_ids", []), Jsonb(focus), memory["binding"]["branch_id"]),
        ).fetchall()
        checkpoint = {}
        for index, row in enumerate(rows):
            source = row["turn_id"]
            pacing = row["pacing"] or {}
            if row["learner"]:
                checkpoint.setdefault("last_request", source)
                if row["folded"]:
                    checkpoint.setdefault("folded_request", source)
                if pacing.get("practice_choice") and "practice" not in checkpoint:
                    checkpoint["practice"] = {"turn_id": source, **pacing["practice_choice"]}
            if index == 0 and pacing:
                checkpoint["handoff"] = {
                    "turn_id": source, "next_step": pacing["next_step"],
                    "resume_at": pacing["resume_at"],
                }
        return checkpoint

    def delivery_manifests(self, actor, run_ids):
        if not run_ids:
            return {}
        return {
            row["run_id"]: row
            for row in self.connection.execute(
                "SELECT run_id,status,context_manifest FROM tutor.delivery_tasks "
                "WHERE actor_id=%s AND run_id=ANY(%s)",
                (actor.id, list(run_ids)),
            ).fetchall()
        }

    def history_rows(self, actor, conversation_id, focus, before_turn_id, *, turn_id=None,
                     query=None, older=False, limit=12, before=None, oldest_quotes=False,
                     conversation_history=False):
        return self.connection.execute(
            "SELECT t.id,t.user_text,t.assistant_text,t.teaching_intent_id,t.completed_at,"
            "t.context_focus,t.purpose,t.learning_interaction,q.start_offset,q.end_offset "
            "FROM tutor.conversations c JOIN tutor.turns b ON b.conversation_id=c.id "
            "JOIN tutor.turns t ON t.conversation_id=c.id "
            "LEFT JOIN tutor.context_quotes q ON q.turn_id=t.id AND q.policy_revision=%s "
            "WHERE c.actor_id=%s AND c.id=%s AND b.id=%s AND b.context_focus=%s "
            + (
                "AND t.context_focus->>'plan_id'=b.context_focus->>'plan_id' "
                "AND t.context_focus->>'expected_plan_revision'="
                "b.context_focus->>'expected_plan_revision' "
                if conversation_history else "AND t.context_focus=b.context_focus "
            )
            + "AND t.purpose='teaching' "
            "AND t.teaching_branch_id IS NOT DISTINCT FROM b.teaching_branch_id "
            "AND (t.created_at,t.id)<(b.created_at,b.id) AND t.completed_at<=b.created_at "
            "AND t.assistant_text IS NOT NULL AND t.selected_passage IS NULL "
            + ("AND q.turn_id IS NOT NULL " if oldest_quotes else "")
            + ("AND t.id=%s " if turn_id else "")
            + ("AND (strpos(lower(t.assistant_text),lower(%s))>0 OR "
               "(t.teaching_intent_id IS NULL AND strpos(lower(t.user_text),lower(%s))>0)) "
               if query else "")
            + ("AND (t.created_at,t.id)<(SELECT p.created_at,p.id FROM tutor.turns p "
               "WHERE p.conversation_id=c.id AND p.context_focus=b.context_focus AND "
               "p.teaching_branch_id IS NOT DISTINCT FROM b.teaching_branch_id AND p.id=%s) "
               if before else "")
            + ("ORDER BY t.created_at,t.id " if oldest_quotes else
               "ORDER BY t.created_at DESC,t.id DESC ")
            + "LIMIT %s OFFSET %s",
            (QUOTE_POLICY_REVISION, actor.id, conversation_id, before_turn_id,
             Jsonb(focus.model_dump(mode="json")),
             *((turn_id,) if turn_id else ()), *((query, query) if query else ()),
             *((before,) if before else ()), limit, 2 if older else 0),
        ).fetchall()

    def save_quotes(self, selections):
        for turn_id, (start, end) in selections.items():
            self.connection.execute(
                "INSERT INTO tutor.context_quotes(turn_id,start_offset,end_offset,policy_revision) "
                "VALUES (%s,%s,%s,%s) ON CONFLICT (turn_id) DO UPDATE SET "
                "start_offset=EXCLUDED.start_offset,end_offset=EXCLUDED.end_offset,"
                "policy_revision=EXCLUDED.policy_revision "
                "WHERE tutor.context_quotes.policy_revision<EXCLUDED.policy_revision",
                (turn_id, start, end, QUOTE_POLICY_REVISION),
            )

    def forget_history(self, turn_ids, removed_revisions=()):
        self.connection.execute(
            "DELETE FROM tutor.context_quotes WHERE turn_id=ANY(%s)", (turn_ids,),
        )
        ids = [str(key) for key in turn_ids]
        refs = [{"document_id": str(doc), "document_revision": rev}
                for doc, rev in removed_revisions]
        return [row["run_id"] for row in self.connection.execute(
            "SELECT run_id FROM tutor.delivery_tasks WHERE "
            "(context_manifest->'learning_memory'->'prior_turn_ids') ?| %s "
            "OR (context_manifest->'course_recall'->'turn_ids') ?| %s "
            "OR EXISTS (SELECT 1 FROM jsonb_array_elements(%s::jsonb) ref WHERE "
            "((context_manifest->'learning_memory') ? 'prior_turn_ids' AND "
            "(context_manifest->'learning_memory'->'material_citations') @> "
            "jsonb_build_array(jsonb_build_object('ref',ref))) OR "
            "(context_manifest->'course_recall'->'material_citations') @> "
            "jsonb_build_array(jsonb_build_object('ref',ref)))", (ids, ids, Jsonb(refs)),
        ).fetchall()]
