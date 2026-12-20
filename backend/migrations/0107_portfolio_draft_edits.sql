ALTER TABLE learning.portfolio_drafts
    ADD COLUMN id uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE;

ALTER TABLE learning.note_suggestion_requests
    ALTER COLUMN note_id DROP NOT NULL,
    ADD COLUMN portfolio_plan_id uuid REFERENCES learning.plans(id),
    ADD COLUMN replacement text,
    ADD COLUMN accepted boolean,
    ADD CONSTRAINT one_suggestion_target CHECK (
        num_nonnulls(note_id, portfolio_plan_id) = 1
        AND (portfolio_plan_id IS NOT NULL OR (replacement IS NULL AND accepted IS NULL))
    );

CREATE INDEX portfolio_suggestion_requests_draft ON learning.note_suggestion_requests
    (actor_id, portfolio_plan_id, (request->>'draft_id'), created_at DESC)
    WHERE portfolio_plan_id IS NOT NULL;
