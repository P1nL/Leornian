-- A user's defaults and a particular conversation have different lifetimes.
CREATE TABLE runtime.collaboration_defaults (
    actor_id uuid PRIMARY KEY REFERENCES identity.learners(id),
    approval text NOT NULL CHECK (approval IN ('ask','existing')),
    access text NOT NULL CHECK (access IN ('read','work','extended')),
    revision bigint NOT NULL DEFAULT 1
);

CREATE TABLE runtime.collaboration_sessions (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    session_key text NOT NULL,
    generation uuid NOT NULL UNIQUE,
    mode text CHECK (mode IN ('guide','co_create','direct')),
    approval text CHECK (approval IN ('ask','existing')),
    access text CHECK (access IN ('read','work','extended')),
    revision bigint NOT NULL DEFAULT 1,
    work_context jsonb,
    PRIMARY KEY (actor_id,session_key)
);

CREATE TABLE runtime.user_waits (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    session_key text NOT NULL,
    generation uuid NOT NULL,
    turn_key text NOT NULL,
    message_key text NOT NULL,
    tool_call_id text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('approval','choose_file','proposal','edit','clarify')),
    request jsonb NOT NULL,
    status text NOT NULL CHECK (status IN (
        'waiting','suspended','answered','resolved','cancelled','superseded'
    )),
    created_at timestamptz NOT NULL DEFAULT now(),
    suspend_at timestamptz NOT NULL DEFAULT now() + interval '180 seconds',
    answered_at timestamptz,
    answer jsonb,
    result jsonb,
    UNIQUE (actor_id,session_key,turn_key,tool_call_id)
);
CREATE INDEX user_waits_pending ON runtime.user_waits(actor_id,session_key,turn_key)
    WHERE status IN ('waiting','suspended','answered');
