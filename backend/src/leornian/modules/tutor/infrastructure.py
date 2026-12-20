from datetime import UTC, datetime
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb

from leornian.modules.identity.contracts import Actor
from leornian.modules.tutor.contracts import Conversation, Turn
from leornian.shared_kernel.errors import BusinessError

CONVERSATION_COLUMNS = (
    "id, goal_id, created_at, hidden_from_recents, "
    "(SELECT jsonb_build_object('session_id',o.session_key,'message_id',o.source_message) "
    "FROM tutor.workspace_origins o WHERE o.conversation_id=conversations.id "
    "AND o.actor_id=conversations.actor_id) AS origin"
)
TURN_COLUMNS = (
    "id, user_text, assistant_text, created_at, completed_at, purpose, "
    "plan_base_revision, lesson_request_id, context_focus, learning_interaction, "
    "teaching_branch_id, teaching_intent_id, material_demand_id, stage_replies, "
    "planning_requested, planning_state, pacing, selected_passage"
)


class PgTutorStore:
    def __init__(self, connection: Connection):
        self.connection = connection

    def bind_passage(self, turn_id, ref):
        self.connection.execute("UPDATE tutor.turns SET selected_passage=%s WHERE id=%s",
                                (Jsonb(ref.model_dump(mode="json")), turn_id))

    def expired_selection_turns(self, document_id, revision):
        rows = self.connection.execute(
            "SELECT id FROM tutor.turns WHERE selected_passage @> %s",
            (Jsonb({"document_id": str(document_id), "document_revision": revision}),),
        ).fetchall()
        return [row["id"] for row in rows]

    def published_note_sources(self, actor, turn_id=None):
        return self.connection.execute(
            "SELECT t.id AS turn_id,t.user_text AS question,t.assistant_text AS reply "
            "FROM tutor.turns t JOIN tutor.conversations c ON t.conversation_id=c.id "
            "WHERE c.actor_id=%s AND t.purpose='teaching' AND t.completed_at IS NOT NULL "
            "AND t.assistant_text IS NOT NULL AND t.selected_passage IS NULL "
            + ("AND t.id=%s " if turn_id else "")
            + "ORDER BY t.created_at DESC,t.id LIMIT 40",
            (actor.id, turn_id) if turn_id else (actor.id,),
        ).fetchall()

    def exportable_turns(self, actor, conversation_id):
        rows = self.connection.execute(
            f"SELECT {TURN_COLUMNS} FROM tutor.turns WHERE conversation_id=%s AND "
            "EXISTS (SELECT 1 FROM tutor.conversations c WHERE c.id=conversation_id "
            "AND c.actor_id=%s) AND purpose IN ('teaching','planning') "
            "AND completed_at IS NOT NULL AND assistant_text IS NOT NULL ORDER BY created_at,id",
            (conversation_id,actor.id),
        )
        return (Turn(**r) for r in rows)

    def studied_nodes(self, conversation_id):
        return self.connection.execute(
            "SELECT DISTINCT context_focus->>'plan_id' AS plan_id,"
            "(context_focus->>'expected_plan_revision')::int AS plan_revision,"
            "context_focus->>'node_key' AS node_key FROM tutor.turns "
            "WHERE conversation_id=%s AND purpose='teaching' AND completed_at IS NOT NULL "
            "AND assistant_text IS NOT NULL AND teaching_intent_id IS NULL "
            "AND context_focus->>'kind'='node'",
            (conversation_id,),
        ).fetchall()

    def study_progress(self, actor):
        """Project learner participation and explicit finishes without reading message bodies."""
        rows = self.connection.execute(
            "WITH activities AS ("
            "SELECT t.context_focus AS focus,false AS finished FROM tutor.turns t "
            "JOIN tutor.conversations c ON c.id=t.conversation_id WHERE c.actor_id=%s "
            "AND t.purpose='teaching' AND t.completed_at IS NOT NULL "
            "AND t.assistant_text IS NOT NULL "
            "AND t.teaching_intent_id IS NULL AND t.context_focus->>'kind'='node' "
            "UNION ALL SELECT s.command->'focus',true FROM tutor.teaching_session_commands s "
            "JOIN tutor.conversations c ON c.id=s.conversation_id WHERE c.actor_id=%s "
            "AND s.command->>'action'='finish_node') "
            "SELECT focus->>'plan_id' AS plan_id,focus->>'expected_plan_revision' AS revision,"
            "focus->>'node_key' AS node_key,bool_or(finished) AS finished "
            "FROM activities GROUP BY 1,2,3",
            (actor.id, actor.id),
        )
        return {
            (row["plan_id"], row["revision"], row["node_key"]):
                "finished" if row["finished"] else "studied"
            for row in rows
        }

    def course_activity(self, actor, goal_id, plan_id, revision):
        """Only published turns and committed actions belong in the learner's record."""
        conversation = self.connection.execute(
            "SELECT id FROM tutor.conversations WHERE actor_id=%s AND goal_id=%s",
            (actor.id, goal_id),
        ).fetchone()
        if not conversation:
            return None, []
        scope = (conversation["id"], str(plan_id), str(revision))
        turns = self.connection.execute(
            "SELECT id AS receipt_id,context_focus->>'node_key' AS node_key,"
            "completed_at AS occurred_at,'turn' AS kind FROM tutor.turns "
            "WHERE conversation_id=%s AND context_focus->>'plan_id'=%s "
            "AND context_focus->>'expected_plan_revision'=%s AND context_focus->>'kind'='node' "
            "AND purpose='teaching' AND completed_at IS NOT NULL AND assistant_text IS NOT NULL",
            scope,
        ).fetchall()
        finishes = self.connection.execute(
            "SELECT client_action_id AS receipt_id,command->'focus'->>'node_key' AS node_key,"
            "(result->>'updated_at')::timestamptz AS occurred_at,'finish' AS kind "
            "FROM tutor.teaching_session_commands WHERE conversation_id=%s "
            "AND command->'focus'->>'plan_id'=%s "
            "AND command->'focus'->>'expected_plan_revision'=%s "
            "AND command->>'action'='finish_node'", scope,
        ).fetchall()
        demos = self.connection.execute(
            "SELECT d.id AS receipt_id,t.context_focus->>'node_key' AS node_key,"
            "d.completed_at AS occurred_at,d.event AS kind FROM tutor.demo_completions d "
            "JOIN tutor.learning_artifacts a ON a.id=d.artifact_id "
            "JOIN tutor.turns t ON t.id=a.source_turn_id "
            "WHERE t.conversation_id=%s AND t.context_focus->>'plan_id'=%s "
            "AND t.context_focus->>'expected_plan_revision'=%s AND a.actor_id=%s",
            (*scope, actor.id),
        ).fetchall()
        return conversation["id"], turns + finishes + demos

    def view(self, row):
        ended = self.connection.execute(
            "SELECT DISTINCT command->'focus'->>'plan_id' AS plan_id,"
            "(command->'focus'->>'expected_plan_revision')::int AS plan_revision,"
            "command->'focus'->>'node_key' AS node_key FROM tutor.teaching_session_commands "
            "WHERE conversation_id=%s AND command->>'action'='finish_node'", (row["id"],),
        ).fetchall()
        return Conversation(**row, studied_nodes=self.studied_nodes(row["id"]), ended_nodes=ended)

    def conversation(self, actor: Actor, goal_id: UUID) -> Conversation:
        self.connection.execute(
            "INSERT INTO tutor.conversations(id, actor_id, goal_id) VALUES (%s, %s, %s) "
            "ON CONFLICT (actor_id, goal_id) DO NOTHING",
            (uuid4(), actor.id, goal_id),
        )
        return Conversation(
            **self.connection.execute(
                f"SELECT {CONVERSATION_COLUMNS} FROM tutor.conversations "
                "WHERE actor_id = %s AND goal_id = %s",
                (actor.id, goal_id),
            ).fetchone()
        )

    def attach_origin(self, actor, conversation_id, source):
        self.connection.execute(
            "INSERT INTO tutor.workspace_origins"
            "(conversation_id,actor_id,session_key,source_message) "
            "SELECT id,actor_id,%s,%s FROM tutor.conversations WHERE id=%s AND actor_id=%s "
            "ON CONFLICT DO NOTHING",
            (source.session_id, str(source.message_id), conversation_id, actor.id),
        )
        current = self.get(actor, conversation_id)
        if (not current or not current.origin or current.origin.session_id != source.session_id
                or current.origin.message_id != source.message_id):
            raise BusinessError("idempotency_conflict", "这段对话已关联其他课程。")
        return current

    def from_workspace(self, actor, session_id):
        row = self.connection.execute(
            "SELECT conversation_id FROM tutor.workspace_origins "
            "WHERE actor_id=%s AND session_key=%s", (actor.id, session_id),
        ).fetchone()
        return self.get(actor, row["conversation_id"]) if row else None

    def get(
        self, actor: Actor, conversation_id: UUID, *, lock: bool = False
    ) -> Conversation | None:
        row = self.connection.execute(
            f"SELECT {CONVERSATION_COLUMNS} FROM tutor.conversations "
            "WHERE id = %s AND actor_id = %s" + (" FOR UPDATE" if lock else ""),
            (conversation_id, actor.id),
        ).fetchone()
        return self.view(row) if row else None

    def set_hidden(self, actor: Actor, conversation_id: UUID, hidden: bool) -> Conversation:
        row = self.connection.execute(
            "UPDATE tutor.conversations SET hidden_from_recents=%s "
            f"WHERE id=%s AND actor_id=%s RETURNING {CONVERSATION_COLUMNS}",
            (hidden, conversation_id, actor.id),
        ).fetchone()
        return self.view(row)

    def directory(self, actor):
        return self.connection.execute(
            "SELECT id,goal_id,hidden_from_recents AS archived FROM tutor.conversations "
            "WHERE actor_id=%s ORDER BY created_at DESC,id DESC", (actor.id,),
        ).fetchall()

    def published_transcript(self, actor, conversation_id):
        return self.connection.execute(
            "SELECT t.id,CASE WHEN t.teaching_intent_id IS NULL THEN t.user_text END AS user_text,"
            "CASE WHEN t.completed_at IS NOT NULL THEN t.assistant_text END AS assistant_text,"
            "t.purpose,t.context_focus,t.teaching_branch_id AS branch_id,"
            "ARRAY(SELECT s->>'text' FROM jsonb_array_elements(t.stage_replies) s) AS stage_texts,"
            "t.created_at,t.completed_at FROM tutor.turns t JOIN tutor.conversations c "
            "ON c.id=t.conversation_id WHERE t.conversation_id=%s AND c.actor_id=%s "
            "AND ((t.completed_at IS NOT NULL AND t.assistant_text IS NOT NULL) "
            "OR jsonb_array_length(t.stage_replies)>0) AND t.purpose IN ('teaching','planning') "
            "ORDER BY t.created_at,t.id", (conversation_id, actor.id),
        ).fetchall()

    def turns(self, conversation_id: UUID) -> list[Turn]:
        rows = self.connection.execute(
            f"SELECT {TURN_COLUMNS} FROM (SELECT {TURN_COLUMNS} FROM tutor.turns "
            "WHERE conversation_id = %s ORDER BY created_at DESC, id DESC LIMIT 100) t "
            "ORDER BY created_at, id",
            (conversation_id,),
        ).fetchall()
        return [Turn(**row) for row in rows]

    def get_turn(self, conversation_id: UUID, turn_id: UUID) -> Turn | None:
        row = self.connection.execute(
            f"SELECT {TURN_COLUMNS} FROM tutor.turns WHERE conversation_id = %s AND id = %s",
            (conversation_id, turn_id),
        ).fetchone()
        return Turn(**row) if row else None

    def requested_turn(self, conversation_id: UUID, key: str) -> Turn | None:
        row = self.connection.execute(
            f"SELECT {TURN_COLUMNS} FROM tutor.turns "
            "WHERE conversation_id=%s AND idempotency_key=%s",
            (conversation_id, key),
        ).fetchone()
        return Turn(**row) if row else None

    def request_turn(
        self,
        conversation_id: UUID,
        key: str,
        text: str,
        purpose: str = "teaching",
        plan_base_revision: int | None = None,
        lesson_request_id: UUID | None = None,
        teaching_intent_id: UUID | None = None,
    ) -> tuple[Turn, bool]:
        row = self.connection.execute(
            f"INSERT INTO tutor.turns(id, conversation_id, idempotency_key, user_text, "
            f"purpose, plan_base_revision, lesson_request_id,teaching_intent_id) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
            f"ON CONFLICT DO NOTHING RETURNING {TURN_COLUMNS}",
            (uuid4(), conversation_id, key, text, purpose, plan_base_revision, lesson_request_id,
             teaching_intent_id),
        ).fetchone()
        if row:
            return Turn(**row), True
        return Turn(
            **self.connection.execute(
                f"SELECT {TURN_COLUMNS} FROM tutor.turns "
                "WHERE conversation_id = %s AND idempotency_key = %s",
                (conversation_id, key),
            ).fetchone()
        ), False

    def complete(self, turn_id: UUID, text: str) -> None:
        self.connection.execute(
            "UPDATE tutor.turns SET assistant_text = %s, completed_at = now() "
            "WHERE id = %s AND assistant_text IS NULL",
            (text, turn_id),
        )

    def bind_material_demand(self, turn_id, demand_id):
        self.connection.execute(
            "UPDATE tutor.turns SET material_demand_id=%s WHERE id=%s", (demand_id, turn_id),
        )

    def material_consumer_turns(self, actor_id, demand_id):
        return [
            row["id"] for row in self.connection.execute(
                "SELECT t.id FROM tutor.turns t JOIN tutor.conversations c "
                "ON c.id=t.conversation_id WHERE c.actor_id=%s AND t.material_demand_id=%s",
                (actor_id, demand_id),
            ).fetchall()
        ]

    def planning_state(self, turn_id, state):
        from psycopg.types.json import Jsonb

        self.connection.execute(
            "UPDATE tutor.turns SET planning_state=%s,planning_requested=%s WHERE id=%s",
            (Jsonb(state.model_dump(mode="json")), state.plan_requested, turn_id),
        )

    def reopen_material_wait(self, turn_id):
        self.connection.execute(
            "UPDATE tutor.turns SET assistant_text=NULL,completed_at=NULL,"
            "planning_state=jsonb_set(planning_state,'{material_blocked}','false') "
            "WHERE id=%s AND purpose='planning' "
            "AND planning_state->>'material_blocked'='true'", (turn_id,),
        )

    def ready_to_plan(self, conversation_id, revision=None, *, exclude_turn=None):
        turn = next((
            item for item in reversed(self.turns(conversation_id))
            if item.purpose == "planning" and item.id != exclude_turn
        ), None)
        saved = self.connection.execute(
            "SELECT revision FROM tutor.route_requirements WHERE conversation_id=%s",
            (conversation_id,),
        ).fetchone()
        if (
            not turn or not turn.completed_at or not turn.planning_state
            or not turn.planning_state.information_complete
            or turn.planning_state.missing_information or not saved
            or saved["revision"] != turn.planning_state.requirements_revision
            or (revision is not None and revision != saved["revision"])
        ):
            raise BusinessError(
                "precondition_failed", "请先补齐制定计划所需的信息，再开始制定计划。",
            )
        return turn.planning_state

    def stage_reply(self, turn_id, candidate_call_id, text):
        from psycopg.types.json import Jsonb

        from leornian.delivery.events import Events
        from leornian.modules.tutor.contracts import StageReply

        owner = self.connection.execute(
            "SELECT c.actor_id FROM tutor.turns t JOIN tutor.conversations c "
            "ON c.id=t.conversation_id WHERE t.id=%s", (turn_id,),
        ).fetchone()
        events = Events(self.connection)
        reply = StageReply(
            id=candidate_call_id, text=text, created_at=datetime.now(UTC),
            thinking_text=events.thinking(owner["actor_id"], [turn_id]).get(str(turn_id)),
            thinking_steps=events.thinking_steps(
                owner["actor_id"], [turn_id],
            ).get(str(turn_id), []),
        )
        row = self.connection.execute(
            "UPDATE tutor.turns SET stage_replies=stage_replies||%s::jsonb "
            "WHERE id=%s AND NOT stage_replies @> %s::jsonb RETURNING id",
            (Jsonb([reply.model_dump(mode="json")]), turn_id,
             Jsonb([{"id": str(candidate_call_id)}])),
        ).fetchone()
        return reply if row else None

    def bind_focus(self, turn_id, focus):
        from psycopg.types.json import Jsonb

        self.connection.execute(
            "UPDATE tutor.turns SET context_focus=%s WHERE id=%s",
            (Jsonb(focus.model_dump(mode="json")), turn_id),
        )

    def bind_interaction(self, turn_id, interaction, pacing=None, *, debug_choice=None):
        from psycopg.types.json import Jsonb

        self.connection.execute(
            "UPDATE tutor.turns SET learning_interaction=%s,pacing=%s,debug_help_choice=%s "
            "WHERE id=%s AND assistant_text IS NULL",
            (Jsonb(interaction.model_dump(mode="json")),
             Jsonb(pacing.model_dump(mode="json")) if pacing else None,
             Jsonb(debug_choice) if debug_choice else None, turn_id),
        )

    def teaching_history(self, conversation_id, focus, branch_id=None):
        rows = self.connection.execute(
            f"SELECT {TURN_COLUMNS} FROM tutor.turns WHERE conversation_id=%s "
            "AND purpose='teaching' AND completed_at IS NOT NULL "
            "AND (teaching_branch_id IS NOT DISTINCT FROM %s OR id=("
            "SELECT a.source_turn_id FROM tutor.teaching_branches b "
            "JOIN tutor.learning_artifacts a ON a.id=b.anchor_artifact_id WHERE b.id=%s)) "
            "AND (context_focus->>'kind'='goal' OR "
            "(context_focus->>'plan_id'=%s AND context_focus->>'expected_plan_revision'=%s "
            "AND context_focus->>'node_key'=%s)) ORDER BY created_at,id",
            (
                conversation_id,
                branch_id,
                branch_id,
                str(focus.plan_id),
                str(focus.expected_plan_revision),
                focus.node_key,
            ),
        ).fetchall()
        return [Turn(**row) for row in rows]

    def page(self, conversation_id, before=None, limit=50):
        anchor = self.get_turn(conversation_id, before) if before else None
        if before and not anchor:
            raise BusinessError("not_found", "History cursor does not belong to this conversation.")
        rows = self.connection.execute(
            f"SELECT {TURN_COLUMNS} FROM tutor.turns WHERE conversation_id=%s "
            + ("AND (created_at,id)<(%s,%s) " if anchor else "")
            + "ORDER BY created_at DESC,id DESC LIMIT %s",
            (conversation_id, *((anchor.created_at, anchor.id) if anchor else ()), limit),
        ).fetchall()
        return [Turn(**row) for row in rows]

    def list_conversations(self, actor: Actor) -> list[Conversation]:
        rows = self.connection.execute(
            f"SELECT {CONVERSATION_COLUMNS} FROM tutor.conversations "
            "WHERE actor_id = %s ORDER BY created_at DESC, id DESC LIMIT 100",
            (actor.id,),
        ).fetchall()
        return [self.view(row) for row in rows]

    def gate_context(self, actor, *, goal_id=None):
        rows = self.connection.execute(
            "SELECT t.id,CASE WHEN t.teaching_intent_id IS NULL THEN t.user_text ELSE '' END "
            "AS user_text,t.assistant_text FROM tutor.turns t "
            "JOIN tutor.conversations c ON c.id=t.conversation_id "
            "WHERE c.actor_id=%s AND (%s::uuid IS NULL OR c.goal_id=%s) "
            "AND t.purpose!='item_supply' AND t.completed_at IS NOT NULL "
            "ORDER BY t.created_at,t.id",
            (actor.id, goal_id, goal_id),
        ).fetchall()
        return [{**row, "id": str(row["id"])} for row in rows]
