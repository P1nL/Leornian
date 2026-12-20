-- Keep a learner's agreements and self-reports separate from assessment receipts.
CREATE TABLE learning.node_profile_revisions (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    plan_id uuid NOT NULL,
    plan_revision integer NOT NULL,
    node_key text NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    help_policy text NOT NULL CHECK (help_policy IN ('adaptive','A0','A1','A2','A3','A4','A5')),
    reflection jsonb CHECK (jsonb_typeof(reflection) = 'object'),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (plan_id, plan_revision) REFERENCES learning.plan_confirmations(plan_id, revision),
    UNIQUE (actor_id, plan_id, plan_revision, node_key, version)
);
