CREATE TABLE knowledge.course_material_engines (
    actor_id uuid PRIMARY KEY REFERENCES identity.learners(id),
    parser text NOT NULL,
    retriever text NOT NULL
);

ALTER TABLE knowledge.material_searches ADD COLUMN retrieval_engine text NOT NULL
    DEFAULT 'native' CHECK (retrieval_engine IN ('native','llamaindex','pageindex','graphrag','lightrag'));

CREATE TABLE learning.note_suggestion_requests (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL,
    note_id uuid NOT NULL,
    session_digest text NOT NULL,
    request jsonb NOT NULL,
    state text NOT NULL DEFAULT 'queued'
        CHECK (state IN ('queued','dispatching','ready','stale','failed','unknown')),
    error_code text,
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    deadline_at timestamptz,
    FOREIGN KEY(actor_id,note_id) REFERENCES learning.personal_notes(actor_id,id)
);
CREATE INDEX note_suggestion_requests_pending ON learning.note_suggestion_requests
    (created_at) WHERE state = 'queued';
CREATE INDEX note_suggestion_requests_note ON learning.note_suggestion_requests
    (actor_id,note_id,created_at DESC);
