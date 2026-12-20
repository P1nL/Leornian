ALTER TABLE item_bank.packs
    ADD COLUMN practice_target jsonb,
    ADD COLUMN author_scope jsonb,
    ADD COLUMN blueprints jsonb NOT NULL DEFAULT '{}',
    ADD COLUMN quality_findings jsonb;

CREATE TABLE item_bank.practice_reuse (
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    command_key text NOT NULL,
    request jsonb NOT NULL,
    receipt jsonb NOT NULL,
    PRIMARY KEY (actor_id,command_key)
);

CREATE TABLE item_bank.quality_feedback (
    id uuid PRIMARY KEY,
    actor_id uuid NOT NULL REFERENCES identity.learners(id),
    pack_id uuid NOT NULL REFERENCES item_bank.packs(id),
    slot text NOT NULL,
    category text NOT NULL CHECK (category IN (
        'incorrect','ambiguous','out_of_scope','too_easy','too_hard','helpful'
    )),
    comment text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (actor_id,pack_id,slot,category)
);

CREATE INDEX item_pool_by_node ON item_bank.packs(actor_id,plan_id,plan_revision,node_key,id)
    WHERE status='published';
