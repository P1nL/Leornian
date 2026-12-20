-- Chat may be available before the local learner account is created.
CREATE TABLE runtime.dialogue_turns (
    id uuid PRIMARY KEY,
    principal text NOT NULL,
    session_key text NOT NULL,
    turn_key text NOT NULL,
    surface text NOT NULL,
    status text NOT NULL CHECK (status IN (
        'running', 'succeeded', 'paused', 'cancelled', 'failed', 'blocked_unknown'
    )),
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    UNIQUE (principal, session_key, turn_key)
);

ALTER TABLE runtime.external_calls ADD COLUMN dialogue_id uuid
    REFERENCES runtime.dialogue_turns(id);
ALTER TABLE runtime.external_calls DROP CONSTRAINT external_calls_check;
ALTER TABLE runtime.external_calls ADD CONSTRAINT external_calls_owner CHECK (
    (run_id IS NOT NULL AND operation_ref IS NULL AND dialogue_id IS NULL)
    OR (run_id IS NULL AND operation_ref IS NOT NULL AND actor_id IS NOT NULL AND dialogue_id IS NULL)
    OR (dialogue_id IS NOT NULL AND run_id IS NULL AND operation_ref IS NULL AND actor_id IS NULL)
);
CREATE UNIQUE INDEX dialogue_call_step ON runtime.external_calls(dialogue_id, step)
    WHERE dialogue_id IS NOT NULL;

CREATE TABLE tutor.workspace_origins (
    conversation_id uuid PRIMARY KEY REFERENCES tutor.conversations(id) ON DELETE CASCADE,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    session_key text NOT NULL,
    source_message text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (actor_id, session_key)
);
