-- A handbook belongs to a single learner and plan. A confirmed revision is the
-- boundary for its evidence. Learner edits and model changes append snapshots.
CREATE TABLE tutor.handbook_versions (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    plan_id uuid NOT NULL REFERENCES learning.plans(id),
    revision_id uuid NOT NULL REFERENCES learning.plan_revisions(id),
    version bigint NOT NULL CHECK (version > 0),
    enabled boolean NOT NULL,
    entries jsonb NOT NULL,
    command_key uuid,
    command jsonb,
    operation_id uuid,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (actor_id, plan_id, version),
    UNIQUE (actor_id, command_key),
    UNIQUE (operation_id),
    CHECK ((command_key IS NULL) = (command IS NULL))
);

CREATE TABLE tutor.handbook_jobs (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    plan_id uuid NOT NULL REFERENCES learning.plans(id),
    revision_id uuid NOT NULL REFERENCES learning.plan_revisions(id),
    session_digest text NOT NULL,
    base_version bigint,
    state text NOT NULL DEFAULT 'queued'
        CHECK (state IN ('queued','dispatching','ready','stale','unknown','failed')),
    error_code text,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    published_at timestamptz,
    deadline_at timestamptz
);
CREATE INDEX handbook_jobs_pending ON tutor.handbook_jobs(created_at)
    WHERE state IN ('queued','dispatching');
CREATE INDEX handbook_jobs_course ON tutor.handbook_jobs(actor_id,plan_id,revision_id,created_at DESC);
CREATE UNIQUE INDEX handbook_queued ON tutor.handbook_jobs(actor_id,plan_id,revision_id)
    WHERE state='queued';

-- References only: the source owners supply the current, permitted evidence.
CREATE TABLE tutor.handbook_signals (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    plan_id uuid NOT NULL REFERENCES learning.plans(id),
    revision_id uuid NOT NULL REFERENCES learning.plan_revisions(id),
    node_key text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('teaching','feedback','finish','portfolio','assessment')),
    ref uuid NOT NULL,
    job_id uuid REFERENCES tutor.handbook_jobs(id),
    superseded boolean NOT NULL DEFAULT false,
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX handbook_source ON tutor.handbook_signals(actor_id,revision_id,kind,ref)
    WHERE NOT superseded;
CREATE INDEX handbook_unprocessed ON tutor.handbook_signals(actor_id,revision_id)
    WHERE job_id IS NULL AND NOT superseded;
CREATE INDEX handbook_job_signals ON tutor.handbook_signals(job_id) WHERE job_id IS NOT NULL;
