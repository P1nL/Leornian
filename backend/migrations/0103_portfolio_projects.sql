ALTER TABLE learning.portfolio_versions ADD COLUMN project jsonb;

CREATE TABLE learning.portfolio_drafts (
    plan_id uuid PRIMARY KEY REFERENCES learning.plans(id),
    revision bigint NOT NULL CHECK (revision > 0),
    document jsonb NOT NULL
);

CREATE INDEX execution_portfolio_versions ON execution.jobs
    (actor_id, (example_input->>'version_id'), created_at DESC)
    WHERE example_input->>'kind' = 'portfolio';

ALTER TABLE assessment.portfolio_reviews ADD COLUMN execution_receipt jsonb;
