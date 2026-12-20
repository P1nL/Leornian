ALTER TABLE tutor.context_quotes
    ADD COLUMN policy_revision integer NOT NULL DEFAULT 1 CHECK (policy_revision > 0);

CREATE INDEX delivery_checks_by_review_call ON tutor.delivery_checks(review_call_id)
    WHERE review_call_id IS NOT NULL;
