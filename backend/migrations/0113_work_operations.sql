CREATE TABLE execution.work_grants (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    work_id uuid NOT NULL REFERENCES execution.local_works(id) ON DELETE CASCADE,
    generation uuid REFERENCES runtime.collaboration_sessions(generation) ON DELETE CASCADE,
    capability text NOT NULL,
    target text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT(actor_id,work_id,generation,capability,target)
);
CREATE TABLE execution.work_operations (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    work_id uuid,
    generation uuid NOT NULL,
    session_key text NOT NULL,
    turn_key text NOT NULL,
    call_key text NOT NULL,
    operation text NOT NULL,
    request jsonb NOT NULL,
    scope jsonb NOT NULL,
    status text NOT NULL CHECK(status IN
       ('pending','running','completed','declined','cancelled','failed','unknown')),
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    cancel_requested boolean NOT NULL DEFAULT false,
    result jsonb,
    UNIQUE (actor_id,session_key,turn_key,call_key)
);
CREATE INDEX work_operations_active ON execution.work_operations(actor_id,session_key)
    WHERE status IN ('running','pending');
