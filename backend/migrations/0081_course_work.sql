CREATE TABLE tutor.strategy_feedback (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    turn_id uuid NOT NULL REFERENCES tutor.turns(id),
    value text NOT NULL CHECK(value IN ('helped','not_helped','unsure')),
    PRIMARY KEY (actor_id,turn_id)
);
CREATE TABLE tutor.course_tasks (
    conversation_id uuid NOT NULL REFERENCES tutor.conversations(id),
    id uuid NOT NULL,
    text text NOT NULL,
    done boolean NOT NULL DEFAULT false,
    revision int NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(conversation_id,id)
);
