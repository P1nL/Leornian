CREATE TABLE execution.local_works (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    location text NOT NULL,
    location_key text NOT NULL,
    device_id text NOT NULL,
    file_id text NOT NULL,
    is_directory boolean NOT NULL,
    UNIQUE (actor_id, location_key)
);

CREATE TABLE execution.work_changes (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    command_id uuid NOT NULL,
    work_id uuid NOT NULL,
    relative_path text NOT NULL,
    base_revision text,
    before_text text,
    updated_revision text NOT NULL,
    restored_by uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (actor_id, command_id)
);
CREATE INDEX work_changes_recent ON execution.work_changes(work_id, created_at DESC);
