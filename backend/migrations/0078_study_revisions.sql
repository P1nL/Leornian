CREATE TABLE learning.note_proposals (
    actor_id uuid NOT NULL,
    id uuid NOT NULL,
    note_id uuid NOT NULL,
    base_revision integer NOT NULL,
    start_offset integer NOT NULL,
    before_text text NOT NULL,
    after_text text NOT NULL,
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','accepted','rejected')),
    PRIMARY KEY(actor_id,id),
    FOREIGN KEY(actor_id,note_id) REFERENCES learning.personal_notes(actor_id,id)
);
CREATE TABLE tutor.solve_steps (
    conversation_id uuid NOT NULL REFERENCES tutor.conversations(id),
    id uuid NOT NULL,
    question text NOT NULL,
    detail text NOT NULL,
    kind text NOT NULL CHECK(kind IN ('try','done','replan')),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(conversation_id,id)
);
