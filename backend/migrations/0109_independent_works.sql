CREATE TABLE learning.works (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    kind text NOT NULL CHECK (kind IN ('internal', 'local')),
    title text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    opened_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    detached_at timestamptz,
    request_key uuid,
    creation jsonb,
    UNIQUE (actor_id, request_key)
);
CREATE INDEX works_recent ON learning.works(actor_id, opened_at DESC) WHERE detached_at IS NULL;

CREATE TABLE learning.work_links (
    work_id uuid NOT NULL REFERENCES learning.works(id),
    plan_id uuid NOT NULL,
    plan_revision integer NOT NULL,
    node_key text NOT NULL,
    PRIMARY KEY (work_id, plan_id, plan_revision, node_key),
    FOREIGN KEY (plan_id, plan_revision) REFERENCES learning.plan_confirmations(plan_id, revision)
);
CREATE INDEX work_links_by_plan ON learning.work_links(plan_id, plan_revision);

-- The original plan id doubles as the id of its legacy notebook. This keeps old
-- links deterministic, including courses whose first save happens after upgrade.
INSERT INTO learning.works(id, actor_id, kind, title, created_at, opened_at)
SELECT p.id, p.actor_id, 'internal', coalesce(d.document->>'title', last_version.title),
       coalesce(last_version.created_at, now()), coalesce(last_version.created_at, now())
FROM learning.plans p
LEFT JOIN learning.portfolio_drafts d ON d.plan_id=p.id
LEFT JOIN LATERAL (
    SELECT title, created_at FROM learning.portfolio_versions
    WHERE plan_id=p.id ORDER BY version DESC LIMIT 1
) last_version ON true
WHERE d.id IS NOT NULL OR last_version.title IS NOT NULL;

INSERT INTO learning.work_links(work_id, plan_id, plan_revision, node_key)
SELECT plan_id, plan_id, plan_revision, node_key FROM learning.portfolio_versions
UNION
SELECT plan_id, plan_id, (document->>'plan_revision')::integer, document->>'node_key'
FROM learning.portfolio_drafts;

ALTER TABLE learning.portfolio_versions ADD COLUMN work_id uuid REFERENCES learning.works(id);
UPDATE learning.portfolio_versions SET work_id=plan_id;
ALTER TABLE learning.portfolio_versions
    ALTER COLUMN work_id SET NOT NULL,
    ADD COLUMN local_files jsonb,
    ADD COLUMN local_revisions jsonb,
    ALTER COLUMN plan_id DROP NOT NULL,
    ALTER COLUMN plan_revision DROP NOT NULL,
    ALTER COLUMN node_key DROP NOT NULL,
    DROP CONSTRAINT portfolio_versions_plan_id_parent_version_id_fkey,
    DROP CONSTRAINT portfolio_versions_plan_id_reused_version_id_fkey,
    DROP CONSTRAINT portfolio_versions_plan_id_version_key,
    DROP CONSTRAINT portfolio_versions_plan_id_request_key_key,
    ADD CONSTRAINT work_version_scope CHECK (num_nonnulls(plan_id,plan_revision,node_key) IN (0,3)),
    ADD UNIQUE (work_id, version),
    ADD UNIQUE (work_id, request_key),
    ADD UNIQUE (work_id, id),
    ADD FOREIGN KEY (work_id, parent_version_id) REFERENCES learning.portfolio_versions(work_id, id),
    ADD FOREIGN KEY (work_id, reused_version_id) REFERENCES learning.portfolio_versions(work_id, id);

ALTER TABLE learning.portfolio_drafts ADD COLUMN work_id uuid REFERENCES learning.works(id);
UPDATE learning.portfolio_drafts SET work_id=plan_id;
ALTER TABLE learning.portfolio_drafts
    DROP CONSTRAINT portfolio_drafts_pkey,
    ALTER COLUMN plan_id DROP NOT NULL,
    ADD PRIMARY KEY (work_id);
CREATE INDEX portfolio_drafts_course ON learning.portfolio_drafts(plan_id);

ALTER TABLE learning.note_suggestion_requests
    ADD COLUMN portfolio_work_id uuid REFERENCES learning.works(id),
    ADD COLUMN portfolio_node_key text,
    ADD COLUMN portfolio_plan_revision integer,
    ADD COLUMN decided_at timestamptz;

CREATE TABLE learning.work_threads (
    session_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    work_id uuid NOT NULL REFERENCES learning.works(id),
    path text NOT NULL,
    start_offset integer NOT NULL,
    selection_length integer NOT NULL,
    revision text NOT NULL,
    UNIQUE(work_id, path, start_offset, selection_length, revision)
);
